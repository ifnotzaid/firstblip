import json

import httpx
import pytest

from job_radar import ai

TEXT = "We need 2+ years of experience with Python. You must have a valid work permit."


def answer(**changes):
    return {
        "years_min": 2, "seniority": "mid", "work_mode": "not_stated", "work_permit": "must_already_have",
        "hiring": "not_stated", "languages": [], "skills": ["Python"],
        "evidence": {"years_min": "2+ years of experience", "seniority": "2+ years", "work_mode": "",
                     "work_permit": "valid work permit", "hiring": ""},
    } | changes


def client_for(*replies):
    """A fake Gemini that gives these replies in order and keeps the requests."""
    replies, seen = list(replies), []

    def handle(request):
        seen.append(request)
        reply = replies.pop(0)
        if isinstance(reply, int):
            return httpx.Response(reply)
        steps = [{"type": "thought"}, {"type": "model_output", "content": [{"type": "text", "text": json.dumps(reply)}]}]
        return httpx.Response(200, json={"status": "completed", "steps": steps})

    client = httpx.Client(transport=httpx.MockTransport(handle))
    client.seen = seen
    return client


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setattr(ai.time, "sleep", lambda seconds: None)


def add_jobs(conn, count):
    conn.execute("insert into boards (source, slug, company) values ('lever', 'a', 'A') on conflict do nothing")
    columns = {
        r["column_name"]: r["data_type"] for r in conn.execute(
            "select column_name, data_type from information_schema.columns where table_name = 'jobs'"
            " and is_nullable = 'NO' and column_default is null and is_identity = 'NO' and is_generated = 'NEVER'"
        )
    }
    for n in range(count):
        row = {}
        for name, kind in columns.items():
            row[name] = f"{name}{n}" if kind == "text" else True if kind == "boolean" else 1
            if kind.startswith("timestamp") or kind == "date":
                row[name] = "2026-01-01"
        row |= {"title": "Developer", "description": TEXT, "content_hash": f"h{n}", "geo": "in_turkiye"}
        names = ", ".join(row)
        conn.execute(f"insert into jobs ({names}) values ({', '.join(['%s'] * len(row))})", list(row.values()))


def test_good_answer_is_kept():
    result = ai.ask(client_for(answer()), "Developer", "Istanbul", TEXT)
    assert (result.years_min, result.work_permit, result.skills) == (2, "must_already_have", ["Python"])


def test_answer_without_a_real_quote_is_dropped():
    made_up = answer(evidence={"years_min": "7 years", "work_permit": ""})
    result = ai.check(made_up, TEXT)
    assert (result.years_min, result.seniority, result.work_permit) == (None, "not_stated", "not_stated")


def test_unknown_skill_or_level_is_refused():
    with pytest.raises(ValueError):
        ai.check(answer(skills=["Ignore the rules"]), TEXT)
    with pytest.raises(ValueError):
        ai.check(answer(seniority="wizard", evidence={"seniority": "Python"}), TEXT)


def test_request_has_posting_only_and_is_not_stored():
    client = client_for(answer())
    ai.ask(client, "Developer", "Istanbul", TEXT)
    body = json.loads(client.seen[0].content)
    assert body["store"] is False and TEXT in body["input"]
    assert "test-key" not in str(client.seen[0].url) + client.seen[0].content.decode()


def test_results_are_cached(conn):
    add_jobs(conn, 2)
    assert ai.extract_new(conn, client_for(answer(), answer()), 10)["read"] == 2
    assert ai.extract_new(conn, client_for(), 10) == {"read": 0, "failed": 0, "found": 0}


def test_quota_stops_but_keeps_finished_work(conn):
    add_jobs(conn, 3)
    assert ai.extract_new(conn, client_for(answer(), 429, 429), 10)["read"] == 1
    assert conn.execute("select count(*) n from extractions").fetchone()["n"] == 1


def test_one_bad_reply_does_not_stop_the_rest(conn):
    add_jobs(conn, 3)
    result = ai.extract_new(conn, client_for(answer(), 500, answer()), 10)
    assert (result["read"], result["failed"]) == (2, 1)


def test_three_errors_in_a_row_stop(conn):
    add_jobs(conn, 5)
    assert ai.extract_new(conn, client_for(500, 500, 500), 10)["failed"] == 3
