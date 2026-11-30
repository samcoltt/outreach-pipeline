@echo off
rem Always-on PC only. Task Scheduler runs this every 30 minutes (setup_verify_pc.ps1 registers it).
rem It does nothing while verify_enabled is off (Overview button), handles "Verify now", then the normal run.
rem Windows won't start a second copy while one is still running.
cd /d "%~dp0"
if not exist cache mkdir cache
echo ==== %date% %time% >> cache\verify_worker.log
.venv\Scripts\python -m pipeline verify >> cache\verify_worker.log 2>&1
