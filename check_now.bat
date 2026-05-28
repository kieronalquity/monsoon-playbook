@echo off
REM Double-click this to run a one-off check of all indicators.
REM Prints the current state to the window. Sends email if SMTP creds are
REM set as environment variables; otherwise just prints.
cd /d "%~dp0"
python monitor.py --dry-run --force
echo.
echo --- Done. Press any key to close. ---
pause >nul
