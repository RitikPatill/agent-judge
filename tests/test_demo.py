from __future__ import annotations

import os
from datetime import datetime, timedelta

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine
from typer.testing import CliRunner

from agentjudge.cli import app
from agentjudge.models import Run, Score


# ---------------------------------------------------------------------------
# Helpers (mirror test_check.py pattern)
# ---------------------------------------------------------------------------


def _in_memory_session() -> Session:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    return Session(engine)


def _add_scored_run(
    session: Session,
    version: str,
    scores: dict[str, float],
    started_offset_seconds: int = 0,
) -> Run:
    run = Run(
        agent_version=version,
        task="What is 15% of 847?",
        status="complete",
        started_at=datetime.utcnow() + timedelta(seconds=started_offset_seconds),
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    for criterion, score_val in scores.items():
        s = Score(
            run_id=run.id,
            step_id=None,
            criterion=criterion,
            score=score_val,
            rationale="ok",
            judge_model="test",
        )
        session.add(s)
    session.commit()
    return run


runner = CliRunner()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_check_passes_with_seeded_data(monkeypatch):
    """Seeds v1/v2 with moderate scores; check --min-score 0.5 should pass."""
    monkeypatch.setenv("AGENTJUDGE_DB", "sqlite://")

    from agentjudge.database import _make_engine

    _make_engine.cache_clear()
    from agentjudge.database import create_db_and_tables, get_engine

    create_db_and_tables()

    with Session(get_engine()) as session:
        _add_scored_run(
            session,
            "v1",
            {"correctness": 4.0, "tool_selection": 3.0, "efficiency": 4.0, "faithfulness": 4.0},
        )
        _add_scored_run(
            session,
            "v2",
            {"correctness": 3.0, "tool_selection": 3.0, "efficiency": 3.0, "faithfulness": 3.0},
        )

    result = runner.invoke(
        app, ["check", "--baseline", "v1", "--candidate", "v2", "--min-score", "0.5"]
    )
    assert result.exit_code == 0, result.output
    assert "PASSED" in result.output

    _make_engine.cache_clear()


def test_check_regression_detected(monkeypatch):
    """Seeds v2 with very low scores; check --min-score 0.8 should fail with REGRESSED."""
    monkeypatch.setenv("AGENTJUDGE_DB", "sqlite://")

    from agentjudge.database import _make_engine

    _make_engine.cache_clear()
    from agentjudge.database import create_db_and_tables, get_engine

    create_db_and_tables()

    with Session(get_engine()) as session:
        _add_scored_run(
            session,
            "v1",
            {"correctness": 5.0, "tool_selection": 5.0, "efficiency": 5.0, "faithfulness": 5.0},
        )
        _add_scored_run(
            session,
            "v2",
            {"correctness": 1.0, "tool_selection": 1.0, "efficiency": 1.0, "faithfulness": 1.0},
        )

    result = runner.invoke(
        app, ["check", "--baseline", "v1", "--candidate", "v2", "--min-score", "0.8"]
    )
    assert result.exit_code == 1
    assert "FAILED" in result.output
    assert "REGRESSED" in result.output

    _make_engine.cache_clear()


def test_placeholder_assets_exist():
    """docs/screenshot.png and docs/demo.gif must exist and be non-empty."""
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    screenshot = os.path.join(repo_root, "docs", "screenshot.png")
    demo_gif = os.path.join(repo_root, "docs", "demo.gif")

    assert os.path.isfile(screenshot), f"Missing: {screenshot}"
    assert os.path.getsize(screenshot) > 0, "screenshot.png is empty"

    assert os.path.isfile(demo_gif), f"Missing: {demo_gif}"
    assert os.path.getsize(demo_gif) > 0, "demo.gif is empty"
