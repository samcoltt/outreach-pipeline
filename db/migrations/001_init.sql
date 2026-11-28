-- 001_init: every table from CLAUDE.md's data model.
-- Run once in the Supabase SQL editor. Safe to re-run: it skips anything that already exists.

create table if not exists sources (
  id          bigint generated always as identity primary key,
  state       text not null,
  name        text not null,
  kind        text not null check (kind in ('candidate_list', 'officials_list', 'api')),
  url         text,
  parser      text not null,          -- module name in pipeline/sources/
  active      boolean not null default true,
  last_run_at timestamptz,
  last_count  integer,
  last_error  text,
  notes       text                    -- includes any terms-of-use limits
);

create table if not exists contacts (
  id               bigint generated always as identity primary key,
  full_name        text not null,
  first_name       text,
  office           text,
  jurisdiction     text,
  state            text check (state ~ '^[A-Z]{2}$'),
  contact_type     text not null check (contact_type in ('candidate', 'officeholder')),
  election_date    date,
  filing_date      date,
  email            text unique check (email = lower(email)),  -- stored lowercase so duplicates can't hide
  phone            text,
  website_url      text,
  has_good_website boolean,           -- null = unknown
  source_id        bigint references sources(id) on delete set null,
  source_url       text,
  scraped_at       timestamptz not null default now(),
  verify_status    text not null default 'unverified'
                   check (verify_status in ('unverified', 'valid', 'invalid', 'catch_all', 'unknown')),
  verified_at      timestamptz,
  status           text not null default 'new'
                   check (status in ('new', 'queued', 'drafted', 'approved', 'in_instantly',
                                     'replied', 'interested', 'won', 'lost', 'do_not_contact')),
  notes            text
);
create index if not exists contacts_status_idx        on contacts (status);
create index if not exists contacts_state_idx         on contacts (state);
create index if not exists contacts_verify_status_idx on contacts (verify_status);

create table if not exists variants (
  id           bigint generated always as identity primary key,
  name         text not null,
  angle_prompt text not null,
  status       text not null default 'proposed' check (status in ('proposed', 'approved', 'active', 'retired')),
  created_by   text not null check (created_by in ('sam', 'claude')),
  created_at   timestamptz not null default now()
);

create table if not exists emails (
  id                bigint generated always as identity primary key,
  contact_id        bigint not null references contacts(id) on delete cascade,
  variant_id        bigint references variants(id) on delete set null,
  step              smallint not null check (step between 1 and 3),
  subject           text,
  body              text not null,
  humanized         boolean not null default false,
  review_status     text not null default 'pending' check (review_status in ('pending', 'approved', 'rejected')),
  instantly_lead_id text,
  sent_at           timestamptz
);
create index if not exists emails_contact_idx       on emails (contact_id);
create index if not exists emails_review_status_idx on emails (review_status);

create table if not exists events (
  id          bigint generated always as identity primary key,
  contact_id  bigint references contacts(id) on delete cascade,
  email_id    bigint references emails(id) on delete set null,
  variant_id  bigint references variants(id) on delete set null,
  type        text not null check (type in ('sent', 'reply', 'positive_reply', 'unsubscribe', 'bounce', 'won')),
  occurred_at timestamptz not null default now(),
  raw         jsonb
);
create index if not exists events_contact_idx      on events (contact_id);
create index if not exists events_variant_type_idx on events (variant_id, type);       -- angle stats
create index if not exists events_type_time_idx    on events (type, occurred_at desc); -- kill switch, 7-day rates

create table if not exists do_not_contact (
  email    text primary key check (email = lower(email)),
  reason   text,
  added_at timestamptz not null default now()
);

create table if not exists settings (
  key   text primary key,
  value text
);

create table if not exists runs (
  id          bigint generated always as identity primary key,
  job         text not null,
  started_at  timestamptz not null default now(),
  finished_at timestamptz,
  ok          boolean,
  summary     text
);
create index if not exists runs_job_time_idx on runs (job, started_at desc);

-- Row-level security on, with no policies: the public anon key can read nothing.
-- The service-role key (only in .env and GitHub secrets) bypasses RLS.
alter table sources        enable row level security;
alter table contacts       enable row level security;
alter table variants       enable row level security;
alter table emails         enable row level security;
alter table events         enable row level security;
alter table do_not_contact enable row level security;
alter table settings       enable row level security;
alter table runs           enable row level security;

-- Default settings. Fill in sender_name, footer_address and offer_text on the Settings page.
insert into settings (key, value) values
  ('sender_name',       ''),
  ('footer_address',    ''),
  ('offer_text',        ''),
  ('daily_draft_limit', '30'),
  ('auto_approve',      'false'),
  ('instantly_enabled', 'false'),
  ('kill_switch',       'off')
on conflict (key) do nothing;
