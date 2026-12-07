"""
ReAct agent sample using the Anthropic SDK.

NOTE: web_search is a stub — real usage would call a search API (e.g. Brave, Serper).
"""
from __future__ import annotations

import anthropic
import typer

from agentjudge.trace import Tracer, trace

# ---------------------------------------------------------------------------
# Tool stubs
# ---------------------------------------------------------------------------


def web_search(query: str) -> str:
    """Stub — returns a canned result instead of calling a real search API."""
    return (
        f"[stub] Top result for '{query}': According to publicly available data, "
        f"the answer relates to '{query}'. (This is a demo stub — no real search was performed.)"
    )


def calculator(expression: str) -> str:
    """Evaluate a mathematical expression. demo-only; never use eval in production."""
    try:
        result = eval(expression, {"__builtins__": {}}, {})  # noqa: S307  # demo-only; never use eval in production
        return str(result)
    except Exception as e:
        return f"Error: {e}"


# ---------------------------------------------------------------------------
# Tool definitions (Anthropic format)
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "name": "web_search",
        "description": "Search the web for information. Returns a brief summary.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "calculator",
        "description": "Evaluate a mathematical expression and return the result.",
        "input_schema": {
            "type": "object",
            "properties": {"expression": {"type": "string"}},
            "required": ["expression"],
        },
    },
]

TOOL_FNS = {"web_search": web_search, "calculator": calculator}

# ---------------------------------------------------------------------------
# Serialisation helper
# ---------------------------------------------------------------------------


def _serialise(obj) -> list[dict]:
    """Convert a list of Anthropic content blocks (Pydantic v2) to plain dicts."""
    if isinstance(obj, list):
        return [b.model_dump() if hasattr(b, "model_dump") else dict(b) for b in obj]
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    return obj


# ---------------------------------------------------------------------------
# ReAct agent
# ---------------------------------------------------------------------------

client = anthropic.Anthropic()


def _run_agent_impl(task: str, tracer: Tracer, system_prompt: str = "") -> str:
    """Core ReAct loop. Receives an already-constructed Tracer."""
    from anthropic import NOT_GIVEN

    messages = [{"role": "user", "content": task}]

    for _ in range(10):
        response = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=1024,
            system=system_prompt if system_prompt else NOT_GIVEN,
            tools=TOOLS,
            messages=messages,
        )

        tracer.step(
            type="llm_call",
            input={"messages": [m if isinstance(m, dict) else m for m in messages]},
            output={"content": _serialise(response.content), "stop_reason": response.stop_reason},
        )

        if response.stop_reason == "end_turn":
            # Extract the final text answer
            answer = ""
            for block in response.content:
                if hasattr(block, "text"):
                    answer = block.text
                    break
            tracer.step(
                type="final",
                input={"task": task},
                output={"answer": answer},
            )
            return answer

        # Process tool calls
        tool_results = []
        for block in response.content:
            if block.type == "tool_use":
                fn = TOOL_FNS.get(block.name)
                tool_output = fn(**block.input) if fn else f"Unknown tool: {block.name}"
                tracer.step(
                    type="tool_call",
                    input={"tool_name": block.name, "input": block.input},
                    output={"result": tool_output},
                    tool_name=block.name,
                )
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": tool_output,
                    }
                )

        # Append assistant turn + tool results
        messages.append({"role": "assistant", "content": _serialise(response.content)})
        messages.append({"role": "user", "content": tool_results})

    return "Max iterations reached without a final answer."


def run_agent(task: str, _agent_version: str = "v1", system_prompt: str = "") -> str:
    """Run the ReAct agent, save + ingest the trace, and return the answer."""
    from agentjudge.ingest import ingest_trace_file

    tracer = Tracer(agent_version=_agent_version, task=task)
    _raised = False
    try:
        result = _run_agent_impl(task, tracer, system_prompt=system_prompt)
    except Exception:
        _raised = True
        raise
    finally:
        path = tracer.save()
        ingest_trace_file(path, status="error" if _raised else "complete")
    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

app = typer.Typer()


@app.command()
def main(
    task: str = typer.Option(..., "--task"),
    agent_version: str = typer.Option("v1", "--agent-version"),
    system_prompt: str = typer.Option("", "--system-prompt", help="Optional system prompt override"),
):
    result = run_agent(task, _agent_version=agent_version, system_prompt=system_prompt)
    typer.echo(result)


if __name__ == "__main__":
    app()
