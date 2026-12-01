from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from sqlmodel import Session

from agentjudge.database import _make_engine, create_db_and_tables, get_engine
from agentjudge.models import Run, Step
from agentjudge.schemas import TraceFile


def ingest_trace_file(path: str | Path, db_url: Optional[str] = None, status: str = "complete") -> Run:
    """Read a JSON file matching TraceFile schema, persist Run + Steps, return Run."""
    path = Path(path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    trace = TraceFile.model_validate(raw)

    engine = _make_engine(db_url) if db_url else get_engine()
    # Ensure tables exist (idempotent)
    from sqlmodel import SQLModel

    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        run = Run(agent_version=trace.agent_version, task=trace.task, status=status)
        session.add(run)
        session.flush()  # populate run.id before creating steps

        for step_in in trace.steps:
            step = Step(
                run_id=run.id,
                idx=step_in.idx,
                type=step_in.type,
                input=step_in.input if isinstance(step_in.input, str) else json.dumps(step_in.input),
                output=step_in.output if isinstance(step_in.output, str) else json.dumps(step_in.output),
                tool_name=step_in.tool_name,
            )
            session.add(step)

        session.commit()
        session.refresh(run)
        return run
