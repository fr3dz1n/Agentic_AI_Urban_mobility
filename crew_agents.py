"""CrewAI agents for the two operators and the city regulator."""
import json
import math
import os

from crewai import Agent, Crew, LLM, Process, Task

from schemas import CompanyName, FleetProposal, RegulatorReview
from simulation import OPERATING_COSTS
from tools import (
    audit_regulatory_constraints,
    calculate_sdg_equity_ratio,
    solve_network_cournot,
)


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
        tools=[solve_network_cournot],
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

    hub_demands = {
        str(node["node_id"]): node["demand_a"]
        for node in observation["nodes"]
    }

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
        "hub_demands": hub_demands,
        "b": 0.40,
        "c1": 35.0 if company == "VeloGrid" else 45.0,
        "c2": 45.0 if company == "VeloGrid" else 35.0,
        "company_budget": city_budget,
        "revision_feedback": revision_feedback,
    }
    task = Task(
        description=(
            "Plan this tick's deployment using the provided snapshot and memory. "
            "Your first proposal and your rival's first proposal are simultaneous: "
            "do not assume you know the rival's new proposal. Propose exactly one "
            "non-negative vehicle quantity for every node. You MUST call "
            "solve_network_cournot exactly once with arguments encoded as a "
            "valid JSON object. Do not use Python dictionary syntax or "
            "single-quoted keys. The hub_demands value must be an object "
            "containing double-quoted string keys and numeric values, for example "
            '{"hub_demands":{"0":155,"1":145},"b":0.40,"c1":35.0,"c2":45.0}. '
            "Use the exact hub_demands, b, c1, and c2 values supplied in the "
            "Decision context below. For VeloGrid use hub_q1_allocations; "
            "for MetroMove use hub_q2_allocations as the "
            "starting proposal. Stay within node capacities and the city budget, "
            "and consider the equity fine and the 750-unit VeloGrid discount rule. "
            "If revision feedback is present, "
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
        equity = calculate_sdg_equity_ratio.run(
            peripheral_fleets=equity_inputs["peripheral_fleets"],
            core_fleets=equity_inputs["core_fleets"],
        )
        reported = audit["companies"][company]
        core_fleet = sum(equity_inputs["core_fleets"])
        peripheral_fleet = sum(equity_inputs["peripheral_fleets"])
        exact_ratio = (
            None
            if core_fleet == 0
            else peripheral_fleet / core_fleet
        )
        equity_compliant = (
            peripheral_fleet > 0
            if core_fleet == 0
            else exact_ratio >= threshold
        )
        expected_fine = (
            reported["gross_revenue_eur"] * fine_rate
            if not equity_compliant
            else 0.0
        )
        if equity_compliant != reported["equity_compliant"]:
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
            if exact_ratio is None
            else f"{exact_ratio:.3f}"
        )
        status = "PASS" if equity_compliant else "FAIL"
        assessments.append(
            f"{company}: {status} (peripheral/core ratio {ratio}, "
            f"threshold {threshold:.3f}); fine applied: "
            f"EUR {reported['fine_eur']:.2f} as an expense"
        )

    regulatory_audit = audit_regulatory_constraints.run(
        total_q1=audit["company_totals"]["VeloGrid"],
        total_q2=audit["company_totals"]["MetroMove"],
        municipal_cap=int(audit["city_fleet_cap"]),
        discount_threshold=int(audit["discount_threshold"]),
    )
    city_status = (
        "compliant"
        if not regulatory_audit["cap_violated"]
        else "over the fleet cap"
    )
    discount_status = (
        "triggered"
        if regulatory_audit["social_discount_triggered"]
        else "not triggered"
    )
    assessments.append(
        f"City fleet cap: {city_status}. "
        f"VeloGrid social discount: {discount_status}."
    )
    return RegulatorReview(assessment=" ".join(assessments))