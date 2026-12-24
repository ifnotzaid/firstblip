"""Rank open jobs for one person. Reads a private profile and writes a private report."""

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

from .extract import RULES_VERSION
from .rules import fold

STALE_DAYS = 180
STRONG = {"C1", "C2", "native"}
GROUPS = {
    "clear": "Clear matches",
    "intern": "Internships (check that graduates can apply)",
    "possible": "Possible matches (no experience level stated)",
    "stretch": "Stretch jobs (ask for a little more experience)",
    "unclear": "Remote, but not clear if Türkiye is allowed",
    "check": "Probably old or closed: check the employer's page first",
}


@dataclass
class Match:
    job: dict
    group: str
    score: int
    have: list[str]
    missing: list[str]
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def judge(job: dict, profile: dict, today: dt.date) -> Match | None:
    """Return None for a bad fit. Score: 60 for skills, 30 for level, 10 for a fresh posting, minus 15 for contractor work."""
    need = job["result"]
    years, level = need["years_min"], need["seniority"]
    # A junior title counts more than a number, which the rules can misread.
    if level == "senior" or ((years or 0) > profile["stretch_years"] and level not in ("new_grad", "junior")):
        return None
    have = [skill for skill in need["skills"] if skill in profile["skills"]]
    missing = [skill for skill in need["skills"] if skill not in profile["skills"]]
    early = level in ("new_grad", "junior") and (years or 0) <= profile["max_years"]
    if level == "intern":
        group, level_points = "intern", 15
    elif early:
        group, level_points = "clear", 30
    elif level == "not_stated":
        group, level_points = "possible", 15
    else:
        group, level_points = "stretch", 5
    # Few recognised skills say little, so a posting needs at least five for full marks.
    skill_points = 60 * len(have) / max(len(need["skills"]), 5)
    if group in ("possible", "stretch") and level not in ("new_grad", "junior") and (len(have) < 3 or len(have) < len(missing)):
        return None
    age = (today - job["posted_on"]).days if job["posted_on"] else None
    fresh_points = 10 if age is not None and age <= 30 else 5 if age is not None and age <= 90 else 0
    contractor_cut = 15 if need["hiring"] == "contractor" else 0
    score = round(skill_points + level_points + fresh_points - contractor_cut)
    match = Match(job, group, max(score, 0), have, missing)

    evidence = need["evidence"]
    if evidence.get("years_min") or evidence.get("seniority"):
        match.reasons.append(f"Level: {evidence.get('years_min') or evidence['seniority']}")
    match.reasons.append(f"Place: {job['geo_evidence']}")
    if need["hiring"] == "contractor":
        match.warnings.append(f"Contractor work: {evidence['hiring']}")
    elif need["hiring"] == "employer_of_record":
        match.reasons.append(f"Hires through an employer of record: {evidence['hiring']}")
    if profile["needs_work_permit"] and need["work_permit"] == "must_already_have":
        match.warnings.append(f"Work permit: {evidence['work_permit']}")
    weak = [name for name in need["languages"] if profile["languages"].get(name) not in STRONG]
    if weak:
        match.warnings.append("Mentions languages to check: " + ", ".join(weak))
    if job["employer_page"] == "missing":
        match.warnings.append("Not found on the employer's own job board")
    if age is not None and age > STALE_DAYS:
        match.warnings.append(f"Posted {age} days ago")
    if job["employer_page"] == "missing" or (age is not None and age > STALE_DAYS):
        match.group = "check"
    elif job["geo"] == "remote_unclear":
        match.group = "unclear"
    return match


def in_notes(company: str, notes: list[str]) -> str:
    """First line of the private notes that names the company, so nobody applies twice by accident."""
    name = fold(company).strip()
    if len(name) < 4:
        return ""
    pattern = re.compile(rf"\b{re.escape(name)}\b", re.I)
    return next((f"line {n}" for n, line in enumerate(notes, 1) if pattern.search(fold(line))), "")


def rank(conn: psycopg.Connection, profile: dict, today: dt.date | None = None) -> list[Match]:
    jobs = conn.execute(
        "select j.*, e.result from unique_jobs j join extractions e"
        " on e.content_hash = j.content_hash and e.extractor = %s",
        (RULES_VERSION,),
    ).fetchall()
    matches = [m for job in jobs if (m := judge(job, profile, today or dt.date.today()))]
    return sorted(matches, key=lambda m: (-m.score, m.job["company"], m.job["title"]))


def report(matches: list[Match], notes: list[str], since: dt.datetime | None, limit: int = 15) -> str:
    lines = ["# Your job matches", "", "Private file. Score: skills 60, level 30, freshness 10, contractor work -15.", ""]
    for group, heading in GROUPS.items():
        found = [m for m in matches if m.group == group]
        lines += [f"## {heading} ({len(found)})", ""]
        for m in found if group == "clear" else found[:limit]:
            job = m.job
            new = " **NEW**" if since and job["first_seen"] >= since else ""
            title = re.sub(r"[\[\]|]", " ", job["title"])
            lines.append(f"### {m.score}: [{title}]({job['url']}), {job['company']}{new}")
            lines.append(f"- {job['location'][:80] or 'Location not given'}; posted {job['posted_on'] or 'date not given'}")
            lines.append(f"- You have: {', '.join(m.have) or 'none of the listed skills'}")
            lines.append(f"- Missing: {', '.join(m.missing) or 'nothing we recognize'}")
            lines += [f"- {reason}" for reason in m.reasons]
            lines += [f"- CHECK: {warning}" for warning in m.warnings]
            if where := in_notes(job["company"], notes):
                lines.append(f"- Company is already in your application notes ({where})")
            lines.append("")
    return "\n".join(lines)


def write_report(conn: psycopg.Connection, profile_path: Path, out: Path) -> dict[str, int]:
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    notes_path = profile_path.parent / profile["notes_file"] if profile.get("notes_file") else None
    notes = notes_path.read_text(encoding="utf-8").splitlines() if notes_path and notes_path.is_file() else []
    runs = conn.execute("select started_at from runs where status in ('ok', 'warning') order by id desc limit 2").fetchall()
    matches = rank(conn, profile)
    out.write_text(report(matches, notes, runs[0]["started_at"] if len(runs) == 2 else None), encoding="utf-8")
    return {group: sum(m.group == group for m in matches) for group in GROUPS}
