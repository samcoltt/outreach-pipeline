-- 011: each pitch angle is for candidates or officeholders (null = both). Plus three officeholder starter angles.
alter table variants add column if not exists audience text check (audience in ('candidate', 'officeholder'));
update variants set audience = 'candidate' where id in (1, 2, 3) and audience is null;
insert into variants (name, angle_prompt, status, created_by, audience) values
('Follow your work', 'A simple personal site where their constituents can follow what they are working on and reach them directly. The site is theirs, personal or campaign, not a government page. Don''t describe anything they have done in office.', 'proposed', 'claude', 'officeholder'),
('Ready for re-election', 'A site they own now that is ready to become their re-election site when they run again. If the facts list when their seat is next on the ballot, you may mention that year; otherwise don''t mention any date or year.', 'proposed', 'claude', 'officeholder'),
('Free homepage mockup (officeholder)', 'Offer a free mockup of a personal homepage with their name and office on it, so they can see it before deciding anything. No cost and no obligation.', 'proposed', 'claude', 'officeholder');
