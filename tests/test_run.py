"""Tests for run.py: waiting for the network before a run collects."""

from __future__ import annotations

import contextlib
import errno
import io
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import (
    ai,
    ai_program,
    binned,
    changes,
    collect,
    direct,
    evidence_file,
    export,
    files,
    layout,
    llm,
    names,
    notify,
    publish,
    research,
    review,
    roles,
    run,
    saved_files,
    sent,
    settings,
    sources,
    ui,
    web,
    work_marks,
)

from .support import (
    A_BLOCK,
    CFG,
    Trace,
    ai_allowed,
    events,
    failed_review,
    fixture_vault,
    listing,
    on_a_screen,
    own_state_folder,
    refused_as,
    second_writer_after,
    tells_of_the_block,
    vault_hashes,
)


def offline() -> mock._patch[mock.MagicMock]:
    """No job board answers."""
    return mock.patch.object(socket, "create_connection", side_effect=OSError("Network is unreachable"))


def interfaces(*names: str) -> mock._patch[mock.MagicMock]:
    return mock.patch.object(socket, "if_nameindex", return_value=list(enumerate(names, 1)))


class WaitingForTheNetwork(unittest.TestCase):
    def test_a_run_you_started_never_waits_and_says_how_to_fix_it(self) -> None:
        with offline(), interfaces("lo", "wlan0"), mock.patch("time.sleep") as sleep:
            why = run.network_problem(patient=False)
        sleep.assert_not_called()
        self.assertIn("boards-api.greenhouse.io", why)
        self.assertIn("Check your internet connection", why)
        self.assertIn("Nothing was changed", why)

    def test_an_unattended_run_waits_and_says_what_it_is_waiting_for(self) -> None:
        with (
            offline(),
            interfaces("lo", "wlan0"),
            mock.patch.object(run, "wait_for_network", return_value=False) as wait,
            self.assertLogs("rolecrawl.run") as logs,
        ):
            why = run.network_problem(patient=True)
        wait.assert_called_once()
        self.assertIn("waiting up to 10 minutes for the network", "\n".join(logs.output))
        self.assertIn("after 10 minutes", why)
        self.assertIn("Nothing was changed", why)

    def test_an_unattended_run_goes_on_once_the_network_is_back(self) -> None:
        with offline(), interfaces("lo", "wlan0"), mock.patch.object(run, "wait_for_network", return_value=True):
            self.assertEqual(run.network_problem(patient=True), "")

    def test_a_machine_with_no_network_connection_at_all_stops_without_waiting(self) -> None:
        with offline(), interfaces("lo"), mock.patch.object(run, "wait_for_network") as wait:
            why = run.network_problem(patient=True)
        wait.assert_not_called()
        self.assertIn("no internet connection", why)
        self.assertIn("boards-api.greenhouse.io", why)

    def test_a_board_that_answers_needs_no_wait(self) -> None:
        with mock.patch.object(socket, "create_connection") as connect:
            self.assertEqual(run.network_problem(patient=True), "")
        connect.assert_called_once()

    def stops_at_once(self, *options: str, terminal: bool = False) -> None:
        with (
            offline(),
            interfaces("lo", "wlan0"),
            mock.patch("time.sleep", side_effect=AssertionError("the run waited")),
            mock.patch("sys.stdin", mock.Mock(isatty=lambda: terminal)),  # no terminal: as a timer starts it
            mock.patch("sys.stderr", mock.Mock(isatty=lambda: terminal)),
            mock.patch.object(run, "setup_logging"),  # it would ask the stand-in stderr for its file
            mock.patch.object(run, "config", return_value=CFG),
            mock.patch.object(evidence_file, "unfilled_evidence", return_value=[]),
            mock.patch("rolecrawl.roles.flat_notes", return_value=[]),
            mock.patch("sys.argv", ["rolecrawl run", *options]),
            self.assertRaises(SystemExit) as stop,
        ):
            run.run(run.options())
        self.assertIn("Check your internet connection", str(stop.exception.code))

    def test_a_dry_run_offline_stops_at_once_with_the_message(self) -> None:
        self.stops_at_once("--dry-run")

    def test_a_no_review_run_offline_stops_at_once_with_the_message(self) -> None:
        self.stops_at_once("--no-review")

    def test_a_run_at_a_terminal_offline_stops_at_once_with_the_message(self) -> None:
        self.stops_at_once("--no-discover", terminal=True)

    def test_an_unattended_full_run_offline_waits_for_the_network(self) -> None:
        with self.assertRaises(AssertionError) as waited:
            self.stops_at_once("--no-discover")
        self.assertIn("the run waited", str(waited.exception))


if __name__ == "__main__":
    unittest.main()


def ranked(co: str, **extra: object) -> dict[str, Any]:
    """A listing as the gate passes it on: with its match score, days open and missing skills."""
    return listing(co=co, url=f"https://example.com/{co.lower()}") | {"score": 3, "age": 2, "off_stack": []} | extra


# Claude's verdict on each company's advert in these tests.
VERDICTS = {
    "Acme": {"decision": "include", "skills_fit": "High"},
    "Bolt": {"decision": "include", "skills_fit": "Low"},
    "Core": {"decision": "exclude", "skills_fit": "Medium"},
    "Dyno": {"decision": "error"},
    "Echo": {"decision": "include", "skills_fit": "Medium"},
}


PAY = {
    "pay_min": 50000,
    "pay_max": 60000,
    "pay_basis": "Advertised",
    "pay_advertised": "€50k to €60k",
    "detail": "€50,000 to €60,000 a year.",
}


class Pipeline:
    """run.run with every step it takes stood in for, recording each step, print and log line in order."""

    def __init__(self, tmp: str, **cfg: object) -> None:
        self.trace, self.tmp = Trace(), Path(tmp)
        self.cfg = CFG | {"roles_dir": self.tmp / "Roles", "claude_backend": "api", "tracker_min_fit": "Medium"} | cfg
        self.cfg["roles_dir"].mkdir()  # as init makes it: without it, a role known to another test is a vault away
        self.listings = [listing(co=co, url=f"https://example.com/{co.lower()}") for co in VERDICTS]
        self.passed = [ranked(co) for co in VERDICTS]
        self.closed: list[dict[str, Any]] = []
        self.board_only: list[dict[str, Any]] = []
        self.health = {"ashby:acme": {"count": 5, "ok": True}}
        self.due, self.network, self.flat, self.placeholders = False, "", list[Path](), list[str]()
        self.review_error: Exception | None = None
        self.verdicts: dict[str, dict[str, Any]] = dict(VERDICTS)
        self.seen = ["https://example.com/old"]
        self.while_collecting: Callable[[], object] = lambda: None  # and while they are downloaded
        self.while_reviewing: Callable[[], object] = lambda: None  # what else happens while the adverts are reviewed
        self.refused: dict[str, OSError] = {}  # by company: what the system says when its note is written
        self.fakes: dict[str, mock.Mock] = {}
        self.write_run_note: mock.Mock | None = None
        self.keeps = False  # whether they are written there too
        self.kept: list[Path | None] = []  # where each run keeps its reviews until it ends
        self.reviews: int | None = None  # how many adverts are reviewed before Claude is out of reach
        self.signed_out: llm.UnavailableError | None = None
        self.reviews_end: BaseException = llm.LimitError("Your plan's usage limit is reached.")
        self.discards = ""
        self.stop: SystemExit | None = None
        self.stops_at: tuple[str, Any] | None = None  # a step, by its name in `fakes`, and what stops the run there

    def collect(self, *_: Any) -> Any:
        self.while_collecting()
        return self.listings, self.health

    def review(self, batch: list[Any], _cfg: Any, kept: Any) -> None:
        self.kept.append(kept.path)
        if self.review_error:
            raise self.review_error
        for j in batch[: self.reviews]:
            j["verdict"] = dict(self.verdicts[j["co"]])
            if self.keeps:
                kept.add(j["co"], j["verdict"])
        self.while_reviewing()
        if self.reviews is not None:
            raise self.reviews_end

    def run(self, *options: str) -> dict[str, mock.Mock]:
        """Run with `options`; the stand-ins by name, to check what each was given."""
        t = self.trace
        for folder in ("listings", "reviews", "logs"):
            (self.tmp / folder).mkdir(exist_ok=True)

        def gate(*args: Any) -> Any:
            discards: list[Any] = args[4]
            discards.append({"url": "https://example.com/dropped", "why": "title"})
            return self.passed, {"title": 1}

        def write(j: dict[str, Any], _cfg: Any) -> str | None:
            if error := self.refused.get(j["co"]):
                raise error
            return f"{j['co']}.md" if j["co"] == "Acme" else None

        def load_state(name: str, _default: Any) -> Any:
            return {"seen.json": self.seen, "board_only.json": {"Acme": 1}}[name]

        fakes = {
            "start_work_soon": mock.Mock(return_value=7),
            "end_work": mock.Mock(),
            "setup_logging": t.fake("setup_logging"),
            "config": t.fake("config", self.cfg),
            "network_problem": t.fake("network_problem", self.network),
            "attended": t.fake("attended", False),
            "discovery_due": t.fake("discovery_due", self.due),
            "discover": t.fake("discover"),
            "collect_listings": t.fake("collect_listings", effect=self.collect),
            "load_state": t.fake("load_state", effect=load_state),
            "gate": t.fake("gate", effect=gate),
            "known_roles": t.fake("known_roles", set()),
            "review": t.fake("review", effect=self.review),
            "pay": t.fake("pay", PAY),
            "save_verdicts": t.fake("save_verdicts"),
            "folder_of": t.fake("folder_of", effect=lambda j, cfg: cfg["roles_dir"] / j["co"]),
            "publish": t.fake("publish", effect=write),
            "update_state": t.fake("update_state"),
            "source_health": t.fake("source_health", {"boards": 1}),
            "check_live": t.fake("check_live", (1, [])),
            "write_run_note": self.write_run_note or t.fake("write_run_note"),
            "prune": t.fake("prune"),
            "notify": t.fake("notify"),
            "write_status": t.fake("write_status"),
        }
        modules = {
            "files.make_dir": (files, "make_dir", t.fake("make_dir")),
            "roles.flat_notes": (roles, "flat_notes", t.fake("flat_notes", self.flat)),
            "layout.refresh_documents": (layout, "refresh_documents", t.fake("refresh_documents")),
            "sent.put_away": (sent, "put_away", t.fake("sent.put_away")),
            "binned.empty": (binned, "empty", t.fake("binned.empty")),
            "unfilled_evidence": (
                evidence_file,
                "unfilled_evidence",
                t.fake("unfilled_evidence", self.placeholders),
            ),
            "changes.load": (changes, "load", t.fake("changes.load", {})),
            "changes.flag_edited": (changes, "flag_edited", t.fake("changes.flag_edited", ["Bolt"])),
            "changes.remember": (changes, "remember", t.fake("changes.remember")),
            "changes.mark_tracked": (changes, "mark_tracked", t.fake("changes.mark_tracked", ["Zeta"])),
            "changes.save": (changes, "save", t.fake("changes.save")),
            "direct.resolve": (direct, "resolve", t.fake("direct.resolve", self.board_only)),
            "direct.coverage": (direct, "coverage", t.fake("direct.coverage", {"own": 1})),
            "research.research_jobs": (research, "research_jobs", t.fake("research_jobs", ["no answer for Echo"])),
            "research.closed_to_home": (research, "closed_to_home", t.fake("closed_to_home", self.closed)),
            "llm.signed_out": (llm, "signed_out", mock.Mock(return_value=self.signed_out)),
            "alerts.heartbeat": (notify, "heartbeat", t.fake("alerts.heartbeat")),
        }
        self.fakes = fakes | {name: fake for name, (_, _, fake) in modules.items()}
        if self.stops_at:
            step, stop = self.stops_at
            self.fakes[step].side_effect = stop
        with contextlib.ExitStack() as stack:
            for name, fake in fakes.items():
                stack.enter_context(mock.patch.object(run, name, fake))
            for target, attribute, fake in modules.values():
                stack.enter_context(mock.patch.object(target, attribute, fake))
            stack.enter_context(mock.patch.object(run, "LISTINGS", self.tmp / "listings"))
            stack.enter_context(mock.patch.object(run, "REVIEWS", self.tmp / "reviews"))
            stack.enter_context(mock.patch.object(run, "LOGS", self.tmp / "logs"))
            stack.enter_context(mock.patch.object(run, "today", return_value="2026-12-21"))
            stack.enter_context(mock.patch.object(run, "time", mock.Mock(time=mock.Mock(return_value=100.0))))
            stack.enter_context(
                mock.patch.object(run, "datetime", mock.Mock(now=lambda: datetime(2026, 12, 21, 9, 30)))
            )
            stack.enter_context(mock.patch("sys.argv", ["rolecrawl run", *options]))
            stack.enter_context(t.watching("rolecrawl.run"))
            try:
                run.run(run.options())
            except SystemExit as e:
                self.stop = e
            self.trace.events = [e.replace(str(self.tmp), "<tmp>") for e in self.trace.events]
            if os.sep != "/":  # a path is logged with Windows' own \ there; the lines expected are written with /
                self.trace.events = [e.replace(os.sep, "/") for e in self.trace.events]
            discards = self.tmp / "listings" / "2026-12-21_discards.jsonl"
            self.discards = discards.read_text(encoding="utf-8") if discards.exists() else ""
        return self.fakes


START = ["call setup_logging", "call config", "call make_dir", "call make_dir", "call make_dir", "call flat_notes"]
GATE = ["call load_state", "call changes.load", "call changes.flag_edited", "call known_roles", "call gate"]
REVIEW = ["call review", "call pay", "call pay", "call pay", "call save_verdicts"]
INCLUDED = [
    "info include High   Acme, Frontend Engineer: 50000 to 60000 (Advertised)",
    "info include Medium Echo, Frontend Engineer: 50000 to 60000 (Advertised)",
    "error Dyno, Frontend Engineer could not be reviewed: the review ended in an error that rolecrawl does not know",
    "info the next run tries it again; the error for each is in <tmp>/reviews/2026-12-21_reviewed.json",
]
UNREVIEWED = (
    "warning Dyno, Frontend Engineer could not be reviewed: the review ended in an error that rolecrawl does not know. "
    "The next run tries it again."
)
FINISH = [
    "call write_run_note",
    "call refresh_documents",
    "call prune",
    "call sent.put_away",
    "call binned.empty",
    "call attended",
    "call notify",
    "call write_status",
    "call alerts.heartbeat",
    UNREVIEWED,
    "info added 1 role in 0s: now in Shortlisted on your board",
]


def with_the_file(events: list[str]) -> list[str]:
    """The same steps in a run of --from, which promises nothing for a run that reads the job boards."""
    return [re.sub("([Tt]he next run) tries", r"\1 with the same file tries", e) for e in events]


def collected(passed: int, reviewing: str) -> str:
    return f"info collected 5 adverts, {passed} passed the rules (1 edited since they were reviewed), {reviewing} (0s)"


class PipelineSteps(unittest.TestCase):
    """What a run does, step by step, for each way of starting it: pinned before run.run was split."""

    maxDiff = None

    def run_pipeline(self, *options: str, setup: Any = None, **cfg: object) -> tuple[Pipeline, dict[str, mock.Mock]]:
        with tempfile.TemporaryDirectory() as tmp:
            p = Pipeline(tmp, **cfg)
            if setup:
                setup(p)
            fakes = p.run(*options)
        return p, fakes

    def stopped(self, *options: str, setup: Any) -> tuple[Pipeline, str]:
        p, _ = self.run_pipeline(*options, setup=setup)
        assert p.stop is not None, "the run went on"
        return p, str(p.stop.code)

    def test_a_full_run_takes_every_step_in_the_same_order(self) -> None:
        def setup(p: Pipeline) -> None:
            p.closed += [p.passed[4]]
            p.board_only += [p.passed[0], p.passed[2]]

        p, fakes = self.run_pipeline("--no-discover", setup=setup)
        self.assertEqual(
            p.trace.events,
            [
                *START,
                "call unfilled_evidence",
                "call attended",
                "call network_problem",
                "call collect_listings",
                *GATE,
                "call direct.resolve",
                collected(5, "reviewing 5"),
                *REVIEW,
                *INCLUDED,
                "call folder_of",
                "call folder_of",
                "call research_jobs",
                "call closed_to_home",
                (
                    "info left out after research: Echo, Frontend Engineer: closed to where you live "
                    "(<tmp>/reviews/2026-12-21_reviewed.json)"
                ),
                "call save_verdicts",
                "call publish",
                "call update_state",
                "call changes.remember",
                "call changes.mark_tracked",
                "call changes.save",
                "call check_live",
                "call source_health",
                "call direct.coverage",
                "call load_state",
                *FINISH,
            ],
        )
        fakes["network_problem"].assert_called_once_with(patient=True)
        fakes["collect_listings"].assert_called_once_with(p.cfg, None)
        self.assertEqual(p.discards, '{"url": "https://example.com/dropped", "why": "title"}')
        acme, bolt, core, _, echo = p.passed
        self.assertEqual(fakes["research.research_jobs"].call_args.args, ([acme, echo], p.cfg))
        self.assertEqual(fakes["research.closed_to_home"].call_args.args, ([acme, echo], "United Kingdom"))
        self.assertEqual([c.args[0] for c in fakes["save_verdicts"].call_args_list], [p.passed, [echo]])
        self.assertEqual([c.args[0] for c in fakes["publish"].call_args_list], [acme])
        name, merge, default = fakes["update_state"].call_args.args
        self.assertEqual((name, default), ("seen.json", []))
        self.assertEqual(
            merge(["https://example.com/added-meanwhile"]),  # merged with the file as it is when saved
            sorted(
                {"https://example.com/added-meanwhile"}
                | {j[k] for j in (acme, bolt, core, echo) for k in ("url",)}
                | {f"{j['co'].lower()}|frontend engineer" for j in (acme, bolt, core, echo)}
            ),
        )
        stats, added, left_out, borderline = fakes["write_run_note"].call_args.args[1:]
        self.assertEqual(added, ["Acme.md"])
        self.assertEqual(left_out, [core, echo])
        self.assertEqual(borderline, [bolt])
        self.assertEqual(
            stats,
            {
                "collected": 5,
                "gated": 5,
                "reviewed": 4,
                "included": 3,
                "failed": [p.passed[3]],
                "unwritten": [],
                "unresearched": ["no answer for Echo"],
                "dropped": {"title": 1},
                "health": {"boards": 1},
                "discards": [{"url": "https://example.com/dropped", "why": "title"}],
                "adverts": p.listings,
                "live": (1, []),
                "edited": [],
                "changed": ["Zeta"],
                "board_only": [acme],
                "coverage": {"own": 1},
                "none_reviewed": "",
                "later": "the next run",
                "board_only_history": {"Acme": 1},
            },
        )
        fakes["prune"].assert_called_once_with(p.cfg["keep_run_files_days"])
        fakes["sent.put_away"].assert_called_once_with(p.cfg)
        fakes["binned.empty"].assert_called_once_with(p.cfg)
        fakes["notify"].assert_called_once_with(p.cfg, ["Acme.md"], stats, watched=False)
        fakes["write_status"].assert_called_once_with(
            p.cfg, "2026-12-21 09:30", 1, failed=1, unresearched=["no answer for Echo"], rules=""
        )
        fakes["alerts.heartbeat"].assert_called_once_with(p.cfg, ok=True)
        self.assertEqual(acme["pay_info"], PAY)
        self.assertNotIn("pay_info", core)

    def test_a_dry_run_stops_after_the_verdicts_and_writes_no_notes(self) -> None:
        p, fakes = self.run_pipeline("--dry-run")
        self.assertEqual(
            p.trace.events,
            [
                *START,
                "call unfilled_evidence",
                "call attended",
                "call network_problem",
                "call collect_listings",
                *GATE,
                collected(5, "reviewing 5"),
                *REVIEW,
                *INCLUDED,
                UNREVIEWED,
                "info dry run: nothing written",
            ],
        )
        fakes["network_problem"].assert_called_once_with(patient=False)

    def test_a_no_review_run_lists_what_claude_would_review_best_first(self) -> None:
        p, fakes = self.run_pipeline(
            "--no-review", setup=lambda p: p.passed[1].update(off_stack=["Vue", "Go"], age=None)
        )
        self.assertEqual(
            p.trace.events,
            [
                *START,
                "call attended",
                "call network_problem",
                # A preview never looks for new companies, so it never asks whether discovery is due.
                "call collect_listings",
                *GATE,
                collected(5, "would review 5"),
                "print The AI would review 5 adverts, best match first:",
                "out Match  Company  Role               Days open  Skills you lack",
                "out 3      Acme     Frontend Engineer          2",
                "out 3      Bolt     Frontend Engineer             Vue, Go",
                "out 3      Core     Frontend Engineer          2",
                "out 3      Dyno     Frontend Engineer          2",
                "out 3      Echo     Frontend Engineer          2",
                "print Match counts your boost_keywords in the advert. Run without --no-review to have the AI",
                "print review them.",
            ],
        )
        fakes["network_problem"].assert_called_once_with(patient=False)
        fakes["discover"].assert_not_called()

    def test_the_list_of_what_would_be_reviewed_fits_the_window(self) -> None:
        class Terminal(io.StringIO):
            def isatty(self) -> bool:
                return True

        batch = [
            {
                "score": 12,
                "co": "Fennelbridge Community Care",
                "title": "Senior Learning Designer",
                "age": 2,
                "off_stack": [],
            },
            {"score": 3, "co": "Acme", "title": "Engineer", "age": None, "off_stack": ["Vue", "Go"]},
        ]
        for width, first in (
            (60, "12     Fennelbri...  Senior L...          2"),
            (120, "12     Fennelbridge Communit...  Senior Learning Designer          2"),
        ):
            with (
                self.subTest(width=width),
                mock.patch.dict(os.environ, {"COLUMNS": str(width), "TERM": "dumb"}),
                contextlib.redirect_stdout(Terminal()) as out,
                contextlib.redirect_stderr(io.StringIO()),
            ):
                run.show_would_review(batch)
                header, *rows = out.getvalue().splitlines()
                self.assertRegex(header, r"^Match  Company +Role +Days open  Skills you lack$")
                self.assertEqual(rows[0], first)
                self.assertEqual(rows[1].index("Vue, Go"), header.index("Skills you lack"))
                self.assertLessEqual(max(map(len, (header, *rows))), width)

    def test_a_no_review_run_with_nothing_past_the_rules_says_so(self) -> None:
        p, _ = self.run_pipeline("--no-review", setup=lambda p: setattr(p, "passed", []))
        self.assertEqual(
            p.trace.events[-2:],
            [
                collected(0, "would review 0"),
                "print No new one passes your rules today, so there is nothing to review.",
            ],
        )

    def test_a_run_from_saved_listings_skips_the_network_discovery_and_board_checks(self) -> None:
        def setup(p: Pipeline) -> None:
            p.health = {}

        p, fakes = self.run_pipeline("--from", "saved.json", "--discover", setup=setup)
        self.assertEqual(
            p.trace.events,
            [
                *START,
                "call unfilled_evidence",
                "call collect_listings",
                *GATE,
                collected(5, "reviewing 5"),
                *REVIEW,
                *with_the_file(INCLUDED),
                "call folder_of",
                "call folder_of",
                "call research_jobs",
                "call closed_to_home",
                "call publish",
                "call publish",
                "call update_state",
                "call changes.remember",
                "call changes.save",
                "call source_health",
                *with_the_file(FINISH),
            ],
        )
        fakes["collect_listings"].assert_called_once_with(p.cfg, "saved.json")
        stats = fakes["write_run_note"].call_args.args[1]
        self.assertEqual(
            (stats["live"], stats["changed"], stats["board_only"], stats["coverage"], stats["board_only_history"]),
            ((0, []), [], [], None, {}),
        )

    def test_a_limit_reviews_at_most_that_many_of_the_best(self) -> None:
        p, fakes = self.run_pipeline("--limit", "2", "--no-discover")
        self.assertIn(collected(5, "reviewing 2"), p.trace.events)
        self.assertEqual(fakes["review"].call_args.args[0], p.passed[:2])
        p, fakes = self.run_pipeline("--no-discover", max_reviews_per_run=3)
        self.assertEqual(fakes["review"].call_args.args[0], p.passed[:3])

    def test_a_run_lets_go_of_the_reviews_it_kept_but_for_those_it_may_still_need(self) -> None:
        def run_after_a_stop(*options: str, refused: str = "") -> set[str]:
            """The adverts whose reviews are still kept once a run has ended, when a stopped one had left Zinc's."""

            def setup(p: Pipeline) -> None:
                p.keeps, p.refused = True, {refused: PermissionError(errno.EACCES, "no")}

            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / review.KEPT
                review.Kept(path).add("Zinc", {"decision": "include"})
                with mock.patch.object(run, "saved", return_value=path):
                    self.run_pipeline("--no-discover", *options, setup=setup)
                return {json.loads(line)["question"] for line in path.read_text(encoding="utf-8").splitlines() if line}

        self.assertEqual(run_after_a_stop(), {"Zinc"})  # which this run never asked about
        self.assertEqual(run_after_a_stop("--limit", "2"), {"Zinc"})
        self.assertEqual(run_after_a_stop("--dry-run"), {"Zinc"})
        self.assertEqual(run_after_a_stop(refused="Echo"), {"Zinc", *VERDICTS})

    def looked(
        self, *options: str, due: bool = True, ends: BaseException | None = None, attended: bool = False
    ) -> list[str]:
        """What `rolecrawl run` does around a run that ends as `ends`: the run itself, any report and the search."""
        did: list[str] = []

        def ran(_args: object) -> None:
            did.append("run")
            if ends:
                raise ends

        with (
            mock.patch.object(run, "run", ran),
            mock.patch.object(run, "report_stop", lambda _why: did.append("report")),
            mock.patch.object(run, "report_other_run", lambda _why: did.append("report")),
            mock.patch.object(run, "config", return_value=CFG),
            mock.patch.object(run, "discovery_due", return_value=due),
            mock.patch.object(run, "discover", lambda: did.append("look")),
            mock.patch.object(run, "attended", return_value=attended),
            contextlib.redirect_stderr(io.StringIO()),
            mock.patch("sys.argv", ["rolecrawl run", *options]),
            contextlib.suppress(SystemExit, KeyboardInterrupt, ValueError),
        ):
            run.main()
        return did

    def test_new_companies_are_looked_for_after_the_run_and_only_when_due_or_asked_for(self) -> None:
        own_state_folder(self)
        cases: list[tuple[tuple[str, ...], bool, bool]] = [
            ((), True, True),
            ((), False, False),
            (("--discover",), False, True),
            (("--no-discover",), True, False),
            (("--dry-run",), True, False),
            (("--dry-run", "--discover"), True, False),
            (("--no-review",), True, False),
            (("--no-review", "--discover"), True, False),
            (("--from", "saved.json", "--discover"), True, False),
        ]
        for options, due, looks in cases:
            with self.subTest(options=options, due=due):
                self.assertEqual(self.looked(*options, due=due), ["run", "look"] if looks else ["run"])

    def test_new_companies_are_looked_for_when_the_ai_stopped_and_never_when_no_board_was_read(self) -> None:
        own_state_folder(self)
        for ends, did in (
            (run.AIStopped("Stopped partway: 3 of 5 adverts were reviewed."), ["run", "report", "look"]),
            (SystemExit("No network."), ["run", "report"]),
            (run.AlreadyRunning("A run is going on already."), ["run", "report"]),
            (ValueError("odd"), ["run", "report"]),
            (KeyboardInterrupt(), ["run"]),
        ):
            with self.subTest(type(ends).__name__):
                self.assertEqual(self.looked(ends=ends), did)
        # A person at the terminal is told why it stopped at once, not when a search has ended.
        self.assertEqual(self.looked(ends=run.AIStopped("Stopped."), attended=True), ["run", "report"])
        self.assertEqual(self.looked(attended=True), ["run", "look"])

    def test_a_run_that_took_long_leaves_the_search_to_the_next_one(self) -> None:
        own_state_folder(self)
        for minutes, looks in ((89, True), (91, False)):
            with self.subTest(minutes), mock.patch("time.monotonic", side_effect=[0, minutes * 60]):
                if looks:
                    self.assertEqual(self.looked(), ["run", "look"])
                else:
                    with self.assertLogs("rolecrawl.run", "WARNING"):
                        self.assertEqual(self.looked(), ["run"])

    def test_a_run_has_ended_for_every_other_program_while_new_companies_are_looked_for(self) -> None:
        own_state_folder(self)
        going: list[str] = []

        def look() -> None:
            going.append(work_marks.work_on("run"))
            raise KeyboardInterrupt

        with (
            mock.patch.object(run, "whole_run"),
            mock.patch.object(run, "setup_logging"),
            mock.patch.object(run, "config", return_value=CFG),
            mock.patch.object(run, "discover", look),
            mock.patch.object(run, "attended", return_value=True),
            mock.patch("sys.argv", ["rolecrawl run", "--discover"]),
            contextlib.redirect_stderr(io.StringIO()) as said,
        ):
            run.main()  # Ctrl+C ends the search, and is no stop of the run
        self.assertEqual(going, [""])
        self.assertIn("Stopped looking for new companies.", said.getvalue())

    def test_a_search_that_cannot_start_never_makes_a_finished_run_fail(self) -> None:
        state = own_state_folder(self)
        full = OSError(errno.ENOSPC, "No space left on device")
        for saved, fails, why in (
            ("{}", full, "No space left on device"),
            ("{}", saved_files.DamagedError(state / "companies.json"), "companies.json"),
            ("{", None, "discover_last.json"),
            ('{"date": "yesterday"}', None, "yesterday"),
        ):
            (state / "discover_last.json").write_text(saved, encoding="utf-8")
            with (
                self.subTest(why),
                mock.patch.object(run, "run"),
                mock.patch.object(run, "config", return_value=CFG | {"discover_every_days": 1}),
                mock.patch.object(run, "discover", side_effect=fails),
                mock.patch("sys.argv", ["rolecrawl run"]),
                self.assertLogs("rolecrawl.run", "WARNING") as said,
            ):
                run.main()
            self.assertIn("could not look for new companies", said.output[0])
            self.assertIn(why, said.output[0])

    def test_ctrl_c_gives_the_search_the_time_to_save_what_it_found(self) -> None:
        search = mock.MagicMock()
        search.__enter__.return_value = search
        search.wait.side_effect = [KeyboardInterrupt, 130]
        with (
            tempfile.TemporaryDirectory() as logs,
            mock.patch.object(saved_files, "LOGS", Path(logs)),
            mock.patch("subprocess.Popen", return_value=search),
            self.assertRaises(KeyboardInterrupt),
        ):
            run.discover()
        self.assertEqual(search.wait.call_args_list, [mock.call(run.DISCOVER_TIMEOUT), mock.call(run.SEARCH_SAVES_IN)])

    def test_discovery_s_two_streams_both_go_to_discover_log(self) -> None:
        import subprocess

        with (
            tempfile.TemporaryDirectory() as logs,
            mock.patch.object(saved_files, "LOGS", Path(logs)),
            mock.patch("subprocess.Popen") as started,
            mock.patch.dict(os.environ, {"ROLECRAWL_QUIET": "1"}),
        ):
            started.side_effect = lambda *_, stdout, **__: stdout.write(b"said there\n") and mock.DEFAULT
            started.return_value.__enter__.return_value.wait.return_value = 0
            run.discover()
            self.assertEqual(Path(logs, "discover.log").read_bytes(), b"said there\n")
        # Its log lines and anything it says are on stderr (decision 0003): the log keeps both.
        self.assertEqual(started.call_args.kwargs["stderr"], subprocess.STDOUT)
        self.assertEqual(
            started.call_args.kwargs["env"]["ROLECRAWL_LOG_CUT"], "discover.log"
        )  # so that it leaves the file alone
        self.assertFalse("ROLECRAWL_QUIET" in started.call_args.kwargs["env"])  # -q never thins discover.log

    def test_a_run_with_no_claude_credit_stops_before_adding_any_role(self) -> None:
        def setup(p: Pipeline) -> None:
            p.review_error = llm.UnavailableError("out of credit")

        p, why = self.stopped("--no-discover", setup=setup)
        self.assertEqual(why, "Stopped before any role was added: out of credit")
        self.assertEqual(p.trace.events[-2:], ["call review", "call attended"])

    def test_a_run_that_loses_claude_partway_adds_and_remembers_what_was_reviewed_then_stops(self) -> None:
        def setup(p: Pipeline) -> None:
            p.reviews = 3

        p, fakes = self.run_pipeline("--no-discover", setup=setup)
        assert p.stop is not None, "the run went on"
        self.assertEqual(
            p.stop.code,
            "Stopped partway: 3 of 5 adverts were reviewed, and 1 role added. The next run reviews the rest. "
            "Your plan's usage limit is reached.",
        )
        acme, bolt, core, dyno, echo = p.passed
        self.assertEqual([c.args[0] for c in fakes["publish"].call_args_list], [acme])
        self.assertEqual(fakes["save_verdicts"].call_args.args[0], [acme, bolt, core])
        self.assertEqual(fakes["changes.remember"].call_args.args[0], [acme, bolt, core])
        seen = fakes["update_state"].call_args.args[1]([])
        self.assertIn(core["url"], seen)
        self.assertFalse({dyno["url"], echo["url"]} & set(seen))
        stats = fakes["write_run_note"].call_args.args[1]
        self.assertEqual((stats["reviewed"], stats["left_for_next"]), (3, 2))
        fakes["alerts.heartbeat"].assert_not_called()  # report_stop sends it, as a stop
        # At a terminal nothing else would say so in Status.md
        self.assertEqual(fakes["write_status"].call_args.kwargs, {"problem": p.stop.code})

    def test_a_full_disk_keeps_the_reviews_that_need_no_note_and_those_of_roles_already_written(self) -> None:
        full = OSError(errno.ENOSPC, "No space left on device")
        with tempfile.TemporaryDirectory() as tmp:
            p = Pipeline(tmp)
            p.refused = {"Echo": full}
            with self.assertRaises(OSError) as raised:
                p.run("--no-discover")
        self.assertIs(raised.exception, full)
        acme, bolt, core, dyno, echo = p.passed
        seen = p.fakes["update_state"].call_args.args[1]([])
        for kept in (acme, bolt, core):
            self.assertIn(kept["url"], seen)
        for again in (dyno, echo):  # one failed its review, and one has no note yet
            self.assertNotIn(again["url"], seen)
        p.fakes["changes.save"].assert_called_once()

    def test_a_vault_that_is_not_there_stops_a_run_before_anything_is_fetched_asked_or_made(self) -> None:
        for option in ("--no-discover", "--dry-run", "--no-review", "--from=saved.json"):
            with self.subTest(option), tempfile.TemporaryDirectory() as tmp:
                away = Path(tmp) / "Notes"
                own_state_folder(self)
                saved_files.save_state("seen.json", ["https://example.com/1"])  # a run has been here before
                p = Pipeline(tmp, vault=str(away), tracker_dir=away)
                p.cfg["roles_dir"] = away / "Roles"
                p.run(option)
                assert p.stop is not None, "the run went on"
                self.assertIn(f"Your vault is not at {away}, so nothing was done.", str(p.stop.code))
                self.assertEqual(p.trace.events, ["call setup_logging", "call config"])
                self.assertFalse(away.exists())

    def test_a_vault_that_goes_while_the_adverts_are_downloaded_costs_no_review(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            own_state_folder(self)
            saved_files.save_state("seen.json", ["https://example.com/1"])
            p = Pipeline(tmp, vault=str(Path(tmp) / "Notes"), tracker_dir=Path(tmp) / "Notes")
            p.cfg["roles_dir"].rmdir()
            p.cfg["roles_dir"] = Path(tmp) / "Notes" / "Roles"
            p.cfg["roles_dir"].mkdir(parents=True)
            p.while_collecting = lambda: shutil.rmtree(p.cfg["vault"])
            fakes = p.run("--no-discover")
        assert p.stop is not None, "the run went on"
        self.assertIn("so no advert was reviewed and no role was added.", str(p.stop.code))
        for never in ("gate", "review", "publish", "update_state"):
            fakes[never].assert_not_called()

    def test_a_vault_that_goes_during_a_run_keeps_the_roles_it_found_for_the_next(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            own_state_folder(self)
            saved_files.save_state("seen.json", ["https://example.com/1"])
            p = Pipeline(tmp, vault=str(Path(tmp) / "Notes"))
            p.cfg["roles_dir"].rmdir()
            p.cfg |= {"roles_dir": Path(tmp) / "Notes" / "Roles", "tracker_dir": Path(tmp) / "Notes"}
            p.cfg["roles_dir"].mkdir(parents=True)
            p.while_reviewing = lambda: shutil.rmtree(p.cfg["vault"])
            fakes = p.run("--no-discover")
            self.assertFalse(Path(p.cfg["vault"]).exists())
        assert p.stop is not None, "the run went on"
        self.assertIn("so 2 roles were not added, and the next run reviews them again.", str(p.stop.code))
        acme, bolt, core, dyno, echo = p.passed
        seen = fakes["update_state"].call_args.args[1]([])
        for kept in (bolt, core):  # left out, so there was no note to write
            self.assertIn(kept["url"], seen)
        for again in (acme, dyno, echo):
            self.assertNotIn(again["url"], seen)
        for never in ("publish", "write_run_note", "write_status", "alerts.heartbeat"):
            fakes[never].assert_not_called()

    def test_a_vault_that_goes_after_the_last_role_stops_the_run_and_says_what_it_did(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Pipeline(tmp)
            away = roles.VaultAwayError("Your vault is not at ~/Notes", "Your vault is not there", "Connect it")
            p.write_run_note = mock.Mock(side_effect=away)
            fakes = p.run("--no-discover")
        assert p.stop is not None, "the run ended as if nothing were wrong"
        self.assertEqual(
            p.stop.code,
            "Your vault is not at ~/Notes, so the note of this run could not be written, after 1 role went on your "
            "board. Connect it, then run this again.",
        )
        fakes["update_state"].assert_called()  # what it reviewed is remembered all the same
        for never in ("notify", "write_status", "alerts.heartbeat"):
            fakes[never].assert_not_called()

    def test_a_run_whose_every_review_failed_ends_as_a_stop_that_says_so(self) -> None:
        def setup(p: Pipeline) -> None:
            p.passed = [ranked("Dyno", url=f"https://example.com/dyno-{n}") for n in range(3)]
            p.verdicts["Dyno"] = {"decision": "error", "fault": "SLOW", "reason": "review failed: words"}

        p, fakes = self.run_pipeline("--no-discover", setup=setup, claude_backend="claude-code")
        assert p.stop is not None, "the run ended as if nothing were wrong"
        why = (
            "None of the 3 adverts could be reviewed: the AI took too long to answer. No role was added, and the next "
            f"run tries them again. To see whether the AI answers, run {files.program()} init --only ai."
        )
        self.assertEqual(p.stop.code, why)
        stats = fakes["write_run_note"].call_args.args[1]
        self.assertEqual((stats["reviewed"], stats["failed"], stats["none_reviewed"]), (0, p.passed, why))
        # main() reports the stop (report_stop), so nothing here says that a run finished or that no role is new
        for never in ("notify", "alerts.heartbeat", "publish"):
            fakes[never].assert_not_called()
        self.assertEqual([c.kwargs for c in fakes["write_status"].call_args_list], [{"problem": why}])
        self.assertEqual(fakes["update_state"].call_args.args[1](["seen before"]), ["seen before"])

    def test_a_run_goes_on_when_one_review_worked_or_one_or_two_failed_for_what_passes(self) -> None:
        for companies in (["Dyno"], ["Dyno", "Dyno"], ["Dyno", "Dyno", "Dyno", "Core"]):
            with self.subTest(companies):
                passed = [ranked(co, url=f"https://example.com/{n}") for n, co in enumerate(companies)]

                def setup(p: Pipeline, passed: list[Any] = passed) -> None:
                    p.passed = passed
                    p.verdicts["Dyno"] = failed_review(ai.Fault.SLOW)

                p, fakes = self.run_pipeline("--no-discover", setup=setup)
                self.assertIsNone(p.stop)
                self.assertEqual(len(fakes["write_run_note"].call_args.args[1]["failed"]), companies.count("Dyno"))
                fakes["alerts.heartbeat"].assert_called_once_with(p.cfg, ok=True)

    def test_a_run_of_one_or_two_stops_when_no_review_worked_and_the_cause_will_not_pass(self) -> None:
        fault = ai.Fault
        for faults, says in (
            (
                [fault.BROKEN],
                "The only advert could not be reviewed: the review ended in an error that rolecrawl does not know.",
            ),
            (
                [fault.UNREADABLE, fault.UNREADABLE],
                "None of the 2 adverts could be reviewed: the AI's answer could not be read.",
            ),
            (
                [fault.SLOW, fault.BROKEN],
                "None of the 2 adverts could be reviewed, 1 of them because the review ended in an error that rolecrawl does not know",
            ),
            ([fault.SLOW], ""),  # each of these passes by itself
            ([fault.OVERLOADED, fault.DROPPED], ""),
            ([fault.REFUSED], ""),  # and each of these can be the advert's own
            ([fault.CUT_SHORT, fault.USED_TOOLS], ""),
        ):
            with self.subTest(faults):

                def setup(p: Pipeline, faults: list[ai.Fault] = faults) -> None:
                    p.passed = [ranked(f"Company {n}", url=f"https://example.com/{n}") for n in range(len(faults))]
                    p.verdicts = {j["co"]: failed_review(f) for j, f in zip(p.passed, faults, strict=True)}

                p, fakes = self.run_pipeline("--no-discover", setup=setup)
                if not says:
                    self.assertIsNone(p.stop)
                    continue
                assert p.stop is not None, "the run ended as if nothing were wrong"
                self.assertTrue(str(p.stop.code).startswith(says), p.stop.code)
                self.assertTrue(
                    str(p.stop.code).endswith(f"Details: {ui.short(saved_files.LOGS / 'ai-error.log')}"), p.stop.code
                )
                self.assertNotIn("QUOTED", str(p.stop.code))
                self.assertNotIn("Details", names.short(p.stop.code))
                self.assertEqual(names.cause(p.stop), names.of_ai(faults[-1].name))
                # At a terminal too, as report_stop is silent there: `status` reads it from this note
                self.assertEqual(fakes["write_status"].call_args.kwargs["problem"], p.stop.code)

    def test_adverts_the_ai_declines_or_cannot_finish_never_stop_a_run_by_themselves(self) -> None:
        declined, cut, busy = "REFUSED", "CUT_SHORT", "OVERLOADED"

        def fail(p: Pipeline, faults: list[str]) -> None:
            p.passed = [ranked(f"Company {n}", url=f"https://example.com/{n}") for n in range(len(faults))]
            p.verdicts = {j["co"]: {"decision": "error", "fault": f} for j, f in zip(p.passed, faults, strict=True)}

        for reasons, stops in (
            ([declined] * 3, False),
            ([declined, declined, cut, busy, busy], False),
            ([declined] * 9, False),
            ([declined, declined, declined, declined, busy, busy, busy], True),
        ):
            with self.subTest(reasons):
                p, fakes = self.run_pipeline("--no-discover", setup=lambda p, reasons=reasons: fail(p, reasons))
                self.assertEqual(p.stop is not None, stops)
                self.assertEqual(len(fakes["write_run_note"].call_args.args[1]["failed"]), len(reasons))
                if p.stop:  # the fault is named, not the commoner reason that is no fault
                    said = "None of the 7 adverts could be reviewed, 3 of them because the AI was too busy to answer."
                    self.assertIn(said, str(p.stop.code))

    def test_ten_declined_adverts_stop_a_run_as_what_goes_with_each_can_be_the_cause(self) -> None:
        def failed(n: int) -> list[dict[str, Any]]:
            return [ranked("Dyno") | {"verdict": {"decision": "error", "fault": "REFUSED"}} for _ in range(n)]

        self.assertEqual(run.none_reviewed(failed(9), CFG), "")
        why = run.none_reviewed(failed(10), CFG)
        self.assertIn("None of the 10 adverts could be reviewed: the AI declined to answer. ", why)
        self.assertIn("Check what goes with every advert: your evidence, your settings,", why)

    def seen_after(self, fakes: dict[str, mock.Mock], seen: list[str]) -> list[str]:
        """What seen.json holds once each change that the run made to it is in."""
        for call in fakes["update_state"].call_args_list:
            seen = call.args[1](seen)
        return seen

    def remembered(self, seen: list[str], *faults: str) -> tuple[list[str], dict[str, Any], str]:
        """What seen.json holds after a run that reviews one advert and has these faults for others, its stats and log."""

        def setup(p: Pipeline) -> None:
            p.passed = [
                ranked("Core"),
                *(ranked(f"Dyno {n}", url=f"https://d.example/{n}") for n in range(len(faults))),
            ]
            p.verdicts |= {f"Dyno {n}": {"decision": "error", "fault": f} for n, f in enumerate(faults)}
            p.seen = seen

        p, fakes = self.run_pipeline("--no-discover", setup=setup)
        return self.seen_after(fakes, seen), fakes["write_run_note"].call_args.args[1], "\n".join(p.trace.events)

    def test_an_advert_the_ai_declines_is_asked_about_once_more_and_then_set_aside(self) -> None:
        url = "https://d.example/0"
        after_one, stats, log = self.remembered([], "REFUSED")
        self.assertNotIn(url, after_one)
        self.assertFalse(changes.set_aside(stats["failed"][0]))
        self.assertIn("the next run tries it again", log)
        after_two, stats, log = self.remembered(after_one, "REFUSED")
        self.assertIn(url, after_two)
        self.assertTrue(changes.set_aside(stats["failed"][0]))
        self.assertNotIn("tries it again", log)
        self.assertIn("declined 1 advert for the second time, so no later run asks about it", log)

    def test_any_other_failed_review_is_tried_again_as_often_as_it_fails(self) -> None:
        seen: list[str] = []
        for _ in range(3):
            seen, stats, _ = self.remembered(seen, "CUT_SHORT", "SLOW", "BROKEN")
            self.assertEqual([j for j in seen if "d.example" in j], [])
            self.assertFalse(any(changes.set_aside(j) for j in stats["failed"]))

    def test_a_run_that_stops_as_nothing_could_be_reviewed_sets_no_advert_aside(self) -> None:
        """Your evidence or your settings can be the cause then, as they go with every advert."""

        for n in (1, 3, 9, 10):  # below ten, the run ends as any other
            with self.subTest(n):
                p, fakes = self.run_pipeline("--no-discover", setup=lambda p, n=n: self.all_declined_before(p, n))
                self.assertEqual(p.stop is not None, n == 10)
                self.assertEqual(self.seen_after(fakes, []), [])

    def all_declined_before(self, p: Pipeline, n: int) -> None:
        """A run of `n` adverts, each declined for the second time."""
        p.passed = [ranked("Dyno", url=f"https://d.example/{i}") for i in range(n)]
        p.verdicts["Dyno"] = {"decision": "error", "fault": "REFUSED"}
        p.seen = [f"{run.DECLINED}https://d.example/{i}" for i in range(n)]

    def test_an_advert_is_set_aside_only_once_the_run_note_that_names_it_is_written(self) -> None:
        def setup(p: Pipeline) -> None:
            self.all_declined_before(p, 1)
            p.passed.append(ranked("Core"))
            p.write_run_note = mock.Mock(side_effect=roles.VaultAwayError("Gone", "Gone", "Connect it"))

        p, fakes = self.run_pipeline("--no-discover", setup=setup)
        self.assertIsNotNone(p.stop)
        seen = self.seen_after(fakes, [])
        self.assertIn(f"{run.DECLINED}https://d.example/0", seen)
        self.assertNotIn("https://d.example/0", seen)  # so the next run asks again, and names it then
        self.assertNotIn("no later run asks", "\n".join(p.trace.events))

    def test_a_dry_run_sets_nothing_aside_and_says_nothing_of_it(self) -> None:
        def setup(p: Pipeline) -> None:
            self.all_declined_before(p, 1)
            p.passed.append(ranked("Core"))

        p, fakes = self.run_pipeline("--dry-run", setup=setup)
        self.assertFalse(changes.set_aside(p.passed[0]))
        self.assertNotIn("no later run asks", "\n".join(p.trace.events))
        fakes["update_state"].assert_not_called()

    def test_an_edited_advert_whose_review_failed_is_listed_as_not_reviewed_only(self) -> None:
        def setup(p: Pipeline) -> None:
            p.passed = [p.passed[2] | {"edited": True}, p.passed[3] | {"edited": True}]

        _, fakes = self.run_pipeline("--no-discover", setup=setup)
        stats = fakes["write_run_note"].call_args.args[1]
        self.assertEqual([j["co"] for j in stats["edited"]], ["Core"])
        self.assertEqual([j["co"] for j in stats["failed"]], ["Dyno"])

    def test_a_dry_run_whose_every_review_failed_stops_too(self) -> None:
        def setup(p: Pipeline) -> None:
            p.passed = [ranked("Dyno") for _ in range(3)]

        p, why = self.stopped("--dry-run", setup=setup)
        self.assertTrue(
            why.startswith(
                "None of the 3 adverts could be reviewed: the review ended in an error that rolecrawl does not know"
            ),
            why,
        )
        self.assertEqual(p.trace.events[-1], "info dry run: nothing written")

    def test_the_stop_names_the_commonest_reason_and_what_to_do_about_it(self) -> None:
        cases = [
            (["SLOW"] * 3, "the AI took too long to answer. ", "To see whether the AI answers, run "),
            (
                ["words nobody knows"] * 3,
                "the review ended in an error that rolecrawl does not know. ",
                "init --only ai.",
            ),
            (
                ["OVERLOADED", "OVERLOADED", "UNREADABLE"],
                "None of the 3 adverts could be reviewed, 2 of them because the AI was too busy to answer",
                "",
            ),
        ]
        for faults, because, fix in cases:
            with self.subTest(because):
                jobs = [ranked("Dyno") | {"verdict": {"decision": "error", "fault": f}} for f in faults]
                why = run.none_reviewed(jobs, CFG)
                self.assertIn(because, why)
                self.assertIn(fix, why)

    def test_nothing_the_ai_said_reaches_the_screen_the_log_or_an_alert(self) -> None:
        said = "sk-ant-api03-SECRET at /home/alex/private: You are reviewing for Alex, floor 60000"

        def setup(p: Pipeline) -> None:
            p.passed = [ranked("Dyno") for _ in range(3)]
            p.verdicts["Dyno"] = {"decision": "error", "reason": f"review failed: {said}"}

        p, why = self.stopped("--no-discover", setup=setup)
        for line in (why, *p.trace.events):
            for part in ("SECRET", "/home/alex", "Alex", "60000"):
                self.assertNotIn(part, line)

    def test_a_run_whose_only_reviews_failed_before_claude_was_lost_adds_nothing(self) -> None:
        def setup(p: Pipeline) -> None:
            p.passed, p.reviews = [p.passed[3], p.passed[0]], 1

        p, why = self.stopped("--no-discover", setup=setup)
        self.assertEqual(why, "Stopped before any role was added: Your plan's usage limit is reached.")
        failed = (
            "Dyno, Frontend Engineer could not be reviewed: the review ended in an error that rolecrawl does not know"
        )
        self.assertEqual(
            p.trace.events[-4:],
            ["call review", "call attended", f"error {failed}", f"warning {failed}. The next run tries it again."],
        )

    def test_a_dry_run_that_loses_claude_partway_says_so(self) -> None:
        def setup(p: Pipeline) -> None:
            p.reviews = 1

        p, why = self.stopped("--dry-run", setup=setup)
        self.assertTrue(why.startswith("Stopped partway: 1 of 5 adverts was reviewed, and 0 roles added."), why)
        self.assertEqual(p.trace.events[-1], "info dry run: nothing written")

    def test_ctrl_c_says_how_many_finished_reviews_are_kept(self) -> None:
        for reviews, text in (
            (5, "4 finished reviews are kept, so the next run does not ask the AI about those adverts again."),
            (1, "1 finished review is kept, so the next run does not ask the AI about that advert again."),
            (0, ""),
        ):
            with self.subTest(reviews), tempfile.TemporaryDirectory() as tmp:
                p = Pipeline(tmp)
                p.reviews, p.reviews_end = reviews, KeyboardInterrupt()
                with mock.patch.object(ui, "say") as say, self.assertRaises(KeyboardInterrupt):
                    p.run("--no-discover")
                self.assertEqual([c.args for c in say.call_args_list], [(text,)] if text else [])
                self.assertNotIn("call update_state", p.trace.events)

    def test_a_dry_run_keeps_no_review_and_says_so_when_it_is_stopped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Pipeline(tmp)
            p.reviews, p.reviews_end = 1, KeyboardInterrupt()
            with mock.patch.object(ui, "warn") as warn, self.assertRaises(KeyboardInterrupt):
                p.run("--dry-run")
        self.assertEqual(p.kept, [None])
        warn.assert_called_once_with("1 finished review is not kept, as a preview keeps nothing.")

    def test_a_run_past_the_day_limit_of_calls_stops_and_names_the_setting(self) -> None:
        def setup(p: Pipeline) -> None:
            p.review_error = llm.CallLimitError(400)

        p, why = self.stopped("--no-discover", setup=setup)
        self.assertEqual(
            why,
            "Stopped before any role was added: Today's limit of 400 calls to the AI is reached. Calls start again "
            "at midnight, local time. To go on now, raise max_calls_per_day in config.toml.",
        )
        self.assertEqual(p.trace.events[-2:], ["call review", "call attended"])

    def test_an_evidence_file_still_full_of_placeholders_stops_the_run(self) -> None:
        def setup(p: Pipeline) -> None:
            p.placeholders += ["[Your job title]", "[Company]", "[A thing you built]"]

        p, why = self.stopped("--no-discover", setup=setup)
        self.assertEqual(p.trace.events[-1], "call unfilled_evidence")
        self.assertEqual(
            why,
            f"{ui.short(Path(CFG['evidence_file']))} still has 3 of the template's placeholders in square "
            "brackets, such as [Your job title]. Every advert is rated against this file. Nothing was changed. "
            "Replace them with your own facts first. To start the file from your CV instead, run "
            f"{files.program()} init --from <your CV>.",
        )

    def test_two_placeholders_left_in_the_evidence_file_do_not_stop_the_run(self) -> None:
        def setup(p: Pipeline) -> None:
            p.placeholders += ["[Company]", "[Your job title]"]

        p, _ = self.run_pipeline("--no-discover", setup=setup)
        self.assertEqual(p.trace.events[-1], "info added 1 role in 0s: now in Shortlisted on your board")

    def test_role_notes_in_the_old_layout_stop_the_run_before_anything_else(self) -> None:
        def setup(p: Pipeline) -> None:
            p.flat += [Path("a.md"), Path("b.md")]

        p, why = self.stopped("--no-discover", setup=setup)
        self.assertEqual(p.trace.events, START)
        self.assertEqual(
            why,
            f"2 role notes in {p.cfg['roles_dir']} use the older one-file layout. Nothing was changed. Move them "
            f"into folders first. To see the move, run {files.program()} migrate. To make it, add --apply to that.",
        )

    def test_an_ai_that_is_signed_out_stops_the_run_before_anything_is_downloaded(self) -> None:
        def signed_out(p: Any) -> None:
            p.signed_out = llm.SignInError("Claude is signed out. To fix it, sign in.")

        for options, stops in ((("--no-discover",), True), (("--dry-run",), True), (("--no-review",), False)):
            with self.subTest(options):
                p, _ = self.run_pipeline(*options, setup=signed_out)
                self.assertIn("is signed out. Nothing was changed. To fix it, ", str(p.stop.code)) if p.stop else None
                self.assertEqual("call collect_listings" in p.trace.events, not stops)

    def test_a_network_problem_stops_the_run_with_its_reason(self) -> None:
        def setup(p: Pipeline) -> None:
            p.network = "No network: try again."

        p, why = self.stopped("--no-discover", setup=setup)
        self.assertEqual(why, "No network: try again.")
        self.assertEqual(p.trace.events[-1], "call network_problem")


class ACompanyThatBlocksTheAI(unittest.TestCase):
    """A whole run against a Claude Code whose every answer is the block: what it says, tells and leaves in Status.md."""

    def setUp(self) -> None:
        state = own_state_folder(self)
        vault = state / "Notes"
        (vault / "Roles").mkdir(parents=True)
        self.cfg = CFG | {"vault": str(vault), "tracker_dir": vault, "roles_dir": vault / "Roles"}
        self.cfg["evidence_file"] = str(files.ROOT / "tests/evidence.md")
        self.note, self.saved = vault / "Status.md", state / "saved.json"
        self.saved.write_text(json.dumps([listing(co="Acme"), listing(co="Bolt")]), encoding="utf-8")
        result = {"is_error": True, "api_error_status": 403, "result": f"API Error: 403 {A_BLOCK}"}
        printed = events(result, refused_as("authentication_failed"))
        done = subprocess.CompletedProcess(["claude"], 1, printed, "")
        for target, attribute, value in (
            (run, "setup_logging", None),
            (run, "config", self.cfg),
            (llm, "config", self.cfg),
            (llm, "signed_out", None),
            (run, "gate", (list(json.loads(self.saved.read_text(encoding="utf-8"))), {})),
            (ai_program, "find", "/bin/claude"),
        ):
            self.enterContext(mock.patch.object(target, attribute, return_value=value))
        self.enterContext(ai_allowed())
        self.asked = self.enterContext(mock.patch.object(ai_program, "finished", return_value=done))
        self.send = self.enterContext(mock.patch.object(notify, "send"))
        self.enterContext(mock.patch.object(notify, "heartbeat"))

    def stopped(self, *options: str, attended: bool) -> str:
        """What the run says when it stops."""
        with (
            mock.patch.object(run, "attended", return_value=attended),
            mock.patch("sys.argv", ["rolecrawl run", "--from", str(self.saved), *options]),
            self.assertRaises(run.AIStopped) as stop,
        ):
            run.main()
        said = str(stop.exception.code)
        self.assertTrue(said.startswith("Stopped before any role was added: "), said)
        tells_of_the_block(self, said)
        return said

    def test_one_that_nobody_watches_says_it_in_an_alert_and_in_the_status_note(self) -> None:
        said = self.stopped(attended=False)
        _, title, alert = self.send.call_args.args
        self.assertEqual(title, names.ALERT + names.RUN_STOPPED)
        self.assertEqual(
            alert,
            "Your organisation does not allow Claude Code on its Claude subscription. Ask its admin, or use an API key. "
            "Once that is fixed, the next run with the same file catches up.",
        )
        self.assertIn(said[1:], re.sub(r"\\([_\\])", r"\1", self.note.read_text(encoding="utf-8")))

    def test_one_at_a_terminal_leaves_it_in_the_status_note_and_sends_no_alert(self) -> None:
        said = self.stopped(attended=True)
        self.send.assert_not_called()
        self.assertIn(said[1:], re.sub(r"\\([_\\])", r"\1", self.note.read_text(encoding="utf-8")))

    def test_a_preview_leaves_nothing(self) -> None:
        for attended in (True, False):
            self.stopped("--dry-run", attended=attended)
        self.assertFalse(self.note.exists())
        self.send.assert_not_called()

    def test_a_note_that_cannot_be_written_never_hides_why_the_run_stopped(self) -> None:
        full = OSError(errno.ENOSPC, "No space left on device")
        with mock.patch.object(run, "write_status", side_effect=full), self.assertLogs("rolecrawl.run", "ERROR"):
            self.stopped(attended=True)


class OneRunAtATime(unittest.TestCase):
    def setUp(self) -> None:
        self.state = own_state_folder(self)
        self.cfg = CFG | {"tracker_dir": self.state}
        self.enterContext(mock.patch.object(run, "setup_logging"))
        self.enterContext(mock.patch.object(run, "attended", return_value=False))
        self.enterContext(mock.patch.object(run, "discovery_due", return_value=False))
        self.enterContext(mock.patch.object(run, "config", return_value=self.cfg))
        self.alert = self.enterContext(mock.patch.object(notify, "send"))
        self.enterContext(mock.patch.object(notify, "heartbeat"))

    def stopped(self) -> str:
        """What Status.md says after a run that nobody watches stopped for the one going on."""
        with (
            mock.patch("sys.argv", ["run"]),
            self.assertNoLogs("rolecrawl.run", "WARNING"),  # the end of the run in the log says it, and once is enough
            self.assertRaises(SystemExit),
        ):
            run.main()
        return (self.state / "Status.md").read_text(encoding="utf-8")

    def test_a_vault_that_is_away_is_told_by_alert_without_its_path_and_nothing_is_made_in_its_place(self) -> None:
        away = self.state / "Notes"
        cfg = CFG | {"vault": str(away), "tracker_dir": away / "Job search", "roles_dir": away / "Job search" / "Roles"}
        with (
            mock.patch.object(run, "config", return_value=cfg),
            mock.patch("sys.argv", ["run"]),
            mock.patch.object(run, "attended", return_value=False),
            mock.patch.object(notify, "send") as alert,
            mock.patch.object(notify, "heartbeat") as beat,
            self.assertLogs("rolecrawl", "WARNING") as logs,
            self.assertRaises(SystemExit) as stop,
        ):
            run.main()
        self.assertIn(str(away), str(stop.exception.code))  # your own screen names the folder
        self.assertEqual(alert.call_args.args[1], "rolecrawl: the run stopped")
        self.assertEqual(
            alert.call_args.args[2],
            "Your vault is not where config.toml says. Connect its drive or let it sync. If you moved it, correct vault "
            "there. Once that is fixed, the next run catches up.",
        )
        self.assertEqual(beat.call_args.kwargs["detail"], alert.call_args.args[2])
        for told in (alert.call_args.args[2], beat.call_args.kwargs["detail"], *logs.output):
            self.assertNotIn(str(self.state), told)
        self.assertEqual(len(logs.output), 1)  # Status.md was left as it was, with no traceback
        self.assertFalse(away.exists())

    def test_an_unattended_run_that_stops_for_another_says_so_without_an_alert(self) -> None:
        work = work_marks.start_work("run")
        assert work is not None
        self.addCleanup(work_marks.end_work, work)
        self.assertIn("A run is already going", self.stopped())
        self.alert.assert_not_called()

    def test_a_run_that_hangs_is_told_of_once_with_what_to_do(self) -> None:
        for told in (1, 2):  # a second run that hangs is told of too
            work = work_marks.start_work("run")
            assert work is not None
            began = time.time() - work_marks.HUNG_AFTER - told
            os.utime(work_marks._work_file("run"), (began, began))
            for _ in range(3):
                self.assertIn(f"end process {os.getpid()}", self.stopped())
            self.assertEqual(self.alert.call_count, told)
            work_marks.end_work(work)

    def test_the_process_named_is_right_after_a_run_with_a_longer_number_was_cut_off(self) -> None:
        work_marks._work_file("run").parent.mkdir(parents=True, exist_ok=True)
        work_marks._work_file("run").write_bytes(b"1812345")
        with mock.patch.object(os, "getpid", return_value=3121):
            work = work_marks.start_work("run")
        assert work is not None
        self.addCleanup(work_marks.end_work, work)
        began = time.time() - work_marks.HUNG_AFTER - 1
        os.utime(work_marks._work_file("run"), (began, began))
        self.assertIn("end process 3121,", work_marks.hung_run()[0])

    def test_a_preview_without_reviews_holds_up_no_run(self) -> None:
        def another(_: object) -> None:
            self.assertEqual(work_marks.work_on("run"), "")

        with mock.patch("sys.argv", ["run", "--no-review"]), mock.patch.object(run, "whole_run", side_effect=another):
            run.main()

    def test_a_run_failed_when_its_ai_stopped_and_not_after_the_search_for_companies(self) -> None:
        did: list[str] = []
        with (
            mock.patch("sys.argv", ["run"]),
            mock.patch.object(run, "whole_run", side_effect=run.AIStopped("None of the 3 reviews worked.")),
            mock.patch.object(run, "attended", return_value=False),
            mock.patch("rolecrawl.logs.stopped_now", side_effect=lambda: did.append("stopped")),
            mock.patch.object(run, "report_stop", side_effect=lambda _: did.append("Status.md")),
            mock.patch.object(run, "look_for_companies", side_effect=lambda *_: did.append("companies")),
            self.assertRaises(SystemExit),
        ):
            run.main()
        self.assertEqual(did, ["stopped", "Status.md", "companies"])

    def test_a_preview_that_stops_reports_nothing_however_it_is_typed(self) -> None:
        for typed in (["--dry-run"], ["-n"], ["-nl5"], ["--dry"], ["--no-review"], ["--no-rev"]):
            with (
                self.subTest(typed=typed),
                mock.patch("sys.argv", ["run", *typed]),
                mock.patch.object(run, "whole_run", side_effect=SystemExit("no evidence file")),
                mock.patch.object(run, "report_stop") as report,
            ):
                with self.assertRaisesRegex(SystemExit, "no evidence file"):
                    run.main()
                report.assert_not_called()

    def test_a_run_starts_although_status_held_its_lock_for_a_moment(self) -> None:
        with (
            mock.patch("sys.argv", ["run"]),
            mock.patch("time.sleep"),
            mock.patch.object(work_marks, "start_work", side_effect=[None, 7]),
            mock.patch.object(run, "end_work"),
            mock.patch.object(run, "whole_run") as whole,
        ):
            run.main()
        whole.assert_called_once()

    def test_a_second_run_stops_with_a_message(self) -> None:
        work = work_marks.start_work("run")
        assert work is not None
        with (
            mock.patch("sys.argv", ["run"]),
            mock.patch.object(run, "whole_run") as whole,
            mock.patch.object(run, "report_stop") as report,
            mock.patch.object(run, "attended", return_value=True),
        ):
            with self.assertRaisesRegex(SystemExit, "A run is already going"):
                run.main()
            whole.assert_not_called()
            report.assert_not_called()
            work_marks.end_work(work)
            run.main()
            run.main()  # a run that ended leaves nothing in the way
        self.assertEqual(whole.call_count, 2)


class SharedFilesInARun(unittest.TestCase):
    """What a run saves at its end keeps what another process saved while it was reviewing."""

    def test_remembering_the_batch_keeps_adverts_another_process_saw_meanwhile(self) -> None:
        from rolecrawl.listings import key
        from rolecrawl.saved_files import load_state, update_state

        own_state_folder(self)
        update_state("seen.json", lambda now: [*now, "https://example.com/added-by-hand"], [])
        job = listing(url="https://example.com/reviewed", verdict={"decision": "exclude"})
        with mock.patch.object(changes, "remember"):
            run.remember_reviewed([job], {})
        self.assertEqual(
            load_state("seen.json", []),
            sorted(["https://example.com/added-by-hand", "https://example.com/reviewed", key(job)]),
        )

    def test_saving_verdicts_holds_the_lock_from_reading_the_days_file_to_writing_it(self) -> None:
        import json

        own_state_folder(self)
        with tempfile.TemporaryDirectory() as tmp:
            day = Path(tmp) / "2026-12-21_reviewed.json"
            day.write_text(json.dumps([{"url": "https://example.com/earlier"}]), encoding="utf-8")
            other = [{"url": "https://example.com/by-another-process"}]
            with (
                mock.patch.object(run, "REVIEWS", Path(tmp)),
                mock.patch.object(run, "today", return_value="2026-12-21"),
                second_writer_after(json, "loads", lambda: run.save_verdicts(other)),
            ):
                run.save_verdicts([{"url": "https://example.com/this-run"}])
            urls = [j["url"] for j in json.loads(day.read_text(encoding="utf-8"))]
        self.assertEqual(
            urls,
            ["https://example.com/earlier", "https://example.com/this-run", "https://example.com/by-another-process"],
        )


class WatchlistBoards(unittest.TestCase):
    """A watchlist page on a job board rolecrawl reads is read through that board's reader."""

    def test_a_watchlist_page_on_teamtailor_breezy_or_smartrecruiters_is_read_as_that_board(self) -> None:
        watchlist = [
            {"name": "Acme", "careers_url": "https://acme.teamtailor.com/jobs"},
            {"name": "Bolt", "careers_url": "https://bolt.breezy.hr/"},
            {"name": "Core", "careers_url": "https://jobs.smartrecruiters.com/Core"},
            {"name": "Dune", "careers_url": "https://careers.dune.example/jobs"},
            {"name": "Edge", "careers_url": "https://www.linkedin.com/company/edge/jobs"},  # never read: left out
            {"name": "Fern", "careers_url": "https://me:pw@careers.fern.example/jobs"},  # its name would be saved
        ]
        self.assertEqual(
            run.watchlist_boards(CFG | {"watchlist": watchlist}),
            [
                {"ats": "teamtailor", "slug": "acme"},
                {"ats": "breezy", "slug": "bolt"},
                {"ats": "smartrecruiters", "slug": "Core"},
                {"ats": "careers", "slug": "https://careers.dune.example/jobs", "name": "Dune"},
            ],
        )

    def test_a_watchlist_page_whose_board_name_could_leave_that_board_is_read_as_a_careers_page(self) -> None:
        url = "https://jobs.ashbyhq.com/..%2F..%2Fother"
        self.assertEqual(
            run.watchlist_boards(CFG | {"watchlist": [{"name": "Edge", "careers_url": url}]}),
            [{"ats": "careers", "slug": url, "name": "Edge"}],
        )


class WhatARunSays(unittest.TestCase):
    """A run at a terminal, for someone who does not know how rolecrawl works (issue 645). The log has more of each line."""

    maxDiff = None

    def said(self, *options: str, setup: Any = None, **cfg: object) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            self.run_of = Pipeline(tmp, **cfg)
            if setup:
                setup(self.run_of)
            self.run_of.run(*options)
        return self.run_of.trace.screen

    def test_it_says_in_sentences_what_it_read_rated_and_added(self) -> None:
        self.assertEqual(
            self.said("--no-discover"),
            [
                "Read 5 adverts. All of them are new and pass your rules, and the AI now reviews those.",
                "Acme, Frontend Engineer is rated High. The pay is €50,000 to €60,000 a year.",
                "Echo, Frontend Engineer is rated Medium. The pay is €50,000 to €60,000 a year.",
                (
                    "Warning: Dyno, Frontend Engineer could not be reviewed: the review ended in an error that rolecrawl "
                    "does not know. The next run tries it again."
                ),
                "Added 1 role to Shortlisted on your board.",
            ],
        )

    def test_the_log_has_the_counts_the_seconds_and_the_file_with_each_error(self) -> None:
        self.said("--no-discover")
        log = "\n".join(self.run_of.trace.events)
        self.assertIn(collected(5, "reviewing 5"), log)
        for line in INCLUDED:
            self.assertIn(line, log)
        self.assertIn("info added 1 role in 0s: now in Shortlisted on your board", log)

    def test_many_reviews_that_fail_for_one_reason_are_one_line_with_their_number(self) -> None:
        def setup(p: Pipeline) -> None:
            p.passed = [ranked(f"Acme {n}") for n in range(14)]
            p.verdicts = {j["co"]: VERDICTS["Dyno" if n < 12 else "Acme"] for n, j in enumerate(p.passed)}

        said = self.said("--no-discover", setup=setup)
        self.assertEqual(
            [line for line in said if "could not be reviewed" in line],
            [
                (
                    "Warning: 12 adverts could not be reviewed: the review ended in an error that rolecrawl does not know. "
                    "The next run tries them again."
                )
            ],
        )
        self.assertEqual(said[-1], "No role was added to your board.")
        each = [e for e in self.run_of.trace.events if e.startswith("error Acme ") and "could not be reviewed" in e]
        self.assertEqual(len(each), 12)

    def test_a_fault_of_its_own_is_told_once_with_the_file_of_its_details_at_the_end(self) -> None:
        report = ui.short(saved_files.LOGS / "crash-2026-12-31-120000.log")
        fault = (
            "Something went wrong in rolecrawl itself, which is a bug. Please report it, with the file that has the "
            f"details. Details: {report}"
        )

        def setup(p: Pipeline) -> None:
            failed = {"decision": "error", "fault": names.CRASHED, "told": fault}
            p.verdicts = {co: verdict if co == "Acme" else failed for co, verdict in VERDICTS.items()}

        [failed] = [line for line in self.said("--no-discover", setup=setup) if "could not be reviewed" in line]
        self.assertEqual(
            failed,
            "Warning: 4 adverts could not be reviewed. Something went wrong in rolecrawl itself, which is a bug. Please "
            f"report it, with the file that has the details. The next run tries them again. Details: {report}",
        )

    def test_a_run_that_adds_nothing_says_so_last(self) -> None:
        for passed, read, last in (
            ([], "Read 5 adverts. No new one passes your rules today, so there is nothing to review.", ""),
            (["Core"], "Read 5 adverts. 1 of them is new and passes your rules, and the AI now reviews it.", "none"),
        ):
            with self.subTest(passed):
                said = self.said(
                    "--no-discover", setup=lambda p, passed=passed: setattr(p, "passed", [ranked(co) for co in passed])
                )
                self.assertEqual(said[0], read)
                none = "No new advert suits you today, so none was added to your board."
                self.assertEqual(said[-1], none if last else "No role was added to your board.")
                logged = "info added 0 roles in 0s" + (": none suits you" if last else "")
                self.assertIn(logged, self.run_of.trace.events)

    def test_a_role_that_the_ai_took_and_that_is_not_added_never_counts_as_one_that_does_not_fit(self) -> None:
        def closed(p: Pipeline) -> None:
            p.passed = p.closed = [ranked("Acme")]

        for why, setup in {
            "research found it closed to where you live": closed,
            "the tracker has it": lambda p: setattr(p, "passed", [ranked("Echo")]),
            "its fit is under tracker_min_fit": lambda p: setattr(p, "passed", [ranked("Bolt")]),
        }.items():
            with self.subTest(why):
                self.assertEqual(self.said("--no-discover", setup=setup)[-1], "No role was added to your board.")
                self.assertIn("info added 0 roles in 0s", self.run_of.trace.events)
                stats = self.run_of.fakes["write_run_note"].call_args.args[1]
                self.assertIn("No role was added from the 1 advert", publish.no_new_roles(stats))

    def test_a_run_that_stops_after_the_reviews_says_once_which_of_them_failed(self) -> None:
        full = OSError(errno.ENOSPC, "No space left on device")
        away = roles.VaultAwayError("Your vault is not at ~/Notes", "Your vault is not there", "Connect it")
        failed = "Warning: Dyno, Frontend Engineer could not be reviewed: "
        for step, stop in (
            ("pay", KeyboardInterrupt),
            ("save_verdicts", full),
            ("research.research_jobs", KeyboardInterrupt),
            ("publish", full),
            ("publish", away),
            ("check_live", KeyboardInterrupt),
            ("source_health", full),
            ("direct.coverage", saved_files.StateBusyError("busy")),
            ("write_run_note", full),
            ("write_run_note", away),
            ("write_status", KeyboardInterrupt),
        ):
            with self.subTest(step=step, stop=stop), tempfile.TemporaryDirectory() as tmp:
                p = Pipeline(tmp)
                p.stops_at = (step, stop)
                with (
                    contextlib.suppress(OSError, KeyboardInterrupt, saved_files.StateBusyError),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    p.run("--no-discover")
                self.assertEqual(
                    [line[: len(failed)] for line in p.trace.screen if "could not be reviewed" in line], [failed]
                )
                self.assertFalse([line for line in p.trace.screen if line.startswith("Added ")])
                logged = [e for e in p.trace.events if e.startswith("error Dyno, Frontend Engineer could not be rev")]
                self.assertEqual(len(logged), 1)

    def test_a_run_that_stops_during_the_reviews_says_which_have_failed_by_then(self) -> None:
        def stopped(co: list[str], reviews: int, end: BaseException) -> list[str]:
            """What the screen has of a run of these companies that ends so, after this many reviews."""
            with tempfile.TemporaryDirectory() as tmp:
                p = Pipeline(tmp)
                p.passed, p.reviews, p.reviews_end = [ranked(c) for c in co], reviews, end
                with (
                    contextlib.suppress(KeyboardInterrupt),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    p.run("--no-discover")
                self.assertEqual(sum(e.startswith("error Dyno, ") for e in p.trace.events), "Dyno" in co[:reviews])
                self.stop = p.stop
                return [line for line in p.trace.screen if "could not be reviewed" in line]

        failed = [
            (
                "Warning: Dyno, Frontend Engineer could not be reviewed: the review ended in an error that rolecrawl "
                "does not know. The next run tries it again."
            )
        ]
        self.assertEqual(stopped(["Acme", "Dyno", "Echo"], 2, KeyboardInterrupt()), failed)
        self.assertEqual(stopped(["Acme", "Dyno", "Echo"], 1, KeyboardInterrupt()), [])
        limit = llm.LimitError("Your plan's usage limit is reached.")
        self.assertEqual(stopped(["Dyno", "Echo"], 1, limit), failed)  # no other was reviewed, for a reason of its own
        assert self.stop is not None
        self.assertIn("Stopped before any role was added: Your plan's usage limit is reached.", str(self.stop.code))

    def test_a_run_in_which_every_review_failed_says_so_once_however_it_ends(self) -> None:
        full = OSError(errno.ENOSPC, "No space left on device")
        away = roles.VaultAwayError("Your vault is not at ~/Notes", "Your vault is not there", "Connect it")
        for stop, by_reason, in_all in ((None, 0, 0), (full, 1, 0), (away, 0, 1)):
            with self.subTest(stop=stop), tempfile.TemporaryDirectory() as tmp:
                p = Pipeline(tmp)
                p.passed = [ranked(f"Dyno {n}") for n in range(12)]
                p.verdicts = {j["co"]: {"decision": "error", "fault": "SLOW"} for j in p.passed}
                p.stops_at = ("write_run_note", stop) if stop else None
                with contextlib.suppress(OSError), contextlib.redirect_stderr(io.StringIO()):
                    p.run("--no-discover")
                self.assertEqual(sum("12 adverts could not be reviewed: " in x for x in p.trace.screen), by_reason)
                self.assertEqual(sum("None of the 12 adverts could be " in x for x in p.trace.screen), in_all)
                if stop is None:
                    assert p.stop is not None
                    self.assertIn("None of the 12 adverts could be reviewed", str(p.stop.code))

    def test_a_run_that_stops_before_it_put_an_advert_aside_says_that_its_review_failed(self) -> None:
        def setup(p: Pipeline) -> None:
            p.verdicts["Dyno"] = {"decision": "error", "fault": "REFUSED"}
            p.seen = [f"{run.DECLINED}https://example.com/dyno"]

        for step, says in (
            ("write_run_note", "Dyno, Frontend Engineer could not be reviewed: the AI declined to answer."),
            ("write_status", "The AI declined 1 advert for the second time, so no later run asks about it."),
        ):
            with self.subTest(step), tempfile.TemporaryDirectory() as tmp:
                p = Pipeline(tmp)
                setup(p)
                p.stops_at = (step, KeyboardInterrupt)
                with self.assertRaises(KeyboardInterrupt):
                    p.run("--no-discover")
                [said] = [line for line in p.trace.screen if "declined" in line]
                self.assertTrue(said.startswith(f"Warning: {says}"), said)

    def test_a_run_from_a_file_promises_nothing_for_a_run_that_reads_the_job_boards(self) -> None:
        said = self.said("--from", "saved.json", "--limit", "4")
        self.assertIn("The AI now reviews the best 4, and the next run with the same file takes the rest.", said[0])
        self.assertIn("The next run with the same file tries it again.", " ".join(said))
        dry = self.said("--from", "saved.json", "--dry-run")
        self.assertEqual(
            dry[-1],
            "No role was added to your board, as this was a dry run. The next run with the same file reviews these "
            "adverts again.",
        )
        self.said("--from", "saved.json", setup=lambda p: setattr(p, "reviews", 4))
        assert self.run_of.stop is not None
        self.assertIn(" The next run with the same file reviews the rest.", str(self.run_of.stop.code))
        stats = self.run_of.fakes["write_run_note"].call_args.args[1]
        for point in publish.not_reviewed(stats):
            self.assertIn("he next run with the same file", point)
        said = self.said("--from", "-", "--limit", "4")  # what came on stdin is no file
        self.assertIn("and the next run with the same input takes the rest.", said[0])
        self.assertNotIn("file", " ".join(said))

    def test_the_alert_of_a_run_from_a_file_promises_nothing_for_a_run_that_reads_the_job_boards(self) -> None:
        away = roles.VaultAwayError("Your vault is not at ~/Notes", "Your vault is not there", "Connect it")
        limit, spent, signed_out = llm.LimitError("Limit."), llm.BudgetError("Spent."), llm.SignInError("Signed out.")
        stops: list[BaseException] = [
            OSError(errno.ENOSPC, "No space left on device"),
            roles.VaultAwayStop(away),
            saved_files.StateBusyError("busy"),
            *(
                run.AIStopped(names.Reason("It stopped.", f"It stopped. {e.next_run(partway=partway)}"))
                for e in (limit, spent, signed_out)
                for partway in (False, True)
            ),
        ]
        for stop in stops:
            for source, says in (("saved.json", " with the same file "), ("-", " with the same input "), ("", " ")):
                with (
                    self.subTest(stop=stop, source=source),
                    mock.patch("sys.argv", ["rolecrawl run", "--no-discover", *(["--from", source] if source else [])]),
                    mock.patch.object(run, "run", side_effect=stop),
                    mock.patch.object(run, "attended", return_value=False),
                    mock.patch.object(run, "config", return_value=CFG),
                    mock.patch.object(run, "write_status") as status,
                    mock.patch.object(notify, "send", return_value=False) as send,
                    mock.patch.object(notify, "heartbeat"),
                    self.assertRaises(type(stop)),
                ):
                    run.main()
                told = send.call_args.args[2]
                self.assertRegex(told, rf"[Tt]he (next run|first run after midnight){says}(tries|catches|does)")
                self.assertNotIn("next run catches", status.call_args.kwargs["problem"] if source else "")

    def test_a_ctrl_c_in_a_run_from_a_file_promises_the_ratings_to_another_run_of_that_file(self) -> None:
        for unsaved, says in (
            (0, "so the next run with the same file does not ask"),
            (1, "The next run with the same file asks the AI"),
        ):
            kept = review.Kept(Path("kept.jsonl"))
            kept.unsaved = unsaved
            with (
                contextlib.redirect_stderr(io.StringIO()) as err,
                self.assertRaises(KeyboardInterrupt),
                run.reviews_counted_if_stopped(
                    [{"verdict": {"decision": "include"}}], kept, "the next run with the same file"
                ),
            ):
                raise KeyboardInterrupt
            self.assertIn(says, " ".join(err.getvalue().split()))

    def test_a_run_that_stops_partway_says_what_it_added_before_why_it_stopped(self) -> None:
        said = self.said("--no-discover", setup=lambda p: setattr(p, "reviews", 2))
        self.assertEqual(said[-1], "Added 1 role to Shortlisted on your board.")
        assert self.run_of.stop is not None
        self.assertTrue(str(self.run_of.stop.code).startswith("Stopped partway: 2 of 5 adverts were reviewed, "))

    def test_the_search_for_new_companies_says_that_the_run_is_over_and_how_to_stop(self) -> None:
        with (
            mock.patch("sys.argv", ["rolecrawl run", "--discover"]),
            mock.patch.object(subprocess, "Popen", side_effect=OSError(errno.ENOENT, "No such file or directory")),
            self.assertLogs("rolecrawl.run", "INFO") as logs,
        ):
            run.look_for_companies(run.options(), time.monotonic())
        self.assertEqual(
            on_a_screen(logs.records),
            [
                (
                    "The run is over. rolecrawl now looks for new companies for the next one, for up to 40 minutes. To stop "
                    "that, press Ctrl+C. It keeps the companies that it has found."
                ),
                "Warning: rolecrawl could not look for new companies: No such file or directory.",
            ],
        )
        self.assertIn("discover.log", logs.output[0])

    def test_a_preview_says_that_nothing_was_added_and_keeps_its_table(self) -> None:
        self.assertEqual(
            self.said("--dry-run")[-1],
            "No role was added to your board, as this was a dry run. The next run reviews these adverts again.",
        )
        said = self.said("--no-review")
        self.assertEqual(
            said[:2],
            [
                "Read 5 adverts. All of them are new and pass your rules.",
                "The AI would review 5 adverts, best match first:",
            ],
        )
        self.assertRegex(said[2], r"^Match  Company  Role  +Days open  Skills you lack$")
        self.assertEqual(
            self.said("--no-review", setup=lambda p: setattr(p, "passed", [])),
            ["Read 5 adverts.", "No new one passes your rules today, so there is nothing to review."],
        )

    def test_how_many_adverts_pass_is_said_for_every_count(self) -> None:
        new, changed = listing(), listing() | {"edited": True}
        for read, passed, reviewed, says in (
            (1, [new], 1, "Read 1 advert. It is new and passes your rules, and the AI now reviews it."),
            (1, [], 0, "Read 1 advert. No new one passes your rules today, so there is nothing to review."),
            (24310, [new] * 41, 41, ("Read 24,310 adverts. 41 of them are new and pass your rules, and the AI now "
             "reviews those.")),
            (24310, [new, changed], 2, ("Read 24,310 adverts. 2 of them are new or changed and pass your rules, and the "
             "AI now reviews those.")),
            (24310, [new] * 1200, 100, ("Read 24,310 adverts. 1,200 of them are new and pass your rules. The AI now "
             "reviews the best 100, and the next run takes the rest.")),
            (9, [new] * 2, 1, ("Read 9 adverts. 2 of them are new and pass your rules. The AI now reviews the best one, "
             "and the next run takes the rest.")),
        ):  # fmt: skip
            with self.subTest(says):
                self.assertEqual(run.what_passed(read, passed, reviewed, preview=False), says)

    def test_the_last_line_says_how_many_where_and_how_long(self) -> None:
        for added, seconds, says in (
            (1, 0.4, "Added 1 role to Shortlisted on your board."),
            (4, 1, "Added 4 roles to Shortlisted on your board, in 1 second."),
            (1200, 251, "Added 1,200 roles to Shortlisted on your board, in 4 minutes."),
            (0, 251, "No role was added to your board. The run took 4 minutes."),
        ):
            with self.subTest(says):
                self.assertEqual(run.what_was_added(added, seconds, none_suit=False), says)
        self.assertEqual(
            run.what_was_added(0, 60, none_suit=True),
            "No new advert suits you today, so none was added to your board. The run took 1 minute.",
        )


class Output(unittest.TestCase):
    def run_main(self, *argv: str, stdin: str = "") -> tuple[str, str]:
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(run, "config", return_value=CFG),
            mock.patch.object(run, "setup_logging"),
            mock.patch("sys.argv", ["run", *argv]),
            mock.patch("sys.stdin", io.StringIO(stdin)),
            mock.patch.dict(os.environ, {"NO_COLOR": "1"}),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            run.run(run.options())
        return out.getvalue(), err.getvalue()

    def test_no_review_prints_only_the_table_on_stdout_from_listings_on_stdin(self) -> None:
        jobs = [listing(title="Frontend Engineer, Acme Remote", url="https://example.com/stdin-1")]
        out, err = self.run_main("--from", "-", "--no-review", stdin=json.dumps(jobs))
        lines = out.splitlines()
        self.assertTrue(lines, err)
        self.assertIn("Company", lines[0])
        self.assertTrue(all("Acme" in line for line in lines[1:]))
        self.assertIn("The AI would review", err)

    def test_two_options_that_ask_for_opposite_things_are_refused(self) -> None:
        said = io.StringIO()
        argv = mock.patch("sys.argv", ["rolecrawl run", "--discover", "--no-discover"])
        with argv, contextlib.redirect_stderr(said), self.assertRaises(SystemExit) as stop:
            run.options()
        self.assertEqual(stop.exception.code, 2)
        self.assertIn("--discover and --no-discover ask for opposite things", said.getvalue())

    def test_a_limit_under_one_is_refused_before_anything_is_read(self) -> None:
        for limit in ("0", "-5", "many"):
            err = io.StringIO()
            with (
                self.subTest(limit),
                mock.patch("sys.argv", ["run", "--limit", limit]),
                contextlib.redirect_stderr(err),
                self.assertRaises(SystemExit) as stop,
            ):
                run.options()
            self.assertEqual(stop.exception.code, 2)
            self.assertIn("1 or more", err.getvalue())
        with mock.patch("sys.argv", ["run", "--limit", "5"]):
            self.assertEqual(run.options().limit, 5)

    def test_saved_adverts_that_cannot_be_used_stop_with_what_is_wrong(self) -> None:
        good = listing()
        with tempfile.TemporaryDirectory() as tmp:
            for text, said in (
                (None, "cannot be read: No such file"),
                ("adverts", "is not JSON"),
                ('{"co": "Acme"}', "is not a list of adverts"),
                (
                    json.dumps([good, {k: v for k, v in good.items() if k != "co"}]),
                    "is not a list of adverts: number 2 has no co",
                ),
                ('["Acme"]', "is not a list of adverts: number 1 has no "),
            ):
                path = Path(tmp) / "saved.json"
                if text is not None:
                    path.write_text(text, encoding="utf-8")
                with self.subTest(said), self.assertRaises(SystemExit) as stop:
                    run.collect_listings(CFG, str(path))
                self.assertIn(f"{path} {said}", str(stop.exception.code))
        with mock.patch("sys.stdin", io.StringIO("adverts")), self.assertRaises(SystemExit) as stop:
            run.collect_listings(CFG, "-")
        self.assertIn("What came on stdin is not JSON", str(stop.exception.code))

    def test_from_stdin_says_what_to_paste_at_a_terminal_and_nothing_to_a_pipe(self) -> None:
        for typed in (True, False):
            stdin, err = io.StringIO("[]"), io.StringIO()
            with (
                self.subTest(typed=typed),
                mock.patch("sys.stdin", stdin),
                mock.patch.object(stdin, "isatty", return_value=typed),
                contextlib.redirect_stderr(err),
            ):
                self.assertEqual(run.collect_listings(CFG, "-"), ([], {}))
            self.assertEqual("Paste" in err.getvalue(), typed)

    def test_a_stop_is_reported_every_way_that_still_works(self) -> None:
        full = OSError(errno.ENOSPC, "No space left on device")
        for broken in ("write_status", "send", "heartbeat"):
            with (
                self.subTest(broken),
                mock.patch.object(run, "attended", return_value=False),
                mock.patch.object(run, "config", return_value=CFG),
                mock.patch.object(run, "write_status") as status,
                mock.patch.object(notify, "send") as send,
                mock.patch.object(notify, "heartbeat") as heartbeat,
                self.assertLogs("rolecrawl.run", "ERROR"),
            ):
                {"write_status": status, "send": send, "heartbeat": heartbeat}[broken].side_effect = full
                run.report_stop("the disk is full")
                for told in (status, send, heartbeat):
                    told.assert_called_once()

    def test_a_stop_at_a_terminal_is_not_reported_as_unattended_when_stdin_is_a_file(self) -> None:
        with (
            mock.patch("sys.stdin.isatty", return_value=False),
            mock.patch("sys.stderr.isatty", return_value=True),
            mock.patch.object(run, "write_status") as status,
        ):
            run.report_stop("stopped")
        status.assert_not_called()

    def test_a_stop_for_settings_that_are_missing_or_wrong_is_left_to_the_end_of_the_run_in_the_log(self) -> None:
        for stop in (SystemExit("No config.toml: run rolecrawl init"), settings.ConfigError("a value", "vault")):
            with (
                self.subTest(stop),
                mock.patch.object(run, "attended", return_value=False),
                mock.patch.object(run, "config", side_effect=stop),
                self.assertNoLogs("rolecrawl", "ERROR"),
            ):
                run.report_stop("No config.toml")


class CsvCopyAfterARun(unittest.TestCase):
    """With tracker_csv_file set, each run that reaches report_run rewrites the CSV copy; a failure only warns."""

    maxDiff = None

    def pipeline(self, *options: str, effect: Any = None, **cfg: object) -> tuple[Pipeline, mock.Mock]:
        with tempfile.TemporaryDirectory() as tmp:
            p = Pipeline(tmp, **cfg)
            fake = p.trace.fake("export", export.Written(Path("/out/roles.csv"), 3, True), effect=effect)
            with mock.patch.object(export, "export", fake):
                p.run(*options)
        return p, fake

    def finish(self, p: Pipeline) -> list[str]:
        return p.trace.events[p.trace.events.index("call write_run_note") :]

    def test_unset_a_run_writes_no_csv(self) -> None:
        p, fake = self.pipeline("--no-discover")
        fake.assert_not_called()
        self.assertEqual(self.finish(p), FINISH)

    def test_set_a_run_writes_it_after_the_documents_are_listed_and_prints_nothing_about_it(self) -> None:
        p, fake = self.pipeline("--no-discover", tracker_csv_file="/out/roles.csv")
        fake.assert_called_once_with(p.cfg, Path("/out/roles.csv"))
        steps = FINISH.copy()
        steps.insert(steps.index("call refresh_documents") + 1, "call export")
        self.assertEqual(self.finish(p), steps)

    def test_a_run_that_adds_no_role_writes_it_too(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Pipeline(tmp, tracker_csv_file="/out/roles.csv")
            fake = p.trace.fake("export", export.Written(Path("/out/roles.csv"), 0, False))
            p.passed = [j for j in p.passed if j["co"] != "Acme"]  # the one role the fake publish adds
            with mock.patch.object(export, "export", fake):
                p.run("--no-discover")
        fake.assert_called_once()
        self.assertIn("info added 0 roles in 0s", p.trace.events)

    def test_a_dry_run_and_a_no_review_run_never_write_it(self) -> None:
        for option in ("--dry-run", "--no-review"):
            with self.subTest(option=option):
                _, fake = self.pipeline(option, tracker_csv_file="/out/roles.csv")
                fake.assert_not_called()

    def test_a_refused_or_failed_write_logs_one_warning_and_the_run_finishes_as_usual(self) -> None:
        for error, why, screen in (
            (
                export.ExportError("/out is no folder.", "its folder is missing"),
                "its folder is missing",
                "/out is no folder.",
            ),
            (
                PermissionError(13, "Permission denied", "/out/r.csv"),
                "Permission denied",
                f"{ui.short(Path('/out/r.csv'))} could not be written: Permission denied.",
            ),
            (
                RuntimeError("Symlink loop at /out"),
                "RuntimeError",
                f"{ui.short(Path('/out/r.csv'))} could not be written: Symlink loop at /out.",
            ),
        ):
            with self.subTest(error=type(error).__name__):
                p, _ = self.pipeline(
                    "--no-discover", effect=mock.Mock(side_effect=error), tracker_csv_file="/out/r.csv"
                )
                self.assertIsNone(p.stop)
                steps = FINISH.copy()
                steps[steps.index("call refresh_documents") + 1 : steps.index("call refresh_documents") + 1] = [
                    "call export",
                    f"warning the CSV copy (tracker_csv_file) could not be written: {why}",
                ]
                self.assertEqual(self.finish(p), steps)
                self.assertNotIn("/out", "\n".join(p.trace.events))  # the value of a setting
                self.assertIn(f"Warning: There is no new CSV copy of your roles. {screen}", p.trace.screen)

    def test_every_refusal_of_an_export_says_why_without_a_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp).resolve()
            (here / "folder.csv").mkdir()
            cfg = fixture_vault(here / "vault")
            for path in ("no/such.csv", "roles.txt", "folder.csv", "a\0b.csv"):
                with self.subTest(path), self.assertRaises(export.ExportError) as refused:
                    export.export(cfg, here / path)
                self.assertTrue(refused.exception.why)
                self.assertNotIn(tmp, refused.exception.why)
            with self.assertRaises(export.ExportError) as refused:
                export.export(cfg | {"roles_dir": here / "gone"}, here / "roles.csv")
            self.assertEqual(refused.exception.why, "there is no folder of roles")

    def test_a_note_left_out_is_logged_once_each(self) -> None:
        done = export.Written(Path("/out/r.csv"), 1, True, ["Broken Co, Engineer"])
        with tempfile.TemporaryDirectory() as tmp:
            p = Pipeline(tmp, tracker_csv_file="/out/r.csv")
            with mock.patch.object(export, "export", p.trace.fake("export", done)):
                p.run("--no-discover")
        self.assertEqual(
            [e for e in p.trace.events if "CSV" in e],
            [
                (
                    "warning Broken Co, Engineer is not in the CSV copy (tracker_csv_file), as its Index note could not "
                    "be read"
                )
            ],
        )
        at = ui.short(Path("/out/r.csv"))
        said = f"Warning: Broken Co, Engineer is not in the CSV copy at {at}, as its Index note could not be read."
        self.assertIn(said, p.trace.screen)

    def test_a_run_whose_roles_did_not_change_leaves_the_file_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = fixture_vault(Path(tmp) / "vault") | {"tracker_csv_file": str(Path(tmp) / "roles.csv")}
            before = vault_hashes(Path(tmp) / "vault")
            target = Path(tmp) / "roles.csv"
            run.keep_csv_copy(cfg)
            first = target.read_bytes()
            os.utime(target, ns=(1_000_000_000, 1_000_000_000))
            run.keep_csv_copy(cfg)
            self.assertEqual(target.stat().st_mtime_ns, 1_000_000_000)
            self.assertEqual(target.read_bytes(), first)
            self.assertTrue(first.startswith(b"\xef\xbb\xbfcompany,role,"))
            self.assertEqual(vault_hashes(Path(tmp) / "vault"), before)


class LostNetwork(unittest.TestCase):
    """A run stops when nearly every source is down, never because one feed's many searches are."""

    def listings(self, feeds_ok: bool, boards_ok: bool) -> list[Any]:
        feeds = {f"himalayas:('term {n}', 1)": {"count": 0, "ok": feeds_ok} for n in range(60)}
        boards = {f"greenhouse:acme{n}": {"count": 1, "ok": boards_ok} for n in range(5)}
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(run, "LISTINGS", Path(tmp)),
            mock.patch.object(run, "tracked_boards", return_value=[]),
            mock.patch.object(run, "collect", return_value=([listing(url="https://example.com/1")], feeds | boards)),
        ):
            return run.collect_listings(CFG, None)[0]

    def test_one_feed_down_in_every_search_does_not_stop_the_run(self) -> None:
        self.assertEqual(len(self.listings(feeds_ok=False, boards_ok=True)), 1)

    def test_every_source_down_stops_it(self) -> None:
        with self.assertRaises(SystemExit) as stop:
            self.listings(feeds_ok=False, boards_ok=False)
        self.assertEqual(
            stop.exception.code,
            "Only 1 advert came in: 6 of 6 job boards and feeds gave no answer. "
            "Nothing was changed. Check your internet connection, then run this again.",
        )

    def test_with_no_advert_it_is_said_how_many_refused_and_how_many_gave_no_answer(self) -> None:
        until = datetime(2026, 12, 26, 18, 44, 30).timestamp()
        refused: dict[str, Any] = {"ok": False, "why": web.Refusal.REFUSED}
        away: dict[str, Any] = {"ok": False, "why": web.Refusal.UNREACHED}
        busy: dict[str, Any] = {"ok": False, "why": web.Refusal.BUSY, "until": until}
        for each, said in (
            (
                [refused] * 5,
                "5 of 5 job boards and feeds refused to answer. Nothing was changed. Run this again later.",
            ),
            (
                [refused] * 3 + [away] * 7,
                (
                    "3 of 10 job boards and feeds refused to answer and 7 gave no answer. Nothing was changed. "
                    "Run this again later."
                ),
            ),
            (
                [refused] * 2 + [{"ok": False, "why": web.Refusal.ODD}] * 3 + [away],
                (
                    "2 of 6 job boards and feeds refused to answer, 1 gave no answer and 3 gave an answer that rolecrawl "
                    "cannot read. Nothing was changed. Run this again later."
                ),
            ),
            (
                [refused, away, busy, {"ok": True}],
                (
                    "1 of 4 job boards and feeds refused to answer, 1 gave no answer and 1 asked rolecrawl to wait, the "
                    "longest until 18:45 on 26 December. Nothing was changed. Run this again then."
                ),
            ),
        ):
            health: dict[str, dict[str, Any]] = {f"ashby:{n}": h for n, h in enumerate(each)}
            with self.subTest(said):
                self.assertEqual(collect.network_fault([], health), "")
                self.assertEqual(collect.none_came_in(health), f"No advert came in: {said}")

    def test_a_day_with_no_advert_anywhere_is_not_called_a_lost_network(self) -> None:
        busy = {"ok": False, "why": web.Refusal.BUSY}
        until = datetime(2026, 12, 26, 18, 44, 30).timestamp()
        for health, said in (
            ({"ok": True}, "though the job boards and feeds were reached. Nothing was changed. Try again later."),
            (busy, "1 of 1 job boards and feeds asked rolecrawl to wait. Nothing was changed. Run this again later."),
            (
                busy | {"until": until, "asked": False},
                (
                    "1 of 1 job boards and feeds asked rolecrawl to wait, the longest until 18:45 on 26 December. "
                    "Nothing was changed. Run this again then."
                ),
            ),
        ):
            with (
                self.subTest(health),
                mock.patch.object(run, "tracked_boards", return_value=[]),
                mock.patch.object(run, "collect", return_value=([], {"ashby:acme": {"count": 0} | health})),
                self.assertRaises(SystemExit) as stop,
            ):
                run.collect_listings(CFG, None)
            self.assertTrue(str(stop.exception.code).endswith(said), stop.exception.code)


class SourceHealth(unittest.TestCase):
    """The run note says which sources gave nothing, and tells a failure from an empty answer."""

    def test_a_feed_down_from_its_first_run_is_named_in_the_run_note(self) -> None:
        health = {
            "wwr:devops-sysadmin": {"count": 0, "ok": False},
            "wwr:back-end-programming": {"count": 3, "ok": True},
            "remotive:None": {"count": 0, "ok": False},
            **{f"himalayas:('term {n}', 1)": {"count": 0, "ok": False} for n in range(30)},
            "greenhouse:acme": {"count": 0, "ok": False},
            "careers:https://acme.test/jobs": {"count": 0, "ok": False},
        }
        last = {"remotive:None": {"count": 9, "ok": True}}
        with mock.patch.object(run, "load_state", return_value=last), mock.patch.object(run, "save_state"):
            found = run.source_health(health)
        self.assertEqual({n.split(":")[0] for n in found["feeds_down"]}, {"himalayas", "remotive", "wwr"})
        self.assertEqual(found["went_empty"], [])  # said once, as no answer
        self.assertEqual(found["boards"], 2)  # a careers page of your watchlist is one of your job boards
        lines = publish.source_lines(found)
        self.assertIn("- wwr: 1 of 2 (devops-sysadmin)", lines)
        self.assertIn("- remotive: 1 of 1", lines)
        self.assertIn("- himalayas: 30 of 30", lines)
        self.assertIn("**These job feeds gave no answer today** (they are tried again in a later run):", lines)
        with mock.patch.object(publish, "desktop") as told:
            publish.notify(CFG, [], {"health": found})
        self.assertEqual(
            told.call_args.args[2], "The run finished. Some sources gave no adverts: the run note says more."
        )

    def note(self, rests: dict[str, float] | None = None, **boards: tuple[int, str]) -> tuple[dict[str, Any], str]:
        """The health of a run, and its note's lines, with `boards`: for each platform 50, so many not read for a reason.

        `rests` has until when a job board's site asked to be left alone.
        """
        health = {
            f"{ats}:{n}": {"count": 0, "ok": False, "why": why, "until": (rests or {}).get(f"{ats}:{n}", 0.0)}
            if n < unread
            else {"count": 1, "ok": True}
            for ats, (unread, why) in boards.items()
            for n in range(50)
        }
        with mock.patch.object(run, "load_state", return_value={}), mock.patch.object(run, "save_state"):
            found = run.source_health(health)
        return found, "\n".join([*publish.missed(found), *publish.source_lines(found)])

    def test_each_platform_says_how_many_boards_were_not_read_and_why(self) -> None:
        found, note = self.note(
            workday=(41, "asked for fewer requests"),
            smartrecruiters=(50, "robots.txt says no"),
            ashby=(10, "not there"),
            lever=(4, "no answer"),
            breezy=(50, "refused to answer"),
        )
        for line in (
            "| Source | Checked | Adverts | Not read |",
            "| workday | 50 | 9 | 41 |",
            "- Workday, 41 of 50: the site asked for fewer requests. The next run asks these first.",
            "- SmartRecruiters, 50 of 50: its robots.txt lets no automated reader in, so rolecrawl leaves it alone.",
            "- Ashby, 10 of 50: the job board is not there. The company closed, moved or renamed it.",
            "- Lever, 4 of 50: no answer. The next run asks these first.",
            "- Breezy, 50 of 50: the site refused to answer rolecrawl. The next run asks these first.",
        ):
            self.assertIn(line, note.splitlines())
        self.assertEqual(
            publish.missed_in_words(found),
            ["50 of the 50 Breezy job boards could not be read", "41 of the 50 Workday job boards could not be read"],
        )
        self.assertTrue(
            note.startswith("**Breezy was not read.** All 50 of its job boards refused to answer. "), note[:200]
        )

    def test_a_platform_that_was_asked_to_wait_names_its_boards_and_when_the_longest_rest_is_over(self) -> None:
        busy = "asked for fewer requests"
        early, late = (datetime(2026, 12, 26, hour, 44, 30).timestamp() for hour in (9, 18))
        for boards, which in ((3, "0, 1 and 2"), (41, "0, 1, 10, 11, 12, ")):
            _, note = self.note({"workday:0": early, "workday:1": late}, workday=(boards, busy))
            (line,) = [line for line in note.splitlines() if line.startswith(f"- Workday, {boards} of 50: ")]
            with self.subTest(boards):
                self.assertIn(
                    ": the site asked for fewer requests. The next run asks first those whose time is over, "
                    f"the last at 18:45 on 26 December: {which}",
                    line,
                )
                self.assertTrue(line.endswith(" and 21 more." if boards > 20 else " and 2."), line)
        self.assertTrue(
            note.splitlines()[0].endswith(
                "Their adverts are missing from this run. The next run asks them first. "
                "One whose site asked for a longer wait comes later, the last at 18:45 on 26 December."
            ),
            note.splitlines()[0],
        )

    def test_a_platform_that_was_mostly_not_read_opens_the_note_and_is_in_the_alert(self) -> None:
        found, note = self.note(workable=(50, "asked for fewer requests"), lever=(2, "no answer"))
        self.assertTrue(
            note.startswith("**Workable was not read.** All 50 of its job boards asked for fewer requests. ")
        )
        _, note = self.note(workday=(41, "asked for fewer requests"))
        self.assertTrue(
            note.startswith("**Workday was mostly not read.** 41 of its 50 job boards asked for fewer requests. ")
        )
        with mock.patch.object(publish, "desktop") as told:
            publish.notify(CFG, [], {"health": found})
        self.assertIn("Some job boards could not be read: the run note says more.", told.call_args.args[2])

    def test_boards_that_are_gone_or_closed_to_every_reader_are_no_gap_of_a_run(self) -> None:
        for why in ("robots.txt says no", "not there", ""):
            with self.subTest(why):
                found, note = self.note(smartrecruiters=(50, why))
                self.assertEqual(publish.platforms_missed(found), [])
                self.assertNotIn("not read.**", note)

    def test_every_reason_and_every_platform_has_its_words(self) -> None:
        from rolecrawl import ats, job_feeds

        never = {web.Refusal.NONE, web.Refusal.NOT_WEB, web.Refusal.NOT_PUBLIC, web.Refusal.TOO_LONG}
        self.assertEqual(set(publish.NOT_READ), set(web.Refusal) - never)
        self.assertEqual(set(sources.BOARDS_DID), {str(why) for why in web.FOR_NOW})
        self.assertEqual(set(names.PLATFORMS), {*ats.READERS, "careers"})
        self.assertEqual(set(names.FEEDS), set(job_feeds.JOB_FEEDS))
