import csv
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from crew_agents import _tracing_enabled, review_regulatory_outcome
from run_experiments import run_agentic_simulation, run_topology_comparison
from schemas import FleetProposal, NodeAllocation, RegulatorReview
from simulation import UrbanMobilityModel
from tools import (
    calculate_sdg_equity_ratio,
    solve_network_cournot,
    solve_node_cournot,
)


def uniform_proposal(company, observation, memory, revision_feedback):
    _ = memory, revision_feedback
    return FleetProposal(
        company=company,
        allocations=[
            NodeAllocation(node_id=node["node_id"], vehicles=30)
            for node in observation["nodes"]
        ],
        rationale="Use a balanced initial allocation.",
    )


def node_specific_proposal(company, observation, memory, revision_feedback):
    _ = memory, revision_feedback
    fleet_offset = 10 if company == "VeloGrid" else 20
    return FleetProposal(
        company=company,
        allocations=[
            NodeAllocation(
                node_id=node["node_id"],
                vehicles=fleet_offset + node["node_id"],
            )
            for node in observation["nodes"]
        ],
        rationale="Use a distinct allocation at each hub.",
    )


def passing_regulator_review(audit):
    return RegulatorReview(assessment=f"Reviewed tick {audit['tick']}.")


class AgenticSimulationTests(unittest.TestCase):
    def setUp(self):
        self.model = UrbanMobilityModel(topology_type="small_world", seed=42)
        self.nodes = list(self.model.graph.nodes)

    def allocations(self, velogrid, metromove):
        return {
            "VeloGrid": {node: velogrid for node in self.nodes},
            "MetroMove": {node: metromove for node in self.nodes},
        }

    def test_crewai_tracing_requires_explicit_opt_in(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CREWAI_TRACING_ENABLED", None)
            self.assertFalse(_tracing_enabled())

        with patch.dict(
            os.environ,
            {"CREWAI_TRACING_ENABLED": "true"},
            clear=False,
        ):
            self.assertTrue(_tracing_enabled())

    def test_node_cournot_returns_asymmetric_equilibrium(self):
        result = solve_node_cournot.run(
            a=150,
            b=0.05,
            c1=35,
            c2=45,
        )

        self.assertEqual(result["q1_optimal"], 833.3)
        self.assertEqual(result["q2_optimal"], 633.3)

    def test_network_cournot_returns_all_hub_allocations(self):
        result = solve_network_cournot.run(
            hub_demands={str(node): 150 for node in range(8)},
            b=0.05,
            c1=35,
            c2=45,
        )

        self.assertEqual(len(result["hub_q1_allocations"]), 8)
        self.assertEqual(len(result["hub_q2_allocations"]), 8)

    def test_network_cournot_tool_description_has_valid_json_example(self):
        lines = [
            line.strip() for line in solve_network_cournot.description.splitlines()
        ]
        marker = "Example arguments (valid JSON):"
        example_index = next(i for i, line in enumerate(lines) if marker in line)
        example = lines[example_index].partition(marker)[2].strip()
        if not example:
            example = lines[example_index + 1]
        arguments = json.loads(example)
        self.assertEqual(
            set(arguments["hub_demands"]),
            {str(node) for node in range(8)},
        )

    def test_initial_observation_includes_price_for_initial_fleets(self):
        observation = self.model.get_observation()

        self.assertTrue(
            all(node["previous_market_price"] > 0 for node in observation["nodes"])
        )

    def test_equity_ratio_uses_fleet_totals_and_exact_threshold(self):
        equity = calculate_sdg_equity_ratio.run(
            peripheral_fleets=[0.3999],
            core_fleets=[1.0],
        )

        self.assertEqual(equity["equity_ratio"], 0.4)
        self.assertFalse(equity["guardrail_breached"])

    def test_joint_capacity_validation_rejects_overfull_node_and_city(self):
        violations = self.model.validate_fleet_allocations(
            self.allocations(80, 80)
        )

        self.assertTrue(any("above capacity" in item for item in violations))

        capped_model = UrbanMobilityModel(
            topology_type="small_world",
            seed=42,
            city_fleet_cap=100,
        )
        city_violations = capped_model.validate_fleet_allocations(
            {
                "VeloGrid": {node: 10 for node in self.nodes},
                "MetroMove": {node: 10 for node in self.nodes},
            }
        )
        self.assertTrue(any("above cap" in item for item in city_violations))

    def test_equity_fine_is_company_specific_and_calculated_from_revenue(self):
        core_node = next(
            node
            for node in self.nodes
            if not self.model.graph.nodes[node]["is_peripheral"]
        )
        allocations = self.allocations(0, 0)
        allocations["MetroMove"][core_node] = 10
        self.model.apply_fleet_allocations(allocations)
        self.model.step()

        results = self.model.market_results
        self.assertFalse(results["MetroMove_Equity_Compliant"])
        self.assertEqual(
            results["MetroMove_Regulatory_Fine_EUR"],
            results["MetroMove_Revenue_EUR"] * 0.01,
        )
        self.assertEqual(results["VeloGrid_Regulatory_Fine_EUR"], 0)

    def test_equity_fine_rate_can_be_configured(self):
        model = UrbanMobilityModel(
            topology_type="small_world",
            seed=42,
            fine_rate=0.03,
        )
        core_node = next(
            node
            for node in model.graph.nodes
            if not model.graph.nodes[node]["is_peripheral"]
        )
        allocations = {
            "VeloGrid": {node: 0 for node in model.graph.nodes},
            "MetroMove": {node: 0 for node in model.graph.nodes},
        }
        allocations["MetroMove"][core_node] = 10
        model.apply_fleet_allocations(allocations)
        model.step()

        self.assertEqual(
            model.market_results["MetroMove_Regulatory_Fine_EUR"],
            model.market_results["MetroMove_Revenue_EUR"] * 0.03,
        )

    def test_regulator_deterministically_verifies_equity_and_applied_fine(self):
        core_node = next(
            node
            for node in self.nodes
            if not self.model.graph.nodes[node]["is_peripheral"]
        )
        allocations = self.allocations(0, 0)
        allocations["MetroMove"][core_node] = 10
        self.model.apply_fleet_allocations(allocations)
        self.model.step()

        audit = self.model.get_regulatory_report()
        review = review_regulatory_outcome(audit)

        self.assertIn("VeloGrid: FAIL", review.assessment)
        self.assertIn("MetroMove: FAIL", review.assessment)
        self.assertIn(
            f"fine applied: EUR "
            f"{audit['companies']['MetroMove']['fine_eur']:.2f}",
            review.assessment,
        )
        self.assertIn("as an expense", review.assessment)
        self.assertIn("City fleet cap: compliant", review.assessment)

        audit["companies"]["MetroMove"]["fine_eur"] += 1
        with self.assertRaisesRegex(RuntimeError, "fine does not match"):
            review_regulatory_outcome(audit)

        audit = self.model.get_regulatory_report()
        audit["companies"]["MetroMove"]["profit_eur"] += 1
        with self.assertRaisesRegex(RuntimeError, "profit does not include"):
            review_regulatory_outcome(audit)

    def test_velogrid_discount_applies_above_750_total_vehicles(self):
        self.model.apply_fleet_allocations(self.allocations(100, 0))
        self.model.step()

        results = self.model.market_results
        undiscounted_revenue = sum(
            agent.price * agent.q_velogrid for agent in self.model.agents
        )
        self.assertTrue(results["VeloGrid_Discount_Triggered"])
        self.assertAlmostEqual(
            results["VeloGrid_Revenue_EUR"],
            undiscounted_revenue * 0.85,
        )

    def test_loop_uses_simultaneous_observations_and_run_local_memory(self):
        calls = []

        def proposal_fn(company, observation, memory, revision_feedback):
            calls.append((company, observation, list(memory), revision_feedback))
            return uniform_proposal(
                company, observation, memory, revision_feedback
            )

        records = run_agentic_simulation(
            self.model,
            ticks=2,
            proposal_fn=proposal_fn,
            regulator_fn=passing_regulator_review,
        )

        self.assertEqual(self.model.tick, 2)
        self.assertEqual(len(records), 2)
        self.assertIn("proposal_revisions", records[0])
        self.assertEqual(calls[0][1], calls[1][1])
        self.assertEqual(calls[0][2], [])
        self.assertEqual(calls[1][2], [])
        self.assertEqual(len(calls[2][2]), 1)
        self.assertEqual(len(calls[3][2]), 1)
        self.assertIn("VeloGrid_Profit_EUR", records[-1]["outcomes"])

    def test_loop_revises_jointly_infeasible_proposals(self):
        feedback_received = []

        def proposal_fn(company, observation, memory, revision_feedback):
            _ = memory
            feedback_received.append(revision_feedback)
            quantity = 80 if revision_feedback is None else 50
            return FleetProposal(
                company=company,
                allocations=[
                    NodeAllocation(node_id=node["node_id"], vehicles=quantity)
                    for node in observation["nodes"]
                ],
                rationale="Revise to fit the combined hub capacity.",
            )

        records = run_agentic_simulation(
            self.model,
            ticks=1,
            proposal_fn=proposal_fn,
            regulator_fn=passing_regulator_review,
            max_revisions=1,
        )

        self.assertEqual(len(records), 1)
        self.assertIsNone(feedback_received[0])
        self.assertIsNone(feedback_received[1])
        self.assertTrue(feedback_received[2])
        self.assertTrue(feedback_received[3])

    def test_runner_saves_agent_decisions_metrics_and_plots(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_dir = Path(temporary_directory)
            frames = run_topology_comparison(
                ticks=1,
                output_dir=output_dir,
                proposal_fn=node_specific_proposal,
                regulator_fn=passing_regulator_review,
            )

            expected_files = {
                "agent_decisions.json",
                "simulation_metrics.csv",
                "experiment_comparison.png",
                "small_world_network.png",
                "radial_star_network.png",
            }
            self.assertTrue(
                expected_files.issubset(
                    {path.name for path in output_dir.iterdir()}
                )
            )
            self.assertEqual(set(frames), {"small_world", "radial_star"})

            decisions = json.loads(
                (output_dir / "agent_decisions.json").read_text(encoding="utf-8")
            )
            self.assertEqual(len(decisions), 2)
            self.assertIn("MetroMove", decisions[0]["proposals"])
            self.assertIn("companies", decisions[0]["regulatory_audit"])
            self.assertIn("regulator_assessment", decisions[0])

            with (output_dir / "simulation_metrics.csv").open(
                encoding="utf-8", newline=""
            ) as csv_file:
                metrics = list(csv.DictReader(csv_file))
            self.assertEqual(len(metrics), 16)
            self.assertIn("VeloGrid_Profit_EUR", metrics[0])
            self.assertIn("MetroMove_Regulatory_Fine_EUR", metrics[0])
            self.assertIn("VeloGrid_vehicles", metrics[0])
            self.assertIn("MetroMove_vehicles", metrics[0])
            self.assertIn("node_price", metrics[0])
            self.assertEqual(
                {row["node_id"] for row in metrics if row["topology"] == "small_world"},
                {str(node) for node in self.nodes},
            )
            for row in metrics:
                node_id = int(row["node_id"])
                self.assertEqual(float(row["VeloGrid_vehicles"]), 10 + node_id)
                self.assertEqual(float(row["MetroMove_vehicles"]), 20 + node_id)
                self.assertGreater(float(row["node_price"]), 0)


if __name__ == "__main__":
    unittest.main()
