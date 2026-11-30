from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import uuid4

from sqlmodel import Field, SQLModel


class Run(SQLModel, table=True):
    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    agent_version: str
    task: str
    started_at: datetime = Field(default_factory=datetime.utcnow)
    status: str = "pending"  # pending | running | complete | error


class Step(SQLModel, table=True):
    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    run_id: str = Field(foreign_key="run.id")
    idx: int
    type: str  # llm_call | tool_call | final
    input: str  # JSON-serialised string
    output: str  # JSON-serialised string
    tool_name: Optional[str] = None


class Rubric(SQLModel, table=True):
    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    name: str
    criteria_json: str  # serialised list[dict]


class Score(SQLModel, table=True):
    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    run_id: Optional[str] = Field(default=None, foreign_key="run.id")
    step_id: Optional[str] = Field(default=None, foreign_key="step.id")
    criterion: str
    score: float  # 1-5 or 0/1
    rationale: str
    judge_model: str
