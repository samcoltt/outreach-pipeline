-- 005_instantly: campaign ids for push, and a unique id per Instantly event so stats pulls never double-count.
alter table events add column if not exists external_id text;
create unique index if not exists events_external_id_key on events (external_id);

insert into settings (key, value) values
  ('instantly_campaign_main',     ''),  -- campaign id for verified (valid) addresses
  ('instantly_campaign_catchall', ''),  -- separate low-volume campaign for catch_all addresses
  ('instantly_stats_since',       '')   -- maintained by pipeline/instantly.py
on conflict (key) do nothing;
