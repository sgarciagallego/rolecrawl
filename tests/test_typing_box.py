"""Tests for typing_box.py: what a box completes, from a list and from folders with awkward names in them."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rolecrawl import files
from rolecrawl.screen import cells
from rolecrawl.typing_box import Box, Paths, Words, alike, begins, is_folder
from tests import support

CVS = (".docx", ".pdf")


class Alike(unittest.TestCase):
    def test_capitals_hyphens_and_accents_make_no_difference(self) -> None:
        for one, other in (("Malmö", "malmo"), ("Front-End", "front end"), ("Łódź", "lodz"), ("Ørsted", "orsted")):
            with self.subTest(one):
                self.assertEqual(alike(one), alike(other))

    def test_a_space_that_is_not_in_the_word_does_not_match(self) -> None:
        self.assertTrue(begins("Webmaster", "WEB"))
        self.assertFalse(begins("Webmaster", "web "))
        self.assertFalse(begins("Webmaster", "webmaster"))  # nothing is left to add


class FromAFolder(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.enterContext(mock.patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home)}))

    def make(self, *names: str) -> None:
        for name in names:
            path = self.home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.mkdir(exist_ok=True) if name.endswith("/") else path.write_text("", encoding="utf-8")

    def after(self, typed: str) -> list[str]:
        """The names that go on from this, in the folder."""
        start = f"{self.home.as_posix()}/"
        return [name.removeprefix(start) for name in Paths(CVS).after(start + typed)]

    def test_files_come_before_folders_and_other_kinds_are_left_out(self) -> None:
        self.make("cvs/", "cv.pdf", "cv.docx", "cv.jpg", "cv.PDF.txt")
        self.assertEqual(self.after("cv"), ["cv.docx", "cv.pdf", "cvs/"])

    def test_capitals_that_match_come_first(self) -> None:
        self.make("Data/", "date/")
        self.assertEqual(self.after("da"), ["date/", "Data/"])
        self.assertEqual(self.after("Da"), ["Data/", "date/"])

    def test_hidden_ones_need_their_dot(self) -> None:
        self.make(".secret/", "seen/")
        self.assertEqual(Paths(CVS).inside(self.home.as_posix()), [f"{self.home.as_posix()}/seen/"])
        self.assertEqual(self.after(".s"), [".secret/"])

    @support.posix_only("Windows takes none of these in a name")
    def test_a_name_that_would_change_the_screen_is_not_offered(self) -> None:
        self.make("cv\n.pdf", "cv\x1b[2J.pdf", "cv ok.pdf")
        if sys.platform == "linux":  # macOS refuses a name that is no UTF-8
            os.close(os.open(os.fsencode(self.home) + b"/cv\xff.pdf", os.O_CREAT))
        self.assertEqual(self.after("cv"), ["cv ok.pdf"])

    def test_a_name_with_an_odd_space_is_offered(self) -> None:
        self.make("cv 9.41\u202fAM.pdf")  # as macOS names a scan
        self.assertEqual(self.after("cv"), ["cv 9.41\u202fAM.pdf"])

    @support.posix_only("Windows makes no link without a right to")
    def test_a_link_that_leads_nowhere_or_to_itself_stops_nothing(self) -> None:
        (self.home / "cv-gone").symlink_to("nowhere")
        (self.home / "cv-loop").symlink_to("cv-loop")
        (self.home / "cv-up").symlink_to("..")
        self.assertEqual(self.after("cv"), ["cv-up/"])

    def test_what_is_no_folder_offers_nothing(self) -> None:
        for typed in ("", "~", "~nobody-here/x", "'/tmp", '"/tmp', "/nowhere/at/all/x", "\0/x", "x" * 5000 + "/x"):
            with self.subTest(typed[:20]):
                self.assertEqual(Paths(CVS).after(typed), [])
        self.assertFalse(is_folder("\0"))

    @support.posix_only("Windows takes any ~name for a folder beside your own")
    def test_the_home_of_nobody_stays_as_it_is_typed(self) -> None:
        self.assertEqual(files.expanded("~nobody-here/x"), Path("~nobody-here/x"))

    def test_the_home_folder_is_listed_when_nothing_is_typed(self) -> None:
        self.make("Documents/")
        box = Box(Paths(CVS))
        box.look()
        self.assertEqual(box.tab, "List files")
        box.press("tab")
        self.assertEqual((box.text, box.menu), (f"{self.home.as_posix()}/", [f"{self.home.as_posix()}/Documents/"]))

    def test_an_empty_folder_opens_no_list(self) -> None:
        self.make("empty/")
        box = Box(Paths(CVS), f"{self.home.as_posix()}/empty")
        self.assertTrue(box.press("tab"))
        self.assertEqual(box.menu, [])


class Editing(unittest.TestCase):
    def typed(self, *keys: str, text: str = "") -> Box:
        box = Box(Words(("Leeds", "Leeds Village")), text)
        for key in keys:
            box.look()
            box.press(key)
        return box

    def test_letters_go_in_where_the_cursor_is(self) -> None:
        for keys, text, at in (
            (("left", "left", "x"), "axbc", 2),
            (("home", "backspace", "x"), "xabc", 1),
            (("home", "delete"), "bc", 0),
            (("delete",), "abc", 3),
            (("home", "left", "end", "right", "x"), "abcx", 4),
            (("clear", "backspace", "delete"), "", 0),
        ):
            with self.subTest(keys):
                box = self.typed(*keys, text="abc")
                self.assertEqual((box.text, box.at), (text, at))

    def test_keys_that_are_the_page_s_are_given_back(self) -> None:
        for key in ("up", "down", "esc", "enter", "stop", "", "f13"):
            with self.subTest(key):
                self.assertFalse(Box().press(key))

    def test_the_list_goes_round_and_a_letter_closes_it(self) -> None:
        self.assertEqual(self.typed(*"lee", "tab").text, "Leeds")
        self.assertEqual(self.typed(*"lee", "tab", "down").text, "Leeds Village")
        self.assertEqual(self.typed(*"lee", "tab", "tab", "tab").text, "Leeds")
        self.assertEqual(self.typed(*"lee", "tab", "backtab").text, "Leeds Village")
        self.assertEqual(self.typed(*"lee", "tab", "x").menu, [])

    def test_nothing_is_offered_in_the_middle_of_a_word(self) -> None:
        self.assertEqual(self.typed(*"lee", "left", "tab").text, "lee")

    def test_a_long_text_shows_the_part_around_the_cursor(self) -> None:
        for text in ("x" * 200, "日" * 200):
            for moves in (0, 5, 150):
                box = self.typed(*["left"] * moves, text=text)
                row, grey, column = box.in_a_row(20)
                with self.subTest(text[:1], moves=moves):
                    self.assertLessEqual(cells(row) + cells(grey), 20)
                    self.assertLess(column, 20)


if __name__ == "__main__":
    unittest.main()
