from __future__ import annotations

from pathlib import Path

import typer

app = typer.Typer(help="AgentJudge — LLM agent evaluation harness")


@app.command()
def ingest(trace: Path = typer.Argument(..., help="Path to JSON trace file")):
    """Ingest a JSON trace file into the local DB."""
    from agentjudge.database import create_db_and_tables
    from agentjudge.ingest import ingest_trace_file

    create_db_and_tables()
    run = ingest_trace_file(trace)
    typer.echo(f"Ingested run {run.id} ({run.agent_version}) — task: {run.task}")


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
