@echo off
REM Run by Windows Task Scheduler once a day.
REM Silently pulls fresh data and pops a Windows toast notification ONLY if any
REM indicator changed severity or worsened within concern/alarm. Otherwise no popup.
REM Also writes any changes to data\changes_log.jsonl for the weekly summary to read.
cd /d "%~dp0"
python monitor.py
