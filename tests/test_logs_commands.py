"""Tests for what each command writes of itself: its start, its end and why it stopped, and nothing that is private."""

from __future__ import annotations

import ast
import contextlib
import errno
import functools
import io
import itertools
import logging
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from typing import Any, ClassVar
from unittest import mock

from rolecrawl import (
    ai,
    bugs,
    cli,
    files,
    last_failures,
    llm,
    log_lines,
    logs,
    names,
    relocate,
    saved_files,
    settings,
    theme,
    ui,
)

from .support import CFG, in_the_container, one_day, own_state_folder, stop_said
from .test_documentation import command_parsers

SRC = Path(__file__).resolve().parent.parent / "src"
TIME = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d[+-]\d\d:\d\d"


PARSERS = functools.cache(command_parsers)


class Command(unittest.TestCase):
    """Commands run in this process, in a state folder of their own, with their work given by the test."""

    def setUp(self) -> None:
        self.folder = own_state_folder(self) / "logs"
        self.enterContext(mock.patch.object(saved_files, "LOGS", self.folder))
        self.enterContext(mock.patch.object(relocate, "pending", lambda: False))
        self.enterContext(mock.patch.dict(os.environ))
        self.enterContext(mock.patch.object(logs, "_now", None))
        self.enterContext(mock.patch.dict(logs._cut_on, clear=True))
        for name in ("ROLECRAWL_DEBUG", "ROLECRAWL_QUIET", "ROLECRAWL_NO_INPUT", "NO_COLOR"):
            os.environ.pop(name, None)

    def ends(self, *typed: str, by: Any = None) -> tuple[int, str]:
        """The exit code of a command whose work does this, and what it says on stderr."""
        work = mock.Mock(side_effect=by or (lambda *_: None))
        with mock.patch.object(cli, "run", work), contextlib.redirect_stderr(io.StringIO()) as err:
            try:
                cli.main([*typed])
            except SystemExit as e:
                return int(e.code or 0), err.getvalue()
        return 0, err.getvalue()

    def stops(self, words: str | Exception, *typed: str) -> tuple[int, str]:
        """The same of a command that reads what was typed, as each one does, and then stops with these words."""

        def work(command: str, _module: str, _function: str, rest: list[str]) -> None:
            PARSERS()[command].parse_known_args(rest)
            raise words if isinstance(words, Exception) else SystemExit(words)

        return self.ends(*typed, by=work)

    def log(self, name: str = "commands.log") -> list[str]:
        path = self.folder / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


class EachCommand(Command):
    def test_each_has_its_start_and_its_end_in_one_log_and_those_that_only_look_have_none(self) -> None:
        written = {}
        for command in cli.COMMANDS:
            self.ends(command)
            there = sorted(p.name for p in self.folder.glob("*")) if self.folder.exists() else []
            written[command] = there[0] if there else ""
            for name in there:
                start, end = self.log(name)
                self.assertRegex(
                    start,
                    rf"^{TIME} INFO rolecrawl: {command} started with no option\. "
                    r"rolecrawl \d+\.\d+\.\d+, Python 3\.\d+\.\d+\S*, .+$",
                )
                self.assertRegex(end, rf"^{TIME} INFO rolecrawl: {command} done, exit code 0$")
                (self.folder / name).unlink()
        others = "add research draft collect init schedule restore export calibrate check preview tracker migrate"
        self.assertEqual(
            written,
            dict.fromkeys(others.split(), "commands.log")
            | dict.fromkeys(("status", "doctor", "why", "demo"), "")
            | {"run": "pipeline.log", "watch": "watch.log", "discover": "discover.log"},
        )

    def test_help_and_a_name_that_is_no_command_write_nothing(self) -> None:
        for typed in (["add", "--help"], ["add", "-qh"], ["help", "add"], ["--help"], ["--version"], ["nothing"], []):
            with self.subTest(typed), contextlib.redirect_stdout(io.StringIO()):
                self.ends(*typed)
                self.assertFalse(self.folder.exists())

    def test_one_that_keeps_a_log_removes_old_crash_reports_and_one_that_looks_leaves_them(self) -> None:
        last_failures.keep_since(date(2026, 1, 1))
        report = saved_files.LOGS / "crash-2026-01-02-070000.log"
        files.make_dir(report.parent)
        files.write_text(report, "x")
        with mock.patch.object(logs, "days_kept", return_value=30):
            self.ends("status")
            self.assertTrue(report.exists())
            self.ends("tracker", by=SystemExit("It stopped."))
        self.assertFalse(report.exists())

    def test_nothing_is_written_until_older_data_has_moved(self) -> None:
        waiting = True
        with mock.patch.object(relocate, "pending", lambda: waiting):
            self.ends("add", "x", by=SystemExit("Move it first."))
            self.assertFalse(saved_files.STATE.joinpath("logs").exists())
            self.assertEqual([*saved_files.STATE.iterdir()], [])

            def init_moves_it(*_: object) -> None:
                nonlocal waiting
                self.assertFalse(self.folder.exists())
                waiting = False

            before = datetime.now().astimezone().replace(microsecond=0)
            self.ends("init", by=init_moves_it)
        start, end = self.log()
        self.assertIn("init started", start)
        self.assertGreaterEqual(datetime.fromisoformat(start[:25]), before)
        self.assertIn("init done", end)


class EachEnding(Command):
    def ending(self, by: BaseException, *typed: str) -> tuple[int, str, str]:
        code, said = self.ends(*(typed or ("tracker",)), by=by)
        return code, said, self.log()[-1]

    def test_a_stop_is_logged_with_its_cause_its_code_and_its_words(self) -> None:
        stops: dict[str, BaseException] = {
            "stopped, exit code 1: It is shut.": SystemExit("It is shut."),
            "stopped (no-network), exit code 1: No network.": SystemExit(
                names.Reason("No network.", cause="no-network")
            ),
            "stopped (busy), exit code 1: It is busy.": saved_files.StateBusyError("It is busy."),
            f"stopped (disk-full), exit code 1: {files.DISK_FULL}": OSError(errno.ENOSPC, "full"),
            "stopped (settings), exit code 1: config.toml has a mistake in: vault.": settings.ConfigError(
                "vault: secret-value is no folder", "config.toml has a mistake in: vault."
            ),
        }
        for logged, by in stops.items():
            with self.subTest(logged):
                code, said, end = self.ending(by)
                self.assertRegex(end, rf"^{TIME} ERROR rolecrawl: tracker {re.escape(logged)}")
                self.assertEqual(code, 1)
                self.assertTrue(said.startswith("Error: "), said)
        self.assertNotIn("secret-value", "\n".join(self.log()))

    def test_a_damaged_file_is_logged_by_its_summary(self) -> None:
        _, said, end = self.ending(saved_files.DamagedError(saved_files.saved("seen.json")))
        self.assertIn("(damaged-file), exit code 1: seen.json is damaged", end)
        self.assertIn("Put back a copy", said)

    def test_a_crash_names_its_error_and_its_report_and_quotes_neither(self) -> None:
        code, said, end = self.ending(KeyError("a value of yours"))
        [report] = self.folder.glob("crash-*.log")
        self.assertRegex(
            end,
            rf"^{TIME} ERROR rolecrawl: tracker crashed, exit code 1: KeyError at line \d+ of cli\.py\. .*{report.name}\.$",
        )
        self.assertEqual(code, 1)
        self.assertIn("That is a bug", said)

    def test_ctrl_c_ctrl_d_and_a_reader_that_has_gone(self) -> None:
        for by, code, logged in (
            (KeyboardInterrupt(), 130, "WARNING rolecrawl: tracker stopped (interrupted), exit code 130: Stopped."),
            (EOFError(), 130, "WARNING rolecrawl: tracker stopped (interrupted), exit code 130: Stopped."),
            (ui.ReaderGoneError(), 1, "INFO rolecrawl: tracker ended (output-closed), exit code 1"),
        ):
            with self.subTest(by):
                ended, _, end = self.ending(by)
                self.assertEqual((ended, end[26:]), (code, logged))
        self.assertEqual(last_failures.read()["commands"], {})

    def test_a_wrong_option_is_logged_without_the_words_that_quote_it(self) -> None:
        code, _, end = self.ending(SystemExit(2), "add", "--nmae", "secret")
        self.assertEqual((code, end[26:]), (2, "ERROR rolecrawl: add stopped (wrong-option), exit code 2"))
        self.assertNotIn("secret", "\n".join(self.log()))

    def test_a_command_that_found_something_to_correct_ended_and_did_not_fail(self) -> None:
        code, said, end = self.ending(SystemExit(1), "check")
        self.assertEqual((code, said, end[26:]), (1, "", "INFO rolecrawl: check ended, exit code 1"))
        self.assertEqual(last_failures.read()["commands"], {})

    def test_a_stop_that_the_screen_has_said_already_is_logged_with_its_cause_and_its_words(self) -> None:
        why = names.Reason("config.toml needs fixing, in: vault.", cause=names.SETTINGS)
        code, said, end = self.ending(names.SaidStop(why), "init")
        self.assertEqual((code, said), (1, ""))
        self.assertEqual(
            end[26:], "ERROR rolecrawl: init stopped (settings), exit code 1: config.toml needs fixing, in: vault."
        )
        self.assertEqual(last_failures.read()["commands"]["init"].cause, names.SETTINGS)

    def test_a_command_that_went_on_after_its_stop_failed_when_it_stopped(self) -> None:
        def goes_on(*_: object) -> None:
            with mock.patch.object(logs, "datetime", mock.Mock(now=lambda: datetime(2026, 12, 24, 7, 1))):
                logs.stopped_now()
            sys.exit("None of the 3 reviews worked.")

        self.ends("run", by=goes_on)
        self.assertEqual(last_failures.read()["commands"]["run"].at, datetime(2026, 12, 24, 7, 1))
        self.assertNotIn("2026-12-24", self.log("pipeline.log")[-1])

    def test_an_end_is_written_once(self) -> None:
        self.ends("tracker", by=SystemExit("It is shut."))
        self.assertFalse(logs.end("done", 0))
        self.assertEqual(len(self.log()), 2)

    def test_words_for_the_log_stand_in_for_those_that_send_you_to_the_screen(self) -> None:
        why = names.Reason("The messages above say why.", cause="vault-away", log="Your vault is not there.")
        _, said, end = self.ending(SystemExit(why), "add")
        self.assertIn("above", said)
        self.assertTrue(end.endswith("(vault-away), exit code 1: Your vault is not there."), end)

    def test_every_message_that_sends_you_to_the_screen_has_words_for_the_log_or_is_only_shown_there(self) -> None:
        sent, bare = re.compile(r"(?:warnings?|lines?|messages?) above\b(?! all)"), []
        for path in (SRC / "rolecrawl").glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            fine: set[ast.AST] = set()
            for node in ast.walk(tree):
                called = getattr(node.func, "attr", getattr(node.func, "id", "")) if isinstance(node, ast.Call) else ""
                has_log = called == "Reason" and "log" in [each.arg for each in getattr(node, "keywords", ())]
                if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):  # a docstring
                    fine.add(node.value)
                elif has_log or called in {"warn", "fail"}:  # of ui.py, which writes no log
                    fine |= set(ast.walk(node))
            texts = [node for node in ast.walk(tree) if isinstance(node, ast.Constant) and node not in fine]
            bare += [f"{path.name}:{node.lineno}" for node in texts if sent.search(str(node.value))]
        self.assertEqual(bare, [])


class AWatcherThatIsStartedAgain(Command):
    """The schedule starts a watcher that stopped again, twice a minute, so a row of equal stops is written once a day."""

    def setUp(self) -> None:
        super().setUp()
        self.enterContext(
            one_day(logs)
        )  # and each entry is of that day, so that midnight never falls between two starts
        clock = self.enterContext(mock.patch.object(log_lines, "datetime", wraps=datetime))
        clock.fromtimestamp.return_value = datetime.combine(logs.today(), datetime.min.time().replace(hour=12))

    def watch(self, *said: str, by: Any = None, log: bool = True) -> str:
        """One start, which logs and prints this first, and then stops for `by`. What it says on stderr."""

        def work(*_: object) -> None:
            if log:
                files.make_dir(self.folder)
                handler = log_lines.LogFile(self.folder / "watch.log", encoding="utf-8")
                handler.setFormatter(log_lines.LOG_FORMAT)
                for text in said:
                    handler.handle(logging.LogRecord("watch", logging.INFO, "", 0, text, (), None))
                handler.close()
            if by:
                raise by

        logs._cut_on.clear()
        return self.ends("watch", "--runs", by=work)[1]

    def rows(self) -> list[str]:
        return [line[26:].partition(", exit")[0].partition(". rolecrawl")[0] for line in self.log("watch.log")]

    STARTED = "INFO rolecrawl: watch started with --runs"

    def test_the_first_stop_is_there_and_not_the_equal_ones_that_follow(self) -> None:
        for _ in range(50):
            self.assertIn("It is shut.", self.watch(by=SystemExit("It is shut.")))
        self.assertEqual(self.rows(), [self.STARTED, "ERROR rolecrawl: watch stopped"])
        self.assertEqual(last_failures.read()["commands"]["watch"].words, "It is shut.")

    def test_its_start_is_on_a_new_line_after_a_stop_that_was_written_in_part(self) -> None:
        self.watch(by=SystemExit("It is shut."))
        log = self.folder / "watch.log"
        log.write_bytes(log.read_bytes().partition(b", exit")[0])
        self.watch(by=SystemExit("It is gone."))
        stop = "ERROR rolecrawl: watch stopped"
        self.assertEqual(self.rows(), [self.STARTED, stop, self.STARTED, stop])

    def test_a_line_that_each_of_them_writes_is_not_repeated_either(self) -> None:
        for _ in range(3):
            self.watch("the key file can be read by others", by=SystemExit("It is shut."))
        self.assertEqual(
            self.rows(),
            [self.STARTED, "INFO watch: the key file can be read by others", "ERROR rolecrawl: watch stopped"],
        )

    def test_a_crash_is_the_same_whatever_its_report_is_called(self) -> None:
        for second in range(3):
            report = self.folder / f"crash-2026-12-30-07000{second}.log"
            with mock.patch.object(bugs, "report", return_value=report):
                self.watch(by=KeyError("x"))
        self.assertEqual(self.rows(), [self.STARTED, "ERROR rolecrawl: watch crashed"])

    def test_two_crashes_of_one_type_at_different_places_are_two(self) -> None:
        for place in ("at line 12 of watch.py", "at line 12 of watch.py", "at line 90 of roles.py"):
            with mock.patch.object(bugs, "place", return_value=place):
                self.watch(by=KeyError("x"))
        ends = [line.partition(": KeyError ")[2] for line in self.log("watch.log") if "crashed" in line]
        self.assertEqual([end.partition(".")[0] for end in ends], ["at line 12 of watch", "at line 90 of roles"])

    def test_a_line_that_only_a_later_start_wrote_is_written_once_with_its_start_and_its_stop(self) -> None:
        for said in ([], ["the key file can be read by others"], [], ["the key file can be read by others"], []):
            self.watch(*said, by=SystemExit("It is shut."))
        stop = "ERROR rolecrawl: watch stopped"
        self.assertEqual(
            self.rows(), [self.STARTED, stop, self.STARTED, "INFO watch: the key file can be read by others", stop]
        )

    def test_a_start_with_other_options_is_new(self) -> None:
        self.watch(by=SystemExit("It is shut."))
        self.ends("watch", by=SystemExit("It is shut."))
        self.assertEqual(self.rows()[2], "INFO rolecrawl: watch started with no option")

    def test_another_reason_is_written_with_its_start_before_it(self) -> None:
        for why in ("It is shut.", "It is shut.", "It is lost.", "It is lost.", "It is shut."):
            self.watch("a line", by=SystemExit(why))
        self.assertEqual(self.rows(), [self.STARTED, "INFO watch: a line", "ERROR rolecrawl: watch stopped"] * 3)
        self.assertIn("It is lost.", self.log("watch.log")[5])

    def test_it_is_written_again_each_day_so_that_the_log_says_it_goes_on(self) -> None:
        self.watch(by=SystemExit("It is shut."))
        log = self.folder / "watch.log"
        files.write_text(log, re.sub(r"(?m)^\d{4}-\d\d-\d\d", "2026-01-02", log.read_text(encoding="utf-8")))
        self.watch(by=SystemExit("It is shut."))
        self.assertEqual(len(self.rows()), 4)

    def test_one_that_works_again_writes_its_start_as_soon_as_it_watches(self) -> None:
        self.watch(by=SystemExit("It is shut."))

        def works(*_: object) -> None:
            self.assertEqual(len(self.rows()), 2)
            logs.goes_on()
            self.assertEqual(self.rows()[2:], [self.STARTED])

        self.ends("watch", "--runs", by=works)
        self.assertEqual(self.rows()[3:], ["INFO rolecrawl: watch done"])

    def test_it_holds_when_stderr_is_the_log_as_on_macos(self) -> None:
        def warns_and_stops(*_: object) -> None:
            ui.warn("a warning")
            sys.exit("Shut.")

        def start() -> None:
            files.make_dir(self.folder)
            with (self.folder / "watch.log").open("a", encoding="utf-8") as err, mock.patch.object(sys, "stderr", err):
                logs._cut_on.clear()
                with mock.patch.object(cli, "run", side_effect=warns_and_stops):
                    self.assertRaises(SystemExit, cli.main, ["watch", "--runs"])

        for _ in range(3):
            start()
        self.assertEqual(self.rows(), [self.STARTED, "WARNING rolecrawl: a warning", "ERROR rolecrawl: watch stopped"])

    def test_a_person_at_a_terminal_and_any_other_command_have_each_of_theirs(self) -> None:
        with mock.patch.object(ui, "watched", return_value=True):
            for _ in range(3):
                self.watch(by=SystemExit("It is shut."))
        self.assertEqual(len(self.rows()), 6)
        for _ in range(3):
            self.ends("run", by=SystemExit("It is shut."))
        self.assertEqual(len(self.log("pipeline.log")), 6)


class ALogThatCannotBeWritten(Command):
    def test_it_never_stops_a_command_nor_hides_its_message(self) -> None:
        why = "It is shut."
        for refused in (
            OSError(errno.ENOSPC, "No space left on device"),
            PermissionError(errno.EACCES, "Permission denied"),
            OSError(errno.EROFS, "Read-only file system"),
        ):
            for refuses in ("make_dir", "write_whole"):
                with self.subTest(refused, refuses=refuses), mock.patch.object(files, refuses, side_effect=refused):
                    self.assertEqual(self.ends("add"), (0, ""))
                    code, said = self.ends("add", by=SystemExit(why))
                    self.assertEqual((code, stop_said(said)), (1, why))

    def test_nor_does_a_folder_with_a_file_in_its_place(self) -> None:
        self.folder.parent.joinpath("logs").write_text("a file", encoding="utf-8")
        self.assertEqual(self.ends("add"), (0, ""))
        self.assertIn("It is shut.", self.ends("add", by=SystemExit("It is shut."))[1])
        self.assertIn("add", last_failures.read()["commands"])


class LastFailures(Command):
    def test_a_stop_is_kept_until_the_command_works_again(self) -> None:
        link = "https://jobs.example.com/1"
        self.stops(names.Reason(f"No {link}.", cause="no-network"), "add", link)
        failure = last_failures.read()["commands"]["add"]
        self.assertEqual((failure.cause, failure.words), ("no-network", "No [what you typed]."))
        self.ends("draft")
        self.assertIn("add", last_failures.read()["commands"])
        self.ends("add")
        self.assertEqual(last_failures.read()["commands"], {})

    def test_a_preview_neither_fails_nor_mends_a_command(self) -> None:
        self.ends("run", "--dry-run", by=SystemExit("No network."))
        self.assertEqual(last_failures.read()["commands"], {})
        self.ends("run", by=SystemExit("No network."))
        for preview in ("--dry-run", "--dry", "-n", "-qn", "--no-review"):
            self.ends("run", preview)
            self.assertIn("run", last_failures.read()["commands"], preview)

    def test_what_was_typed_wrong_is_no_failure_of_the_command(self) -> None:
        self.ends("run", "--from=lost.json", by=SystemExit(names.Reason("It cannot be read.", cause=names.USAGE)))
        self.assertEqual(last_failures.read()["commands"], {})
        self.assertIn("run stopped (wrong-option), exit code 1: It cannot be read.", self.log("pipeline.log")[-1])

    def test_those_that_only_look_leave_nothing(self) -> None:
        for command in logs.NO_LOG:
            self.ends(command, by=SystemExit("No."))
            self.ends(command, by=KeyError("x"))
        self.assertEqual(last_failures.read()["commands"], {})


class WhatIsKeptOut(Command):
    SECRETS = (
        "https://jobs.example.com/apply?token=abc",
        "Acme",
        "/home/someone/private/list.json",
        "~/cv of mine.csv",
    )

    def test_no_value_is_in_a_start_and_none_that_was_typed_is_in_an_end(self) -> None:
        for secret in self.SECRETS:
            for typed in (
                ["add", secret],
                ["run", f"--from={secret}"],
                ["run", "--from", secret],
                ["run", f"-ni{secret}"],
            ):
                with self.subTest(typed):
                    path = Path(secret).expanduser()
                    code, said = self.stops(f"Nothing for {secret!r}, {path} or {ui.short(path)}.", *typed)
                    self.assertEqual(code, 1)
                    self.assertIn(secret, said)
        kept = "\n".join(
            [*self.log(), *self.log("pipeline.log"), saved_files.saved(last_failures.FILE).read_text(encoding="utf-8")]
        )
        for secret in (*self.SECRETS, "someone", "list.json", "cv of mine", "example.com"):
            self.assertNotIn(secret, kept)

    # What a stop can say. {} is where it names something: the rest is the reason, which has to stay whole
    REASONS = (
        "The folder {} does not exist. Create it, or give a path in a folder that does.",
        "{} was moved, renamed or deleted while rolecrawl was using it, so this stopped. Run it again.",
        "{} has a mistake on line 12: a setting is there twice. Keep one of them.",
        'No role matches "{}" in the tracker. Check the spelling, or use part of a folder name there.',
        "There is no terminal here. Run ./rolecrawl init --only ai in one, or change {} yourself.",
        "Claude is signed out. What it said is in ~/.local/state/rolecrawl/logs/ai-error.log, and not in {}.",
        "{}: No space left on device. Free some of it, then run ./rolecrawl export --output FILE again.",
    )

    def at_home(self) -> Path:
        """A home folder with a vault, a role in it, and the settings that name them."""
        home = self.enterContext(tempfile.TemporaryDirectory())
        place = Path(home).resolve()
        for folder in (
            "Notes/Job Search/Roles/Acme, Engineer - UK",
            "Notes/Job Search/Roles/Acme - Engineer",
            ".config/rolecrawl",
            "Documents",
        ):
            (place / folder).mkdir(parents=True)
        config = place / ".config/rolecrawl/config.toml"
        files.write_text(config, 'vault = "~/Notes"\ntracker_folder = "Job Search"\ndocuments_dir = "~/Documents"\n')
        self.enterContext(mock.patch.dict(os.environ, {"HOME": str(place), "USERPROFILE": str(place)}))
        self.enterContext(mock.patch.dict(os.environ, {"ROLECRAWL_CONFIG": str(config)}))
        self.enterContext(mock.patch.object(files, "user_dir", lambda: config.parent))
        return place

    def said(self, words: str, *argv: str) -> tuple[str, str]:
        """What the log and last-failures.json have of a command that was typed so and stopped with these words."""

        self.stops(words, *argv)
        log = "\n".join(self.log(logs.LOG_OF.get(argv[0], logs.OTHERS)))
        end = log.rpartition("exit code 1: ")[2].replace("\n    ", "\n")
        return end, last_failures.read()["commands"][argv[0]].words

    def each_said(self, words: list[str], *argv: str) -> list[tuple[str, str, str]]:
        """Each of these messages, with what the log and last-failures.json have of it."""
        log, kept = (said.split("\n") for said in self.said("\n".join(words), *argv))
        return list(zip(words, log, kept, strict=True))

    def test_no_part_of_a_typed_path_is_there_and_all_of_the_reason_is(self) -> None:
        home = self.at_home()
        first, last = self.REASONS[0].split("{}")
        for cwd in (home, home / "Notes", home / ".config/rolecrawl", home / "Documents"):
            for typed in (
                "/nowhere/secret/roles.csv",
                "/nowhere/secret stuff/my roles.csv",
                "/secret.csv",
                "~/secret/roles.csv",
                "~/Notes/secret/roles.csv",
                "secret/roles.csv",
                "../secret/roles.csv",
                "./secret/more/../roles.csv",
                "secret.csv",
            ):
                with contextlib.chdir(cwd):
                    path = Path(typed).expanduser()
                    ways = {path.absolute(), path.resolve()}
                named = {way for each in ways for way in (each, *each.parents) if "secret" in str(way)}
                named |= {each.parent / "secret-of-another.txt" for each in ways if "secret" in str(each.parent)}
                shown = {typed, *(way for each in named for way in (str(each), ui.short(each), repr(str(each))))}
                for argv in (
                    ["export", f"--output={typed}"],
                    ["export", "--output", typed],
                    ["export", f"--out={typed}"],
                    ["export", f"-qo{typed}"],
                    ["export", f"-o={typed}"],
                    ["init", "--from", typed],
                    ["add", "--text", typed, "https://a.example/1"],
                ):
                    with contextlib.chdir(cwd):
                        found = self.each_said([self.REASONS[0].format(way) for way in sorted(shown)], *argv)
                    for words, *there in found:
                        for said in there:
                            with self.subTest(cwd=cwd.relative_to(home), argv=argv, words=words):
                                self.assertNotIn("secret", said)
                                self.assertIn("[what you typed]", said)
                                self.assertTrue(said.startswith(first) and said.endswith(last), said)

    def test_what_was_not_typed_stays_wherever_the_command_was_started(self) -> None:
        home = self.at_home()
        tracker = home / "Notes/Job Search"
        role = tracker / "Roles/Acme, Engineer - UK"
        in_the_log = {
            home / ".config/rolecrawl/config.toml": "",
            saved_files.CACHE / "listings/2026-12-30_listings.json": "",
            home / "Notes": "[vault]",
            tracker / "Roles": str(Path("[vault]/[tracker_folder]/Roles")),
            home / "Documents": "[documents_dir]",
            saved_files.STATE: "",
            **dict.fromkeys((home, *home.parents[:-1]), ""),
        }
        files.make_dir(saved_files.CACHE / "listings")
        messages = {
            reason.format(ui.short(path)): reason.format(name or ui.short(path))
            for path, name in in_the_log.items()
            for reason in self.REASONS
        }
        no_path = (
            ["draft", "Globex"],
            ["restore", "--", "--globex"],
            ["add", "--company", "", "https://a.example/1"],
            ["run", "--limit", "12"],
            ["export", "-o", "~"],
            ["export", "-o", "-"],
            ["export", "-o", ""],
            ["init", "--only", "ai"],
            ["preview", "--theme", next(iter(theme.THEMES))],
        )
        a_path = (
            ["check", "Globex", "AI/ML Engineer"],
            ["run", "--from", "globex.json"],
            ["run", "--from", str(saved_files.CACHE / "listings/globex.json")],
            ["export", "-o", "globex.csv"],
            ["export", "-qo~/globex/roles.csv"],
        )
        elsewhere = (home, home / "Notes", home / ".config/rolecrawl", files.ROOT, Path("/"))
        for cwd in (*elsewhere, tracker, tracker / "Roles", role):
            # In a folder of the tracker, that folder is above a path that was typed, and so is hidden with it
            for argv in (*no_path, *(() if cwd.is_relative_to(tracker) else a_path)):
                with contextlib.chdir(cwd):
                    found = self.each_said([*messages], *argv)
                for words, log, kept in found:
                    with self.subTest(cwd=str(cwd), argv=argv, words=words):
                        self.assertEqual((log, kept), (messages[words], words))

    def test_a_company_or_a_role_is_hidden_as_it_was_typed_and_nothing_else_is(self) -> None:
        home = self.at_home()
        roles = home / "Notes/Job Search/Roles"
        note = "~/Notes/Job Search/Roles/{}/Index.md"
        for cwd in (home, home / "Notes", roles, roles / "Acme - Engineer", home / ".config/rolecrawl"):
            for typed in ("Acme", "Acme - Engineer", "Acme, Engineer - UK", "--Acme", "-n", "--dry-run=Acme", "Acme=1"):
                for command in ("draft", "restore", "research", "check"):
                    messages = {reason.format(note.format(typed)): reason for reason in self.REASONS}
                    with contextlib.chdir(cwd):
                        found = self.each_said([*messages], command, "--", typed)
                    for words, log, kept in found:
                        hidden = note.format("[what you typed]")
                        named = hidden.replace("~/Notes/Job Search", "[vault]/[tracker_folder]")
                        with self.subTest(cwd=cwd, typed=typed, command=command, words=words):
                            self.assertEqual(kept, messages[words].format(hidden))
                            self.assertEqual(log, messages[words].format(named))

    def test_a_note_that_moves_while_its_role_is_drafted_keeps_the_reason(self) -> None:
        home = self.at_home()
        for typed, folder in (("Acme", "Acme, Engineer - UK"), ("Acme - Engineer", "Acme - Engineer")):
            for cwd in (home, home / "Notes", home / "Notes/Job Search/Roles"):
                with self.subTest(typed=typed, cwd=cwd), contextlib.chdir(cwd):
                    note = home / "Notes/Job Search/Roles" / folder / "Index.md"
                    self.stops(FileNotFoundError(errno.ENOENT, "No such file", str(note)), "draft", typed)
                    rest = "was moved, renamed or deleted while rolecrawl was using it, so this stopped. Run it again."
                    named = Path("Roles", folder.replace(typed, "[what you typed]"), "Index.md")
                    self.assertEqual(
                        self.log()[-1].partition("exit code 1: ")[2],
                        f"{Path('[vault]/[tracker_folder]', named)} {rest}",
                    )
                    kept = last_failures.read()["commands"]["draft"].words
                    self.assertEqual(kept, f"{Path('~/Notes/Job Search', named)} {rest}")

    def test_a_role_with_a_slash_in_its_name_hides_none_of_the_words_around_it(self) -> None:
        home = self.at_home()
        for cwd in (home, home / "Notes", home / "Notes/Job Search/Roles", home / ".config/rolecrawl"):
            with self.subTest(cwd), contextlib.chdir(cwd):
                said = self.said("The AI knows no AI/ML Engineer, and the ML part is new.", "draft", "AI/ML Engineer")
                self.assertEqual(said, ("The AI knows no [what you typed], and the ML part is new.",) * 2)

    def test_what_a_message_names_below_a_folder_goes_to_the_end_of_that_path(self) -> None:
        home = self.at_home()
        for below, stays in (
            ("/a/b.txt was not saved. Try again.", " was not saved. Try again."),
            ("/a/b.txt. Try again.", ". Try again."),
            ("/a/b.txt, and it stopped", ", and it stopped"),
            (" is full", " is full"),
        ):
            # With the slash of the other system too: a path on Windows can have both
            for quote, slash in itertools.product(("", '"', "'"), "/\\"):
                words = f"{home}{slash}secret{below}" if not quote else f"{quote}{home}{slash}secret/a{quote}{stays}"
                with self.subTest(words), contextlib.chdir(home):
                    log, kept = self.said(words, "export", "-o", "secret/roles.csv")
                    self.assertEqual((log, kept), (f"{quote}[what you typed]{quote}{stays}",) * 2)

    def test_a_path_is_known_with_the_slashes_of_either_system_or_both(self) -> None:
        for kept in (r"C:\Users\me\Notes", "C:/Users/me/Notes", "/home/me/Notes"):
            mixed = kept[:-6] + ("/" if "\\" in kept else "\\") + kept[-5:]
            for way in (kept, kept.replace("\\", "/"), kept.replace("\\", "\\\\"), mixed):
                words = f"The folder {way!s} is full, and so is '{way!s}/more'."
                with self.subTest(kept=kept, way=way):
                    said = logs.clean(words, [], {kept: "[vault]"})
                    self.assertEqual(said, "The folder [vault] is full, and so is '[vault]/more'.")
                    self.assertEqual(logs.clean(words, [], {kept: kept}), words)  # what stays does so as it was written

    def test_each_text_that_a_command_takes_is_a_path_a_link_or_words_and_the_parser_says_which(self) -> None:
        for command, parser in PARSERS().items():
            for action in parser._actions:
                if action.nargs != 0 and action.type is None and not action.choices:
                    with self.subTest(command=command, action=action.dest):
                        words = action.dest in ("role", "advert", "company")
                        self.assertEqual(words, action.metavar not in (*logs.PATHS, names.LINK))

    def test_the_site_of_a_typed_link_is_part_of_it(self) -> None:
        link = "https://jobs.secret.example:8443/apply/12?ref=me"
        for typed in (link, link.removeprefix("https://")):
            log, _ = self.said(
                f"{typed}, jobs.secret.example:8443 and jobs.secret.example gave no answer.", "add", typed
            )
            self.assertEqual(log, "[what you typed], [what you typed] and [what you typed] gave no answer.")

    def test_the_name_of_an_option_is_nothing_of_yours(self) -> None:
        words = "The --output option and -q stay."
        self.assertEqual(self.said(words, "export", "-q", "--output=x.csv"), (words, words))

    def test_what_stands_in_for_a_word_is_not_looked_at_again(self) -> None:
        log, _ = self.said("No you, what or typed.", "check", "you", "what", "typed")
        self.assertEqual(log, "No [what you typed], [what you typed] or [what you typed].")
        own = f"Report it at {ui.ISSUES}."
        self.assertEqual(self.said(own, "draft", "nothing"), (own, own))

    def test_the_options_for_every_command_are_there_too(self) -> None:
        self.ends("--no-color", "run", "-nq")
        self.assertIn("run started with --no-color, --dry-run, --quiet.", self.log("pipeline.log")[0])

    def test_the_options_are_there_by_their_long_names(self) -> None:
        for typed, given in (
            (["run", "-nq"], "--dry-run, --quiet"),
            (["run", "--limit=10", "--no-disc"], "--limit, --no-discover"),
            (["run", "--fro", "x", "--dry-run", "--dry-run"], "--from, --dry-run"),
            (["add", "--", "--draft"], ""),
            (["add", "--nothing", "-d"], "--draft"),
        ):
            with self.subTest(typed):
                self.assertEqual(", ".join(logs.options_in(typed[0], typed[1:])), given or "")

    def test_a_link_goes_and_one_to_where_you_put_it_right_stays(self) -> None:
        self.assertEqual(
            logs.clean(f"See https://a.example/b?c=d, then {ui.ISSUES} or https://claude.ai/settings/usage.", []),
            f"See [link], then {ui.ISSUES} or https://claude.ai/settings/usage.",
        )

    def test_the_value_of_a_setting_is_named_by_the_setting(self) -> None:
        home = Path.home()
        config = saved_files.STATE / "config.toml"
        os.environ["ROLECRAWL_CONFIG"] = str(config)
        files.write_text(config, 'vault = "~/My Notes"\napplicant_name = "Alex Doe"\nlocale = "en"\n')
        said = f"{home / 'My Notes' / 'Rolecrawl' / 'Acme'} and {ui.short(home / 'My Notes')} are not there, Alex Doe."
        self.assertEqual(
            logs.clean(said, [], logs.yours()),
            f"[vault]{os.sep}Rolecrawl{os.sep}Acme and [vault] are not there, [applicant_name].",
        )

    # What somebody could write for each kind of setting that holds words of their own. A new kind needs a line here.
    WRITTEN: ClassVar[dict[str, Any]] = {
        "text": "Zebra Kwame",
        "distance": "17 zebra miles",
        "path": "~/Zebra/of Kwame.md",
        "list": ["Zebra Kwame", "~/Zebra/how Kwame writes.md"],
        "words": ["zebra kwame", "re:zebra|kwame"],
        "places": [{"company": "Zebra Kwame", "url": "https://zebra.example/kwame", "why": "a zebra"}],
        "rules": [{"pattern": "zebra+", "message": "says Zebra Kwame"}],
        "money": {"ZBR": 1.25},
    }

    def written(self, value: Any) -> list[str]:
        """Each text in a value, with the ways a message can name one that is a path."""
        if isinstance(value, str):
            path = Path(value).expanduser()
            ways = (path, path.parent) if path.is_absolute() else ()
            return [value, *(shown for way in ways for shown in (str(way), ui.short(way)))]
        if isinstance(value, dict):
            return [text for name, each in value.items() for text in self.written(name if each == 1.25 else each)]
        return [text for each in value for text in self.written(each)]

    def test_no_text_of_any_setting_is_in_an_end(self) -> None:
        for name, setting in settings.SETTINGS.items():
            if setting.kind in logs.NO_TEXT or setting.choices:
                continue
            with (
                self.subTest(name),
                mock.patch.object(files, "read_toml", return_value={name: self.WRITTEN[setting.kind]}),
            ):
                for text in self.written(self.WRITTEN[setting.kind]):
                    said = logs.clean(f"{name} names {text}, which is not there.", [], logs.yours())
                    self.assertNotRegex(said, "(?i)zebra|kwame|ZBR")
                    self.assertTrue(said.startswith(f"{name} names [") and said.endswith(", which is not there."), said)

    def test_a_kind_without_words_of_yours_holds_numbers_or_words_that_rolecrawl_chose(self) -> None:
        kinds = {setting.kind for setting in settings.SETTINGS.values()}
        self.assertEqual(kinds - logs.NO_TEXT - self.WRITTEN.keys(), set())
        self.assertEqual(logs.NO_TEXT & self.WRITTEN.keys(), set())

    def test_a_setting_that_is_not_known_and_a_list_of_yours_with_a_mistake_hide_as_much(self) -> None:
        with mock.patch.object(files, "read_toml", return_value={"roles_folder": "Zebra/Rolls", "vault": "/Zebra"}):
            self.assertNotIn("Zebra", logs.clean("'Zebra/Rolls' in /Zebra is not there.", [], logs.yours()))
            with mock.patch.dict(sys.modules, {"rolecrawl.settings": None}):  # it could not be loaded
                self.assertNotIn("Zebra", logs.clean("'Zebra/Rolls' in /Zebra is not there.", [], logs.yours()))

    @staticmethod
    def reasons() -> dict[str, str]:
        """The words that a person reads for each fault of each AI, on this computer and in the container."""
        question, found = ai.Ask(rules="", prompt="", model="a-model"), {}
        with mock.patch.object(llm, "config", return_value=CFG):
            for row in ai.PROVIDERS.values():
                for fault in ai.Fault:
                    for place in (contextlib.nullcontext, in_the_container):
                        with place():
                            stop = llm.explained(row, ai.Failed(fault, "Do this first."), question)
                        found[f"{row.name} {fault.name} {place.__name__}"] = str(stop)
        return found

    def test_no_page_of_an_ai_is_taken_out_of_what_it_says(self) -> None:
        reasons = self.reasons()
        for name, words in reasons.items():
            with self.subTest(name):
                self.assertEqual(logs.clean(words, []), words)
        self.assertGreater(sum("://" in words for words in reasons.values()), 50)  # or this tests nothing

    def test_the_name_of_an_ai_or_its_program_stays_whatever_your_settings_say(self) -> None:
        called = {name for row in ai.PROVIDERS.values() for name in (row.label, row.program_name) if name}
        self.assertLessEqual({"Claude", "Claude Code", "Codex"}, called)
        with mock.patch.object(files, "read_toml", return_value={"strengths": [*sorted(called), "Zebra"]}):
            hidden = logs.yours()
        for name, words in self.reasons().items():
            with self.subTest(name):
                self.assertEqual(logs.clean(f"{words} Zebra.", [], hidden), f"{words} [strengths].")

    def test_a_link_or_a_company_is_hidden_as_a_whole_word_only(self) -> None:
        self.assertEqual(self.said("Acme is no Acmeology.", "draft", "Acme")[0], "[what you typed] is no Acmeology.")
        self.assertEqual(self.said("10 of 12 - so far", "check", "10", "--", "-")[0], "10 of 12 - so far")


class ARealProgram(unittest.TestCase):
    """rolecrawl in a home of its own, as a terminal, a scheduler or the watcher starts it."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.logs = self.home / "state" / "rolecrawl" / "logs"
        self.config = self.home / "config.toml"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")} | {
            "PYTHONPATH": str(SRC),
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "LOCALAPPDATA": str(self.home / "state"),
            "APPDATA": str(self.home / "config"),
            "ROLECRAWL_CONFIG": str(self.config),
            "ROLECRAWL_HOME": str(self.home / "config" / "rolecrawl"),
            **{f"XDG_{k}_HOME": str(self.home / k.lower()) for k in ("CONFIG", "DATA", "STATE", "CACHE")},
        }

    def start(self, *typed: str, log: str = "") -> subprocess.CompletedProcess[str]:
        """Run a command, with both of its streams appended to this log when one is named, as a scheduler does it."""
        command = [sys.executable, "-m", "rolecrawl", *typed]
        if not log:
            return subprocess.run(
                command,
                env=self.env,
                capture_output=True,
                timeout=120,
                check=False,
                encoding="utf-8",
                errors="replace",
            )
        self.logs.mkdir(parents=True, exist_ok=True)
        with (self.logs / log).open("ab") as out:
            return subprocess.run(
                command,
                env=self.env,
                stdout=out,
                stderr=out,
                timeout=120,
                check=False,
                encoding="utf-8",
                errors="replace",
            )

    def lines(self, log: str) -> list[str]:
        return (self.logs / log).read_text(encoding="utf-8").splitlines()

    def test_a_stop_is_in_the_log_once_however_the_command_was_started(self) -> None:
        for typed, log in ((["run"], "pipeline.log"), (["watch"], "watch.log"), (["tracker"], "commands.log")):
            for by_a_scheduler in (False, True):
                with self.subTest(typed, by_a_scheduler=by_a_scheduler):
                    (self.logs / log).unlink(missing_ok=True)
                    done = self.start(*typed, log=log if by_a_scheduler else "")
                    self.assertEqual(done.returncode, 1)
                    said = self.lines(log)
                    self.assertTrue(all(re.match(rf"{TIME} |    ", line) for line in said), said)
                    ends = [line for line in said if "stopped" in line]
                    self.assertEqual(len(ends), 1, said)
                    self.assertRegex(
                        ends[0], rf"^{TIME} ERROR rolecrawl: {typed[0]} stopped \(not-set-up\), exit code 1: "
                    )
                    self.assertEqual(sum("set up" in line and "stopped" not in line for line in said), 0, said)

    def test_a_mistake_in_the_settings_is_there_by_its_summary(self) -> None:
        files.write_text(self.config, 'vault = 3\napplicant_name = "Alex Doe"\nnothing_like_it = "secret"\n')
        for log in ("", "pipeline.log"):
            with self.subTest(log):
                self.start("run", log=log)
                end = self.lines("pipeline.log")[-1]
                self.assertIn("run stopped (settings), exit code 1: ", end)
                self.assertNotIn("secret", "\n".join(self.lines("pipeline.log")))
                self.assertNotIn("Alex", "\n".join(self.lines("pipeline.log")))

    def test_a_log_is_cut_before_a_run_that_stops_and_not_when_the_watcher_did_it(self) -> None:
        old = "2020-01-01 07:00:00,123 INFO rolecrawl.run: from long ago"
        files.write_text(self.config, "nothing_like_it = 3\n")
        kept = self.logs.parent / "last-failures.json"
        for by_the_watcher in (False, True):
            with self.subTest(by_the_watcher=by_the_watcher):
                self.logs.mkdir(parents=True, exist_ok=True)
                files.write_text(kept, '{"logs_kept_since": "2020-01-01"}')
                files.write_text(self.logs / "pipeline.log", f"{old}\n")
                self.env |= {logs.CUT: "pipeline.log"} if by_the_watcher else {}
                self.start("run", log="pipeline.log")
                said = self.lines("pipeline.log")
                self.assertEqual(old in said, by_the_watcher)
                self.assertIn("run stopped (settings), exit code 1: ", said[-1])

    def test_debug_shows_what_a_stop_is_called_and_a_plain_stop_stays_plain(self) -> None:
        for typed in (["--debug", "tracker"], ["tracker", "-g"]):
            with self.subTest(typed):
                said = self.start(*typed).stderr
                self.assertIn("debug: cause: not-set-up", said)
                self.assertNotIn("Traceback", said)
        self.assertNotIn("debug:", self.start("tracker").stderr)

    def test_a_command_that_only_looks_leaves_no_folder(self) -> None:
        self.start("status")
        self.start("why", "Acme")
        self.assertFalse(self.logs.exists())


if __name__ == "__main__":
    unittest.main()
