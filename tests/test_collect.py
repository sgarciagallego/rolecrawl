"""Tests for collect.py: every source is read once, a job board that gave no answer once more, and what a run says of them."""

from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import re
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import ats as platforms
from rolecrawl import (
    careers_pages,
    collect,
    discover,
    files,
    gate,
    job_feeds,
    listings,
    names,
    pace,
    run,
    saved_files,
    sites,
    sources,
    ui,
    wanted_jobs,
    web,
)
from rolecrawl.listings import Job

from .support import (
    CFG,
    GOLDEN,
    answered,
    ld_json,
    on_a_screen,
    own_state_folder,
    seconds,
    wait_for,
)


class SettingsFirst(unittest.TestCase):
    def test_collect_stops_on_a_settings_mistake_before_printing_anything(self) -> None:
        out = io.StringIO()
        with (
            mock.patch.object(wanted_jobs, "load", side_effect=SystemExit("config.toml: a mistake")),
            mock.patch.object(collect, "collect") as run,
            mock.patch("sys.argv", ["rolecrawl collect"]),
            contextlib.redirect_stdout(out),
            self.assertRaises(SystemExit),
        ):
            collect.main()
        self.assertEqual(out.getvalue(), "")
        run.assert_not_called()


class SecondTry(unittest.TestCase):
    """A company job board that could not be read is asked once more, whatever platform it is on."""

    def setUp(self) -> None:
        own_state_folder(self)
        self.asked: list[str] = []

    def collected(
        self, answers: dict[str, list[Any]], more: int = 9, rest: float = 0.0
    ) -> tuple[list[str], dict[str, dict[str, Any]], mock.Mock]:
        """What a run collects when each board gives `answers` in turn: a Refusal, or how many adverts it has.

        `more` boards beside them answer at once. The last value is the wait before the second try.
        """
        left = {name: list(said) for name, said in answers.items()} | {f"ashby:fine{n}": [1] for n in range(more)}

        def board(entry: dict[str, str]) -> list[Job]:
            name = f"{entry['ats']}:{entry['slug']}"
            self.asked.append(name)
            web._count_request()
            said = left[name].pop(0)
            adverts = [listings.job(entry["ats"], name, "Dev", "", "", f"https://{name}/{n}") for n in range(3)]
            if isinstance(said, web.Refusal):
                raise sources.SourceDownError(f"https://{entry['slug']}.example", why=said)
            if isinstance(said, tuple):  # some of it, and then a refusal
                raise sources.SourceDownError(f"https://{entry['slug']}.example", adverts[: said[0]], said[1])
            return adverts[:said]

        companies = [dict(zip(("ats", "slug"), name.split(":", 1), strict=True)) for name in left]
        with (
            mock.patch.object(platforms, "board", board),
            mock.patch.object(collect, "load_companies", return_value=companies),
            mock.patch.object(job_feeds, "feeds_due", return_value=False),
            mock.patch.object(pace, "rest_left", return_value=rest) as rested,
            mock.patch.object(
                web, "second_try", side_effect=lambda s: contextlib.nullcontext(time.monotonic() + s)
            ) as again,
            mock.patch("time.sleep") as slept,
        ):
            jobs, health = collect.collect()
        self.assertEqual(again.called, slept.called)
        self.waited_for = sorted(rested.call_args.args[0]) if rested.called else []
        return [j["url"] for j in jobs if not j["co"].startswith("ashby:fine")], health, slept

    def test_a_board_on_any_platform_is_read_on_the_second_try(self) -> None:
        passing = sorted(web.FOR_NOW)
        for ats in [*platforms.READERS, "careers"]:
            for why in passing:
                with self.subTest(ats, why=why):
                    jobs, health, slept = self.collected({f"{ats}:acme": [why, 2]}, rest=120)
                    self.assertEqual(len(jobs), 2)
                    self.assertEqual(health[f"{ats}:acme"], {"count": 2, "ok": True})
                    slept.assert_called_once_with(120)

    def told(self, answers: dict[str, list[Any]], **how: Any) -> tuple[list[str], list[str]]:
        """What a person at a terminal reads of such a run, and what the log has."""
        with self.assertLogs("rolecrawl", "INFO") as logs:
            self.collected(answers, **how)
        return on_a_screen(logs.records), [record.getMessage() for record in logs.records]

    def test_many_job_boards_that_fail_for_one_reason_are_one_line_and_the_log_has_each(self) -> None:
        away, private = web.Refusal.NO_ANSWER, web.Refusal.NOT_PUBLIC
        silent = {f"lever:quiet{n}": [away, away] for n in range(12)}
        within = {f"personio:near{n}": [private] for n in range(30)}
        screen, log = self.told(silent | within, more=1900)
        self.assertEqual(
            screen,
            [
                "Reading 1,942 job boards. This takes a few minutes.",
                "12 job boards could not be read. rolecrawl asks them once more now.",
                "None of them could be read this time either.",
                (
                    "Warning: 30 job boards were not asked, as their addresses are not public, or are on your own "
                    "network."
                ),
                "Warning: 12 job boards gave no answer.",
            ],
        )
        for name in within:
            self.assertIn(f"{name} was not read: not a public address", log)
        for name in silent:
            self.assertEqual(log.count(f"{name} was not read: no answer"), 2)  # at each try

    def test_one_job_board_that_fails_is_named(self) -> None:
        for name, why, says in (
            ("lever:acme", web.Refusal.BUSY, "Warning: The job board acme on Lever asked for fewer requests."),
            (
                "careers:https://acme.example/jobs",
                web.Refusal.NOT_PUBLIC,
                (
                    "Warning: The careers page on acme.example was not asked, as its address is not public, or is on "
                    "your own network."
                ),
            ),
        ):
            with self.subTest(name):
                self.assertEqual(self.told({name: [why, why]})[0][-1], says)

    def test_a_job_board_that_is_gone_or_closed_to_every_reader_is_for_the_run_note_and_the_log(self) -> None:
        for why in (web.Refusal.GONE, web.Refusal.ROBOTS):
            with self.subTest(why):
                screen, log = self.told({"lever:acme": [why]})
                self.assertEqual(screen, ["Reading 10 job boards. This takes a few minutes."])
                self.assertIn(f"lever:acme was not read: {why}", log)

    def test_the_log_has_every_source_that_failed_with_its_reason(self) -> None:
        odd = web.Refusal.ODD
        with mock.patch.object(platforms, "board", side_effect=KeyError("Marisol")):
            _, _, failed = collect.Reader().ask((platforms.board, {"ats": "lever", "slug": "acme"}))
        self.assertRegex(failed, rf"^{odd} \(KeyError at line \d+ of \w+\.py\)$")
        for why in set(web.Refusal) - {web.Refusal.NONE}:
            with self.subTest(why):
                _, log = self.told({"lever:acme": [why, why]})
                self.assertIn(f"lever:acme was not read: {why}", log)

    def test_the_log_has_a_status_that_says_more_than_the_reason(self) -> None:
        gone = web.Refusal.GONE

        def ask(asks: bool) -> str:
            def board(_: Any) -> list[Any]:
                if asks:
                    web._count_request()
                raise sources.SourceDownError("https://x.example", why=gone)

            return collect.Reader().ask((board, {"ats": "lever", "slug": "acme"}))[2]

        with mock.patch.object(web, "_last_fetch", threading.local()):
            web._last_fetch.refused, web._last_fetch.detail = gone, "HTTP 404"
            self.assertEqual(ask(asks=True), f"{gone} (HTTP 404)")
            self.assertEqual(ask(asks=False), gone)  # what an earlier source on this thread was told is not its own

    def test_no_log_has_an_address_or_a_search_that_you_typed(self) -> None:
        page = "https://careers.acme.example/jobs?team=marisol"
        for why in set(web.Refusal) - {web.Refusal.NONE}:
            with self.subTest(why):
                screen, log = self.told({f"careers:{page}": [why, why]})
                self.assertNotIn("marisol", "\n".join([*screen, *log]))
                self.assertIn(f"careers:careers.acme.example was not read: {why}", log)
        self.assertEqual(sources.in_log("himalayas:('marisol', 1)"), "himalayas")
        self.assertEqual(sources.in_log("careers:https://[acme.example"), "careers:a page")
        self.assertEqual(sources.in_log("careers:https://alex:secret@acme.example/jobs"), "careers:acme.example")
        self.assertEqual(sources.in_log("careers:https://alex:secret@acme.example/@team"), "careers:a page")
        for typed in ("alex:se/cret@", "alex:se?cret@", "alex:se#cret@", "secret/x@", "secret:80/x@"):
            with self.subTest(typed):  # a sign-in that was not escaped, so its start stands where a host does
                self.assertEqual(sources.in_log(f"careers:https://{typed}acme.example/jobs"), "careers:a page")
                with self.assertLogs("rolecrawl.ats", "WARNING") as logs, self.assertRaises(ValueError) as e:
                    platforms.board({"ats": "greenhouse", "slug": f"https://{typed}acme.example/jobs"})
                self.assertNotRegex(f"{logs.output} {e.exception}", "alex|se.cret|secret")

    def test_an_address_is_shown_without_a_sign_in_that_was_not_escaped(self) -> None:
        for typed in ("alex:secret@", "alex:se/cret@", "alex:se?cret@", "alex:se#cret@"):
            with self.subTest(typed):
                self.assertNotRegex(sites.without_sign_in(f"https://{typed}acme.example/jobs"), "alex|se|cret")
        for address in ("https://acme.example/@team", "https://acme.example:8443/x@y", "https://acme.example:/x@y"):
            with self.subTest(address):
                self.assertEqual(sites.without_sign_in(address), address)
        self.assertEqual(sites.without_sign_in("https://a:b@acme.example/@team"), "https://acme.example/@team")

    def test_no_crash_report_has_an_address_a_search_or_a_home_that_you_typed(self) -> None:
        page = "https://careers.acme.example/jobs?team=marisol"
        boards = [{"ats": "careers", "slug": page}, *({"ats": ats, "slug": "acme/wd1/Jobs"} for ats in ("workday",))]
        home = {"code": "marisol", "jobicy": "marisol", "name": "marisol"}
        for body in (None, "<p>", "7", '{"jobs": 7}', '{"jobs": [7], "hits": [7], "data": [7]}', ld_json({"title": 7})):
            for old in saved_files.LOGS.glob("crash-*"):
                old.unlink()
            with (
                self.subTest(body),
                mock.patch.object(web, "_last_fetch", threading.local()),
                mock.patch.object(web, "get", return_value=body),
                mock.patch.object(web, "second_try", side_effect=lambda _: contextlib.nullcontext(0.0)),
                mock.patch.object(collect, "load_companies", return_value=boards),
                mock.patch.object(job_feeds, "feeds_due", return_value=True),
                mock.patch.object(wanted_jobs, "QUERIES", ["marisol"]),
                mock.patch.object(wanted_jobs, "home", home),
                mock.patch("time.sleep"),
                self.assertLogs("rolecrawl", "INFO") as logged,
            ):
                collect.collect()
            [report] = saved_files.LOGS.glob("crash-*")
            kept = report.read_text(encoding="utf-8")
            self.assertGreater(kept.count("Traceback (most recent call last)"), 3)
            self.assertIn(" in ", kept)  # where in rolecrawl it was
            self.assertNotIn("marisol", kept.lower() + "\n".join(logged.output).lower())

    def test_an_error_of_a_source_says_why_and_never_the_address(self) -> None:
        e = sources.SourceDownError("https://acme.example/jobs?q=marisol", why=web.Refusal.ODD)
        self.assertEqual((str(e), e.url), (web.Refusal.ODD, "https://acme.example/jobs?q=marisol"))

    def test_two_careers_pages_on_one_site_are_two_and_the_searches_of_one_feed_are_one(self) -> None:
        odd = web.Refusal.ODD
        pages = {f"careers:https://jobs.example/{co}": [odd, odd] for co in ("acme", "bolt")}
        screen, _ = self.told(pages)
        self.assertTrue(screen[-1].startswith("Warning: 2 job boards (Careers pages) gave an answer that "), screen)
        self.assertIn("Either the sites changed their answers", screen[-1])
        for n in (1, 3):
            tell = sources.Unreadable()
            with self.assertLogs("rolecrawl", "WARNING") as logs:
                tell.tell([f"himalayas:('q', {i})" for i in range(n)])
            [said] = on_a_screen(logs.records)
            self.assertTrue(said.startswith("Warning: The job feed Himalayas gave an answer that "), said)
            self.assertIn("Either the site changed its answers", said)

    def test_a_second_try_whose_answer_cannot_be_read_never_counts_as_read(self) -> None:
        busy, odd = web.Refusal.BUSY, web.Refusal.ODD
        screen, log = self.told({"lever:acme": [busy, odd]})
        self.assertEqual(screen[2], "It could not be read this time either.")
        self.assertRegex(
            screen[3], r"^Warning: The job board acme on Lever gave an answer that rolecrawl cannot read\. "
        )
        self.assertIn("read 0 of those 1 on the second try", log)

    def test_job_boards_of_yours_that_no_run_can_read_are_named_on_the_screen(self) -> None:
        path = saved_files.saved("companies.json")
        good, platform = ("ashby", "acme"), ("ashbyy", "bolt")
        closed = ("careers", "https://www.linkedin.com/company/acme/jobs")
        signed_in = ("careers", "https://alex:s3cret@core.example/jobs")
        never = "rolecrawl never reads some sites, such as LinkedIn. Take that page out"
        needs = "It has to begin with https:// and hold no sign-in."
        for those, says in (
            (
                [platform],
                "1 job board in your own list: ashbyy/bolt. Correct the platform or the name in {}, or take it out.",
            ),
            ([closed], f"1 job board in your own list: careers/{closed[1]}. {never} of {{}}."),
            (
                [signed_in],
                (
                    "1 job board in your own list: careers/https://core.example/jobs. Correct the address of the careers "
                    f"page in {{}}, or take it out. {needs}"
                ),
            ),
            (
                [platform, ("lever", "a b"), signed_in, closed],
                (
                    "4 job boards in your own list: ashbyy/bolt, lever/a b, careers/https://core.example/jobs and "
                    f"careers/{closed[1]}. Correct the platform or the name in {{}}, or take them out. Correct the address "
                    f"of the careers page there, or take it out. {needs} {never}."
                ),
            ),
        ):
            files.write_text(path, json.dumps([{"ats": ats, "slug": slug} for ats, slug in (good, *those)]))
            screen, log = self.told({}, more=1)
            [said] = [line for line in screen if "No run can read" in line]
            self.assertEqual(said, f"Warning: No run can read {says.format(ui.short(path))}")
            self.assertNotRegex("\n".join(log), "s3cret|linkedin.com/company")
        rows = [good, platform, closed]
        private = {"ats": "careers", "slug": rows[2][1]}  # careers_pages raises this for it, as it is never read
        with mock.patch.object(
            platforms, "board", side_effect=sources.SourceDownError(rows[2][1], why=web.Refusal.ROBOTS)
        ):
            self.assertEqual(collect.Reader().ask((platforms.board, private))[2], collect.NO_RUN_CAN)
        files.write_text(path, json.dumps([{"ats": "ashby", "slug": "acme"}]))
        self.assertEqual(self.told({}, more=1)[0], ["Reading 1 job board."])

    def test_one_job_board_whose_rules_cannot_be_read_is_said_in_the_singular(self) -> None:
        why = web.Refusal.NO_RULES
        for boards, says in ((1, "a program may read it."), (2, "a program may read them.")):
            screen, _ = self.told({f"lever:b{n}": [why, why] for n in range(boards)})
            self.assertTrue(screen[-1].endswith(says), screen[-1])

    def test_with_no_network_the_job_boards_are_told_by_what_ends_the_command_alone(self) -> None:
        away = web.Refusal.UNREACHED
        screen, log = self.told({f"lever:quiet{n}": [away, away] for n in range(40)}, more=0)
        self.assertEqual(screen, ["Reading 40 job boards. This takes a few minutes."])
        self.assertIn("lever:quiet7 was not read: not reached", log)

    def test_the_second_try_is_said_for_every_count(self) -> None:
        busy = web.Refusal.BUSY
        for boards, answers, rest, says in (
            (
                1,
                1,
                0,
                ["1 job board could not be read. rolecrawl asks it once more now.", "It could be read this time."],
            ),
            (
                3,
                3,
                170,
                [
                    (
                        "3 job boards could not be read. rolecrawl asks them once more in 3 minutes, as some sites "
                        "asked for fewer requests."
                    ),
                    "All of them could be read this time.",
                ],
            ),
            (
                3,
                2,
                0,
                [
                    "3 job boards could not be read. rolecrawl asks them once more now.",
                    "2 of them could be read this time.",
                    "Warning: The job board b2 on Lever asked for fewer requests.",
                ],
            ),
        ):
            with self.subTest(says):
                each = {f"lever:b{n}": [busy, 1 if n < answers else busy] for n in range(boards)}
                self.assertEqual(self.told(each, rest=rest)[0][1:], says)
        self.assertEqual(collect.second_time(0, 1), "It could not be read this time either.")

    def test_how_far_a_reading_is_counts_job_boards_and_no_searches(self) -> None:
        def read(task: Any) -> collect.Read:
            n = task[1]
            return f"jobicy:{n}" if n < 9 else f"lever:{n}", [], {}

        with mock.patch.object(collect, "PROGRESS_EVERY", 0), self.assertLogs("rolecrawl.collect", "INFO") as logs:
            collect.read_all([[(lambda _: [], n) for n in range(12)]], read, 4, "job boards and feeds", threads=1)
        self.assertEqual(on_a_screen(logs.records)[-1], "Read 4 of 4 job boards and feeds.")

    def test_a_whole_platform_that_refuses_once_costs_no_advert(self) -> None:
        refused = {f"workable:{n}": [web.Refusal.BUSY, 3] for n in range(69)}
        jobs, health, _ = self.collected(refused, more=1900)
        self.assertEqual(len(jobs), 69 * 3)
        self.assertTrue(all(h["ok"] for h in health.values()))

    def test_a_board_that_is_gone_or_closed_is_asked_once(self) -> None:
        for why in set(web.Refusal) - web.FOR_NOW - {web.Refusal.NONE}:
            with self.subTest(why):
                self.asked.clear()
                _, health, slept = self.collected({"lever:acme": [why]})
                self.assertEqual(health["lever:acme"], {"count": 0, "ok": False, "why": why})
                self.assertEqual(self.asked.count("lever:acme"), 1)
                slept.assert_not_called()

    def test_a_second_try_that_fails_keeps_what_either_gave(self) -> None:
        busy, name = web.Refusal.BUSY, "workday:acme/wd1/Jobs"
        for first, second, count in (((2, busy), busy, 2), ((1, busy), (2, busy), 2), ((3, busy), (1, busy), 3)):
            with self.subTest(first=first, second=second):
                jobs, health, _ = self.collected({name: [first, second]})
                self.assertEqual(len(jobs), count)
                self.assertEqual(health[name], {"count": count, "ok": False, "why": busy})

    def test_only_the_sites_of_the_boards_asked_again_are_waited_for(self) -> None:
        self.collected({"lever:acme": [web.Refusal.NO_ANSWER, 1], "lever:gone": [web.Refusal.GONE]})
        self.assertEqual(self.waited_for, ["acme.example"])

    def test_the_site_a_redirect_led_to_is_waited_for_too(self) -> None:
        def refused(_url: str, **_: Any) -> None:
            pace.note_refused_by("acme.jobs.personio.com")

        with (
            mock.patch.object(collect, "load_companies", return_value=[{"ats": "personio", "slug": "acme"}] * 1),
            mock.patch.object(collect, "to_ask_again", side_effect=lambda boards, *_: boards),
            mock.patch.object(web, "get", refused),
            mock.patch.object(pace, "rest_left", return_value=0) as rested,
        ):
            collect.collect(feeds=False)
        self.assertEqual(rested.call_args.args[0], {"acme.jobs.personio.de", "acme.jobs.personio.com"})

    def test_a_slow_platform_takes_no_time_from_the_others(self) -> None:
        read = threading.Event()

        def run(t: Any) -> Any:
            """Every Workday board waits until the one on Lever was read."""
            if t[1]["ats"] == "lever":
                read.set()
            wait_for(read)
            return t[1]["slug"], [], {"count": 0, "ok": True}

        again: list[Any] = [(None, {"ats": "workday", "slug": str(n)}) for n in range(40)]
        again.append((None, {"ats": "lever", "slug": "acme"}))
        second = collect.ask_again(again, {}, run, set())
        self.assertEqual((len(second), all(found["ok"] for _, _, found in second.values())), (41, True))

    def test_a_board_cut_off_by_the_end_of_the_second_try_keeps_its_first_reason(self) -> None:
        name = "workday:acme/wd1/Jobs"
        first: dict[str, Any] = {name: (name, [], {"count": 0, "ok": False, "why": web.Refusal.NO_ANSWER})}

        def run(_t: Any) -> Any:
            time.sleep(0.1)
            return name, [], {"count": 0, "ok": False, "why": web.Refusal.BUSY}

        again: list[Any] = [(None, {"ats": "workday"})]
        for limit, why in ((0.05, web.Refusal.NO_ANSWER), (60, web.Refusal.BUSY)):  # a clock can step by 0.016 s
            with self.subTest(limit), mock.patch.object(collect, "SECOND_TRY_SECONDS", limit):
                read = first | collect.ask_again(again, first, run, set())  # one with no turn left is not in the second
                self.assertEqual(read[name][2]["why"], why)

    def test_a_board_with_no_turn_left_keeps_its_first_reason(self) -> None:
        """A turn after the end is refused before the end, when the queue of its site is long."""
        why = [web.Refusal.NO_ANSWER, web.Refusal.BUSY]

        def board(_entry: dict[str, str]) -> list[Job]:
            pace._my_turns.no_turn = len(why) == 1
            raise sources.SourceDownError("https://acme.example", why=why.pop(0))

        with (
            mock.patch.object(platforms, "board", board),
            mock.patch.object(collect, "load_companies", return_value=[{"ats": "ashby", "slug": "acme"}]),
            mock.patch.object(collect, "to_ask_again", side_effect=lambda boards, *_: boards),
        ):
            _, health = collect.collect(feeds=False)
        self.assertEqual(health["ashby:acme"], {"count": 0, "ok": False, "why": web.Refusal.NO_ANSWER})

    def test_a_board_on_a_site_that_rests_says_until_when_and_no_other_does(self) -> None:
        def board(entry: dict[str, str]) -> list[Job]:
            if entry["ats"] == "ashby":
                raise sources.SourceDownError("https://busy.example/x", why=web.Refusal.BUSY)
            return []

        boards = [{"ats": "ashby", "slug": "acme"}, {"ats": "lever", "slug": "bolt"}]
        until = {"busy.example": time.time() + 7200}
        with (
            mock.patch.object(platforms, "board", board),
            mock.patch.object(collect, "load_companies", return_value=boards),
            mock.patch.object(pace, "rests_until", lambda hosts: max((until.get(h, 0.0) for h in hosts), default=0.0)),
            mock.patch.object(collect, "to_ask_again", return_value=[]),
        ):
            _, health = collect.collect(feeds=False)
        self.assertEqual(health["ashby:acme"]["until"], until["busy.example"])
        self.assertNotIn("until", health["lever:bolt"])

    def test_a_search_for_new_companies_sees_every_reading_of_the_boards(self) -> None:
        """A preview of a run and the collect command take no other mark."""
        going: list[bool] = []

        def board(_entry: dict[str, str]) -> list[Job]:
            going.append(discover.run_going())
            return []

        with (
            mock.patch.object(platforms, "board", board),
            mock.patch.object(collect, "load_companies", return_value=[{"ats": "ashby", "slug": "acme"}]),
        ):
            collect.collect(feeds=False)
        self.assertEqual((going, discover.run_going()), ([True], False))

    def test_a_second_try_that_would_come_too_late_keeps_the_first(self) -> None:
        with mock.patch.object(collect, "SECOND_TRY_SECONDS", 0):
            _, health, _ = self.collected({"lever:acme": [web.Refusal.BUSY]})
        self.assertEqual(self.asked.count("lever:acme"), 1)
        self.assertEqual(health["lever:acme"], {"count": 0, "ok": False, "why": web.Refusal.BUSY})

    def test_boards_that_are_gone_count_when_most_are_unread(self) -> None:
        unread: dict[str, list[Any]] = {f"lever:{n}": [web.Refusal.NO_ANSWER] for n in range(7)}
        gone: dict[str, list[Any]] = {f"ashby:{n}": [web.Refusal.GONE] for n in range(2)}
        _, _, slept = self.collected(unread | gone, more=1)
        slept.assert_not_called()

    def test_a_busy_lever_is_asked_again_and_never_at_its_other_address(self) -> None:
        for why, asked in ((web.Refusal.BUSY, 1), (web.Refusal.NO_ANSWER, 1), (web.Refusal.GONE, 2)):
            with (
                self.subTest(why),
                mock.patch.object(web, "get_json", return_value=None) as got,
                mock.patch.object(web, "why_no_answer", return_value=why),
                self.assertRaises(sources.SourceDownError) as down,
            ):
                platforms.board({"ats": "lever", "slug": "acme"})
            self.assertEqual((got.call_count, down.exception.why), (asked, why))

    def test_an_advert_whose_text_was_refused_is_left_for_the_second_try_and_never_kept_without_it(self) -> None:
        def answers(why: web.Refusal) -> tuple[list[Job], web.Refusal | None]:
            """What the board gives when the second advert's text is refused with `why`."""
            found = [{"title": "Frontend Engineer", "externalPath": f"/job/Leeds/Frontend_R-{n}"} for n in range(3)]

            def get_json(url: str, **_: Any) -> Any:
                if url.endswith("/jobs"):
                    return {"jobPostings": found}
                return None if url.endswith("R-1") else {"jobPostingInfo": {"jobDescription": "Build it."}}

            with (
                mock.patch.object(web, "get_json", get_json),
                mock.patch.object(web, "why_no_answer", return_value=why),
            ):
                try:
                    return platforms.board({"ats": "workday", "slug": "acme/wd5/Careers"}), None
                except sources.SourceDownError as e:
                    return e.jobs, e.why

        jobs, why = answers(web.Refusal.BUSY)
        self.assertEqual(([j["text"] for j in jobs], why), (["Build it."] * 2, web.Refusal.BUSY))
        jobs, why = answers(web.Refusal.GONE)  # the advert was taken down meanwhile, so there is nothing to wait for
        self.assertEqual((len(jobs), why), (3, None))

    def test_a_smartrecruiters_advert_whose_text_was_refused_is_left_for_the_second_try_too(self) -> None:
        listed = [{"id": str(n), "name": "Frontend Engineer", "ref": f"https://x.example/{n}"} for n in range(2)]
        page = {
            "id": "0",
            "name": "Frontend Engineer",
            "jobAd": {"sections": {"jobDescription": {"text": "Build it."}}},
        }
        pages = {"https://x.example/0": page}
        with (
            mock.patch.object(
                web, "get_json", lambda url, **_: pages.get(url, {"content": listed} if "?" in url else None)
            ),
            mock.patch.object(web, "why_no_answer", return_value=web.Refusal.BUSY),
            self.assertRaises(sources.SourceDownError) as down,
        ):
            platforms.board({"ats": "smartrecruiters", "slug": "acme"})
        self.assertEqual(["Build it." in j["text"] for j in down.exception.jobs], [True])

    def test_a_posting_that_answers_without_its_details_is_left_for_the_second_try_too(self) -> None:
        boards: dict[str, tuple[str, dict[str, Any]]] = {
            "workday": ("acme/wd5/Careers", {"jobPostings": [{"title": "Engineer", "externalPath": "/job/Leeds/R-1"}]}),
            "smartrecruiters": ("acme", {"content": [{"id": "1", "name": "Engineer", "ref": "https://x.example/1"}]}),
        }
        for ats, (slug, listed) in boards.items():
            for odd in ({"error": "back soon"}, {"jobPostingInfo": None, "jobAd": "x"}, ["x"]):
                with (
                    self.subTest(ats, odd=odd),
                    mock.patch.object(wanted_jobs, "title_ok", return_value=True),
                    mock.patch.object(
                        web,
                        "get_json",
                        lambda url, *, listed=listed, odd=odd, **_: listed if "jobs" in url[-5:] or "?" in url else odd,
                    ),
                    mock.patch.object(web, "_last_fetch", threading.local()),
                    self.assertRaises(sources.SourceDownError) as down,
                ):
                    platforms.board({"ats": ats, "slug": slug})
                self.assertEqual((down.exception.jobs, down.exception.why), ([], web.Refusal.ODD))

    def test_a_careers_page_gives_the_reason_that_a_second_try_can_help(self) -> None:
        page = "".join(f'<a href="/jobs/{n}">Engineer</a>' for n in range(3))
        said = [web.Refusal.ROBOTS, web.Refusal.BUSY, web.Refusal.ROBOTS]
        with (
            mock.patch.object(sources, "must", return_value=page),
            mock.patch.object(careers_pages, "job_links", return_value=[f"/jobs/{n}" for n in range(3)]),
            mock.patch.object(web, "allowed", return_value=True),
            mock.patch.object(web, "fetch", side_effect=[web.Fetched(None, why) for why in said]),
            self.assertRaises(sources.SourceDownError) as down,
        ):
            careers_pages.careers_page("https://acme.example/careers")
        self.assertEqual(down.exception.why, web.Refusal.BUSY)
        with self.assertLogs("rolecrawl.careers_pages", "WARNING"), self.assertRaises(sources.SourceDownError) as down:
            careers_pages.careers_page("https://www.linkedin.com/company/acme/jobs")
        self.assertEqual(down.exception.why, web.Refusal.ROBOTS)

    def test_with_most_boards_silent_the_network_is_the_cause_and_nothing_is_asked_twice(self) -> None:
        silent = {f"lever:{n}": [web.Refusal.UNREACHED] for n in range(9)}
        _, health, slept = self.collected(silent, more=1)
        slept.assert_not_called()
        self.assertEqual(collect.sources_down(health), (9, 10))

    def test_what_the_last_run_could_not_read_is_asked_first(self) -> None:
        missed = {
            "lever:late": {"count": 0, "ok": False, "why": "no answer"},
            "lever:gone": {"count": 0, "ok": False, "why": "not there"},
            "lever:old": {"count": 0, "ok": False},  # from a version that kept no reason
        }
        saved_files.save_state("source_health.json", missed)
        with mock.patch.object(collect, "ThreadPoolExecutor", lambda _: ThreadPoolExecutor(1)):
            self.collected({"lever:gone": [1], "lever:old": [1], "lever:late": [1]})
        self.assertEqual(self.asked[:3], ["lever:late", "lever:gone", "lever:old"])

    def test_a_page_whose_address_cannot_be_read_stops_no_run(self) -> None:
        page = {"ats": "careers", "slug": "https://me:p[w@acme.example:8443/careers", "name": "Acme"}
        with (
            mock.patch.object(collect, "load_companies", return_value=[page]),
            mock.patch.object(job_feeds, "feeds_due", return_value=False),
        ):
            _, health = collect.collect()
        self.assertEqual([h["ok"] for h in health.values()], [False])

    def test_a_feed_is_never_asked_twice(self) -> None:
        feed = mock.Mock(side_effect=sources.SourceDownError("https://f.example"), __name__="remotive")
        with contextlib.ExitStack() as stack:
            for name in job_feeds.JOB_FEEDS:
                fake = feed if name == "remotive" else mock.Mock(return_value=[], __name__=name)
                stack.enter_context(mock.patch.object(job_feeds, name, fake))
            boards = [{"ats": "ashby", "slug": str(n)} for n in range(9)]
            stack.enter_context(mock.patch.object(collect, "load_companies", return_value=boards))
            stack.enter_context(mock.patch.object(platforms, "board", return_value=[]))
            stack.enter_context(mock.patch.object(job_feeds, "feeds_due", return_value=True))
            collect.collect()
        feed.assert_called_once()

    def test_a_workday_search_that_is_refused_partway_keeps_the_rest_and_says_so(self) -> None:
        found: dict[str, Any] = {
            "jobPostings": [{"title": "Frontend Engineer", "externalPath": "/job/Leeds/Frontend_R-1"}]
        }
        with (
            mock.patch.object(web, "get_json", side_effect=[found, None, found, found, {"jobPostingInfo": {}}]),
            mock.patch.object(web, "why_no_answer", return_value=web.Refusal.BUSY),
            self.assertRaises(sources.SourceDownError) as down,
        ):
            platforms.board({"ats": "workday", "slug": "acme/wd5/Careers"})
        self.assertEqual((len(down.exception.jobs), down.exception.why), (1, web.Refusal.BUSY))


GREENHOUSE = "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true&pay_transparency=true"


class OddAdverts(unittest.TestCase):
    """One advert that cannot be read costs neither the others nor the run, and a warning names its source."""

    def collected(self, ats: str, pages: dict[str, Any], slug: str = "acme") -> tuple[list[Any], Any, list[str]]:
        """What a run collects from one job board that answers with `pages`: the listings, its health, the warnings."""
        _, get = answered(pages)
        with (
            mock.patch.object(web, "get", side_effect=get),
            mock.patch.object(collect, "load_companies", return_value=[{"ats": ats, "slug": slug}]),
            mock.patch.object(job_feeds, "feeds_due", return_value=False),
            self.assertLogs("rolecrawl", "WARNING") as logged,
        ):
            logging.getLogger("rolecrawl").warning("nothing else")  # assertLogs fails when nothing is logged
            jobs, health = collect.collect()
        return jobs, health[f"{ats}:{slug}"], [r.getMessage() for r in logged.records[1:]]

    def test_an_advert_with_a_part_that_is_not_text_is_left_out_and_the_rest_are_kept(self) -> None:
        good = {"title": "Dev", "absolute_url": "https://a.example/1", "content": "<p>Build.</p>"}
        odd: tuple[Any, ...] = (
            good | {"absolute_url": ["https://a.example/2"]},
            good | {"absolute_url": {"@id": "x"}},
            good | {"absolute_url": None},
            good | {"absolute_url": "https://[a.example/2"},
            good | {"title": 7},
            good | {"title": ["Dev"]},
            good | {"title": None},
            good | {"content": ["Build."]},
            {"absolute_url": "https://a.example/2"},
            1,
            None,
            "x",
        )
        for advert in odd:
            with self.subTest(advert=advert):
                jobs, health, said = self.collected("greenhouse", {GREENHOUSE: {"jobs": [good, advert]}})
                self.assertEqual([j["url"] for j in jobs], ["https://a.example/1"])
                self.assertTrue(health["ok"])
                self.assertEqual(health["left_out"], 1)
                self.assertEqual(len(said), 1)
                self.assertTrue(said[0].startswith("left out 1 advert from greenhouse:acme: "), said)

    def test_a_workday_posting_that_is_odd_or_has_no_path_costs_only_itself(self) -> None:
        good = {"title": "Frontend Engineer", "externalPath": "/job/Leeds/Frontend_R-1", "locationsText": "Leeds"}
        odd = [None, 7, {"title": "Frontend Engineer"}, good | {"externalPath": ["x"]}]
        with (
            mock.patch.object(web, "get_json", return_value={"jobPostings": [*odd, good], "jobPostingInfo": {}}),
            mock.patch.object(collect, "load_companies", return_value=[{"ats": "workday", "slug": "acme/wd5/Careers"}]),
            mock.patch.object(job_feeds, "feeds_due", return_value=False),
            self.assertLogs("rolecrawl", "WARNING") as logged,
        ):
            jobs, _ = collect.collect()
        self.assertEqual(
            [j["url"] for j in jobs], ["https://acme.wd5.myworkdayjobs.com/Careers/job/Leeds/Frontend_R-1"]
        )
        self.assertIn("left out 4 adverts from workday:acme/wd5/Careers: ", logged.records[0].getMessage())

    def test_a_board_with_no_advert_that_can_be_read_counts_as_down(self) -> None:
        jobs, health, said = self.collected("greenhouse", {GREENHOUSE: {"jobs": [{"name": "Dev"}, {"name": "Ops"}]}})
        self.assertEqual((jobs, health["ok"]), ([], False))
        self.assertTrue(said[0].startswith("left out 2 adverts from greenhouse:acme: "), said)
        self.assertIn("KeyError", self.report(said[0]))

    def test_an_answer_in_an_unknown_form_names_its_board_and_that_either_side_may_be_at_fault(self) -> None:
        jobs, health, [said] = self.collected("greenhouse", {GREENHOUSE: [1, 2]})
        self.assertEqual((jobs, health), ([], {"count": 0, "ok": False, "why": web.Refusal.ODD}))
        self.assertTrue(said.startswith("greenhouse:acme gave an answer that rolecrawl cannot read. "), said)
        self.assertIn("Either the site changed its answers, or rolecrawl has a fault. ", said)
        self.assertIn("SourceDownError", self.report(said))

    def report(self, said: str) -> str:
        """The file that this line of the log names at its end."""
        return Path(said.partition("Details: ")[2]).expanduser().read_text(encoding="utf-8")

    def test_however_many_boards_cannot_be_read_each_platform_has_one_line_and_one_traceback(self) -> None:
        boards = [{"ats": ats, "slug": f"acme{n}"} for ats in ("ashby", "greenhouse", "lever") for n in range(40)]

        def answer(company: dict[str, str]) -> list[Any]:
            if company["ats"] == "ashby":
                raise KeyError("jobs")  # a fault of a reader's own, or a part that is missing
            if company["ats"] == "greenhouse":
                raise sources.SourceDownError("https://boards.example", why=web.Refusal.ODD)
            return sources.read_each([1], lambda advert: advert["title"])

        with (
            mock.patch.object(platforms, "board", side_effect=answer),
            mock.patch.object(collect, "load_companies", return_value=boards),
            mock.patch.object(job_feeds, "feeds_due", return_value=False),
            self.assertLogs("rolecrawl", "WARNING") as logged,
        ):
            _, health = collect.collect()
        self.assertEqual(len(logged.records), 3)
        ashby, greenhouse, lever = sorted(r.getMessage() for r in logged.records)
        self.assertTrue(ashby.startswith("40 job boards on Ashby (such as ashby:acme"), ashby)
        self.assertTrue(greenhouse.startswith("40 job boards on Greenhouse (such as greenhouse:acme"), greenhouse)
        self.assertTrue(lever.startswith("left out 40 adverts from 40 job boards on Lever (such as lever:acme"), lever)
        kept = self.report(ashby)
        self.assertEqual({self.report(line) for line in (greenhouse, lever)}, {kept})
        self.assertEqual(kept.count("Traceback (most recent call last)"), 3)
        for error in ("KeyError: 'jobs'", "SourceDownError", "TypeError"):
            self.assertIn(error, kept)
        self.assertEqual({h["why"] for n, h in health.items() if not n.startswith("lever")}, {web.Refusal.ODD})
        [said] = on_a_screen(logged.records)  # one for them all, with the path of the report once
        self.assertRegex(
            said,
            r"^Warning: 80 job boards \(Ashby and Greenhouse\) gave an answer that rolecrawl cannot read\. 40 adverts from "
            r"40 job boards \(Lever\) were left out, as their title, link or another part was missing or could not be "
            r"read\. Either the sites changed their answers, or rolecrawl has a fault\. .* Details: \S+crash-[\d-]+\.log$",
        )

    def test_a_board_that_can_be_read_the_second_time_is_not_told_of(self) -> None:
        asked: list[str] = []

        def answer(company: dict[str, str]) -> list[Any]:
            asked.append(company["slug"])
            if company["slug"] == "bolt" and asked.count("bolt") == 1:
                raise sources.SourceDownError("https://boards.example", why=web.Refusal.ODD)
            return [listings.job("ashby", "Acme", "Dev", "", "", "https://a.example/1")]

        with (
            mock.patch.object(platforms, "board", side_effect=answer),
            mock.patch.object(
                collect,
                "load_companies",
                return_value=[{"ats": "ashby", "slug": s} for s in ("a", "b", "c", "d", "bolt")],
            ),
            mock.patch.object(job_feeds, "feeds_due", return_value=False),
            self.assertNoLogs("rolecrawl", "WARNING"),
        ):
            collect.collect()
        self.assertEqual(asked.count("bolt"), 2)

    def test_one_board_that_a_reader_has_a_fault_with_is_asked_twice_and_never_stops_the_run(self) -> None:
        asked: list[str] = []

        def answer(company: dict[str, str]) -> list[Any]:
            asked.append(company["slug"])
            if company["slug"] == "bolt":
                raise KeyError("jobs")
            return [listings.job("ashby", "Acme", "Dev", "", "", f"https://a.example/{company['slug']}")]

        boards = [{"ats": "ashby", "slug": s} for s in ("a", "b", "c", "d", "bolt")]
        with (
            mock.patch.object(platforms, "board", side_effect=answer),
            mock.patch.object(collect, "load_companies", return_value=boards),
            mock.patch.object(job_feeds, "feeds_due", return_value=False),
            self.assertLogs("rolecrawl", "INFO") as logged,
        ):
            jobs, health = collect.collect()
        self.assertEqual((len(jobs), asked.count("bolt")), (4, 2))
        self.assertEqual(health["ashby:bolt"], {"count": 0, "ok": False, "why": web.Refusal.ODD})
        failed = rf"^ashby:bolt was not read: {web.Refusal.ODD} \(KeyError at line \d+ of \w+\.py\)$"
        self.assertTrue([r for r in logged.records if re.match(failed, r.getMessage())], logged.output)

    def test_a_board_that_no_run_can_read_is_said_to_be_that_alone(self) -> None:
        for ats, slug in (("ashbyy", "bolt"), ("ashby", "bolt/../x")):
            with self.subTest(ats):
                jobs, health, (said, *more) = self.collected(ats, {}, slug)
                self.assertEqual((jobs, health, more), ([], {"count": 0, "ok": False}, []))
                self.assertTrue(said.startswith(f"skipped the {ats} job board {slug!r}: "), said)

    def test_a_careers_page_keeps_its_other_adverts(self) -> None:
        page = "https://careers.acme.example/jobs"
        html = ld_json(
            {"title": "A", "url": "https://careers.acme.example/1"},
            {"title": "B", "url": ["https://careers.acme.example/2"]},
            {"title": ["C"], "url": "https://careers.acme.example/3"},
        )
        jobs, _, said = self.collected("careers", {page: html}, slug=page)
        self.assertEqual([j["title"] for j in jobs], ["A"])
        self.assertIn("left out 2 adverts from careers:careers.acme.example: ", said[0])

    def test_no_control_character_reaches_a_listing_and_every_language_does(self) -> None:
        for char in ("\x00", "\x07", "\x1b", "\x7f", "\x81", "\x9d", "\ufffe", "\uffff", "\ud83d", "\udc00"):
            with self.subTest(repr(char)):
                odd = f"a{char}b"
                j = listings.job("x", odd, odd, odd, "", odd, odd, odd, odd, [odd])
                self.assertEqual({j[k] for k in ("co", "title", "loc", "url", "pay", "employment", "text")}, {"ab"})
                self.assertEqual(j["based"], "ab")
        for char in ("\r", "\v", "\f"):  # these part two words, so a space takes their place
            with self.subTest(repr(char)):
                self.assertEqual(listings.job("x", "", f"a{char}b", "", "", "")["title"], "a b")
        self.assertEqual(listings.job("x", "", "", "", "", "", text="a\r\nb\tc")["text"], "a\nb\tc")
        # The same for each of the characters that a program can take for the end of a line, however many there are
        for end in ("\n", "\r\n", "\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\u2028", "\u2029", " \n\n ", "\r\n\t\r\n"):
            odd = f"{end}a{end}b{end}"
            with self.subTest(repr(end)):
                j = listings.job("x", odd, odd, odd, "", "", odd, odd, "", [odd])
                self.assertEqual({j[k].strip() for k in ("co", "title", "loc", "pay", "employment", "based")}, {"a b"})
                [taken] = self.from_a_file(
                    j | {"co": odd, "title": odd, "loc": odd, "url": f"https://a.example/1{end}"}
                )
                self.assertEqual({taken[k].strip() for k in ("co", "title", "loc")}, {"a b"})
        for kept in (
            "Café, São Paulo",
            "日本語",
            "العربية",
            "می\u200cخواهم",
            "👩\U0001f3fd\u200d💻",
            "£70,000 – €80,000",
        ):
            with self.subTest(kept):
                self.assertEqual(listings.job("x", "", kept, "", "", "")["title"], kept)

    def from_a_file(self, *adverts: Job) -> list[Job]:
        """These adverts as `run --from` takes them, from a file that an earlier version may have saved."""
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "adverts.json").write_text(json.dumps(adverts), encoding="utf-8")
            return run.saved_adverts(str(Path(tmp, "adverts.json")))

    def test_a_page_in_windows_1252_keeps_its_euro_signs_and_quotation_marks(self) -> None:
        j = listings.job(
            "x", "", "We\x92re hiring", "", "", "", "\x8060,000 \x96 \x8070,000", text="<p>\x93Go\x94\x85</p>"
        )
        self.assertEqual((j["title"], j["pay"], j["text"]), ("We’re hiring", "€60,000 – €70,000", "“Go”…"))

    def test_a_title_a_company_or_a_place_of_any_length_never_holds_up_the_rules(self) -> None:
        long = "Senior Frontend Engineer " + "(" * 80_000
        for field in ("co", "title", "loc", "pay"):
            parts = {"co": "Acme", "title": "Frontend Engineer", "loc": "UK", "pay": ""} | {field: long}
            if field == "pay":
                parts["pay"] = "1" * 80_000
            with self.subTest(field):

                def read(parts: dict[str, str] = parts) -> None:
                    j = listings.job(
                        "x", parts["co"], parts["title"], parts["loc"], "", "https://a.example/1", parts["pay"]
                    )
                    self.assertTrue(j["title"].startswith(("Frontend", "Senior")))  # cut, never left out
                    listings.key(j)
                    gate.gate([j], CFG, set(), set(), [])

                self.assertLess(seconds(read), 2)
        with self.assertRaises(ValueError):  # a link that is cut leads nowhere, so read_each leaves that advert out
            listings.job("x", "Acme", "Dev", "", "", "https://a.example/" + "a" * 5_000)

    def test_the_golden_adverts_read_as_they_did(self) -> None:
        for case in GOLDEN:
            j = case["job"]
            with self.subTest(j["url"]):
                for part in ("co", "title", "loc", "url", "pay", "employment", "text"):
                    self.assertEqual(listings.printable(j.get(part)), j.get(part) or "")
                self.assertEqual(listings.clean(j["text"]), j["text"].strip())


class Command(unittest.TestCase):
    def test_its_log_is_the_one_for_the_commands_with_no_file_of_their_own(self) -> None:
        with (
            mock.patch.object(collect, "collect", return_value=([{}], {"ashby:acme": {"count": 1, "ok": True}})),
            mock.patch.object(collect, "setup_logging") as logged,
            mock.patch("sys.argv", ["collect"]),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            collect.main()
        logged.assert_called_once_with(saved_files.LOGS / "commands.log")

    def test_the_count_is_on_stdout_and_the_progress_on_stderr(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        health = {"ashby:acme": {"count": 2, "ok": True}, "lever:gone": {"count": 0, "ok": False}}
        with (
            mock.patch.object(collect, "collect", return_value=([{}, {}], health)),
            mock.patch.object(collect, "setup_logging"),
            mock.patch("sys.argv", ["collect"]),
            mock.patch.dict(os.environ, {"NO_COLOR": "1"}),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            collect.main()
        self.assertEqual(out.getvalue(), "Found 2 adverts. 1 source could not be read.\n")
        self.assertIn("The job feeds are not read", err.getvalue())
        self.assertNotIn("listings", err.getvalue())

    def test_a_count_with_no_network_is_a_stop_and_never_a_tick(self) -> None:
        for adverts, up, down, said in (
            (0, 0, 1313, "No advert came in: 1,313 of 1,313 job boards gave no answer. "),
            (1, 1, 9, "Only 1 advert came in: 9 of 10 job boards gave no answer. "),
            (3, 1, 5, "Only 3 adverts came in: 5 of 6 job boards gave no answer. "),
        ):
            health = {f"ashby:{n}": {"count": adverts, "ok": n < up} for n in range(up + down)}
            out = io.StringIO()
            with (
                self.subTest(said),
                mock.patch.object(collect, "collect", return_value=([{}] * adverts, health)),
                mock.patch.object(collect, "setup_logging"),
                mock.patch("sys.argv", ["collect"]),
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as stop,
            ):
                collect.main()
            self.assertEqual(stop.exception.code, f"{said}Check your internet connection, then run this again.")
            self.assertEqual(out.getvalue(), "")

    def ended(self, jobs: list[Any], health: dict[str, Any]) -> tuple[object, str]:
        """What the command ends with for these, None being exit code 0, and what it prints on stdout."""
        out, code = io.StringIO(), None
        with (
            mock.patch.object(collect, "collect", return_value=(jobs, health)),
            mock.patch.object(collect, "setup_logging"),
            mock.patch("sys.argv", ["collect"]),
            mock.patch.dict(os.environ, {"NO_COLOR": "1"}),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            try:
                collect.main()
            except SystemExit as e:
                code = e.code
        return code, out.getvalue()

    def test_no_advert_is_a_count_unless_a_board_was_silent_and_none_turned_rolecrawl_away(self) -> None:
        quiet, silent = {"count": 0, "ok": True}, {"count": 0, "ok": False, "why": web.Refusal.UNREACHED}
        rests, no = (silent | {"why": why} for why in (web.Refusal.BUSY, web.Refusal.REFUSED))
        for each, down in (([quiet] * 3, 0), ([rests] * 3, 3), ([no, silent, quiet], 2)):
            with self.subTest(each):
                code, out = self.ended([], {f"ashby:{n}": h for n, h in enumerate(each)})
                self.assertIsNone(code)
                answered = f"{down} sources could not be read." if down else "Every source answered."
                self.assertEqual(out, f"Found 0 adverts. {answered}\n")
        for each in ([silent, quiet], [silent | {"why": web.Refusal.ODD}, quiet, quiet]):
            with self.subTest(each):
                code, _ = self.ended([], {f"ashby:{n}": h for n, h in enumerate(each)})
                self.assertTrue(str(code).startswith("No advert came in: 1 of "), code)

    def test_where_the_details_are_is_said_as_the_command_that_stops_has_them(self) -> None:
        health = {f"ashby:{n}": {"count": 0, "ok": False, "why": web.Refusal.ODD} for n in range(9)}
        code, _ = self.ended([], health)  # it has no log of its own, so the lines are on the screen
        self.assertTrue(str(code).endswith("or rolecrawl has a fault."), code)
        self.assertIn(" that rolecrawl cannot read. The lines above say more. If your network ", str(code))
        self.assertNotIn("log", str(code))
        self.assertTrue(collect.network_fault([], health).endswith(" The log says more."))  # a run's

    def test_answers_that_cannot_be_read_are_not_blamed_on_the_internet_connection(self) -> None:
        odd: dict[str, Any] = {"count": 0, "ok": False, "why": web.Refusal.ODD}
        no_part: dict[str, Any] = {"count": 2, "ok": False, "left_out": 2, "usable": 0}
        away: dict[str, Any] = {"count": 0, "ok": False, "why": web.Refusal.UNREACHED}
        for each in ([odd] * 1321, [odd] * 600 + [no_part] * 600 + [away] * 121):
            health = {f"ashby:{n}": h for n, h in enumerate(each)}
            why = collect.network_fault([], health)
            n = sum(h is not away for h in each)
            with self.subTest(n):
                self.assertTrue(
                    why.startswith(f"No advert came in: {n:,} of 1,321 job boards gave an answer that "), why
                )
                self.assertIn("If your network has a sign-in page, sign in there.", why)
                self.assertIn("either the sites changed their answers, or rolecrawl has a fault.", why)
                self.assertNotIn("internet connection", why)
                self.assertNotIn("gave no answer", why)
                self.assertEqual(names.cause(why), names.NO_ADVERTS)
                self.assertNotIn("internet connection", names.short(why))
        why = collect.network_fault([], {f"ashby:{n}": h for n, h in enumerate([away] * 7 + [odd] * 2)})
        self.assertIn(
            "7 of 9 job boards gave no answer and 2 gave an answer that rolecrawl cannot read. Check your internet", why
        )

    def test_a_few_job_boards_down_or_none_with_an_advert_is_a_count_all_the_same(self) -> None:
        most = {f"ashby:{n}": {"count": 1, "ok": n > 3} for n in range(5)}  # 80 in 100, and no more
        quiet = {"ashby:acme": {"count": 0, "ok": True}}
        told = {f"ashby:{n}": {"count": 0, "ok": False, "why": web.Refusal.BUSY} for n in range(9)}
        self.assertEqual(collect.network_fault([{}], most), "")
        self.assertEqual(collect.network_fault([], quiet), "")
        silent = {"lever:acme": {"count": 0, "ok": False, "why": web.Refusal.UNREACHED}}
        self.assertEqual(collect.network_fault([], told | silent), "")  # a site that says "wait" was reached
        no = {name: h | {"why": web.Refusal.REFUSED} for name, h in told.items()}  # and one that says "no"
        self.assertEqual(collect.network_fault([], no | silent), "")
        self.assertTrue(collect.network_fault([], silent))
        since = {name: h | {"asked": False} for name, h in told.items()}  # and one that rests since before was not
        self.assertIn("1 of 1 job boards gave no answer", collect.network_fault([], since | silent))
        self.assertEqual(collect.network_fault([], since), "")
        empty = {f"greenhouse:{n}": {"count": 0, "ok": True} for n in range(9)}
        self.assertTrue(collect.network_fault([], since | silent | empty))  # which says nothing of the network
