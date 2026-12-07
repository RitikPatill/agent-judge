from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

app = typer.Typer(help="AgentJudge — LLM agent evaluation harness")


@app.command()
def check(
    baseline: str = typer.Option(..., "--baseline", help="Baseline agent_version"),
    candidate: str = typer.Option(..., "--candidate", help="Candidate agent_version"),
    min_score: float = typer.Option(
        0.8,
        "--min-score",
        help="Minimum normalized score (0–1). Normalized = weighted_sum / 5.0 for 1-5 rubrics.",
    ),
    rubric: Optional[Path] = typer.Option(None, "--rubric", help="Path to rubric YAML"),
) -> None:
    """CI regression gate: exit 1 if candidate normalized score < --min-score."""
    from sqlmodel import Session

    from agentjudge.dashboard.queries import (
        compute_weighted_score,
        get_criterion_scores,
        get_latest_scored_run_id,
    )
    from agentjudge.database import create_db_and_tables, get_engine
    from agentjudge.rubric import _default_rubric_path, load_rubric

    create_db_and_tables()
    rubric_path = rubric if rubric is not None else _default_rubric_path()
    spec = load_rubric(rubric_path)

    with Session(get_engine()) as session:
        baseline_run_id = get_latest_scored_run_id(session, baseline)
        candidate_run_id = get_latest_scored_run_id(session, candidate)

        if baseline_run_id is None:
            typer.echo(f"ERROR: No scored runs found for baseline version '{baseline}'.", err=True)
            raise typer.Exit(code=1)
        if candidate_run_id is None:
            typer.echo(f"ERROR: No scored runs found for candidate version '{candidate}'.", err=True)
            raise typer.Exit(code=1)

        baseline_criterion = get_criterion_scores(session, baseline_run_id)
        candidate_criterion = get_criterion_scores(session, candidate_run_id)

        from agentjudge.models import Score

        baseline_score_objs = [
            Score(run_id=baseline_run_id, criterion=k, score=v, rationale="", judge_model="")
            for k, v in baseline_criterion.items()
        ]
        candidate_score_objs = [
            Score(run_id=candidate_run_id, criterion=k, score=v, rationale="", judge_model="")
            for k, v in candidate_criterion.items()
        ]

    all_criteria = sorted(set(baseline_criterion) | set(candidate_criterion))

    # Print comparison table
    typer.echo(f"\n{'Criterion':<20} {'Baseline':>8} {'Candidate':>9} {'Delta':>7}  Status")
    typer.echo("-" * 60)
    for criterion in all_criteria:
        b = baseline_criterion.get(criterion, 0.0)
        c = candidate_criterion.get(criterion, 0.0)
        delta = c - b
        status = "REGRESSED" if delta < 0 else "OK"
        typer.echo(f"{criterion:<20} {b:>8.2f} {c:>9.2f} {delta:>+7.2f}  {status}")

    max_score = 5.0 if spec.scale == "1-5" else 1.0
    baseline_weighted = compute_weighted_score(baseline_score_objs, spec)
    candidate_weighted = compute_weighted_score(candidate_score_objs, spec)
    baseline_norm = baseline_weighted / max_score
    candidate_norm = candidate_weighted / max_score

    typer.echo(f"\nBaseline  weighted score: {baseline_norm:.3f} (raw {baseline_weighted:.2f} / {max_score:.1f})")
    typer.echo(f"Candidate weighted score: {candidate_norm:.3f} (raw {candidate_weighted:.2f} / {max_score:.1f})")

    if candidate_norm < min_score:
        typer.echo(f"\nFAILED: candidate score {candidate_norm:.3f} < min-score {min_score}")
        raise typer.Exit(code=1)

    typer.echo("\nPASSED")


@app.command()
def ingest(trace: Path = typer.Argument(..., help="Path to JSON trace file")):
    """Ingest a JSON trace file into the local DB."""
    from agentjudge.database import create_db_and_tables
    from agentjudge.ingest import ingest_trace_file

    create_db_and_tables()
    run = ingest_trace_file(trace)
    typer.echo(f"Ingested run {run.id} ({run.agent_version}) — task: {run.task}")


@app.command()
def judge(
    run_id: str = typer.Argument(..., help="Run ID to evaluate"),
    rubric: Optional[Path] = typer.Option(None, help="Path to rubric YAML (default: bundled default.yaml)"),
    model: str = typer.Option("claude-opus-4-6", help="Judge model"),
):
    """Score a run against a rubric using LLM-as-judge."""
    from sqlmodel import Session

    from agentjudge.database import create_db_and_tables, get_engine
    from agentjudge.judge import judge_run
    from agentjudge.rubric import _default_rubric_path, load_rubric

    create_db_and_tables()
    rubric_path = rubric if rubric is not None else _default_rubric_path()
    spec = load_rubric(rubric_path)

    typer.echo(f"Judging run {run_id} with rubric '{spec.name}' using {model}...")

    with Session(get_engine()) as session:
        scores = judge_run(run_id=run_id, rubric=spec, session=session, model=model)

    # Print result table
    typer.echo(f"\n{'Criterion':<20} {'Weight':>6}  {'Score':>5}  Rationale")
    typer.echo("-" * 80)
    for score in scores:
        criterion = next((c for c in spec.criteria if c.name == score.criterion), None)
        weight = criterion.weight if criterion else 0.0
        rationale_preview = score.rationale[:80].replace("\n", " ")
        typer.echo(f"{score.criterion:<20} {weight:>6.2f}  {score.score:>5.1f}  {rationale_preview}")

    weighted = sum(
        s.score * next((c.weight for c in spec.criteria if c.name == s.criterion), 0.0)
        for s in scores
    )
    max_score = 5.0 if spec.scale == "1-5" else 1.0
    typer.echo(f"\nWeighted score: {weighted:.2f} / {max_score:.1f}")


@app.command()
def dashboard(port: int = typer.Option(8501, help="Streamlit port")) -> None:
    """Launch the Streamlit dashboard."""
    import subprocess
    import sys

    dashboard_path = Path(__file__).parent / "dashboard" / "app.py"
    subprocess.run(
        [sys.executable, "-m", "streamlit", "run", str(dashboard_path), "--server.port", str(port)],
        check=True,
    )


@app.command()
def runs():
    """List all runs in the local DB."""
    from sqlmodel import Session, select

    from agentjudge.database import create_db_and_tables, get_engine
    from agentjudge.models import Run

    create_db_and_tables()
    with Session(get_engine()) as session:
        all_runs = list(session.exec(select(Run)).all())

    if not all_runs:
        typer.echo("No runs found.")
        return
    for r in all_runs:
        typer.echo(f"{r.id}  {r.agent_version:<12}  {r.status:<10}  {r.task}")
