"""Tests for discover.py: finding new companies in the employer registry."""

from __future__ import annotations

import contextlib
import io
import json
import logging
import math
import os
import subprocess
import tempfile
import threading
import time
import unittest
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import discover, files, names, saved_files, ui, web, work_marks
from rolecrawl.sources import SourceDownError
from rolecrawl.web import Refusal
from tests.support import CFG, PATIENCE, forget_sites, nested, on_a_screen, own_state_folder, wait_for


class ShippedJobBoards(unittest.TestCase):
    def test_every_job_board_names_a_source_the_docs_credit_or_says_none_is_recorded(self) -> None:
        credits = (Path(__file__).parents[1] / "docs" / "data-sources.md").read_text(encoding="utf-8")
        boards = json.loads((files.SHIPPED / "data/companies.json").read_text(encoding="utf-8"))
        self.assertEqual([b for b in boards if not b.get("from")], [])
        for source in {b["from"] for b in boards}:
            with self.subTest(source):
                self.assertIn(source.split(" (")[0], credits)


class Registry(unittest.TestCase):
    def test_a_failed_download_stops_with_what_to_check_and_leaves_no_folder_behind(self) -> None:
        for failure in (
            subprocess.CalledProcessError(128, ["git", "clone"], stderr=b"fatal: unable to access the repository\n"),
            PermissionError(13, "Permission denied", "/usr/bin/git"),
            subprocess.TimeoutExpired(["git", "clone"], 600),
        ):
            with (
                self.subTest(type(failure).__name__),
                tempfile.TemporaryDirectory() as tmp,
            ):
                with (
                    mock.patch.object(tempfile, "tempdir", tmp),
                    mock.patch("shutil.which", return_value="/usr/bin/git"),
                    mock.patch("subprocess.run", side_effect=failure) as run,
                    self.assertRaises(SystemExit) as stop,
                ):
                    discover.registry()
                self.assertEqual(list(Path(tmp).iterdir()), [])  # the half-made clone is gone
                self.assertNotIn("rm", [c.args[0][0] for c in run.call_args_list])  # removed by Python, not rm -rf
                self.assertIsInstance(stop.exception.code, str)  # a message for you, not the crash report
                self.assertRegex(str(stop.exception.code), "needs git, which is missing|could not be downloaded")

    def test_what_git_says_of_a_download_that_failed_is_for_the_log_alone(self) -> None:
        said = b"Cloning into '.'...\nfatal: unable to access 'https://github.com/x/': Could not connect to server\n"
        with (
            mock.patch("shutil.which", return_value="/usr/bin/git"),
            mock.patch("subprocess.run", side_effect=subprocess.CalledProcessError(128, ["git"], stderr=said)),
            self.assertRaises(SystemExit) as stop,
        ):
            discover.registry()
        why = stop.exception.code
        assert isinstance(why, names.Reason)
        self.assertEqual(
            why,
            "The registry that new companies are found in could not be downloaded. The companies you have are unchanged. "
            "Check your internet connection, then run this again.",
        )
        self.assertTrue(
            why.log.endswith("git said: fatal: unable to access 'https://github.com/x/': Could not connect to server")
        )

    def test_a_registry_with_no_job_board_it_knows_is_said_and_never_kept(self) -> None:
        """As when the registry moves its files: an empty list would be kept for a week, and no search would find any."""
        with (
            mock.patch("shutil.which", return_value="/usr/bin/git"),
            mock.patch("subprocess.run"),
            mock.patch.object(discover, "save_state") as save,
            self.assertRaises(SystemExit) as stop,
        ):
            discover.cached_registry()
        self.assertIn("rolecrawl knows none of its job boards", str(stop.exception.code))
        save.assert_not_called()

    def test_a_missing_git_stops_with_how_to_install_it_and_starts_nothing(self) -> None:
        with (
            mock.patch("shutil.which", return_value=None),
            mock.patch("subprocess.run") as run,
            self.assertRaises(SystemExit) as stop,
        ):
            discover.registry()
        run.assert_not_called()
        self.assertIn("needs git", str(stop.exception.code))

    def found(self, *lines: bytes) -> list[str]:
        """The slug of each row that the registry gives, from a file with these lines."""

        def git(args: list[str], cwd: Path, **_: object) -> None:
            if args[1] == "sparse-checkout":
                folder = Path(cwd) / "employers/boards/mixed"
                folder.mkdir(parents=True)
                (folder / "rows.ndjson").write_bytes(b"\n".join(lines))

        with mock.patch("shutil.which", return_value="/usr/bin/git"), mock.patch("subprocess.run", side_effect=git):
            return [r["slug"] for r in discover.registry()]

    def test_a_registry_row_that_cannot_be_read_costs_none_of_the_others(self) -> None:
        good = (b'{"ats": "ashby", "board": "Vic.ai"}', b'{"ats": "lever", "board": "acme"}')
        for odd in (
            nested(200_000).encode(),
            b"Not JSON",
            b"",
            b"7",
            b"null",
            b"[]",
            b'{"ats": ["ashby"], "board": "acme"}',
            b'{"ats": "ashby", "board": null}',
            b'{"ats": "ashby", "board": "Caf\xe9"}',
            '{"ats": "ashby", "name": "Caf\u2028\u2029\x85"}'.encode(),
        ):
            with self.subTest(odd[:40]):
                self.assertEqual(self.found(good[0], odd, good[1]), ["Vic.ai", "acme"])

    def test_a_registry_row_with_a_line_separator_in_a_name_is_read(self) -> None:
        for odd in ("\u2028", "\u2029", "\x85"):
            with self.subTest(repr(odd)):
                row = json.dumps({"ats": "lever", "board": "acme", "name": f"Ac{odd}me"}, ensure_ascii=False)
                self.assertEqual(self.found(row.encode(), b""), ["acme"])

    def test_a_registry_row_whose_slug_its_ats_could_never_have_is_left_out(self) -> None:
        rows = [
            {"ats": "recruitee", "board": "x.example/?", "name": "Elsewhere"},
            {"ats": "ashby", "board": "../x", "name": "Upward"},
            {"ats": "ashby", "board": "Vic.ai", "name": "Vic"},
            {"ats": "workday", "board": "acme/wd5/Careers", "name": "Acme"},
        ]
        self.assertEqual(self.found(*(json.dumps(r).encode() for r in rows)), ["Vic.ai", "acme/wd5/Careers"])

    def test_a_saved_row_with_a_bad_slug_is_never_fetched(self) -> None:
        with (
            mock.patch.object(discover, "must_list") as get_json,
            mock.patch.object(discover, "board") as board,
            mock.patch.object(discover, "workday_search") as search,
        ):
            for entry in ({"ats": "greenhouse", "slug": "x/../y"}, {"ats": "recruitee", "slug": "x.example/?"}):
                with self.subTest(entry=entry):
                    self.assertRaises(ValueError, discover.light, entry, {"search_terms": ["engineer"]})
        get_json.assert_not_called()
        board.assert_not_called()
        search.assert_not_called()


class OddBoards(unittest.TestCase):
    def test_a_personio_board_is_asked_once_as_titles_and_places_need_no_text(self) -> None:
        feed = "<workzag-jobs><position><id>1</id><name>Web Developer</name><office>Leeds</office></position>"
        with mock.patch.object(web, "get", return_value=f"{feed}</workzag-jobs>") as get:
            found = discover.light({"ats": "personio", "slug": "acme"}, CFG)
        self.assertEqual([(j["title"], j["loc"]) for j in found], [("Web Developer", "Leeds")])
        get.assert_called_once_with("https://acme.jobs.personio.de/xml?language=en")

    def test_a_board_with_an_odd_advert_keeps_the_others_and_an_odd_answer_is_no_answer(self) -> None:
        good = {"title": "Engineer", "location": {"name": "Leeds"}, "locationsText": "Leeds"}
        odd: list[Any] = [None, 1, "x", {}, good | {"title": ["x"]}, good | {"location": "Leeds", "title": 7}]
        for ats, slug in (("greenhouse", "acme"), ("workday", "acme/wd5/Careers")):
            with (
                self.subTest(ats),
                mock.patch.object(discover, "must_list", return_value={"jobs": [*odd, good]}),
                mock.patch.object(discover, "workday_search", return_value=[*odd, good]),
            ):
                found = discover.light({"ats": ats, "slug": slug}, {"search_terms": ["engineer"]})
                self.assertEqual([(j["title"], j["loc"]) for j in found if j["title"]], [("Engineer", "Leeds")])
        sweep = discover.Sweep(CFG, {}, 0)
        for answer in ([1, 2], "x", 7, {"jobs": 7}, {"error": "x"}, None):
            with (
                self.subTest(answer=answer),
                mock.patch.object(web, "get_json", return_value=answer),
                mock.patch.object(web, "_last_fetch", threading.local()),  # the site answered
            ):
                # Never "gone": else a bad day at Greenhouse would write its job boards off for a week
                self.assertEqual(sweep.ask({"ats": "greenhouse", "slug": "acme"}), (Refusal.ODD, []))


class Sweeps(unittest.TestCase):
    """What one search for new companies asks, and what it writes down of each job board."""

    def setUp(self) -> None:
        own_state_folder(self)

    def sweep(self, answers: dict[str, list[Any]], deadline: float = math.inf) -> tuple[dict[str, str], list[str]]:
        """What each board is written down as, and those asked, when each platform's boards answer with `answers`.

        An answer is a Refusal, or the titles that the board has.
        """
        asked: list[str] = []

        def light(r: dict[str, str], _cfg: Any) -> list[dict[str, Any]]:
            asked.append(f"{r['ats']}:{r['slug']}")
            web._count_request()
            said = answers[r["ats"]][int(r["slug"])]
            if isinstance(said, Refusal):
                raise SourceDownError("https://x.example", why=said)
            return [{"title": title, "loc": "United Kingdom (Remote)"} for title in said]

        rows = [{"ats": ats, "slug": str(n)} for ats, said in answers.items() for n in range(len(said))]
        with (
            mock.patch.object(discover, "light", light),
            mock.patch.object(discover, "add_companies") as added,
            self.assertLogs("rolecrawl.discover", "INFO"),
        ):
            discover.log.info("assertLogs fails when nothing is logged")
            sweep = discover.Sweep(CFG, {}, deadline)
            sweep.run(rows)
        self.added = [e["slug"] for call in added.call_args_list for e in call.args[0]]
        saved = saved_files.load_state("registry_status.json", {})
        return {name: s["s"] for name, s in saved.items()}, asked

    def test_answers_that_cannot_be_read_have_one_line_for_each_platform_that_blames_neither_side(self) -> None:
        def light(r: dict[str, str], _cfg: Any) -> list[dict[str, Any]]:
            web._count_request()
            if r["ats"] == "lever":
                raise SourceDownError("https://x.example", why=Refusal.ODD)
            raise KeyError("jobs")

        rows = [{"ats": ats, "slug": f"acme{n}"} for ats in ("ashby", "lever") for n in range(discover.SILENT_IN_A_ROW)]
        with (
            mock.patch.object(discover, "light", light),
            self.assertLogs("rolecrawl", "WARNING") as logged,
        ):
            discover.Sweep(CFG, {}, math.inf).run(rows)
        ends, ashby, lever, _ = (r.getMessage() for r in logged.records)
        self.assertEqual(ends, "lever gave an answer that rolecrawl cannot read 25 times in a row, so the rest wait")
        self.assertTrue(ashby.startswith("25 job boards on Ashby (such as ashby:acme24) gave an answer that "), ashby)
        self.assertTrue(lever.startswith("25 job boards on Lever (such as lever:acme24) gave an answer that "), lever)
        for said in (ashby, lever):
            self.assertIn("Either the site changed its answers, or rolecrawl has a fault.", said)
        kept = Path(ashby.partition("Details: ")[2]).expanduser().read_text(encoding="utf-8")
        self.assertIn("KeyError: 'jobs'", kept)
        self.assertEqual(kept.count("Traceback"), 2)
        saved = saved_files.load_state("registry_status.json", {})
        self.assertEqual({s["s"] for n, s in saved.items() if n.startswith("ashby")}, {"down"})  # as before

    def test_a_platform_that_refuses_is_left_after_three_and_the_rest_are_never_called_down(self) -> None:
        busy, ok = [Refusal.BUSY] * 9, [["Frontend Engineer"], [], []]
        said, asked = self.sweep({"workable": [[], *busy], "ashby": ok})
        self.assertEqual(
            said,
            {"workable:0": "ok"}
            | {f"workable:{n}": "busy" for n in (1, 2, 3)}
            | {f"ashby:{n}": "ok" for n in range(3)},
        )
        self.assertEqual(len(asked), 7)
        self.assertEqual(self.added, ["0"])

    def test_one_company_that_refuses_does_not_end_its_platform(self) -> None:
        said, _ = self.sweep({"personio": [Refusal.BUSY, Refusal.BUSY, [], Refusal.BUSY, Refusal.BUSY, []]})
        self.assertEqual([said[f"personio:{n}"] for n in range(6)], ["busy", "busy", "ok", "busy", "busy", "ok"])

    def test_a_workday_data_centre_that_refuses_does_not_end_the_search_of_the_others(self) -> None:
        def light(r: dict[str, str], _cfg: Any) -> list[dict[str, Any]]:
            web._count_request()
            if "/wd5/" in r["slug"]:
                raise SourceDownError("https://x.example", why=Refusal.BUSY)
            return []

        rows = [{"ats": "workday", "slug": f"acme{n}/{wd}/Jobs"} for n in range(6) for wd in ("wd5", "wd12")]
        with mock.patch.object(discover, "light", light), self.assertLogs("rolecrawl.discover", "WARNING") as said:
            sweep = discover.Sweep(CFG, {}, time.time() + PATIENCE)
            sweep.run(rows)
        self.assertEqual(sweep.asked, {"ok": 6, "busy": 3})
        self.assertIn("workday wd5 asked for fewer requests", said.output[0])

    def test_a_place_that_asked_the_last_run_for_fewer_requests_is_left_for_the_next_search(self) -> None:
        busy: dict[str, Any] = {"ok": False, "why": Refusal.BUSY}
        ok: dict[str, Any] = {"ok": True}
        health = {f"workday:acme{n}/wd5/Jobs": busy for n in range(3)} | {"workday:acme/wd12/Jobs": busy}
        health |= {f"recruitee:acme{n}": busy if n < 2 else ok for n in range(4)}
        health |= {f"himalayas:{term}": busy for term in ("react", "vue", "css")}  # no job boards to search
        saved_files.save_state("source_health.json", health)
        rows = [{"ats": "workday", "slug": "bolt/wd5/Jobs"}, {"ats": "workday", "slug": "bolt/wd12/Jobs"}]
        rows += [{"ats": "recruitee", "slug": "bolt"}]
        with (
            mock.patch.object(discover, "cached_registry", return_value=rows),
            mock.patch.object(discover, "load_companies", return_value=[]),
            mock.patch.object(discover, "light", return_value=[]) as asked,
            self.assertLogs("rolecrawl.discover", "WARNING") as said,
        ):
            self.addCleanup(forget_sites)  # a search slows its whole process down
            discover.search(dry=False)
        self.assertCountEqual([call.args[0]["slug"] for call in asked.call_args_list], ["bolt/wd12/Jobs", "bolt"])
        self.assertEqual(len(said.output), 1)
        self.assertIn("workday wd5 asked the last run for fewer requests", said.output[0])
        self.assertNotIn("himalayas", said.output[0])
        self.assertNotIn("workday:bolt/wd5/jobs", saved_files.load_state("registry_status.json", {}))  # so it is first
        # A day later that run says nothing of today
        os.utime(saved_files.saved("source_health.json"), (time.time() - 90000,) * 2)
        self.assertEqual(discover.had_enough(), set())

    def test_the_name_that_greenhouses_embed_links_gave_is_no_company_to_look_for(self) -> None:
        rows = [{"ats": "greenhouse", "slug": slug} for slug in ("embed", "Embed", "bolt")]
        with (
            mock.patch.object(discover, "cached_registry", return_value=rows),
            mock.patch.object(discover, "load_companies", return_value=[]),
            mock.patch.object(discover, "light", return_value=[]) as asked,
        ):
            self.addCleanup(forget_sites)  # a search slows its whole process down
            discover.search(dry=False)
        self.assertEqual([call.args[0]["slug"] for call in asked.call_args_list], ["bolt"])

    def test_a_board_that_is_gone_or_closed_or_silent_waits_a_week_and_ends_nothing(self) -> None:
        answers = [Refusal.GONE, Refusal.ROBOTS, Refusal.NO_ANSWER, Refusal.UNREACHED, []] * 12
        said, asked = self.sweep({"breezy": answers})
        self.assertEqual(len(asked), len(answers))
        self.assertEqual(list(said.values()).count("down"), 48)

    def test_boards_with_no_answer_at_the_end_are_not_taken_for_closed(self) -> None:
        silent = [Refusal.NO_ANSWER] * 5
        said, _ = self.sweep({"breezy": [Refusal.NO_ANSWER, [], *silent]})
        self.assertEqual(list(said.values()), ["down", "ok", *["busy"] * 5])

    def test_a_board_on_a_platform_that_is_closed_already_is_never_written_down(self) -> None:
        for why in (Refusal.BUSY, Refusal.NO_RULES):

            def light(r: dict[str, str], _cfg: Any, why: Refusal = why) -> list[dict[str, Any]]:
                if r["slug"] == "0":  # the platform has one address, so its first refusal closes it for them all
                    web._count_request()
                raise SourceDownError("https://x.example", why=why)

            rows = [{"ats": "ashby", "slug": str(n)} for n in range(40)]
            with (
                self.subTest(why),
                mock.patch.object(discover, "light", light),
                self.assertLogs("rolecrawl.discover", "WARNING"),
            ):
                sweep = discover.Sweep(CFG, {}, math.inf)
                sweep.run(rows)
            self.assertEqual({name: s["s"] for name, s in sweep.status.items()}, {"ashby:0": "busy"})

    def test_one_company_that_is_closed_for_now_does_not_end_its_platform(self) -> None:
        asked: set[str] = set()

        def light(r: dict[str, str], _cfg: Any) -> list[dict[str, Any]]:
            company = r["slug"].split("/")[0]
            if company not in asked:  # the second careers site of one company has the same address
                asked.add(company)
                web._count_request()
            if company == "busy":
                raise SourceDownError("https://busy.wd5.example", why=Refusal.NO_RULES)
            return []

        rows = [{"ats": "workday", "slug": s} for s in ("busy/wd5/A", "busy/wd5/B", "fine/wd5/A")]
        with mock.patch.object(discover, "light", light), self.assertLogs("rolecrawl.discover", "WARNING") as said:
            sweep = discover.Sweep(CFG, {}, math.inf)
            sweep.run(rows)
        self.assertEqual(
            {name.split(":")[1]: s["s"] for name, s in sweep.status.items()}, {"busy/wd5/a": "down", "fine/wd5/a": "ok"}
        )
        self.assertIn("workday wd5 could not be asked for now. Job boards left for the next search: 1", said.output[0])

    def test_a_company_that_could_not_be_added_is_not_marked_as_checked(self) -> None:
        saved_files.save_state("registry_status.json", {})
        sweep = discover.Sweep(CFG, {}, math.inf)
        sweep.note([{"ats": "ashby", "slug": "acme"}], "ok", [{"title": "Frontend Engineer"}])
        with (
            mock.patch.object(discover, "add_companies", side_effect=saved_files.StateBusyError("busy")),
            self.assertRaises(saved_files.StateBusyError),
        ):
            sweep.save()
        self.assertEqual(saved_files.load_state("registry_status.json", {}), {})
        with mock.patch.object(discover, "add_companies") as added:
            sweep.save()
            sweep.save()
        added.assert_called_once()

    def test_a_search_stops_when_a_run_starts_and_never_starts_during_one(self) -> None:
        def light(_r: dict[str, str], _cfg: Any) -> list[dict[str, Any]]:
            time.sleep(0.01)
            return []

        rows = [{"ats": "ashby", "slug": str(n)} for n in range(10_000)]
        work = work_marks.start_work("run")
        assert work is not None
        self.addCleanup(work_marks.end_work, work)
        with (
            mock.patch.object(discover, "light", light),
            mock.patch.object(discover, "LOOK_FOR_A_RUN", 0),
            self.assertLogs("rolecrawl.discover", "INFO") as said,
        ):
            sweep = discover.Sweep(CFG, {}, time.time() + PATIENCE)
            sweep.run(rows)
        self.assertTrue(sweep.cut)
        self.assertIn("a run has started", said.output[0])
        self.assertLess(len(saved_files.load_state("registry_status.json", {})), 1000)
        with (
            mock.patch.object(discover, "setup_logging"),
            mock.patch("sys.argv", ["discover"]),
            self.assertRaisesRegex(SystemExit, "A run is going on"),
        ):
            discover.main()

    def test_a_search_that_a_run_cut_off_is_still_due(self) -> None:
        for cut in (True, False):

            def swept(sweep: discover.Sweep, _rows: list[Any], cut: bool = cut) -> None:
                sweep.cut = cut

            with (
                self.subTest(cut),
                mock.patch.object(discover, "config", return_value=CFG),
                mock.patch.object(discover, "cached_registry", return_value=[]),
                mock.patch.object(discover.Sweep, "run", swept),
            ):
                discover.search(dry=False)
            self.assertEqual("date" in saved_files.load_state("discover_last.json", {}), not cut)

    def test_a_second_search_stops_before_any_board_is_asked(self) -> None:
        with (
            mock.patch.object(discover, "setup_logging"),
            mock.patch.object(discover, "config", return_value=CFG),
            mock.patch.object(discover, "cached_registry") as read,
            mock.patch("sys.argv", ["discover"]),
        ):
            work = work_marks.start_work("discover")
            assert work is not None
            with self.assertRaisesRegex(SystemExit, "Another search"):
                discover.main()
            work_marks.end_work(work)
        read.assert_not_called()
        self.assertEqual(work_marks.work_on("discover"), "")

    def test_a_damaged_registry_is_downloaded_again(self) -> None:
        self.addCleanup(saved_files.saved("registry.json").unlink)
        files.write_text(saved_files.saved("registry.json"), '{"rows": [')
        row = {"ats": "ashby", "slug": "acme", "name": "Acme"}
        with mock.patch.object(discover, "registry", return_value=[row]) as downloaded:
            for _ in range(2):
                self.assertEqual(discover.cached_registry(), [row])
        downloaded.assert_called_once()

    def test_a_lost_network_never_marks_the_registry_as_down(self) -> None:
        for why in (Refusal.UNREACHED, Refusal.NO_ANSWER, Refusal.REFUSED, Refusal.NO_RULES):
            with self.subTest(why):
                own_state_folder(self)
                said, asked = self.sweep({"personio": [why] * 200, "ashby": [why] * 200})
                self.assertEqual(len(asked), 2 * discover.SILENT_IN_A_ROW)
                self.assertEqual(set(said.values()), {"busy"})

    def test_a_slow_platform_holds_up_no_other(self) -> None:
        ashby_done = threading.Event()

        def light(r: dict[str, str], _cfg: Any) -> list[dict[str, Any]]:
            if r["ats"] == "lever":
                wait_for(ashby_done)
            elif r["slug"] == "99":
                ashby_done.set()
            return []

        rows = [{"ats": ats, "slug": str(n)} for ats in ("lever", "ashby") for n in range(100)]
        with mock.patch.object(discover, "light", light):
            sweep = discover.Sweep(CFG, {}, time.time() + PATIENCE)
            sweep.run(rows)
        self.assertEqual(sweep.asked, {"ok": 200})

    def test_a_sweep_cut_off_keeps_what_it_found(self) -> None:
        stop = threading.Event()
        asked: list[str] = []

        def light(r: dict[str, str], _cfg: Any) -> list[dict[str, Any]]:
            asked.append(r["slug"])
            if r["slug"] == "1":
                wait_for(stop)
            return [{"title": "Frontend Engineer", "loc": "United Kingdom (Remote)"}]

        rows = [{"ats": "ashby", "slug": str(n)} for n in range(3)]
        saves: list[Any] = []

        def interrupted(entries: list[Any]) -> list[Any]:
            saves.append([e["slug"] for e in entries])
            if len(saves) == 1:
                raise KeyboardInterrupt
            return entries

        with (
            mock.patch.object(discover, "light", light),
            mock.patch.object(discover, "SAVE_EVERY", 0),
            mock.patch.object(discover, "add_companies", side_effect=interrupted),
        ):
            before = set(threading.enumerate())
            with self.assertRaises(KeyboardInterrupt):
                discover.Sweep(CFG, {}, time.time() + PATIENCE).run(rows)
            stop.set()
            for left in set(threading.enumerate()) - before:
                left.join(PATIENCE)
        self.assertEqual(asked, ["0", "1"])  # the last board is never asked once the sweep is over
        self.assertEqual(saves, [["0"], ["0"]])  # the save that was cut off, and the one at the end
        self.assertEqual(list(saved_files.load_state("registry_status.json", {})), ["ashby:0"])

    def test_the_deadline_ends_it(self) -> None:
        said, asked = self.sweep({"ashby": [[]] * 5}, deadline=0)
        self.assertEqual((said, asked), ({}, []))


class WhatASearchSays(unittest.TestCase):
    """A search at a terminal, for someone who does not know how rolecrawl works (issue 645)."""

    maxDiff = None

    def setUp(self) -> None:
        own_state_folder(self)
        self.addCleanup(forget_sites)

    def told(
        self, answers: dict[str, list[Any]], *, enough: Iterable[str] = (), seconds: float = 2400
    ) -> tuple[list[str], str]:
        """What a person reads of a search in which each platform's job boards answer so, and what the log has."""

        def light(r: dict[str, str], _cfg: Any) -> list[dict[str, Any]]:
            web._count_request()
            said = answers[r["ats"]][int(r["slug"])]
            if isinstance(said, Refusal):
                raise SourceDownError("https://x.example", why=said)
            return [{"title": title, "loc": "United Kingdom (Remote)"} for title in said]

        rows = [{"ats": ats, "slug": str(n)} for ats, said in answers.items() for n in range(len(said))]
        with (
            mock.patch.object(discover, "config", return_value=CFG),
            mock.patch.object(discover, "cached_registry", return_value=rows),
            mock.patch.object(discover, "load_companies", return_value=[]),
            mock.patch.object(discover, "had_enough", return_value=set(enough)),
            mock.patch.object(discover, "light", light),
            mock.patch.object(discover, "TIME_LIMIT", seconds),
            self.assertLogs("rolecrawl.discover", "INFO") as logs,
        ):
            discover.search(dry=False)
        return on_a_screen(logs.records), "\n".join(logs.output)

    def test_it_says_in_sentences_what_it_looks_for_checked_and_added(self) -> None:
        screen, log = self.told({"ashby": [["Frontend Engineer"], [], ["Frontend Engineer"]]})
        self.assertEqual(
            screen,
            [
                "Looking for companies with a role for you. This takes up to 40 minutes.",
                "Checking 3 job boards that are not on your list yet.",
                "Checked 3 job boards. 2 of them have a role for you.",
                "Added 2 job boards to your list. The next run reads them.",
            ],
        )
        self.assertIn("3 registry job boards not in companies.json; checking 3 (skipping 0 that gave no answer", log)
        self.assertIn("added to companies.json: ashby:0, ashby:2", log)
        self.assertRegex(log, r"checked 3 of 3: 0 with no answer, 2 with a matching role \(\d+s\)")

    def test_platforms_that_end_for_one_reason_are_one_line_with_their_names(self) -> None:
        busy = [Refusal.BUSY] * 9
        screen, log = self.told({"workable": busy, "lever": busy, "ashby": [[]]}, enough=["workday wd3"])
        self.assertEqual(
            screen[2:],
            [
                (
                    "Warning: Lever and Workable asked for fewer requests, so the rest of the job boards there wait for "
                    "the next search."
                ),
                (
                    "Checked 7 job boards. None of them has a role for you, and 6 gave no answer. The other 12 wait for the "
                    "next search."
                ),
            ],
        )
        for platform in ("lever", "workable"):
            self.assertIn(f"{platform} asked for fewer requests, so the rest wait for the next search", log)

    def test_what_a_search_found_is_said_for_every_count(self) -> None:
        for numbers, says in (
            ((1, 1, 0, 0), "Checked 1 job board. It has a role for you."),
            ((1, 0, 0, 0), "Checked 1 job board. It has no role for you."),
            ((1, 0, 1, 0), "Checked 1 job board. It gave no answer."),
            ((3, 1, 0, 0), "Checked 3 job boards. 1 of them has a role for you."),
            (
                (2310, 41, 120, 5810),
                (
                    "Checked 2,310 job boards. 41 of them have a role for you, and 120 gave no answer. The other 5,810 wait "
                    "for the next search."
                ),
            ),
            (
                (9, 0, 0, 1),
                "Checked 9 job boards. None of them has a role for you. The other 1 waits for the next search.",
            ),
            ((0, 0, 0, 8), "No job board was checked this time."),
        ):
            with self.subTest(numbers):
                self.assertEqual(discover.what_was_found(*numbers), says)
        self.assertEqual(self.told({})[0][1:], ["There is no new job board to check for now."])

    def test_a_long_search_says_now_and_then_how_far_it_is(self) -> None:
        slow = threading.Event()

        def light(r: dict[str, str], _cfg: Any) -> list[dict[str, Any]]:
            if r["slug"] == "1":
                slow.wait(PATIENCE)
            return []

        class Told(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                if "of 2 job boards" in record.getMessage():
                    slow.set()

        with (
            mock.patch.object(discover, "light", light),
            mock.patch.object(discover, "PROGRESS_EVERY", 0),
            self.assertLogs("rolecrawl.discover", "INFO") as logs,
        ):
            discover.log.addHandler(told := Told())
            self.addCleanup(discover.log.removeHandler, told)
            discover.Sweep(CFG, {}, math.inf).run([{"ats": "ashby", "slug": str(n)} for n in range(2)])
        self.assertIn("Checked 1 of 2 job boards.", on_a_screen(logs.records))


class Preview(unittest.TestCase):
    def setUp(self) -> None:
        own_state_folder(self)
        self.addCleanup(forget_sites)  # a search slows its whole process down

    def test_dry_run_lists_each_board_it_would_add_on_stdout_and_saves_nothing(self) -> None:
        rows = [{"ats": "ashby", "slug": "acme"}, {"ats": "lever", "slug": "quiet"}]
        found = {"acme": [{"title": "Frontend Engineer", "loc": "United Kingdom (Remote)"}], "quiet": []}
        out, err = io.StringIO(), io.StringIO()
        registry_read_after: list[bool] = []

        def registry() -> list[dict[str, str]]:  # what had been said before the registry was read
            registry_read_after.append(any("looking for new companies" in m for m in said.output))
            return rows

        with (
            self.assertLogs("rolecrawl.discover", "INFO") as said,
            mock.patch.object(discover, "config", return_value=CFG),
            mock.patch.object(discover, "setup_logging"),
            mock.patch.object(discover, "cached_registry", side_effect=registry),
            mock.patch.object(discover, "load_companies", return_value=[]),
            mock.patch.object(discover, "load_state", return_value={}),
            mock.patch.object(discover, "light", side_effect=lambda r, _cfg: found[r["slug"]]),
            mock.patch.object(discover, "save_state") as saved,
            mock.patch.object(discover, "add_companies") as added,
            mock.patch("sys.argv", ["discover", "--dry-run"]),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            discover.main()
            self.assertEqual(out.getvalue(), "ashby\tacme\tFrontend Engineer\n")
            with mock.patch.object(ui, "watched", return_value=True):
                discover.main()  # at a terminal
        self.assertEqual(out.getvalue().splitlines()[1:], ["Would add acme, on Ashby: Frontend Engineer"])
        self.assertEqual(registry_read_after, [True, True])
        saved.assert_not_called()
        added.assert_not_called()
