"""Overview page — executive financial exposure & action queue."""

from __future__ import annotations

from html import escape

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
    get_refund_claims,
    _rule_and_formula_for_exception,
)
from ui.components import (
    badge_html,
    navigate_to,
    render_divider,
    render_page_header,
    render_section_header,
)
from ui.theme import BORDER_HAIRLINE, MUTED_GRAPHITE


CATEGORIES = {
    "BILLING_OVERCHARGE": "Billing overcharge",
    "ORPHAN_CONFLICT": "Orphan or conflict",
    "SLA_BREACH": "SLA breach",
    "STALLED_SHIPMENT": "Stalled shipment",
}


def _breakdown(title, rows, field):
    """Compare confirmed and estimated amounts on a common scale within each panel."""
    peak = max((r["dedup_total_cents"] for r in rows), default=0) or 1
    bars = []
    for row in rows:
        confirmed, estimate = row["dedup_confirmed_cents"], row["dedup_estimated_cents"]
        name = row[field]
        label = escape(CATEGORIES.get(name, name) if field == "exception_type" else name)
        detail = f"Confirmed {format_usd(confirmed)} · Estimated {format_usd(estimate)}"
        bars.append(
            f'<div class="ss-bar-head" title="{detail}"><span>{label}</span>'
            f'<strong>{format_usd(confirmed + estimate)}</strong></div>'
            f'<div class="ss-bar" role="img" aria-label="{label} · {detail}" title="{detail}">'
            f'<span class="ss-confirmed" style="width:{100*confirmed/peak}%"></span>'
            f'<span class="ss-estimate" style="width:{100*estimate/peak}%"></span></div>'
        )
    st.html(f'<div class="ss-breakdown"><h3>{escape(title)}</h3>'
            '<div class="ss-legend"><i class="ss-key ss-confirmed"></i>Confirmed &nbsp; '
            '<i class="ss-key ss-estimate"></i>Estimated · Before receipts</div>'
            + "".join(bars) + '</div>')


def _filter(label, choices, name):
    # Streamlit removes widget state on page changes. Keep a separate navigation value.
    key = f"overview_{name}"
    if st.session_state.get(key) not in choices:
        value = st.session_state[f"filter_{name}"]
        st.session_state[key] = value if value in choices else "All"
    if name == "type":
        return st.selectbox(label, choices, key=key, format_func=lambda code: CATEGORIES.get(code, code))
    return st.selectbox(label, choices, key=key)


def _reset_filters():
    for name in ("carrier", "tier", "type"):
        st.session_state[f"overview_{name}"] = "All"
        st.session_state[f"filter_{name}"] = "All"
    st.session_state.selected_order_id = ""
    st.query_params.pop("order_id", None)
    st.query_params.pop("exceptions_only", None)


def render_overview() -> None:
    render_page_header(
        eyebrow=f"SwiftShip Logistics   /   {REPORTING_DATE_ISO[:10]}   /   USD",
        title="Financial overview",
        subtitle="Review shipment exposure, identify billing issues and plan recovery.",
    )

    options = get_filter_options(DEFAULT_DB_PATH)
    carrier_choices = ["All"] + options["carriers"]
    tier_choices = ["All"] + options["customer_tiers"]
    type_choices = ["All"] + options["exception_types"]

    # Persistent filter bar
    f_col1, f_col2, f_col3, f_col4 = st.columns([1.2, 1.0, 1.3, 0.75], vertical_alignment="bottom")
    with f_col1:
        selected_carrier = _filter("Carrier", carrier_choices, "carrier")
    with f_col2:
        selected_tier = _filter("Customer tier", tier_choices, "tier")
    with f_col3:
        selected_type = _filter("Exception category", type_choices, "type")
    with f_col4:
        st.button("Reset filters", width="stretch", on_click=_reset_filters)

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
    summary = get_reconciliation_summary(DEFAULT_DB_PATH, selected_carrier, selected_tier, selected_type)
    health = get_data_health_summary(DEFAULT_DB_PATH)
    show_sla = selected_type in ("All", "SLA_BREACH")
    show_billing = selected_type in ("All", "BILLING_OVERCHARGE")
    sla_value = f"{kpis['sla_breach_rate_pct']:.2f}%" if show_sla and kpis["sla_eligible_orders"] else "N/A"
    sla_detail = f"{kpis['sla_breach_count']} of {kpis['sla_eligible_orders']} eligible orders"
    billing_detail = f"{kpis['billing_overcharges_count']} confirmed invoices"
    filtered_exceptions = get_exceptions(
        DEFAULT_DB_PATH,
        carrier=selected_carrier,
        customer_tier=selected_tier,
        exception_type=selected_type,
    )

    measures = [
        ("Confirmed", "confirmed_cents", "Documented discrepancy"),
        ("Estimated", "estimated_cents", "Pending verification"),
        ("Potential recovery", "potential_recovery_cents", "Eligible if fully accepted"),
        ("Recovered", "verified_cents", "Verified receipts"),
    ]
    st.html('<div class="ss-summary">' + "".join(
        f"<div><span>{label}</span><strong>{format_usd(kpis[key])}</strong><small>{detail}</small></div>"
        for label, key, detail in measures
    ) + "</div>")

    # Four mandatory KPIs with live redirects
    k1, k2, k3, k4 = st.columns(4, gap="small")
    with k1:
        st.markdown(
            f"""
            <div class="ss-kpi-card">
              <div class="ss-kpi-label">Outstanding risk</div>
              <div class="ss-kpi-value risk">{format_usd(kpis['outstanding_cents'])}</div>
              <div class="ss-kpi-sub">{kpis['exception_count']} exceptions</div>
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
                exception_type=selected_type,
                exceptions_only=True,
                order_id=top_order or "",
            )

    with k2:
        st.markdown(
            f"""
            <div class="ss-kpi-card">
              <div class="ss-kpi-label">SLA breaches incl. overdue</div>
              <div class="ss-kpi-value">{sla_value}</div>
              <div class="ss-kpi-sub">{sla_detail if show_sla else 'Outside selected category'}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("View SLA breaches →", key="kpi_go_sla", disabled=not show_sla, width="stretch"):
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
              <div class="ss-kpi-label">Billing overcharges</div>
              <div class="ss-kpi-value risk">{format_usd(kpis['billing_overcharges_cents']) if show_billing else 'N/A'}</div>
              <div class="ss-kpi-sub">{billing_detail if show_billing else 'Outside selected category'}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("View overcharges →", key="kpi_go_bill", disabled=not show_billing, width="stretch"):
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
              <div class="ss-kpi-label">Quarantined records</div>
              <div class="ss-kpi-value">{kpis['quarantined_records']}</div>
              <div class="ss-kpi-sub">All feeds · Needs review</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Open Repair Studio →", key="kpi_go_quar", width="stretch"):
            navigate_to("Data Integrity")

    with st.expander("Exposure calculation and source health"):
        st.write(
            f"Gross exposure {format_usd(summary['gross_total_cents'])} less overlap "
            f"{format_usd(summary['overlap_removed_cents'])} equals {format_usd(summary['total_at_risk_cents'])} "
            "before verified receipts. Potential recovery is a subset of confirmed exposure. "
            "It excludes resolved items and verified amounts."
        )
        st.caption(f"All feeds · {health['valid_ingestion_rate_pct']:.1f}% valid · "
                   f"{health['erp_orders']} orders · {health['tracking_events']} scans · "
                   f"{health['carrier_invoices']} invoices · {health['quarantined_total']} quarantined")

    refunds = get_refund_claims(DEFAULT_DB_PATH)
    if refunds:
        requested = sum(c["amount_usd_cents"] for c in refunds)
        with st.expander(f"Customer refunds · All requests ({len(refunds)}) · {format_usd(requested)}"):
            st.caption("Pending review. Requests may overlap SLA credits. Excluded from exposure and recovery.")
            st.dataframe(pd.DataFrame(refunds), width="stretch", hide_index=True)

    if not filtered_exceptions:
        st.info("No exceptions match these filters. Change a selection or use Reset filters.")
        return
    left, right = st.columns(2)
    with left:
        _breakdown("Exposure by carrier", summary["by_carrier"], "carrier")
    with right:
        _breakdown("Exposure by category", summary["by_exception_type"], "exception_type")

    priority, groups = st.tabs(["Priority exceptions", "Carrier actions"])
    with priority:
        _render_priorities(filtered_exceptions)
    with groups:
        _render_actions(summary, filtered_exceptions, selected_tier)

    # Filtered Exception Ledger preview
    render_section_header(
        f"Exception ledger ({len(filtered_exceptions)} records)",
        "Select a row to inspect its evidence in Shipment DNA. Impact is shown before receipts.",
    )

    df = pd.DataFrame([
        {
            "Order": e["order_id"] or "—",
            "Carrier": e["carrier"],
            "Category": CATEGORIES[e["exception_type"]],
            "Impact": format_usd(e["dedup_confirmed_cents"] + e["dedup_estimated_cents"]),
            "Basis": e["exposure_type"].replace("_", " ").capitalize(),
            "Tier": e["customer_tier"] or "—",
            "State": e["state"].replace("_", " ").title(),
            "Exception ID": e["exception_id"],
            "Summary": e["summary"],
        }
        for e in filtered_exceptions
    ])
    selection = st.dataframe(df, width="stretch", hide_index=True, height=320,
                             on_select="rerun", selection_mode="single-row",
                             key=f"ledger_{selected_carrier}_{selected_tier}_{selected_type}")
    if selection.selection.rows:
        row = filtered_exceptions[selection.selection.rows[0]]
        navigate_to("Investigate", order_id=row["order_id"], exception_id=row["exception_id"])

    with st.expander("Financial evidence and calculations"):
        st.caption("Sum confirmed and estimated cents after overlap exclusions. Outstanding equals "
                   "deduplicated exposure less verified receipts. Potential equals unpaid eligible claims.")
        st.dataframe(pd.DataFrame([{
            "Exception": e["exception_id"], "Order": e["order_id"], "Invoice": e["invoice_id"],
            "Scan": e["event_id"], "Carrier": e["carrier"], "State": e["state"],
            "Confirmed": format_usd(e["dedup_confirmed_cents"]),
            "Estimated": format_usd(e["dedup_estimated_cents"]),
            "Verified": format_usd(e["paid_cents"]), "Potential": format_usd(e["eligible_cents"]),
            "Calculation": _rule_and_formula_for_exception(e)[1], "Overlap": e["dedup_note"],
            "Evidence": e["evidence_json"],
        } for e in filtered_exceptions]), width="stretch", hide_index=True)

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


NEXT_STEPS = {
    "OVERCHARGE_DUPLICATE": "Compare invoice lines before disputing",
    "OVERCHARGE_CANCELLED": "Check cancellation against billing date",
    "OVERCHARGE_RATE": "Check billed total against contract",
    "LATE_DELIVERY": "Verify delivery scan against promise",
}


def _priorities(rows):
    """Rank open claims with dated source evidence by remaining eligible cents."""
    candidates = [
        row for row in rows
        if row["sub_type"] in NEXT_STEPS and row["state"] != "RESOLVED"
        and row["dedup_confirmed_cents"] > 0 and row["eligible_cents"] > 0
        and row["order_id"] and row["carrier"] and row["event_timestamp"]
        and (row["event_id"] if row["sub_type"] == "LATE_DELIVERY" else row["invoice_id"])
    ]
    return sorted(candidates, key=lambda e: (-e["eligible_cents"], e["exception_id"]))[:3]


def _render_priorities(rows):
    st.caption("Largest unpaid confirmed claims with a dated invoice or delivery scan. Review evidence before filing.")
    top = _priorities(rows)
    if not top:
        st.info("No open confirmed claims with dated evidence in this selection.")
    for row in top:
        details, link = st.columns([5, 1], vertical_alignment="center")
        ref = row["invoice_id"] or row["event_id"]
        with details:
            st.html(
                f'<div class="ss-priority"><div><strong>{escape(row["order_id"])}</strong> · '
                f'{escape(row["carrier"])} · {escape(ref)}'
                f'<small>{NEXT_STEPS[row["sub_type"]]}</small></div>'
                f'<strong>{format_usd(row["eligible_cents"])}</strong></div>'
            )
        with link:
            if st.button("Review", key=f"priority_{row['exception_id']}", width="stretch"):
                navigate_to("Investigate", order_id=row["order_id"], exception_id=row["exception_id"])


def _render_actions(summary, filtered_exceptions, selected_tier):
    # Ranked Top-3 Action Queue
    render_section_header(
        "Top three corrective actions",
        "Ranked by unpaid eligible balances and estimated risks. Resolved items are excluded. Simulations cover all tiers for that carrier.",
    )
    if not summary["top_actions"]:
        st.caption("No outstanding financial actions for this selection. Review the ledger for status conflicts.")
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
                      <strong>{escape(carrier)} · {CATEGORIES[exc_type]}</strong>
                      &nbsp;{badge_html('Confirmed' if action['confirmed_cents'] >= action['estimated_cents'] else 'Estimated', 'confirmed' if action['confirmed_cents'] >= action['estimated_cents'] else 'estimated')}
                    </div>
                    <div style=" font-size:1.15rem; font-weight:600; font-variant-numeric:tabular-nums;">
                      {format_usd(action['total_cents'])}
                    </div>
                  </div>
                  <div style="font-size:0.82rem; color:{MUTED_GRAPHITE}; margin-top:0.25rem;">
                    {action['exception_count']} items — {escape(action['recommended_action'])}
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with row_r:
            b1, b2 = st.columns(2)
            with b1:
                eligible = any(e["carrier"] == carrier and e["exception_type"] == exc_type and
                                   (e["eligible_cents"] or (exc_type == "STALLED_SHIPMENT" and
                                    e["dedup_estimated_cents"] and e["state"] != "RESOLVED"))
                                   for e in filtered_exceptions)
                if st.button("Simulate", key=f"act_sim_{action['rank']}", disabled=not eligible, width="stretch"):
                    # Preselect matching carrier billing recovery bundles in Recovery Lab
                    mapped = [
                        f"DUP_INV::{carrier}",
                        f"CANC_INV::{carrier}",
                        f"RATE_OVER::{carrier}",
                    ] if exc_type == "BILLING_OVERCHARGE" else [{
                        "SLA_BREACH": f"SLA_CLAIM::{carrier}",
                        "STALLED_SHIPMENT": f"PREVENT_STALL::{carrier}",
                    }[exc_type]]
                    navigate_to("Recovery Lab", action_ids=mapped)
            with b2:
                if st.button("Inspect", key=f"act_inv_{action['rank']}", width="stretch"):
                    matches = get_exceptions(DEFAULT_DB_PATH, carrier=carrier, customer_tier=selected_tier, exception_type=exc_type)
                    target_ord = next((e["order_id"] for e in matches if e["state"] != "RESOLVED"
                                       and e["eligible_cents"] + e["dedup_estimated_cents"]), "")
                    navigate_to(
                        "Investigate",
                        carrier=carrier,
                        exception_type=exc_type,
                        order_id=target_ord or "",
                    )

    render_divider()
