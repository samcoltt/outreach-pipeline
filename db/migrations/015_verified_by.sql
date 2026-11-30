-- Which tool set verify_status: Reacher, MillionVerifier, or Free check (format/MX). Shown on the Contacts page.
alter table contacts add column if not exists verified_by text;
-- Backfill: free-check invalids; before Reacher (2026-11-30 07:00 UTC) it was MillionVerifier; after, Reacher
-- (a few of those were MillionVerifier fallback answers, which weren't recorded then).
update contacts set verified_by = case
    when email_check = 'invalid' then 'Free check'
    when verified_at < '2026-11-30T07:00:00Z' then 'MillionVerifier'
    else 'Reacher' end
where verified_at is not null and verified_by is null;
