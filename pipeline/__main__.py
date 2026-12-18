"""CLI entry point: python -m pipeline <job>"""
import argparse

JOBS = {
    "scrape": "Pull candidates and officials from public sources",
    "officeholders": "Load current officeholders: certified winners with a list email (NC, WA, VA, LA, MD, FL)",
    "records": "Find emails in public records for candidates with no site (reads handwriting locally with Claude)",
    "verify": "Check email addresses (MX + Reacher or MillionVerifier); obeys verify_enabled and verify_now",
    "enrich": "Website check (OFF unless website_check_enabled = true; kept for later)",
    "write": "Draft and humanize email sequences (runs locally)",
    "push": "Send approved sequences to Instantly",
    "recheck": "Re-check people loaded in Instantly but not emailed yet, if their check is over 30 days old (MillionVerifier)",
    "stats": "Pull replies, bounces and unsubscribes from Instantly",
    "optimize": "Score pitch angles and propose new ones",
    "inbound": "Read replies and inquiries; warm ones get a mockup site and a Gmail draft (runs locally)",
    "learn": "Update the writing playbook from what's getting replies, or roll it back (runs locally)",
    "experiment": "Scoreboard: personal vs generic, playbooks and angles, with the chance each is best",
}


def main():
    parser = argparse.ArgumentParser(prog="python -m pipeline", description="Capital Web Designs outreach pipeline")
    sub = parser.add_subparsers(dest="job", required=True, metavar="<job>")
    for name, help_text in JOBS.items():
        sub.add_parser(name, help=help_text)
    sub.choices["scrape"].add_argument("--source", help="one source module, e.g. openstates (default: all)")
    sub.choices["officeholders"].add_argument("--state", help="NC, WA, VA, LA, MD or FL (default: all)")
    sub.choices["enrich"].add_argument("--limit", type=int, default=30, help="max searches this run (default 30, ~999 a month)")
    w = sub.choices["write"]
    w.add_argument("--limit", type=int, help="max sequences this run (default: what's left of daily_draft_limit)")
    w.add_argument("--contact", type=int, help="draft one contact by id")
    w.add_argument("--writer", choices=["claude", "ollama"], help="default: the writer setting")
    o = sub.choices["optimize"]
    o.add_argument("--dry-run", action="store_true", help="show stats, allocation and kill-switch verdict; change nothing")
    o.add_argument("--force", action="store_true", help="propose a challenger even if one was proposed this week")
    sub.choices["recheck"].add_argument("--dry-run", action="store_true", help="count who is due; change nothing, spend nothing")
    i = sub.choices["inbound"]
    i.add_argument("--fetch-only", action="store_true", help="pull new mail into the Inbox page; don't sort or draft")
    i.add_argument("--id", type=int, help="handle (or redo) one inbound message by id")
    lr = sub.choices["learn"]
    lr.add_argument("--force", action="store_true", help="write a new playbook now (skips the one-week wait)")
    lr.add_argument("--dry-run", action="store_true", help="show what it would do; change nothing")
    args = parser.parse_args()

    if args.job == "scrape":
        from pipeline import sources
        failed = []
        for name in [args.source] if args.source else sources.NAMES:
            try:
                print(sources.run(name, only_active=not args.source))
            except Exception as e:  # already logged to runs + sources.last_error; keep going
                print(f"{name}: FAILED {e!r}")
                print(f"::error title=scrape {name} failed::{e!r}")  # shows on the run page and in GitHub's email
                failed.append(name)
        raise SystemExit(1 if failed else 0)
    elif args.job == "officeholders":
        from pipeline import officeholders
        failed = []
        for st in [args.state] if args.state else officeholders.STATES:
            try:
                print(officeholders.run(st))
            except Exception as e:  # logged to runs + sources.last_error; keep going
                print(f"{st}: FAILED {e!r}")
                failed.append(st)
        raise SystemExit(1 if failed else 0)
    elif args.job == "verify":
        from pipeline import verify
        print(verify.worker())
    elif args.job == "enrich":
        from pipeline import enrich
        print(enrich.run(limit=args.limit))
    elif args.job == "records":
        from pipeline import records
        print(records.run())
    elif args.job == "write":
        from pipeline import writer
        print(writer.run(limit=args.limit, contact=args.contact, writer=args.writer))
    elif args.job in ("push", "stats"):
        from pipeline import instantly
        print(getattr(instantly, args.job)())
        if args.job == "stats":
            from pipeline import optimizer
            print(optimizer.guard())  # fresh bounce/unsubscribe numbers: check the kill switch now
            if r := instantly.ramp():  # once a weekday: step the inbox daily limits up (or hold)
                print(r)
    elif args.job == "recheck":
        from pipeline import instantly
        print(instantly.recheck(dry_run=args.dry_run))
    elif args.job == "optimize":
        from pipeline import optimizer
        print(optimizer.run(dry_run=args.dry_run, force=args.force))
    elif args.job == "inbound":
        from pipeline import inbound
        print(inbound.run(fetch_only=args.fetch_only, only_id=args.id))
    elif args.job == "learn":
        from pipeline import learn
        print(learn.run(force=args.force, dry_run=args.dry_run))
    elif args.job == "experiment":
        from pipeline import experiment
        print(experiment.report())
    else:
        print(f"'{args.job}' is not built yet.")


if __name__ == "__main__":
    main()
