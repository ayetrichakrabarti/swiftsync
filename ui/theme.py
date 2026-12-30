"""Visual design system and scoped CSS for SwiftSync.

Light editorial fintech theme inspired by disciplined financial interfaces:
warm paper ground, deep forest ink, signal lime highlights, hairline borders,
editorial serif headings, and tabular financial numerals.
"""

from __future__ import annotations

import streamlit as st

# Core palette tokens (shared with Plotly charts)
BG_PAPER = "#F5F4EF"
INK_FOREST = "#172B24"
SURFACE_WHITE = "#FFFFFF"
ACCENT_LIME = "#C9F36B"
GREEN_SECONDARY = "#49785B"
RISK_RED = "#A34335"
MUTED_GRAPHITE = "#68736D"
BORDER_HAIRLINE = "#D9DDD5"
SOFT_SAGE = "#E8ECE5"
SOFT_RED = "#F5E9E6"
SOFT_LIME = "#F1FBE0"

WORDMARK_SVG = """
<div class="ss-brand">
  <svg width="26" height="26" viewBox="0 0 28 28" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <rect width="28" height="28" rx="4" fill="#172B24"/>
    <path d="M7 9.5H17.5" stroke="#F5F4EF" stroke-width="2" stroke-linecap="square"/>
    <path d="M10.5 14H21" stroke="#C9F36B" stroke-width="2" stroke-linecap="square"/>
    <path d="M7 18.5H15.5" stroke="#F5F4EF" stroke-width="2" stroke-linecap="square"/>
    <rect x="19" y="17" width="3" height="3" fill="#C9F36B"/>
  </svg>
  <div class="ss-brand-text">
    <span class="ss-brand-name">SwiftSync</span>
    <span class="ss-brand-sub">Financial Recovery</span>
  </div>
</div>
"""


def inject_theme() -> None:
    """Inject scoped editorial CSS into the active Streamlit session."""
    st.markdown(
        f"""
        <style>
          /* Base typography & paper surface */
          html, body, [class*="css"] {{
            font-family: "Inter", "Segoe UI", -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif;
            color: {INK_FOREST};
          }}
          .stApp {{
            background-color: {BG_PAPER};
            overflow-x: hidden;
          }}
          [data-testid="stAppViewContainer"], section.main {{
            overflow-x: hidden;
          }}
          /* Hide Streamlit chrome clutter while keeping sidebar toggle */
          #MainMenu {{ visibility: hidden; }}
          footer {{ visibility: hidden; }}
          header[data-testid="stHeader"] {{
            background-color: rgba(245, 244, 239, 0.94);
            border-bottom: 1px solid {BORDER_HAIRLINE};
          }}
          /* Main content width & rhythm */
          .block-container {{
            padding-top: 3.9rem;
            padding-bottom: 3.5rem;
            max-width: 1320px;
            box-sizing: border-box;
          }}

          /* Sidebar styling — Mercury-style ghost nav */
          section[data-testid="stSidebar"] {{
            background-color: {SURFACE_WHITE};
            border-right: 1px solid {BORDER_HAIRLINE};
          }}
          section[data-testid="stSidebar"] .block-container {{
            padding-top: 1.25rem;
            padding-left: 0.95rem;
            padding-right: 0.95rem;
          }}
          section[data-testid="stSidebar"] .stButton > button[kind="secondary"],
          section[data-testid="stSidebar"] .stButton > button[data-testid="stBaseButton-secondary"] {{
            background-color: transparent;
            border: 1px solid transparent;
            color: {MUTED_GRAPHITE};
            text-align: left;
            justify-content: flex-start;
            font-weight: 500;
            padding: 0.48rem 0.75rem;
          }}
          section[data-testid="stSidebar"] .stButton > button[kind="secondary"]:hover,
          section[data-testid="stSidebar"] .stButton > button[data-testid="stBaseButton-secondary"]:hover {{
            background-color: {BG_PAPER};
            border-color: transparent;
            color: {INK_FOREST};
          }}
          section[data-testid="stSidebar"] .stButton > button[kind="primary"],
          section[data-testid="stSidebar"] .stButton > button[data-testid="stBaseButton-primary"] {{
            background-color: {INK_FOREST};
            border: 1px solid {INK_FOREST};
            color: #F5F4EF;
            text-align: left;
            justify-content: flex-start;
            font-weight: 600;
            padding: 0.48rem 0.75rem;
          }}
          .ss-brand {{
            display: flex;
            align-items: center;
            gap: 10px;
            padding-bottom: 1rem;
            margin-bottom: 1rem;
            border-bottom: 1px solid {BORDER_HAIRLINE};
          }}
          .ss-brand-text {{
            display: flex;
            flex-direction: column;
            line-height: 1.1;
          }}
          .ss-brand-name {{
            font-family: Georgia, "Iowan Old Style", "Palatino Linotype", serif;
            font-size: 1.2rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            color: {INK_FOREST};
          }}
          .ss-brand-sub {{
            font-size: 0.68rem;
            text-transform: uppercase;
            letter-spacing: 0.09em;
            color: {MUTED_GRAPHITE};
            margin-top: 2px;
          }}
          .ss-nav-label {{
            font-size: 0.68rem;
            text-transform: uppercase;
            letter-spacing: 0.09em;
            color: {MUTED_GRAPHITE};
            margin: 0.4rem 0 0.45rem 0;
            font-weight: 600;
          }}
          .ss-sidebar-foot {{
            margin-top: 1.5rem;
            padding-top: 0.85rem;
            border-top: 1px solid {BORDER_HAIRLINE};
            font-size: 0.74rem;
            color: {MUTED_GRAPHITE};
            line-height: 1.45;
          }}

          /* Editorial headings */
          .ss-eyebrow {{
            font-size: 0.72rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.1em;
            color: {GREEN_SECONDARY};
            margin-bottom: 0.3rem;
          }}
          .ss-page-title {{
            font-family: Georgia, "Iowan Old Style", "Palatino Linotype", serif;
            font-size: 2.05rem;
            font-weight: 600;
            letter-spacing: -0.025em;
            line-height: 1.15;
            color: {INK_FOREST};
            margin: 0 0 0.25rem 0;
          }}
          .ss-page-subtitle {{
            font-size: 0.94rem;
            color: {MUTED_GRAPHITE};
            margin: 0 0 1.2rem 0;
            max-width: 720px;
            line-height: 1.45;
          }}
          .ss-section-head {{
            font-family: Georgia, "Iowan Old Style", "Palatino Linotype", serif;
            font-size: 1.22rem;
            font-weight: 600;
            letter-spacing: -0.015em;
            color: {INK_FOREST};
            margin: 0.2rem 0 0.15rem 0;
          }}
          .ss-section-note {{
            font-size: 0.82rem;
            color: {MUTED_GRAPHITE};
            margin-bottom: 0.75rem;
          }}

          /* Hero forest card */
          .ss-hero {{
            background-color: {INK_FOREST};
            color: #F5F4EF;
            border: 1px solid {INK_FOREST};
            border-radius: 6px;
            padding: 1.45rem 1.65rem;
            min-height: 215px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
          }}
          .ss-hero-eyebrow {{
            font-size: 0.7rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.12em;
            color: {ACCENT_LIME};
            margin-bottom: 0.4rem;
          }}
          .ss-hero-value {{
            font-family: Georgia, "Iowan Old Style", "Palatino Linotype", serif;
            font-size: 2.95rem;
            font-weight: 600;
            line-height: 1.05;
            letter-spacing: -0.03em;
            color: #FFFFFF;
            font-variant-numeric: tabular-nums;
            margin: 0.1rem 0 0.8rem 0;
          }}
          .ss-hero-split {{
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 0.75rem 1rem;
            padding-top: 0.85rem;
            border-top: 1px solid rgba(245, 244, 239, 0.18);
          }}
          .ss-card {{
            background-color: {SURFACE_WHITE};
            border: 1px solid {BORDER_HAIRLINE};
            border-radius: 6px;
            padding: 1.2rem 1.3rem;
            min-height: 215px;
          }}
          .ss-card-muted {{
            background-color: #EFECE5;
            border: 1px solid {BORDER_HAIRLINE};
            border-radius: 6px;
            padding: 0.95rem 1.15rem;
          }}
          .ss-kpi-card {{
            background-color: {SURFACE_WHITE};
            border: 1px solid {BORDER_HAIRLINE};
            border-radius: 6px;
            padding: 1.05rem 1.15rem 0.7rem 1.15rem;
            margin-bottom: 0.35rem;
          }}
          .ss-kpi-label {{
            font-size: 0.72rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.08em;
            color: {MUTED_GRAPHITE};
            margin-bottom: 0.35rem;
          }}
          .ss-kpi-value {{
            font-family: Georgia, "Iowan Old Style", "Palatino Linotype", serif;
            font-size: 1.75rem;
            font-weight: 600;
            color: {INK_FOREST};
            font-variant-numeric: tabular-nums;
            line-height: 1.15;
          }}
          .ss-kpi-value.risk {{
            color: {RISK_RED};
          }}
          .ss-kpi-sub {{
            font-size: 0.78rem;
            color: {MUTED_GRAPHITE};
            margin-top: 0.28rem;
            font-variant-numeric: tabular-nums;
          }}

          /* Badges */
          .ss-badge {{
            display: inline-block;
            font-size: 0.67rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.07em;
            padding: 2px 7px;
            border-radius: 3px;
            border: 1px solid transparent;
            white-space: nowrap;
          }}
          .ss-badge-confirmed {{
            background-color: {SOFT_RED};
            color: {RISK_RED};
            border-color: #E2C5BF;
          }}
          .ss-badge-estimated {{
            background-color: {SOFT_SAGE};
            color: {INK_FOREST};
            border-color: {BORDER_HAIRLINE};
          }}
          .ss-badge-sim {{
            background-color: {SOFT_LIME};
            color: {INK_FOREST};
            border-color: #B4DB57;
          }}
          .ss-badge-review {{
            background-color: #F4EFE4;
            color: #6E5827;
            border-color: #DDD0B4;
          }}
          .ss-badge-good {{
            background-color: #E7F0EA;
            color: #24513A;
            border-color: #C3D8CA;
          }}

          /* Evidence Passport */
          .ss-passport {{
            background-color: {SURFACE_WHITE};
            border: 1px solid {BORDER_HAIRLINE};
            border-left: 3px solid {INK_FOREST};
            border-radius: 4px;
            padding: 1rem 1.15rem;
            margin-bottom: 0.75rem;
          }}
          .ss-passport-risk {{
            border-left-color: {RISK_RED};
          }}
          .ss-passport-title {{
            font-family: Georgia, "Iowan Old Style", "Palatino Linotype", serif;
            font-size: 1.02rem;
            font-weight: 600;
            color: {INK_FOREST};
          }}
          .ss-mono {{
            font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
            font-size: 0.8rem;
            font-variant-numeric: tabular-nums;
          }}

          /* Action queue rows */
          .ss-action-row {{
            background-color: {SURFACE_WHITE};
            border: 1px solid {BORDER_HAIRLINE};
            border-radius: 5px;
            padding: 0.75rem 0.95rem;
            margin-bottom: 0.4rem;
          }}
          .ss-action-rank {{
            font-family: Georgia, serif;
            font-size: 0.95rem;
            font-weight: 700;
            color: {GREEN_SECONDARY};
            margin-right: 0.4rem;
          }}

          /* Buttons — restrained editorial look */
          .stButton > button {{
            border-radius: 4px;
            border: 1px solid {BORDER_HAIRLINE};
            background-color: {SURFACE_WHITE};
            color: {INK_FOREST};
            font-weight: 500;
            font-size: 0.83rem;
            padding: 0.4rem 0.75rem;
            transition: background-color 0.12s ease, border-color 0.12s ease;
          }}
          .stButton > button:hover {{
            background-color: {SOFT_SAGE};
            border-color: {INK_FOREST};
            color: {INK_FOREST};
          }}
          .stButton > button[kind="primary"] {{
            background-color: {INK_FOREST};
            border-color: {INK_FOREST};
            color: #F5F4EF;
          }}
          .stButton > button[kind="primary"]:hover {{
            background-color: #244036;
            border-color: #244036;
            color: #FFFFFF;
          }}
          .stDownloadButton > button {{
            border-radius: 4px;
            border: 1px solid {BORDER_HAIRLINE};
            background-color: {SURFACE_WHITE};
            color: {INK_FOREST};
            font-size: 0.82rem;
            font-weight: 500;
          }}
          .stDownloadButton > button:hover {{
            background-color: {SOFT_LIME};
            border-color: {INK_FOREST};
          }}

          /* Hairline divider */
          .ss-divider {{
            height: 1px;
            background-color: {BORDER_HAIRLINE};
            margin: 1.25rem 0 1.15rem 0;
          }}

          /* Compact dataframe styling */
          div[data-testid="stDataFrame"] {{
            border: 1px solid {BORDER_HAIRLINE};
            border-radius: 5px;
            overflow: hidden;
            background-color: {SURFACE_WHITE};
          }}

          .ss-hero-metric-label {{
            font-size: 0.66rem;
            text-transform: uppercase;
            letter-spacing: 0.08em;
            color: rgba(245, 244, 239, 0.68);
          }}
          .ss-hero-metric-val {{
            font-size: 1.02rem;
            font-weight: 600;
            font-variant-numeric: tabular-nums;
            color: #FFFFFF;
            margin-top: 2px;
            white-space: nowrap;
          }}
          .ss-hero-metric-val.lime {{
            color: {ACCENT_LIME};
          }}

          /* Compact editorial tables & KV ledger (zero horizontal clipping) */
          .ss-ledger-panel {{
            background-color: {SURFACE_WHITE};
            border: 1px solid {BORDER_HAIRLINE};
            border-radius: 6px;
            padding: 0.85rem 1rem;
            height: 100%;
          }}
          .ss-kv-row {{
            display: flex;
            justify-content: space-between;
            align-items: baseline;
            gap: 0.75rem;
            padding: 0.34rem 0;
            border-bottom: 1px solid #ECEEE8;
            font-size: 0.8rem;
          }}
          .ss-kv-row:last-child {{
            border-bottom: none;
          }}
          .ss-kv-key {{
            color: {MUTED_GRAPHITE};
            white-space: nowrap;
            font-size: 0.76rem;
          }}
          .ss-kv-val {{
            color: {INK_FOREST};
            font-weight: 500;
            text-align: right;
            overflow-wrap: anywhere;
            font-variant-numeric: tabular-nums;
          }}
          .ss-mini-table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 0.78rem;
            font-variant-numeric: tabular-nums;
          }}
          .ss-mini-table th {{
            text-align: left;
            font-size: 0.67rem;
            text-transform: uppercase;
            letter-spacing: 0.07em;
            color: {MUTED_GRAPHITE};
            font-weight: 600;
            padding: 0.25rem 0.35rem 0.45rem 0.15rem;
            border-bottom: 1px solid {BORDER_HAIRLINE};
          }}
          .ss-mini-table td {{
            padding: 0.42rem 0.35rem 0.42rem 0.15rem;
            border-bottom: 1px solid #ECEEE8;
            vertical-align: top;
            color: {INK_FOREST};
          }}
          .ss-mini-table tr:last-child td {{
            border-bottom: none;
          }}
          .ss-empty-state {{
            background-color: {SURFACE_WHITE};
            border: 1px dashed {BORDER_HAIRLINE};
            border-radius: 6px;
            padding: 1.05rem 1.25rem;
            font-size: 0.85rem;
            color: {MUTED_GRAPHITE};
          }}
          .ss-filter-bar {{
            background-color: {SOFT_LIME};
            border: 1px solid #C6DF85;
            border-radius: 4px;
            padding: 0.48rem 0.85rem;
            font-size: 0.82rem;
            color: {INK_FOREST};
          }}
          /* Restrained Streamlit alerts */
          div[data-testid="stAlert"] {{
            background-color: #EFECE5;
            border: 1px solid {BORDER_HAIRLINE};
            color: {INK_FOREST};
            border-radius: 5px;
          }}

          /* Responsive adjustments */
          @media (max-width: 900px) {{
            .block-container {{
              padding-top: 3.4rem;
              padding-left: 0.85rem;
              padding-right: 0.85rem;
              max-width: 100vw;
              overflow-x: hidden;
            }}
            .ss-hero-split {{
              grid-template-columns: repeat(2, minmax(0, 1fr));
            }}
            .ss-hero-value {{
              font-size: 2.2rem;
            }}
            .ss-page-title {{
              font-size: 1.55rem;
            }}
            .ss-card, .ss-hero {{
              min-height: auto;
            }}
          }}
        </style>
        """,
        unsafe_allow_html=True,
    )
