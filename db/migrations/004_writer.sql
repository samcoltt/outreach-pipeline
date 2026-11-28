-- 004_writer: drafts that fail the automated checks are 'flagged' (never 'pending'), with the reasons stored.
alter table emails add column if not exists created_at timestamptz not null default now();
alter table emails add column if not exists checks     jsonb;   -- {"words": n, "limit": n, "problems": [...]}
alter table emails add column if not exists writer     text;    -- claude | ollama
alter table emails drop constraint if exists emails_review_status_check;
alter table emails add constraint emails_review_status_check
  check (review_status in ('pending', 'flagged', 'approved', 'rejected'));
create index if not exists emails_created_at_idx on emails (created_at);

insert into settings (key, value) values
  ('writer',       'claude'),  -- claude (your Pro plan) or ollama (local fallback)
  ('ollama_model', 'orcarouter/Qwen3.8-27B-Uncensored:latest')
on conflict (key) do nothing;

-- Three starter angles for Sam to approve or reject on the Angles page.
insert into variants (name, angle_prompt, status, created_by)
select * from (values
  ('Free homepage mockup',
   'Offer to make a free mockup of their campaign homepage so they can see it before deciding anything. No cost and no obligation to buy.',
   'proposed', 'claude'),
  ('Live in under a week',
   'Campaign season is short. Say we can have their campaign site live in under a week, so it is up well before the election.',
   'proposed', 'claude'),
  ('First-batch offer',
   'Mention the offer from the offer text exactly as written. Do not change, round or add to any price, discount or deadline in it.',
   'proposed', 'claude')
) as v(name, angle_prompt, status, created_by)
where not exists (select 1 from variants);
