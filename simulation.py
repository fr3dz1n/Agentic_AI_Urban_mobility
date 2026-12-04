"""
simulation.py: Two-Layer Urban Mobility Simulation in Mesa.
- Layer 1: Physical Infrastructure Hubs (NetworkGrid)
- Layer 2: Commuter Sentiment &amp; Social Contagion
"""
import mesa
import networkx as nx
import random
from network_topology import build_transit_network

INITIAL_FLEET: int = 60

class TransitHubAgent(mesa.Agent):
    """ 
    Physical transit station agent managing local fleet inventories, 
    pricing, and localized commuter satisfaction. 
    """
    def __init__(self, model, node_id: int, demand_a: float, demand_b: float, is_peripheral: bool):
        super().__init__(model)
        self.node_id = node_id
        self.demand_a = demand_a
        self.demand_b = demand_b
        self.is_peripheral = is_peripheral

        # Initial fleet allocations
        self.q_velogrid = INITIAL_FLEET
        self.q_metromove = INITIAL_FLEET

        # Operational metrics
        self.price = 0.0
        self.stockout_events = 0
        self.commuter_satisfaction_vg = 1.0
    
    def step(self):
        # 1. Physical Layer: Local Cournot Pricing
        total_fleet = self.q_velogrid + self.q_metromove
        self.price = max(10.0, self.demand_a - self.demand_b * total_fleet)

        # 2. Behavioral Layer: Stockout & Price Friction
        # If fleet falls below minimum threshold, commuters experience stockout
        if self.q_velogrid < 15.0:
            self.stockout_events += 1
            self.commuter_satisfaction_vg = max(0.1, self.commuter_satisfaction_vg, self.commuter_satisfaction_vg - 0.15)
            # Dissatisfied commuters switch to MetroMove
            churn = random.uniform(3.0, 7.0)
            self.q_velogrid = max(0.0, self.q_velogrid - churn)
            self.q_metromove += churn
        else:
            # Gradual service satisfaction recovery
            self.commuter_satisfaction_vg = min(1.0, self.commuter_satisfaction_vg + 0.05)

        # 3. Network Contagion: Word-of-Mouth Spillover across Corridor Neighbors
        neighbors = list(self.model.graph.neighbors(self.node_id))
        if neighbors and self.commuter_satisfaction_vg < 0.5:
            # Low satisfaction leaks to adjacent stations
            target_node = random.choice(neighbors)
            for agent in self.model.grid.get_cell_list_contents([target_node]):
                if isinstance(agent, TransitHubAgent):
                    agent.commuter_satisfaction_vg = max(0.2, agent.commuter_satisfaction_vg - 0.05)

class UrbanMobilityModel(mesa.Model):
    """
    Mesa simulation orchestrating multi-period competition (T >= 10 ticks)
    """
    def __init__(self, topology_type: str = "small_world", seed: int = 42):
        super().__init__(seed=seed) 
        random.seed(seed)

        self.topology_type = topology_type
        self.graph = build_transit_network(topology_type=topology_type, seed=seed)
        self.grid = mesa.space.NetworkGrid(self.graph)

        # Populate transit hubs
        for node in self.graph.nodes():
            node_data = self.graph.nodes[node]
            agent = TransitHubAgent(
                model=self,
                node_id=node,
                demand_a=node_data['demand_a'],
                demand_b=node_data['demand_b'],
                is_peripheral=node_data['is_peripheral']
            )
            self.grid.place_agent(agent, node)
        
        # Data collection across simulation rounds
        self.datacollector = mesa.DataCollector(
            model_reporters={
                "Total_VeloGrid_Fleet": lambda m: sum(a.q_velogrid for a in m.agents),
                "Total_MetroMove_Fleet": lambda m: sum(a.q_metromove for a in m.agents),
                "Average_Price": lambda m: sum(a.price for a in m.agents) / len(m.agents),
                "Mean_Satisfaction_VG": lambda m: sum(a.commuter_satisfaction_vg for a in m.agents) / len(m.agents),
                "Total_Stockouts": lambda m: sum(a.stockout_events for a in m.agents)
            }
        )

    def apply_agentic_rebalance(self, node_allocations: dict):
        """
        Updates hub fleet deployments based on strategic LLM decisions
        node_allocations: {node_id: q1_units}
        """
        for agent in self.agents:
            if isinstance(agent, TransitHubAgent) and agent.node_id in node_allocations:
                agent.q_velogrid = float(node_allocations[agent.node_id])

    def step(self):
        """advances simulation by 1 round (tick)"""
        self.datacollector.collect(self)
        self.agents.shuffle_do('step')