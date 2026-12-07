from __future__ import annotations

import os
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine
from typer.testing import CliRunner

from agentjudge.cli import app
from agentjudge.dashboard.queries import (
    get_criterion_scores,
    get_distinct_versions,
    get_latest_scored_run_id,
)
from agentjudge.models import Run, Score


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _in_memory_session() -> Session:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    return Session(engine)


def _add_scored_run(session: Session, version: str, scores: dict[str, float], started_offset_seconds: int = 0) -> Run:
    run = Run(
        agent_version=version,
        task="test task",
        status="complete",
        started_at=datetime.utcnow() + timedelta(seconds=started_offset_seconds),
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    for criterion, score_val in scores.items():
        s = Score(run_id=run.id, step_id=None, criterion=criterion, score=score_val, rationale="ok", judge_model="test")
        session.add(s)
    session.commit()
    return run


# ---------------------------------------------------------------------------
# Query helper tests
# ---------------------------------------------------------------------------


def test_get_distinct_versions():
    with _in_memory_session() as session:
        session.add(Run(agent_version="v1", task="t1", status="complete"))
        session.add(Run(agent_version="v2", task="t2", status="complete"))
        session.add(Run(agent_version="v1", task="t3", status="complete"))
        session.commit()

        versions = get_distinct_versions(session)

    assert versions == ["v1", "v2"]


def test_get_latest_scored_run_id_returns_none_when_no_scores():
    with _in_memory_session() as session:
        run = Run(agent_version="v1", task="t", status="complete")
        session.add(run)
        session.commit()

        result = get_latest_scored_run_id(session, "v1")

    assert result is None


def test_get_latest_scored_run_id_returns_most_recent():
    with _in_memory_session() as session:
        # Older run — no scores
        old_run = Run(agent_version="v1", task="old", status="complete", started_at=datetime(2024, 1, 1))
        session.add(old_run)
        session.commit()
        session.refresh(old_run)

        # Newer run — has a score
        new_run = Run(agent_version="v1", task="new", status="complete", started_at=datetime(2024, 6, 1))
        session.add(new_run)
        session.commit()
        session.refresh(new_run)

        score = Score(run_id=new_run.id, step_id=None, criterion="correctness", score=4.0, rationale="ok", judge_model="test")
        session.add(score)
        session.commit()

        result = get_latest_scored_run_id(session, "v1")

    assert result == new_run.id


def test_get_criterion_scores():
    with _in_memory_session() as session:
        run = Run(agent_version="v1", task="t", status="complete")
        session.add(run)
        session.commit()
        session.refresh(run)

        session.add(Score(run_id=run.id, step_id=None, criterion="correctness", score=4.0, rationale="ok", judge_model="test"))
        session.add(Score(run_id=run.id, step_id=None, criterion="efficiency", score=3.0, rationale="ok", judge_model="test"))
        session.commit()

        result = get_criterion_scores(session, run.id)

    assert result == {"correctness": 4.0, "efficiency": 3.0}


# ---------------------------------------------------------------------------
# CLI `check` command tests (using in-memory DB via env var)
# ---------------------------------------------------------------------------


runner = CliRunner()


def _make_in_memory_engine():
    from sqlmodel import SQLModel, create_engine

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    return engine


def test_check_passes(monkeypatch, tmp_path):
    """Candidate weighted score >= min_score → exit 0."""
    monkeypatch.setenv("AGENTJUDGE_DB", "sqlite://")

    # Clear lru_cache so it uses the new env var
    from agentjudge.database import _make_engine

    _make_engine.cache_clear()
    from agentjudge.database import create_db_and_tables, get_engine

    create_db_and_tables()

    with Session(get_engine()) as session:
        # baseline v1: correctness=4, tool_selection=3, efficiency=4, faithfulness=4
        _add_scored_run(session, "v1", {"correctness": 4.0, "tool_selection": 3.0, "efficiency": 4.0, "faithfulness": 4.0})
        # candidate v2: same scores (passes easily)
        _add_scored_run(session, "v2", {"correctness": 4.0, "tool_selection": 4.0, "efficiency": 4.0, "faithfulness": 4.0})

    result = runner.invoke(app, ["check", "--baseline", "v1", "--candidate", "v2", "--min-score", "0.5"])
    assert result.exit_code == 0, result.output
    assert "PASSED" in result.output

    _make_engine.cache_clear()


def test_check_fails_below_min_score(monkeypatch):
    """Candidate normalized score < min_score → exit 1."""
    monkeypatch.setenv("AGENTJUDGE_DB", "sqlite://")

    from agentjudge.database import _make_engine

    _make_engine.cache_clear()
    from agentjudge.database import create_db_and_tables, get_engine

    create_db_and_tables()

    with Session(get_engine()) as session:
        # baseline v1: strong scores
        _add_scored_run(session, "v1", {"correctness": 5.0, "tool_selection": 5.0, "efficiency": 5.0, "faithfulness": 5.0})
        # candidate v2: very low scores → normalized ~0.2
        _add_scored_run(session, "v2", {"correctness": 1.0, "tool_selection": 1.0, "efficiency": 1.0, "faithfulness": 1.0})

    result = runner.invoke(app, ["check", "--baseline", "v1", "--candidate", "v2", "--min-score", "0.8"])
    assert result.exit_code == 1
    assert "FAILED" in result.output

    _make_engine.cache_clear()


def test_check_fails_missing_version(monkeypatch):
    """Baseline version has no scored runs → exit 1."""
    monkeypatch.setenv("AGENTJUDGE_DB", "sqlite://")

    from agentjudge.database import _make_engine

    _make_engine.cache_clear()
    from agentjudge.database import create_db_and_tables, get_engine

    create_db_and_tables()

    with Session(get_engine()) as session:
        # Only v2 has scored runs; v1 has no runs at all
        _add_scored_run(session, "v2", {"correctness": 4.0})

    result = runner.invoke(app, ["check", "--baseline", "v1", "--candidate", "v2", "--min-score", "0.8"])
    assert result.exit_code == 1

    _make_engine.cache_clear()
