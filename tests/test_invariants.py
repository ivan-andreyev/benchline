"""Each test tries to break one invariant from CLAUDE.md with plain SQL, below any API."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg import errors
from psycopg.types.json import Jsonb

type Conn = psycopg.Connection[Any]


def insert(conn: Conn, table: str, returning: str = "id", **values: Any) -> Any:
    names = ", ".join(values)
    marks = ", ".join(["%s"] * len(values))
    query = f"insert into {table} ({names}) values ({marks}) returning {returning}"  # noqa: S608
    row = conn.execute(query.encode(), list(values.values())).fetchone()
    assert row
    return row[0]


class Lab:
    """A sample, an instrument, a person, an agent, and a run the agent proposed."""

    def __init__(self, conn: Conn) -> None:
        self.conn = conn
        self.person: UUID = insert(conn, "actor", kind="person", name="Ada")
        self.agent: UUID = insert(conn, "actor", kind="agent", name="planner")
        self.sample: UUID = insert(conn, "sample", label=str(uuid4()))
        self.instrument: UUID = insert(conn, "instrument", name=str(uuid4()))
        self.run = self.propose()

    def propose(self, key: str | None = None) -> UUID:
        run: UUID = insert(
            self.conn, "run", proposed_by=self.agent, idempotency_key=key or str(uuid4())
        )
        self.revise(run, 1)
        return run

    def revise(self, run: UUID, revision: int, celsius: int = 900, key: str | None = None) -> None:
        insert(
            self.conn,
            "run_revision",
            "revision",
            run_id=run,
            revision=revision,
            sample_id=self.sample,
            instrument_id=self.instrument,
            params=Jsonb({"celsius": celsius}),
            author_id=self.agent,
            idempotency_key=key or str(uuid4()),
        )
        self.conn.execute("set constraints all immediate")
        self.conn.execute("set constraints all deferred")

    def approve(self, run: UUID, revision: int = 1, **values: Any) -> None:
        values = {"approver_id": self.person, **values}
        insert(self.conn, "approval", "run_id", run_id=run, revision=revision, **values)

    def start(self, run: UUID, revision: int = 1, **values: Any) -> None:
        values = {"sample_id": self.sample, "instrument_id": self.instrument, **values}
        insert(self.conn, "execution", "run_id", run_id=run, revision=revision, **values)

    def finish(self, run: UUID) -> None:
        self.conn.execute(
            "update execution set finished_at = clock_timestamp() where run_id = %s", [run]
        )

    def record(self, run: UUID, **values: Any) -> UUID:
        defaults: dict[str, Any] = {"sample_id": self.sample, "idempotency_key": str(uuid4())}
        row: UUID = insert(
            self.conn,
            "result",
            run_id=run,
            recorded_by=self.agent,
            data=Jsonb({"purity": 0.97}),
            **(defaults | values),
        )
        return row

    def event(self, **values: Any) -> int:
        defaults: dict[str, Any] = {
            "sample_id": self.sample,
            "kind": "weighed",
            "idempotency_key": str(uuid4()),
        }
        row: int = insert(self.conn, "sample_event", actor_id=self.agent, **(defaults | values))
        return row


@pytest.fixture
def lab(conn: Conn) -> Lab:
    return Lab(conn)


def test_a_run_goes_from_proposal_to_result(lab: Lab) -> None:
    lab.approve(lab.run)
    lab.start(lab.run)
    lab.finish(lab.run)
    assert lab.record(lab.run)


# 1. A run cannot start without an approval, and only a person can approve.


def test_start_without_approval(lab: Lab) -> None:
    with pytest.raises(errors.ForeignKeyViolation, match="is not approved"):
        lab.start(lab.run)


def test_agent_approves(lab: Lab) -> None:
    with pytest.raises(errors.ForeignKeyViolation):
        lab.approve(lab.run, approver_id=lab.agent)


def test_agent_approves_and_admits_it(lab: Lab) -> None:
    with pytest.raises(errors.CheckViolation):
        lab.approve(lab.run, approver_id=lab.agent, approver_kind="agent")


def test_agent_becomes_a_person(lab: Lab) -> None:
    with pytest.raises(errors.RestrictViolation):
        lab.conn.execute("update actor set kind = 'person' where id = %s", [lab.agent])


def test_agent_is_deleted_and_comes_back_as_a_person(lab: Lab) -> None:
    unused = insert(lab.conn, "actor", kind="agent", name="idle")
    with pytest.raises(errors.RestrictViolation):
        lab.conn.execute("delete from actor where id = %s", [unused])


def test_approval_is_backdated(lab: Lab) -> None:
    lab.approve(lab.run, created_at="2000-01-01")
    query = "select created_at > now() - interval '1 minute' from approval where run_id = %s"
    assert lab.conn.execute(query, [lab.run]).fetchone() == (True,)


def test_start_comes_before_the_approval_in_one_statement(lab: Lab) -> None:
    query = """
        with started as (
            insert into execution (run_id, revision, sample_id, instrument_id)
            values (%s, 1, %s, %s) returning run_id
        )
        insert into approval (run_id, revision, approver_id) select run_id, 1, %s from started
    """
    with pytest.raises(errors.ForeignKeyViolation):
        lab.conn.execute(query, [lab.run, lab.sample, lab.instrument, lab.person])


# 2. An approval covers one exact revision of the parameters.


def test_changed_run_needs_a_new_approval(lab: Lab) -> None:
    lab.approve(lab.run)
    lab.revise(lab.run, 2, celsius=1400)
    with pytest.raises(errors.ForeignKeyViolation, match="is not approved"):
        lab.start(lab.run, 2)


def test_old_approved_revision_cannot_start(lab: Lab) -> None:
    lab.approve(lab.run)
    lab.revise(lab.run, 2, celsius=1400)
    with pytest.raises(errors.ForeignKeyViolation, match="execution_uses_current_revision"):
        lab.start(lab.run, 1)


def test_run_goes_back_to_an_approved_revision(lab: Lab) -> None:
    lab.approve(lab.run)
    lab.revise(lab.run, 2, celsius=1400)
    with pytest.raises(errors.RestrictViolation):
        lab.conn.execute("update run set revision = 1 where id = %s", [lab.run])


def test_new_revision_is_current_at_once(lab: Lab) -> None:
    lab.revise(lab.run, 2)
    query = "select revision from run where id = %s"
    assert lab.conn.execute(query, [lab.run]).fetchone() == (2,)


def test_revision_is_slipped_in_below_the_current_one(lab: Lab) -> None:
    lab.revise(lab.run, 3)
    with pytest.raises(errors.RestrictViolation):
        lab.revise(lab.run, 2)


def test_approve_a_revision_that_does_not_exist_yet(lab: Lab) -> None:
    with pytest.raises(errors.ForeignKeyViolation):
        lab.approve(lab.run, 2)


def test_run_without_a_revision(lab: Lab) -> None:
    insert(lab.conn, "run", proposed_by=lab.agent, idempotency_key="empty")
    with pytest.raises(errors.ForeignKeyViolation, match="run_has_its_revision"):
        lab.conn.execute("set constraints all immediate")


def test_change_a_run_after_it_started(lab: Lab) -> None:
    lab.approve(lab.run)
    lab.start(lab.run)
    with pytest.raises(errors.ForeignKeyViolation, match="execution_uses_current_revision"):
        lab.revise(lab.run, 2, celsius=1400)


def test_start_on_another_instrument_than_approved(lab: Lab) -> None:
    lab.approve(lab.run)
    other = insert(lab.conn, "instrument", name=str(uuid4()))
    with pytest.raises(errors.ForeignKeyViolation, match="execution_matches_revision"):
        lab.start(lab.run, instrument_id=other)


# 3. Two runs never hold the same instrument at the same time.


def test_instrument_is_busy_until_the_run_finishes(lab: Lab) -> None:
    second = lab.propose()
    for run in (lab.run, second):
        lab.approve(run)
    lab.start(lab.run)
    with pytest.raises(errors.ExclusionViolation), lab.conn.transaction():
        lab.start(second)
    lab.finish(lab.run)
    lab.start(second)


def test_two_transactions_start_at_once(lab: Lab, database: str) -> None:
    second = lab.propose()
    for run in (lab.run, second):
        lab.approve(run)
    lab.conn.commit()

    def start_second() -> None:
        with psycopg.connect(database) as other:
            other.execute("set statement_timeout = '10s'")
            rival = object.__new__(Lab)
            rival.__dict__ = {**lab.__dict__, "conn": other}
            rival.start(second)

    lab.start(lab.run)
    with ThreadPoolExecutor(1) as pool:
        attempt = pool.submit(start_second)
        with psycopg.connect(database, autocommit=True) as watcher:
            waiting = "select count(*) from pg_locks where not granted"
            while not attempt.done() and watcher.execute(waiting).fetchone() == (0,):
                pass
        lab.conn.commit()
        with pytest.raises(errors.ExclusionViolation):
            attempt.result(timeout=15)


@pytest.mark.parametrize(
    "change",
    ["finished_at = null", "finished_at = clock_timestamp()", "started_at = '2000-01-01'"],
)
def test_rewrite_when_an_instrument_was_used(lab: Lab, change: str) -> None:
    lab.approve(lab.run)
    lab.start(lab.run)
    lab.finish(lab.run)
    with pytest.raises(errors.RestrictViolation):
        lab.conn.execute(f"update execution set {change}".encode())  # noqa: S608


def test_finish_moves_the_run_to_another_instrument(lab: Lab) -> None:
    lab.approve(lab.run)
    lab.start(lab.run)
    other = insert(lab.conn, "instrument", name="other")
    with pytest.raises(errors.RestrictViolation):
        lab.conn.execute("update execution set finished_at = now(), instrument_id = %s", [other])


def test_start_in_the_past_while_the_instrument_is_busy(lab: Lab) -> None:
    second = lab.propose()
    for run in (lab.run, second):
        lab.approve(run)
    lab.start(lab.run)
    with pytest.raises(errors.ExclusionViolation):
        lab.start(second, started_at="2000-01-01", finished_at="2000-01-02")


def test_finish_in_the_future(lab: Lab) -> None:
    lab.approve(lab.run)
    lab.start(lab.run)
    lab.conn.execute("update execution set finished_at = '2100-01-01'")
    row = lab.conn.execute("select finished_at <= clock_timestamp() from execution").fetchone()
    assert row == (True,)


# 4. Sample history is append-only. A correction points to an earlier event of the same sample.


def test_correction_points_to_the_old_event(lab: Lab) -> None:
    assert lab.event(corrects=lab.event())


def test_correction_of_another_sample(lab: Lab) -> None:
    other = insert(lab.conn, "sample", label=str(uuid4()))
    with pytest.raises(errors.ForeignKeyViolation):
        lab.event(sample_id=other, corrects=lab.event())


def test_event_corrects_a_later_one(lab: Lab) -> None:
    with pytest.raises(errors.CheckViolation):
        lab.event(corrects=lab.event() + 100)


def test_event_is_forged_into_the_past(lab: Lab) -> None:
    first = lab.event()
    forged = lab.event(id=-5, created_at="2000-01-01")
    query = (
        "select id > %s, created_at > now() - interval '1 minute' from sample_event where id = %s"
    )
    assert lab.conn.execute(query, [first, forged]).fetchone() == (True, True)


@pytest.mark.parametrize(
    "statement",
    [
        "update sample set label = 'x'",
        "update instrument set name = 'x'",
        "update actor set name = 'x'",
        "delete from sample",
        "delete from instrument",
        "delete from run",
    ],
)
def test_history_is_moved_by_renaming(lab: Lab, statement: str) -> None:
    with pytest.raises(errors.RestrictViolation):
        lab.conn.execute(statement.encode())


@pytest.mark.parametrize("table", ["run_revision", "approval", "sample_event", "result"])
@pytest.mark.parametrize(
    "statement", ["update {} set created_at = now()", "delete from {}", "truncate {} cascade"]
)
def test_rewrite_history(lab: Lab, table: str, statement: str) -> None:
    with pytest.raises(errors.RestrictViolation, match=f" on {table} "):
        lab.conn.execute(statement.format(table).encode())


@pytest.mark.parametrize("statement", ["delete from execution", "truncate execution cascade"])
def test_forget_an_execution(lab: Lab, statement: str) -> None:
    with pytest.raises(errors.RestrictViolation, match=" on execution "):
        lab.conn.execute(statement.encode())


# 5. Every result points to one run and one sample.


def test_result_of_a_run_that_never_started(lab: Lab) -> None:
    lab.approve(lab.run)
    with pytest.raises(errors.ForeignKeyViolation, match="result_matches_run"):
        lab.record(lab.run)


def test_result_for_another_sample(lab: Lab) -> None:
    lab.approve(lab.run)
    lab.start(lab.run)
    other = insert(lab.conn, "sample", label=str(uuid4()))
    with pytest.raises(errors.ForeignKeyViolation, match="result_matches_run"):
        lab.record(lab.run, sample_id=other)


# 6. Repeating a request with the same idempotency key changes nothing.


def twice(action: Callable[[], object]) -> None:
    action()
    with pytest.raises(errors.UniqueViolation):
        action()


def test_propose_twice(lab: Lab) -> None:
    twice(lambda: lab.propose(key="same"))


def test_revise_twice(lab: Lab) -> None:
    lab.revise(lab.run, 2, key="same")
    with pytest.raises(errors.UniqueViolation):
        lab.revise(lab.run, 3, key="same")


@pytest.mark.parametrize("column", ["idempotency_key = 'other'", "proposed_by = gen_random_uuid()"])
def test_release_a_used_key(lab: Lab, column: str) -> None:
    with pytest.raises(errors.RestrictViolation):
        lab.conn.execute(f"update run set {column}".encode())  # noqa: S608


def test_record_event_twice(lab: Lab) -> None:
    twice(lambda: lab.event(idempotency_key="same"))


def test_approve_twice(lab: Lab) -> None:
    twice(lambda: lab.approve(lab.run))


def test_start_twice(lab: Lab) -> None:
    lab.approve(lab.run)
    lab.start(lab.run)
    lab.finish(lab.run)
    with pytest.raises(errors.UniqueViolation):
        lab.start(lab.run)


def test_record_result_twice(lab: Lab) -> None:
    lab.approve(lab.run)
    lab.start(lab.run)
    twice(lambda: lab.record(lab.run, idempotency_key="same"))


@pytest.mark.parametrize(
    ("table", "column"),
    [
        ("run", "idempotency_key"),
        ("run_revision", "idempotency_key"),
        ("sample_event", "idempotency_key"),
        ("result", "idempotency_key"),
        ("result", "run_id"),
        ("result", "sample_id"),
    ],
)
def test_required_columns(conn: Conn, table: str, column: str) -> None:
    query = """
        select is_nullable from information_schema.columns
        where table_schema = 'public' and table_name = %s and column_name = %s
    """
    assert conn.execute(query, [table, column]).fetchone() == ("NO",)


def test_event_is_recorded_whatever_the_search_path(lab: Lab) -> None:
    lab.conn.execute("create temporary sequence sample_event_id start 1 minvalue -100")
    lab.conn.execute("select setval('pg_temp.sample_event_id', -50)")
    assert lab.event() > 0
