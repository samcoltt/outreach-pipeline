# One-time setup on the always-on PC: stats every 15 minutes, self-updating code, and wake-on-LAN.
# Run in PowerShell opened with "Run as administrator" (steps are in VERIFY_PC_SETUP.md, "Stats every 15 minutes").
# Safe to run again. It doesn't touch verification: that stays off until verify_enabled is turned on.

$repo = $PSScriptRoot
Set-Location $repo
$python = "$repo\.venv\Scripts\python.exe"

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host "STOPPED: $text" -ForegroundColor Red; exit 1 }
function Ok($text)   { Write-Host "OK: $text" -ForegroundColor Green }
function Warn($text) { Write-Host "NOTE: $text" -ForegroundColor Yellow }

$me = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { Fail "open PowerShell with 'Run as administrator', then run this again." }

Step "1. Keys and code"
if (-not (Test-Path $python)) { Fail "the pipeline isn't installed here. Run setup_verify_pc.ps1 first." }
foreach ($k in "SUPABASE_URL", "SUPABASE_SERVICE_KEY", "INSTANTLY_API_KEY") {
    if (-not (Test-Path "$repo\.env") -or -not (Select-String -Path "$repo\.env" -Pattern "^$k=.+" -Quiet)) { Fail "$k is missing from $repo\.env. Copy .env from the main PC again." }
}
$branch = git rev-parse --abbrev-ref HEAD
if ($branch -ne "main") { Fail "this copy is on branch '$branch', not main. Tell Claude." }
& $python -m pip install --quiet -r requirements.txt
if ($LASTEXITCODE -ne 0) { Fail "pip install failed (see the error above)" }
Ok "keys are there, code is on main, packages installed"

Step "2. One stats run now"
& $python -m pipeline stats
if ($LASTEXITCODE -ne 0) { Fail "the stats run failed (see the error above)" }
Ok "stats works on this PC"

Step "3. Scheduled task: stats_worker.bat every 15 minutes, no window"
$action   = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "`"$repo\run_hidden.vbs`" `"$repo\stats_worker.bat`"" -WorkingDirectory $repo
$trigger  = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 15)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
try { Register-ScheduledTask -TaskName "Outreach stats" -Action $action -Trigger $trigger -Settings $settings -Force -ErrorAction Stop | Out-Null }
catch { Fail "couldn't create the scheduled task: $_" }
Ok "task 'Outreach stats' runs every 15 minutes (log: cache\stats_worker.log)"

Step "4. Wake-on-LAN (so the main PC can turn this one on over the home network)"
# Windows "fast startup" leaves the network card off after a shutdown, which blocks wake-up.
Set-ItemProperty "HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power" -Name HiberbootEnabled -Value 0 -Type DWord
$nic = Get-NetAdapter -Physical | Where-Object { $_.Status -eq "Up" -and $_.PhysicalMediaType -eq "802.3" } | Select-Object -First 1
if (-not $nic) { Warn "no ethernet connection found, so wake-on-LAN isn't set up. Plug in ethernet and run this again." }
else {
    try { Set-NetAdapterPowerManagement -Name $nic.Name -WakeOnMagicPacket Enabled -ErrorAction Stop; Ok "Windows will allow wake-up on '$($nic.Name)'" }
    catch { Warn "this network card didn't accept the wake-up setting: $_" }
    # The main PC needs this address to send the wake-up signal.
    & $python -c "import sys; from pipeline import db; db.set_setting('stats_pc_mac', sys.argv[1])" $nic.MacAddress
    if ($LASTEXITCODE -eq 0) { Ok "saved this PC's network address ($($nic.MacAddress)) for the main PC" } else { Warn "couldn't save $($nic.MacAddress); send it to Claude" }
}

Write-Host "`nDone. Last part by hand, in the BIOS: turn on 'Wake on LAN' (or 'Power on by PCI-E') and set 'Restore on AC power loss' to 'On'." -ForegroundColor Green
