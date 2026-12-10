import mesa
import random
from network_topology import build_transit_network


class TransitHubAgent(mesa.Agent):
    """
    Physical transit station agent managing dynamic Cournot fleet adaptation,
    inter-hub commuter trip flows, and word-of-mouth brand contagion.
    """

    def __init__(
        self,
        model,
        node_id: int,
        demand_a: float,
        demand_b: float,
        capacity: int,
        is_peripheral: bool,
        betweenness: float,
    ):
        super().__init__(model)
        self.node_id = node_id
        self.demand_a = demand_a
        self.demand_b = demand_b
        self.node_b = demand_b * 8.0
        self.capacity = capacity
        self.is_peripheral = is_peripheral
        self.betweenness = betweenness

        if is_peripheral:
            self.q_velogrid = 30.0
            self.q_metromove = 45.0
        else:
            self.q_velogrid = 80.0
            self.q_metromove = 60.0

        self.price = 0.0
        self.profit_vg = 0.0
        self.profit_mm = 0.0
        self.consumer_surplus = 0.0
        self.stockout_events = 0
        self.commuter_satisfaction_vg = 0.90

    def step(self):
        tick = self.model.steps
        shock = 25.0 * (1.0 + self.betweenness * 2.0) if 5 <= tick <= 8 else 0.0
        effective_a = self.demand_a + shock

        c1, c2 = 35.0, 45.0
        total_fleet = self.q_velogrid + self.q_metromove
        self.price = max(10.0, effective_a - self.node_b * total_fleet)
        self.profit_vg = (self.price - c1) * self.q_velogrid
        self.profit_mm = (self.price - c2) * self.q_metromove
        self.consumer_surplus = 0.5 * max(0.0, effective_a - self.price) * total_fleet

        neighbor_agents = [
            a
            for a in self.model.grid.get_neighbors(self.pos, include_center=False)
            if isinstance(a, TransitHubAgent)
        ]

        trip_demand = (10.0 + 35.0 * self.betweenness) * random.uniform(0.8, 1.3)
        vg_share = self.commuter_satisfaction_vg * (
            self.q_velogrid / max(1.0, total_fleet)
        )
        vg_trips = min(self.q_velogrid, trip_demand * vg_share)
        mm_trips = min(self.q_metromove, trip_demand * (1.0 - vg_share))

        if neighbor_agents:
            dest = random.choice(neighbor_agents)
            self.q_velogrid -= vg_trips
            dest.q_velogrid += vg_trips * 0.85
            self.q_metromove -= mm_trips
            dest.q_metromove += mm_trips * 0.90

        if self.q_velogrid < 15.0 or self.price > 125.0:
            if self.q_velogrid < 15.0:
                self.stockout_events += 1
            self.commuter_satisfaction_vg = max(
                0.15, self.commuter_satisfaction_vg - 0.14
            )
        else:
            self.commuter_satisfaction_vg = min(
                1.0, self.commuter_satisfaction_vg + 0.03
            )

        if neighbor_agents and self.commuter_satisfaction_vg < 0.70:
            for neighbor in neighbor_agents:
                neighbor.commuter_satisfaction_vg = max(
                    0.20, neighbor.commuter_satisfaction_vg - 0.04
                )

        target_q1 = max(
            5.0,
            (effective_a - c1 - self.node_b * self.q_metromove) / (2.0 * self.node_b),
        )
        target_q2 = max(
            5.0,
            (effective_a - c2 - self.node_b * self.q_velogrid) / (2.0 * self.node_b),
        )

        target_q1 *= self.commuter_satisfaction_vg
        self.q_velogrid = max(
            0.0, self.q_velogrid + 0.25 * (target_q1 - self.q_velogrid)
        )
        self.q_metromove = max(
            0.0, self.q_metromove + 0.25 * (target_q2 - self.q_metromove)
        )


def _compute_peripheral_equity(model) -> float:
    periph = [a.q_velogrid for a in model.agents if a.is_peripheral]
    core = [a.q_velogrid for a in model.agents if not a.is_peripheral]
    if not periph or not core:
        return 1.0
    avg_p = sum(periph) / len(periph)
    avg_c = sum(core) / len(core)
    return round(avg_p / max(0.01, avg_c), 3)


class UrbanMobilityModel(mesa.Model):
    """
    Mesa simulation orchestrating multi-period competition (T >= 10 ticks).
    """

    def __init__(self, topology_type: str = "small_world", seed: int = 42):
        super().__init__(seed=seed)
        random.seed(seed)

        self.topology_type = topology_type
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
                betweenness=node_data["betweenness"],
            )
            self.grid.place_agent(agent, node)

        self.datacollector = mesa.DataCollector(
            model_reporters={
                "Total_VeloGrid_Fleet": lambda m: sum(a.q_velogrid for a in m.agents),
                "Total_MetroMove_Fleet": lambda m: sum(a.q_metromove for a in m.agents),
                "Average_Price": lambda m: sum(a.price for a in m.agents) / len(m.agents),
                "Mean_Satisfaction_VG": lambda m: sum(
                    a.commuter_satisfaction_vg for a in m.agents
                )
                / len(m.agents),
                "Total_Stockouts": lambda m: sum(a.stockout_events for a in m.agents),
                "Total_Profit_VG": lambda m: sum(a.profit_vg for a in m.agents),
                "Total_Profit_MM": lambda m: sum(a.profit_mm for a in m.agents),
                "Total_Consumer_Surplus": lambda m: sum(
                    a.consumer_surplus for a in m.agents
                ),
                "Peripheral_Equity_Ratio": _compute_peripheral_equity,
                "Service_Coverage": lambda m: sum(
                    1 for a in m.agents if a.q_velogrid >= 15.0
                )
                / len(m.agents),
            }
        )

    def get_network_dossier(self) -> str:
        """Exports live Mesa hub parameters as a compact dossier for CrewAI."""
        lines = [f"LIVE NETWORK DOSSIER (Topology: {self.topology_type}, Tick: {self.steps}):"]
        for agent in sorted(self.agents, key=lambda a: a.node_id):
            role = "Peripheral" if agent.is_peripheral else "Core"
            lines.append(
                f"- Hub {agent.node_id} ({role}): Betweenness={agent.betweenness}, "
                f"Capacity={agent.capacity}, demand_a={agent.demand_a} EUR, node_b={agent.node_b}, "
                f"current_q1={agent.q_velogrid:.1f}, current_q2={agent.q_metromove:.1f}"
            )
        lines.append(
            "GOVERNANCE & SDG TARGET: Maintain Peripheral Equity Ratio >= 0.40, "
            "total city fleet (q1 + q2) <= 1400, and VeloGrid fleet q1 <= 750."
        )
        return "\n".join(lines)

    def apply_agentic_rebalance(self, node_allocations: dict):
        for agent in self.agents:
            if isinstance(agent, TransitHubAgent) and agent.node_id in node_allocations:
                agent.q_velogrid = float(node_allocations[agent.node_id])

    def step(self):
        self.agents.shuffle_do("step")
        self.datacollector.collect(self)
