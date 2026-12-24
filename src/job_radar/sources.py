"""Readers for public job-board APIs. Each one turns a board into a list of Posting objects."""

import datetime as dt
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

import httpx

from .rules import is_tech, mentions_turkiye, to_text

USER_AGENT = "job-radar/0.1"


@dataclass
class Posting:
    external_id: str
    title: str
    location: str
    url: str
    description: str
    company: str = ""
    posted_on: dt.date | None = None
    remote: bool | None = None
    expires_on: dt.date | None = None
    raw: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Source:
    read: Callable
    pause: float = 0.3  # seconds between requests in one lane
    lanes: int = 3
    direct: bool = True  # the employer's own board
    public: bool = True  # terms allow showing the job on a public page
    complete: bool = True  # a missing job means it was removed


def get(client: httpx.Client, url: str, pause: float = 0.0, **params) -> httpx.Response:
    """GET with two retries. Waits when the server says so."""
    for attempt in range(3):
        try:
            response = client.get(url, params=params or None)
            if response.status_code == 429 or response.status_code >= 500:
                response.raise_for_status()
            break
        except (httpx.TransportError, httpx.HTTPStatusError) as error:
            if attempt == 2:
                raise
            reply = getattr(error, "response", None)
            wait = reply.headers.get("Retry-After", "") if reply is not None else ""
            time.sleep(min(int(wait), 30) if wait.isdigit() else 2 * (attempt + 1))
    response.raise_for_status()
    time.sleep(pause)
    return response


def day(value) -> dt.date | None:
    """Dates arrive as ISO text, seconds or milliseconds."""
    if not value:
        return None
    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 1e11 else value
        return dt.datetime.fromtimestamp(seconds, dt.UTC).date()
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def join(*places) -> str:
    return " | ".join(dict.fromkeys(str(p).strip() for p in places if p and str(p).strip()))


def lever(client, slug) -> Iterator[Posting]:
    for job in get(client, f"https://api.lever.co/v0/postings/{slug}", mode="json").json():
        where = job.get("categories") or {}
        parts = [job.get("description", "")]
        parts += [f"<p>{item['text']}</p>{item['content']}" for item in job.get("lists", [])]
        parts.append(job.get("additional", ""))
        country = "Turkey" if job.get("country") == "TR" else ""
        yield Posting(
            job["id"], job["text"], join(where.get("location"), *(where.get("allLocations") or []), country),
            job["hostedUrl"], to_text("".join(parts)), posted_on=day(job.get("createdAt")),
            remote=job.get("workplaceType") == "remote", raw=job,
        )


def greenhouse(client, slug) -> Iterator[Posting]:
    base = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
    for job in get(client, base).json()["jobs"]:
        place = (job.get("location") or {}).get("name") or ""
        # The full text is a separate request, so only ask for jobs that could matter.
        wanted = mentions_turkiye(place, job["title"]) or any(
            word in place.lower() for word in ("remote", "home based", "worldwide", "global", "emea", "anywhere")
        )
        text = ""
        if wanted and is_tech(job["title"]):
            job = get(client, f"{base}/{job['id']}", pause=0.1).json()
            text = to_text(job.get("content"))
        yield Posting(
            str(job["id"]), job["title"], place, job["absolute_url"], text,
            company=job.get("company_name") or "", posted_on=day(job.get("first_published")), raw=job,
        )


def ashby(client, slug) -> Iterator[Posting]:
    for job in get(client, f"https://api.ashbyhq.com/posting-api/job-board/{slug}").json()["jobs"]:
        others = [place.get("location") for place in job.get("secondaryLocations") or []]
        yield Posting(
            job["id"], job["title"], join(job.get("location"), *others), job["jobUrl"],
            to_text(job.get("descriptionHtml")), posted_on=day(job.get("publishedAt")),
            # isRemote is also true for hybrid jobs, so use the exact field when it is there.
            remote=job["workplaceType"] == "Remote" if job.get("workplaceType") else job.get("isRemote"), raw=job,
        )


def workable(client, slug) -> Iterator[Posting]:
    url = f"https://apply.workable.com/api/v1/widget/accounts/{slug}"
    board = get(client, url, details="true").json()
    for job in board["jobs"]:
        places = [f"{p.get('city') or ''} {p.get('country') or ''}" for p in job.get("locations") or [job]]
        yield Posting(
            job["shortcode"], job["title"], join(*places), job["url"], to_text(job.get("description")),
            company=board.get("name") or "", posted_on=day(job.get("published_on")),
            remote=job.get("telecommuting"), raw=job,
        )


def recruitee(client, slug) -> Iterator[Posting]:
    host = slug if "." in slug else f"{slug}.recruitee.com"
    for job in get(client, f"https://{host}/api/offers/").json()["offers"]:
        places = [f"{p.get('city') or ''} {p.get('country') or ''}" for p in job.get("locations") or []]
        yield Posting(
            str(job["id"]), job["title"], join(job.get("location"), job.get("country"), *places),
            job["careers_url"], to_text((job.get("description") or "") + (job.get("requirements") or "")),
            company=job.get("company_name") or "", posted_on=day(job.get("published_at")),
            remote=job.get("remote"), raw=job,
        )


def teamtailor(client, slug) -> Iterator[Posting]:
    host = slug if "." in slug else f"{slug}.teamtailor.com"
    ns = "{https://teamtailor.com/locations}"
    for item in ET.fromstring(get(client, f"https://{host}/jobs.rss").content).iter("item"):
        places = [f"{p.findtext(ns + 'city') or ''} {p.findtext(ns + 'country') or ''}" for p in item.iter(ns + "location")]
        mode = item.findtext("remoteStatus") or item.findtext(ns + "remoteStatus") or ""
        yield Posting(
            item.findtext("guid") or item.findtext("link"), item.findtext("title") or "", join(*places),
            item.findtext("link") or "", to_text(item.findtext("description")), remote=mode == "fully",
            raw={"xml": ET.tostring(item, encoding="unicode")},
        )


def breezy(client, slug) -> Iterator[Posting]:
    for job in get(client, f"https://{slug}.breezy.hr/json").json():
        place = job.get("location") or {}
        yield Posting(
            job["id"], job["name"], join(place.get("name"), (place.get("country") or {}).get("name")), job["url"],
            "", company=(job.get("company") or {}).get("name") or "", posted_on=day(job.get("published_date")),
            remote=place.get("is_remote"), raw=job,
        )


PHRASES = ("software engineer", "developer", "data engineer", "data analyst", "machine learning", "AI engineer")


def himalayas(client, slug) -> Iterator[Posting]:
    """Search results for a few phrases. The API has no full list for one country."""
    seen = set()
    for phrase in PHRASES:
        for level in ("Entry-level", "Mid-level"):
            for page in range(1, 4):
                found = get(
                    client, "https://himalayas.app/jobs/api/search", pause=1.2, q=phrase, country="TR",
                    seniority=level, ai_training="hide", page=page,
                ).json()["jobs"]
                for job in found:
                    if job["guid"] in seen:
                        continue
                    seen.add(job["guid"])
                    countries = job.get("locationRestrictions") or []
                    place = ", ".join(countries) or "Worldwide"
                    if len(countries) > 5:
                        place = f"Remote: Türkiye and {len(countries) - 1} other countries"
                    yield Posting(
                        job["guid"], job["title"], place, job["applicationLink"], to_text(job.get("description")),
                        company=job["companyName"], posted_on=day(job.get("pubDate")), remote=True,
                        expires_on=day(job.get("expiryDate")), raw=job,
                    )
                if not found:
                    break


def jobicy(client, slug) -> Iterator[Posting]:
    for job in get(client, "https://jobicy.com/api/jobs", count=100, geo=slug).json()["jobs"]:
        yield Posting(
            str(job["id"]), job["jobTitle"], job.get("jobGeo") or "", job["url"], to_text(job.get("jobDescription")),
            company=job["companyName"], posted_on=day(job.get("pubDate")), remote=True, raw=job,
        )


FREEHIRE = {
    "turkiye": {"countries": "tr"},
    "worldwide-junior": {"regions": "global", "work_mode": "remote", "seniority": "junior,middle,intern"},
}
DIRECT = {"lever", "greenhouse", "ashby", "workable", "recruitee", "teamtailor", "breezy"}


def freehire(client, slug) -> Iterator[Posting]:
    """Personal use only: these jobs never reach the public page. LinkedIn and Kariyer.net copies are left out."""
    offset, total = 0, 1
    while offset < min(total, 3000):
        page = get(
            client, "https://freehire.me/api/v1/agent/jobs/search", pause=0.7, is_tech="tech",
            source_type="ats,company", description_format="text", limit=100, offset=offset, **FREEHIRE[slug],
        ).json()
        total, offset = page["meta"]["total"], offset + 100
        for job in page["data"]:
            if job["source"] in DIRECT:
                continue
            company = job["company"]
            if re.search(r"\.(?:com|net|io|org|co|ai)$", company):  # "careers.example.com" is Example
                company = company.split(".")[-2].title()
            # Long country lists come from freehire's own guess about a region, not from the employer.
            place = job.get("location") or ("Türkiye" if job.get("countries") == ["tr"] else "")
            yield Posting(
                job["public_slug"], job["title"], place, f"https://freehire.me/jobs/{job['public_slug']}",
                to_text(job.get("description")), company=company, posted_on=day(job.get("posted_at")),
                remote=job.get("work_mode") == "remote", raw=job,
            )


SOURCES = {
    "lever": Source(lever, pause=1.0, lanes=1),  # robots.txt asks for one request per second
    "greenhouse": Source(greenhouse),
    "ashby": Source(ashby),
    "workable": Source(workable, lanes=2),
    "recruitee": Source(recruitee),
    "teamtailor": Source(teamtailor),
    "breezy": Source(breezy, lanes=2),
    "himalayas": Source(himalayas, lanes=1, direct=False, complete=False),
    "jobicy": Source(jobicy, lanes=1, direct=False, complete=False),
    "freehire": Source(freehire, lanes=1, direct=False, public=False, complete=False),
}
