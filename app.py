"""
Indian Monsoon 2026 Playbook
Week-by-week monitoring guide for EM portfolio managers.
Tracks El Niño / IOD forecasts, IMD data releases, farming calendar, and macro events.
"""

import streamlit as st
import requests
import pandas as pd
import io
import re
from datetime import date, datetime, timedelta


def trend_chip(df, value_col: str, unit: str = "") -> None:
    """Render a small inline trend chip showing latest vs previous reading.

    Shows arrow + delta + direction word (improving / worsening / stable).
    Direction colour: green if moving away from danger, red if toward,
    grey if change is within the indicator's noise floor.
    Pass the full historical DataFrame; the function picks the last two rows.
    """
    import fetchers as _f
    if df is None or len(df) < 2:
        return
    sorted_df = df.sort_values("date")
    latest_reading = {
        "value": float(sorted_df.iloc[-1][value_col]),
        "prev_value": float(sorted_df.iloc[-2][value_col]),
    }
    cfg = _f.INDICATOR_TRENDS.get(value_col)
    if cfg is None:
        return
    trend = _f.classify_trend(
        latest=latest_reading["value"],
        previous=latest_reading["prev_value"],
        danger_direction=cfg["danger_direction"],
        noise_floor=cfg["noise_floor"],
    )
    delta = trend["delta"]
    label_map = {
        "worsening": "WORSENING",
        "improving": "improving",
        "stable":    "stable",
        "unknown":   "no prior reading",
    }
    word = label_map.get(trend["direction"], "")
    fmt = f"{delta:+.2f}{unit}" if isinstance(delta, float) else ""
    weight = "700" if trend["direction"] == "worsening" else "600"
    st.markdown(
        f'<div style="display:inline-block; padding:6px 12px; margin:0 0 10px; '
        f'background:{trend["color"]}15; border:1px solid {trend["color"]}50; '
        f'border-radius:6px; font-size:13px; font-family:IBM Plex Mono, monospace;">'
        f'<span style="color:{trend["color"]}; font-weight:{weight}; font-size:15px;">{trend["arrow"]} {word}</span>'
        f'<span style="color:#94a3b8; margin-left:8px;">({fmt} vs previous reading)</span>'
        f'</div>',
        unsafe_allow_html=True,
    )


def threshold_chart(
    df: "pd.DataFrame",
    x_col: str,
    y_col: str,
    title: str,
    y_unit: str,
    thresholds: list[dict],
    line_color: str = "#60a5fa",
    height: int = 320,
):
    """Render a Plotly time-series with horizontal threshold lines drawn on.

    `thresholds` is a list of dicts: {label, value, color, dash?}.
    The latest reading is annotated with a marker + value label.
    """
    import plotly.graph_objects as go

    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=df[x_col],
        y=df[y_col],
        mode="lines",
        line=dict(color=line_color, width=2.5),
        name=y_col,
        hovertemplate=f"%{{x|%d %b %Y}}<br>%{{y:+.2f}}{y_unit}<extra></extra>",
    ))

    # Highlight latest point
    latest = df.iloc[-1]
    fig.add_trace(go.Scatter(
        x=[latest[x_col]], y=[latest[y_col]],
        mode="markers+text",
        marker=dict(color=line_color, size=10, line=dict(color="#0c0f14", width=2)),
        text=[f" {latest[y_col]:+.2f}{y_unit}"],
        textposition="middle right",
        textfont=dict(color=line_color, size=12, family="IBM Plex Mono"),
        showlegend=False,
        hoverinfo="skip",
    ))

    x_min, x_max = df[x_col].min(), df[x_col].max()
    for t in thresholds:
        fig.add_shape(
            type="line",
            x0=x_min, x1=x_max, y0=t["value"], y1=t["value"],
            line=dict(color=t["color"], width=1.2, dash=t.get("dash", "dot")),
            layer="below",
        )
        fig.add_annotation(
            x=x_max, y=t["value"],
            text=f' {t["label"]} ({t["value"]:+g}{y_unit})',
            showarrow=False,
            xanchor="left",
            yanchor="middle",
            font=dict(color=t["color"], size=10, family="IBM Plex Mono"),
        )

    fig.update_layout(
        height=height,
        margin=dict(l=10, r=120, t=30, b=20),
        title=dict(text=title, font=dict(size=13, color="#cbd5e1"), x=0, xanchor="left"),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(255,255,255,0.02)",
        xaxis=dict(color="#94a3b8", gridcolor="rgba(148,163,184,0.1)", showgrid=True),
        yaxis=dict(color="#94a3b8", gridcolor="rgba(148,163,184,0.1)", showgrid=True,
                   title=dict(text=y_unit, font=dict(size=10))),
        hovermode="x unified",
        showlegend=False,
    )
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})


def staleness_banner(latest_date, max_age_days: int, source: str) -> None:
    """Render a banner above a chart showing data freshness.

    Subtle caption when fresh; red warning when older than `max_age_days`.
    Pass a pandas Timestamp or datetime.
    """
    if latest_date is None:
        return
    if hasattr(latest_date, "to_pydatetime"):
        latest_date = latest_date.to_pydatetime()
    age = (datetime.now() - latest_date).days
    iso = latest_date.strftime("%Y-%m-%d")
    if age > max_age_days:
        st.markdown(
            f'<div style="background:rgba(239,68,68,0.10); border:1px solid rgba(239,68,68,0.35); '
            f'border-left:3px solid #ef4444; border-radius:6px; padding:8px 12px; margin:4px 0 10px; '
            f'font-size:12px; color:#fca5a5;">'
            f'⚠️ <b>Data is stale.</b> Last reading {iso} ({age} days old) — exceeds {max_age_days}-day '
            f'freshness window. {source} may be down or behind schedule.'
            f'</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f'<div style="font-size:11px; color:#64748b; margin:2px 0 8px;">'
            f'Last reading {iso} · {age} days ago · {source}'
            f'</div>',
            unsafe_allow_html=True,
        )

# ──────────────────────────────────────────────────────────────────────────────
# PAGE CONFIG
# ──────────────────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Monsoon 2026 Playbook",
    page_icon="🌧️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ──────────────────────────────────────────────────────────────────────────────
# CUSTOM CSS
# ──────────────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
    /* Global */
    .block-container { padding-top: 1rem; max-width: 1100px; }
    h1, h2, h3 { font-family: 'IBM Plex Sans', 'Helvetica Neue', sans-serif; }

    /* Status banner */
    .status-banner {
        background: linear-gradient(135deg, rgba(239,68,68,0.12), rgba(251,191,36,0.08));
        border: 1px solid rgba(239,68,68,0.3);
        border-radius: 8px;
        padding: 10px 16px;
        font-size: 13px;
        color: #f87171;
        font-weight: 600;
        margin-bottom: 16px;
        font-family: 'IBM Plex Mono', monospace;
    }

    /* Farming card */
    .farming-card {
        background: linear-gradient(135deg, #1a2e1a, #14201a);
        border: 1px solid #2d4a2d;
        border-radius: 8px;
        padding: 16px 18px;
        margin-bottom: 12px;
    }
    .farming-title { color: #86efac; font-weight: 700; font-size: 14px; margin-bottom: 6px; }
    .farming-body { color: #a7c4a0; font-size: 13px; line-height: 1.65; }

    /* Watch card */
    .watch-card {
        background: #12161c;
        border: 1px solid #1e293b;
        border-left: 3px solid #f59e0b;
        border-radius: 8px;
        padding: 14px 16px;
        margin-bottom: 12px;
    }
    .watch-title { color: #f59e0b; font-weight: 700; font-size: 12px; letter-spacing: 0.5px; margin-bottom: 6px; }
    .watch-body { color: #cbd5e1; font-size: 13px; line-height: 1.6; }

    /* Event rows */
    .event-critical {
        background: rgba(239,68,68,0.10);
        border: 1px solid rgba(239,68,68,0.25);
        border-left: 3px solid #ef4444;
        border-radius: 6px; padding: 10px 14px; margin-bottom: 6px;
    }
    .event-high {
        background: rgba(251,191,36,0.07);
        border: 1px solid rgba(251,191,36,0.20);
        border-left: 3px solid #fbbf24;
        border-radius: 6px; padding: 10px 14px; margin-bottom: 6px;
    }
    .event-medium {
        background: rgba(148,163,184,0.05);
        border: 1px solid rgba(100,116,139,0.20);
        border-left: 3px solid #64748b;
        border-radius: 6px; padding: 10px 14px; margin-bottom: 6px;
    }
    .event-date { color: #94a3b8; font-weight: 600; font-size: 12px; }
    .event-text { color: #e2e8f0; font-size: 13px; }
    .event-badge {
        display: inline-block; font-size: 10px; padding: 2px 7px;
        border-radius: 3px; font-weight: 600; margin-right: 6px;
    }

    /* Red flag card */
    .redflag-card {
        background: rgba(239,68,68,0.06);
        border: 1px solid rgba(239,68,68,0.2);
        border-radius: 8px;
        padding: 14px 16px;
    }
    .redflag-title { color: #f87171; font-weight: 700; font-size: 12px; letter-spacing: 0.5px; margin-bottom: 8px; }
    .redflag-item { color: #fca5a5; font-size: 13px; margin-bottom: 4px; }

    /* Scenario card */
    .scenario-card {
        background: #12161c;
        border-radius: 8px;
        padding: 16px 18px;
        margin-bottom: 10px;
    }

    /* Threshold card */
    .threshold-card {
        background: #12161c;
        border: 1px solid #1e293b;
        border-radius: 8px;
        padding: 14px 16px;
        margin-bottom: 8px;
    }
    .threshold-concern {
        display: inline-block; font-size: 12px; padding: 5px 10px;
        border-radius: 5px; margin-right: 8px; margin-top: 6px;
        background: rgba(251,191,36,0.1); border: 1px solid rgba(251,191,36,0.3); color: #fbbf24;
    }
    .threshold-alarm {
        display: inline-block; font-size: 12px; padding: 5px 10px;
        border-radius: 5px; margin-right: 8px; margin-top: 6px;
        background: rgba(239,68,68,0.1); border: 1px solid rgba(239,68,68,0.3); color: #f87171;
    }
    .threshold-bullish {
        display: inline-block; font-size: 12px; padding: 5px 10px;
        border-radius: 5px; margin-right: 8px; margin-top: 6px;
        background: rgba(34,197,94,0.1); border: 1px solid rgba(34,197,94,0.3); color: #4ade80;
    }

    /* IOD box */
    .iod-box {
        background: #12161c; border: 1px solid #1e293b;
        border-radius: 8px; padding: 16px 18px; margin-top: 16px;
    }

    /* Trigger boxes */
    .trigger-bull {
        font-size: 13px; padding: 10px 14px; border-radius: 6px; margin-bottom: 8px;
        background: rgba(34,197,94,0.06); border: 1px solid rgba(34,197,94,0.15); color: #4ade80;
    }
    .trigger-bear {
        font-size: 13px; padding: 10px 14px; border-radius: 6px; margin-bottom: 8px;
        background: rgba(239,68,68,0.06); border: 1px solid rgba(239,68,68,0.15); color: #f87171;
    }

    /* Phase badges */
    .phase-onset { background: rgba(45,212,191,0.15); color: #2dd4bf; }
    .phase-advance { background: rgba(56,189,248,0.15); color: #38bdf8; }
    .phase-peak { background: rgba(245,158,11,0.15); color: #f59e0b; }
    .phase-stress { background: rgba(239,68,68,0.15); color: #ef4444; }
    .phase-withdrawal { background: rgba(167,139,250,0.15); color: #a78bfa; }
    .phase-endgame { background: rgba(236,72,153,0.15); color: #ec4899; }

    /* Sidebar styling */
    [data-testid="stSidebar"] { background: #0f1318; }
    .sidebar-week {
        padding: 6px 10px; border-radius: 6px; cursor: pointer;
        margin-bottom: 3px; font-size: 12px; border: 1px solid transparent;
    }
    .sidebar-week:hover { background: rgba(255,255,255,0.04); }
    .sidebar-week-active { background: rgba(245,158,11,0.12); border: 1px solid rgba(245,158,11,0.3); }

    /* Hide default streamlit elements */
    #MainMenu { visibility: hidden; }
    footer { visibility: hidden; }
    .stDeployButton { display: none; }
</style>
""", unsafe_allow_html=True)


# ──────────────────────────────────────────────────────────────────────────────
# DATA
# ──────────────────────────────────────────────────────────────────────────────

TYPE_BADGES = {
    "noaa": ("NOAA/IRI", "#60a5fa"),
    "bom": ("BOM", "#f472b6"),
    "imd": ("IMD", "#fbbf24"),
    "india": ("India Macro", "#a78bfa"),
    "rbi": ("RBI", "#f87171"),
    "jma": ("JMA", "#34d399"),
    "wmo": ("WMO", "#c084fc"),
}

IMPORTANCE_DOTS = {"critical": "🔴", "high": "🟡", "medium": "⚪"}

WEEKS = [
    {
        "label": "May 25–31", "phase": "Onset", "phase_css": "onset",
        "farming_icon": "🚜", "farming_title": "Pre-Kharif Preparation",
        "farming": "Land preparation (ploughing, levelling) underway across central/north India. Farmers purchasing seeds (paddy, soybean, cotton, pulses), fertiliser (DAP, urea), and pesticides. Tractor and implement rentals peak. Nursery beds for paddy being prepared in eastern India.",
        "climate": [
            ("~May 26", "IMD declares Kerala monsoon onset", "critical", "imd"),
            ("May 26", "BOM weekly Climate Driver Update (Niño 3.4 + DMI)", "medium", "bom"),
            ("May 27–31", "IMD Second-Stage LRF — regional + June forecast update", "critical", "imd"),
            ("May 28", "CWC weekly reservoir bulletin", "medium", "india"),
        ],
        "macro": [
            ("May 29", "MOSPI Q4 FY26 GDP + FY26 provisional annual estimates", "high", "india"),
        ],
        "watch": "IMD second-stage LRF: any revision below 92% LPA, especially central India flagged below normal. Reservoir levels (currently 38.7% capacity — well below 10-year normal).",
        "redflags": [
            "Seasonal LRF revised below 90% LPA",
            "Central India regional forecast flagged deficient",
            "Kerala onset delayed past June 3",
        ],
    },
    {
        "label": "Jun 1–7", "phase": "Onset", "phase_css": "onset",
        "farming_icon": "🌱", "farming_title": "Early Sowing Begins (South & West)",
        "farming": "Direct-seeded rice (DSR) sowing starts in Punjab/Haryana. Cotton sowing underway in Gujarat and Maharashtra. Groundnut sowing in Saurashtra. Farmers in Kerala/Karnataka begin paddy transplanting. Equipment: seed drills, rotavators in high demand.",
        "climate": [
            ("Jun 2", "BOM weekly Climate Driver Update", "medium", "bom"),
            ("Jun 4", "CWC reservoir bulletin", "medium", "india"),
        ],
        "macro": [
            ("Jun 3–5", "RBI MPC meeting (repo 5.25%, neutral stance)", "critical", "rbi"),
        ],
        "watch": "RBI commentary on El Niño risk, food inflation outlook, and rural demand. Watch for revised inflation forecasts incorporating 92% LPA call.",
        "redflags": [
            "RBI shifts stance to 'withdrawal of accommodation'",
            "Monsoon stalls after Kerala onset",
        ],
    },
    {
        "label": "Jun 8–14", "phase": "Advance", "phase_css": "advance",
        "farming_icon": "🌾", "farming_title": "Sowing Intensifies (Central India)",
        "farming": "Soybean sowing begins in Madhya Pradesh (India's largest soy state). Paddy nurseries being transplanted in UP, Bihar. Cotton area expanding in Maharashtra/Telangana. First weekly kharif sowing report from Agriculture Ministry expected ~Jun 13.",
        "climate": [
            ("Jun 9", "BOM weekly Climate Driver Update", "medium", "bom"),
            ("Jun 11", "NOAA CPC ENSO Diagnostic Discussion (2nd Thu)", "critical", "noaa"),
            ("~Jun 11", "Mumbai/Maharashtra coast monsoon onset (normal)", "high", "imd"),
            ("~Jun 10", "JMA monthly El Niño Monitoring & Outlook", "medium", "jma"),
        ],
        "macro": [
            ("Jun 12", "India May CPI release", "high", "india"),
            ("~Jun 13", "First weekly kharif sowing report", "high", "india"),
        ],
        "watch": "NOAA CPC: will they upgrade from 'El Niño Watch' to 'El Niño Advisory'? Will any strength category cross 50%? Check if monsoon has reached Mumbai on time.",
        "redflags": [
            "CPC upgrades to El Niño Advisory with >50% 'strong' probability",
            "Monsoon advance stalled south of Maharashtra by Jun 14",
            "CFPI already showing vegetable/pulse pressure",
        ],
    },
    {
        "label": "Jun 15–21", "phase": "Advance", "phase_css": "advance",
        "farming_icon": "👨‍🌾", "farming_title": "Peak Sowing Window Opens",
        "farming": "Paddy transplanting peaks in eastern India (WB, Odisha, Jharkhand). Pulses sowing (tur/arhar, moong) begins across Maharashtra and Karnataka. Maize sowing in Bihar and Rajasthan. Farmers hiring labour for transplanting — rural wage data important.",
        "climate": [
            ("Jun 16", "BOM weekly + monthly Climate Outlook (Jul–Sep)", "high", "bom"),
            ("~Jun 18", "IRI ENSO Forecast plume update (3rd Thu)", "medium", "noaa"),
            ("Jun 18", "CWC reservoir bulletin", "medium", "india"),
        ],
        "macro": [
            ("Weekly", "Kharif sowing progress report", "medium", "india"),
        ],
        "watch": "Pace of monsoon advance through central India. A stalled front north of Maharashtra by Jun 20 is a red flag. BOM monthly outlook for Jul–Sep covers peak monsoon.",
        "redflags": [
            "Monsoon advance stalls for >5 days",
            "Kharif paddy sowing <70% of normal pace",
            "BOM monthly outlook shows >60% chance of drier-than-normal Jul–Sep",
        ],
    },
    {
        "label": "Jun 22–28", "phase": "Advance", "phase_css": "advance",
        "farming_icon": "🌿", "farming_title": "North India Sowing Surge",
        "farming": "Paddy transplanting in full swing across Punjab, Haryana, UP. Sugarcane ratoon management. Cotton sowing nearing completion in Gujarat. Kharif pulses (urad, moong) sowing peaks. By month-end, total kharif acreage should be ≥80% of normal pace.",
        "climate": [
            ("Jun 23", "BOM weekly Climate Driver Update", "medium", "bom"),
            ("~Jun 26–28", "Delhi monsoon onset (normal date)", "high", "imd"),
            ("Late Jun", "IMD July Monthly Forecast issued", "critical", "imd"),
        ],
        "macro": [
            ("Weekly", "Kharif sowing progress report", "medium", "india"),
        ],
        "watch": "Cumulative June rainfall vs LPA — first monthly aggregate. IMD July forecast is critical (July = ~30% of season total). Delhi onset timing.",
        "redflags": [
            "June cumulative rainfall <85% LPA",
            "Delhi onset delayed past Jul 3",
            "IMD July forecast below normal",
            "Kharif acreage <75% of normal by Jun 28",
        ],
    },
    {
        "label": "Jun 29 – Jul 5", "phase": "Peak", "phase_css": "peak",
        "farming_icon": "💧", "farming_title": "Transplanting Completion Push",
        "farming": "Race to complete paddy transplanting before optimal window closes (Jul 15 in most of north India). Late sowing of soybean in MP if rains delayed. Weeding and first fertiliser application in early-sown fields. Pest surveillance begins (brown planthopper in rice, bollworm in cotton).",
        "climate": [
            ("Jun 30", "BOM weekly — KEY: Is DMI moving toward +0.4°C?", "critical", "bom"),
            ("Jul 2", "CWC reservoir bulletin", "high", "india"),
            ("~Jul 8", "Full country monsoon coverage expected (normal: Jul 15)", "high", "imd"),
        ],
        "macro": [
            ("Weekly", "Kharif sowing progress report", "high", "india"),
        ],
        "watch": "IOD is the KEY variable now. DMI must be trending toward +0.4°C for the 1997-style offset. Reservoir filling pace across north-central India.",
        "redflags": [
            "DMI still near zero or negative",
            "Reservoirs not filling — storage <45% by Jul 5",
            "MJO in phases 7-8 (suppresses Indian rainfall)",
        ],
    },
    {
        "label": "Jul 6–12", "phase": "Peak", "phase_css": "peak",
        "farming_icon": "🌦️", "farming_title": "Critical Growth Phase Begins",
        "farming": "Early-sown crops entering vegetative growth stage — water-critical. Rice at tillering stage needs standing water. Cotton at square formation. Soybean at V3–V5 stage. A dry spell now directly reduces yield potential. Farmers apply top-dressing (urea) to rice.",
        "climate": [
            ("Jul 9", "NOAA CPC ENSO Diagnostic Discussion — post-SPB, much more reliable", "critical", "noaa"),
            ("Jul 7", "BOM weekly Climate Driver Update", "high", "bom"),
            ("~Mid-Jul", "IRI plume mid-month update; JMA monthly outlook", "medium", "noaa"),
        ],
        "macro": [
            ("Jul 12", "India June CPI — first full monsoon-month food print", "critical", "india"),
        ],
        "watch": "NOAA CPC is now past the Spring Predictability Barrier — forecasts much more reliable. Will they declare explicit El Niño Advisory? Peak strength probabilities? Compare trajectory to 1997 vs 2015.",
        "redflags": [
            "Niño 3.4 weekly >+1.5°C",
            "CPC declares strong El Niño most likely outcome",
            "June CPI food component >6%",
            "DMI still <+0.2°C",
        ],
    },
    {
        "label": "Jul 13–19", "phase": "Peak", "phase_css": "peak",
        "farming_icon": "📊", "farming_title": "Mid-Season Assessment",
        "farming": "Paddy transplanting window closing in north India. Late-sown fields face yield penalty. Second weeding in progress. Cotton and soybean enter reproductive initiation. Farmers in rainfed areas most vulnerable — any 'break' in monsoon (dry spell >7 days) causes stress.",
        "climate": [
            ("Jul 14", "BOM weekly + monthly Climate Outlook (Aug–Oct)", "high", "bom"),
            ("Jul 16", "CWC reservoir bulletin — south India focus (Cauvery)", "high", "india"),
            ("Mid-Jul", "WMO Global Seasonal Climate Update", "medium", "wmo"),
        ],
        "macro": [
            ("Weekly", "Kharif sowing — paddy should be 80%+ complete", "high", "india"),
        ],
        "watch": "BOM monthly outlook for Aug–Oct critical. WMO update gives consolidated multi-model view. South India reservoir status (Tamil Nadu/Karnataka).",
        "redflags": [
            "BOM Aug–Oct outlook shows strong El Niño persistence through Q4",
            "Paddy area still <80% of normal",
            "South India reservoirs critically low",
        ],
    },
    {
        "label": "Jul 20–26", "phase": "Peak", "phase_css": "peak",
        "farming_icon": "🌳", "farming_title": "Crop Canopy Closes",
        "farming": "Rice fields fully flooded; canopy closure. Cotton at peak vegetative growth. Soybean flowering begins (R1 stage — most water-sensitive). Maize at knee-height. Pest pressure building: army worm in maize, pink bollworm in Bt cotton. Fungicide spraying in rice.",
        "climate": [
            ("Late Jul", "IMD August forecast + updated Aug–Sep aggregate — HIGHEST-VALUE RELEASE", "critical", "imd"),
            ("Jul 21", "BOM weekly — DMI trajectory check", "high", "bom"),
        ],
        "macro": [],
        "watch": "IMD's late-July update is the single highest-information meteorological release. A forecast of <90% LPA for August would directly echo 2023's catastrophic month. Check cumulative Jun–Jul rainfall: ≥95% LPA keeps markets calm; <90% triggers concern.",
        "redflags": [
            "IMD August forecast <90% LPA",
            "Cumulative Jun–Jul rainfall <90% LPA",
            "DMI still not sustaining >+0.4°C",
        ],
    },
    {
        "label": "Jul 27 – Aug 2", "phase": "Stress Test", "phase_css": "stress",
        "farming_icon": "⏰", "farming_title": "Kharif Sowing Finalisation",
        "farming": "Final sowing window for most kharif crops closes. Paddy area target ~410 lakh ha — should be 85–90% complete. Soybean in full bloom (R2). Cotton boll formation begins. Farmers shift from sowing to crop management: irrigation (where available), drainage, pest control.",
        "climate": [
            ("Jul 28", "BOM weekly — IOD status critical", "critical", "bom"),
            ("Jul 30", "CWC reservoir bulletin — all-India should be >60% capacity", "high", "india"),
        ],
        "macro": [
            ("End-Jul", "Cumulative Jun–Jul rainfall aggregate published", "critical", "india"),
        ],
        "watch": "Pre-RBI positioning week. All signals converge: El Niño strength confirmed, IOD trajectory clear, cumulative rainfall in hand, sowing data complete. Portfolio adjustments should be made NOW ahead of Aug 3–5 MPC.",
        "redflags": [
            "Cumulative season rainfall <90% LPA",
            "Kharif paddy area <385 lakh ha (<94% normal)",
            "Reservoirs <55% capacity",
        ],
    },
    {
        "label": "Aug 3–9", "phase": "Stress Test", "phase_css": "stress",
        "farming_icon": "🔥", "farming_title": "Crop Stress Window Opens",
        "farming": "Rice at panicle initiation (PI) — most water-sensitive stage. Even 5–7 day dry spell can cause 15–20% yield loss. Cotton bolls filling. Soybean pod-set (R3–R4). This is THE make-or-break fortnight for kharif yields. Farmers with borewell access pumping supplementary irrigation.",
        "climate": [
            ("Aug 4", "BOM weekly Climate Driver Update", "high", "bom"),
            ("Aug 6", "CWC reservoir bulletin", "high", "india"),
        ],
        "macro": [
            ("Aug 3–5", "RBI MPC — THE key macro event of monsoon season", "critical", "rbi"),
            ("Aug 12", "India July CPI — watch CFPI closely", "critical", "india"),
        ],
        "watch": "RBI decision tree: rainfall >95% + CFPI <5% → dovish hold. Rainfall 90–95% + CFPI 5–6% → hawkish hold. Rainfall <90% OR CFPI >6% → hawkish tilt, possible 25 bps hike signal.",
        "redflags": [
            "RBI shifts stance language",
            "CFPI >7% YoY",
            "August rainfall tracking 2023's –36% deficit",
        ],
    },
    {
        "label": "Aug 10–16", "phase": "Stress Test", "phase_css": "stress",
        "farming_icon": "🌡️", "farming_title": "Yield Determination Period",
        "farming": "Rice flowering/grain filling — needs consistent moisture. Cotton at peak boll load. Soybean seed fill (R5–R6). Any prolonged dry spell now is irreversible yield damage. Government may announce additional MSP purchases, fertiliser subsidies, or crop insurance payouts if distress evident.",
        "climate": [
            ("Aug 13", "NOAA CPC ENSO Diagnostic Discussion — peak strength focus", "critical", "noaa"),
            ("Aug 11", "BOM weekly", "high", "bom"),
        ],
        "macro": [
            ("Aug 15", "Independence Day — PM's speech often signals agri-policy response", "medium", "india"),
        ],
        "watch": "NOAA CPC now focused on peak El Niño strength — is this going super (>+2.0°C)? Watch for India export-ban announcements (rice, onion, wheat — 2023 precedent). PM Modi's Aug 15 address for rural relief signals.",
        "redflags": [
            "Niño 3.4 >+2.0°C (super territory)",
            "August cumulative deficit >25%",
            "Government announces emergency rice/onion export bans",
        ],
    },
    {
        "label": "Aug 17–23", "phase": "Stress Test", "phase_css": "stress",
        "farming_icon": "🌻", "farming_title": "Early Harvest Preparations (South)",
        "farming": "Early-sown rice in Kerala/Karnataka approaching maturity. Cotton picking begins in early varieties. Soybean leaf yellowing in early fields. Rabi planning begins — farmers assessing soil moisture, reservoir status for wheat/mustard/chana sowing (Oct–Nov).",
        "climate": [
            ("Mid-Aug", "IMD September monthly forecast", "high", "imd"),
            ("Late Aug", "IMD updated Aug–Sep seasonal aggregate", "high", "imd"),
            ("Aug 18", "BOM weekly", "medium", "bom"),
        ],
        "macro": [],
        "watch": "IMD September forecast — a strong Sep can rescue a bad season (2023 pattern: August –36%, September +13%). Is the season heading for a 2023-style rescue or 2015-style persistent deficit?",
        "redflags": [
            "IMD September forecast also below normal",
            "Cumulative Jun–Aug <88% LPA",
        ],
    },
    {
        "label": "Aug 24–30", "phase": "Stress Test", "phase_css": "stress",
        "farming_icon": "🌾", "farming_title": "Kharif Maturation",
        "farming": "Rice at grain maturity in early-sown areas. Cotton bolls opening — first pickings. Soybean approaching harvest maturity in MP (R7–R8). Pest control final round. Farmers begin draining rice paddies ahead of harvest. Combine harvester bookings for October.",
        "climate": [
            ("Aug 25", "BOM weekly", "medium", "bom"),
        ],
        "macro": [
            ("~Aug 29", "MOSPI Q1 FY27 (Apr–Jun) GDP release", "high", "india"),
        ],
        "watch": "Q1 GDP won't capture monsoon (that's Q2), but sets growth baseline. August cumulative rainfall — the 2023 parallel. If >25% deficit: rural stocks correct 8–15%, G-Sec yields +15–25 bps, INR weakens 2–3%.",
        "redflags": [
            "August deficit >25% (2023 was –36%)",
            "Q1 GDP disappoints on consumption",
        ],
    },
    {
        "label": "Sep 1–6", "phase": "Withdrawal", "phase_css": "withdrawal",
        "farming_icon": "🛒", "farming_title": "Early Kharif Harvest Begins",
        "farming": "Rice harvesting starts in Punjab, Haryana (early varieties). Cotton picking in full swing in Gujarat. Soybean harvest begins in MP. Procurement centres (FCI for rice, NAFED for pulses/oilseeds) begin operations. MSP procurement is political signal — watch state-level activity.",
        "climate": [
            ("Sep 1", "BOM weekly — IOD should clearly be >+0.4°C by now if positive", "critical", "bom"),
        ],
        "macro": [
            ("Early Sep", "First Advance Estimates of Kharif production (Ag Ministry)", "critical", "india"),
        ],
        "watch": "IOD should now clearly exceed +0.4°C if forecasts verify. First Advance Estimates of Kharif production — this is what the market will trade on for Q2–Q3 FY27 agricultural GDP. September rainfall (18% of season total) — a strong Sep rescues the season.",
        "redflags": [
            "IOD failed to materialise (DMI <+0.3°C)",
            "Kharif production estimates down >5% YoY",
            "September monsoon already withdrawing from NW India",
        ],
    },
    {
        "label": "Sep 7–13", "phase": "Withdrawal", "phase_css": "withdrawal",
        "farming_icon": "📦", "farming_title": "Main Harvest & Rabi Prep",
        "farming": "Peak kharif harvesting across north India. Rice procurement season (Oct–Jan). Cotton arrivals at mandis — NCDEX/MCX cotton prices react. Soybean crushed for oil — soyoil supplies entering market. Farmers preparing fields for rabi (wheat, mustard, chana) — need adequate soil moisture and reservoir levels.",
        "climate": [
            ("Sep 10", "NOAA CPC ENSO Diagnostic Discussion — super El Niño confirmation?", "critical", "noaa"),
            ("Sep 8", "BOM weekly", "high", "bom"),
        ],
        "macro": [
            ("Sep 12", "India August CPI — peak summer veg/pulse print", "critical", "india"),
        ],
        "watch": "NOAA CPC: is Niño 3.4 ONI >+2.0°C for SON? August CPI is the peak food-inflation print — above 6% headline (RBI upper band) = strong hawkish trigger for October MPC.",
        "redflags": [
            "August CPI headline >6%",
            "CFPI >8%",
            "Niño 3.4 confirmed super (>+2.0°C)",
        ],
    },
    {
        "label": "Sep 14–27", "phase": "Withdrawal", "phase_css": "withdrawal",
        "farming_icon": "🌰", "farming_title": "Harvest Completion & Rabi Sowing Begins",
        "farming": "Kharif harvest largely complete. Rice procurement intensifies (govt target critical for buffer stocks). Early rabi sowing of mustard and chana in Rajasthan/MP if soil moisture adequate. Reservoir levels determine rabi irrigation availability. Potato planting begins in UP/West Bengal.",
        "climate": [
            ("Mid-Sep", "IRI plume update; JMA monthly outlook", "medium", "noaa"),
            ("~Sep 17–20", "Monsoon withdrawal begins from NW India (normal date)", "high", "imd"),
        ],
        "macro": [
            ("Weekly", "Mandi arrival data; commodity prices", "high", "india"),
        ],
        "watch": "Monsoon withdrawal pattern — El Niño years often see erratic withdrawal. Post-monsoon reservoir levels set up rabi season. NW India reservoirs (Bhakra, Pong) should be >80% for healthy wheat sowing.",
        "redflags": [
            "Erratic withdrawal — excess late-season rainfall damaging standing crops",
            "Reservoirs <70% post-monsoon",
            "NW India withdrawal delayed — rabi sowing window shrinks",
        ],
    },
    {
        "label": "Sep 28 – Oct 4", "phase": "Endgame", "phase_css": "endgame",
        "farming_icon": "🌾", "farming_title": "Rabi Sowing Accelerates",
        "farming": "Wheat sowing begins in Punjab/Haryana/UP (optimal: Oct 15 – Nov 15). Mustard sowing in Rajasthan. Chana (chickpea) sowing across MP, Maharashtra, Rajasthan. Onion rabi planting in Maharashtra — sets up Jan–Mar onion supply. Tractor sales data for Sep released.",
        "climate": [
            ("End-Sep", "IMD End-of-Season Monsoon Report — final Jun–Sep rainfall % LPA", "critical", "imd"),
            ("~Oct 1", "IMD NE Monsoon (Oct–Dec) outlook for Tamil Nadu/Kerala", "high", "imd"),
        ],
        "macro": [
            ("Late Sep", "Final kharif production estimates refined", "high", "india"),
        ],
        "watch": "The definitive season number. Final cumulative Jun–Sep % of LPA confirmed. Sets the narrative for Q2–Q4 FY27 macro outlook. Initial kharif harvest arrivals at mandis — test market pricing power.",
        "redflags": [
            "Final season <90% LPA (deficient)",
            "Kharif production down >5%",
        ],
    },
    {
        "label": "Oct 5–11", "phase": "Endgame", "phase_css": "endgame",
        "farming_icon": "🏦", "farming_title": "Rabi Season Established",
        "farming": "Wheat sowing in full swing across the Indo-Gangetic plain. Fertiliser demand for rabi peaks (DAP, MOP). Kharif procurement season (rice, cotton, soybean) in full flow — government MSP purchases tracked weekly. Oilseed crushing season sets edible oil supply for H2.",
        "climate": [
            ("Oct 8", "NOAA CPC ENSO Diagnostic Discussion", "high", "noaa"),
        ],
        "macro": [
            ("Oct 5–7", "RBI MPC — THE macro decision point for FY27 rate path", "critical", "rbi"),
            ("~Oct 12", "India September CPI — decisive for rate path", "critical", "india"),
            ("Mid-Oct", "First Advance Estimates of full Kharif production (official)", "critical", "india"),
        ],
        "watch": "RBI MPC with full monsoon picture. Final season number confirmed, Aug CPI in hand, Sep CPI imminent. If monsoon <90% + CPI >5.5%: hold/hike. If >95% + CPI <4.5%: possible 25 bps cut.",
        "redflags": [
            "RBI hikes repo rate",
            "September CPI >5.5%",
            "Kharif production estimates >5% below normal",
        ],
    },
]

SCENARIOS = [
    {
        "id": "a", "label": "Scenario A: 2015 Replay", "prob": "35%",
        "subtitle": "Strong El Niño + Weak IOD", "color": "#ef4444",
        "desc": "Monsoon 85–90% LPA. Food CPI 8–10%. GDP shaved 20–65 bps. Underweight rural consumption, two-wheelers, tractors, rural NBFCs. Overweight IT, private banks, pharma.",
    },
    {
        "id": "b", "label": "Scenario B: 1997 Replay", "prob": "25%",
        "subtitle": "Super El Niño + Strong Positive IOD", "color": "#22c55e",
        "desc": "IOD offsets El Niño. Monsoon 95–100% LPA. Limited food inflation. Stay constructive on rural plays. Monsoon-themed rally in Q4 likely.",
    },
    {
        "id": "c", "label": "Scenario C: 2023 Replay", "prob": "30%",
        "subtitle": "Moderate El Niño + Mixed IOD", "color": "#f59e0b",
        "desc": "Normal headline but catastrophic single-month deficit (Aug or Sep). CFPI spikes to 9–11% briefly. Stock-picker's market — avoid uneven rainfall regions.",
    },
    {
        "id": "d", "label": "Scenario D: Benign", "prob": "10%",
        "subtitle": "El Niño fizzles / trade winds reassert", "color": "#38bdf8",
        "desc": "Monsoon >100% LPA. Bullish rural demand, food disinflation, RBI dovish. Reverse scenario A positioning entirely.",
    },
]

THRESHOLDS = [
    {"label": "Niño 3.4 Weekly SST", "source": "NOAA / BOM (Tue)", "concern": ">+1.2°C by Jul", "alarm": ">+1.5°C", "bullish": None},
    {"label": "IOD (DMI)", "source": "BOM (Tue) / JAMSTEC", "concern": "<+0.2°C thru Jul", "alarm": None, "bullish": ">+0.6°C by Aug"},
    {"label": "MJO Phase", "source": "BOM weekly RMM", "concern": "Phases 7,8,1 high-amp Jul–Aug", "alarm": None, "bullish": "Phases 2–5 over Indian Ocean"},
    {"label": "Cumulative Rainfall", "source": "IMD daily", "concern": ">–10% by end-Jul", "alarm": ">–15% by end-Aug", "bullish": None},
    {"label": "CPI Food (CFPI)", "source": "MOSPI (12th of month)", "concern": ">6% YoY", "alarm": ">8%", "bullish": None},
    {"label": "Reservoir Storage", "source": "CWC (Thu bulletin)", "concern": "<40% capacity end-Jul", "alarm": "<55% end-Aug", "bullish": None},
    {"label": "Kharif Paddy Area", "source": "Ag Ministry (weekly)", "concern": "<95% normal by Jul-end", "alarm": "<90%", "bullish": None},
]


# ──────────────────────────────────────────────────────────────────────────────
# LIVE DATA FETCHERS
# ──────────────────────────────────────────────────────────────────────────────

import fetchers as _fetchers

# Streamlit-cached wrappers around pure fetcher functions (in fetchers.py).
# Same parsing logic is reused by monitor.py without a Streamlit dependency.

@st.cache_data(ttl=3600)
def fetch_nino34_weekly():
    return _fetchers.fetch_nino34_weekly()

@st.cache_data(ttl=3600)
def fetch_oni_monthly():
    return _fetchers.fetch_oni_monthly()

@st.cache_data(ttl=3600)
def fetch_iod_monthly():
    return _fetchers.fetch_iod_monthly()

@st.cache_data(ttl=3600)
def fetch_iod_weekly_bom():
    return _fetchers.fetch_iod_weekly_bom()

@st.cache_data(ttl=21600)  # IMD PDF refreshed weekly; cache 6 hours
def fetch_imd_subdiv_cumulative():
    return _fetchers.fetch_imd_subdiv_cumulative()

@st.cache_data(ttl=7200)
def fetch_imd_rainfall():
    """Fetch IMD cumulative monsoon rainfall data.
    IMD publishes daily rainfall data at their monitoring page."""
    try:
        # IMD's real-time monitoring page - try the JSON endpoint
        url = "https://mausam.imd.gov.in/backend/sw_powerful_powerful_powerful_rainfall.php"
        r = requests.get(url, timeout=15)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    # Fallback: return None, show manual entry
    return None


LIVE_SOURCES = [
    {
        "name": "NOAA CPC ENSO Dashboard",
        "url": "https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso_advisory/ensodisc.shtml",
        "freq": "2nd Thursday monthly",
        "what": "ENSO Diagnostic Discussion, Niño 3.4 plume, probabilities",
    },
    {
        "name": "NOAA Weekly SST (Niño 3.4)",
        "url": "https://www.cpc.ncep.noaa.gov/data/indices/wksst9120.for",
        "freq": "Weekly (Wednesday)",
        "what": "Raw weekly Niño region SST anomalies",
    },
    {
        "name": "BOM ENSO Outlook",
        "url": "https://www.bom.gov.au/climate/enso/",
        "freq": "Tuesdays",
        "what": "ENSO status, IOD/DMI, climate drivers, model outlooks",
    },
    {
        "name": "IRI ENSO Forecast Plume",
        "url": "https://iri.columbia.edu/our-expertise/climate/forecasts/enso/current/",
        "freq": "~3rd Thursday monthly",
        "what": "Multi-model Niño 3.4 forecast plume (key visual)",
    },
    {
        "name": "JAMSTEC SINTEX-F (IOD Forecast)",
        "url": "https://www.jamstec.go.jp/aplinfo/sintexf/e/seasonal/outlook.html",
        "freq": "Monthly",
        "what": "IOD forecast — most reliable IOD-specific model",
    },
    {
        "name": "IMD Monsoon Monitoring",
        "url": "https://mausam.imd.gov.in/responsive/rainfallinformation_mf.php",
        "freq": "Daily",
        "what": "Cumulative rainfall, regional breakdowns, departure from normal",
    },
    {
        "name": "CWC Reservoir Bulletin",
        "url": "https://cwc.gov.in/dashboard",
        "freq": "Thursdays",
        "what": "All-India reservoir storage % capacity",
    },
    {
        "name": "IMD Long Range Forecast",
        "url": "https://mausam.imd.gov.in/responsive/seasonal_forecast.php",
        "freq": "April (1st stage), Late May (2nd stage), Monthly",
        "what": "Seasonal and monthly rainfall forecasts",
    },
    {
        "name": "Agriculture Ministry Kharif Sowing",
        "url": "https://agriwelfare.gov.in",
        "freq": "Weekly (from mid-June)",
        "what": "Crop-wise sowing area vs normal, state-level breakdowns",
    },
    {
        "name": "BOM MJO Monitoring (Wheeler-Hendon)",
        "url": "http://www.bom.gov.au/climate/mjo/",
        "freq": "Daily",
        "what": "MJO phase and amplitude — phases 2-5 favour Indian rainfall",
    },
]


# ──────────────────────────────────────────────────────────────────────────────
# SIDEBAR
# ──────────────────────────────────────────────────────────────────────────────

with st.sidebar:
    st.markdown("### 🌧️ Monsoon 2026")
    st.markdown(
        '<div class="status-banner">IMD: 92% LPA · El Niño Watch · NOAA 82% May–Jul</div>',
        unsafe_allow_html=True,
    )

    tab = st.radio(
        "View",
        ["📅 Week-by-Week", "📡 Live Tracker", "🚨 Red Flag Thresholds", "🎯 Scenarios"],
        label_visibility="collapsed",
    )

    if tab == "📅 Week-by-Week":
        st.markdown("---")
        st.markdown("##### Navigate Weeks")
        week_labels = [f"{'▶ ' if i == 0 else ''}{w['label']}  [{w['phase']}]" for i, w in enumerate(WEEKS)]
        selected_idx = st.radio(
            "Select week",
            range(len(WEEKS)),
            format_func=lambda i: week_labels[i],
            label_visibility="collapsed",
        )
    else:
        selected_idx = 0

    st.markdown("---")
    st.markdown(
        "<div style='font-size:11px; color:#64748b;'>"
        "Sources: NOAA CPC, BOM, IMD, IRI/Columbia, JMA, WMO, JAMSTEC, CWC, MOSPI, RBI, Ag Ministry. "
        "Last updated: May 26, 2026."
        "</div>",
        unsafe_allow_html=True,
    )


# ──────────────────────────────────────────────────────────────────────────────
# HELPERS
# ──────────────────────────────────────────────────────────────────────────────

def render_event(date_str: str, text: str, importance: str, source_type: str):
    badge_label, badge_color = TYPE_BADGES.get(source_type, ("Other", "#94a3b8"))
    dot = IMPORTANCE_DOTS.get(importance, "⚪")
    imp_label = importance.upper()
    css_class = f"event-{importance}"
    st.markdown(
        f"""<div class="{css_class}">
            <span>{dot}</span>
            <span class="event-badge" style="background:{badge_color}22; color:{badge_color};">{badge_label}</span>
            <span class="event-date">{date_str}</span> &nbsp;
            <span class="event-text">{text}</span>
            <span class="event-badge" style="background:rgba(100,116,139,0.15); color:#94a3b8; float:right;">{imp_label}</span>
        </div>""",
        unsafe_allow_html=True,
    )


# ──────────────────────────────────────────────────────────────────────────────
# MAIN CONTENT
# ──────────────────────────────────────────────────────────────────────────────

if tab == "📅 Week-by-Week":
    w = WEEKS[selected_idx]

    # Header
    phase_css = w["phase_css"]
    col1, col2 = st.columns([3, 1])
    with col1:
        st.markdown(
            f"# {w['label']} &nbsp; "
            f"<span class='event-badge phase-{phase_css}' style='font-size:13px; padding:4px 12px;'>"
            f"{w['phase']}</span>",
            unsafe_allow_html=True,
        )
    with col2:
        prev_col, next_col = st.columns(2)
        with prev_col:
            if selected_idx > 0:
                st.button("← Prev", key="prev", on_click=lambda: None)
        with next_col:
            if selected_idx < len(WEEKS) - 1:
                st.button("Next →", key="next", on_click=lambda: None)

    # Farming card
    st.markdown(
        f"""<div class="farming-card">
            <div class="farming-title">{w['farming_icon']} FARMING: {w['farming_title']}</div>
            <div class="farming-body">{w['farming']}</div>
        </div>""",
        unsafe_allow_html=True,
    )

    # What to Watch
    st.markdown(
        f"""<div class="watch-card">
            <div class="watch-title">👁️ WHAT TO WATCH</div>
            <div class="watch-body">{w['watch']}</div>
        </div>""",
        unsafe_allow_html=True,
    )

    # Events
    st.markdown("#### 📅 Data Releases & Events")
    all_events = sorted(
        w["climate"] + w["macro"],
        key=lambda e: {"critical": 0, "high": 1, "medium": 2}.get(e[2], 2),
    )
    for ev in all_events:
        render_event(*ev)

    # Red flags
    if w.get("redflags"):
        flags_html = "".join(f'<div class="redflag-item">▸ {rf}</div>' for rf in w["redflags"])
        st.markdown(
            f"""<div class="redflag-card">
                <div class="redflag-title">🚨 RED FLAGS THIS WEEK</div>
                {flags_html}
            </div>""",
            unsafe_allow_html=True,
        )


elif tab == "🚨 Red Flag Thresholds":
    st.markdown("# Red Flag Thresholds")
    st.markdown("Monitor these weekly. Breach of alarm levels → escalate defensive positioning.")
    st.markdown("")

    for t in THRESHOLDS:
        levels_html = ""
        if t["concern"]:
            levels_html += f'<span class="threshold-concern">⚠️ Concern: {t["concern"]}</span>'
        if t.get("alarm"):
            levels_html += f'<span class="threshold-alarm">🚨 Alarm: {t["alarm"]}</span>'
        if t.get("bullish"):
            levels_html += f'<span class="threshold-bullish">✅ Bullish: {t["bullish"]}</span>'

        st.markdown(
            f"""<div class="threshold-card">
                <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
                    <span style="font-size:14px; font-weight:700; color:#f8fafc;">{t['label']}</span>
                    <span class="event-badge" style="background:rgba(100,116,139,0.15); color:#94a3b8;">{t['source']}</span>
                </div>
                <div>{levels_html}</div>
            </div>""",
            unsafe_allow_html=True,
        )

    # IOD box
    st.markdown(
        """<div class="iod-box">
            <h4 style="color:#f8fafc; margin-top:0;">IOD Mitigation — When Do We Know?</h4>
            <div style="display:flex; gap:8px; align-items:flex-start; margin-bottom:10px;">
                <span class="event-badge" style="background:rgba(239,68,68,0.15); color:#f87171; font-size:11px; padding:3px 8px;">LOW</span>
                <span style="font-size:13px; color:#94a3b8;">
                    <b>May–Jun</b> IOD forecasts: Spring Predictability Barrier reduces skill. Only ~22% chance of +IOD by June per IRI.
                </span>
            </div>
            <div style="display:flex; gap:8px; align-items:flex-start; margin-bottom:12px;">
                <span class="event-badge" style="background:rgba(34,197,94,0.15); color:#4ade80; font-size:11px; padding:3px 8px;">HIGH</span>
                <span style="font-size:13px; color:#94a3b8;">
                    <b>Jul–Aug</b> IOD forecasts: HIGH reliability. BOM weekly DMI >+0.4°C sustained through Jul = bullish signal. JAMSTEC SINTEX-F July update confirms persistence.
                </span>
            </div>
            <div style="font-size:13px; color:#cbd5e1; padding:10px 14px;
                background:rgba(251,191,36,0.06); border-radius:6px; border:1px solid rgba(251,191,36,0.15);">
                <b style="color:#fbbf24;">Key lesson:</b> 1997 strong +IOD offset ~50–80% of super El Niño's rainfall suppression → near-normal monsoon. 2015 weak +IOD (<+0.5°C avg) could NOT offset strong El Niño → 14% deficit.
            </div>
        </div>""",
        unsafe_allow_html=True,
    )


elif tab == "🎯 Scenarios":
    st.markdown("# Scenario Framework")
    st.markdown("Four probability-weighted outcomes. Track which is materialising as data arrives.")
    st.markdown("")

    for s in SCENARIOS:
        st.markdown(
            f"""<div class="scenario-card" style="border:1px solid {s['color']}30; border-left:4px solid {s['color']};">
                <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:6px;">
                    <span style="font-size:15px; font-weight:700; color:{s['color']};">{s['label']}</span>
                    <span class="event-badge" style="background:{s['color']}20; color:{s['color']}; font-size:12px; padding:3px 10px;">{s['prob']}</span>
                </div>
                <div style="font-size:13px; color:#94a3b8; font-style:italic; margin-bottom:8px;">{s['subtitle']}</div>
                <div style="font-size:13px; color:#cbd5e1; line-height:1.6;">{s['desc']}</div>
            </div>""",
            unsafe_allow_html=True,
        )

    # Triggers
    st.markdown("#### Position Triggers")
    st.markdown(
        """<div class="trigger-bull">
            <b>✅ Bullish reversal:</b> Cumulative Jun–Jul rainfall >100% LPA AND DMI >+0.5°C
            → Pivot to OW rural cyclicals (two-wheelers, tractors, rural FMCG, NBFCs).
        </div>
        <div class="trigger-bear">
            <b>🚨 Bearish acceleration:</b> Aug cumulative <–25% deficit AND CPI >6.5%
            → Fully defensive. Raise cash 15–20%, hedge currency, UW staples/autos/rural, OW IT/private banks/pharma.
        </div>""",
        unsafe_allow_html=True,
    )

    # Caveats
    st.markdown("#### Key Caveats")
    caveats = [
        ("ENSO-monsoon link has weakened", "since 1980 per IITM research — not all El Niño years bring deficits."),
        ("Irrigation at 55%", "of gross cropped area (up from 49% FY16) — structurally reduces rainfall sensitivity."),
        ("FX reserves $689bn", "record food buffer stocks — macro buffers stronger than 2015."),
        ("Geographic distribution > headline", "2023's 94.4% 'normal' still caused 11.5% CFPI because Aug deficit hit central India sowing window."),
        ("Twin shock risk", "Crude at $120+/bbl alongside food inflation = worse than either alone."),
    ]
    for title, body in caveats:
        st.markdown(f"- **{title}** — {body}")


elif tab == "📡 Live Tracker":
    st.markdown("# 📡 Live Data Tracker")
    st.markdown("Auto-fetched from NOAA, BOM, and other sources. Cached for 1 hour — click **Rerun** to refresh.")
    st.markdown("")

    # ── Niño 3.4 Weekly Chart ──
    st.markdown("### Niño 3.4 Weekly SST Anomaly")
    nino_df = fetch_nino34_weekly()
    if nino_df is not None and len(nino_df) > 0:
        # Last 18 months
        cutoff = datetime.now() - timedelta(days=548)
        recent = nino_df[nino_df["date"] >= cutoff].copy()
        if len(recent) > 0:
            latest = recent.iloc[-1]
            latest_val = latest["nino34_anom"]
            latest_date = latest["date"].strftime("%d %b %Y")

            staleness_banner(latest["date"], max_age_days=10, source="NOAA CPC weekly SST")

            # Status determination
            if latest_val >= 2.0:
                status, status_color = "SUPER EL NIÑO", "#ef4444"
            elif latest_val >= 1.5:
                status, status_color = "STRONG EL NIÑO", "#ef4444"
            elif latest_val >= 0.5:
                status, status_color = "EL NIÑO", "#f59e0b"
            elif latest_val <= -0.5:
                status, status_color = "LA NIÑA", "#38bdf8"
            else:
                status, status_color = "NEUTRAL", "#94a3b8"

            c1, c2, c3 = st.columns(3)
            c1.metric("Latest Niño 3.4 Anomaly", f"{latest_val:+.2f}°C", delta=None)
            c2.metric("Week Centred", latest_date)
            c3.markdown(
                f'<div style="padding:12px 16px; background:{status_color}20; border:1px solid {status_color}40; '
                f'border-radius:8px; text-align:center; margin-top:4px;">'
                f'<span style="color:{status_color}; font-weight:700; font-size:16px;">{status}</span></div>',
                unsafe_allow_html=True,
            )
            trend_chip(recent, value_col="nino34_anom", unit="°C")

            threshold_chart(
                recent.sort_values("date"),
                x_col="date", y_col="nino34_anom",
                title="Niño 3.4 weekly anomaly — last 18 months",
                y_unit="°C",
                line_color="#f59e0b",
                thresholds=[
                    {"label": "Super El Niño", "value": 2.0, "color": "#dc2626"},
                    {"label": "Strong El Niño", "value": 1.5, "color": "#ef4444"},
                    {"label": "El Niño",        "value": 0.5, "color": "#f59e0b"},
                    {"label": "La Niña",        "value": -0.5, "color": "#38bdf8"},
                ],
                height=320,
            )
        else:
            st.info("Weekly data available but no recent readings found.")
    else:
        st.warning(
            "⚠️ Could not fetch NOAA weekly SST data. This usually means the Streamlit server "
            "can't reach `cpc.ncep.noaa.gov`. Check manually at the link below."
        )

    st.markdown("---")

    # ── ONI Monthly Chart ──
    st.markdown("### Monthly Oceanic Niño Index (ONI)")
    oni_df = fetch_oni_monthly()
    if oni_df is not None and len(oni_df) > 0:
        cutoff = datetime.now() - timedelta(days=730)
        recent_oni = oni_df[oni_df["date"] >= cutoff].copy()
        if len(recent_oni) > 0:
            latest_oni = recent_oni.iloc[-1]
            staleness_banner(latest_oni["date"], max_age_days=45, source="NOAA CPC monthly ONI")
            st.metric(
                f"Latest ONI ({latest_oni['season']} {int(latest_oni['year'])})",
                f"{latest_oni['oni']:+.2f}°C",
            )
            trend_chip(recent_oni, value_col="oni", unit="°C")
            threshold_chart(
                recent_oni.sort_values("date"),
                x_col="date", y_col="oni",
                title="Monthly Oceanic Niño Index (ONI) — last 2 years",
                y_unit="°C",
                line_color="#ef4444",
                thresholds=[
                    {"label": "Strong El Niño", "value": 1.5, "color": "#dc2626"},
                    {"label": "Moderate El Niño", "value": 1.0, "color": "#f87171"},
                    {"label": "El Niño",        "value": 0.5, "color": "#f59e0b"},
                    {"label": "La Niña",        "value": -0.5, "color": "#38bdf8"},
                ],
                height=270,
            )
    else:
        st.warning("⚠️ Could not fetch NOAA monthly ONI data.")

    st.markdown("---")

    # ── IOD / DMI Chart (BOM weekly primary, NOAA PSL fallback) ──
    st.markdown("### Indian Ocean Dipole (DMI)")
    bom_df = fetch_iod_weekly_bom()
    iod_df, iod_source, max_age = None, None, 14
    if bom_df is not None and len(bom_df) > 0:
        iod_df, iod_source, max_age = bom_df, "BOM weekly DMI (live)", 14
    else:
        psl_df = fetch_iod_monthly()
        if psl_df is not None and len(psl_df) > 0:
            iod_df, iod_source, max_age = psl_df, "NOAA PSL DMI (fallback — usually lagged)", 60

    if iod_df is not None and len(iod_df) > 0:
        cutoff = datetime.now() - timedelta(days=730)
        recent_iod = iod_df[iod_df["date"] >= cutoff].copy()
        if len(recent_iod) > 0:
            latest_iod = recent_iod.iloc[-1]
            latest_dmi = latest_iod["dmi"]
            latest_iod_date = latest_iod["date"].strftime("%d %b %Y")
            staleness_banner(latest_iod["date"], max_age_days=max_age, source=iod_source)

            if latest_dmi <= -0.4:
                iod_status, iod_color = "NEGATIVE IOD — ALARM", "#ef4444"
            elif latest_dmi <= -0.2:
                iod_status, iod_color = "TRENDING NEGATIVE — CONCERN", "#f59e0b"
            elif latest_dmi >= 0.6:
                iod_status, iod_color = "STRONG POSITIVE (offsets El Niño)", "#22c55e"
            elif latest_dmi >= 0.4:
                iod_status, iod_color = "POSITIVE IOD", "#86efac"
            else:
                iod_status, iod_color = "NEUTRAL", "#94a3b8"

            c1, c2 = st.columns(2)
            c1.metric(f"Latest DMI ({latest_iod_date})", f"{latest_dmi:+.2f}°C")
            c2.markdown(
                f'<div style="padding:12px 16px; background:{iod_color}20; border:1px solid {iod_color}40; '
                f'border-radius:8px; text-align:center; margin-top:4px;">'
                f'<span style="color:{iod_color}; font-weight:700; font-size:16px;">{iod_status}</span></div>',
                unsafe_allow_html=True,
            )
            trend_chip(recent_iod, value_col="dmi", unit="°C")

            threshold_chart(
                recent_iod.sort_values("date"),
                x_col="date", y_col="dmi",
                title=f"Indian Ocean Dipole (DMI) — {iod_source}",
                y_unit="°C",
                line_color="#22c55e",
                thresholds=[
                    {"label": "Strong + (offsets El Niño)", "value": 0.6, "color": "#4ade80"},
                    {"label": "Positive IOD",  "value": 0.4, "color": "#22c55e"},
                    {"label": "Negative — alarm", "value": -0.4, "color": "#ef4444"},
                    {"label": "Trending negative", "value": -0.2, "color": "#f59e0b"},
                ],
                height=270,
            )
        else:
            st.info("IOD data available but no recent readings.")
    else:
        st.warning(
            "⚠️ Could not fetch IOD/DMI data from either BOM or NOAA PSL. "
            "Check BOM manually (link below)."
        )

    st.markdown("---")

    # ── IMD Cumulative Rainfall (subdivisional, parsed from official PDF) ──
    st.markdown("### 🌧️ IMD Cumulative Rainfall")
    st.caption(
        "Source: IMD subdivisional cumulative PDF. The 36 met subdivisions are IMD's official "
        "reporting unit. Pre-monsoon shows Mar 1 → present; monsoon (Jun 1 onwards) shows season "
        "cumulative. The **all-India number is area-weighted** — this approximates IMD's headline "
        "methodology so it should track financial-press numbers within a few points. "
        "Framework thresholds: all-India departure <-10% concern · <-15% alarm."
    )
    imd_df = fetch_imd_subdiv_cumulative()
    if imd_df is not None and not imd_df.empty:
        from fetchers import imd_country_departure, IMD_HOMOGENEOUS_REGIONS, IMD_SUBDIV_AREA_KKM2, _area_weighted_avg
        summary = imd_country_departure(imd_df)
        latest_dt = imd_df["date"].max()
        latest_slice = imd_df[imd_df["date"] == latest_dt].copy()
        staleness_banner(latest_dt, max_age_days=10, source="IMD cumulative rainfall PDF")

        all_india = summary["area_weighted_pct"]
        median_pct = summary["median_departure_pct"]
        n_alarm = summary["in_alarm"]
        n_deficit = int(((latest_slice["departure_pct"] > -40) & (latest_slice["departure_pct"] <= -20)).sum())
        n_surplus = summary["in_surplus"]
        n_total = summary["n_subdivisions"]

        if all_india <= -15:
            head_color, head_status = "#ef4444", "ALARM"
        elif all_india <= -10:
            head_color, head_status = "#f59e0b", "CONCERN"
        elif all_india >= 10:
            head_color, head_status = "#22c55e", "SURPLUS"
        else:
            head_color, head_status = "#94a3b8", "NORMAL RANGE"

        # Top row: the headline + breakdown counts
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("All-India (area-weighted)", f"{all_india:+.1f}%", help="Approximates IMD's headline number")
        c2.metric("In Alarm (<-40%)", f"{n_alarm} / {n_total}")
        c3.metric("In Deficit (-20% to -40%)", f"{n_deficit} / {n_total}")
        c4.metric("In Surplus (>+20%)", f"{n_surplus} / {n_total}")

        st.markdown(
            f'<div style="padding:10px 16px; background:{head_color}20; border:1px solid {head_color}40; '
            f'border-radius:8px; text-align:center; margin:6px 0 12px;">'
            f'<span style="color:{head_color}; font-weight:700; font-size:14px;">{head_status}</span> '
            f'<span style="color:#94a3b8; font-size:12px;">(area-weighted all-India, week ending {latest_dt.strftime("%d %b %Y")}; median across subdivisions: {median_pct:+.1f}%)</span>'
            f'</div>',
            unsafe_allow_html=True,
        )

        # Trend chip for the all-India weighted number
        _weekly_for_trend = pd.DataFrame([
            {"date": d, "area_weighted_pct": _area_weighted_avg(imd_df[imd_df["date"] == d])}
            for d in sorted(imd_df["date"].unique())
        ])
        _weekly_for_trend = _weekly_for_trend.dropna(subset=["area_weighted_pct"])
        trend_chip(_weekly_for_trend, value_col="area_weighted_pct", unit="%")

        # 4-region breakdown — standard IMD homogeneous regions
        st.markdown("#### 4 Homogeneous Regions (area-weighted within each)")
        rc1, rc2, rc3, rc4 = st.columns(4)
        for col, (name, val) in zip([rc1, rc2, rc3, rc4], summary["regions"].items()):
            color = ("#ef4444" if val is not None and val <= -15 else
                    "#f59e0b" if val is not None and val <= -10 else
                    "#22c55e" if val is not None and val >= 10 else "#94a3b8")
            col.markdown(
                f'<div style="background:{color}15; border:1px solid {color}40; border-radius:8px; padding:10px;">'
                f'<div style="font-size:11px; color:#94a3b8; font-weight:600;">{name}</div>'
                f'<div style="font-size:20px; color:{color}; font-weight:700; margin-top:4px;">{val:+.1f}%</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

        # Trend of the area-weighted all-India over time
        weekly_weighted = []
        for d in sorted(imd_df["date"].unique()):
            slice_ = imd_df[imd_df["date"] == d]
            val = _area_weighted_avg(slice_)
            if val is not None:
                weekly_weighted.append({"date": d, "All-India (%)": val})
        if weekly_weighted:
            trend_df = pd.DataFrame(weekly_weighted).rename(columns={"All-India (%)": "all_india_pct"})
            threshold_chart(
                trend_df.sort_values("date"),
                x_col="date", y_col="all_india_pct",
                title="All-India cumulative departure — week by week",
                y_unit="%",
                line_color="#60a5fa",
                thresholds=[
                    {"label": "Alarm",   "value": -15, "color": "#ef4444"},
                    {"label": "Concern", "value": -10, "color": "#f59e0b"},
                    {"label": "Surplus", "value":  10, "color": "#22c55e"},
                ],
                height=240,
            )

        # Per-subdivision table — hand-rolled HTML so we don't depend on pyarrow.
        st.markdown("#### All 36 subdivisions — latest week, sorted worst → best")

        def _bar_color(pct: float) -> str:
            # Smooth red → amber → grey → green as pct goes from -100 to +100.
            if pct <= -40: return "#7f1d1d"
            if pct <= -20: return "#b91c1c"
            if pct <= -10: return "#ea580c"
            if pct <  10:  return "#475569"
            if pct <  40:  return "#15803d"
            if pct < 100:  return "#16a34a"
            return "#22c55e"

        rows_html = []
        for _, r in latest_slice.sort_values("departure_pct").iterrows():
            pct = int(r["departure_pct"])
            color = _bar_color(pct)
            # Bar width: clamp to [-100, +100] for the bar; values beyond just hit the edge.
            width = max(2, min(100, abs(pct) / 2))
            bar_align = "right" if pct < 0 else "left"
            bar_side = "right" if pct < 0 else "left"
            rows_html.append(
                f'<tr>'
                f'<td style="padding:4px 10px; color:#cbd5e1; font-size:12px; white-space:nowrap;">{r["subdivision"]}</td>'
                f'<td style="padding:4px 10px; color:{color}; font-weight:700; font-size:13px; text-align:right; font-family:IBM Plex Mono, monospace;">{pct:+d}%</td>'
                f'<td style="padding:4px 10px; width:50%;">'
                f'<div style="background:#1e293b; height:8px; border-radius:3px; position:relative;">'
                f'<div style="position:absolute; {bar_side}:50%; top:0; height:8px; width:{width}%; '
                f'background:{color}; border-radius:3px;"></div>'
                f'<div style="position:absolute; left:50%; top:-2px; bottom:-2px; width:1px; background:#475569;"></div>'
                f'</div></td>'
                f'</tr>'
            )

        table_html = (
            '<div style="max-height:400px; overflow-y:auto; border:1px solid #1e293b; border-radius:6px;">'
            '<table style="width:100%; border-collapse:collapse;">'
            + "".join(rows_html)
            + '</table></div>'
        )
        st.markdown(table_html, unsafe_allow_html=True)

        st.caption(
            "⚠️ Our area-weighted number uses standard geographic areas. IMD's exact methodology may "
            "differ marginally (e.g. normal-rainfall weighting). During monsoon (Jun-Sep), cross-check "
            "against IMD's daily bulletin headline — gaps of 1-3% are normal."
        )
    else:
        st.warning(
            "⚠️ Could not fetch IMD subdivisional cumulative rainfall PDF. "
            "IMD's site is occasionally down; try again later or check manually at "
            "[mausam.imd.gov.in/responsive/rainfall_statistics.php](https://mausam.imd.gov.in/responsive/rainfall_statistics.php)."
        )

    st.markdown("---")

    # ── Source Links ──
    st.markdown("### 🔗 Key Data Sources")
    st.markdown("Bookmark these — your weekly monitoring checklist.")
    st.markdown("")

    for src in LIVE_SOURCES:
        st.markdown(
            f"""<div class="threshold-card">
                <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
                    <a href="{src['url']}" target="_blank" style="font-size:14px; font-weight:700; color:#60a5fa; text-decoration:none;">
                        {src['name']} ↗
                    </a>
                    <span class="event-badge" style="background:rgba(100,116,139,0.15); color:#94a3b8;">{src['freq']}</span>
                </div>
                <div style="font-size:12px; color:#94a3b8; margin-top:4px;">{src['what']}</div>
            </div>""",
            unsafe_allow_html=True,
        )
