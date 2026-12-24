"""Build the public market page. Uses only sources that allow public display, and never the private profile."""

import datetime as dt
import shutil
from collections import Counter, defaultdict
from pathlib import Path

import psycopg
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .extract import RULES_VERSION

WEB = Path(__file__).with_name("web")
TREND_DAYS = 14
LEVELS = {"intern": "early", "new_grad": "early", "junior": "early", "mid": "mid", "senior": "senior", "not_stated": "unknown"}
CREDITS = {
    "himalayas": ("Himalayas", "https://himalayas.app"),
    "jobicy": ("Jobicy", "https://jobicy.com"),
}


def load_jobs(conn: psycopg.Connection) -> list[dict]:
    """Open public jobs. Jobs missing from the employer's own board are left out, because they are probably closed."""
    rows = conn.execute(
        "select j.title, j.company, j.location, j.url, j.posted_on, j.geo, j.geo_evidence, j.source, e.result"
        " from public_jobs j join extractions e on e.content_hash = j.content_hash and e.extractor = %s"
        " where j.employer_page <> 'missing' order by j.posted_on desc nulls last, j.company, j.title",
        (RULES_VERSION,),
    ).fetchall()
    jobs = []
    for row in rows:
        need = row["result"]
        proof = need["evidence"].get("years_min") or need["evidence"].get("seniority") or ""
        jobs.append({
            "title": row["title"], "company": row["company"], "place": row["location"][:90], "url": row["url"],
            "posted": row["posted_on"].isoformat() if row["posted_on"] else "", "geo": row["geo"],
            "level": LEVELS[need["seniority"]], "skills": need["skills"],
            "proof": proof[:140] if proof != row["title"] else "",
            "geo_proof": row["geo_evidence"][:140],
            "via": CREDITS[row["source"]][0] if row["source"] in CREDITS else "",
        })
    return jobs


def load_history(conn: psycopg.Connection) -> list[dict]:
    """Open public jobs at the end of each day with a good run."""
    return conn.execute(
        """
        with days as (select distinct started_at::date as day from runs where status in ('ok', 'warning'))
        select day, count(j.id) as open
        from days left join jobs j on j.is_public and j.first_seen::date <= day
            and (j.closed_at is null or j.closed_at::date > day)
        group by day order by day
        """
    ).fetchall()


def load_coverage(conn: psycopg.Connection) -> dict:
    last = conn.execute(
        "select id, finished_at from runs where status in ('ok', 'warning') order by id desc limit 1"
    ).fetchone()
    if not last:
        raise RuntimeError("No finished run yet. Run: job-radar collect")
    boards = conn.execute(
        "select count(*) as total, count(*) filter (where status = 'failed') as failed from board_runs r"
        " join boards b using (source, slug) where r.run_id = %s and b.is_direct",
        (last["id"],),
    ).fetchone()
    return {"updated": last["finished_at"], **boards}


def build(conn: psycopg.Connection, out: Path) -> dict:
    jobs, coverage, history = load_jobs(conn), load_coverage(conn), load_history(conn)
    levels = Counter(job["level"] for job in jobs)
    by_company: dict[str, Counter] = defaultdict(Counter)
    for job in jobs:
        by_company[job["company"]][job["level"]] += 1
    env = Environment(loader=FileSystemLoader(WEB), autoescape=select_autoescape(["html"]))
    html = env.get_template("page.html").render(
        jobs=jobs, levels=levels, companies=len(by_company), coverage=coverage, credits=CREDITS.values(),
        via=Counter(job["via"] for job in jobs if job["via"]),
        updated=f"{coverage['updated'].astimezone(dt.timezone(dt.timedelta(hours=3))):%B %d, %Y}".replace(" 0", " "),
        history=history if len(history) >= TREND_DAYS else [], days=len(history), trend_days=TREND_DAYS,
        started=f"{history[0]['day']:%B %d, %Y}".replace(" 0", " "),
        most_open=max(row["open"] for row in history) or 1,
    )
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(html, encoding="utf-8")
    for font in WEB.glob("*.woff2"):
        shutil.copyfile(font, out / font.name)  # contents only: Docker folders on Windows refuse permissions
    return {"jobs": len(jobs), "companies": len(by_company), **levels}
