import datetime as dt

import httpx
import pytest

from job_radar import sources


def client(reply):
    return httpx.Client(transport=httpx.MockTransport(reply))


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(sources.time, "sleep", lambda seconds: None)


def test_lever():
    job = {
        "id": "a1", "text": "Data Engineer", "hostedUrl": "https://jobs.lever.co/x/a1", "createdAt": 1766534400000,
        "country": "TR", "categories": {"location": "Istanbul", "allLocations": ["Istanbul", "Ankara"]},
        "description": "<p>Hi</p>", "lists": [{"text": "You have", "content": "<li>SQL</li>"}], "workplaceType": "hybrid",
    }
    [posting] = sources.lever(client(lambda request: httpx.Response(200, json=[job])), "x")
    assert posting.location == "Istanbul | Ankara | Turkey"
    assert posting.description == "Hi\nYou have\nSQL"
    assert posting.posted_on == dt.date(2025, 12, 24)
    assert posting.remote is False


def test_greenhouse_asks_for_details_only_when_useful():
    listed = [
        {"id": 1, "title": "Data Engineer", "location": {"name": "Istanbul"}, "absolute_url": "https://x/1"},
        {"id": 2, "title": "Data Engineer", "location": {"name": "Paris"}, "absolute_url": "https://x/2"},
    ]
    asked = []

    def reply(request):
        asked.append(request.url.path)
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json={"jobs": listed})
        return httpx.Response(200, json=listed[0] | {"content": "&lt;p&gt;SQL&lt;/p&gt;"})

    postings = list(sources.greenhouse(client(reply), "x"))
    assert [p.description for p in postings] == ["SQL", ""]
    assert len(asked) == 2


def test_himalayas_keeps_the_required_link_and_skips_repeats():
    job = {
        "guid": "g", "title": "Developer", "applicationLink": "https://himalayas.app/j?utm_source=api",
        "companyName": "X", "locationRestrictions": [], "description": "", "pubDate": 1766534400, "expiryDate": 1769126400,
    }

    def reply(request):
        return httpx.Response(200, json={"jobs": [job] if request.url.params["page"] == "1" else []})

    [posting] = sources.himalayas(client(reply), "turkiye")
    assert posting.url == job["applicationLink"]
    assert posting.location == "Worldwide"
    assert posting.expires_on


def test_get_retries_then_works():
    replies = [httpx.Response(503), httpx.Response(429, headers={"Retry-After": "1"}), httpx.Response(200, json=[])]
    assert sources.get(client(lambda request: replies.pop(0)), "https://x").status_code == 200


def test_get_gives_up_on_missing_board():
    calls = []

    def reply(request):
        calls.append(1)
        return httpx.Response(404)

    with pytest.raises(httpx.HTTPStatusError):
        sources.get(client(reply), "https://x")
    assert len(calls) == 1
