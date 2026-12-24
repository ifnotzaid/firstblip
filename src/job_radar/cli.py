"""Command line. "job-radar run" does the whole day: collect, extract, page and private matches."""

import argparse
import logging
import os
import sys
import time
from pathlib import Path

import httpx

from . import ai, db, evaluate, extract, match, page, pipeline

COMMANDS = ["run", "collect", "extract", "page", "match", "ai", "schedule", "evaluate"]


def do_steps(steps: list[str], args: argparse.Namespace) -> bool:
    with db.connect() as conn:
        db.create_schema(conn)
        if "collect" in steps:
            result = pipeline.run(conn, pipeline.load_boards(args.boards))
            for check in result["checks"]:
                print("ok  " if check["passed"] else "WARN", check["name"], "-", check["detail"])
            print(f"Run {result['run_id']}: {result['status']}")
            if result["status"] == "failed":
                return False
        if "extract" in steps:
            print("Extracted", extract.extract_new(conn), "new texts")
        if "page" in steps:
            print("Page:", page.build(conn, args.site))
        if "match" in steps:
            if args.profile.exists():
                print("Matches:", match.write_report(conn, args.profile, args.profile.with_name("matches.md")))
            else:
                print("No private profile, so no matches were written.")
        if "ai" in steps:
            if ai.has_key():
                with httpx.Client() as client:
                    print("AI:", ai.extract_new(conn, client, args.ai_limit))
            else:
                print("No GEMINI_API_KEY, so the AI step was skipped.")
    return True


def is_due() -> bool:
    """True when the last good run is older than 20 hours, so a computer that was off catches up."""
    with db.connect() as conn:
        db.create_schema(conn)
        return not conn.execute(
            "select 1 from runs where status in ('ok', 'warning') and started_at > now() - interval '20 hours'"
        ).fetchone()


def keep_running(steps: list[str], args: argparse.Namespace) -> None:
    """Check every 30 minutes. A failed run is tried again at the next check."""
    while True:
        try:
            if is_due():
                do_steps(steps, args)
        except Exception:
            logging.exception("Daily run failed")
        sys.stdout.flush()
        time.sleep(1800)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(prog="job-radar", description=__doc__)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--boards", type=Path, default=Path("config/boards.json"))
    parser.add_argument("--profile", type=Path, default=Path(os.environ.get("JOB_RADAR_PROFILE", "private/profile.json")))
    parser.add_argument("--site", type=Path, default=Path("site"))
    parser.add_argument("--ai-limit", type=int, default=150, help="postings the AI may read in one run")
    parser.add_argument("--ai", action="store_true", help="evaluate the AI instead of the rules")
    args = parser.parse_args()
    everything = ["collect", "extract", "page", "match", "ai"]
    if args.command == "evaluate":
        print(evaluate.evaluate(Path("eval"), args.ai))
    elif args.command == "schedule":
        keep_running(everything, args)
    elif not do_steps(everything if args.command == "run" else [args.command], args):
        sys.exit(1)


if __name__ == "__main__":
    main()
