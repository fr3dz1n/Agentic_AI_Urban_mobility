"""Deterministic market and regulatory calculations available to the agents."""
import json
import math

from crewai.tools import tool


def calculate_best_response_quantity(
    a: float,
    b: float,
    rival_fleet: float,
    marginal_cost: float,
    node_capacity: float,
) -> float:
    """Return a capacity-bounded Cournot best response for one operator at one node."""
    if b <= 0:
        raise ValueError("Demand slope b must be positive")
    if rival_fleet < 0 or node_capacity < 0:
        raise ValueError("Fleet and capacity values cannot be negative")

    unconstrained_quantity = max(
        0.0,
        (a - marginal_cost - b * rival_fleet) / (2 * b),
    )
    available_capacity = max(0.0, node_capacity - rival_fleet)
    return round(min(unconstrained_quantity, available_capacity), 1)


@tool("calculate_city_best_response")
def calculate_city_best_response(
    nodes_json: str,
    marginal_cost: float,
    city_budget: float,
) -> dict:
    """Calculate capacity-bounded best responses for all nodes in one tool call."""
    if not math.isfinite(city_budget) or city_budget < 0:
        raise ValueError("city_budget must be a finite non-negative value")

    nodes = json.loads(nodes_json)
    if not isinstance(nodes, list):
        raise ValueError("nodes_json must encode a list of node market inputs")

    recommendations = []
    for node in nodes:
        recommendations.append(
            {
                "node_id": node["node_id"],
                "recommended_vehicles": calculate_best_response_quantity(
                    a=node["a"],
                    b=node["b"],
                    rival_fleet=node["rival_fleet"],
                    marginal_cost=marginal_cost,
                    node_capacity=node["node_capacity"],
                ),
            }
        )

    recommended_total = sum(
        item["recommended_vehicles"] for item in recommendations
    )
    if recommended_total > city_budget and recommended_total > 0:
        scale = city_budget / recommended_total
        for item in recommendations:
            item["recommended_vehicles"] = math.floor(
                item["recommended_vehicles"] * scale * 10
            ) / 10

    return {
        "city_budget": city_budget,
        "recommended_total": sum(
            item["recommended_vehicles"] for item in recommendations
        ),
        "recommendations": recommendations,
    }


def calculate_equity_metrics(
    peripheral_fleets: list[float],
    core_fleets: list[float],
    threshold: float = 0.40,
) -> dict:
    """Evaluate the total peripheral-to-core fleet ratio for one operator."""
    peripheral_total = sum(peripheral_fleets)
    core_total = sum(core_fleets)

    if core_total == 0:
        ratio = None
        compliant = peripheral_total > 0
    else:
        exact_ratio = peripheral_total / core_total
        ratio = round(exact_ratio, 3)
        compliant = exact_ratio >= threshold

    return {
        'peripheral_fleet': peripheral_total,
        'core_fleet': core_total,
        'equity_ratio': ratio,
        'threshold': threshold,
        'compliant': compliant,
        'status': 'PASS: Equity target met' if compliant else 'FAIL: Equity target missed',
    }
