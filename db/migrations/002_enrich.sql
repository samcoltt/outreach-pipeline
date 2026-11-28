-- 002_enrich: track where an email was found and when we last searched for one.
alter table contacts add column if not exists email_source text;        -- the public page the email came from
alter table contacts add column if not exists enriched_at  timestamptz; -- last campaign-site search (null = never)
create index if not exists contacts_enriched_at_idx on contacts (enriched_at) where enriched_at is null;
