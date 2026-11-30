from __future__ import annotations

import json
from typing import Optional, Union

from pydantic import BaseModel, field_validator


class StepIn(BaseModel):
    idx: int
    type: str  # llm_call | tool_call | final
    input: Union[dict, str]
    output: Union[dict, str]
    tool_name: Optional[str] = None

    @field_validator("input", "output", mode="before")
    @classmethod
    def coerce_to_str(cls, v: Union[dict, str]) -> str:
        return json.dumps(v) if isinstance(v, dict) else v


class RunCreate(BaseModel):
    agent_version: str
    task: str


class TraceFile(BaseModel):
    """JSON trace format for batch ingest."""

    agent_version: str
    task: str
    steps: list[StepIn]
