@echo off
REM Double-click this to launch the Monsoon dashboard in your browser.
REM It will stay running in this window — close the window to stop.
cd /d "%~dp0"
echo Starting Monsoon Playbook dashboard...
echo It will open in your browser shortly. Leave this window open while you use it.
echo Close this window when you're done.
echo.
python -m streamlit run app.py
pause
