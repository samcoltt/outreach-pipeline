-- 003_verify: invalid addresses can never enter the send path, enforced by the database itself.
alter table contacts drop constraint if exists contacts_invalid_not_queued;
alter table contacts add constraint contacts_invalid_not_queued
  check (not (verify_status = 'invalid' and status in ('queued', 'drafted', 'approved', 'in_instantly')));

create index if not exists contacts_verified_at_idx on contacts (verified_at);

insert into settings (key, value) values
  ('max_verifications_per_day', '200'),   -- paid MillionVerifier checks per day
  ('verify_used_today', '')               -- "YYYY-MM-DD:count", maintained by pipeline/verify.py
on conflict (key) do nothing;
