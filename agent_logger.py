"""agent_logger.py: Captures and stores full CrewAI agent chat transcripts, tool calls, and task outputs.

Usage:
  1. Standalone run (uses sample network dossier and saves logs to ./logs/):
       uv run agent_logger.py

  2. Import in run_experiments.py or notebooks:
       from agent_logger import run_logged_optimization
       result, json_log, md_log = run_logged_optimization(dossier, run_name="checkpoint_tick8")
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from crewai import Crew, Process

from crew_agents import analyst, build_tasks, critic, partner, strategist
from llm_config import get_max_rpm


class AgentChatLogger:
    """Records every agent reasoning step, tool call, observation, and task handoff."""

    def __init__(self, run_name: str = "crew_run", log_dir: str = "logs") -> None:
        self.run_name = run_name
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.started_at = datetime.now()
        self.start_perf = time.perf_counter()
        self.model = os.getenv("LLM_MODEL", "gemini/gemini-2.5-flash-lite")
        self.input_dossier: str = ""
        self.events: list[dict[str, Any]] = []
        self.task_outputs: list[dict[str, Any]] = []
        self.error: str | None = None

    def _safe_str(self, value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, (dict, list)):
            try:
                return json.dumps(value, indent=2, ensure_ascii=False, default=str)
            except Exception:
                return str(value)
        return str(value)

    def on_step(self, step_output: Any) -> None:
        """CrewAI step_callback: captures thoughts, tool calls, tool results, and agent finishes."""
        ts = datetime.now().isoformat(timespec="seconds")
        event: dict[str, Any] = {
            "timestamp": ts,
            "type": type(step_output).__name__,
        }

        if hasattr(step_output, "thought") and getattr(step_output, "thought"):
            event["thought"] = self._safe_str(getattr(step_output, "thought"))
        if hasattr(step_output, "tool") and getattr(step_output, "tool"):
            event["tool"] = self._safe_str(getattr(step_output, "tool"))
        if hasattr(step_output, "tool_input") and getattr(step_output, "tool_input") is not None:
            event["tool_input"] = self._safe_str(getattr(step_output, "tool_input"))
        if hasattr(step_output, "result") and getattr(step_output, "result") is not None:
            event["tool_result"] = self._safe_str(getattr(step_output, "result"))
        if hasattr(step_output, "output") and getattr(step_output, "output") is not None:
            event["output"] = self._safe_str(getattr(step_output, "output"))
        if hasattr(step_output, "text") and getattr(step_output, "text"):
            event["text"] = self._safe_str(getattr(step_output, "text"))

        if len(event) == 2:
            event["raw"] = self._safe_str(step_output)

        self.events.append(event)

    def on_task(self, task_output: Any) -> None:
        """CrewAI task_callback: captures each agent's final task handoff (raw + Pydantic JSON)."""
        ts = datetime.now().isoformat(timespec="seconds")
        agent_role = getattr(task_output, "agent", "Unknown Agent")
        description = getattr(task_output, "description", "")
        raw_text = getattr(task_output, "raw", str(task_output))
        pydantic_obj = getattr(task_output, "pydantic", None)
        pydantic_data = pydantic_obj.model_dump() if pydantic_obj is not None else None

        record = {
            "timestamp": ts,
            "agent": str(agent_role),
            "task_description": str(description),
            "raw_output": str(raw_text),
            "pydantic_output": pydantic_data,
        }
        self.task_outputs.append(record)
        self.events.append(
            {
                "timestamp": ts,
                "type": "TaskCompleted",
                "agent": str(agent_role),
                "output": str(raw_text),
                "pydantic_output": pydantic_data,
            }
        )

    def save(self) -> tuple[Path, Path]:
        """Writes both a structured JSON log and a human-readable Markdown chat transcript."""
        duration_sec = round(time.perf_counter() - self.start_perf, 2)
        stamp = self.started_at.strftime("%Y%m%d_%H%M%S")
        safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in self.run_name)

        json_path = self.log_dir / f"{stamp}_{safe_name}.json"
        md_path = self.log_dir / f"{stamp}_{safe_name}_chat.md"

        payload = {
            "run_name": self.run_name,
            "model": self.model,
            "started_at": self.started_at.isoformat(timespec="seconds"),
            "duration_seconds": duration_sec,
            "error": self.error,
            "input_dossier": self.input_dossier,
            "events": self.events,
            "task_outputs": self.task_outputs,
        }
        json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

        lines = [
            f"# Agent Chat Log — {self.run_name}",
            f"- **Timestamp:** {self.started_at.isoformat(timespec='seconds')}",
            f"- **Model:** `{self.model}`",
            f"- **Duration:** {duration_sec}s",
            f"- **Status:** {'FAILED: ' + self.error if self.error else 'SUCCESS'}",
            "",
            "## Input Network Dossier",
            "```text",
            self.input_dossier.strip(),
            "```",
            "",
            "## Agent Conversation & Tool Trace",
        ]

        if not self.events:
            lines.append("_No step or task events were captured._")
        else:
            for idx, ev in enumerate(self.events, start=1):
                ev_type = ev.get("type", "Event")
                ts = ev.get("timestamp", "")
                if ev_type == "TaskCompleted":
                    lines.append(f"### [{idx}] {ev.get('agent', 'Agent')} — Task Handoff ({ts})")
                    lines.append(ev.get("output", "").strip())
                    if ev.get("pydantic_output"):
                        lines.append("")
                        lines.append("**Validated Pydantic JSON:**")
                        lines.append("```json")
                        lines.append(json.dumps(ev["pydantic_output"], indent=2, ensure_ascii=False))
                        lines.append("```")
                    lines.append("")
                else:
                    lines.append(f"#### [{idx}] {ev_type} ({ts})")
                    if ev.get("thought"):
                        lines.append(f"**Thought:** {ev['thought']}")
                    if ev.get("tool"):
                        lines.append(f"**Tool Call:** `{ev['tool']}`")
                    if ev.get("tool_input"):
                        lines.append(f"**Tool Input:**\n```text\n{ev['tool_input']}\n```")
                    if ev.get("tool_result"):
                        lines.append(f"**Observation:**\n```text\n{ev['tool_result']}\n```")
                    if ev.get("output"):
                        lines.append(f"**Agent Output:**\n{ev['output']}")
                    if ev.get("text"):
                        lines.append(f"**Text:**\n{ev['text']}")
                    if ev.get("raw"):
                        lines.append(f"```text\n{ev['raw']}\n```")
                    lines.append("")

        md_path.write_text("\n".join(lines), encoding="utf-8")
        return json_path, md_path


def run_logged_optimization(
    network_summary: str,
    run_name: str = "crew_run",
    log_dir: str = "logs",
    verbose: bool = False,
):
    """Runs the rate-limited 4-agent CrewAI pipeline and persists all agent chats/tool calls to disk."""
    logger = AgentChatLogger(run_name=run_name, log_dir=log_dir)
    logger.input_dossier = network_summary

    crew = Crew(
        agents=[analyst, strategist, critic, partner],
        tasks=build_tasks(network_summary),
        process=Process.sequential,
        max_rpm=get_max_rpm(),
        cache=True,
        memory=False,
        step_callback=logger.on_step,
        task_callback=logger.on_task,
        verbose=verbose,
    )

    result = None
    try:
        result = crew.kickoff()
    except Exception as exc:
        logger.error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        json_path, md_path = logger.save()
        print(f"[LOG SAVED] JSON transcript: {json_path}")
        print(f"[LOG SAVED] Chat transcript: {md_path}")

    return result, json_path, md_path


if __name__ == "__main__":
    sample_dossier = (
        "NETWORK DOSSIER:\n"
        "- Hub 0 (Core): Betweenness=0.45, Capacity=250, demand_a=155 EUR, node_b=0.40\n"
        "- Hub 1 (Core): Betweenness=0.35, Capacity=250, demand_a=145 EUR, node_b=0.40\n"
        "- Hub 2 to Hub 7 (Peripheral): Betweenness<=0.08, Capacity=150, demand_a=122 EUR, node_b=0.40\n"
        "GOVERNANCE & SDG TARGET: Maintain Peripheral Equity Ratio >= 0.40, total fleet <= 1400, and VeloGrid fleet <= 750."
    )
    run_logged_optimization(sample_dossier, run_name="sample_test", verbose=False)
