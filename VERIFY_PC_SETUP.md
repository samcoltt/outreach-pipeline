# Setting up the always-on verification PC

This PC checks email addresses around the clock with Reacher, a free email checker that runs in Docker. It saves every result to Supabase, so the dashboard on your main PC shows who is verified as soon as each check finishes. You turn verification on and off, and ask for a batch ("Verify now"), from the dashboard's **Overview** page on your main PC. You never need to touch this PC once it's set up.

Set aside about an hour. Most of it is waiting for downloads.

## What you need

- Windows 10, version **22H2**. To check, press Win+R, type `winver`, and press Enter.
- Plugged into ethernet and wall power, and left on.
- About 30 GB of free disk space.
- An admin account on the PC.
- From your main PC: the `.env` file in the Outreach pipeline folder. Copy it on a USB stick or through your password manager. **Don't email it, and don't put it in GitHub.** It holds the database key.

## Part 1: Check port 25 first (5 minutes)

Reacher only works if this network lets the PC talk to mail servers on port 25. Many home internet providers block it. Check before installing anything.

1. Open the Start menu, type **PowerShell**, and open it.
2. Paste this and press Enter:

   ```
   Test-NetConnection gmail-smtp-in.l.google.com -Port 25
   ```

3. Look at the last line.
   - `TcpTestSucceeded : True`: good, carry on.
   - `TcpTestSucceeded : False`: **stop here.** This network blocks port 25, so Reacher can't check emails from it. Tell Claude, and pick another location or keep verifying on the main PC.

## Part 2: Install the software (about 30 minutes)

Install these four programs. Accept the default options unless a step says otherwise.

1. **Turn on virtualization** (Docker needs it). Open Task Manager (Ctrl+Shift+Esc), click the **Performance** tab, then **CPU**. If it says `Virtualization: Enabled`, skip to step 2. If it says `Disabled`, restart the PC, enter the BIOS (usually F2, F10 or Del right after power-on), find the setting called *Intel VT-x*, *Intel Virtualization Technology* or *SVM Mode*, turn it on, then save and restart.
2. **Python 3.11**: https://www.python.org/downloads/release/python-3119/ . Scroll down to "Windows installer (64-bit)". On the installer's first screen, **tick "Add python.exe to PATH"**, then click Install Now.
3. **Git**: https://git-scm.com/download/win . Use the 64-bit installer with all the defaults.
4. **Docker Desktop**: https://www.docker.com/products/docker-desktop/ . When it asks, keep **"Use WSL 2"** ticked. It may restart the PC and install WSL. If a window opens that says it's **installing Ubuntu**, you can close it; Docker doesn't need Ubuntu.
   - Open Docker Desktop. Skip the sign-in (it isn't needed) and wait until the bottom-left corner says **Engine running**.
   - Open **Settings (gear icon) > General** and tick **"Start Docker Desktop when you sign in to your computer"**. Click Apply.

## Part 3: Get the pipeline code and your .env (10 minutes)

1. Open PowerShell and paste these lines one at a time:

   ```
   cd $HOME\Documents
   git clone https://github.com/samcoltt/outreach-pipeline.git "Outreach pipeline"
   cd "Outreach pipeline"
   ```

   The repository is private, so a GitHub sign-in window will open. Sign in as **samcoltt**.

2. Copy the `.env` file from your main PC into this folder: `Documents\Outreach pipeline\.env`.
   - The file name is exactly `.env`, with nothing in front of the dot and no `.txt` at the end. In File Explorer, turn on **View > File name extensions** to check.

## Part 4: Run the setup script (10 to 15 minutes)

In the same PowerShell window (still in the `Outreach pipeline` folder), paste:

```
powershell -ExecutionPolicy Bypass -File .\setup_verify_pc.ps1
```

It goes through 9 steps and prints a green **OK** after each one. If it prints a red **STOPPED** line, fix what that line says and run the same command again. Steps that are already done get skipped.

What it does:

1. Checks port 25 again.
2. Checks that Python, Git and Docker are installed and Docker is running.
3. Checks that `.env` has the database keys.
4. Installs the Python packages.
5. Limits WSL crash files to one. (Once, a crash wrote a 232 GB file and filled the disk.)
6. Starts the Reacher container. Chrome checks are off (Chrome is what crashed), it restarts itself, its logs are capped, and it only listens on this PC.
7. Tests the database connection and one Reacher check on a made-up Gmail address, which should come back `invalid`. No real contacts are touched.
8. Turns off sleep and hibernate while the PC is plugged in.
9. Creates a Windows scheduled task, **Outreach verify worker**, that runs every 30 minutes.

## Part 5: Make it run with no one there (5 minutes)

Docker Desktop only runs while someone is signed in to Windows. Set the PC to sign in by itself, so everything comes back after a power cut or a Windows Update restart.

1. Press Win+R, type `netplwiz`, and press Enter.
2. Untick **"Users must enter a user name and password to use this computer"**, then click OK. Type the account password twice.
   - If that box isn't there, open **Settings > Accounts > Sign-in options** and turn off **"Require Windows Hello sign-in for Microsoft accounts"**. Then go back to `netplwiz`.
3. Open **Settings > Update & Security > Windows Update > Change active hours**, and set them to cover the day. Windows then restarts for updates at night, and the PC signs back in by itself.
4. Once it's running, you can lock the screen (Win+L). Locking is fine; signing out is not.

## Part 6: Check it works (5 minutes)

1. Restart the PC once. It should sign in by itself, and Docker Desktop should start.
2. Within about 30 minutes, open `Documents\Outreach pipeline\cache\verify_worker.log`. You should see a line starting with `====` and a run summary under it.
3. On your **main PC**, open the dashboard. The **Overview** page has a **Verification** section showing "Last verify:" with a recent time.
4. On the main PC, type `20` in the **Verify now** box and click it. Within 30 minutes, the count of verified contacts goes up by about 20.

## Using it from the main PC

All of this is on the dashboard's Overview page.

- **Turn verification off / on:** this stops or starts verification everywhere. If a run is in the middle of checking, it stops before the next address.
- **Verify now: N:** checks the next N unverified people from the top of the send queue on the next run (within 30 minutes). This ignores the daily cap, because you asked for N. The page shows how many are still waiting. Enter `0` to cancel.
- **Normal runs:** every 30 minutes, the PC keeps about 3 days of drafts verified, up to `max_verifications_per_day` (Settings).
- **Yahoo, AOL, AT&T and Hotmail/Outlook addresses** usually come back "unknown" from Reacher. When `reacher_fallback_millionverifier` is `true` (Settings), MillionVerifier checks those for about 1 credit each.
- **Safety stops** show as red alerts on the Overview:
  - "Reacher isn't running" or "stopped responding": Docker is down on this PC. Restart the PC, or open Docker Desktop.
  - "Circuit breaker": 5 unknown or unanswered checks in a row from normal mail servers. Mail servers may be pushing back on this IP. Leave it alone for a day.

**Only this PC should verify.** The main PC's `daily_write.bat` no longer runs verify. Don't run `python -m pipeline verify` on the main PC while this PC is set up. (If a run on another computer started in the last 2 hours and hasn't finished, a new run skips itself, but don't rely on that.)

## Stats every 15 minutes

This PC also pulls sends, replies, bounces and opt-outs from Instantly and checks the kill switch. It doesn't turn verification on. Set it up once:

1. Open the Start menu, type **PowerShell**, right-click it and choose **Run as administrator**.
2. Paste:

```
cd "$HOME\Documents\Outreach pipeline"
git pull
powershell -ExecutionPolicy Bypass -File .\setup_stats_pc.ps1
```

3. To let the main PC turn this one on, restart into the BIOS, turn on **Wake on LAN** (some call it "Power on by PCI-E") and set **Restore on AC power loss** to **On**. Waking only works while both PCs are on the same home network.

After this, the PC downloads new code from GitHub (`main`) before every stats run.

## Updating the code later

When Claude changes the pipeline on the main PC and pushes it to GitHub, update this PC from PowerShell:

```
cd "$HOME\Documents\Outreach pipeline"
git pull
.venv\Scripts\python -m pip install -r requirements.txt
```

## If something goes wrong

| What you see | What to do |
|---|---|
| Overview says "Reacher isn't running" | Open Docker Desktop on this PC. If it won't start, restart the PC. |
| Docker says the disk is full | Delete the folder `%TEMP%\wsl-crashes` (press Win+R and paste that). Then restart Docker. |
| Nothing in `cache\verify_worker.log` for over an hour | Open Task Scheduler, find **Outreach verify worker**, and check "Last Run Result". Right-click it and choose **Run** to start it by hand. |
| A run stuck on "running" for hours | The internet dropped mid-run. The next run picks up after 2 hours, and checks done before the drop are saved. |
| Want to stop everything on this PC | Use **Turn verification off** on the dashboard. To remove the task too, open Task Scheduler and delete **Outreach verify worker**. |
