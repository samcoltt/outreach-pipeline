# One-time setup for the always-on verification PC. See VERIFY_PC_SETUP.md first.
# Run from the repo folder in PowerShell:   powershell -ExecutionPolicy Bypass -File .\setup_verify_pc.ps1
# Safe to run again: each step checks what's already done.

$repo = $PSScriptRoot
Set-Location $repo

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host "STOPPED: $text" -ForegroundColor Red; exit 1 }
function Ok($text)   { Write-Host "OK: $text" -ForegroundColor Green }

Step "1. Port 25 (Reacher can't work without it)"
$t = Test-NetConnection gmail-smtp-in.l.google.com -Port 25 -WarningAction SilentlyContinue
if (-not $t.TcpTestSucceeded) { Fail "This network blocks outbound port 25. Reacher won't work here. Don't continue; tell Claude." }
Ok "port 25 is open"

Step "2. Python, Git, Docker"
$pyver = $null
$py = (Get-Command py -ErrorAction SilentlyContinue)
if ($py) { $pyver = & py -3.11 --version 2>$null }
if (-not $pyver) { Fail "Python 3.11 not found. Install it (VERIFY_PC_SETUP.md, part 2), then run this again." }
Ok $pyver
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Fail "Git not found. Install it, then run this again." }
Ok "git found"
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Fail "Docker not found. Install Docker Desktop, then run this again." }
docker info --format "{{.ServerVersion}}" 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { Fail "Docker Desktop isn't running. Open it, wait for 'Engine running', then run this again." }
Ok "Docker is running"

Step "3. .env file"
if (-not (Test-Path "$repo\.env")) { Fail ".env is missing. Copy it from the main PC into $repo (VERIFY_PC_SETUP.md, part 3)." }
foreach ($k in "SUPABASE_URL", "SUPABASE_SERVICE_KEY") {
    if (-not (Select-String -Path "$repo\.env" -Pattern "^$k=.+" -Quiet)) { Fail "$k is empty in .env" }
}
Ok ".env has the Supabase keys"

Step "4. Python packages (a few minutes the first time)"
if (-not (Test-Path "$repo\.venv\Scripts\python.exe")) { & py -3.11 -m venv .venv }
& "$repo\.venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
& "$repo\.venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt
if ($LASTEXITCODE -ne 0) { Fail "pip install failed (see the error above)" }
Ok "packages installed"

Step "5. WSL crash-dump cap (a crash once wrote a 232 GB file)"
$wslconfig = "$env:USERPROFILE\.wslconfig"
if (-not (Test-Path $wslconfig) -or -not (Select-String -Path $wslconfig -Pattern "maxCrashDumpCount" -Quiet)) {
    Add-Content -Path $wslconfig -Encoding ascii -Value "[wsl2]`r`nmaxCrashDumpCount=1"
}
Ok "$wslconfig keeps at most 1 crash dump (takes effect after a restart)"

Step "6. Reacher container (Chrome checks off, restarts itself, logs capped)"
$exists = docker ps -a --filter "name=^reacher$" --format "{{.Names}}"
if (-not $exists) {
    docker run -d --name reacher --restart unless-stopped -p 127.0.0.1:8080:8080 `
        --log-opt max-size=10m --log-opt max-file=3 `
        -e RUST_LOG=reacher=info -e RCH__HTTP_HOST=0.0.0.0 -e RCH__WORKER__ENABLE=false `
        -e RCH__OVERRIDES__YAHOO__TYPE=smtp -e RCH__OVERRIDES__HOTMAILB2C__TYPE=smtp `
        reacherhq/backend:latest | Out-Null
    if ($LASTEXITCODE -ne 0) { Fail "couldn't start the Reacher container (see the error above)" }
} else { docker start reacher | Out-Null }
$up = $false
for ($i = 0; $i -lt 30; $i++) {
    try { Invoke-RestMethod http://127.0.0.1:8080/version -TimeoutSec 3 | Out-Null; $up = $true; break } catch { Start-Sleep 5 }
}
if (-not $up) { Fail "Reacher didn't answer at http://127.0.0.1:8080/version" }
Ok "Reacher is answering"

Step "7. Test: database connection and one Reacher check (a made-up address, no contacts touched)"
& "$repo\.venv\Scripts\python.exe" -c "from pipeline import db, verify; print('verify_enabled =', db.get_setting('verify_enabled')); r = verify.ReacherVerifier().check('xq7zz81test@gmail.com'); print('made-up Gmail ->', r); raise SystemExit(0 if r == 'invalid' else 1)"
if ($LASTEXITCODE -ne 0) { Fail "the test didn't give 'invalid' for the made-up address. Tell Claude what it printed." }
Ok "database and Reacher both work"

Step "8. Never sleep while plugged in"
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
Ok "sleep and hibernate are off on AC power"

Step "9. Scheduled task: verify_worker.bat every 30 minutes"
$action   = New-ScheduledTaskAction -Execute "$repo\verify_worker.bat" -WorkingDirectory $repo
$trigger  = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 30)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 12)
try { Register-ScheduledTask -TaskName "Outreach verify worker" -Action $action -Trigger $trigger -Settings $settings -Force -ErrorAction Stop | Out-Null }
catch { Fail "couldn't create the scheduled task: $_" }
Ok "task 'Outreach verify worker' runs every 30 minutes (log: cache\verify_worker.log)"

Write-Host "`nAll set. Finish parts 5 and 6 of VERIFY_PC_SETUP.md (auto sign-in, Docker at sign-in)." -ForegroundColor Green
