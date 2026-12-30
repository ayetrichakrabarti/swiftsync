"""Communications page — evidence-backed diagnoses, dispute notice, customer update."""

from __future__ import annotations

import streamlit as st

from src.config import DEFAULT_DB_PATH
from src.service import get_diagnoses_and_comms
from ui.components import (
    badge_html,
    navigate_to,
    render_divider,
    render_page_header,
    render_section_header,
)
from ui.theme import BORDER_HAIRLINE, MUTED_GRAPHITE


def render_communications() -> None:
    render_page_header(
        eyebrow="Diagnosis & Stakeholder Communications",
        title="Evidence-backed notices, ready to review.",
        subtitle=(
            "Plain-English diagnoses for the three highest-impact exceptions, one carrier billing "
            "dispute notice, and one proactive customer update. Generated deterministically from SQLite — "
            "no external emails are sent and no AI fabricates figures."
        ),
    )

    bundle = get_diagnoses_and_comms(DEFAULT_DB_PATH)
    st.markdown(
        f'<div class="ss-card-muted" style="font-size:0.83rem; margin-bottom:1.1rem;">'
        f'{badge_html("Local Drafts Only", "review")} &nbsp;'
        f'All copy below is generated from database snapshot <strong>{bundle["generated_at"]}</strong>. '
        f'Use the built-in copy icon on each text block or download the drafts directly. '
        f'<strong>No real emails are sent.</strong>'
        f'</div>',
        unsafe_allow_html=True,
    )

    render_section_header(
        "Top three highest-impact diagnoses",
        "Exact order IDs, timestamps, contracted vs. invoiced amounts, and recommended actions.",
    )
    for diag in bundle["top_diagnoses"]:
        d_left, d_right = st.columns([3.4, 1.0], gap="small")
        with d_left:
            is_conf = diag["exposure_type"] == "confirmed"
            st.markdown(
                f"""
                <div class="ss-passport {'ss-passport-risk' if is_conf else ''}">
                  <div style="display:flex; justify-content:space-between; align-items:baseline; flex-wrap:wrap; gap:0.5rem;">
                    <div>
                      <span class="ss-action-rank">0{diag['rank']}</span>
                      <span class="ss-passport-title">{diag['exception_id']} · {diag['order_id']}</span>
                      &nbsp;{badge_html(diag['exposure_type'], 'confirmed' if is_conf else 'estimated')}
                    </div>
                    <strong style="font-family:Georgia,serif; font-size:1.1rem; font-variant-numeric:tabular-nums;">
                      {diag['exposure_formatted']}
                    </strong>
                  </div>
                  <div style="font-size:0.86rem; margin-top:0.4rem; line-height:1.45;">
                    {diag['diagnosis']}
                  </div>
                  <div style="font-size:0.78rem; color:{MUTED_GRAPHITE}; border-top:1px solid {BORDER_HAIRLINE}; padding-top:0.4rem; margin-top:0.45rem;">
                    Contracted: <strong>{diag['contracted_formatted']}</strong> &nbsp;·&nbsp;
                    Invoiced: <strong>{diag['invoiced_formatted']}</strong> &nbsp;·&nbsp;
                    Carrier: <strong>{diag['carrier']}</strong> &nbsp;·&nbsp;
                    Timestamp: <span class="ss-mono">{diag['timestamp'] or '—'}</span>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with d_right:
            st.markdown("<div style='height: 0.45rem;'></div>", unsafe_allow_html=True)
            if st.button("Investigate order →", key=f"comm_inv_{diag['rank']}", width="stretch"):
                navigate_to("Investigate", order_id=diag["order_id"], exception_id=diag["exception_id"])
            if st.button("Open Action Log", key=f"comm_act_{diag['rank']}", width="stretch"):
                navigate_to("Activity", exception_id=diag["exception_id"], order_id=diag["order_id"])

    render_divider()

    # Dispute Notice & Customer Update side by side
    c1, c2 = st.columns(2, gap="medium")
    dispute = bundle["carrier_dispute_notice"]
    cust = bundle["customer_update"]

    with c1:
        render_section_header(
            "Carrier dispute notice",
            f"Target carrier: {dispute['carrier'] or 'None'} ({dispute.get('invoice_count', 0)} confirmed invoices).",
        )
        st.code(dispute["body"], language=None, wrap_lines=True)
        b1, b2 = st.columns(2)
        with b1:
            st.download_button(
                "Download notice (.txt)",
                dispute["body"],
                file_name=f"dispute_notice_{dispute['carrier'] or 'none'}.txt",
                mime="text/plain",
                width="stretch",
            )
        with b2:
            if dispute.get("carrier") and st.button("Inspect carrier disputes →", width="stretch"):
                navigate_to("Investigate", carrier=dispute["carrier"], exception_type="BILLING_OVERCHARGE")

    with c2:
        render_section_header(
            "Proactive customer update",
            f"Order {cust.get('order_id') or 'None'} — {cust.get('customer_name') or 'N/A'}.",
        )
        st.code(cust["body"], language=None, wrap_lines=True)
        b3, b4 = st.columns(2)
        with b3:
            st.download_button(
                "Download update (.txt)",
                cust["body"],
                file_name=f"customer_update_{cust.get('order_id') or 'none'}.txt",
                mime="text/plain",
                width="stretch",
            )
        with b4:
            if cust.get("order_id") and st.button("Inspect shipment →", width="stretch"):
                navigate_to("Investigate", order_id=cust["order_id"], exception_id=cust.get("exception_id", ""))
