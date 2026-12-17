-- 018: grouped counts for the dashboard Overview. It used to page through every contact and queue row
-- (22k rows, about 5 seconds); these return a few hundred grouped rows, with n = how many rows share the group.

create or replace view contact_rollup with (security_invoker = true) as
select state, contact_type, status, verify_status,
       email is not null as has_email,
       coalesce(email_check = 'pass', false) as passes_checks,
       test_run,
       coalesce(election_date >= current_date, true) as upcoming,
       coalesce(term_end > current_date, false) and coalesce(next_election > current_date, true) as serving,
       count(*)::int as n
from contacts
group by 1, 2, 3, 4, 5, 6, 7, 8, 9;

create or replace view send_order_rollup with (security_invoker = true) as
select state, office_tier, office_tier_id is null as untiered, verify_status, verified_at::date as verified_on,
       count(*)::int as n
from send_order
group by 1, 2, 3, 4, 5;

create or replace view event_rollup with (security_invoker = true) as
select type, (occurred_at at time zone 'America/Chicago')::date as day, count(*)::int as n
from events
group by 1, 2;
