-- 008: test_run rows (one-time coverage test, never verified with paid credits, never sent)
-- and the result of the free email checks (format + MX), which now run before the website check.
alter table contacts add column if not exists test_run boolean not null default false;
alter table contacts add column if not exists email_check text check (email_check in ('pass', 'invalid'));
alter table contacts drop constraint if exists contacts_test_run_never_sent;
alter table contacts add constraint contacts_test_run_never_sent check (
  not (test_run and (status in ('queued', 'drafted', 'approved', 'in_instantly')
                     or verify_status in ('valid', 'catch_all'))));
