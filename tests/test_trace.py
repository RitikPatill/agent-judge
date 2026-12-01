"""Unit tests for agentjudge/trace.py — no Anthropic API calls."""
from __future__ import annotations

import os

import pytest

from agentjudge.schemas import TraceFile
from agentjudge.trace import Tracer, trace


# ---------------------------------------------------------------------------
# test_tracer_accumulates_steps
# ---------------------------------------------------------------------------


def test_tracer_accumulates_steps():
    tracer = Tracer(agent_version="v1", task="test task")
    tracer.step(type="llm_call", input={"q": "hello"}, output={"a": "hi"})
    tracer.step(type="final", input={"task": "test task"}, output={"answer": "done"})

    assert len(tracer._steps) == 2
    assert tracer._steps[0].idx == 0
    assert tracer._steps[1].idx == 1


# ---------------------------------------------------------------------------
# test_tracer_save_writes_valid_json
# ---------------------------------------------------------------------------


def test_tracer_save_writes_valid_json(tmp_path):
    tracer = Tracer(agent_version="v1", task="math question")
    tracer.step(type="llm_call", input={"messages": []}, output={"content": []})
    tracer.step(type="final", input={"task": "math question"}, output={"answer": "42"})

    path = tracer.save(tmp_path)

    assert path.exists()
    import json

    raw = json.loads(path.read_text(encoding="utf-8"))
    parsed = TraceFile.model_validate(raw)
    assert parsed.agent_version == "v1"
    assert parsed.task == "math question"
    assert len(parsed.steps) == 2


# ---------------------------------------------------------------------------
# test_trace_decorator_injects_tracer
# ---------------------------------------------------------------------------


def test_trace_decorator_injects_tracer(tmp_path):
    @trace(agent_version="v1", traces_dir=tmp_path)
    def spy_agent(task: str, tracer: Tracer):
        return tracer

    result = spy_agent("some task")
    assert isinstance(result, Tracer)


# ---------------------------------------------------------------------------
# test_trace_decorator_ingests_to_db
# ---------------------------------------------------------------------------


def test_trace_decorator_ingests_to_db(tmp_path, monkeypatch):
    # Isolate to a fresh in-memory SQLite DB
    monkeypatch.setenv("AGENTJUDGE_DB", "sqlite://")

    from agentjudge.database import _make_engine

    _make_engine.cache_clear()

    @trace(agent_version="v1", traces_dir=tmp_path)
    def counting_agent(task: str, tracer: Tracer):
        tracer.step(type="llm_call", input={"q": task}, output={"a": "thinking..."})
        return "done"

    counting_agent("count test")

    # Verify the Run exists in DB and has 1 Step
    from sqlmodel import Session, select

    from agentjudge.database import get_engine
    from agentjudge.models import Run, Step

    engine = get_engine()
    with Session(engine) as session:
        runs = session.exec(select(Run)).all()
        assert len(runs) >= 1
        run = runs[-1]  # most recently created
        steps = session.exec(select(Step).where(Step.run_id == run.id)).all()
        assert len(steps) == 1

    _make_engine.cache_clear()
