# AgentJudge

**LLM agent evaluation harness — rubric-driven, local-first.**

## Why it exists

Most agent projects in 2026 are expensive loops with no measurement discipline. Teams ship, something degrades, nobody notices until a user complains. AgentJudge is the smallest useful answer to *"how do you know your agent got better?"* — a rubric engine, a judge, a dashboard, and a regression gate you can wire into CI.

You point it at an agent run (live via SDK decorator or batch via JSON trace), define a YAML rubric of weighted criteria, and it uses an LLM-as-judge to score each step and the overall trajectory. A Streamlit dashboard shows runs, per-step score timelines, failure drill-downs, and version-vs-version regression diffs.

## Status

**M2 shipped.** Data model, ingestion API, and CLI ingest command are functional.

What works right now:

- `pyproject.toml` — package metadata, entry-point `agentjudge`, optional `[dev]` extras (pytest, ruff, black, pre-commit)
- `Makefile` — `make test`, `make lint`, `make fmt` targets
- `.pre-commit-config.yaml` — ruff + black hooks run on every commit
- `agentjudge/models.py` — SQLModel table classes: `Run`, `Step`, `Rubric`, `Score`
- `agentjudge/database.py` — SQLite engine factory (lru-cached, StaticPool for in-memory), `create_db_and_tables`, `get_session`
- `agentjudge/schemas.py` — Pydantic request/response models: `RunCreate`, `StepIn`, `TraceFile`
- `agentjudge/api.py` — FastAPI app: `POST /runs`, `POST /runs/{id}/steps`, `GET /runs`, `GET /runs/{id}`
- `agentjudge/ingest.py` — `ingest_trace_file(path)` for batch JSON trace ingestion
- `agentjudge/cli.py` — `agentjudge ingest <trace.json>` and `agentjudge runs` commands
- `tests/test_api.py` — 5 endpoint tests with in-memory SQLite
- `tests/test_ingest.py` — 3 ingestor tests (happy path, step count, type coercion)
- `LICENSE` — MIT
- `.gitignore` — standard Python ignore rules

### Try it

```bash
pip install -e ".[dev]"

# Start the API server
uvicorn agentjudge.api:app --reload

# Or use the CLI to ingest a trace file directly
agentjudge ingest tests/fixtures/sample_trace.json
agentjudge runs
```

### JSON trace format

```json
{
  "agent_version": "v1",
  "task": "What is 2+2?",
  "steps": [
    {"idx": 0, "type": "llm_call", "input": {"prompt": "..."}, "output": {"text": "..."}, "tool_name": null},
    {"idx": 1, "type": "final",    "input": {},                 "output": {"answer": "4"}, "tool_name": null}
  ]
}
```

The API listens on `http://localhost:8000` by default. Set `AGENTJUDGE_DB` to override the SQLite path (default: `./agentjudge.db`).

## Architecture

```mermaid
flowchart LR
    A[Agent Code\n@trace decorator] -->|spans| B[Ingestion API\nFastAPI]
    C[Batch JSON trace] --> B
    B --> D[(SQLite\nruns, steps, scores)]
    E[rubric.yaml] --> F[Judge Runner\nClaude]
    D --> F
    F --> D
    D --> G[Streamlit Dashboard]
    D --> H[CLI: agentjudge check\nCI regression gate]
```

## Quickstart

```bash
pip install -e ".[dev]"
make test
```

## Milestone roadmap

| Milestone | Description |
|-----------|-------------|
| M1 ✓ | Scaffold + README: repo skeleton, pyproject.toml, Makefile, pre-commit |
| M2 ✓ | Data model + ingestion API: SQLModel schemas, FastAPI endpoints, CLI ingest |
| M3 | Trace ingestion: `@trace` decorator + FastAPI ingest endpoint |
| M4 | Rubric DSL: YAML rubric format, parser, validation |
| M5 | Judge runner: Claude-as-judge with structured output, scoring logic |
| M6 | CLI: `agentjudge check` CI gate, `agentjudge run` commands |
| M7 | Streamlit dashboard: runs list, step timeline, rationale panel, A/B diff |
| M8 | Sample agent: ReAct agent demo generating real traces end-to-end |
