"""
Generate demo traces by running the sample ReAct agent over canned tasks.

Usage:
    python -m agentjudge.samples.generate_traces

Running this twice will create duplicate runs in the DB (acceptable for demo purposes).
"""
from __future__ import annotations

import warnings

from agentjudge.samples.research_agent import run_agent

TASKS = [
    "What is 15% of 847?",
    "What is the GDP of Germany in 2024?",
    "Calculate compound interest on $10,000 at 5% annual rate for 3 years.",
    "What is the square root of 1764?",
    "Who won the FIFA World Cup in 2022?",
]


def main() -> None:
    total = len(TASKS)
    for i, task in enumerate(TASKS, start=1):
        print(f"[task {i}/{total}] {task}")
        try:
            answer = run_agent(task)
            print(f"  → {answer}")
        except Exception as e:
            warnings.warn(f"Task {i} failed: {e}", stacklevel=1)


if __name__ == "__main__":
    main()
