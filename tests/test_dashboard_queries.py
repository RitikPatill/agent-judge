from __future__ import annotations

import textwrap

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from agentjudge.dashboard.queries import (
    compute_weighted_score,
    get_scores_for_run,
    get_steps,
    list_runs,
)
from agentjudge.models import Run, Score, Step
from agentjudge.rubric import Criterion, RubricSpec, validate_rubric_yaml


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


def _make_rubric() -> RubricSpec:
    return RubricSpec(
        name="test",
        scale="1-5",
        criteria=[
            Criterion(name="correctness", weight=0.4, description="Correct?", scale="1-5", prompt=None),
            Criterion(name="tool_selection", weight=0.3, description="Right tools?", scale="1-5", prompt=None),
            Criterion(name="efficiency", weight=0.2, description="Efficient?", scale="1-5", prompt=None),
            Criterion(name="faithfulness", weight=0.1, description="Faithful?", scale="1-5", prompt=None),
        ],
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def session_with_data():
    """In-memory DB seeded with one run, two steps, two run-level scores."""
    with _in_memory_session() as session:
        run = Run(agent_version="v1", task="What is 2+2?", status="complete")
        session.add(run)
        session.commit()
        session.refresh(run)

        step1 = Step(run_id=run.id, idx=0, type="llm_call", input='{"prompt": "think"}', output='{"text": "4"}')
        step2 = Step(run_id=run.id, idx=1, type="tool_call", input='{"fn": "calc"}', output='{"result": 4}', tool_name="calc")
        session.add(step1)
        session.add(step2)

        score1 = Score(run_id=run.id, step_id=None, criterion="correctness", score=4.0, rationale="Correct.", judge_model="test")
        score2 = Score(run_id=run.id, step_id=None, criterion="tool_selection", score=3.0, rationale="OK.", judge_model="test")
        session.add(score1)
        session.add(score2)

        session.commit()
        yield session, run


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_list_runs(session_with_data):
    session, run = session_with_data
    result = list_runs(session)
    assert len(result) == 1
    assert result[0].id == run.id


def test_get_steps_ordered(session_with_data):
    session, run = session_with_data
    steps = get_steps(session, run.id)
    assert len(steps) == 2
    assert steps[0].idx == 0
    assert steps[1].idx == 1
    assert steps[1].tool_name == "calc"


def test_get_scores_for_run(session_with_data):
    session, run = session_with_data
    scores = get_scores_for_run(session, run.id)
    assert len(scores) == 2
    # All returned scores must have step_id=None (run-level only)
    assert all(s.step_id is None for s in scores)


def test_get_scores_excludes_step_level(session_with_data):
    """Step-level scores (step_id set) must not be returned."""
    session, run = session_with_data
    steps = get_steps(session, run.id)
    step_score = Score(
        run_id=run.id,
        step_id=steps[0].id,
        criterion="correctness",
        score=5.0,
        rationale="Per step.",
        judge_model="test",
    )
    session.add(step_score)
    session.commit()

    scores = get_scores_for_run(session, run.id)
    assert all(s.step_id is None for s in scores)


def test_compute_weighted_score(session_with_data):
    session, run = session_with_data
    scores = get_scores_for_run(session, run.id)
    rubric = _make_rubric()
    # correctness=4 * 0.4 + tool_selection=3 * 0.3 = 1.6 + 0.9 = 2.5
    result = compute_weighted_score(scores, rubric)
    assert abs(result - 2.5) < 1e-9


def test_validate_rubric_yaml_valid():
    yaml_str = textwrap.dedent("""
        name: default
        scale: "1-5"
        criteria:
          - name: correctness
            weight: 0.4
            description: "Correct?"
          - name: tool_selection
            weight: 0.3
            description: "Right tool?"
          - name: efficiency
            weight: 0.2
            description: "Efficient?"
          - name: faithfulness
            weight: 0.1
            description: "Faithful?"
    """)
    ok, msg = validate_rubric_yaml(yaml_str)
    assert ok is True
    assert "default" in msg
    assert "4" in msg


def test_validate_rubric_yaml_bad_weights():
    yaml_str = textwrap.dedent("""
        name: bad
        scale: "1-5"
        criteria:
          - name: a
            weight: 0.3
            description: "A"
          - name: b
            weight: 0.2
            description: "B"
    """)
    ok, msg = validate_rubric_yaml(yaml_str)
    assert ok is False
    assert "1.0" in msg


def test_validate_rubric_yaml_bad_scale():
    yaml_str = textwrap.dedent("""
        name: bad_scale
        scale: "1-10"
        criteria:
          - name: a
            weight: 1.0
            description: "A"
    """)
    ok, msg = validate_rubric_yaml(yaml_str)
    assert ok is False
    assert "Invalid scale" in msg


def test_validate_rubric_yaml_missing_field():
    yaml_str = textwrap.dedent("""
        name: missing
        criteria:
          - name: a
            weight: 1.0
            description: "A"
    """)
    ok, msg = validate_rubric_yaml(yaml_str)
    assert ok is False
    assert "scale" in msg
