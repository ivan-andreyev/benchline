-- Numbers in comments refer to the invariants in CLAUDE.md.

create extension btree_gist;

create function forbid_change() returns trigger language plpgsql as $$
begin
    raise exception '% on % is not allowed', tg_op, tg_table_name
        using errcode = 'restrict_violation';
end $$;

-- Times come from the server clock. A client cannot backdate a row.
create function stamp() returns trigger language plpgsql as $$
begin
    new.created_at := clock_timestamp();
    return new;
end $$;

create table actor (
    id uuid primary key default uuidv7(),
    kind text not null check (kind in ('person', 'agent')),
    name text not null,
    unique (id, kind)
);

-- (1) An agent cannot be turned into a person to gain approval rights.
create trigger actor_kind_is_fixed before update of id, kind or delete on actor
    for each statement execute function forbid_change();

create table instrument (
    id uuid primary key default uuidv7(),
    name text not null unique
);

create table sample (
    id uuid primary key default uuidv7(),
    label text not null unique
);

-- Renaming would silently move history or bookings to another sample or instrument.
create trigger append_only before update or delete on instrument
    for each statement execute function forbid_change(); -- (3)
create trigger append_only before update or delete on sample
    for each statement execute function forbid_change(); -- (4)

-- A run points to its current revision. What the run does is stored in the revision.
create table run (
    id uuid primary key default uuidv7(),
    revision int not null default 1,
    proposed_by uuid not null references actor (id),
    idempotency_key text not null,
    created_at timestamptz not null,
    unique (id, revision),
    unique (proposed_by, idempotency_key) -- (6)
);

create trigger run_identity_is_fixed
    before update of id, proposed_by, idempotency_key, created_at or delete on run
    for each statement execute function forbid_change(); -- (6)

-- (2) Going back to an older revision is a change too, and needs a new revision.
create trigger run_moves_forward before update of revision on run
    for each row when (new.revision <= old.revision) execute function forbid_change();

create table run_revision (
    run_id uuid not null references run (id),
    revision int not null check (revision > 0),
    sample_id uuid not null references sample (id),
    instrument_id uuid not null references instrument (id),
    params jsonb not null check (jsonb_typeof(params) = 'object'),
    author_id uuid not null references actor (id),
    idempotency_key text not null,
    created_at timestamptz not null,
    primary key (run_id, revision),
    unique (author_id, idempotency_key), -- (6)
    unique (run_id, revision, sample_id, instrument_id)
);

-- A run and its first revision are inserted in one transaction, so this is checked at commit.
alter table run add constraint run_has_its_revision
    foreign key (id, revision) references run_revision (run_id, revision)
    deferrable initially deferred;

create table approval (
    run_id uuid not null,
    revision int not null,
    approver_id uuid not null,
    approver_kind text not null default 'person' check (approver_kind = 'person'), -- (1)
    created_at timestamptz not null,
    primary key (run_id, revision),
    foreign key (run_id, revision) references run_revision (run_id, revision), -- (2)
    foreign key (approver_id, approver_kind) references actor (id, kind) -- (1)
);

-- A row here means the run has started.
create table execution (
    run_id uuid primary key,
    revision int not null,
    sample_id uuid not null,
    instrument_id uuid not null,
    started_at timestamptz not null,
    finished_at timestamptz,
    unique (run_id, sample_id),
    check (finished_at > started_at),
    constraint execution_is_approved
        foreign key (run_id, revision) references approval (run_id, revision), -- (1)
    -- (2) Only the current revision can start, and a started run cannot move to another one.
    constraint execution_uses_current_revision
        foreign key (run_id, revision) references run (id, revision),
    constraint execution_matches_revision
        foreign key (run_id, revision, sample_id, instrument_id)
        references run_revision (run_id, revision, sample_id, instrument_id),
    constraint instrument_is_free -- (3)
        exclude using gist (instrument_id with =, tstzrange(started_at, finished_at) with &&)
);

create function start_now() returns trigger language plpgsql as $$
begin
    new.started_at := clock_timestamp();
    new.finished_at := null;
    return new;
end $$;

create trigger execution_starts_now before insert on execution
    for each row execute function start_now(); -- (3)

-- The only allowed change to an execution is finishing it, once. The server sets the time.
create function only_finish() returns trigger language plpgsql as $$
begin
    if old.finished_at is null and new.finished_at is not null then
        new.finished_at := null;
        if new is not distinct from old then
            new.finished_at := clock_timestamp();
            return new;
        end if;
    end if;
    raise exception 'an execution can only be finished, once' using errcode = 'restrict_violation';
end $$;

create trigger execution_only_finishes before update on execution
    for each row execute function only_finish();

create sequence sample_event_id;

create table sample_event (
    id bigint primary key, -- always taken from the sequence, see below
    sample_id uuid not null references sample (id),
    actor_id uuid not null references actor (id),
    kind text not null,
    data jsonb not null default '{}',
    corrects bigint check (corrects < id),
    idempotency_key text not null,
    created_at timestamptz not null,
    unique (id, sample_id),
    unique (actor_id, idempotency_key), -- (6)
    foreign key (corrects, sample_id) references sample_event (id, sample_id) -- (4)
);

create function stamp_event() returns trigger language plpgsql as $$
begin
    new.id := nextval('sample_event_id');
    new.created_at := clock_timestamp();
    return new;
end $$;

create trigger stamp before insert on sample_event
    for each row execute function stamp_event(); -- (4)

create table result (
    id uuid primary key default uuidv7(),
    run_id uuid not null,
    sample_id uuid not null,
    recorded_by uuid not null references actor (id),
    data jsonb not null,
    idempotency_key text not null,
    created_at timestamptz not null,
    unique (recorded_by, idempotency_key), -- (6)
    constraint result_matches_run -- (5)
        foreign key (run_id, sample_id) references execution (run_id, sample_id)
);

create trigger stamp before insert on run for each row execute function stamp();
create trigger stamp before insert on run_revision for each row execute function stamp();
create trigger stamp before insert on approval for each row execute function stamp();
create trigger stamp before insert on result for each row execute function stamp();

create trigger append_only before update or delete or truncate on run_revision
    for each statement execute function forbid_change(); -- (2)
create trigger append_only before update or delete or truncate on approval
    for each statement execute function forbid_change(); -- (2)
create trigger append_only before delete or truncate on execution
    for each statement execute function forbid_change(); -- (3)
create trigger append_only before update or delete or truncate on sample_event
    for each statement execute function forbid_change(); -- (4)
create trigger append_only before update or delete or truncate on result
    for each statement execute function forbid_change(); -- (5)
