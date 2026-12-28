"""Tests for cards.py: what is known of a card, how it is recognised and when it is forgotten."""

from __future__ import annotations

import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from rolecrawl import cards, draft, files, saved_files, watch

from .support import DRAFTED, LINK, MINUTE, NEW, Board, named_not_in_utf8, own_state_folder


class WhatIsKnownOfACard(unittest.TestCase):
    """cards.py: the text a move must leave as it was, and what rolecrawl wrote itself."""

    def setUp(self) -> None:
        own_state_folder(self)

    def test_the_way_obsidian_writes_properties_changes_no_fingerprint(self) -> None:
        # Each pair is a property as rolecrawl wrote it and as Obsidian 1.16 saved it when the card was dragged
        for ours, theirs in (
            ('company: "Acme"', "company: Acme"),
            ('motivation: "I want: it, \\"really\\""', "motivation: 'I want: it, \"really\"'"),
            ('pay_advertised: "£60,000 + 10%: \\"OTE\\""', "pay_advertised: '£60,000 + 10%: \"OTE\"'"),
            ("applied:", "applied: "),
        ):
            with self.subTest(ours):
                a, b = (f'---\nstatus: "Shortlisted"\n{p}\n---\n\nText\n' for p in (ours, theirs))
                self.assertEqual(cards.rest_of(a), cards.rest_of(b.replace('"Shortlisted"', "Ready to apply")))

    def test_when_every_card_was_last_read_is_known_to_the_next_watcher(self) -> None:
        logs = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with mock.patch.object(watch, "LOGS", logs):
            self.assertEqual(watch.last_look(), 0)
            watch.beat(True, 1_000_000_000.5)
            self.assertEqual(watch.last_look(), 1_000_000_000.5)
            watch.beat(True)  # some were not read, as one only in the cloud is not
            self.assertEqual(watch.last_look(), 0)
            for damaged in ("", "now\nruns=yes\nlooked=soon\n", "now\nruns=yes\n\n"):
                (logs / "watch.alive").write_text(damaged, encoding="utf-8")
                self.assertEqual(watch.last_look(), 0)

    def test_a_changed_property_or_word_does(self) -> None:
        note = '---\nstatus: "Shortlisted"\nmotivation: "Maps"\n---\n\nText\n'
        for was, now in (("Maps", "Cars"), ("Text", "Texts")):
            self.assertNotEqual(cards.rest_of(note), cards.rest_of(note.replace(was, now)))

    def test_roles_that_are_gone_are_forgotten(self) -> None:
        for name in ("Acme", "Bolt"):
            cards.told(name, "Shortlisted", "")
        cards.forget_all_but({"Acme"})
        self.assertIsNotNone(cards.known("Acme"))
        self.assertIsNone(cards.known("Bolt"))
        cards.forget_all_but(set())  # a vault that is away has no roles, and says nothing of them
        self.assertIsNotNone(cards.known("Acme"))

    def test_so_is_what_claude_answered_for_them_saved_or_not(self) -> None:
        cards.answered("Acme", {"research": NEW})
        with mock.patch.object(saved_files, "update_state", side_effect=OSError(28, "No space left on device")):
            cards.answered("Bolt", {"research": NEW})
        cards.answered("Core", {"research": NEW})
        for name in ("Acme", "Bolt", "Core"):
            self.assertEqual(cards.again(name)[1], {"research": NEW})
        cards.forget_all_but({"Core"})
        for name in ("Acme", "Bolt"):
            self.assertEqual(cards.again(name), (False, None))
        self.assertEqual(cards.again("Core")[1], {"research": NEW})

    def test_a_role_that_is_gone_is_kept_while_an_answer_or_a_move_waits_for_30_days_at_most(self) -> None:
        now = time.time()
        waits = cards.Card("Shortlisted", now, "")
        cards.keep("A move back", replace(waits, back=cards.Back("Ready to apply", now, cards.TAKE)))
        cards.keep("The day of a move", replace(waits, status="Applied", applied="2026-12-10"))
        for name in ("An answer", "Asked"):
            cards.keep(name, waits)
        cards.answered("An answer", {"research": NEW})
        cards.ask("Asked")
        cards.keep("Nothing", waits)
        kept = ("A move back", "The day of a move", "An answer", "Asked")
        for days, there in ((29, kept), (31, ())):
            with self.subTest(days=days), mock.patch.object(time, "time", return_value=now + days * 24 * 3600):
                cards.forget_all_but({"Another"})
                self.assertEqual([name for name in (*kept, "Nothing") if cards.known(name)], [*there])

    def test_one_that_is_being_worked_on_is_not_gone(self) -> None:
        cards.told("Acme", "Drafting", "")
        cards.forget_all_but({"Another"}, at_work={"Acme"})
        self.assertIsNotNone(cards.known("Acme"))
        cards.forget_all_but(set(), at_work={"Bolt"})  # that says nothing of a vault that is away
        self.assertIsNotNone(cards.known("Acme"))

    def test_an_answer_the_notes_have_is_not_waiting_again_when_a_role_cannot_be_forgotten(self) -> None:
        cards.told("Acme", "Shortlisted", "")
        cards.answered("Acme", {"research": NEW})
        with mock.patch.object(saved_files, "update_state", side_effect=OSError(28, "No space left on device")):
            cards.ended("Acme")
            cards.forget_all_but({"Another"})
            self.assertEqual(cards.again("Acme"), (False, None))

    def test_a_role_is_known_again_by_its_advert_alone(self) -> None:
        cards.told("Acme", "Shortlisted", f'---\nadvert: "{LINK}"\n---\n')
        cards.told("Bolt", "Shortlisted", "---\nadvert:\n---\n")
        self.assertEqual(cards.once_called(LINK, lambda _: False), "Acme")
        self.assertEqual(cards.once_called(LINK, lambda _: True), "")
        self.assertEqual(cards.once_called("", lambda _: False), "")  # two roles with no link have nothing in common

    def test_what_claude_answered_goes_with_a_renamed_role_saved_or_not(self) -> None:
        cards.answered("Acme", {"research": NEW})
        with mock.patch.object(saved_files, "update_state", side_effect=OSError(28, "No space left on device")):
            cards.carry("Acme", "Bolt")
            self.assertEqual(cards.again("Bolt")[1], {"research": NEW})
        cards.carry("Bolt", "Core")
        self.assertEqual(cards.again("Core")[1], {"research": NEW})
        self.assertEqual(cards.again("Bolt"), (False, None))

    def test_an_answer_held_for_a_renamed_role_wins_over_what_was_saved_before_it(self) -> None:
        full = OSError(28, "No space left on device")
        for came, then in (({"research": NEW}, (False, {"research": NEW})), (None, (False, None))):
            with self.subTest(came=came):
                cards.told("Acme", "Adding", f'---\nadvert: "{LINK}"\n---\n')
                self.assertTrue(cards.ask("Acme"))
                with mock.patch.object(saved_files, "update_state", side_effect=full):
                    cards.answered("Acme", {"research": NEW})
                    cards.carry("Acme", "Bolt")
                    if came is None:
                        cards.ended("Bolt")
                    cards.carry("Acme", "Bolt")  # at each look, until it can be saved
                    self.assertEqual(cards.again("Bolt"), then)
                cards.carry("Acme", "Bolt")
                self.assertEqual(cards.again("Bolt"), then)
                self.assertEqual(cards.once_called(LINK, lambda name: name == "Bolt"), "")
                known = cards.known("Bolt")
                assert known is not None
                self.assertEqual(known.status, "Adding")

    def test_a_date_or_a_time_in_a_property_of_yours_changes_no_fingerprint(self) -> None:
        note = "---\nstatus: Shortlisted\nmine: {}\n---\n\nText\n"
        dates = (
            "2026-12-23", "2026-12-23T10:00", '"2026-12-23 10:00:05"', "2026-12-23T10:00:05.123+01:00", "23/12/2026",
            "10:42", "Wednesday, December 23rd 2026, 10:00:05 am", "23 Dec 2026", "2026-12-23T10:00:05Z",
        )  # fmt: skip
        for moment in dates:
            with self.subTest(moment):
                self.assertEqual(cards.rest_of(note.format(moment)), cards.rest_of(note.format("2027-01-01")))
        for other in ("3", "2026", "Sam", "Call on 2026-12-23", "", "May", "10", "[2026-12-23, 3]"):
            with self.subTest(other):
                self.assertNotEqual(cards.rest_of(note.format(other)), cards.rest_of(note.format("2027-01-01")))
        self.assertNotEqual(  # one of rolecrawl's own is no plugin's
            cards.rest_of(note.replace("mine", "applied").format("2026-12-23")),
            cards.rest_of(note.replace("mine", "applied").format("2026-12-24")),
        )

    def test_a_damaged_file_is_started_again_and_no_other_error_takes_it_away(self) -> None:
        cards.told("Acme", "Shortlisted", "")
        path = saved_files.saved(cards.CARDS)
        before = path.read_bytes()
        with (
            mock.patch.object(saved_files, "save_state", side_effect=ValueError("a value that JSON has no form for")),
            self.assertRaises(ValueError),
        ):
            cards.told("Bolt", "Shortlisted", "")
        self.assertEqual(path.read_bytes(), before)
        for damage in ("{", '["a list"]'):
            with self.subTest(damage):
                files.write_text(path, damage)
                cards.told("Bolt", "Shortlisted", "")
                self.assertEqual([*saved_files.load_state(cards.CARDS, {})], ["Bolt"])


class ARoleThatUtf8CannotWrite(Board):
    """A role whose folder has a name that is not UTF-8, or whose job title has half an emoji, typed as an escape."""

    KINDS = ("title", "folder")

    def beside_a_good_one(self, kind: str) -> tuple[Path, Path]:
        """Two roles at Ready to apply with a draft: a good one, and one of this kind."""
        good = self.role("Ready to apply", f"Acme, {kind}")
        if kind == "title":  # with no link, the company and the job title say which advert it is about
            return good, self.role("Ready to apply", "Zed, Chef", role=r'"\\ud800 Chef"', advert="")
        index = self.role("Ready to apply", "Cafe, Chef")
        return good, named_not_in_utf8(self, index.parent) / index.name

    def test_what_is_known_of_every_role_stays_also_after_a_restart(self) -> None:
        for kind in self.KINDS:
            with self.subTest(kind):
                there = self.beside_a_good_one(kind)
                # One whose folder is away for now, with an answer of the AI's and the day of a move that wait for it
                away = cards.Card("Applied", self.now, "", link="https://jobs.example.com/bolt/1", applied="2026-12-20")
                cards.keep("Bolt, Engineer", away)
                cards.answered("Bolt, Engineer", {"research": NEW})
                self.wait(20)
                cards._read.clear()
                self.assertEqual(cards.known("Bolt, Engineer"), away)
                self.assertEqual(cards.again("Bolt, Engineer"), (False, {"research": NEW}))
                for index in there:
                    known = cards.known(index.parent.name)
                    assert known is not None
                    self.assertEqual(known.status, "Ready to apply")
                    self.assertEqual(known.link, cards.advert_in(files.note_text(index)))
        self.alert.assert_not_called()

    def test_a_card_moved_back_has_its_draft_put_in_the_bin(self) -> None:
        def as_obsidian_does(note: str) -> str:  # it leaves the quotes round a text that needs an escape
            return note.replace(r"role: \ud800 Chef", r'role: "\ud800 Chef"')

        for kind in self.KINDS:
            with self.subTest(kind):
                for index in self.beside_a_good_one(kind):
                    self.moved_back(index, "Shortlisted", as_obsidian_does)
                    self.assertEqual(self.documents(index), [])
                    self.assertEqual(self.in_bin(index.parent.name), {"CV and cover letter": DRAFTED})
        self.alert.assert_not_called()

    def test_the_ai_is_not_paid_for_what_no_note_can_hold(self) -> None:
        _, index = self.beside_a_good_one("folder")
        with self.assertRaises(UnicodeEncodeError):  # which a draft asks before anything is paid for
            draft.stop_if_stuck(self.cfg, index.parent, "Acme", printed=False)
        self.moved_back(index, "To add")
        self.claude.assert_not_called()
        self.assertEqual(self.status(index), "Shortlisted")

    def test_a_status_that_rolecrawl_sets_is_no_move_of_yours(self) -> None:
        for kind in self.KINDS:
            with self.subTest(kind):
                there = self.beside_a_good_one(kind)
                self.wait(4)
                for index in there:
                    self.assertTrue(draft.set_status(index, "Shortlisted", only_from="Ready to apply"))
                self.wait(MINUTE + 10)
                for index in there:
                    self.assertEqual(self.status(index), "Shortlisted")
                    self.assertEqual(self.documents(index), DRAFTED)
        self.alert.assert_not_called()
