-- 010: current officeholders, found as certified winners of 2023-2025 elections.
alter table contacts add column if not exists term_start date;
alter table contacts add column if not exists term_end date;            -- shortest plausible end when the length isn't published
alter table contacts add column if not exists next_election date;       -- null = term length unknown, so never told to the writer
alter table contacts add column if not exists next_election_year int generated always as (extract(year from next_election)::int) stored;
alter table contacts add column if not exists jurisdiction_votes int;   -- votes cast per seat in the race they won: a size proxy
alter table contacts add column if not exists result_source text;       -- the certified results file that shows they won

-- Send priority: seat up in 2027 first, then 2028, then 2029+, unknown last; smallest races first within each year.
create index if not exists contacts_officeholder_priority_idx
  on contacts (contact_type, next_election_year, jurisdiction_votes);

-- The send queue, in order: officeholders still serving, email passed every check, no website of their own.
create or replace view officeholder_queue with (security_invoker = true) as
select c.*, row_number() over (order by c.next_election_year nulls last, c.jurisdiction_votes nulls last, c.id) as queue_rank
from contacts c
where c.contact_type = 'officeholder' and c.term_end > current_date
  and (c.next_election is null or c.next_election > current_date)
  and c.email_check = 'pass' and c.has_good_website = false
  and c.verify_status in ('valid', 'catch_all') and c.status in ('new', 'queued', 'drafted', 'approved')
  and not exists (select 1 from do_not_contact d where lower(d.email) = lower(c.email));
