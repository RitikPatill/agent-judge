# AgentJudge

**LLM agent evaluation harness — rubric-driven, local-first.**

## Why it exists

Most agent projects in 2026 are expensive loops with no measurement discipline. Teams ship, something degrades, nobody notices until a user complains. AgentJudge is the smallest useful answer to *"how do you know your agent got better?"* — a rubric engine, a judge, a dashboard, and a regression gate you can wire into CI.

You point it at an agent run (live via SDK decorator or batch via JSON trace), define a YAML rubric of weighted criteria, and it uses an LLM-as-judge to score each step and the overall trajectory. A Streamlit dashboard shows runs, per-step score timelines, failure drill-downs, and version-vs-version regression diffs.

## Demo

![Dashboard](docs/screenshot.png)
<!-- TODO: replace docs/screenshot.png with a real dashboard capture -->

![End-to-end demo](docs/demo.gif)
<!-- TODO: replace docs/demo.gif with a real asciinema or screen recording -->

## Status

**M7 shipped.** End-to-end demo script + placeholder dashboard assets.

What works right now:

- `pyproject.toml` — package metadata, entry-point `agentjudge`, optional `[dev]` extras (pytest, ruff, black, pre-commit); `streamlit>=1.35` in core dependencies
- `Makefile` — `make test`, `make lint`, `make fmt` targets
- `.pre-commit-config.yaml` — ruff + black hooks run on every commit
- `agentjudge/models.py` — SQLModel table classes: `Run`, `Step`, `Rubric`, `Score`
- `agentjudge/database.py` — SQLite engine factory (lru-cached, StaticPool for in-memory), `create_db_and_tables`, `get_session`
- `agentjudge/schemas.py` — Pydantic request/response models: `RunCreate`, `StepIn`, `TraceFile`
- `agentjudge/api.py` — FastAPI app: `POST /runs`, `POST /runs/{id}/steps`, `GET /runs`, `GET /runs/{id}`
- `agentjudge/ingest.py` — `ingest_trace_file(path, status=)` for batch JSON trace ingestion
- `agentjudge/cli.py` — `agentjudge ingest <trace.json>`, `agentjudge runs`, `agentjudge judge <run_id>`, `agentjudge check --baseline --candidate --min-score` commands
- `agentjudge/trace.py` — `Tracer` class and `@trace` decorator; saves JSON trace + ingests to SQLite on exit (even on exception)
- `agentjudge/rubric.py` — `RubricSpec`/`Criterion` dataclasses, `load_rubric(path)` loader with validation, `save_rubric_to_db`, `validate_rubric_yaml` for in-browser validation
- `agentjudge/rubrics/default.yaml` — default rubric: correctness (0.4), tool_selection (0.3), efficiency (0.2), faithfulness (0.1)
- `agentjudge/judge.py` — `judge_run(run_id, rubric, session)` calls Claude via tool use for guaranteed structured output, persists `Score` rows; `shuffle_ab` for positional-bias mitigation
- `agentjudge/samples/research_agent.py` — ReAct agent using Anthropic SDK with `web_search` stub + `calculator` tools; `--agent-version` flag for version labelling
- `agentjudge/samples/generate_traces.py` — seeds the demo DB with 5 canned task traces
- `agentjudge/samples/run_demo.py` — end-to-end demo driver: runs agent v1+v2, judges both, prints regression check
- `agentjudge/dashboard/queries.py` — read-only DB helpers: `list_runs`, `get_run`, `get_steps`, `get_scores_for_run`, `compute_weighted_score`, `get_distinct_versions`, `get_latest_scored_run_id`, `get_criterion_scores`
- `agentjudge/dashboard/app.py` — four-page Streamlit app:
  - **Runs** — filterable list (task search, status selector); click View to open detail
  - **Run Detail** — header metrics, step timeline with tool-call expanders (JSON input/output), score cards per criterion, rationale popovers, weighted overall score, one-click Judge Now button
  - **Rubric Editor** — YAML text area pre-loaded with the default rubric, Validate button with inline pass/fail feedback
  - **Compare** — pick baseline and candidate version from dropdowns; per-criterion delta table with regressed rows highlighted red; overall weighted score metrics
- `docs/ci-example.yml` — annotated GitHub Actions workflow showing the eval gate wired into CI (copy to `.github/workflows/eval.yml` to enable)
- `docs/screenshot.png` — dashboard screenshot placeholder (replace with real capture)
- `docs/demo.gif` — demo GIF placeholder (replace with real recording)
- `record_demo.sh` — one-command demo: runs agent v1+v2, judges both, checks regression, prints dashboard launch hint
- `tests/test_api.py` — 5 endpoint tests with in-memory SQLite
- `tests/test_ingest.py` — 3 ingestor tests (happy path, step count, type coercion)
- `tests/test_trace.py` — 4 tracer tests (accumulation, save, decorator injection, DB round-trip)
- `tests/test_rubric.py` — 5 rubric tests (load, weight sum, bad weights, bad scale, DB round-trip)
- `tests/test_judge.py` — 4 judge tests (4 scores returned, DB persistence, pass_fail clamping, shuffle_ab)
- `tests/test_dashboard_queries.py` — 8 dashboard query tests (list runs, step ordering, run-level score filtering, weighted score math, rubric YAML validation)
- `tests/test_check.py` — 7 CI-gate tests (distinct versions, scored-run lookup, criterion scores, check pass, check fail below threshold, check fail missing version)
- `tests/test_demo.py` — 3 M7 smoke tests (check passes with seeded data, regression detected, placeholder assets exist)
- `LICENSE` — MIT
- `.gitignore` — standard Python ignore rules

### Try it

```bash
pip install -e ".[dev]"

# Full end-to-end demo (requires ANTHROPIC_API_KEY)
bash record_demo.sh

# Or step by step:
# Run sample agent (requires ANTHROPIC_API_KEY)
python -m agentjudge.samples.research_agent --task "What is 15% of 847?"
python -m agentjudge.samples.research_agent --task "What is 15% of 847?" --agent-version v2

# Generate demo traces for 5 canned tasks
python -m agentjudge.samples.generate_traces

# Start the API server
uvicorn agentjudge.api:app --reload

# Or use the CLI to ingest a trace file and judge it
agentjudge ingest tests/fixtures/sample_trace.json
agentjudge runs
agentjudge judge <run_id>                     # uses default rubric
agentjudge judge <run_id> --rubric my.yaml    # custom rubric

# CI regression gate — exits 1 if v2 normalized score < 0.8
agentjudge check --baseline v1 --candidate v2 --min-score 0.8

# Start the Streamlit dashboard (includes Compare page for A/B diff)
streamlit run agentjudge/dashboard/app.py
```

### YAML rubric format

```yaml
name: my_rubric
scale: "1-5"      # or "pass_fail"
criteria:
  - name: correctness
    weight: 0.4
    description: "Is the final answer factually correct and complete?"
    prompt: null  # optional judge-prompt override
  - name: efficiency
    weight: 0.6
    description: "Did the agent avoid unnecessary steps?"
    prompt: null
```

Weights must sum to 1.0. Scale must be `"1-5"` or `"pass_fail"`.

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
| M3 ✓ | `@trace` decorator + sample ReAct agent seeding demo traces |
| M4 ✓ | Rubric DSL + judge runner: YAML rubric loader, Claude-as-judge with tool-use structured output, `agentjudge judge` CLI |
| M5 ✓ | Streamlit dashboard: runs list with filters, step timeline, tool-call expanders, score cards with rationale, weighted overall score, rubric editor with validation |
| M6 ✓ | Version compare dashboard + CI regression gate: Compare page, `agentjudge check`, `docs/ci-example.yml` |
| M7 ✓ | End-to-end demo: `record_demo.sh`, `run_demo.py`, placeholder screenshot/GIF, smoke tests |
