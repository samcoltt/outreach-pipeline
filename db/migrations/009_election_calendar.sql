-- 009: nationwide elections calendar (Part 2). Source of truth: db/election_calendar.csv.
create table if not exists election_calendar (
  id            serial primary key,
  state         text not null,
  election_date date,           -- null = set locally or not published
  offices       text not null,
  filing_opens  date,
  filing_closes date,
  list_url      text,
  email_in_list text not null default 'unknown' check (email_in_list in ('yes', 'no', 'form-only', 'unknown')),
  format        text,
  confidence    text not null default 'unverified' check (confidence in ('official', 'search', 'unverified')),
  notes         text
);
alter table election_calendar enable row level security;
