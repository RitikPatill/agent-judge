"""Tests for the batch JSON trace ingestor."""
from __future__ import annotations

import os

os.environ["AGENTJUDGE_DB"] = "sqlite://"

import json
from pathlib import Path

import pytest

from agentjudge.database import _make_engine, create_db_and_tables
from agentjudge.ingest import ingest_trace_file

FIXTURE = Path(__file__).parent / "fixtures" / "sample_trace.json"


@pytest.fixture(autouse=True)
def fresh_db():
    _make_engine.cache_clear()
    create_db_and_tables()
    yield
    _make_engine.cache_clear()


def test_ingest_returns_run():
    run = ingest_trace_file(FIXTURE)
    assert run.id is not None
    assert run.agent_version == "v1"
    assert run.task == "What is 2+2?"


def test_ingest_step_count():
    fixture_data = json.loads(FIXTURE.read_text())
    run = ingest_trace_file(FIXTURE)

    from sqlmodel import Session, select

    from agentjudge.database import get_engine
    from agentjudge.models import Step

    with Session(get_engine()) as session:
        steps = list(session.exec(select(Step).where(Step.run_id == run.id)).all())

    assert len(steps) == len(fixture_data["steps"])


def test_ingest_input_output_are_strings():
    run = ingest_trace_file(FIXTURE)

    from sqlmodel import Session, select

    from agentjudge.database import get_engine
    from agentjudge.models import Step

    with Session(get_engine()) as session:
        steps = list(session.exec(select(Step).where(Step.run_id == run.id)).all())

    for step in steps:
        assert isinstance(step.input, str), "input must be stored as str"
        assert isinstance(step.output, str), "output must be stored as str"
        # Must be valid JSON strings (not raw dicts)
        json.loads(step.input)
        json.loads(step.output)
