"""What rolecrawl says when it stops: the form of a stop, and what can be counted in the words of every message."""

from __future__ import annotations

import contextlib
import io
import os
import re
import unittest
from unittest import mock

from rolecrawl import ai, cli, names, ui


class AStop(unittest.TestCase):
    """At a terminal and in a file, a stop is "Error:" and up to three parts, each starting a line (decision 0093)."""

    WHAT = "Your organisation does not allow Claude Code on its Claude subscription."
    FIX = "Ask its admin to turn on Claude Code. Or use an API key instead."
    PATH = "~/.local/state/rolecrawl/logs/ai-error.log"

    class Terminal(io.StringIO):
        encoding = "utf-8"

        def isatty(self) -> bool:
            return True

    def shown(self, text: str, columns: int = 0, **env: str) -> str:
        """What stderr gets for this stop: a terminal of so many columns, or a file."""
        to = self.Terminal() if columns else io.StringIO()
        clean = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "COLUMNS")}
        with (
            mock.patch.dict(os.environ, clean | {"COLUMNS": str(columns), "TERM": "xterm"} | env, clear=True),
            contextlib.redirect_stderr(to),
        ):
            ui.error(text)
        return to.getvalue()

    def plain(self, text: str, columns: int) -> str:
        """The same in a terminal of so many columns, without its codes for colour and bold."""
        return re.sub(r"\033\[[\d;]*m", "", self.shown(text, columns))

    def test_each_part_starts_a_line_and_the_path_comes_last(self) -> None:
        said = f"{self.WHAT} {self.FIX}{ai.DETAILS}{self.PATH}"
        whole = f"Error: {self.WHAT}\n{self.FIX}\nDetails: {self.PATH}\n"
        self.assertEqual(self.shown(said), whole)
        self.assertEqual(self.plain(said, 100), whole)

    def test_a_part_that_is_not_there_leaves_no_empty_line(self) -> None:
        for said, shown in (
            (self.WHAT, f"Error: {self.WHAT}\n"),
            (f"{self.WHAT} {self.FIX}", f"Error: {self.WHAT}\n{self.FIX}\n"),
            (f"{self.WHAT}{ai.DETAILS}{self.PATH}", f"Error: {self.WHAT}\nDetails: {self.PATH}\n"),
        ):
            with self.subTest(said):
                self.assertEqual(self.shown(said), shown)

    def test_the_colour_is_on_the_first_word_alone_and_a_file_has_none(self) -> None:
        self.assertEqual(self.shown(self.WHAT, 100), f"\033[31;1mError:\033[0m {self.WHAT}\n")
        self.assertNotIn("\033[31", self.shown(self.WHAT, 100, NO_COLOR="1"))
        self.assertNotIn("\033", self.shown(self.WHAT))

    def test_in_a_narrow_window_a_long_part_goes_on_set_in(self) -> None:
        said = self.plain(f"{self.WHAT} {self.FIX}{ai.DETAILS}{self.PATH}", 40).splitlines()
        self.assertEqual(
            [line for line in said if not line.startswith("  ")],
            ["Error: Your organisation does not allow", "Ask its admin to turn on Claude Code. Or", "Details:"],
        )
        self.assertIn(f"  {self.PATH}", said)

    def test_what_to_do_begins_at_the_first_sentence_that_tells_you_to_do_something(self) -> None:
        for happened, to_do in (
            ("The vault is not there.", "Connect the drive, then run this again."),
            ("The vault is not there. It was there before.", "If it is on a drive, connect that."),
            ("No role matches it.", "Or use more of the name."),
            ("There is no command 'colect'.", "Did you mean collect?"),
            ("The key was refused (HTTP 401.)", "To fix it, sign in with version 2.1 of the program."),
            ("config.toml needs fixing:\n  - pay: Give a number.\n  - vault: Give a folder.", "Correct them there."),
            ('No role matches "Acme. Open to work".', "Check the spelling."),
            ("It checks its runs. Runs stop at midnight.", ""),
        ):
            with self.subTest(happened):
                between = "\n" if "\n" in happened else " "
                found = ui.parts(f"{happened}{between}{to_do}".rstrip() + f"{ai.DETAILS}{self.PATH}")
                self.assertEqual(found, (happened, to_do, self.PATH))

    def test_one_more_sentence_on_what_happened_goes_before_what_to_do(self) -> None:
        said = ui.and_said(f"{self.WHAT} {self.FIX}{ai.DETAILS}{self.PATH}", names.UNCHANGED)
        self.assertEqual(said, f"{self.WHAT} {names.UNCHANGED} {self.FIX}{ai.DETAILS}{self.PATH}")

    def test_ctrl_c_is_no_error(self) -> None:
        with (
            mock.patch.dict(os.environ),  # --quiet is kept there
            mock.patch.object(cli, "run", side_effect=KeyboardInterrupt),
            contextlib.redirect_stderr(io.StringIO()) as err,
            self.assertRaises(SystemExit) as stop,
        ):
            cli.main(["--quiet", "tracker"])
        self.assertEqual((stop.exception.code, err.getvalue()), (130, "\nStopped.\n"))
