"""
Monsoon Playbook — daily threshold monitor.

Fetches the live indicators (Niño 3.4 weekly SST, ONI, DMI), evaluates each
against concern/alarm thresholds, compares to previous state, and emails on
state change. Designed to run on cron (GitHub Actions).

Usage:
    python monitor.py              # normal: fetch, eval, email on change
    python monitor.py --dry-run    # fetch, eval, print — never send email
    python monitor.py --force      # email even when state unchanged
"""

from __future__ import annotations

import argparse
import json
import os
import smtplib
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Callable, Optional

import pandas as pd

# Force UTF-8 on Windows consoles so emoji prints don't crash.
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

import fetchers

DATA_DIR = Path(__file__).parent / "data"
STATE_PATH = DATA_DIR / "alert_state.json"
SNAPSHOTS_DIR = DATA_DIR / "snapshots"
CHANGES_LOG_PATH = DATA_DIR / "changes_log.jsonl"

# Severity ordering for escalation comparison.
SEVERITY_RANK = {"ok": 0, "bullish": 0, "concern": 1, "alarm": 2}


@dataclass
class Check:
    """A single threshold check evaluated against the latest reading."""
    key: str                          # stable id used in state file
    label: str                        # human-readable
    source: str                       # where it came from
    fetch: Callable                   # zero-arg fetcher → DataFrame|None
    value_col: str                    # column name in the DataFrame
    unit: str                         # display suffix (°C, %, etc.)
    evaluate: Callable[[float, datetime], tuple[str, str]]
    # evaluate(value, reading_date) → (severity, message)


# ── Threshold logic ──────────────────────────────────────────────────────────

def eval_nino34_weekly(val: float, dt: datetime) -> tuple[str, str]:
    """Niño 3.4 weekly anomaly — leading El Niño indicator."""
    month = dt.month
    if val >= 1.5:
        return "alarm", f"Niño 3.4 anomaly {val:+.2f}°C — strong El Niño territory (1997/2015 analog risk)."
    if val >= 1.2 and month >= 5:
        return "concern", f"Niño 3.4 anomaly {val:+.2f}°C in {dt:%b} — El Niño strengthening into monsoon."
    if val >= 0.5:
        return "concern", f"Niño 3.4 anomaly {val:+.2f}°C — moderate El Niño."
    return "ok", f"Niño 3.4 anomaly {val:+.2f}°C — within neutral range."


def eval_oni_monthly(val: float, dt: datetime) -> tuple[str, str]:
    """ONI — official El Niño definition (NOAA uses 3-month average)."""
    if val >= 1.5:
        return "alarm", f"ONI {val:+.2f}°C — strong El Niño classification."
    if val >= 1.0:
        return "concern", f"ONI {val:+.2f}°C — moderate-to-strong El Niño."
    if val >= 0.5:
        return "concern", f"ONI {val:+.2f}°C — official El Niño threshold breached."
    return "ok", f"ONI {val:+.2f}°C — neutral/weak."


def fetch_imd_country_weighted_df():
    """Adapter: area-weighted all-India departure as a small DataFrame with one
    row per available historical week. Approximates IMD's headline methodology
    (subdivisional values weighted by subdivision area). Includes history so
    trend detection (latest vs prev week) works."""
    df = fetchers.fetch_imd_subdiv_cumulative()
    if df is None or df.empty:
        return None
    rows = []
    for d in sorted(df["date"].unique()):
        slice_ = df[df["date"] == d]
        val = fetchers._area_weighted_avg(slice_)
        if val is not None:
            rows.append({"date": d, "area_weighted_pct": val})
    return pd.DataFrame(rows) if rows else None


def eval_imd_country_weighted(val: float, dt: datetime) -> tuple[str, str]:
    """All-India area-weighted cumulative departure — primary national signal.

    Matches the playbook framework: concern <= -10%, alarm <= -15%.
    Approximates IMD's headline (their exact weighting may vary slightly —
    cross-check against IMD daily bulletin during monsoon if precision matters).
    """
    if val <= -15:
        return "alarm", f"All-India cumulative departure {val:+.1f}% — alarm (framework: -15%)."
    if val <= -10:
        return "concern", f"All-India cumulative departure {val:+.1f}% — concern (framework: -10%)."
    if val >= 10:
        return "ok", f"All-India cumulative departure {val:+.1f}% — surplus."
    return "ok", f"All-India cumulative departure {val:+.1f}%."


def eval_dmi_weekly(val: float, dt: datetime) -> tuple[str, str]:
    """Weekly IOD (BOM DMI) — positive IOD offsets El Niño, negative compounds it."""
    month = dt.month
    if val <= -0.4:
        return "alarm", f"DMI {val:+.2f}°C — negative IOD confirmed. Compounds El Niño risk to monsoon."
    if val <= -0.2:
        return "concern", f"DMI {val:+.2f}°C — IOD trending negative. Watch closely; -0.4°C is alarm."
    if val >= 0.6 and month >= 7:
        return "bullish", f"DMI {val:+.2f}°C in {dt:%b} — strong positive IOD (1997-style offset)."
    if val < 0.2 and month in (6, 7, 8):
        return "concern", f"DMI {val:+.2f}°C in {dt:%b} — IOD not turning positive when needed."
    return "ok", f"DMI {val:+.2f}°C."


CHECKS: list[Check] = [
    Check("nino34_weekly", "Niño 3.4 Weekly SST", "NOAA CPC",
          fetchers.fetch_nino34_weekly, "nino34_anom", "°C", eval_nino34_weekly),
    Check("oni_monthly", "ONI (3-mo avg)", "NOAA CPC",
          fetchers.fetch_oni_monthly, "oni", "°C", eval_oni_monthly),
    Check("dmi_weekly", "IOD (Weekly DMI)", "BOM",
          fetchers.fetch_iod_weekly_bom, "dmi", "°C", eval_dmi_weekly),
    Check("imd_country_weighted", "India Cumulative Rainfall (area-weighted)", "IMD subdivisional PDF",
          fetch_imd_country_weighted_df, "area_weighted_pct", "%", eval_imd_country_weighted),
]


# ── State persistence ────────────────────────────────────────────────────────

def load_state() -> dict:
    try:
        with STATE_PATH.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with STATE_PATH.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def append_change_log(entry: dict) -> None:
    """Append-only log of every detected change. JSON-lines for easy parsing."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with CHANGES_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def read_change_log(since: datetime) -> list[dict]:
    """Return all logged changes with timestamp >= since."""
    if not CHANGES_LOG_PATH.exists():
        return []
    out = []
    with CHANGES_LOG_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                ts = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00"))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if ts >= since:
                    out.append(entry)
            except Exception:
                continue
    return out


def snapshot(check: Check, df) -> None:
    """Append the latest row of `df` to data/snapshots/{key}.csv, deduped on date.

    Builds our own timeseries so if NOAA/BOM change their file format mid-season
    we still have history. Idempotent — running monitor.py twice in a row won't
    create duplicate rows.
    """
    if df is None or df.empty or check.value_col not in df.columns:
        return
    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    path = SNAPSHOTS_DIR / f"{check.key}.csv"

    incoming = df[["date", check.value_col]].copy()
    incoming["date"] = incoming["date"].apply(
        lambda d: d.to_pydatetime() if hasattr(d, "to_pydatetime") else d
    )

    if path.exists():
        try:
            existing = pd.read_csv(path, parse_dates=["date"])
            combined = pd.concat([existing, incoming], ignore_index=True)
            combined = combined.drop_duplicates(subset=["date"], keep="last")
            combined = combined.sort_values("date").reset_index(drop=True)
        except Exception:
            combined = incoming.sort_values("date").reset_index(drop=True)
    else:
        combined = incoming.sort_values("date").reset_index(drop=True)

    combined.to_csv(path, index=False)


# ── Email ────────────────────────────────────────────────────────────────────

def send_email(subject: str, body: str) -> bool:
    """Send via Gmail SMTP. Requires SMTP_USER, SMTP_PASS, ALERT_TO env vars."""
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASS")
    to_addr = os.environ.get("ALERT_TO") or user
    if not (user and password and to_addr):
        print("[email] SMTP env vars not set — skipping send.", file=sys.stderr)
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = to_addr
    msg.set_content(body)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
            smtp.login(user, password)
            smtp.send_message(msg)
        return True
    except Exception as e:
        print(f"[email] send failed: {e}", file=sys.stderr)
        return False


def send_windows_toast(subject: str, body: str) -> bool:
    """Pop a native Windows 10/11 toast notification. No extra Python deps —
    uses PowerShell with the Windows Runtime ToastNotificationManager.

    Skipped if not running on Windows. Returns True on success.
    """
    if sys.platform != "win32":
        return False
    import subprocess
    # Truncate body to keep toast readable.
    body_short = body if len(body) < 300 else body[:297] + "…"
    # Escape single quotes for PowerShell single-quoted strings.
    title_ps = subject.replace("'", "''")
    body_ps = body_short.replace("'", "''")
    ps_script = f"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom.XmlDocument,ContentType=WindowsRuntime] | Out-Null
$xml = @'
<toast><visual><binding template="ToastGeneric"><text>{title_ps}</text><text>{body_ps}</text></binding></visual></toast>
'@
$doc = New-Object Windows.Data.Xml.Dom.XmlDocument
$doc.LoadXml($xml)
$toast = [Windows.UI.Notifications.ToastNotification]::new($doc)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('MonsoonPlaybook').Show($toast)
"""
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            capture_output=True, timeout=15, check=False,
        )
        return r.returncode == 0
    except Exception as e:
        print(f"[toast] failed: {e}", file=sys.stderr)
        return False


def send_telegram(subject: str, body: str) -> bool:
    """Optional second channel — Telegram bot. Requires TELEGRAM_BOT_TOKEN and
    TELEGRAM_CHAT_ID env vars. Silently skipped if either is missing, so existing
    email-only setups are unaffected.

    Setup: message @BotFather on Telegram → /newbot → save the token. Then start
    a chat with the new bot and visit
    https://api.telegram.org/bot<TOKEN>/getUpdates to find your chat_id.
    """
    import requests
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not (token and chat_id):
        return False  # silent skip — telegram is opt-in
    # Telegram message limit is 4096 chars; truncate if needed.
    text = f"*{subject}*\n\n```\n{body[:3800]}\n```"
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"},
            timeout=20,
        )
        r.raise_for_status()
        return True
    except Exception as e:
        print(f"[telegram] send failed: {e}", file=sys.stderr)
        return False


# ── Evaluation pipeline ──────────────────────────────────────────────────────

SEVERITY_EMOJI = {"ok": "✅", "bullish": "🟢", "concern": "🟡", "alarm": "🔴"}


def format_alert_line(check: Check, severity: str, message: str, reading_date: datetime) -> str:
    emoji = SEVERITY_EMOJI.get(severity, "•")
    return f"{emoji} [{severity.upper()}] {check.label} ({reading_date:%Y-%m-%d}) — {message}"


def run_weekly_summary(dry_run: bool = False) -> int:
    """Read the changes log from the past 7 days and emit a summary."""
    since = datetime.now(timezone.utc) - timedelta(days=7)
    changes = read_change_log(since)

    # Also pull current state to include "where we are now"
    state = load_state()
    now_lines = []
    for key, info in state.items():
        if not isinstance(info, dict) or "severity" not in info:
            continue
        sev = info.get("severity", "ok")
        msg = info.get("message", "")
        rd = info.get("reading_date", "")[:10]
        now_lines.append(f"{SEVERITY_EMOJI.get(sev, '•')} [{sev.upper()}] {key} ({rd}) — {msg}")

    if not changes:
        subject = "[MONSOON 📅 WEEKLY] No changes — all indicators stable"
        body = (
            f"No threshold crossings or worsening moves in the past 7 days "
            f"({since.strftime('%Y-%m-%d')} → today).\n\n"
            f"Current state:\n" + "\n".join(now_lines)
        )
    else:
        # Group by check_key for readability
        grouped: dict[str, list[dict]] = {}
        for c in changes:
            grouped.setdefault(c.get("check_key", "?"), []).append(c)

        lines = []
        for key in sorted(grouped):
            lines.append(f"\n=== {key} ===")
            for c in grouped[key]:
                ts_short = c.get("timestamp", "")[:10]
                lines.append(f"  {ts_short}  [{c.get('type','change')}]  {c.get('summary','')}")

        subject = f"[MONSOON 📅 WEEKLY] {len(changes)} change(s) across {len(grouped)} indicator(s)"
        body = (
            f"Summary of changes in the past 7 days "
            f"({since.strftime('%Y-%m-%d')} → today):\n"
            + "\n".join(lines)
            + "\n\nCurrent state:\n" + "\n".join(now_lines)
        )

    print(f"Subject: {subject}\n\n{body}")
    if dry_run:
        print("\n[weekly] dry-run — not sending.")
        return 0

    sent_email = send_email(subject, body)
    sent_telegram = send_telegram(subject, body)
    sent_toast = send_windows_toast(subject, body)
    if sent_email: print("[email] sent.")
    if sent_telegram: print("[telegram] sent.")
    if sent_toast: print("[toast] sent.")
    return 0 if (sent_email or sent_telegram or sent_toast) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="never send notifications")
    parser.add_argument("--force", action="store_true", help="send even if state unchanged")
    parser.add_argument("--weekly", action="store_true",
                        help="weekly summary mode: read past 7 days of logged changes and notify")
    args = parser.parse_args(argv)

    if args.weekly:
        return run_weekly_summary(dry_run=args.dry_run)

    prev_state = load_state()
    new_state: dict = {}
    changed_lines: list[str] = []
    all_lines: list[str] = []
    run_ts = datetime.now(timezone.utc).isoformat(timespec="seconds")

    for check in CHECKS:
        df = check.fetch()
        snapshot(check, df)
        latest = fetchers.latest_reading(df, check.value_col)
        if latest is None:
            print(f"[fetch] {check.key}: FAILED")
            new_state[check.key] = prev_state.get(check.key, {"severity": "unknown"})
            all_lines.append(f"⚠️  [FETCH FAILED] {check.label} ({check.source})")
            continue

        severity, message = check.evaluate(latest["value"], latest["date"])
        trend = fetchers.trend_for(latest, check.value_col)

        # Append trend annotation to message
        trend_suffix = ""
        if trend and trend["delta"] is not None:
            if trend["direction"] == "worsening":
                trend_suffix = f"  ↘️ WORSENING ({trend['delta']:+.2f}{check.unit} vs prev)"
            elif trend["direction"] == "improving":
                trend_suffix = f"  ↗️ improving ({trend['delta']:+.2f}{check.unit} vs prev)"
            elif trend["direction"] == "stable":
                trend_suffix = f"  → stable ({trend['delta']:+.2f}{check.unit} vs prev)"

        line = format_alert_line(check, severity, message + trend_suffix, latest["date"])
        all_lines.append(line)
        print(f"[check] {line}")

        prev_severity = prev_state.get(check.key, {}).get("severity", "ok")
        prev_rank = SEVERITY_RANK.get(prev_severity, 0)
        new_rank = SEVERITY_RANK.get(severity, 0)

        if severity != prev_severity:
            direction = "ESCALATED" if new_rank > prev_rank else ("CLEARED" if new_rank == 0 else "CHANGED")
            change_label = f"[{direction}] {line}  (was: {prev_severity})"
            changed_lines.append(change_label)
            append_change_log({
                "timestamp": run_ts,
                "check_key": check.key,
                "type": direction,
                "from_severity": prev_severity,
                "to_severity": severity,
                "value": latest["value"],
                "summary": f"{prev_severity} → {severity}: {message}",
            })
        elif trend and trend["direction"] == "worsening" and severity in ("concern", "alarm"):
            # Even without a severity boundary crossing, a *worsening* reading
            # inside concern/alarm is news.
            change_label = f"[WORSENING WITHIN {severity.upper()}] {line}"
            changed_lines.append(change_label)
            append_change_log({
                "timestamp": run_ts,
                "check_key": check.key,
                "type": f"WORSENING_WITHIN_{severity.upper()}",
                "from_severity": prev_severity,
                "to_severity": severity,
                "value": latest["value"],
                "delta": (trend.get("delta") if trend else None),
                "summary": f"worsening within {severity}: {message}",
            })

        new_state[check.key] = {
            "severity": severity,
            "value": latest["value"],
            "prev_value": latest.get("prev_value"),
            "trend": (trend["direction"] if trend else "unknown"),
            "delta": (trend["delta"] if trend else None),
            "reading_date": latest["date"].isoformat(),
            "last_evaluated": run_ts,
            "message": message,
        }

    save_state(new_state)

    should_send = bool(changed_lines) or args.force
    if not should_send:
        print("[email] no state changes — nothing to send.")
        return 0

    top_severity = max(
        (s["severity"] for s in new_state.values() if "severity" in s and s["severity"] != "unknown"),
        key=lambda s: SEVERITY_RANK.get(s, 0),
        default="ok",
    )
    subject_tag = SEVERITY_EMOJI.get(top_severity, "")
    if changed_lines:
        subject = f"[MONSOON {subject_tag} {top_severity.upper()}] {len(changed_lines)} indicator change(s)"
    else:
        subject = f"[MONSOON {subject_tag} {top_severity.upper()}] forced status report"

    body = "Changes:\n" + "\n".join(changed_lines) + "\n\nAll indicators:\n" + "\n".join(all_lines)
    body += f"\n\n— monitor.py at {run_ts}"

    if args.dry_run:
        print("\n--- DRY RUN — would send ---")
        print(f"Subject: {subject}\n\n{body}")
        return 0

    sent_email = send_email(subject, body)
    sent_telegram = send_telegram(subject, body)  # silently skips unless configured
    sent_toast = send_windows_toast(subject, body)  # silently skips off-Windows

    if sent_email:
        print("[email] sent.")
    if sent_telegram:
        print("[telegram] sent.")
    if sent_toast:
        print("[toast] sent.")
    # Success if at least one channel succeeded.
    return 0 if (sent_email or sent_telegram or sent_toast) else 1


if __name__ == "__main__":
    sys.exit(main())
