"""Activity page — operational actions, workflow state, and immutable audit log."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.config import DEFAULT_DB_PATH
from src.money import format_usd, parse_money_to_cents
from src.service import get_exceptions, get_ingestion_history
from src.workflow import (
    allowed_actions,
    apply_workflow_action,
    get_audit_log,
    get_verified_recovery_summary,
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
        eyebrow="Operations   /   Audit trail",
        title="Activity",
        subtitle="Record decisions and verify receipts against the outstanding balance.",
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
            f'<div class="ss-kpi-sub">Flagged for follow-up</div></div>',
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

    if message := st.session_state.pop("activity_confirmation", None):
        st.success(message)

    # Action form
    exceptions = get_exceptions(DEFAULT_DB_PATH)
    if not exceptions:
        st.info("No exceptions found in the current reconciliation.")
    else:
        _action_form(exceptions)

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
                        "Receipt added": format_usd(r["receipt_delta_cents"]) if r["receipt_delta_cents"] is not None else "Legacy",
                        "Cumulative verified": format_usd(r["verified_recovery_cents"]),
                        "Actor": r["actor"],
                        "Note": r["note"] or "—",
                        "Timestamp": r["created_at"],
                        "Exception at action": r["exception_snapshot"] or "Legacy entry",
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


def _action_form(exceptions):
    exc_map = {e["exception_id"]: e for e in exceptions}
    exc_ids = list(exc_map.keys())
    pref = st.session_state.get("selected_exception_id", "")
    default_idx = exc_ids.index(pref) if pref in exc_ids else 0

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
                f"[{exc_map[eid]['state']}]"
            ),
        )
        exc_obj = exc_map[selected_exc_id]
        st.session_state["selected_exception_id"] = selected_exc_id
        current_state = exc_obj["state"]
        st.caption(
            f"Current state: **{current_state}** · Order: `{exc_obj['order_id'] or '—'}` · "
            f"{exc_obj['summary']}"
        )
    with a2:
        choices = allowed_actions(exc_obj)
        action_choice = st.selectbox("Action", choices or ["Fully recovered"], disabled=not choices,
                                     key=f"action_{selected_exc_id}_{current_state}")
    with a1:
        financial = action_choice in ("Approve Dispute", "Mark Recovery Verified")
        note = st.text_input(
            "Evidence reference (required)" if financial else "Action note / reference",
            placeholder="Credit memo, receipt or dispute reference" if financial else "Reason or next step",
            key=f"note_{selected_exc_id}_{action_choice}_{exc_obj['paid_cents']}",
        )
    with a2:
        actor = st.text_input("Actor", value="Operations Analyst")
        if action_choice == "Mark Recovery Verified":
            verified_dollars = st.text_input(
                "Cumulative verified amount (USD)",
                key=f"receipt_{selected_exc_id}_{exc_obj['paid_cents']}",
                help="Include prior receipts. Enter dollars with at most two decimal places.",
            )
            st.caption(f"Verified {format_usd(exc_obj['paid_cents'])} · "
                       f"Limit {format_usd(exc_obj['dedup_confirmed_cents'])}")
        else:
            st.markdown(
                f'<div style="font-size:0.77rem; color:{MUTED_GRAPHITE}; margin:0.4rem 0 0.65rem 0;">'
                f'{badge_html("Approval ≠ Recovered", "review")} Only <em>Mark Recovery Verified</em> records cash recovered.'
                f'</div>',
                unsafe_allow_html=True,
            )

        b_submit, b_open = st.columns(2)
        with b_submit:
            if st.button("Record Action", type="primary", width="stretch", disabled=not choices):
                try:
                    amount = 0
                    if action_choice == "Mark Recovery Verified":
                        amount, _ = parse_money_to_cents(verified_dollars, "USD", allow_zero=False)
                    res = apply_workflow_action(
                        selected_exc_id, action_choice, db_path=DEFAULT_DB_PATH,
                        actor=actor, note=note, verified_recovery_cents=amount,
                    )
                except (ValueError, ArithmeticError) as exc:
                    st.error(str(exc))
                    return
                st.session_state.activity_confirmation = (
                    f"{selected_exc_id} · {res['action']} recorded · "
                    f"{res['previous_state']} → {res['new_state']} · {res['timestamp']}"
                )
                st.rerun()
        with b_open:
            if exc_obj["order_id"] and st.button("Inspect Order", width="stretch"):
                navigate_to("Investigate", carrier="All", tier="All", exception_type="All", order_id=exc_obj["order_id"], exception_id=selected_exc_id)
