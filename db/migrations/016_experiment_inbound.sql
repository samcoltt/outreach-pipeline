-- 016: personal vs generic experiment, a self-updating writing playbook, and the inbound workflow
-- (replies and inquiries get a mockup site and a Gmail draft). Run once in the Supabase SQL editor. Safe to re-run.

-- ---------- the writing playbook: learned guidelines the writer follows (the rules in prompt.md always win) ----------
create table if not exists playbooks (
  id           bigint generated always as identity primary key,
  version      integer not null,
  body         text not null,
  status       text not null default 'proposed'
               check (status in ('proposed', 'active', 'retired', 'rolled_back', 'rejected')),
  created_by   text not null check (created_by in ('research', 'claude', 'sam')),
  parent_id    bigint references playbooks(id) on delete set null,  -- the version it replaced (rollback target)
  changes      text,   -- what changed, in plain words
  evidence     text,   -- the numbers behind the change
  created_at   timestamptz not null default now(),
  activated_at timestamptz
);
create unique index if not exists playbooks_one_active on playbooks ((status)) where status = 'active';
alter table playbooks enable row level security;

-- ---------- every drafted email records its experiment arm and playbook ----------
alter table emails add column if not exists style text check (style in ('personal', 'generic'));
alter table emails add column if not exists playbook_id bigint references playbooks(id) on delete set null;
create index if not exists emails_step1_style_idx on emails (style, playbook_id) where step = 1;

-- Generic arm: a small pool of sequences per angle + playbook + audience, written once and reused.
-- Only the first name changes per contact.
create table if not exists generic_templates (
  id          bigint generated always as identity primary key,
  variant_id  bigint not null references variants(id) on delete cascade,
  playbook_id bigint references playbooks(id) on delete cascade,
  audience    text not null check (audience in ('candidate', 'officeholder')),
  slot        smallint not null,
  subject     text not null,
  emails      jsonb not null,           -- ["email 1", "email 2", "email 3"], with FIRSTNAME where the name goes
  humanized   boolean not null default false,
  writer      text,
  created_at  timestamptz not null default now(),
  unique nulls not distinct (variant_id, playbook_id, audience, slot)
);
alter table generic_templates enable row level security;

-- ---------- inbound: replies (Instantly) and inquiries (your Gmail), each with a mockup and a draft ----------
create table if not exists inbound (
  id            bigint generated always as identity primary key,
  external_id   text not null unique,     -- instantly:<email id> or gmail:<Message-ID>
  source        text not null check (source in ('instantly', 'gmail')),
  contact_id    bigint references contacts(id) on delete set null,
  from_email    text,
  from_name     text,
  subject       text,
  body          text,
  message_id    text,                     -- their Message-ID, so the Gmail draft threads under it
  received_at   timestamptz,
  category      text,                     -- interested | question | inquiry | not_now | not_interested | unsubscribe
                                          -- | wrong_person | auto_reply | irrelevant
  summary       text,
  mockup_slug   text,
  mockup_url    text,
  draft_subject text,
  draft_body    text,
  draft_saved   boolean not null default false,  -- saved to Gmail Drafts
  status        text not null default 'new'
                check (status in ('new', 'ready', 'no_action', 'sent', 'dismissed', 'failed')),
  attempts      smallint not null default 0,
  error         text,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz
);
create index if not exists inbound_status_idx on inbound (status, received_at desc);
alter table inbound enable row level security;

insert into settings (key, value) values
  ('style_experiment',     'on'),     -- on: each new contact gets a random arm (personal or generic); off: all personal
  ('style_min_sends',      '300'),    -- sends per arm before the split moves off 50/50
  ('auto_learn',           'true'),   -- true: Claude's new playbook goes live by itself (rolled back automatically if it does worse)
  ('learn_min_sends',      '150'),    -- sends on the current playbook before Claude may change it
  ('auto_approve_angles',  'true'),   -- true: Claude's challenger angles go live without a click (drafts are still reviewed)
  ('inbound_enabled',      'true'),
  ('inbound_max_per_run',  '8'),      -- mockups + drafts per run, to protect your Claude plan
  ('preview_base_url',     ''),       -- e.g. https://preview.capitalwebdesigners.com (Cloudflare Pages custom domain)
  ('gmail_last_uid',       ''),
  ('inbound_instantly_since', '')
on conflict (key) do nothing;
