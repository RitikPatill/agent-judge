"""
End-to-end demo driver — called by record_demo.sh.

Runs the sample agent twice (v1 and v2 with different system prompts),
judges both runs against the default rubric, then prints the check output.

Usage:
    python -m agentjudge.samples.run_demo
"""
from __future__ import annotations

import subprocess
import sys

TASK = "What is 15% of 847?"

V2_SYSTEM_PROMPT = "You are a concise assistant. Never call more than one tool."


def _get_latest_run_id(version: str) -> str:
    from sqlmodel import Session, select

    from agentjudge.database import create_db_and_tables, get_engine
    from agentjudge.models import Run

    create_db_and_tables()
    with Session(get_engine()) as session:
        run = session.exec(
            select(Run)
            .where(Run.agent_version == version)
            .order_by(Run.started_at.desc())
        ).first()
    if run is None:
        raise RuntimeError(f"No runs found for agent_version='{version}'")
    return run.id


def main() -> None:
    from agentjudge.database import create_db_and_tables, get_engine
    from agentjudge.judge import judge_run
    from agentjudge.rubric import _default_rubric_path, load_rubric
    from agentjudge.samples.research_agent import run_agent
    from sqlmodel import Session

    create_db_and_tables()

    print("=== AgentJudge Demo ===\n")

    print(f"[1/4] Running agent v1 — task: {TASK!r}")
    answer_v1 = run_agent(TASK, _agent_version="v1")
    print(f"      v1 answer: {answer_v1}\n")

    print(f"[2/4] Running agent v2 — task: {TASK!r} (concise system prompt)")
    answer_v2 = run_agent(TASK, _agent_version="v2", system_prompt=V2_SYSTEM_PROMPT)
    print(f"      v2 answer: {answer_v2}\n")

    run_id_v1 = _get_latest_run_id("v1")
    run_id_v2 = _get_latest_run_id("v2")
    print(f"[3/4] Judging runs — v1: {run_id_v1}  v2: {run_id_v2}")

    rubric = load_rubric(_default_rubric_path())
    with Session(get_engine()) as session:
        judge_run(run_id=run_id_v1, rubric=rubric, session=session)
    print("      v1 judged.\n")

    with Session(get_engine()) as session:
        judge_run(run_id=run_id_v2, rubric=rubric, session=session)
    print("      v2 judged.\n")

    print("[4/4] Running regression check (--baseline v1 --candidate v2 --min-score 0.7):")
    result = subprocess.run(
        [sys.executable, "-m", "agentjudge", "check", "--baseline", "v1", "--candidate", "v2", "--min-score", "0.7"],
        check=False,
    )
    if result.returncode != 0:
        print("\n(Check exited non-zero — v2 may have regressed. That is fine for a demo.)")

    print("\nDone.")
    print("Launch the dashboard with:  streamlit run agentjudge/dashboard/app.py")


if __name__ == "__main__":
    main()
