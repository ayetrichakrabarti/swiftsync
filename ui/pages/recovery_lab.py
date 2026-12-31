"""Recovery Lab — Counterfactual Reconciliation Engine (Flagship Feature)."""

from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from src.config import DEFAULT_DB_PATH
from src.money import format_usd
from src.recovery_lab import (
    build_claim_ledger_and_interventions,
    export_recovery_plan_csv,
    export_recovery_plan_json,
    export_recovery_plan_markdown,
    optimize_recovery_plan,
    run_counterfactual_simulation,
)
from ui.components import (
    badge_html,
    make_recovery_comparison_chart,
    navigate_to,
    render_divider,
    render_page_header,
    render_section_header,
)
from ui.theme import BORDER_HAIRLINE, MUTED_GRAPHITE


def render_recovery_lab() -> None:
    render_page_header(
        eyebrow="Planning   /   Simulation",
        title="Recovery Lab",
        subtitle="Choose an effort budget to compare eligible claims. Simulations leave operational records unchanged.",
    )

    claims, interventions = build_claim_ledger_and_interventions(DEFAULT_DB_PATH)
    all_ids = [i.action_id for i in interventions]
    recovery_interventions = [i for i in interventions if i.claim_category == "recovery"]
    prevention_interventions = [i for i in interventions if i.claim_category == "prevention"]

    def _apply_lab_selection(new_ids: list[str]) -> None:
        id_set = set(new_ids)
        st.session_state["lab_selected_ids"] = list(new_ids)
        for item in interventions:
            st.session_state[f"lab_chk_{item.action_id}"] = item.action_id in id_set

    default_budget = 6.0
    # Initialize Lab selection state cleanly (accept redirects from Overview / Investigate)
    if "lab_selected_ids" not in st.session_state:
        pre = [aid for aid in st.session_state.get("preselected_action_ids", []) if aid in all_ids]
        if pre:
            _apply_lab_selection(pre)
        else:
            plan = optimize_recovery_plan(interventions, default_budget)
            _apply_lab_selection(plan["selected_action_ids"])
            st.session_state["lab_last_opt"] = plan
        st.session_state["preselected_action_ids"] = []
    elif st.session_state.get("preselected_action_ids"):
        pre = [aid for aid in st.session_state["preselected_action_ids"] if aid in all_ids]
        _apply_lab_selection(pre)
        st.session_state.pop("lab_last_opt", None)
        st.session_state["preselected_action_ids"] = []

    # Guarantee checkbox keys exist before rendering
    _sel_set = set(st.session_state["lab_selected_ids"])
    for item in interventions:
        st.session_state.setdefault(f"lab_chk_{item.action_id}", item.action_id in _sel_set)

    if not interventions:
        st.info("No eligible claims or prevention actions remain. Review verified receipts in Activity.")
        return

    opt_c1, opt_c2, opt_c3, opt_c4 = st.columns([1.55, 1.35, 1, 1], vertical_alignment="center")
    with opt_c1:
        budget_hours = st.slider(
            "Effort budget (hours)",
            min_value=1.0,
            max_value=24.0,
            value=default_budget,
            step=0.25,
        )
    with opt_c2:
        include_prev = st.checkbox("Include prevention", value=False)
    with opt_c3:
        if st.button("Optimize plan →", type="primary", width="stretch"):
            opt_result = optimize_recovery_plan(interventions, budget_hours, include_prevention=include_prev)
            _apply_lab_selection(opt_result["selected_action_ids"])
            st.session_state["lab_last_opt"] = opt_result
            st.rerun()
    with opt_c4:
        c_all, c_clr = st.columns(2)
        with c_all:
            if st.button("All", width="stretch"):
                _apply_lab_selection(all_ids if include_prev else [i.action_id for i in recovery_interventions])
                st.session_state.pop("lab_last_opt", None)
                st.rerun()
        with c_clr:
            if st.button("Clear", width="stretch"):
                _apply_lab_selection([])
                st.session_state.pop("lab_last_opt", None)
                st.rerun()

    if "lab_last_opt" in st.session_state:
        opt = optimize_recovery_plan(interventions, budget_hours, include_prev)
        if opt != st.session_state["lab_last_opt"]:
            _apply_lab_selection(opt["selected_action_ids"])
            st.session_state["lab_last_opt"] = opt
        st.caption(
            f"Optimized plan · **{len(opt['selected_action_ids'])}** actions "
            f"using **{opt['used_hours']:.2f} / {opt['budget_hours']:.2f} hrs** for modeled value "
            f"**{format_usd(opt['modeled_value_cents'])}**."
        )

    # Intervention picker + live simulation
    selected_ids: list[str] = [aid for aid in st.session_state["lab_selected_ids"] if aid in all_ids]
    sim_result = run_counterfactual_simulation(selected_ids, db_path=DEFAULT_DB_PATH)
    base = sim_result["baseline"]
    sim = sim_result["simulated"]

    if sim["effort_hours"] > budget_hours:
        st.warning("Manual selection exceeds the displayed budget. Optimize to fit the available hours.")
    st.caption(
        f"Verified receipts {format_usd(base['verified_cents'])} already deducted · "
        f"Eligible unpaid balance {format_usd(base['potential_recovery_cents'])} · "
        f"Orphan invoices to verify {format_usd(base['unverified_invoice_cents'])}. "
        "Bundles cover all tiers for the carrier. Full carrier acceptance is an upper bound. Prevention assumes all selected stalled risk "
        "can be avoided. Neither amount is cash received."
    )

    # Hero simulated outcome strip
    h_left, h_right = st.columns([1.45, 1.0], gap="medium")
    with h_left:
        st.markdown(
            f"""
            <div class="ss-hero">
              <div class="ss-hero-eyebrow">Remaining exposure if all selected claims succeed</div>
              <div class="ss-hero-value">{format_usd(sim['remaining_exposure_cents'])}</div>
              <div class="ss-hero-split">
                <div>
                  <div class="ss-hero-metric-label">Outstanding</div>
                  <div class="ss-hero-metric-val">{format_usd(base['total_at_risk_cents'])}</div>
                </div>
                <div>
                  <div class="ss-hero-metric-label">Potential recovery</div>
                  <div class="ss-hero-metric-val lime">{format_usd(sim['recoverable_cents'])}</div>
                </div>
                <div>
                  <div class="ss-hero-metric-label">Prevention</div>
                  <div class="ss-hero-metric-val">{format_usd(sim['future_prevention_cents'])}</div>
                </div>
                <div>
                  <div class="ss-hero-metric-label">Recovery / hour</div>
                  <div class="ss-hero-metric-val">{format_usd(sim['recovery_per_hour_cents'])}/hr</div>
                </div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with h_right:
        st.markdown(
            f"""
            <div class="ss-card" style="height:100%;">
              <div class="ss-kpi-label">Plan details</div>
              <div style="display:grid; grid-template-columns:1fr 1fr; gap:0.55rem 0.9rem; font-size:0.84rem; margin-top:0.35rem;">
                <div><span style="color:{MUTED_GRAPHITE};">Exceptions addressed:</span> <strong>{sim['exceptions_addressed']}</strong></div>
                <div><span style="color:{MUTED_GRAPHITE};">Exceptions remaining:</span> <strong>{sim['exceptions_remaining']}</strong></div>
                <div><span style="color:{MUTED_GRAPHITE};">Estimated effort:</span> <strong>{sim['effort_hours']:.2f} hrs</strong></div>
                <div><span style="color:{MUTED_GRAPHITE};">Attributed claims:</span> <strong>{sim['attributed_claim_count']}</strong></div>
              </div>
              <div style="margin-top:0.75rem; padding-top:0.65rem; border-top:1px solid {BORDER_HAIRLINE}; font-size:0.81rem;">
                <strong>Historical SLA breach rate (unchanged):</strong>
                {sim['historical_confirmed_sla_breach_rate_pct']:.2f}% confirmed
                ({sim['historical_confirmed_sla_breaches']}/{base['sla_eligible_orders']} orders).
                <div style="color:{MUTED_GRAPHITE}; font-size:0.76rem; margin-top:0.2rem;">
                  Simulating SLA credit claims never erases past service failures.
                </div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:0.8rem;'></div>", unsafe_allow_html=True)

    # Before-vs-after chart + exports
    ch_l, ch_r = st.columns([1.8, 1.0], gap="medium")
    with ch_l:
        render_section_header(
            "Before vs. after comparison",
            "Future stalled-shipment prevention (*) is separated from current recoverable discrepancies.",
        )
        fig = make_recovery_comparison_chart(
            baseline_usd=base["total_at_risk_cents"] / 100.0,
            recoverable_usd=sim["recoverable_cents"] / 100.0,
            remaining_usd=sim["remaining_exposure_cents"] / 100.0,
            prevention_usd=sim["future_prevention_cents"] / 100.0,
        )
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    with ch_r:
        render_section_header("Export recovery plan", "Share modeled scenario & rationale.")
        st.download_button(
            "Download Plan (JSON)",
            export_recovery_plan_json(sim_result),
            "swiftsync_recovery_plan.json",
            "application/json",
            width="stretch",
        )
        st.download_button(
            "Download Plan (CSV)",
            export_recovery_plan_csv(sim_result),
            "swiftsync_recovery_plan.csv",
            "text/csv",
            width="stretch",
        )
        st.download_button(
            "Download Brief (Markdown)",
            export_recovery_plan_markdown(sim_result),
            "swiftsync_recovery_plan.md",
            "text/markdown",
            width="stretch",
        )
        st.markdown(
            f'<div class="ss-card-muted" style="font-size:0.77rem; margin-top:0.55rem;">'
            f'Confirmed recoverable: <strong>{format_usd(sim["recoverable_confirmed_cents"])}</strong><br/>'
            f'Estimated recoverable: <strong>{format_usd(sim["recoverable_estimated_cents"])}</strong><br/>'
            f'Overlap removed at baseline: <strong>{format_usd(base["overlap_removed_cents"])}</strong>'
            f'</div>',
            unsafe_allow_html=True,
        )

    render_divider()

    # Interactive selection of interventions
    render_section_header(
        "Choose actions",
        "Sorted by modeled value per estimated hour. Check or uncheck any action to recalculate immediately.",
    )

    tab_rec, tab_prev, tab_ledger = st.tabs([
        f"Recovery ({len(recovery_interventions)})",
        f"Prevention ({len(prevention_interventions)})",
        f"Ledger & assumptions ({len(claims)})",
    ])

    updated_selection = set(selected_ids)
    changed = False

    with tab_rec:
        if not recovery_interventions:
            st.info("No unpaid claims are eligible for recovery.")
        for item in recovery_interventions:
            c_chk, c_body, c_btn = st.columns([0.35, 3.3, 0.85])
            with c_chk:
                checked = st.checkbox(
                    "Select",
                    key=f"lab_chk_{item.action_id}",
                    label_visibility="collapsed",
                )
                if checked and item.action_id not in updated_selection:
                    updated_selection.add(item.action_id)
                    changed = True
                elif not checked and item.action_id in updated_selection:
                    updated_selection.discard(item.action_id)
                    changed = True
            with c_body:
                badge_var = "confirmed" if item.confirmed_cents >= item.estimated_cents else "estimated"
                st.markdown(
                    f"""
                    <div class="ss-action-row" style="padding:0.65rem 0.9rem;">
                      <div style="display:flex; justify-content:space-between; flex-wrap:wrap; gap:0.5rem;">
                        <div><strong>{escape(item.title)}</strong> &nbsp;{badge_html('Confirmed' if badge_var == 'confirmed' else 'Estimated', badge_var)}</div>
                        <div style="font-variant-numeric:tabular-nums;">
                          <strong>{format_usd(item.recoverable_cents)}</strong>
                          <span style="color:{MUTED_GRAPHITE}; font-size:0.8rem;"> · {item.effort_hours:.2f}h · {format_usd(item.recovery_per_hour_cents)}/hr</span>
                        </div>
                      </div>
                      <div style="font-size:0.79rem; color:{MUTED_GRAPHITE}; margin-top:0.2rem;">
                        {escape(item.selection_rationale)} Affected: <span class="ss-mono">{escape(', '.join(item.affected_record_ids[:6]))}{'...' if len(item.affected_record_ids) > 6 else ''}</span>
                      </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c_btn:
                if item.affected_order_ids and st.button("Inspect", key=f"lab_ins_{item.action_id}", width="stretch"):
                    navigate_to("Investigate", carrier="All", tier="All", exception_type="All", order_id=item.affected_order_ids[0])

    with tab_prev:
        if not prevention_interventions:
            st.info("No stalled shipments have separate prevention exposure.")
        st.caption("Future prevention interventions target active stalled shipments (>48h silent) and are reported separately from historical recovery.")
        for item in prevention_interventions:
            c_chk, c_body, c_btn = st.columns([0.35, 3.3, 0.85])
            with c_chk:
                checked = st.checkbox(
                    "Select",
                    key=f"lab_chk_{item.action_id}",
                    label_visibility="collapsed",
                )
                if checked and item.action_id not in updated_selection:
                    updated_selection.add(item.action_id)
                    changed = True
                elif not checked and item.action_id in updated_selection:
                    updated_selection.discard(item.action_id)
                    changed = True
            with c_body:
                st.markdown(
                    f"""
                    <div class="ss-action-row" style="padding:0.65rem 0.9rem;">
                      <div style="display:flex; justify-content:space-between; flex-wrap:wrap; gap:0.5rem;">
                        <div><strong>{escape(item.title)}</strong> &nbsp;{badge_html('Future Prevention', 'sim')}</div>
                        <div style="font-variant-numeric:tabular-nums;">
                          <strong>{format_usd(item.recoverable_cents)}</strong>
                          <span style="color:{MUTED_GRAPHITE}; font-size:0.8rem;"> · {item.effort_hours:.2f}h · {format_usd(item.recovery_per_hour_cents)}/hr</span>
                        </div>
                      </div>
                      <div style="font-size:0.79rem; color:{MUTED_GRAPHITE}; margin-top:0.2rem;">
                        {escape(item.selection_rationale)} Affected: <span class="ss-mono">{escape(', '.join(item.affected_record_ids))}</span>
                      </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c_btn:
                if item.affected_order_ids and st.button("Inspect", key=f"lab_prev_ins_{item.action_id}", width="stretch"):
                    navigate_to("Investigate", carrier="All", tier="All", exception_type="All", order_id=item.affected_order_ids[0])

    with tab_ledger:
        st.markdown("**Assumptions & Limitations**")
        for note in sim_result["assumptions_and_limitations"]:
            st.markdown(f"- {note}")
        st.markdown("**Financial Claim Simulation Ledger (stable `claim_id` attribution)**")
        claim_df = pd.DataFrame([
            {
                "Claim ID": c["claim_id"],
                "Exception ID": c["exception_id"],
                "Order ID": c["order_id"] or "—",
                "Carrier": c["carrier"],
                "Category": c["claim_category"],
                "Sub-type": c["sub_type"],
                "Verified": format_usd(c["verified_cents"]),
                "Exposure": format_usd(c["effective_cents"]),
                "Est. Hours": f"{c['effort_hours']:.2f}",
                "Attributed?": "Yes" if c["claim_id"] in sim["attributed_claim_ids"] else "No",
            }
            for c in claims
        ])
        st.dataframe(claim_df, width="stretch", hide_index=True, height=300)

    if changed:
        st.session_state["lab_selected_ids"] = sorted(updated_selection)
        st.session_state.pop("lab_last_opt", None)
        st.rerun()
