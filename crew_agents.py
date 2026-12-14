"""CrewAI agents for the two operators and the city regulator."""
import json
import math
import os

from crewai import Agent, Crew, LLM, Process, Task

from schemas import CompanyName, FleetProposal, RegulatorReview
from simulation import OPERATING_COSTS
from tools import calculate_city_best_response, calculate_equity_metrics


llm = LLM(
    model="ollama/gemma4:e2b",
    base_url="http://localhost:11434",
    temperature=0.1,
)


def _tracing_enabled() -> bool:
    """Only enable CrewAI AMP tracing when explicitly requested."""
    return os.getenv("CREWAI_TRACING_ENABLED", "").strip().lower() in {
        "true",
        "1",
    }


def _company_agent(company: CompanyName, cost: float) -> Agent:
    return Agent(
        role=f"{company} Fleet Strategist",
        goal=(
            "Choose a profitable per-node fleet allocation while competing for "
            "riders and learning from prior round outcomes."
        ),
        backstory=(
            f"You make deployment decisions for {company}. Your operating cost "
            f"is {cost} EUR per vehicle. Use the supplied market state and your "
            "own recent results; do not assume that you control the rival's fleet."
        ),
        tools=[calculate_city_best_response],
        llm=llm,
        memory=False,
        allow_delegation=False,
        verbose=False,
    )


company_agents = {
    "VeloGrid": _company_agent(
        "VeloGrid",
        cost=OPERATING_COSTS["VeloGrid"],
    ),
    "MetroMove": _company_agent(
        "MetroMove",
        cost=OPERATING_COSTS["MetroMove"],
    ),
}

def _require_structured_output(result, expected_type, task_name: str):
    output = result.pydantic
    if not isinstance(output, expected_type):
        raise RuntimeError(
            f"{task_name} did not return valid {expected_type.__name__} output. "
            f"Raw response: {result.raw}"
        )
    return output


def propose_fleet_allocation(
    company: CompanyName,
    observation: dict,
    memory: list[dict],
    revision_feedback: dict | None = None,
) -> FleetProposal:
    """Ask one company agent for a structured proposal for every city node."""
    if company not in company_agents:
        raise ValueError(f"Unknown company: {company}")

    rival = "MetroMove" if company == "VeloGrid" else "VeloGrid"
    rival_fleet_key = (
        "metromove_fleet" if rival == "MetroMove" else "velogrid_fleet"
    )
    rival_allocations = (
        revision_feedback.get("joint_allocations", {}).get(rival, {})
        if revision_feedback
        else {}
    )
    node_market_inputs = []
    for node in observation["nodes"]:
        rival_fleet = rival_allocations.get(
            node["node_id"],
            rival_allocations.get(str(node["node_id"]), node[rival_fleet_key]),
        )
        node_market_inputs.append(
            {
                "node_id": node["node_id"],
                "a": node["demand_a"],
                "b": node["demand_b"],
                "rival_fleet": rival_fleet,
                "node_capacity": node["capacity"],
                "maximum_vehicles": max(0.0, node["capacity"] - rival_fleet),
            }
        )

    company_budgets = (
        revision_feedback.get("company_budgets", {})
        if revision_feedback
        else {}
    )
    city_budget = company_budgets.get(
        company,
        observation["city_fleet_cap"] / len(company_agents),
    )
    context = {
        "company": company,
        "observation": observation,
        "run_local_memory": memory,
        "node_market_inputs_for_best_response": node_market_inputs,
        "city_budget_for_best_response": city_budget,
        "revision_feedback": revision_feedback,
    }
    task = Task(
        description=(
            "Plan this tick's deployment using the provided snapshot and memory. "
            "Your first proposal and your rival's first proposal are simultaneous: "
            "do not assume you know the rival's new proposal. Propose exactly one "
            "non-negative vehicle quantity for every node. You MUST call "
            "calculate_city_best_response once, passing the supplied node market "
            "inputs as JSON and the supplied city budget. Use its recommended "
            "quantities as the starting proposal. Stay within the per-node "
            "maximums and city budget, and consider the equity fine and the "
            "750-unit VeloGrid discount rule. If revision feedback is present, "
            "use the rival's provisional allocation and company budget in that "
            "feedback to revise your proposal. "
            "Return only the requested structured FleetProposal.\n\n"
            f"Decision context:\n{json.dumps(context, ensure_ascii=False)}"
        ),
        expected_output=(
            "A FleetProposal for the named company containing one allocation "
            "for every node and a concise rationale."
        ),
        agent=company_agents[company],
        output_pydantic=FleetProposal,
    )
    result = Crew(
        agents=[company_agents[company]],
        tasks=[task],
        process=Process.sequential,
        verbose=False,
        tracing=_tracing_enabled(),
    ).kickoff()
    proposal = _require_structured_output(result, FleetProposal, f"{company} agent")
    if proposal.company != company:
        raise RuntimeError(
            f"{company} agent returned a proposal for {proposal.company}"
        )
    return proposal


def review_regulatory_outcome(audit: dict) -> RegulatorReview:
    """Deterministically verify equity results and fines already applied by the model."""
    threshold = audit["equity_threshold"]
    fine_rate = audit["fine_rate"]
    assessments = []

    for company in ("VeloGrid", "MetroMove"):
        equity_inputs = audit["equity_inputs"][company]
        equity = calculate_equity_metrics(
            equity_inputs["peripheral_fleets"],
            equity_inputs["core_fleets"],
            threshold=threshold,
        )
        reported = audit["companies"][company]
        expected_fine = (
            reported["gross_revenue_eur"] * fine_rate
            if not equity["compliant"]
            else 0.0
        )
        if equity["compliant"] != reported["equity_compliant"]:
            raise RuntimeError(
                f"{company} equity result does not match the deterministic audit"
            )
        if not math.isclose(
            expected_fine,
            reported["fine_eur"],
            rel_tol=1e-9,
            abs_tol=1e-9,
        ):
            raise RuntimeError(
                f"{company} fine does not match the deterministic audit"
            )
        expected_profit = (
            reported["gross_revenue_eur"]
            - reported["operating_cost_eur"]
            - expected_fine
        )
        if not math.isclose(
            expected_profit,
            reported["profit_eur"],
            rel_tol=1e-9,
            abs_tol=1e-9,
        ):
            raise RuntimeError(
                f"{company} profit does not include the verified fine"
            )

        ratio = (
            "undefined"
            if equity["equity_ratio"] is None
            else f"{equity['equity_ratio']:.3f}"
        )
        status = "PASS" if equity["compliant"] else "FAIL"
        assessments.append(
            f"{company}: {status} (peripheral/core ratio {ratio}, "
            f"threshold {threshold:.3f}); fine applied: "
            f"EUR {reported['fine_eur']:.2f} as an expense"
        )

    city_status = (
        "compliant" if audit["city_cap_compliant"] else "over the fleet cap"
    )
    discount_status = (
        "triggered" if audit["velogrid_discount_triggered"] else "not triggered"
    )
    assessments.append(
        f"City fleet cap: {city_status}. "
        f"VeloGrid social discount: {discount_status}."
    )
    return RegulatorReview(assessment=" ".join(assessments))