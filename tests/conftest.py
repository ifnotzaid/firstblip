import os

import psycopg
import pytest
from psycopg.rows import dict_row

from job_radar import db

TEST_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://radar:radar@127.0.0.1:5434/radar_test")


@pytest.fixture(scope="session")
def database():
    """A separate test database, so tests never touch real data."""
    assert TEST_URL.endswith("_test")
    server, name = TEST_URL.rsplit("/", 1)
    with psycopg.connect(f"{server}/postgres", autocommit=True) as admin:
        if not admin.execute("select 1 from pg_database where datname = %s", (name,)).fetchone():
            admin.execute(f'create database "{name}"')
    with psycopg.connect(TEST_URL, row_factory=dict_row, autocommit=True) as conn:
        db.create_schema(conn)
        yield conn


@pytest.fixture
def conn(database):
    database.execute("truncate runs, boards, board_runs, raw_postings, jobs, job_events, extractions, quality_checks")
    return database
