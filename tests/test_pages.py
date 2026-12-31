"""Tests for pages.py, most of which try to break a page: odd keys in an odd order, bad answers and small windows."""

from __future__ import annotations

import contextlib
import os
import random
import re
import tempfile
import unittest
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl.asking import BackError
from rolecrawl.colours import CYAN, GREY, Look, codes
from rolecrawl.pages import INDENT, LONGEST_TAG, MARGIN, DoubtError, Line, Option, Page, Pick, Tick
from rolecrawl.screen import CODE, RESIZED, STOP, Pasted
from rolecrawl.typing_box import Paths, Words, alike
from tests import support
from tests.window import Window, keys, said

TITLES = (
    "Chef",
    "Cook",
    "Data Engineer",
    "Engineer",
    "Engine Driver",
    "Software Engineer",
    "Web Designer",
    "Webmaster",
)
PLACES = ("Newport, Newport", "Newport, Isle of Wight", "Leeds", "Leeds Village", "York", "Portland, Oregon")
CVS = (".docx", ".pdf", ".txt")
OPEN = Look(styled=True, coloured=True, codes=codes(said("Catppuccin Mocha")))


def needed(answer: Any) -> Any:
    if not answer:
        raise ValueError("Give an answer.")
    return answer


def a_file(answer: str) -> str:
    if not os.path.isfile(answer):  # noqa: PTH113, before Python 3.14 Path's own fails on a name that is too long
        raise ValueError(f"There is no file called {answer or 'nothing'}. Check the name.")
    return answer


def a_place(typed: str, _before: Sequence[str] = ()) -> list[str]:
    if typed.isdecimal():
        raise ValueError("A distance is not a place.")
    if found := next((p for p in PLACES if alike(typed) in (alike(p), alike(p.split(",")[0]))), ""):
        return [found]
    raise DoubtError(f"{typed} is not a place we know. Check it, or press {{key}} again to keep it.", [typed])


def file(**more: Any) -> Line:
    return Line("cv", "Where is your CV?", a_file, ends=Paths(CVS), **more)


def titles(*on_the_cv: str, **more: Any) -> Tick:
    known = {alike(t): t for t in TITLES}
    fields: dict[str, Any] = {
        "start": on_the_cv[:1],
        "named": lambda typed, _before: [known.get(alike(typed), typed)],
        "ends": Words(TITLES, 3),
        "other": "Other:",
        "example": "Data Engineer",
        "step": "Step 3 of 8",
    }
    options = [Option(t, t) for t in on_the_cv]
    return Tick("jobs", "Which job titles do you want?", needed, options=options, **(fields | more))


def places(**more: Any) -> Tick:
    fields: dict[str, Any] = {"named": a_place, "ends": Words(PLACES), "other": "Town:", "example": "Leeds"}
    fields["joins"] = lambda typed: any(alike(p).startswith(alike(typed) + ",") for p in PLACES)
    return Tick("town", "Add the towns to search", needed, **(fields | more))


def work(**more: Any) -> Tick:
    options = [Option("remote", "Remote"), Option("hybrid", "Hybrid"), Option("site", "On-site")]
    return Tick("work", "How do you want to work?", needed, options=options, **({"start": ["remote"]} | more))


def which_ai(**more: Any) -> Pick:
    plans = [Option("claude", "Claude Code", "Use your plan"), Option("codex", "Codex", "Use your plan")]
    paid = [Option("deepseek", "DeepSeek", "Use an API key", "It keeps what you send.", warns=True)]
    paid.append(Option("mistral", "Mistral", "Use an API key", "It costs about £2 a month."))
    return Pick("ai", "Which AI should read your CV?", options=[*plans, *paid], **more)


def country(**more: Any) -> Pick:
    names = ("Australia", "Austria", "Belgium", "Canada", "Denmark", "France", "Germany", "Ireland", "Italy", "Malta")
    more_names = ("Netherlands", "New Zealand", "Singapore", "United Kingdom", "United States")
    return Pick("home", "Which country do you live in?", options=[Option(n, n) for n in (*names, *more_names)], **more)


def folder(*listed: str, **more: Any) -> Pick:
    options = [Option(path, path) for path in listed]
    return Pick("save", "Where should it save?", needed, options=options, other="Other:", ends=Paths(), **more)


def key_for(**more: Any) -> Line:
    return Line("key", "Paste your Claude key", needed, hint="Get one at example.com.", secret=True, **more)


def answered(page: Page, typed: str | Sequence[str], **window: Any) -> tuple[Any, Window]:
    """The answer after these keys: None while it still asks, and ("back", …) after Esc."""
    screen = Window(typed, **window)
    try:
        return page.ask(screen), screen
    except BackError as left:
        return ("back", left.args[0]), screen
    except StopIteration:
        return None, screen


def after(page: Page, typed: str | Sequence[str], **window: Any) -> str:
    """What the page shows after these keys."""
    return answered(page, typed, **window)[1].last()


class Case(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve().as_posix()
        names = ("Documents/Career/My CV.pdf", "Documents/CV.docx", "Documents/CV.pdf", "Documents/My CV.txt")
        for name in (*names, "Documents/holiday.jpg", "Downloads/x.zip", ".secret/CV.txt", "Notes/a.md"):
            path = Path(self.home) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x", encoding="utf-8")
        self.enterContext(mock.patch.dict(os.environ, {"HOME": self.home, "USERPROFILE": self.home}))
        self.enterContext(contextlib.chdir(self.home))
        self.enterContext(mock.patch("os.scandir", self.only_in_there(os.scandir)))

    def only_in_there(self, scandir: Callable[[Any], Any]) -> Callable[[Any], Any]:
        """A folder is listed only when a test made it: / or .. among the keys leads to nobody's own files."""

        def listed(path: Any = ".") -> Any:
            if isinstance(path, int) or Path(path).resolve().is_relative_to(self.home):
                return scandir(path)
            raise PermissionError(f"outside this test: {path}")

        return listed


class AFile(Case):
    """A box for a file, found with Tab."""

    def test_grey_is_taken_with_tab_and_capitals_need_not_match(self) -> None:
        for typed in ("doc", "Doc", "DOC"):
            with self.subTest(typed):
                page = after(file(), f"{self.home}/{typed}\t")
                self.assertIn(f"{self.home}/Documents/", page.replace("\n", ""))  # a long path takes several rows

    def test_tab_after_a_folder_lists_what_is_in_it(self) -> None:
        page = after(file(), f"{self.home}/doc\t\t")
        for name in ("CV.docx", "CV.pdf", "My CV.txt", "Career/"):
            self.assertIn(name, page)
        self.assertNotIn("holiday.jpg", page)

    def test_tab_in_an_empty_box_lists_the_home_folder(self) -> None:
        page = after(file(), "\t")
        self.assertIn("Documents/", page)
        self.assertNotIn(".secret", page)

    def test_two_files_with_one_name_are_both_listed(self) -> None:
        self.assertIn("› CV.docx\nCV.pdf", after(file(), f"{self.home}/Documents/CV\t"))

    def test_enter_chooses_from_the_list_and_then_goes_on(self) -> None:
        typed = f"{self.home}/Documents/CV\t"
        self.assertIsNone(answered(file(), typed + "\n")[0])
        self.assertEqual(answered(file(), typed + "\n\n")[0], f"{self.home}/Documents/CV.docx")

    def test_enter_opens_a_folder_where_a_file_is_wanted(self) -> None:
        page = after(file(), f"{self.home}/doc\t\n")
        self.assertIn("Career/", page)
        self.assertNotIn("▶", page)

    def test_esc_closes_the_list_before_it_goes_back(self) -> None:
        typed = f"{self.home}/doc\t\t"
        self.assertIsNone(answered(file(), typed + "!")[0])
        self.assertEqual(answered(file(), typed + "!!")[0], ("back", f"{self.home}/Documents/"))

    def test_what_cannot_be_read_is_refused_and_can_be_mended(self) -> None:
        for typed in ("", "nowhere.pdf", "~é", "~nobody/x", "x" * 600, "\0", "'", '"'):
            with self.subTest(typed[:20]):
                self.assertIn("▶", answered(file(), [*typed, "enter"])[1].last())
        good = f"{self.home}/Documents/CV.pdf"
        self.assertEqual(answered(file(), f"nowhere\n{{clear}}{good}\n")[0], good)

    def test_a_folder_that_goes_away_while_its_list_is_open_is_refused(self) -> None:
        page, gone = file(), Path(self.home) / "Documents/CV.docx"
        self.assertIsNone(answered(page, f"{self.home}/Documents/CV\t")[0])
        gone.unlink()
        self.assertIn("There is no file", after(page, "\n\n").replace("\n", " "))


class CheckBoxes(Case):
    """Check boxes, and a box for others."""

    def test_what_each_key_does_on_each_row(self) -> None:
        both = ("Web Developer", "Design Engineer")
        for name, typed, answer in (
            ("Space unticks one from the CV", " chef\n", ["Chef"]),
            ("Space in the box types a space", "↓↓react dev\n", ["Web Developer", "react dev"]),
            ("Space unticks a typed one", "↓↓react dev↓↑ \n", ["Web Developer"]),
            ("and ticks it again, with its text", "↓↓react dev↓↑  \n", ["Web Developer", "react dev"]),
            ("Up from the box goes one row up", "↓↓chef↑ \n", ["Web Developer", "Design Engineer", "Chef"]),
            ("letters go to the box from anywhere", "chef\n", ["Web Developer", "Chef"]),
            ("one that is there is ticked, not added", "↓↓design-engineer\n", list(both)),
            ("a comma ends one", "↓↓chef, cook\n", ["Web Developer", "Chef", "Cook"]),
            ("commas alone add nothing", "↓↓,,, ,\n", ["Web Developer"]),
            ("Esc keeps what is half typed", "↓↓react!", ("back", ["Web Developer", "react"])),
            ("Tab on a check box does nothing", "\t\n", ["Web Developer"]),
        ):
            with self.subTest(name):
                self.assertEqual(answered(titles(*both), typed)[0], answer)

    def test_the_grey_starts_right_after_what_is_typed(self) -> None:
        for typed, shown in (("web", "Webmaster"), ("web ", "web Designer"), ("WEB-", "WEB-Designer")):
            page = after(titles(ends=Words(("Webmaster", "Web Designer"), 3)), typed)
            with self.subTest(typed):
                self.assertIn(f"■ {typed}{shown[len(typed) :]}\n", page)

    def test_one_that_is_listed_already_is_not_suggested(self) -> None:
        self.assertIn("Webmaster", after(titles(), "webm\t"))
        self.assertNotIn("Webmaster", after(titles("Webmaster"), "webm").replace("■ Webmaster", "", 1))

    def test_the_next_box_shows_at_the_first_letter(self) -> None:
        for typed, times in (("", 1), ("c", 1), ("c\b", 1), ("chef,", 1)):
            with self.subTest(typed):
                self.assertEqual(after(titles("Baker"), typed).count("Other:"), times)
        self.assertNotIn("› □ Other:", after(titles("Baker"), "c"))

    def test_the_example_is_one_that_is_not_listed(self) -> None:
        self.assertIn("Other: Data Engineer", after(titles("Chef"), ""))
        self.assertNotIn("Other: Data Engineer", after(titles("Data Engineer"), ""))

    def test_an_answer_with_nothing_ticked_is_refused(self) -> None:
        self.assertIn("▶ Give an answer.", after(titles("Chef"), " \n"))

    def test_enter_on_a_box_that_is_not_ticked_is_asked_about_once(self) -> None:
        shown = "▶ Hybrid is not selected. Press Space to select it, or Enter to go on without it."
        self.assertIn(shown, after(work(), "↓\n").replace("\n", " "))
        self.assertEqual(answered(work(), "↓\n\n")[0], ["remote"])
        self.assertEqual(answered(work(), "↓\n \n")[0], ["remote", "hybrid"])

    def test_it_is_not_asked_of_somebody_who_used_space_or_never_moved(self) -> None:
        self.assertEqual(answered(work(), "\n")[0], ["remote"])
        self.assertEqual(answered(work(), "↓ ↓\n")[0], ["remote", "hybrid"])

    def test_it_is_asked_on_the_first_row_too_once_they_have_moved(self) -> None:
        self.assertIn("▶ Remote is not selected.", after(work(start=["hybrid"]), "↓↑\n"))
        self.assertEqual(answered(work(start=["hybrid"]), "\n")[0], ["hybrid"])

    def test_a_comma_closes_the_list_of_suggestions(self) -> None:
        page = after(titles(), "eng\t,")
        self.assertIn("■ Engineer", page)
        self.assertNotIn("Choose", page)
        self.assertNotIn("Engine Driver", page)

    def test_a_suggestion_with_a_slash_is_shown_whole(self) -> None:
        page = after(titles(ends=Words(("UI/UX Designer", "UI Tester"), 2)), "ui\t")
        self.assertIn("› UI/UX Designer\nUI Tester", page)

    def test_letters_mean_nothing_where_no_other_answer_can_be_given(self) -> None:
        self.assertEqual(answered(work(), "xyz,\t\n")[0], ["remote"])


class Doubts(Case):
    """An answer that may be a slip is asked about once. One that cannot be right is refused each time."""

    def test_the_same_answer_again_is_taken(self) -> None:
        for name, typed, key in (
            ("Enter", "leedz\n", "Enter"),
            ("comma", "leedz,", "the comma"),
            ("Up", "leedz↑", "Up"),
        ):
            with self.subTest(name):
                self.assertIn(f"press {key} again", after(places(), typed).replace("\n", " "))
        self.assertEqual(answered(places(), "leedz\n\n")[0], ["leedz"])
        self.assertIsNone(answered(places(), "leedz\n\by\n")[0])  # which is another one

    def test_a_refused_answer_stays_in_the_box(self) -> None:
        self.assertIsNone(answered(places(), "10\n\n\n")[0])
        self.assertIn("▶ A distance is not a place.\n", after(places(), "10\n") + "\n")
        self.assertEqual(answered(places(), "10\n{clear}york\n")[0], ["York"])

    def test_esc_keeps_a_doubtful_answer_and_drops_a_refused_one(self) -> None:
        self.assertEqual(answered(places(), "leedz!")[0], ("back", ["leedz"]))
        self.assertEqual(answered(places(), "york,10!")[0], ("back", ["York"]))

    def test_a_comma_inside_a_name_is_part_of_it(self) -> None:
        self.assertEqual(answered(places(), "newport, isle of wight\n")[0], ["Newport, Isle of Wight"])
        self.assertEqual(answered(places(), "leeds, york\n")[0], ["Leeds", "York"])

    def test_the_same_place_twice_is_one(self) -> None:
        self.assertEqual(answered(places(), "leeds,LEEDS,Leeds\n")[0], ["Leeds"])


class PastedText(Case):
    """Text that is pasted, as from a list in a document. A line break in it is nobody pressing Enter."""

    def test_each_line_is_an_answer_and_the_page_stays(self) -> None:
        page = titles()
        self.assertIsNone(answered(page, [Pasted("Chef\ncook\n\n Webmaster \n")])[0])
        self.assertEqual(answered(page, "\n")[0], ["Chef", "Cook", "Webmaster"])

    def test_the_last_line_stays_in_the_box_until_it_is_ended(self) -> None:
        self.assertIn("› ■ web", after(titles(), [Pasted("Chef\nweb")]))

    def test_a_line_that_is_refused_is_left_out_and_the_others_are_not_lost(self) -> None:
        page = places()
        shown = after(page, [Pasted("10\nLeeds\nleedz\nYork\n")])
        self.assertIn("▶ Not added: 10, leedz. Type each one to see why.", shown)
        self.assertEqual(answered(page, "\n")[0], ["Leeds", "York"])
        self.assertIn("leedz is not a place we know", after(places(), [Pasted("leedz\n"), *"leedz", "enter"]))

    def test_only_the_first_of_many_refused_lines_are_named(self) -> None:
        self.assertIn("Not added: 1, 2, 3 and 6 more.", after(places(), [Pasted("1\n2\n3\n4\n5\n6\n7\n8\n9\n")]))

    def test_commas_in_it_count_as_when_they_are_typed(self) -> None:
        text = Pasted("Newport, Isle of Wight, York\nLeeds, Leeds Village")
        self.assertEqual(
            answered(places(), [text, "enter"])[0], ["Newport, Isle of Wight", "York", "Leeds", "Leeds Village"]
        )
        for typed in (
            "York, Newport, Isle of Wight\n",
            "York\n  Newport, Isle of Wight\n",
            "York,\tNewport,Isle of Wight\n",
        ):
            with self.subTest(typed):
                text = Pasted(typed.replace("\t", " ").replace(",Isle", ", Isle"))
                self.assertEqual(answered(places(), [text, "enter"])[0], ["York", "Newport, Isle of Wight"])

    def test_a_doubtful_line_that_is_there_twice_is_still_left_out(self) -> None:
        for before in ("", "leedz,"):
            with self.subTest(before):
                pressed = [*before, *(["clear"] if before else []), Pasted("leedz\nleedz\nYork\n"), "enter"]
                self.assertEqual(answered(places(), pressed)[0], ["York"])

    def test_it_ticks_and_unticks_nothing_that_was_there(self) -> None:
        self.assertEqual(answered(titles("Baker"), [Pasted(" Chef"), "enter"])[0], ["Baker", "Chef"])
        self.assertEqual(answered(work(), [Pasted(" x\n y"), "enter"])[0], ["remote"])

    def test_a_line_break_does_nothing_in_a_box_for_one_answer(self) -> None:
        self.assertEqual(answered(key_for(), [Pasted("\nsk-1\n"), "enter"])[0], "sk-1")
        self.assertEqual(answered(folder("/a"), [Pasted("Jobs\n"), "enter"])[0], "Jobs")
        self.assertEqual(answered(which_ai(), [Pasted("codex\n"), "enter"])[0], "claude")

    def test_the_name_of_a_key_is_text_like_any_other(self) -> None:
        for name in (STOP, RESIZED, "esc", "enter", "up", "60x20"):
            with self.subTest(name):
                self.assertEqual(answered(key_for(), [Pasted(name), "enter"])[0], name)

    def test_a_very_long_paste_takes_no_time(self) -> None:
        for page, text in (
            (key_for(), "é" * 20_000),
            (titles(), "é" * 20_000),
            (titles(), "".join(f"Job {n}\n" for n in range(3_000))),
            (titles(), "a," * 200_000),
        ):
            with self.subTest(page.tag, text=text[:5]):
                self.assertLess(support.seconds(partial(answered, page, [Pasted(text)])), 5)

    def test_a_list_that_is_far_too_long_is_refused_whole(self) -> None:
        names = [f"Job {n}" for n in range(201)]
        self.assertEqual(answered(titles(), [Pasted("\n".join(names[:200]) + "\n"), "enter"])[0], names[:200])
        for between in (", ", "\n", "; "):
            with self.subTest(between):
                pasted = Pasted(between.join(names))
                self.assertIn("This list is too long. Paste a part of it.", after(titles(), [pasted]))
                self.assertEqual(answered(titles(), [pasted, *"chef", "enter"])[0], ["Chef"])


class OneOf(Case):
    """A list to pick one from."""

    def test_it_starts_at_the_answer_from_before(self) -> None:
        self.assertEqual(answered(which_ai(start="deepseek"), "\n")[0], "deepseek")
        self.assertEqual(answered(which_ai(start="gone"), "\n")[0], "claude")

    def test_the_ends_of_the_list_meet(self) -> None:
        self.assertEqual(answered(which_ai(), "↑\n")[0], "mistral")
        self.assertEqual(answered(which_ai(), "↑↓\n")[0], "claude")

    def test_letters_go_to_a_name(self) -> None:
        for typed, found in (
            ("ne", "Netherlands"),
            ("new", "New Zealand"),
            ("united s", "United States"),
            ("zq", "New Zealand"),
        ):
            with self.subTest(typed):
                self.assertEqual(answered(country(), typed + "\n")[0], found)

    def test_space_alone_changes_nothing(self) -> None:
        self.assertEqual(answered(country(), "↓↓ \n")[0], "Belgium")
        self.assertEqual(answered(which_ai(), "↓↓↓ \n")[0], "mistral")
        self.assertEqual(answered(country(), "↓↓\u00a0\n")[0], "Belgium")  # Option and Space on a Mac
        self.assertEqual(answered(work(), "↓\u00a0\n")[0], ["remote", "hybrid"])
        self.assertEqual(answered(folder("/a", "/b"), "↓ \n")[0], "/b")
        self.assertEqual(answered(country(), "united  \n")[0], "United Kingdom")

    def test_a_page_with_nothing_to_choose_is_a_mistake_in_the_code(self) -> None:
        for make in (lambda: Pick("ai", "Which?"), lambda: Tick("work", "How?")):
            with self.assertRaisesRegex(ValueError, "nothing to"):
                make()

    def test_only_a_part_of_a_long_list_shows_with_what_is_marked_in_it(self) -> None:
        for downs in range(15):
            page = after(country(), "↓" * downs)
            with self.subTest(downs):
                self.assertEqual(page.count("●"), 1)
                self.assertEqual(page.count("○"), 8)

    def test_a_note_shows_for_the_one_you_are_on(self) -> None:
        self.assertNotIn("It keeps what you send.", after(which_ai(), ""))
        self.assertIn("It keeps what you send.", after(which_ai(), "↓↓"))

    def test_every_heading_has_a_space_above_it_and_none_below(self) -> None:
        page = [CODE.sub("", line).strip() for line in answered(which_ai(), "")[1].pages[-1]]
        for heading in ("Use your plan", "Use an API key"):
            row = page.index(heading)
            self.assertEqual(page[row - 1], "", heading)
            self.assertRegex(page[row + 1], "[●○]")

    def test_any_folder_can_be_typed_from_any_row(self) -> None:
        self.assertEqual(answered(folder("/a", "/b"), f"{self.home}/Jobs\n")[0], f"{self.home}/Jobs")
        self.assertEqual(answered(folder("/a", "/b"), f"{self.home}/Note\t\n")[0], f"{self.home}/Notes/")
        self.assertEqual(answered(folder("/a", "/b"), "↓\n")[0], "/b")

    def test_only_folders_are_listed_where_one_is_wanted(self) -> None:
        page = after(folder("/a"), f"{self.home}/doc\t\t")
        self.assertIn("Career/", page)
        self.assertNotIn("CV.docx", page)

    def test_a_typed_folder_comes_back(self) -> None:
        self.assertEqual(answered(folder("/a", start="/typed"), "\n")[0], "/typed")
        self.assertEqual(answered(folder("/a"), "/typed!")[0], ("back", "/typed"))


class Secrets(Case):
    def test_a_key_never_shows_and_is_not_kept(self) -> None:
        left, screen = answered(key_for(), "sk-123!")
        self.assertEqual(left, ("back", ""))
        drawn = "\n".join(line for page in screen.pages for line in page)
        self.assertNotIn("sk", drawn.replace("ask", ""))
        self.assertIn("******", drawn)


class Stops(Case):
    def test_ctrl_c_stops_from_every_page_whatever_is_open(self) -> None:
        for page, typed in (
            (file(), "\t"),
            (titles("Chef"), "eng\t"),
            (which_ai(), "↓"),
            (key_for(), "sk"),
            (folder(), "~/"),
        ):
            with self.subTest(page.tag), self.assertRaises(KeyboardInterrupt):
                page.ask(screen := Window([*keys(typed), STOP]))
            self.assertEqual(screen.last(), f"{page.tag}{' ' * (INDENT - 3 - len(page.tag))}{page.label}")

    def test_esc_does_nothing_on_the_first_page_but_close_a_list(self) -> None:
        self.assertEqual(answered(key_for(back=False), "sk!-1\n")[0], "sk-1")
        self.assertEqual(answered(titles(back=False), "ch!ef!\n")[0], ["Chef"])
        self.assertNotIn("Close list", after(titles(back=False), "eng\t!"))


class Layout(Case):
    """What belongs together starts in one column, and the keys are where a person looks for them."""

    def every_page(self) -> list[tuple[Page, str]]:
        """Each kind of page, as it starts and with something open or refused."""
        cv = ("Web Developer", "Design Engineer")
        boxes: list[tuple[Page, str]] = [(file(), ""), (file(), f"{self.home}/doc\t\t\t"), (file(), "nowhere\n")]
        boxes += [(key_for(), "sk"), (places(), "leedz\n"), (work(), "↓\n")]
        boxes += [(titles(*cv), typed) for typed in ("", "x", "↓\n", "eng\t")]
        lists: list[tuple[Page, str]] = [(which_ai(), "↓↓"), (country(), "↓" * 8), (folder("/a", "/b"), "")]
        lists += [(folder("/a"), f"{self.home}/doc\t\t")]
        return [*boxes, *lists]

    def test_everything_under_a_question_lines_up_with_it(self) -> None:
        for page, typed in self.every_page():
            first, *rest = [CODE.sub("", line) for line in answered(page, typed)[1].pages[-1]]
            self.assertEqual(first.index(page.label.split()[0]), INDENT)
            for line in filter(str.strip, rest):
                with self.subTest(page.tag, line=line):
                    pointed = line.lstrip().startswith("›")
                    self.assertIn(len(line) - len(line.lstrip()), (MARGIN, INDENT) if pointed else (INDENT, INDENT + 2))
                    self.assertEqual(line[INDENT - 1], " ")

    def test_a_list_lines_up_with_the_text_it_completes(self) -> None:
        page = [CODE.sub("", line) for line in answered(places(), "newpor\t")[1].pages[-1]]
        self.assertEqual({line.index("Newport") for line in page if "Newport" in line}, {INDENT + 2})

    def test_a_tag_leaves_two_columns_before_the_question(self) -> None:
        for page, _ in self.every_page():
            self.assertLessEqual(len(page.tag), LONGEST_TAG)

    def test_the_keys_fit_on_one_line_of_eighty_columns(self) -> None:
        for page, typed in self.every_page():
            page.step = "Step 3 of 8"
            with self.subTest(page.tag, typed=typed):
                self.assertRegex(after(page, typed).rsplit("\n", 1)[-1], r"^Step 3 of 8 • .*Ctrl\+C Cancel")

    def test_the_first_page_says_nothing_of_going_back(self) -> None:
        self.assertNotIn("Esc", after(file(back=False), ""))

    def test_a_finished_question_keeps_its_answer_and_a_tick(self) -> None:
        self.assertEqual(
            [CODE.sub("", line) for line in work().finished(Window(), "Remote, Hybrid")],
            [" ✓ work  How do you want to work?", " " * INDENT + "Remote, Hybrid"],
        )

    def test_what_is_marked_is_cyan_and_other_suggestions_are_quieter_than_what_is_typed(self) -> None:
        grey = OPEN.paint("x", GREY).partition("x")[0]
        for page, typed in ((file(), f"{self.home}/do\t"), (titles(), "eng\t"), (places(), "newpor\t")):
            with self.subTest(page.tag):
                above, below = "\n".join(answered(page, typed, look=OPEN)[1].pages[-1]).rsplit("›", 1)
                first, second = below.split("\n")[:2]
                self.assertIn(f"\033[{CYAN}m", first)
                self.assertIn(grey, second)
                self.assertNotIn(grey, above.split("\n")[-2] if page.tag == "cv" else "")


class Windows(Case):
    """A window of any size, and one that changes while a page is open. Window checks what it shows after each key."""

    def test_a_page_is_drawn_once_whatever_is_done_to_the_window(self) -> None:
        sizes = ("{40x30}", "{100x30}", "{30x24}", "{80x12}", "{24x40}", "{200x50}", "{80x30}")
        pages: tuple[Callable[[], Page], ...] = (file, lambda: titles("Web Developer"), places, which_ai, country)
        for make in pages:
            page = make()
            for start in (80, 60, 120):
                with self.subTest(page.tag, start=start):
                    typed = "".join(f"n↓{size}" for size in sizes)
                    self.assertIsNone(answered(make(), typed, columns=start)[0])

    def test_a_terminal_that_cuts_its_lines_off_is_drawn_right_too(self) -> None:
        for make in (lambda: titles("Web Developer"), places, which_ai):
            with self.subTest(make().tag):
                typed = "n↓{60x30}n↓{40x30}n↓{100x30}n↓{30x30}n"
                screen = Window(typed, columns=90, folds=False)
                screen.leave(["rolecrawl", "Set up rolecrawl"])
                self.assertRaises(StopIteration, make().ask, screen)

    def test_a_question_is_taken_back_where_lines_are_cut_off(self) -> None:
        screen = Window("{60x30}{40x30}", columns=90, folds=False)
        above, finished = ["Set up rolecrawl"], ["x" * 80, "y" * 80]
        for block in (above, finished):
            screen.leave(block)
        self.assertRaises(StopIteration, titles("Chef").ask, screen)
        screen.take_back(finished)
        self.assertEqual(screen.grid.text()[:3], [*above, "", ""])

    def test_a_low_window_shows_the_question_and_what_you_are_on(self) -> None:
        for page, typed, on in (
            (country(), "↓" * 9, "● Malta"),
            (which_ai(), "↓↓", "● DeepSeek"),
            (titles("Chef", "Cook"), "↓", "› □ Cook"),
            (titles("Chef", "Cook"), "↓\n", "› □ Cook"),
        ):
            for rows in (10, 8, 7, 5):
                with self.subTest(page.tag, rows=rows):
                    screen = Window(typed, rows=rows)
                    self.assertRaises(StopIteration, type(page).ask, page, screen)
                    self.assertIn(on, screen.last())
                    self.assertLess(len(screen.pages[-1]), rows)
                    page.__post_init__()

    def test_a_long_refusal_in_a_small_window_leaves_the_answer_in_view(self) -> None:
        page = after(places(), "x" * 400 + "\n", columns=40, rows=12)
        self.assertIn("› ■ xxx", page)
        self.assertIn("again to keep it.", page.replace("\n", " "))

    def test_a_window_that_is_far_too_small_stops_nothing(self) -> None:
        for columns, rows in ((1, 1), (3, 3), (12, 2), (20, 5)):
            for page in (file(), titles("Web Developer"), which_ai(), folder("/a"), key_for()):
                with self.subTest(page.tag, columns=columns):
                    self.assertIsNone(answered(page, "ab↓\t↑ xyz", columns=columns, rows=rows)[0])

    def test_a_question_that_is_taken_back_leaves_nothing_behind(self) -> None:
        for sizes in ("", "{50x30}", "{30x30}"):
            with self.subTest(sizes):
                screen = Window(f"{sizes}\n")
                screen.leave(["rolecrawl", "Set up rolecrawl"])
                page = file(start=f"{self.home}/Documents/CV.docx")
                finished = page.finished(screen, page.ask(screen))
                screen.leave(finished)
                screen.pressed = iter(keys("x"))
                self.assertRaises(StopIteration, titles("Chef").ask, screen)
                screen.take_back(finished)
                screen.pressed = iter(())
                self.assertRaises(StopIteration, page.ask, screen)


class RandomKeys(Case):
    """Every kind of page, with keys nobody would press in that order. ROLECRAWL_SEEDS=0-200 tries more of them."""

    NAMED = (
        "up",
        "down",
        "left",
        "right",
        "home",
        "end",
        "tab",
        "tab",
        "backtab",
        "backspace",
        "delete",
        "clear",
        "enter",
    )
    SIZES = ("80x24", "60x24", "40x15", "24x10", "120x50", "9x4")

    def pieces(self) -> list[list[str]]:
        words = (
            "web",
            "eng",
            "chef",
            "Leeds",
            "york",
            "new",
            " ",
            ",",
            "-",
            "  ",
            "x" * 90,
            f"{self.home}/",
            "doc",
            "CV",
        )
        odd = (
            "~",
            "~/",
            "/",
            '"',
            "'",
            "日本語",
            "é",
            "e\u0301",
            "👩",
            "\u200d",
            "..",
            "\\ ",
            "5 miles",
            "\0",
            "\u202e",
        )
        named = [[key] for key in (*self.NAMED, *self.SIZES, "enter", "esc", "", "f13")]
        named += [
            [Pasted(text)] for text in ("chef\nLeeds\n", "10\n", " \n", "a,b\n\n,c", "日\n" * 9, "stop", "x" * 300)
        ]
        return [*named, *(list(text) for text in (*words, *odd))]

    def test_no_page_breaks_whatever_is_pressed(self) -> None:
        made: tuple[Callable[[], Page], ...] = (
            *(file, places, work, which_ai, country, key_for, lambda: titles("Web Developer", "Chef"), titles),
            *(lambda: folder("/a", "/b"), folder, lambda: titles("Chef", back=False)),
        )
        pieces = self.pieces()
        first, last = map(int, os.environ.get("ROLECRAWL_SEEDS", "0-12").split("-"))
        for seed in range(first, last):
            for n, make in enumerate(made):
                chance, page = random.Random(f"{seed} {n}"), make()  # noqa: S311, a test has no secrets
                pressed = [key for _ in range(chance.randint(1, 40)) for key in chance.choice(pieces)]
                columns, rows = map(int, chance.choice(self.SIZES[:5]).split("x"))
                with self.subTest(page.tag, seed=seed):
                    answer, _ = answered(page, pressed, columns=columns, rows=rows)
                    if isinstance(answer, list):
                        self.assertTrue(answer)
                        self.assertTrue(all(a.strip() for a in answer), answer)
                        self.assertEqual(len({alike(a) for a in answer}), len(answer), answer)
                    elif answer is not None:
                        self.assertTrue(answer)

    def test_the_pieces_hold_what_has_broken_a_page_before(self) -> None:
        self.assertTrue(re.search("👩", str(self.pieces())))


if __name__ == "__main__":
    unittest.main()
