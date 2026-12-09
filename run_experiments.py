"""
run_expirements.py: Full Experimental Suite & Visualization Pipeline
- Multi-period simulation (T=15 ticks)
- Topology Sensitivity Sweep (small world vs radial star)
- N=3 Agentic Optimization Runs per topology
- Automotic Plot Generation
"""
import os
import matplotlib.pyplot as plt
from simulation import UrbanMobilityModel
from crew_agents import run_agentic_optimization

def run_topology_comparison(ticks: int = 15):
    """"Simulates market dynamics on Small-World vs. Radial/Star graphs"""
    print("=" * 60) 
    print("1. RUNNING TOPOLOGY SENSITIVITY SWEEP (T=15 ticks)") 
    print("=" * 60)

    # 1. Run Small-World Topology 
    print("-> Running Small-World (Watts-Strogatz) simulation...") 
    model_sw = UrbanMobilityModel(topology_type="small_world", seed=42) 
    for _ in range(ticks): 
        model_sw.step() 
    df_sw = model_sw.datacollector.get_model_vars_dataframe()

    # 2. Run Radial/Star Topology 
    print("-> Running Radial/Star simulation...") 
    model_star = UrbanMobilityModel(topology_type="radial_star", seed=42) 
    for _ in range(ticks): 
        model_star.step() 
    df_star = model_star.datacollector.get_model_vars_dataframe()

    # 3. Generate Comparative Figures (2x2 Grid) 
    print("-> Generating comparison plots...") 
    fig, axes = plt.subplots(2, 2, figsize=(14, 10)) 
    fig.suptitle("Urban Micro-Mobility Simulation: Small-World vs. Radial Topologies", fontsize=16)

    # Plot [0, 0]: Total VeloGrid Fleet Evolution 
    axes[0, 0].plot(df_sw.index, df_sw["Total_VeloGrid_Fleet"], label="Small-World", color="#1f77b4", lw=2) 
    axes[0, 0].plot(df_star.index, df_star["Total_VeloGrid_Fleet"], label="Radial/Star", color="#ff7f0e", lw=2, linestyle="--") 
    axes[0, 0].set_title("VeloGrid Fleet Dynamics Over Time") 
    axes[0, 0].set_xlabel("Simulation Round (Tick)") 
    axes[0, 0].set_ylabel("Total Units Deployed") 
    axes[0, 0].grid(True, alpha=0.3) 
    axes[0, 0].legend()

    # Plot [0, 1]: Average Market Price (EUR) 
    axes[0, 1].plot(df_sw.index, df_sw["Average_Price"], label="Small-World", color="#2ca02c", lw=2) 
    axes[0, 1].plot(df_star.index, df_star["Average_Price"], label="Radial/Star", color="#d62728", lw=2, linestyle="--") 
    axes[0, 1].set_title("Average Fare / Price Trajectory (EUR)") 
    axes[0, 1].set_xlabel("Simulation Round (Tick)") 
    axes[0, 1].set_ylabel("Price (EUR)") 
    axes[0, 1].grid(True, alpha=0.3) 
    axes[0, 1].legend()

    # Plot [1, 0]: Commuter Satisfaction (Contagion Effect) 
    axes[1, 0].plot(df_sw.index, df_sw["Mean_Satisfaction_VG"], label="Small-World", color="#9467bd", lw=2) 
    axes[1, 0].plot(df_star.index, df_star["Mean_Satisfaction_VG"], label="Radial/Star", color="#8c564b", lw=2, linestyle="--") 
    axes[1, 0].set_title("Commuter Brand Satisfaction (VeloGrid)") 
    axes[1, 0].set_xlabel("Simulation Round (Tick)") 
    axes[1, 0].set_ylabel("Satisfaction Index (0.0 to 1.0)") 
    axes[1, 0].grid(True, alpha=0.3) 
    axes[1, 0].legend()

    # Plot [1, 1]: Cumulative Stockout Events 
    axes[1, 1].plot(df_sw.index, df_sw["Total_Stockouts"], label="Small-World", color="#e377c2", lw=2) 
    axes[1, 1].plot(df_star.index, df_star["Total_Stockouts"], label="Radial/Star", color="#7f7f7f", lw=2, linestyle="--") 
    axes[1, 1].set_title("Cumulative Stockout Friction Events") 
    axes[1, 1].set_xlabel("Simulation Round (Tick)") 
    axes[1, 1].set_ylabel("Total Stockout Events") 
    axes[1, 1].grid(True, alpha=0.3) 
    axes[1, 1].legend()

    plt.tight_layout(rect=[0, 0.03, 1, 0.95]) 
    output_path = "experiment_results.png" 
    plt.savefig(output_path, dpi=300) 
    print(f"Plots saved successfully to: {output_path}\n")

def run_consistency_trials(trials: int = 3):
    """Executes N=3 agentic workflow consistency runs with local Gemma.""" 
    print("=" * 60) 
    print(f"2. RUNNING AGENTIC CONSISTENCY PROTOCOL (N={trials} runs)") 
    print("=" * 60) 
    sample_network_state = ( 
        "NETWORK DOSSIER:\n"
        "- Hub 0: Betweenness=0.45, Capacity=250, a=155 EUR, b=0.05 (Core)\n"
        "- Hub 1: Betweenness=0.35, Capacity=250, a=145 EUR, b=0.05 (Core)\n"
        "- Hub 2 to Hub 7: Betweenness&lt;=0.08, Capacity=150, a=122 EUR, b=0.05 (Peripheral)\n"
        "GOVERNANCE &amp; SDG TARGET: Maintain Peripheral Equity Ratio >= 0.40 and obey 750 fleet cap." 
        )
        
    results = [] 
    for i in range(1, trials + 1): 
        print(f"\n[Trial #{i}/{trials}] Invoking 4-Agent Crew with local Gemma...") 
        try: 
            output = run_agentic_optimization(sample_network_state) 
            preview = str(output).strip()[:180].replace("\n", " ") 
            results.append({"trial": i, "status": "SUCCESS", "preview": preview}) 
            print(f"Trial #{i} SUCCESS. Output excerpt: {preview}...") 
        except Exception as e: 
            results.append({"trial": i, "status": "FAILED", "error": str(e)}) 
            print(f"Trial #{i} FAILED with error: {e}")

    print("\nCONSISTENCY SUMMARY:") 
    for r in results: 
        print(f" Trial {r['trial']}: {r['status']}")

if __name__ == "__main__":
    run_topology_comparison(ticks=15)
    run_consistency_trials(trials=3)
    print("\nAll experiments finished. You are ready to analyze the data for your report!")