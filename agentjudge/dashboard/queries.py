from __future__ import annotations

from sqlmodel import Session, select

from agentjudge.models import Run, Score, Step
from agentjudge.rubric import RubricSpec


def list_runs(session: Session) -> list[Run]:
    return list(session.exec(select(Run)).all())


def get_run(session: Session, run_id: str) -> Run | None:
    return session.get(Run, run_id)


def get_steps(session: Session, run_id: str) -> list[Step]:
    """Return steps for a run, ordered by idx."""
    steps = list(session.exec(select(Step).where(Step.run_id == run_id)).all())
    return sorted(steps, key=lambda s: s.idx)


def get_scores_for_run(session: Session, run_id: str) -> list[Score]:
    """Return run-level scores (step_id is None) to avoid double-counting step scores."""
    return list(
        session.exec(
            select(Score).where(Score.run_id == run_id, Score.step_id == None)  # noqa: E711
        ).all()
    )


def compute_weighted_score(scores: list[Score], rubric: RubricSpec) -> float:
    """Return weighted sum of scores using rubric criterion weights."""
    weight_map = {c.name: c.weight for c in rubric.criteria}
    total = 0.0
    for s in scores:
        weight = weight_map.get(s.criterion, 0.0)
        total += s.score * weight
    return total
