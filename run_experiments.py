"""
run_experiments.py: Full Experimental Suite & Visualization Pipeline (Cloud Free-Tier Edition)
- Pre-flight .env cloud API key & rate-limit check
- Multi-period simulation (T=15 ticks) with Profit, Consumer Surplus & Equity tracking
- Topology Sensitivity Sweep (small_world vs radial_star)
- Coupled Mesa + CrewAI Strategic Rebalancing Checkpoint (with chat logs)
- N=3 Agentic Optimization Consistency Protocol with free-tier cooldowns
"""
import os
import time
import matplotlib.pyplot as plt
from dotenv import load_dotenv
from simulation import UrbanMobilityModel
from llm_config import get_max_rpm
from agent_logger import run_logged_optimization

load_dotenv(override=True)


def verify_llm_config() -> bool:
    """Quick pre-flight check so we fail fast if .env is missing LLM_MODEL or LLM_API_KEY."""
    model = os.getenv("LLM_MODEL", "").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    max_rpm = get_max_rpm()
    cooldown = int(os.getenv("TRIAL_COOLDOWN_SEC", "15"))

    if not model:
        print("[ERROR] LLM_MODEL is not set in .env.")
        return False
    if not api_key or "paste-your" in api_key.lower():
        print("[ERROR] LLM_API_KEY is missing or still a placeholder in .env.")
        return False

    print(f"[OK] Cloud LLM configured: model={model} | max_rpm={max_rpm} | cooldown={cooldown}s")
    return True


def run_topology_comparison(ticks: int = 15):
    """Simulates market dynamics on Small-World vs. Radial/Star graphs."""
    print("=" * 60)
    print(f"1. RUNNING TOPOLOGY SENSITIVITY SWEEP (T={ticks} ticks)")
    print("=" * 60)

    print("-> Running Small-World (Watts-Strogatz) simulation...")
    model_sw = UrbanMobilityModel(topology_type="small_world", seed=42)
    for _ in range(ticks):
        model_sw.step()
    df_sw = model_sw.datacollector.get_model_vars_dataframe()

    print("-> Running Radial/Star simulation...")
    model_star = UrbanMobilityModel(topology_type="radial_star", seed=42)
    for _ in range(ticks):
        model_star.step()
    df_star = model_star.datacollector.get_model_vars_dataframe()

    print("\nFINAL TICK SUMMARY:")
    for label, df in [("Small-World", df_sw), ("Radial/Star", df_star)]:
        last = df.iloc[-1]
        print(
            f"  {label:12s} | VG Profit: {last['Total_Profit_VG']:8.1f} EUR | "
            f"Consumer Surplus: {last['Total_Consumer_Surplus']:8.1f} EUR | "
            f"Coverage: {last['Service_Coverage']*100:5.1f}% | "
            f"Equity Ratio: {last['Peripheral_Equity_Ratio']:.3f}"
        )

    print("\n-> Generating comparison plots (3x2 grid)...")
    fig, axes = plt.subplots(3, 2, figsize=(14, 14))
    fig.suptitle(
        "Urban Micro-Mobility Simulation: Small-World vs. Radial Topologies",
        fontsize=16,
    )

    axes[0, 0].plot(df_sw.index, df_sw["Total_VeloGrid_Fleet"], label="Small-World", color="#1f77b4", lw=2)
    axes[0, 0].plot(df_star.index, df_star["Total_VeloGrid_Fleet"], label="Radial/Star", color="#ff7f0e", lw=2, linestyle="--")
    axes[0, 0].set_title("VeloGrid Fleet Dynamics Over Time")
    axes[0, 0].set_ylabel("Total Units Deployed")
    axes[0, 0].grid(True, alpha=0.3)
    axes[0, 0].legend()

    axes[0, 1].plot(df_sw.index, df_sw["Average_Price"], label="Small-World", color="#2ca02c", lw=2)
    axes[0, 1].plot(df_star.index, df_star["Average_Price"], label="Radial/Star", color="#d62728", lw=2, linestyle="--")
    axes[0, 1].set_title("Average Fare / Price Trajectory (EUR)")
    axes[0, 1].set_ylabel("Price (EUR)")
    axes[0, 1].grid(True, alpha=0.3)
    axes[0, 1].legend()

    axes[1, 0].plot(df_sw.index, df_sw["Mean_Satisfaction_VG"], label="Small-World", color="#9467bd", lw=2)
    axes[1, 0].plot(df_star.index, df_star["Mean_Satisfaction_VG"], label="Radial/Star", color="#8c564b", lw=2, linestyle="--")
    axes[1, 0].set_title("Commuter Brand Satisfaction (VeloGrid)")
    axes[1, 0].set_ylabel("Satisfaction Index (0.0 to 1.0)")
    axes[1, 0].grid(True, alpha=0.3)
    axes[1, 0].legend()

    axes[1, 1].plot(df_sw.index, df_sw["Total_Stockouts"], label="Small-World", color="#e377c2", lw=2)
    axes[1, 1].plot(df_star.index, df_star["Total_Stockouts"], label="Radial/Star", color="#7f7f7f", lw=2, linestyle="--")
    axes[1, 1].set_title("Cumulative Stockout Friction Events")
    axes[1, 1].set_ylabel("Total Stockout Events")
    axes[1, 1].grid(True, alpha=0.3)
    axes[1, 1].legend()

    axes[2, 0].plot(df_sw.index, df_sw["Total_Profit_VG"], label="Small-World", color="#17becf", lw=2)
    axes[2, 0].plot(df_star.index, df_star["Total_Profit_VG"], label="Radial/Star", color="#bcbd22", lw=2, linestyle="--")
    axes[2, 0].set_title("VeloGrid Total Profit Trajectory (EUR)")
    axes[2, 0].set_xlabel("Simulation Round (Tick)")
    axes[2, 0].set_ylabel("Profit (EUR)")
    axes[2, 0].grid(True, alpha=0.3)
    axes[2, 0].legend()

    axes[2, 1].plot(df_sw.index, df_sw["Total_Consumer_Surplus"], label="Small-World CS", color="#1f77b4", lw=2)
    axes[2, 1].plot(df_star.index, df_star["Total_Consumer_Surplus"], label="Radial/Star CS", color="#ff7f0e", lw=2, linestyle="--")
    axes[2, 1].set_title("Total Consumer Surplus (EUR)")
    axes[2, 1].set_xlabel("Simulation Round (Tick)")
    axes[2, 1].set_ylabel("Consumer Surplus (EUR)")
    axes[2, 1].grid(True, alpha=0.3)
    axes[2, 1].legend()

    plt.tight_layout(rect=[0, 0.03, 1, 0.96])
    output_path = "experiment_results.png"
    plt.savefig(output_path, dpi=300)
    print(f"Plots saved successfully to: {output_path}\n")


def run_coupled_agentic_simulation(topology_type: str = "radial_star", checkpoint_tick: int = 8, total_ticks: int = 15):
    """Runs Mesa, invokes the 4-Agent Crew at checkpoint_tick, logs chats, and applies the SDG rebalance."""
    print("=" * 60)
    print(f"2. COUPLED MESA + CREWAI REBALANCE ({topology_type}, checkpoint tick={checkpoint_tick})")
    print("=" * 60)

    model = UrbanMobilityModel(topology_type=topology_type, seed=42)
    for _ in range(checkpoint_tick):
        model.step()

    pre_equity = model.datacollector.get_model_vars_dataframe().iloc[-1]["Peripheral_Equity_Ratio"]
    dossier = model.get_network_dossier()
    print(f"-> Tick {checkpoint_tick} Pre-Rebalance Equity Ratio: {pre_equity:.3f}")
    print(f"-> Invoking 4-Agent Crew ({os.getenv('LLM_MODEL')}) on live Mesa state...")

    result, _, _ = run_logged_optimization(dossier, run_name=f"coupled_{topology_type}_tick{checkpoint_tick}")
    plan = result.pydantic
    if plan and plan.final_hub_q1_allocations:
        alloc_map = {
            int(k): float(v)
            for k, v in plan.final_hub_q1_allocations.items()
            if str(k).isdigit()
        }
        model.apply_agentic_rebalance(alloc_map)
        print(f"-> Applied CrewAI rebalance (SDG guardrail applied={plan.sdg_guardrail_applied}): {alloc_map}")
    else:
        print("-> Warning: Crew did not return structured ExecutiveDeploymentPlan; skipping rebalance.")

    for _ in range(total_ticks - checkpoint_tick):
        model.step()

    post_df = model.datacollector.get_model_vars_dataframe()
    post_equity = post_df.iloc[-1]["Peripheral_Equity_Ratio"]
    print(f"-> Tick {total_ticks} Post-Rebalance Equity Ratio: {post_equity:.3f}\n")


def run_consistency_trials(trials: int | None = None, cooldown_sec: int | None = None):
    """Executes N agentic workflow consistency runs with free-tier cooldown pauses."""
    if trials is None:
        trials = int(os.getenv("CONSISTENCY_TRIALS", "3"))
    if cooldown_sec is None:
        cooldown_sec = int(os.getenv("TRIAL_COOLDOWN_SEC", "15"))

    print("=" * 60)
    print(f"3. RUNNING AGENTIC CONSISTENCY PROTOCOL (N={trials} runs, cooldown={cooldown_sec}s)")
    print("=" * 60)
    sample_network_state = (
        "NETWORK DOSSIER:\n"
        "- Hub 0 (Core): Betweenness=0.45, Capacity=250, demand_a=155 EUR, node_b=0.40\n"
        "- Hub 1 (Core): Betweenness=0.35, Capacity=250, demand_a=145 EUR, node_b=0.40\n"
        "- Hub 2 to Hub 7 (Peripheral): Betweenness<=0.08, Capacity=150, demand_a=122 EUR, node_b=0.40\n"
        "GOVERNANCE & SDG TARGET: Maintain Peripheral Equity Ratio >= 0.40, total fleet <= 1400, and VeloGrid fleet <= 750."
    )

    results = []
    for i in range(1, trials + 1):
        print(f"\n[Trial #{i}/{trials}] Invoking 4-Agent Crew ({os.getenv('LLM_MODEL')})...")
        try:
            output, _, _ = run_logged_optimization(sample_network_state, run_name=f"consistency_trial_{i}")
            pydantic_ok = output.pydantic is not None
            preview = (
                output.pydantic.board_memo[:160].replace("\n", " ")
                if pydantic_ok
                else str(output).strip()[:160].replace("\n", " ")
            )
            results.append({"trial": i, "status": "SUCCESS", "pydantic_valid": pydantic_ok})
            print(f"Trial #{i} SUCCESS (Pydantic valid={pydantic_ok}). Excerpt: {preview}...")
        except Exception as e:
            results.append({"trial": i, "status": "FAILED", "pydantic_valid": False, "error": str(e)})
            print(f"Trial #{i} FAILED with error: {e}")

        if i < trials and cooldown_sec > 0:
            print(f"-> Cooling down {cooldown_sec}s to respect cloud free-tier RPM limits...")
            time.sleep(cooldown_sec)

    print("\nCONSISTENCY SUMMARY:")
    for r in results:
        print(f"  Trial {r['trial']}: {r['status']} | Pydantic Valid: {r['pydantic_valid']}")


if __name__ == "__main__":
    run_topology_comparison(ticks=15)
    if verify_llm_config():
        cooldown = int(os.getenv("TRIAL_COOLDOWN_SEC", "15"))
        run_coupled_agentic_simulation(topology_type="radial_star", checkpoint_tick=8, total_ticks=15)
        if cooldown > 0:
            print(f"-> Cooling down {cooldown}s before consistency trials...")
            time.sleep(cooldown)
        run_consistency_trials()
    print("\nAll experiments finished. Check ./logs/ for full agent chat transcripts!")
