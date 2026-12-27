#!/usr/bin/env python3
"""Ask GitHub again for a Mac when it had none for CI's tests.

GitHub ends a job that found no Mac in about 15 minutes, before its first step, and marks the commit as failed
though nothing was tested. .github/workflows/ask-again.yml runs this whenever CI fails:

  python3 scripts/ask_again.py 51863110377             # ask, if want of a Mac is all that failed that run
  python3 scripts/ask_again.py 51863110377 --dry-run   # say what it would do, and change nothing

It asks when the optional checks (audit.OPTIONAL_CHECKS) alone kept the run from passing, and none of them had a
machine. A test that failed on a Mac is never run again, so it stays red. After TRIES tries it asks once more, and
the job's own `if:` in ci.yml then skips it: GitHub shows it as skipped, and the commit is no longer marked as failed.

It exits 0 when it asked, and when there was nothing to ask. It exits 2 when it could not run. It reads
GITHUB_REPOSITORY and GITHUB_TOKEN as audit.py does, and prints a name from GitHub only through clean().

Why, and what its token can do: docs/development/decisions/0088-ask-again-for-a-mac.md.
"""

from __future__ import annotations

import argparse
import http.client
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves the script's own folder out

import audit

TRIES = 4  # times that the tests wait for a Mac, about 15 minutes each; ci.yml skips the job after them


def had_no_machine(job: dict[str, Any]) -> bool:
    return job.get("conclusion") == "cancelled" and not job.get("steps")


def why_not(run: dict[str, Any], jobs: list[dict[str, Any]]) -> str:
    """Why this run is left as it is, or "" when only want of a Mac failed it. `jobs` holds those of every attempt.

    A run that a newer push or a person stopped ends as cancelled, though its Mac job had no machine either.
    """
    if run["status"] != "completed":
        return "it is going again already"
    if run["conclusion"] != "failure":
        return f"it ended as {audit.clean(run['conclusion'])}, and only a run that failed is asked for again"
    ended_badly = [
        j for j in jobs if j["run_attempt"] == run["run_attempt"] and j["conclusion"] not in (*audit.PASSED, "skipped")
    ]
    others = [audit.clean(j["name"]) for j in ended_badly if not (audit.is_optional(j["name"]) and had_no_machine(j))]
    if others or not ended_badly:
        return f"more than a missing Mac failed it: {', '.join(others) or 'no job says what'}"
    if any(audit.is_optional(j["name"]) and audit.optional_result(j) not in ("", *audit.PASSED) for j in jobs):
        return "the tests failed on a Mac in an earlier try, which has to stay in sight"
    if run["run_attempt"] > TRIES and run["triggering_actor"]["login"] == audit.BOT:
        return f"GitHub had no Mac in {TRIES} tries, and the ci.yml of its commit does not skip the job"
    return ""


def newer_run(gh: audit.Client, repo: str, run: dict[str, Any]) -> str:
    """Why a pull request's run is left alone when a newer push has one: they share a concurrency group in ci.yml, so
    asking for the old run would stop the new one. Every run on main has a group of its own."""
    if run["event"] != "pull_request":
        return ""
    listed = gh.get(
        f"/repos/{repo}/actions/workflows/{int(run['workflow_id'])}/runs",
        event="pull_request",
        branch=run["head_branch"],
        per_page=100,
    )["workflow_runs"]
    # GitHub matches the branch by name alone, and two forks can each have one of that name.
    newer = [r for r in listed if r["run_number"] > run["run_number"] and fork_of(r) == fork_of(run)]
    return f"run {int(newer[0]['id'])} of the same branch is newer" if newer else ""


def fork_of(run: dict[str, Any]) -> object:
    """The repository a pull request's branch is in, or None once that has been deleted."""
    return (run["head_repository"] or {}).get("id")


def ask(gh: audit.Client, repo: str, run_id: int) -> str:
    """Start the Mac job of this run again if the rule says so, and say what was done."""
    path = f"/repos/{repo}/actions/runs/{run_id}"
    run = gh.get(path)
    reason = why_not(run, gh.get_all(f"{path}/jobs", "jobs", filter="all")) or newer_run(gh, repo, run)
    if reason:
        return f"Run {run_id} is left as it is: {reason}."
    tried = int(run["run_attempt"])
    try:
        gh.post(f"{path}/rerun-failed-jobs", {})
    except audit.AuditError:
        # Someone may have asked a moment earlier, or an answer was lost after GitHub had started the job.
        now = gh.get(path)
        if (now["run_attempt"], now["status"]) == (tried, "completed"):
            raise
        return f"Run {run_id} is going again already."
    if tried >= TRIES:
        return f"GitHub had no Mac for run {run_id} in {tried} tries: asking for its job to be skipped."
    return f"GitHub had no Mac for run {run_id} in try {tried} of {TRIES}: asking again."


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0] if __doc__ else None)
    parser.add_argument("run", type=int, help="the ID of a run of CI, the number at the end of its address")
    parser.add_argument("--dry-run", action="store_true", help="say what it would do, and change nothing")
    args = parser.parse_args(argv)
    gh: audit.Client = audit.GitHub(os.environ.get("GITHUB_TOKEN") or None)
    try:
        repo = audit.repository_name(dict(os.environ))
        print(ask(audit.DryRun(gh) if args.dry_run else gh, repo, args.run))
    except (audit.AuditError, OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as e:
        print(f"Could not ask again for run {args.run}: {e!r}. Run its macOS job again from its page.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
