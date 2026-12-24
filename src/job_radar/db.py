"""Database connection and schema setup."""

import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

DEFAULT_URL = "postgresql://radar:radar@127.0.0.1:5434/radar"


def connect() -> psycopg.Connection:
    url = os.environ.get("DATABASE_URL", DEFAULT_URL)
    return psycopg.connect(url, row_factory=dict_row, autocommit=True, connect_timeout=10)


def create_schema(conn: psycopg.Connection) -> None:
    conn.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
