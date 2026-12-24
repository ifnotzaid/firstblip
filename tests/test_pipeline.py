import datetime as dt

import pytest

from job_radar import pipeline
from job_radar.sources import Posting

BOARDS = {"lever": {"acme": "Acme"}}


def job(number=1, **changes):
    values = dict(
        external_id=str(number), title=f"Data Engineer {number}", location="Istanbul", url=f"https://x/{number}",
        description="SQL and Python", posted_on=dt.date(2026, 12, 1), raw={"n": number},
    )
    return Posting(**(values | changes))


def run(conn, postings, error=None, boards=BOARDS):
    def fetch(wanted):
        for source, slugs in wanted.items():
            for slug in slugs:
                yield source, slug, list(postings), error

    return pipeline.run(conn, boards, fetch)


def events(conn):
    return [row["event"] for row in conn.execute("select event from job_events order by id")]


def count(conn, table):
    return conn.execute(f"select count(*) as n from {table}").fetchone()["n"]


def test_running_twice_changes_nothing(conn):
    run(conn, [job(1), job(2)])
    run(conn, [job(1), job(2)])
    assert count(conn, "jobs") == count(conn, "raw_postings") == 2
    assert events(conn) == ["opened", "opened"]


def test_history_of_one_job(conn):
    run(conn, [job()])
    run(conn, [job(description="Now with Airflow")])
    run(conn, [])
    run(conn, [job()])
    assert events(conn) == ["opened", "changed", "closed", "reopened"]
    assert count(conn, "raw_postings") == 2


def test_failed_board_closes_nothing(conn):
    run(conn, [job()])
    result = run(conn, [], error="timeout")
    assert result["status"] == "failed"
    assert conn.execute("select closed_at from jobs").fetchone()["closed_at"] is None


def test_one_failed_board_does_not_stop_the_other(conn):
    def fetch(wanted):
        yield "lever", "bad", [], "404"
        yield "lever", "acme", [job()], None

    result = pipeline.run(conn, {"lever": {"acme": "Acme", "bad": "Bad"}}, fetch)
    assert result["status"] == "warning"
    assert count(conn, "jobs") == 1


def test_sudden_drop_waits_one_run_before_closing(conn):
    run(conn, [job(n) for n in range(10)])
    first = run(conn, [job(0)])
    assert "closed" not in events(conn)
    assert first["status"] == "warning"
    run(conn, [job(0)])
    assert events(conn).count("closed") == 9


def test_search_source_does_not_close_missing_jobs_at_once(conn):
    boards = {"himalayas": {"turkiye": ""}}
    run(conn, [job(company="Acme", remote=True)], boards=boards)
    run(conn, [], boards=boards)
    assert "closed" not in events(conn)
    conn.execute("update jobs set last_seen = now() - interval '8 days', first_seen = now() - interval '9 days'")
    run(conn, [], boards=boards)
    assert events(conn)[-1] == "closed"


def test_job_that_becomes_unwanted_is_closed_even_in_a_search_source(conn):
    boards = {"himalayas": {"turkiye": ""}}
    run(conn, [job(company="Acme", location="Worldwide", remote=True)], boards=boards)
    run(conn, [job(company="Acme", location="Worldwide", remote=True, description="US only")], boards=boards)
    assert events(conn)[-1] == "closed"


def test_expired_job_is_closed(conn):
    boards = {"himalayas": {"turkiye": ""}}
    run(conn, [job(company="Acme", remote=True, expires_on=dt.date(2020, 1, 1))], boards=boards)
    assert events(conn) == ["opened", "closed"]


def test_unwanted_and_unsafe_postings_are_skipped(conn):
    run(conn, [job(1, title="Sales Manager"), job(2, location="Paris"), job(3, url="javascript:alert(1)")])
    assert count(conn, "jobs") == 0


def test_null_characters_do_not_break_the_run(conn):
    run(conn, [job(description="SQL\x00", raw={"text": "a\x00b"})])
    assert count(conn, "jobs") == 1


def test_duplicates_prefer_the_employer_and_private_sources_stay_private(conn):
    boards = {"lever": {"acme": "Acme"}, "himalayas": {"turkiye": ""}, "freehire": {"turkiye": ""}}

    def fetch(wanted):
        yield "lever", "acme", [job(1)], None
        yield "himalayas", "turkiye", [job(1, company="ACME", remote=True), job(2, company="Acme", remote=True)], None
        yield "freehire", "turkiye", [job(3, company="Other")], None

    pipeline.run(conn, boards, fetch)
    rows = {r["title"]: r for r in conn.execute("select * from unique_jobs")}
    assert len(rows) == 3
    assert rows["Data Engineer 1"]["source"] == "lever"
    assert rows["Data Engineer 2"]["employer_page"] == "missing"
    assert rows["Data Engineer 3"]["employer_page"] == "unknown"
    assert {r["title"] for r in conn.execute("select title from public_jobs")} == {"Data Engineer 1", "Data Engineer 2"}


def test_two_runs_cannot_overlap(conn):
    import psycopg
    from conftest import TEST_URL

    with psycopg.connect(TEST_URL, autocommit=True) as other:
        other.execute("select pg_advisory_lock(%s)", (pipeline.LOCK,))
        with pytest.raises(RuntimeError):
            run(conn, [job()])


def test_unknown_source_is_refused(tmp_path):
    path = tmp_path / "boards.json"
    path.write_text('{"linkedin": {"x": ""}}')
    with pytest.raises(ValueError):
        pipeline.load_boards(path)


def test_schedule_is_due_only_without_a_recent_good_run(conn, monkeypatch):
    import psycopg
    from conftest import TEST_URL
    from psycopg.rows import dict_row

    from job_radar import cli

    monkeypatch.setattr(cli.db, "connect", lambda: psycopg.connect(TEST_URL, row_factory=dict_row, autocommit=True))
    assert cli.is_due()
    run(conn, [job()])
    assert not cli.is_due()
    conn.execute("update runs set started_at = now() - interval '21 hours'")
    assert cli.is_due()
