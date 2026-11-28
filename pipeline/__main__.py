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
    args = parser.parse_args()
    print(f"'{args.job}' is not built yet.")


if __name__ == "__main__":
    main()
