"""Inbound parsing and mockup safety, offline (no mail, no Claude, no database). Run: python -m tests.test_inbound"""
from email.message import EmailMessage

from pipeline import inbound, instantly, mockup

ME = "sam@capitalwebdesigners.com"


def raw(frm, subject, body, **headers) -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"], m["Date"] = frm, ME, subject, "<abc@x>", "Mon, 30 Nov 2026 10:00:00 -0600"
    for k, v in headers.items():
        m[k.replace("_", "-")] = v
    m.set_content(body)
    return m.as_bytes()


CLEAN = """<!DOCTYPE html><html><head><title>Jane Smith</title></head><body>
<div class="bar">Preview made by Capital Web Designs <a href="https://capitalwebdesigners.com" target="_blank" rel="noopener">site</a></div>
<img src="../_art/city-council.webp" alt="Town hall">
<form id="f"><input name="email"><button>Send</button></form>
<script>document.getElementById('f').addEventListener('submit', e => { e.preventDefault(); });</script>
<footer>Personal website of Jane Smith. Not an official government website.</footer></body></html>"""


def main():
    row = inbound.parse_gmail(raw("Formspree <noreply@formspree.io>", "New submission", "name: Jane\nmessage: I need a site",
                                  Reply_To="Jane Smith <Jane@Example.org>"), ME)
    assert row["from_email"] == "jane@example.org" and row["from_name"] == "Jane Smith" and row["_form"], row
    row = inbound.parse_gmail(raw("noreply@formspree.io", "New submission", "email: jane@example.org"), ME)
    assert row["from_email"] is None, "no Reply-To: Claude reads the address from the body instead of replying to Formspree"
    print("Contact-form mail is read as from the person who filled in the form.")

    assert inbound.parse_gmail(raw("news@shop.com", "Sale", "50% off", List_Unsubscribe="<mailto:x@y>"), ME) is None
    assert inbound.parse_gmail(raw("no-reply@bank.com", "Statement", "hi"), ME) is None
    assert inbound.parse_gmail(raw(ME, "note to self", "hi"), ME) is None
    assert inbound.parse_gmail(raw("Bob <bob@gmail.com>", "Out", "away", Auto_Submitted="auto-replied"), ME) is None
    print("Newsletters, no-reply mail, automatic replies and your own mail are skipped without Claude.")

    body = "Yes, send it over.\n\nOn Mon, Nov 30, 2026 at 9:00 AM Sam <sam@x.com> wrote:\n> Hi Jane,\n> Want a mockup?"
    assert inbound.strip_quoted(body) == "Yes, send it over.", inbound.strip_quoted(body)
    assert "Hello there" in inbound.html_to_text("<p>Hello&nbsp;there</p><script>bad()</script>")
    assert inbound.classify({"body": "STOP", "source": "instantly"}, None)["category"] == "unsubscribe"
    footer = '\n\nOn Mon, Nov 30, 2026 Sam wrote:\n> Hi Jane,\n> Not interested? Reply "no thanks" and I won\'t email you again.'
    opt = instantly.opt_out
    assert opt("No thanks." + footer) == opt("Hi Sam,\n\nno, thank you!") == opt("Not interested") == "declined"
    assert opt("Please remove me from your list") is None and opt("remove me please") == "unsubscribe"
    assert opt("Sounds great, send the mockup." + footer) is None  # our own footer in the quote doesn't count
    assert opt('Thanks Sam.\nNot interested? Reply "no thanks" and I won\'t email you again.') is None
    assert inbound.classify({"body": "No thanks", "source": "instantly"}, None)["category"] == "not_interested"
    print("Quoted threads are cut, HTML becomes text, 'stop' is an unsubscribe and 'no thanks' a decline without asking Claude.")

    assert mockup.check(CLEAN) == [], mockup.check(CLEAN)
    for bad in ('<script src="https://cdn.x/y.js"></script>', "<script>fetch('/settings')</script>",
                '<form action="https://evil.example">', "<script>f.action='/settings'; f.submit()</script>",
                "<p>Endorsed by the Sierra Club</p>", '<img src="https://images.example/p.jpg">',
                "<script>localStorage.x=1</script>", "<script>location.href='https://x'</script>"):
        page = CLEAN.replace("<footer>", bad + "<footer>")
        assert mockup.check(page), bad
    print("Mockups that reach the network, submit anywhere, store data or invent endorsements are refused.")

    page = mockup.clean("Here you go:\n```html\n" + CLEAN.replace("Smith.", "Smith — hi.") + "\n```\nEnjoy")
    assert page.startswith("<!DOCTYPE html>") and page.endswith("</html>") and "—" not in page and 'name="robots"' in page
    assert "sandbox" in mockup.CSP and "connect-src 'none'" in mockup.CSP
    assert mockup.art_for("School Board Member") == "school-board" and mockup.art_for("Parish Council") == "county-commission"
    assert mockup.art_for("Mayor") == "mayor" and mockup.art_for(None) == "city-council"
    s1, s2 = mockup.slug_for("José O'Neil"), mockup.slug_for("José O'Neil")
    assert s1.startswith("jose-o-neil-") and s1 != s2
    print("Claude's answer is trimmed to the page, em dashes go, noindex is added, and each link is unguessable.")
    print("PASS")


if __name__ == "__main__":
    main()
