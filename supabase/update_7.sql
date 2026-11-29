-- Update 7: movie length (in minutes) on the shared list, shown as LENGTH (e.g. 1:52).
-- Run once in Supabase → SQL Editor. Safe to run again.
alter table movies add column if not exists runtime int;
