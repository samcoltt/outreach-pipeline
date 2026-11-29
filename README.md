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
python -m pipeline enrich --limit 30      # website check, officeholders first (personal/campaign site only; Brave results only)
python -m pipeline records                # emails from public records (TX ballot applications, read by Claude locally)
python -m pipeline verify
python -m pipeline write                  # draft + humanize sequences (local, uses your Claude login)
python -m pipeline write --contact 123    # draft one contact
python -m pipeline write --writer ollama  # use the local Ollama model instead
python -m pipeline push                   # approved sequences -> Instantly (only while instantly_enabled is true)
python -m pipeline stats                  # pull sends, replies, bounces, unsubscribes back
python -m pipeline optimize               # kill-switch check + weekly challenger angle (--dry-run changes nothing)
```
