"""Tests for questions.py and asking.py: the questions line by line, the page to check, and a setup that is stopped."""

from __future__ import annotations

import contextlib
import errno
import io
import json
import os
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import (
    ai,
    asking,
    choose_ai,
    cv,
    demo,
    files,
    init,
    llm,
    parts,
    places,
    questions,
    saved_files,
    settings,
    ui,
)

from .setup_session import CTRL_C, Session
from .support import TEST_CONFIG, blocked_by_organisation, in_the_container, posix_only

CHECK = "Is this right?"
TITLES, COUNTRY, WAYS, TOWNS = questions.JOBS, questions.HOME, questions.WORK, questions.TOWNS
DAYS, SAVE = questions.DAYS, questions.SAVE
KEY = "not-a-real-key-0123"
NO_QUESTION = ai.Ask(rules="", prompt="", model="sonnet")


def can_save() -> contextlib.AbstractContextManager[Any]:
    """Every folder can be saved in, as this computer has no /vault."""
    return mock.patch("os.access", return_value=True)


class LineByLine(Session):
    def test_enter_answers_all_but_where_the_cv_is(self) -> None:
        said = self.answer({questions.WHERE_CV: [str(self.cv)]})
        self.assertEqual(
            self.asked,
            [
                (questions.WHERE_CV, ""),
                (COUNTRY, "Ireland"),
                (TITLES, "Staff Nurse"),
                (WAYS, "1"),
                (questions.CONTRACTS, "1"),
                (questions.HOURS, "1"),
                (SAVE, "1"),
                (CHECK, "yes"),
            ],
        )
        now = self.set()
        self.assertEqual(settings.problems(now), [])
        self.assertEqual(
            (now["applicant_name"], now["first_name"], now["field"]), ("Marta Ruiz", "Marta", "Staff Nurse")
        )
        self.assertEqual((now["country"], now["locale"]), ("Ireland", "en-IE"))
        self.assertEqual((now["search_terms"], now["candidate"]), (["Staff Nurse"], "a Staff Nurse in Ireland"))
        self.assertEqual((now["strengths"], now["salary_floor"], now["max_calls_per_day"]), ([], 0, 400))
        self.assertIn("Your name: Marta Ruiz, from your CV", said)
        self.assertEqual(self.given and self.given.path, self.cv)

    def test_a_question_with_no_reason_for_a_default_has_none_and_enter_is_refused(self) -> None:
        self.account.return_value = self.here.return_value = ""
        del self.needed[TITLES]
        typed = {questions.YOUR_NAME: ["", "Jo Lee"], COUNTRY: ["", "Spain"], TITLES: ["", "data engineer"]}
        said = self.answer(typed)
        for question in typed:
            self.assertEqual([d for q, d in self.asked if q == question], ["", ""])
        for why in ("A name is needed for the CV and cover letters.", "This one needs an answer."):
            self.assertIn(why, said)
        self.assertEqual((self.set()["applicant_name"], self.set()["country"]), ("Jo Lee", "Spain"))

    def test_office_work_asks_for_towns_and_the_first_is_where_you_live(self) -> None:
        self.answer({WAYS: ["1, 2"], TOWNS: ["Cork, Mallow"]})
        now = self.set()
        self.assertEqual((now["work_setup"], now["commutable"]), (["remote", "hybrid"], ["Cork", "Mallow"]))
        self.assertEqual((now["home"], now["office_days_max"]), ("Cork", 5))
        self.assertIn((DAYS, "5"), self.asked)

    def test_remote_work_alone_asks_for_no_town(self) -> None:
        self.answer({})
        self.assertNotIn(TOWNS, self.questions())

    def test_a_country_that_you_added_without_a_locale_or_a_currency_is_no_crash(self) -> None:
        kenya: dict[str, Any] = {"code": "KE", "short": "Kenya", "region": "Europe", "places": ["Nairobi"], "eu": False}
        with mock.patch.dict(places.COUNTRIES, Kenya=kenya):
            with self.assertRaisesRegex(SystemExit, r"no line for currency in \[countries\.Kenya\]"):
                self.answer({COUNTRY: ["Kenya"]})
            kenya["currency"] = "EUR"
            have = {"country": "Kenya", "job_titles": ["data engineer"], "applicant_name": "Jo Lee"}
            self.assertEqual(questions.worked_out(have)["locale"], "en-GB")

    def test_a_country_that_you_added_needs_no_currency_when_your_settings_name_one(self) -> None:
        kenya: dict[str, Any] = {"code": "KE", "short": "Kenya", "region": "Europe", "places": ["Nairobi"], "eu": False}
        with mock.patch.dict(places.COUNTRIES, Kenya=kenya):
            setup = questions.Setup(have={"country": "Kenya", "currency": "EUR"})
            self.assertEqual(setup.country["places"], ["Nairobi"])
            with mock.patch.object(asking, "ask", side_effect=lambda _label, now, *_a, **_k: now):  # Enter keeps it
                parts.ask_currency(setup)
            self.assertEqual(setup.have["currency"], "EUR")

    def test_a_cv_is_needed(self) -> None:
        said = self.answer({questions.WHERE_CV: ["none", str(self.cv)]})
        self.assertIn("A CV is needed to rate jobs.", said)
        self.assertEqual(self.questions().count(questions.WHERE_CV), 2)

    def test_the_distance_is_picked_by_its_number_or_typed(self) -> None:
        for typed, taken in (("1", "10 km"), ("", "20 km"), ("35km", "35km"), ("9", "20 km")):
            with self.subTest(typed):
                said = self.answer({WAYS: ["2"], TOWNS: ["Cork"], questions.FAR: [typed]})
                self.assertEqual(self.set()["commute_distance"], taken)
                self.assertEqual("Type a number from 1 to 5, or a distance such as 30 km." in said, typed == "9")
            self.path.unlink()

    def test_a_town_on_no_map_is_kept_when_it_is_typed_again(self) -> None:
        said = self.answer({WAYS: ["2"], TOWNS: ["Corkk", "Corkk"]})
        self.assertIn("\u201cCorkk\u201d is not on the map of Ireland. The closest name is Cork.", said)
        self.assertEqual(self.set()["commutable"], ["Corkk"])

    def test_part_time_among_the_contract_types_is_answered_with_where_it_is_asked(self) -> None:
        said = self.answer({questions.CONTRACTS: ["1, part-time", "1, 4"], questions.HOURS: ["both"]})
        self.assertIn("The next question asks for the hours.", said)
        now = self.set()
        self.assertEqual((now["employment_types"], now["hours"]), (["permanent", "internship"], "either"))

    def test_part_time_of_an_older_setup_becomes_an_answer_about_hours(self) -> None:
        for older, starts in (([], "full-time"), (["permanent", "part-time"], "either")):
            setup = questions.Setup(have={"employment_types": older}, before={"employment_types": older})
            with self.subTest(older):
                self.assertEqual(questions.hours(setup), starts)
                questions.take_contracts(setup, ["contract"])
                self.assertEqual(questions.hours(setup), starts)
                questions.take_hours(setup, "part-time")
                self.assertEqual(setup.have, {"employment_types": ["contract"], "hours": "part-time"})

    def test_the_field_follows_from_the_titles_and_is_no_question(self) -> None:
        for title, field, candidate in (
            ("ios developer", "software engineering", "an ios developer in Ireland"),
            ("midwife", "midwife", "a midwife in Ireland"),
        ):
            with self.subTest(title):
                self.answer({TITLES: [title]})
                self.assertNotIn(questions.YOUR_FIELD, self.questions())
                self.assertEqual((self.set()["field"], self.set()["candidate"]), (field, candidate))
            self.path.unlink()

    def test_your_obsidian_vaults_are_offered_by_number(self) -> None:
        self.vaults.return_value = [self.root / "Main", self.root / "Old"]
        said = self.answer({SAVE: ["9", "2"]})
        self.assertIn("9 is not on the list. Type a number from 1 to 3, or a folder.", said)
        self.assertEqual(Path(self.set()["vault"]).expanduser(), self.root / "Old")

    def test_the_demo_and_a_folder_in_it_are_refused_as_the_vault(self) -> None:
        made, mine = self.root / "rolecrawl-demo", self.root / "Mine"
        made.mkdir()
        (made / demo.START).write_text(demo.shipped(demo.START), encoding="utf-8")
        said = self.answer({SAVE: [str(made), str(made / "In it"), str(mine)]})
        self.assertEqual(said.count("The demo is there, which you delete once you have seen it."), 2)
        self.assertEqual(Path(self.set()["vault"]).expanduser(), mine)

    def test_the_new_folder_is_refused_when_a_demo_was_made_there(self) -> None:
        with mock.patch.object(demo, "is_in", side_effect=lambda folder: folder.name == "Notes"):
            said = self.answer({SAVE: ["1", str(self.root / "Mine")]})
        self.assertIn("The demo is there", said)
        self.assertEqual(Path(self.set()["vault"]).expanduser(), self.root / "Mine")

    @posix_only("the container is Linux, and its paths are")
    def test_in_the_container_only_a_folder_of_the_server_is_taken_as_the_vault(self) -> None:
        elsewhere = str(self.root / "Notes")
        where = SAVE
        with in_the_container("/vault"), can_save():
            said = self.answer({where: [elsewhere, "/vault/Work"]})
        self.assertIn("Your vault: /vault", said)
        self.assertIn(
            f"Notes in {elsewhere} would be lost with the container. Give your vault, /vault, or a folder in it.", said
        )
        self.assertEqual(self.set()["vault"], "/vault/Work")
        self.assertIn("Put it in the profile folder beside compose.yaml, then type its name here.", said)
        self.assertNotIn("drag the file", said)

    @posix_only("the container is Linux, and its paths are")
    def test_in_the_container_with_no_vault_yet_it_says_how_to_give_it_one(self) -> None:
        where = SAVE
        with in_the_container():
            said = self.answer({where: ["/vault", CTRL_C]})
        self.assertIn("No folder of the server's is at /vault yet. Press Ctrl+C, which keeps your answers.", said)
        self.assertIn(f"as VAULT_DIR in .env, and run {files.IN_IMAGE} init again.", said)

    def test_in_the_container_the_name_of_the_cv_is_enough(self) -> None:
        with (
            in_the_container("/profile", "/vault"),
            can_save(),
            mock.patch.object(cv, "place", side_effect=lambda typed: str(self.root / typed)) as place,
        ):
            self.answer({questions.WHERE_CV: [self.cv.name]})
        place.assert_called_with(self.cv.name)
        self.assertEqual(self.set()["applicant_name"], "Marta Ruiz")

    def test_a_cv_that_cannot_be_read_is_asked_for_again(self) -> None:
        said = self.answer({questions.WHERE_CV: [str(self.root / "gone.docx"), str(self.cv)]})
        self.assertEqual([q for q in self.questions() if "CV" in q], [questions.WHERE_CV] * 2)
        self.assertIn(str(self.root / "gone.docx"), said)
        self.assertEqual(self.set()["applicant_name"], "Marta Ruiz")

    def test_claude_code_alone_is_tried_first_and_becomes_a_question_when_it_does_not_work(self) -> None:
        said = self.answer({})
        self.assertEqual(self.tries.call_count, 1)
        self.assertLess(said.index("Claude Code works"), said.index("7 questions, then a page"))
        self.path.unlink()
        self.tries.return_value = blocked_by_organisation()
        said = self.answer({})
        self.assertIn("Claude Code refused. Your organisation does not allow Claude Code", said)
        self.assertIn("8 questions, then a page", said)
        self.assertIn(choose_ai.WHICH, self.questions())
        self.assertIn("The AI: Claude Code. It refused when it was tested", said)

    def test_a_company_that_blocks_claude_code_is_led_to_an_ai_with_a_key(self) -> None:
        self.block()
        said = self.answer({choose_ai.WHICH: ["gemini"]}, keys=[KEY])
        before, _, after = said.partition("8 questions, then a page")
        self.assertIn("Choose an AI with a key when setup asks which AI to use.", before)
        self.assertNotIn("--only", before)  # there are no settings for it to change
        self.assertIn("Gemini works", after)
        self.assertEqual(self.set()["ai_provider"], "gemini")
        with mock.patch.object(llm, "signed_out", return_value=None):
            self.assertEqual(init.cannot_rate(settings.load(self.set())), "")

    def test_a_company_that_blocks_it_once_you_are_set_up_leads_to_an_ai_with_a_key_too(self) -> None:
        self.answer({})
        self.block()
        self.assertIn(f"Run `{files.program()} init --only ai`, and choose an AI with a key.", str(self.refusal()))
        choose_ai.tried.clear()
        said = self.answer({choose_ai.WHICH: ["gemini"]}, part="ai", keys=[""])
        self.assertIn("Claude Code refused. Your organisation does not allow Claude Code", said)
        self.assertNotIn("goes on doing the work", said)
        self.assertEqual(self.set()["ai_provider"], "gemini")
        said = self.answer({}, part="ai", keys=[KEY])  # Enter takes the one that was chosen
        self.assertIn("Gemini works", said)
        self.assertEqual(self.set()["ai_provider"], "gemini")

    def refusal(self) -> llm.UnavailableError:
        """The block as rolecrawl tells it now, with the settings as they are."""
        with mock.patch.object(llm, "config", return_value={}):
            stop = llm.explained(ai.PROVIDERS["claude-code"], ai.Failed(ai.Fault.BLOCKED_BY_ORGANISATION), NO_QUESTION)
        assert isinstance(stop, llm.UnavailableError)
        return stop

    def block(self) -> None:
        """From here on Claude Code refuses, and any other AI works. A key goes no further than this test."""
        self.enterContext(mock.patch.dict(os.environ, {"ROLECRAWL_HOME": str(self.root / "settings")}))
        self.tries.side_effect = lambda cfg: self.refusal() if ai.named(cfg)[1] == "claude-code" else None

    def test_which_ai_is_asked_unless_claude_code_is_the_only_one_ready(self) -> None:
        for ready, asked in (
            (["claude-code"], False),
            ([], True),
            (["claude-code", "gemini"], True),
            (["gemini"], True),
        ):
            choose_ai.tried.clear()
            self.ready.return_value = ready
            with self.subTest(ready=ready), mock.patch.object(choose_ai, "get_ready", return_value=True):
                said = self.answer({choose_ai.WHICH: ["gemini"]})
                self.assertEqual(choose_ai.WHICH in self.questions(), asked)
                self.assertIn(f"{8 if asked else 7} questions, then a page", said)
                self.assertEqual(self.set()["ai_provider"], "gemini" if asked else "claude-code")
            self.path.unlink()


class GoingBack(Session):
    def test_back_returns_to_the_question_before_with_its_answer(self) -> None:
        self.answer({COUNTRY: ["Spain", "Canada"], TITLES: ["back", "data engineer"]})
        self.assertEqual(
            [a for a in self.asked if a[0] in (COUNTRY, TITLES)],
            [(COUNTRY, "Ireland"), (TITLES, ""), (COUNTRY, "Spain"), (TITLES, "")],
        )
        self.assertEqual(self.set()["country"], "Canada")

    def test_back_at_the_country_returns_to_a_name_you_typed(self) -> None:
        self.account.return_value = ""
        name = questions.YOUR_NAME
        self.answer({name: ["Jo Le", "Jo Lee"], COUNTRY: ["back"], TITLES: ["data engineer"]})
        self.assertEqual(
            self.asked[:5],
            [(questions.WHERE_CV, ""), (name, ""), (COUNTRY, "Ireland"), (name, "Jo Le"), (COUNTRY, "Ireland")],
        )
        self.assertEqual(self.set()["applicant_name"], "Jo Lee")

    def test_back_at_a_name_you_typed_returns_to_the_cv(self) -> None:
        self.account.return_value = ""
        name = questions.YOUR_NAME
        self.answer({name: ["Jo Le", "back", "Jo Lee"], COUNTRY: ["back"], TITLES: ["data engineer"]})
        asked = [questions.WHERE_CV, name, COUNTRY, name, questions.WHERE_CV, name, COUNTRY]
        self.assertEqual(self.questions()[:7], asked)

    def test_a_job_title_in_square_brackets_is_asked_for_again(self) -> None:
        said = self.answer({TITLES: ["[nurse]", "nurse"]})
        self.assertIn("Leave the square brackets out.", said)
        self.assertEqual(self.set()["job_titles"], ["nurse"])

    def test_back_at_the_first_question_says_that_it_is_the_first(self) -> None:
        said = self.answer({questions.WHERE_CV: ["back"], TITLES: ["data engineer"]})
        self.assertIn("This is the first question.", said)

    def test_back_on_the_page_to_check_returns_to_the_last_question(self) -> None:
        self.answer({TITLES: ["data engineer"], CHECK: ["back"], SAVE: ["", str(self.root / "N")]})
        self.assertEqual(Path(self.set()["vault"]), self.root / "N")

    def test_back_while_a_line_is_changed_leaves_it_as_it_was(self) -> None:
        self.answer(
            {
                TITLES: ["data engineer"],
                CHECK: ["6"],
                WAYS: ["2", "2"],
                TOWNS: ["Cork", "back", "back"],
                questions.FAR: ["", "back"],
            }
        )
        self.assertEqual(self.set()["commutable"], ["Cork"])


class PageToCheck(Session):
    def test_a_number_changes_its_line_and_what_follows_from_it(self) -> None:
        said = self.answer({TITLES: ["data engineer"], CHECK: ["12", "3", "yes"], COUNTRY: ["", "United States"]})
        self.assertIn("Type a number from 1 to 10 to change that line", said)
        now = self.set()
        self.assertEqual((now["country"], now["locale"]), ("United States", "en-US"))
        self.assertEqual(now["candidate"], "a data engineer in the United States")

    def test_office_days_are_asked_when_that_line_is_changed(self) -> None:
        self.answer({TITLES: ["data engineer"], WAYS: ["2"], TOWNS: ["Cork"], CHECK: ["6"], DAYS: ["", "3"]})
        self.assertEqual(self.set()["office_days_max"], 3)

    def test_nothing_is_written_before_the_page_is_accepted(self) -> None:
        self.answer({TITLES: ["data engineer"]}, stop_at=CHECK)
        self.assertFalse(self.path.exists())


class SetUpAlready(Session):
    """A second init shows the page to check, and changes only what you change."""

    def setUp(self) -> None:
        super().setUp()
        self.path.parent.mkdir()
        self.old = files.read_toml(TEST_CONFIG) | {"strengths": ["my own words"], "work_setup": ["remote"]}
        self.old |= {"employment_types": ["permanent"]}
        body = "".join(f"{k} = {files.toml_value(v)}\n" for k, v in self.old.items())
        self.path.write_text(f"# my comment\n{body}", encoding="utf-8")

    def test_enter_changes_nothing_at_all(self) -> None:
        before = self.path.read_bytes()
        said = self.answer({})
        self.assertEqual(self.questions(), [CHECK])
        self.assertIn("Every setting checks out", said)
        self.assertEqual(self.path.read_bytes(), before)

    def test_enter_keeps_the_vault_in_use_even_when_it_is_the_demo(self) -> None:
        now = self.set()["vault"]
        with mock.patch.object(demo, "is_in", return_value=True):
            said = self.answer({CHECK: ["10", "yes"]})
        self.assertIn((SAVE, now), self.asked)
        self.assertNotIn("The demo is there", said)
        self.assertEqual(self.set()["vault"], now)

    def test_the_files_of_an_earlier_setup_stand_in_for_a_cv_it_was_never_given(self) -> None:
        evidence, master = self.root / "My evidence.md", self.root / "my-cv.html"
        yours = {"evidence_file": str(evidence), "master_cv": str(master)}
        self.path.write_text(files.set_toml(files.read_text(self.path), yours) or "", encoding="utf-8")
        blank = [files.read_text(files.find(f"templates/{name}")) for name in ("Evidence.md", "master-cv.html")]
        facts, page = "# Evidence\n\nLed 4 people.\n", "<html><body><h1>Alex Example</h1></body></html>"
        for held, said in (
            ((None, None), "none yet 2."),
            ((blank[0], blank[1]), "none yet 2."),
            ((blank[0], "\n"), "none yet 2."),
            ((facts, blank[1]), "none needed, as My evidence.md is filled in 2."),
            ((blank[0], page), "my-cv.html, your master CV. My evidence.md is not filled in yet 2."),
            ((facts, page), "my-cv.html, your master CV 2."),
        ):
            with self.subTest(said):
                for path, text in zip((evidence, master), held, strict=True):
                    if text is not None:
                        path.write_text(text, encoding="utf-8")
                self.assertIn(f"1. Your CV: {said}", self.answer({}))
        with mock.patch.object(files, "read_text", side_effect=self.refused(evidence, master)):
            self.assertIn("1. Your CV: none yet 2.", self.answer({}))

    def test_a_name_that_config_toml_cannot_hold_never_ends_the_page_where_it_is_corrected(self) -> None:
        self.answer({CHECK: ["2", "2"], questions.YOUR_NAME: ["[my name]", "Alex Example"]})
        self.assertEqual(self.set()["applicant_name"], "Alex Example")

    def refused(self, *paths: Path) -> Callable[..., str]:
        """files.read_text on a disk that refuses these files."""
        read = files.read_text

        def refuse(path: Path, *args: Any, **kwargs: Any) -> str:
            if path in paths:
                raise PermissionError(errno.EACCES, "Permission denied", str(path))
            return read(path, *args, **kwargs)

        return refuse

    def test_a_changed_line_leaves_every_other_setting_and_comment(self) -> None:
        self.answer({CHECK: ["4"], TITLES: ["platform engineer"]})
        self.assertIn("# my comment", self.path.read_text(encoding="utf-8"))
        now = self.set()
        changed = {k for k in now if now[k] != self.old.get(k)}
        self.assertLessEqual(changed, {"job_titles", "search_terms", "candidate"})
        self.assertEqual((now["job_titles"], now["strengths"]), (["platform engineer"], ["my own words"]))

    def test_a_pattern_you_wrote_yourself_is_never_read_again_as_an_answer(self) -> None:
        mine = ["re:data[- ]?(engineer|analyst), senior", "research and development engineer"]
        text = self.path.read_text(encoding="utf-8")
        held = files.set_toml(text, {"job_titles": mine})
        self.path.write_text(held or "", encoding="utf-8")
        self.answer({CHECK: ["4"]})
        self.assertEqual(self.set()["job_titles"], mine)

    def test_words_of_your_own_never_follow_a_changed_answer(self) -> None:
        before = {"applicant_name": "Jo Lee", "first_name": "Joey", "country": "Spain", "job_titles": ["nurse"]}
        before |= {"candidate": "a nurse in Spain", "search_terms": ["enfermera"], "locale": "es-ES"}
        after = questions.followed(before, before | {"country": "Ireland", "job_titles": ["midwife"]})
        self.assertEqual((after["candidate"], after["search_terms"]), ("a midwife in Ireland", ["enfermera"]))
        self.assertEqual(after["first_name"], "Joey")


class StoppedSetup(Session):
    def test_it_goes_on_where_it_was(self) -> None:
        said = self.answer({COUNTRY: ["Spain"], WAYS: ["2"]}, stop_at=TOWNS)
        self.assertIn(f"Setup cancelled. To continue where you stopped, run {files.program()} init.", said)
        said = self.answer({TOWNS: ["Valencia"], TITLES: ["data engineer"]})
        self.assertIn("Going on from the setup you stopped", said)
        self.assertEqual(self.asked[0], (WAYS, "2"))  # a question that was half answered is asked again, as it stands
        self.assertEqual((self.set()["country"], self.set()["work_setup"]), ("Spain", ["hybrid"]))
        self.assertFalse(saved_files.saved(questions.STOPPED_FILE).exists())

    def test_the_ai_that_was_taken_is_tested_again_whichever_others_are_ready(self) -> None:
        refused = blocked_by_organisation()
        for taken, ready in (
            ("claude-code", ["claude-code"]),
            ("claude-code", ["claude-code", "gemini"]),
            ("gemini", ["claude-code", "gemini"]),
            ("gemini", ["gemini"]),
            ("gemini", []),
        ):
            for why in (refused, None):
                self.ready.return_value = ready
                self.tries.side_effect = lambda cfg, taken=taken: refused if ai.named(cfg)[1] == taken else None
                with (
                    self.subTest(taken=taken, ready=ready, why=why),
                    mock.patch.dict(os.environ, {"GEMINI_API_KEY": KEY}),
                    mock.patch.object(llm, "signed_out", return_value=None),
                ):
                    choose_ai.tried.clear()
                    self.answer({choose_ai.WHICH: [taken]}, stop_at=questions.SAVE)
                    choose_ai.tried.clear()  # another process
                    self.tries.side_effect = lambda cfg, taken=taken, why=why: (
                        why if ai.named(cfg)[1] == taken else None
                    )
                    said = self.answer({})
                    title = choose_ai.title(ai.PROVIDERS[taken])
                    self.assertIn(f"{title} {choose_ai.answer(why)}", said)
                    self.assertEqual(choose_ai.WHICH in self.questions(), bool(why))
                    self.assertEqual(self.set()["ai_provider"], taken)
                    waits = init.cannot_rate(settings.load(self.set()))
                    self.assertEqual(waits.partition(". ")[0], f"{title} refused when it was tested" if why else "")
                self.path.unlink()

    def test_the_way_of_asking_is_in_the_command_to_go_on_with(self) -> None:
        said = io.StringIO()
        setup = questions.Setup(have={"country": "Spain"}, options=" --plain")
        with contextlib.redirect_stderr(said), contextlib.suppress(KeyboardInterrupt), setup.keeping():
            raise KeyboardInterrupt
        self.assertIn(f"To continue where you stopped, run {files.program()} init --plain.", said.getvalue())

    def test_the_cv_is_read_again_and_asked_for_when_it_has_gone(self) -> None:
        typed = {questions.WHERE_CV: [str(self.cv)]}
        self.answer(typed, stop_at=COUNTRY)
        self.assertNotIn("Cared for", saved_files.saved(questions.STOPPED_FILE).read_text(encoding="utf-8"))
        self.answer({}, stop_at=TITLES)
        self.assertEqual(self.asked[-1], (TITLES, "Staff Nurse"))
        self.cv.unlink()
        self.answer({}, stop_at=TITLES)
        self.assertEqual(self.asked[0][0], questions.WHERE_CV)

    def test_one_stopped_before_any_answer_does_not_speak_of_answers(self) -> None:
        said = self.answer({}, stop_at=questions.WHERE_CV)
        self.assertIn("Nothing was changed. stopped", said)
        self.assertNotIn("kept", said)

    @posix_only("Windows has no such rights")
    def test_the_answers_and_the_settings_are_readable_only_by_you(self) -> None:
        self.answer({TITLES: ["data engineer"]}, stop_at=CHECK)
        self.assertEqual(saved_files.saved(questions.STOPPED_FILE).stat().st_mode & 0o777, 0o600)
        self.answer({})
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_a_damaged_or_older_file_of_answers_is_no_reason_to_stop(self) -> None:
        for text in (
            "{half",
            "[]",
            json.dumps({COUNTRY: "Spain"}),
            '{"part": "first", "settings": 3}',
        ):
            saved_files.saved(questions.STOPPED_FILE).write_text(text, encoding="utf-8")
            with self.subTest(text):
                self.answer({TITLES: ["data engineer"]})
                self.assertEqual(self.set()["country"], "Ireland")
                self.path.unlink()

    def test_answers_of_one_part_are_not_taken_up_by_another(self) -> None:
        self.answer({COUNTRY: ["Spain"]}, stop_at=WAYS)
        kept = json.loads(saved_files.saved(questions.STOPPED_FILE).read_text(encoding="utf-8"))
        for part, before, taken in (("", {}, "Spain"), ("jobs", {}, None), ("", {"country": "Peru"}, None)):
            setup = questions.Setup(have={}, before=before, part=part)
            with self.subTest(part=part, before=before), contextlib.redirect_stderr(io.StringIO()):
                setup.go_on()
                self.assertEqual(setup.have.get("country"), taken)
        self.assertEqual(kept["part"], "first")

    def test_answers_that_cannot_be_kept_stop_no_question_and_are_said_to_be_lost(self) -> None:
        with mock.patch.object(saved_files, "save_state", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            said = self.answer({}, stop_at=TITLES)
        self.assertIn("Your answers could not be kept (No space left on device), and nothing was changed", said)

    def test_settings_that_cannot_be_written_keep_the_answers(self) -> None:
        write = files.write_private

        def full(path: Path, text: str) -> None:
            if path == self.path:  # the disk has room for the answers, and none for the settings after them
                raise OSError(errno.ENOSPC, "full")
            write(path, text)

        with mock.patch.object(files, "write_private", side_effect=full), self.assertRaises(OSError):
            self.answer({TITLES: ["data engineer"]})
        self.assertFalse(self.path.exists())
        self.answer({})
        self.assertEqual(self.questions(), [CHECK])
        self.assertEqual(self.set()["job_titles"], ["data engineer"])

    def test_a_folder_that_cannot_be_written_to_stops_setup_before_the_first_question(self) -> None:
        refused = mock.patch("tempfile.TemporaryFile", side_effect=PermissionError(errno.EACCES, "no"))
        with refused, self.assertRaises(PermissionError):
            self.answer({})
        self.assertEqual(self.asked, [])


class NobodyToAsk(unittest.TestCase):
    def test_every_default_makes_settings_that_check_out(self) -> None:
        got = questions.defaults()
        self.assertEqual(settings.problems(got), [])
        self.assertEqual((got["applicant_name"], got["country"]), ("Alex Example", "United Kingdom"))
        self.assertEqual(got["strengths"], got["job_titles"])
        self.assertEqual(got["tracker_folder"], "Rolecrawl")
        self.assertEqual(got["evidence_file"], f"{got['vault']}/Rolecrawl/Evidence.md")
        self.assertEqual(got["master_cv"], f"{got['vault']}/Rolecrawl/Master CV.html")

    @posix_only("Windows has no such list of accounts")
    def test_only_a_persons_full_name_on_the_account_is_offered(self) -> None:
        for field, uid, offered in (
            ("Jo Lee,,,", 1000, "Jo Lee"),
            ("jo", 1000, ""),
            ("Default User", 1000, ""),
            ("", 1000, ""),
            ("Jo Lee", 0, ""),  # root's account is nobody's
        ):
            entry = mock.Mock(pw_gecos=field)
            with (
                self.subTest(field, uid=uid),
                mock.patch("pwd.getpwuid", return_value=entry),
                mock.patch("os.getuid", return_value=uid),
            ):
                self.assertEqual(questions.account_name(), offered)
        with mock.patch("pwd.getpwuid", side_effect=KeyError):  # a container's user can have no entry
            self.assertEqual(questions.account_name(), "")


class Reachable(unittest.TestCase):
    def test_every_setting_only_you_can_answer_is_asked_for_or_named_as_set_by_hand(self) -> None:
        source = "".join(
            Path(module.__file__ or "").read_text(encoding="utf-8") for module in (questions, parts, choose_ai)
        )
        asked = {k for k in settings.SETTINGS if f'have["{k}"]' in source or f's, "{k}",' in " ".join(source.split())}
        once = (
            "applicant_name country currency salary_floor job_titles field strengths candidate work_setup commutable "
        )
        once += "office_days_max employment_types off_stack_must_haves adjacent_stack outside_field never employment "
        once += "title_exclude claim_rules watchlist vault ai_provider hours commute_distance"
        self.assertEqual(set(once.split()) - asked, set())
        self.assertEqual(set(once.split()) & set(questions.BY_HAND), set())
        self.assertLessEqual(set(questions.BY_HAND), set(settings.SETTINGS))
        page = (files.ROOT / "docs/configuration.md").read_text(encoding="utf-8")
        for name in questions.BY_HAND:
            self.assertIn(f"`{name}`", page)


class VaultList(unittest.TestCase):
    def test_obsidians_own_list_is_read_with_the_open_vault_first(self) -> None:
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("a", "b", "demo"):
            (home / name).mkdir()
        (home / "demo" / demo.START).write_text(demo.shipped(demo.START), encoding="utf-8")
        listed = {
            "0": {"path": str(home / "demo"), "ts": 10, "open": True},  # deleted once seen, so never offered
            "1": {"path": str(home / "a"), "ts": 5},
            "2": {"path": str(home / "b"), "ts": 1, "open": True},
            "3": {"path": str(home / "gone"), "ts": 9},
        }
        folder = home / "config" / "obsidian"
        folder.mkdir(parents=True)
        with (
            mock.patch("sys.platform", "linux"),
            mock.patch.dict("os.environ", {"XDG_CONFIG_HOME": str(home / "config")}),
            mock.patch("pathlib.Path.home", return_value=home),
        ):
            for text, found in ((json.dumps({"vaults": listed}), ["b", "a"]), ("{", []), ('{"vaults": 3}', [])):
                (folder / "obsidian.json").write_text(text, encoding="utf-8")
                with self.subTest(text[:20]):
                    self.assertEqual([p.name for p in questions.vaults()], found)


class RelativeConfigFolder(unittest.TestCase):
    def test_obsidians_list_is_read_from_the_usual_folder_when_the_variable_is_relative(self) -> None:
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        folder = home / ".config" / "obsidian"
        folder.mkdir(parents=True)
        (home / "notes").mkdir()
        listed = json.dumps({"vaults": {"0": {"path": str(home / "notes"), "ts": 1}}})
        (folder / "obsidian.json").write_text(listed, encoding="utf-8")
        named = {"XDG_CONFIG_HOME": "relative", "HOME": str(home), "USERPROFILE": str(home)}
        with mock.patch("sys.platform", "linux"), mock.patch.dict("os.environ", named):
            self.assertEqual(questions.vaults(), [home / "notes"])


class OneQuestion(unittest.TestCase):
    """asking.ask, apart from what is asked."""

    def ask(self, *typed: str, default: str = "", **more: Any) -> tuple[Any, str, list[str]]:
        replies, hints = iter(typed), []

        def shown(_question: str, offered: str, _note: str, hint: str) -> str:
            hints.append(hint)
            return next(replies) or offered

        said = io.StringIO()
        with mock.patch.object(ui, "ask", side_effect=shown), contextlib.redirect_stderr(said):
            got = asking.ask("Which?", default, more.pop("read", str), hint="Such as x.", **more)
        return got, " ".join(said.getvalue().split()), hints

    def test_a_refused_answer_is_asked_again_with_the_reason_and_no_hint(self) -> None:
        got, said, hints = self.ask("no", "3", read=int)
        self.assertEqual((got, hints), (3, ["Such as x.", ""]))
        self.assertIn("invalid literal", said)

    def test_yes_takes_the_answer_in_brackets_and_says_which_it_was(self) -> None:
        got, said, _ = self.ask("yes", default="Leeds")
        self.assertEqual((got, said), ("Leeds", "Read as Leeds."))

    def test_back_is_for_the_caller_and_never_an_answer(self) -> None:
        for typed in ("back", "Back", '"back"'):
            with self.subTest(typed), self.assertRaises(asking.BackError):
                self.ask(typed)
