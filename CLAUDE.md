# Capital Web Designs: Outreach Pipeline

Claude Code reads this file at the start of every session. It is the source of truth for what we're building and the rules we follow. Don't change the stack or the rules without asking Sam first.

## What this is

Capital Web Designs (capitalwebdesigners.com) builds websites for local political candidates and officeholders: school board, city council, mayor, county and state offices. This repo is the cold-email pipeline that finds those people and pitches them.

What the pipeline does, step by step:

1. **Scrapers** pull candidates and current officials from public government sources.
2. **Supabase** stores every contact, email, event and pitch angle.
3. **Verification** removes bad email addresses so we don't bounce.
4. **The AI writer** drafts a personal 3-email sequence for each contact and runs it through the **humanizer skill**.
5. **Review:** Sam approves drafts in the dashboard. Auto-approve is off until he turns it on.
6. **Instantly** sends the emails from warmed inboxes on separate sending domains.
7. **A daily stats job** pulls replies, bounces and unsubscribes back from Instantly.
8. **The optimizer** tracks which pitch angles work and drafts new ones. Sam approves them before they're used.

Sam is a solo founder who builds with Claude Code. Explain choices in plain language, keep things simple and cheap, and prefer free tiers.

## Stack (fixed; ask before changing)

| Part | Choice |
| --- | --- |
| Language | Python 3.11+, one repo, venv + requirements.txt |
| Database | Supabase (Postgres) via supabase-py. The service-role key lives only in `.env` and GitHub secrets |
| Scraping | httpx + BeautifulSoup; pdfplumber for PDFs; pandas/openpyxl for spreadsheets |
| Email check | dnspython for the MX lookup, then a swappable `Verifier`: self-hosted Reacher (Docker on Sam's PC, free, the default) or the MillionVerifier API (`VERIFIER=reacher \| millionverifier`). Reacher checks run one at a time, `REACHER_DELAY_SECONDS` apart, and a circuit breaker stops the run after 5 unknown/unanswered checks in a row. Optional MillionVerifier fallback for Reacher's "unknown" answers (`reacher_fallback_millionverifier`, off by default) |
| AI writing | Claude Code headless (`claude -p`) on Sam's Pro plan, run locally. No automatic fallback: on a usage limit the run stops (Ollama only if Sam picks it by hand), behind a swappable `Writer` interface |
| Humanizing | The humanizer skill (installed in Claude Code), applied to every draft |
| Sending | Instantly API v2. The Growth plan has the API but **no webhooks**, so stats are pulled on a schedule |
| Dashboard | A local app: FastAPI + Jinja2 + HTMX, opened in its own desktop window with pywebview. No React, no Node |
| Scheduling | GitHub Actions cron for scrape, records, push and stats. Verify runs only on the always-on verification PC (Reacher in Docker; `verify_worker.bat` every 30 min via Task Scheduler; setup in `VERIFY_PC_SETUP.md`), switched on and off from the dashboard (`verify_enabled`, `verify_now`). The writer runs on Sam's main PC (`daily_write.bat`), because it needs his Claude login |

## Folder layout

```
pipeline/
  sources/        # one module per data source, same interface
  verify.py
  writer/         # prompt templates + Writer implementations
  instantly.py
  optimizer.py
  db.py
app/              # dashboard (FastAPI + templates + static)
db/migrations/    # SQL, numbered
.github/workflows/
tests/
.env.example
start.bat / start.command   # double-click launchers
```

## Data model (Supabase)

- **contacts**: id, full_name, first_name, office, jurisdiction, state, contact_type (candidate | officeholder), election_date, filing_date, email (unique), phone, website_url, has_good_website (bool, null = unknown), source_id, source_url, scraped_at, verify_status (unverified | valid | invalid | catch_all | unknown), verified_at, status (new | queued | drafted | approved | in_instantly | replied | interested | won | lost | do_not_contact), notes
- **sources**: id, state, name, kind (candidate_list | officials_list | api), url, parser, active, last_run_at, last_count, last_error, notes (including any terms-of-use limits)
- **variants** (pitch angles): id, name, angle_prompt, status (proposed | approved | active | retired), created_by (sam | claude), created_at
- **emails**: id, contact_id, variant_id, step (1 to 3), subject, body, humanized (bool), review_status (pending | approved | rejected), instantly_lead_id, sent_at
- **events**: id, contact_id, email_id, variant_id, type (sent | reply | positive_reply | unsubscribe | bounce | won), occurred_at, raw (jsonb)
- **do_not_contact**: email, reason, added_at
- **settings**: key/value pairs (sender_name, footer_address, offer_text, daily_draft_limit, auto_approve, instantly_enabled, kill_switch, and so on)
- **runs**: job, started_at, finished_at, ok, summary. Feeds the dashboard's health panel

Variant stats (sends, replies, positive replies, unsubscribes, bounces) are computed from `events`, not stored twice.

## Rules (non-negotiable)

**Sending and compliance (CAN-SPAM):**
- Cold email never goes out from capitalwebdesigners.com, only from the sending domains connected in Instantly. Warm replies move to the main domain by hand.
- Every email carries a footer with the physical mailing address (`settings.footer_address`) and a plain opt-out line. The From name and subject line are honest: no fake "Re:" or "Fwd:", no fake urgency.
- Check `do_not_contact` and Instantly's block list before every upload. Every unsubscribe goes into `do_not_contact` permanently, across all domains.
- Only `valid` addresses go to the main campaign. `catch_all` addresses go to a separate low-volume campaign. `invalid` addresses are never sent. Re-verify any address older than 30 days before sending.

**Writing:**
- The writer may only use facts from the contact's row and `settings.offer_text`: no invented stats, endorsements, mutual friends or claims.
- Email 1 stays at 120 words or fewer, follow-ups at 80 or fewer. Plain text. The only link is capitalwebdesigners.com, in the signature.
- Every draft goes through the humanizer skill, then the automated checks, before review.

**Measurement:**
- Open tracking stays off. Optimize on replies, positive replies, unsubscribes and bounces.
- Kill switch: pause the Instantly campaigns and alert on the dashboard if bounces exceed 2% over the last 200 sends, or if unsubscribes spike.

**Scraping:**
- Respect robots.txt. Make at most 1 request every 2 seconds per host. Use a generic User-Agent that includes the capitalwebdesigners.com contact page URL. Cache the raw files you download.
- Use public pages only. Don't scrape behind logins, and don't scrape voter files.
- Record any terms-of-use limits on commercial use of a state's election data in `sources.notes`, and tell Sam.

**Code:**
- Secrets never go in code or git. `.env` is gitignored; `.env.example` lists the variable names.
- Build in small steps. Every step ends with a "done when" check that Sam can run himself.

## UI spec: TradingView-style

The look is dark, dense, clean and data-first: tables and numbers, not decoration.

- **Font:** `font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, sans-serif;` 13px base, 12px in tables, weight 600 for headings and key numbers.
- **Colors:** background `#131722`, panels `#1E222D`, borders `#2A2E39`, text `#D1D4DC`, muted text `#787B86`, accent `#2962FF`, good `#089981`, bad `#F23645`.
- **Style:** 1px borders, 4px corners, compact rows (28–32px), sticky table headers, sortable columns, a filter box on every table. No gradients, shadows, emoji or illustrations. A light theme is optional and comes later.
- **Layout:** a left sidebar with the pages below. A top bar shows the kill-switch state, whether Instantly is enabled, and the last run time of each job.
- **Pages:**
  - **Overview:** contacts by status; today's drafts and sends; 7-day reply, positive reply, bounce and unsubscribe rates; job health; alerts.
  - **Contacts:** a searchable table with filters for state, type, status and verify status. Clicking a row opens a detail drawer with the contact's emails and events.
  - **Sources:** each source with a "Run now" button, its last run, its count and any errors.
  - **Drafts:** the review queue. Approve, edit or reject each sequence; bulk-approve; see the humanized text next to its checks.
  - **Angles:** a performance table, and proposed challenger angles with Approve and Reject buttons.
  - **Settings:** sender name, footer address, offer text, daily limits, the auto-approve toggle, the Instantly on/off switch, and the kill switch.
- **Launch:** `python -m app` opens the app in its own desktop window (pywebview), with a fallback to the browser at localhost. `start.bat` (Windows) and `start.command` (Mac) give a double-click launch.

## How to work with Sam

- Do one step at a time, from PROMPTS.md.
- Ask before adding a paid service or a heavy dependency.
- At the end of each step, say what you built, how to test it (the "done when" check), and what comes next.
- When something fails, say plainly what broke and why before fixing it.
- At the end of every session, update STATUS.md in the repo root with: what was built or changed, current funnel numbers per state, open problems, and decisions made. Keep it under one page; newest entry first.
