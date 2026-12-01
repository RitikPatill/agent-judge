from __future__ import annotations

import json
import random
import textwrap
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlmodel import Session, SQLModel, select, create_engine
from sqlalchemy.pool import StaticPool

from agentjudge.models import Run, Score, Step
from agentjudge.rubric import Criterion, RubricSpec, _default_rubric_path, load_rubric

FIXTURES = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _in_memory_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    return engine


def _seed_run(session: Session) -> Run:
    """Ingest sample_trace.json into a provided in-memory session, return Run."""
    trace_path = FIXTURES / "sample_trace.json"
    data = json.loads(trace_path.read_text())
    run = Run(agent_version=data["agent_version"], task=data["task"], status="complete")
    session.add(run)
    session.flush()
    for s in data["steps"]:
        step = Step(
            run_id=run.id,
            idx=s["idx"],
            type=s["type"],
            input=json.dumps(s["input"]),
            output=json.dumps(s["output"]),
            tool_name=s.get("tool_name"),
        )
        session.add(step)
    session.commit()
    session.refresh(run)
    return run


def _make_mock_response(score: int = 4, rationale: str = "Looks good."):
    """Build a fake Anthropic messages.create response."""
    tool_block = SimpleNamespace(
        type="tool_use",
        input={"rationale": rationale, "score": score},
    )
    response = SimpleNamespace(
        stop_reason="tool_use",
        content=[tool_block],
    )
    return response


def _make_mock_client(score: int = 4, rationale: str = "Looks good."):
    client = MagicMock()
    client.messages.create.return_value = _make_mock_response(score, rationale)
    return client


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@patch("agentjudge.judge.anthropic.Anthropic")
def test_judge_run_returns_four_scores(mock_anthropic_cls):
    mock_anthropic_cls.return_value = _make_mock_client()

    from agentjudge.judge import judge_run

    engine = _in_memory_engine()
    with Session(engine) as session:
        run = _seed_run(session)
        rubric = load_rubric(_default_rubric_path())
        scores = judge_run(run_id=run.id, rubric=rubric, session=session)

    assert len(scores) == 4
    criterion_names = {s.criterion for s in scores}
    assert criterion_names == {"correctness", "tool_selection", "efficiency", "faithfulness"}


@patch("agentjudge.judge.anthropic.Anthropic")
def test_scores_persisted_in_db(mock_anthropic_cls):
    mock_anthropic_cls.return_value = _make_mock_client()

    from agentjudge.judge import judge_run

    engine = _in_memory_engine()
    with Session(engine) as session:
        run = _seed_run(session)
        rubric = load_rubric(_default_rubric_path())
        judge_run(run_id=run.id, rubric=rubric, session=session)

    # Open a fresh session to verify persistence
    with Session(engine) as session:
        rows = list(session.exec(select(Score)).all())
    assert len(rows) == 4


@patch("agentjudge.judge.anthropic.Anthropic")
def test_score_clamped_pass_fail(mock_anthropic_cls):
    # Mock returns score=3; for pass_fail scale, 3 >= 3 → stored as 1
    mock_anthropic_cls.return_value = _make_mock_client(score=3)

    from agentjudge.judge import judge_run

    pass_fail_rubric = RubricSpec(
        name="pf_test",
        scale="pass_fail",
        criteria=[
            Criterion(
                name="correctness",
                weight=1.0,
                description="Is it correct?",
                scale="pass_fail",
                prompt=None,
            )
        ],
    )

    engine = _in_memory_engine()
    with Session(engine) as session:
        run = _seed_run(session)
        scores = judge_run(run_id=run.id, rubric=pass_fail_rubric, session=session)

    assert len(scores) == 1
    assert scores[0].score == 1.0


def test_shuffle_ab_deterministic_seed():
    from agentjudge.judge import shuffle_ab

    random.seed(0)
    first, second, swapped = shuffle_ab("A", "B")
    # With seed 0, random.random() < 0.5 determines swap
    # We just verify the invariant: original strings are preserved
    assert set([first, second]) == {"A", "B"}
    if swapped:
        assert first == "B" and second == "A"
    else:
        assert first == "A" and second == "B"
