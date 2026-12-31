"""Tests for roles.py: a folder whose name is not UTF-8 is left alone by all of rolecrawl, and you are told to rename it."""

from __future__ import annotations

import contextlib
import io
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import (
    add,
    binned,
    changes,
    draft,
    files,
    headings,
    layout,
    liveness,
    names,
    publish,
    reformat,
    rename,
    research,
    roles,
    run,
    sent,
    settings_file,
    status,
    ui,
    watch,
    why,
)

from .support import DRAFTED, LINK, ZED, Board, needs_names_not_in_utf8

SHOWN = "Caf\\udce9, Chef"  # how you are given the name, with the odd letter as an escape


def all_in(folder: Path) -> dict[str, bytes]:
    """Every file in a folder and those in it, with what it holds."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class AFolderThatIsLeftAlone(Board):
    """A good role beside one that no note can link to. Each kind of work does all of the good one, and none of it."""

    def setUp(self) -> None:
        needs_names_not_in_utf8(self)
        super().setUp()

    def beside_a_good_one(self, column: str, edit: Callable[[Path], None] = lambda _: None, applied: str = "") -> Path:
        """Both roles in this column, with `edit` done to each folder. The good one is `self.good`."""
        self.good = self.role(column, applied=applied)
        odd = self.role_not_in_utf8(column, applied=applied)
        for index in (self.good, odd):
            edit(index.parent)
        self.odd, self.was = odd, all_in(odd.parent)
        return odd

    def assert_left_alone(self) -> None:
        self.assertEqual(all_in(self.odd.parent), self.was)
        self.claude.assert_not_called()

    def test_a_run_goes_on_to_its_end_and_lists_the_documents_of_every_other_role(self) -> None:
        def with_a_file_of_yours(folder: Path) -> None:
            files.write_text(folder / "Portfolio.pdf", "yours")

        self.beside_a_good_one("Shortlisted", with_a_file_of_yours)
        stats: dict[str, Any] = {"gated": 0, "reviewed": 0, "failed": [], "health": {}, "unresearched": []}
        with (
            mock.patch.object(run, "write_run_note"),
            mock.patch.object(run, "nothing_through", return_value=""),
            mock.patch.object(run, "remember_set_aside"),
            mock.patch.object(run, "prune"),
            mock.patch.object(run, "notify"),
            mock.patch.object(run, "write_status") as last,
        ):
            run.report_run(self.cfg, stats, [], [], [], 0.0)
        last.assert_called_once()
        self.assertIn("Portfolio.pdf", self.note(self.good))
        self.assert_left_alone()

    def test_no_run_changes_its_properties(self) -> None:
        self.beside_a_good_one("Shortlisted")
        jobs = [{"src": "ashby", "url": link, "text": "one"} for link in (ZED, LINK)]
        fps: dict[str, dict[str, str]] = {}
        changes.mark_tracked(self.cfg, jobs, fps)
        self.assertEqual(
            changes.mark_tracked(self.cfg, [j | {"text": "two"} for j in jobs], fps), [self.good.parent.name]
        )
        self.assert_left_alone()

    def test_it_still_counts_as_tracked(self) -> None:
        odd = self.beside_a_good_one("Shortlisted")
        self.assertIn(ZED, publish.known_roles(self.cfg))
        self.assertEqual(publish.tracked_as(self.cfg, {"url": ZED, "co": "Zed", "title": "Chef"}), odd)
        self.assertEqual(add.with_link(self.cfg, {ZED}), odd)
        self.assertTrue(any(role.n for role in why.in_tracker(self.cfg, why.Asked(ZED))))

    def test_the_job_board_it_is_on_is_read_as_that_of_any_other_role(self) -> None:
        def on_a_job_board(folder: Path) -> None:
            index = folder / "Index.md"
            files.write_text(index, files.note_text(index).replace(ZED, "https://zed.teamtailor.com/jobs/3681317-chef"))

        self.beside_a_good_one("Shortlisted", on_a_job_board)
        self.assertEqual(liveness.tracked_boards(self.cfg), [{"ats": "teamtailor", "slug": "zed"}])
        self.assert_left_alone()

    def told(self, *words: str) -> str:
        """What `why` prints of what you ask about, on one line."""
        out = io.StringIO()
        with (
            mock.patch.object(settings_file, "config", return_value=self.cfg),
            mock.patch("sys.argv", ["rolecrawl why", *words]),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            why.main()
        return " ".join(out.getvalue().split())

    def test_why_shows_its_odd_letter_as_an_escape_and_says_to_rename_the_folder(self) -> None:
        self.beside_a_good_one("Shortlisted")
        for asked in (ZED, "Acme"):  # its company, which the good one has too
            with self.subTest(asked):
                said = self.told(asked)
                self.assertIn(f"{SHOWN}: on your board, at Shortlisted", said)
                self.assertIn(f"Its note: {ui.short(self.root)}", said)
                self.assertIn(f"{SHOWN}{os.sep}Index.md", said)
                self.assertIn("Rename the folder in Roles/", said)
        self.assertNotIn("Rename", self.told(LINK))
        self.assert_left_alone()

    def test_why_gives_no_command_that_finds_nothing_for_one_in_the_archive(self) -> None:
        self.beside_a_good_one("Shortlisted")
        home = roles.archive_dir(self.cfg)
        home.mkdir(exist_ok=True)
        self.odd = self.odd.parent.rename(home / self.odd.parent.name) / self.odd.name
        said = self.told(ZED)
        self.assertIn(f"{SHOWN}: in your archive", said)
        self.assertIn(f"{SHOWN}{os.sep}Index.md", said)
        self.assertIn("rename its folder in Archive/", said)
        self.assertIn(f"{files.program()} restore <its new name>", said)
        self.assertNotIn("restore Caf", said.replace('"', ""))
        self.assert_left_alone()

    def test_why_says_so_too_when_its_note_cannot_be_read(self) -> None:
        def damaged(folder: Path) -> None:
            (folder / "Index.md").write_bytes(b"\xe9")

        self.beside_a_good_one("Shortlisted", damaged)
        said = self.told("Caf")
        self.assertIn(f"{SHOWN}: in your tracker", said)
        self.assertIn(f"{SHOWN}{os.sep}Index.md", said)
        self.assertIn("Rename the folder in Roles/", said)
        home = roles.archive_dir(self.cfg)
        home.mkdir(exist_ok=True)
        self.odd.parent.rename(home / self.odd.parent.name)
        said = self.told("Caf")
        self.assertIn(f"{SHOWN}: in your archive", said)
        self.assertIn("rename its folder in Archive/", said)

    def test_a_card_with_its_link_says_what_to_do_and_adds_no_second_role(self) -> None:
        self.beside_a_good_one("Shortlisted")
        stub = self.cfg["roles_dir"] / "A card.md"
        for archived in (False, True):
            with self.subTest(archived=archived):
                if archived:
                    home = roles.archive_dir(self.cfg)
                    home.mkdir(exist_ok=True)
                    self.odd = self.odd.parent.rename(home / self.odd.parent.name) / self.odd.name
                files.write_text(stub, f'---\nadvert: "{ZED}"\nstatus: "Adding"\n---\n')
                ended = watch.add_card(self.cfg, stub, watch.Card(ZED, "", "", False, added_as="Zed, Chef"))
                self.assertEqual(ended.ended, watch.ADD_FAILED)
                self.assertIn("ename that folder", files.note_text(stub))
                self.assertIn(self.odd.parent.parent.name + "/", files.note_text(stub))
                self.assertEqual(len(roles.index_notes(self.cfg, archived=True, every=True)), 2)
                self.assert_left_alone()

    def test_research_and_a_draft_stop_before_anything_is_paid_for_and_say_what_to_do(self) -> None:
        self.beside_a_good_one("Shortlisted")
        for module, command in ((research, lambda: research.deep("Chef")), (draft, draft.main)):
            with (
                self.subTest(module.__name__),
                mock.patch.object(roles, "stop_without_vault"),
                mock.patch.object(module, "config", return_value=self.cfg),
                mock.patch("sys.argv", ["draft", "Chef"]),
                self.assertRaises(SystemExit) as stop,
            ):
                command()
            self.assertIn(SHOWN, str(stop.exception))
            self.assertIn("Rename the folder", str(stop.exception))
        self.assert_left_alone()

    def test_no_step_of_init_takes_it_up(self) -> None:
        def from_before(folder: Path) -> None:
            for name in DRAFTED:
                old = folder / binned.OLD / "2026-11-01-101500"
                old.mkdir(parents=True, exist_ok=True)
                files.write_text(old / name, "an earlier draft")
            index = folder / "Index.md"
            files.write_text(index, files.note_text(index).replace("Shortlisted", "Generate"))  # its name until 5.0.0

        self.beside_a_good_one("Shortlisted", from_before)
        with mock.patch.object(layout, "fixed", return_value=False):
            self.assertEqual(reformat.waiting(self.cfg)[0], [self.good.parent])
        self.assertEqual(rename.pending(self.cfg), [self.good])
        self.assertEqual({old.parent.parent for old in binned.old_drafts(self.cfg)}, {self.good.parent})
        self.assertEqual({note.parent for note in headings.notes(self.cfg)}, {self.good.parent})
        self.assert_left_alone()

    def test_what_you_sent_stays_there_and_goes_to_the_bin_for_every_other_role(self) -> None:
        self.cfg["keep_sent_days"] = 30
        self.beside_a_good_one("Rejected", applied="2025-01-02")
        self.now += 400 * 86400
        with self.assertNoLogs("rolecrawl", "WARNING"):
            for _ in range(3):
                self.now += 86400
                sent.put_away(self.cfg)
        self.assertEqual(self.documents(self.good), [])
        self.assert_left_alone()

    def test_status_says_what_to_do_and_the_note_can_be_written(self) -> None:
        self.beside_a_good_one(names.DRAFT_FAILED)
        problems = status.card_problems(status.board(self.cfg))
        [odd] = [p for p in problems if SHOWN in p.what]
        self.assertIn("Rename", odd.fix)
        self.assertFalse(any("udce9" in p.what for p in problems if p.label == names.DRAFT_FAILED))
        status.write_watcher_status(self.cfg, "2026-12-28 10:00", [])
        self.assertIn(SHOWN.replace("\\", "\\\\"), files.note_text(status.status_file(self.cfg)))  # as Markdown has it
        self.assert_left_alone()

    def test_the_folder_is_taken_up_once_it_has_another_name(self) -> None:
        odd = self.beside_a_good_one("Shortlisted")
        self.assertEqual(roles.index_notes(self.cfg), [self.good])
        self.assertEqual(roles.left_alone(self.cfg), [odd.parent.name])
        new = odd.parent.rename(odd.parent.with_name("Café, Chef")) / odd.name
        self.assertEqual(roles.index_notes(self.cfg), [self.good, new])
        self.assertEqual(roles.left_alone(self.cfg), [])

    def test_the_watcher_looks_as_well_as_ever_and_its_looks_do_not_vouch_for_that_card(self) -> None:
        # It can go to Applied and back while it is left alone, so the next watcher keeps its draft (last_look)
        odd = self.beside_a_good_one("Ready to apply")
        self.assertTrue(self.watcher.look())
        self.assertFalse(self.watcher.read_all)
        odd.parent.rename(odd.parent.with_name("Café, Chef"))
        self.assertTrue(self.watcher.look())
        self.assertTrue(self.watcher.read_all)
