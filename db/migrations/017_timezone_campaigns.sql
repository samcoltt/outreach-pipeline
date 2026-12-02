-- 017: one Instantly campaign per US time zone. instantly_campaign_main / _catchall stay the Central ones.
-- Empty = no campaign for that zone yet: contacts there wait (counted in the push summary).
insert into settings (key, value) values
  ('instantly_campaign_main_eastern', ''), ('instantly_campaign_catchall_eastern', ''),
  ('instantly_campaign_main_mountain', ''), ('instantly_campaign_catchall_mountain', ''),
  ('instantly_campaign_main_pacific', ''), ('instantly_campaign_catchall_pacific', '')
on conflict (key) do nothing;
