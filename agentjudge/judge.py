from __future__ import annotations

import json
import random
from typing import Optional

import anthropic
from sqlmodel import Session, select

from agentjudge.models import Run, Score, Step
from agentjudge.rubric import Criterion, RubricSpec

# Tool definition for structured output via Anthropic tool use
SCORE_TOOL: dict = {
    "name": "record_score",
    "description": "Record the evaluation score and rationale for a criterion.",
    "input_schema": {
        "type": "object",
        "properties": {
            "rationale": {
                "type": "string",
                "description": "Detailed reasoning for the score. Write this before deciding the score.",
            },
            "score": {
                "type": "number",
                "description": "Numeric score. For 1-5 scale: integer between 1 and 5. For pass_fail: 0 or 1.",
            },
        },
        "required": ["rationale", "score"],
    },
}


def _format_trace(run: Run, steps: list[Step]) -> str:
    """Render run + steps as a readable numbered list for the judge prompt."""
    lines = [
        f"Task: {run.task}",
        f"Agent version: {run.agent_version}",
        f"Status: {run.status}",
        "",
        "Steps:",
    ]
    for step in sorted(steps, key=lambda s: s.idx):
        tool_info = f" [{step.tool_name}]" if step.tool_name else ""
        lines.append(f"  {step.idx + 1}. [{step.type}{tool_info}]")
        try:
            inp = json.loads(step.input) if isinstance(step.input, str) else step.input
            lines.append(f"     Input:  {json.dumps(inp, ensure_ascii=False)}")
        except Exception:
            lines.append(f"     Input:  {step.input}")
        try:
            out = json.loads(step.output) if isinstance(step.output, str) else step.output
            lines.append(f"     Output: {json.dumps(out, ensure_ascii=False)}")
        except Exception:
            lines.append(f"     Output: {step.output}")
    return "\n".join(lines)


def _build_messages(
    task: str,
    trace_text: str,
    criterion: Criterion,
) -> list[dict]:
    """Build the messages list for the Anthropic API call."""
    system = (
        "You are an impartial evaluator of LLM agent trajectories. "
        "Your job is to score an agent's run against a specific criterion. "
        "Important instructions:\n"
        "1. Write your rationale BEFORE assigning a score.\n"
        "2. Do not let step order bias your verdict — evaluate the overall quality.\n"
        "3. Be specific and reference concrete evidence from the trace.\n"
        "4. Use the record_score tool to submit your evaluation."
    )

    criterion_prompt = criterion.prompt or (
        f"Criterion: {criterion.name}\n"
        f"Description: {criterion.description}\n"
        f"Scale: {criterion.scale}"
    )

    user_content = (
        f"{criterion_prompt}\n\n"
        f"Agent Trace:\n{trace_text}\n\n"
        f"Please evaluate the agent's performance on the '{criterion.name}' criterion "
        f"and call record_score with your rationale and score."
    )

    return [
        {"role": "user", "content": user_content},
    ]


def judge_run(
    run_id: str,
    rubric: RubricSpec,
    session: Session,
    model: str = "claude-opus-4-6",
) -> list[Score]:
    """Score a run against every criterion in the rubric. Returns persisted Score rows."""
    run = session.get(Run, run_id)
    if run is None:
        raise ValueError(f"Run '{run_id}' not found in database")

    steps = list(session.exec(select(Step).where(Step.run_id == run_id)).all())
    trace_text = _format_trace(run, steps)

    client = anthropic.Anthropic()
    scores: list[Score] = []

    for criterion in rubric.criteria:
        messages = _build_messages(run.task, trace_text, criterion)

        response = client.messages.create(
            model=model,
            max_tokens=1024,
            tools=[SCORE_TOOL],
            tool_choice={"type": "any"},
            messages=messages,
        )

        if response.stop_reason != "tool_use":
            raise RuntimeError(
                f"Judge failed for criterion '{criterion.name}': "
                f"expected stop_reason='tool_use', got '{response.stop_reason}'. "
                "The judge did not call the record_score tool."
            )

        # Find the tool_use block
        tool_block = next(
            (b for b in response.content if b.type == "tool_use"),
            None,
        )
        if tool_block is None:
            raise RuntimeError(
                f"Judge failed for criterion '{criterion.name}': no tool_use block in response"
            )

        raw_score = float(tool_block.input["score"])
        rationale = tool_block.input["rationale"]

        # Clamp score to valid range
        if rubric.scale == "1-5":
            clamped = max(1.0, min(5.0, raw_score))
        else:  # pass_fail: score >= 3 → 1, score < 3 → 0
            clamped = 1.0 if raw_score >= 3 else 0.0

        score_row = Score(
            run_id=run_id,
            step_id=None,
            criterion=criterion.name,
            score=clamped,
            rationale=rationale,
            judge_model=model,
        )
        session.add(score_row)
        scores.append(score_row)

    session.commit()
    for s in scores:
        session.refresh(s)

    return scores


def shuffle_ab(text_a: str, text_b: str) -> tuple[str, str, bool]:
    """Randomly swap two trace strings for positional-bias-free A/B comparison.

    Returns (first, second, swapped) where swapped=True means A and B were exchanged.
    Used by M6 for A/B comparison judging.
    """
    swapped = random.random() < 0.5
    if swapped:
        return text_b, text_a, True
    return text_a, text_b, False
