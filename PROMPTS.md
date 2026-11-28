# Build prompts: Capital Web Designs outreach pipeline

**How to use this:**
- Put `CLAUDE.md` in the root of your project folder. Claude Code reads it automatically every session.
- Then paste one prompt per session, in order. Don't start the next step until the current step's "Done when" check passes.
- After each step, run that check yourself, then tell Claude Code: "commit this step".

Steps 1–6 cost nothing. Step 7 needs your Instantly account (its free trial works for testing). Leave sending switched off until you're in Phase 3 of the checklist.

---

## Step 0: Project setup

```
Read CLAUDE.md. Set up the project exactly as it describes:
- Python venv, requirements.txt, .gitignore (include .env, caches, raw scrape files)
- The folder layout from CLAUDE.md, with empty modules
- .env.example with SUPABASE_URL, SUPABASE_SERVICE_KEY, INSTANTLY_API_KEY,
  MILLIONVERIFIER_API_KEY, OPENSTATES_API_KEY
- A README with how to install, run the dashboard, and run each job
- A CLI entry point: `python -m pipeline <job>` with placeholder jobs
  (scrape, verify, write, push, stats, optimize)
- git init, then ask me for my GitHub repo URL (outreach-pipeline) and push

Explain each piece in one line as you go.
Done when: `python -m pipeline --help` lists the jobs, and the code is on GitHub.
```

## Step 1: Database

```
Read CLAUDE.md. Create the Supabase schema from its data model:
- A numbered SQL migration in db/migrations/ with every table, sensible indexes
  (unique email on contacts; status and state indexes), and row-level security
  turned on (the service key bypasses it)
- Seed the settings table with keys for sender_name, footer_address, offer_text,
  daily_draft_limit (30), auto_approve (false), instantly_enabled (false), kill_switch (off)
- pipeline/db.py: a small helper for reading and writing each table
- Tell me exactly how to run the migration (Supabase SQL editor is fine)
- A test script that inserts a fake contact, reads it back, and deletes it

Done when: all tables show in Supabase and the test script passes.
```

## Step 2: Dashboard shell

```
Read CLAUDE.md, especially the UI spec. Build the local dashboard app:
- FastAPI + Jinja2 + HTMX, served locally, opened in its own window with pywebview
  (fall back to the default browser if pywebview fails)
- The TradingView-style look exactly as specified: Segoe UI font stack, the color
  tokens, dense tables, 1px borders, no shadows or gradients
- Sidebar pages: Overview, Contacts, Sources, Drafts, Angles, Settings,
  reading real data from Supabase, with clean empty states
- Top bar: kill-switch state, whether Instantly is enabled, last run time per job (from the runs table)
- The Settings page saves to the settings table
- start.bat and start.command double-click launchers

Keep every page simple: a table and a few buttons. No charts yet.
Done when: double-clicking the launcher opens the app window, Contacts shows a test row,
and changing a setting persists after restarting the app.
```

## Step 3: Open States import (state legislators)

```
Read CLAUDE.md. Build pipeline/sources/openstates.py:
- Pull current state legislators for Illinois, Wisconsin and Texas from the
  Open States API v3 (read its docs at v3.openstates.org/docs). Paginate, and send
  the key in the X-API-KEY header
- Map them to contacts: contact_type=officeholder, office, district as jurisdiction,
  email/phone/website if present, source_url
- Dedupe on email, or on name + jurisdiction when there's no email
- Record the run in the runs table and update sources.last_count
- Hook it to `python -m pipeline scrape --source openstates` and to "Run now" on the Sources page

Done when: Illinois, Wisconsin and Texas legislators show on the Contacts page with source links.
```

## Step 4: Illinois candidate scrapers (top priority: filing just closed)

```
Read CLAUDE.md. Build the candidate scraper system, starting with Illinois:
- A plugin pattern: each source is a module in pipeline/sources/ with one function
  that returns a list of contact dicts. The sources table says which ones are active
- Target: the April 6, 2027 Illinois consolidated election (municipal filing closed
  Nov 23, 2026; school boards file in mid-December)
- First, research and list which Illinois county clerks / election authorities publish
  candidate filing lists, starting with the biggest: Cook, DuPage, Lake, Will, Kane,
  McHenry. Show me the list, with URLs and formats (HTML, PDF, Excel), before building parsers
- Then build a parser per source. Extract name, office, jurisdiction, election date,
  and email/phone if listed
- For contacts with no email, look on public pages only (a campaign site, a public Facebook
  page) and store where you found it. Never guess email addresses
- Set has_good_website by checking whether the candidate already has a real campaign site
- Follow every scraping rule in CLAUDE.md. Save raw downloads to a gitignored cache folder
- The Sources page shows each source's count and last error

Done when: at least 500 Illinois contacts with source URLs, and every source either
runs cleanly or shows a clear error on the Sources page.
```

## Step 5: Email verification

```
Read CLAUDE.md. Build pipeline/verify.py:
- Free checks first: valid format, duplicates, and an MX lookup (dnspython) that
  confirms the domain can receive mail
- Then the MillionVerifier API (read its docs) behind a Verifier interface,
  so I can swap providers later
- Save verify_status and verified_at. Re-verify anything older than 30 days
- A daily cap setting (max_verifications_per_day) so I can't overspend by accident
- Overview shows counts by verify_status

Done when: every contact has a verify_status, and `invalid` contacts can never move to queued.
```

## Step 6: AI email writer + humanizer + review queue

```
Read CLAUDE.md. Build the writer and the review flow:
- Starter angles: propose 3 pitch angles in the variants table (status=proposed) for me
  to approve in the Angles page. Ideas: a free homepage mockup; "your site live in under
  a week"; the first-batch discount from settings.offer_text
- pipeline/writer/prompt.md: the writing prompt. It covers who I am, the offer, the
  contact's facts, the angle, the length limits and tone (a real person, short, specific,
  no hype). It may use only facts from the contact row and settings
- Writer interface with two implementations:
  1) ClaudeCodeWriter: calls `claude -p` headless on my Pro plan, writes the
     subject + 3 emails, then runs the humanizer skill on them
  2) OllamaWriter as a fallback
- Automated checks after humanizing: footer with address + opt-out line, word limits
  (120 / 80 / 80), spam-word list, no links except capitalwebdesigners.com in the signature,
  and nothing that isn't in the contact row. Failed drafts are flagged, not saved as pending
- Save to emails with review_status=pending. Respect daily_draft_limit
- Drafts page: each sequence with its checks, plus Approve / Edit / Reject and bulk approve
- A "Write drafts" button in the dashboard runs the writer locally
- auto_approve stays off unless I turn it on in Settings

Done when: I've read 20 humanized drafts and would send them as my own, and a batch of 30 runs
without hitting my Pro usage limits (if it does, tell me and switch that run to Ollama).
```

## Step 7: Instantly sync (build now, switch on in Phase 3)

```
Read CLAUDE.md. Build pipeline/instantly.py using the Instantly API v2 (read its docs):
- push: send approved sequences as leads, with custom variables subject1, body1, body2, body3.
  Valid addresses go to the main campaign, catch_all to the low-volume campaign. Check
  do_not_contact first. Explain how to set up the campaign template to use those variables
- stats: a scheduled pull (no webhooks on the Growth plan) of sends, replies, bounces,
  unsubscribes and lead status. Write them to events, update contact status, and add every
  unsubscribe to do_not_contact. Respect rate limits (the emails endpoint allows about 20 requests a minute)
- Nothing sends while settings.instantly_enabled is false
- Make sure open tracking is off in the campaign settings, and tell me where to check it

Done when: with Instantly's trial, one test lead uploads to a test campaign, and a stats pull
writes events without errors.
```

## Step 8: Optimizer + kill switch

```
Read CLAUDE.md. Build pipeline/optimizer.py:
- Per-angle stats from events: sends, reply rate, positive reply rate, unsubscribes, bounces
- Assignment: no angle is judged before 150 sends. After that, about 70% of new contacts get
  the best angle and 30% go to challengers (Thompson sampling is fine; explain it to me simply)
- Weekly: Claude reads the best and worst emails plus the actual replies, and drafts
  1 new challenger angle as status=proposed. It only goes live when I click Approve
- Kill switch: if bounces exceed 2% over the last 200 sends, or unsubscribes spike,
  pause the Instantly campaigns via the API, set kill_switch=on, and show a red alert on Overview
- The Angles page shows the performance table and the proposed challengers

Done when: on simulated data, allocation behaves as described and a fake bounce spike
trips the kill switch in a dry run.
```

## Step 9: Scheduling

```
Read CLAUDE.md. Set up the schedules:
- GitHub Actions workflows (times in US Central): scrape daily, verify daily, push approved
  drafts every weekday morning, stats pull twice a day, optimizer stats weekly.
  Secrets come from GitHub repo secrets
- The writer runs on my computer: from the dashboard button, plus an optional daily local task
  (Windows Task Scheduler or macOS launchd; ask which I use)
- Every job writes to the runs table, and failures show on Overview
- Tell me which secrets to add in GitHub and where

Done when: every workflow runs green two days in a row, and the Overview health panel shows them.
(The daily jobs also keep the free Supabase project from pausing.)
```

## Step 10: Wisconsin and Texas candidates

```
Read CLAUDE.md. Add candidate sources with the same plugin pattern:
- Wisconsin: April 6, 2027 spring election. Nomination papers are due Jan 5, 2027, so county
  and municipal clerk lists fill in after that. Start with the largest counties
- Texas: May 1, 2027 election. Filing runs Jan 13 to Feb 12, 2027, and lists are kept by each
  city secretary and school district. Start with the largest metros
- Research sources first and show me the list before building parsers, as in Step 4

Done when: Wisconsin and Texas sources show counts on the Sources page.
```

## Later: officeholders

```
Read CLAUDE.md. Add officeholder sources:
- Pennsylvania: the DCED Municipal Statistics "Report of Elected and Appointed Officials"
  (one statewide source). Check which contact fields are public
- Ohio: county boards of elections' elected-official lists
- California: big-city council and school board pages (and Cicero only if we decide it's worth it)
- Officeholders get contact_type=officeholder and a different starter angle (an officeholder
  site for constituent updates, which becomes the re-election site later)
```
