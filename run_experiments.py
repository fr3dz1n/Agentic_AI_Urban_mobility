"""Run per-tick, LLM-driven competition for both city topologies."""
import argparse
import csv
import json
from pathlib import Path
from typing import Callable

import matplotlib.pyplot as plt
import networkx as nx
from matplotlib.lines import Line2D

from crew_agents import propose_fleet_allocation, review_regulatory_outcome
from schemas import CompanyName, FleetProposal, RegulatorReview
from simulation import UrbanMobilityModel

OUTPUT_DIR = (
    Path(__file__).resolve().parent / "results" / "agentic_competition"
)
MEMORY_WINDOW = 5
MAX_PROPOSAL_REVISIONS = 2
TOPOLOGIES = ("small_world", "radial_star")
DEFAULT_TICKS = 10


ProposalFunction = Callable[
    [CompanyName, dict, list[dict], dict | None],
    FleetProposal,
]
RegulatorFunction = Callable[[dict], RegulatorReview]


def save_topology_plot(
    graph: nx.Graph,
    topology: str,
    output_dir: Path,
    seed: int = 42,
):
    """Save a labeled diagram of a transit network."""
    positions = nx.spring_layout(graph, seed=seed)
    node_colors = [
        "#8ecae6" if graph.nodes[node]["is_peripheral"] else "#fb8500"
        for node in graph.nodes
    ]
    labels = {
        node: f"Hub {node}\n{'Peripheral' if graph.nodes[node]['is_peripheral'] else 'Core'}"
        for node in graph.nodes
    }

    fig, axis = plt.subplots(figsize=(9, 7))
    nx.draw_networkx_edges(graph, positions, ax=axis, edge_color="#8a8a8a", width=1.5)
    nx.draw_networkx_nodes(
        graph,
        positions,
        ax=axis,
        node_color=node_colors,
        node_size=1500,
        edgecolors="#333333",
        linewidths=1,
    )
    nx.draw_networkx_labels(graph, positions, labels=labels, ax=axis, font_size=9)
    axis.legend(
        handles=[
            Line2D(
                [0],
                [0],
                marker="o",
                color="w",
                label="Core hub",
                markerfacecolor="#fb8500",
                markeredgecolor="#333333",
                markersize=11,
            ),
            Line2D(
                [0],
                [0],
                marker="o",
                color="w",
                label="Peripheral hub",
                markerfacecolor="#8ecae6",
                markeredgecolor="#333333",
                markersize=11,
            ),
        ],
        loc="upper right",
    )
    axis.set_title(f"Transit Network: {topology.replace('_', ' ').title()}")
    axis.axis("off")
    fig.tight_layout()
    output_path = output_dir / f"{topology}_network.png"
    fig.savefig(output_path, dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"Network diagram saved to: {output_path}")


def _proposal_allocations(proposals: dict[CompanyName, FleetProposal]) -> dict:
    return {
        company: {
            allocation.node_id: allocation.vehicles
            for allocation in proposal.allocations
        }
        for company, proposal in proposals.items()
    }


def run_agentic_simulation(
    model: UrbanMobilityModel,
    ticks: int,
    proposal_fn: ProposalFunction | None = None,
    regulator_fn: RegulatorFunction | None = None,
    max_revisions: int = MAX_PROPOSAL_REVISIONS,
    on_tick: Callable[[dict], None] | None = None,
) -> list[dict]:
    """Run the company decision and municipal review loop for one topology."""
    if ticks <= 0:
        raise ValueError("ticks must be positive")
    if max_revisions < 0:
        raise ValueError("max_revisions cannot be negative")

    make_proposal = proposal_fn or propose_fleet_allocation
    review_regulation = regulator_fn or review_regulatory_outcome
    companies: tuple[CompanyName, CompanyName] = ("VeloGrid", "MetroMove")
    memories: dict[CompanyName, list[dict]] = {
        company: [] for company in companies
    }
    records: list[dict] = []

    for _ in range(ticks):
        observation = model.get_observation()
        proposals = {
            company: make_proposal(company, observation, memories[company], None)
            for company in companies
        }

        revisions_used = 0
        for revision in range(max_revisions + 1):
            allocations = _proposal_allocations(proposals)
            violations = model.validate_fleet_allocations(allocations)
            if not violations:
                break
            if revision == max_revisions:
                raise RuntimeError(
                    f"Fleet proposals remain infeasible at tick {model.tick + 1} "
                    f"after {max_revisions} revisions: {'; '.join(violations)}. "
                    f"Last proposals: {json.dumps(allocations, sort_keys=True)}"
                )

            revisions_used = revision + 1
            print(
                f"Tick {model.tick + 1}: requesting joint proposal revision "
                f"{revisions_used}/{max_revisions}: {'; '.join(violations)}"
            )
            proposed_totals = {
                company: sum(company_allocations.values())
                for company, company_allocations in allocations.items()
            }
            combined_proposed_total = sum(proposed_totals.values())
            company_budgets = {
                company: (
                    model.city_fleet_cap / len(companies)
                    if combined_proposed_total == 0
                    else model.city_fleet_cap
                    * proposed_totals[company]
                    / combined_proposed_total
                )
                for company in companies
            }
            feedback = {
                "violations": violations,
                "joint_allocations": allocations,
                "company_budgets": company_budgets,
            }
            proposals = {
                company: make_proposal(
                    company,
                    observation,
                    memories[company],
                    feedback,
                )
                for company in companies
            }

        model.apply_fleet_allocations(_proposal_allocations(proposals))
        model.step()
        audit = model.get_regulatory_report()
        regulator_review = review_regulation(audit)

        record = {
            "topology": model.topology_type,
            "tick": model.tick,
            "proposal_revisions": revisions_used,
            "proposals": {
                company: proposal.model_dump(mode="json")
                for company, proposal in proposals.items()
            },
            "node_results": [
                {
                    "node_id": agent.node_id,
                    "is_peripheral": agent.is_peripheral,
                    "VeloGrid_vehicles": agent.q_velogrid,
                    "MetroMove_vehicles": agent.q_metromove,
                    "node_price": agent.price,
                }
                for agent in sorted(model.agents, key=lambda item: item.node_id)
            ],
            "outcomes": model.market_results,
            "regulatory_audit": audit,
            "regulator_assessment": regulator_review.assessment,
        }
        records.append(record)

        for company in companies:
            company_metrics = {
                key: value
                for key, value in model.market_results.items()
                if key.startswith(f"{company}_")
            }
            memories[company].append(
                {
                    "tick": model.tick,
                    "proposal": proposals[company].model_dump(mode="json"),
                    "outcomes": company_metrics,
                    "regulator_assessment": regulator_review.assessment,
                }
            )
            memories[company] = memories[company][-MEMORY_WINDOW:]

        if on_tick:
            on_tick(record)
    return records


def _write_json(path: Path, records: list[dict]):
    with path.open("w", encoding="utf-8") as json_file:
        json.dump(records, json_file, indent=2, ensure_ascii=False, allow_nan=False)
        json_file.write("\n")


def _save_metrics(
    frames: dict[str, object],
    records: list[dict],
    output_path: Path,
):
    first_frame = next(iter(frames.values()))
    fieldnames = [
        "topology",
        "tick",
        "node_id",
        "is_peripheral",
        "VeloGrid_vehicles",
        "MetroMove_vehicles",
        "node_price",
        *first_frame.columns,
    ]
    records_by_tick = {
        (record["topology"], record["tick"]): record for record in records
    }
    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        for topology, frame in frames.items():
            for _, row in frame.iterrows():
                tick = int(row["Tick"])
                record = records_by_tick[(topology, tick)]
                for node_result in record["node_results"]:
                    writer.writerow(
                        {
                            "topology": topology,
                            "tick": tick,
                            **node_result,
                            **row.to_dict(),
                        }
                    )


def _plot_comparison(frames: dict[str, object], output_path: Path):
    colors = {"small_world": "#1f77b4", "radial_star": "#ff7f0e"}
    styles = {"VeloGrid": "-", "MetroMove": "--"}
    figure, axes = plt.subplots(2, 3, figsize=(18, 11))
    figure.suptitle("Agentic Urban Mobility Competition by Network Topology")

    series = (
        (
            axes[0, 0],
            "Fleet deployed",
            "Vehicles",
            ("Total_VeloGrid_Fleet", "Total_MetroMove_Fleet"),
        ),
        (
            axes[0, 1],
            "Average market price",
            "EUR",
            ("Average_Price",),
        ),
        (
            axes[0, 2],
            "Profit by company",
            "EUR per tick",
            ("VeloGrid_Profit_EUR", "MetroMove_Profit_EUR"),
        ),
        (
            axes[1, 0],
            "Peripheral / central fleet ratio",
            "Ratio",
            ("VeloGrid_Equity_Ratio", "MetroMove_Equity_Ratio"),
        ),
        (
            axes[1, 1],
            "Equity fines",
            "EUR per tick",
            ("VeloGrid_Regulatory_Fine_EUR", "MetroMove_Regulatory_Fine_EUR"),
        ),
        (
            axes[1, 2],
            "Cumulative VeloGrid stockouts",
            "Events",
            ("Total_Stockouts",),
        ),
    )
    labels = {
        "Total_VeloGrid_Fleet": "VeloGrid fleet",
        "Total_MetroMove_Fleet": "MetroMove fleet",
        "Average_Price": "Market price",
        "VeloGrid_Profit_EUR": "VeloGrid profit",
        "MetroMove_Profit_EUR": "MetroMove profit",
        "VeloGrid_Equity_Ratio": "VeloGrid equity",
        "MetroMove_Equity_Ratio": "MetroMove equity",
        "VeloGrid_Regulatory_Fine_EUR": "VeloGrid fine",
        "MetroMove_Regulatory_Fine_EUR": "MetroMove fine",
        "Total_Stockouts": "Stockouts",
    }

    for axis, title, ylabel, metrics in series:
        for topology, frame in frames.items():
            for metric in metrics:
                if metric.endswith("_Equity_Ratio"):
                    values = frame[metric].astype(float)
                else:
                    values = frame[metric]
                company = (
                    "VeloGrid"
                    if "VeloGrid" in metric
                    else "MetroMove"
                    if "MetroMove" in metric
                    else "VeloGrid"
                )
                axis.plot(
                    frame["Tick"],
                    values,
                    label=f"{labels[metric]} - {topology.replace('_', ' ')}",
                    color=colors[topology],
                    linestyle=styles[company],
                    marker="o",
                    markersize=3,
                )
        if "Equity_Ratio" in " ".join(metrics):
            axis.axhline(0.40, color="#555555", linestyle=":", label="Minimum 0.40")
        axis.set_title(title)
        axis.set_xlabel("Simulation tick")
        axis.set_ylabel(ylabel)
        axis.grid(True, alpha=0.3)
        axis.legend(fontsize=8)

    figure.tight_layout(rect=[0, 0, 1, 0.96])
    figure.savefig(output_path, dpi=300)
    plt.close(figure)
    print(f"Comparison plot saved to: {output_path}")


def run_topology_comparison(
    ticks: int = DEFAULT_TICKS,
    output_dir: Path = OUTPUT_DIR,
    fine_rate: float = 0.01,
    max_revisions: int = MAX_PROPOSAL_REVISIONS,
    proposal_fn: ProposalFunction | None = None,
    regulator_fn: RegulatorFunction | None = None,
) -> dict[str, object]:
    """Run the LLM-driven market in both topologies and save analysis outputs."""
    if ticks <= 0:
        raise ValueError("ticks must be positive")
    output_dir.mkdir(parents=True, exist_ok=True)
    print("=" * 60)
    print(f"RUNNING AGENTIC TOPOLOGY COMPARISON ({ticks} ticks per topology)")
    print("=" * 60)

    frames: dict[str, object] = {}
    records: list[dict] = []
    decisions_path = output_dir / "agent_decisions.json"

    for topology in TOPOLOGIES:
        print(f"-> Running {topology.replace('_', ' ')} with both company agents...")
        model = UrbanMobilityModel(
            topology_type=topology,
            seed=42,
            fine_rate=fine_rate,
        )
        save_topology_plot(model.graph, topology, output_dir)

        def save_record(record: dict):
            records.append(record)
            _write_json(decisions_path, records)

        run_agentic_simulation(
            model=model,
            ticks=ticks,
            proposal_fn=proposal_fn,
            regulator_fn=regulator_fn,
            max_revisions=max_revisions,
            on_tick=save_record,
        )
        frames[topology] = model.datacollector.get_model_vars_dataframe()

    metrics_path = output_dir / "simulation_metrics.csv"
    _save_metrics(frames, records, metrics_path)
    print(f"Simulation metrics saved to: {metrics_path}")
    if decisions_path.exists():
        print(f"Full agent decisions saved to: {decisions_path}")

    plot_path = output_dir / "experiment_comparison.png"
    _plot_comparison(frames, plot_path)
    return frames


def main():
    parser = argparse.ArgumentParser(
        description="Run per-tick LLM competition for VeloGrid and MetroMove."
    )
    parser.add_argument("--ticks", type=int, default=DEFAULT_TICKS)
    parser.add_argument(
        "--fine-rate",
        type=float,
        default=0.01,
        help="Fraction of revenue charged as an equity fine (default: 0.01).",
    )
    parser.add_argument(
        "--max-revisions",
        type=int,
        default=MAX_PROPOSAL_REVISIONS,
        help="Maximum joint proposal revisions per tick.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=OUTPUT_DIR,
        help="Directory for generated results.",
    )
    args = parser.parse_args()
    run_topology_comparison(
        ticks=args.ticks,
        output_dir=args.output_dir,
        fine_rate=args.fine_rate,
        max_revisions=args.max_revisions,
    )
    print(f"\nAll results are in: {args.output_dir}")


if __name__ == "__main__":
    main()