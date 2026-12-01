# Cold email baseline (researched 2026-11-30)

What the published data says a good cold email looks like, what reply rate to expect, and what that means for our pipeline. Most of these numbers come from sending-tool vendors' own data: treat them as direction, not law. Our own experiment numbers replace them as they come in.

## What to expect

| Number | Value | Source |
|---|---|---|
| Average reply rate | 3.43% (top quartile 5.5%, top 10% above 10.7%) | Instantly 2026 report (2025 sends) |
| Average sequence reply rate | 4.5% | Hunter, 31M emails in 2025 |
| Median sender reply rate | 0.74% (top 10%: 2.63%) | Smartlead, 850M emails |
| State/local government buyers | 2 to 4% replies is "solid" | Origami (gov IT leaders) |
| Bounce rate to stay under | 2% | Instantly; already our kill-switch limit |

The sources disagree by up to 7x because they count replies differently (some drop auto-replies, some only count positive ones). **Our baseline guess: 2 to 4% replies and about 1% positive replies.** At 100 sends a day that is 2 to 4 replies a day.

## What moves replies

1. **Short first email.** The best campaigns keep emails under 80 words (Instantly). First emails under 50 words did best in Smartlead's data (1.47% replies vs about 1.03% at 100 to 149 words). Our limit is 120; the playbook now aims for 50 to 80.
2. **Personalization, if it's real.** Emails with two custom details in the body averaged 5.6% replies vs 3.6% with none (Hunter). 67% of decision makers say personalization from public info makes them likelier to reply, but 69% of US decision makers are bothered if AI wrote the email unless it reads as human. So: specific beats generic, and the humanizer pass matters. This is a correlation from vendor data, which is exactly why we're testing it ourselves.
3. **Ask for interest, not a meeting.** Gong found interest CTAs ("worth a look?") succeed about twice as often on cold email as asking for a specific meeting time (30% vs 15%). Gong also says to make an offer rather than a meeting request. Our "free mockup" angle is that kind of offer, and the new inbound workflow can now deliver it within minutes of a yes.
4. **Follow up two times, then stop.** 58% of replies come from the first email and 42% from follow-ups (Instantly). One email got 3.3% replies vs 6.8% for three emails, and sequences longer than three did worse (Hunter). Our 3-email sequence is right.
5. **Plain subject lines, 2 to 6 words.** Hunter's best reply rates were at 5 to 6 words; "quick question" subjects underperformed (2.5% vs 2.9%). A vendor case study reaching local elected officials put the town name in the subject and reported very high engagement (treat as an anecdote).
6. **Send early, on weekdays, at low volume per inbox.** Replies peak around 7 am recipient time; the day of the week matters little (Smartlead). Inboxes sending 20 to 49 a day got 5.7% replies vs a 4.5% average (Hunter).
7. **Measure replies, not opens.** Apple Mail Privacy Protection makes open rates unreliable. We already keep open tracking off.

## Settings to use in Instantly (by hand)

- Sending window: 7:00 to 10:00 am in the recipient's time zone, Monday to Friday.
- Step delays: email 2 three days after email 1, email 3 five days after email 2.
- About 30 sends per inbox per day; 100 a day means 4 inboxes.
- Stop on reply: on.

## How we test personal vs generic

- **Personal arm:** Claude writes each sequence from the person's own row: their name, office, place, and the year their seat is next up. The subject can name their town or office.
- **Generic arm:** one pitch for every officeholder (a pool of 3 versions per angle, so inbox providers don't see hundreds of identical emails). Only the first name changes. It also uses far less of your Claude plan.
- Each new contact is randomly assigned an arm, separately from the angle, so both tests run on the full list at once.
- **How long it takes:** to tell 3% replies from 4.5% with normal confidence needs about 2,500 sends per arm, roughly 50 sending days at 100 a day. The dashboard shows a running "chance personal is better" figure long before that, and the allocation shifts toward the winner as evidence builds (never below 10% for the other arm, so it keeps learning).

## Sources

- Instantly 2026 Cold Email Benchmark Report: https://instantly.ai/cold-email-benchmark-report-2026
- Hunter, State of Email Outreach 2026: https://hunter.io/the-state-of-cold-email
- Smartlead, State of Cold Email 2026: https://www.smartlead.ai/benchmarks
- Gong, interest CTA study: https://www.gong.io/blog/this-surprising-cold-email-cta-will-help-you-book-a-lot-more-meetings
- Gong, cold email to executives (offer, not a meeting): https://www.gong.io/blog/do-execs-really-reply-to-cold-email-here-s-what-the-data-says
- Personalization at scale (summary of Hunter's numbers): https://resources.rework.com/libraries/outbound-prospecting/personalization-at-scale
- Origami, state and local government campaigns: https://origami.chat/blog/email-campaign-state-local-government-it-leaders-2026
- devlo, local elected representatives case study: https://devlo.ch/en/insights/cold-email-templates/cleaning-management
- Instantly, reply rate benchmarks and deliverability: https://instantly.ai/blog/cold-email-reply-rate-benchmarks
