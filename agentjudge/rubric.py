from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml
from sqlmodel import Session, select

from agentjudge.models import Rubric

VALID_SCALES = {"1-5", "pass_fail"}


@dataclass
class Criterion:
    name: str
    weight: float
    description: str
    scale: str
    prompt: Optional[str]


@dataclass
class RubricSpec:
    name: str
    scale: str
    criteria: list[Criterion]


def _default_rubric_path() -> Path:
    return Path(__file__).parent / "rubrics" / "default.yaml"


def load_rubric(path: Path) -> RubricSpec:
    """Load and validate a rubric YAML file.

    Raises ValueError with a human-readable message on validation failure.
    """
    with open(path) as f:
        data = yaml.safe_load(f)

    # Validate top-level required fields
    for field in ("name", "scale", "criteria"):
        if field not in data:
            raise ValueError(f"Rubric YAML missing required field: '{field}'")

    scale = data["scale"]
    if scale not in VALID_SCALES:
        raise ValueError(
            f"Invalid scale '{scale}'. Must be one of: {', '.join(sorted(VALID_SCALES))}"
        )

    raw_criteria = data["criteria"]
    if not raw_criteria:
        raise ValueError("Rubric must have at least one criterion")

    criteria = []
    for c in raw_criteria:
        for field in ("name", "weight", "description"):
            if field not in c:
                raise ValueError(f"Criterion missing required field: '{field}'")
        criteria.append(
            Criterion(
                name=c["name"],
                weight=float(c["weight"]),
                description=c["description"],
                scale=scale,
                prompt=c.get("prompt"),
            )
        )

    total = sum(c.weight for c in criteria)
    if abs(total - 1.0) > 0.01:
        raise ValueError(
            f"Criterion weights must sum to 1.0 (got {total:.4f}). "
            "Adjust your weights so they add up to 1.0."
        )

    return RubricSpec(name=data["name"], scale=scale, criteria=criteria)


def save_rubric_to_db(spec: RubricSpec, session: Session) -> Rubric:
    """Serialise spec.criteria to JSON, upsert by name, return the Rubric ORM row."""
    criteria_dicts = [
        {
            "name": c.name,
            "weight": c.weight,
            "description": c.description,
            "scale": c.scale,
            "prompt": c.prompt,
        }
        for c in spec.criteria
    ]
    criteria_json = json.dumps(criteria_dicts)

    existing = session.exec(
        select(Rubric).where(Rubric.name == spec.name)
    ).first()

    if existing:
        existing.criteria_json = criteria_json
        session.add(existing)
        session.commit()
        session.refresh(existing)
        return existing

    rubric = Rubric(name=spec.name, criteria_json=criteria_json)
    session.add(rubric)
    session.commit()
    session.refresh(rubric)
    return rubric
