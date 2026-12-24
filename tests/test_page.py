import json
import re

import test_pipeline as tp

from job_radar import extract, page


def build(conn, tmp_path):
    extract.extract_new(conn)
    page.build(conn, tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    return html, json.loads(re.search(r'id="data">(.*?)</script>', html, re.S).group(1))


def test_private_source_never_reaches_the_page(conn, tmp_path):
    tp.run(conn, [tp.job(company="Secret Co")], boards={"freehire": {"turkiye": ""}})
    html, jobs = build(conn, tmp_path)
    assert jobs == []
    assert "Secret Co" not in html


def test_posting_text_cannot_break_the_page(conn, tmp_path):
    tp.run(conn, [tp.job(title="Junior Developer </script><script>alert(1)</script>")])
    html, jobs = build(conn, tmp_path)
    assert "<script>alert(1)" not in html
    assert jobs[0]["level"] == "early"


def test_himalayas_jobs_keep_credit_and_link(conn, tmp_path):
    tp.run(conn, [tp.job(company="Acme", remote=True, url="https://himalayas.app/x")], boards={"himalayas": {"turkiye": ""}})
    _, jobs = build(conn, tmp_path)
    assert jobs[0]["via"] == "Himalayas"
    assert jobs[0]["url"] == "https://himalayas.app/x"


def test_trend_waits_for_enough_days(conn, tmp_path):
    tp.run(conn, [tp.job()])
    assert 'class="hist"' not in build(conn, tmp_path)[0]
    conn.execute(
        "insert into runs (started_at, finished_at, status) select now() - n * interval '1 day', now(), 'ok'"
        " from generate_series(1, 13) n"
    )
    html, _ = build(conn, tmp_path)
    assert html.count("open jobs\"></i>") == 14
