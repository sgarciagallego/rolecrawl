"""Tests for ui.py and cli.py: terminal output, prompts and how commands stop."""

from __future__ import annotations

import argparse
import contextlib
import errno
import io
import os
import re
import sys
import tempfile
import unittest
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar
from unittest import mock

from rolecrawl import bugs, files, logs, names, saved_files, ui

from .support import AI_LOG, stop_said, windows_only
from .test_documentation import command_parsers


class TerminalOutput(unittest.TestCase):
    """Styling follows clig.dev, NO_COLOR and FORCE_COLOR: plain text wherever a person isn't watching."""

    class Tty(io.StringIO):
        encoding = "utf-8"

        def isatty(self) -> bool:
            return True

    def env(self, **values: str) -> Any:
        clean = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "TERM")}
        return mock.patch.dict(os.environ, clean | values, clear=True)

    def test_piped_output_is_never_styled(self) -> None:
        from rolecrawl import ui

        with self.env():
            self.assertEqual(ui.paint("x", ui.BOLD, ui.RED, stream=io.StringIO()), "x")

    def test_a_terminal_gets_bold_and_colour(self) -> None:
        from rolecrawl import ui

        with self.env():
            self.assertEqual(ui.paint("x", ui.BOLD, ui.RED, stream=self.Tty()), "\033[1;31mx\033[0m")

    def test_no_color_drops_colour_but_keeps_bold(self) -> None:
        from rolecrawl import ui

        with self.env(NO_COLOR="1"):
            self.assertEqual(ui.paint("x", ui.BOLD, ui.RED, stream=self.Tty()), "\033[1mx\033[0m")
            self.assertEqual(ui.paint("x", ui.RED, stream=self.Tty()), "x")

    def test_term_dumb_turns_styling_off_and_force_color_on(self) -> None:
        from rolecrawl import ui

        with self.env(TERM="dumb"):
            self.assertFalse(ui.styled(self.Tty()))
        with self.env(FORCE_COLOR="1"):
            self.assertTrue(ui.coloured(io.StringIO()))
        with self.env(FORCE_COLOR="1", NO_COLOR="1"):  # NO_COLOR wins, as in Python itself
            self.assertFalse(ui.styled(io.StringIO()))

    def test_no_color_flag_works_anywhere_on_the_line(self) -> None:
        from rolecrawl import cli

        with self.env(), contextlib.redirect_stdout(io.StringIO()) as out:
            cli.main(["--help", "--no-color"])
            self.assertEqual(os.environ.get("NO_COLOR"), "1")
        self.assertIn("usage:", out.getvalue())

    def test_symbols_fall_back_to_words_where_they_cannot_be_shown(self) -> None:
        from rolecrawl import ui

        ascii_out = io.TextIOWrapper(io.BytesIO(), encoding="ascii")
        self.assertEqual(ui.symbol("✓", "ok", ascii_out), "ok")
        self.assertEqual(ui.symbol("✓", "ok", self.Tty()), "✓")

    def test_prompts_show_the_default_and_take_it_on_enter(self) -> None:
        from rolecrawl import ui

        with (
            self.env(TERM="dumb"),
            mock.patch("builtins.input", return_value="") as typed,
            mock.patch.object(ui, "interactive", return_value=True),
            mock.patch("sys.stdout", self.Tty()),  # at a terminal, readline shows the question
        ):
            self.assertEqual(ui.ask("Which days", "daily"), "daily")
            self.assertEqual(typed.call_args.args[0], "? Which days [daily] ")
            self.assertTrue(ui.confirm("Go on?", default=True))
            self.assertEqual(typed.call_args.args[0], "? Go on? [Y/n] ")
            ui.ask("Where you live", note="optional")
            self.assertEqual(typed.call_args.args[0], "? Where you live (optional) ")

    def test_a_yes_or_no_question_takes_only_a_yes_or_a_no(self) -> None:
        from rolecrawl import ui

        for typed, default, answer in (
            (["y"], False, True),
            (["OK"], False, True),
            (["Yes."], False, True),
            (["nope"], True, False),
            ([""], True, True),
            (["yolo", "maybe", "n"], True, False),  # neither is a yes for its first letter, nor a no for want of one
            (["later", ""], False, False),
            (["...", "no!"], True, False),  # not Enter, though nothing is left of it without its marks
        ):
            with (
                self.subTest(typed),
                mock.patch("rolecrawl.ui._prompt", side_effect=typed) as asked,
                contextlib.redirect_stderr(io.StringIO()) as said,
            ):
                self.assertEqual(ui.confirm("Go on?", default), answer)
                self.assertEqual(asked.call_count, len(typed))
                self.assertEqual(said.getvalue().count("Type y for yes or n for no."), len(typed) - 1)

    def test_paths_under_home_are_shown_with_a_tilde(self) -> None:
        from rolecrawl import ui

        self.assertEqual(ui.short(Path.home() / "Career" / "Evidence.md"), str(Path("~", "Career", "Evidence.md")))
        self.assertEqual(ui.short("/etc/hosts"), "/etc/hosts")

    def test_commands_name_the_clone_launcher_and_the_installed_command_apart(self) -> None:
        from rolecrawl import cli

        for platform in ("linux", "darwin"):  # Windows names a clone as python rolecrawl (CommandName)
            for argv0, said in [
                (str(files.ROOT / "rolecrawl"), "./rolecrawl"),
                ("/home/me/.local/bin/rolecrawl", "rolecrawl"),
                ("-m", "./rolecrawl"),  # python3 -m rolecrawl, from a clone
            ]:
                with (
                    self.subTest(platform=platform, argv0=argv0),
                    mock.patch("sys.platform", platform),
                    mock.patch("sys.argv", [argv0]),
                ):
                    self.assertEqual(cli.program(), said)

    def test_version_prints_the_name_and_the_version_in_pyproject(self) -> None:
        from rolecrawl import cli

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["--version"])
        project = files.read_toml(files.ROOT / "pyproject.toml")["project"]
        self.assertEqual(out.getvalue(), f"rolecrawl {project['version']}\n")

    def test_ctrl_c_or_ctrl_d_at_a_prompt_stops_without_a_traceback(self) -> None:
        from rolecrawl import cli

        for stop_key in (KeyboardInterrupt, EOFError):
            err = io.StringIO()
            with (
                self.subTest(stop_key.__name__),
                mock.patch.object(cli, "run", side_effect=stop_key),
                contextlib.redirect_stderr(err),
                self.assertRaises(SystemExit) as stop,
            ):
                cli.main(["init"])
            self.assertEqual(stop.exception.code, 130)
            self.assertIn("Stopped.", err.getvalue())
            self.assertNotIn("Traceback", err.getvalue())

    def test_a_settings_error_quotes_your_value_only_at_a_terminal(self) -> None:
        from rolecrawl import cli, settings

        class Terminal(io.StringIO):
            def isatty(self) -> bool:
                return True

        def bad_settings(*_: object) -> None:
            settings.load({"country": "Narnia"})

        for err, quoted in ((io.StringIO(), False), (Terminal(), True)):
            with (
                self.subTest(terminal=quoted),
                mock.patch.object(cli, "run", side_effect=bad_settings),
                contextlib.redirect_stderr(err),
                self.assertRaises(SystemExit),
            ):
                cli.main(["run"])
            self.assertIn("country", err.getvalue())
            self.assertEqual("Narnia" in err.getvalue(), quoted)

    def test_setup_without_a_terminal_says_how_to_take_the_defaults(self) -> None:
        from rolecrawl import cli

        err = io.StringIO()
        with (
            mock.patch("sys.stdin.isatty", return_value=False),
            contextlib.redirect_stderr(err),
            self.assertRaises(SystemExit) as stop,
        ):
            cli.main(["init"])
        self.assertEqual(stop.exception.code, 1)
        self.assertIn("--defaults", err.getvalue())


class Labels(unittest.TestCase):
    """A line that has a status begins with a word for it (decision 0094)."""

    COLOURS: ClassVar[dict[str, str]] = {
        **{"Error:": "31", "Failed:": "31", "Warning:": "33"},
        **{"Ok:": "32", "Note:": "36", "Details:": "94"},
    }

    def told(self, **env: str) -> str:
        """A line with each label, as a terminal gets them."""
        from rolecrawl import ui

        clean = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "TERM")}
        with (
            mock.patch.dict(os.environ, clean | env, clear=True),
            contextlib.redirect_stderr(TerminalOutput.Tty()) as err,
        ):
            ui.ok("Python 3.15")
            ui.note("No alerts are set up")
            ui.warn("Nothing is watching the board.", "Start it.")
            ui.fail(f"Tracker views.{names.DETAILS}{AI_LOG}")
            ui.error("It is gone. Run it again.")
        return err.getvalue()

    def test_each_is_bold_and_has_its_colour_and_nothing_else_has_one(self) -> None:
        said = self.told()
        for word, colour in self.COLOURS.items():
            with self.subTest(word):
                self.assertRegex(said, rf"(?m)^\033\[{colour};1m{word}\033\[0m ")
        self.assertEqual(said.count("\033["), 2 * len(self.COLOURS))

    def test_no_command_colours_anything_itself(self) -> None:
        # The labels, the first setup's own screen, and the list of commands, which has the look of Python's help
        pages = {"ui.py", "colours.py", "pages.py", "heron.py", "cli.py"}
        colour = re.compile(r"\b(?:RED|GREEN|YELLOW|CYAN|BRIGHT_BLUE)\b")
        found = [
            f"{module.name}: {line.strip()}"
            for module in sorted((files.ROOT / "src" / "rolecrawl").glob("*.py"))
            if module.name not in pages
            for line in module.read_text(encoding="utf-8").splitlines()
            if colour.search(line)
        ]
        self.assertEqual(found, [], "only a label has a colour (decision 0094)")

    def test_without_colour_and_off_a_terminal_the_words_are_the_same(self) -> None:
        words = (
            "Ok: Python 3.15\nNote: No alerts are set up\nWarning: Nothing is watching the board. Start it.\n"
            f"Failed: Tracker views.\nDetails: {AI_LOG}\nError: It is gone.\nRun it again.\n"
        )
        for env in ({}, {"NO_COLOR": "1"}, {"TERM": "dumb"}):
            with self.subTest(env):
                said = self.told(**env)
                self.assertEqual(re.sub(r"\033\[[0-9;]*m", "", said), words)
                self.assertEqual("\033[1mOk:\033[0m" in said, "NO_COLOR" in env)

    def test_only_the_pages_of_the_first_setup_have_a_mark(self) -> None:
        marked = [f.name for f in files.SHIPPED.glob("*.py") if re.search("[✓✔✗✘]", f.read_text(encoding="utf-8"))]
        self.assertEqual(sorted(marked), ["pages.py", "screen.py"])

    def test_ok_is_for_a_check_and_no_command_says_it_of_what_it_did(self) -> None:
        checks = [f.name for f in files.SHIPPED.glob("*.py") if re.search(r"\bui\.ok\(", f.read_text(encoding="utf-8"))]
        self.assertEqual(sorted(checks), ["check_docs.py", "choose_ai.py", "doctor.py"])

    def test_details_in_a_title_is_no_label(self) -> None:
        logs = Path.home() / ".local" / "state" / "rolecrawl" / "logs"
        ours, title = "~/.local/state/rolecrawl/logs/ai-error.log".replace("/", os.sep), "Acme, Head of"
        with mock.patch.object(saved_files, "LOGS", logs):
            for forged in (
                *("Manager", "/etc/passwd", "~/logs/x", "~/logs/ai-error.log", "~nobody/ai-error.log", "ai-error.log"),
                *(f"~/.local/state/rolecrawl/logs/{name}" for name in ("pipeline.log", "x", "../ai-error.log")),
            ):
                text = f"There is no role called {title}{names.DETAILS}{forged}"
                with self.subTest(forged):
                    self.assertEqual(names.split_details(text), (text, ""))
                    self.assertEqual(names.split_details(f"{text}.{names.DETAILS}{ours}"), (f"{text}.", ours))

    def test_each_file_that_says_more_is_known_by_its_name(self) -> None:
        now = datetime(2026, 12, 31, 9, 5)
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(saved_files, "LOGS", Path(tmp)),
        ):
            for path in (saved_files.LOGS / logs.AI_ERRORS, bugs._free_name(now), bugs._free_name(now)):
                path.touch()
                with self.subTest(path.name):
                    shown = ui.short(path)
                    self.assertEqual(names.split_details(f"It broke.{names.DETAILS}{shown}"), ("It broke.", shown))
                    in_a_card = shown.replace("\\", "/")  # as a property of a note has it on Windows
                    self.assertEqual(names.split_details(f"It broke.{names.DETAILS}{in_a_card}")[1], in_a_card)

    def test_a_sentence_begins_with_a_capital_but_for_a_name_that_has_none(self) -> None:
        from rolecrawl import ui

        for text, says in {
            "no job board answers": "No job board answers.",
            "hands-on work.": "Hands-on work.",
            "rolecrawl is not set up": "rolecrawl is not set up.",
            "evidence_file names no file": "evidence_file names no file.",
            "config.toml cannot be read": "config.toml cannot be read.",
            "~/logs is full": "~/logs is full.",
            "eBay does not answer": "eBay does not answer.",
        }.items():
            with self.subTest(text):
                self.assertEqual(ui.sentence(text), says)

    def test_the_name_of_a_role_keeps_its_letters_at_the_start_of_an_error(self) -> None:
        for name in ("eBay, Designer - UK", "ustwo, Designer - UK", "trading212, Engineer"):
            with self.subTest(name), contextlib.redirect_stderr(io.StringIO()) as err:
                ui.error(f"{name} was moved. Start its draft again.")
                self.assertEqual(err.getvalue(), f"Error: {name} was moved.\nStart its draft again.\n")
                self.assertEqual(ui.ended(f"{name}: it is closed"), f"{name}: it is closed.")


class Counts(unittest.TestCase):
    def test_a_count_has_its_noun_and_one_is_singular(self) -> None:
        from rolecrawl import ui

        said = [ui.counted(n, "advert") for n in (0, 1, 2, 1200)]
        self.assertEqual(said, ["0 adverts", "1 advert", "2 adverts", "1,200 adverts"])


class Times(unittest.TestCase):
    def test_a_time_is_in_seconds_up_to_a_minute_and_then_in_whole_minutes(self) -> None:
        for seconds, says in (
            (1, "1 second"),
            (59.4, "59 seconds"),
            (59.6, "1 minute"),
            (89, "1 minute"),
            (90, "2 minutes"),
            (251, "4 minutes"),
            (4000, "67 minutes"),
        ):
            with self.subTest(seconds):
                self.assertEqual(ui.lasting(seconds), says)


class Streams(unittest.TestCase):
    """A command's result goes to stdout and everything else to stderr (clig.dev, The Basics)."""

    def capture(self, show: Any, **env: str) -> tuple[str, str]:
        out, err = io.StringIO(), io.StringIO()
        clean = {k: v for k, v in os.environ.items() if k not in ("ROLECRAWL_QUIET", "NO_COLOR", "FORCE_COLOR")}
        with (
            mock.patch.dict(os.environ, clean | env, clear=True),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            show()
        return out.getvalue(), err.getvalue()

    @staticmethod
    def every_kind() -> None:
        from rolecrawl import ui

        ui.heading("Tools")
        ui.say("A paragraph.")
        ui.ok("fine", "detail")
        ui.note("good to know")
        ui.warn("a look")
        ui.fail("broken", "fix it")
        ui.items(["an item"])
        ui.step(1, "a step")
        ui.pairs([("name", "value")])
        ui.hint("an aside")

    def test_messages_go_to_stderr_and_nothing_to_stdout(self) -> None:
        out, err = self.capture(self.every_kind)
        self.assertEqual(out, "")
        for text in (
            "Tools",
            "A paragraph.",
            "fine",
            "to know",
            "a look",
            "broken",
            "an item",
            "a step",
            "value",
            "an aside",
        ):
            self.assertIn(text, err)

    def test_a_result_goes_to_stdout_and_nothing_to_stderr(self) -> None:
        from rolecrawl import ui

        def result() -> None:
            with ui.result():
                self.every_kind()
            ui.out("/a/path")

        out, err = self.capture(result)
        self.assertEqual(err, "")
        self.assertIn("broken", out)
        self.assertTrue(out.endswith("/a/path\n"))

    def test_a_record_is_a_sentence_at_a_terminal_and_the_same_row_for_a_program(self) -> None:
        from rolecrawl import ui

        for stdout, quiet, sentence, shown in (
            (io.StringIO(), "", "Added Acme.", "added\t/a/path\n"),
            (io.StringIO(), "", "", "added\t/a/path\n"),
            (TerminalOutput.Tty(), "", "Added Acme.", "Added Acme.\n"),
            (TerminalOutput.Tty(), "1", "Added Acme.", "Added Acme.\n"),  # --quiet never hides a result
            (TerminalOutput.Tty(), "", "", ""),
        ):
            with (
                self.subTest(shown, quiet=quiet),
                mock.patch.dict(os.environ, {"ROLECRAWL_QUIET": quiet, "NO_COLOR": "1"}),
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(io.StringIO()) as err,
            ):
                ui.record("added\t/a/path", sentence)
                self.assertEqual((stdout.getvalue(), err.getvalue()), (shown, ""))

    def test_an_item_of_a_result_read_by_a_program_is_never_split_across_lines(self) -> None:
        from rolecrawl import ui

        path = "/" + "/".join(["a folder with spaces"] * 8) + "/Tracker.base"

        def show() -> None:
            with ui.result():
                ui.items([f"{path}: replaced by this version of rolecrawl."])
            ui.items([f"{path}: replaced by this version of rolecrawl."])  # a message, for a person: wrapped

        out, err = self.capture(show, NO_COLOR="1")
        self.assertEqual(out, f"{path}: replaced by this version of rolecrawl.\n")
        self.assertGreater(len(err.splitlines()), 1)

    def test_quiet_keeps_warnings_errors_and_results_only(self) -> None:
        from rolecrawl import ui

        def both() -> None:
            self.every_kind()
            with ui.result():
                ui.ok("the result")

        out, err = self.capture(both, ROLECRAWL_QUIET="1")
        self.assertEqual(out.splitlines(), ["Ok: the result"])
        self.assertIn("a look", err)
        self.assertIn("broken", err)
        for text in ("Tools", "A paragraph.", "fine", "good to know", "an item", "a step", "an aside"):
            self.assertNotIn(text, err)

    def test_styling_follows_the_stream_each_line_goes_to(self) -> None:
        from rolecrawl import ui

        out, err = TerminalOutput.Tty(), io.StringIO()  # stdout at a terminal, stderr redirected
        clean = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "TERM")}
        with (
            mock.patch.dict(os.environ, clean, clear=True),
            mock.patch("sys.stdout", out),
            mock.patch("sys.stderr", err),
        ):
            ui.ok("message")
            with ui.result():
                ui.ok("result")
        self.assertNotIn("\033[", err.getvalue())
        self.assertIn("\033[", out.getvalue())

    def test_a_prompt_goes_to_stderr_when_stdout_is_redirected(self) -> None:
        from rolecrawl import ui

        with (
            mock.patch.object(ui, "interactive", return_value=True),
            mock.patch("builtins.input", return_value="") as typed,
        ):
            out, err = self.capture(lambda: ui.ask("Which days", "daily", hint="Such as Mon."), NO_COLOR="1")
        self.assertEqual(out, "")
        self.assertIn("Such as Mon.", err)
        self.assertIn("? Which days [daily] ", err)
        self.assertEqual(typed.call_args.args, ())

    def test_a_question_with_no_terminal_stops_instead_of_waiting(self) -> None:
        from rolecrawl import ui

        with mock.patch("sys.stdin.isatty", return_value=False), self.assertRaises(SystemExit) as stop:
            ui.confirm("Move your data now?")
        self.assertIn("no terminal", str(stop.exception.code))

    def test_no_input_anywhere_on_the_line_turns_questions_off(self) -> None:
        from rolecrawl import cli, ui

        with (
            mock.patch.dict(os.environ, {}, clear=False),
            mock.patch.object(cli, "run") as run,
            mock.patch("sys.stdin.isatty", return_value=True),
        ):
            os.environ.pop("ROLECRAWL_NO_INPUT", None)
            os.environ.pop("ROLECRAWL_QUIET", None)
            cli.main(["init", "--no-input", "-q"])
            self.assertFalse(ui.interactive())
            self.assertTrue(ui.quiet())
        self.assertEqual(run.call_args.args[3], [])  # the global options aren't passed on to the command

    def test_a_terminal_log_line_has_a_label_but_no_time_or_level(self) -> None:
        import logging

        from rolecrawl import log_lines

        # The work goes on after an error in a log too, so only a stop begins with "Error:"
        for level, said in (
            (logging.INFO, "Two sources down."),
            (logging.WARNING, "Warning: Two sources down."),
            (logging.ERROR, "Warning: Two sources down."),
        ):
            line = logging.LogRecord("rolecrawl.run", level, "", 0, "two sources down", None, None)
            with self.subTest(level), mock.patch.dict(os.environ, {"NO_COLOR": "1", "TERM": "dumb"}):
                self.assertEqual(log_lines.TerminalFormatter().format(line), said)

    def test_rolecrawl_no_color_turns_colour_off_here_and_in_argparse_s_help(self) -> None:
        from rolecrawl import ui

        with mock.patch.dict(os.environ, {"ROLECRAWL_NO_COLOR": "1"}):
            self.assertEqual(ui.paint("x", ui.RED, stream=TerminalOutput.Tty()), "x")
            parser = ui.parser("Do a thing.")
            self.assertFalse(getattr(parser, "color", False))

    def test_quiet_logs_only_warnings_and_errors_on_stderr_and_every_line_to_the_log_file(self) -> None:
        import logging
        import tempfile

        from rolecrawl import log_lines

        root = logging.getLogger()
        before = root.level, root.handlers[:]
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "pipeline.log"
            try:
                root.handlers.clear()
                with mock.patch.dict(os.environ, {"ROLECRAWL_QUIET": "1"}), contextlib.redirect_stderr(err):
                    log_lines.setup_logging(log)
                    logging.getLogger("rolecrawl.run").info("collected 5 adverts")
                    logging.getLogger("rolecrawl.run").warning("two sources down")
                for handler in root.handlers:
                    handler.close()
            finally:
                root.setLevel(before[0])
                root.handlers[:] = before[1]
            kept = log.read_text(encoding="utf-8")
        self.assertNotIn("collected 5 adverts", err.getvalue())
        self.assertIn("two sources down", err.getvalue())
        self.assertIn("collected 5 adverts", kept)  # the log file is a record: -q never thins it

    def test_quiet_keeps_every_line_when_stderr_is_the_log_file_itself(self) -> None:
        import logging
        import tempfile

        from rolecrawl import log_lines

        root = logging.getLogger()
        before = root.level, root.handlers[:]
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "pipeline.log"
            with log.open("a", encoding="utf-8") as stderr:  # as the systemd unit and the cron line give it
                try:
                    root.handlers.clear()
                    with mock.patch.dict(os.environ, {"ROLECRAWL_QUIET": "1"}), mock.patch("sys.stderr", stderr):
                        log_lines.setup_logging(log)
                        logging.getLogger("rolecrawl.run").info("collected 5 adverts")
                    for handler in root.handlers:
                        handler.close()
                finally:
                    root.setLevel(before[0])
                    root.handlers[:] = before[1]
            kept = log.read_text(encoding="utf-8")
        self.assertEqual(kept.count("collected 5 adverts"), 1)  # kept, and once

    def test_wrapping_follows_a_redirected_stderr_not_the_terminal_on_stdout(self) -> None:
        from rolecrawl import ui

        clean = {k: v for k, v in os.environ.items() if k != "COLUMNS"}
        with (
            mock.patch.dict(os.environ, clean, clear=True),
            mock.patch("sys.stderr", io.StringIO()),
            mock.patch("shutil.get_terminal_size", side_effect=AssertionError("measured stdout's terminal")),
        ):
            self.assertEqual(ui.width(), ui.WIDTH)

    def test_text_is_as_wide_as_the_window_and_88_columns_where_there_is_none(self) -> None:
        from rolecrawl import ui

        text = "a few short words " * 30
        for window, setting, widest in ((60, "", 60), (200, "", 200), (0, "", 88), (0, "60", 60), (0, "200", 88)):
            stream = TerminalOutput.Tty() if window else io.StringIO()
            size = mock.Mock(return_value=os.terminal_size((window, 24)), side_effect=None if window else OSError)
            with (
                self.subTest(window=window, setting=setting),
                mock.patch.dict(os.environ, {"COLUMNS": setting}),
                mock.patch("sys.stderr", stream),
                mock.patch.object(stream, "fileno", return_value=2),
                mock.patch("os.get_terminal_size", size),
            ):
                self.assertEqual(ui.width(), widest)
                ui.say(text)
                self.assertGreater(max(map(len, stream.getvalue().splitlines())), widest - len("words "))
                self.assertLessEqual(max(map(len, stream.getvalue().splitlines())), widest)

    def test_a_terminal_that_reports_no_columns_wraps_as_if_it_were_none(self) -> None:
        from rolecrawl import ui

        for columns, setting, expected in ((0, None, ui.WIDTH), (0, "60", 60), (0, "0", ui.WIDTH), (40, "60", 40)):
            clean = {k: v for k, v in os.environ.items() if k != "COLUMNS"} | ({"COLUMNS": setting} if setting else {})
            with (
                self.subTest(columns=columns, setting=setting),
                mock.patch.dict(os.environ, clean, clear=True),
                mock.patch("sys.stderr", mock.Mock(fileno=lambda: 2, encoding="utf-8")) as err,
                mock.patch("os.get_terminal_size", return_value=os.terminal_size((columns, 24))),
            ):
                self.assertEqual(ui.width(), expected)
                ui.say("One line of text for a person.")
                self.assertTrue(err.write.called)


class InOnePiece(unittest.TestCase):
    """A link, a path, an option and a command in a known shape are never split, at any width a terminal may have."""

    WIDTHS = range(10, 121)
    LINK = "https://github.com/sgarciagallego/rolecrawl/blob/main/docs/deployment.md#pause-the-daily-runs"
    FOLDER = "/srv/my-vault/Job search - 2026/Roles/Acme - Front-end Engineer/Index.md"
    TWO_SPACES = "/srv/my vault/Old  notes/My CV\u202f2.html"  # and the narrow space macOS puts in a picture's name

    class Log(io.StringIO):
        encoding = "utf-8"

    class Tty(Log):
        def isatty(self) -> bool:
            return True

    def shown(self, width: int, show: Callable[[], object], terminal: bool = False) -> str:
        """What `show` writes to stderr when COLUMNS gives this width, and stderr is a terminal or a file."""
        with (
            mock.patch.dict(os.environ, {"COLUMNS": str(width), "NO_COLOR": "1", "TERM": "dumb"}),
            contextlib.redirect_stderr(self.Tty() if terminal else self.Log()) as err,
        ):
            show()
        return err.getvalue()

    def test_every_kind_of_wrapped_message_keeps_them_whole(self) -> None:
        from rolecrawl import ui

        whole = (
            self.LINK,
            ui.short(self.FOLDER),
            ui.short(self.TWO_SPACES),
            "./rolecrawl run --no-discover --limit 10",
            './rolecrawl draft "Acme Front-end"',
            "docker compose up -d",
            "docker compose run --rm rolecrawl run --no-discover --limit 10",
            "./rolecrawl add https://jobs.example.com/acme/1",
            "./rolecrawl restore 'Acme! Front-end Engineer'",
            '"/home/ada/My  tools/bin/python3" -m pip install --upgrade rolecrawl',
            "crontab -e",
            "--dry-run",
        )
        text = f"Some well-known words first, {', then '.join(whole)}, and a few more words to end it."
        kinds: dict[str, Callable[[], object]] = {
            "say": lambda: ui.say(text),
            "items": lambda: ui.items([text]),
            "step": lambda: ui.step(12, text),
            "hint": lambda: ui.hint(text),
            "ask": lambda: ui.ask("Which?", hint=text),
            "say_paste": lambda: ui.say_paste(text),
        }
        with (
            mock.patch.object(ui, "_prompt", return_value="x"),
            mock.patch("sys.stdin", mock.Mock(isatty=lambda: True)),
        ):
            for kind, show in kinds.items():
                for width in self.WIDTHS:
                    shown = self.shown(width, show)
                    for piece in whole:
                        with self.subTest(kind=kind, width=width, piece=piece):
                            self.assertIn(piece, shown)
                    with self.subTest(kind=kind, width=width):
                        self.assertIn(" ".join(text.split()), " ".join(shown.split()))  # nothing lost or added
                        self.assertNotRegex(shown, r"(?m)^[ \t]")

    def test_a_line_with_a_label_wraps_at_a_terminal_and_stays_whole_in_a_log(self) -> None:
        from rolecrawl import ui

        folders = (ui.short(self.FOLDER), ui.short(self.TWO_SPACES))
        whole = (self.LINK, *folders, "./rolecrawl run --no-discover --limit 10", "--dry-run")
        text = f"Some well-known words first, {', then '.join(whole)}, and a few more words to end it."
        detail = "a detail of some length, which says what to do about it"
        kinds: dict[str, tuple[str, Callable[[], object]]] = {
            "ok": (f"Ok: {text} {detail}", lambda: ui.ok(text, detail)),
            "fail": (f"Failed: {text} {detail}", lambda: ui.fail(text, detail)),
            "warn": (f"Warning: {text} {detail}", lambda: ui.warn(text, detail)),
            "note": (f"Note: {text} {detail}", lambda: ui.note(text, detail)),
            "error": (f"Error: {text}", lambda: ui.error(text)),
        }
        longest = max(map(len, whole))
        for kind, (one_line, show) in kinds.items():
            with self.subTest(kind=kind, where="a log"):
                self.assertEqual(self.shown(50, show).strip(), one_line)
            for width in self.WIDTHS:
                lines = self.shown(width, show, terminal=True).splitlines()
                with self.subTest(kind=kind, width=width):
                    self.assertEqual(" ".join(" ".join(lines).split()), " ".join(one_line.split()))
                    self.assertEqual([line for line in lines if line.startswith(" ")], [])
                    for line in lines:
                        self.assertTrue(len(line) <= width or len(line.split()) == 1 or len(line) <= longest + 6, line)
                    for piece in whole:
                        self.assertTrue(any(piece in line for line in lines), piece)

    def test_what_more_there_is_to_say_is_a_sentence_after_the_first(self) -> None:
        from rolecrawl import ui

        for first in ("The board is off", "The board is off."):
            with self.subTest(first):
                said = self.shown(80, lambda first=first: ui.warn(first, "Turn it on."))  # type: ignore[misc]
                self.assertEqual(said, "Warning: The board is off. Turn it on.\n")

    def test_the_file_that_says_more_has_a_line_and_a_label_of_its_own(self) -> None:
        from rolecrawl import ui

        text = f"It failed. Try again.{names.DETAILS}{AI_LOG}"
        for way, first in ((ui.fail, "Failed: "), (ui.warn, "Warning: "), (ui.say, "")):
            for terminal in (True, False):
                with self.subTest(way.__name__, terminal=terminal):
                    said = self.shown(80, lambda way=way: way(text), terminal=terminal)  # type: ignore[misc]
                    self.assertEqual(said, f"{first}It failed. Try again.\nDetails: {AI_LOG}\n")

    def test_a_list_has_no_bullet_and_a_blank_line_before_each_once_one_of_several_is_wrapped(self) -> None:
        from rolecrawl import ui

        paths = ["~/Notes/Tracker.base: replaced.", "~/Notes/types.json: yours kept."]
        rules = ["Its pay is under your salary_floor of 48,000 a year.", "It is closed to people where you live."]
        for width, texts, shown in (
            (60, paths, "\n".join(paths) + "\n"),
            (60, rules, "\n".join(rules) + "\n"),
            (
                40,
                rules,
                "\nIts pay is under your salary_floor of\n48,000 a year.\n\nIt is closed to people where you live.\n",
            ),
            (40, rules[:1], "Its pay is under your salary_floor of\n48,000 a year.\n"),
            (40, [], ""),
        ):
            with self.subTest(width=width, texts=texts):
                self.assertEqual(self.shown(width, lambda texts=texts: ui.items(texts), terminal=True), shown)  # type: ignore[misc]

    def test_in_a_result_that_nobody_watches_an_item_is_one_line_with_the_path_of_its_file(self) -> None:
        from rolecrawl import ui

        long = "add, today at 09:12: The AI's review of the advert failed, as Claude took too long to answer it."
        texts = [f"{long}{names.DETAILS}{AI_LOG}", "run, today at 07:04: No job board answers.\nCheck your network."]
        with contextlib.redirect_stdout(io.StringIO()) as out, ui.result():
            ui.items(texts)
        self.assertEqual(out.getvalue().splitlines(), [texts[0], texts[1].replace("\n", " ")])

    def test_a_name_and_what_is_said_of_it_have_a_colon_between_them(self) -> None:
        from rolecrawl import ui

        rows = [("Last run", "today at 07:04, 4 roles added"), ("AI", "Claude. 0 of 400 calls used today")]
        self.assertEqual(
            self.shown(30, lambda: ui.say_each(rows), terminal=True),
            "Last run: today at 07:04, 4\nroles added\nAI: Claude. 0 of 400 calls\nused today\n",
        )

    def test_an_error_of_several_lines_keeps_them_at_the_left_edge(self) -> None:
        from rolecrawl import ui

        text = "config.toml needs fixing:\n- run_days: a list of days, such as Monday and Tuesday\n  - vault: a folder"
        self.assertEqual(
            self.shown(40, lambda: ui.error(text), terminal=True),
            "Error: config.toml needs fixing:\n"
            "- run_days: a list of days, such as\n"
            "Monday and Tuesday\n"
            "- vault: a folder\n",
        )

    def test_a_word_that_would_pass_for_a_label_never_begins_a_wrapped_line(self) -> None:
        from rolecrawl import ui

        for width in self.WIDTHS:
            said = self.shown(width, lambda: ui.say("The log has these words, and a colon: Error: it broke. Ok: no."))
            with self.subTest(width=width):
                self.assertNotRegex(said, r"(?m)^(?:Error|Ok):")

    def test_a_line_of_a_run_wraps_to_the_window_and_cuts_no_path(self) -> None:
        import logging

        from rolecrawl import log_lines, ui

        path = ui.short(self.FOLDER)
        text = f"the review of Acme was saved in {path}, and the next one starts in a minute or two from now."
        line = logging.LogRecord("rolecrawl.run", logging.WARNING, "", 0, "%s", (text,), None)
        for width in self.WIDTHS:
            shown = self.shown(width, lambda: print(log_lines.TerminalFormatter().format(line), file=sys.stderr), True)
            with self.subTest(width=width):
                self.assertIn(path, shown)
                self.assertEqual(" ".join(shown.split()), f"Warning: {text}")
                rows = shown.splitlines()
                self.assertLessEqual(max(len(row) for row in rows if path not in row), width)
                self.assertEqual([row for row in rows if row.startswith(" ")], [])

    def test_a_wrapped_line_in_colour_loses_no_word_and_no_colour(self) -> None:
        from rolecrawl import ui

        with mock.patch.dict(os.environ, {"FORCE_COLOR": "1", "COLUMNS": "30"}):
            os.environ.pop("NO_COLOR", None)
            with contextlib.redirect_stderr(self.Tty()) as err:
                ui.warn(f"Run {ui.command('rolecrawl init')} before the next run of the day", "Then look at the board.")
        shown = err.getvalue()
        self.assertIn("\033[1mrolecrawl init\033[0m", shown)
        plain = re.sub(r"\x1b\[[0-9;]*m", "", shown)
        said = "Warning: Run rolecrawl init before the next run of the day. Then look at the board."
        self.assertEqual(" ".join(plain.split()), said)
        self.assertLessEqual(max(map(len, plain.splitlines())), 30)

    def test_a_path_with_spaces_in_a_stop_is_never_split(self) -> None:
        from rolecrawl import evidence_file, files, ui

        with tempfile.TemporaryDirectory(prefix="my  settings ") as folder:
            broken, encoded, missing = (
                Path(folder) / name for name in ("a mistake.toml", "a code page.toml", "no file.md")
            )
            broken.write_text("vault = [", encoding="utf-8")
            encoded.write_bytes(b'vault = "Caf\xe9"')
            stops: dict[Path, Callable[[], object]] = {
                broken: lambda: files.read_toml(broken),
                encoded: lambda: files.read_toml(encoded),
                missing: lambda: evidence_file.read_evidence(missing),
            }
            for path, stop in stops.items():
                with self.assertRaises(SystemExit) as stopped:
                    stop()
                # All shown first: naming the path here with short() would hold it together too.
                shown = {width: self.error_at(width, str(stopped.exception.code)) for width in (30, 50, 80)}
                for width, lines in shown.items():
                    with self.subTest(path=path.name, width=width):
                        self.assertIn(ui.short(path), lines)
            with (
                mock.patch.object(files, "on_windows", return_value=True),
                mock.patch.object(files, "long_paths", return_value=False),
            ):
                long = Path(folder) / ("a long name " * 25 + "x.md")
                lines = self.error_at(50, files.too_long(long) or "")
            self.assertIn(ui.short(long), lines)

    def error_at(self, width: int, text: str) -> str:
        from rolecrawl import ui

        return self.shown(width, lambda: ui.error(text), terminal=True)

    def test_the_command_list_wraps_beside_the_names_of_the_commands(self) -> None:
        from rolecrawl import cli

        for width in (40, 50, 80, 120):
            started_as = mock.patch.object(cli, "program", return_value="./rolecrawl")  # a longer one never fits in 40
            with mock.patch("sys.stderr", self.Tty()), self.at(width), started_as:
                lines = cli.usage().splitlines()
            with self.subTest(width=width):
                for line in lines:
                    whole = re.search(r"https://|--output \S+|usage:", line)
                    self.assertTrue(len(line) <= width or whole, line)
                self.assertTrue(any(line.startswith("             ") for line in lines))
                self.assertEqual([n for n in cli.COMMANDS if not any(x.startswith(f"  {n} ") for x in lines)], [])

    def test_the_command_list_sent_to_a_program_has_each_command_on_one_line(self) -> None:
        from rolecrawl import cli

        # So that `rolecrawl --help | grep watch` finds the whole of what watch does.
        for width in (40, 80):
            with mock.patch("sys.stdout", self.Log()) as out, self.at(width):
                cli.main(["--help"])
            lines = out.getvalue().splitlines()
            for name, (_, _, about) in cli.COMMANDS.items():
                with self.subTest(width=width, command=name):
                    self.assertTrue(any(line.endswith(about.format(program=cli.program())) for line in lines), name)

    def at(self, width: int) -> Any:
        return mock.patch.dict(os.environ, {"COLUMNS": str(width), "NO_COLOR": "1", "TERM": "dumb"})

    def test_words_still_wrap_to_the_width(self) -> None:
        from rolecrawl import ui

        for width in self.WIDTHS:
            shown = self.shown(width, lambda: ui.say("a few short words " * 20))
            with self.subTest(width=width):
                self.assertLessEqual(max(map(len, shown.splitlines())), width)

    def test_every_command_s_help_keeps_them_whole(self) -> None:
        for name, parser in command_parsers().items():
            wide = self.help_at(parser, 1000)
            pieces = Counter(w for w in wide.split() if "-" in w or "/" in w)
            for width in self.WIDTHS:
                with self.subTest(command=name, width=width):
                    self.assertEqual(pieces - Counter(self.help_at(parser, width).split()), Counter())

    def test_help_in_colour_keeps_them_whole_and_loses_no_word(self) -> None:
        from rolecrawl import ui

        parser = ui.parser("Do a thing.")
        text = f"see {self.LINK}, or crontab -e, before --dry-run or --front-end (default: %(default)s) is given"
        parser.add_argument("--folder", default="/srv/a-long-folder-name", help=text)
        if hasattr(parser, "color"):  # Python 3.14+ colours help itself
            parser.color = True
        with mock.patch.dict(os.environ, {"FORCE_COLOR": "1"}):
            os.environ.pop("NO_COLOR", None)
            for width in self.WIDTHS:
                with mock.patch.dict(os.environ, {"COLUMNS": str(width)}):
                    shown = re.sub(r"\x1b\[[0-9;]*m", "", parser.format_help())
                with self.subTest(width=width):
                    self.assertIn(self.LINK, shown)
                    self.assertIn("crontab -e", shown)
                    self.assertIn(text.replace("%(default)s", "/srv/a-long-folder-name"), " ".join(shown.split()))

    def help_at(self, parser: argparse.ArgumentParser, width: int) -> str:
        with mock.patch.dict(os.environ, {"COLUMNS": str(width), "NO_COLOR": "1"}):
            return parser.format_help()


class Help(unittest.TestCase):
    """Help as clig.dev describes it: examples first, the docs linked, and mistakes answered with a fix."""

    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        from rolecrawl import cli

        out, err = io.StringIO(), io.StringIO()
        code = 0
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
            mock.patch.dict(os.environ, {"NO_COLOR": "1"}),
        ):
            try:
                cli.main(list(argv))
            except SystemExit as e:
                code = int(e.code or 0)
        return code, out.getvalue(), err.getvalue()

    def test_help_and_the_version_go_to_stdout(self) -> None:
        code, out, err = self.run_cli("--help")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("commands to start with:", out)
        self.assertIn("--no-input", out)
        self.assertIn("report a problem: https://github.com/", out)
        self.assertRegex(out, r"fix a problem: https://github\.com/\S+/docs/troubleshooting\.md\n")

    def test_help_with_a_command_shows_that_command_s_help(self) -> None:
        from rolecrawl import cli

        with mock.patch.object(cli, "run") as run:
            cli.main(["help", "calibrate"])
        self.assertEqual(run.call_args.args[0], "calibrate")
        self.assertEqual(run.call_args.args[3], ["--help"])

    def test_a_mistyped_command_is_answered_with_the_one_meant_last(self) -> None:
        code, out, err = self.run_cli("colect")
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(stop_said(err).startswith("There is no command 'colect'. Did you mean collect?"), err)

    def test_a_mistyped_option_for_every_command_is_answered_too(self) -> None:
        code, _, err = self.run_cli("--quite", "run")
        self.assertEqual(code, 2)
        self.assertIn("Did you mean --quiet?", err)

    def test_an_unknown_command_lists_the_commands_before_the_error(self) -> None:
        code, _, err = self.run_cli("zzzz")
        self.assertEqual(code, 2)
        self.assertLess(err.index("commands to start with:"), err.index("Error: There is no command 'zzzz'"))

    def test_a_mistyped_option_is_answered_with_the_one_meant(self) -> None:
        from rolecrawl import ui

        parser = ui.parser("Do a thing.", ["./rolecrawl thing --dry-run"])
        parser.add_argument("--dry-run", action="store_true")
        err = io.StringIO()
        with (
            contextlib.redirect_stderr(err),
            mock.patch("sys.argv", ["thing", "--dry-rn"]),
            mock.patch.dict(os.environ, {"NO_COLOR": "1"}),
            self.assertRaises(SystemExit) as stop,
        ):
            parser.parse_args()
        self.assertEqual(stop.exception.code, 2)
        self.assertIn("Did you mean --dry-run?", err.getvalue().strip().splitlines()[-1])

    def test_a_name_typed_without_quotes_is_shown_with_them(self) -> None:
        from rolecrawl import ui

        quoted = 'A name of more than one word goes in quotes: ./rolecrawl draft "Acme, Engineer - UK".'
        for typed, says in (
            (["Acme,", "Engineer", "-", "UK"], quoted),
            (["Acme", "Ltd", "--loud"], "There is no option --loud."),
            (["Acme", "Ltd", "--dry-run"], 'Nothing here takes "Ltd".'),
        ):
            err = io.StringIO()
            with (
                self.subTest(typed),
                contextlib.redirect_stderr(err),
                mock.patch("sys.argv", ["draft", *typed]),
                mock.patch.dict(os.environ, {"NO_COLOR": "1", "ROLECRAWL_PROG": "./rolecrawl draft"}),
                self.assertRaises(SystemExit) as stop,
            ):
                parser = ui.parser("Draft a role.", ["./rolecrawl draft"])
                parser.add_argument("role")
                parser.add_argument("--dry-run", action="store_true")
                parser.parse_args()
            self.assertIn(says, err.getvalue())
            self.assertEqual(stop.exception.code, 2)

    def test_what_a_command_does_not_take_is_named_in_plain_words(self) -> None:
        from rolecrawl import ui

        for typed, says in (
            (["--loud"], "There is no option --loud"),
            (["Acme", "Ltd"], 'Nothing here takes "Acme Ltd"'),
            (["Acme", "-", "UK"], 'Nothing here takes "Acme - UK"'),
        ):
            err = io.StringIO()
            with (
                self.subTest(typed),
                contextlib.redirect_stderr(err),
                mock.patch("sys.argv", ["thing", *typed]),
                mock.patch.dict(os.environ, {"NO_COLOR": "1"}),
                self.assertRaises(SystemExit) as stop,
            ):
                ui.parser("Do a thing.", ["./rolecrawl thing"]).parse_args()
            self.assertEqual(stop.exception.code, 2)
            self.assertIn(says, err.getvalue())

    def test_a_command_missing_its_argument_shows_a_short_help(self) -> None:
        from rolecrawl import ui

        parser = ui.parser("Draft a role's CV.", ['./rolecrawl draft "Acme"'])
        parser.add_argument("role")
        err = io.StringIO()
        with (
            contextlib.redirect_stderr(err),
            mock.patch("sys.argv", ["draft"]),
            mock.patch.dict(os.environ, {"NO_COLOR": "1"}),
            self.assertRaises(SystemExit),
        ):
            parser.parse_args()
        text = err.getvalue()
        for part in ("Draft a role's CV.", "usage:", './rolecrawl draft "Acme"', "To see the options"):
            self.assertIn(part, text)
        self.assertNotRegex(text, r"(?m)^[ \t]")  # only --help itself sets anything in

    def test_a_command_s_help_leads_with_examples_and_links_the_docs(self) -> None:
        from rolecrawl import ui

        parser = ui.parser("Do a thing.", ["./rolecrawl thing --dry-run"])
        parser.add_argument("--dry-run", action="store_true", help="change nothing")
        shown = parser.format_help()
        self.assertLess(shown.index("examples:"), shown.index("--dry-run  "))
        self.assertIn(f"docs: {ui.DOCS}", shown)
        self.assertIn(f"fix a problem: {ui.PAGES}troubleshooting.md", " ".join(shown.split()))

    def test_a_crash_points_at_a_bug_form_with_the_version_filled_in(self) -> None:
        from urllib.parse import parse_qs, urlparse

        from rolecrawl import cli

        url = urlparse(cli.bug_report("run"))
        query = parse_qs(url.query)
        self.assertEqual(query["template"], ["bug-report.yml"])
        self.assertEqual(query["version"], [f"rolecrawl {files.version()}"])
        self.assertTrue(query["command"][0].endswith(" run"))
        form = (files.ROOT / ".github/ISSUE_TEMPLATE/bug-report.yml").read_text(encoding="utf-8")
        for field in ("version", "command"):  # the ids GitHub fills from the query
            self.assertIn(f"id: {field}\n", form)


class HelpOnly(unittest.TestCase):
    """Every command's --help prints its help and does nothing else, even before setup (clig.dev)."""

    def test_every_command_helps_without_acting(self) -> None:
        self.assert_every_command_helps(config=None)

    def test_every_command_helps_when_config_toml_has_mistakes(self) -> None:
        # A typo in config.toml must not hide the help that would show how to fix it.
        self.assert_every_command_helps(config='salary_floor = "lots"\nno_such_setting = 1\n')

    def test_every_command_helps_when_config_toml_is_not_valid_toml(self) -> None:
        self.assert_every_command_helps(config="vault = [\n")

    def test_every_command_helps_when_config_toml_is_not_utf_8(self) -> None:
        self.assert_every_command_helps(config='vault = "~/Notes"\n', encoding="latin-1", extra='name = "Zoë"\n')

    def assert_every_command_helps(self, config: str | None, encoding: str = "utf-8", extra: str = "") -> None:
        import subprocess
        import sys
        import tempfile

        from rolecrawl import cli

        for name in cli.COMMANDS:
            with self.subTest(name), tempfile.TemporaryDirectory() as home:
                settings = Path(home) / "config" / "config.toml"
                if config is not None:
                    settings.parent.mkdir()
                    settings.write_text(config + extra, encoding=encoding)
                before = sorted(p for p in Path(home).rglob("*") if p.is_file())
                env = {
                    "HOME": home,
                    "PATH": os.environ["PATH"],
                    "NO_COLOR": "1",
                    "ROLECRAWL_NO_ALERTS": "1",
                    "ROLECRAWL_HOME": str(Path(home) / "config"),
                    "ROLECRAWL_CONFIG": str(settings),
                    "XDG_DATA_HOME": str(Path(home) / "data"),
                    "XDG_STATE_HOME": str(Path(home) / "state"),
                    "XDG_CACHE_HOME": str(Path(home) / "cache"),
                }
                if sys.platform == "win32":  # Windows finds the home folder here, and a child needs SYSTEMROOT
                    env |= {"USERPROFILE": home, "SYSTEMROOT": os.environ["SYSTEMROOT"]}
                r = subprocess.run(
                    [sys.executable, str(files.ROOT / "rolecrawl"), name, "--help"],
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=30,
                    check=False,
                    encoding="utf-8",
                    errors="replace",
                )
                self.assertEqual(r.returncode, 0, r.stderr[-300:])
                typed = "python rolecrawl" if sys.platform == "win32" else "./rolecrawl"  # the launcher, as typed
                self.assertIn(f"usage: {typed} {name}", r.stdout)
                after = sorted(p for p in Path(home).rglob("*") if p.is_file())
                self.assertEqual(after, before, "help must write nothing")


class Bugs(unittest.TestCase):
    """An unexpected error is a short message for you and a saved report for whoever fixes it."""

    def test_a_crash_shows_where_the_report_is_not_a_traceback(self) -> None:
        import io
        import os
        import tempfile
        from contextlib import redirect_stderr
        from pathlib import Path
        from unittest import mock

        from rolecrawl import cli, saved_files

        for debug in ("", "1"):
            with (
                self.subTest(debug=debug),
                tempfile.TemporaryDirectory() as tmp,
                mock.patch.object(saved_files, "LOGS", Path(tmp) / "logs"),
            ):
                err = io.StringIO()
                with (
                    mock.patch.object(cli, "run", side_effect=KeyError("types")),
                    mock.patch.dict(os.environ, {"ROLECRAWL_DEBUG": debug}),
                    redirect_stderr(err),
                    self.assertRaises(SystemExit) as stop,
                ):
                    cli.main(["tracker"])
                reports = list(Path(tmp).glob("logs/crash-*.log"))
                self.assertEqual(len(reports), 1)
                self.assertIn("KeyError: 'types'", reports[0].read_text(encoding="utf-8"))
                self.assertEqual(stop.exception.code, 1)
                self.assertIn("That is a bug in rolecrawl, not something you did", stop_said(err.getvalue()))
                self.assertTrue(err.getvalue().endswith(f"\nDetails: {reports[0]}\n"), err.getvalue())
                self.assertEqual("Traceback" in err.getvalue(), bool(debug))
                self.assertEqual("debug: cause: crash" in err.getvalue(), bool(debug))


class FullDisk(unittest.TestCase):
    def test_a_full_disk_says_so_and_is_never_called_a_bug(self) -> None:
        from rolecrawl import bugs, cli, files, run

        for code in (errno.ENOSPC, errno.EDQUOT):
            err = io.StringIO()
            with (
                self.subTest(code),
                mock.patch.object(cli, "run", side_effect=OSError(code, "refused")),
                mock.patch.object(bugs, "report") as report,
                contextlib.redirect_stderr(err),
                self.assertRaises(SystemExit) as stop,
            ):
                cli.main(["tracker"])
            self.assertEqual(stop.exception.code, 1)
            self.assertEqual(stop_said(err.getvalue()), files.DISK_FULL)
            report.assert_not_called()
        with (
            mock.patch.object(run, "run", side_effect=OSError(errno.ENOSPC, "refused")),
            mock.patch.object(run, "report_stop") as told,
            mock.patch("sys.argv", ["rolecrawl run"]),
            self.assertRaises(OSError),
        ):
            run.main()
        told.assert_called_once_with(files.DISK_FULL)


class CommandName(unittest.TestCase):
    def test_an_installed_copy_names_itself_as_typed_without_the_dot_slash(self) -> None:
        import os
        from types import SimpleNamespace
        from unittest import mock

        from rolecrawl import cli, relocate, restructure

        seen: list[tuple[str, str]] = []
        command = SimpleNamespace(main=lambda: seen.append((os.environ["ROLECRAWL_PROG"], cli.program())))
        with (
            mock.patch("sys.argv", ["/home/someone/.local/bin/rolecrawl"]),
            mock.patch("importlib.import_module", return_value=command),
            mock.patch.object(relocate, "pending", return_value=False),
            mock.patch.object(restructure, "pending_now", return_value=False),
            mock.patch.dict(os.environ, {}, clear=False),
        ):
            os.environ.pop("ROLECRAWL_PROGRAM", None)
            cli.main(["calibrate"])
        # Both the usage line and every message after the command starts.
        self.assertEqual(seen, [("rolecrawl calibrate", "rolecrawl")])

    def test_python_dash_m_names_an_installed_copy_without_the_dot_slash(self) -> None:
        # As the systemd timer and a cron line start it: there is no launcher beside an installed package.
        import tempfile

        clean = {k: v for k, v in os.environ.items() if k != "ROLECRAWL_PROGRAM"}
        with (
            tempfile.TemporaryDirectory() as site,
            mock.patch.object(files, "ROOT", Path(site)),
            mock.patch("sys.argv", [f"{site}/rolecrawl/__main__.py"]),
            mock.patch.dict(os.environ, clean, clear=True),
        ):
            self.assertEqual(files.program(), "rolecrawl")

    def test_in_the_container_a_command_is_named_as_you_type_it_on_the_server(self) -> None:
        clean = {k: v for k, v in os.environ.items() if k != "ROLECRAWL_PROGRAM"} | {"XDG_STATE_HOME": "/data/state"}
        with (
            mock.patch.object(Path, "exists", return_value=True),
            mock.patch("sys.argv", ["/usr/local/bin/rolecrawl"]),
            mock.patch.dict(os.environ, clean, clear=True),
        ):
            typed = files.program()
        self.assertEqual(typed, "docker compose run --rm rolecrawl")
        guide = (files.ROOT / "docs/deployment.md").read_text(encoding="utf-8")
        self.assertIn(f"   {typed} init\n", guide)  # the guide and the messages name one command

    def test_a_clone_on_windows_is_named_as_python_runs_its_launcher(self) -> None:
        # Windows runs no shebang line, so ./rolecrawl does nothing there (decision 0012).
        clean = {k: v for k, v in os.environ.items() if k != "ROLECRAWL_PROGRAM"}
        for argv0 in (str(files.ROOT / "rolecrawl"), "-m"):  # python rolecrawl, or python -m rolecrawl
            with (
                self.subTest(argv0),
                mock.patch("sys.platform", "win32"),
                mock.patch("sys.argv", [argv0]),
                mock.patch.dict(os.environ, clean, clear=True),
            ):
                self.assertEqual(files.program(), "python rolecrawl")

    def test_an_installed_copy_on_windows_is_still_named_rolecrawl(self) -> None:
        import tempfile

        clean = {k: v for k, v in os.environ.items() if k != "ROLECRAWL_PROGRAM"}
        with tempfile.TemporaryDirectory() as site:
            for argv0, root in [
                # pipx's rolecrawl.exe: pip's launcher takes .exe off sys.argv[0]
                ("C:/Users/me/.local/bin/rolecrawl", files.ROOT),
                (f"{site}/rolecrawl/__main__.py", Path(site)),  # python -m rolecrawl, with no launcher beside it
            ]:
                with (
                    self.subTest(argv0),
                    mock.patch("sys.platform", "win32"),
                    mock.patch.object(files, "ROOT", root),
                    mock.patch("sys.argv", [argv0]),
                    mock.patch.dict(os.environ, clean, clear=True),
                ):
                    self.assertEqual(files.program(), "rolecrawl")

    def test_the_command_list_and_a_command_help_show_examples_as_you_type_them(self) -> None:
        from rolecrawl import cli, relocate, restructure

        for typed in ("rolecrawl", "./rolecrawl", "python rolecrawl"):
            listing, helped = io.StringIO(), io.StringIO()
            with (
                self.subTest(typed),
                mock.patch.dict(os.environ, {"ROLECRAWL_PROGRAM": typed, "NO_COLOR": "1"}),
                mock.patch.object(relocate, "pending", return_value=False),
                mock.patch.object(restructure, "pending_now", return_value=False),
                mock.patch("sys.argv", ["rolecrawl"]),
            ):
                with contextlib.redirect_stdout(listing):
                    cli.main([])
                with contextlib.redirect_stdout(helped), self.assertRaises(SystemExit):
                    cli.main(["check", "--help"])
            self.assertIn(
                f'  check      check an application\'s CV and cover letter: {typed} check "Acme"', listing.getvalue()
            )
            self.assertIn(f'  {typed} check "Acme"', helped.getvalue())
            if typed == "rolecrawl":
                self.assertNotIn("./rolecrawl", listing.getvalue() + helped.getvalue())


class OnEverySystem(unittest.TestCase):
    """Colour, prompts and names on the Windows console and with libedit, faked here, and Linux left as it was."""

    STDOUT, ENABLE_VIRTUAL_TERMINAL_PROCESSING = -11, 0x0004

    class Console(io.StringIO):
        """Standard output, as a terminal."""

        encoding = "utf-8"

        def isatty(self) -> bool:
            return True

        def fileno(self) -> int:
            return 1

    class Kernel32:
        """The three console calls `ui` makes, recording each, with the console's mode and what fails."""

        def __init__(self, mode: int = 0x0003, get_fails: bool = False, set_fails: bool = False) -> None:
            self.mode, self.get_fails, self.set_fails = mode, get_fails, set_fails
            self.calls: list[tuple[Any, ...]] = []

        def GetStdHandle(self, which: int) -> int:  # noqa: N802, the name kernel32 gives it
            self.calls.append(("GetStdHandle", which))
            return 100 + which

        def GetConsoleMode(self, handle: int, mode: Any) -> int:  # noqa: N802
            self.calls.append(("GetConsoleMode", handle))
            if self.get_fails:
                return 0
            mode._obj.value = self.mode  # what ctypes.byref points at
            return 1

        def SetConsoleMode(self, handle: int, mode: int) -> int:  # noqa: N802
            self.calls.append(("SetConsoleMode", handle, mode))
            return 0 if self.set_fails else 1

    def setUp(self) -> None:
        from rolecrawl import ui

        clean = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "TERM")}
        for patch in (mock.patch.dict(os.environ, clean, clear=True), mock.patch.dict(ui._CONSOLES, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def windows(self, kernel32: Any) -> Any:
        import ctypes
        import sys

        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(sys, "platform", "win32"))
        stack.enter_context(mock.patch.object(ctypes, "windll", mock.Mock(kernel32=kernel32), create=True))
        return stack

    def test_a_linux_terminal_a_pipe_and_no_color_print_as_before(self) -> None:
        import ctypes
        import sys

        from rolecrawl import ui

        windll = mock.Mock()
        with mock.patch.object(sys, "platform", "linux"), mock.patch.object(ctypes, "windll", windll, create=True):
            self.assertEqual(ui.paint("x", ui.BOLD, ui.RED, stream=self.Console()), "\033[1;31mx\033[0m")
            self.assertEqual(ui.paint("x", ui.BOLD, ui.RED, stream=io.StringIO()), "x")
            with mock.patch.dict(os.environ, {"NO_COLOR": "1"}):
                self.assertEqual(ui.paint("x", ui.BOLD, ui.RED, stream=self.Console()), "\033[1mx\033[0m")
        self.assertEqual(windll.mock_calls, [], "no console call off Windows")

    def test_the_windows_console_is_switched_to_escape_codes_once(self) -> None:
        from rolecrawl import ui

        kernel32 = self.Kernel32(mode=0x0003)
        with self.windows(kernel32):
            self.assertEqual(ui.paint("x", ui.RED, stream=self.Console()), "\033[31mx\033[0m")
            self.assertEqual(ui.paint("y", ui.RED, stream=self.Console()), "\033[31my\033[0m")
        handle = 100 + self.STDOUT
        self.assertEqual(
            kernel32.calls,
            [
                ("GetStdHandle", self.STDOUT),
                ("GetConsoleMode", handle),
                ("SetConsoleMode", handle, 0x0003 | self.ENABLE_VIRTUAL_TERMINAL_PROCESSING),
            ],
        )

    def test_a_windows_console_already_taking_escape_codes_is_left_as_it_is(self) -> None:
        from rolecrawl import ui

        kernel32 = self.Kernel32(mode=0x0003 | self.ENABLE_VIRTUAL_TERMINAL_PROCESSING)
        with self.windows(kernel32):
            self.assertEqual(ui.paint("x", ui.RED, stream=self.Console()), "\033[31mx\033[0m")
        self.assertNotIn("SetConsoleMode", [c[0] for c in kernel32.calls])

    def test_a_windows_console_that_refuses_escape_codes_gets_plain_text(self) -> None:
        from rolecrawl import ui

        for kernel32 in (self.Kernel32(get_fails=True), self.Kernel32(set_fails=True)):
            with self.subTest(calls=kernel32.get_fails), self.windows(kernel32):
                ui._CONSOLES.clear()
                self.assertEqual(ui.paint("x", ui.BOLD, ui.RED, stream=self.Console()), "x")
                self.assertEqual(ui.paint("? ", ui.CYAN, prompt=True, stream=self.Console()), "? ")

    def test_a_console_call_that_raises_gets_plain_text_and_never_stops_the_command(self) -> None:
        import ctypes
        import sys

        from rolecrawl import ui

        broken = mock.Mock(**{"GetStdHandle.side_effect": OSError("no console")})
        with self.windows(broken):
            self.assertEqual(ui.paint("x", ui.RED, stream=self.Console()), "x")
        ui._CONSOLES.clear()
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(ctypes, "windll", None, create=True):
            self.assertEqual(ui.paint("x", ui.RED, stream=self.Console()), "x")

    def test_prompt_markers_are_added_only_when_readline_is_loaded(self) -> None:
        from rolecrawl import ui

        marked = "\001\033[1m\002Go on?\001\033[0m\002"
        with (
            mock.patch("sys.stderr", self.Console()),  # where a message goes, and so what paint styles for
            mock.patch.object(ui, "_console_takes_codes", return_value=True),  # a Windows console that takes codes
        ):
            with mock.patch.object(ui, "readline", mock.Mock(backend="readline")):  # GNU readline, as on Linux
                self.assertEqual(ui.paint("Go on?", ui.BOLD, prompt=True), marked)
            # macOS's Python. No real one has been tried (releases-and-ci.md, Tested on macOS and Windows).
            libedit = mock.Mock(backend="editline")
            with mock.patch.object(ui, "readline", libedit):
                self.assertEqual(ui.paint("Go on?", ui.BOLD, prompt=True), marked)
            with mock.patch.object(ui, "readline", None):  # Windows has no readline
                self.assertEqual(ui.paint("Go on?", ui.BOLD, prompt=True), "\033[1mGo on?\033[0m")

    def test_a_name_a_legacy_code_page_cannot_show_prints_as_a_question_mark(self) -> None:
        import sys

        from rolecrawl import cli

        # newline="\n": the line endings are another matter, and Windows' own would be \r\n
        out = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", newline="\n")
        err = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="backslashreplace", newline="\n")

        def command(*_: object) -> None:
            print("Zoë → Łódź")
            sys.exit("No role matches Łódź")

        with (
            mock.patch.object(sys, "stdout", out),
            mock.patch.object(sys, "stderr", err),
            mock.patch.object(cli, "run", side_effect=command),
            self.assertRaises(SystemExit),
        ):
            cli.main(["run"])
        for stream in (out, err):
            stream.flush()
        self.assertEqual(out.buffer.getvalue().decode("cp1252"), "Zoë ? ?ód?\n")
        self.assertEqual(err.buffer.getvalue().decode("cp1252"), "Error: No role matches ?ód?\n")

    def test_force_color_on_a_windows_console_turns_escape_codes_on_too(self) -> None:
        from rolecrawl import ui

        kernel32 = self.Kernel32(mode=0x0003)
        with self.windows(kernel32), mock.patch.dict(os.environ, {"FORCE_COLOR": "1"}):
            self.assertEqual(ui.paint("x", ui.RED, stream=self.Console()), "\033[31mx\033[0m")
        self.assertIn(("SetConsoleMode", 100 + self.STDOUT, 0x0007), kernel32.calls)

    def test_stderr_on_a_windows_console_is_switched_through_its_own_handle(self) -> None:
        from rolecrawl import ui

        class Stderr(OnEverySystem.Console):
            def fileno(self) -> int:
                return 2

        kernel32 = self.Kernel32()
        with self.windows(kernel32):
            ui.paint("x", ui.RED, stream=Stderr())
        self.assertEqual(kernel32.calls[0], ("GetStdHandle", -12))

    def test_a_utf_8_stream_is_left_as_it_was(self) -> None:
        from rolecrawl import cli

        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with mock.patch("sys.stdout", out), mock.patch.object(cli, "run"):
            cli.main(["run"])
        self.assertEqual(out.errors, "strict")


class RealWindowsConsole(unittest.TestCase):
    """The console calls against the real kernel32, on the Windows runners (decision 0012)."""

    @windows_only("kernel32 is Windows' own")
    def test_the_real_console_is_switched_only_when_windows_says_it_is_a_console(self) -> None:
        import ctypes

        from rolecrawl import ui

        kernel32 = getattr(ctypes, "windll").kernel32  # noqa: B009, windll exists only on Windows (mypy on Linux)
        for handle in (-11, -12):  # stdout and stderr: pipes in CI, which are no console, so False there
            with self.subTest(handle=handle):
                mode = ctypes.c_uint32()
                console = bool(kernel32.GetConsoleMode(kernel32.GetStdHandle(handle), ctypes.byref(mode)))
                self.assertIs(ui._virtual_terminal(handle), console)
