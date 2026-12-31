"""Tests for what a stranger's words and the name of a file can do to a line: nothing in a log, an alert or the screen."""

from __future__ import annotations

import contextlib
import io
import itertools
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
import unittest
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import Any, cast
from unittest import mock

from rolecrawl import files, log_lines, names, notify, ui

from .support import posix_only

FAKE = "2026-12-29 23:59:59 ERROR fake: line"  # as an entry began before it had its offset from UTC
ENDS = ("\n", "\r\n", "\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\u2028", "\u2029")  # as str.splitlines has them
ACTS = ("\x00", "\x07", "\x08", "\x1b[2J", "\x1b]0;title\x07", "\x9b31m", "\u202e", "\u2066", "\udce9")
HOSTILE = [
    *(
        f"Acme{end}{fake}"
        for end in (*ENDS, "\n\n", "\n\r\n")
        for fake in (FAKE, FAKE.replace(" ERROR", "+00:00 ERROR"))
    ),
    *(f"Acme{end}{act}{FAKE}" for end, act in itertools.product(("\n", "\r", "\u2028"), ACTS)),
    *(f"Acme {act} Ltd" for act in ACTS),
]
# What a person does not see before a word, or between its letters
UNSEEN = (
    " ",
    "\t",
    "\u00a0",
    "\u2003",
    "\u3000",
    "\u00ad",
    "\u200b",
    "\u200d",
    "\u2060",
    "\ufeff",
    "\u2800",
    "\U000e0001",
)
HOSTILE += [
    *(f"Acme\n{unseen}{FAKE}" for unseen in UNSEEN),
    *(f"Acme\n{FAKE[:12]}{unseen}{FAKE[12:]}" for unseen in (*UNSEEN[5:], "\x1b[0m")),
    f"Acme\n{FAKE.replace(' ', chr(0xA0), 1)}",
]
# What begins with a word that rolecrawl begins a line with. "Acme" is there too, so that a test can look for it
LABELLED = [
    *(
        f"Acme{end}{act}{word} it broke"
        for end in ENDS
        for act in ("", " ", "\x1b[31m")
        for word in (*ui.LABELS, ui.DEBUG)
    ),
    *(f"{word} Acme{end}{word}" for end in ENDS for word in (*ui.LABELS, ui.DEBUG)),
    *(f"Acme\n{unseen}{word} it broke" for unseen in UNSEEN for word in (*ui.LABELS, ui.DEBUG)),
    *(
        f"Acme\n{word[:3]}{unseen}{word[3:]} it broke"
        for unseen in (*UNSEEN[5:], "\x1b[0m")
        for word in (*ui.LABELS, ui.DEBUG)
    ),
    *(f"Acme, Engineer Details: {path}" for path in ("/etc/passwd", "~/x", "none", "~/logs/x", "~/logs/ai-error.log")),
]
LABEL = re.compile(rf"\s*(?:{'|'.join((*ui.LABELS, ui.DEBUG))})(?!\S)")
ENTRY = re.compile(r"\s{0,1}\d{4}-\d\d-\d\d[\sT]\d\d:\d\d:\d\d")
UNSHOWN = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069\ud800-\udfff]")


class Harmless(unittest.TestCase):
    """What a line may never do, whatever it was made of."""

    def assert_harmless(self, shown: str, entries: int = 0, labels: int | None = None) -> None:
        """No line passes for an entry or for one with a label, but for those that rolecrawl began itself."""
        plain = "".join(c for c in ui.plain(shown) if unicodedata.category(c) != "Cf" and c != "\u2800")
        lines = re.split("[" + "".join(end for end in ENDS if len(end) == 1) + "]", plain)
        self.assertEqual(len([line for line in lines if ENTRY.match(line)]), entries, plain)
        if labels is not None:
            self.assertEqual(len([line for line in lines if LABEL.match(line)]), labels, plain)
        self.assertNotRegex(ui.plain(shown), UNSHOWN)


class NoFalseLine(Harmless):
    """Whatever a text holds, no line that it starts looks like an entry of a log, and nothing in it acts on a terminal."""

    def test_no_text_starts_a_line_of_a_log_that_looks_like_an_entry(self) -> None:
        def failed(text: str) -> tuple[Any, ...]:
            try:
                raise ValueError(text)
            except ValueError as e:
                return type(e), e, e.__traceback__

        def written(text: str) -> Iterator[str]:
            for message, args in ((text, ()), ("%s was read", (text,)), ("%s and %s", (text, text))):
                record = logging.LogRecord("rolecrawl.x", logging.INFO, "", 0, message, args, None)
                yield log_lines.LOG_FORMAT.format(record)
            yield log_lines.LOG_FORMAT.format(
                logging.LogRecord("rolecrawl.x", logging.ERROR, "", 0, "it failed", (), cast("Any", failed(text)))
            )
            yield log_lines.entry(text).removesuffix("\n")
            stream = io.StringIO()
            print(text, file=cast("Any", log_lines.Dated(cast("Any", stream))))
            yield stream.getvalue().removesuffix("\n")

        for text in HOSTILE:
            for n, said in enumerate(written(text)):
                with self.subTest(text, way=n):
                    self.assert_harmless(said, entries=1)
                    self.assertIn("Acme", said)

    def test_no_text_does_at_a_terminal_either(self) -> None:
        levels = {logging.INFO: 0, logging.WARNING: 1, logging.ERROR: 1}
        for text, (level, labels) in itertools.product([*HOSTILE, *LABELLED], levels.items()):
            for said in ("%s was read", "the log has %s"):
                with self.subTest(text, level=level, said=said):
                    record = logging.LogRecord("rolecrawl.x", level, "", 0, said, (text,), None)
                    self.assert_harmless(log_lines.TerminalFormatter().format(record), labels=labels)

    def test_no_line_that_a_command_prints_does(self) -> None:
        labelled = (ui.ok, ui.fail, ui.warn, ui.note)
        ways: dict[str, Callable[[str], object]] = {
            **{f.__name__: f for f in (*labelled, ui.say, ui.hint, ui.out, ui.error)},
            **{f"{f.__name__} after": partial(f, "It failed") for f in labelled},
            "heading": ui.heading,
            "step": lambda text: ui.step(1, text),
            "pairs": lambda text: ui.pairs([("Vault", text)]),
            "items": lambda text: ui.items([text, text]),
            "say_each": lambda text: ui.say_each([("Vault", text)]),
        }
        for (way, tell), text, watched in itertools.product(ways.items(), [*HOSTILE, *LABELLED], (False, True)):
            labels = int(way.split()[0] in ("ok", "fail", "warn", "note", "error"))
            with (
                self.subTest(way, text=text, watched=watched),
                mock.patch.object(ui, "watched", return_value=watched),
                contextlib.redirect_stdout(io.StringIO()) as out,
                contextlib.redirect_stderr(io.StringIO()) as err,
            ):
                tell(text)
                self.assert_harmless(out.getvalue() + err.getvalue(), labels=labels)

    def test_no_text_gives_what_is_printed_to_a_log_the_level_of_an_error(self) -> None:
        for text in ("Err\x1b[0mor: it broke", "\u200bError: it broke", "\u00a0Failed: it broke", "Warning: it broke"):
            for tell in (ui.heading, ui.say, ui.out, lambda text: ui.items([text])):
                with self.subTest(text):
                    log = io.StringIO()
                    with contextlib.redirect_stdout(cast("Any", log_lines.Dated(log))), ui.result():
                        tell(text)
                    self.assertRegex(log.getvalue(), r"\A\S+ \S+ INFO rolecrawl: > ")

    def test_no_name_in_an_alert_does(self) -> None:
        for text in HOSTILE:
            with (
                self.subTest(text),
                mock.patch.object(notify, "muted", return_value=False),
                mock.patch.object(notify, "get", return_value="") as sent,
                mock.patch("shutil.which", side_effect=lambda name: f"/usr/bin/{name}"),
                mock.patch("subprocess.run", return_value=mock.Mock(returncode=0)) as shown,
                mock.patch("sys.platform", "linux"),
            ):
                cfg = {"notify_url": "https://ntfy.example/x", "notify_about": ["problems"]}
                notify.send(cfg, "rolecrawl: a draft failed", f"{text}: read its note")
                body = json.loads(sent.call_args.kwargs["data"])
                for said in (*body.values(), shown.call_args.args[0][-1]):
                    self.assert_harmless(said)

    def test_a_break_in_a_name_is_its_escape_and_any_other_name_is_as_it_is(self) -> None:
        for path, shown in {
            "Acme\nLtd": r"Acme\nLtd",
            "Acme\x1b[2J": r"Acme\x1b[2J",
            "Acme\u2028Ltd": r"Acme\u2028Ltd",
            "Caf\udce9": r"Caf\udce9",
            "Café, São Paulo": "Café, São Paulo",
            "日本語 👩\U0001f3fd\u200d💻": "日本語 👩\U0001f3fd\u200d💻",
        }.items():
            with self.subTest(shown):
                self.assertEqual(ui.shown(path), shown)
                self.assertEqual(ui.shown(Path("folder", path)), shown)
                self.assertTrue(ui.short(Path("folder", path)).endswith(shown))


class NamesOnTheDisk(Harmless):
    """Each command names the roles and the cards of a vault, whatever somebody called their folders and files."""

    ODD = f"{{}}\n{FAKE}\r{FAKE}\x1b[2J\u202e, Chef {{}}"

    @posix_only("Windows takes no control character in a name")
    def test_no_command_shows_a_name_that_starts_a_line_or_acts_on_the_terminal(self) -> None:
        home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="rolecrawl-names-")))
        tracker, state = home / "vault" / "Job search", home / "state"
        roles_dir = tracker / "Roles"
        for n, column in enumerate((*names.STATUSES, "Nowhere", "")):
            self.note(roles_dir / self.ODD.format("Acme", n) / "Index.md", column)
        for n in (1, 2):
            self.note(tracker / "Archive" / self.ODD.format("Zed", n) / "Index.md", names.NOT_APPLYING)
        self.note(roles_dir / f"{self.ODD.format('Card', 1)}.md", names.TO_ADD, link="no link")
        (roles_dir / self.ODD.format("Latin", 1)).mkdir()
        (latin := roles_dir / self.ODD.format("Latin", 1) / "Index.md").write_bytes(b"---\nstatus: Applied\n---\nZ\xfc")
        self.long_ago(latin)
        config = home / "config" / "rolecrawl" / "config.toml"
        config.parent.mkdir(parents=True)
        said = (Path(__file__).parent / "config.toml").read_text(encoding="utf-8")
        said = re.sub(r"(?m)^(vault|evidence_file|tracker_folder|notify_url|heartbeat_url) = .*\n", "", said)
        files.write_text(home / "Evidence.md", "I cook, and have done so for ten years.")
        files.write_text(
            config,
            f'evidence_file = "{home / "Evidence.md"}"\nvault = "{home / "vault"}"\ntracker_folder = "Job search"\n{said}',
        )
        env = {k: v for k, v in os.environ.items() if not k.startswith("ROLECRAWL_") or k.startswith("ROLECRAWL_NO")}
        env |= {f"XDG_{kind.upper()}_HOME": str(home / kind) for kind in ("config", "data", "state", "cache")}
        env |= {"HOME": str(home), "PATH": str(home / "nothing"), "PYTHONPATH": str(files.SHIPPED.parent)}
        named = 0
        for typed in (
            *(["status"], ["status", "--json"], ["tracker"], ["migrate"], ["calibrate"], ["export"]),
            *([name, "Acme"] for name in ("why", "draft", "research", "check")),
            *([name, "Chef 1"] for name in ("why", "draft", "research", "check", "restore")),
            *(["restore", "Zed"], ["why", "Card"], ["watch", "--once"], ["restore", "Latin"]),
        ):
            with self.subTest(typed):
                done = subprocess.run(
                    [sys.executable, "-c", "from rolecrawl import cli; cli.main()", *typed],
                    env=env, cwd=home, capture_output=True, encoding="utf-8", errors="replace", timeout=60, check=False,
                )  # fmt: skip
                self.assertNotIn("a bug", done.stderr)
                printed = done.stderr + ("" if typed == ["export"] else done.stdout)  # a CSV file has the name itself
                named += "2026-12-29" in printed
                at_a_terminal = re.sub(r"(?m)^\d{4}-\d\d-\d\d \S+ [A-Z]+ rolecrawl\.\w+: ", "", printed)  # off one
                self.assert_harmless(at_a_terminal)
                if typed[0] != "watch" and "--json" not in typed:
                    self.assertNotRegex(printed, r"(?m)^[ \t]")
                if typed[0] != "watch":  # a log has the rest of the name in a line that is set in
                    self.assertNotRegex(printed, rf"(?m)^\s*{FAKE}")
        self.assertGreater(named, 10)
        for log in (state / "rolecrawl" / "logs").glob("*.log"):
            for line in log.read_text(encoding="utf-8").split("\n"):
                with self.subTest(log.name, line=line):
                    self.assertNotRegex(line, rf"^\s?{FAKE}")
                    self.assertNotRegex(line, UNSHOWN)

    def note(self, path: Path, status: str, link: str = "") -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        files.write_text(
            path, f'---\ncompany: "Acme"\nrole: "Chef"\nstatus: "{status}"\nadvert: "{link}"\n---\n\nText\n'
        )
        self.long_ago(path)

    def long_ago(self, path: Path) -> None:
        """So that the watcher acts on it at its first look."""
        os.utime(path, (time.time() - 3600,) * 2)


if __name__ == "__main__":
    unittest.main()
