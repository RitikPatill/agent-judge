# Architecture

## Overview diagram

```mermaid
flowchart TD
    subgraph Instrumentation
        A1["@trace decorator\n(agentjudge/trace.py)"]
        A2["Batch JSON trace\n(agentjudge/ingest.py)"]
    end
    subgraph API["Ingestion API (FastAPI)"]
        B["POST /runs\nPOST /runs/{id}/steps\nGET /runs, GET /runs/{id}"]
    end
    subgraph Storage
        D[(SQLite\nRun · Step · Rubric · Score)]
    end
    subgraph Judge
        E["rubric.yaml\n(RubricSpec / Criterion)"]
        F["judge_run()\nClaude tool-use\nstructured output"]
    end
    subgraph UI
        G["Streamlit Dashboard\nRuns · Detail · Editor · Compare"]
        H["agentjudge check\n(Typer CLI)"]
    end

    A1 -->|HTTP| B
    A2 -->|HTTP| B
    B --> D
    E --> F
    D --> F
    F --> D
    D --> G
    D --> H
```

## Components

### Instrumentation (`trace.py`)

`Tracer` is a context manager that accumulates `Step` dicts as the agent runs. The `@trace`
decorator wraps a function so that every call automatically opens a `Tracer`, injects it into the
function's keyword arguments, and closes it on return — including in the `finally` block so partial
traces are never silently dropped on exception. On close, `Tracer.save()` serialises the run to
`trace.json` and immediately calls `ingest_trace_file()` to write it into SQLite.

### Ingestion layer (`api.py` + `ingest.py`)

Two ingestion paths converge on the same FastAPI endpoints:

- **Live**: the `@trace` decorator POSTs to `POST /runs` then `POST /runs/{id}/steps` over HTTP.
- **Batch**: `agentjudge ingest <file>` calls `ingest_trace_file(path)` which reads the JSON file
  and makes the same HTTP calls, or writes directly to the DB when the API is not running.

The `TraceFile` Pydantic schema coerces `dict`-valued `input`/`output` fields to JSON strings
automatically via a validator, so callers never need to pre-serialise nested objects.

### Storage (`models.py` + `database.py`)

Four SQLModel tables:

| Table | Key columns |
|-------|------------|
| `Run` | `id`, `agent_version`, `task`, `started_at`, `status` |
| `Step` | `id`, `run_id`, `idx`, `type`, `input`, `output`, `tool_name` |
| `Rubric` | `id`, `name`, `criteria_json` |
| `Score` | `id`, `run_id`, `step_id`, `criterion`, `score`, `rationale`, `judge_model` |

`Score` carries both `run_id` (for run-level aggregate scores) and `step_id` (nullable, for
step-level scores), so the judge can operate at either granularity without a schema change.

The engine factory in `database.py` is `lru_cache`-wrapped so the same connection is reused within
a process. Tests override this with `StaticPool` (in-memory SQLite, no file I/O, deterministic
isolation between test cases).

Set `AGENTJUDGE_DB` to override the database path; the default is `./agentjudge.db`.

### Judge runner (`judge.py`)

`judge_run(run_id, rubric, session)` loads the `Run` and its `Step` rows, then calls Claude once
per criterion using the Anthropic **tool-use** API (not `response_format`). Each call defines a
single tool `record_score` with schema `{criterion: str, score: int|str, rationale: str}`, forcing
the model to emit a parseable structured response rather than free-form text. This is more reliable
across model versions and works with older Anthropic SDK releases.

`shuffle_ab` mitigates positional bias in the compare path: when scoring a pair of runs, it
randomly swaps the A/B order and re-labels the result post-score, so the judge cannot systematically
favour whichever run it sees first.

### Streamlit dashboard (`dashboard/app.py`)

A single-file Streamlit app navigated via `st.session_state["page"]` (no URL routing needed for a
local tool). Four pages:

- **Runs** — filterable table (task search, status selector); click View to open detail.
- **Run Detail** — header metrics, step timeline with tool-call expanders (JSON input/output),
  score cards per criterion with rationale popovers, weighted overall score, one-click Judge Now
  button.
- **Rubric Editor** — YAML text area pre-loaded with the default rubric, Validate button with
  inline pass/fail feedback. Catches weight-sum errors before an API call is made.
- **Compare** — pick baseline and candidate version from dropdowns; `get_criterion_scores()` →
  pivot → delta column → rows with negative delta highlighted red.

All reads go through `dashboard/queries.py`; the dashboard never issues raw SQL.

### CLI / CI gate (`cli.py`)

A Typer application with four commands:

| Command | Description |
|---------|-------------|
| `agentjudge ingest <file>` | Batch-ingest a JSON trace file |
| `agentjudge runs` | List runs in the database |
| `agentjudge judge <run_id>` | Score a run with the default or a custom rubric |
| `agentjudge check` | Regression gate: exits 1 if candidate score < `--min-score` |

The `check` command calls the same `get_criterion_scores()` and `compute_weighted_score()` functions
used by the dashboard, so dashboard and CI always agree on the score.

## Data flow: a single run end-to-end

1. Agent code calls a `@trace`-decorated function. The `Tracer` context manager accumulates `Step`
   dicts as the agent calls tools and receives responses.
2. On exit (success or exception), `Tracer.save()` writes `trace.json`, then `ingest_trace_file()`
   POSTs to the FastAPI ingestion API. FastAPI inserts a `Run` row followed by one `Step` row per
   step.
3. The user runs `agentjudge judge <run_id>` (or clicks "Judge Now" in the dashboard).
   `judge_run()` loads the rows, iterates over rubric criteria, and calls Claude once per criterion
   with a tool-use schema. Each response is parsed into a `Score` row and committed to SQLite.
4. The Streamlit dashboard reads `Score` rows, calls `compute_weighted_score()`, and renders the
   step timeline, score cards, and rationale text.
5. In CI, `agentjudge check --baseline v1 --candidate v2 --min-score 0.8` queries the latest
   scored run per version, computes weighted scores for both, and exits 0 (pass) or 1 (fail).

## Key design decisions

### Tool-use over `response_format` for structured judge output

Anthropic's `response_format` JSON mode was introduced later and behaves differently across API
versions. Tool-use has been stable since the beginning of the Claude API and forces the model to
emit exactly one JSON object matching the declared schema. This makes score parsing deterministic
and avoids silent truncation of long rationale strings.

### SQLite over PostgreSQL

Zero external dependencies for local development. The database path is controlled by a single
`AGENTJUDGE_DB` environment variable, making it trivial to point different runs at different files
(e.g. one DB per CI job). Upgrading to PostgreSQL requires only a `DATABASE_URL` env var and a
driver swap — all query logic is SQLModel/SQLAlchemy and is dialect-agnostic.

### `StaticPool` for tests

Using an in-memory SQLite database with `StaticPool` means every test function gets a clean schema
with no temp-file creation or deletion. Tests are fast, isolated, and work on read-only CI
filesystems.

### Weights-must-sum-to-1.0 enforced at load time

`load_rubric()` raises `ValueError` immediately if weights do not sum to 1.0 (within a small float
tolerance). This fail-fast behaviour prevents spending API budget on a judging run that would
produce uninterpretable scores. The Rubric Editor page surfaces the same error inline so authors
catch it before saving.
