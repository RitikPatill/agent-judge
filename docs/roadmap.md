# Roadmap

This document describes potential future directions for AgentJudge. Items are written in
present-future tense ("a future module would…") — these are living signals for contributors, not
committed sprint deliverables.

---

## Near-term

### OpenTelemetry ingest

The `@trace` decorator today is AgentJudge-specific: you have to annotate your agent code
explicitly. A future `agentjudge.otel` module would implement an OpenTelemetry `SpanProcessor` that
translates OTel spans → `Step` objects, letting any OTel-instrumented agent (LangChain, LlamaIndex,
AutoGen, custom) feed AgentJudge without code changes.

The ingestion API already accepts the right shape; only the translator layer is missing. The
implementation would look roughly like:

```python
class AgentJudgeSpanProcessor(SpanProcessor):
    def on_end(self, span: ReadableSpan) -> None:
        step = span_to_step(span)   # translate OTel attributes → Step dict
        ingest_step(step)           # POST to AgentJudge ingestion API
```

This would make AgentJudge a zero-code-change drop-in for any team already using OpenTelemetry.

---

## Medium-term

### PostgreSQL backend

The only SQLite-specific code is in `database.py`: the engine URL and the `StaticPool` swap for
tests. Replacing `sqlite:///agentjudge.db` with a `DATABASE_URL` environment variable and adding
`asyncpg` + `alembic` as dependencies would unlock:

- Concurrent agent runs writing to the same database (SQLite's writer lock becomes a bottleneck
  beyond a handful of parallel runs)
- Hosted team deployments where multiple engineers share one evaluation database
- Alembic migrations for schema evolution without data loss

All query logic is SQLModel/SQLAlchemy and is already dialect-agnostic; the migration would be
mechanical.

### Async judge runner

The current `judge_run()` is synchronous and calls the Anthropic API once per criterion in a serial
loop. With `asyncio` + `anthropic.AsyncAnthropic`, all criteria could be scored in parallel:

```python
async def judge_run_async(run_id, rubric, session):
    tasks = [score_criterion(run, steps, c) for c in rubric.criteria]
    scores = await asyncio.gather(*tasks)
```

For a rubric with four criteria, this would cut wall-clock judge time by roughly 4×. The `Score`
table schema and all downstream queries are already written to handle the results regardless of
insertion order.

---

## Long-term

### Multi-judge ensembles

Instead of a single Claude call per criterion, a future ensemble mode would run N judge calls
(different temperatures, different models, or both) and aggregate with majority vote or score
averaging. This reduces single-model variance and surfaces cases where the rubric criterion is
ambiguous.

The `Score` table already has a `judge_model` column anticipating this: each judge in the ensemble
would write its own `Score` row, and the aggregation step would group by `(run_id, criterion)` and
compute the ensemble result. No schema change required.

### Web UI beyond Streamlit

Streamlit is fast to build but has limitations: no real URL routing, limited interactivity, and
difficult to embed in other tools. A future web UI would be a lightweight React or HTMX frontend
backed by the existing FastAPI ingestion API (extended with read endpoints). The dashboard query
functions in `dashboard/queries.py` already return plain Python objects that map cleanly to JSON
responses.

---

## Out of scope (forever)

- **Training / fine-tuning / RL**: AgentJudge evaluates agents; it does not train them. Use the
  scores as a signal in your own training pipeline if needed.
- **Real-time production APM**: AgentJudge is an offline/batch evaluation harness. For
  production observability, use OpenTelemetry Collector + Jaeger or a commercial APM tool.
- **Multi-tenant auth**: AgentJudge is a single-user local tool. Adding auth would add complexity
  with no benefit for the target use case.
- **Cloud hosting**: There is intentionally no paid backend. The only cloud dependency is the
  Anthropic API for the judge LLM calls.
