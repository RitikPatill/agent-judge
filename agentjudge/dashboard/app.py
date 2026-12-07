from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path

import streamlit as st
from sqlmodel import Session

from agentjudge.database import get_engine
from agentjudge.rubric import _default_rubric_path, load_rubric, validate_rubric_yaml
from agentjudge.dashboard.queries import (
    compute_weighted_score,
    get_criterion_scores,
    get_distinct_versions,
    get_latest_scored_run_id,
    get_run,
    get_scores_for_run,
    get_steps,
    list_runs,
)

DEFAULT_RUBRIC = _default_rubric_path()


@st.cache_resource
def _engine():
    from agentjudge.database import create_db_and_tables

    create_db_and_tables()
    return get_engine()


@contextmanager
def get_db_session():
    with Session(_engine()) as session:
        yield session


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------


def page_runs() -> None:
    st.title("Runs")

    search = st.text_input("Search task", "")
    status_filter = st.selectbox("Status", ["All", "pending", "running", "complete", "error"])

    with get_db_session() as session:
        all_runs = list_runs(session)

    if search:
        all_runs = [r for r in all_runs if search.lower() in r.task.lower()]
    if status_filter != "All":
        all_runs = [r for r in all_runs if r.status == status_filter]

    if not all_runs:
        st.info("No runs found.")
        return

    for run in all_runs:
        cols = st.columns([3, 1, 1, 1, 1])
        cols[0].write(f"**{run.task[:60]}**")
        cols[1].write(run.agent_version)
        cols[2].write(run.status)
        cols[3].write(str(run.started_at)[:19])
        if cols[4].button("View", key=f"view_{run.id}"):
            st.session_state["selected_run_id"] = run.id
            st.rerun()


def page_run_detail() -> None:
    run_id = st.session_state.get("selected_run_id")
    if not run_id:
        st.warning("No run selected. Go to the Runs page and click 'View' on a run.")
        return

    with get_db_session() as session:
        run = get_run(session, run_id)
        if run is None:
            st.error(f"Run {run_id} not found.")
            return
        steps = get_steps(session, run_id)
        scores = get_scores_for_run(session, run_id)

    st.title(run.task)
    c1, c2, c3 = st.columns(3)
    c1.metric("Agent Version", run.agent_version)
    c2.metric("Status", run.status)
    c3.metric("Started", str(run.started_at)[:19])

    st.divider()

    # Step timeline
    st.subheader("Step Timeline")
    if not steps:
        st.info("No steps recorded for this run.")
    else:
        for step in steps:
            label = f"Step {step.idx} · {step.type}"
            if step.tool_name:
                label += f" · {step.tool_name}"
            with st.expander(label):
                st.markdown("**Input**")
                try:
                    st.json(json.loads(step.input))
                except (json.JSONDecodeError, TypeError):
                    st.text(step.input)
                st.markdown("**Output**")
                try:
                    st.json(json.loads(step.output))
                except (json.JSONDecodeError, TypeError):
                    st.text(step.output)

    st.divider()

    # Scores section
    st.subheader("Scores")

    if st.button("Judge Now"):
        from agentjudge.judge import judge_run

        with get_db_session() as session:
            rubric = load_rubric(DEFAULT_RUBRIC)
            judge_run(run_id, rubric, session)
        st.rerun()

    if not scores:
        st.info("No scores yet — click 'Judge Now' to evaluate this run.")
    else:
        rubric = load_rubric(DEFAULT_RUBRIC)
        score_cols = st.columns(len(scores)) if len(scores) <= 4 else st.columns(4)
        for i, score in enumerate(scores):
            col = score_cols[i % len(score_cols)]
            col.metric(score.criterion, f"{score.score:.1f}")
        for score in scores:
            with st.expander(f"Rationale: {score.criterion}"):
                st.write(score.rationale)
                st.caption(f"Judge model: {score.judge_model}")

        weighted = compute_weighted_score(scores, rubric)
        max_score = 5.0 if rubric.scale == "1-5" else 1.0
        st.metric("Weighted Score", f"{weighted:.2f} / {max_score:.1f}")


def page_compare() -> None:
    import pandas as pd

    st.title("Compare Versions")

    with get_db_session() as session:
        versions = get_distinct_versions(session)

    if len(versions) < 2:
        st.info("Need at least two versions with scored runs to compare.")
        return

    col1, col2 = st.columns(2)
    baseline_ver = col1.selectbox("Baseline version", versions, key="compare_baseline")
    candidate_ver = col2.selectbox("Candidate version", versions, index=1, key="compare_candidate")

    with get_db_session() as session:
        baseline_run_id = get_latest_scored_run_id(session, baseline_ver)
        candidate_run_id = get_latest_scored_run_id(session, candidate_ver)

    if baseline_run_id is None:
        st.warning(f"No scored runs found for baseline version '{baseline_ver}'.")
        return
    if candidate_run_id is None:
        st.warning(f"No scored runs found for candidate version '{candidate_ver}'.")
        return

    with get_db_session() as session:
        baseline_scores = get_criterion_scores(session, baseline_run_id)
        candidate_scores = get_criterion_scores(session, candidate_run_id)

    all_criteria = sorted(set(baseline_scores) | set(candidate_scores))
    rows = []
    for criterion in all_criteria:
        b = baseline_scores.get(criterion, 0.0)
        c = candidate_scores.get(criterion, 0.0)
        delta = c - b
        rows.append({"criterion": criterion, "baseline": b, "candidate": c, "delta": delta, "regressed": delta < 0})

    df = pd.DataFrame(rows)

    def _highlight_delta(val):
        return "background-color: #ffcccc" if val < 0 else ""

    styled = df.style.applymap(_highlight_delta, subset=["delta"])
    st.dataframe(styled, use_container_width=True)

    st.divider()

    rubric = load_rubric(DEFAULT_RUBRIC)
    with get_db_session() as session:
        baseline_score_objs = get_scores_for_run(session, baseline_run_id)
        candidate_score_objs = get_scores_for_run(session, candidate_run_id)

    baseline_weighted = compute_weighted_score(baseline_score_objs, rubric)
    candidate_weighted = compute_weighted_score(candidate_score_objs, rubric)
    max_score = 5.0 if rubric.scale == "1-5" else 1.0
    baseline_norm = baseline_weighted / max_score
    candidate_norm = candidate_weighted / max_score
    delta_norm = candidate_norm - baseline_norm

    m1, m2, m3 = st.columns(3)
    m1.metric("Baseline weighted", f"{baseline_norm:.3f}")
    m2.metric("Candidate weighted", f"{candidate_norm:.3f}")
    m3.metric("Delta", f"{delta_norm:+.3f}", delta_color="normal")


def page_rubric_editor() -> None:
    st.title("Rubric Editor")

    try:
        default_yaml = DEFAULT_RUBRIC.read_text()
    except FileNotFoundError:
        default_yaml = "# rubric YAML not found\n"

    yaml_text = st.text_area("YAML", value=default_yaml, height=400)

    if st.button("Validate"):
        ok, msg = validate_rubric_yaml(yaml_text)
        if ok:
            st.success(msg)
        else:
            st.error(msg)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> None:
    st.set_page_config(page_title="AgentJudge", layout="wide")
    st.sidebar.title("AgentJudge")

    page = st.sidebar.radio("Page", ["Runs", "Run Detail", "Rubric Editor", "Compare"])

    if page == "Runs":
        page_runs()
    elif page == "Run Detail":
        page_run_detail()
    elif page == "Rubric Editor":
        page_rubric_editor()
    else:
        page_compare()


main()
