"""SwiftSync — Logistics Reconciliation and Financial Recovery Engine.

Run locally with:
    streamlit run app.py
"""

from __future__ import annotations

import sqlite3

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
    with st.spinner("Preparing shipment records…"):
        ensure_demo_database(DEFAULT_DB_PATH)

    inject_theme()
    init_session_state()

    with st.sidebar:
        st.markdown(WORDMARK_SVG, unsafe_allow_html=True)
        st.markdown('<div class="ss-nav-label">Workspace</div>', unsafe_allow_html=True)

        active = st.session_state["active_page"]
        icons = ["dashboard", "travel_explore", "tune", "database", "mail", "history"]
        for page_name, icon in zip(PAGES, icons):
            if page_name == "Data Integrity":
                st.markdown('<div class="ss-nav-label">Operations</div>', unsafe_allow_html=True)
            is_active = page_name == active
            if st.button(
                page_name,
                key=f"nav_{page_name}",
                type="primary" if is_active else "secondary",
                width="stretch",
                icon=f":material/{icon}:",
                help=PAGE_DESCRIPTIONS[page_name],
            ):
                if not is_active:
                    navigate_to(page_name)

        st.markdown(
            f"""
            <div class="ss-sidebar-foot">
              <strong>SwiftShip Logistics</strong><br/>
              Synthetic data · USD<br/>
              Snapshot {REPORTING_DATE_ISO[:10]}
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
    try:
        main()
    except (sqlite3.Error, OSError):
        st.error("Could not access the shipment database or source files. Check storage and refresh before retrying.")
        if st.button("Retry loading"):
            st.rerun()
