@echo off
rem Daily local task: draft today's sequences with Claude, then the optimizer (kill-switch check, and a
rem weekly challenger angle). Both need your Claude login, so they run here, not on GitHub.
rem Register it once (8:00 am daily):  schtasks /Create /SC DAILY /ST 08:00 /TN "Outreach daily write" /TR "\"%~f0\""
cd /d "%~dp0"
.venv\Scripts\python -m pipeline write >> cache\daily_write.log 2>&1
.venv\Scripts\python -m pipeline optimize >> cache\daily_write.log 2>&1
