@echo off
rem Every 15 minutes on your main PC (it needs your Claude login): read new replies and inquiries,
rem build mockups for the warm ones, and put reply drafts in your Gmail Drafts. Nothing is ever sent.
rem Register it once:  schtasks /Create /SC MINUTE /MO 15 /TN "Outreach inbound" /TR "\"%~f0\""
cd /d "%~dp0"
.venv\Scripts\python -m pipeline inbound >> cache\inbound.log 2>&1
