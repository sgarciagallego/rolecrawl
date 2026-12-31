"""Tests for log_lines.py: each entry once, with its time, also on a full disk, and what --debug shows of a program."""

from __future__ import annotations

import errno
import io
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import files, log_lines, saved_files

from .support import posix_only

SRC = Path(__file__).resolve().parent.parent / "src"
FULL = OSError(errno.ENOSPC, "No space left on device")
# A rolecrawl process logging one line, as a run or the watcher would: argv[1] is its log file.
LOGS_ONE_LINE = """
import logging, sys
from pathlib import Path
from rolecrawl import log_lines
log_lines.setup_logging(Path(sys.argv[1]))
logging.getLogger("rolecrawl.test").info("one line")
"""


class LogFiles(unittest.TestCase):
    """run and watch keep their own log files, never writing a line twice."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "logs" / "pipeline.log"
        self.env = os.environ | {"PYTHONPATH": str(SRC)}
        # Each test sets logging up from nothing, and puts back what was there.
        saved = logging.root.handlers[:]
        logging.root.handlers.clear()

        def restore() -> None:
            for handler in logging.root.handlers:
                handler.close()
            logging.root.handlers[:] = saved

        self.addCleanup(restore)

    def child(self, stderr: Any) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [sys.executable, "-c", LOGS_ONE_LINE, str(self.log)],
            env=self.env,
            stdout=subprocess.DEVNULL,
            stderr=stderr,
            timeout=60,
            check=True,
        )

    def test_under_systemd_stderr_already_is_the_log_so_each_line_is_written_once(self) -> None:
        # The shipped unit appends stderr to pipeline.log itself, as the cron line and the watcher's run do.
        unit = (files.SHIPPED / "systemd" / "rolecrawl.service").read_text(encoding="utf-8")
        self.assertIn("StandardError=append:%h/.local/state/rolecrawl/logs/pipeline.log", unit)
        self.log.parent.mkdir()
        for _ in range(2):  # the second run finds the file there, as every run after the first does
            with self.log.open("ab") as appended:  # what systemd's append: and a shell's 2>> give the process
                self.child(appended)
        lines = self.log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2, lines)
        self.assertTrue(all(line.endswith("INFO rolecrawl.test: one line") for line in lines), lines)

    def test_a_run_started_at_a_terminal_writes_its_log_file_too(self) -> None:
        shown = self.child(subprocess.PIPE).stderr.decode()
        self.assertIn("one line", shown)
        self.assertRegex(
            self.log.read_text(encoding="utf-8"),
            r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d[+-]\d\d:\d\d INFO rolecrawl.test: one line\n$",
        )

    def test_with_no_stderr_at_all_the_log_file_is_still_written(self) -> None:
        with mock.patch.object(sys, "stderr", None):
            self.assertFalse(log_lines.same_file(sys.stderr, self.log))
        with Path(os.devnull).open("w", encoding="utf-8") as nowhere, mock.patch.object(sys, "stderr", nowhere):
            log_lines.setup_logging(self.log)
            logging.getLogger("rolecrawl.test").info("one line")
        self.assertIn("one line", self.log.read_text(encoding="utf-8"))

    def test_without_a_log_file_only_stderr_is_written(self) -> None:
        with mock.patch.object(sys, "stderr", io.StringIO()):
            log_lines.setup_logging()
        self.assertEqual([type(h) for h in logging.root.handlers], [logging.StreamHandler])

    def test_run_keeps_pipeline_log_and_the_watcher_watch_log(self) -> None:
        from rolecrawl import run, watch

        for module, name in ((run, "pipeline.log"), (watch, "watch.log")):
            with self.subTest(name), mock.patch.object(module, "setup_logging", side_effect=SystemExit) as logs:
                with mock.patch("sys.argv", [name]), self.assertRaises(SystemExit):
                    run.run(run.options()) if module is run else module.main()
                logs.assert_called_once_with(saved_files.LOGS / name)

    def test_a_log_that_cannot_be_opened_stops_nothing_and_is_said_once(self) -> None:
        for refused in (PermissionError(errno.EACCES, "Permission denied"), OSError(errno.EROFS, "Read-only")):
            logging.root.handlers.clear()
            with self.subTest(refused), mock.patch.object(files, "make_dir", side_effect=refused):
                with mock.patch.object(sys, "stderr", io.StringIO()) as shown:
                    log_lines.setup_logging(self.log)
                    logging.getLogger("rolecrawl.test").info("one line")
                said = shown.getvalue()
                self.assertEqual(said.count("cannot be written"), 1, said)
                self.assertIn(f"pipeline.log cannot be written: {refused.strerror}", said)
                self.assertEqual(said.count("one line"), 1, said)


class Entries(unittest.TestCase):
    """Every entry has its time with the offset, and no later line of it can pass for an entry."""

    AT = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d[+-]\d\d:\d\d"

    def test_each_line_after_the_first_is_set_in(self) -> None:
        for end in ("\n", "\r\n", "\r", "\u2028", "\x0b"):
            with self.subTest(repr(end)):
                quoted = "2026-12-29 18:00:03+00:00 ERROR rolecrawl: not an entry"
                first, second, *more = log_lines.entry(f"what it says{end}{quoted}{end}").split("\n")
                self.assertRegex(first, rf"^{self.AT} INFO rolecrawl: what it says$")
                self.assertEqual((second, more), (f"    {quoted}", [""]))

    def printed(self, *print_it: str) -> list[str]:
        """The entries of a log that stdout and stderr both go to, once these lines of code have run."""
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "commands.log"
            code = [
                "import sys, threading",
                "from pathlib import Path",
                "from rolecrawl import log_lines, ui",
                "log_lines.date_streams(Path(sys.argv[1]))",
                *print_it,
            ]
            with log.open("ab") as appended:
                subprocess.run(
                    [sys.executable, "-c", "\n".join(code), str(log)],
                    env=os.environ | {"PYTHONPATH": str(SRC), "PYTHONIOENCODING": "ascii"},
                    stdout=appended,
                    stderr=appended,
                    timeout=60,
                    check=True,
                )
            return log.read_text(encoding="utf-8").splitlines()

    def test_what_is_printed_in_a_log_is_an_entry_with_the_level_of_its_label(self) -> None:
        said = self.printed(
            'ui.say("reading"); ui.warn("two sources down"); ui.error("The café\\nis shut."); ui.out("a result")',
            'print(file=sys.stderr); print("a", "b", sep="", end="\\n\\n")',
            'ui.fail("Tracker views"); ui.ok("Python 3.15"); ui.note("No alerts"); print("Error:")',
        )
        says = ["INFO rolecrawl: reading", "WARNING rolecrawl: two sources down", "ERROR rolecrawl: The café"]
        for line, says_so in zip(said, says, strict=False):
            self.assertRegex(line, rf"^{self.AT} {says_so}$")
        self.assertEqual(said[3], "    is shut.")
        self.assertRegex(said[4], "INFO rolecrawl: a result$")
        self.assertRegex(said[5], "INFO rolecrawl: ab$")
        # A level says neither that something failed nor that it is fine, so the word stays
        self.assertRegex(said[6], "ERROR rolecrawl: Failed: Tracker views$")
        self.assertRegex(said[7], "INFO rolecrawl: Ok: Python 3.15$")
        self.assertRegex(said[8], "INFO rolecrawl: Note: No alerts$")
        self.assertRegex(said[9], "INFO rolecrawl: Error:$")  # alone, it says nothing of a stop
        self.assertEqual(len(said), 10)

    def test_an_error_that_the_work_goes_on_after_is_a_warning_on_the_screen_and_an_error_in_the_file(self) -> None:
        class Terminal(io.StringIO):
            encoding = "utf-8"

            def isatty(self) -> bool:
                return True

        root = logging.getLogger()
        before = root.level, root.handlers[:]
        env = {k: v for k, v in os.environ.items() if k not in ("TERM", "NO_COLOR", "FORCE_COLOR", "ROLECRAWL_QUIET")}
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(sys, "stderr", Terminal()) as screen,
        ):
            log = Path(tmp) / "pipeline.log"
            try:
                root.handlers.clear()
                log_lines.setup_logging(log)
                logging.getLogger("rolecrawl.review").error("Acme could not be reviewed")
                logging.getLogger("rolecrawl.collect").warning("two sources down")
            finally:
                for handler in root.handlers:
                    handler.close()
                root.setLevel(before[0])
                root.handlers[:] = before[1]
            kept = log.read_text(encoding="utf-8").splitlines()
        word = "\033[33;1mWarning:\033[0m"
        self.assertEqual(screen.getvalue(), f"{word} Acme could not be reviewed.\n{word} Two sources down.\n")
        self.assertRegex(kept[0], rf"^{self.AT} ERROR rolecrawl\.review: Acme could not be reviewed$")
        self.assertRegex(kept[1], rf"^{self.AT} WARNING rolecrawl\.collect: two sources down$")

    def test_two_threads_never_mix_in_one_entry(self) -> None:
        said = self.printed(
            "many = [threading.Thread(target=lambda n=n: [print('thread', n) for _ in range(200)]) for n in range(4)]",
            "[t.start() for t in many]; [t.join() for t in many]",
        )
        self.assertEqual(len(said), 800)
        for line in said:
            self.assertRegex(line, rf"^{self.AT} INFO rolecrawl: thread \d$")

    def test_a_stream_that_goes_elsewhere_is_left_as_it_is(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile("w", encoding="utf-8") as other:
            log = Path(tmp) / "commands.log"
            log.touch()
            with mock.patch.object(sys, "stderr", other), mock.patch.object(sys, "stdout", None):
                log_lines.date_streams(log)
                self.assertIs(sys.stderr, other)


LABEL = "\033[1mWarning:\033[0m"  # bold, without colour


class TwoTexts(unittest.TestCase):
    """A person at a terminal reads a plain sentence, and the log keeps the fuller line with its counts and reasons."""

    def both(self, write: Callable[[logging.Logger], None], *, terminal: bool = True) -> tuple[str, str]:
        """What stderr and the log file get of the lines that `write` logs."""

        class Stream(io.StringIO):
            encoding = "utf-8"

            def isatty(self) -> bool:
                return terminal

        root = logging.getLogger()
        before = root.level, root.handlers[:]
        env = {k: v for k, v in os.environ.items() if k not in ("FORCE_COLOR", "ROLECRAWL_QUIET")}
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.dict(os.environ, env | {"NO_COLOR": "1", "TERM": "xterm", "COLUMNS": "300"}, clear=True),
            mock.patch.object(sys, "stderr", Stream()) as screen,
        ):
            log = Path(tmp) / "pipeline.log"
            try:
                root.handlers.clear()
                log_lines.setup_logging(log)
                write(logging.getLogger("rolecrawl.run"))
            finally:
                for handler in root.handlers:
                    handler.close()
                root.setLevel(before[0])
                root.handlers[:] = before[1]
            return screen.getvalue(), log.read_text(encoding="utf-8")

    @staticmethod
    def write(log: logging.Logger) -> None:
        says = log_lines.on_screen("Added 4 roles to your board, in 4 minutes.")
        log.info("added %d roles in %.0fs", 4, 251, extra=says)
        log.warning("acme was not read: %s", "HTTP 503", extra=log_lines.LOG_ALONE)
        log.info("the vault is back")

    def test_a_line_can_say_one_thing_on_the_screen_and_more_in_the_log(self) -> None:
        screen, kept = self.both(self.write)
        self.assertEqual(screen, "Added 4 roles to your board, in 4 minutes.\nThe vault is back.\n")
        for line in ("added 4 roles in 251s", "acme was not read: HTTP 503", "the vault is back"):
            self.assertRegex(kept, rf"(?m)^{Entries.AT} [A-Z]+ rolecrawl\.run: {line}$")
        self.assertNotIn("4 minutes", kept)

    def test_off_a_terminal_stderr_stays_a_log(self) -> None:
        screen, kept = self.both(self.write, terminal=False)
        self.assertEqual(screen, kept)
        self.assertIn("added 4 roles in 251s", screen)

    def test_a_line_that_begins_with_a_name_keeps_its_letters(self) -> None:
        screen, _ = self.both(lambda log: log.info("%s is ready to apply", "eBay, Engineer"))
        self.assertEqual(screen, "eBay, Engineer is ready to apply.\n")

    def test_an_error_of_the_system_is_said_without_its_number_and_path(self) -> None:
        full = OSError(errno.ENOSPC, "No space left on device", "/home/robin/Notes/Status.md")
        screen, kept = self.both(lambda log: log.warning("Status.md could not be written: %s", full))
        self.assertEqual(screen, f"{LABEL} Status.md could not be written: No space left on device.\n")
        self.assertIn("[Errno 28] No space left on device: '/home/robin/Notes/Status.md'", kept)

    def test_a_site_is_named_on_the_screen_when_it_is_asked_alone_and_not_among_many(self) -> None:
        def refused(log: logging.Logger) -> None:
            log.warning("Refused to connect to %s", "acme.example", extra=log_lines.of_one_site())

        def among_many(log: logging.Logger) -> None:
            with log_lines.many_sites(), log_lines.many_sites():
                refused(log)

        self.assertEqual(self.both(refused)[0], f"{LABEL} Refused to connect to acme.example.\n")
        screen, kept = self.both(among_many)
        self.assertEqual(screen, "")
        self.assertIn("WARNING rolecrawl.run: Refused to connect to acme.example", kept)
        self.assertEqual(log_lines.of_one_site(), {})  # once the many are done


class ProgramsShown(unittest.TestCase):
    """--debug shows the name of each program and how it ended, and never what it was given."""

    def shown(self, *code: str) -> list[str]:
        begin = ["import subprocess, sys", "from rolecrawl import log_lines", "log_lines.show_programs()"]
        done = subprocess.run(
            [sys.executable, "-c", "\n".join([*begin, *code])],
            env=os.environ | {"PYTHONPATH": str(SRC), "ROLECRAWL_DEBUG": "1"},
            capture_output=True,
            timeout=60,
            check=False,
            encoding="utf-8",
            errors="replace",
        )
        return done.stderr.splitlines()

    def test_each_way_to_start_one_shows_its_start_and_its_end_once(self) -> None:
        python = Path(sys.executable).name
        ways = {
            "subprocess.run([sys.executable, '-c', 'exit(3)', 'secret'])": "ended with exit code 3",
            "subprocess.run([sys.executable, '-c', '', 'secret'], capture_output=True, check=True)": "ended with exit code 0",
            "p = subprocess.Popen([sys.executable, '-c', '', 'secret']); p.wait(); p.poll(); p.wait()": "ended with exit code 0",
            "subprocess.check_output([sys.executable, '-c', '', 'secret'])": "ended with exit code 0",
        }
        for way, ended in ways.items():
            with self.subTest(way):
                self.assertEqual(self.shown(way), [f"debug: {python} started", f"debug: {python} {ended}"])

    def test_one_that_is_not_there_is_shown_too(self) -> None:
        for more in ("", ", cwd='/'"):  # in a folder of its own it is found missing only by the process that becomes it
            with self.subTest(more):
                said = self.shown(f"try: subprocess.run(['/no/such/thing', 'secret']{more})", "except OSError: pass")
                self.assertEqual(said[0], "debug: thing started")
                self.assertRegex(said[1], "^debug: thing could not be started: ")
                self.assertEqual(len(said), 2)

    @posix_only("Windows has no signals")
    def test_one_that_was_stopped_says_by_what(self) -> None:
        said = self.shown(
            "p = subprocess.Popen([sys.executable, '-c', 'input()'], stdin=-1); p.kill(); p.communicate()"
        )
        self.assertRegex(said[-1], "was stopped by signal 9$")

    def test_the_name_of_a_program_holds_no_folder_and_no_argument(self) -> None:
        names = {
            ("/home/someone/bin/claude", "-p", "secret"): "claude",
            ("/usr/bin/python3", "-m", "rolecrawl", "run", "--from", "secret"): "rolecrawl run",
            ("python3",): "python3",
            (): "",
        }
        for typed, name in names.items():
            with self.subTest(typed):
                self.assertEqual(log_lines.program_name(typed), name)
        self.assertEqual(log_lines.program_name("sh -c secret"), "sh")
        self.assertEqual(log_lines.program_name(Path("/bin/claude")), "claude")


class ALogOnAFullDisk(unittest.TestCase):
    def logged(self, error: OSError) -> str:
        """What reaches the screen when a line cannot be written to the log for this reason."""
        shown = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            to_file = log_lines.LogFile(Path(tmp) / "pipeline.log", encoding="utf-8")
            self.addCleanup(to_file.close)
            with mock.patch.object(to_file, "flush", side_effect=error), mock.patch.object(sys, "stderr", shown):
                to_file.handle(logging.LogRecord("x", logging.INFO, "x.py", 1, "a line", None, None))
            to_file.close()
        return shown.getvalue()

    def test_a_full_disk_shows_no_traceback_for_each_line(self) -> None:
        self.assertEqual(self.logged(FULL), "")

    def test_what_could_not_be_done_is_said_with_the_reason_in_a_line(self) -> None:
        for formatter in (log_lines.LOG_FORMAT, log_lines.TerminalFormatter()):
            for error, says in ((FULL, "The disk is full."), (ValueError("no"), "Traceback")):
                with self.subTest(type(formatter).__name__, error=error):
                    try:
                        raise error
                    except Exception:  # noqa: BLE001 - the two above
                        record = logging.LogRecord("x", logging.ERROR, "x.py", 1, "not told", None, sys.exc_info())
                    said = formatter.format(record)
                    indent = "" if isinstance(formatter, log_lines.TerminalFormatter) else log_lines.INDENT
                    on_screen = isinstance(formatter, log_lines.TerminalFormatter)
                    self.assertIn(f"{'Not told.' if on_screen else 'not told'}\n{indent}{says}", said)
                    self.assertEqual("Traceback" in said, says == "Traceback")

    def test_any_other_error_is_shown_as_python_shows_it(self) -> None:
        self.assertIn("Traceback", self.logged(OSError(errno.EIO, "broken")))


if __name__ == "__main__":
    unittest.main()
