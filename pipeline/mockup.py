"""Mockup sites: Claude builds a one-file interactive preview of someone's site, and we publish it.

Each mockup is previews/<name>-<random>/index.html (the random part keeps the link unguessable).
The office illustration comes from the landing site's office-art folder. Publishing uses Cloudflare
Pages (free): one `npx wrangler pages deploy previews` uploads the whole folder, so every link keeps
working. Previews carry noindex everywhere, so search engines never list them.

Setup (once): see "Inbound workflow setup" in README.md. Without the Cloudflare keys, mockups are still
built and open from the dashboard's Inbox page; the draft then asks you to paste the link.
"""
import os
import re
import secrets
import shutil
import subprocess
import unicodedata
from pathlib import Path
from string import Template

from pipeline import db

ROOT = Path(__file__).resolve().parent.parent
PREVIEWS = ROOT / "previews"
ART_SRC = ROOT.parent / "Capital Web Designs Landing Website" / "public" / "office-art"
PROMPT = Template((Path(__file__).parent / "mockup_prompt.md").read_text(encoding="utf-8"))
ART = [("school", "school-board"), ("mayor", "mayor"), ("county|parish|supervisor|commissioners court|judge", "county-commission"),
       ("", "city-council")]  # first match wins; city council is the default
MAX_BYTES = 150_000
# Anything that would reach the network, store data, or pretend to submit somewhere.
UNSAFE = re.compile(r"<script[^>]*\bsrc\s*=|<iframe|<object|<embed|\bfetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon|"
                    r"localStorage|sessionStorage|document\.cookie|@import|<link[^>]+href\s*=\s*[\"']?https?:|"
                    r"\bsrc\s*=\s*[\"']?(https?:)?//|url\(\s*[\"']?(https?:)?//|<form[^>]*\baction\s*=|<base\b|<meta[^>]+refresh|"
                    r"\.action\s*=|\.submit\s*\(|\bimport\s*\(|\beval\s*\(|new\s+Function|(window\.|document\.)?location(\.href)?\s*=|"
                    r"window\.open|postMessage|navigator\.", re.I)
# Served with every preview (dashboard and Cloudflare): scripts run, but can't reach any server or submit anywhere.
CSP = ("sandbox allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox; default-src 'self' 'unsafe-inline'; "
       "img-src 'self' data:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
# Words that would mean Claude made up claims about the person.
INVENTED = re.compile(r"\bendorse|\btestimonial|\baward|\bvoted (for|to|against)|\bsponsored (a |the )?(bill|ordinance|resolution)|"
                      r"\bofficial (website|site) of\b|\bpaid for by (the )?(city|county|state|district|town)", re.I)


def art_for(office: str | None) -> str:
    o = (office or "").lower()
    return next(name for pat, name in ART if re.search(pat, o))


def slug_for(name: str) -> str:
    base = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:40] or "preview"
    return f"{base}-{secrets.token_hex(3)}"


def visible_text(page: str) -> str:
    page = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", " ", page)


def check(page: str) -> list[str]:
    problems = []
    if not page.lstrip()[:15].lower().startswith("<!doctype html"):
        problems.append("doesn't start with <!DOCTYPE html>")
    if len(page.encode()) > MAX_BYTES:
        problems.append(f"{len(page.encode()) // 1000} KB, over {MAX_BYTES // 1000} KB")
    if m := UNSAFE.search(page):
        problems.append(f"reaches the network or stores data: {m.group(0)[:40]}")
    if m := INVENTED.search(visible_text(page)):
        problems.append(f"makes a claim we can't back up: '{m.group(0)}'")
    return problems


def clean(text: str) -> str:
    """Claude's answer -> the HTML document (drops code fences or chatter around it)."""
    start = text.lower().find("<!doctype html")
    end = text.lower().rfind("</html>")
    page = text[start:end + 7] if start >= 0 and end > start else text.strip()
    page = page.replace(" — ", ", ").replace("—", ", ")  # Sam's design rule: no em dashes
    if 'name="robots"' not in page:
        page = page.replace("<head>", '<head>\n<meta name="robots" content="noindex, nofollow">', 1)
    return page


def facts(person: dict) -> str:
    held = person.get("contact_type") == "officeholder"
    rows = {"Name": person.get("full_name"), ("Holds" if held else "Running for"): person.get("office"),
            "Where": person.get("jurisdiction"), "State": person.get("state"),
            "Type": "current officeholder (a personal site, not a government site)" if held else "candidate (a campaign site)",
            "Seat is next on the ballot in": held and str(person.get("next_election") or "")[:4]}
    return "\n".join(f"- {k}: {v}" for k, v in rows.items() if v)


def make(person: dict, wants: str) -> tuple[str, Path]:
    """Build one mockup. Returns (slug, path). Raises ValueError if two tries both fail the checks."""
    from pipeline.writer import claude
    art = art_for(person.get("office"))
    prompt = PROMPT.substitute(facts=facts(person), wants=wants or "(nothing specific)", art_path=f"../_art/{art}.webp",
                               name=person.get("full_name") or "")
    problems: list[str] = []
    for _ in range(2):
        ask = prompt if not problems else prompt + "\n\nYour last version failed these checks; fix them:\n- " + "\n- ".join(problems)
        page = clean(claude(ask, tools=""))
        problems = check(page)
        if not problems:
            break
    if problems:
        raise ValueError("mockup failed its checks: " + "; ".join(problems))
    slug = slug_for(person.get("full_name") or "preview")
    path = PREVIEWS / slug / "index.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")
    return slug, path


# ---------- publishing ----------

def prepare_folder():
    PREVIEWS.mkdir(exist_ok=True)
    (PREVIEWS / "_headers").write_text(f"/*\n  X-Robots-Tag: noindex, nofollow\n  Referrer-Policy: no-referrer\n"
                                       f"  Content-Security-Policy: {CSP}\n", encoding="utf-8")
    (PREVIEWS / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    (PREVIEWS / "index.html").write_text('<!DOCTYPE html><meta name="robots" content="noindex"><title>Previews</title>'
                                         '<p>Nothing here. <a href="https://capitalwebdesigners.com">Capital Web Designs</a></p>',
                                         encoding="utf-8")
    if ART_SRC.is_dir():
        (PREVIEWS / "_art").mkdir(exist_ok=True)
        for f in ART_SRC.glob("*.webp"):
            shutil.copy2(f, PREVIEWS / "_art" / f.name)


def project() -> str:
    return os.environ.get("CLOUDFLARE_PAGES_PROJECT") or "cwd-previews"


def configured() -> bool:
    return bool(os.environ.get("CLOUDFLARE_API_TOKEN") and os.environ.get("CLOUDFLARE_ACCOUNT_ID") and shutil.which("npx"))


def url(slug: str) -> str | None:
    if not configured():
        return None
    base = (db.get_setting("preview_base_url") or "").strip().rstrip("/") or f"https://{project()}.pages.dev"
    return f"{base}/{slug}/"


def deploy() -> str:
    """Upload the whole previews folder to Cloudflare Pages. Returns a one-line result."""
    prepare_folder()
    if not configured():
        return "mockups not published: set CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID in .env (and install Node for npx)"
    p = subprocess.run([shutil.which("npx"), "--yes", "wrangler", "pages", "deploy", str(PREVIEWS), "--project-name", project(),
                        "--branch", "main", "--commit-dirty=true"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, cwd=ROOT)
    if p.returncode:
        return f"mockup publish FAILED: {(p.stderr or p.stdout)[-300:]}"
    return "mockups published"
