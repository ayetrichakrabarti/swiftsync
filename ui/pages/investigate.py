"""Investigate page — Shipment DNA, side-by-side records, and Evidence Passports."""

from __future__ import annotations

import json
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.config import DEFAULT_DB_PATH
from src.money import format_usd
from src.service import (
    _rule_and_formula_for_exception,
    export_order_evidence_formats,
    get_order_dna,
    search_shipments,
)
from ui.components import (
    badge_html,
    base_plotly_layout,
    navigate_to,
    render_divider,
    render_page_header,
    render_section_header,
)
from ui.theme import BORDER_HAIRLINE, GREEN_SECONDARY, INK_FOREST, MUTED_GRAPHITE, RISK_RED


def render_investigate() -> None:
    render_page_header(
        eyebrow="Investigate   /   Shipment records",
        title="Shipment DNA Inspector",
        subtitle="Match ERP, tracking and billing evidence for one shipment. All times are UTC.",
    )

    # Show & honor incoming KPI / action-queue filters cleanly
    active_carrier = st.session_state.get("filter_carrier", "All")
    active_tier = st.session_state.get("filter_tier", "All")
    active_type = st.session_state.get("filter_type", "All")
    active_chips = [
        f"{lbl}: {escape(val)}"
        for lbl, val in (("Carrier", active_carrier), ("Tier", active_tier), ("Category", active_type))
        if val and val != "All"
    ]
    exceptions_only = st.query_params.get("exceptions_only") == "1"
    if exceptions_only and not active_chips:
        active_chips.append("Orders with exceptions")
    if active_chips:
        fc_l, fc_r = st.columns([4.0, 1.0])
        with fc_l:
            st.markdown(
                f'<div class="ss-filter-bar"><strong>Active filter scope:</strong> &nbsp;'
                f'{" &nbsp;·&nbsp; ".join(active_chips)}</div>',
                unsafe_allow_html=True,
            )
        with fc_r:
            if st.button("Clear scope", width="stretch"):
                navigate_to("Investigate", carrier="All", tier="All", exception_type="All")

    s_col1, s_col2 = st.columns([2.0, 1.5], gap="medium")
    with s_col1:
        search_query = st.text_input(
            "Search orders, invoices, claims, carriers or customers",
            value="",
            placeholder="e.g., ORD-1083, INV-00076, ApexFreight, Northstar...",
        )
    results = search_shipments(
        search_query,
        db_path=DEFAULT_DB_PATH,
        carrier=active_carrier,
        customer_tier=active_tier,
        exception_type=active_type,
        exceptions_only=exceptions_only,
    )
    if not results:
        st.markdown(
            '<div class="ss-empty-state">No matching shipments or orphan references found under the current search and filter scope. Clear the scope or adjust your search query.</div>',
            unsafe_allow_html=True,
        )
        return

    option_ids = [r["order_id"] for r in results]
    option_labels = {
        r["order_id"]: (
            f"{r['order_id']} · {r['carrier']} · "
            f"{format_usd(r['exposure_cents']) if r['exposure_cents'] else '$0.00'} "
            f"({r['exception_count']} exc)"
        )
        for r in results
    }

    preferred_order = st.session_state.get("selected_order_id", "")
    if st.session_state.get("dna_order") not in option_ids:
        st.session_state.dna_order = preferred_order if preferred_order in option_ids else option_ids[0]

    with s_col2:
        selected_order_id = st.selectbox(
            "Select shipment",
            option_ids,
            key="dna_order",
            format_func=lambda oid: option_labels[oid],
        )

    if preferred_order != selected_order_id:
        st.session_state.selected_exception_id = ""
        st.query_params.pop("exception_id", None)
    st.session_state["selected_order_id"] = selected_order_id
    st.query_params["order_id"] = selected_order_id

    dna = get_order_dna(selected_order_id, db_path=DEFAULT_DB_PATH)
    if dna is None:
        st.error(f"Could not load Shipment DNA for {selected_order_id}.")
        return

    erp = dna["erp_order"]
    events = dna["tracking_events"]
    invoices = dna["invoices"]
    exceptions = [
        e for e in dna["exceptions"]
        if (active_carrier == "All" or e["carrier"] == active_carrier)
        and (active_tier == "All" or e["customer_tier"] == active_tier)
        and (active_type == "All" or e["exception_type"] == active_type)
    ]
    preferred = st.session_state.get("selected_exception_id", "")
    exceptions.sort(key=lambda e: e["exception_id"] != preferred)
    confirmed = sum(e["dedup_confirmed_cents"] for e in exceptions)
    estimated = sum(e["dedup_estimated_cents"] for e in exceptions)

    # Identity & financial strip
    s1, s2, s3, s4 = st.columns(4, gap="small")
    with s1:
        status_label = erp["status"] if erp else "ORPHAN (NO ERP)"
        badge_var = "confirmed" if (dna["is_orphan"] or status_label == "CANCELLED") else "estimated"
        st.markdown(
            f"""
            <div class="ss-kpi-card">
              <div class="ss-kpi-label">Order & Status</div>
              <div class="ss-kpi-value" style="font-size:1.38rem;">{escape(str(dna['order_id']))}</div>
              <div class="ss-kpi-sub">{badge_html(status_label, badge_var)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with s2:
        contracted_str = format_usd(dna["contracted_usd_cents"]) if dna["contracted_usd_cents"] is not None else "Missing"
        st.markdown(
            f"""
            <div class="ss-kpi-card">
              <div class="ss-kpi-label">Contracted Rate</div>
              <div class="ss-kpi-value" style="font-size:1.38rem;">{contracted_str}</div>
              <div class="ss-kpi-sub">{escape(str(erp['customer_tier'] if erp else 'No tier on file'))} · {escape(str(erp['carrier'] if erp else 'Unlinked'))}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with s3:
        delta_str = (
            f"Delta: {'+' if dna['billing_delta_usd_cents'] > 0 else ''}{format_usd(dna['billing_delta_usd_cents'])}"
            if dna["billing_delta_usd_cents"] is not None
            else f"{len(invoices)} unverified invoice(s)"
        )
        st.markdown(
            f"""
            <div class="ss-kpi-card">
              <div class="ss-kpi-label">Total Invoiced</div>
              <div class="ss-kpi-value {'risk' if (dna['billing_delta_usd_cents'] or 0) > 0 else ''}" style="font-size:1.38rem;">{format_usd(dna['total_invoiced_usd_cents'])}</div>
              <div class="ss-kpi-sub">{delta_str}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with s4:
        st.markdown(
            f"""
            <div class="ss-kpi-card">
              <div class="ss-kpi-label">Net of overlaps</div>
              <div class="ss-kpi-value {'risk' if confirmed > 0 else ''}" style="font-size:1.38rem;">{format_usd(confirmed + estimated)}</div>
              <div class="ss-kpi-sub">Confirmed {format_usd(confirmed)}<br>Estimated {format_usd(estimated)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # SLA window bar + export buttons aligned on a single horizontal strip
    st.markdown("<div style='height:0.35rem;'></div>", unsafe_allow_html=True)
    meta_l, meta_r = st.columns([2.4, 1.15], gap="medium")
    with meta_l:
        st.markdown(
            f"""
            <div class="ss-card-muted" style="font-size:0.81rem; display:flex; flex-wrap:wrap; gap:0.4rem 1.35rem; align-items:center; padding:0.6rem 0.95rem;">
              <span><strong>Promised:</strong> <span class="ss-mono">{escape(str(dna['promised_delivery_at'] or 'N/A'))}</span></span>
              <span><strong>Delivered:</strong> <span class="ss-mono">{escape(str(dna['actual_delivery_at'] or 'Not delivered'))}</span></span>
              <span><strong>Customer:</strong> {escape(str(erp['customer_name'] if erp else 'Unknown (Orphan)'))}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with meta_r:
        packs = export_order_evidence_formats(dna)
        d1, d2, d3 = st.columns(3, gap="small")
        with d1:
            st.download_button("JSON", packs["json"], f"{dna['order_id']}_evidence.json", "application/json", width="stretch")
        with d2:
            st.download_button("CSV", packs["csv"], f"{dna['order_id']}_evidence.csv", "text/csv", width="stretch")
        with d3:
            st.download_button("MD", packs["md"], f"{dna['order_id']}_evidence.md", "text/markdown", width="stretch")

    render_divider()

    # Side-by-side 3-system record inspection (clean unclipped editorial ledger)
    show_raw = st.toggle("Show raw source records", value=False)
    render_section_header(
        "Side-by-side source records",
        "Compare the original rate, scans and invoices. Downloads include the complete shipment.",
    )

    col_erp, col_trk, col_inv = st.columns(3, gap="medium")
    with col_erp:
        st.markdown(f"**1. ERP Order** {badge_html('Present' if erp else 'Missing', 'good' if erp else 'confirmed')}", unsafe_allow_html=True)
        if erp:
            erp_rows = [
                ("Order ID", erp["order_id"]),
                ("Customer", erp["customer_name"]),
                ("Tier", erp["customer_tier"]),
                ("Carrier", erp["carrier"]),
                ("Route", f"{erp['origin_city'] or '—'} → {erp['destination_city'] or '—'}"),
                ("Status", erp["status"]),
                ("Created", erp["order_created_at"]),
                ("Shipped", erp["shipped_at"] or "—"),
                ("Promised", erp["promised_delivery_at"] or "—"),
                ("Orig Rate", f"{erp['contracted_rate_orig_cents'] / 100:,.2f} {erp['orig_currency']}"),
                ("USD Rate", format_usd(erp["contracted_rate_usd_cents"])),
                ("Quality Flags", erp["data_quality_flags"] or "None"),
            ]
            kv_html = "".join(
                f'<div class="ss-kv-row"><span class="ss-kv-key">{k}</span><span class="ss-kv-val">{escape(str(v))}</span></div>'
                for k, v in erp_rows
            )
            st.markdown(f'<div class="ss-ledger-panel">{kv_html}</div>', unsafe_allow_html=True)
            if show_raw:
                st.caption("Raw ERP payload")
                st.code(json.dumps(json.loads(erp["raw_payload"]), indent=2), language="json", wrap_lines=True)
        else:
            st.markdown(
                '<div class="ss-empty-state">No ERP order exists for this identifier. Preserved as an orphan reference for audit review.</div>',
                unsafe_allow_html=True,
            )

    with col_trk:
        st.markdown(
            f"**2. Tracking Events ({len(events)})** {badge_html('Present' if events else 'Missing', 'good' if events else 'review')}",
            unsafe_allow_html=True,
        )
        if events:
            rows_html = "".join(
                f'<tr>'
                f'<td class="ss-mono">{escape(str(e["event_id"]))}<br/><span style="color:{MUTED_GRAPHITE}; font-size:0.78rem;">{escape(str(e["event_timestamp"][:16].replace("T", " ")))}Z</span></td>'
                f'<td><strong>{escape(str(e["event_status"]))}</strong><br/><span style="color:{MUTED_GRAPHITE}; font-size:0.8rem;">{escape(str(e["location"] or "—"))}{escape(str(" · " + e["data_quality_flags"] if e["data_quality_flags"] else ""))}</span></td>'
                f'</tr>'
                for e in events
            )
            st.markdown(
                f'<div class="ss-ledger-panel"><table class="ss-mini-table">'
                f'<thead><tr><th>Event / UTC</th><th>Status / Location</th></tr></thead>'
                f'<tbody>{rows_html}</tbody></table></div>',
                unsafe_allow_html=True,
            )
            if show_raw:
                st.caption("Raw tracking webhook payloads")
                st.code(json.dumps([json.loads(e["raw_payload"]) for e in events], indent=2), language="json", wrap_lines=True)
        else:
            st.markdown(
                '<div class="ss-empty-state">Zero tracking scans recorded for this order ID.</div>',
                unsafe_allow_html=True,
            )

    with col_inv:
        st.markdown(
            f"**3. Carrier Invoices ({len(invoices)})** {badge_html('Present' if invoices else 'None', 'good' if invoices else 'estimated')}",
            unsafe_allow_html=True,
        )
        if invoices:
            rows_html = "".join(
                f'<tr>'
                f'<td class="ss-mono">{escape(str(inv["invoice_id"]))}<br/><span style="color:{MUTED_GRAPHITE}; font-size:0.78rem;">{escape(str(inv["invoice_date"][:10]))} · {escape(str(inv["carrier"]))}</span></td>'
                f'<td style="text-align:right;"><strong>{format_usd(inv["amount_usd_cents"])}</strong><br/><span style="color:{MUTED_GRAPHITE}; font-size:0.71rem;">{inv["amount_orig_cents"] / 100:,.2f} {escape(str(inv["orig_currency"]))}</span></td>'
                f'</tr>'
                for inv in invoices
            )
            st.markdown(
                f'<div class="ss-ledger-panel"><table class="ss-mini-table">'
                f'<thead><tr><th>Invoice / Date</th><th style="text-align:right;">USD / Orig</th></tr></thead>'
                f'<tbody>{rows_html}</tbody></table></div>',
                unsafe_allow_html=True,
            )
            if show_raw:
                st.caption("Raw invoice payloads")
                st.code(json.dumps([json.loads(i["raw_payload"]) for i in invoices], indent=2), language="json", wrap_lines=True)
        else:
            st.markdown(
                '<div class="ss-empty-state">No carrier invoice has been received for this order ID.</div>',
                unsafe_allow_html=True,
            )

    if dna["refund_claims"]:
        with st.expander("Customer refund requests · Pending review"):
            st.caption("Original amounts and USD conversion. Excluded from carrier billing and recovery.")
            st.dataframe(pd.DataFrame(dna["refund_claims"]), width="stretch", hide_index=True)
    st.caption("USD per source unit · " + " · ".join(
        f"{code} {rate}" for code, rate in dna["fx_rates_to_usd"].items()
    ) + " · Round half up to cents per record.")

    # Evidence Passports for every associated exception
    render_section_header(
        f"Evidence Passports ({len(exceptions)})",
        "Complete rule attribution, calculation formula, uncertainty classification, and recommended action.",
    )
    if not exceptions:
        st.info("No exceptions match this shipment and the current filters.")

    for exc in exceptions:
        rule, formula, rec_action = _rule_and_formula_for_exception(exc)
        exp_val = exc["dedup_confirmed_cents"] + exc["dedup_estimated_cents"]
        is_conf = exc["exposure_type"] == "confirmed"
        badge_cls = "confirmed" if is_conf else ("estimated" if exc["exposure_type"] == "estimated" else "review")
        passport_cls = "ss-passport ss-passport-risk" if is_conf else "ss-passport"

        dedup_html = (
            f'<div style="margin-top:0.4rem; font-size:0.79rem; color:{MUTED_GRAPHITE};"><strong>Double-count note:</strong> {escape(str(exc["dedup_note"]))}</div>'
            if exc["dedup_note"]
            else ""
        )
        if exc["exception_id"] == preferred:
            st.caption("Selected exception")
        st.markdown(
            f"""
            <div class="{passport_cls}">
              <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.5rem;">
                <div class="ss-passport-title">{escape(str(exc['exception_id']))}  ·  {escape(str(exc['sub_type'].replace('_', ' ')))}</div>
                <div>
                  {badge_html(exc['exposure_type'].replace('_', ' '), badge_cls)} &nbsp;
                  <strong style="font-size:1.05rem; font-variant-numeric:tabular-nums;">{format_usd(exp_val)}</strong>
                </div>
              </div>
              <div style="font-size:0.86rem; margin:0.45rem 0;">{escape(str(exc['summary']))}</div>
              <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:0.4rem 1rem; font-size:0.86rem; border-top:1px solid {BORDER_HAIRLINE}; padding-top:0.5rem;">
                <div><span style="color:{MUTED_GRAPHITE};">Source IDs:</span> <span class="ss-mono">{escape(str(exc['order_id'] or '—'))} / {escape(str(exc['invoice_id'] or '—'))} / {escape(str(exc['event_id'] or '—'))}</span></div>
                <div><span style="color:{MUTED_GRAPHITE};">Timestamp:</span> <span class="ss-mono">{escape(str(exc['event_timestamp'] or '—'))}</span></div>
                <div><span style="color:{MUTED_GRAPHITE};">Applied Rule:</span> {escape(str(rule))}</div>
                <div><span style="color:{MUTED_GRAPHITE};">Formula:</span> <span class="ss-mono">{escape(str(formula))}</span></div>
                <div><span style="color:{MUTED_GRAPHITE};">Recommended Action:</span> {escape(str(rec_action))}</div>
              </div>
              {dedup_html}
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.expander(f"Calculation evidence · {exc['exception_id']}"):
            st.caption(f"Verified {format_usd(exc['paid_cents'])} · Eligible {format_usd(exc['eligible_cents'])}")
            st.json(exc["evidence"])
        btn_l, btn_r, _ = st.columns([1.2, 1.2, 3.0])
        with btn_l:
            if st.button("Take action →", key=f"inv_act_{exc['exception_id']}", width="stretch"):
                navigate_to("Activity", exception_id=exc["exception_id"], order_id=dna["order_id"])
        with btn_r:
            eligible = exc["eligible_cents"] or (exc["exception_type"] == "STALLED_SHIPMENT"
                         and exc["dedup_estimated_cents"] and exc["state"] != "RESOLVED")
            if st.button("Simulate in Lab →", disabled=not eligible, key=f"inv_lab_{exc['exception_id']}", width="stretch"):
                sub_map = {
                    "OVERCHARGE_DUPLICATE": "DUP_INV",
                    "OVERCHARGE_CANCELLED": "CANC_INV",
                    "OVERCHARGE_RATE": "RATE_OVER",
                    "LATE_DELIVERY": "SLA_CLAIM",
                    "NO_RECENT_SCAN": "PREVENT_STALL",
                    "NO_TRACKING_EVENTS": "PREVENT_STALL",
                }
                kind = sub_map.get(exc["sub_type"])
                pre = [f"{kind}::{exc['carrier']}"] if kind else []
                navigate_to("Recovery Lab", action_ids=pre)

    # Contracted vs Invoiced chart + Chronological timeline
    if invoices or events:
        render_divider()
        vis_l, vis_r = st.columns([1.0, 1.3], gap="medium")
        with vis_l:
            render_section_header("Contracted vs. invoiced", "Normalized USD comparison.")
            labels = []
            vals = []
            colors = []
            if dna["contracted_usd_cents"] is not None:
                labels.append("Contracted Rate")
                vals.append(dna["contracted_usd_cents"] / 100.0)
                colors.append(INK_FOREST)
            labels.append("Total Invoiced")
            vals.append(dna["total_invoiced_usd_cents"] / 100.0)
            is_over = dna["contracted_usd_cents"] is not None and dna["total_invoiced_usd_cents"] > dna["contracted_usd_cents"]
            colors.append(RISK_RED if is_over else GREEN_SECONDARY)

            fig = go.Figure(
                go.Bar(
                    x=labels,
                    y=vals,
                    marker_color=colors,
                    text=[f"${v:,.2f}" for v in vals],
                    textposition="outside",
                )
            )
            layout = base_plotly_layout(height=240, show_legend=False)
            layout["yaxis"]["tickprefix"] = "$"
            layout["yaxis"]["range"] = [0, max(vals + [100]) * 1.24]
            fig.update_layout(**layout)
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

        with vis_r:
            render_section_header("Chronological timeline", "Ordered by scan time in UTC.")
            if events:
                for ev in events:
                    st.markdown(
                        f"""
                        <div style="display:flex; flex-wrap:wrap; overflow-wrap:anywhere; gap:0.45rem; padding:0.42rem 0; border-bottom:1px solid {BORDER_HAIRLINE}; font-size:0.83rem;">
                          <span class="ss-mono" style="color:{MUTED_GRAPHITE}; min-width:155px;">{escape(str(ev['event_timestamp']))}</span>
                          <strong>{escape(ev['event_status'])}</strong>
                          <span style="color:{MUTED_GRAPHITE};">{escape(str(ev['location'] or '—'))}</span>
                          <span class="ss-mono" style="margin-left:auto; color:{MUTED_GRAPHITE};">{escape(str(ev['event_id']))}</span>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("No tracking events available to plot.")

    render_divider()
