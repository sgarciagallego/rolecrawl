"""Tests for scripts/ask_again.py: which runs of CI are asked for again, and the two workflow files it counts on.

GitHub is faked: it answers from what a test gives it and records every call, so no test uses the network.
"""

from __future__ import annotations

import importlib.util
import io
import re
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import ModuleType
from typing import Any
from unittest import mock

from rolecrawl import files


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ask_again", files.ROOT / "scripts" / "ask_again.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ask_again = load()
audit = ask_again.audit
REPO = "owner/rolecrawl"
PATH = f"/repos/{REPO}/actions/runs/7"
MAC = "Tests on macos-latest"
WORKFLOWS = files.ROOT / ".github" / "workflows"


def run(conclusion: str | None = "failure", attempt: int = 1, by: str = "someone", **others: Any) -> dict[str, Any]:
    """A run of CI on main, as GitHub gives it."""
    return {
        "id": 7,
        "run_number": 70,
        "workflow_id": 3,
        "event": "push",
        "head_branch": "main",
        "head_repository": {"id": 1},
        "status": "completed" if conclusion else "queued",
        "conclusion": conclusion,
        "run_attempt": attempt,
        "triggering_actor": {"login": by},
        **others,
    }


def job(name: str, conclusion: str, attempt: int = 1, steps: tuple[str, ...] = ("success",)) -> dict[str, Any]:
    """A job that had a machine for two minutes, with how each of its steps ended."""
    return {
        "name": name,
        "conclusion": conclusion,
        "run_attempt": attempt,
        "steps": [{"name": "a step", "conclusion": end} for end in steps],
        "started_at": "2026-12-25T10:00:00Z",
        "completed_at": "2026-12-25T10:02:00Z",
    }


def no_mac(attempt: int = 1) -> dict[str, Any]:
    return job(MAC, "cancelled", attempt, steps=())


def passed(attempt: int = 1) -> list[dict[str, Any]]:
    """The other jobs. GitHub lists those it did not run again under the new try as well."""
    return [job("Lint and types", "success", attempt), job("Commit messages", "skipped", attempt, steps=())]


class WhichRunsAreAskedForAgain(unittest.TestCase):
    def reason(self, made: dict[str, Any], *jobs: dict[str, Any]) -> str:
        return str(ask_again.why_not(made, list(jobs)))

    def test_a_run_that_only_a_missing_mac_failed_is_asked_for_again(self) -> None:
        self.assertEqual(self.reason(run(), *passed(), no_mac()), "")

    def test_a_failure_on_a_mac_is_never_asked_for_again(self) -> None:
        for failed in (
            job(MAC, "failure", steps=("success", "failure")),
            job(MAC, "cancelled", steps=("success", "cancelled")),  # stopped at its time limit
            job(MAC, "timed_out"),
            job(MAC, "failure", steps=()),
        ):
            with self.subTest(failed["conclusion"], steps=len(failed["steps"])):
                self.assertIn(MAC, self.reason(run(), *passed(), failed))

    def test_a_failure_elsewhere_is_never_asked_for_again_though_no_mac_came_either(self) -> None:
        for ended in ("failure", "cancelled", "timed_out", "startup_failure"):
            with self.subTest(ended):
                reason = self.reason(run(), *passed(), job("Tests on Python 3.15", ended, steps=()), no_mac())
                self.assertIn("Tests on Python 3.15", reason)

    def test_a_run_that_did_not_fail_is_left_alone(self) -> None:
        # A newer push, or a person, stops the job while it waits, and then it has no steps either.
        for ended in ("cancelled", "success", "startup_failure", "action_required"):
            with self.subTest(ended):
                self.assertIn(ended, self.reason(run(ended), *passed(), no_mac()))

    def test_a_run_that_is_going_again_is_left_alone(self) -> None:
        self.assertIn("going again", self.reason(run(None, attempt=2), *passed(), no_mac()))

    def test_a_run_with_no_job_to_blame_is_left_alone(self) -> None:
        self.assertIn("no job", self.reason(run()))
        self.assertIn("no job", self.reason(run(), *passed()))

    def test_a_failure_on_a_mac_stays_in_sight_when_a_person_tried_again_and_no_mac_came(self) -> None:
        for failed in (
            job(MAC, "failure", steps=("success", "failure")),
            job(MAC, "cancelled", steps=("failure", "cancelled")),  # a push stopped it after a test had failed
        ):
            with self.subTest(failed["conclusion"]):
                reason = self.reason(run(attempt=2), *passed(), failed, *passed(2), no_mac(2))
                self.assertIn("earlier try", reason)

    def test_an_earlier_try_that_says_nothing_of_the_code_does_not_stop_it(self) -> None:
        jobs = [job("Lint and types", "failure"), no_mac(), *passed(2), no_mac(2)]
        self.assertEqual(self.reason(run(attempt=2), *jobs), "")

    def test_it_asks_after_each_try_and_once_more_to_have_the_job_skipped(self) -> None:
        for attempt in range(1, ask_again.TRIES + 1):
            with self.subTest(attempt):
                self.assertEqual(self.reason(run(attempt=attempt, by=audit.BOT), *passed(attempt), no_mac(attempt)), "")

    def test_it_stops_by_itself_when_an_older_ci_file_did_not_skip_the_job(self) -> None:
        last = ask_again.TRIES + 1
        self.assertIn("ci.yml", self.reason(run(attempt=last, by=audit.BOT), *passed(last), no_mac(last)))

    def test_a_try_that_a_person_asked_for_later_is_no_dead_end(self) -> None:
        last = ask_again.TRIES + 2
        self.assertEqual(self.reason(run(attempt=last), *passed(last), no_mac(last)), "")


class FakeGitHub:
    """GitHub with one run of CI, which records what it is asked."""

    token = True

    def __init__(
        self, made: dict[str, Any], jobs: list[dict[str, Any]], listed: tuple[dict[str, Any], ...] = ()
    ) -> None:
        self.runs, self.jobs, self.listed = [made], jobs, list(listed)
        self.posted: list[str] = []
        self.refuses = False

    def get(self, path: str, **params: object) -> Any:
        if path == PATH:
            return self.runs.pop(0) if len(self.runs) > 1 else self.runs[0]
        assert path == f"/repos/{REPO}/actions/workflows/3/runs", path
        assert params["event"] == "pull_request", params
        return {"workflow_runs": [r for r in self.listed if r["head_branch"] == params["branch"]]}

    def get_all(self, path: str, key: str | None = None, **params: object) -> list[Any]:
        assert (path, key, params) == (f"{PATH}/jobs", "jobs", {"filter": "all"}), (path, key, params)
        return self.jobs

    def post(self, path: str, body: dict[str, Any]) -> None:
        self.posted.append(path)
        assert body == {}, body
        if self.refuses:
            raise audit.RefusedError(f"POST {path} answered 403")


class AskingGitHub(unittest.TestCase):
    def fake(self, made: dict[str, Any] | None = None, *listed: dict[str, Any]) -> FakeGitHub:
        return FakeGitHub(made or run(), [*passed(), no_mac()], listed)

    def test_it_starts_the_failed_jobs_of_that_run_and_says_which_try_it_was(self) -> None:
        github = self.fake()
        self.assertIn(f"try 1 of {ask_again.TRIES}", ask_again.ask(github, REPO, 7))
        self.assertEqual(github.posted, [f"{PATH}/rerun-failed-jobs"])

    def test_it_says_so_when_it_asks_for_the_job_to_be_skipped(self) -> None:
        last = ask_again.TRIES
        github = FakeGitHub(run(attempt=last, by=audit.BOT), [*passed(last), no_mac(last)])
        self.assertIn("skipped", ask_again.ask(github, REPO, 7))
        self.assertEqual(github.posted, [f"{PATH}/rerun-failed-jobs"])

    def test_it_asks_for_nothing_when_the_rule_says_no(self) -> None:
        github = FakeGitHub(run(), [*passed(), job(MAC, "failure")])
        self.assertIn("left as it is", ask_again.ask(github, REPO, 7))
        self.assertEqual(github.posted, [])

    def test_an_older_run_of_a_pull_request_is_left_alone_as_asking_would_stop_the_newer_one(self) -> None:
        ours: dict[str, Any] = {"event": "pull_request", "head_branch": "fix/x"}
        newer = run("success", **ours) | {"id": 8, "run_number": 71}
        github = self.fake(run(**ours), newer, run(**ours))
        self.assertIn("run 8", ask_again.ask(github, REPO, 7))
        self.assertEqual(github.posted, [])

    def test_a_run_of_another_fork_s_branch_with_the_same_name_does_not_count_as_newer(self) -> None:
        ours: dict[str, Any] = {"event": "pull_request", "head_branch": "main"}
        older = run(**ours) | {"id": 6, "run_number": 69}
        theirs = run(**ours) | {"id": 8, "run_number": 71, "head_repository": {"id": 2}}
        github = self.fake(run(**ours), theirs, run(**ours), older)
        ask_again.ask(github, REPO, 7)
        self.assertEqual(github.posted, [f"{PATH}/rerun-failed-jobs"])

    def test_a_fork_that_was_deleted_since_is_no_error(self) -> None:
        ours: dict[str, Any] = {"event": "pull_request", "head_branch": "main", "head_repository": None}
        github = self.fake(run(**ours), run(**ours) | {"id": 8, "run_number": 71})
        self.assertIn("run 8", ask_again.ask(github, REPO, 7))

    def test_every_run_on_main_is_asked_for_though_newer_ones_exist(self) -> None:
        github = self.fake(run(), run("success") | {"id": 8, "run_number": 71})
        ask_again.ask(github, REPO, 7)
        self.assertEqual(github.posted, [f"{PATH}/rerun-failed-jobs"])

    def test_a_refusal_is_no_error_when_the_run_is_going_again_already(self) -> None:
        github = self.fake()
        github.refuses = True
        github.runs.append(run(None, attempt=2))
        self.assertIn("going again already", ask_again.ask(github, REPO, 7))

    def test_a_refusal_is_an_error_when_nothing_was_started(self) -> None:
        github = self.fake()
        github.refuses = True
        with self.assertRaises(audit.RefusedError):
            ask_again.ask(github, REPO, 7)


class TheCommand(unittest.TestCase):
    def main(self, github: FakeGitHub, *options: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(audit, "GitHub", lambda _token: github),
            mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": REPO}),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            return ask_again.main(["7", *options]), out.getvalue(), err.getvalue()

    def test_a_dry_run_says_what_it_would_ask_and_asks_nothing(self) -> None:
        github = FakeGitHub(run(), [*passed(), no_mac()])
        code, out, _ = self.main(github, "--dry-run")
        self.assertEqual((code, github.posted), (0, []))
        self.assertIn(f"Would POST {PATH}/rerun-failed-jobs", out)

    def test_it_starts_alone_as_the_workflow_starts_it(self) -> None:
        # python3 -I leaves the script's own folder out of the import path, and audit.py is in it.
        command = [sys.executable, "-I", str(files.ROOT / "scripts" / "ask_again.py"), "--help"]
        done = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, check=False
        )
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_it_exits_0_when_it_asked_and_when_there_was_nothing_to_ask(self) -> None:
        for made in (run(), run("cancelled")):
            with self.subTest(made["conclusion"]):
                self.assertEqual(self.main(FakeGitHub(made, [*passed(), no_mac()]))[0], 0)

    def test_it_exits_2_and_says_why_when_github_refuses(self) -> None:
        github = FakeGitHub(run(), [*passed(), no_mac()])
        github.refuses = True
        code, _, err = self.main(github)
        self.assertEqual(code, 2)
        self.assertIn("403", err)

    def test_an_answer_with_a_part_missing_is_an_error_and_asks_nothing(self) -> None:
        github = FakeGitHub(run(), [{"name": MAC, "conclusion": "cancelled"}])
        code, _, err = self.main(github)
        self.assertEqual((code, github.posted), (2, []))
        self.assertIn("run_attempt", err)


class TheWorkflowFiles(unittest.TestCase):
    """ask-again.yml has a token that can write, and ci.yml has to be what the rule takes it for."""

    ours = (WORKFLOWS / "ask-again.yml").read_text(encoding="utf-8")
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")

    def test_it_waits_for_the_workflow_that_has_the_optional_checks(self) -> None:
        name = re.search(r"(?m)^name: ([^#\n]+)", self.ci)
        assert name
        self.assertRegex(self.ours, rf"(?m)^    workflows: \[{re.escape(name[1].strip())}\]\n    types: \[completed\]$")

    def test_its_token_can_do_one_thing_and_only_here(self) -> None:
        self.assertRegex(self.ours, r"(?m)^permissions: \{\}")
        granted = re.findall(r"(?m)^      ([\w-]+: \w+) #", self.ours)
        self.assertEqual(granted, ["contents: read", "actions: write"])
        self.assertIn("if: github.repository == 'sgarciagallego/rolecrawl' &&", self.ours)

    def test_it_runs_main_s_code_and_fetches_nothing_of_the_run(self) -> None:
        self.assertEqual(re.findall(r"uses: ([\w/-]+)@[0-9a-f]{40} ", self.ours), ["actions/checkout"])
        self.assertEqual(self.ours.count("uses:"), 1)
        self.assertNotRegex(self.ours, r"(?m)^\s+(ref|repository):")
        self.assertIn("persist-credentials: false", self.ours)
        self.assertEqual(
            set(re.findall(r"github\.event\.[\w.]+", self.ours)),
            {
                "github.event.workflow_run.conclusion",
                "github.event.workflow_run.id",
            },
        )
        self.assertIn('run: python3 -I scripts/ask_again.py "$RUN_ID"', self.ours)

    def test_ci_skips_the_job_only_after_every_try_and_only_when_the_workflow_asked(self) -> None:
        optional = re.search(rf"(?m)^    name: {MAC}\n    if: (.+)$", self.ci)
        assert optional, f"ci.yml: the job {MAC} has no `if:` that ends the tries"
        asked = f"github.run_attempt <= {ask_again.TRIES} || github.triggering_actor != '{audit.BOT}'"
        self.assertEqual(optional[1], f"${{{{ {asked} }}}}")

    def test_a_run_on_main_shares_its_concurrency_group_with_no_other(self) -> None:
        group = re.search(r"(?m)^  group: (.+)$", self.ci)
        assert group
        self.assertEqual(group[1], "${{ github.workflow }}-${{ github.event.pull_request.number || github.run_id }}")
