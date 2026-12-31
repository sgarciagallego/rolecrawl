"""Tests for wizard.py: setup on pages. It asks what setup line by line does, and nothing that is typed breaks it."""

from __future__ import annotations

import contextlib
import errno
import io
import json
import os
import random
import re
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import Any, ClassVar
from unittest import mock

from rolecrawl import ai, choose_ai, cv, files, heron, init, llm, questions, saved_files, screen, settings, ui, wizard
from rolecrawl.colours import Look
from rolecrawl.pages import INDENT, LONGEST_TAG, Line, Option, Page, Pick
from rolecrawl.screen import STOP, Pasted
from rolecrawl.towns import Known
from tests import support
from tests.setup_session import CV, Session
from tests.support import TEST_CONFIG, blocked_by_organisation, posix_only
from tests.window import Window, keys

CTRL_C = f"{{{STOP}}}"
PICTURES = [[line.rstrip() for line in lines] for lines, _ in heron.film(Look())]
HERON = PICTURES[-1]  # as it stands once the first key is pressed
KEY = "key-0123456789abcdef"
FROM_LEEDS = CV.replace("Valencia", "Leeds LS1 4AB")
# What no AI is asked here: each is "ready" (it works at once), "here" (it lacks a sign-in or a key) or "away".
NONE_READY = {row.name: "here" for row in ai.PROVIDERS.values() if not row.own_server}


class OnPages(Session):
    """Setup in a window that a test types in."""

    first = True  # whether there are no settings yet

    def setUp(self) -> None:
        super().setUp()
        self.docs = self.root / "home" / "Documents"
        self.docs.mkdir(parents=True)
        self.file = self.docs / "CV.txt"
        self.file.write_text(CV, encoding="utf-8")
        self.states = {"claude-code": "ready"}
        self.enterContext(mock.patch.object(choose_ai, "state", lambda row: self.states.get(row.name, "away")))
        self.enterContext(mock.patch.dict(os.environ, {"ROLECRAWL_HOME": str(self.root / "settings")}))

    def type(self, *typed: str, size: tuple[int, int] = (80, 60), fresh: bool = True, pictures: int = 0) -> str:
        """What is on the screen, once these keys were pressed. `self.ended` says how setup ended, or "" at its end.

        Not `fresh`, it goes on from the setup that was stopped before. The heron shows this many `pictures` first.
        """
        if fresh:
            saved_files.saved(questions.STOPPED_FILE).unlink(missing_ok=True)
            for name in ai.all_keys():  # one that was typed before
                os.environ.pop(name, None)
        if fresh and self.first:
            self.path.unlink(missing_ok=True)
        pressed = list[str]()
        for one in typed:
            pressed += [one] if isinstance(one, Pasted) else keys(one.replace("CV\n", f"{self.file.as_posix()}\n"))
        self.window, said, self.ended = Window(pressed, *size, pictures=pictures), io.StringIO(), ""
        with (
            mock.patch.object(wizard, "Screen", return_value=contextlib.nullcontext(self.window)),
            mock.patch("rolecrawl.ui.confirm", side_effect=lambda _question, default=False: default),
            contextlib.redirect_stderr(said),
        ):
            try:
                self.given = init.your_settings(False, None, pages=True)[2]
            except (StopIteration, KeyboardInterrupt, SystemExit) as e:
                self.ended = type(e).__name__
        self.said = " ".join(said.getvalue().split())
        return "\n".join(self.window.grid.text()).rstrip()

    def page(self, *typed: str, **more: Any) -> str:
        """The page that is open after these keys."""
        self.type(*typed, **more)
        self.assertEqual(self.ended, "StopIteration", self.said)
        return self.window.last()


class FirstSetup(OnPages):
    def test_each_answer_stays_above_the_next_question(self) -> None:
        with mock.patch.object(screen, "WIDEST", 200):  # a temporary folder on Windows is longer than a line
            shown = self.type("CV\n", "\n" * 6, size=(200, 60))
        shown = shown.replace(str(self.root), "/r").replace("\\", "/")
        self.assertEqual(self.ended, "")
        self.assertEqual(
            shown.splitlines(),
            [
                *HERON,
                "",
                "  Set up rolecrawl",
                " Job hunting made simple",
                "",
                " ✓ cv    Where is your CV?",
                "         /r/home/Documents/CV.txt",
                "",
                " ✓ home  Which country do you live in?",
                "         Ireland",
                "",
                " ✓ jobs  Which job titles do you want?",
                "         Staff Nurse",
                "",
                " ✓ work  How do you want to work?",
                "         Remote",
                "",
                " ✓ type  What contract types would you accept?",
                "         Permanent",
                "",
                " ✓ time  Do you want full-time or part-time work?",
                "         Full-time",
                "",
                " ✓ save  Where should rolecrawl save your jobs and documents?",
                "         /r/home/Notes",
            ],
        )
        now = self.set()
        self.assertEqual(settings.problems(now), [])
        self.assertEqual(
            (now["applicant_name"], now["country"], now["job_titles"]), ("Marta Ruiz", "Ireland", ["Staff Nurse"])
        )
        self.assertEqual((now["evidence_file"], now["ai_provider"]), ("~/Notes/Rolecrawl/Evidence.md", "claude-code"))
        self.assertFalse(saved_files.saved(questions.STOPPED_FILE).exists())

    def test_a_vault_that_has_a_board_already_gets_no_second_one(self) -> None:
        notes = self.root / "home" / "Notes"
        for there, folder in (("Job search", "Rolecrawl"), ("Job search/Roles", "Job search")):
            with self.subTest(there):
                (notes / there).mkdir(parents=True)
                self.type("CV\n", "\n" * 6)
                now = self.set()
                self.assertEqual((self.ended, now["tracker_folder"]), ("", folder))
                self.assertEqual(now["evidence_file"], f"~/Notes/{folder}/Evidence.md")
                self.assertEqual(now["master_cv"], f"~/Notes/{folder}/Master CV.html")

    def test_the_last_page_says_that_enter_searches(self) -> None:
        self.assertIn("Step 7 of 7 • Enter Search for jobs", self.page("CV\n", "\n" * 5))
        self.assertNotIn("Search for jobs", self.page("CV\n", "\n" * 4))

    def test_the_first_page_has_no_way_back_and_esc_does_nothing_there(self) -> None:
        page = self.page("!!!")
        self.assertIn("Where is your CV?", page)
        self.assertNotIn("Back", page)

    def test_a_question_that_hangs_on_another_is_a_step_within_it(self) -> None:
        start = ["CV\n", "\n\n", " ↓ \n"]  # hybrid alone
        self.assertIn("Step 4a of 7", self.page(*start))
        self.assertIn("Step 4b of 7", self.page(*start, "Dublin\n"))
        self.assertIn("Step 4c of 7", self.page(*start, "Dublin\n\n"))
        self.assertIn("Step 5 of 7", self.page(*start, "Dublin\n\n\n"))

    def test_a_cv_is_needed_and_one_that_cannot_be_read_is_named(self) -> None:
        self.assertIn("▶ A CV is needed to rate jobs.", self.page("\n"))
        gone = Path("/gone.docx")  # with a \ on Windows
        self.assertIn(f"▶ There is no file at {gone}. Check the name", self.page("/gone.docx\n"))

    def test_your_name_is_asked_when_neither_the_cv_nor_your_account_has_it(self) -> None:
        self.account.return_value = ""
        self.file.write_text("Cared for two patients each shift.\n" * 5, encoding="utf-8")
        self.assertIn("What is your full name?\nStep 1a of 7", self.page("CV\n"))
        self.assertIn("A name is needed for the CV and cover letters.", self.page("CV\n", "\n"))
        self.type("CV\n", "Jo Lee\n", "\n", "nurse\n", "\n" * 4)
        self.assertEqual((self.ended, self.set()["applicant_name"]), ("", "Jo Lee"))

    def test_a_country_that_nothing_gives_has_to_be_picked(self) -> None:
        self.here.return_value = ""
        self.assertIn("● Select a country", self.page("CV\n"))
        self.assertIn("▶ A country is needed to find jobs.", self.page("CV\n", "\n"))
        self.type("CV\n", "Spain\n", "\n" * 5)
        self.assertEqual(self.set()["country"], "Spain")

    def test_another_country_says_where_to_add_it(self) -> None:
        page = self.page("CV\n", "Another\n")
        self.assertIn("“Add a country”", page)
        self.assertIn("Select one from the list, or press Ctrl+C to add it.", page.replace("\n", " "))

    def test_the_town_of_the_cv_is_ticked_and_the_next_page_says_what_each_distance_adds(self) -> None:
        self.file.write_text(FROM_LEEDS, encoding="utf-8")
        self.here.return_value = "United Kingdom"
        start = ["CV\n", "\n\n", " ↓ \n"]
        self.assertIn("› ■ Leeds\n□ Another town:", self.page(*start))
        self.assertIn("Adds Bradford, Wakefield, Dewsbury and 34 more.", self.page(*start, "\n"))
        self.type(*start, "\n" * 6)
        now = self.set()
        self.assertEqual((now["commutable"], now["commute_distance"], now["home"]), (["Leeds"], "10 miles", "Leeds"))

    def test_a_town_on_no_map_is_kept_when_enter_is_pressed_again(self) -> None:
        start = ["CV\n", "\n\n", " ↓ \n"]
        page = self.page(*start, "Corkk\n").replace("\n", " ")
        self.assertIn("“Corkk” is not on the map of Ireland. The closest name is Cork. To keep “Corkk”, press", page)
        self.type(*start, "Corkk\n\n", "\n" * 5)
        self.assertEqual((self.ended, self.set()["commutable"]), ("", ["Corkk"]))
        self.assertIn(
            "'Corkk' is not on rolecrawl's map of your country", self.said + str(settings.corrections(self.set()))
        )

    def test_a_distance_is_no_town_however_often_enter_is_pressed(self) -> None:
        page = self.page("CV\n", "\n\n", " ↓ \n", "10 miles\n\n\n")
        self.assertIn("Only the town goes here. The next question asks how far.", page)

    def test_a_whole_country_is_taken_when_enter_is_pressed_again(self) -> None:
        start = ["CV\n", "\n\n", " ↓ \n"]
        page = self.page(*start, "Ireland\n").replace("\n", " ")
        self.assertIn("Every office in Ireland then counts as within reach. To keep “Ireland”, press Enter", page)
        self.type(*start, "Ireland\n\n", "\n" * 6)
        self.assertEqual((self.ended, self.set()["commutable"]), ("", ["Ireland"]))

    def test_a_city_that_is_a_country_needs_no_town(self) -> None:
        self.here.return_value = "Singapore"
        page = self.page("CV\n", "\n\n", " ↓ \n")
        self.assertNotIn("town", page)
        self.type("CV\n", "\n\n", " ↓ \n", "\n" * 4)
        self.assertEqual((self.ended, self.set()["commutable"]), ("", ["Singapore"]))

    def test_the_typed_title_is_spelt_as_most_adverts_do(self) -> None:
        self.type("CV\n", "\n", "data engineer\n", "\n" * 4)
        self.assertEqual(self.set()["job_titles"], ["Staff Nurse", "Data Engineer"])

    def test_a_broad_title_is_said_once_the_pages_are_done(self) -> None:
        self.type("CV\n", "\n", "engineer\n", "\n" * 4)
        self.assertEqual(self.ended, "")
        self.assertIn("Engineer alone also finds Civil Engineer and Sales Engineer.", self.said)


class TheHeron(OnPages):
    """Above the title of a first setup, until the first key. `Window` checks that nothing else on the screen changes."""

    def test_it_moves_above_the_first_question_which_is_there_from_the_start(self) -> None:
        for seen in (0, 1, 7, len(PICTURES) - 1):
            with self.subTest(seen):
                shown = self.type(pictures=seen).splitlines()
                self.assertEqual(shown[:18], PICTURES[seen] if seen == len(PICTURES) - 1 else HERON)
                self.assertEqual(shown[18:21], ["", "  Set up rolecrawl", " Job hunting made simple"])
                self.assertIn("Where is your CV?", shown[22])

    def test_the_first_key_takes_it_to_its_end_and_counts(self) -> None:
        for seen in (0, 5):
            shown = self.type("~", size=(80, 40), pictures=seen)
            self.assertEqual(shown.splitlines()[:18], HERON)
            self.assertIn("~", self.window.last())
        self.type("CV\n", "\n" * 6, pictures=5)
        self.assertEqual((self.ended, self.set()["job_titles"]), ("", ["Staff Nurse"]))

    def test_a_first_paste_counts_too(self) -> None:
        self.type(Pasted(str(self.file)), pictures=3)
        self.assertIn(self.file.name, self.window.last())

    def test_it_needs_room_for_the_whole_first_page(self) -> None:
        self.assertIn(HERON[1], self.type(size=wizard.ROOM))
        self.assertEqual(wizard.ROOM, (64, 29))
        self.assertEqual(self.window.grid.top, 0)
        for size in ((63, 60), (80, 28), (80, 24)):
            with self.subTest(size):
                shown = self.type(size=size)
                self.assertTrue(shown.startswith("  Set up rolecrawl"), shown)

    def test_a_new_size_of_the_window_stops_it_where_it_is_and_the_page_is_whole(self) -> None:
        for size in ("120x50", "64x30", "80x27", "80x25", "80x24", "80x10", "63x40", "30x40"):
            for folds in (True, False):
                with self.subTest(size, folds=folds), mock.patch.object(Window, "__init__", folded(folds)):
                    self.type(f"{{{size}}}", "~", pictures=4)
                    self.assertEqual(self.window.film, [])
                    self.assertIn("~", self.window.last())
                    if size == "120x50":
                        self.assertEqual(self.window.grid.text()[:18], PICTURES[4])

    def test_a_setup_that_goes_on_or_is_changed_has_none(self) -> None:
        self.type("CV\n", CTRL_C)
        self.assertNotIn("▀", self.type(fresh=False))
        self.type("CV\n", "\n" * 6)
        self.first = False
        self.assertNotIn("▀", self.type())

    def test_a_cv_without_a_name_is_an_answer_too(self) -> None:
        self.account.return_value = ""
        self.file.write_text("Cared for two patients each shift.\n" * 5, encoding="utf-8")
        self.type("CV\n", CTRL_C)
        self.assertIn(questions.YOUR_NAME, self.window.last() + self.window.grid.text()[-3])
        self.assertNotIn("▀", self.type(fresh=False))
        window = Window([])
        with (
            mock.patch.object(wizard, "Screen", return_value=contextlib.nullcontext(window)),
            contextlib.suppress(StopIteration),
        ):
            wizard.first(questions.Setup(have={}, cv=questions.Given(self.file, cv.read(self.file))))
        self.assertNotIn("▀", "".join(window.grid.text()))

    def test_ctrl_c_while_it_moves_stops_setup(self) -> None:
        self.type(CTRL_C, pictures=6)
        self.assertEqual((self.ended, self.said), ("KeyboardInterrupt", "Nothing was changed."))


def folded(folds: bool) -> Any:
    """What starts a Window that folds its lines when it is made narrower, or that cuts them off."""
    start = Window.__init__

    def started(self: Window, *args: Any, **more: Any) -> None:
        start(self, *args, **more | {"folds": folds})

    return started


class BothWays(OnPages):
    """The two ways of asking lead to the same config.toml."""

    CASES: ClassVar[dict[str, tuple[str, str, dict[str, list[str]], str]]] = {
        "remote": ("Ireland", CV, {}, "\n" * 6),
        "hybrid": (
            "United Kingdom",
            FROM_LEEDS,
            {
                questions.WORK: ["1, 2"],
                questions.TOWNS: ["Leeds, York"],
                questions.FAR: ["1"],
                questions.DAYS: ["3"],
                questions.CONTRACTS: ["1, 3"],
                questions.HOURS: ["3"],
            },
            "\n\n↓ \nYork\n↑\n↓↓\n↓↓ \n↓↓\n\n",
        ),
        "a town and its state": (
            "United States",
            CV,
            {questions.WORK: ["3"], questions.TOWNS: ["Portland, OR, Salem, OR"], questions.JOBS: ["Engineer"]},
            "\n Engineer\n ↓↓ \nPortland, OR,Salem, OR\n\n\n\n\n",
        ),
    }

    def test_the_same_answers_give_the_same_settings(self) -> None:
        for name, (country, text, typed, pressed) in self.CASES.items():
            with self.subTest(name):
                self.here.return_value = country
                self.file.write_text(text, encoding="utf-8")
                self.type("CV\n", pressed)
                self.assertEqual(self.ended, "", self.window.last())
                pages = self.set()
                self.path.unlink()
                self.answer({questions.WHERE_CV: [str(self.file)]} | typed)
                self.assertEqual(self.set(), pages)

    def test_towns_are_read_alike_with_the_state_or_country_after_them(self) -> None:
        """A comma parts a town from its country as well, so each part is read after the one before it."""
        america, britain = "United States", "United Kingdom"
        for country, typed, towns in (
            (britain, "Leeds, UK", ["Leeds"]),
            (britain, "Leeds, England, UK, York", ["Leeds", "York"]),
            ("Ireland", "Cork, Ireland", ["Cork"]),
            (america, "Portland, Maine", ["Portland, ME"]),
            (america, "Boston, MA, USA", ["Boston, MA"]),
            (america, "Austin, Dallas, Houston", ["Austin, TX", "Dallas, TX", "Houston, TX"]),
            (america, "Boston, New York", ["Boston, MA", "New York City, NY"]),
            (america, "Buffalo, New York", ["Buffalo, NY"]),
            (america, "Ontario, CA", ["Ontario, CA"]),
            (america, "Washington, D.C., Boston", ["Washington, DC", "Boston, MA"]),
            (america, "Town and Country, MO", ["Town and Country, MO"]),
            ("Canada", "Toronto, Laval, Quebec", ["Toronto, ON", "Laval, QC"]),
            (america, "Buffalo, New York, NY", ["Buffalo, NY", "New York City, NY"]),
            (america, "Los Angeles, Ontario, CA", ["Los Angeles, CA", "Ontario, CA"]),
            (america, "Toledo, Oregon, OH", ["Toledo, OH", "Oregon, OH"]),
            (america, "Truth or Consequences, NM", ["Truth or Consequences, NM"]),
            (america, "Yonkers, NY, New York, NY", ["Yonkers, NY", "New York City, NY"]),
            (america, "Yonkers, New York", ["Yonkers, NY", "New York City, NY"]),
            (america, "Seattle, Washington, DC", ["Seattle, WA", "Washington, DC"]),
            ("Switzerland", "Winterthur, Z\u00fcrich", ["Winterthur", "Z\u00fcrich"]),
            (britain, "Bangor, Wales", ["Bangor (Gwynedd)"]),
            (britain, "Newport (Telford and Wrekin), Shrewsbury", ["Newport (Telford and Wrekin)", "Shrewsbury"]),
            (britain, '"Newport (Telford and Wrekin)", Shrewsbury', ["Newport (Telford and Wrekin)", "Shrewsbury"]),
        ):
            with self.subTest(typed):
                self.here.return_value = country
                self.type("CV\n", "\n Nurse\n", " ↓ \n", f"{typed}\n", "\n" * 6)
                self.assertEqual((self.ended, self.set()["commutable"]), ("", towns), self.window.last())
                self.path.unlink()
                self.answer({questions.WHERE_CV: [str(self.file)], questions.WORK: ["2"], questions.TOWNS: [typed]})
                self.assertEqual(self.set()["commutable"], towns)

    def test_a_town_that_starts_a_row_of_its_own_says_nothing_of_the_one_above_it(self) -> None:
        for country, typed, towns in (
            ("United States", "Yonkers\u2193New York", ["Yonkers, NY", "New York City, NY"]),
            ("United States", "Buffalo\u2193New York", ["Buffalo, NY", "New York City, NY"]),
            ("Canada", "Montr\u00e9al\u2193Qu\u00e9bec", ["Montr\u00e9al, QC", "Qu\u00e9bec, QC"]),
            ("Switzerland", "Winterthur\u2193Z\u00fcrich", ["Winterthur", "Z\u00fcrich"]),
            ("Germany", "Trier\u2193Luxembourg\n", ["Trier", "Luxembourg"]),  # Enter again, as it is a whole country
            ("Germany", "Trier, Luxembourg\n", ["Trier", "Luxembourg"]),
            ("United Kingdom", "Leeds\u2193\u2191 \u2193York", ["York"]),  # the first was taken off again
            ("United Kingdom", "Bangor,\u2193Wales\n", ["Bangor", "Wales"]),
        ):
            with self.subTest(typed):
                self.here.return_value = country
                self.type("CV\n", "\n Nurse\n", " \u2193 \n", f"{typed}\n", "\n" * 6)
                self.assertEqual((self.ended, self.set()["commutable"]), ("", towns), self.window.last())

    def test_a_town_that_was_not_ticked_is_as_it_was_once_the_row_means_another(self) -> None:
        self.file.write_text(CV.replace("Valencia", "Bangor BT20 4AA"), encoding="utf-8")
        self.here.return_value = "United Kingdom"
        page = self.page("CV\n", "\n\n", " \u2193 \n", " \u2193Bangor, Wales,")
        self.assertIn("\u25a1 Bangor\n\u25a0 Bangor (Gwynedd)", page)

    def test_a_state_after_a_pasted_town_that_is_on_no_map_is_no_answer_of_its_own(self) -> None:
        start = ["CV\n", "\n\n", " \u2193 \n"]
        for country, pasted, left_out, listed in (
            ("United Kingdom", "Bangor, Llanfoo, Wales, York,", "Llanfoo", ["Bangor", "York"]),
            ("United States", "Boston, MA, Smallvillage, MA, Salem, MA,", "Smallvillage", ["Boston, MA", "Salem, MA"]),
        ):
            with self.subTest(pasted):
                self.here.return_value = country
                page = self.page(*start, Pasted(pasted))
                self.assertIn(f"Not added: {left_out}. Type each one to see why.", page)
                self.assertEqual(re.findall("\u25a0 (.+)", page), listed)
                self.assertIn(f"\u25a0 {left_out}", self.page(*start, Pasted(pasted), f"{left_out},,"))

    def test_a_long_list_of_towns_takes_no_time(self) -> None:
        self.here.return_value = "United States"
        start = ["CV\n", "\n\n", " \u2193 \n"]
        for between, many in ((", ", 30), ("\n", 30), (", USA\n", 66)):
            names = Known("United States").names[:many]
            pasted = Pasted(between.join(names))
            with self.subTest(between):
                with mock.patch.object(questions, "no_town", wraps=questions.no_town) as looked:
                    self.assertLess(support.seconds(partial(self.page, *start, pasted)), 5)
                self.assertLess(looked.call_count, many + 1)  # each once, however many come after it
                self.type(*start, pasted, "\n" * 7)
                self.assertEqual((self.ended, self.set()["commutable"]), ("", names))

    def test_each_name_that_may_be_no_town_is_asked_about(self) -> None:
        for typed, said in (
            ("Corkk; Dubln", "The closest name is Cork. \u201cDubln\u201d is not on the map of Ireland."),
            ("Corkk; Dubln", "To keep them, press Enter again."),
            ("Corkk; within 10 miles", "Only the town goes here. The next question asks how far."),
        ):
            with self.subTest(typed):
                start = ["CV\n", "\n\n", " \u2193 \n"]
                self.assertIn(said, self.page(*start, f"{typed}\n").replace("\n", " "))
                self.assertIn(said, self.page(*start, Pasted(f"{typed}, Galway,"), f"{typed}\n").replace("\n", " "))
        for pasted, typed in (("Corkk;  Dubln, Galway,", "Corkk; Dubln"), ("Corkk, Galway,", "Sligo; Corkk")):
            with self.subTest(pasted):
                page = self.page(*start, Pasted(pasted), f"{typed}\n").replace("\n", " ")
                self.assertIn("\u201cCorkk\u201d is not on the map of Ireland.", page)
        self.assertIn("Only the town goes here.", self.page(*start, "Corkk; within 10 miles\n\n"))
        self.type(*start, "Corkk; Dubln\n\n", "\n" * 7)
        self.assertEqual((self.ended, self.set()["commutable"]), ("", ["Corkk", "Dubln"]))

    def test_a_town_that_was_kept_once_is_not_asked_about_again(self) -> None:
        page = self.page("CV\n", "\n\n", " \u2193 \n", "Corkk,,Galway,")
        self.assertIn("\u25a0 Corkk\n\u25a0 Galway", page)
        self.assertNotIn("not on the map", page)

    def test_two_titles_with_an_and_between_them_are_no_one_title(self) -> None:
        page = self.page("CV\n", "\n", "Nurse and Midwife\n").replace("\n", " ")
        self.assertIn("would be looked for as one name. If it is more than one, type Nurse, Midwife.", page)
        known = next(title for title in questions.known_titles() if " and " in title)
        self.type("CV\n", "\n", f"{known.lower()}\n", "\n" * 6)
        self.assertEqual((self.ended, self.set()["job_titles"]), ("", ["Staff Nurse", known]))
        self.path.unlink()
        self.answer({questions.WHERE_CV: [str(self.file)], questions.JOBS: [known]})
        self.assertEqual(self.set()["job_titles"], [known])


class GoingBack(OnPages):
    def test_esc_returns_to_the_question_before_with_its_answer_and_takes_it_off_the_screen(self) -> None:
        shown = self.type("CV\n", "\n\n", "!!")
        self.assertNotIn("✓ home", shown)
        self.assertIn("● Ireland", shown)
        self.assertIn("✓ cv", shown)
        self.type("CV\n", "\n\n", "!!", "Spain\n", "\n" * 5)
        self.assertEqual((self.ended, self.set()["country"]), ("", "Spain"))

    def test_half_an_answer_is_there_when_they_return(self) -> None:
        self.assertIn("■ Chef", self.page("CV\n", "\n", "Chef!", "\n"))

    def test_a_page_that_the_answer_no_longer_needs_is_not_asked_again(self) -> None:
        start = ["CV\n", "\n\n", " ↓ \n", "Cork\n", "\n"]
        self.assertIn("How do you want to work?", self.page(*start, "!!!"))
        self.type(*start, "!!!", " ↓ \n", "\n" * 3)
        now = self.set()
        self.assertEqual((self.ended, now["work_setup"]), ("", ["remote"]))
        self.assertNotIn("commute_distance", {k for k, v in now.items() if v})

    def test_a_limit_of_office_days_goes_once_it_says_nothing(self) -> None:
        start = ["CV\n", "\n\n", " ↓ \n", "Cork\n", "\n", "↓↓\n"]
        self.type(*start, "\n" * 3)
        self.assertEqual((self.ended, self.set()["office_days_max"]), ("", 3))
        self.type(*start, "!!!!", "↓↓ \n", "\n" * 5)  # on-site too, so any number of days
        now = self.set()
        self.assertEqual((self.ended, now["work_setup"]), ("", ["hybrid", "on-site"]))
        self.assertNotEqual(now.get("office_days_max"), 3)

    def test_another_country_takes_the_towns_of_the_one_before_with_it(self) -> None:
        start = ["CV\n", "\n\n", " ↓ \n", "Cork\n"]
        page = self.page(*start, "!!!!", "Spain\n", "\n\n")
        self.assertIn("Add the towns to search", page)
        self.assertNotIn("Cork", page)

    def test_another_cv_takes_the_titles_of_the_one_before_with_it(self) -> None:
        other = self.docs / "Other.txt"
        other.write_text("Jo Lee\nMidwife, Clinic, 2020 to now\n" + "Cared for two.\n" * 9, encoding="utf-8")
        page = self.page("CV\n", "\n\n", "!!!", "{clear}", f"{other}\n", "\n")
        self.assertIn("› ■ Midwife", page)
        self.assertNotIn("Nurse", page)


class Stopped(OnPages):
    def test_one_stopped_at_the_check_line_by_line_does_not_search_by_itself(self) -> None:
        said = self.answer({questions.WHERE_CV: [str(self.file)]}, stop_at="Is this right?")
        self.assertIn("To continue where you stopped, run", said)
        page = self.page("", fresh=False)
        self.assertIn("Enter Search for jobs", page)
        self.assertFalse(self.path.exists())
        self.type("\n", fresh=False)
        self.assertEqual((self.ended, self.set()["job_titles"]), ("", ["Staff Nurse"]))

    def test_a_line_that_was_half_changed_at_the_check_is_asked_again(self) -> None:
        given = {questions.WHERE_CV: [str(self.file)], questions.WORK: ["1", "2"], "Is this right?": ["6"]}
        self.answer(given, stop_at=questions.TOWNS)
        self.assertEqual(self.questions()[-1], questions.TOWNS)
        self.assertIn(questions.WORK, self.page("", fresh=False))
        self.type("\nDublin\n", "\n" * 6, fresh=False)
        self.assertEqual((self.ended, self.set()["commutable"]), ("", ["Dublin"]))

    def test_a_name_that_was_not_given_yet_is_asked_for_in_both_ways(self) -> None:
        self.account.return_value = ""
        self.file.write_text("Cared for two patients each shift.\n" * 5, encoding="utf-8")
        given = {questions.WHERE_CV: [str(self.file)], questions.JOBS: ["Nurse"]}
        self.answer(given, stop_at=questions.YOUR_NAME)
        self.assertIn(questions.YOUR_NAME, self.page("\n", fresh=False))
        self.answer(given, stop_at=questions.YOUR_NAME)
        self.answer(given | {questions.YOUR_NAME: ["Jo Lee"]})
        self.assertIn(questions.YOUR_NAME, self.questions())
        self.assertEqual(self.set()["applicant_name"], "Jo Lee")

    ALL: ClassVar[list[str]] = ["CV\n", "\n", "\n", " ↓ \n", "Cork\n", "\n", "\n", "\n", "\n", "\n"]

    def test_wherever_it_is_stopped_it_goes_on_there_and_ends_the_same(self) -> None:
        self.type(*self.ALL)
        self.assertEqual(self.ended, "")
        whole = self.set()
        for done in range(1, len(self.ALL)):
            with self.subTest(done):
                shown = self.type(*self.ALL[:done], CTRL_C)
                self.assertEqual(self.ended, "KeyboardInterrupt")
                self.assertIn(f"Setup cancelled. To continue where you stopped, run {files.program()} init.", self.said)
                self.assertNotIn("Ctrl+C Cancel", shown)
                self.assertFalse(self.path.exists())
                # A step of several questions is asked from its first one, with the answers it had.
                half = {4: "\nCork\n\n\n\n\n\n", 5: "\n" * 7, 6: "\n" * 7}
                rest = half.get(done, "".join(self.ALL[done:]))
                shown = self.type(rest, fresh=False)
                self.assertEqual(self.ended, "", shown)
                self.assertIn("✓ cv", shown)
                self.assertEqual(self.set(), whole)

    def test_one_stopped_at_once_says_no_more_than_that(self) -> None:
        self.type(CTRL_C)
        self.assertEqual(self.said, "Nothing was changed.")

    def test_a_damaged_file_of_answers_is_no_reason_to_stop(self) -> None:
        for text in ("{half", "[]", '{"part": "first", "settings": 3}', json.dumps({"part": "first", "answered": 3})):
            saved_files.saved(questions.STOPPED_FILE).write_text(text, encoding="utf-8")
            with self.subTest(text):
                self.assertIn("Where is your CV?", self.page("", fresh=False))

    def test_a_full_disk_stops_no_question(self) -> None:
        with mock.patch.object(saved_files, "save_state", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            self.type("CV\n", "\n", CTRL_C)
        self.assertIn("Your answers could not be kept (No space left on device), and nothing was changed", self.said)

    def test_a_cv_that_has_gone_since_is_asked_for_again(self) -> None:
        self.type("CV\n", "\n\n", CTRL_C)
        self.file.unlink()
        self.assertIn("Where is your CV?", self.page("", fresh=False))

    def test_a_cv_given_with_from_is_no_question(self) -> None:
        given = questions.Given(self.file, cv.read(self.file))
        window = Window([])
        setup = questions.Setup(have={}, cv=given)
        with (
            mock.patch.object(wizard, "Screen", return_value=contextlib.nullcontext(window)),
            contextlib.suppress(StopIteration),
        ):
            wizard.first(setup)
        self.assertIn("Which country do you live in?", window.last())
        self.assertEqual(setup.have["applicant_name"], "Marta Ruiz")
        self.assertNotIn("▀", "".join(window.grid.text()))


class TheAi(OnPages):
    """Which AI, asked unless Claude Code is the only one that is ready."""

    START: ClassVar[list[str]] = ["CV\n", "\n" * 5]

    def setUp(self) -> None:
        super().setUp()
        self.ready.return_value = []
        self.states = dict(NONE_READY)

    def pick(self, name: str) -> str:
        return choose_ai.title(ai.PROVIDERS[name]) + "\n"

    def test_the_ones_that_can_be_used_here_are_in_groups(self) -> None:
        page = self.page(*self.START)
        self.assertIn("Which AI should read your CV and rate jobs?", page)
        for heading in ("Use your plan", "Use an API key"):
            self.assertIn(heading, page)
        self.assertNotIn("On this computer", page)  # none answers
        self.assertIn("Step 7 of 8", page)

    def test_one_that_reads_or_keeps_the_cv_says_so_before_it_is_picked(self) -> None:
        for name, note in choose_ai.NOTES.items():
            with self.subTest(name):
                page = self.page(*self.START, name).replace("\n", " ")
                self.assertIn(note, page)
        warned = {choose_ai.title(row) for row in ai.PROVIDERS.values() if choose_ai.first_know(row)}
        self.assertEqual(set(choose_ai.NOTES), warned)

    def test_a_program_that_is_signed_out_says_how_to_sign_in_and_is_taken_once_it_is(self) -> None:
        lacks = ("Claude Code is signed out", "to fix it, sign in")
        with mock.patch.object(choose_ai, "not_ready", side_effect=[lacks, ("", "")]):
            shown = self.type(*self.START, self.pick("claude-code"), "\n", "\n")
        self.assertIn("✓ ai    Which AI", shown)
        self.assertEqual((self.ended, self.set()["ai_provider"]), ("", "claude-code"))
        with mock.patch.object(choose_ai, "not_ready", return_value=lacks):
            page = self.page(*self.START, self.pick("claude-code")).replace("\n", " ")
        self.assertRegex(page, r"▶ Claude Code is signed out\. .+\. Then press Enter\.")

    def test_in_a_container_a_token_needs_setup_to_start_again(self) -> None:
        lacks = ("Claude Code is signed out", "to fix it, sign in")
        with (
            mock.patch.object(choose_ai, "not_ready", return_value=lacks),
            mock.patch("rolecrawl.systems.in_image", return_value=True),
        ):
            page = self.page(*self.START, self.pick("claude-code")).replace("\n", " ")
        self.assertRegex(page, r"press Ctrl\+C, .+CLAUDE_CODE_OAUTH_TOKEN.+ Then run .+ init again\.")
        self.assertNotIn("Then press Enter.", page)

    def test_a_key_is_asked_for_tried_and_saved_and_never_shown(self) -> None:
        page = self.page(*self.START, self.pick("gemini"))
        self.assertIn("Paste your Gemini key\nGet one at ", page)
        self.assertIn("A key is needed to use Gemini.", self.page(*self.START, self.pick("gemini"), "\n"))
        shown = self.type(*self.START, self.pick("gemini"), KEY, "\n\n")
        self.assertEqual((self.ended, self.set()["ai_provider"]), ("", "gemini"))
        self.assertNotIn(KEY, shown + self.said + str(self.window.pages) + self.path.read_text(encoding="utf-8"))
        self.assertIn(f"GEMINI_API_KEY={KEY}", files.env_file().read_text(encoding="utf-8").replace('"', ""))
        self.assertEqual(self.tries.call_args.args[0]["ai_provider"], "gemini")

    def test_a_key_that_is_refused_is_asked_for_again_and_never_saved(self) -> None:
        self.tries.return_value = llm.ClaudeError("no", ai.Fault.SIGNED_OUT)
        page = self.page(*self.START, self.pick("gemini"), KEY, "\n").replace("\n", " ")
        self.assertIn("Gemini refused that key. Copy the whole of it, or make another.", page)
        self.assertFalse(files.env_file().exists())
        self.assertNotIn("GEMINI_API_KEY", os.environ)

    def test_one_that_does_not_answer_is_taken_when_enter_is_pressed_again(self) -> None:
        self.tries.return_value = llm.ClaudeError("It took too long.", ai.Fault.SLOW)
        page = self.page(*self.START, self.pick("gemini"), KEY, "\n").replace("\n", " ")
        self.assertIn("Gemini could not be reached. It took too long. To go on with it, press Enter again.", page)
        self.type(*self.START, self.pick("gemini"), KEY, "\n\n\n")
        self.assertEqual((self.ended, self.set()["ai_provider"]), ("", "gemini"))
        self.assertIn("Gemini could not be reached. It took too long.", self.said)

    def test_claude_code_is_asked_the_short_question_too_when_it_is_picked(self) -> None:
        self.type(*self.START, self.pick("claude-code"), "\n")
        self.assertEqual(self.tries.call_args.args[0]["ai_provider"], "claude-code")
        self.assertIn("Claude Code works.", self.said)
        self.tries.return_value = blocked_by_organisation()
        page = self.page(*self.START, self.pick("claude-code")).replace("\n", " ")
        self.assertRegex(page, "▶ Claude Code refused. Your organisation does not allow Claude Code")
        self.assertRegex(" ".join(page.split()), r"To go on with it, press Enter again\. Details: \S+")

    def test_claude_code_alone_is_tried_before_the_first_question_and_is_no_question_when_it_works(self) -> None:
        self.ready.return_value = ["claude-code"]
        shown = self.type("CV\n", "\n" * 6)
        self.assertEqual((self.ended, self.tries.call_count), ("", 1), shown)
        self.assertEqual(self.tries.call_args.args[0]["applicant_name"], questions.EXAMPLE_NAME)  # nothing of yours
        self.assertNotIn("Which AI", shown)
        self.assertIn("Claude Code works.", self.said)

    def test_claude_code_alone_becomes_a_question_with_the_reason_when_it_refuses(self) -> None:
        self.ready.return_value, self.states = ["claude-code"], {"claude-code": "ready"}
        self.tries.return_value = blocked_by_organisation()
        page = " ".join(self.page(*self.START).split())
        self.assertIn("Step 7 of 8", page)
        self.assertIn("Claude Code refused. Your organisation does not allow Claude Code", page)
        self.tries.reset_mock()
        self.type(*self.START, self.pick("claude-code"), "\n")  # tried once more, and taken all the same
        self.assertEqual((self.ended, self.set()["ai_provider"], self.tries.call_count), ("", "claude-code", 2))
        self.assertIn("Claude Code refused. Your organisation does not allow Claude Code", self.said)
        self.assertEqual(self.said.count("does not allow Claude Code"), 1)

    def test_a_setup_that_goes_on_shows_again_why_the_ai_that_was_taken_does_not_work(self) -> None:
        self.ready.return_value, self.states = ["claude-code"], {"claude-code": "ready"}
        self.tries.return_value = blocked_by_organisation()
        self.type(
            *self.START, self.pick("claude-code"), CTRL_C
        )  # taken all the same, then stopped at the last question
        page = " ".join(self.page("", fresh=False).split())
        self.assertIn("Step 7 of 8", page)
        self.assertIn("Claude Code refused. Your organisation does not allow Claude Code", page)
        self.type(*self.START, self.pick("claude-code"), CTRL_C)
        self.type(self.pick("claude-code"), "\n", fresh=False)
        self.assertEqual((self.ended, self.set()["ai_provider"]), ("", "claude-code"))
        self.assertIn("Claude Code refused. Your organisation does not allow Claude Code", self.said)

    def test_a_company_that_blocks_claude_code_is_led_to_an_ai_with_a_key(self) -> None:
        self.ready.return_value, self.states = ["claude-code"], {"claude-code": "ready", "gemini": "here"}
        self.tries.side_effect = self.refuses("claude-code")
        page = " ".join(self.page(*self.START).split())
        self.assertIn("Choose an AI with a key when setup asks which AI to use.", page)
        self.assertNotIn("--only", page)  # there are no settings for it to change
        self.assertIn("Gemini, about", page)
        self.type(*self.START, self.pick("gemini"), KEY, "\n\n")
        self.assertEqual((self.ended, self.set()["ai_provider"]), ("", "gemini"))
        self.assertIn("Gemini works.", self.said)
        with mock.patch.object(llm, "signed_out", return_value=None):
            self.assertEqual(init.cannot_rate(settings.load(self.set())), "")

    def test_an_ai_that_is_taken_although_it_refused_leaves_the_command_that_changes_it(self) -> None:
        self.ready.return_value, self.states = ["claude-code"], {"claude-code": "ready"}
        self.tries.side_effect = self.refuses("claude-code")
        self.type(*self.START, self.pick("claude-code"), "\n")
        self.assertEqual((self.ended, self.set()["ai_provider"]), ("", "claude-code"))
        self.assertIn(f"Run `{files.program()} init --only ai`, and choose an AI with a key.", self.said)
        self.assertNotIn("when setup asks", self.said)  # it has ended

    def refuses(self, name: str) -> Callable[..., llm.ClaudeError | None]:
        """The short question, which a company's block answers for this AI alone, in the words of this moment."""
        failed = ai.Failed(ai.Fault.BLOCKED_BY_ORGANISATION)

        def asked(cfg: dict[str, Any]) -> llm.ClaudeError | None:
            row = ai.PROVIDERS[ai.named(cfg)[1]]
            return llm.explained(row, failed, ai.Ask(rules="", prompt="", model="")) if row.name == name else None

        return asked

    def test_a_setup_that_goes_on_tests_the_ai_that_was_taken_whichever_others_are_ready(self) -> None:
        self.states = {"claude-code": "ready", "gemini": "ready"}
        for taken, ready in (
            ("claude-code", ["claude-code", "gemini"]),
            ("gemini", ["claude-code", "gemini"]),
            ("gemini", ["claude-code"]),
            ("gemini", []),
        ):
            title = choose_ai.title(ai.PROVIDERS[taken])
            for works in (True, False):
                with (
                    self.subTest(taken=taken, ready=ready, works=works),
                    mock.patch.object(llm, "signed_out", return_value=None),
                ):
                    choose_ai.tried.clear()
                    self.ready.return_value = ["claude-code", "gemini"]  # so that the page on the AI is asked
                    self.tries.side_effect = self.refuses(taken)
                    typed = [KEY, "\n\n"] if taken == "gemini" else ["\n"]
                    self.type(*self.START, self.pick(taken), *typed, CTRL_C)
                    self.assertEqual(self.ended, "KeyboardInterrupt")
                    choose_ai.tried.clear()  # another process, which reads the key from its file
                    self.ready.return_value = ready
                    self.tries.side_effect = None if works else self.refuses(taken)
                    page = " ".join(self.page("", fresh=False).split())
                    self.assertIn("Step 8 of 8" if works else "Step 7 of 8", page)
                    self.assertEqual(f"{title} refused. Your organisation does not allow" in page, not works)
                    choose_ai.tried.clear()
                    self.type("\n" if works else "\n\n\n", fresh=False)
                    self.assertEqual((self.ended, self.set()["ai_provider"]), ("", taken))
                    why = init.cannot_rate(settings.load(self.set()))
                    self.assertEqual(why.partition(". ")[0], "" if works else f"{title} refused when it was tested")

    def test_a_setup_that_goes_on_with_another_ai_is_not_asked_again_for_claude_code(self) -> None:
        own = next(row for row in ai.PROVIDERS.values() if row.own_server and not row.pick)
        self.ready.return_value, self.states = ["claude-code"], {"claude-code": "ready", own.name: "ready"}
        self.tries.side_effect = lambda raw, *_, **__: (
            blocked_by_organisation() if raw["ai_provider"] == "claude-code" else None
        )
        with mock.patch.object(choose_ai, "server_url", return_value="http://localhost:11434/v1"):
            self.type(*self.START, self.pick(own.name), "qwen3:8b\n", CTRL_C)
            self.assertIn("Step 8 of 8", self.page("", fresh=False))

    def test_what_can_be_no_key_is_refused_before_anything_is_sent(self) -> None:
        page = self.page(*self.START, self.pick("gemini"), "two words\n").replace("\n", " ")
        self.assertIn("That is no key", page)
        self.tries.assert_not_called()

    def test_back_from_the_key_returns_to_the_ais_and_another_can_be_picked(self) -> None:
        shown = self.type(*self.START, self.pick("gemini"), "abc!", self.pick("claude-code"), "\n")
        self.assertEqual((self.ended, self.set()["ai_provider"]), ("", "claude-code"), shown)
        self.assertNotIn("Paste your", shown)

    def test_a_server_of_your_own_is_asked_for_its_model(self) -> None:
        own = next(row for row in ai.PROVIDERS.values() if row.own_server and not row.pick)
        self.states[own.name] = "ready"
        with mock.patch.object(choose_ai, "server_url", return_value="http://localhost:11434/v1"):
            page = self.page(*self.START, self.pick(own.name))
            self.assertIn("Which of its models should it use?", page)
            self.type(*self.START, self.pick(own.name), "qwen3:8b\n", "\n")
        now = self.set()
        self.assertEqual((self.ended, now["ai_provider"], now["review_model"]), ("", own.name, "qwen3:8b"))
        self.assertEqual(now["ai_url"], "http://localhost:11434/v1")

    def test_ctrl_c_while_an_ai_is_tried_keeps_the_answers(self) -> None:
        self.tries.side_effect = KeyboardInterrupt
        self.type(*self.START, self.pick("gemini"), KEY, "\n")
        self.assertEqual(self.ended, "KeyboardInterrupt")
        self.assertIn("To continue where you stopped", self.said)
        self.assertNotIn(KEY, saved_files.saved(questions.STOPPED_FILE).read_text(encoding="utf-8"))


class SetUpAlready(OnPages):
    """init again: the answers as a list, and only what is changed there changes."""

    LIST = "Select an answer to change"
    first = False

    def setUp(self) -> None:
        super().setUp()
        self.path.parent.mkdir(exist_ok=True)
        self.old = files.read_toml(TEST_CONFIG) | {"strengths": ["my own words"], "work_setup": ["remote"]}
        self.old |= {
            "employment_types": ["permanent"],
            "job_titles": ["nurse", "midwife"],
            "ai_provider": "claude-code",
        }
        self.old |= {"claude_backend": ""}
        self.old.pop("hours", None)
        body = "".join(f"{k} = {files.toml_value(v)}\n" for k, v in self.old.items())
        self.path.write_text(f"# my comment\n{body}", encoding="utf-8")

    def test_enter_changes_nothing_at_all(self) -> None:
        before = self.path.read_bytes()
        shown = self.type("\n")
        self.assertEqual((self.ended, self.path.read_bytes()), ("", before))
        self.assertIn("✓ edit  Select an answer to change\n         Change nothing", shown)
        self.assertIn("Every setting checks out", self.said)

    def test_one_answer_is_changed_and_all_else_stays(self) -> None:
        page = self.page("Job titles\n")
        self.assertIn("■ nurse\n■ midwife", page)
        self.assertNotIn("Step", page)
        page = self.page("Job titles\n", "↓ \n")
        self.assertIn(self.LIST, page)
        self.assertIn("● Job titles: nurse", page)
        self.assertIn("○ Save the changes", page)
        shown = self.type("Job titles\n", "↓ \n", "Save\n")
        self.assertEqual((self.ended, self.set()["job_titles"]), ("", ["nurse"]))
        self.assertNotIn("Which job titles", shown)  # only the list is left
        self.assertIn("# my comment", self.path.read_text(encoding="utf-8"))
        changed = {k for k, v in self.set().items() if v != self.old.get(k)}
        self.assertLessEqual(changed, {"job_titles", "search_terms", "candidate", "field"})

    def test_esc_leaves_the_answer_as_it_was(self) -> None:
        before = self.path.read_bytes()
        page = self.page("Job titles\n", "↓ !")
        self.assertIn("● Job titles: nurse, midwife", page)
        self.assertIn("○ Change nothing", page)
        page = self.page("How you want\n", "↓ \n", "Leeds\n", "!!!")
        self.assertIn(self.LIST, page)
        self.type("How you want\n", "↓ \n", "Leeds\n", "!!!", "Change nothing\n")
        self.assertEqual((self.ended, self.path.read_bytes()), ("", before))

    def test_every_answer_can_be_opened_and_left(self) -> None:
        before = self.path.read_bytes()
        self.ready.return_value = []
        for n in range(1, len(questions.PAGE) + 1):
            with self.subTest(questions.PAGE[n - 1].label):
                self.assertNotIn(self.LIST, self.page("↓" * n, "\n"))
                self.type("↓" * n, "\n", "!", "Change nothing\n")
                self.assertEqual((self.ended, self.path.read_bytes()), ("", before))

    def test_someone_without_a_distance_keeps_that_until_they_pick_one(self) -> None:
        page = self.page("How you want\n", "↓ \n", "Leeds\n")
        self.assertIn(f"● {questions.ONLY_THESE}", page)
        self.type("How you want\n", "↓ \n", "Leeds\n", "\n\n", "Save\n")
        self.assertFalse(self.set().get("commute_distance"))
        self.type("How you want\n", "\n", "\n", "↓\n", "\n", "Save\n")
        self.assertEqual(self.set()["commute_distance"], "5 miles")

    def test_a_long_answer_is_whole_in_the_note_under_it(self) -> None:
        titles = [f"job title number {n}" for n in range(12)]
        text = files.set_toml(self.path.read_text(encoding="utf-8"), {"job_titles": titles})
        self.path.write_text(text or "", encoding="utf-8")
        page = self.page("Job titles")
        self.assertIn(titles[-1], page.replace("\n", " "))

    def test_a_change_from_a_setup_that_was_stopped_is_no_change_of_nothing(self) -> None:
        self.type("Job titles\n", " Chef\n", CTRL_C)
        page = self.page("", fresh=False)
        self.assertIn("Going on from the setup you stopped", self.said)
        self.assertIn("● Save the changes", page)
        self.type("\n", fresh=False)
        now = self.set()
        self.assertEqual((self.ended, now["job_titles"]), ("", ["midwife", "Chef"]))
        # What was written by hand stays, and what followed from the old titles follows from the new ones.
        self.assertEqual((now["search_terms"], now["field"]), (self.old["search_terms"], self.old["field"]))

    def test_what_followed_from_the_old_titles_follows_from_new_ones_after_a_stop(self) -> None:
        followed = questions.worked_out(self.old)
        text = files.set_toml(self.path.read_text(encoding="utf-8"), followed)
        self.path.write_text(text or "", encoding="utf-8")
        self.type("Job titles\n", " Chef\n", CTRL_C)
        self.type("\n", fresh=False)
        now = self.set()
        self.assertEqual((now["search_terms"], now["field"]), (["midwife", "Chef"], "midwife, Chef"))

    def test_your_own_model_is_there_again_after_a_look_at_another_ai(self) -> None:
        text = files.set_toml(self.path.read_text(encoding="utf-8"), {"review_model": "opus"})
        self.path.write_text(text or "", encoding="utf-8")
        before = self.path.read_bytes()
        self.states = {"claude-code": "ready", "codex": "here", "gemini": "here"}
        lacks = {"codex": ("Codex is signed out", "to fix it, sign in")}
        with mock.patch.object(choose_ai, "not_ready", side_effect=lambda row: lacks.get(row.name, ("", ""))):
            for look in ("Codex\nClaude Code\n", "Gemini\n!Claude Code\n"):
                with self.subTest(look):
                    self.type("The AI\n", look, "Change nothing\n")
                    self.assertEqual((self.ended, self.path.read_bytes()), ("", before))
                    self.assertNotIn("does not have", self.said)

    def test_a_city_that_is_a_country_leaves_your_places_across_the_border(self) -> None:
        new = {"country": "Singapore", "commutable": ["Singapore", "Johor Bahru"], "work_setup": ["hybrid"]}
        text = files.set_toml(self.path.read_text(encoding="utf-8"), new)
        self.path.write_text(text or "", encoding="utf-8")
        self.type("How you want\n", "\n\n", "Save\n")
        self.assertEqual((self.ended, self.set()["commutable"]), ("", ["Singapore", "Johor Bahru"]))

    def test_someone_who_moves_to_a_city_that_is_a_country_has_it_within_reach(self) -> None:
        new = {"commutable": ["Leeds"], "home": "Leeds", "work_setup": ["hybrid"]}
        text = files.set_toml(self.path.read_text(encoding="utf-8"), new)
        self.path.write_text(text or "", encoding="utf-8")
        self.type("Where you live\n", "Singapore\n", "How you want\n", "\n\n", "Save\n")
        now = self.set()
        self.assertEqual((self.ended, now["commutable"], now["home"]), ("", ["Singapore", "Leeds"], "Singapore"))

    def test_what_an_older_file_lacks_is_asked_first(self) -> None:
        text = re.sub(r"(?m)^work_setup = .*\n", "", self.path.read_text(encoding="utf-8"))
        self.path.write_text(text, encoding="utf-8")
        self.assertIn("How do you want to work?", self.page(""))
        self.type("\n", "Save the changes\n")
        self.assertEqual((self.ended, self.set()["work_setup"]), ("", ["remote"]))


# ---------- what must be true of every page ----------

AMERICAN = re.compile(
    r"(?i)\b(?:cancel(?:ed|ing)|colors?|favorites?|centers?|behavior|résumés?"
    r"|(?:initial|organ|custom|recogn|optim)i(?:zes?|zed|zing|zation))\b"
)
ASKS = re.compile(r"(?i)(?:who|what|which|where|when|why|how|do|does|is|are|can|could|would|will|have)\b")
HOW_TO = re.compile(r"(?i)\b(?:press|click|ctrl|type a number|drag)\b")
WORST = re.compile(r"(?i)\b(?:error|failed|illegal|invalid|bad|abort|kill|terminate|fatal|please)\b")


def faults(page: Page) -> Iterator[str]:
    """What a page does against Microsoft's guidelines for wizards and their text, as far as a script can judge it."""
    options = list(getattr(page, "options", ()))
    names = [o.label for o in options]
    if ASKS.match(page.label) and not page.label.endswith("?"):
        yield "it asks something and has no question mark"
    if len(page.label) > 80 - INDENT:
        yield "its label is longer than a line"
    if len(page.tag) > LONGEST_TAG:
        yield "its tag is too long to line up"
    said = [page.label, page.hint, *names, *(o.note for o in options)]
    for text in filter(None, said):
        if (
            WORST.search(text)
            or AMERICAN.search(text)
            or re.search(r"\b(?:I|[Mm]y|[Mm]e)\b|\s[&+/]\s|\w'(?:t|ll)\b", text)
        ):
            yield f"its words: {text}"
        if max(len(sentence.split()) for sentence in re.split(r"(?<=[.?!])\s", text)) > 20:
            yield f"a sentence of over 20 words: {text}"
    if page.hint and (not page.hint.endswith(".") or HOW_TO.search(page.hint)):
        yield "its hint"
    if any(name[-1:] in ".?!" for name in names):
        yield "an option ends as a sentence"
    if any(o.note and o.note[-1] not in ".?!" for o in options):
        yield "a note is no whole sentence"
    if isinstance(page, Pick) and not page.other and len(options) >= 12 and not any(o.group for o in options):
        listed = [n for n in names if n not in ("Another country", "Select a country")]
        if listed != sorted(listed, key=str.casefold):
            yield "a long list is not in alphabetical order"
    example = getattr(page, "example", "")
    if example and (example[-1] in ".…!" or getattr(page, "start", "") == example):
        yield "its example"


class Guidelines(OnPages):
    def pages(self) -> list[Page]:
        """Every page of setup, first with nothing answered and then with everything."""
        out = []
        whole = questions.new(
            {
                **{
                    "applicant_name": "Jo Lee",
                    "country": "United Kingdom",
                    "job_titles": ["nurse"],
                    "vault": "~/Notes",
                },
                **{"work_setup": ["hybrid"], "commutable": ["Leeds"], "commute_distance": "10 miles"},
                **{"employment_types": ["permanent"], "hours": "either", "ai_provider": "gemini"},
            }
        )
        self.states = {row.name: "here" for row in ai.PROVIDERS.values()}
        self.vaults.return_value = [self.root / "Main"]
        for have in ({"job_titles": ["nurse"]}, whole):
            for q in wizard.QUESTIONS:
                setup = questions.Setup(have=dict(have))
                if q.asked(setup) or have is whole:
                    page = q.page(q, setup, None)
                    self.assertEqual(page.label, q.called(setup))
                    out.append(page)
        return out

    def test_every_page_follows_them(self) -> None:
        for page in self.pages():
            with self.subTest(page.tag, label=page.label):
                self.assertEqual(list(faults(page)), [])

    def test_the_check_itself_finds_what_it_is_for(self) -> None:
        for page, fault in (
            (Line("cv", "Where is your CV"), "question mark"),
            (Line("cv", "x" * 90), "longer than a line"),
            (Line("folder", "Add it"), "tag"),
            (Line("cv", "Please add my CV"), "words"),
            (Line("cv", "Add it", hint="Press Enter."), "hint"),
            (Pick("ai", "Which AI?", options=[Option("a", "This one.")]), "ends as a sentence"),
            (Pick("ai", "Which AI?", options=[Option("a", "This", note="No sentence")]), "note"),
            (Pick("ai", "Which AI?", options=[Option(c, c) for c in "bacdefghijklm"]), "alphabetical"),
        ):
            with self.subTest(fault):
                self.assertIn(fault, " ".join(faults(page)))

    def test_no_more_than_two_pages_in_a_row_start_with_the_same_word(self) -> None:
        words = [q.label.split()[0] for q in wizard.QUESTIONS]
        self.assertFalse([w for w, x, y in zip(words, words[1:], words[2:], strict=False) if w == x == y])

    def test_each_step_has_its_pages_and_each_page_its_step(self) -> None:
        steps = {step.label for step in (*questions.EIGHT, *questions.PAGE, questions.SEARCHES)}
        self.assertEqual({q.step.label for q in wizard.QUESTIONS}, steps)


# ---------- trying to break it ----------


class Hostile(OnPages):
    """ROLECRAWL_SEEDS=0-200 tries more keys that nobody would press in that order."""

    KEYS: ClassVar[list[str]] = [
        *("up", "down", "left", "right", "tab", "backtab", "enter", "enter", "enter", "esc", " ", ",", "backspace"),
        *("home", "end", "clear", "delete", "a", "e", "é", "日", "~", "/", "0", "\u202e", "[", "]", '"', "'", "\\"),
        *("60x20", "25x10", "120x50", "10x4"),
    ]
    PASTES: ClassVar[list[str]] = [
        "x" * 3000,
        "Leeds\nYork\n\n",
        "[2J",
        "a, b, c",
        "~/",
        "re:(((",
        "\u200d" * 40,
        "*",
    ]

    def seeds(self) -> range:
        first, last = map(int, os.environ.get("ROLECRAWL_SEEDS", "0-6").split("-"))
        return range(first, last)

    def typed(self, dice: random.Random, many: int) -> list[str]:
        return [
            Pasted(dice.choice(self.PASTES)) if dice.random() < 0.06 else dice.choice(self.KEYS) for _ in range(many)
        ]

    def test_whatever_is_pressed_setup_goes_on_and_only_whole_settings_are_written(self) -> None:
        self.ready.return_value = []
        self.states = dict(NONE_READY)
        ended = set()
        for seed in self.seeds():
            dice = random.Random(seed)  # noqa: S311, which keys to press is no secret
            start = [*str(self.file), "enter"] if seed % 3 else []
            with self.subTest(seed):
                self.press([*start, *self.typed(dice, 220)], film=seed % 2 == 1)
                ended.add(self.ended)
                self.assertIn(self.ended, ("", "StopIteration"))
                if self.path.exists():
                    self.assertEqual(settings.problems(self.set()), [])
                    self.path.unlink()
                saved_files.saved(questions.STOPPED_FILE).unlink(missing_ok=True)
        self.assertIn("StopIteration", ended)

    def press(self, pressed: list[str], film: bool = False) -> None:
        """Without the heron, what is above a page can be looked at for longer in a window of the same size."""
        self.window, self.ended = Window(pressed, 80, 60 if film else 40, pictures=len(pressed) % 7), ""
        with (
            mock.patch.object(heron, "film", heron.film if film else lambda _: []),
            mock.patch.object(wizard, "Screen", return_value=contextlib.nullcontext(self.window)),
            mock.patch("rolecrawl.ui.confirm", side_effect=lambda _question, default=False: default),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            try:
                init.your_settings(False, None, pages=True)
            except StopIteration as e:
                self.ended = type(e).__name__

    def test_whatever_is_pressed_in_a_setup_that_exists_its_settings_still_check_out(self) -> None:
        base = files.read_toml(TEST_CONFIG) | {"work_setup": ["hybrid"], "commutable": ["Leeds"], "office_days_max": 2}
        base |= {"employment_types": ["permanent"]}
        text = "".join(f"{k} = {files.toml_value(v)}\n" for k, v in base.items())
        self.path.parent.mkdir(exist_ok=True)
        for seed in self.seeds():
            dice = random.Random(1000 + seed)  # noqa: S311
            self.path.write_text(text, encoding="utf-8")
            with self.subTest(seed):
                self.press(self.typed(dice, 200))
                self.assertEqual(settings.problems(self.set()), [])
                saved_files.saved(questions.STOPPED_FILE).unlink(missing_ok=True)

    def test_the_row_lists_your_files_and_the_one_picked_is_read(self) -> None:
        page = self.page("{down}", "\n")
        self.assertIn(f"CV.txt in {ui.short(self.docs)}", page)
        self.assertIn("Which job titles", self.page("{down}", "\n", "\n", "\n"))  # read, and past it

    def test_a_search_that_finds_nothing_says_where_it_looked_on_the_page(self) -> None:
        self.file.unlink()
        self.assertIn("No CV was found.", self.page("{down}", "\n"))

    def test_a_cv_that_is_none_is_refused_and_the_question_stays(self) -> None:
        (self.docs / "Empty.txt").write_text("", encoding="utf-8")
        (self.docs / "Broken.docx").write_bytes(b"PK\x03\x04 not a zip")
        (self.docs / "Broken.pdf").write_bytes(b"%PDF-1.7 cut off")
        (self.docs / "Folder.docx").mkdir()
        (self.docs / "Picture.txt").write_bytes(bytes(range(256)) * 40)
        for name in (
            "Empty.txt",
            "Broken.docx",
            "Broken.pdf",
            "Folder.docx",
            "Picture.txt",
            "CV.txt/x",
            "\u202egnp.txt",
        ):
            with self.subTest(name):
                page = self.page(f"{self.docs}/{name}", "\n")
                self.assertIn("Where is your CV?", page)
                self.assertIn("▶", page)

    @posix_only("Windows has no such rights")
    def test_a_folder_that_is_locked_or_a_file_is_refused(self) -> None:
        if os.getuid() == 0:
            self.skipTest("root can save anywhere")
        locked = self.root / "locked"
        locked.mkdir(mode=0o500)
        self.addCleanup(locked.chmod, 0o700)
        start = ["CV\n", "\n" * 5]
        for typed, said in (
            (locked / "Notes", "Give a folder that is not locked."),
            (self.file, "is a file. Give a folder."),
        ):
            with self.subTest(typed.name):
                self.assertIn(said, self.page(*start, "↓", f"{typed}\n").replace("\n", " "))

    def test_a_vault_that_would_put_the_notes_in_rolecrawls_own_folder_is_refused(self) -> None:
        clone = self.root / "code" / "Rolecrawl"
        clone.mkdir(parents=True)
        (clone / "rolecrawl").touch()
        with mock.patch.object(files, "ROOT", clone):
            for typed in (clone.parent, clone, clone / "Notes"):
                with self.subTest(typed):
                    page = self.page("CV\n", "\n" * 5, "↓", f"{typed}\n").replace("\n", " ")
                    self.assertIn("own folder. Give another folder.", " ".join(page.split()))

    def test_a_window_too_low_for_a_page_still_takes_every_answer(self) -> None:
        for size in ((80, 12), (40, 10), (30, 8)):
            with self.subTest(size):
                self.type("CV\n", "\n" * 6, size=size)
                self.assertEqual((self.ended, self.set()["country"]), ("", "Ireland"))

    def test_a_fault_in_setup_itself_keeps_the_answers(self) -> None:
        with (
            mock.patch.object(questions, "take_hours", side_effect=RuntimeError("a fault")),
            self.assertRaises(RuntimeError),
        ):
            self.type("CV\n", "\n" * 6)
        kept = json.loads(saved_files.saved(questions.STOPPED_FILE).read_text(encoding="utf-8"))
        self.assertEqual(kept["settings"]["country"], "Ireland")
