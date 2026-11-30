# AgentJudge

**LLM agent evaluation harness — rubric-driven, local-first.**

## Why it exists

Most agent projects in 2026 are expensive loops with no measurement discipline. Teams ship, something degrades, nobody notices until a user complains. AgentJudge is the smallest useful answer to *"how do you know your agent got better?"* — a rubric engine, a judge, a dashboard, and a regression gate you can wire into CI.

You point it at an agent run (live via SDK decorator or batch via JSON trace), define a YAML rubric of weighted criteria, and it uses an LLM-as-judge to score each step and the overall trajectory. A Streamlit dashboard shows runs, per-step score timelines, failure drill-downs, and version-vs-version regression diffs.

## Status

**M1 shipped.** The repo skeleton is in place and the toolchain is wired up.
Everything listed below under M1 is functional; nothing beyond it is yet implemented.

What works right now:

- `pyproject.toml` — package metadata, entry-point `agentjudge`, optional `[dev]` extras (pytest, ruff, black, pre-commit)
- `Makefile` — `make test`, `make lint`, `make fmt` targets
- `.pre-commit-config.yaml` — ruff + black hooks run on every commit
- `agentjudge/` package — importable stub (`agentjudge.__version__` placeholder, `cli.py` stub)
- `tests/test_scaffold.py` — smoke test confirming the package imports cleanly
- `LICENSE` — MIT
- `.gitignore` — standard Python ignore rules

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
| M2 | Data model: SQLite via SQLModel, Run/Step/Rubric/Score schemas |
| M3 | Trace ingestion: `@trace` decorator + FastAPI ingest endpoint |
| M4 | Rubric DSL: YAML rubric format, parser, validation |
| M5 | Judge runner: Claude-as-judge with structured output, scoring logic |
| M6 | CLI: `agentjudge check` CI gate, `agentjudge run` commands |
| M7 | Streamlit dashboard: runs list, step timeline, rationale panel, A/B diff |
| M8 | Sample agent: ReAct agent demo generating real traces end-to-end |
