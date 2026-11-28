-- 007_public_records: emails come only from public records (e.g. Texas ballot applications).
alter table sources drop constraint if exists sources_kind_check;
alter table sources add constraint sources_kind_check
  check (kind in ('candidate_list', 'officials_list', 'api', 'public_record'));

-- Every record file we've read, so each one is read (and paid for in Claude usage) once.
create table if not exists record_reads (
  url      text primary key,
  email    text,             -- what was read, or null if the field was blank/illegible
  read_at  timestamptz not null default now()
);
alter table record_reads enable row level security;

-- 007b: Claude's confidence in a handwritten reading, and what it found unclear (shown on the Drafts page).
alter table record_reads add column if not exists sure boolean;
alter table record_reads add column if not exists note text;
