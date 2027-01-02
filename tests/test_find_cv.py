"""The search for your CV among the names of your files, and the two ways into it from setup."""

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import find_cv, questions, systems
from rolecrawl.asking import BackError
from rolecrawl.pages import FindLine, Option

from .support import posix_only
from .window import Window, keys


class Home(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(mock.patch("pathlib.Path.home", return_value=self.home))
        self.enterContext(mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.home / ".config")}))
        self.enterContext(mock.patch.object(systems, "system", return_value="linux"))
        self.enterContext(mock.patch.object(systems, "in_image", return_value=False))

    def file(self, name: str, age: int = 0) -> Path:
        """A file that was changed `age` days before a fixed time."""
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
        os.utime(path, (1_700_000_000 - age * 86_400,) * 2)
        return path

    def names(self, name: str = "") -> list[str]:
        return [path.name for path in find_cv.find(name).files]


class WhatIsFound(Home):
    def test_files_named_like_a_cv_or_with_your_name_come_first_and_each_group_newest_first(self) -> None:
        self.file("Documents/invoice.pdf", 1)
        self.file("Downloads/ticket.pdf", 2)
        self.file("Documents/Career/CV_2024.docx", 400)
        self.file("Desktop/Lebenslauf.odt", 500)
        self.file("Documents/José Núñez.rtf", 600)
        self.assertEqual(
            self.names("José Núñez"),
            ["CV_2024.docx", "Lebenslauf.odt", "José Núñez.rtf", "invoice.pdf", "ticket.pdf"],
        )

    def test_a_word_for_a_cv_counts_only_where_it_stands_by_itself(self) -> None:
        for named in (
            "CV.pdf",
            "my-cv.pdf",
            "cv2.pdf",
            "Résumé.pdf",
            "resume final.pdf",
            "王伟简历.pdf",
            "ŻYCIORYS.pdf",
        ):
            with self.subTest(named):
                self.assertTrue(find_cv._named(Path(named).stem, []))
        for named in ("cvs receipt.pdf", "resumed.pdf", "JoeSmithCV.pdf", "holiday.pdf"):
            with self.subTest(named):
                self.assertFalse(find_cv._named(Path(named).stem, []))
        self.assertTrue(find_cv._named("Joe-Smith-2024", ["joe", "smith"]))
        self.assertFalse(find_cv._named("Smith invoice", ["joe", "smith"]))

    def test_only_kinds_a_cv_comes_in_at_most_ten_and_one_level_down(self) -> None:
        for n in range(12):
            self.file(f"Documents/{n:02}.txt", n)
        for left_out in (
            "Documents/photo.jpg",
            "Documents/a/b/CV.pdf",
            "Documents/.hidden/CV.pdf",
            "Documents/.CV.pdf",
        ):
            self.file(left_out)
        self.file("Notes/CV.pdf")
        self.assertEqual(self.names(), [f"{n:02}.txt" for n in range(10)])

    def test_a_pages_file_that_is_a_folder_and_a_google_docs_link_are_listed(self) -> None:
        self.file("Documents/CV.pages/Index/Document.iwa")
        self.file("Documents/CV.gdoc", 1)
        self.assertEqual(self.names(), ["CV.pages", "CV.gdoc"])

    @posix_only("a link needs a right that Windows gives to few")
    def test_a_link_to_a_folder_is_not_followed_and_one_that_leads_nowhere_hides_nothing(self) -> None:
        self.file("Elsewhere/CV.pdf")
        self.file("Documents/mine.txt")
        (self.home / "Documents" / "link").symlink_to(self.home / "Elsewhere")
        (self.home / "Documents" / "gone.pdf").symlink_to(self.home / "nothing")
        self.assertEqual(self.names(), ["mine.txt"])

    def test_the_search_stops_when_its_time_is_up(self) -> None:
        self.file("Documents/CV.pdf")
        with mock.patch.object(find_cv, "SECONDS", -1.0):
            self.assertEqual(self.names(), [])

    def test_a_name_that_would_act_on_the_terminal_is_left_out(self) -> None:
        items = [mock.Mock(path="/x/a\x1b[2J.pdf"), mock.Mock(path="/x/b\udcff.pdf")]
        for item in items:
            item.name = item.path.rpartition("/")[2]
        with mock.patch("os.scandir", return_value=contextlib.nullcontext(items)):
            self.assertEqual(self.names(), [])
        for item in items:
            item.stat.assert_not_called()

    def test_the_time_to_open_a_folder_does_not_count_and_a_search_that_ran_out_says_so(self) -> None:
        self.file("Documents/CV.pdf")
        now = [0.0]
        real = os.scandir

        def slow(path: Any) -> Any:
            now[0] += 60.0  # a Mac that waits for your yes
            return real(path)

        with mock.patch("os.scandir", slow), mock.patch("time.monotonic", lambda: now[0]):
            found = find_cv.find("")
        self.assertEqual(([path.name for path in found.files], found.stopped), (["CV.pdf"], False))
        with mock.patch.object(find_cv, "SECONDS", -1.0):
            self.assertIn("stopped early", find_cv.nothing(find_cv.find("")))

    def test_it_says_where_it_looked_and_what_it_could_not_open(self) -> None:
        (self.home / "Documents").mkdir()
        real = os.scandir

        def scandir(path: Any) -> Any:
            if Path(path).name == "Desktop":
                raise PermissionError
            return real(path)

        with mock.patch("os.scandir", scandir):
            found = find_cv.find("")
        said = find_cv.nothing(found)
        self.assertIn("No CV was found. rolecrawl looked in", said)
        self.assertIn("Documents", said)
        self.assertRegex(said, r"It could not open \S*Desktop\. Type the path of your file\.")


class WhereItLooks(Home):
    def test_linux_reads_the_folders_from_user_dirs_as_data(self) -> None:
        config = self.home / ".config" / "user-dirs.dirs"
        config.parent.mkdir()
        config.write_text(
            '# comment\nXDG_DOCUMENTS_DIR="$HOME/Dokumente"\nXDG_DOWNLOAD_DIR="/srv/d\\"l"\n'
            'XDG_DESKTOP_DIR="$(rm -rf ~)"\nXDG_MUSIC_DIR="$HOME/Musik"\n',
            encoding="utf-8",
        )
        self.assertEqual(find_cv.folders(), [self.home / "Dokumente", Path('/srv/d"l'), self.home / "Desktop"])

    def test_a_relative_config_folder_does_not_count(self) -> None:
        config = self.home / ".config" / "user-dirs.dirs"
        config.parent.mkdir()
        config.write_text('XDG_DOCUMENTS_DIR="$HOME/Dokumente"\n', encoding="utf-8")
        named = {"XDG_CONFIG_HOME": "relative", "HOME": str(self.home), "USERPROFILE": str(self.home)}
        with mock.patch.dict(os.environ, named):
            self.assertEqual(find_cv.folders()[0], self.home / "Dokumente")

    def test_a_folder_that_is_the_whole_home_folder_is_left_out(self) -> None:
        config = self.home / ".config" / "user-dirs.dirs"
        config.parent.mkdir()
        config.write_text('XDG_DESKTOP_DIR="$HOME/"\n', encoding="utf-8")
        self.assertEqual(find_cv.folders(), [self.home / "Documents", self.home / "Downloads"])

    def test_the_container_looks_in_the_profile_folder_alone(self) -> None:
        with mock.patch.object(systems, "in_image", return_value=True):
            self.assertEqual(find_cv.folders(), [Path("/profile")])

    def test_windows_asks_where_its_folders_are(self) -> None:
        with (
            mock.patch.object(systems, "system", return_value="win32"),
            mock.patch.object(find_cv, "_known", side_effect=[self.home / "OneDrive" / "Documents", None, None]),
        ):
            self.assertEqual(
                find_cv.folders(),
                [self.home / "OneDrive" / "Documents", self.home / "Downloads", self.home / "Desktop"],
            )

    @unittest.skipUnless(sys.platform == "win32", "Windows has these")
    def test_windows_knows_each_of_the_three(self) -> None:
        for folder in find_cv.KNOWN_FOLDERS:
            found = find_cv._known(folder)
            assert found
            self.assertTrue(found.is_absolute(), found)


class TheRow(unittest.TestCase):
    """The row under the box of the page that asks for the CV."""

    def page(self, find: Any, read: Any = lambda typed: typed) -> FindLine:
        return FindLine("cv", "Where is your CV?", read, row="Find it for me", looking="Looking...", find=find)

    def answered(self, page: FindLine, typed: Sequence[str]) -> tuple[Any, Window]:
        screen = Window([key for one in typed for key in keys(one)])
        try:
            return page.ask(screen), screen
        except StopIteration:
            return None, screen

    def test_down_and_enter_list_the_files_and_the_one_picked_is_the_answer(self) -> None:
        options = [Option("/a/CV.pdf", "CV.pdf in /a"), Option("/b/old.pdf", "old.pdf in /b")]
        answer, screen = self.answered(self.page(lambda: (options, "")), ["{down}", "\n", "{down}", "\n"])
        self.assertEqual(answer, "/b/old.pdf")
        self.assertTrue(any("CV.pdf in /a" in "\n".join(page) for page in screen.pages))

    def test_nothing_is_looked_for_until_the_row_is_chosen(self) -> None:
        find = mock.Mock(return_value=([], ""))
        answer, _ = self.answered(self.page(find), ["{down}", "{up}", "my.pdf", "\n"])
        self.assertEqual(answer, "my.pdf")
        find.assert_not_called()

    def test_esc_on_the_list_returns_to_the_row_and_finding_nothing_says_why(self) -> None:
        options = [Option("/a/CV.pdf", "CV.pdf")]
        answer, _ = self.answered(self.page(lambda: (options, "")), ["{down}", "\n", "{esc}", "{up}", "x", "\n"])
        self.assertEqual(answer, "x")

        def nothing() -> tuple[list[Option], str]:
            raise ValueError("No CV was found.")

        answer, screen = self.answered(self.page(nothing), ["{down}", "\n"])
        self.assertIsNone(answer)
        self.assertIn("No CV was found.", screen.last())

    def test_a_file_that_cannot_be_read_stays_in_the_box_with_the_reason(self) -> None:
        def read(_typed: str) -> str:
            raise ValueError("This is a picture.")

        answer, screen = self.answered(
            self.page(lambda: ([Option("/a/CV.pdf", "CV")], ""), read), ["{down}", "\n", "\n"]
        )
        self.assertIsNone(answer)
        self.assertIn("This is a picture.", screen.last())
        self.assertIn("/a/CV.pdf", screen.last())


class LineByLine(Home):
    """The plain way: type find, then the number of a file."""

    def asked(self, *typed: str) -> tuple[questions.Setup, str]:
        setup, said = questions.Setup(have={}), io.StringIO()
        with (
            mock.patch("rolecrawl.ui.ask", side_effect=list(typed)),
            mock.patch("rolecrawl.convert.read", return_value=["word"] * 40),
            mock.patch.object(questions, "account_name", return_value=""),
            contextlib.redirect_stderr(said),
        ):
            questions.ask_cv(setup)
        return setup, said.getvalue()

    def test_find_lists_the_files_and_a_number_picks_one(self) -> None:
        self.file("Documents/CV.pdf")
        self.file("Downloads/other.pdf")
        setup, said = self.asked("find", "7", "2")
        assert setup.cv
        self.assertEqual(setup.cv.path, self.home / "Downloads" / "other.pdf")
        self.assertIn("Or type find", said)
        self.assertIn("Type a number from 1 to 2, or back.", said)

    def test_back_at_the_list_and_nothing_found_both_return_to_the_question(self) -> None:
        mine = self.file("Elsewhere/mine.pdf")
        setup, said = self.asked("find", str(mine))
        self.assertIn("No CV was found.", said)
        self.file("Documents/CV.pdf")
        setup, _ = self.asked("Find", "back", str(mine))
        assert setup.cv
        self.assertEqual(setup.cv.path, mine)

    def test_a_folder_that_could_not_be_opened_is_named_beside_the_list_too(self) -> None:
        mine = self.file("Downloads/CV.pdf")
        found = find_cv.Found([mine], [mine.parent], [self.home / "Documents"])
        with mock.patch.object(find_cv, "find", return_value=found):
            _, said = self.asked("find", "1")
        self.assertRegex(said, r"It could not open \S*Documents\.")

    def test_back_at_the_question_itself_is_still_the_callers(self) -> None:
        with self.assertRaises(BackError):
            self.asked("back")


if __name__ == "__main__":
    unittest.main()
