"""A terminal for the tests of setup's pages: it gives the keys, and holds what is drawn as a real one would.

It knows the few codes that screen.py writes. So a test can look at the whole window after each key, and not only at what
was sent to it: a line that is left behind, or one that is drawn over the question before, is seen here.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Iterable, Iterator, Mapping
from itertools import chain, pairwise

from rolecrawl.colours import Look
from rolecrawl.screen import CODE, RESIZED, Pasted, Screen, cells, shown

NAMED = {"↑": "up", "↓": "down", "←": "left", "→": "right", "\t": "tab", "\b": "backspace", "\n": "enter", "!": "esc"}
LAST = "\033[?62;4c"  # what every terminal answers
PIECE = re.compile(r"\033\[\??([0-9;]*)([A-Za-z])|(.)", re.S)
SIZE = re.compile(r"(\d+)x(\d+)")
LEAST = 25  # columns: in a narrower window a line may be folded


def keys(typed: str) -> list[str]:
    """Keys as they are typed. ↑ ↓ ← → are the arrows and ! is Esc. {name} is any other key, and {60x20} a new size."""
    return [p[1:-1] if len(p) > 1 else NAMED.get(p, p) for p in re.findall(r"\{[^}]+\}|.", typed, re.S)]


class Grid:
    """The rows of a terminal, those that have left the window at the top included."""

    def __init__(self, columns: int, rows: int, folds: bool = True) -> None:
        self.columns, self.height, self.folds = columns, rows, folds
        self.rows: list[list[str]] = [[]]
        self.folded = [False]  # whether each row goes on from the one above it
        self.row = self.column = 0

    @property
    def top(self) -> int:
        """The first row that is in the window."""
        return max(0, len(self.rows) - self.height)

    def feed(self, text: str) -> None:
        for piece in PIECE.finditer(text):
            count, code, letter = piece.groups()
            if letter:
                self.put(letter)
            elif code == "A":
                self.row = max(self.top, self.row - int(count or 1))
            elif code == "B":
                self.row = min(max(self.row, self.top + self.height - 1), self.row + int(count or 1))
                self.rows += [[] for _ in range(self.row + 1 - len(self.rows))]
                self.folded += [False for _ in range(self.row + 1 - len(self.folded))]
            elif code == "C":
                self.column = min(self.columns - 1, self.column + int(count or 1))
            elif code == "J":
                self.rows[self.row] = self.rows[self.row][: self.column]
                self.rows[self.row + 1 :] = [[] for _ in self.rows[self.row + 1 :]]
                self.folded[self.row + 1 :] = [False for _ in self.folded[self.row + 1 :]]
            elif code not in "mhl":
                raise AssertionError(f"a code this terminal does not know: {piece[0]!r}")

    def put(self, letter: str) -> None:
        if letter == "\r":
            self.column = 0
        elif letter == "\n":
            self.down(False)
        elif size := cells(letter):
            if self.column + size > self.columns:
                self.down(True)
                self.column = 0
            row = self.rows[self.row]
            row += [" "] * (self.column - len(row))
            row[self.column : self.column + size] = [letter, *[""] * (size - 1)]
            self.column += size
        elif self.column:
            self.rows[self.row][self.column - 1] += letter

    def down(self, folded: bool) -> None:
        self.row += 1
        if self.row == len(self.rows):
            self.rows.append([])
            self.folded.append(folded)
        self.folded[self.row] = folded

    def resize(self, columns: int, rows: int) -> None:
        """Fold each line anew, with the cursor on the letter it was on, as most terminals do. xterm cuts them off."""
        if not self.folds:
            self.rows = [row[:columns] for row in self.rows]
            self.columns, self.height, self.column = columns, rows, min(self.column, columns - 1)
            return
        starts = [n for n, folded in enumerate(self.folded) if not folded]
        lines: list[list[str]] = []
        at, old = (0, 0), self.columns
        for start, end in pairwise([*starts, len(self.rows)]):
            if start <= self.row < end:
                at = (len(lines), (self.row - start) * old + self.column)
            lines.append([cell for row in self.rows[start:end] for cell in row])
        self.rows, self.folded = [], []
        for n, line in enumerate(lines):
            if n == at[0]:
                self.row, self.column = len(self.rows) + at[1] // columns, at[1] % columns
            longest = max(len(line), at[1] + 1 if n == at[0] else 1)
            for start in range(0, longest, columns):
                self.rows.append(line[start : start + columns])
                self.folded.append(start > 0)
        while len(self.rows) > rows and not self.rows[-1] and self.row < len(self.rows) - 1:  # empty ones go first
            self.rows.pop()
            self.folded.pop()
        self.columns, self.height = columns, rows

    def text(self) -> list[str]:
        return ["".join(row).rstrip() for row in self.rows]


class Window(Screen):
    """In the place of Screen. It holds each page it is given to what must be true of every one."""

    def __init__(
        self,
        typed: str | Iterable[str] = "",
        columns: int = 80,
        rows: int = 30,
        look: Look | None = None,
        folds: bool = True,
        pictures: int = 0,
    ) -> None:
        super().__init__()
        self.folds, self.pictures = folds, pictures  # how many more of a film are seen before the first key is pressed
        self.pressed = iter(keys(typed) if isinstance(typed, str) else typed)
        self.grid, self.look = Grid(columns, rows, folds), look or Look()
        self.pages: list[list[str]] = []  # each as it was drawn, with its styles
        self.kept: list[str] = []  # what finished questions left above
        self.resized_once = False
        self.low = False  # whether a part ever left the window at the top, where no program can take it back

    def size(self) -> tuple[int, int]:
        return self.grid.columns, self.grid.height

    def comes(self, seconds: float) -> bool:
        assert seconds < 3, "the film takes too long"
        self.pictures -= 1
        if self.pictures < 0:
            self.pressed = chain([self.sized(key) for key in [next(self.pressed, "")] if key], self.pressed)
        return self.pictures < 0

    def moved(self) -> bool:
        return self.resized_once

    def columns_of(self, sign: str) -> int:
        return cells(sign)

    def sized(self, key: str) -> str:
        """The key, or the news of a new size, which the window has before anybody hears of it."""
        if not (size := SIZE.fullmatch(key)):
            return key
        self.resized_once = True
        self.grid.resize(int(size[1]), int(size[2]))
        self.kept = self.kept if self.folds else [line[: self.grid.columns] for line in self.kept]
        self.low = self.low or self.grid.top > 0
        return RESIZED

    def next_picture(self) -> None:
        """One more of a film. Only the picture changes, and the cursor is back where it was."""
        now = [CODE.sub("", line).rstrip() for line in self.film[1][0]]
        before, at = self.grid.text(), (self.grid.row, self.grid.column)
        super().next_picture()
        if self.film:
            before[: len(now)] = self.kept[: len(now)] = now
        assert self.grid.text() == before, "more than the picture changed"
        assert (self.grid.row, self.grid.column) == at, "the cursor is not where it was"

    def key(self) -> str:
        self.play()
        key = next(self.pressed)
        if isinstance(key, Pasted):
            return key
        key = self.sized(key)
        return key if len(key) > 1 else shown(key)

    def write(self, text: str) -> None:
        self.grid.feed(text)

    @contextlib.contextmanager
    def working(self) -> Iterator[None]:
        yield

    def draw(self, lines: list[str], at: tuple[int, int] | None = None) -> None:
        super().draw(lines, at)
        self.pages.append(lines)
        plain = [CODE.sub("", line) for line in lines]
        assert plain, "nothing is drawn"
        for line in plain:
            assert not line or shown(line), f"a line that the terminal would not show as it is: {line!r}"
        self.low = self.low or self.rows(self.kept) + self.rows(plain) >= self.grid.height
        if self.grid.columns < LEAST:
            return
        for line in plain:
            assert cells(line) <= self.width, f"{cells(line)} columns in {self.width}: {line!r}"
        self.whole(plain, at or (len(lines) - 1, min(cells(plain[-1]), self.grid.columns - 1)))

    def leave(self, lines: list[str]) -> None:
        super().leave(lines)
        self.kept += [*(CODE.sub("", line).rstrip() for line in lines), ""]

    def take_back(self, lines: list[str]) -> None:
        super().take_back(lines)
        self.kept = self.kept[: -len(lines) - 1]

    def whole(self, plain: list[str], at: tuple[int, int]) -> None:
        """The window shows this page, once, with the cursor where it should be and nothing left behind."""
        shown, start = self.grid.text(), self.grid.row - at[0]
        column = min(self.grid.column, self.grid.columns - 1)  # after a line that fills the window, it waits there
        assert column == min(at[1], self.grid.columns - 1), f"the cursor is in column {column}, not {at[1]}"
        for n, line in enumerate(plain, start):
            if n >= self.grid.top:
                assert shown[n] == line.rstrip(), f"row {n} shows {shown[n]!r}, not {line!r}"
        assert not any(shown[start + len(plain) :]), f"left under the page: {shown[start + len(plain) :]}"
        if not self.low:
            across = self.grid.columns
            above = [line[n : n + across].rstrip() for line in self.kept for n in range(0, max(1, len(line)), across)]
            assert shown[:start] == above, f"above the page is {shown[:start]}, not {above}"

    def last(self) -> str:
        """The page as it is now, without the spaces that line it up."""
        return "\n".join(CODE.sub("", line).strip() for line in self.pages[-1] if CODE.sub("", line).strip())


# Text, background, and red, green, yellow and cyan, as each theme has them.
THEMES: Mapping[str, tuple[tuple[int, int, int], ...]] = {
    "Catppuccin Mocha": (
        *((205, 214, 244), (30, 30, 46)),
        *((243, 139, 168), (166, 227, 161), (249, 226, 175), (137, 220, 235)),
    ),
    "Catppuccin Latte": (
        *((76, 79, 105), (239, 241, 245)),
        *((210, 15, 57), (64, 160, 43), (223, 142, 29), (4, 165, 229)),
    ),
    "Solarized Dark": (
        *((131, 148, 150), (0, 43, 54)),
        *((220, 50, 47), (133, 153, 0), (181, 137, 0), (42, 161, 152)),
    ),
    "Solarized Light": (
        *((101, 123, 131), (253, 246, 227)),
        *((220, 50, 47), (133, 153, 0), (181, 137, 0), (42, 161, 152)),
    ),
    "xterm, light": ((0, 0, 0), (255, 255, 255), (205, 0, 0), (0, 205, 0), (205, 205, 0), (0, 205, 205)),
    "xterm, dark": ((229, 229, 229), (0, 0, 0), (205, 0, 0), (0, 205, 0), (205, 205, 0), (0, 205, 205)),
}


def said(theme: str, palette: bool = True, own_grey: str = "") -> str:
    """What a terminal with this theme answers when it is asked for its colours. `own_grey` is such as a6a6/adad/c8c8."""
    text, back, *colours = THEMES[theme]
    named = {"10": text, "11": back} | (
        dict(zip(("4;1", "4;2", "4;3", "4;6"), colours, strict=True)) if palette else {}
    )
    answers = {name: "/".join(f"{v:02x}{v:02x}" for v in colour) for name, colour in named.items()}
    answers |= {"4;8": own_grey} if own_grey else {}
    return "".join(f"\033]{name};rgb:{colour}\033\\" for name, colour in answers.items()) + LAST
