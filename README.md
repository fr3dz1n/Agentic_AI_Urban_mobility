# Urban Mobility Agentic Simulation

## Run the integrated experiments

From the repository directory, run:

```bash
uv run python run_experiments.py
```

This runs VeloGrid and MetroMove's LLM agents on every tick for both network
topologies. Both companies decide from the same pre-tick state, then Mesa
calculates prices and outcomes and a deterministic Python regulator verifies
equity compliance and fines. The default 10 ticks across two topologies require
40 LLM company-agent runs, plus two additional runs per proposal revision.

For a quicker check with one tick per topology:

```bash
uv run python run_experiments.py --ticks 1
```

The agents use the local Ollama server at `http://localhost:11434` and the
`gemma4:e2b` model. Adjust the equity-fine percentage with `--fine-rate`; for
example, `--fine-rate 0.02` applies a 2% fine to a company that misses its
individual equity target.

The initial market model is Cournot-style: each node has an inverse-demand
price based on the combined fleet, and deployed vehicles are treated as vehicles
served for that tick. It does not yet simulate individual riders choosing
between operators.

Python calculates the binding limits, discount, equity status, and exact fine.
The regulator deterministically rechecks each company's peripheral-to-core
ratio and confirms the fine was applied to profit; it does not use an LLM.

## Generated results

The script creates or updates `results/agentic_competition/` by default, keeping
the earlier standalone experiment files in `results/` untouched. Use
`--output-dir` to choose another location.

- `simulation_metrics.csv`: one row per hub and tick for both network
  topologies, including each company's fleet at that hub, its market price,
  and the per-tick fleet, revenue, cost, profit, equity, and fine metrics.
- `agent_decisions.json`: each company's structured allocation and rationale,
  each hub's resulting fleet and price, market outcomes, the deterministic
  regulatory audit and the deterministic regulator assessment for every tick.
- `experiment_comparison.png`: comparison charts for company fleet sizes,
  prices, profits, equity ratios, fines, and stockouts.
- `small_world_network.png` and `radial_star_network.png`: labeled network
  diagrams, with core and peripheral hubs distinguished by color.
- `social_network_analysis.ipynb`: builds weighted hub-to-hub social networks
  from the saved per-hub results and compares the topologies.

Agent memory uses the previous five rounds within a simulation and resets
between topologies/runs. This is in-context adaptation from experience, not
fine-tuning the LLM's model weights.

## CrewAI trace sharing

CrewAI AMP tracing is off by default for this experiment, so the first run
doesn't pause for a trace-sharing prompt. Enable it only if you intend to share
agent activity with CrewAI AMP:

```bash
CREWAI_TRACING_ENABLED=true uv run python run_experiments.py --ticks 1
```

## Token-count warning

CrewAI may log that it is approximating the input token count for `gemma4:e2b`.
This means it estimates tokens from text length because it cannot use that
model's native tokenizer. It is a warning about token accounting, not an
indication that the request or experiment failed.