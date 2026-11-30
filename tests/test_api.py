"""Tests for the FastAPI ingestion API endpoints."""
from __future__ import annotations

import os

# Must be set before any agentjudge imports so the engine factory uses the right URL.
os.environ["AGENTJUDGE_DB"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlmodel import SQLModel

from agentjudge.api import app
from agentjudge.database import _make_engine, create_db_and_tables


@pytest.fixture(name="client")
def client_fixture():
    # Clear cached engine so a fresh in-memory DB is created for each test run.
    _make_engine.cache_clear()
    create_db_and_tables()
    with TestClient(app) as c:
        yield c
    _make_engine.cache_clear()


def test_create_run(client: TestClient):
    response = client.post("/runs", json={"agent_version": "v1", "task": "ping"})
    assert response.status_code == 200
    data = response.json()
    assert "id" in data
    assert data["status"] == "pending"
    assert data["agent_version"] == "v1"


def test_create_step(client: TestClient):
    run_id = client.post("/runs", json={"agent_version": "v1", "task": "ping"}).json()["id"]
    response = client.post(
        f"/runs/{run_id}/steps",
        json={"idx": 0, "type": "llm_call", "input": {"q": "hi"}, "output": {"a": "hello"}},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["run_id"] == run_id
    assert data["idx"] == 0


def test_list_runs(client: TestClient):
    client.post("/runs", json={"agent_version": "v1", "task": "ping"})
    response = client.get("/runs")
    assert response.status_code == 200
    runs = response.json()
    assert len(runs) >= 1


def test_get_run(client: TestClient):
    created = client.post("/runs", json={"agent_version": "v1", "task": "ping"}).json()
    response = client.get(f"/runs/{created['id']}")
    assert response.status_code == 200
    assert response.json()["id"] == created["id"]


def test_get_run_not_found(client: TestClient):
    response = client.get("/runs/nonexistent-id")
    assert response.status_code == 404
