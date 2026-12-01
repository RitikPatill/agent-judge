from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from functools import wraps
from pathlib import Path
from typing import Any, Optional


@dataclass
class StepRecord:
    idx: int
    type: str  # llm_call | tool_call | final
    input: Any
    output: Any
    tool_name: Optional[str] = None


class Tracer:
    def __init__(self, agent_version: str, task: str) -> None:
        self.run_id = str(uuid.uuid4())
        self.agent_version = agent_version
        self.task = task
        self._steps: list[StepRecord] = []

    def step(
        self,
        type: str,
        input: dict | str,
        output: dict | str,
        tool_name: Optional[str] = None,
    ) -> None:
        idx = len(self._steps)
        self._steps.append(StepRecord(idx=idx, type=type, input=input, output=output, tool_name=tool_name))

    def save(self, traces_dir: Path = Path("traces")) -> Path:
        traces_dir.mkdir(parents=True, exist_ok=True)
        trace_path = traces_dir / f"{self.run_id}.json"
        payload = {
            "agent_version": self.agent_version,
            "task": self.task,
            "steps": [
                {
                    "idx": s.idx,
                    "type": s.type,
                    "input": s.input,
                    "output": s.output,
                    "tool_name": s.tool_name,
                }
                for s in self._steps
            ],
        }
        trace_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return trace_path


def trace(agent_version: str = "v1", traces_dir: Path = Path("traces")):
    """Decorator factory that wraps an agent function, injects a Tracer, saves trace on exit."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            # Extract task from first positional arg or kwarg
            task = args[0] if args else kwargs.get("task", "")

            tracer = Tracer(agent_version=agent_version, task=task)
            kwargs["tracer"] = tracer

            _raised = False
            try:
                return fn(*args, **kwargs)
            except Exception:
                _raised = True
                raise
            finally:
                from agentjudge.ingest import ingest_trace_file

                path = tracer.save(traces_dir)
                run_status = "error" if _raised else "complete"
                ingest_trace_file(path, status=run_status)

        return wrapper

    return decorator
