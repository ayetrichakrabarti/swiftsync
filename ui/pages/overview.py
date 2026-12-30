"""Overview page — executive financial exposure & action queue."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.config import DEFAULT_DB_PATH, REPORTING_DATE_ISO
from src.money import format_usd
from src.reconciliation import get_reconciliation_summary
from src.service import (
    get_data_health_summary,
    get_exceptions,
    get_filter_options,
    get_kpi_summary,
)
from src.workflow import get_verified_recovery_summary
from ui.components import (
    badge_html,
    make_stacked_exposure_bar,
    navigate_to,
    render_divider,
    render_page_header,
    render_section_header,
)
from ui.theme import BORDER_HAIRLINE, MUTED_GRAPHITE


def render_overview() -> None:
    render_page_header(
        eyebrow="Executive Financial Overview  ·  Synthetic Demo Snapshot",
        title="Find the leak. Recover the value.",
        subtitle=(
            "Three-way reconciliation across ERP orders, carrier tracking webhooks, and "
            "carrier invoices. Every figure is computed directly from SQLite in integer USD cents."
        ),
    )

    options = get_filter_options(DEFAULT_DB_PATH)
    carrier_choices = ["All"] + options["carriers"]
    tier_choices = ["All"] + options["customer_tiers"]
    type_choices = ["All"] + options["exception_types"]

    # Persistent filter bar
    f_col1, f_col2, f_col3, f_col4 = st.columns([1.2, 1.0, 1.3, 0.7])
    with f_col1:
        cur_carrier = st.session_state["filter_carrier"]
        selected_carrier = st.selectbox(
            "Carrier",
            carrier_choices,
            index=carrier_choices.index(cur_carrier) if cur_carrier in carrier_choices else 0,
        )
    with f_col2:
        cur_tier = st.session_state["filter_tier"]
        selected_tier = st.selectbox(
            "Customer tier",
            tier_choices,
            index=tier_choices.index(cur_tier) if cur_tier in tier_choices else 0,
        )
    with f_col3:
        cur_type = st.session_state["filter_type"]
        selected_type = st.selectbox(
            "Exception category",
            type_choices,
            index=type_choices.index(cur_type) if cur_type in type_choices else 0,
        )
    with f_col4:
        st.markdown("<div style='height: 1.65rem;'></div>", unsafe_allow_html=True)
        if st.button("Reset filters", width="stretch"):
            navigate_to("Overview", carrier="All", tier="All", exception_type="All")

    # Sync filter state immediately
    st.session_state["filter_carrier"] = selected_carrier
    st.session_state["filter_tier"] = selected_tier
    st.session_state["filter_type"] = selected_type
    st.query_params["carrier"] = selected_carrier
    st.query_params["tier"] = selected_tier
    st.query_params["type"] = selected_type

    kpis = get_kpi_summary(
        DEFAULT_DB_PATH,
        carrier=selected_carrier,
        customer_tier=selected_tier,
        exception_type=selected_type,
    )
    summary = get_reconciliation_summary(DEFAULT_DB_PATH)
    health = get_data_health_summary(DEFAULT_DB_PATH)
    recovery_actual = get_verified_recovery_summary(DEFAULT_DB_PATH)
    filtered_exceptions = get_exceptions(
        DEFAULT_DB_PATH,
        carrier=selected_carrier,
        customer_tier=selected_tier,
        exception_type=selected_type,
    )

    is_filtered = any(v != "All" for v in (selected_carrier, selected_tier, selected_type))
    scope_label = "Filtered View" if is_filtered else "Full Portfolio"

    # Asymmetrical editorial hero row
    hero_left, hero_right = st.columns([1.45, 1.0], gap="medium")
    with hero_left:
        st.markdown(
            f"""
            <div class="ss-hero">
              <div class="ss-hero-eyebrow">{scope_label}  ·  Deduplicated Exposure at Risk</div>
              <div class="ss-hero-value">{format_usd(kpis['total_at_risk_cents'])}</div>
              <div class="ss-hero-split">
                <div>
                  <div class="ss-hero-metric-label">Confirmed Discrepancies</div>
                  <div class="ss-hero-metric-val">{format_usd(kpis['confirmed_cents'])}</div>
                </div>
                <div>
                  <div class="ss-hero-metric-label">Estimated Exposure</div>
                  <div class="ss-hero-metric-val">{format_usd(kpis['estimated_cents'])}</div>
                </div>
                <div>
                  <div class="ss-hero-metric-label">Overlap Removed</div>
                  <div class="ss-hero-metric-val lime">{format_usd(summary['overlap_removed_cents']) if not is_filtered else 'N/A'}</div>
                </div>
                <div>
                  <div class="ss-hero-metric-label">Verified Recovered</div>
                  <div class="ss-hero-metric-val">{format_usd(recovery_actual['verified_cents'])}</div>
                </div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with hero_right:
        st.markdown(
            f"""
            <div class="ss-card" style="height: 100%;">
              <div class="ss-kpi-label">Source Data Health  ·  As of {REPORTING_DATE_ISO[:10]}</div>
              <div style="display:flex; align-items:baseline; gap:0.6rem; margin-bottom:0.65rem;">
                <span class="ss-kpi-value">{health['valid_ingestion_rate_pct']:.1f}%</span>
                <span style="font-size:0.8rem; color:{MUTED_GRAPHITE};">valid ingestion rate</span>
              </div>
              <div style="display:grid; grid-template-columns:1fr 1fr; gap:0.5rem 0.9rem; font-size:0.83rem; border-top:1px solid {BORDER_HAIRLINE}; padding-top:0.65rem;">
                <div><span style="color:{MUTED_GRAPHITE};">ERP orders:</span> <strong>{health['erp_orders']}</strong></div>
                <div><span style="color:{MUTED_GRAPHITE};">Tracking scans:</span> <strong>{health['tracking_events']}</strong></div>
                <div><span style="color:{MUTED_GRAPHITE};">Invoices:</span> <strong>{health['carrier_invoices']}</strong></div>
                <div><span style="color:{MUTED_GRAPHITE};">Quarantined:</span> <strong>{health['quarantined_total']}</strong></div>
                <div><span style="color:{MUTED_GRAPHITE};">Orphan records:</span> <strong>{health['orphan_tracking'] + health['orphan_invoices']}</strong></div>
                <div><span style="color:{MUTED_GRAPHITE};">Status conflicts:</span> <strong>{health['status_conflicts']}</strong></div>
              </div>
              <div style="margin-top:0.75rem; font-size:0.75rem; color:{MUTED_GRAPHITE};">
                {badge_html("Fixed Reporting Date", "estimated")} &nbsp;
                {badge_html("Integer USD Cents", "good")}
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height: 0.9rem;'></div>", unsafe_allow_html=True)

    # Four mandatory KPIs with live redirects
    k1, k2, k3, k4 = st.columns(4, gap="medium")
    with k1:
        st.markdown(
            f"""
            <div class="ss-kpi-card">
              <div class="ss-kpi-label">Total Dollars at Risk</div>
              <div class="ss-kpi-value risk">{format_usd(kpis['total_at_risk_cents'])}</div>
              <div class="ss-kpi-sub">{kpis['exception_count']} active exceptions</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Investigate all →", key="kpi_go_risk", width="stretch"):
            top_order = filtered_exceptions[0]["order_id"] if filtered_exceptions else ""
            navigate_to(
                "Investigate",
                carrier=selected_carrier,
                tier=selected_tier,
                exception_type="All",
                order_id=top_order or "",
            )

    with k2:
        st.markdown(
            f"""
            <div class="ss-kpi-card">
              <div class="ss-kpi-label">SLA Breach Rate</div>
              <div class="ss-kpi-value">{kpis['sla_breach_rate_pct']:.2f}%</div>
              <div class="ss-kpi-sub">{kpis['sla_breach_count']} of {kpis['sla_eligible_orders']} eligible orders</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("View SLA breaches →", key="kpi_go_sla", width="stretch"):
            sla_excs = get_exceptions(DEFAULT_DB_PATH, selected_carrier, selected_tier, "SLA_BREACH")
            first_ord = sla_excs[0]["order_id"] if sla_excs else ""
            navigate_to(
                "Investigate",
                carrier=selected_carrier,
                tier=selected_tier,
                exception_type="SLA_BREACH",
                order_id=first_ord or "",
            )

    with k3:
        st.markdown(
            f"""
            <div class="ss-kpi-card">
              <div class="ss-kpi-label">Billing Overcharges</div>
              <div class="ss-kpi-value risk">{format_usd(kpis['billing_overcharges_cents'])}</div>
              <div class="ss-kpi-sub">{kpis['billing_overcharges_count']} confirmed invoices</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("View overcharges →", key="kpi_go_bill", width="stretch"):
            bill_excs = get_exceptions(DEFAULT_DB_PATH, selected_carrier, selected_tier, "BILLING_OVERCHARGE")
            first_ord = bill_excs[0]["order_id"] if bill_excs else ""
            navigate_to(
                "Investigate",
                carrier=selected_carrier,
                tier=selected_tier,
                exception_type="BILLING_OVERCHARGE",
                order_id=first_ord or "",
            )

    with k4:
        st.markdown(
            f"""
            <div class="ss-kpi-card">
              <div class="ss-kpi-label">Quarantined Records</div>
              <div class="ss-kpi-value">{kpis['quarantined_records']}</div>
              <div class="ss-kpi-sub">Original payloads preserved</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Open Repair Studio →", key="kpi_go_quar", width="stretch"):
            navigate_to("Data Integrity")

    render_divider()

    # Exposure breakdown charts
    c_left, c_right = st.columns(2, gap="medium")
    with c_left:
        render_section_header(
            "Exposure by carrier",
            "Confirmed vs. estimated deduplicated USD across all active carriers.",
        )
        carrier_rows = summary["by_carrier"]
        fig_carrier = make_stacked_exposure_bar(
            labels=[r["carrier"] for r in carrier_rows],
            confirmed_usd=[r["dedup_confirmed_cents"] / 100.0 for r in carrier_rows],
            estimated_usd=[r["dedup_estimated_cents"] / 100.0 for r in carrier_rows],
            horizontal=True,
            height=270,
        )
        st.plotly_chart(fig_carrier, width="stretch", config={"displayModeBar": False})

    with c_right:
        render_section_header(
            "Exposure by exception category",
            "Ordered by deduplicated financial risk. Double-counted SLA/stalled overlap removed.",
        )
        type_rows = summary["by_exception_type"]
        category_labels = {
            "BILLING_OVERCHARGE": "Billing Overcharge",
            "ORPHAN_CONFLICT": "Orphan / Conflict",
            "SLA_BREACH": "SLA Breach",
            "STALLED_SHIPMENT": "Stalled Shipment",
        }
        fig_type = make_stacked_exposure_bar(
            labels=[category_labels.get(r["exception_type"], r["exception_type"].replace("_", " ").title()) for r in type_rows],
            confirmed_usd=[r["dedup_confirmed_cents"] / 100.0 for r in type_rows],
            estimated_usd=[r["dedup_estimated_cents"] / 100.0 for r in type_rows],
            horizontal=True,
            height=270,
        )
        st.plotly_chart(fig_type, width="stretch", config={"displayModeBar": False})

    render_divider()

    # Ranked Top-3 Action Queue
    render_section_header(
        "Top three corrective actions",
        "Ranked directly from deduplicated database exposure. Launch Recovery Lab to simulate each action.",
    )
    for action in summary["top_actions"]:
        carrier = action["carrier"]
        exc_type = action["exception_type"]
        row_l, row_r = st.columns([3.0, 1.3], gap="small")
        with row_l:
            st.markdown(
                f"""
                <div class="ss-action-row">
                  <div style="display:flex; justify-content:space-between; align-items:baseline; gap:1rem;">
                    <div>
                      <span class="ss-action-rank">0{action['rank']}</span>
                      <strong>{carrier} · {exc_type.replace('_', ' ').title()}</strong>
                      &nbsp;{badge_html('Confirmed' if action['confirmed_cents'] >= action['estimated_cents'] else 'Estimated', 'confirmed' if action['confirmed_cents'] >= action['estimated_cents'] else 'estimated')}
                    </div>
                    <div style="font-family:Georgia,serif; font-size:1.15rem; font-weight:600; font-variant-numeric:tabular-nums;">
                      {format_usd(action['total_cents'])}
                    </div>
                  </div>
                  <div style="font-size:0.82rem; color:{MUTED_GRAPHITE}; margin-top:0.25rem;">
                    {action['exception_count']} items — {action['recommended_action']}
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with row_r:
            b1, b2 = st.columns(2)
            with b1:
                if st.button("Simulate", key=f"act_sim_{action['rank']}", width="stretch"):
                    # Preselect matching carrier billing recovery bundles in Recovery Lab
                    mapped = [
                        f"DUP_INV::{carrier}",
                        f"CANC_INV::{carrier}",
                        f"RATE_OVER::{carrier}",
                    ] if exc_type == "BILLING_OVERCHARGE" else [f"SLA_CLAIM::{carrier}"]
                    navigate_to("Recovery Lab", action_ids=mapped)
            with b2:
                if st.button("Inspect", key=f"act_inv_{action['rank']}", width="stretch"):
                    matches = get_exceptions(DEFAULT_DB_PATH, carrier=carrier, exception_type=exc_type)
                    target_ord = matches[0]["order_id"] if matches else ""
                    navigate_to(
                        "Investigate",
                        carrier=carrier,
                        exception_type=exc_type,
                        order_id=target_ord or "",
                    )

    render_divider()

    # Filtered Exception Ledger preview
    render_section_header(
        f"Active exception ledger ({len(filtered_exceptions)} records)",
        "Sorted by deduplicated exposure descending. Select any order below to open Shipment DNA.",
    )
    if not filtered_exceptions:
        st.info("No exceptions match the selected filter combination.")
        return

    df = pd.DataFrame([
        {
            "Exception ID": e["exception_id"],
            "Order ID": e["order_id"] or "—",
            "Category": e["exception_type"],
            "Sub-type": e["sub_type"],
            "Carrier": e["carrier"],
            "Tier": e["customer_tier"] or "—",
            "Exposure Type": e["exposure_type"],
            "Dedup Exposure": format_usd(e["dedup_confirmed_cents"] + e["dedup_estimated_cents"]),
            "Summary": e["summary"],
        }
        for e in filtered_exceptions
    ])
    st.dataframe(df, width="stretch", hide_index=True, height=320)

    sel_col1, sel_col2 = st.columns([3, 1])
    order_options = sorted({e["order_id"] for e in filtered_exceptions if e["order_id"]})
    with sel_col1:
        chosen_order = st.selectbox(
            "Quick-open shipment investigation",
            order_options,
            key="overview_quick_order",
        )
    with sel_col2:
        st.markdown("<div style='height: 1.65rem;'></div>", unsafe_allow_html=True)
        if st.button("Open Shipment DNA →", type="primary", width="stretch"):
            navigate_to("Investigate", order_id=chosen_order)
