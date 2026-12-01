@echo off
rem Daily local task: read public-record emails (handwritten ballot applications), draft today's sequences with Claude, then the optimizer (kill-switch check, and a
rem weekly challenger angle), then learn (playbook rollback check, and a weekly playbook update). These need your Claude login, so they run here, not on GitHub.
rem Verification is NOT here: the always-on PC runs it every 30 minutes (verify_worker.bat). Two computers must never verify at once.
rem Register it once (8:00 am daily):  schtasks /Create /SC DAILY /ST 08:00 /TN "Outreach daily write" /TR "\"%~f0\""
cd /d "%~dp0"
.venv\Scripts\python -m pipeline records >> cache\daily_write.log 2>&1
.venv\Scripts\python -m pipeline write >> cache\daily_write.log 2>&1
.venv\Scripts\python -m pipeline optimize >> cache\daily_write.log 2>&1
.venv\Scripts\python -m pipeline learn >> cache\daily_write.log 2>&1
