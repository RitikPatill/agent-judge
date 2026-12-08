# AgentJudge

> Local eval harness that ingests agent traces, scores them against YAML rubrics via LLM-as-judge, and diffs agent versions in a web dashboard.

<!-- TODO: replace with a 5-10 second demo gif. Record with ScreenToGif on
     Windows or peek on macOS. Save to docs/demo.gif and update path here. -->
![demo](docs/demo.gif)

## What it is

AgentJudge is a local-first evaluation harness for LLM agents. You point it at an agent run — either
live via a `@trace` decorator or in batch via a JSON trace file — define a YAML rubric of weighted
criteria, and it uses Claude as an LLM-judge to score each step and the overall trajectory. Each
criterion is scored in its own API call so scores never bleed across criteria, and structured output
enforcement means you never get a malformed result.

A Streamlit dashboard shows all runs, per-step score timelines, judge rationale panels, and a
side-by-side version-compare view. A `agentjudge check` CLI command exits non-zero when a candidate
version regresses below a threshold, making it a drop-in CI regression gate.

## Quickstart

```bash
git clone https://github.com/RitikPatill/agent-judge.git
cd agent-judge
pip install -e ".[dev]"
export ANTHROPIC_API_KEY=sk-...
python -m agentjudge.samples.run_demo   # seeds two traced runs (v1 + v2) and judges them
agentjudge dashboard                    # opens Streamlit at http://localhost:8501
```

Requires Python 3.10+. No external services beyond the Anthropic API.

## Usage

**Run the sample agent** to generate real traces:

```bash
python -m agentjudge.samples.research_agent --task "What is the GDP of Germany in 2024?"
```

**Ingest a JSON trace** you already have:

```bash
agentjudge ingest path/to/trace.json
```

**Judge a run** against a rubric:

```bash
agentjudge judge <run-id> --rubric agentjudge/rubrics/default.yaml
```

**Open the dashboard** to explore runs, drill into step timelines, and compare two agent versions
side-by-side. The Compare page shows per-criterion deltas so you can see exactly which steps
regressed and read the judge's rationale for each score.

**Gate on regression in CI:**

```bash
agentjudge check --baseline v1 --candidate v2 --min-score 0.8
# exits 1 if the candidate's normalized weighted score falls below 0.8
```

A ready-made GitHub Actions workflow is in `docs/ci-example.yml`.

**Write a rubric** — a minimal two-criterion YAML:

```yaml
name: my_rubric
scale: "1-5"
criteria:
  - name: correctness
    weight: 0.6
    description: "Is the final answer factually correct and complete?"
  - name: efficiency
    weight: 0.4
    description: "Did the agent avoid unnecessary steps?"
```

Weights must sum to 1.0. The Rubric Editor page in the dashboard validates this before any API call
is made. Set `prompt:` on a criterion to override the default judge prompt for that criterion.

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

See [docs/architecture.md](docs/architecture.md) for a deeper walkthrough of each component and the
end-to-end data flow.

## Project structure

```
agentjudge/          core package
  api.py             FastAPI ingestion endpoints
  cli.py             Typer CLI (ingest, judge, check, runs, dashboard)
  judge.py           LLM-as-judge runner (Claude, structured output)
  rubric.py          YAML rubric loader and validator
  trace.py           @trace decorator for live agent instrumentation
  models.py          SQLModel data model (Run, Step, Rubric, Score)
  dashboard/         Streamlit app (runs list, step timeline, compare view)
  rubrics/           Bundled default rubric YAML
  samples/           Sample ReAct agent and demo runner
docs/                Architecture doc, CI workflow template, roadmap
tests/               Pytest suite (unit + integration)
```

## Roadmap

- [ ] OpenTelemetry ingest: `AgentJudgeSpanProcessor` to accept any OTel-instrumented agent without code changes
- [ ] PostgreSQL backend: swap `DATABASE_URL` env var; all query logic is already dialect-agnostic
- [ ] Async judge runner: parallel criterion scoring with `asyncio.gather`, ~4x wall-clock reduction for a four-criterion rubric
- [ ] Multi-judge ensembles: N judge calls per criterion aggregated by majority vote; `judge_model` column already in the schema
- [ ] Web UI beyond Streamlit: lightweight React or HTMX frontend backed by the existing FastAPI layer

## License

MIT — see LICENSE.

---

Built autonomously by [autodev](https://github.com/RitikPatill/autodev),
a multi-agent orchestrator I designed. Each commit in this repo was
authored by me; the implementation work was performed by Sonnet under
the orchestrator's control. Read the orchestrator's README to see how.
