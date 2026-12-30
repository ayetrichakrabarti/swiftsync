"""Activity page — operational actions, workflow state, and immutable audit log."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.config import DEFAULT_DB_PATH
from src.money import format_usd
from src.service import get_exceptions, get_ingestion_history
from src.workflow import (
    WORKFLOW_ACTIONS,
    apply_workflow_action,
    get_audit_log,
    get_verified_recovery_summary,
    get_workflow_states,
)
from ui.components import (
    badge_html,
    navigate_to,
    render_divider,
    render_page_header,
    render_section_header,
)
from ui.theme import MUTED_GRAPHITE


def render_activity() -> None:
    render_page_header(
        eyebrow="Operational Workflow  ·  Audit Trail",
        title="Track approvals separately from recovered cash.",
        subtitle=(
            "Approve disputes, escalate stalled shipments, mark exceptions resolved, or record "
            "verified recovered dollars. Approving a dispute never counts as cash recovered."
        ),
    )

    rec_sum = get_verified_recovery_summary(DEFAULT_DB_PATH)
    s1, s2, s3, s4 = st.columns(4, gap="medium")
    with s1:
        st.markdown(
            f'<div class="ss-kpi-card"><div class="ss-kpi-label">Verified Recovered</div>'
            f'<div class="ss-kpi-value">{format_usd(rec_sum["verified_cents"])}</div>'
            f'<div class="ss-kpi-sub">{rec_sum["verified_count"]} verified claim(s)</div></div>',
            unsafe_allow_html=True,
        )
    with s2:
        st.markdown(
            f'<div class="ss-kpi-card"><div class="ss-kpi-label">Disputes Approved</div>'
            f'<div class="ss-kpi-value">{rec_sum["approved_count"]}</div>'
            f'<div class="ss-kpi-sub">$0.00 counted as recovered</div></div>',
            unsafe_allow_html=True,
        )
    with s3:
        st.markdown(
            f'<div class="ss-kpi-card"><div class="ss-kpi-label">Escalated</div>'
            f'<div class="ss-kpi-value">{rec_sum["escalated_count"]}</div>'
            f'<div class="ss-kpi-sub">Active carrier trace</div></div>',
            unsafe_allow_html=True,
        )
    with s4:
        st.markdown(
            f'<div class="ss-kpi-card"><div class="ss-kpi-label">Resolved</div>'
            f'<div class="ss-kpi-value">{rec_sum["resolved_count"]}</div>'
            f'<div class="ss-kpi-sub">Closed without payout flag</div></div>',
            unsafe_allow_html=True,
        )

    render_divider()

    # Action form
    exceptions = get_exceptions(DEFAULT_DB_PATH)
    if not exceptions:
        st.info("No exceptions found in database.")
        return

    exc_map = {e["exception_id"]: e for e in exceptions}
    exc_ids = list(exc_map.keys())
    pref = st.session_state.get("selected_exception_id", "")
    default_idx = exc_ids.index(pref) if pref in exc_ids else 0
    wf_states = get_workflow_states(DEFAULT_DB_PATH)

    render_section_header(
        "Record an operational action",
        "Every state transition writes an immutable record to action_audit_log in SQLite.",
    )
    a1, a2 = st.columns([2.2, 1.3], gap="medium")
    with a1:
        selected_exc_id = st.selectbox(
            "Exception",
            exc_ids,
            index=default_idx,
            format_func=lambda eid: (
                f"{eid} · {exc_map[eid]['carrier']} · "
                f"{format_usd(exc_map[eid]['dedup_confirmed_cents'] + exc_map[eid]['dedup_estimated_cents'])} "
                f"[{wf_states.get(eid, {}).get('workflow_state', 'OPEN')}]"
            ),
        )
        exc_obj = exc_map[selected_exc_id]
        st.session_state["selected_exception_id"] = selected_exc_id
        current_state = wf_states.get(selected_exc_id, {}).get("workflow_state", "OPEN")
        st.caption(
            f"Current state: **{current_state}** · Order: `{exc_obj['order_id'] or '—'}` · "
            f"{exc_obj['summary']}"
        )
        note = st.text_input("Action note / reference", placeholder="e.g., Sent dispute ticket #4412 to ApexFreight AR")

    with a2:
        action_choice = st.selectbox("Action", list(WORKFLOW_ACTIONS.keys()))
        actor = st.text_input("Actor", value="Operations Analyst")
        verified_dollars = 0.0
        if action_choice == "Mark Recovery Verified":
            default_usd = (exc_obj["dedup_confirmed_cents"] + exc_obj["dedup_estimated_cents"]) / 100.0
            verified_dollars = st.number_input(
                "Verified recovered amount (USD)",
                min_value=0.0,
                value=float(round(default_usd, 2)),
                step=10.0,
            )
        else:
            st.markdown(
                f'<div style="font-size:0.77rem; color:{MUTED_GRAPHITE}; margin:0.4rem 0 0.65rem 0;">'
                f'{badge_html("Approval ≠ Recovered", "review")} Only <em>Mark Recovery Verified</em> records cash recovered.'
                f'</div>',
                unsafe_allow_html=True,
            )

        b_submit, b_open = st.columns(2)
        with b_submit:
            if st.button("Record Action", type="primary", width="stretch"):
                res = apply_workflow_action(
                    selected_exc_id,
                    action_choice,
                    db_path=DEFAULT_DB_PATH,
                    actor=actor,
                    note=note,
                    verified_recovery_cents=int(round(verified_dollars * 100)),
                )
                st.success(f"Recorded: {res['previous_state']} → {res['new_state']}.")
                st.rerun()
        with b_open:
            if exc_obj["order_id"] and st.button("Inspect Order", width="stretch"):
                navigate_to("Investigate", order_id=exc_obj["order_id"], exception_id=selected_exc_id)

    render_divider()

    tab_log, tab_ingest = st.tabs(["Action Audit Log", "Ingestion Run History"])
    with tab_log:
        audit_rows = get_audit_log(DEFAULT_DB_PATH)
        if not audit_rows:
            st.markdown(
                '<div class="ss-empty-state">No operational actions recorded yet. Submit an action above to populate the immutable audit trail.</div>',
                unsafe_allow_html=True,
            )
        else:
            st.dataframe(
                pd.DataFrame([
                    {
                        "Audit ID": r["audit_id"],
                        "Exception ID": r["exception_id"],
                        "Action": r["action"],
                        "Previous State": r["previous_state"],
                        "New State": r["new_state"],
                        "Verified Recovery": format_usd(r["verified_recovery_cents"]),
                        "Actor": r["actor"],
                        "Note": r["note"] or "—",
                        "Timestamp": r["created_at"],
                    }
                    for r in audit_rows
                ]),
                width="stretch",
                hide_index=True,
                height=300,
            )

    with tab_ingest:
        runs = get_ingestion_history(DEFAULT_DB_PATH)
        if runs:
            st.dataframe(
                pd.DataFrame([
                    {
                        "Run ID": r["run_id"],
                        "Source": r["source_system"],
                        "Input": r["total_input_records"],
                        "Inserted": r["inserted_records"],
                        "Dup Skipped": r["duplicate_skipped"],
                        "Quarantined": r["quarantined_records"],
                        "Flagged": r["flagged_records"],
                        "Timestamp": r["run_timestamp"],
                    }
                    for r in runs
                ]),
                width="stretch",
                hide_index=True,
                height=260,
            )

    st.markdown(
        f'<div class="ss-card-muted" style="font-size:0.79rem; margin-top:1rem;">'
        f'<strong>Deployment Persistence Note (Streamlit Community Cloud):</strong> '
        f'Local SQLite files live inside an ephemeral container filesystem. Changes made through '
        f'operational actions or quarantine replay persist during the active session/container lifecycle '
        f'but reset on app redeploy or container sleep. Production deployments should swap SQLite for '
        f'a managed PostgreSQL database.'
        f'</div>',
        unsafe_allow_html=True,
    )
