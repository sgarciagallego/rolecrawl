"""The terminal as a page of setup uses it: one key at a time in, and lines that are drawn again in their place.

Linux and macOS only, as Windows has no termios. Setup asks line by line there (decision 0090).
"""

from __future__ import annotations

import codecs
import contextlib
import os
import re
import select
import signal
import sys
import textwrap
import time
import unicodedata
from collections.abc import Callable, Iterator
from types import FrameType
from typing import Any

from . import colours, ui

WIDEST = 88  # columns, as in ui.WIDTH
STOP = "stop"  # Ctrl+C, Ctrl+D, and a terminal that has gone
RESIZED = "resized"  # no key, but the page has to be drawn again
KEYS = {
    **{"\r": "enter", "\n": "enter", "\x7f": "backspace", "\b": "backspace", "\t": "tab", "\x03": STOP, "\x04": STOP},
    **{"\x1b": "esc", "\x01": "home", "\x05": "end", "\x15": "clear"},
    **{"\x1b[A": "up", "\x1b[B": "down", "\x1b[C": "right", "\x1b[D": "left", "\x1b[H": "home", "\x1b[F": "end"},
    **{"\x1bOA": "up", "\x1bOB": "down", "\x1bOC": "right", "\x1bOD": "left", "\x1b[3~": "delete", "\x1b[Z": "backtab"},
}
# An arrow and its like, what a slow terminal says of its colours after they were asked for, Alt with a letter, or a letter.
KEY = re.compile(
    r"\x1b(?:\[[\[?<>=]?[0-9;]*[A-Za-z~]|O[A-Za-z]|\][^\x07\x1b]*(?:\x07|\x1b\\)|P[^\x1b]*\x1b\\|[^\x1b\[\]O])|.", re.S
)
UNFINISHED = re.compile(r"\x1b(?:\[[\[?<>=]?[0-9;]*|O|\][^\x07\x1b]*\x1b?|P[^\x1b]*\x1b?)?")
ANSWER = re.compile(
    r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1bP[^\x1b]*\x1b\\|\x1b\[\?[0-9;]*c|\x1b\[\d+;\d+R"
)  # what a terminal says when it is asked
# What every page needs to know: the terminal's name (XTVERSION), then a question that every terminal answers. So one that
# does not know the others is not waited for.
NAME, LAST = "\033[>q", "\033[c"
LAST_ANSWER = re.compile(r"\x1b\[\?[0-9;]*c")
WHERE, IS_AT = "\033[6n", re.compile(r"\x1b\[\d+;(\d+)R")  # where the cursor is, and the column in what it answers
BLOCK = "▀"  # what a film is drawn with
CUTS = "\x1bP>|XTerm("  # xterm cuts its lines off when it is made narrower. Every other known one folds them anew
LINE_BREAK = re.compile(r"\r\n|[\n\v\f\r\x85\u2028\u2029]")  # Word has two of its own
PASTE, PASTED = "\x1b[200~", "\x1b[201~"  # what a terminal puts around pasted text, when it is asked to
CODE = re.compile(r"\033\[[0-9;]*m")
AT_ONCE, DONE = "\033[?2026h", "\033[?2026l"  # a terminal that knows these shows what is between them in one go
ESC_ALONE = 0.05  # seconds: Esc is a key by itself when nothing follows it so soon
REST = 0.5  # seconds for the rest of what has begun, which a slow connection can send in parts
PASTING = 5  # seconds for more of a paste, before it is taken as it is: what came later would press Enter
ANSWERS = 0.3  # seconds for a terminal to say its colours, which takes a few milliseconds on this computer
SIGNS = "●○■□›✓▶↑↓•"  # what the pages are drawn with
Handler = Callable[[int, FrameType | None], Any] | int | None


class Pasted(str):
    """Text that was pasted. It presses no key, so a line break in it is not Enter."""

    __slots__ = ()


def usable() -> bool:
    """Whether setup can ask on pages here. Where it cannot, and for whoever wants it so, it asks line by line."""
    plain = os.environ.get("ACCESSIBLE", "").casefold() not in ("", "0", "false", "no")
    shows = os.environ.get("TERM", "dumb") != "dumb" and bool(ui.symbol(SIGNS, "", sys.stdout))
    return sys.platform != "win32" and not plain and shows and sys.stdin.isatty() and sys.stdout.isatty()


class Screen:
    """Raw keys in, and one block of lines out that is drawn again where it was."""

    def __init__(self) -> None:
        self.terminal = -1
        self.before: list[Any] | None = None  # how the terminal was
        self.look = colours.Look()
        self.above = [""]  # the lines drawn last, down to the one the cursor is on, without their styles
        self.column = 0
        self.below = 0  # how many rows of them are under the cursor
        self.typing = False  # whether the cursor shows
        self.film: list[tuple[list[str], float]] = []  # the picture that shows, and those that are still to come
        self.under: list[str] = []  # the lines between it and the block
        self.filmed = (0, 0)  # the size of the window when it began
        self.drawn = 1  # how many columns the window had then
        self.folds = True  # whether a window made narrower folds the lines that are there
        self.waiting = ""  # what was typed and not taken yet
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.handlers: dict[int, Handler] = {}

    def __enter__(self) -> Screen:
        import termios
        import tty

        self.terminal = sys.stdin.fileno()
        self.woken, self.wake = os.pipe()
        os.set_blocking(self.wake, False)
        try:
            self.before = termios.tcgetattr(self.terminal)
            for ending in (signal.SIGTERM, signal.SIGHUP):  # a kill or a closed window puts the terminal back too
                self.handlers[ending] = signal.signal(ending, lambda number, _: sys.exit(128 + number))
            self.handlers[signal.SIGWINCH] = signal.signal(signal.SIGWINCH, self.resized)
            tty.setraw(self.terminal, termios.TCSADRAIN)
            said = self.ask(colours.asked() + NAME + LAST)
            self.look, self.folds = colours.of(said), CUTS not in said
            self.write("\033[?2004h")
        except BaseException:
            self.restore()
            raise
        return self

    def __exit__(self, *_: object) -> None:
        self.restore()

    def restore(self) -> None:
        """Put the terminal back as it was, with the cursor under what is drawn."""
        import termios

        if self.before is not None:
            with contextlib.suppress(OSError, termios.error):  # the window may be gone
                termios.tcsetattr(self.terminal, termios.TCSANOW, self.before)
            with contextlib.suppress(KeyboardInterrupt):  # and then nothing can be written there
                under = (f"\033[{self.below}B" if self.below else "") + "\n"
                self.write((under if self.above != [""] else "") + "\033[?2004l\033[?25h")
        for number, handler in self.handlers.items():
            signal.signal(number, signal.SIG_DFL if handler is None else handler)
        os.close(self.wake)
        os.close(self.woken)

    def resized(self, *_: object) -> None:
        with contextlib.suppress(BlockingIOError):  # it is full of these already
            os.write(self.wake, b".")

    @property
    def width(self) -> int:
        """How many columns a page may take."""
        return min(self.size()[0], WIDEST)

    @property
    def height(self) -> int:
        return self.size()[1]

    def size(self) -> tuple[int, int]:
        """The columns and rows of the window. One that says 0, as a serial line does, is taken to have the usual 80 by 24."""
        try:
            columns, rows = os.get_terminal_size(self.terminal)
        except (OSError, ValueError):  # the second on Windows
            columns, rows = 0, 0
        return columns or 80, rows or 24

    def ask(self, question: str) -> str:
        """What the terminal answers, until the last answer or the time is up. Keys pressed meanwhile are kept."""
        self.write(question)
        until = time.monotonic() + ANSWERS
        while not LAST_ANSWER.search(self.waiting) and self.more(max(until - time.monotonic(), 0)):
            pass
        said, self.waiting = self.waiting, ANSWER.sub("", self.waiting)
        return said

    @contextlib.contextmanager
    def working(self) -> Iterator[None]:
        """Let Ctrl+C stop what is going on, which is no page and so asks for no key.

        What is typed meanwhile is dropped: an Enter in it would answer the next page before anybody has read it.
        """
        import termios

        now = termios.tcgetattr(self.terminal)
        now[3] |= termios.ISIG
        termios.tcsetattr(self.terminal, termios.TCSANOW, now)
        try:
            yield
        finally:
            now[3] &= ~termios.ISIG
            with contextlib.suppress(OSError, termios.error):  # the window may be gone
                termios.tcsetattr(self.terminal, termios.TCSAFLUSH, now)
            self.waiting = ""

    def key(self) -> str:
        """The next key by its name, the character typed, or all that was pasted. "" for a key that means nothing here."""
        self.play()
        while not self.waiting:
            ready, _, _ = select.select([self.terminal, self.woken], [], [])
            if self.woken in ready:
                os.read(self.woken, 4096)
                return RESIZED
            if not self.read():
                return STOP
        while UNFINISHED.fullmatch(self.waiting) and self.more(ESC_ALONE if self.waiting == "\x1b" else REST):
            pass
        found = KEY.match(self.waiting)
        typed = found[0] if found else self.waiting[0]
        self.waiting = self.waiting[len(typed) :]
        return self.pasted() if typed == PASTE else KEYS.get(typed, shown(typed))

    def pasted(self) -> Pasted:
        """What was pasted, with "\\n" for each line break. Ctrl+C ends the wait for a terminal that never says it is all."""
        while PASTED not in self.waiting and "\x03" not in self.waiting and self.more(PASTING):
            pass
        text, end, rest = self.waiting.partition(PASTED if PASTED in self.waiting else "\x03")
        self.waiting = rest if end == PASTED else end + rest
        lines = LINE_BREAK.split(text.replace("\t", " "))
        return Pasted("\n".join("".join(map(shown, line)) for line in lines))

    def more(self, seconds: float) -> bool:
        """Take what comes in this time. False when nothing does."""
        return bool(select.select([self.terminal], [], [], seconds)[0]) and self.read()

    def read(self) -> bool:
        """Take what is typed. False when the terminal has gone, which would otherwise be asked for ever."""
        try:
            data = os.read(self.terminal, 4096)
        except OSError:
            return False
        self.waiting += self.decoder.decode(data)
        return bool(data)

    def draw(self, lines: list[str], at: tuple[int, int] | None = None) -> None:
        """Draw the block where the last one was, with the cursor `at` a row and a column, or hidden."""
        out = "\033[?25l" + up(self.rows_above()) + "\r\033[J" + "\r\n".join(lines)
        row, column = at or (len(lines) - 1, cells(CODE.sub("", lines[-1])))
        self.drawn = self.size()[0]
        self.above, self.column = [CODE.sub("", line) for line in lines[: row + 1]], min(column, self.drawn - 1)
        self.below = self.rows(lines) - 1 - self.rows_above()
        self.typing = at is not None
        if at:
            right = f"\033[{self.column}C" if self.column else ""
            out += up(self.below) + "\r" + right + "\033[?25h"
        else:
            self.below = 0
        self.write(out)

    def rows(self, lines: list[str]) -> int:
        """How many rows these take in the window as it is now."""
        return folded(lines, self.size()[0])

    def rows_above(self) -> int:
        """How many rows the cursor is under the top of the block. A window made narrower may have folded its lines."""
        columns = self.size()[0] if self.folds else self.drawn  # which it was then, where the lines are cut off
        return folded(self.above[:-1], columns) + self.column // columns

    def leave(self, lines: list[str]) -> None:
        """Draw the block for the last time, and start the next one an empty line below it."""
        self.draw([*lines, "", ""])
        self.above = [""]

    def begin(self, lines: list[str], film: list[tuple[list[str], float]], room: tuple[int, int]) -> None:
        """Leave these as the first lines. In a window of at least this many columns and rows, a film goes above them.

        It moves on while the first page waits for a key.
        """
        self.filmed = self.size()
        roomy = all(has >= needs for has, needs in zip(self.filmed, room, strict=True))
        self.film = film if film and roomy and self.columns_of(BLOCK) == 1 else []
        self.under = ["", *lines, ""]
        self.leave([*self.film[0][0], "", *lines] if self.film else lines)

    def columns_of(self, sign: str) -> int:
        """How many columns this sign takes here. Some terminals are set to draw it as wide as a Chinese letter."""
        found = IS_AT.search(self.ask(f"\r{sign}{WHERE}{LAST}"))
        self.write("\r\033[K")
        return int(found[1]) - 1 if found else 1

    def play(self) -> None:
        """Show the film to its end. A key takes it to its last picture at once, and still counts."""
        until = time.monotonic()
        while len(self.film) > 1:
            until += self.film[0][1]
            if self.waiting or self.comes(until - time.monotonic()):
                del self.film[1:-1]
            self.next_picture()
        self.film = []

    def comes(self, seconds: float) -> bool:
        """Whether something comes in this time: a key, or a new size of the window. It is not taken yet."""
        return bool(select.select([self.terminal, self.woken], [], [], max(seconds, 0))[0])

    def moved(self) -> bool:
        """Whether the window has had another size since the film began."""
        return self.size() != self.filmed or bool(select.select([self.woken], [], [], 0)[0])

    def next_picture(self) -> None:
        """Draw the lines that differ, and return to where somebody types.

        A new size of the window ends the film as it is. Some terminals, such as tmux, then move a row out of the window
        that still had room, so nobody knows where the picture is.
        """
        (before, _), (now, _), *_ = self.film
        del self.film[0]
        if self.moved():
            self.film = []
            return
        back = self.rows_above() + self.rows(self.under)
        changed = "".join(("" if new == old else new) + "\r\n" for old, new in zip(before, now, strict=True))
        right = f"\033[{self.column}C" if self.column else ""
        cursor = "\033[?25h" if self.typing else ""
        self.write(f"{AT_ONCE}\033[?25l{up(back + len(now))}\r{changed}\033[{back}B{right}{cursor}{DONE}")

    def take_back(self, lines: list[str]) -> None:
        """Take this block off the screen, and the one before it, which was left as these lines."""
        before = (self.rows(lines) if self.folds else len(lines)) + 1
        self.write(up(self.rows_above() + before) + "\r\033[J")
        self.above, self.column, self.below = [""], 0, 0

    def write(self, text: str) -> None:
        """Send it to the terminal. One that has gone ends setup as Ctrl+C does."""
        try:
            sys.stdout.write(text)
            sys.stdout.flush()
        except OSError:
            raise KeyboardInterrupt from None


def shown(text: str) -> str:
    """The text, or nothing when it holds what would move the cursor or turn the line around.

    Every kind of space is kept, as macOS puts odd ones in file names. So are the two letters of no width that Persian
    and joined emoji are written with (U+200C and U+200D).
    """
    fine = all(c.isprintable() or c in "\u200c\u200d" or unicodedata.category(c) == "Zs" for c in text)
    return text if fine else ""


def up(rows: int) -> str:
    return f"\033[{rows}A" if rows > 0 else ""


def folded(lines: list[str], columns: int) -> int:
    """How many rows these take in a window with this many columns."""
    return sum(max(0, cells(CODE.sub("", line)) - 1) // columns + 1 for line in lines)


# ---------- text, by the columns it takes ----------


def cells(text: str) -> int:
    """How many columns it takes: Chinese and emoji take two each, and an accent that is added to a letter none."""
    if text.isascii():
        return len(text)
    return sum(
        0 if unicodedata.category(c) in ("Mn", "Me", "Cf") else 2 if unicodedata.east_asian_width(c) in "WF" else 1
        for c in text
    )


def laid(text: str, room: int) -> list[tuple[int, int]]:
    """Where each line of it starts and ends, with `room` columns to a line."""
    out, start, used = [], 0, 0
    for n, c in enumerate(text):
        if used + (size := cells(c)) > max(room, 1):
            out.append((start, n))
            start, used = n, 0
        used += size
    return [*out, (start, len(text))]


def clip(text: str, room: int) -> str:
    """As much of its start as fits."""
    return text[: laid(text, room)[0][1]] if room > 0 else ""


def tail(text: str, room: int) -> str:
    """As much of its end as fits, as a box shows the part that is being typed."""
    start, used = len(text), 0
    while start and used + (size := cells(text[start - 1])) <= room:
        start, used = start - 1, used + size
    return text[start:]


def wrapped(text: str, room: int) -> list[str]:
    """The text in lines of this many columns. A word that is longer, such as a path, goes on in the next."""
    lines = textwrap.wrap(text, max(room, 8), break_on_hyphens=False) or [""]
    return [line[a:b] for line in lines for a, b in laid(line, room)]
