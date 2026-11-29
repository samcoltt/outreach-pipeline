-- 012: office tiers decide send order; the website check is off; one send_order view for verify, the writer and the dashboard.

-- Patterns are Postgres regular expressions, matched case-insensitively against "office jurisdiction".
-- When several match, the HIGHEST tier wins (tier 3 and 2 patterns are specific nouns like "fire" or
-- "sheriff"; tier 1 patterns are generic, like "council"). No match = tier 2, listed under "needs a tier".
create table if not exists office_tiers (
  id      serial primary key,
  pattern text not null unique,
  tier    int  not null check (tier between 1 and 3),
  note    text
);
alter table office_tiers enable row level security;

insert into office_tiers (pattern, tier, note) values
  ('\ymayor\y', 1, 'mayor'),
  ('\ycouncil', 1, 'city, town, village, parish council'),
  ('\yalder', 1, 'aldermen'),
  ('\y(city|town|township|village)\y.*\y(board|trustee|commissioner|selectm|supervisor)', 1, 'city, town or township board'),
  ('\ytrustee', 1, 'village trustees'),
  ('\yselect(man|men|board|person)', 1, 'select board'),
  ('\yschool\y|board of education|\yboard of ed\y', 1, 'school board'),
  ('county commission|board of (county )?commissioners', 1, 'county commission'),
  ('\ycommission(er)?\y.*\ycounty\y', 1, 'county commissioner (WA)'),
  ('board of supervisors|\ysupervisor\y', 1, 'board of supervisors'),
  ('police jur', 1, 'Louisiana police jury'),
  ('parish (council|president)', 1, 'Louisiana parish council'),
  ('\ysheriff', 2, 'sheriff'),
  ('\yclerk', 2, 'clerk'),
  ('\ytreasurer', 2, 'treasurer'),
  ('\yassessor', 2, 'assessor'),
  ('\yauditor', 2, 'auditor'),
  ('\ycoroner', 2, 'coroner'),
  ('register of deeds|\yrecorder\y', 2, 'register of deeds'),
  ('district attorney|commonwealth.?s attorney|\yprosecut|\ysolicitor', 2, 'district attorney'),
  ('commissioner of (the )?revenue|tax collector', 2, 'revenue officers'),
  ('\ylibrary', 2, 'library board'),
  ('\yparks?\y', 2, 'park board'),
  ('\yfire\y', 3, 'fire district / commissioners'),
  ('\ywater\y|\ysewer\y', 3, 'water and sewer'),
  ('\yutilit|\ypud\y', 3, 'utility and PUD boards'),
  ('\yport (district|commission)|\yport of\y', 3, 'port'),
  ('\yhospital', 3, 'hospital'),
  ('\ycemetery', 3, 'cemetery'),
  ('\ydrainage|\yirrigation|\ylevee', 3, 'drainage, irrigation'),
  ('\ysoil\y|\yconservation', 3, 'soil and water conservation'),
  ('\ymosquito', 3, 'mosquito control'),
  ('\ytransit|\yairport', 3, 'transit, airport'),
  ('precinct committee', 3, 'precinct committee officers'),
  ('\y[rd]pec\y|executive committee', 3, 'party executive committee members (LA RPEC/DPEC)'),
  ('\yconstable', 3, 'constables'),
  ('justice of the peace|\yjudge|\ymagistrate|\yjustice\y', 3, 'judges, magistrates, justices of the peace')
on conflict (pattern) do nothing;

alter table contacts add column if not exists office_tier int not null default 2;
alter table contacts add column if not exists office_tier_id int references office_tiers(id) on delete set null;  -- null = needs a tier
alter table contacts add column if not exists is_wa boolean generated always as (state = 'WA') stored;

create or replace function office_tier_match(office text, jurisdiction text) returns office_tiers
language sql stable as $$
  select t.* from office_tiers t
  where coalesce(office, '') || ' ' || coalesce(jurisdiction, '') ~* t.pattern
  order by t.tier desc, t.id limit 1
$$;

create or replace function contacts_set_tier() returns trigger language plpgsql as $$
declare t office_tiers;
begin
  t := office_tier_match(new.office, new.jurisdiction);
  new.office_tier_id := t.id;
  new.office_tier := coalesce(t.tier, 2);
  return new;
end $$;
drop trigger if exists contacts_tier on contacts;
create trigger contacts_tier before insert or update of office, jurisdiction on contacts
  for each row execute function contacts_set_tier();

-- Re-tier everyone whenever the tier list changes (edited on the Settings page). One pattern at a time over
-- all rows: Postgres caches only 32 compiled regexes, so matching row by row recompiles all of them (30s vs 1.4s).
-- Lowest tier first, so the highest matching tier is written last and wins, as in office_tier_match().
create or replace function retier_contacts() returns trigger language plpgsql as $$
declare t office_tiers;
begin
  create temp table if not exists _tier (id int primary key, tid int, tier int) on commit drop;
  truncate _tier;
  insert into _tier select id, null, 2 from contacts;
  for t in select * from office_tiers order by tier, id desc loop
    update _tier x set tid = t.id, tier = t.tier from contacts c
    where c.id = x.id and coalesce(c.office, '') || ' ' || coalesce(c.jurisdiction, '') ~* t.pattern;
  end loop;
  update contacts c set office_tier_id = x.tid, office_tier = x.tier from _tier x
  where x.id = c.id and (c.office_tier_id is distinct from x.tid or c.office_tier <> x.tier);
  return null;
end $$;
drop trigger if exists office_tiers_changed on office_tiers;
create trigger office_tiers_changed after insert or update or delete on office_tiers
  for each statement execute function retier_contacts();

-- Tier everyone now.
update office_tiers set note = note where false;  -- fires retier_contacts()

-- Send order, one place: Washington last (until send_washington), officeholders before candidates,
-- then office tier, smallest race, soonest next election, state. No website condition any more.
drop view if exists officeholder_queue;
create or replace view send_order with (security_invoker = true) as
select c.*, row_number() over (order by c.is_wa, c.contact_type desc, c.office_tier, c.jurisdiction_votes nulls last,
                                        c.next_election nulls last, c.election_date, c.state, c.id) as queue_rank
from contacts c
where c.email is not null and c.email_check = 'pass' and not c.test_run and c.verify_status <> 'invalid'
  and c.status in ('new', 'queued', 'drafted', 'approved')
  and (   (c.contact_type = 'candidate' and c.election_date >= current_date)
       or (c.contact_type = 'officeholder' and c.term_end > current_date
           and (c.next_election is null or c.next_election > current_date)))
  and not exists (select 1 from do_not_contact d where lower(d.email) = lower(c.email));

insert into settings (key, value) values ('website_check_enabled', 'false'), ('send_washington', 'false')
on conflict (key) do nothing;
