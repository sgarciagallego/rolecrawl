"""Tests for sent.py: how long the documents of a role you applied for are kept (decision 0089)."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import (
    binned,
    files,
    init,
    names,
    notify,
    questions,
    roles,
    saved_files,
    sent,
    settings,
    ui,
    vault_files,
)
from rolecrawl.index_note import Role

from .support import CFG, named_not_in_utf8, needs_names_not_in_utf8, own_state_folder

APPLIED = date(2027, 1, 10)
OVER = APPLIED + timedelta(days=365)
CV, LETTER = "Alex Example - Acme", "Alex Example - Cover letter (Acme)"
DRAFTED = [f"{CV}.html", f"{CV}.pdf", f"{LETTER}.html", f"{LETTER}.pdf"]


class Sent(unittest.TestCase):
    """A board with roles you applied for, and a date to set."""

    def setUp(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="rolecrawl-sent-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        own_state_folder(self)
        self.root = tmp / "Job search"
        self.cfg: dict[str, Any] = CFG | {
            "vault": str(tmp),
            "tracker_dir": self.root,
            "roles_dir": self.root / "Roles",
            "roles_folder": "Job search/Roles",
            "apps_dir": None,
            "applicant_name": "Alex Example",
            "keep_binned_days": 30,
            "keep_sent_days": 365,
        }
        self.cfg["roles_dir"].mkdir(parents=True)
        patch = mock.patch.object(notify, "send")
        self.alert = patch.start()
        self.addCleanup(patch.stop)

    def role(
        self, status: str = "Applied", applied: str = APPLIED.isoformat(), name: str = "Acme", archived: bool = False,
        found: str = "2027-01-02", documents: bool = True,
    ) -> Path:  # fmt: skip
        folder: Path = (self.root / "Archive" if archived else self.cfg["roles_dir"]) / name
        text = f'---\ncompany: "Acme"\nrole: "{name}"\nstatus: "{status}"\napplied: {applied}\nfound: {found}\n---\n'
        folder.mkdir(parents=True)
        files.write_text(folder / "Index.md", text)
        if documents:
            self.draft(Path(self.cfg["apps_dir"]) / name if self.cfg["apps_dir"] else folder)
        return folder

    def draft(self, home: Path, day: date = APPLIED) -> Path:
        home.mkdir(parents=True, exist_ok=True)
        for name in DRAFTED:
            files.write_text(home / name, name)
            self.changed(home / name, day)
        return home

    def changed(self, path: Path, day: date) -> None:
        os.utime(path, (datetime(day.year, day.month, day.day, 12).timestamp(),) * 2)

    def look(self, day: date) -> None:
        with mock.patch.object(binned, "now", return_value=datetime(day.year, day.month, day.day, 9)):
            sent.put_away(self.cfg)

    def look_twice(self, day: date = OVER) -> None:
        """A look on this day and one on the next, as something goes only when it was due at the look before."""
        self.look(day)
        self.look(day + timedelta(days=1))

    def move_card(self, folder: Path, status: str, day: date = APPLIED) -> None:
        """Change the status in a role's Index note, on this day."""
        index = folder / "Index.md"
        text = index.read_text(encoding="utf-8")
        files.write_text(index, re.sub(r"(?m)^status: .*$", f'status: "{status}"', text))
        self.changed(index, day)

    def log_says(self, folder: Path) -> int:
        """How many lines of a role's Log say that what you sent is in the bin."""
        note = folder / "Application.md"
        return note.read_text(encoding="utf-8").casefold().count(sent.SAID.casefold()) if note.exists() else 0

    def empty(self, day: date) -> None:
        with mock.patch.object(binned, "now", return_value=datetime(day.year, day.month, day.day, 9)):
            binned.empty(self.cfg)

    def here(self, home: Path) -> list[str]:
        return sorted(p.name for p in home.iterdir() if p.suffix in (".html", ".pdf"))

    def in_bin(self, name: str = "Acme") -> list[list[str]]:
        home = binned.folder(self.cfg) / name
        items = sorted(home.iterdir()) if home.is_dir() else []
        ours = (binned.ABOUT, binned.UNFINISHED)
        return [sorted(p.name for p in item.iterdir() if p.name not in ours) for item in items]


class AYearLater(Sent):
    def test_what_you_sent_goes_to_the_bin_a_year_after_you_applied_and_not_a_day_before(self) -> None:
        folder = self.role()
        self.look_twice(OVER - timedelta(days=2))
        self.assertEqual(self.here(folder), DRAFTED)
        self.look_twice(OVER)
        self.assertEqual((self.here(folder), self.in_bin()), ([], [DRAFTED]))

    def test_so_it_does_for_a_rejected_role_and_an_archived_one_with_a_date(self) -> None:
        self.role("Rejected", name="Rejected")
        self.role("Not applying", name="Archived", archived=True)
        self.look_twice()
        self.assertEqual((self.in_bin("Rejected"), self.in_bin("Archived")), ([DRAFTED], [DRAFTED]))

    def test_the_log_says_where_it_is_and_the_note_no_longer_links_to_it(self) -> None:
        folder = self.role()
        self.look_twice()
        note = (folder / "Application.md").read_text(encoding="utf-8")
        self.assertIn(
            "ou sent the CV and cover letter longer ago than you keep them, so they are in the bin, `Job search/.bin/",
            note,
        )
        self.assertRegex(note, r"They go for good after \d+ February 2028")
        self.assertNotIn(f"{CV}.pdf", note)

    def test_one_alert_names_one_role_or_says_how_many(self) -> None:
        self.role()
        self.look_twice()
        self.alert.assert_called_once()
        self.assertEqual(self.alert.call_args.args[1:], (
            names.ALERT + names.SENT_BINNED,
            "Acme: its CV and letter. They go for good after 10 February 2028. Take them out to keep them.",
        ))  # fmt: skip
        self.assertNotIn("about", self.alert.call_args.kwargs)  # so whoever turned off news of drafts hears of it too
        self.alert.reset_mock()
        self.role(name="Bolt")
        self.role(name="Cog")
        self.look_twice(OVER + timedelta(days=5))
        self.assertEqual(self.alert.call_args.args[2],
            "The CVs and letters of 2 roles. They go for good after 14 February 2028. Take them out to keep them.",
        )  # fmt: skip

    def test_earlier_documents_go_as_well_and_their_empty_folders_with_them(self) -> None:
        folder = self.role()
        self.draft(folder / binned.KEPT / "2027-01-08-120000")
        self.look_twice()
        [item] = self.in_bin()
        self.assertEqual(len(item), 8)
        self.assertIn(f"{CV} 2.pdf", item)  # in one folder of the bin, so all of it goes or none does
        self.assertFalse((folder / binned.KEPT).exists())

    def test_what_you_take_out_of_the_bin_and_put_back_stays(self) -> None:
        folder = self.role()
        self.look_twice()
        [item] = (binned.folder(self.cfg) / "Acme").iterdir()
        for name in DRAFTED:
            (item / name).rename(folder / name)
        self.alert.reset_mock()
        self.look_twice(OVER + timedelta(days=10))
        self.assertEqual(self.here(folder), DRAFTED)
        self.alert.assert_not_called()

    def test_a_new_draft_after_that_has_a_time_of_its_own_and_what_you_put_back_still_stays(self) -> None:
        folder = self.role()
        self.look_twice()
        [item] = (binned.folder(self.cfg) / "Acme").iterdir()
        old = folder / binned.KEPT / "2028-02-01-120000"
        old.mkdir(parents=True)
        for name in DRAFTED:
            (item / name).rename(old / name)
        shutil.rmtree(item)
        self.draft(folder, date(2028, 2, 1))
        self.look_twice(date(2029, 1, 20))
        self.assertEqual((self.here(folder), self.in_bin()), (DRAFTED, []))
        self.look_twice(date(2029, 2, 10))
        self.assertEqual((self.here(folder), self.here(old), self.in_bin()), ([], DRAFTED, [DRAFTED]))

    def test_a_line_in_the_log_that_you_changed_keeps_them(self) -> None:
        folder = self.role()
        files.write_text(folder / "Application.md", f"# Log\n\n{sent.SAID}, and I put them back\n")
        self.look_twice()
        self.assertEqual(self.here(folder), DRAFTED)

    def test_the_time_they_went_is_read_from_a_path_of_any_system(self) -> None:
        folder = self.role()
        for path in (
            r"~\Applications\.bin\Acme\2027-01-05-090000 Sent CV and cover letter",
            "~/a/.bin/Acme/2027-01-05-090000 Sent CV and cover letter",
        ):
            with self.subTest(path):
                files.write_text(
                    folder / "Application.md", f"# Log\n\n{sent.SAID}, so they are in the bin, `{path}`.\n"
                )
                index = folder / "Index.md"
                role = Role(index, False, index.read_text(encoding="utf-8"))
                self.assertEqual(sent._went(self.cfg, folder, role), datetime(2027, 1, 5, 9))

    def test_a_page_you_edit_once_it_is_back_goes_with_its_pdf_a_year_later(self) -> None:
        folder = self.role()
        self.look_twice()
        [item] = (binned.folder(self.cfg) / "Acme").iterdir()
        for name in DRAFTED:
            (item / name).rename(folder / name)
        shutil.rmtree(item)
        self.changed(folder / f"{CV}.html", date(2028, 3, 1))
        self.look_twice(date(2029, 2, 20))
        self.assertEqual(self.here(folder), DRAFTED)
        self.look_twice(date(2029, 3, 10))
        self.assertEqual((self.here(folder), self.in_bin()), ([], [DRAFTED]))

    def test_with_documents_dir_they_go_from_there_to_the_bin_there(self) -> None:
        self.cfg["apps_dir"] = self.root.parent / "Applications"
        self.role()
        self.look_twice()
        self.assertEqual(self.here(self.cfg["apps_dir"] / "Acme"), [])
        self.assertEqual(self.in_bin(), [DRAFTED])

    def test_the_bin_then_deletes_them_after_its_own_days(self) -> None:
        self.role()
        self.look_twice()
        for day, there in ((29, [DRAFTED]), (31, [DRAFTED]), (32, [])):
            when = OVER + timedelta(days=day)
            with mock.patch.object(binned, "now", return_value=datetime(when.year, when.month, when.day, 9)):
                binned.empty(self.cfg)
            with self.subTest(day):
                self.assertEqual(self.in_bin(), there)


class WhatStays(Sent):
    def assert_stays(self, folder: Path, day: date = OVER + timedelta(days=4000)) -> None:
        self.look_twice(day)
        self.assertEqual(self.here(folder), DRAFTED)
        self.assertEqual(self.in_bin(folder.name), [])
        self.alert.assert_not_called()

    def test_everything_without_the_setting_or_with_0_or_no_number(self) -> None:
        folder = self.role()
        none_of_these: list[Any] = [0, -1, True, 1.5, "365", None]
        for days in none_of_these:
            with self.subTest(days):
                self.cfg["keep_sent_days"] = days
                self.assert_stays(folder)
        del self.cfg["keep_sent_days"]
        self.assert_stays(folder)

    def test_a_role_you_still_need_them_for(self) -> None:
        for status in names.STATUSES:
            if status not in sent.OVER:
                with self.subTest(status):
                    self.assert_stays(self.role(status, name=f"On the board, {status}"))
        typed = ["interviewing", "'Interviewing'", "Interviewing ", "Offer accepted", ""]
        for n, status in enumerate([s for s in names.STATUSES if s not in sent.OVER_IN_ARCHIVE] + typed):
            with self.subTest(f"{status}, archived by hand"):
                self.assert_stays(self.role(status, name=f"Archived {n}", archived=True))

    def test_a_role_whose_applied_has_no_date_that_can_be_read(self) -> None:
        for n, applied in enumerate(("", "# ask Sam", "last spring", "2027-13-45", "10/01/2027")):
            with self.subTest(applied):
                self.assert_stays(self.role(applied=applied, name=f"Role {n}"))

    def test_a_year_mistyped_in_applied_takes_nothing_early(self) -> None:
        folder = self.role(applied="2017-01-10")
        self.assert_stays(
            folder, OVER - timedelta(days=9)
        )  # a year from the day the documents were last changed is not over
        for name in DRAFTED:
            self.changed(folder / name, date(2017, 1, 10))
        self.assert_stays(folder, date(2027, 12, 1))  # nor from the day the role was found

    def test_a_draft_changed_since_starts_the_year_again(self) -> None:
        folder = self.role()
        self.changed(folder / f"{CV}.html", APPLIED + timedelta(days=200))
        self.assert_stays(folder, OVER + timedelta(days=150))

    def test_a_role_whose_note_changed_on_the_day_of_the_look_before_or_since_waits(self) -> None:
        folder = self.role("Interviewing")
        self.look(OVER)  # at 9:00, and the card is moved by a slip at noon
        self.move_card(folder, "Applied", OVER)
        self.look(OVER + timedelta(days=1))
        self.assertEqual(self.here(folder), DRAFTED)
        self.look(OVER + timedelta(days=2))
        self.assertEqual(self.in_bin(), [DRAFTED])

    def test_a_folder_of_your_own_that_earlier_documents_leads_to(self) -> None:
        folder = self.role()
        mine = self.root.parent / "Sent by me"
        self.draft(mine / "2027")
        (folder / binned.KEPT).symlink_to(mine, target_is_directory=True)
        self.look_twice()
        self.assertEqual((self.here(mine / "2027"), self.in_bin()), (DRAFTED, [DRAFTED]))

    def test_a_file_of_your_own_stays_where_it_is(self) -> None:
        folder = self.role()
        kept = folder / binned.KEPT / "2027-01-08-120000"
        kept.mkdir(parents=True)
        yours = [
            folder / "Portfolio.pdf",
            folder / "Short CV.html",
            kept / f"{CV}.pdf",
        ]  # the last with no page beside it
        for path in yours:
            path.write_bytes(b"yours")
            self.changed(path, APPLIED)
        self.look_twice()
        self.assertEqual(self.in_bin(), [DRAFTED])
        self.assertEqual([p.read_bytes() for p in yours], [b"yours"] * 3)
        self.assertTrue((folder / "Index.md").exists())

    def test_a_clock_that_is_wrong_for_a_day_moves_nothing(self) -> None:
        folder = self.role()
        self.look(APPLIED + timedelta(days=3))
        self.look(OVER + timedelta(days=4000))
        self.look(APPLIED + timedelta(days=4))
        self.look(APPLIED + timedelta(days=5))
        self.assertEqual((self.here(folder), self.in_bin()), (DRAFTED, []))

    def test_what_went_while_the_clock_looked_wrong_is_never_deleted_and_both_say_so(self) -> None:
        folder = self.role()
        saved_files.save_state(binned.LOOKS, {binned.EMPTIED: "2099-01-01"})
        self.look_twice()
        until = "They stay there until you delete them, as this computer's clock looked wrong."
        self.assertIn(until, (folder / "Application.md").read_text(encoding="utf-8"))
        self.assertIn(until, self.alert.call_args.args[2])
        for day in (date(2099, 1, 2), date(2099, 1, 3)):
            with mock.patch.object(binned, "now", return_value=datetime(day.year, day.month, day.day, 9)):
                binned.empty(self.cfg)
        self.assertEqual(self.in_bin(), [DRAFTED])

    def test_the_first_look_after_you_set_it_moves_nothing_also_after_a_time_at_0(self) -> None:
        folder = self.role()
        self.look(OVER + timedelta(days=100))
        self.assertEqual(self.here(folder), DRAFTED)
        self.cfg["keep_sent_days"] = 0
        self.look(OVER + timedelta(days=101))
        self.cfg["keep_sent_days"] = 365
        self.look(OVER + timedelta(days=200))
        self.assertEqual(self.here(folder), DRAFTED)


class ASharedFolder(Sent):
    """With documents_dir, an archived role and a later one of its name have one folder for their documents."""

    def setUp(self) -> None:
        super().setUp()
        self.cfg["apps_dir"] = self.root.parent / "Applications"
        self.docs = self.cfg["apps_dir"] / "Acme"

    def test_it_stays_until_the_days_of_both_are_over(self) -> None:
        self.role("Not applying", name="Acme (2027-03-01)", archived=True, documents=False)
        self.role(applied="2027-06-01")
        self.look_twice(OVER + timedelta(days=20))
        self.assertEqual(self.here(self.docs), DRAFTED)
        self.look_twice(date(2028, 6, 10))
        self.assertEqual((self.here(self.docs), self.in_bin()), ([], [DRAFTED]))

    def test_it_stays_when_the_other_is_in_offer_or_has_no_date(self) -> None:
        self.role("Not applying", archived=True)
        for status, applied in (("Offer", "2027-01-10"), ("Shortlisted", "")):
            with self.subTest(status):
                folder = self.role(status, applied, documents=False)
                self.look_twice(OVER + timedelta(days=4000))
                self.assertEqual(self.here(self.docs), DRAFTED)
                shutil.rmtree(folder)

    def test_it_stays_when_the_note_of_the_other_cannot_be_read(self) -> None:
        self.role("Not applying", archived=True)
        folder = self.role(documents=False)
        (folder / "Index.md").write_bytes(b"\xff\xfe not text")
        with self.assertLogs("rolecrawl", "WARNING") as logs:
            self.look_twice()
        self.assertIn("Acme stays, as its Index note could not be read", logs.output[0])
        self.assertEqual(self.here(self.docs), DRAFTED)

    def test_it_stays_when_the_other_has_no_index_note_as_when_it_is_half_synced(self) -> None:
        self.role("Not applying", name="Acme (2027-03-01)", archived=True, documents=False)
        folder = self.role("Interviewing")
        (folder / "Index.md").rename(folder / "Index (conflict).md")
        self.look_twice()
        self.assertEqual(self.here(self.docs), DRAFTED)

    def test_names_that_differ_only_in_case_or_in_how_an_accent_is_stored_share_one(self) -> None:
        for first, second in (("Acme", "ACME"), ("Caf\u00e9", "Cafe\u0301")):
            with self.subTest(second):
                self.role("Not applying", name=f"{first} (2027-03-01)", archived=True, documents=False)
                folder = self.role("Interviewing", name=second, documents=False)
                docs = self.draft(self.cfg["apps_dir"] / first)
                if not (self.cfg["apps_dir"] / second).exists():  # as Windows and macOS give the one for either name
                    (self.cfg["apps_dir"] / second).symlink_to(docs, target_is_directory=True)
                self.assertEqual(len(sent._homes(self.cfg)[docs]), 2)
                self.look_twice()
                self.assertEqual(self.here(docs), DRAFTED)
                self.assertFalse(binned.folder(self.cfg).exists())
                shutil.rmtree(self.root / "Archive")
                shutil.rmtree(folder)

    def test_it_stays_when_it_may_be_that_of_a_role_you_renamed_which_has_none_now(self) -> None:
        self.role("Not applying", name="Acme (2027-03-01)", archived=True, documents=False)
        folder = self.role("Interviewing")
        renamed = folder.rename(folder.with_name("Acme Ltd"))
        with self.assertLogs("rolecrawl", "WARNING") as logs:
            self.look_twice()
        self.assertIn("Acme stays, as it may be that of Acme Ltd, which has none", logs.output[0])
        self.assertEqual(self.here(self.docs), DRAFTED)
        self.move_card(renamed, "Rejected")
        self.look(OVER + timedelta(days=2))
        self.assertEqual(self.in_bin(), [DRAFTED])

    def test_it_stays_when_it_may_be_that_of_a_role_left_alone_as_its_folder_is_not_named_in_utf8(self) -> None:
        needs_names_not_in_utf8(self)
        self.role("Not applying", name="Acme (2027-03-01)", archived=True, documents=False)
        # Its own days are over too, and its Log could not say so. Nor that you applied and moved the card back
        for status, applied in (("Interviewing", f"{APPLIED}"), ("Rejected", f"{APPLIED}"), ("Ready to apply", "")):
            with self.subTest(status):
                odd = named_not_in_utf8(self, self.role(status, applied=applied))
                before = (odd / "Index.md").read_bytes()
                with self.assertLogs("rolecrawl", "WARNING") as logs:
                    self.look_twice()
                self.assertIn(r"Acme stays, as it may be that of Caf\udce9, Chef, which has none", logs.output[0])
                self.assertEqual((self.here(self.docs), self.in_bin()), (DRAFTED, []))
                self.assertEqual({p.name: p.read_bytes() for p in odd.iterdir()}, {"Index.md": before})
                self.alert.assert_not_called()
                shutil.rmtree(odd)

    def test_it_stays_when_a_role_left_alone_has_the_same_folder_for_its_documents(self) -> None:
        self.role("Rejected")
        odd = named_not_in_utf8(self, self.role("Rejected", name="Zed", documents=False))
        (self.cfg["apps_dir"] / odd.name).symlink_to(self.docs, target_is_directory=True)
        self.look_twice()
        self.assertEqual((self.here(self.docs), self.in_bin()), (DRAFTED, []))
        self.assertEqual([p.name for p in odd.iterdir()], ["Index.md"])

    def test_a_card_you_moved_back_after_you_applied_counts_as_one_you_applied_for(self) -> None:
        self.role("Not applying", archived=True)
        self.role("Shortlisted", name="Acme Ltd", documents=False)
        with self.assertLogs("rolecrawl", "WARNING"):
            self.look_twice()
        self.assertEqual(self.here(self.docs), DRAFTED)

    def test_a_role_of_the_same_employer_with_documents_of_its_own_holds_nothing_back(self) -> None:
        self.role("Not applying", archived=True)
        self.role("Interviewing", name="Acme, another job")
        self.look_twice()
        self.assertEqual((self.in_bin(), self.in_bin("Acme, another job")), ([DRAFTED], []))

    def test_nor_does_one_with_none_when_the_first_is_still_on_the_board_under_its_name(self) -> None:
        self.role("Rejected")
        self.role("Offer", name="Acme, another job", documents=False)  # with a CV of your own
        self.look_twice()
        self.assertEqual(self.in_bin(), [DRAFTED])

    def test_where_they_are_two_folders_each_has_its_own_time(self) -> None:
        (self.root / "a").mkdir()
        if (self.root / "A").exists():
            self.skipTest("two names that differ only in case are one folder on this system")
        for documents_dir in (self.cfg["apps_dir"], None):
            with self.subTest(documents_dir):
                self.cfg["apps_dir"] = documents_dir
                folders = [self.role("Rejected", name=name) for name in ("Bolt", "BOLT")]
                self.look_twice()
                self.assertEqual((self.in_bin("Bolt"), self.in_bin("BOLT")), ([DRAFTED], [DRAFTED]))
                self.assertEqual([self.log_says(folder) for folder in folders], [1, 1])
                for path in (*folders, binned.folder(self.cfg)):
                    shutil.rmtree(path)
                saved_files.saved(binned.LOOKS).unlink()

    def test_a_restored_role_with_two_folders_has_both_taken(self) -> None:
        self.role("Rejected", name="Acme (2027-03-01)")
        self.draft(self.docs, APPLIED + timedelta(days=30))
        self.look_twice()
        self.assertEqual((self.in_bin("Acme (2027-03-01)"), self.in_bin()), ([DRAFTED], []))
        self.look_twice(OVER + timedelta(days=60))
        self.assertEqual((self.here(self.docs), self.in_bin()), ([], [DRAFTED]))

    def test_a_folder_of_the_board_with_no_index_note_is_named_in_the_log_when_it_keeps_them(self) -> None:
        self.role("Not applying", archived=True)
        (self.cfg["roles_dir"] / "Acme").mkdir()
        (self.cfg["roles_dir"] / "My templates").mkdir()
        self.look(OVER)
        with self.assertLogs("rolecrawl", "WARNING") as logs:
            self.look(OVER + timedelta(days=1))
        self.assertEqual(len(logs.output), 1)
        self.assertIn("Acme stays, as Job search/Roles/Acme has no Index note", logs.output[0])
        for name in DRAFTED:
            (self.docs / name).unlink()
        with self.assertNoLogs("rolecrawl", "WARNING"):
            self.look(OVER + timedelta(days=2))

    def test_a_later_role_there_has_its_own_time_once_the_documents_of_the_first_went(self) -> None:
        self.role("Not applying", archived=True, name="Acme (2027-03-01)", documents=False)
        self.draft(self.docs)
        self.look_twice()
        self.assertEqual(self.in_bin(), [DRAFTED])
        self.role(applied="2028-06-01", documents=False)
        self.draft(self.docs, date(2028, 6, 1))
        self.look_twice(date(2029, 5, 20))
        self.assertEqual(self.here(self.docs), DRAFTED)
        self.look_twice(date(2029, 6, 10))
        self.assertEqual((self.here(self.docs), self.in_bin()), ([], [DRAFTED] * 2))

    def test_it_stays_when_the_note_of_the_other_is_only_in_the_cloud_which_is_not_downloaded(self) -> None:
        self.role("Not applying", archived=True)
        away = self.role(documents=False) / "Index.md"
        read = files.read_note
        with (
            mock.patch.object(files, "in_cloud", side_effect=lambda p: p == away),
            mock.patch.object(files, "read_note", side_effect=read) as reads,
            self.assertLogs("rolecrawl", "WARNING"),
        ):
            self.look_twice()
        self.assertNotIn(mock.call(away), reads.call_args_list)
        self.assertEqual(self.here(self.docs), DRAFTED)


class WhenSomethingIsInTheWay(Sent):
    def test_a_bin_that_cannot_be_used_is_logged_and_tried_again_the_next_day(self) -> None:
        folder = self.role()
        with (
            mock.patch.object(binned, "put", side_effect=binned.BinError("The disk is full.")),
            self.assertLogs("rolecrawl", "WARNING") as logs,
        ):
            self.look_twice()
        self.assertIn("The disk is full.", logs.output[0])
        self.assertEqual(self.here(folder), DRAFTED)
        self.alert.assert_not_called()
        self.look(OVER + timedelta(days=2))
        self.assertEqual(self.in_bin(), [DRAFTED])

    def test_a_note_that_cannot_say_where_they_went_keeps_them(self) -> None:
        folder = self.role()
        (folder / "Application.md").write_bytes(b"caf\xe9")
        with self.assertLogs("rolecrawl", "WARNING"):
            self.look_twice()
        self.assertEqual((self.here(folder), self.in_bin()), (DRAFTED, []))

    def test_a_role_with_no_note_whose_folder_takes_none_keeps_them(self) -> None:
        self.cfg["apps_dir"] = self.root.parent / "Applications"
        folder = self.role()
        access = os.access
        with (
            mock.patch.object(os, "access", side_effect=lambda p, mode: Path(p) != folder and access(p, mode)),
            self.assertLogs("rolecrawl", "WARNING"),
        ):
            self.look_twice()
        self.assertEqual((self.here(self.cfg["apps_dir"] / "Acme"), self.in_bin()), (DRAFTED, []))

    def test_a_log_that_could_not_be_written_after_all_has_them_back(self) -> None:
        folder = self.role()
        earlier = self.draft(folder / binned.KEPT / "2027-01-08-120000")
        with (
            mock.patch.object(vault_files, "change_note", side_effect=OSError(28, "No space left on device")),
            self.assertLogs("rolecrawl", "WARNING"),
        ):
            self.look_twice()
        self.assertEqual((self.here(folder), self.here(earlier), self.in_bin()), (DRAFTED, DRAFTED, []))
        self.alert.assert_not_called()

    def test_a_file_with_a_date_past_the_year_9999_stops_no_other_role(self) -> None:
        folder = self.role()
        self.role(name="Bolt")
        real = Path.stat

        def odd(path: Path, *args: Any, **kwargs: Any) -> Any:
            info = real(path, *args, **kwargs)
            if path != folder / f"{CV}.pdf":
                return info
            return mock.Mock(st_mode=info.st_mode, st_mtime=3e11, st_size=info.st_size)

        with mock.patch.object(Path, "stat", odd), self.assertLogs("rolecrawl", "WARNING") as logs:
            self.look_twice()
        self.assertIn("Acme stays for now", logs.output[0])
        self.assertEqual((self.here(folder), self.in_bin("Bolt")), (DRAFTED, [DRAFTED]))

    def test_a_vault_that_is_away_moves_nothing_and_stops_nothing(self) -> None:
        self.look(OVER)
        with (
            mock.patch.object(roles, "index_notes", side_effect=roles.VaultAwayError("away", "away", "Look")),
            self.assertLogs("rolecrawl", "WARNING"),
        ):
            self.look(OVER + timedelta(days=1))


class AfterAStop(Sent):
    """A stop, as when the computer shuts down, at any point of the move. Nothing of what it left is ever deleted."""

    def stopped(self, place: Any, name: str, after: int = 0) -> None:
        """A look on two days, and on the second a stop in the call of this function after so many of them."""
        real, calls = getattr(place, name), list[Any]()

        def stop(*args: Any, **kwargs: Any) -> Any:
            if len(calls) == after:
                raise KeyboardInterrupt
            calls.append(args)
            return real(*args, **kwargs)

        with (
            mock.patch.object(place, name, side_effect=stop),
            mock.patch.object(binned, "_put_back", side_effect=KeyboardInterrupt),  # a kill puts nothing back
            self.assertRaises(KeyboardInterrupt),
        ):
            self.look_twice()

    def later(self, days: int) -> date:
        return OVER + timedelta(days=days)

    def test_every_file_goes_back_to_its_place_and_the_card_decides_again(self) -> None:
        for after in range(8):
            with self.subTest(after):
                folder = self.role(name=f"Acme {after}")
                earlier = self.draft(folder / binned.KEPT / "2027-01-08-120000")
                self.stopped(binned, "_move", after)
                self.move_card(folder, "Interviewing")
                self.look(self.later(2))
                self.assertEqual((self.here(folder), self.here(earlier)), (DRAFTED, DRAFTED))
                self.assertFalse((binned.folder(self.cfg) / folder.name).exists())
                self.alert.assert_not_called()
                shutil.rmtree(folder)
                saved_files.saved(binned.LOOKS).unlink()

    def test_what_is_still_due_goes_again_with_its_line_and_its_alert(self) -> None:
        folder = self.role()
        self.stopped(binned, "_move", 2)
        self.look(self.later(2))
        self.assertEqual((self.here(folder), self.in_bin(), self.log_says(folder)), ([], [DRAFTED], 1))
        self.alert.assert_called_once()

    def test_nothing_is_deleted_while_the_vault_is_away_or_the_setting_is_0(self) -> None:
        folder = self.role()
        self.stopped(binned, "_move", 2)
        away = roles.VaultAwayError("away", "away", "Look")
        with mock.patch.object(roles, "index_notes", side_effect=away), self.assertLogs("rolecrawl", "WARNING"):
            for day in (2, 40, 41, 42):
                self.look(self.later(day))
                self.empty(self.later(day))
        self.assertEqual([len(item) for item in self.in_bin()], [2])
        self.cfg["keep_sent_days"] = 0
        self.look(self.later(43))
        self.assertEqual((self.here(folder), self.in_bin()), (DRAFTED, []))

    def test_a_stop_before_the_log_said_so_leaves_nothing_there_unsaid(self) -> None:
        folder = self.role()
        self.stopped(sent, "_say")
        for day in (2, 3, 32, 33):
            self.empty(self.later(day))
        self.assertEqual(self.in_bin(), [DRAFTED])
        self.look(self.later(34))
        self.assertEqual((self.here(folder), self.in_bin(), self.log_says(folder)), ([], [DRAFTED], 1))
        self.alert.assert_called_once()

    def test_a_stop_before_the_alert_has_it_sent_at_the_next_look_and_the_days_start(self) -> None:
        folders = [self.role(name=name) for name in ("Acme", "Bolt")]
        self.stopped(binned, "put", 1)
        self.alert.assert_not_called()
        self.look(self.later(2))
        self.assertIn("The CVs and letters of 2 roles.", self.alert.call_args.args[2])
        self.assertEqual([self.log_says(f) for f in folders], [1, 1])
        for day in (33, 34, 35):
            self.empty(self.later(day))
        self.assertEqual((self.in_bin("Acme"), self.in_bin("Bolt")), ([], []))

    def test_each_log_of_roles_that_share_a_folder_says_so_in_the_end(self) -> None:
        self.cfg["apps_dir"] = self.root.parent / "Applications"
        folders = [
            self.role("Not applying", name="Acme (2027-03-01)", archived=True, documents=False),
            self.role("Rejected"),
        ]
        self.stopped(sent, "_say", 1)
        self.assertEqual(sum(map(self.log_says, folders)), 1)
        self.look(self.later(2))
        self.assertEqual([self.log_says(f) for f in folders], [1, 1])
        self.alert.assert_called_once()

    def test_a_role_archived_meanwhile_has_them_back_where_it_is_now(self) -> None:
        folder = self.role()
        self.stopped(binned, "_move", 2)
        self.move_card(folder, "Offer")
        there = self.root / "Archive" / "Acme"
        there.parent.mkdir()
        folder.rename(there)
        self.look(self.later(2))
        self.assertEqual((self.here(there), self.in_bin()), (DRAFTED, []))

    def test_what_has_no_role_any_more_is_never_deleted_and_the_log_of_the_watcher_says_where_it_is(self) -> None:
        folder = self.role()
        self.stopped(binned, "_move", 2)
        shutil.rmtree(folder)
        for day in (2, 40, 41, 42):
            with self.assertLogs("rolecrawl", "WARNING") as logs:
                self.look(self.later(day))
            self.assertRegex(
                logs.output[0], r"a stop left what you sent in Job search/\.bin/Acme/.*not certain which role"
            )
            self.empty(self.later(day))
        self.assertEqual([len(item) for item in self.in_bin()], [2])

    def test_a_role_you_renamed_meanwhile_has_them_back_and_not_another_that_has_its_name(self) -> None:
        for namesake in (False, True):
            for documents_dir in (None, self.root.parent / "Applications"):
                with self.subTest(namesake=namesake, documents_dir=documents_dir):
                    self.cfg["apps_dir"] = documents_dir
                    folder = self.role()
                    self.stopped(binned, "_move", 2)
                    renamed = folder.rename(folder.with_name("Acme Ltd"))
                    self.move_card(renamed, "Interviewing")
                    if namesake:
                        other = self.role("Not applying", archived=True, documents=False)
                        index = other / "Index.md"
                        files.write_text(
                            index, index.read_text(encoding="utf-8").replace('role: "Acme"', 'role: "Other"')
                        )
                        self.changed(index, APPLIED)
                    self.look(self.later(2))
                    self.assertEqual(self.here(documents_dir / "Acme" if documents_dir else renamed), DRAFTED)
                    self.assertEqual(self.in_bin(), [])
                    if namesake and not documents_dir:
                        self.assertEqual(self.here(other), [])
                    shutil.rmtree(self.root)
                    if documents_dir:
                        shutil.rmtree(documents_dir)
                    self.cfg["roles_dir"].mkdir(parents=True)
                    saved_files.saved(binned.LOOKS).unlink()

    def test_a_role_left_alone_meanwhile_keeps_them_in_the_bin_until_its_folder_has_another_name(self) -> None:
        needs_names_not_in_utf8(self)
        for documents_dir in (None, self.root.parent / "Applications"):
            with self.subTest(documents_dir=documents_dir):
                self.cfg["apps_dir"] = documents_dir
                folder = self.role()
                self.stopped(binned, "_move", 2)
                self.move_card(folder, "Interviewing")
                odd = named_not_in_utf8(self, folder)
                there = sorted(p.name for p in odd.iterdir())
                for day in (2, 40, 41, 42):
                    with self.assertLogs("rolecrawl", "WARNING") as logs:
                        self.look(self.later(day))
                    self.assertIn(r"rolecrawl leaves Caf\udce9, Chef alone", logs.output[0])
                    self.empty(self.later(day))
                self.assertEqual(
                    ([len(item) for item in self.in_bin()], sorted(p.name for p in odd.iterdir())), ([2], there)
                )
                renamed = odd.rename(odd.with_name("Acme Ltd"))
                self.look(self.later(43))
                self.assertEqual(self.here(documents_dir / "Acme" if documents_dir else renamed), DRAFTED)
                self.assertEqual(self.in_bin(), [])
                shutil.rmtree(self.root)
                self.cfg["roles_dir"].mkdir(parents=True)
                saved_files.saved(binned.LOOKS).unlink()

    def test_two_roles_of_one_name_and_one_advert_are_told_apart_by_the_folder(self) -> None:
        folder = self.role()
        self.stopped(binned, "_move", 2)
        other = self.role("Not applying", archived=True, documents=False)  # added again after you passed on it
        self.move_card(folder, "Interviewing")
        self.look(self.later(2))
        self.assertEqual((self.here(folder), self.here(other), self.in_bin()), (DRAFTED, [], []))

    def test_while_the_note_beside_them_cannot_be_read_another_with_its_advert_gets_nothing(self) -> None:
        folder = self.role()
        self.stopped(binned, "_move", 2)
        other = self.role("Not applying", archived=True, documents=False)
        self.move_card(folder, "Interviewing")
        away = mock.patch.object(files, "in_cloud", side_effect=lambda p: p == folder / "Index.md")
        with away, self.assertLogs("rolecrawl", "WARNING"):
            self.look(self.later(2))
        self.assertEqual((self.here(other), [len(item) for item in self.in_bin()]), ([], [2]))
        self.look(self.later(3))
        self.assertEqual((self.here(folder), self.in_bin()), (DRAFTED, []))

    def test_without_what_says_where_they_were_the_files_are_never_deleted(self) -> None:
        self.role()
        self.stopped(binned, "_move", 2)
        [item] = (binned.folder(self.cfg) / "Acme").iterdir()
        (item / binned.UNFINISHED).unlink()
        for day in (40, 41, 42):
            self.empty(self.later(day))
        self.assertEqual([len(item) for item in self.in_bin()], [2])

    def test_a_text_in_the_bin_that_cannot_be_read_ends_no_look_and_repeats_no_alert(self) -> None:
        for said in (b"caf\xe9", None):
            with self.subTest(said):
                self.role()
                self.role(name="Bolt")
                self.stopped(notify, "sent_binned")
                [item] = (binned.folder(self.cfg) / "Acme").iterdir()
                (item / binned.ABOUT).unlink()
                if said:
                    (item / binned.ABOUT).write_bytes(said)
                for day in (2, 3, 4):
                    self.look(self.later(day))
                self.alert.assert_called_once()
                for day in (40, 41, 42):
                    self.empty(self.later(day))
                self.assertEqual((self.in_bin(), self.in_bin("Bolt")), ([DRAFTED], []))
                self.alert.reset_mock()
                shutil.rmtree(self.root)
                self.cfg["roles_dir"].mkdir(parents=True)
                saved_files.saved(binned.LOOKS).unlink()

    def test_once_you_moved_them_out_nothing_more_is_said(self) -> None:
        folder = self.role()
        self.stopped(binned, "_move", 2)
        shutil.rmtree(folder)
        [item] = (binned.folder(self.cfg) / "Acme").iterdir()
        for name in self.in_bin()[0]:
            (item / name).unlink()
        with self.assertNoLogs("rolecrawl", "WARNING"):
            self.look(self.later(2))

    def test_a_stop_while_the_folder_was_made_leaves_none(self) -> None:
        folder = self.role()
        self.look(OVER)
        item = binned.folder(self.cfg) / "Acme" / f"2028-01-10-090000 {binned.SENT_DRAFT}"
        item.mkdir(parents=True)
        (item / binned.UNFINISHED).touch()
        self.move_card(folder, "Interviewing")
        self.look(self.later(1))
        self.assertFalse(item.exists())

    def test_one_folder_that_cannot_be_opened_stops_no_other(self) -> None:
        folder = self.role()
        self.stopped(binned, "_move", 2)
        shut = binned.folder(self.cfg) / "Acme" / "2027-05-05-090000 Sent CV and cover letter"
        shut.mkdir()
        real = binned._is_there

        def refused(path: Path) -> bool:
            if path.parent == shut:
                raise PermissionError(13, "Permission denied", str(path))
            return real(path)

        self.move_card(folder, "Interviewing")
        with (
            mock.patch.object(binned, "_is_there", side_effect=refused),
            self.assertLogs("rolecrawl", "WARNING") as logs,
        ):
            self.look(self.later(2))
        self.assertIn("could not be looked at: Permission denied", logs.output[0])
        self.assertEqual(self.here(folder), DRAFTED)

    def test_one_that_could_be_of_either_stays_in_the_bin_and_nothing_deletes_it(self) -> None:
        folder = self.role()
        self.stopped(binned, "_move", 2)
        self.role("Not applying", archived=True, documents=False)
        renamed = folder.rename(folder.with_name("Acme Ltd"))
        self.move_card(renamed, "Interviewing")
        index = self.root / "Archive" / "Acme"
        index.rename(index.with_name("Acme (2027-03-01)"))
        for day in (2, 40, 41, 42):
            with self.assertLogs("rolecrawl", "WARNING") as logs:
                self.look(self.later(day))
            self.assertIn("a stop left what you sent in", logs.output[0])
            self.empty(self.later(day))
        self.assertEqual((len(self.here(renamed)), [len(item) for item in self.in_bin()]), (2, [2]))

    def test_the_days_count_from_the_look_that_sends_the_alert(self) -> None:
        self.role()
        self.stopped(notify, "sent_binned")
        self.alert.assert_not_called()
        for day in (45, 46, 74):
            self.look(self.later(day))
            self.empty(self.later(day))
        self.alert.assert_called_once()
        self.assertIn("They go for good after 25 March 2028.", self.alert.call_args.args[2])
        self.assertEqual(self.in_bin(), [DRAFTED])
        [item] = (binned.folder(self.cfg) / "Acme").iterdir()
        about = (item / binned.ABOUT).read_text(encoding="utf-8")
        self.assertIn("The days count from 2028-02-24, as a stop came in between.", about)
        for day in (75, 76, 77):
            self.empty(self.later(day))
        self.assertEqual(self.in_bin(), [])

    def test_a_file_that_a_sync_tool_brings_later_goes_back_too(self) -> None:
        folder = self.role()
        self.stopped(binned, "_move", 2)
        [item] = (binned.folder(self.cfg) / "Acme").iterdir()
        late = item / f"{CV}.pdf"
        late.rename(self.root / "on its way")
        self.move_card(folder, "Interviewing")
        self.look(self.later(2))
        self.assertEqual(len(self.here(folder)), 3)
        (self.root / "on its way").rename(late)
        self.look(self.later(3))
        self.assertEqual((self.here(folder), self.in_bin()), (DRAFTED, []))

    def test_while_one_of_two_roles_cannot_be_read_nothing_is_decided_for_the_other(self) -> None:
        self.cfg["apps_dir"] = self.root.parent / "Applications"
        first = self.role("Rejected")  # whose Log says so already
        second = self.role("Not applying", name="Acme (2027-03-01)", archived=True, documents=False)
        self.stopped(sent, "_say", 1)
        self.assertEqual((self.log_says(first), self.log_says(second)), (1, 0))
        away = mock.patch.object(files, "in_cloud", side_effect=lambda p: p == first / "Index.md")
        with away, self.assertLogs("rolecrawl", "WARNING"):
            self.look(self.later(2))
        self.assertEqual(self.in_bin(), [DRAFTED])
        self.look(self.later(3))
        self.assertEqual((self.log_says(first), self.log_says(second), self.in_bin()), (1, 1, [DRAFTED]))
        self.alert.assert_called_once()

    def test_nothing_is_told_or_deleted_until_every_log_says_so(self) -> None:
        self.cfg["apps_dir"] = self.root.parent / "Applications"
        first = self.role("Not applying", name="Acme (2027-03-01)", archived=True, documents=False)
        second = self.role("Rejected")
        change = vault_files.change_note

        def full(note: Path, *args: Any, **kwargs: Any) -> bool:
            if note.parent == second:
                raise OSError(28, "No space left on device")
            return change(note, *args, **kwargs)

        with mock.patch.object(vault_files, "change_note", side_effect=full), self.assertLogs("rolecrawl", "WARNING"):
            self.look_twice()
        self.alert.assert_not_called()
        self.look(self.later(2))
        self.assertEqual((self.log_says(first), self.log_says(second)), (1, 1))
        self.alert.assert_called_once()

    def test_what_cannot_be_finished_is_not_told_again_every_day(self) -> None:
        self.role()
        self.stopped(notify, "sent_binned")
        access = os.access
        with (
            mock.patch.object(
                os, "access", side_effect=lambda p, mode: binned.SENT_DRAFT not in Path(p).name and access(p, mode)
            ),
            self.assertLogs("rolecrawl", "WARNING"),
        ):
            self.look(self.later(2))
        self.alert.assert_not_called()

    def test_undoing_a_move_of_the_card_leaves_what_you_sent_in_the_bin(self) -> None:
        folder = self.role()
        self.stopped(binned, "_move", 2)
        binned.put_back_half(self.cfg, folder, binned.DRAFT, 0)
        self.assertEqual((len(self.here(folder)), [len(item) for item in self.in_bin()]), (2, [2]))

    def test_a_newer_file_in_the_place_of_one_is_not_written_over(self) -> None:
        folder = self.role()
        self.stopped(binned, "_move", 2)
        files.write_text(folder / f"{CV}.html", "newer")
        self.changed(folder / f"{CV}.html", self.later(1))
        with self.assertLogs("rolecrawl", "WARNING"):
            self.look(self.later(2))
        self.assertEqual((folder / f"{CV}.html").read_text(encoding="utf-8"), "newer")
        self.assertEqual(self.in_bin(), [[f"{CV}.html"]])

    def test_a_move_of_the_last_hour_may_be_under_way_so_it_is_left_alone(self) -> None:
        self.role()
        self.stopped(sent, "_say")
        soon = datetime(2028, 1, 11, 9, 30)
        with mock.patch.object(binned, "now", return_value=soon):
            self.assertEqual(binned.unfinished(self.cfg), [])
            sent.put_away(self.cfg)
        self.assertEqual(self.in_bin(), [DRAFTED])

    def test_a_place_outside_the_role_is_never_written_to(self) -> None:
        folder = self.role()
        self.stopped(sent, "_say")
        [item] = (binned.folder(self.cfg) / "Acme").iterdir()
        for place in ("../Other.html", str(self.root / "Other.html"), 3):
            files.write_text(
                item / binned.UNFINISHED, json.dumps({"adverts": [], "files": {f"{CV}.html": place}, "goes": True})
            )
            with self.subTest(place), self.assertRaises(binned.BinError):
                binned.take_back(item, folder)
        self.assertEqual(self.in_bin(), [DRAFTED])

    def test_a_draft_you_moved_out_of_the_bin_is_none_of_its_business(self) -> None:
        folder = self.role("Shortlisted", applied="")
        self.look(OVER)
        with mock.patch.object(binned, "now", return_value=datetime(2028, 1, 10, 15)):
            item = binned.put(self.cfg, folder, binned.DRAFT, "Why.", [folder / n for n in DRAFTED]).folder
        (item / f"{CV}.pdf").rename(folder / f"{CV}.pdf")
        self.look(self.later(1))
        self.assertEqual((self.here(folder), [len(i) for i in self.in_bin()]), ([f"{CV}.pdf"], [3]))


class TheSetting(unittest.TestCase):
    def test_left_out_it_is_0_so_an_update_takes_nothing_away(self) -> None:
        good = files.read_toml(Path(__file__).parent / "config.toml")
        self.assertEqual(settings.load({k: v for k, v in good.items() if k != "keep_sent_days"})["keep_sent_days"], 0)

    def test_a_new_setup_keeps_what_you_sent_for_a_year(self) -> None:
        self.assertEqual(questions.defaults()["keep_sent_days"], 365)

    def test_an_older_setup_is_asked_once_and_only_a_yes_sets_the_year(self) -> None:
        for said, days in ((True, 365), (False, 0)):
            with (
                self.subTest(said),
                mock.patch.object(init, "yes", return_value=said) as asked,
                mock.patch.object(ui, "say"),
            ):
                self.assertEqual(init.offer_sent_days({}, False), {"keep_sent_days": days})
                self.assertEqual(asked.call_args.args[1:], (False,))
                self.assertFalse(asked.call_args.kwargs.get("default", False))  # Enter keeps everything
                self.assertEqual(init.offer_sent_days({"keep_sent_days": days}, False), {})
                asked.assert_called_once()

    def test_with_defaults_nobody_is_there_to_say_yes(self) -> None:
        with mock.patch.object(init, "yes") as asked:
            self.assertEqual(init.offer_sent_days({}, True), {})
        asked.assert_not_called()


if __name__ == "__main__":
    unittest.main()
