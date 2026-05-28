# 🌧️ Indian Monsoon 2026 Playbook

Week-by-week monitoring guide for EM portfolio managers tracking El Niño, IOD, and Indian monsoon impacts on markets.

## Features
- **Week-by-Week Timeline**: 19 weeks from late May to mid-October with data releases, farming calendar, and red flags
- **📡 Live Tracker**: Auto-fetches Niño 3.4 weekly SST, monthly ONI, and IOD/DMI index from NOAA/BOM with threshold charts
- **Observation Logger**: Track your own weekly readings as data releases come in
- **Red Flag Thresholds**: Seven key indicators with concern/alarm levels to check weekly
- **Scenario Framework**: Four probability-weighted outcomes (2015 replay, 1997 replay, 2023 replay, benign) with positioning triggers
- **10 bookmarked data sources**: Direct links to NOAA CPC, BOM, IMD, IRI, JAMSTEC, CWC, MJO tracker etc.

## Deploy to Streamlit Cloud (free)

1. Push this folder to a **GitHub repo** (public or private)
2. Go to [share.streamlit.io](https://share.streamlit.io)
3. Click **New app** → select your repo → set main file to `app.py`
4. Click **Deploy**

That's it. Takes ~2 minutes. Free tier supports one private app.

## Run Locally (recommended for solo use)

**Easiest — double-click:**
- `run_dashboard.bat` — opens the dashboard in your browser. Keep the window open while you use it; close it to stop.
- `check_now.bat` — runs a one-off check of all four indicators and prints status (trend + severity + delta vs previous reading). Use when you want a quick command-line snapshot.

**From a terminal:**
```bash
pip install -r requirements.txt   # one-time, dependencies already installed if you've run this before
streamlit run app.py              # dashboard
python monitor.py --dry-run --force   # one-off check, prints to terminal, no email
```

## Monitor & Alerting (daily email)

The dashboard is paired with a standalone monitor (`monitor.py`) that runs daily on GitHub Actions, evaluates the live indicators against threshold logic, and emails on state changes only (so no daily spam).

**Manual / local run:**
```bash
python monitor.py --dry-run        # fetch + evaluate, never email
python monitor.py --force          # email regardless of state change
python monitor.py                  # production: email only on state change
```

**GitHub Actions setup:** workflow lives at `.github/workflows/monitor.yml`. To activate, add these repository secrets:
- `SMTP_USER` — your Gmail address
- `SMTP_PASS` — a Gmail [App Password](https://myaccount.google.com/apppasswords) (not your normal password — requires 2FA on the account)
- `ALERT_TO` — recipient email (defaults to `SMTP_USER` if omitted)
- *(optional)* `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` — to also receive a Telegram push. Setup: message [@BotFather](https://t.me/BotFather) → `/newbot` → save token; start a chat with the new bot; visit `https://api.telegram.org/bot<TOKEN>/getUpdates` to find your `chat_id`.

The workflow commits updated `data/alert_state.json` back to the repo so escalation tracking survives across runs.

## Data Sources
NOAA CPC, BOM Australia, IMD, IRI/Columbia, JMA, WMO, JAMSTEC, CWC, MOSPI, RBI, Ministry of Agriculture.

## Project Files
- `app.py` — Streamlit UI
- `fetchers.py` — pure data fetchers (NOAA Niño 3.4, ONI, PSL DMI, BOM weekly DMI, IMD subdivisional cumulative PDF) reused by both the app and the monitor
- `monitor.py` — standalone threshold-checking CLI for cron use; evaluates 4 indicators and emails on state change
- `data/observations.json` — persistent manual observation log
- `data/alert_state.json` — last-evaluated severity per indicator (written by monitor.py)
- `data/snapshots/*.csv` — local archive of every successful fetch (own timeseries backup if upstreams change formats)
- `.github/workflows/monitor.yml` — daily cron job
- `PLAN.md` — phased roadmap (monitor conversion plan)

## What gets monitored
Each runs daily; you only get an alert when something *changes*:
| Indicator | Source | Concern level | Alarm level |
|---|---|---|---|
| Niño 3.4 weekly SST anomaly | NOAA CPC | ≥+0.5°C (El Niño) | ≥+1.5°C (strong El Niño) |
| ONI (3-mo avg) | NOAA CPC | ≥+0.5°C | ≥+1.5°C |
| IOD (DMI weekly) | BOM | ≤-0.2°C *or* <+0.2°C in Jun-Aug | ≤-0.4°C (negative IOD) |
| India all-India area-weighted cumulative rainfall | IMD subdivisional PDF | ≤-10% | ≤-15% |

---
*Built for Alquity Investment Management. Last updated: May 26, 2026.*
