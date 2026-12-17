@echo off
rem Always-on PC only. Every 15 minutes: get the newest code from GitHub, then pull stats from Instantly
rem (sends, replies, bounces, opt-outs) and check the kill switch. Never verifies, pushes or writes email.
rem setup_stats_pc.ps1 registers it. New Python packages still need a pip install by hand.
cd /d "%~dp0"
if not exist cache mkdir cache
set GIT_TERMINAL_PROMPT=0
set GCM_INTERACTIVE=never
echo ==== %date% %time% >> cache\stats_worker.log
rem One line on purpose: git pull may replace this file, and cmd reads a .bat as it goes.
(git pull --ff-only -q & .venv\Scripts\python -m pipeline stats) >> cache\stats_worker.log 2>&1 & exit /b
