"""SwiftSync — Logistics Reconciliation and Financial Recovery Engine.

Run locally with:
    streamlit run app.py
"""

from __future__ import annotations

import streamlit as st

from src.config import DEFAULT_DB_PATH, REPORTING_DATE_ISO
from src.service import ensure_demo_database
from ui.components import PAGES, init_session_state, navigate_to
from ui.pages.activity import render_activity
from ui.pages.communications import render_communications
from ui.pages.data_integrity import render_data_integrity
from ui.pages.investigate import render_investigate
from ui.pages.overview import render_overview
from ui.pages.recovery_lab import render_recovery_lab
from ui.theme import WORDMARK_SVG, inject_theme

PAGE_DESCRIPTIONS = {
    "Overview": "Exposure & action queue",
    "Investigate": "Shipment DNA inspector",
    "Recovery Lab": "Counterfactual simulator",
    "Data Integrity": "Repair & dirty-feed lab",
    "Communications": "Diagnoses & notices",
    "Activity": "Approvals & audit log",
}


def main() -> None:
    st.set_page_config(
        page_title="SwiftSync — Financial Recovery for Logistics",
        page_icon="S",
        layout="wide",
        initial_sidebar_state="auto",
    )

    # Zero-config initialization for fresh clones and Streamlit Community Cloud
    ensure_demo_database(DEFAULT_DB_PATH)

    inject_theme()
    init_session_state()

    with st.sidebar:
        st.markdown(WORDMARK_SVG, unsafe_allow_html=True)
        st.markdown('<div class="ss-nav-label">Workspace</div>', unsafe_allow_html=True)

        active = st.session_state["active_page"]
        for page_name in PAGES:
            is_active = page_name == active
            if st.button(
                page_name,
                key=f"nav_{page_name}",
                type="primary" if is_active else "secondary",
                width="stretch",
                help=PAGE_DESCRIPTIONS[page_name],
            ):
                if not is_active:
                    navigate_to(page_name)

        st.markdown(
            f"""
            <div class="ss-sidebar-foot">
              <div style="font-weight:600; color:#172B24; margin-bottom:0.2rem;">Every dollar accounted for.</div>
              <div>Snapshot: <span class="ss-mono">{REPORTING_DATE_ISO[:10]}</span></div>
              <div>Synthetic demo data · Integer USD cents</div>
              <div>No login · No external API keys</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    routes = {
        "Overview": render_overview,
        "Investigate": render_investigate,
        "Recovery Lab": render_recovery_lab,
        "Data Integrity": render_data_integrity,
        "Communications": render_communications,
        "Activity": render_activity,
    }
    routes.get(st.session_state["active_page"], render_overview)()


if __name__ == "__main__":
    main()
