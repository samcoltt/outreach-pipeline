# Outreach pipeline

Finds local political candidates and officeholders, drafts personal emails, and sends approved ones through Instantly. See `CLAUDE.md` for the full design and rules.

## Install (once)

Windows:
```
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Mac:
```
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Then fill in the keys in `.env`. Never commit that file.

## Run the dashboard

Double-click `start.bat` (Windows) or `start.command` (Mac), or run:
```
python -m app
```

## Run a job

With the venv activated:
```
python -m pipeline --help
python -m pipeline scrape                 # all active sources
python -m pipeline scrape --source cook   # just one
python -m pipeline officeholders         # current officeholders: certified 2023-25 winners with a list email (NC WA VA LA)
python -m pipeline officeholders --state NC
python -m pipeline enrich --limit 30      # website check: OFF (website_check_enabled = false), kept for later
python -m pipeline records                # emails from public records (TX ballot applications, read by Claude locally)
python -m pipeline verify
python -m pipeline write                  # draft + humanize sequences (local, uses your Claude login)
python -m pipeline write --contact 123    # draft one contact
python -m pipeline write --writer ollama  # use the local Ollama model instead
python -m pipeline push                   # approved sequences -> Instantly (only while instantly_enabled is true)
python -m pipeline stats                  # pull sends, replies, bounces, unsubscribes back
python -m pipeline optimize               # kill-switch check + weekly challenger angle (--dry-run changes nothing)
python -m pipeline inbound                # replies + inquiries -> mockup + Gmail draft (local; --fetch-only, --id N)
python -m pipeline learn                  # playbook rollback check + weekly playbook update (local; --dry-run, --force)
python -m pipeline experiment             # scoreboard: personal vs generic, playbooks, angles
```

## Inbound workflow setup (once)

1. **Database:** run `db/migrations/016_experiment_inbound.sql` in the Supabase SQL editor.
2. **Gmail (reads inquiries, saves drafts):** turn on 2-Step Verification for sam@capitalwebdesigners.com, then
   myaccount.google.com > Security > App passwords > create one named "Outreach". Put it in `.env` as
   `GMAIL_APP_PASSWORD` (and `GMAIL_ADDRESS`). If App passwords is missing: Google Admin > Security > Authentication >
   2-Step Verification must be allowed, and IMAP must be on in Gmail settings > Forwarding and POP/IMAP.
   The pipeline only reads (nothing is marked read) and only adds drafts. It never sends.
3. **Mockup links (Cloudflare Pages, free):** Cloudflare dashboard > My Profile > API Tokens > Create token with
   "Account > Cloudflare Pages > Edit". Put it and your account id in `.env`. Then once, in this folder:
   `npx wrangler pages project create cwd-previews --production-branch main`.
   In Cloudflare > Workers & Pages > cwd-previews > Custom domains, add `preview.capitalwebdesigners.com`,
   and set `preview_base_url` on the Settings page to `https://preview.capitalwebdesigners.com`.
4. **Schedule it:** `schtasks /Create /SC MINUTE /MO 15 /TN "Outreach inbound" /TR "\"<this folder>\inbound_worker.bat\""`
5. **Test:** send yourself an email from another address saying you'd like a website for your city council seat,
   then run `python -m pipeline inbound`. The Inbox page should show it as an inquiry with a mockup, and Gmail Drafts
   should have the reply.
