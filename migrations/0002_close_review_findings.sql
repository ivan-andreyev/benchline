-- (1) The approval must already be there. The foreign key alone is checked at the end of the
-- statement, so one statement could start a run first and approve it second.
create or replace function start_now() returns trigger language plpgsql as $$
begin
    if not exists (
        select from public.approval where run_id = new.run_id and revision = new.revision
    ) then
        raise exception 'run % revision % is not approved', new.run_id, new.revision
            using errcode = 'foreign_key_violation';
    end if;
    new.started_at := clock_timestamp();
    new.finished_at := null;
    return new;
end $$;

-- (2) A new revision is current from the moment it exists. Until now the client had to move
-- run.revision itself; if it did not, the run could start under the old approval.
create function make_current() returns trigger language plpgsql as $$
begin
    update public.run set revision = new.revision
    where id = new.run_id and revision <> new.revision;
    return null;
end $$;

create trigger revision_becomes_current after insert on run_revision
    for each row execute function make_current();

-- (4) The name of the author is part of the history.
create trigger actor_name_is_fixed before update of name on actor
    for each statement execute function forbid_change();

-- (4) The schema is named, so a session cannot swap in its own sequence.
create or replace function stamp_event() returns trigger language plpgsql as $$
begin
    new.id := nextval('public.sample_event_id');
    new.created_at := clock_timestamp();
    return new;
end $$;
