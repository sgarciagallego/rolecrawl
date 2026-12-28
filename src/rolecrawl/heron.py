"""The heron that opens a first setup: it strikes at a fish, swallows it, and stands as the mark does (decision 0091).

Its frames are in data/heron.txt, one letter for each pixel, as scripts/draw_heron.py drew them. A letter says what the
pixel is part of, and this says what that looks like. A character is about twice as high as it is wide, so it holds two
pixels, one above the other. screen.py moves the film on, for as long as nobody types.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from itertools import groupby

from . import files
from .colours import CYAN, GREEN, OWN_GREY, SHADE, YELLOW, Look

WIDE, HIGH = 64, 18  # columns and rows
BLUE, MAGENTA = "34", "35"
TEXT = ""  # the colour of the terminal's text, which needs no code
COLOURS = {
    **{"H": TEXT, "D": SHADE, "B": YELLOW, "G": YELLOW, "g": SHADE},  # the heron, its shade, its bill and its legs
    **{"W": CYAN, "w": BLUE, "S": TEXT, "R": SHADE, "F": MAGENTA},  # the water, a splash, what it mirrors, and the fish
    **{"r": GREEN, "q": GREEN, "c": SHADE},  # the reeds and their heads
}


def film(look: Look) -> list[tuple[list[str], float]]:
    """Each picture, as its lines in this look, and how many seconds it stays."""
    own = {SHADE: OWN_GREY} | dict(look.codes)
    inks = {letter: own.get(colour, colour) if look.coloured else TEXT for letter, colour in COLOURS.items()}
    return [(list(lines(rows, inks, look)), seconds) for rows, seconds in frames()]


def frames() -> Iterator[tuple[list[str], float]]:
    """Each frame as it is in the file: its rows of letters, and how many seconds it stays."""
    _about, *blocks = files.read_text(files.SHIPPED / "data" / "heron.txt").split("\n\n")
    for block in blocks:
        milliseconds, *rows = block.split()
        yield rows, int(milliseconds) / 1000


def lines(rows: Sequence[str], inks: Mapping[str, str], look: Look) -> Iterator[str]:
    """These rows of pixels as lines of characters, all of the same width."""
    for upper, lower in zip(rows[::2], rows[1::2], strict=True):
        pairs = [character(inks.get(a), inks.get(b)) for a, b in zip(upper, lower, strict=True)]
        yield "".join(
            look.paint("".join(sign for _, sign in same), code)
            for code, same in groupby(pairs, key=lambda pair: pair[0])
        )


def character(upper: str | None, lower: str | None) -> tuple[str, str]:
    """What to draw two pixels with, a code and a sign. None is a pixel with nothing in it."""
    if upper == lower:
        return (TEXT, " ") if upper is None else (upper, "█")
    if upper is None or lower is None:
        return (upper or TEXT, "▀") if lower is None else (lower, "▄")
    if lower == TEXT:  # which can only be in front
        return behind(upper), "▄"
    return ";".join(filter(None, (upper, behind(lower)))), "▀"


def behind(code: str) -> str:
    """The code that has this colour as the background."""
    return f"4{code[1:]}" if code.startswith("3") else f"10{code[1:]}"
