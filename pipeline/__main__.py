"""CLI entry point: python -m pipeline <job>"""
import argparse

JOBS = {
    "scrape": "Pull candidates and officials from public sources",
    "verify": "Check email addresses (MX + MillionVerifier)",
    "write": "Draft and humanize email sequences (runs locally)",
    "push": "Send approved sequences to Instantly",
    "stats": "Pull replies, bounces and unsubscribes from Instantly",
    "optimize": "Score pitch angles and propose new ones",
}


def main():
    parser = argparse.ArgumentParser(prog="python -m pipeline", description="Capital Web Designs outreach pipeline")
    sub = parser.add_subparsers(dest="job", required=True, metavar="<job>")
    for name, help_text in JOBS.items():
        sub.add_parser(name, help=help_text)
    sub.choices["scrape"].add_argument("--source", help="one source module, e.g. openstates (default: all)")
    args = parser.parse_args()

    if args.job == "scrape":
        from pipeline import sources
        for name in [args.source] if args.source else sources.NAMES:
            print(sources.run(name))
    else:
        print(f"'{args.job}' is not built yet.")


if __name__ == "__main__":
    main()
