# Indian Monsoon 2026 Playbook

## Project Overview
A Streamlit app for monitoring the 2026 Indian monsoon season in the context of a developing El Niño / potential super El Niño. Built for an EM equity portfolio manager at Alquity Investment Management tracking India macro risk.

## Tech Stack
- **Framework**: Streamlit (Python)
- **Data fetching**: `requests` with `@st.cache_data` caching
- **Data processing**: `pandas`
- **Deployment target**: Streamlit Community Cloud (free tier)
- **Theme**: Dark (configured in `.streamlit/config.toml`)

## Architecture
- `app.py` — Streamlit UI (four tabs, see below)
- `fetchers.py` — pure data-fetcher functions (no Streamlit dependency); `app.py` wraps them in `@st.cache_data`, `monitor.py` calls them directly
- `monitor.py` — standalone CLI; evaluates indicators against threshold logic, emails via Gmail SMTP only on state change. State tracked in `data/alert_state.json`. CLI flags: `--dry-run` (no email), `--force` (email anyway). Designed for cron, runs fine locally too.
- `.github/workflows/monitor.yml` — daily 09:00 UTC cron, commits updated state file back to repo
- `data/alert_state.json` — written by monitor.py; per-indicator severity / value / reading date
- `PLAN.md` — phased roadmap (Tier 1 done; Tier 2 = BOM weekly DMI + IMD rainfall scrapes; Tier 3 = polish)

Streamlit app has four tabs:
1. **📅 Week-by-Week** — 19 weeks (May 25 – Oct 11, 2026). Each week has: farming calendar, data releases (colour-coded by source/importance), "what to watch", red flags. Data is in the `WEEKS` list of dicts.
2. **📡 Live Tracker** — Auto-fetches Niño 3.4 weekly SST (NOAA), monthly ONI (NOAA), IOD/DMI (BOM weekly with PSL fallback), and IMD subdivisional cumulative rainfall (PDF). Each indicator shows: current reading, severity status, **trend chip** (improving/worsening/stable vs previous reading), stale-data banner, and a Plotly chart with threshold lines. Has bookmarked source links.
3. **🚨 Red Flag Thresholds** — 7 indicators with concern/alarm/bullish levels. IOD mitigation explainer.
4. **🎯 Scenarios** — 4 probability-weighted outcomes with positioning triggers and caveats.

All static data lives in Python dicts/lists at the top of `app.py` (WEEKS, SCENARIOS, THRESHOLDS, LIVE_SOURCES). Programmatic threshold logic for the monitor is in `monitor.py` (the strings in `THRESHOLDS` are human-readable; `monitor.py` has the executable rules).

## Key Data Endpoints (used in Live Tracker)
- NOAA weekly Niño SST: `https://www.cpc.ncep.noaa.gov/data/indices/wksst9120.for` (fixed-width Fortran format)
- NOAA monthly ONI: `https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt`
- NOAA PSL IOD/DMI: `https://psl.noaa.gov/gcos_wgsp/Timeseries/Data/dmi.had.long.data`
- IMD rainfall endpoint attempted but unreliable — currently fallback to manual entry

## Known Issues / TODO
- **IMD area-weighted methodology** — our area weights are approximate geographic km². IMD's exact weighting may differ slightly (e.g. normal-rainfall weighting). During monsoon (Jun-Sep), cross-check our all-India number against IMD's daily bulletin headline; if the gap is >3% consistently, tweak `IMD_SUBDIV_AREA_KKM2` in `fetchers.py`.
- **Streamlit Cloud filesystem is ephemeral** — `data/observations.json` resets on container restart. The Live Tracker now has Download-CSV / Restore-from-CSV buttons so the user can self-manage backups. If they want zero-touch durability, swap to Google Sheets (`gspread`).
- Split `app.py` (~1330 lines) into `data.py` + UI (Tier 3.2). Skipped — no user-facing value.
- Prev/Next buttons in Week-by-Week tab don't work (Streamlit radio widget controls navigation via sidebar).

## Recently fixed / built
- ⚠️ Original Niño 3.4 parser had wrong fixed-width offsets (`line[48:54]` was reading Niño 4 region, not 3.4); silently returned empty data. Replaced with regex-based parser in `fetchers.py`. Live Tracker had been silently showing "Could not fetch" until this fix.
- **Trend direction** on every indicator — improving / worsening / stable, computed as latest vs previous reading, with the direction interpreted relative to each indicator's "danger direction". Surfaced as a chip in the UI and as a "↘️ WORSENING (−0.18°C vs prev)" annotation in alert emails. Monitor also fires a "WORSENING WITHIN CONCERN/ALARM" notification even when severity doesn't cross a boundary.
- Observation log feature removed (user not interested in manual logging).
- Email alerting via GitHub Actions + Gmail SMTP (`monitor.py` + `.github/workflows/monitor.yml`).
- Optional Telegram push (`TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` env vars; silently skipped if absent).
- BOM weekly IOD fetcher — primary live IOD source (NOAA PSL kept as fallback).
- CSV snapshots of every fetch (`data/snapshots/*.csv`).
- IMD subdivisional cumulative rainfall scrape via official PDF (`pypdf`); shows 36 subdivisions.
- **Area-weighted all-India % departure** matching IMD's headline methodology (using hard-coded subdivisional areas in `IMD_SUBDIV_AREA_KKM2`). Also surfaces the 4 standard IMD homogeneous regions (NW India, East & NE, Central, Southern Peninsula).
- All 4 indicator charts upgraded to Plotly with horizontal threshold lines drawn on, latest reading annotated, hover tooltips.

## Current live indicators (May 27, 2026 snapshot)
- Niño 3.4 anomaly: **+1.00°C** → 🟡 CONCERN (moderate El Niño)
- ONI: +0.11°C → ✅ neutral (lags ~6 weeks)
- IOD (BOM weekly): **-0.34°C** → 🟡 CONCERN (trending negative for 7 weeks; -0.4°C is alarm)
- India all-India area-weighted departure: +22.8% → ✅ surplus (pre-monsoon March-May cumulative)
- 4 IMD regions: NW +26.9%, E&NE +27.0%, Central +27.5%, Southern Peninsula +4.9% — wide spread will matter as monsoon arrives

## Running Locally
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Deploying
1. Push to GitHub
2. Go to share.streamlit.io → New app → select repo → main file `app.py` → Deploy

## Conventions
- All HTML styling is inline via `st.markdown(unsafe_allow_html=True)` — no separate CSS files
- Colour scheme: dark bg (#0c0f14), cards (#12161c), borders (#1e293b)
- Source type colours: NOAA=#60a5fa, BOM=#f472b6, IMD=#fbbf24, India Macro=#a78bfa, RBI=#f87171, JMA=#34d399, WMO=#c084fc
- Importance: critical=🔴 red, high=🟡 amber, medium=⚪ grey
