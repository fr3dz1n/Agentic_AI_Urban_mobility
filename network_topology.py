"""network_topology.py: Generates urban transit topologies."""
import networkx as nx

def build_transit_network(topology_type: str = 'small_world', seed: int = 42) -> nx.Graph:
    """
    Builds an 8-node transit network
    - Central hubs have higher baseline willingness-to-pay
    - Corridors have distance weights
    """
    if topology_type == 'small_world':
        # Dense mesh with neighborhood clusters and shortcuts
        G = nx.watts_strogatz_graph(n=8, k=4, p=0.25, seed=seed)
    elif topology_type == 'radial_star':
        # Central transfer hub (Node 0) with peripheral spokes
        G = nx.star_graph(n=7)
    else:
        raise ValueError(f'Unknown topology: {topology_type}')

    # Compute betweenness centrality
    betweenness = nx.betweenness_centrality(G)

    # Assign heterogeneous socioeconomic and demand parameters
    for node in G.nodes():
        b_val = betweenness[node]
        # Core transit hubs have higher demand; peripheral hubs have lower demand
        demand_a = round(120.0 + (b_val * 60.0), 2)
        capacity = 250 if b_val > 0.2 else 150

        G.nodes[node].update({
            'name': f'station_{node}',
            'demand_a': demand_a,
            'demand_b': 0.05,
            'capacity': capacity,
            'betweenness': round(b_val, 3),
            'is_peripheral': b_val <= 0.10
        })

# Add corridor distance weights
    for u, v in G.edges():
        G.edges[u, v]['distance_km'] = 2.5

    return G