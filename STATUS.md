# Status

Newest entry first. Updated at the end of every session.

## 2026-11-29

**Built or changed**
- 2025 coverage test (NC, VA, LA, WA): 8,505 test rows checked for free, then deleted. Report kept in `cache/coverage_report_2025.csv`.
- Election calendar for all 50 states + DC (`db/election_calendar.csv` and the `election_calendar` table). 14 of 72 rows come from official sources.
- Pipeline order: free email checks, then website check, then paid verification only shortly before sending. Overview shows a funnel per state.
- New sources, run daily: Indiana, Washington, Louisiana, Virginia, North Carolina, Kentucky. Most stay empty until their 2027 lists post.
- Fixes: a re-scrape no longer blanks stored fields. An unreadable robots.txt now blocks the site. No website searches for elections under 30 days away.

**Funnel (upcoming-election candidates)**

| State | Scraped | Has email | Passes free checks | No website | Verified |
|---|---|---|---|---|---|
| IL | 1168 | 1 | 0 | 0 | 0 |
| LA | 296 | 290 | 289 | 0 | 0 |
| WI | 19 | 0 | 0 | 0 | 0 |
| TX | 10 | 0 | 0 | 0 | 0 |
| KY | 3 | 2 | 2 | 0 | 0 |
| All | 1496 | 293 | 291 | 0 | 0 |

LA is the December 12 runoff, too close to email.

**Open problems**
- Paid verification is paused (`max_verifications_per_day` = 0) until the sender name, footer address and offer text are filled in and Sam says to resume.
- Not bought yet: the Instantly paid plan and Zapmail sending inboxes. Instantly stays off.
- Indiana publishes no emails, and no county posts the filled-in forms.
- VoterFocus (Tampa and Jacksonville, March 2027) was down for maintenance. Retry it, and check whether its download includes emails.
- Many calendar rows are unverified, and email availability is unknown for 44 of 72.
- Website searches: 999 a month at most, about 32 a day. Free MillionVerifier credits: about 500.

**Decisions**
- Skip Wisconsin: Wis. Stat. 11.1304(11) bars commercial use of campaign-finance information.
- Include Washington, despite RCW 42.56.070.
- Do not email Milwaukee yet.
- Use only emails from official lists or filed public forms. Never decode scrambled emails or read campaign websites.
- Skip the Louisiana December 12 runoff (too close).
