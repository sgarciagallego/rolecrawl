"""Setup at a terminal, for the tests of its questions in both ways of asking: in folders of its own, with no AI."""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import choose_ai, files, find_cv, init, llm, questions, saved_files

from .support import own_home

CTRL_C = "\x03"
CV = "Marta Ruiz\nStaff Nurse, Hospital La Costa, Valencia, 2019 to now\n" + "Cared for two patients each shift.\n" * 5


class Session(unittest.TestCase):
    """Setup at a terminal, in folders of its own."""

    # What is typed at a question with no default, so that a test answers only what it is about.
    needed: dict[str, str]

    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "settings" / "config.toml"
        self.enterContext(
            mock.patch.dict(saved_files.SAVED_IN, {questions.STOPPED_FILE: self.root, "cv.json": self.root})
        )
        self.enterContext(mock.patch("rolecrawl.files.config_path", return_value=self.path))
        self.enterContext(own_home(self.root / "home"))  # the page to check looks at the evidence file
        # A key pressed at random can start a search, and Windows would name your real folders whatever HOME says.
        usual = [self.root / "home" / name for name in find_cv.FOLDERS]
        self.enterContext(mock.patch.object(find_cv, "folders", return_value=usual))
        # Never the name on the account that runs the tests, the country its clock is set to, or its own vaults.
        self.account = self.enterContext(mock.patch.object(questions, "account_name", return_value="Sam Lee"))
        self.here = self.enterContext(mock.patch("rolecrawl.places.here", return_value="Ireland"))
        self.vaults = self.enterContext(mock.patch.object(questions, "vaults", return_value=[]))
        self.ready = self.enterContext(mock.patch.object(choose_ai, "ready", return_value=["claude-code"]))
        self.enterContext(mock.patch.object(choose_ai, "not_ready", return_value=("", "")))
        self.enterContext(mock.patch.dict(choose_ai.tried, clear=True))
        self.tries = self.enterContext(mock.patch.object(llm, "first_question", return_value=None))
        self.cv = self.root / "cv.txt"
        self.cv.write_text(CV, encoding="utf-8")
        plain = self.root / "plain.txt"  # one that says no more than that there is a CV
        plain.write_text("Cared for two patients each shift.\n" * 5, encoding="utf-8")
        self.needed = {questions.WHERE_CV: str(plain), questions.JOBS: "data engineer"}

    def answer(self, typed: dict[str, list[str]], stop_at: str = "", part: str = "", keys: Iterable[str] = ()) -> str:
        """What setup said, answered from `typed` and then by Enter. `asked` has each question with its default.

        `keys` are what is pasted where a key is asked for.
        """
        pasted = iter(keys)
        self.asked: list[tuple[str, str]] = []
        self.hints: dict[str, str] = {}
        times: Counter[str] = Counter()
        waiting = {q: list(a) for q, a in typed.items()}

        def ask(question: str, default: str = "", _note: str = "", hint: str = "") -> str:
            self.asked.append((question, default))
            self.hints[question] = hint
            times[question] += 1
            if times[question] > 20:
                raise AssertionError(f"asked again and again: {question}")
            if question == stop_at:
                raise KeyboardInterrupt
            typed_here = waiting[question].pop(0) if waiting.get(question) else default or self.needed.get(question, "")
            if typed_here == CTRL_C:
                raise KeyboardInterrupt
            return typed_here or default

        said = io.StringIO()
        with (
            mock.patch("rolecrawl.ui.ask", side_effect=ask),
            mock.patch("rolecrawl.ui.ask_hidden", side_effect=lambda *_: next(pasted)),
            mock.patch("rolecrawl.ui.confirm", side_effect=lambda _question, default=False: default),
            contextlib.redirect_stderr(said),
        ):
            try:
                if part:
                    init.ask_part(part)
                else:
                    self.given = init.your_settings(False)[2]
            except KeyboardInterrupt:
                said.write("stopped")
        return " ".join(said.getvalue().split())

    def set(self) -> dict[str, Any]:
        return files.read_toml(self.path)

    def questions(self) -> list[str]:
        return [q for q, _ in self.asked]
