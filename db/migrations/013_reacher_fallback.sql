-- Reacher (self-hosted verifier) can ask MillionVerifier about its "unknown" answers. Off by default.
insert into settings (key, value) values ('reacher_fallback_millionverifier', 'false') on conflict (key) do nothing;
