"""Tests for restore.py: bringing an archived role back, with its status changed only from what it was."""

from __future__ import annotations

import contextlib
import errno
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import bugs, cards, cli, draft, files, restore, roles, ui, unfinished_notes, vault_files

from .support import CFG, TEST_CONFIG, drive_that_goes, held_files, named_not_in_utf8, own_state_folder, vault_hashes


class Restore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / "Roles").mkdir()
        self.cfg = CFG | {"roles_dir": root / "Roles"}
        self.folder = root / "Archive" / "Acme"
        self.folder.mkdir(parents=True)
        (self.folder / "Index.md").write_text('---\ncompany: "Acme"\nstatus: "Not applying"\n---\n', encoding="utf-8")

    def test_a_restored_role_changes_status_only_from_the_one_it_had(self) -> None:
        with mock.patch.object(draft, "set_status", wraps=draft.set_status) as set_status:
            back = restore.restore(self.cfg, "acme")
        set_status.assert_called_once_with(self.folder / "Index.md", "Shortlisted", only_from="Not applying")
        self.assertIn('status: "Shortlisted"', (back / "Index.md").read_text(encoding="utf-8"))

    def test_a_role_that_changed_as_it_was_restored_stays_in_the_archive(self) -> None:
        with mock.patch.object(draft, "set_status", return_value=False), self.assertRaises(SystemExit):
            restore.restore(self.cfg, "acme")
        self.assertTrue(self.folder.exists())

    def test_a_role_already_on_the_board_stops_a_restore_and_neither_is_changed(self) -> None:
        on_board = self.cfg["roles_dir"] / "Acme"
        on_board.mkdir()
        (on_board / "Index.md").write_text('---\nstatus: "Applied"\n---\n', encoding="utf-8")
        before = vault_hashes(self.folder.parent.parent)
        with self.assertRaises(SystemExit) as stop:
            restore.restore(self.cfg, "acme")
        self.assertIn("already has Acme, so the archived one cannot be restored over it.", str(stop.exception))
        self.assertIn("Rename or remove one of the two folders, then restore again.", str(stop.exception))
        self.assertEqual(vault_hashes(self.folder.parent.parent), before)

    def test_a_folder_whose_name_is_not_utf8_is_to_be_renamed_first_and_nothing_is_written(self) -> None:
        odd = named_not_in_utf8(self, self.folder)
        before = vault_hashes(odd.parent.parent)
        with mock.patch.object(cards, "restored") as told, self.assertRaises(SystemExit) as stop:
            restore.restore(self.cfg, "chef")
        said = str(stop.exception)
        self.assertIn(r"Caf\udce9, Chef cannot be restored", said)
        self.assertIn("Rename the folder in Archive/", said)
        self.assertNotIn("Roles/", said)
        self.assertEqual(vault_hashes(odd.parent.parent), before)
        told.assert_not_called()
        odd.rename(odd.with_name("Café, Chef"))
        self.assertTrue(restore.restore(self.cfg, "chef").is_dir())

    def test_a_role_held_open_by_another_program_stays_archived_as_it_was(self) -> None:
        index = self.folder / "Index.md"
        with held_files(None), self.assertRaises(SystemExit) as stop:
            restore.restore(self.cfg, "acme")
        self.assertIn("Acme could not be moved back: a file in it is open in another program.", str(stop.exception))
        self.assertIn("restore again", str(stop.exception))
        self.assertIn('status: "Not applying"', index.read_text(encoding="utf-8"))  # the status it had, put back
        self.assertEqual(list((self.folder.parent.parent / "Roles").iterdir()), [])

    def test_off_windows_a_refused_restore_names_the_folders_to_look_at(self) -> None:
        with held_files(None, windows=False), self.assertRaises(SystemExit) as stop:
            restore.restore(self.cfg, "acme")
        self.assertIn(f"Acme could not be moved from {ui.short(self.folder.parent)} to ", str(stop.exception))
        self.assertIn(f"Then run {files.program()} restore again.", str(stop.exception))
        self.assertIn('status: "Not applying"', (self.folder / "Index.md").read_text(encoding="utf-8"))

    def test_a_role_held_for_a_moment_is_restored_once_it_is_let_go(self) -> None:
        with held_files(3):
            back = restore.restore(self.cfg, "acme")
        self.assertIn('status: "Shortlisted"', (back / "Index.md").read_text(encoding="utf-8"))
        self.assertFalse(self.folder.exists())

    def test_a_mistake_in_your_list_of_market_pay_does_not_stop_the_command(self) -> None:
        root = Path(self.tmp.name)
        (root / "data").mkdir()
        files.write_text(root / "data" / "market-pay.toml", "pages = [")
        settings = TEST_CONFIG.read_text(encoding="utf-8").replace('"~/Notes"', files.toml_value(str(root.parent)))
        files.write_text(root / "config.toml", settings.replace('"Job Search"', files.toml_value(root.name)))
        yours = {"ROLECRAWL_HOME": str(root), "ROLECRAWL_CONFIG": str(root / "config.toml")}
        done = subprocess.run(  # in a process of its own, as a list is read when its module is loaded
            [sys.executable, "-c", "from rolecrawl import cli; cli.main()", "restore", "acme"],
            env=os.environ | yours | {"XDG_STATE_HOME": str(root / "state"), "PYTHONPATH": str(files.SHIPPED.parent)},
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((root / "Roles" / "Acme" / "Index.md").exists())


class AStopAtTheMove(unittest.TestCase):
    """The status is changed before the folder moves, so a role that stays in Archive has to get its own back."""

    NOTE = '---\ncompany: "Acme"\nstatus: "Rejected"\napplied: 2026-03-02\nmine: a, b\n---\n## My notes\nAsk Sam.\n'

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "Roles").mkdir()
        self.cfg = CFG | {"vault": str(self.root), "tracker_dir": self.root, "roles_dir": self.root / "Roles"}
        self.index = self.root / "Archive" / "Acme" / "Index.md"
        self.on_board = self.root / "Roles" / "Acme" / "Index.md"
        self.index.parent.mkdir(parents=True)
        files.write_text(self.index, self.NOTE)

    def stop(self, move: Any, expected: type[BaseException] = SystemExit) -> tuple[BaseException, str]:
        """What a restore stopped with, and what it said before that, with `move` in the place of roles.move."""
        err = io.StringIO()
        with (
            mock.patch.object(roles, "move", side_effect=move),
            contextlib.redirect_stderr(err),
            self.assertRaises(expected) as stop,
        ):
            restore.restore(self.cfg, "acme")
        return stop.exception, " ".join(err.getvalue().split())

    def command(self, move: Any) -> tuple[object, str]:
        """The exit code of the command, and what it says, with `move` in the place of roles.move."""
        err, settings, code = io.StringIO(), self.root / "config.toml", None
        vault, tracker = files.toml_value(str(self.root.parent)), files.toml_value(self.root.name)
        files.write_text(settings, f"vault = {vault}\ntracker_folder = {tracker}\n")
        with (
            mock.patch.dict(os.environ, {"ROLECRAWL_CONFIG": str(settings)}),
            mock.patch.object(restore, "config", return_value=self.cfg),
            mock.patch.object(roles, "move", side_effect=move),
            mock.patch.object(bugs, "report", return_value=Path("crash.log")),
            contextlib.redirect_stderr(err),
        ):
            try:
                cli.main(["restore", "acme"])
            except SystemExit as e:
                code = e.code
        return code, " ".join(err.getvalue().split())

    def refused(self, code: int) -> OSError:
        """The error of a rename, which names the folder in Archive whichever of the two folders is at fault."""
        return OSError(code, os.strerror(code), str(self.index.parent), None, str(self.on_board.parent))

    def test_a_role_that_is_still_archived_is_as_it_was_whatever_stopped_the_move(self) -> None:
        for e, expected in (
            (self.refused(errno.EACCES), SystemExit),
            (self.refused(errno.EXDEV), SystemExit),
            (self.refused(errno.EIO), OSError),
            (self.refused(errno.ENOSPC), OSError),
            (roles.BusyError("Acme"), SystemExit),
            (KeyboardInterrupt(), KeyboardInterrupt),
            (RuntimeError("a fault in rolecrawl"), RuntimeError),
        ):
            with self.subTest(repr(e)):
                files.write_text(self.index, self.NOTE)
                _, said = self.stop(e, expected)
                self.assertEqual(self.index.read_text(encoding="utf-8"), self.NOTE)
                self.assertEqual(said, "")
                self.assertFalse(self.on_board.parent.exists())

    def test_ctrl_c_between_the_status_and_the_move_puts_the_status_back(self) -> None:
        real, calls = draft.set_status, []

        def then_ctrl_c(*args: Any, **kwargs: Any) -> bool:
            calls.append(args)
            done = real(*args, **kwargs)
            if len(calls) == 1:
                raise KeyboardInterrupt
            return done

        with mock.patch.object(draft, "set_status", then_ctrl_c):
            self.stop(None, KeyboardInterrupt)
        self.assertEqual(self.index.read_text(encoding="utf-8"), self.NOTE)

    def test_a_role_that_had_moved_when_the_stop_came_stays_shortlisted_on_the_board(self) -> None:
        def then_ctrl_c(folder: Path, target: Path) -> None:
            folder.rename(target)
            raise KeyboardInterrupt

        _, said = self.stop(then_ctrl_c, KeyboardInterrupt)
        self.assertIn('status: "Shortlisted"', self.on_board.read_text(encoding="utf-8"))
        self.assertFalse(self.index.parent.exists())
        self.assertEqual(said, "")

    def test_a_move_that_a_network_drive_made_and_then_refused_is_a_restore_that_worked(self) -> None:
        def then_refused(folder: Path, target: Path) -> None:
            folder.rename(target)
            raise self.refused(errno.ENOENT)

        with mock.patch.object(roles, "move", then_refused):
            self.assertEqual(restore.restore(self.cfg, "acme"), self.on_board.parent)
        self.assertIn('status: "Shortlisted"', self.on_board.read_text(encoding="utf-8"))

    def test_a_status_that_cannot_be_put_back_is_named_and_the_first_error_is_still_the_one_raised(self) -> None:
        for e, expected, heard in (
            (KeyboardInterrupt(), KeyboardInterrupt, ""),
            (self.refused(errno.EIO), OSError, os.strerror(errno.EIO)),
            (self.refused(errno.EACCES), SystemExit, os.strerror(errno.EACCES)),
            (roles.BusyError("Acme"), SystemExit, "a file in it is open in another program"),
        ):
            with self.subTest(repr(e)):
                files.write_text(self.index, self.NOTE)
                full = OSError(errno.ENOSPC, "No space left on device", str(self.index))
                write = mock.Mock(side_effect=[mock.DEFAULT, full], wraps=vault_files.write_note)
                with mock.patch.object(vault_files, "write_note", write):
                    raised, said = self.stop(e, expected)
                self.assertIn('status: "Shortlisted"', self.index.read_text(encoding="utf-8"))
                self.assertIn(heard, str(raised))
                self.assertIn("could not be put back (No space left on device)", said)
                self.assertIn('Set it to "Rejected" yourself', said)
                self.assertIn(ui.short(self.index), said)

    def first_write_cut(self, leaves: str, stop: BaseException, **put_back: Any) -> str:
        """What a restore says whose first write leaves this much of the note and raises `stop`, which it ends with."""
        write = files.write_text
        write(self.index, self.NOTE)

        def cut(path: Path, *args: Any, **flush: Any) -> None:
            if path != self.index:
                return write(path, *args, **flush)
            path.write_bytes(leaves.encode())
            raise stop

        with (
            mock.patch.object(files, "write_text", side_effect=cut),
            mock.patch.object(files, "put_back", **put_back),
        ):
            raised, said = self.stop(None, type(stop))
        self.assertIs(raised, stop)
        return said

    def test_a_first_write_that_was_cut_off_names_the_status_that_the_next_command_writes_over(self) -> None:
        state, written = own_state_folder(self), self.NOTE.replace("Rejected", "Shortlisted")
        for stop in (OSError(errno.ENOSPC, "No space left on device"), KeyboardInterrupt()):
            for before in ("---", "status", "listed", "applied"):
                with self.subTest(before, stop=type(stop).__name__):
                    with self.assertLogs("rolecrawl", "ERROR"):
                        said = self.first_write_cut(written[: written.index(before)], stop, return_value=False)
                    self.assert_says_how_to_finish(said)
                    [copy] = (state / vault_files.WRITING).iterdir()
                    unfinished_notes._finish(copy, self.root)
                    self.assertEqual(self.index.read_text(encoding="utf-8"), written)

    def assert_says_how_to_finish(self, said: str) -> None:
        """What you type in a note that is cut short keeps rolecrawl from making it whole, so that comes first."""
        self.assertIn(f"cut short, so run {files.program()} restore again before you edit it", said)
        self.assertIn('set its status to "Rejected" yourself', said)
        self.assertIn(ui.short(self.index), said)

    def test_a_status_whose_write_back_was_cut_off_says_to_finish_the_note_first(self) -> None:
        own_state_folder(self)
        write, full = files.write_text, OSError(errno.ENOSPC, "No space left on device")

        def cut(path: Path, text: str, **flush: Any) -> None:
            if path != self.index or "Shortlisted" in text:
                return write(path, text, **flush)
            path.write_bytes(text[:20].encode())
            raise full

        with (
            mock.patch.object(files, "write_text", side_effect=cut),
            mock.patch.object(files, "put_back", return_value=False),
            self.assertLogs("rolecrawl", "ERROR"),
        ):
            _, said = self.stop(self.refused(errno.EACCES))
        self.assertIn("could not be put back (No space left on device)", said)
        self.assert_says_how_to_finish(said)

    def test_the_command_that_a_cut_note_is_to_be_finished_with_makes_it_whole_and_restores_the_role(self) -> None:
        own_state_folder(self)
        with self.assertLogs("rolecrawl", "ERROR"):
            self.first_write_cut("---\ncomp", KeyboardInterrupt(), return_value=False)
        exit_code, said = self.command(roles.move)
        self.assertIsNone(exit_code, said)
        self.assertIn("Restored Acme", said)
        self.assertEqual(self.on_board.read_text(encoding="utf-8"), self.NOTE.replace("Rejected", "Shortlisted"))

    def test_an_index_that_is_cut_short_already_stops_a_restore_before_anything_changes(self) -> None:
        state = own_state_folder(self)
        for leaves in ("", "---\ncomp", self.NOTE[: self.NOTE.index("applied")]):
            with self.subTest(leaves):
                shutil.rmtree(state / vault_files.WRITING, ignore_errors=True)
                with self.assertLogs("rolecrawl", "ERROR"):
                    self.first_write_cut(leaves, KeyboardInterrupt(), return_value=False)
                before = vault_hashes(self.root) | vault_hashes(state)
                raised, said = self.stop(None, OSError)
                self.assertIn("has to be finished first", str(raised))
                self.assertEqual(said, "")
                self.assertEqual(vault_hashes(self.root) | vault_hashes(state), before)

    def test_a_first_write_that_failed_and_was_undone_leaves_nothing_to_say(self) -> None:
        for stop in (OSError(errno.ENOSPC, "No space left on device"), KeyboardInterrupt()):
            with self.subTest(type(stop).__name__):
                self.assertEqual(self.first_write_cut("", stop, wraps=files.put_back), "")
                self.assertEqual(self.index.read_text(encoding="utf-8"), self.NOTE)

    def test_a_status_goes_back_as_it_was_written_beside_what_you_type_meanwhile(self) -> None:
        for lines in (
            "status: Rejected # after the call",
            'status: "Rejected"  # after the call',
            "status: 'Rejected'",
            "status: Rejected",
            "status:\n  - Rejected",
            "status:\n  - Rejected\n  # after the call",
        ):
            for typed in ("", "\nA line you type meanwhile.\n"):
                with self.subTest(lines, typed=typed):
                    note = self.NOTE.replace('status: "Rejected"', lines)
                    files.write_text(self.index, note)

                    def as_you_type(*_: Path, typed: str = typed) -> None:
                        with self.index.open("a", encoding="utf-8") as f:
                            f.write(typed)
                        raise self.refused(errno.EACCES)

                    _, said = self.stop(as_you_type)
                    self.assertEqual(self.index.read_text(encoding="utf-8"), note + typed)
                    self.assertEqual(said, "")

    def test_a_status_to_set_by_hand_is_named_without_the_comment_beside_it(self) -> None:
        for line in ("status: Rejected # after the call", 'status: "Rejected" # after the call'):
            with self.subTest(line):
                files.write_text(self.index, self.NOTE.replace('status: "Rejected"', line))
                write = mock.Mock(side_effect=[mock.DEFAULT, self.refused(errno.EIO)], wraps=vault_files.write_note)
                with mock.patch.object(vault_files, "write_note", write):
                    _, said = self.stop(self.refused(errno.EACCES))
                self.assertIn('Set it to "Rejected" yourself', said)

    def test_a_drive_that_drops_out_during_the_move_ends_with_what_to_do_and_names_the_status(self) -> None:
        for code in (errno.ESTALE, errno.ENOTCONN, errno.ENODEV):
            with self.subTest(errno.errorcode[code]), drive_that_goes(self.root, code) as go:
                files.write_text(self.index, self.NOTE)

                def gone(*_: Path, code: int = code, go: Any = go) -> None:
                    go()
                    raise self.refused(code)

                exit_code, said = self.command(gone)
                self.assertEqual(exit_code, 1, said)
                self.assertIn("Acme could not be moved from", said)
                self.assertTrue(said.endswith(f"Then run {files.program()} restore again."), said)
                self.assertIn(f'could not be put back ({os.strerror(code)}). Set it to "Rejected" yourself', said)
                self.assertNotIn("a bug", said)

    def test_a_drive_that_drops_out_between_two_looks_at_the_folders_is_never_a_restore_that_worked(self) -> None:
        for code in (errno.ESTALE, errno.ENOENT):  # the second is what Windows can say for a drive that has gone
            for looks in range(6):
                with self.subTest(errno.errorcode[code], looks=looks), drive_that_goes(self.root, code) as go:
                    files.write_text(self.index, self.NOTE)

                    def made_by_a_sync_tool(_: Path, target: Path, looks: int = looks, go: Any = go) -> None:
                        target.mkdir()
                        go(looks)
                        raise self.refused(errno.ESTALE)

                    self.stop(made_by_a_sync_tool)
                self.on_board.parent.rmdir()

    def test_a_status_you_changed_in_the_archived_note_meanwhile_is_never_written_over(self) -> None:
        yours = self.NOTE.replace("Rejected", "Interviewing")

        def as_you_type(*_: Path) -> None:
            files.write_text(self.index, yours)
            raise self.refused(errno.EACCES)

        _, said = self.stop(as_you_type)
        self.assertEqual(self.index.read_text(encoding="utf-8"), yours)
        self.assertEqual(said, "")

    def test_a_folder_that_a_sync_tool_makes_meanwhile_stops_as_one_that_was_there(self) -> None:
        move = roles.move

        def synced_first(folder: Path, target: Path) -> None:
            target.mkdir()
            files.write_text(target / "Ad.md", "From another device")
            move(folder, target)

        meanwhile, _ = self.stop(synced_first)
        self.assertEqual(self.index.read_text(encoding="utf-8"), self.NOTE)
        self.assertEqual([p.name for p in self.on_board.parent.iterdir()], ["Ad.md"])
        before, _ = self.stop(None)
        self.assertEqual(str(meanwhile), str(before))
        self.assertIn("already has Acme, so the archived one cannot be restored over it.", str(meanwhile))

    def test_the_command_says_what_to_do_about_a_refused_move_and_never_calls_it_a_bug(self) -> None:
        yours = "Acme could not be moved from"
        for e, code, what in (
            (self.refused(errno.EACCES), 1, yours),
            (self.refused(errno.EROFS), 1, yours),
            (self.refused(errno.EXDEV), 1, yours),
            (self.refused(errno.ENOENT), 1, yours),
            (self.refused(errno.EINVAL), 1, yours),
            (self.refused(errno.ENOSPC), 1, "The disk is full, so this stopped. Free some space, then run it again."),
            (self.refused(errno.EIO), 1, "Check that disk or drive, then run it again."),
            (self.refused(errno.EBUSY), 1, "Wait a moment, then run it again."),
            (KeyboardInterrupt(), 130, "Stopped."),
        ):
            with self.subTest(repr(e)):
                exit_code, said = self.command(e)
                self.assertEqual(exit_code, code, said)
                self.assertIn(what, said)
                self.assertNotIn("a bug", said)


class TheCommand(unittest.TestCase):
    def test_restore_says_what_it_did_on_stderr_and_prints_nothing_on_stdout(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(restore, "config", return_value=CFG),
            mock.patch.object(restore, "restore", return_value=Path("Roles/Acme, Engineer")),
            mock.patch("sys.argv", ["restore", "Acme"]),
            mock.patch.dict(os.environ, {"NO_COLOR": "1"}),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            restore.main()
        self.assertEqual(out.getvalue(), "")
        self.assertIn("Restored Acme, Engineer", err.getvalue())
