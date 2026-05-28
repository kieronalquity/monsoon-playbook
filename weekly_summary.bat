@echo off
REM Run by Windows Task Scheduler once a week (e.g. Friday afternoon, or Sunday).
REM Reads the change log from the past 7 days and pops a Windows toast.
REM If nothing changed, the toast still fires — saying "no changes this week".
cd /d "%~dp0"
python monitor.py --weekly
