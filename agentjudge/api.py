from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Annotated, List

from fastapi import Depends, FastAPI, HTTPException
from sqlmodel import Session, select

from agentjudge.database import create_db_and_tables, get_session
from agentjudge.models import Run, Step
from agentjudge.schemas import RunCreate, StepIn


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_db_and_tables()
    yield


app = FastAPI(title="AgentJudge Ingestion API", lifespan=lifespan)

SessionDep = Annotated[Session, Depends(get_session)]


@app.post("/runs", response_model=Run)
def create_run(body: RunCreate, session: SessionDep) -> Run:
    run = Run(agent_version=body.agent_version, task=body.task)
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


@app.post("/runs/{run_id}/steps", response_model=Step)
def create_step(run_id: str, body: StepIn, session: SessionDep) -> Step:
    run = session.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    step = Step(
        run_id=run_id,
        idx=body.idx,
        type=body.type,
        input=body.input if isinstance(body.input, str) else str(body.input),
        output=body.output if isinstance(body.output, str) else str(body.output),
        tool_name=body.tool_name,
    )
    session.add(step)
    session.commit()
    session.refresh(step)
    return step


@app.get("/runs", response_model=List[Run])
def list_runs(session: SessionDep) -> List[Run]:
    return list(session.exec(select(Run)).all())


@app.get("/runs/{run_id}", response_model=Run)
def get_run(run_id: str, session: SessionDep) -> Run:
    run = session.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run
