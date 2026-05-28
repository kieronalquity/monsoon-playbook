# Monsoon Playbook — Monitor Conversion Plan

**Plain-English summary:** turning the playbook from "a dashboard you have to open" into "a tool that emails you when something matters". Today is **2026-05-26**, week 1 of the monitoring window (May 25 – Oct 11, 2026).

**Status:** Tier 1 + Tier 2 + most of Tier 3 are **complete**. Only Tier 3.2 (an internal-only refactor with no user-facing value) is left intentionally undone.

## What's live now (as of end of Tier 2)
- 🔴 **CRITICAL — done.** Daily emailed alerts when any of these four indicators shift: Niño 3.4 weekly SST, ONI, IOD/DMI (BOM weekly), India cumulative rainfall (IMD subdivisional median).
- 🔴 **CRITICAL — done.** Live IOD signal from BOM (was NOAA PSL which lags 12+ months).
- 🔴 **CRITICAL — done.** Live IMD subdivisional cumulative rainfall, parsed from IMD's own PDF. Shows 36 subdivisions sorted worst→best, with a "median departure" national proxy.
- 🟡 **Worth knowing — done.** A copy of every fetched dataset is now saved to `data/snapshots/*.csv` so we have our own history if NOAA/BOM/IMD ever change their formats mid-season.
- 🟡 **Worth knowing — done.** Stale-data banners on every chart — won't silently show you stale numbers.
- 🔴 **CRITICAL — done.** Every indicator now shows **trend direction** (improving / worsening / stable vs previous reading), interpreted against the danger direction. Worsening movements inside concern/alarm severity also trigger email alerts even when no boundary is crossed.

## What's still to do (Tier 3 — polish, none of it critical)

---

## Tier 1 — Foundational (DONE)

Without these, it isn't a monitor.

### 1.1 Persistent observation log
- Replace `st.session_state.observations` with a JSON file at `data/observations.json`.
- Helper functions: `load_observations()`, `save_observations(list)`, `append_observation(dict)`.
- File is the source of truth; session state is just a cache that's reloaded on every render.
- Clear button writes empty list instead of just resetting session.
- Add `data/` to repo, commit empty `observations.json` (`[]`) so the path always exists.

**Acceptance:** add an observation, refresh the browser, observation still present.

### 1.2 Alerting pipeline
- New file `monitor.py` — standalone script (no Streamlit imports). Reuses the same fetcher logic so we have one source of truth for parsing.
- Refactor: move `fetch_nino34_weekly`, `fetch_oni_monthly`, `fetch_iod_monthly` into a new `fetchers.py` module. `app.py` wraps them in `@st.cache_data`; `monitor.py` calls them directly.
- `monitor.py` evaluates current readings against `THRESHOLDS` (move to `data.py` — see Tier 3.2).
- Alert state stored in `data/alert_state.json` — only send email when state changes (none → concern → alarm) or escalates. Prevents daily spam.
- Email via `smtplib` + Gmail SMTP. Requires repo secrets:
  - `SMTP_USER` (Gmail address)
  - `SMTP_PASS` (Gmail app password — user generates at https://myaccount.google.com/apppasswords)
  - `ALERT_TO` (recipient — can be same as SMTP_USER)
- GitHub Actions workflow `.github/workflows/monitor.yml` — daily cron at 09:00 UTC (~14:30 IST, after IMD daily release window).
- Workflow commits updated `alert_state.json` back to the repo so state is durable.
- Email subject format: `[MONSOON 🔴 ALARM] DMI -0.6°C — negative IOD confirmed`.

**Acceptance:** force a threshold breach manually (edit threshold to current value), run script, receive email.

### 1.3 Stale-data banner per indicator
- Helper `stale_warning(latest_date, max_age_days, source_name)` returns HTML banner if data is older than `max_age_days`.
- Per-series thresholds:
  - Weekly Niño SST: 10 days
  - Monthly ONI: 45 days
  - PSL DMI: 60 days
- Banner shows above each chart in Live Tracker: "⚠️ Data stale — last reading 2026-04-15 (47 days old). Source may be down."
- Subtle "Last updated: X days ago" caption shown even when fresh.

**Acceptance:** mock an old date, banner appears.

---

## Tier 2 — Fill the gaps (DONE)

### 2.1 BOM weekly DMI ✅
- Source URL discovered: `http://www.bom.gov.au/clim_data/IDCK000072/iod_1.txt` (CSV: week-start, week-end, DMI).
- `fetch_iod_weekly_bom()` in `fetchers.py`. NOAA PSL kept as fallback.
- Live Tracker uses BOM as primary; falls back automatically if BOM is down.

### 2.2 Local CSV snapshots ✅
- `monitor.py` now appends every successful fetch to `data/snapshots/{key}.csv`, deduped on date.
- Files: `nino34_weekly.csv`, `oni_monthly.csv`, `dmi_weekly.csv`, `imd_country_median.csv`.

### 2.3 IMD cumulative rainfall ✅
- Source: `https://mausam.imd.gov.in/Rainfall/SUBDIVISION_RAINFALL_DEPARTURECUMULATIVE_COUNTRY_INDIA_c.pdf` — IMD's official weekly cumulative subdivisional PDF.
- Parsed with `pypdf`. Returns 36 subdivisions × N weekly columns.
- Country-wide proxy = median across subdivisions (robust to outliers like Saurashtra at +406%).
- ⚠️ Note: IMD's headline number quoted in financial press uses area-weighting; our median is a proxy. Cross-check against IMD's daily bulletin headline during monsoon season.

---

## Tier 3 — Polish

### 3.1 Better charts ✅
- All three live-indicator charts (Niño 3.4, ONI, IOD) and the IMD trend chart now use Plotly with horizontal threshold lines drawn on, the latest reading labelled, and hover tooltips.

### 3.2 Split `app.py` ⏭️ skipped
- Pure internal refactor with no user-facing value. Can revisit if maintenance becomes painful.

### 3.3 Telegram push ✅
- `monitor.py` now sends to Telegram *in addition* to email, if `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` env vars are set. Silently skipped if either is missing, so email-only setups are unaffected.
- Setup: message [@BotFather](https://t.me/BotFather) → `/newbot` → save the token. Then start a chat with the new bot and visit `https://api.telegram.org/bot<TOKEN>/getUpdates` to find your `chat_id`.

### 3.4 IMD area-weighted national headline ✅
- Hard-coded area weights for IMD's 36 met subdivisions in `fetchers.py` (`IMD_SUBDIV_AREA_KKM2`).
- Computes the all-India area-weighted % departure (matching IMD's headline methodology), plus four standard homogeneous-region aggregates (NW India, East & NE, Central, Southern Peninsula).
- Monitor switched from median to area-weighted as the primary check — this is what financial press will quote.
- Live Tracker shows the headline, the 4-region breakdown, a trend chart with threshold lines, and the per-subdivision table.

### 3.5 Durable observation log ✅
- Download-as-CSV button next to the observation table.
- Restore-from-CSV upload (append or replace modes).
- Tells the user to download regularly on Streamlit Cloud (where the file resets on container restart).
- Lighter weight than a full Google Sheets backend; can upgrade later if needed.

---

## Sequencing notes
- ✅ Tier 1 done.
- ✅ Tier 2 done.
- ✅ Tier 3.1, 3.3, 3.4, 3.5 done. 3.2 deliberately skipped.
- **Re-evaluate when monsoon onset hits** (~early June): once IMD's headline number is being published in financial press, cross-check it against our area-weighted number. Gaps of 1-3% are normal; larger gaps suggest our area weights need a tweak (the source is `IMD_SUBDIV_AREA_KKM2` in `fetchers.py`).

## Out of scope (for now)
- Web hosting beyond Streamlit Community Cloud.
- ML-based monsoon prediction.
- Trading execution / portfolio integration.
- Mobile app.
