"""Visual design system and scoped CSS for SwiftSync.

Light editorial fintech theme inspired by disciplined financial interfaces:
warm paper ground, deep forest ink, signal lime highlights, hairline borders,
compact sans-serif headings, and tabular financial numerals.
"""

from __future__ import annotations

import streamlit as st

# Core palette tokens (shared with Plotly charts)
BG_PAPER = "#F7F9F8"
INK_FOREST = "#123D33"
SURFACE_WHITE = "#FFFFFF"
ACCENT_LIME = "#C9F36B"
GREEN_SECONDARY = "#216B57"
RISK_RED = "#A34335"
MUTED_GRAPHITE = "#52645F"
BORDER_HAIRLINE = "#DAE3DF"
SOFT_SAGE = "#E8ECE5"
SOFT_RED = "#F5E9E6"
SOFT_LIME = "#F1FBE0"

WORDMARK_SVG = """
<div class="ss-brand">
  <svg width="26" height="26" viewBox="0 0 28 28" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <rect width="28" height="28" rx="4" fill="#123D33"/>
    <path d="M7 9.5H17.5" stroke="#F7F9F8" stroke-width="2" stroke-linecap="square"/>
    <path d="M10.5 14H21" stroke="#C9F36B" stroke-width="2" stroke-linecap="square"/>
    <path d="M7 18.5H15.5" stroke="#F7F9F8" stroke-width="2" stroke-linecap="square"/>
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
            background-color: transparent; height: 2.4rem;
          }}
          /* Main content width & rhythm */
          [data-testid="stMainBlockContainer"] {{
            padding: 2.75rem clamp(1.2rem, 3.4vw, 3.5rem) 3rem !important;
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
            color: #F7F9F8;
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
            font-family: "Segoe UI", Arial, sans-serif;
            font-size: 1.2rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            color: {INK_FOREST};
          }}
          .ss-brand-sub {{
            font-size: .74rem;
            text-transform: uppercase;
            letter-spacing: 0.09em;
            color: {MUTED_GRAPHITE};
            margin-top: 2px;
          }}
          .ss-nav-label {{
            font-size: .74rem;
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
            font-size: .78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.1em;
            color: {GREEN_SECONDARY};
            margin-bottom: 0.3rem;
          }}
          [data-testid="stMarkdownContainer"] h1.ss-page-title {{
            font-family: "Segoe UI", Arial, sans-serif;
            font-size: 1.85rem; padding: 0;
            font-weight: 600;
            letter-spacing: -0.025em;
            line-height: 1.15;
            color: {INK_FOREST};
            margin: 0 0 0.25rem 0;
          }}
          .ss-page-subtitle {{
            font-size: 0.94rem;
            color: {MUTED_GRAPHITE};
            margin: 0 0 .3rem 0;
            max-width: 720px;
            line-height: 1.45;
          }}
          .ss-section-head {{
            font-family: "Segoe UI", Arial, sans-serif;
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
            color: #F7F9F8;
            border: 1px solid {INK_FOREST};
            border-radius: 6px;
            padding: 1.45rem 1.65rem;
            min-height: 215px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
          }}
          .ss-hero-eyebrow {{
            font-size: .78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.12em;
            color: {ACCENT_LIME};
            margin-bottom: 0.4rem;
          }}
          .ss-hero-value {{
            font-family: "Segoe UI", Arial, sans-serif;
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
            background-color: #EDF2EF;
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
            font-size: .78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.08em;
            color: {MUTED_GRAPHITE};
            margin-bottom: 0.35rem;
          }}
          .ss-kpi-value {{
            font-family: "Segoe UI", Arial, sans-serif;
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
            font-size: .74rem;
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
            font-family: "Segoe UI", Arial, sans-serif;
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
            font-family: inherit;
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
            color: #F7F9F8;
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
            margin: .2rem 0;
          }}

          /* Compact dataframe styling */
          div[data-testid="stDataFrame"] {{
            border: 1px solid {BORDER_HAIRLINE};
            border-radius: 5px;
            overflow: hidden;
            background-color: {SURFACE_WHITE};
          }}

          .ss-hero-metric-label {{
            font-size: .76rem;
            text-transform: uppercase;
            letter-spacing: 0.08em;
            color: #D5E8E2;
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
            font-size: .74rem;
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
            background-color: #EDF2EF;
            border: 1px solid {BORDER_HAIRLINE};
            color: {INK_FOREST};
            border-radius: 5px;
          }}

          [data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{gap:.3rem}}
          [data-testid="stSidebar"] button[data-testid^="stBaseButton-"] {{
            justify-content:flex-start; gap:.7rem; padding:.65rem .85rem;
            border:0; background:transparent; color:#435550; border-radius:6px;
          }}
          [data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {{
            background:#DDEFE7; color:#104D3C; box-shadow:inset 3px 0 #176950;
          }}
          [data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] p {{font-weight:650}}
          [data-testid="stSidebar"] button[data-testid^="stBaseButton-"]:hover {{background:#EAF3EE}}
          [data-testid="stSidebar"] .ss-nav-label {{margin-top:1.2rem}}
          [data-testid="stSidebarUserContent"] {{padding:0}}
          [data-testid="stSidebar"] button[data-testid^="stBaseButton-"]>div,
          [data-testid="stSidebar"] button span[data-has-shortcut] {{width:100%;justify-content:flex-start!important;gap:.8rem}}
          [data-testid="stSidebar"] .ss-brand {{margin-bottom:.25rem}}
          [data-testid="stSidebar"] .ss-nav-label {{margin-bottom:.6rem}}
          [data-testid="stMarkdownContainer"] .ss-page-subtitle {{margin-bottom:1rem}}
          [data-testid="stMain"] [data-testid="stHorizontalBlock"]:has(.ss-kpi-card) {{align-items:stretch}}
          @media(max-width:760px) {{
            [data-testid="stHorizontalBlock"]:has(.st-key-overview_carrier),
            [data-testid="stHorizontalBlock"]:has(.ss-kpi-card) {{
              display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr));gap:.65rem!important;
            }}
            [data-testid="stHorizontalBlock"]:has(.ss-kpi-card)>[data-testid="stColumn"],
            [data-testid="stHorizontalBlock"]:has(.st-key-overview_carrier)>[data-testid="stColumn"] {{
              width:100%!important;min-width:0!important;
            }}
            [data-testid="stMain"] .ss-kpi-card {{min-height:118px}}
            .ss-kpi-card .ss-kpi-label {{font-size:.8rem}}
            .ss-kpi-card .ss-kpi-value {{font-size:1.2rem}}
            .ss-kpi-card .ss-kpi-sub {{font-size:.78rem}}
          }}
          [data-testid="stMain"] [data-testid="stVerticalBlock"] {{gap:.8rem}}
          [data-testid="stMain"] [data-testid="stColumn"] [data-testid="stVerticalBlock"] {{gap:.45rem}}
          [data-testid="stMain"] button:focus-visible, [data-testid="stSidebar"] button:focus-visible {{
            outline:3px solid #14765E; outline-offset:2px;
          }}
          .ss-kpi-card,.ss-hero,.ss-passport,.ss-action-row,.ss-ledger-panel,.ss-filter-bar {{
            overflow-wrap:anywhere; font-variant-numeric:tabular-nums;
          }}
          .ss-kpi-card {{min-height:126px; margin:0; padding:1rem}}
          .ss-kpi-label,.ss-hero-metric-label {{text-transform:none;letter-spacing:.005em;font-size:.86rem}}
          .ss-kpi-value {{font-size:clamp(1.35rem,2vw,1.8rem);letter-spacing:-.035em}}
          .ss-kpi-sub,.ss-section-note,.ss-kv-key,.ss-kv-val,.ss-mini-table td {{font-size:.85rem}}
          .ss-mini-table {{table-layout:fixed;}}
          .ss-mini-table td,.ss-mini-table th {{overflow-wrap:anywhere}}
          .ss-section-head {{font-size:1.13rem; font-weight:650}}
          .ss-section-note {{margin-bottom:.2rem}}
          .ss-hero-split {{grid-template-columns:repeat(auto-fit,minmax(115px,1fr))}}
          .ss-summary {{display:grid;grid-template-columns:repeat(4,1fr);padding:1.15rem 0;
            color:white;background:#123D33;border-radius:7px; font-variant-numeric:tabular-nums}}
          .ss-summary>div {{padding:0 1.4rem;border-left:1px solid #497066}}
          .ss-summary>div:first-child {{border:0}}
          .ss-summary span,.ss-summary small {{color:#D7E8E3;display:block; font-size:.84rem}}
          .ss-summary small {{font-size:.78rem}}
          .ss-summary strong {{display:block;font-size:clamp(1.26rem,1.8vw,1.68rem);letter-spacing:-.025em;margin:.15rem 0}}
          .ss-summary>div:last-child strong {{color:#C9F36B}}
          .ss-breakdown {{background:white;border:1px solid {BORDER_HAIRLINE};padding:1.1rem 1.3rem;border-radius:7px}}
          .ss-breakdown h3 {{font:600 1.05rem "Segoe UI",sans-serif;margin:0;padding:0}}
          .ss-bar-head,.ss-priority {{display:flex;align-items:center;justify-content:space-between;gap:.5rem;flex-wrap:wrap;
              font-variant-numeric:tabular-nums;font-size:.9rem;overflow-wrap:anywhere}}
          .ss-bar {{height:7px;background:#EDF1EF;display:flex;margin:.35rem 0 .8rem;border-radius:2px;overflow:hidden}}
          .ss-bar:last-child {{margin-bottom:.1rem}}
          .ss-key {{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:.35rem}}
          .ss-confirmed {{background:#176C55}} .ss-estimate {{background:#CF8F36}}
          .ss-legend {{font-size:.8rem;color:{MUTED_GRAPHITE};margin:.55rem 0 .9rem}}
          .ss-priority {{background:white;border:1px solid {BORDER_HAIRLINE};padding:.75rem 1rem;border-radius:5px}}
          .ss-priority small {{display:block;color:{MUTED_GRAPHITE};font-size:.82rem}}
          [data-testid="stTabs"] [role="tablist"] {{overflow-x:auto;gap:1rem}}
          @media(min-width:1050px) {{
            section[data-testid="stSidebar"][data-collapsed="false"] {{width:244px!important;min-width:244px!important;max-width:244px!important}}
          }}
          @media(max-width:1100px) {{
            .ss-summary {{grid-template-columns:repeat(2,1fr);row-gap:1rem}}
            .ss-summary>div:nth-child(3) {{border:0}}
            .ss-kpi-card {{padding:.75rem}}
          }}
          @media(max-width:760px) {{
            [data-testid="stMainBlockContainer"] {{padding:3.4rem 1rem 2rem!important}}
            .ss-summary>div {{padding:0 .8rem}}
            .ss-summary strong {{font-size:1.18rem}}
            .ss-summary span,.ss-summary small {{font-size:.78rem}}
            .ss-kpi-card {{min-height:auto}}
            .ss-hero {{padding:1rem}}
            .ss-hero-metric-val {{white-space:normal}}
            .ss-hero-split {{grid-template-columns:repeat(2,minmax(0,1fr))}}
            .ss-breakdown {{padding:1rem}}
            [data-testid="stMarkdownContainer"] h1.ss-page-title {{font-size:1.55rem}}
          }}
          [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{color:{MUTED_GRAPHITE};opacity:1}}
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
            [data-testid="stMarkdownContainer"] h1.ss-page-title {{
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
