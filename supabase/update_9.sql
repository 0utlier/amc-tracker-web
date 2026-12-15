-- Update 9: (1) Village Crossing is no longer a default theater — remove it from saved
--              default-theater searches.
--           (2) Extra showings: a movie can have more than one row on the shared list.
-- Run once in Supabase → SQL Editor. Safe to run again.

-- ── 1. Take Village Crossing out of saved default-theater runs ──────────────
-- (ZIP-code searches are left alone.)
with cleaned as (
    select rr.id,
           coalesce((select jsonb_object_agg(k, v) from jsonb_each(rr.theatres) e(k, v)
                     where v->>'name' not ilike '%village crossing%'), '{}'::jsonb) as th
    from run_results rr join runs r on r.id = rr.run_id
    where coalesce(r.zip, '') = '' and rr.theatres::text ilike '%village crossing%'
)
update run_results rr
set theatres      = c.th,
    theatre_count = (select count(*) from jsonb_object_keys(c.th)),
    dates         = coalesce((select array_agg(distinct d::date order by d::date)
                              from jsonb_each(c.th) t(k, v), jsonb_object_keys(v->'dates') d), '{}'),
    formats       = coalesce((select array_agg(distinct f order by f)
                              from jsonb_each(c.th) t(k, v), jsonb_each(v->'dates') dd(dk, shows),
                                   jsonb_array_elements(shows) s, jsonb_array_elements_text(s->'formats') f), '{}'),
    is_imax       = exists (select 1 from jsonb_each(c.th) t(k, v), jsonb_each(v->'dates') dd(dk, shows),
                                   jsonb_array_elements(shows) s
                            where s->'formats' ? 'IMAX')
from cleaned c
where rr.id = c.id;

-- movies that were only showing at Village Crossing
delete from run_results rr using runs r
where r.id = rr.run_id and coalesce(r.zip, '') = '' and rr.theatres = '{}'::jsonb;

update runs r
set theatres      = coalesce((select jsonb_agg(t) from jsonb_array_elements(r.theatres) t
                              where t->>'name' not ilike '%village crossing%'), '[]'::jsonb),
    theatre_count = (select count(*) from jsonb_array_elements(r.theatres) t
                     where t->>'name' not ilike '%village crossing%'),
    movie_count   = (select count(*) from run_results rr where rr.run_id = r.id)
where coalesce(r.zip, '') = '' and r.theatres::text ilike '%village crossing%';

-- ── 2. Extra showings ───────────────────────────────────────────────────────
-- An extra row points at the movie's main row; deleting the main row deletes its extras.
alter table movies add column if not exists dupe_of bigint references movies(id) on delete cascade;
-- One MAIN row per AMC movie (extras share the id, so the old one-row-per-movie rule is relaxed)
alter table movies drop constraint if exists movies_amc_movie_id_key;
create unique index if not exists movies_one_main_row on movies (amc_movie_id) where dupe_of is null;

drop function if exists add_movie_to_tracker(bigint, text, text, date[], text, text);
create or replace function add_movie_to_tracker(
    p_amc_movie_id  bigint,
    p_title         text,
    p_user          text,
    p_dates         date[],
    p_note          text,
    p_movie_url     text
) returns bigint
language plpgsql as $$
declare
    v_id bigint;
begin
    insert into movies (amc_movie_id, title, users, notes, movie_url)
    values (p_amc_movie_id, p_title, array[p_user], coalesce(p_note, ''), p_movie_url)
    on conflict (amc_movie_id) where dupe_of is null do update
        set users = case
                        when p_user = any (movies.users) then movies.users
                        else array_append(movies.users, p_user)
                    end,
            movie_url  = coalesce(movies.movie_url, excluded.movie_url),
            updated_at = now()
    returning id into v_id;

    insert into movie_dates (movie_id, show_date)
    select v_id, d from unnest(p_dates) as d
    on conflict do nothing;

    return v_id;
end $$;

-- ── Check: rows on the shared list that still mention Village Crossing ──────
-- (Nothing is changed here; this just lists them so you can decide.)
select id, title, theater, showtime, notes from movies
where theater ilike '%village crossing%' or notes ilike '%village crossing%';
