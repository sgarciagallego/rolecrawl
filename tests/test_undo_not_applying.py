"""Tests for undo.py: what becomes of the draft of a role you turn down (decision 0089)."""

from __future__ import annotations

import errno
import os
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import binned, files, layout, restore, roles, watch

from .support import CV, DRAFTED, LETTER, MINUTE, ROLE, Board

TO = "Not applying"


class TurnedDown(Board):
    def archived(self, name: str = ROLE) -> Path:
        """The Index note of a role in Archive, which has left the board."""
        self.assertFalse((self.cfg["roles_dir"] / name).exists())
        index: Path = self.root / "Archive" / name / "Index.md"
        self.assertTrue(index.exists())
        return index

    def assert_documents_stayed(self, why: str, name: str = ROLE) -> None:
        index = self.archived(name)
        self.assertEqual(self.documents(index), DRAFTED)
        self.assertEqual(self.in_bin(name), {})
        self.assertIn(why, self.log_of(index))

    def test_its_draft_goes_to_the_bin_and_the_role_to_the_archive(self) -> None:
        for was in ("Ready to apply", "Draft failed"):
            with self.subTest(was):
                name = f"{was}, Engineer"
                self.moved_back(self.role(was, name), TO)
                index = self.archived(name)
                self.assertEqual(self.documents(index), [])
                self.assertEqual(self.in_bin(name), {"CV and cover letter": DRAFTED})
                self.assertEqual(self.status(index), TO)
                self.assert_yours_is_there(index)
        self.claude.assert_not_called()
        self.alert.assert_not_called()

    def test_its_log_says_where_the_draft_is_and_its_note_no_longer_links_to_it(self) -> None:
        self.moved_back(self.role("Ready to apply"), TO)
        index = self.archived()
        self.assertRegex(
            self.log_of(index),
            r"- you moved the card to Not applying, so its CV and cover letter are in the bin, "
            r"`Job search/\.bin/Acme, Engineer - UK/\S+ CV and cover letter`\. They go for good after \d+ \w+ \d{4}\.$",
        )
        sections = roles.sections(self.note(index))[1]
        if self.EARLIER:
            self.assertNotIn(roles.DOCUMENTS, sections)
        else:
            self.assertNotIn(CV, sections[roles.DOCUMENTS])
            self.assertEqual(sections[layout.REREAD], layout.NOT_DRAFTED)
        [item] = (self.root / ".bin" / ROLE).iterdir()
        self.assertIn("You moved the card to Not applying.", (item / binned.ABOUT).read_text(encoding="utf-8"))

    def test_the_documents_in_documents_dir_go_to_the_bin_there(self) -> None:
        self.cfg["apps_dir"] = self.root.parent / "Applications"
        index = self.role("Ready to apply", documents=False)
        docs = self.cfg["apps_dir"] / ROLE
        docs.mkdir(parents=True)
        for name in DRAFTED:
            files.write_text(docs / name, name)
            self.dated(docs / name, -3600)
        self.moved_back(index, TO)
        self.archived()
        self.assertEqual(list(docs.iterdir()), [])
        [item] = (self.cfg["apps_dir"] / ".bin" / ROLE).iterdir()
        self.assertEqual(sorted(p.name for p in item.iterdir() if p.name != binned.ABOUT), DRAFTED)

    def test_a_file_of_your_own_goes_with_the_role(self) -> None:
        index = self.role("Ready to apply")
        (index.parent / "Portfolio.pdf").write_bytes(b"yours")
        self.moved_back(index, TO)
        self.assertEqual((self.archived().parent / "Portfolio.pdf").read_bytes(), b"yours")

    def test_a_role_without_a_draft_is_archived_and_its_log_says_nothing(self) -> None:
        index = self.role("Shortlisted", documents=False)
        before = self.note(index)
        self.moved_back(index, TO)
        self.assertEqual(self.note(self.archived()), before)
        self.assertEqual(self.in_bin(), {})

    def test_a_restored_role_comes_back_without_its_draft_which_is_still_in_the_bin(self) -> None:
        self.moved_back(self.role("Ready to apply"), TO)
        self.archived()
        index = restore.restore(self.cfg, ROLE) / "Index.md"
        self.wait(MINUTE + 10)
        self.assertEqual(self.status(index), "Shortlisted")
        self.assertEqual(self.documents(index), [])
        self.assertEqual(self.in_bin(), {"CV and cover letter": DRAFTED})

    # ---------- what stays ----------

    def test_what_you_may_have_sent_stays(self) -> None:
        index = self.role("Applied")
        self.wait(6)
        self.drag(index, "Ready to apply")
        self.moved_back(index, TO)
        self.assert_documents_stayed("The employer may have its CV and cover letter, so they stay")

    def test_so_do_the_documents_of_a_role_with_a_date_in_applied(self) -> None:
        self.moved_back(self.role("Ready to apply", applied="2026-12-01"), TO)
        self.assert_documents_stayed("The employer may have its CV and cover letter, so they stay")

    def test_and_of_one_that_goes_straight_from_applied(self) -> None:
        self.moved_back(self.role("Applied"), TO)
        self.assertEqual(self.documents(self.archived()), DRAFTED)
        self.assertEqual(self.in_bin(), {})

    def test_a_move_that_may_not_be_yours_keeps_them_and_the_log_says_to_delete_them(self) -> None:
        index = self.role("Ready to apply")
        self.moved_back(index, TO, lambda t: t.replace("Maps save lives", "Written on a phone that was behind"))
        self.assert_documents_stayed("rolecrawl was not certain that you moved it")
        log = self.log_of(self.archived())
        self.assertIn("Delete them yourself when you no longer need them.", log)
        self.assertNotIn("move the card to", log)  # it has no card any more

    def test_a_move_while_nobody_watched_keeps_them(self) -> None:
        index = self.role("Ready to apply")
        self.wait(6)
        watch.beat(False, self.now)
        self.now += 3600
        self.drag(index, TO)
        self.now += 3600
        self.watcher = self.start()
        self.wait(MINUTE + 10)
        self.assert_documents_stayed("while rolecrawl was not watching")

    def test_a_page_changed_after_the_move_keeps_them(self) -> None:
        index = self.role("Ready to apply")
        self.wait(6)
        self.drag(index, TO)
        self.wait(20)
        self.dated(index.parent / f"{LETTER}.html", 0)
        self.wait(MINUTE)
        self.assert_documents_stayed(f"`{LETTER}.html` changed after you moved the card to Not applying")

    def test_a_slip_dragged_back_within_the_minute_loses_nothing(self) -> None:
        index = self.role("Ready to apply")
        self.wait(6)
        self.drag(index, TO)
        self.wait(MINUTE - 10)
        self.drag(index, "Ready to apply")
        self.wait(MINUTE * 2)
        self.assert_nothing_went(index)

    def test_a_role_that_is_in_the_archive_already_is_left_alone(self) -> None:
        index = self.role("Ready to apply")
        index = roles.archive(self.cfg, index.parent) / "Index.md"
        self.wait(MINUTE * 2)
        self.assertEqual(self.documents(index), DRAFTED)
        self.assertEqual(self.in_bin(), {})

    # ---------- when something is in the way ----------

    def test_a_bin_that_cannot_be_used_holds_up_no_role(self) -> None:
        with mock.patch.object(binned, "put", side_effect=binned.BinError("The disk is full.")):
            self.moved_back(self.role("Ready to apply"), TO)
        self.assert_documents_stayed("could not be moved to the bin. The disk is full. Delete them yourself")
        self.assertNotIn("keeps trying", self.log_of(self.archived()))

    def test_a_folder_that_is_held_as_well_is_said_once_and_both_are_tried_again(self) -> None:
        index = self.role("Ready to apply")
        with (
            mock.patch.object(binned, "put", side_effect=binned.BinError("It is open in another program.")),
            mock.patch.object(roles, "move", side_effect=roles.BusyError("held")),
        ):
            self.moved_back(index, TO)
        self.assertEqual(self.log_of(index).count("could not be moved to the bin"), 1)
        self.wait(6)  # let go
        self.assertEqual(self.documents(self.archived()), [])
        self.assertEqual(self.in_bin(), {"CV and cover letter": DRAFTED})

    def test_documents_that_cannot_be_read_hold_up_no_role_either(self) -> None:
        self.cfg["apps_dir"] = self.root.parent / "Applications"
        index = self.role("Ready to apply", documents=False)
        docs = self.cfg["apps_dir"] / ROLE
        docs.mkdir(parents=True)
        files.write_text(docs / DRAFTED[0], "a CV")
        listed = Path.iterdir

        def refused(path: Path) -> Any:
            if path == docs:
                raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(path))
            return listed(path)

        self.wait(6)
        self.drag(index, TO)
        with mock.patch.object(Path, "iterdir", refused):
            self.wait(MINUTE + 10)
        log = self.log_of(self.archived())
        self.assertIn("could not be read: Permission denied. Delete them yourself when you no longer need them.", log)
        self.assertNotIn(str(docs), log)
        self.assertTrue((docs / DRAFTED[0]).exists())
        self.alert.assert_not_called()

    def test_a_card_moved_on_while_its_files_move_stays_on_the_board(self) -> None:
        index, put = self.role("Ready to apply"), binned.put

        def dragged(*args: Any, **more: Any) -> binned.Item:
            item = put(*args, **more)
            self.drag(index, "Shortlisted")
            return item

        with mock.patch.object(binned, "put", side_effect=dragged):
            self.moved_back(index, TO)
        self.assertEqual(self.status(index), "Shortlisted")
        self.assertIn("are in the bin", self.log_of(index))

    def test_a_file_that_is_held_open_makes_no_folder_in_the_bin_at_each_look(self) -> None:
        index, replace = self.role("Ready to apply"), files.replace

        def held(src: Path, dst: Path) -> None:
            if Path(src).suffix == ".pdf":
                raise PermissionError(errno.EACCES, "held", str(src))
            replace(src, dst)

        with (
            mock.patch.object(files, "held_here", return_value=True),
            mock.patch.object(files, "replace", side_effect=held),
            mock.patch.object(roles, "move", side_effect=roles.BusyError("held")),
            mock.patch.object(binned, "_new_folder", wraps=binned._new_folder) as made,
        ):
            self.moved_back(index, TO)
            self.wait(MINUTE)
        made.assert_not_called()
        self.assertEqual(self.documents(index), DRAFTED)
        self.assertEqual(self.log_of(index).count("could not be moved to the bin"), 1)

    def test_a_note_that_cannot_say_where_they_went_keeps_them(self) -> None:
        index = self.role("Ready to apply")
        application = index.parent / "Application.md"
        application.write_bytes(application.read_bytes() + b"\ncaf\xe9\n")
        self.moved_back(index, TO)
        self.assertEqual(self.documents(self.archived()), DRAFTED)
        self.assertEqual(self.in_bin(), {})

    def test_a_note_that_cannot_be_written_keeps_them_too(self) -> None:
        index = self.role("Ready to apply")
        writable = os.access
        with mock.patch.object(os, "access", lambda p, mode: Path(p).name != "Application.md" and writable(p, mode)):
            self.moved_back(index, TO)
        self.assertEqual(self.documents(self.archived()), DRAFTED)
        self.assertEqual(self.in_bin(), {})

    def killed_between_two_files(self, name: str) -> Path:
        """A role whose card was moved to Not applying, with two of its files in the bin and two where they were."""
        index = self.role("Ready to apply", name)
        self.wait(6)
        watch.beat(False, self.now)
        self.drag(index, TO)
        move, moved = binned._move, list[Path]()

        def killed(src: Path, dst: Path) -> None:
            if len(moved) == 2:
                raise KeyboardInterrupt
            moved.append(src)
            move(src, dst)

        with (
            mock.patch.object(binned, "_move", side_effect=killed),
            mock.patch.object(binned, "_put_back", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.wait(MINUTE + 10)
        self.assertEqual(len(self.documents(index)), 2)
        watch.beat(False, self.now)
        return index

    def test_a_card_moved_on_after_such_a_kill_has_its_whole_draft_again(self) -> None:
        for to in ("Ready to apply", "Applied"):
            with self.subTest(to):
                index = self.killed_between_two_files(f"Killed, then {to}")
                self.now += 10
                self.watcher = self.start()
                self.wait(20)
                self.drag(index, to)
                self.wait(MINUTE + 10)
                self.assertEqual(self.documents(index), DRAFTED)
                self.assertEqual(self.in_bin(index.parent.name), {})

    def test_a_watcher_killed_between_two_files_leaves_no_half_a_draft_in_the_bin(self) -> None:
        for later, there in ((10, []), (3600, DRAFTED)):
            with self.subTest(later):
                name = f"Killed, {later} seconds"
                self.killed_between_two_files(name)
                self.now += later
                self.watcher = self.start()
                self.wait(MINUTE + 10)
                self.assertEqual(self.documents(self.archived(name)), there)
                self.assertEqual(self.in_bin(name), {} if there else {"CV and cover letter": DRAFTED})


class TurnedDownInTheEarlierLayout(TurnedDown):
    """The same for a role from before decision 0067, which nobody has moved to the new format."""

    EARLIER = True


if __name__ == "__main__":
    unittest.main()
