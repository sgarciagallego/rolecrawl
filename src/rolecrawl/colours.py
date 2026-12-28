"""What a page of setup is drawn in: the terminal's own colours, and grey that can be read (decision 0090).

A theme decides what each of a terminal's 16 colours looks like, and the person who reads it chose the theme. So a page
names those colours. A theme can still make one too faint for its background, as many light ones make yellow, and it
can draw faint text like any other. So the terminal is asked for its colours first. One with less contrast than WCAG
2.2 asks for is made darker or lighter until it has it, where the terminal can show more than its own 16.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import product

from . import ui

# How a piece of a page is drawn. The colours are ui.py's.
BOLD, RED, GREEN, YELLOW, CYAN = ui.BOLD, ui.RED, ui.GREEN, ui.YELLOW, ui.CYAN
GREY = "grey"  # what matters less: the keys at the foot, and suggestions that are not marked
EXAMPLE = "example"  # grey and in italics, so that nobody takes it for an answer
HERE = "here"  # the page you are on: cyan, with the background as its text
SHADE = "shade"  # halfway between the text and the background: for a picture, and too faint for words

READABLE = 4.5  # https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html
EASY = 7.0  # what grey has where there is room: https://www.w3.org/WAI/WCAG22/Understanding/contrast-enhanced.html
STEP = 1.5  # how many times the contrast of grey the text has, so that grey still looks grey

Colour = Sequence[int]  # red, green and blue, 0 to 255
WHITE, BLACK = (255, 255, 255), (0, 0, 0)
# What xterm draws, for a terminal with a light background that does not say what these look like.
USUAL: dict[str, Colour] = {RED: (205, 0, 0), GREEN: (0, 205, 0), YELLOW: (205, 205, 0), CYAN: (0, 205, 205)}
OWN_GREY = "90"  # "bright black", the grey of the 16
NUMBERS = {RED: "1", GREEN: "2", YELLOW: "3", CYAN: "6", OWN_GREY: "8"}  # what OSC 4 calls each
ASKED = "".join(f"\033]4;{n};?\033\\" for n in NUMBERS.values()) + "\033]10;?\033\\\033]11;?\033\\"
ANSWER = re.compile(r"\](1[01]|4;\d+);rgb:([0-9a-fA-F]{2,4}(?:/[0-9a-fA-F]{2,4}){2})")
# The 240 colours that no theme changes, by their number, for a terminal that takes no others: a cube, then greys.
LEVELS = (0, 95, 135, 175, 215, 255)
FIXED: Mapping[int, Colour] = dict(enumerate(product(LEVELS, repeat=3), 16)) | {
    232 + n: (8 + 10 * n,) * 3 for n in range(24)
}
EXACT, FEW, NONE = "exact", "few", "none"  # which colours a terminal can show besides its own 16


@dataclass(frozen=True)
class Look:
    """How text is styled on this terminal. `codes` has what to draw a colour with where its own code will not do."""

    styled: bool = False
    coloured: bool = False
    codes: Mapping[str, str] = field(default_factory=dict)

    def paint(self, text: str, how: str) -> str:
        """The text drawn so, or as it is where that cannot be done. Grey that nobody measured is left out."""
        grey = self.codes.get(GREY, "")
        code = {
            GREY: grey,
            EXAMPLE: f"{grey};3" if grey else "3",
            HERE: f"1;7;{self.codes.get(CYAN, CYAN)}" if self.coloured else "1;7",
        }.get(how, how)
        if not self.styled or not code or (how in USUAL and not self.coloured):
            return text
        return f"\033[{self.codes.get(code, code)}m{text}\033[0m"


def asked() -> str:
    """What to ask the terminal that stdout goes to, so that it says its colours. Nothing where none are wanted."""
    return ASKED if ui.coloured(sys.stdout) else ""


def of(said: str) -> Look:
    """The look for that terminal, from what it said."""
    styled, coloured = ui.styled(sys.stdout), ui.coloured(sys.stdout)
    return Look(styled, coloured, codes(said, others()) if coloured else {})


def others() -> str:
    """Which colours this terminal says it can show besides its own 16."""
    if os.environ.get("COLORTERM") in ("truecolor", "24bit"):
        return EXACT
    return FEW if "256color" in os.environ.get("TERM", "") else NONE  # as over SSH, which does not pass COLORTERM on


def codes(said: str, can: str = EXACT) -> dict[str, str]:
    """What to draw grey with, and each colour that is too faint, from what the terminal said. {} when it said nothing."""
    found = {m[1]: [int(part[:2], 16) for part in m[2].split("/")] for m in ANSWER.finditer(said)}
    text, back = found.get("10"), found.get("11")
    if not text or not back:
        return {}
    own_grey = found.get(f"4;{NUMBERS[OWN_GREY]}")
    half = [round((a + b) / 2) for a, b in zip(text, back, strict=True)]
    out = {GREY: grey(text, back, own_grey, can), SHADE: drawn(half, back, 1, can)}
    dark = contrast(WHITE, back) > contrast(BLACK, back)
    for code, usual in USUAL.items():
        own = found.get(f"4;{NUMBERS[code]}")
        if own is None and dark:
            continue  # unknown, and on a dark background the usual ones can be read
        if own is None or contrast(own, back) < READABLE:
            out[code] = drawn(readable(own or usual, WHITE if dark else BLACK, back, READABLE), back, READABLE, can)
    return {what: code for what, code in out.items() if code}


def grey(text: Colour, back: Colour, own: Colour | None, can: str = EXACT) -> str:
    """The theme's own grey where it is easy to read and quieter than the text. Otherwise one between text and background."""
    most = contrast(text, back)
    least = max(READABLE, min(EASY, most / STEP))
    if own and least <= contrast(own, back) < most:
        return OWN_GREY
    faint = [round(a + (b - a) * 0.9) for a, b in zip(text, back, strict=True)]
    return drawn(readable(faint, text, back, least), back, least, can)


def readable(colour: Colour, towards: Colour, back: Colour, least: float) -> Colour:
    """The colour, with as little of another in it as gives it this contrast with the background."""
    for part in range(0, 100, 2):
        mix = [round(a + (b - a) * part / 100) for a, b in zip(colour, towards, strict=True)]
        if contrast(mix, back) >= least:
            return mix
    return towards


def drawn(colour: Colour, back: Colour, least: float, can: str) -> str:
    """The code for a colour, or for the fixed one nearest to it that can be read as well. "" where there is none."""
    if can == EXACT:
        return "38;2;" + ";".join(map(str, colour))
    if can == NONE:
        return ""
    enough = min(least, contrast(colour, back))
    can_be_read = [n for n, fixed in FIXED.items() if contrast(fixed, back) >= enough]
    return f"38;5;{min(can_be_read, key=lambda n: sum((a - b) ** 2 for a, b in zip(FIXED[n], colour, strict=True)))}"


def contrast(one: Colour, other: Colour) -> float:
    """The contrast of two colours, from 1 to 21, by WCAG 2.2."""

    def light(colour: Colour) -> float:
        shares = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (c / 255 for c in colour)]
        return sum(share * weight for share, weight in zip(shares, (0.2126, 0.7152, 0.0722), strict=True))

    lighter, darker = sorted((light(one), light(other)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)
