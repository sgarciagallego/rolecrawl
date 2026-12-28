"""Tests for heron.py: the frames are what the script draws, and each is whole in every look."""

from __future__ import annotations

import importlib.util
import re
import sys
import unittest
from types import ModuleType

from rolecrawl import files, heron
from rolecrawl.colours import FEW, NONE, OWN_GREY, SHADE, Look, codes
from rolecrawl.screen import CODE, cells
from tests.window import THEMES, said


def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("draw_heron", files.ROOT / "scripts" / "draw_heron.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # before Python 3.15, a dataclass looks for its own module there
    spec.loader.exec_module(module)
    return module


class Frames(unittest.TestCase):
    def test_they_are_what_the_script_draws(self) -> None:
        drawn = script()
        kept = (files.SHIPPED / "data" / "heron.txt").read_text(encoding="utf-8")
        self.assertTrue(kept == drawn.text(drawn.film()), "run python3 scripts/draw_heron.py")

    def test_each_has_the_same_size_and_only_letters_that_have_a_colour(self) -> None:
        for n, (rows, _) in enumerate(heron.frames()):
            with self.subTest(n):
                self.assertEqual((len(rows), {len(row) for row in rows}), (heron.HIGH * 2, {heron.WIDE}))
                self.assertLessEqual(set("".join(rows)), {".", *heron.COLOURS})

    def test_it_takes_less_than_three_seconds(self) -> None:
        self.assertLess(sum(seconds for _, seconds in heron.frames()), 3)

    def test_the_fish_is_there_until_it_is_swallowed(self) -> None:
        seen = ["F" in "".join(rows) for rows, _ in heron.frames()]
        self.assertTrue(seen[0])
        self.assertFalse(seen[-1])


class Drawn(unittest.TestCase):
    LOOKS = (
        Look(),
        Look(styled=True),
        Look(styled=True, coloured=True),
        *(Look(True, True, codes(said(theme), can)) for theme in THEMES for can in ("exact", FEW, NONE)),
    )

    def test_every_line_is_as_wide_as_the_picture_in_every_look(self) -> None:
        for look in self.LOOKS:
            for lines, _ in heron.film(look):
                self.assertEqual([cells(CODE.sub("", line)) for line in lines], [heron.WIDE] * heron.HIGH)

    def test_the_shape_is_the_same_without_colour_and_has_no_codes(self) -> None:
        plain = heron.film(Look(styled=True))
        self.assertNotIn("\033", "".join(plain[-1][0]))
        inked = dict.fromkeys(heron.COLOURS, "#") | {".": " "}
        rows, _ = list(heron.frames())[-1]
        self.assertEqual(
            [[c in "█▀" for c in line] for line in plain[-1][0]], [[inked[c] == "#" for c in row] for row in rows[::2]]
        )

    def test_the_colours_are_the_terminal_s_own_with_a_shade_between_text_and_background(self) -> None:
        mocha = codes(said("Catppuccin Mocha"))
        for look, shade in (
            (Look(True, True, mocha), mocha[SHADE]),
            (Look(True, True, codes(said("Catppuccin Mocha"), NONE)), OWN_GREY),
            (Look(True, True), OWN_GREY),
        ):
            used = "".join("".join(lines) for lines, _ in heron.film(look))
            self.assertIn(f"\033[{shade}m", used)
            for drawn_in in (shade, heron.behind(shade)):  # which is the only one that is not the terminal's own
                used = used.replace(drawn_in, "0")
            found = {part for code in re.findall(r"\033\[([0-9;]+)m", used) for part in code.split(";")}
            self.assertLessEqual(found, {"0", *map(str, range(32, 37)), *map(str, range(42, 47))})

    def test_two_pixels_share_a_character(self) -> None:
        for upper, lower, drawn in (
            (None, None, ("", " ")),
            ("33", "33", ("33", "█")),
            ("33", None, ("33", "▀")),
            (None, "33", ("33", "▄")),
            ("33", "36", ("33;46", "▀")),
            ("", "33", ("43", "▀")),
            ("90", "", ("100", "▄")),
            ("38;2;1;2;3", "38;5;8", ("38;2;1;2;3;48;5;8", "▀")),
            ("", None, ("", "▀")),
        ):
            with self.subTest(upper=upper, lower=lower):
                self.assertEqual(heron.character(upper, lower), drawn)


if __name__ == "__main__":
    unittest.main()
