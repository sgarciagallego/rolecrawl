"""Tests for colours.py: every colour can be read in every theme, and stays the theme's own where it can."""

from __future__ import annotations

import os
import re
import sys
import unittest
from unittest import mock

from rolecrawl import colours
from rolecrawl.colours import (
    CYAN,
    EASY,
    EXAMPLE,
    GREEN,
    GREY,
    HERE,
    READABLE,
    RED,
    SHADE,
    STEP,
    YELLOW,
    Look,
    codes,
    contrast,
)
from tests.window import THEMES, said

NAMES = (RED, GREEN, YELLOW, CYAN)


def exact(code: str) -> list[int]:
    """The colour in a code such as 38;2;1;2;3."""
    return [int(part) for part in code.split(";")[2:5]]


class Readable(unittest.TestCase):
    def test_every_colour_has_the_contrast_of_wcag_in_every_theme(self) -> None:
        for theme, (_, back, *own) in THEMES.items():
            found = codes(said(theme))
            for name, colour in zip(NAMES, own, strict=True):
                with self.subTest(theme, colour=name):
                    drawn = exact(found[name]) if name in found else colour
                    self.assertGreaterEqual(contrast(drawn, back), READABLE)

    def test_a_light_terminal_that_does_not_say_what_its_colours_are_can_be_read_too(self) -> None:
        found = codes(said("xterm, light", palette=False))
        for name in NAMES:
            self.assertGreaterEqual(contrast(exact(found[name]), (255, 255, 255)), READABLE)

    def test_a_colour_that_can_be_read_stays_the_theme_s_own(self) -> None:
        self.assertEqual(set(codes(said("Catppuccin Mocha"))), {GREY, SHADE})
        self.assertEqual(set(codes(said("xterm, dark", palette=False))), {GREY, SHADE})

    def test_contrast_is_as_wcag_works_it_out(self) -> None:
        self.assertAlmostEqual(contrast((0, 0, 0), (255, 255, 255)), 21)
        self.assertAlmostEqual(contrast((119, 119, 119), (255, 255, 255)), 4.48, 2)
        self.assertEqual(contrast((9, 9, 9), (9, 9, 9)), 1)


class Grey(unittest.TestCase):
    def test_it_is_as_easy_to_read_as_the_theme_leaves_room_for(self) -> None:
        for theme, (text, back, *_) in THEMES.items():
            grey, most = exact(codes(said(theme))[GREY]), contrast(text, back)
            with self.subTest(theme):
                self.assertGreaterEqual(contrast(grey, back), min(most, max(READABLE, min(EASY, most / STEP))))
                if most >= READABLE * STEP:
                    self.assertGreater(most / contrast(grey, back), 1.4, "it no longer looks grey")

    def test_the_theme_s_own_is_used_when_it_is_easy_to_read_and_quieter_than_the_text(self) -> None:
        for theme, own, used in (
            ("Catppuccin Mocha", "a6a6/adad/c8c8", True),
            ("Catppuccin Latte", "5a5a/5d5d/7676", True),
            ("Catppuccin Mocha", "6c6c/7070/8686", False),
            ("Catppuccin Mocha", "1e1e/1e1e/2e2e", False),
            ("Catppuccin Mocha", "ffff/ffff/ffff", False),
        ):
            with self.subTest(theme, own=own):
                self.assertEqual(codes(said(theme, own_grey=own))[GREY] == colours.OWN_GREY, used)


class Shade(unittest.TestCase):
    def test_it_is_seen_on_the_background_and_told_from_the_text_in_every_theme(self) -> None:
        for theme, (text, back, *_) in THEMES.items():
            with self.subTest(theme):
                shade = exact(codes(said(theme))[SHADE])
                self.assertGreater(contrast(shade, back), 1.5)
                self.assertGreater(contrast(text, shade), 1.5)

    def test_a_terminal_with_only_its_own_colours_gets_none(self) -> None:
        self.assertNotIn(SHADE, codes(said("Catppuccin Mocha"), colours.NONE))


class Answers(unittest.TestCase):
    """What a terminal says, or a part of it, or nonsense."""

    def test_nothing_is_changed_where_text_and_background_are_not_said(self) -> None:
        for odd in ("", "\033[?62;4c", "\033]11;rgb:zz/zz/zz\033\\", "\033]4;1;rgb:ff/ff/ff\033\\", "\ufffd" * 300):
            with self.subTest(odd[:20]):
                self.assertEqual(codes(odd), {})

    def test_short_and_long_colours_are_read(self) -> None:
        for white, black in (("ff/ff/ff", "00/00/00"), ("ffff/ffff/ffff", "0000/0000/0000")):
            for end in ("\007", "\033\\"):
                with self.subTest(white, end=end):
                    self.assertIn(GREY, codes(f"\033]10;rgb:{white}{end}\033]11;rgb:{black}{end}"))


class FixedColours(unittest.TestCase):
    """A terminal with 256 colours, as over SSH, gets the nearest of those that no theme changes."""

    def test_they_can_be_read_as_well_as_exact_ones(self) -> None:
        for theme, (text, back, *_) in THEMES.items():
            exact_ones, fixed = codes(said(theme)), codes(said(theme), colours.FEW)
            self.assertEqual(set(fixed), set(exact_ones))
            for name, code in fixed.items():
                with self.subTest(theme, colour=name):
                    self.assertRegex(code, r"^38;5;\d+$")
                    if name == SHADE:  # which is for a picture, and never for words
                        continue
                    least = min(READABLE, contrast(text, back)) if name == GREY else READABLE
                    self.assertGreaterEqual(contrast(colours.FIXED[int(code.split(";")[2])], back), least)

    def test_their_numbers_are_xterm_s(self) -> None:
        for number, colour in (
            (16, (0, 0, 0)),
            (21, (0, 0, 255)),
            (196, (255, 0, 0)),
            (231, (255, 255, 255)),
            (232, (8, 8, 8)),
            (255, (238, 238, 238)),
        ):
            self.assertEqual(tuple(colours.FIXED[number]), colour)
        self.assertEqual(len(colours.FIXED), 240)


class Drawn(unittest.TestCase):
    """What is sent to a terminal of each kind."""

    def look(self, answer: str, **env: str) -> Look:
        on = {"TERM": "xterm-256color", "COLORTERM": "", "NO_COLOR": "", "FORCE_COLOR": ""} | env
        with (
            mock.patch.dict(os.environ, on),
            mock.patch.object(sys.stdout, "isatty", lambda: True, create=True),
            mock.patch("rolecrawl.ui._console_takes_codes", return_value=True),
        ):
            os.environ.pop("ROLECRAWL_NO_COLOR", None)
            self.asked = colours.asked()
            return colours.of(answer)

    def test_the_label_is_the_theme_s_own_cyan_with_the_background_as_its_text(self) -> None:
        for colorterm in ("truecolor", ""):
            look = self.look(said("Catppuccin Mocha"), COLORTERM=colorterm)
            self.assertEqual(look.paint(" cv ", HERE), "\033[1;7;36m cv \033[0m")
        faint = self.look(said("Solarized Light"), COLORTERM="truecolor").paint(" cv ", HERE)
        self.assertRegex(faint, r"^\033\[1;7;38;2;\d+;\d+;\d+m cv \033\[0m$")

    def test_a_terminal_with_no_exact_colours_gets_none(self) -> None:
        look = self.look(said("Solarized Light", own_grey="0000/0000/0000"), TERM="xterm")
        self.assertEqual(look.codes, {})
        look = self.look(said("Catppuccin Mocha", own_grey="a6a6/adad/c8c8"), TERM="xterm")
        self.assertEqual(look.codes, {GREY: colours.OWN_GREY})

    def test_a_terminal_is_given_the_kind_of_colour_it_can_show(self) -> None:
        for env, code in (({"COLORTERM": "truecolor"}, r"38;2;\d+;\d+;\d+"), ({}, r"38;5;\d+")):
            with self.subTest(env):
                self.assertRegex(self.look(said("Solarized Light"), **env).codes[YELLOW], f"^{code}$")

    def test_nothing_is_grey_where_the_terminal_does_not_say_its_colours(self) -> None:
        for env in ({}, {"NO_COLOR": "1"}):
            look = self.look("\033[?62;4c", COLORTERM="truecolor", **env)
            with self.subTest(env):
                self.assertEqual(look.paint("Next", GREY), "Next")
                self.assertEqual(look.paint("Data Engineer", EXAMPLE), "\033[3mData Engineer\033[0m")

    def test_without_colour_the_label_and_what_is_bold_still_stand_out(self) -> None:
        look = self.look(said("Catppuccin Mocha"), NO_COLOR="1", COLORTERM="truecolor")
        self.assertEqual(self.asked, "")
        self.assertEqual(look.paint("cv", HERE), "\033[1;7mcv\033[0m")
        self.assertEqual([look.paint("x", name) for name in NAMES], ["x"] * 4)

    def test_a_terminal_that_shows_no_styles_gets_no_codes(self) -> None:
        look = self.look(said("Catppuccin Mocha"), TERM="dumb")
        drawn = [look.paint("x", how) for how in (*NAMES, GREY, EXAMPLE, HERE, colours.BOLD)]
        self.assertFalse(re.search("\033", "".join(drawn)))


if __name__ == "__main__":
    unittest.main()
