"""Data Integrity — Smart Repair Studio & Dirty-Feed Simulator."""

from __future__ import annotations

import json
from html import escape

import pandas as pd
import streamlit as st

from src.config import DEFAULT_DB_PATH
from src.money import format_usd
from src.service import get_data_health_summary, get_quarantine_records
from src.workflow import (
    get_quarantine_audit_log,
    replay_quarantined_record,
    run_dirty_feed_simulation,
    suggest_quarantine_correction,
)
from ui.components import (
    badge_html,
    render_divider,
    render_page_header,
    render_section_header,
)
from ui.theme import MUTED_GRAPHITE


def render_data_integrity() -> None:
    render_page_header(
        eyebrow="Operations   /   Data integrity",
        title="Smart Repair Studio",
        subtitle="Correct quarantined records or test a feed change in the isolated simulator.",
    )

    if message := st.session_state.pop("repair_confirmation", None):
        st.success(message)
    health = get_data_health_summary(DEFAULT_DB_PATH)
    m1, m2, m3, m4 = st.columns(4, gap="medium")
    with m1:
        st.markdown(
            f'<div class="ss-kpi-card"><div class="ss-kpi-label">Valid Ingestion Rate</div>'
            f'<div class="ss-kpi-value">{health["valid_ingestion_rate_pct"]:.1f}%</div>'
            f'<div class="ss-kpi-sub">{health["erp_orders"] + health["tracking_events"] + health["carrier_invoices"]} clean rows</div></div>',
            unsafe_allow_html=True,
        )
    with m2:
        st.markdown(
            f'<div class="ss-kpi-card"><div class="ss-kpi-label">Quarantined</div>'
            f'<div class="ss-kpi-value risk">{health["quarantined_total"]}</div>'
            f'<div class="ss-kpi-sub">ERP {health["quarantined_by_source"].get("ERP", 0)} · TRK {health["quarantined_by_source"].get("TRACKING", 0)} · INV {health["quarantined_by_source"].get("INVOICE", 0)}</div></div>',
            unsafe_allow_html=True,
        )
    with m3:
        st.markdown(
            f'<div class="ss-kpi-card"><div class="ss-kpi-label">Missing Carrier Flags</div>'
            f'<div class="ss-kpi-value">{health["flagged_erp"] + health["flagged_tracking"] + health["flagged_invoices"]}</div>'
            f'<div class="ss-kpi-sub">Preserved as UNKNOWN_CARRIER</div></div>',
            unsafe_allow_html=True,
        )
    with m4:
        st.markdown(
            f'<div class="ss-kpi-card"><div class="ss-kpi-label">Orphans & Conflicts</div>'
            f'<div class="ss-kpi-value">{health["orphan_tracking"] + health["orphan_invoices"] + health["status_conflicts"]}</div>'
            f'<div class="ss-kpi-sub">{health["orphan_invoices"]} inv · {health["orphan_tracking"]} trk · {health["status_conflicts"]} conflicts</div></div>',
            unsafe_allow_html=True,
        )

    render_divider()

    tab_repair, tab_sim, tab_audit = st.tabs([
        f"Repair queue ({health['quarantined_total']})",
        "Dirty-Feed Simulator",
        "Repair history",
    ])

    with tab_repair:
        src_filter = st.selectbox("Filter by source system", ["All", "ERP", "TRACKING", "INVOICE"])
        q_records = get_quarantine_records(DEFAULT_DB_PATH, source_system=src_filter)
        if not q_records:
            st.info("No quarantined records remain for this filter.")
        else:
            q_df = pd.DataFrame([
                {
                    "ID": q["quarantine_id"],
                    "Source": q["source_system"],
                    "Record ID": q["source_record_id"] or "—",
                    "Error Reason": q["error_reason"],
                    "Quarantined At": q["quarantined_at"],
                }
                for q in q_records
            ])
            st.dataframe(q_df, width="stretch", hide_index=True, height=220)

            render_section_header(
                "Edit & replay a quarantined record",
                "Suggestions are deterministic schema rules only. Ambiguous values require human approval.",
            )
            q_map = {q["quarantine_id"]: q for q in q_records}
            selected_qid = st.selectbox(
                "Select quarantine record to inspect",
                list(q_map.keys()),
                format_func=lambda qid: f"#{qid} · {q_map[qid]['source_system']} · {q_map[qid]['source_record_id'] or 'NO_ID'} — {q_map[qid]['error_reason'][:60]}",
            )
            rec = q_map[selected_qid]
            suggestion = suggest_quarantine_correction(rec)

            col_orig, col_edit = st.columns(2, gap="medium")
            with col_orig:
                st.markdown(f"**Original quarantined payload** {badge_html('Immutable', 'estimated')}", unsafe_allow_html=True)
                st.markdown(
                    f'<div class="ss-passport ss-passport-risk" style="padding:0.65rem 0.9rem; margin:0.35rem 0 0.6rem 0; font-size:0.83rem;">'
                    f'<strong style="color:#A34335;">Failure reason:</strong> {escape(rec["error_reason"])}'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                st.code(json.dumps(json.loads(rec["raw_payload"]), indent=2), language="json", wrap_lines=True)
                if suggestion["suggestions"]:
                    st.markdown("**Guided repair hints (human approval required):**")
                    for hint in suggestion["suggestions"]:
                        st.markdown(f"- {hint}")

            with col_edit:
                st.markdown(f"**Corrected JSON payload** {badge_html('Replays via ingestion.py', 'sim')}", unsafe_allow_html=True)
                edited_text = st.text_area(
                    "Edit JSON before replaying",
                    value=json.dumps(suggestion["suggested_payload"], indent=2),
                    height=265,
                    key=f"repair_json_{selected_qid}",
                    on_change=st.session_state.update,
                    args=({f"repair_ok_{selected_qid}": False},),
                )
                human_ok = st.checkbox(
                    "I verified this correction against source documents",
                    value=False,
                    key=f"repair_ok_{selected_qid}",
                )
                if st.button(
                    "Validate & Replay through Ingestion →",
                    type="primary",
                    disabled=not human_ok,
                    width="stretch",
                ):
                    try:
                        parsed = json.loads(edited_text)
                    except json.JSONDecodeError as exc:
                        st.error(f"Invalid JSON syntax: {exc}")
                    else:
                        result = replay_quarantined_record(selected_qid, parsed, db_path=DEFAULT_DB_PATH)
                        if result["success"]:
                            st.session_state.repair_confirmation = (
                                f"Repaired quarantine entry #{selected_qid}. {result['detail']}"
                            )
                            st.rerun()
                        else:
                            message = f"{result['status'].title()} · {result['detail']}"
                            if result["status"] == "rejected":
                                st.error(message)
                            else:
                                st.info(message)

    with tab_sim:
        render_section_header(
            "Dirty-feed stress simulator",
            "Runs inside an isolated temporary SQLite copy so your live demo dataset stays untouched.",
        )
        c1, c2, c3 = st.columns(3)
        with c1:
            sim_renamed = st.checkbox("Renamed ERP columns (schema drift)", value=True)
            sim_adapter = st.checkbox("Apply schema-mapping adapter", value=True)
        with c2:
            sim_dups = st.checkbox("Include duplicate records", value=True)
            sim_bad_dates = st.checkbox("Include malformed dates", value=True)
        with c3:
            sim_missing_carrier = st.checkbox("Include missing carrier codes", value=True)
            sim_ooo = st.checkbox("Out-of-order tracking events", value=True)

        if st.button("Run Isolated Dirty-Feed Simulation →", type="primary"):
            sim_out = _simulate(
                db_path=DEFAULT_DB_PATH,
                include_renamed_erp_columns=sim_renamed,
                apply_schema_adapter=sim_adapter,
                include_duplicates=sim_dups,
                include_malformed_dates=sim_bad_dates,
                include_missing_carrier=sim_missing_carrier,
                include_out_of_order_events=sim_ooo,
            )
            st.success("Simulation completed on an isolated temporary SQLite copy (main DB unchanged).")
            r1, r2, r3 = st.columns(3)
            with r1:
                st.metric(
                    "ERP Orders (Sandbox)",
                    sim_out["after_counts"]["erp_orders"],
                    delta=sim_out["after_counts"]["erp_orders"] - sim_out["before_counts"]["erp_orders"],
                )
            with r2:
                st.metric(
                    "Tracking Events (Sandbox)",
                    sim_out["after_counts"]["tracking_events"],
                    delta=sim_out["after_counts"]["tracking_events"] - sim_out["before_counts"]["tracking_events"],
                )
            with r3:
                st.metric(
                    "Quarantined (Sandbox)",
                    sim_out["after_counts"]["quarantine_records"],
                    delta=sim_out["after_counts"]["quarantine_records"] - sim_out["before_counts"]["quarantine_records"],
                )

            st.markdown(
                f"**At-risk exposure shift (sandbox):** {format_usd(sim_out['before_at_risk_cents'])} → "
                f"{format_usd(sim_out['after_at_risk_cents'])}"
            )
            if sim_out["applied_column_map"]:
                st.markdown("**Applied renamed-column adapter mapping:**")
                st.json(sim_out["applied_column_map"], expanded=False)
            elif sim_renamed and not sim_adapter:
                st.warning("Renamed ERP columns were ingested WITHOUT the adapter — observe records quarantined for missing required fields!")

            if sim_out["sim_order_saved"]:
                st.info(
                    f"Simulated order preserved: `{sim_out['sim_order_saved']['order_id']}` · "
                    f"carrier=`{sim_out['sim_order_saved']['carrier']}` · "
                    f"flags=`{sim_out['sim_order_saved']['data_quality_flags'] or 'None'}`"
                )

            st.caption("Ingestion stats (sandbox batch)")
            st.json({"erp": sim_out["erp_stats"], "tracking": sim_out["tracking_stats"]}, expanded=False)

    with tab_audit:
        audit = get_quarantine_audit_log(DEFAULT_DB_PATH)
        if not audit:
            st.markdown(
                '<div class="ss-empty-state">No quarantine replay actions recorded yet. Edit and replay a record in the Repair Queue to populate this audit trail.</div>',
                unsafe_allow_html=True,
            )
        else:
            st.dataframe(
                pd.DataFrame([
                    {
                        "Log ID": a["log_id"],
                        "Quarantine ID": a["quarantine_id"],
                        "Source": a["source_system"],
                        "Outcome": a["replay_status"] or a["outcome"],
                        "Detail": a["detail"],
                        "Timestamp": a["created_at"],
                        "Original": a["original_payload"],
                        "Edited": a["edited_payload"],
                    }
                    for a in audit
                ]),
                width="stretch",
                hide_index=True,
            )
            st.caption(f"Original and edited payloads are retained in this SQLite database (`quarantine_audit_log`).")


def _simulate(**options):
    with st.spinner("Running on a separate database…"):
        return run_dirty_feed_simulation(**options)
