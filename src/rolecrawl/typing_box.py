"""The box to type in on a page of setup: the text, the cursor, and what Tab makes of it (decision 0090).

It is the same on every page. The rest of the first match shows in grey, and Tab takes it. With several, they are listed,
and Tab, Shift+Tab, Up and Down go through them. While the list is open, Enter chooses and Esc closes it, as in W3C's
combobox (https://www.w3.org/WAI/ARIA/apg/patterns/combobox/). With none open, those keys are the page's.
"""

from __future__ import annotations

import os
import unicodedata
from collections.abc import Callable, Iterable
from pathlib import Path

from .screen import cells, clip, shown, tail

NO_MARKS = str.maketrans("łøđ", "lod")  # the letters whose mark Unicode does not hold apart


def alike(text: str) -> str:
    """The text as it is compared: without capitals, hyphens or accents, so that malmo finds Malmö."""
    text = text.casefold().replace("-", " ")
    if text.isascii():
        return text
    return "".join(c for c in unicodedata.normalize("NFKD", text.translate(NO_MARKS)) if not unicodedata.combining(c))


def begins(whole: str, typed: str, same: Callable[[str], str] = alike) -> bool:
    """Whether it goes on from what is typed, letter for letter. A space counts, so the grey starts where that ends."""
    return len(whole) > len(typed) and same(whole[: len(typed)]) == same(typed)


class Words:
    """What a box can complete from a list. The one to offer first is on top of it."""

    lists = ""  # what Tab does in an empty box, which is nothing

    def called(self, word: str) -> str:
        """What the open list shows for it."""
        return word

    def __init__(self, words: Iterable[str] = (), soon: int = 2) -> None:
        self.words = list(words)
        self.soon = soon  # letters that are typed before one is offered: with fewer, the first guess is mostly wrong
        self.had: list[str] = []  # answers that are given already, which are not offered

    def after(self, typed: str) -> list[str]:
        """Each that goes on from what is typed."""
        if len(typed) < self.soon:
            return []
        had = {alike(h) for h in self.had}
        return [word for word in self.words if begins(word, typed) and alike(word) not in had]

    def inside(self, typed: str) -> list[str]:  # noqa: ARG002, a folder has something inside, and a word has not
        return []

    def opens(self, typed: str) -> bool:  # noqa: ARG002, the same
        return False


class Paths(Words):
    """What a box can complete from the names in a folder: files with one of these endings, and folders."""

    def __init__(self, endings: tuple[str, ...] = ()) -> None:
        super().__init__()
        self.endings = endings  # none for a folder that is wanted, where only folders are listed
        self.lists = "List files" if endings else "List folders"

    def called(self, word: str) -> str:
        """The name alone, as the folder it is in is typed above it."""
        return word[word.rstrip("/").rfind("/") + 1 :]

    def after(self, typed: str) -> list[str]:
        return self.names(typed) if typed[typed.rfind("/") + 1 :] else []

    def inside(self, typed: str) -> list[str]:
        """All that a folder holds, or the home folder when nothing is typed."""
        text = typed or Path.home().as_posix()
        return self.names(text if text.endswith("/") else text + "/")

    def opens(self, typed: str) -> bool:
        """Whether Enter opens this rather than taking it: a folder, where a file is wanted."""
        return bool(self.endings) and is_folder(typed)

    def names(self, typed: str) -> list[str]:
        """The path with each name in its folder that starts so: files, then folders.

        Capitals need not match, as on macOS. The name's own replace what was typed, and one that matches them comes first.
        """
        if typed[0] in "'\"" or (typed[0] == "~" and "/" not in typed):
            return []
        start = typed[typed.rfind("/") + 1 :]
        folder, found = typed[: len(typed) - len(start)], []
        try:
            with os.scandir(real(folder or ".")) as names:
                for item in names:
                    is_dir = leads_to_a_folder(item)
                    name = item.name + "/" * is_dir
                    wanted = is_dir or name.lower().endswith(self.endings or ("/",))
                    hidden = name.startswith(".") and not start
                    if wanted and not hidden and shown(name) and begins(name, start, str.casefold):
                        found.append((is_dir, not name.startswith(start), name.casefold(), name))
        except (OSError, ValueError):
            return []
        return [folder + name for *_, name in sorted(found)]


def real(text: str) -> Path:
    """A path with ~ as the home folder. One that names nobody's home, such as ~x, stays as it is."""
    try:
        return Path(text).expanduser()
    except (RuntimeError, ValueError):
        return Path(text)


def is_folder(text: str) -> bool:
    try:
        return bool(text) and real(text).is_dir()
    except (OSError, ValueError):
        return False


def leads_to_a_folder(item: os.DirEntry[str]) -> bool:
    """Whether it is a folder or a link to one. A link that leads to itself is not, and hides nothing beside it."""
    try:
        return item.is_dir()
    except OSError:
        return False


class Box:
    """A box, with the answer typed so far."""

    def __init__(self, ends: Words | None = None, text: str = "") -> None:
        self.ends = ends or Words()
        self.text, self.at = text, len(text)
        self.menu: list[str] = []
        self.on = -1  # which one in the open list is marked, or none
        self.offers: list[str] = []

    def look(self) -> None:
        """Work out what Tab can add. Once each time the page is drawn."""
        self.offers = [] if self.menu or self.at < len(self.text) else self.ends.after(self.text)

    @property
    def grey(self) -> str:
        return self.offers[0][len(self.text) :] if self.offers else ""

    @property
    def tab(self) -> str:
        """What the foot of the page says that Tab does."""
        if self.menu:
            return "Move"
        if self.offers:
            return "Complete"
        return self.ends.lists if not self.text or is_folder(self.text) else ""

    @property
    def enter(self) -> str:
        """What Enter does here in place of the page's own, if anything."""
        if self.menu and self.on >= 0:
            return "Choose"
        return "Open" if not self.menu and self.ends.opens(self.text) else ""

    def put(self, text: str) -> None:
        self.text, self.at = text, len(text)

    def clear(self) -> None:
        self.put("")
        self.menu, self.on = [], -1

    def insert(self, text: str) -> None:
        """Put text in where the cursor is, however much it is. That closes the list."""
        self.menu, self.text = [], self.text[: self.at] + text + self.text[self.at :]
        self.at += len(text)

    def press(self, key: str) -> bool:
        """Do what a key does in a box. False when the key is the page's."""
        if key in ("tab", "backtab") or (self.menu and key in ("up", "down")):
            self.go(1 if key in ("tab", "down") else -1)
            return True
        if self.menu and key == "esc":
            self.menu = []
            return True
        if key == "enter":
            return self.choose()
        return self.edit(key)

    def go(self, step: int) -> None:
        """To the next in the list, or open one."""
        if self.menu:
            first = 0 if step > 0 else len(self.menu) - 1
            self.on = (self.on + step) % len(self.menu) if self.on >= 0 else first
            self.put(self.menu[self.on])
        elif self.offers and step > 0:
            found = self.offers
            self.put(found[0])
            self.menu, self.on = (found, 0) if len(found) > 1 else ([], -1)
        elif step > 0:
            self.unfold()

    def unfold(self) -> bool:
        """List what the folder in the box holds. False when there is nothing to list."""
        if not (found := self.ends.inside(self.text)):
            return False
        self.put(found[0].rstrip("/").rpartition("/")[0] + "/")
        self.menu, self.on = found, -1
        return True

    def choose(self) -> bool:
        """Take the one that is marked, and list what is in it when it is a folder and a file is wanted."""
        if self.menu and self.on < 0:
            return False
        chose, self.menu = bool(self.menu), []
        return bool(self.ends.opens(self.text) and self.unfold()) or chose

    def edit(self, key: str) -> bool:
        text, at = self.text, self.at
        moved = {"left": max(at - 1, 0), "right": min(at + 1, len(text)), "home": 0, "end": len(text)}
        if key in moved:
            at = moved[key]
        elif key == "backspace":
            text, at = text[: max(at - 1, 0)] + text[at:], max(at - 1, 0)
        elif key == "delete":
            text = text[:at] + text[at + 1 :]
        elif key == "clear":
            text, at = "", 0
        elif len(key) == 1:
            self.insert(key)
            return True
        else:
            return False
        self.menu, self.text, self.at = [], text, at
        return True

    def in_a_row(self, room: int) -> tuple[str, str, int]:
        """What one row shows of it: what is typed, the grey after it, and the column of the cursor."""
        before = tail(self.text[: self.at], room - 1)
        left = room - cells(before)
        if self.at < len(self.text):
            return before + clip(self.text[self.at :], left), "", cells(before)
        return before, clip(self.grey, left) if left > 1 else "", cells(before)
