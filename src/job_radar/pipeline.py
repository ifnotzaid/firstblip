"""One daily run: read every board, store what changed, close what disappeared, check the result."""

import hashlib
import json
import logging
import queue
import threading
from pathlib import Path

import httpx
import psycopg
from psycopg.types.json import Jsonb

from . import rules
from .sources import SOURCES, USER_AGENT, Posting, Source

log = logging.getLogger("job_radar")
LOCK = 7201  # any fixed number; stops two runs from overlapping
UNSEEN_DAYS = 7  # for search sources, where one missing result proves nothing


def load_boards(path: Path) -> dict[str, dict[str, str]]:
    boards = json.loads(path.read_text(encoding="utf-8"))
    unknown = set(boards) - set(SOURCES)
    if unknown:
        raise ValueError(f"Unknown sources in {path}: {', '.join(sorted(unknown))}")
    return boards


def fetch_all(boards: dict[str, dict[str, str]]):
    """Yield (source, slug, postings, error) as boards finish. Each source has its own small set of workers."""
    results: queue.Queue = queue.Queue()

    def work(name: str, todo: queue.Queue) -> None:
        with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60, follow_redirects=True) as client:
            while True:
                try:
                    slug = todo.get_nowait()
                except queue.Empty:
                    return
                try:
                    postings, error = list(SOURCES[name].read(client, slug)), None
                except Exception as problem:  # one broken board must not stop the others
                    postings, error = [], f"{type(problem).__name__}: {problem}"[:300]
                results.put((name, slug, postings, error))
                threading.Event().wait(SOURCES[name].pause)

    for name, slugs in boards.items():
        todo: queue.Queue = queue.Queue()
        for slug in slugs:
            todo.put(slug)
        for _ in range(min(SOURCES[name].lanes, len(slugs))):
            threading.Thread(target=work, args=(name, todo), daemon=True).start()
    for _ in range(sum(len(slugs) for slugs in boards.values())):
        yield results.get()


def content_hash(posting: Posting) -> str:
    parts = [posting.title, posting.location, posting.url, posting.description]
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def clean(value):
    """PostgreSQL text cannot hold null characters."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, dict):
        return {key: clean(item) for key, item in value.items()}
    if isinstance(value, list):
        return [clean(item) for item in value]
    return value


def store_board(
    conn: psycopg.Connection, run_id: int, name: str, slug: str, company: str, postings: list[Posting], error: str | None
) -> str:
    """Save one board in one transaction, so a crash never leaves it half written."""
    source: Source = SOURCES[name]
    with conn.transaction():
        if error:
            _log_board(conn, run_id, name, slug, "failed", 0, 0, error)
            return "failed"
        before = conn.execute(
            "select listed from board_runs where source = %s and slug = %s and status <> 'failed' and run_id <> %s"
            " order by run_id desc limit 1",
            (name, slug, run_id),
        ).fetchone()
        # A board that suddenly looks almost empty is probably broken. Wait one more run before closing jobs.
        suspicious = bool(before and before["listed"] >= 5 and len(postings) < 0.3 * before["listed"])
        kept = []
        for posting in postings:
            job_id = _store_posting(conn, run_id, name, slug, company, source, posting)
            if job_id:
                kept.append(job_id)
        if not suspicious:
            board = "source = %s and slug = %s and id <> all(%s)"
            if source.complete:
                _close(conn, run_id, board, (name, slug, kept))
            else:
                # Still listed but no longer wanted (the text or our rules changed), or not seen for a while.
                listed = [posting.external_id for posting in postings]
                gone = f"(external_id = any(%s) or last_seen < now() - interval '{UNSEEN_DAYS} days')"
                _close(conn, run_id, f"{board} and {gone}", (name, slug, kept, listed))
            conn.execute(
                "update boards set title_keys = %s, read_at = now() where source = %s and slug = %s",
                (sorted({rules.title_key(p.title) for p in postings}), name, slug),
            )
        status = "suspicious" if suspicious else "ok"
        _log_board(conn, run_id, name, slug, status, len(postings), len(kept), None)
        return status


def _log_board(conn, run_id, name, slug, status, listed, kept, error) -> None:
    conn.execute(
        "insert into board_runs values (%s, %s, %s, %s, %s, %s, %s)",
        (run_id, name, slug, status, listed, kept, error),
    )


def _store_posting(conn, run_id, name, slug, company, source: Source, posting: Posting) -> int | None:
    for field in ("external_id", "title", "location", "url", "description", "company"):
        setattr(posting, field, clean(getattr(posting, field) or "").strip())
    if not posting.url.startswith(("https://", "http://")) or not posting.external_id:
        return None
    if not rules.is_tech(posting.title):
        return None
    label = rules.classify(posting.title, posting.location, posting.description, posting.remote)
    if not label:
        return None
    name_shown = company or posting.company or slug
    digest = content_hash(posting)
    conn.execute(
        "insert into raw_postings (source, slug, external_id, content_hash, payload) values (%s, %s, %s, %s, %s)"
        " on conflict do nothing",
        (name, slug, posting.external_id, digest, Jsonb(clean(posting.raw))),
    )
    old = conn.execute(
        "select id, content_hash, closed_at from jobs where source = %s and slug = %s and external_id = %s",
        (name, slug, posting.external_id),
    ).fetchone()
    job_id = conn.execute(
        """
        insert into jobs (source, slug, external_id, content_hash, company, company_key, title, title_key, location,
                          url, posted_on, expires_on, description, is_remote, geo, geo_evidence, is_public, is_direct)
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        on conflict (source, slug, external_id) do update set
            content_hash = excluded.content_hash, company = excluded.company, company_key = excluded.company_key,
            title = excluded.title, title_key = excluded.title_key, location = excluded.location, url = excluded.url,
            posted_on = excluded.posted_on, expires_on = excluded.expires_on, description = excluded.description,
            is_remote = excluded.is_remote, geo = excluded.geo, geo_evidence = excluded.geo_evidence,
            is_public = excluded.is_public, is_direct = excluded.is_direct, last_seen = now(), closed_at = null
        returning id
        """,
        (
            name, slug, posting.external_id, digest, name_shown, rules.company_key(name_shown), posting.title,
            rules.title_key(posting.title), posting.location, posting.url, posting.posted_on, posting.expires_on,
            posting.description, label[0] != "in_turkiye", *label, source.public, source.direct,
        ),
    ).fetchone()["id"]
    if not old:
        event = "opened"
    elif old["closed_at"]:
        event = "reopened"
    elif old["content_hash"] != digest:
        event = "changed"
    else:
        return job_id
    _event(conn, job_id, run_id, event)
    return job_id


def _event(conn, job_id: int, run_id: int, event: str) -> None:
    conn.execute(
        "insert into job_events (job_id, run_id, event) values (%s, %s, %s) on conflict do nothing",
        (job_id, run_id, event),
    )


def _close(conn, run_id: int, where: str, values: tuple) -> None:
    closed = conn.execute(
        f"update jobs set closed_at = now() where closed_at is null and {where} returning id", values
    ).fetchall()
    for row in closed:
        _event(conn, row["id"], run_id, "closed")


def check_quality(conn: psycopg.Connection, run_id: int) -> list[dict]:
    """Checks that would catch a silent problem. A failed check marks the run as a warning."""

    def one(sql: str, *values) -> int:
        return next(iter(conn.execute(sql, values).fetchone().values())) or 0

    boards = one("select count(*) from board_runs where run_id = %s", run_id)
    failed = one("select count(*) from board_runs where run_id = %s and status = 'failed'", run_id)
    dead = conn.execute(
        "select source from board_runs where run_id = %s group by source having bool_and(status = 'failed')", (run_id,)
    ).fetchall()
    odd = one("select count(*) from board_runs where run_id = %s and status = 'suspicious'", run_id)
    kept = one("select sum(kept) from board_runs where run_id = %s", run_id)
    kept_before = one(
        "select sum(kept) from board_runs where run_id ="
        " (select max(id) from runs where id < %s and status in ('ok', 'warning'))",
        run_id,
    )
    future = one("select count(*) from jobs where closed_at is null and posted_on > current_date + 1")
    empty = one(
        "select count(*) from jobs where closed_at is null and description = '' and source <> 'breezy'"
    )
    open_jobs = one("select count(*) from jobs where closed_at is null")
    checks = [
        ("boards_read", failed <= 0.2 * boards, f"{failed} of {boards} boards failed"),
        ("no_dead_source", not dead, "all boards failed for: " + (", ".join(d["source"] for d in dead) or "none")),
        ("no_sudden_drop", odd == 0, f"{odd} boards suddenly lost most of their jobs"),
        ("volume", kept >= 0.7 * kept_before, f"{kept} jobs kept, {kept_before} in the run before"),
        ("dates", future == 0, f"{future} open jobs have a posting date in the future"),
        ("descriptions", empty <= 0.05 * max(open_jobs, 1), f"{empty} of {open_jobs} open jobs have no description"),
    ]
    for name, passed, detail in checks:
        conn.execute("insert into quality_checks values (%s, %s, %s, %s)", (run_id, name, passed, detail))
    return [{"name": name, "passed": passed, "detail": detail} for name, passed, detail in checks]


def run(conn: psycopg.Connection, boards: dict[str, dict[str, str]], fetch=fetch_all) -> dict:
    if not conn.execute("select pg_try_advisory_lock(%s) as ok", (LOCK,)).fetchone()["ok"]:
        raise RuntimeError("Another run is still going.")
    try:
        # A run that is still marked as running here was interrupted.
        conn.execute("update runs set status = 'failed', finished_at = now() where status = 'running'")
        run_id = conn.execute("insert into runs default values returning id").fetchone()["id"]
        for name, slugs in boards.items():
            for slug, company in slugs.items():
                conn.execute(
                    "insert into boards (source, slug, company, company_key, is_direct) values (%s, %s, %s, %s, %s)"
                    " on conflict (source, slug) do update set company = excluded.company,"
                    " company_key = excluded.company_key, is_direct = excluded.is_direct",
                    (name, slug, company, rules.company_key(company), SOURCES[name].direct),
                )
        for name, slug, postings, error in fetch(boards):
            try:
                status = store_board(conn, run_id, name, slug, boards[name][slug], postings, error)
            except Exception as problem:  # bad data from one board must not stop the others
                error = f"{type(problem).__name__}: {problem}"[:300]
                status = store_board(conn, run_id, name, slug, "", [], error)
            log.info("%-11s %-45s %-10s %4d listed %s", name, slug, status, len(postings), error or "")
        _close(conn, run_id, "expires_on < current_date", ())
        checks = check_quality(conn, run_id)
        read = conn.execute(
            "select count(*) as n from board_runs where run_id = %s and status <> 'failed'", (run_id,)
        ).fetchone()["n"]
        status = "failed" if not read else "ok" if all(c["passed"] for c in checks) else "warning"
        conn.execute("update runs set status = %s, finished_at = now() where id = %s", (status, run_id))
        return {"run_id": run_id, "status": status, "checks": checks}
    finally:
        conn.execute("select pg_advisory_unlock(%s)", (LOCK,))
