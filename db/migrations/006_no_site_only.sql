-- 006_no_site_only: we only pitch candidates WITHOUT a campaign site, and emails come from public records only.
alter table contacts drop constraint if exists contacts_status_check;
alter table contacts add constraint contacts_status_check check (status in (
  'new', 'skipped_has_site', 'no_public_email', 'queued', 'drafted', 'approved', 'in_instantly',
  'replied', 'interested', 'won', 'lost', 'do_not_contact'));

-- Enforced by the database itself: a contact with a campaign site never enters the send path.
alter table contacts drop constraint if exists contacts_has_site_not_queued;
alter table contacts add constraint contacts_has_site_not_queued
  check (not (coalesce(has_good_website, false) and status in ('queued', 'drafted', 'approved', 'in_instantly')));

create index if not exists contacts_has_good_website_idx on contacts (has_good_website);
