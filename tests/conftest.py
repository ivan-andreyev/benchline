from collections.abc import Iterator
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from benchline.db import DATABASE_URL, migrate


@pytest.fixture(scope="session")
def database() -> Iterator[str]:
    """A fresh migrated database. No database means a failed run, never a skipped one."""
    name = sql.Identifier(f"test_{uuid4().hex}")
    try:
        admin = psycopg.connect(DATABASE_URL, autocommit=True, connect_timeout=5)
    except psycopg.OperationalError as error:
        pytest.exit(f"No PostgreSQL. Run: docker compose up -d --wait\n{error}", returncode=1)
    with admin:
        admin.execute(sql.SQL("create database {}").format(name))
        url = make_conninfo(DATABASE_URL, dbname=name.as_string(admin).strip('"'))
        try:
            migrate(url)
            yield url
        finally:
            admin.execute(sql.SQL("drop database {} with (force)").format(name))


@pytest.fixture
def conn(database: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(database) as connection:
        yield connection
        connection.rollback()
