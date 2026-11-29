# Status

Newest entry first. Updated at the end of every session.

## 2026-11-29 (afternoon): pivot to current officeholders

**Built or changed**
- `python -m pipeline officeholders`: certified 2023–25 winners, with emails from the official candidate lists. NC (NCSBE lists + canvassed results), WA (VoteWA + SOS results), VA (2025 only: ELECT lists + ENR "Election Winners") and LA (SOS exports + official "Elected" results). Term dates, next election, and a size proxy (votes per seat). Government emails are skipped. Re-elected people keep one row.
- Send priority: officeholders first, seat up in 2027, then 2028, then 2029+, with the smallest races first. Used by the website check, verification, the writer and the new `officeholder_queue` view. Candidate sources keep running.
- Website check: only a personal or campaign site counts.
- Writer: officeholder facts; a rule and an automated check against implying government endorsement or public money. Angles now carry an audience. 3 new officeholder angles are proposed and waiting for you on the Angles page.
- Overview has an officeholder funnel. Migrations 010–011.
- Fix found during the load: WA counties spell shared districts differently. Races are now merged by seat number and candidate. NC and WA were reloaded.

**Funnel (officeholders still serving)**

| State | Found | Passes free checks | Website checked | No website | Verified | Queued |
|---|---|---|---|---|---|---|
| WA | 4131 | 4045 | 24 | 23 | 11 | 11 |
| NC | 2878 | 2840 | 123 | 116 | 47 | 47 |
| LA | 1176 | 1160 | 3 | 3 | 3 | 3 |
| VA | 633 | 623 | 0 | 0 | 0 | 0 |
| All | 8818 | 8668 | 150 | 142 | 61 | 61 |

Candidates: 1,493 in upcoming elections (unchanged; LA runoff still skipped).

**Open problems**
- Done-when not met: 61 verified, not 500. Your choice was a small batch, because Instantly and the settings aren't ready and checks go stale after 30 days. Verification is paused again (`max_verifications_per_day` = 0). MillionVerifier balance: 475. Brave: 283/999 used in 31 days.
- 10 came back "unknown" from MillionVerifier. They're held out of the queue.
- Website check false matches: some "sites" are a namesake's business or an obituary. These people get skipped, so no wrong email goes out, but leads are lost.
- Not loaded: VA 2023–24 (the historical site is a GraphQL app), Utah county lists, and the Nov 2026 winners once they're certified.
- VA towns and LA judges/unexpired terms have no known term length, so next_election is blank and they sort last.

**Decisions**
- Certified results only: LA unopposed winners have no vote count and are left out. Say if you want them in.
- Optimizer-proposed angles have no audience, so they apply to both candidates and officeholders.
- An email that was on a candidate row and is now an officeholder row becomes an officeholder (3 LA rows).

## 2026-11-29 (morning)

- Election calendar for 50 states + DC. Pipeline order: free checks, website check, paid verification near sending. Daily sources: IN, WA, LA, VA, NC, KY.
- Skip Wisconsin (Wis. Stat. 11.1304(11)). Include Washington despite RCW 42.56.070. No Milwaukee yet. Emails only from official lists or filed forms.
- Still open: Instantly plan and Zapmail inboxes not bought; sender name, footer address and offer text empty; Indiana publishes no emails; VoterFocus (FL) was down.
