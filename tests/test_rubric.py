from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest
from sqlmodel import Session, SQLModel, create_engine
from sqlalchemy.pool import StaticPool

from agentjudge.rubric import RubricSpec, _default_rubric_path, load_rubric, save_rubric_to_db


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _in_memory_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    return Session(engine)


def _write_rubric(tmp_path: Path, content: str) -> Path:
    p = tmp_path / "rubric.yaml"
    p.write_text(textwrap.dedent(content))
    return p


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_load_default_rubric():
    spec = load_rubric(_default_rubric_path())
    assert isinstance(spec, RubricSpec)
    assert spec.name == "default"
    assert len(spec.criteria) == 4
    names = {c.name for c in spec.criteria}
    assert names == {"correctness", "tool_selection", "efficiency", "faithfulness"}


def test_weights_sum_to_one():
    spec = load_rubric(_default_rubric_path())
    total = sum(c.weight for c in spec.criteria)
    assert abs(total - 1.0) <= 0.01


def test_bad_weight_sum_raises(tmp_path):
    p = _write_rubric(tmp_path, """
        name: bad_weights
        scale: "1-5"
        criteria:
          - name: a
            weight: 0.3
            description: "A"
            prompt: null
          - name: b
            weight: 0.2
            description: "B"
            prompt: null
    """)
    with pytest.raises(ValueError, match="sum to 1.0"):
        load_rubric(p)


def test_unknown_scale_raises(tmp_path):
    p = _write_rubric(tmp_path, """
        name: bad_scale
        scale: "1-10"
        criteria:
          - name: a
            weight: 1.0
            description: "A"
            prompt: null
    """)
    with pytest.raises(ValueError, match="Invalid scale"):
        load_rubric(p)


def test_save_rubric_to_db():
    spec = load_rubric(_default_rubric_path())
    with _in_memory_session() as session:
        rubric_row = save_rubric_to_db(spec, session)
        assert rubric_row.id is not None
        assert rubric_row.name == "default"

        # Verify criteria_json round-trips
        criteria = json.loads(rubric_row.criteria_json)
        assert len(criteria) == 4
        names = {c["name"] for c in criteria}
        assert names == {"correctness", "tool_selection", "efficiency", "faithfulness"}
