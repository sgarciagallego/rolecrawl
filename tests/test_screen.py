"""Tests for screen.py on a real terminal: what each key is called, and what a kill or a closed window leaves behind."""

from __future__ import annotations

import contextlib
import errno
import os
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path
from unittest import mock

from rolecrawl import files
from rolecrawl.screen import RESIZED, STOP, Screen, cells, clip, laid, shown, tail, usable, wrapped
from tests import support
from tests.window import LAST, said

# Each program has the terminal to itself, as rolecrawl has when a person starts it. As it ends, it says how it leaves
# that: the parent cannot look on macOS, which takes the terminal away from whoever else has it.
OWN_TERMINAL = """
import atexit, fcntl, sys, termios
from pathlib import Path
fcntl.ioctl(0, termios.TIOCSCTTY, 0)
out = Path(sys.argv[1])
def modes():
    of = termios.tcgetattr(0)
    of[3] &= ~getattr(termios, "PENDIN", 0)  # which says only that something was typed meanwhile
    return of
before = modes()
atexit.register(lambda: out.with_name("left").write_text("same" if modes() == before else "changed", encoding="utf-8"))
from rolecrawl.pages import Line
from rolecrawl.screen import Pasted, Screen
"""
REST_IS_LONG = "from rolecrawl import screen\nscreen.REST = 20\n"  # so that a busy computer has time for it
NAMES = """
with Screen() as s:
    while (key := s.key()) != "q":
        out.open("a", encoding="utf-8").write((repr(str(key)) if isinstance(key, Pasted) else key) + "|")
"""
PAGE = """
with Screen() as s:
    out.write_text(Line("name", "Your name?").ask(s), encoding="utf-8")
"""
FILM = """
film = [(["one", "same"], SECONDS), (["two", "same"], SECONDS), (["three", "same"], SECONDS), (["last", "same"], 0)]
with Screen() as s:
    s.begin(["Title"], film, (40, 12))
    out.write_text(Line("name", "Your name?").ask(s), encoding="utf-8")
"""
SHOWN = b"\x1b[?25h"  # the cursor
PASTE_OFF = b"\x1b[?2004l"
SOON = 20  # seconds, for a computer that is busy: each wait ends as soon as what it waits for is there, or cannot be


class Program:
    """A program on a terminal of its own, with what it wrote there."""

    def __init__(self, code: str, folder: Path, answer: str | None = LAST, **env: str) -> None:
        import termios

        self.out, self.wrote, self.answer = folder / "out", b"", (answer or "").encode()
        self.out.write_text("", encoding="utf-8")
        self.ours, self.its = os.openpty()
        termios.tcsetwinsize(self.its, (30, 80))
        plain = {"PYTHONPATH": os.pathsep.join((str(files.SHIPPED.parent), os.environ.get("PYTHONPATH", "")))}
        plain |= {"TERM": "xterm-256color", "NO_COLOR": "1", "COLORTERM": "truecolor"}
        self.program = subprocess.Popen(
            [sys.executable, "-c", OWN_TERMINAL + code, str(self.out)],
            stdin=self.its,
            stdout=self.its,
            stderr=self.its,
            start_new_session=True,
            env=os.environ | plain | env,
        )

    def read(self, seconds: float) -> bool:
        """Take what it draws in this time. False when it draws nothing more."""
        if not select.select([self.ours], [], [], seconds)[0]:
            return False
        try:
            more = os.read(self.ours, 65536)
        except OSError:
            return False
        self.wrote += more
        if self.answer and b"\x1b[c" in self.wrote:
            self.type(self.answer)
            self.answer = b""
        return bool(more)

    def until(self, done: Callable[[], bool]) -> None:
        """Read what it draws until this is so."""
        end = time.monotonic() + SOON
        while not done():
            ended = self.program.poll() is not None
            if not self.read(0.01) and (ended or time.monotonic() > end) and not done():
                raise AssertionError(f"it ended with {self.program.poll()}, and wrote {self.wrote!r}")

    def draws(self, sign: bytes, times: int = 1) -> None:
        self.until(lambda: self.wrote.count(sign) >= times)

    def names(self, count: int) -> None:
        """Read until it has named this many keys."""
        self.until(lambda: self.out.read_text(encoding="utf-8").count("|") >= count)

    def type(self, data: bytes) -> None:
        os.write(self.ours, data)

    def end(self) -> int:
        """Its exit code, with all that it still wrote."""
        self.until(lambda: self.program.poll() is not None)
        while self.read(0):
            pass
        return self.program.wait()

    def close(self) -> None:
        with contextlib.suppress(ProcessLookupError):
            self.program.kill()
        self.program.wait()
        for end in (self.ours, self.its):
            with contextlib.suppress(OSError):
                os.close(end)


@support.posix_only("Windows has no termios, so setup asks line by line there")
class OnATerminal(unittest.TestCase):
    @contextlib.contextmanager
    def running(self, code: str, answer: str | None = LAST, **env: str) -> Iterator[Program]:
        with tempfile.TemporaryDirectory() as folder:
            program = Program(code, Path(folder), answer, **env)
            try:
                program.draws(b"\x1b[?2004h")
                yield program
            finally:
                program.close()

    def names(self, *typed: bytes, wait: str = "") -> list[str]:
        """What these keys are called, each sent by itself."""
        with self.running(f"from rolecrawl import screen\n{'screen.' * bool(wait)}{wait}\n{NAMES}") as program:
            for n, piece in enumerate(typed, 1):
                program.type(piece)
                program.names(n)
            program.type(b"q")
            self.assertEqual(program.end(), 0)
            return program.out.read_text(encoding="utf-8").split("|")[:-1]

    def left_as_it_was(self, program: Program) -> None:
        """The terminal takes keys as before, its cursor shows, and what comes next starts on a line of its own."""
        self.assertEqual(program.out.with_name("left").read_text(encoding="utf-8"), "same")
        self.assertIn(b"\r\n" + PASTE_OFF + SHOWN, program.wrote)

    def test_what_each_key_is_called(self) -> None:
        pairs = {
            **{
                b"a": "a",
                b"\r": "enter",
                b"\t": "tab",
                b"\x7f": "backspace",
                b"\x1b": "esc",
                b"\x03": STOP,
                b"\x04": STOP,
            },
            **{b"\x1b[A": "up", b"\x1bOB": "down", b"\x1b[Z": "backtab", b"\x1b[3~": "delete", b"\x15": "clear"},
            **{"é".encode(): "é", "日".encode(): "日", "👩".encode(): "👩"},
        }
        self.assertEqual(self.names(*pairs), list(pairs.values()))

    def test_keys_that_mean_nothing_here_type_nothing(self) -> None:
        for typed in (b"\x1bb", b"\x1b[1;5C", b"\x1bOP", b"\x1b[[A", b"\x1b[15~", b"\x00", b"\x1a", b"\x1b[?62;4c"):
            with self.subTest(typed):
                self.assertEqual(self.names(typed), [""])

    def test_a_letter_that_comes_in_two_parts_is_one(self) -> None:
        with self.running(NAMES) as program:
            whole = "é".encode()
            program.type(whole[:1])
            time.sleep(0.05)
            program.type(whole[1:] + b"q")
            self.assertEqual(program.end(), 0)
            self.assertEqual(program.out.read_text(encoding="utf-8"), "é|")

    def test_what_is_pasted_comes_as_one_text_that_presses_nothing(self) -> None:
        with self.running(NAMES) as program:
            program.type(b"\x1b[200~a\r\tb\x07\r\nq\xc2\xa0c\x1b[201~\rq")
            self.assertEqual(program.end(), 0)
            self.assertEqual(program.out.read_text(encoding="utf-8"), repr("a\n b\nq\u00a0c") + "|enter|")

    def test_a_paste_that_never_ends_is_taken_and_the_keys_work_again(self) -> None:
        self.assertEqual(self.names(b"\x1b[200~abc", b"\r", b"\x1b", wait="PASTING = 0.1"), ["'abc'", "enter", "esc"])
        self.assertEqual(self.names(b"\x1b[201~", b"\r"), ["", "enter"])  # its end, much too late
        self.assertEqual(self.names(b"\x1b[200~abc\x03", wait="PASTING = 20"), ["'abc'", STOP])

    def test_every_kind_of_line_break_in_a_paste_is_one(self) -> None:
        for typed in ("a\r\nb", "a\rb", "a\nb", "a\vb", "a\u2028b", "a\u2029b"):
            with self.subTest(ascii(typed)):
                self.assertEqual(self.names(f"\x1b[200~{typed}\x1b[201~".encode()), [repr("a\nb")])

    def test_a_key_that_comes_in_two_parts_is_one(self) -> None:
        for first, rest, name in (
            (b"\x1b[", b"A", "up"),
            (b"\x1b[20", b"0~ab\x1b[201~", "'ab'"),
            (b"\x1b]11;rgb:1e", b"/1e/2e\x07", ""),
        ):
            with self.subTest(first), self.running(REST_IS_LONG + NAMES) as program:
                program.type(first)
                time.sleep(0.15)  # longer than Esc waits for the rest of a key
                program.type(rest + b"q")
                self.assertEqual(program.end(), 0)
                self.assertEqual(program.out.read_text(encoding="utf-8"), f"{name}|")

    def test_the_answer_comes_back_and_the_terminal_is_as_it_was(self) -> None:
        with self.running(PAGE) as program:
            program.type("Zoë\r".encode())
            self.assertEqual(program.end(), 0)
            self.assertEqual(program.out.read_text(encoding="utf-8"), "Zoë")
            self.left_as_it_was(program)

    def test_a_kill_puts_the_terminal_back(self) -> None:
        for sign in (signal.SIGTERM, signal.SIGHUP):
            with self.subTest(sign.name), self.running(PAGE) as program:
                program.draws(b"Your name?")
                program.program.send_signal(sign)
                self.assertEqual(program.end(), 128 + sign)
                self.left_as_it_was(program)

    def test_ctrl_c_puts_the_terminal_back(self) -> None:
        with self.running(PAGE) as program:
            program.draws(b"Your name?")
            program.type(b"\x03")
            self.assertNotEqual(program.end(), 0)
            self.left_as_it_was(program)

    def test_a_fault_puts_the_terminal_back(self) -> None:
        drawn = "with Screen() as s:\n    s.draw(['a', 'b', 'c'], (0, 0))\n    raise SystemExit(7)\n"
        with self.running(drawn) as program:
            self.assertEqual(program.end(), 7)
            self.left_as_it_was(program)
            self.assertIn(b"\x1b[2B\r\n" + PASTE_OFF, program.wrote)  # under the page

    def test_a_kill_while_the_colours_are_asked_for_puts_the_terminal_back(self) -> None:
        for sign in (signal.SIGTERM, signal.SIGHUP):
            with self.subTest(sign.name), tempfile.TemporaryDirectory() as folder:
                program = Program(PAGE, Path(folder), None, NO_COLOR="")
                self.addCleanup(program.close)
                program.draws(b"\x1b[c")
                program.program.send_signal(sign)
                self.assertEqual(program.end(), 128 + sign)
                self.assertEqual(program.out.with_name("left").read_text(encoding="utf-8"), "same")

    def test_a_screen_leaves_no_file_open_and_no_handler_set(self) -> None:
        code = """
import os, signal
def held():
    return sorted(os.listdir("/dev/fd")), [signal.getsignal(n) for n in (signal.SIGTERM, signal.SIGHUP, signal.SIGWINCH)]
start = held()
for _ in range(3):
    with Screen():
        pass
out.write_text(str(held() == start), encoding="utf-8")
"""
        with self.running(code) as program:
            self.assertEqual(program.end(), 0)
            self.assertEqual(program.out.read_text(encoding="utf-8"), "True")

    def test_a_window_that_is_closed_ends_it(self) -> None:
        with self.running(PAGE) as program:
            program.draws(b"Your name?")
            os.close(program.its)
            os.close(program.ours)
            self.assertNotEqual(program.program.wait(SOON), 0)

    def test_a_terminal_that_has_gone_is_not_asked_for_ever(self) -> None:
        ours, its = os.openpty()
        woken, wake = os.pipe()
        for end in (its, woken, wake):
            self.addCleanup(os.close, end)
        screen = Screen()
        screen.terminal, screen.woken = its, woken
        os.close(ours)
        self.assertEqual(screen.key(), STOP)
        with mock.patch("os.read", side_effect=OSError(errno.EIO, "Input/output error")):
            self.assertEqual(screen.key(), STOP)

    def test_the_page_is_drawn_again_when_the_window_changes(self) -> None:
        import termios

        with self.running(PAGE) as program:
            program.draws(b"Your name?")
            termios.tcsetwinsize(program.ours, (30, 60))
            program.draws(b"Your name?", times=2)
            program.type(b"Zo\r")
            self.assertEqual(program.end(), 0)

    def test_many_new_sizes_at_once_stop_nothing(self) -> None:
        with self.running(
            "import signal\nwith Screen() as s:\n    [s.resized() for _ in range(200000)]\n" + PAGE
        ) as program:
            program.draws(b"Your name?")
            program.type(b"Zo\r")
            self.assertEqual(program.end(), 0)

    def test_what_is_typed_before_the_first_page_is_kept(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            program = Program(PAGE, Path(folder), said("Catppuccin Mocha"), NO_COLOR="")
            self.addCleanup(program.close)
            program.type(b"Zo")
            program.draws(b"Your name?")
            program.type(b"e\r")
            self.assertEqual(program.end(), 0)
            self.assertEqual(program.out.read_text(encoding="utf-8"), "Zoe")

    def test_xterm_is_known_by_its_name_as_it_cuts_its_lines_off(self) -> None:
        code = "with Screen() as s:\n    out.write_text(str(s.folds), encoding='utf-8')\n"
        for name, folds in (("XTerm(390)", "False"), ("VTE(7600)", "True"), ("tmux 3.6", "True")):
            with self.subTest(name), self.running(code, f"\x1bP>|{name}\x1b\\{LAST}") as program:
                self.assertEqual(program.end(), 0)
                self.assertEqual(program.out.read_text(encoding="utf-8"), folds)

    def test_a_terminal_that_cannot_be_written_to_ends_it_as_ctrl_c_does(self) -> None:
        with mock.patch.object(sys, "stdout", mock.Mock(flush=mock.Mock(side_effect=OSError(errno.EIO, "gone")))):
            self.assertRaises(KeyboardInterrupt, Screen().draw, ["a"])

    def test_colours_that_are_told_too_late_are_not_typed(self) -> None:
        with self.running(PAGE, None, NO_COLOR="") as program:  # which waits for them, and then goes on without
            program.draws(b"Your name?")
            program.type(said("Catppuccin Mocha").encode())
            program.type(b"Zo\r")
            self.assertEqual(program.end(), 0)
            self.assertEqual(program.out.read_text(encoding="utf-8"), "Zo")

    def test_the_terminal_s_own_colours_are_asked_for_and_used(self) -> None:
        with self.running(PAGE, said("Catppuccin Mocha", own_grey="a6a6/adad/c8c8"), NO_COLOR="") as program:
            program.draws(b"Your name?")
            self.assertIn(b"\x1b[1;7;36m name \x1b[0m", program.wrote)
            program.draws(b"\x1b[90mNext\x1b[0m")

    def film(self, seconds: float, before: str = "") -> contextlib.AbstractContextManager[Program]:
        return self.running(before + FILM.replace("SECONDS", str(seconds)))

    def test_a_film_moves_by_itself_and_only_the_lines_that_differ_are_drawn(self) -> None:
        with self.film(0.05) as program:
            program.draws(b"last")
            self.assertLess(program.wrote.index(b"Your name?"), program.wrote.index(b"two"))
            self.assertLess(program.wrote.index(b"two"), program.wrote.index(b"three"))
            self.assertEqual(program.wrote.count(b"same"), 1)
            program.type("Zoë\r".encode())
            self.assertEqual(program.end(), 0)
            self.assertEqual(program.out.read_text(encoding="utf-8"), "Zoë")
            self.left_as_it_was(program)

    def test_what_is_typed_or_pasted_ends_a_film_and_still_counts(self) -> None:
        for typed, name in ((b"Zo\r", "Zo"), (b"\x1b[200~Zo\x1b[201~\r", "Zo"), (b"\x1b[Da\r", "a")):
            with self.subTest(typed), self.film(20) as program:
                program.draws(b"Your name?")
                program.type(typed)
                self.assertEqual(program.end(), 0)
                self.assertEqual(program.out.read_text(encoding="utf-8"), name)
                self.assertIn(b"last", program.wrote)
                self.assertNotIn(b"two", program.wrote)

    def test_a_new_size_stops_a_film_where_it_is_and_the_page_is_drawn_again(self) -> None:
        import termios

        with self.film(20) as program:
            program.draws(b"Your name?")
            termios.tcsetwinsize(program.ours, (28, 70))
            program.draws(b"Your name?", times=2)
            program.type(b"Zo\r")
            self.assertEqual(program.end(), 0)
            self.assertNotIn(b"last", program.wrote)  # nobody knows which row it is on now

    def test_a_size_that_changed_and_changed_back_stops_a_film_too(self) -> None:
        import termios

        with self.film(20) as program:
            program.draws(b"Your name?")
            for rows, columns in ((20, 50), (30, 80)):
                termios.tcsetwinsize(program.ours, (rows, columns))
            program.draws(b"Your name?", times=2)
            program.type(b"Zo\r")
            self.assertEqual(program.end(), 0)
            self.assertNotIn(b"last", program.wrote)

    def test_a_terminal_that_draws_blocks_twice_as_wide_gets_no_film(self) -> None:
        for column, shown_there in ((3, False), (2, True)):
            with (
                self.subTest(column),
                self.film(0.01, "from rolecrawl import screen\nscreen.ANSWERS = 20\n") as program,
            ):
                program.draws(b"\x1b[6n")
                program.type(b"\x1b[7;%dR" % column + LAST.encode())
                program.draws(b"Your name?")
                program.type(b"Zo\r")
                self.assertEqual(program.end(), 0)
                self.assertEqual(b"one" in program.wrote, shown_there)
                self.assertEqual(program.out.read_text(encoding="utf-8"), "Zo")

    def test_a_fault_during_a_film_puts_the_terminal_back(self) -> None:
        fault = """
class Screen(Screen):
    def comes(self, seconds):
        if len(self.film) == 2:
            raise SystemExit(7)
        return super().comes(seconds)
"""
        with self.film(0.01, fault) as program:
            self.assertEqual(program.end(), 7)
            self.assertIn(b"three", program.wrote)
            self.left_as_it_was(program)

    def test_a_kill_or_a_closed_window_during_a_film_puts_the_terminal_back(self) -> None:
        with self.film(20) as program:
            program.draws(b"Your name?")
            program.program.send_signal(signal.SIGTERM)
            self.assertEqual(program.end(), 128 + signal.SIGTERM)
            self.left_as_it_was(program)
        with self.film(20) as program:
            program.draws(b"Your name?")
            os.close(program.its)
            os.close(program.ours)
            self.assertNotEqual(program.program.wait(SOON), 0)


class WhereItCanBeUsed(unittest.TestCase):
    """The pages are for a terminal that can show them. Anywhere else, setup asks line by line."""

    def usable(self, tty: bool = True, encoding: str = "utf-8", system: str = "linux", **env: str) -> bool:
        with (
            mock.patch.dict(os.environ, {"TERM": "xterm-256color", "ACCESSIBLE": ""} | env),
            mock.patch.object(sys, "platform", system),
            mock.patch.object(sys, "stdin", mock.Mock(isatty=lambda: tty)),
            mock.patch.object(sys, "stdout", mock.Mock(isatty=lambda: tty, encoding=encoding)),
        ):
            return usable()

    def test_a_terminal_with_the_signs_can_show_them(self) -> None:
        self.assertTrue(self.usable())
        self.assertTrue(self.usable(system="darwin"))
        for off in ("0", "false", "No", ""):
            self.assertTrue(self.usable(ACCESSIBLE=off))

    def test_whoever_wants_or_needs_plain_lines_gets_them(self) -> None:
        self.assertFalse(self.usable(ACCESSIBLE="1"))
        self.assertFalse(self.usable(TERM="dumb"))
        self.assertFalse(self.usable(tty=False))
        self.assertFalse(self.usable(system="win32"))
        self.assertFalse(self.usable(encoding="ascii"))
        self.assertFalse(self.usable(encoding="latin-1"))


class Columns(unittest.TestCase):
    """Text by the columns it takes."""

    def test_wide_letters_take_two_and_added_accents_none(self) -> None:
        for text, size in (("abc", 3), ("日本", 4), ("e\u0301", 1), ("👩", 2), ("", 0), ("a\u200cb", 2)):
            with self.subTest(text):
                self.assertEqual(cells(text), size)

    def test_a_piece_is_never_wider_than_its_room(self) -> None:
        for text in ("abcdef", "日本語日本語", "a日b本c", "👩👩👩"):
            for room in range(7):
                with self.subTest(text, room=room):
                    self.assertLessEqual(cells(clip(text, room)), room)
                    self.assertLessEqual(cells(tail(text, room)), room)

    def test_every_letter_is_on_one_line(self) -> None:
        for text in ("", "abcdef", "日本語日本語", "a日b本c" * 5):
            for room in (2, 3, 7):
                with self.subTest(text, room=room):
                    self.assertEqual("".join(text[a:b] for a, b in laid(text, room)), text)

    def test_a_long_path_goes_on_in_the_next_line(self) -> None:
        lines = wrapped("See /a/very/long/path here", 10)
        self.assertEqual("".join(lines).replace(" ", ""), "See/a/very/long/pathhere")
        self.assertLessEqual(max(map(len, lines)), 10)

    def test_what_would_move_the_cursor_is_not_shown(self) -> None:
        for text in ("a\nb", "\x1b[2J", "\u202egnp.exe", "\udcff", "\x7f"):
            with self.subTest(ascii(text)):
                self.assertEqual(shown(text), "")
        for text in ("می\u200cخواهم", "Data\u00a0Engineer", "Scan 9.41\u202fAM.pdf", "👩\u200d🍳"):
            with self.subTest(ascii(text)):
                self.assertEqual(shown(text), text)

    def test_a_window_that_says_no_size_has_the_usual_one(self) -> None:
        self.assertEqual(Screen().size(), (80, 24))
        self.assertNotEqual(RESIZED, STOP)


if __name__ == "__main__":
    unittest.main()
