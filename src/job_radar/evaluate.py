"""Score the extraction against hand-checked labels.

The posting texts belong to the employers, so eval/postings.json is not in the repo. The labels are.
"""

import json
import time
from pathlib import Path

import httpx

from . import ai, rules
from .extract import RULES_VERSION, Extraction, extract

LEVELS = {"intern": "early", "new_grad": "early", "junior": "early", "mid": "mid", "senior": "senior", "not_stated": "unknown"}
FIELDS = ["years_min", "level", "geo", "work_permit", "hiring", "languages"]
SILENT = (None, "not_stated", "unknown", [])


def predict(job: dict, result: Extraction) -> dict:
    label = rules.classify(job["title"], job["location"], job["description"], job["remote"])
    return {
        "years_min": result.years_min, "level": LEVELS[result.seniority], "geo": label[0] if label else "not_open",
        "work_permit": result.work_permit, "hiring": result.hiring, "languages": sorted(result.languages),
    }


def read_with_ai(jobs: list[dict]) -> list[Extraction]:
    """Any error stops the evaluation, so a score never hides a posting the AI could not read."""
    results = []
    with httpx.Client() as client:
        for job in jobs:
            results.append(ai.ask(client, job["title"], job["location"], job["description"]))
            time.sleep(ai.PAUSE)
    return results


def evaluate(folder: Path, use_ai: bool = False) -> str:
    data = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
    texts = {
        (job["source"], job["slug"], job["external_id"]): job
        for job in json.loads((folder / "postings.json").read_text(encoding="utf-8"))
    }
    jobs = [texts[item["source"], item["slug"], item["external_id"]] for item in data["jobs"]]
    if use_ai:
        results = read_with_ai(jobs)
    else:
        results = [extract(job["title"], job["location"], job["description"], job["remote"]) for job in jobs]
    pairs = [(item, predict(job, result)) for item, job, result in zip(data["jobs"], jobs, results, strict=True)]
    lines = [
        f"# Extraction check: {ai.version() if use_ai else RULES_VERSION}", "",
        f"{len(pairs)} labeled postings, label status: {data['status']}.", "",
        "| Field | Correct | Correct when the posting says it | Correct when it says nothing |", "|---|---|---|---|",
    ]
    errors = []
    for field in FIELDS:
        said = [(i, p) for i, p in pairs if i["labels"][field] not in SILENT]
        silent = [(i, p) for i, p in pairs if i["labels"][field] in SILENT]
        right = [sum(i["labels"][field] == p[field] for i, p in group) for group in (pairs, said, silent)]
        lines.append(f"| {field} | {right[0]}/{len(pairs)} | {right[1]}/{len(said)} | {right[2]}/{len(silent)} |")
        errors += [
            f"- {field}: {i['company']}, {i['title'][:50]}: said {p[field]}, should be {i['labels'][field]}"
            for i, p in pairs if i["labels"][field] != p[field]
        ]
    return "\n".join([*lines, "", "## Mistakes", "", *errors, ""])
