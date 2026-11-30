-- The always-on PC runs verify every 30 minutes. verify_enabled switches it on/off from the dashboard;
-- verify_now = N asks it to check the top N unverified contacts on its next run.
insert into settings (key, value) values ('verify_enabled', 'true'), ('verify_now', '0') on conflict (key) do nothing;
