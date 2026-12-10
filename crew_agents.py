"""crew_agents.py: Token- and rate-limit-efficient 4-Agent Orchestration for Cloud Free Tiers."""
from crewai import Agent, Task, Crew, Process
from llm_config import get_crew_llm, get_max_rpm
from schemas import NetworkStrategy, SDGAuditReport, ExecutiveDeploymentPlan
from tools import (
    solve_network_cournot,
    audit_regulatory_constraints,
    calculate_sdg_equity_ratio,
)

# Cloud LLM configured via .env (LLM_MODEL + LLM_API_KEY)
llm = get_crew_llm(temperature=0.1)

# 1. Market Analyst (no tools; tight max_iter to avoid wasted calls)
analyst = Agent(
    role="Urban Mobility Market Analyst",
    goal="Extract hubs 0-7 with Core/Peripheral label, demand_a, and node_b concisely.",
    backstory="Transport graph analyst. Outputs compact, exact parameter lists with zero fluff.",
    llm=llm,
    allow_delegation=False,
    max_iter=2,
    verbose=False,
)

# 2. Quant Strategist (batch solver = 1 tool call for all 8 hubs instead of 8)
strategist = Agent(
    role="Game-Theoretic Fleet Strategist",
    goal="Call solve_network_cournot ONCE for all 8 hubs and return NetworkStrategy JSON.",
    backstory="Economist. Always calls solve_network_cournot once; never does mental math.",
    tools=[solve_network_cournot],
    llm=llm,
    allow_delegation=False,
    max_iter=3,
    verbose=False,
)

# 3. Adversarial Risk & Regulatory Critic
critic = Agent(
    role="Municipal Regulator and Ethical Auditor",
    goal="Audit cap (<=1400), discount (<=750), and SDG equity (>=0.40) using tools.",
    backstory="Auditor enforcing municipal caps and SDG transit equity concisely.",
    tools=[audit_regulatory_constraints, calculate_sdg_equity_ratio],
    llm=llm,
    allow_delegation=False,
    max_iter=3,
    verbose=False,
)

# 4. Managing Partner
partner = Agent(
    role="Managing Partner Synthesizer",
    goal="Return final hub allocations and a concise board memo (max 150 words).",
    backstory="Executive balancing profit with SDG compliance.",
    llm=llm,
    allow_delegation=False,
    max_iter=2,
    verbose=False,
)


def build_tasks(network_summary: str) -> list[Task]:
    """Builds the 4 sequential tasks with scoped context to minimize prompt tokens."""
    t1 = Task(
        description=(
            f"Extract the 8 hubs from this dossier:\n{network_summary}\n"
            "List hub ID (0-7), Core/Peripheral, demand_a, and node_b. Be concise."
        ),
        expected_output="Compact list of hubs 0-7 with Core/Peripheral, demand_a, and node_b.",
        agent=analyst,
    )

    t2 = Task(
        description=(
            "Call solve_network_cournot ONCE with hub_demands={'0': ..., ..., '7': ...}, "
            "b=0.40, c1=35, c2=45. Return valid NetworkStrategy JSON."
        ),
        expected_output="Valid NetworkStrategy JSON with hub_q1_allocations, hub_q2_allocations, totals, and rationale.",
        agent=strategist,
        context=[t1],
        output_pydantic=NetworkStrategy,
    )

    t3 = Task(
        description=(
            "Call audit_regulatory_constraints(total_q1, total_q2) and "
            "calculate_sdg_equity_ratio(peripheral_fleets, core_fleets). "
            "Return valid SDGAuditReport JSON."
        ),
        expected_output="Valid SDGAuditReport JSON with peripheral_equity_ratio and guardrail_breached.",
        agent=critic,
        context=[t1, t2],
        output_pydantic=SDGAuditReport,
    )

    t4 = Task(
        description=(
            "Review the strategy and SDG audit. "
            "If guardrail_breached is True or total_q1_fleet > 750, adjust final_hub_q1_allocations "
            "so peripheral equity ratio >= 0.40 and total VeloGrid fleet <= 750. "
            "Return valid ExecutiveDeploymentPlan JSON with final_hub_q1_allocations ('0' to '7') and board_memo (max 150 words)."
        ),
        expected_output="Valid ExecutiveDeploymentPlan JSON with final_hub_q1_allocations, sdg_guardrail_applied, and board_memo.",
        agent=partner,
        context=[t2, t3],  # Scoped context: omit t1 to save tokens
        output_pydantic=ExecutiveDeploymentPlan,
    )
    return [t1, t2, t3, t4]


def run_agentic_optimization(network_summary: str):
    """Executes the rate-limited 4-agent loop and returns CrewOutput (with .pydantic ExecutiveDeploymentPlan)."""
    tasks = build_tasks(network_summary)
    crew = Crew(
        agents=[analyst, strategist, critic, partner],
        tasks=tasks,
        process=Process.sequential,
        max_rpm=get_max_rpm(),  # Free-tier rate-limit protection
        cache=True,             # Reuse identical tool results without extra calls
        memory=False,           # Avoid extra embedding/memory LLM calls
        verbose=False,
    )
    return crew.kickoff()
