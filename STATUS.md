# Status

Newest entry first. Updated at the end of every session.

## 2026-12-18: inbox ramp to full capacity (30 a day each) by Jan 12

**Built or changed**
- `instantly.ramp()` rides on every stats run, once a weekday. From `ramp_start` (set by the Jan 5 resume), each inbox goes 10, 10, 15, 20, 25, then 30 a day: full on Tue Jan 12, 240 a day across 8 inboxes.
- Safety: no step up while the kill switch is on, Instantly is off, or 7-day bounces are over 1.5%. An inbox that isn't active, has warmup off, a warmup score under 90, or under 90% of warmup mail landing in the inbox drops back to 10 and climbs again once healthy. Each step is a "ramp" run under Job health.
- Push now checks the Instantly plan's upload room and stops cleanly at the limit (a failed push run = an Overview alert).
- `daily_draft_limit` 25 -> 80 (about 240 a day / 3 emails each); `max_verifications_per_day` 100 -> 150.

**Open**
- Instantly Growth allows 1,000 uploaded people ever (850 left; deleting doesn't free any) and 5,000 emails a month. At full speed the 850 last about 11 sending days (around Jan 20). Then only follow-ups go out until Sam upgrades (Hypergrowth: 25,000 people, 100,000 emails). Sam's call: paid.
- Full speed still needs the always-on PC verifying from about Jan 2: the writer's 80 a day are all over 30 days old and wait for a re-check.

## 2026-12-17: stats every 15 minutes on the always-on PC (built, not installed yet)

**Built or changed**
- Why stats lagged every morning: the 8:00 am CT pull came before the first Eastern sends (about 8:15), and GitHub starts scheduled jobs hours late.
- `stats_worker.bat` + `setup_stats_pc.ps1`: the always-on PC updates its own code, then pulls stats and checks the kill switch every 15 minutes. GitHub's runs stay as a backup. Moving the morning one to 10:10 am CT is edited locally but not pushed: the gh login needs the `workflow` permission.
- The setup also turns on wake-on-LAN in Windows and saves that PC's network address (`stats_pc_mac`).

**Decisions**
- Sam: stats runs on the Docker PC. Verification stays off until January 2027.

**Open**
- That PC is powered off and no remote access or wake-up was ever set up on it. It needs one visit: VERIFY_PC_SETUP.md, "Stats every 15 minutes".
- Until then, this PC runs stats every 45 minutes with no window (task "Outreach stats", `pythonw -m pipeline stats`). Delete that task once the always-on PC has taken over.
- The "Outreach daily write" task could never start (unquoted path). Fixed, no window; first run Mon Jan 4, 8:00 am (Sam: early January).
- Before Jan 5: every ready contact was verified Nov 29 to Dec 1, so push holds them until the always-on PC is on and `verify_enabled` is true (about Jan 4).
- The 120 people already in Instantly but not emailed yet: new `python -m pipeline recheck` (MillionVerifier) runs Jan 4 at 7:00 am, and again before campaigns start on Jan 5. Invalid ones are removed; anyone it can't confirm leaves Instantly and is held. If it fails on Jan 5, campaigns don't start.
- MillionVerifier has 63 credits, fewer than that group needs. Without more, the rest are held until Reacher re-checks them.
- First bounce: 1 catch-all address (11 catch-all sends, 19 valid sends so far). The kill switch starts judging at 50 sends.

## 2026-12-16 (late): stats gap found and fixed; inbound-experiment merged into main

**Built or changed**
- Why the database was behind Instantly: GitHub's scheduled jobs run `main`, which only knew the two Central campaigns. All 10 Dec 16 sends came from the Eastern campaigns, so the 8 am and 5 pm stats pulls never looked there. A manual pull from this branch recorded all 10 (0 replies, bounces, unsubscribes).
- Merged `inbound-experiment` into `main`, so scheduled stats and push now cover every time-zone campaign.
- Tests no longer leave job runs in the live `runs` table (`tests/__init__.py` deletes them when a test exits). Removed 62 old fake push and stats runs from the job history.
- `test_optimizer` fixed: it now blanks every zone's campaign setting, and passes.

**Open**
- Confirm on GitHub: the next scheduled stats run should show the Eastern campaigns' sends.

## 2026-12-16: dashboard redesign

**Built or changed**
- New look across the dashboard: bigger type and numbers, roomier tables, page titles with their actions on the right, key numbers at the top of each page. The top bar wraps instead of scrolling, and Refresh is always visible. Sidebar badges show drafts to review and replies to send.
- Overview leads with sends (today, 7 days, this year, all time live from Instantly), replies, and inbox health per sending inbox (status, warmup, score, daily limit, inbox placement).
- Settings split into tabs (Switches, Sending, Campaigns, Writing, Experiment, Verification, Inbound, Sources, Office tiers).
- Speed: Overview went from 7.5s to about 0.5s (median 0.7s over 5 loads). Migration 018 adds count views, so it no longer reads 22k rows. Page switches use htmx boost. Angles reads in parallel.

## 2026-12-16: daily run fixed (Will County and Indiana)

**Built or changed**
- The daily run had failed every day since Dec 3 with no code change: one failed source fails the whole run, and two were failing.
- `will`: a file that comes back as something other than a PDF is skipped with a warning annotation; the source fails only if all four do. The four PDFs open fine in a browser, so the bad file is probably only served to GitHub's servers.
- `indiana`: returns nothing when the page links no candidate list, until Mar 1, 2027 (the 2027 list posts after the Feb 5 filing deadline). After that it still flags a layout change.
- Each failed source now shows as its own error annotation on the run page.
- actions/checkout v5 and actions/setup-python v6 (Node 20 is deprecated).

**Open problems**
- Not yet confirmed on GitHub: the next daily run will show it. Tests weren't run for this change.

## 2026-12-13: first send batch queued, holiday pause

**Built or changed**
- 125 more sequences written (0 flagged); all 150 approved and pushed to Instantly (102 + 48). All four campaigns started.
- `holiday_2026.py`: `december` = Dec 16-18 only (campaign end date 2026-12-19 set in Instantly), 5 inboxes at 10/day; the 3 slower-warming `samuel@` inboxes (studio, hq, co) are off the campaigns. `january` = all 8 inboxes at 10/day, end date cleared, start 2027-01-05, campaigns started. Windows task "Outreach resume Jan 5" runs it at 7:00 am Jan 5 (runs late if the PC is off).

**Decisions**
- Sam: `auto_approve` = true (drafts that pass the checks go straight out). `instantly_enabled` = true.
- No cold sends Dec 21 to Jan 4 (holiday reply slump); warmup stays on.

**Open**
- Inbound: task "Outreach inbound" runs every 15 min on this PC with no window (`wscript run_hidden.vbs inbound_worker.bat`; `conhost --headless` didn't run, S4U needs admin). Gmail connected 2026-12-14 (IMAP login, read and draft save tested). Cloudflare keys aren't in `.env` yet: mockup links are local only.
- ~150 sends is under every learning threshold (angles 150, arms 300, playbook 150); no decisions until January volume.
- The writer's auto-approve path doesn't skip `records.unsure` emails the way the dashboard's Approve all does.

## 2026-12-03: Instantly ready, first 25 drafts, Maryland + Florida officeholders

**Built or changed**
- Footer lives only in Instantly (`{{accountSignature}}` under each `{{bodyN}}`); drafts carry none. "No thanks" / "not interested" replies and Instantly's Not Interested label go to do_not_contact (only stop-type replies count as unsubscribes).
- One Instantly campaign per time zone (state picks it); Central = the original two, Eastern pair created. Pre-push guard: tracking off, plain text, stop on reply, weekdays 9-4 in the zone, footer in every step, never the airmailprimary inbox. Migration 017.
- `db/state_priority.csv` ranks every state for officeholder scraping (CLAUDE.md: take the top `todo`).
- Officeholders: **MD** 85 (2024 winners: Baltimore City, Hagerstown, Cumberland, boards of education); **FL** 39 (state offices only). Free checks run.
- First 25 drafts written (all passed checks), waiting on the Drafts page.

**Open**
- MD 2026 general winners (~354 local + legislators, emails in the SBE CSV) load on the first `python -m pipeline officeholders --state MD` after the results pages say Official (mid-December).
- FL local officials (~1,800 elected per cycle) have no emails in the state file; county sites: VoterFocus down for maintenance, Hillsborough and Pinellas block bots.
- 37 FL offices (legislators, state attorneys, special districts) need a tier on Settings.
- Pacific/Mountain Instantly campaigns not created (WA held; no Mountain contacts).

## 2026-11-30 (night): personal vs generic test, self-updating writer, inbound mockups + drafts

**Built or changed**
- `RESEARCH_cold_email.md`: researched baseline (expect 2 to 4% replies, about 1% positive). It became playbook v1 (`pipeline/writer/playbook_v1.md`): 50 to 80 word first emails, an interest question instead of a meeting ask, 2 to 5 word subjects.
- **Experiment** (`pipeline/experiment.py`): each new contact gets an arm, personal (written from their row) or generic (a pool of 3 shared versions per angle, only the first name changes), independent of the angle. Even split until each arm has `style_min_sends` (300) sends, then Thompson sampling with a 10% floor. Arm and playbook are stored on every email. `python -m pipeline experiment` prints the scoreboard; the Angles page shows it.
- **Learner** (`pipeline/learn.py`, in `daily_write.bat`): weekly, once the live playbook has 150 sends, Claude rewrites the playbook from the scoreboard, winning and silent emails, and real replies. It goes live by itself (`auto_learn`) and is rolled back by itself if there's a 90% chance it does worse. Playbooks that touch the rules (links, "no website", public money, fake Re:, urgency) are rejected automatically. `auto_approve_angles` lets Claude's challenger angles go live too. Drafts are still reviewed.
- **Inbound** (`pipeline/inbound.py`, `inbound_worker.bat` every 15 min): Instantly replies + Gmail (IMAP, app password, read-only) are sorted by Claude. Warm ones (interested, question, inquiry) log a positive reply, get a mockup site (`pipeline/mockup.py`) and a reply draft saved to Gmail Drafts; not-now gets a short draft; stop goes to do_not_contact. Nothing is sent. New **Inbox** page.
- Mockups: one-file interactive sites (sections, mobile menu, working-looking forms, English/Español switch), only the person's own facts, "Sample text" labels, checked for network access and invented claims, served sandboxed, noindex, unguessable links. Published to Cloudflare Pages (`preview.capitalwebdesigners.com`) when the keys are set.
- Migration 016. New tests: `tests/test_experiment.py`, `tests/test_inbound.py` (offline). The writer, learner and inbound flow were also run end to end on a fake database.

**To do before it runs**
- Run migration 016. Add `GMAIL_APP_PASSWORD` and the Cloudflare keys to `.env`, create the `cwd-previews` Pages project, register `inbound_worker.bat` (README: Inbound workflow setup).
- In Instantly: send window 7 to 10 am recipient time, weekdays; step delays 3 then 5 days.

**Decisions**
- Sam asked for automatic learning, so `auto_learn` and `auto_approve_angles` default to true. The fixed rules, the automated checks and the review queue stay.
- Warm replies are drafted from sam@capitalwebdesigners.com (cold mail still never sends from the main domain).

## 2026-11-30 (afternoon): verification moves to an always-on PC

**Built or changed**
- `python -m pipeline verify` now runs `verify.worker()`. It does nothing while `verify_enabled` is off, skips itself if another verify run started in the last 2 hours and hasn't finished, runs the free checks, then handles "Verify now" (`verify_now` = N: the top N unverified contacts in batches of 20, skipping the verify-ahead limit and the daily cap, counting down), then the normal run. Switching `verify_enabled` off stops a run before its next check. Migration 014.
- Overview: a **Turn verification on/off** button, a **Verify now: N** box, and the last verify run.
- `verify_worker.bat` (Task Scheduler, every 30 min) and `setup_verify_pc.ps1` (9 steps: port 25, tools, .env, packages, WSL dump cap, Reacher container, test, no sleep, scheduled task). The guide is `VERIFY_PC_SETUP.md`.
- `daily_write.bat` no longer verifies. Only the always-on PC should.
- Chrome off made Reacher fast: about 4 s per address (it was about 50 s).

**Funnel**: 133 Reacher-verified today (53 overnight + 80 this morning). 420 more are queued through Verify now and running on the main PC until the other PC is set up.

**Open problems**
- The 500 batch crashed at 11:35 when the internet dropped (DNS failure). The cap was stuck at 1079 and run 172 at "running"; both fixed by hand.
- The other PC isn't set up yet. It needs port 25 open (part 1 of the guide).

## 2026-11-30: Reacher verifier (free, self-hosted)

**Built or changed**
- `ReacherVerifier` in `pipeline/verify.py`, now the default (`VERIFIER=reacher`; `millionverifier` switches back). Talks to Reacher in Docker at `REACHER_URL` (default 127.0.0.1:8080). safe = valid, invalid = invalid, risky + catch-all = catch_all, risky + disposable/disabled = invalid, other risky and unknown = unknown, errors/timeouts = retry later.
- Safety: checks before the first one that Reacher answers (otherwise the run stops, marks nothing, and says "Start Docker Desktop"). One check at a time, 3 s apart. Circuit breaker: 5 unknown/unanswered in a row stops the run and shows as a failed run on Overview. Daily cap, test_run and never-recheck-invalid rules are unchanged.
- Optional MillionVerifier fallback for Reacher's "unknown" only: setting `reacher_fallback_millionverifier` (migration 013, off). It counts against the same daily cap and credit guard.
- Overview shows the active verifier; the low-credit warning shows only when MillionVerifier is the verifier.
- Verify moved off the GitHub daily run (Reacher can't be reached from GitHub). It still runs every morning from `daily_write.bat`.
- Live check: xq7zz81test@gmail.com = invalid, a DB-valid Gmail = valid. Sam's own Gmail still to run.

**First Reacher batch (top 100 tier-1, not WA):** 53 saved: 40 valid, 8 invalid, 4 unknown, 1 catch-all. The other 47 are still unverified because Docker Desktop crashed mid-run. Fixed: Reacher going away mid-run now stops the run ("stopped responding") and no longer counts toward the circuit breaker. A hand-picked id list (`run(ids=...)`) now skips the verify-ahead limit. `max_verifications_per_day` is 100 (set by Sam). The overnight 500 batch (`cache/overnight_verify.py`) was stopped before it started and is waiting on Docker.
- **Why Docker crashed:** Reacher's built-in Chromium (used for Yahoo/Hotmail checks) crashed at 2:41 am, and WSL wrote a 232 GB crash dump to `%TEMP%\wsl-crashes`. That filled the disk. Sam deleted it. Fixes: Reacher was recreated with Yahoo and Hotmail on SMTP (`RCH__OVERRIDES__YAHOO__TYPE=smtp`, `RCH__OVERRIDES__HOTMAILB2C__TYPE=smtp`, confirmed in its config log), `--restart unless-stopped`, logs capped at 3×10 MB, localhost only. `%UserProfile%\.wslconfig` has `maxCrashDumpCount=1` (takes effect after the next WSL restart). `reacher_fallback_millionverifier` = true: MillionVerifier answers Reacher's unknowns (roughly 35% of the list is Yahoo/AOL/AT&T/Microsoft; balance 437). Unknowns from Yahoo or Microsoft mail servers no longer count toward the circuit breaker.
- 500 batch relaunched 11:29 am 2026-11-30. Log: `cache/overnight_verify.log`.

**Open problems**
- Docker Desktop and the Reacher container must be running at 8:00 am for `daily_write.bat`. Set Docker to start at login and the container to `--restart unless-stopped`.
- Outlook/Hotmail/Yahoo often answer "unknown" from a residential IP. Watch the breaker; turn on the fallback if they pile up.

**Decisions**
- Reacher is the default verifier. Verification runs locally only.

## 2026-11-29 (evening): website check off, office tiers, Washington held

**Built or changed**
- Playwright MCP added (project `.mcp.json` and user scope, connected; its tools load after a Claude Code restart). Production scrapers stay plain httpx. Claude in Chrome is no longer used for scraping.
- VA 2023–24 loaded from the historical results GraphQL API (verified General Election winners only). VA is now 2,054 officeholders.
- Website check off (`website_check_enabled` = false). It's out of the daily workflow, the queue, the funnels and the writer's facts. The code is kept. **19 moved back from skipped_has_site** (officeholders NC 7, WA 1; candidates IL 10, KY 1).
- Writer: never says or implies the person has no website. The offer works for a new site or a better one. Prompt rule plus an automated check (`NO_SITE`).
- Office tiers (migration 012): an `office_tiers` pattern table, editable on Settings, with `office_tier` on every contact (set automatically). Unmatched offices default to tier 2 and are listed under "Needs a tier" on Settings. One `send_order` view drives verification and the writer: Washington last, officeholders, tier, smallest race, soonest next election, state.
- `send_washington` = false: the Instantly push skips WA contacts while it's off.
- Verification takes only the top of the send queue (cap still 0). The Overview shows tier counts by state, the MillionVerifier balance, the credits the next 30 days need, and a warning under 200.

**Send queue (officeholders still serving)**

| State | Found | Free checks | Verified | In queue | Tier 1 | Tier 2 | Tier 3 | Needs a tier |
|---|---|---|---|---|---|---|---|---|
| NC | 2878 | 2840 | 47 | 2836 | 2477 | 109 | 250 | 41 |
| VA | 2054 | 2020 | 0 | 2020 | 1312 | 560 | 148 | 135 |
| LA | 1166 | 1150 | 3 | 1150 | 610 | 237 | 303 | 189 |
| WA (held) | 4131 | 4045 | 11 | 4045 | 2514 | 317 | 1214 | 141 |

Candidates in the queue: LA 286, KY 2.

**Open problems**
- Utah is blocked. vote.utah.gov returns 403 to our scraper (respected, not worked around), and the 2023/2025 lists exist only as city PDF notices or scans.
- MillionVerifier: balance is 437. At 25 a day, the next 30 days need about 689, so buy credits before turning verification on. The balance also dropped more than our own checks explain (499 to 475 earlier, now 437); check MillionVerifier's usage log.
- 506 queued contacts need a tier (mostly LA party committee seats, WA state legislators, NC "City of X Commissioner"). Sort them on Settings.
- 10 "unknown" verifications are held out. LA unopposed winners are still excluded.

**Decisions**
- When several tier patterns match, the highest tier wins ("Fire District Commissioner" = 3). LA RPEC/DPEC committee members = tier 3.
- Credits needed = daily_draft_limit × 30 − contacts already verified within 30 days.

## 2026-11-29 (afternoon): pivot to current officeholders

**Built or changed**
- `python -m pipeline officeholders`: certified 2023–25 winners, with emails from the official candidate lists. NC (NCSBE lists + canvassed results), WA (VoteWA + SOS results), VA (2025 only: ELECT lists + ENR "Election Winners") and LA (SOS exports + official "Elected" results). Term dates, next election, and a size proxy (votes per seat). Government emails are skipped. Re-elected people keep one row.
- Send priority: officeholders first, seat up in 2027, then 2028, then 2029+, with the smallest races first. Used by the website check, verification, the writer and the new `officeholder_queue` view. Candidate sources keep running.
- Website check: only a personal or campaign site counts.
- Writer: officeholder facts; a rule and an automated check against implying government endorsement or public money. Angles now carry an audience. 3 new officeholder angles are proposed and waiting for you on the Angles page.
- Overview has an officeholder funnel. Migrations 010–011.
- Fix found during the load: WA counties spell shared districts differently. Races are now merged by seat number and candidate. NC and WA were reloaded.

## 2026-11-29 (morning)

- Election calendar for 50 states + DC. Pipeline order: free checks, website check, paid verification near sending. Daily sources: IN, WA, LA, VA, NC, KY.
- Skip Wisconsin (Wis. Stat. 11.1304(11)). Include Washington despite RCW 42.56.070. No Milwaukee yet. Emails only from official lists or filed forms.
- Still open: Instantly plan and Zapmail inboxes not bought; sender name, footer address and offer text empty; Indiana publishes no emails; VoterFocus (FL) was down.
