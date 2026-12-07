from __future__ import annotations

from sqlmodel import Session, select

from agentjudge.models import Run, Score, Step
from agentjudge.rubric import RubricSpec


def list_runs(session: Session) -> list[Run]:
    return list(session.exec(select(Run)).all())


def get_distinct_versions(session: Session) -> list[str]:
    """Return sorted list of distinct agent_version strings across all Run rows."""
    runs = session.exec(select(Run)).all()
    versions = sorted({r.agent_version for r in runs})
    return versions


def get_latest_scored_run_id(session: Session, version: str) -> str | None:
    """Return the run_id of the most recently started Run for `version` that has
    at least one run-level Score (step_id IS NULL). Returns None if none exist."""
    runs = list(
        session.exec(
            select(Run).where(Run.agent_version == version).order_by(Run.started_at.desc())
        ).all()
    )
    for run in runs:
        scores = get_scores_for_run(session, run.id)
        if scores:
            return run.id
    return None


def get_criterion_scores(session: Session, run_id: str) -> dict[str, float]:
    """Return {criterion: score} for all run-level Scores on `run_id`."""
    scores = get_scores_for_run(session, run_id)
    return {s.criterion: s.score for s in scores}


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
