from __future__ import annotations

import os
from functools import lru_cache
from typing import Generator

from sqlalchemy import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine


_INMEMORY_URLS = frozenset({"sqlite://", "sqlite:///:memory:"})


@lru_cache(maxsize=None)
def _make_engine(url: str) -> Engine:
    """Create (and cache) an engine for the given URL.

    Uses StaticPool for in-memory SQLite so all sessions share the same
    connection — required for test isolation when using sqlite://.
    """
    if url in _INMEMORY_URLS:
        return create_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    return create_engine(url, connect_args={"check_same_thread": False})


def get_engine() -> Engine:
    url = os.getenv("AGENTJUDGE_DB", "sqlite:///./agentjudge.db")
    return _make_engine(url)


def create_db_and_tables() -> None:
    SQLModel.metadata.create_all(get_engine())


def get_session() -> Generator[Session, None, None]:
    with Session(get_engine()) as session:
        yield session
