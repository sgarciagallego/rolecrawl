"""Tests for cards.py: what is known of a card, how it is recognised and when it is forgotten."""

from __future__ import annotations

import errno
import itertools
import shutil
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import cards, draft, files, names, saved_files, sent, watch

from .support import DRAFTED, LINK, MINUTE, NEW, Board, named_not_in_utf8, needs_names_not_in_utf8, own_state_folder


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

    def test_all_that_was_known_is_put_back_when_the_last_change_could_not_be_saved_either(self) -> None:
        def full(is_so: bool = True) -> Any:
            no_room = OSError(28, "No space left on device")
            return mock.patch.object(saved_files, "update_state", side_effect=no_room if is_so else save)

        def answer_held(name: str) -> None:
            cards.answered(name, {"research": NEW})

        save, note = saved_files.update_state, f'---\nadvert: "{LINK}"\napplied:\n---\n'
        for what, before, meanwhile in (
            ("an answer in memory", lambda _: None, answer_held),
            ("an answer in the file", answer_held, lambda _: None),
            ("an answer that the notes have", answer_held, cards.ended),
        ):
            for refused in itertools.product((False, True), repeat=2):  # what the new role says, and what is put back
                with self.subTest(what, refused=refused):
                    name = f"Acme, {what} {refused}"
                    cards.told(name, "Ready to apply", note)
                    before(name)
                    with full():
                        meanwhile(name)
                        cards.told(name, "Applied", note)  # a change that is known in memory alone

                    def all_known(name: str = name) -> tuple[Any, ...]:
                        undated = cards.was_there_undated(name, note, lambda: False)
                        return cards.known(name), cards.again(name), undated

                    known, put_back = all_known(), cards.as_known(name)
                    in_file = saved_files.load_state(cards.CARDS, {})[name]
                    self.assertEqual((known[0], known[2]), (None, True))
                    with full(refused[0]):
                        cards.added(name)
                    with full(refused[1]):
                        put_back()
                    self.assertEqual(all_known(), known)
                    if not refused[1]:  # so a watcher that starts again knows as much as it would have
                        now = saved_files.load_state(cards.CARDS, {})[name]
                        self.assertEqual({**in_file, "again": 0}, {**now, "again": 0})
                        self.assertEqual(now.get("again"), known[1][1] and {"answer": known[1][1]})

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
                with self.assertLogs("rolecrawl.cards", "WARNING") as logged:
                    cards.told("Bolt", "Shortlisted", "")
                [said] = [r.getMessage() for r in logged.records]
                self.assertTrue(said.startswith("cards.json is damaged, so it is started again. "), said)
                self.assertEqual([*saved_files.load_state(cards.CARDS, {})], ["Bolt"])

    def test_one_that_cannot_be_saved_is_a_warning_with_the_reason_and_is_said_once(self) -> None:
        full = OSError(errno.ENOSPC, "No space left on device")
        with (
            mock.patch.object(saved_files, "save_state", side_effect=full),
            self.assertLogs("rolecrawl.cards", "INFO") as logged,
        ):
            cards.told("Acme", "Shortlisted", "")
            cards.told("Bolt", "Shortlisted", "")
        [said] = logged.records
        self.assertEqual(said.levelname, "WARNING")
        self.assertIn("cards.json could not be saved", said.getMessage())
        self.assertIn("No space left on device", said.getMessage())
        cards._refused.clear()


class ATitleWithHalfAnEmoji(Board):
    """A role with no link, whose job title you typed with half an emoji as an escape. It works like any other role."""

    def there(self) -> tuple[Path, Path]:
        """Two roles at Ready to apply with a draft: any other, and this one, known by its company and job title."""
        return self.role("Ready to apply"), self.role("Ready to apply", "Zed, Chef", role=r'"\\ud800 Chef"', advert="")

    def as_obsidian_does(self, note: str) -> str:
        """It leaves the quotes round a text that needs an escape."""
        return note.replace(r"role: \ud800 Chef", r'role: "\ud800 Chef"')

    def test_every_role_is_known_also_after_a_restart(self) -> None:
        there = self.there()
        self.wait(20)
        cards._read.clear()
        self.watcher = self.start()
        for index in there:
            known = cards.known(index.parent.name)
            assert known is not None
            self.assertEqual((known.status, known.link), ("Ready to apply", cards.advert_in(files.note_text(index))))
        self.wait(20)
        self.alert.assert_not_called()

    def test_a_card_moved_back_has_its_draft_put_in_the_bin(self) -> None:
        for index in self.there():
            self.moved_back(index, "Shortlisted", self.as_obsidian_does)
            self.assertEqual(self.documents(index), [])
            self.assertEqual(self.in_bin(index.parent.name), {"CV and cover letter": DRAFTED})
        self.alert.assert_not_called()

    def test_a_status_that_rolecrawl_sets_is_no_move_of_yours(self) -> None:
        there = self.there()
        self.wait(4)
        for index in there:
            self.assertTrue(draft.set_status(index, "Shortlisted", only_from="Ready to apply"))
        self.wait(MINUTE + 10)
        for index in there:
            self.assertEqual(self.status(index), "Shortlisted")
            self.assertEqual(self.documents(index), DRAFTED)
        self.alert.assert_not_called()

    def test_its_company_is_researched_again(self) -> None:
        index = self.role("Shortlisted", "Zed, Chef", documents=False, role=r'"\\ud800 Chef"')
        self.moved_back(index, "To add", self.as_obsidian_does)
        self.claude.assert_called_once()
        self.assertEqual(self.status(index), "Shortlisted")
        self.alert.assert_not_called()

    def test_what_you_sent_goes_to_the_bin_when_its_days_are_over(self) -> None:
        self.cfg["keep_sent_days"] = 30
        there = [
            self.role("Rejected", n, role=r, advert="", applied="2025-01-02")
            for n, r in (("Acme, Cook", "Cook"), ("Zed, Chef", r'"\\ud800 Chef"'))
        ]
        self.now += 400 * 86400
        for _ in range(3):
            self.now += 86400
            sent.put_away(self.cfg)
        for index in there:
            self.assertEqual(self.documents(index), [])
            self.assertEqual(self.in_bin(index.parent.name), {"Sent CV and cover letter": DRAFTED})


class AFolderWhoseNameIsNotUtf8(Board):
    """No note can hold the name, so its card is left alone and the watcher says so. No other card is worse off."""

    def setUp(self) -> None:
        needs_names_not_in_utf8(self)
        super().setUp()

    def assert_told(self) -> None:
        """You were told once what to do, however often the watcher has looked, and however often it was moved."""
        [told] = self.alert.call_args_list
        self.assertEqual(told.args[1], names.ALERT + names.SKIPPING)
        self.assertIn("Rename the folder", told.args[2])

    def test_every_other_role_stays_known_after_a_restart_and_its_card_is_acted_on(self) -> None:
        self.role_not_in_utf8("Ready to apply")
        other = self.role("Ready to apply")
        # One whose folder is away for now, with an answer of the AI's and the day of a move that wait for it
        away = cards.Card("Applied", self.now, "", link="https://jobs.example.com/bolt/1", applied="2026-12-20")
        cards.keep("Bolt, Engineer", away)
        cards.answered("Bolt, Engineer", {"research": NEW})
        for _ in range(2):
            self.wait(20)
            self.assert_told()
            known = cards.known(other.parent.name)
            assert known is not None
            self.assertEqual(known.status, "Ready to apply")
            self.assertEqual(cards.known("Bolt, Engineer"), away)
            self.assertEqual(cards.again("Bolt, Engineer"), (False, {"research": NEW}))
            cards._read.clear()
            self.watcher = self.start()
            self.alert.reset_mock()  # a watcher that starts tells you again
        self.moved_back(other, "Shortlisted")
        self.assertEqual(self.documents(other), [])
        self.assertEqual(self.in_bin(other.parent.name), {"CV and cover letter": DRAFTED})

    def test_its_own_card_is_skipped_wherever_you_move_it(self) -> None:
        def files_of(index: Path) -> dict[str, bytes]:
            return {p.name: p.read_bytes() for p in index.parent.iterdir()}

        for was, to in (
            ("Ready to apply", "Shortlisted"),
            ("Ready to apply", "To add"),
            ("Ready to apply", "Not applying"),
            ("Ready to apply", "Applied"),
            ("Shortlisted", "To add"),
            ("Shortlisted", "To draft"),
            ("Shortlisted", "Not applying"),
        ):
            with self.subTest(f"{was} to {to}"):
                index = self.role_not_in_utf8(was, documents=was == "Ready to apply")
                self.wait(6)
                self.drag(index, to)
                before = files_of(index)
                self.wait(MINUTE + 10)
                self.assert_told()
                self.assertEqual(files_of(index), before)
                self.assertEqual(self.in_bin(index.parent.name), {})
                shutil.rmtree(index.parent)
        self.claude.assert_not_called()

    def test_a_folder_that_you_rename_to_such_a_name_is_skipped_until_it_has_another(self) -> None:
        index = self.role("Ready to apply")
        self.wait(6)
        self.alert.assert_not_called()
        index = named_not_in_utf8(self, index.parent) / index.name
        self.wait(6)
        self.assert_told()
        index = index.parent.rename(index.parent.with_name("Café, Chef")) / index.name
        self.moved_back(index, "Shortlisted")
        self.assertEqual(self.in_bin("Café, Chef"), {"CV and cover letter": DRAFTED})

    def test_no_status_is_set_there(self) -> None:
        cards.told("Bolt, Engineer", "Shortlisted", "")
        index = self.role_not_in_utf8("Shortlisted")
        before = index.read_bytes()
        with self.assertRaises(UnicodeEncodeError):
            draft.set_status(index, "Drafting", only_from="Shortlisted")
        self.assertEqual(index.read_bytes(), before)
        self.assertIsNotNone(cards.known("Bolt, Engineer"))
