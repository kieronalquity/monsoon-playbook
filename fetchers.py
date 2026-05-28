"""
Live data fetchers for the Monsoon Playbook.

Pure functions — no Streamlit imports — so the same code is used by both
the Streamlit app (wrapped in @st.cache_data) and the standalone monitor
script (called directly, run on cron).
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

import pandas as pd
import requests

# Matches signed or unsigned floats — robust against NOAA's no-space-before-negative formatting.
_NUM_RE = re.compile(r"-?\d+\.\d+")
_DATE_RE = re.compile(r"\d{2}[A-Z]{3}\d{4}")


NINO34_URL = "https://www.cpc.ncep.noaa.gov/data/indices/wksst9120.for"
ONI_URL = "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"
DMI_URL = "https://psl.noaa.gov/gcos_wgsp/Timeseries/Data/dmi.had.long.data"
BOM_IOD_WEEKLY_URL = "http://www.bom.gov.au/clim_data/IDCK000072/iod_1.txt"
IMD_SUBDIV_CUMULATIVE_PDF_URL = (
    "https://mausam.imd.gov.in/Rainfall/"
    "SUBDIVISION_RAINFALL_DEPARTURECUMULATIVE_COUNTRY_INDIA_c.pdf"
)

# BOM and some other sites block obvious bot/python user-agents; spoof a browser.
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/plain,text/csv,*/*",
}


def fetch_nino34_weekly() -> Optional[pd.DataFrame]:
    """Fetch NOAA weekly Niño-region SST anomalies (wksst9120.for).

    Each data line has a date and four SST/SSTA pairs (regions 1+2, 3, 3.4, 4).
    Negative anomalies are printed with no separating space ("26.5-0.2"), so we
    extract all signed floats with regex and read by position. Columns: date,
    nino34_sst, nino34_anom. Returns None on failure.
    """
    try:
        r = requests.get(NINO34_URL, timeout=15)
        r.raise_for_status()
        records = []
        for line in r.text.split("\n"):
            date_match = _DATE_RE.search(line)
            if not date_match:
                continue
            nums = _NUM_RE.findall(line)
            if len(nums) < 8:
                continue
            try:
                dt = datetime.strptime(date_match.group(), "%d%b%Y")
                records.append({
                    "date": dt,
                    "nino34_sst": float(nums[4]),
                    "nino34_anom": float(nums[5]),
                })
            except ValueError:
                continue
        return pd.DataFrame(records) if records else None
    except Exception:
        return None


def fetch_oni_monthly() -> Optional[pd.DataFrame]:
    """Fetch NOAA monthly Oceanic Niño Index. Returns None on failure."""
    try:
        r = requests.get(ONI_URL, timeout=15)
        r.raise_for_status()
        lines = r.text.strip().split("\n")
        season_month_map = {
            "DJF": 1, "JFM": 2, "FMA": 3, "MAM": 4, "AMJ": 5, "MJJ": 6,
            "JJA": 7, "JAS": 8, "ASO": 9, "SON": 10, "OND": 11, "NDJ": 12,
        }
        records = []
        for line in lines[1:]:
            parts = line.split()
            if len(parts) >= 4:
                try:
                    seas, yr, anom = parts[0], int(parts[1]), float(parts[3])
                    month = season_month_map.get(seas, 1)
                    records.append({
                        "date": datetime(yr, month, 15),
                        "oni": anom,
                        "season": seas,
                        "year": yr,
                    })
                except (ValueError, IndexError):
                    continue
        return pd.DataFrame(records) if records else None
    except Exception:
        return None


def fetch_iod_weekly_bom() -> Optional[pd.DataFrame]:
    """Fetch BOM weekly IOD (DMI) — the timeliest IOD source available.

    BOM publishes a weekly value (Mon-Sun centred) at the URL referenced by
    their ENSO indices page JavaScript. Plain CSV: start_yyyymmdd,end_yyyymmdd,dmi.
    Columns returned: date (week-end date), dmi.
    """
    try:
        r = requests.get(BOM_IOD_WEEKLY_URL, timeout=15, headers=_HEADERS)
        r.raise_for_status()
        records = []
        for line in r.text.split("\n"):
            parts = line.strip().split(",")
            if len(parts) != 3:
                continue
            try:
                end_dt = datetime.strptime(parts[1], "%Y%m%d")
                records.append({"date": end_dt, "dmi": float(parts[2])})
            except ValueError:
                continue
        return pd.DataFrame(records) if records else None
    except Exception:
        return None


def fetch_iod_monthly() -> Optional[pd.DataFrame]:
    """Fetch IOD (DMI) from NOAA PSL. Historical/fallback only — typically lags
    several months. Use fetch_iod_weekly_bom() for live signal."""
    try:
        r = requests.get(DMI_URL, timeout=15)
        r.raise_for_status()
        lines = r.text.strip().split("\n")
        records = []
        for line in lines[1:]:
            parts = line.split()
            if len(parts) >= 13:
                try:
                    yr = int(parts[0])
                    for m in range(1, 13):
                        val = float(parts[m])
                        if val > -90:
                            records.append({"date": datetime(yr, m, 15), "dmi": val})
                except (ValueError, IndexError):
                    continue
        return pd.DataFrame(records) if records else None
    except Exception:
        return None


def fetch_imd_subdiv_cumulative() -> Optional[pd.DataFrame]:
    """Fetch IMD subdivisional cumulative rainfall departure (%) from the official PDF.

    IMD publishes a weekly PDF with all 36 met subdivisions × ~11 cumulative
    weekly columns covering the current reporting window (pre-monsoon Mar-May,
    or monsoon Jun-Sep depending on date). Each cell is the cumulative departure
    from Long Period Average (LPA) for that subdivision through that week.

    Returns a long-format DataFrame with columns:
        subdivision (str)
        date (datetime, week-end)
        departure_pct (float)
    Returns None on any parsing/fetch failure (IMD site is unreliable).
    """
    try:
        from io import BytesIO
        import pypdf

        r = requests.get(IMD_SUBDIV_CUMULATIVE_PDF_URL, timeout=30, headers=_HEADERS)
        r.raise_for_status()
        reader = pypdf.PdfReader(BytesIO(r.content))
        text = "\n".join(p.extract_text() for p in reader.pages)

        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]

        # Header dates are sequential DD.MM.YYYY lines before the data rows.
        date_re = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
        header_dates: list[datetime] = []
        first_data_idx = None
        for i, ln in enumerate(lines):
            m = date_re.match(ln)
            if m:
                d, mo, y = map(int, m.groups())
                header_dates.append(datetime(y, mo, d))
            elif header_dates and re.match(r"^\d+\.?\s+[A-Z]", ln):
                first_data_idx = i
                break

        if not header_dates or first_data_idx is None:
            return None

        # Data row format: "1 A & N ISLAND -72% -73% -76% -61% ..." or "2. ARUNACHAL PRADESH ..."
        # Strategy: regex-split on percentage values; everything before the first % is the name.
        row_re = re.compile(r"^(\d+)\.?\s+(.+?)\s+((?:-?\d+%\s*)+)$")
        records = []
        for ln in lines[first_data_idx:]:
            m = row_re.match(ln)
            if not m:
                # Reached the trailing PERIOD/SUBDIVISION footer
                if "PERIOD" in ln or "SUBDIVISION" in ln:
                    break
                continue
            name = m.group(2).strip()
            pcts = re.findall(r"(-?\d+)%", m.group(3))
            # Pair right-aligned: last percentage corresponds to last header date.
            usable = pcts[-len(header_dates):]
            offset = len(header_dates) - len(usable)
            for j, p in enumerate(usable):
                records.append({
                    "subdivision": name,
                    "date": header_dates[offset + j],
                    "departure_pct": int(p),
                })

        return pd.DataFrame(records) if records else None
    except Exception:
        return None


# Approximate areas (thousand km²) of IMD's 36 met subdivisions. Names match
# exactly what `fetch_imd_subdiv_cumulative()` returns from the PDF.
# Source: standard geographic areas of constituent states/UTs. IMD's official
# headline uses similar area-weighting (sometimes also normal-rainfall-weighted
# — close enough for our purposes; cross-check against IMD bulletin when
# precision matters).
IMD_SUBDIV_AREA_KKM2: dict[str, float] = {
    "A & N ISLAND": 8.2,
    "ARUNACHAL PRADESH": 83.7,
    "ASSAM & MEGHALAYA": 100.9,
    "N M M T": 70.5,
    "SHWB & SIKKIM": 32.1,
    "GANGETIC WEST BENGAL": 63.0,
    "ODISHA": 155.7,
    "JHARKHAND": 79.7,
    "BIHAR": 94.2,
    "EAST U.P.": 150.0,
    "WEST U.P.": 90.0,
    "UTTARAKHAND": 53.5,
    "HAR. CHD & DELHI": 45.8,
    "PUNJAB": 50.4,
    "HIMACHAL PRADESH": 55.7,
    "J & K AND LADAKH": 222.2,
    "WEST RAJASTHAN": 196.0,
    "EAST RAJASTHAN": 146.0,
    "WEST MADHYA PRADESH": 210.0,
    "EAST MADHYA PRADESH": 98.0,
    "GUJARAT REGION": 104.0,
    "SAURASHTRA & KUTCH": 92.0,
    "KONKAN & GOA": 37.2,
    "MADHYA MAHARASHTRA": 92.0,
    "MARATHWADA": 64.5,
    "VIDARBHA": 97.5,
    "CHHATTISGARH": 135.2,
    "COASTAL A. P.& YANAM": 75.5,
    "TELANGANA": 112.1,
    "RAYALASEEMA": 67.0,
    "TAMIL., PUDU. & KARAIKAL": 130.6,
    "COASTAL KARNATAKA": 19.0,
    "N. I. KARNATAKA": 84.5,
    "S. I. KARNATAKA": 88.5,
    "KERALA & MAHE": 38.9,
    "LAKSHADWEEP": 0.03,
}

# IMD's 4 broad homogeneous regions — the standard groupings quoted in press.
# A & N Islands and Lakshadweep are reported separately; we include them in
# the all-India total but not in any region.
IMD_HOMOGENEOUS_REGIONS: dict[str, list[str]] = {
    "Northwest India": [
        "J & K AND LADAKH", "HIMACHAL PRADESH", "UTTARAKHAND", "PUNJAB",
        "HAR. CHD & DELHI", "WEST RAJASTHAN", "EAST RAJASTHAN",
        "WEST U.P.", "EAST U.P.",
    ],
    "East & Northeast India": [
        "ARUNACHAL PRADESH", "ASSAM & MEGHALAYA", "N M M T", "SHWB & SIKKIM",
        "GANGETIC WEST BENGAL", "BIHAR", "JHARKHAND", "ODISHA",
    ],
    "Central India": [
        "GUJARAT REGION", "SAURASHTRA & KUTCH", "WEST MADHYA PRADESH",
        "EAST MADHYA PRADESH", "VIDARBHA", "CHHATTISGARH",
        "MADHYA MAHARASHTRA", "MARATHWADA", "KONKAN & GOA",
    ],
    "Southern Peninsula": [
        "COASTAL A. P.& YANAM", "TELANGANA", "RAYALASEEMA",
        "TAMIL., PUDU. & KARAIKAL", "COASTAL KARNATAKA",
        "N. I. KARNATAKA", "S. I. KARNATAKA", "KERALA & MAHE",
    ],
}


def _area_weighted_avg(latest_slice: pd.DataFrame, subdivisions: Optional[list[str]] = None) -> Optional[float]:
    """Compute area-weighted average departure_pct across the given subdivisions.

    `latest_slice` must be one row per subdivision (filtered to the latest date).
    If `subdivisions` is None, weights every subdivision present.
    Missing area weights default to 0 (i.e. ignored).
    """
    if latest_slice is None or latest_slice.empty:
        return None
    rows = latest_slice
    if subdivisions is not None:
        rows = latest_slice[latest_slice["subdivision"].isin(subdivisions)]
    if rows.empty:
        return None
    weights = rows["subdivision"].map(IMD_SUBDIV_AREA_KKM2).fillna(0).astype(float)
    if weights.sum() == 0:
        return None
    weighted = (rows["departure_pct"].astype(float) * weights).sum() / weights.sum()
    return float(weighted)


def imd_country_departure(df: Optional[pd.DataFrame]) -> Optional[dict]:
    """Aggregate a subdivisional DataFrame into a country-wide latest-week summary.

    Returns dict with:
        date: most recent column's date
        mean_departure_pct: simple mean across subdivisions (rough proxy — IMD's
            official headline uses area-weighting we don't have access to)
        in_deficit: count of subdivisions with departure <= -20%
        in_alarm:   count of subdivisions with departure <= -40%
        in_surplus: count with departure >= +20%
        n_subdivisions: total subdivisions in the report
        subdivisions: list of {name, departure_pct} for the latest week
    Returns None if df is None/empty.
    """
    if df is None or df.empty:
        return None
    latest_date = df["date"].max()
    latest = df[df["date"] == latest_date]
    pcts = latest["departure_pct"].astype(float)

    regions = {
        name: _area_weighted_avg(latest, subdivisions=members)
        for name, members in IMD_HOMOGENEOUS_REGIONS.items()
    }

    return {
        "date": latest_date.to_pydatetime() if hasattr(latest_date, "to_pydatetime") else latest_date,
        "area_weighted_pct": _area_weighted_avg(latest),
        "regions": regions,
        "mean_departure_pct": float(pcts.mean()),
        "median_departure_pct": float(pcts.median()),
        "in_deficit": int((pcts <= -20).sum()),
        "in_alarm": int((pcts <= -40).sum()),
        "in_surplus": int((pcts >= 20).sum()),
        "n_subdivisions": int(len(latest)),
        "subdivisions": latest.sort_values("departure_pct").to_dict("records"),
    }


def latest_reading(df: Optional[pd.DataFrame], value_col: str) -> Optional[dict]:
    """Return {date, value, prev_date, prev_value} for the most recent row, or None.

    Includes the previous reading too so callers can compute deltas / trends.
    prev_date / prev_value are None if there's only one row.
    """
    if df is None or df.empty or value_col not in df.columns:
        return None
    sorted_df = df.sort_values("date")
    row = sorted_df.iloc[-1]
    out = {
        "date": row["date"].to_pydatetime() if hasattr(row["date"], "to_pydatetime") else row["date"],
        "value": float(row[value_col]),
        "prev_date": None,
        "prev_value": None,
    }
    if len(sorted_df) >= 2:
        prev = sorted_df.iloc[-2]
        out["prev_date"] = prev["date"].to_pydatetime() if hasattr(prev["date"], "to_pydatetime") else prev["date"]
        out["prev_value"] = float(prev[value_col])
    return out


# ── Trend interpretation ──────────────────────────────────────────────────────
#
# For each indicator, "improving" / "worsening" depends on direction.
# Returning towards/away from the *danger* direction is what matters.

# danger_direction = "up" means HIGHER values are worse (e.g. Niño 3.4 anomaly: high = more El Niño)
# danger_direction = "down" means LOWER values are worse (e.g. IOD/DMI: negative compounds El Niño)
# noise_floor: smaller changes than this are reported as "stable" rather than "improving/worsening"

INDICATOR_TRENDS: dict[str, dict] = {
    "nino34_anom":      {"danger_direction": "up",   "noise_floor": 0.05},
    "oni":              {"danger_direction": "up",   "noise_floor": 0.05},
    "dmi":              {"danger_direction": "down", "noise_floor": 0.05},
    "departure_pct":    {"danger_direction": "down", "noise_floor": 2.0},
    "area_weighted_pct":{"danger_direction": "down", "noise_floor": 2.0},
    "median_departure_pct": {"danger_direction": "down", "noise_floor": 2.0},
}


def classify_trend(latest: float, previous: Optional[float], danger_direction: str, noise_floor: float) -> dict:
    """Compare latest reading to the previous one. Returns:
        delta: latest - previous  (None if previous is None)
        direction: 'improving' / 'worsening' / 'stable' / 'unknown'
        arrow: short unicode marker for UI
        color: hex colour (green/red/grey)
    'improving' = moving away from the danger direction.
    """
    if previous is None:
        return {"delta": None, "direction": "unknown", "arrow": "•", "color": "#94a3b8"}
    delta = latest - previous
    if abs(delta) < noise_floor:
        return {"delta": delta, "direction": "stable", "arrow": "→", "color": "#94a3b8"}
    moving_up = delta > 0
    worsening = (moving_up and danger_direction == "up") or ((not moving_up) and danger_direction == "down")
    if worsening:
        return {"delta": delta, "direction": "worsening", "arrow": "↓" if danger_direction == "down" else "↑", "color": "#ef4444"}
    return {"delta": delta, "direction": "improving", "arrow": "↑" if danger_direction == "down" else "↓", "color": "#22c55e"}


def trend_for(reading: Optional[dict], value_col: str) -> Optional[dict]:
    """Convenience: take a `latest_reading()` dict and return trend classification.
    Returns None if reading is None or value_col has no trend config.
    """
    if reading is None:
        return None
    cfg = INDICATOR_TRENDS.get(value_col)
    if cfg is None:
        return None
    return classify_trend(
        latest=reading["value"],
        previous=reading.get("prev_value"),
        danger_direction=cfg["danger_direction"],
        noise_floor=cfg["noise_floor"],
    )
