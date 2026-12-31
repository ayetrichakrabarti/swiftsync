"""Reusable navigation, KPI, badge, and Plotly helpers for SwiftSync UI."""

from __future__ import annotations

from html import escape
from typing import Any

import plotly.graph_objects as go
import streamlit as st

from ui.theme import (
    ACCENT_LIME,
    BG_PAPER,
    BORDER_HAIRLINE,
    GREEN_SECONDARY,
    INK_FOREST,
    MUTED_GRAPHITE,
    RISK_RED,
    SURFACE_WHITE,
)

PAGES = [
    "Overview",
    "Investigate",
    "Recovery Lab",
    "Data Integrity",
    "Communications",
    "Activity",
]


def init_session_state() -> None:
    """Initialize persistent cross-page navigation & filter state once."""
    qp = st.query_params
    defaults: dict[str, Any] = {
        "active_page": qp.get("page", "Overview") if qp.get("page", "Overview") in PAGES else "Overview",
        "filter_carrier": qp.get("carrier", "All"),
        "filter_tier": qp.get("tier", "All"),
        "filter_type": qp.get("type", "All"),
        "selected_order_id": qp.get("order_id", ""),
        "selected_exception_id": qp.get("exception_id", ""),
        "preselected_action_ids": [],
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def navigate_to(
    page: str,
    *,
    carrier: str | None = None,
    tier: str | None = None,
    exception_type: str | None = None,
    order_id: str | None = None,
    exception_id: str | None = None,
    action_ids: list[str] | None = None,
    exceptions_only: bool = False,
) -> None:
    """Switch active page cleanly while preserving context and query params."""
    if page not in PAGES:
        return
    st.session_state["active_page"] = page
    st.query_params["page"] = page

    if exceptions_only:
        st.query_params["exceptions_only"] = "1"
    elif "exceptions_only" in st.query_params:
        del st.query_params["exceptions_only"]
    if carrier is not None:
        st.session_state["filter_carrier"] = carrier
        st.query_params["carrier"] = carrier
    if tier is not None:
        st.session_state["filter_tier"] = tier
        st.query_params["tier"] = tier
    if exception_type is not None:
        st.session_state["filter_type"] = exception_type
        st.query_params["type"] = exception_type
    if order_id is not None:
        st.session_state["selected_order_id"] = order_id
        if order_id:
            st.query_params["order_id"] = order_id
        elif "order_id" in st.query_params:
            del st.query_params["order_id"]
    if order_id is not None and exception_id is None:
        exception_id = ""
    if exception_id is not None:
        st.session_state["selected_exception_id"] = exception_id
        if exception_id:
            st.query_params["exception_id"] = exception_id
        elif "exception_id" in st.query_params:
            del st.query_params["exception_id"]
    if action_ids is not None:
        st.session_state["preselected_action_ids"] = list(action_ids)
    st.rerun()


def render_page_header(eyebrow: str, title: str, subtitle: str) -> None:
    """Render editorial serif page header with subtle eyebrow label."""
    st.markdown(
        f"""
        <div class="ss-eyebrow">{escape(eyebrow)}</div>
        <h1 class="ss-page-title">{escape(title)}</h1>
        <p class="ss-page-subtitle">{escape(subtitle)}</p>
        """,
        unsafe_allow_html=True,
    )


def render_section_header(title: str, note: str = "") -> None:
    note_html = f'<div class="ss-section-note">{escape(note)}</div>' if note else ""
    st.markdown(
        f'<div class="ss-section-head">{escape(title)}</div>{note_html}',
        unsafe_allow_html=True,
    )


def render_divider() -> None:
    st.markdown('<div class="ss-divider"></div>', unsafe_allow_html=True)


def badge_html(label: str, variant: str = "estimated") -> str:
    return f'<span class="ss-badge ss-badge-{escape(variant)}">{escape(label)}</span>'


def base_plotly_layout(height: int = 290, show_legend: bool = True) -> dict[str, Any]:
    """Return consistent light editorial layout settings for Plotly charts."""
    return {
        "height": height,
        "paper_bgcolor": SURFACE_WHITE,
        "plot_bgcolor": SURFACE_WHITE,
        "margin": dict(l=12, r=16, t=24, b=16),
        "font": dict(
            family="Inter, Segoe UI, Helvetica Neue, Arial, sans-serif",
            color=INK_FOREST,
            size=12,
        ),
        "showlegend": show_legend,
        "legend": dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0,
            font=dict(size=12, color=MUTED_GRAPHITE),
        ),
        "xaxis": dict(
            showgrid=False,
            linecolor=BORDER_HAIRLINE,
            tickfont=dict(color=MUTED_GRAPHITE, size=12),
        ),
        "yaxis": dict(
            gridcolor="#ECEEE8",
            zerolinecolor=BORDER_HAIRLINE,
            tickfont=dict(color=MUTED_GRAPHITE, size=12),
        ),
    }


def make_stacked_exposure_bar(
    labels: list[str],
    confirmed_usd: list[float],
    estimated_usd: list[float],
    horizontal: bool = True,
    height: int = 285,
) -> go.Figure:
    """Build a crisp confirmed-vs-estimated stacked bar chart."""
    fig = go.Figure()
    if horizontal:
        fig.add_trace(
            go.Bar(
                y=labels,
                x=confirmed_usd,
                name="Confirmed discrepancy",
                orientation="h",
                marker_color=RISK_RED,
                hovertemplate="%{y}<br>Confirmed: $%{x:,.2f}<extra></extra>",
            )
        )
        fig.add_trace(
            go.Bar(
                y=labels,
                x=estimated_usd,
                name="Estimated exposure",
                orientation="h",
                marker_color=GREEN_SECONDARY,
                hovertemplate="%{y}<br>Estimated: $%{x:,.2f}<extra></extra>",
            )
        )
    else:
        fig.add_trace(
            go.Bar(
                x=labels,
                y=confirmed_usd,
                name="Confirmed discrepancy",
                marker_color=RISK_RED,
                hovertemplate="%{x}<br>Confirmed: $%{y:,.2f}<extra></extra>",
            )
        )
        fig.add_trace(
            go.Bar(
                x=labels,
                y=estimated_usd,
                name="Estimated exposure",
                marker_color=GREEN_SECONDARY,
                hovertemplate="%{x}<br>Estimated: $%{y:,.2f}<extra></extra>",
            )
        )

    layout = base_plotly_layout(height=height)
    layout["barmode"] = "stack"
    if horizontal:
        layout["yaxis"]["autorange"] = "reversed"
        layout["xaxis"]["tickprefix"] = "$"
        layout["xaxis"]["showgrid"] = True
        layout["xaxis"]["gridcolor"] = "#ECEEE8"
        layout["yaxis"]["showgrid"] = False
    else:
        layout["yaxis"]["tickprefix"] = "$"
    fig.update_layout(**layout)
    return fig


def make_recovery_comparison_chart(
    baseline_usd: float,
    recoverable_usd: float,
    remaining_usd: float,
    prevention_usd: float,
) -> go.Figure:
    """Build Recovery Lab before-vs-after waterfall/comparison chart."""
    labels = ["Outstanding", "Recovery", "Remaining", "Prevention*"]
    values = [baseline_usd, recoverable_usd, remaining_usd, prevention_usd]
    colors = [INK_FOREST, ACCENT_LIME, RISK_RED, GREEN_SECONDARY]

    fig = go.Figure(
        go.Bar(
            x=labels,
            y=values,
            marker=dict(color=colors, line=dict(color=INK_FOREST, width=0.8)),
            text=[f"${v:,.2f}" for v in values],
            textposition="outside",
            textfont=dict(color=INK_FOREST, size=12),
            hovertemplate="%{x}: $%{y:,.2f}<extra></extra>",
        )
    )
    layout = base_plotly_layout(height=300, show_legend=False)
    layout["yaxis"]["tickprefix"] = "$"
    layout["yaxis"]["rangemode"] = "tozero"
    top_pad = max(values) * 1.18 if values else 1000
    layout["yaxis"]["range"] = [0, max(top_pad, 100)]
    fig.update_layout(**layout)
    return fig
