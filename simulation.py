"""Mesa model for competing mobility operators across a city network."""
import math

import mesa
from network_topology import build_transit_network
from tools import audit_regulatory_constraints, calculate_sdg_equity_ratio


INITIAL_FLEET: float = 60.0
CITY_FLEET_CAP: float = 1400.0
EQUITY_THRESHOLD: float = 0.40
VELOGRID_DISCOUNT_THRESHOLD: float = 750.0
VELOGRID_DISCOUNT_RATE: float = 0.15
FINE_RATE: float = 0.01
OPERATING_COSTS = {"VeloGrid": 35.0, "MetroMove": 45.0}


class TransitHubAgent(mesa.Agent):
    """A neighborhood hub that stores both operators' local fleet levels."""

    def __init__(
        self,
        model: "UrbanMobilityModel",
        node_id: int,
        demand_a: float,
        demand_b: float,
        capacity: float,
        is_peripheral: bool,
    ):
        super().__init__(model)
        self.node_id = node_id
        self.demand_a = demand_a
        self.demand_b = demand_b
        self.capacity = capacity
        self.is_peripheral = is_peripheral

        self.q_velogrid = INITIAL_FLEET
        self.q_metromove = INITIAL_FLEET
        self.price = max(
            10.0,
            self.demand_a
            - self.demand_b * (self.q_velogrid + self.q_metromove),
        )
        self.stockout_events = 0
        self.commuter_satisfaction_vg = 1.0

    def step(self):
        total_fleet = self.q_velogrid + self.q_metromove
        self.price = max(10.0, self.demand_a - self.demand_b * total_fleet)

        if self.q_velogrid < 15.0:
            self.stockout_events += 1
            self.commuter_satisfaction_vg = max(
                0.1, self.commuter_satisfaction_vg - 0.15
            )
        else:
            self.commuter_satisfaction_vg = min(
                1.0, self.commuter_satisfaction_vg + 0.05
            )

        neighbors = list(self.model.graph.neighbors(self.node_id))
        if neighbors and self.commuter_satisfaction_vg < 0.5:
            target_node = self.model.random.choice(neighbors)
            for neighbor in self.model.grid.get_cell_list_contents([target_node]):
                if isinstance(neighbor, TransitHubAgent):
                    neighbor.commuter_satisfaction_vg = max(
                        0.2, neighbor.commuter_satisfaction_vg - 0.05
                    )


class UrbanMobilityModel(mesa.Model):
    """Competition, market outcomes, and regulation for one city topology."""

    def __init__(
        self,
        topology_type: str = "small_world",
        seed: int = 42,
        fine_rate: float = FINE_RATE,
        equity_threshold: float = EQUITY_THRESHOLD,
        city_fleet_cap: float = CITY_FLEET_CAP,
    ):
        super().__init__(rng=seed)
        if not 0 <= fine_rate <= 1:
            raise ValueError("fine_rate must be between 0 and 1")
        if equity_threshold < 0:
            raise ValueError("equity_threshold cannot be negative")
        if city_fleet_cap <= 0:
            raise ValueError("city_fleet_cap must be positive")

        self.topology_type = topology_type
        self.fine_rate = fine_rate
        self.equity_threshold = equity_threshold
        self.city_fleet_cap = city_fleet_cap
        self.tick = 0
        self.graph = build_transit_network(topology_type=topology_type, seed=seed)
        self.grid = mesa.space.NetworkGrid(self.graph)

        for node in self.graph.nodes():
            node_data = self.graph.nodes[node]
            agent = TransitHubAgent(
                model=self,
                node_id=node,
                demand_a=node_data["demand_a"],
                demand_b=node_data["demand_b"],
                capacity=node_data["capacity"],
                is_peripheral=node_data["is_peripheral"],
            )
            self.grid.place_agent(agent, node)

        self.market_results: dict = {}
        self.datacollector = mesa.DataCollector(
            model_reporters={
                "Tick": lambda model: model.tick,
                "Total_VeloGrid_Fleet": lambda model: model.market_results.get(
                    "VeloGrid_Total_Fleet", 0.0
                ),
                "Total_MetroMove_Fleet": lambda model: model.market_results.get(
                    "MetroMove_Total_Fleet", 0.0
                ),
                "Average_Price": lambda model: model.market_results.get(
                    "Average_Market_Price", 0.0
                ),
                "VeloGrid_Revenue_EUR": lambda model: model.market_results.get(
                    "VeloGrid_Revenue_EUR", 0.0
                ),
                "MetroMove_Revenue_EUR": lambda model: model.market_results.get(
                    "MetroMove_Revenue_EUR", 0.0
                ),
                "VeloGrid_Operating_Cost_EUR": lambda model: model.market_results.get(
                    "VeloGrid_Operating_Cost_EUR", 0.0
                ),
                "MetroMove_Operating_Cost_EUR": lambda model: model.market_results.get(
                    "MetroMove_Operating_Cost_EUR", 0.0
                ),
                "VeloGrid_Regulatory_Fine_EUR": lambda model: model.market_results.get(
                    "VeloGrid_Regulatory_Fine_EUR", 0.0
                ),
                "MetroMove_Regulatory_Fine_EUR": lambda model: model.market_results.get(
                    "MetroMove_Regulatory_Fine_EUR", 0.0
                ),
                "VeloGrid_Profit_EUR": lambda model: model.market_results.get(
                    "VeloGrid_Profit_EUR", 0.0
                ),
                "MetroMove_Profit_EUR": lambda model: model.market_results.get(
                    "MetroMove_Profit_EUR", 0.0
                ),
                "VeloGrid_Equity_Ratio": lambda model: model.market_results.get(
                    "VeloGrid_Equity_Ratio"
                ),
                "MetroMove_Equity_Ratio": lambda model: model.market_results.get(
                    "MetroMove_Equity_Ratio"
                ),
                "VeloGrid_Equity_Compliant": lambda model: model.market_results.get(
                    "VeloGrid_Equity_Compliant", False
                ),
                "MetroMove_Equity_Compliant": lambda model: model.market_results.get(
                    "MetroMove_Equity_Compliant", False
                ),
                "VeloGrid_Discount_Triggered": lambda model: model.market_results.get(
                    "VeloGrid_Discount_Triggered", False
                ),
                "Total_Stockouts": lambda model: sum(
                    agent.stockout_events for agent in model.agents
                ),
            }
        )

    def validate_fleet_allocations(
        self,
        allocations: dict[str, dict[int, float]],
    ) -> list[str]:
        """Return all hard-limit violations without changing either proposal."""
        companies = {"VeloGrid", "MetroMove"}
        errors: list[str] = []
        if set(allocations) != companies:
            return ["Allocations must include exactly VeloGrid and MetroMove"]

        expected_nodes = set(self.graph.nodes)
        for company, company_allocations in allocations.items():
            if set(company_allocations) != expected_nodes:
                errors.append(f"{company} must propose an allocation for every node")
            for node_id, quantity in company_allocations.items():
                if node_id not in expected_nodes:
                    continue
                if not math.isfinite(quantity) or quantity < 0:
                    errors.append(
                        f"{company} proposed an invalid fleet quantity at node {node_id}"
                    )

        if errors:
            return errors

        total_fleet = 0.0
        for node_id in self.graph.nodes:
            combined = (
                allocations["VeloGrid"][node_id]
                + allocations["MetroMove"][node_id]
            )
            total_fleet += combined
            capacity = self.graph.nodes[node_id]["capacity"]
            if combined > capacity:
                errors.append(
                    f"Combined fleet at node {node_id} is {combined:g}, "
                    f"above capacity {capacity}"
                )

        if total_fleet > self.city_fleet_cap:
            errors.append(
                f"Combined city fleet is {total_fleet:g}, "
                f"above cap {self.city_fleet_cap:g}"
            )
        return errors

    def apply_fleet_allocations(self, allocations: dict[str, dict[int, float]]):
        """Apply both operators' proposals only after hard constraints pass."""
        violations = self.validate_fleet_allocations(allocations)
        if violations:
            raise ValueError("Invalid fleet proposals: " + "; ".join(violations))

        for agent in self.agents:
            agent.q_velogrid = float(allocations["VeloGrid"][agent.node_id])
            agent.q_metromove = float(allocations["MetroMove"][agent.node_id])

    def get_observation(self) -> dict:
        """Return the shared pre-decision state observed by both companies."""
        nodes = []
        for agent in sorted(self.agents, key=lambda item: item.node_id):
            node_data = self.graph.nodes[agent.node_id]
            nodes.append(
                {
                    "node_id": agent.node_id,
                    "demand_a": agent.demand_a,
                    "demand_b": agent.demand_b,
                    "capacity": agent.capacity,
                    "is_peripheral": agent.is_peripheral,
                    "betweenness": node_data["betweenness"],
                    "velogrid_fleet": agent.q_velogrid,
                    "metromove_fleet": agent.q_metromove,
                    "previous_market_price": agent.price,
                }
            )
        return {
            "tick": self.tick + 1,
            "topology": self.topology_type,
            "equity_threshold": self.equity_threshold,
            "city_fleet_cap": self.city_fleet_cap,
            "nodes": nodes,
            "previous_results": self.market_results,
        }

    def get_regulatory_report(self) -> dict:
        """Expose the deterministic audit facts for the municipal LLM reviewer."""
        regulatory_audit = audit_regulatory_constraints.run(
            total_q1=self.market_results["VeloGrid_Total_Fleet"],
            total_q2=self.market_results["MetroMove_Total_Fleet"],
            municipal_cap=int(self.city_fleet_cap),
            discount_threshold=int(VELOGRID_DISCOUNT_THRESHOLD),
        )
        return {
            "tick": self.tick,
            "city_fleet_cap": self.city_fleet_cap,
            "city_fleet": self.market_results["City_Total_Fleet"],
            "company_totals": {
                "VeloGrid": self.market_results["VeloGrid_Total_Fleet"],
                "MetroMove": self.market_results["MetroMove_Total_Fleet"],
            },
            "discount_threshold": VELOGRID_DISCOUNT_THRESHOLD,
            "equity_threshold": self.equity_threshold,
            "fine_rate": self.fine_rate,
            "node_capacities_compliant": True,
            "city_cap_compliant": not regulatory_audit["cap_violated"],
            "equity_inputs": {
                company: {
                    "peripheral_fleets": [
                        getattr(agent, f"q_{company.lower()}")
                        for agent in self.agents
                        if agent.is_peripheral
                    ],
                    "core_fleets": [
                        getattr(agent, f"q_{company.lower()}")
                        for agent in self.agents
                        if not agent.is_peripheral
                    ],
                }
                for company in ("VeloGrid", "MetroMove")
            },
            "companies": {
                company: {
                    "peripheral_fleet": self.market_results[
                        f"{company}_Peripheral_Fleet"
                    ],
                    "central_fleet": self.market_results[f"{company}_Central_Fleet"],
                    "equity_ratio": self.market_results[
                        f"{company}_Equity_Ratio"
                    ],
                    "equity_compliant": self.market_results[
                        f"{company}_Equity_Compliant"
                    ],
                    "gross_revenue_eur": self.market_results[
                        f"{company}_Revenue_EUR"
                    ],
                    "operating_cost_eur": self.market_results[
                        f"{company}_Operating_Cost_EUR"
                    ],
                    "fine_eur": self.market_results[
                        f"{company}_Regulatory_Fine_EUR"
                    ],
                    "profit_eur": self.market_results[f"{company}_Profit_EUR"],
                }
                for company in ("VeloGrid", "MetroMove")
            },
            "velogrid_discount_triggered": regulatory_audit[
                "social_discount_triggered"
            ],
        }

    def _company_equity(self, company: str) -> dict:
        peripheral = [
            getattr(agent, f"q_{company.lower()}")
            for agent in self.agents
            if agent.is_peripheral
        ]
        central = [
            getattr(agent, f"q_{company.lower()}")
            for agent in self.agents
            if not agent.is_peripheral
        ]
        result = calculate_sdg_equity_ratio.run(
            peripheral_fleets=peripheral,
            core_fleets=central,
        )
        peripheral_total = sum(peripheral)
        core_total = sum(central)
        compliant = result["equity_ratio"] >= self.equity_threshold
        if core_total == 0:
            exact_ratio = None
            compliant = peripheral_total > 0
        else:
            exact_ratio = round(peripheral_total / core_total, 3)
            compliant = (peripheral_total / core_total) >= self.equity_threshold
        return {
            "peripheral_fleet": peripheral_total,
            "core_fleet": core_total,
            "equity_ratio": exact_ratio,
            "threshold": self.equity_threshold,
            "compliant": compliant,
            "status": (
                "PASS: Equity target met"
                if compliant
                else "FAIL: Equity target missed"
            ),
        }

    def _collect_market_results(self):
        velogrid_total = sum(agent.q_velogrid for agent in self.agents)
        metromove_total = sum(agent.q_metromove for agent in self.agents)
        regulatory_audit = audit_regulatory_constraints.run(
            total_q1=velogrid_total,
            total_q2=metromove_total,
            municipal_cap=int(self.city_fleet_cap),
            discount_threshold=int(VELOGRID_DISCOUNT_THRESHOLD),
        )
        discount_triggered = regulatory_audit["social_discount_triggered"]

        market_revenue_vg = sum(
            agent.price * agent.q_velogrid for agent in self.agents
        )
        velogrid_revenue = market_revenue_vg * (
            1.0 - VELOGRID_DISCOUNT_RATE if discount_triggered else 1.0
        )
        metromove_revenue = sum(
            agent.price * agent.q_metromove for agent in self.agents
        )

        equity_vg = self._company_equity("VeloGrid")
        equity_mm = self._company_equity("MetroMove")
        fine_vg = (
            velogrid_revenue * self.fine_rate
            if not equity_vg["compliant"]
            else 0.0
        )
        fine_mm = (
            metromove_revenue * self.fine_rate
            if not equity_mm["compliant"]
            else 0.0
        )
        cost_vg = OPERATING_COSTS["VeloGrid"] * velogrid_total
        cost_mm = OPERATING_COSTS["MetroMove"] * metromove_total

        self.market_results = {
            "Tick": self.tick,
            "City_Total_Fleet": velogrid_total + metromove_total,
            "VeloGrid_Total_Fleet": velogrid_total,
            "MetroMove_Total_Fleet": metromove_total,
            "Average_Market_Price": sum(
                agent.price for agent in self.agents
            ) / len(self.agents),
            "VeloGrid_Revenue_EUR": velogrid_revenue,
            "MetroMove_Revenue_EUR": metromove_revenue,
            "VeloGrid_Operating_Cost_EUR": cost_vg,
            "MetroMove_Operating_Cost_EUR": cost_mm,
            "VeloGrid_Regulatory_Fine_EUR": fine_vg,
            "MetroMove_Regulatory_Fine_EUR": fine_mm,
            "VeloGrid_Profit_EUR": velogrid_revenue - cost_vg - fine_vg,
            "MetroMove_Profit_EUR": metromove_revenue - cost_mm - fine_mm,
            "VeloGrid_Peripheral_Fleet": equity_vg["peripheral_fleet"],
            "VeloGrid_Central_Fleet": equity_vg["core_fleet"],
            "MetroMove_Peripheral_Fleet": equity_mm["peripheral_fleet"],
            "MetroMove_Central_Fleet": equity_mm["core_fleet"],
            "VeloGrid_Equity_Ratio": equity_vg["equity_ratio"],
            "MetroMove_Equity_Ratio": equity_mm["equity_ratio"],
            "VeloGrid_Equity_Compliant": equity_vg["compliant"],
            "MetroMove_Equity_Compliant": equity_mm["compliant"],
            "VeloGrid_Discount_Triggered": discount_triggered,
            "Fine_Rate": self.fine_rate,
            "Equity_Threshold": self.equity_threshold,
        }

    def step(self):
        """Calculate current-round market results and record them after decisions."""
        self.tick += 1
        self.agents.shuffle_do("step")
        self._collect_market_results()
        self.datacollector.collect(self)
