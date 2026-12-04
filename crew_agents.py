"""crew_agents.py": 4-Agent Orchestration with SDG guardrail"""
import os
from crewai import Agent, Task, Crew, Process, LLM
from dotenv import load_dotenv
from schemas import NetworkStrategy, SDGAuditReport
from tools import solve_node_cournot, audit_regulatory_constraints, calculate_sdg_equity_ratio

load_dotenv()

# Universal LLM loader
llm = LLM(
    model='gemini/gemini-3.5-flash-lite',
    api_key=os.getenv('GEMINI_API_KEY'),
    temperature=0.1
)

# 1. Market Analyst
analyst = Agent(
    role='Urban Mobility Market Annalyst',
    goal='Synthesize network transit demand and hub attributes',
    backstory='Specialist in urban transport network graphs and localized demand',
    llm=llm, verbose=False
)

# 2. Quant strategist
strategist = Agent(
    role='Game-Theoretic Fleet Strategist',
    goal='Calculate node-level Cournot-Nash fleet deployments using tools',
    backstory='PhD economist. Always uses deterministic mathematical tools; never does mental arithmetic',
    tools=[solve_node_cournot],
    llm=llm, verbose=False
)

# 3. Adversarial Risk & Regulatory Critic
critic = Agent(
    role='Municipal Regulator and Ethical Auditor',
    goal='Audit fleet allocations against municipal caps (1400), social discount (750), and SDG equity ratios',
    backstory='Adversarial auditor protecting municipal transit equity and enforcing city ordinances',
    tools=[audit_regulatory_constraints, calculate_sdg_equity_ratio],
    llm=llm, verbose=False
)


# 4. Managing Partner
partner = Agent(
    role='Manager Partner Synthesizer',
    goal='Deliver final risk-adjusted deployment instructions. Override unconstrained profit if SDG guardrails fail',
    backstory='Executive director balancing commercial returns with ESG/SDG compliance',
    llm=llm, verbose=False
)

def run_agentic_optimization(network_summary: str) -> str:
    """Executes the full agentic loop across all 4 agents"""

    t1 = Task(
        description=f'Analyze transit nodes from this summary:\n{network_summary}',
        expected_output='Summary of core vs peripheral hubs and demand parameters',
        agent=analyst
    )

    t2 = Task(
        description='Call solve_node_cournot for each node (c1=35, c2=45). Compute total fleet and profits',
        expected_output='A structured NetworkStrategy containing allocations per node',
        agent=strategist,
        context=[t1],
        output_pydantic=NetworkStrategy
    )

    t3 = Task(
        description='Call audit_regulatory_constraintts and calculate_sdg_equity_ratio on the proposed strategy',
        expected_output='An SDGAuditReport detailing cap compliance and the peripheral equity ratio',
        agent=critic,
        context=[t1, t2],
        output_pydantic=SDGAuditReport
    )

    t4 = Task(
        description=(
            'Review the quantitative strategy and the SDG'
            'POLICY GUARDRAIL: If guardrail_breached is True, override unconstrained allocation by shifting'
            'units from high-betweenness core nodes to peripheral nodes until equity ratio >= 0.40'
            'emit final executive deployment instructions (max 300 words)'
        ),
        expected_output='Final executive board deployment memo',
        agent=partner,
        context=[t1, t2, t3]
    )

    crew = Crew(
        agents=[analyst, strategist, critic, partner],
        tasks=[t1, t2, t3, t4],
        process=Process.sequential,
        verbose=False
    )

    return crew.kickoff()