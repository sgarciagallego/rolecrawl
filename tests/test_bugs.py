"""Tests for bugs.py: what is said of an error that nothing foresaw, and the report that a bug leaves."""

from __future__ import annotations

import contextlib
import errno
import functools
import io
import os
import platform
import sys
import tempfile
import threading
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from rolecrawl import bugs, cli, files, job_boards, logs, names, saved_files, settings_file, systems

from .support import TEST_CONFIG, own_state_folder


def raised(e: BaseException) -> BaseException:
    """The same error with a traceback, as an except has it."""
    try:
        raise e
    except BaseException as caught:  # noqa: BLE001 - any error a test makes
        return caught


@unittest.skipIf(sys.platform == "win32" or os.geteuid() == 0, "a file's permissions stop neither Windows nor root")
class AFileThatCannotBeRead(unittest.TestCase):
    """A file that this system does not let rolecrawl read is named, and never its folder as one it cannot write to."""

    def setUp(self) -> None:
        self.state = own_state_folder(self)
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        files.write_text(self.home / "config.toml", TEST_CONFIG.read_text(encoding="utf-8"))
        env = {"ROLECRAWL_CONFIG": str(self.home / "config.toml"), "ROLECRAWL_HOME": str(self.home), "NO_COLOR": "1"}
        self.enterContext(mock.patch.dict(os.environ, env))

    def stop(self, read: Callable[[], object]) -> str:
        """What a command says on the screen when this is all that it does."""
        err = io.StringIO()
        with (
            mock.patch.object(cli, "run", side_effect=lambda *_: read()),
            contextlib.redirect_stderr(err),
            self.assertRaises(SystemExit) as stop,
        ):
            cli.main(["calibrate"])
        self.assertEqual(stop.exception.code, 1)
        return " ".join(err.getvalue().split())

    def shut(self, path: Path) -> Path:
        if not path.exists():
            files.make_dir(path.parent)
            files.write_text(path, "{}")
        path.chmod(0)
        self.addCleanup(self.open_again, path)
        return path

    def open_again(self, path: Path) -> None:
        with contextlib.suppress(FileNotFoundError):
            path.chmod(0o700)

    def test_every_loader_names_its_file(self) -> None:
        shut = self.home / "advert.txt"
        loaders: dict[Path, Callable[[], object]] = {
            self.home / "config.toml": settings_file.config,
            self.home / "data" / "places.toml": lambda: files.reference("places"),
            self.home / "prompts" / "review.md": lambda: files.prompt_file("review"),
            self.home / "templates" / "Evidence.md": lambda: files.read_text(files.find("templates/Evidence.md")),
            self.home / "Evidence.md": lambda: files.own_text(self.home / "Evidence.md"),
            self.home / "Index.md": lambda: files.read_note(self.home / "Index.md"),
            self.home / "reviews.json": lambda: saved_files.read_reviews(self.home / "reviews.json"),
            shut: shut.read_bytes,
        }
        for name in sorted(saved_files.SHARED_STATE | saved_files.FETCHED_AGAIN | {"status.json", "watch.json"}):
            loaders[self.state / name] = functools.partial(saved_files.load_state, name, {})
        for path, load in loaders.items():
            with self.subTest(path.name):
                self.shut(path)
                said = self.stop(load)
                self.assertIn(f"{path.name} cannot be read: Permission denied. Give the user that rolecrawl", said)
                self.assertNotIn("cannot be written to", said)
                self.assertNotIn("bug", said)
                path.unlink()
                files.write_text(self.home / "config.toml", TEST_CONFIG.read_text(encoding="utf-8"))

    def test_a_command_that_reads_the_settings_first_names_them_too(self) -> None:
        self.shut(self.home / "config.toml")
        for command in (["status"], ["run"], ["calibrate"], ["doctor"], ["watch", "--once"]):
            with self.subTest(command[0]):
                err = io.StringIO()
                with contextlib.redirect_stderr(err), contextlib.redirect_stdout(err), self.assertRaises(SystemExit):
                    cli.main(command)
                said = " ".join(err.getvalue().split())
                self.assertIn("config.toml cannot be read: Permission denied.", said)
                self.assertNotIn("cannot be written to", said)

    def test_a_shut_folder_above_it_is_named_as_one_that_cannot_be_opened(self) -> None:
        folder = self.home / "own"
        files.make_dir(folder)
        files.write_text(folder / "config.toml", TEST_CONFIG.read_text(encoding="utf-8"))
        self.shut(folder)
        with mock.patch.dict(os.environ, {"ROLECRAWL_CONFIG": str(folder / "config.toml")}):
            said = self.stop(settings_file.config)
        self.assertIn("own cannot be opened: Permission denied. Give the user that rolecrawl runs as access to", said)
        self.assertNotIn("There are no settings", said)

    def test_a_saved_file_in_a_shut_folder_never_passes_for_one_that_is_not_there(self) -> None:
        saved_files.save_state("seen.json", ["https://example.com/1"])
        self.shut(self.state)
        self.assertIn("cannot be opened: Permission denied", self.stop(lambda: saved_files.load_state("seen.json", [])))

    def test_the_key_file_is_said_to_be_shut_and_not_to_be_in_another_encoding(self) -> None:
        key = self.shut(self.home / "env")
        [said] = files.load_env()
        self.assertIn(f"{key.name} cannot be read: Permission denied, so no key or token was taken from it", said)
        self.assertNotIn("UTF-8", said)

    def test_an_alert_has_its_name_and_no_folder(self) -> None:
        why = bugs.no_bug(PermissionError(errno.EACCES, "no", str(self.shut(self.home / "seen.json"))))
        self.assertEqual(names.short(why), "seen.json cannot be read: Permission denied.")
        self.assertEqual(names.cause(why), names.NOT_READABLE)


class ABug(unittest.TestCase):
    """A bug is told as one, and the file that the message names has its traceback."""

    def setUp(self) -> None:
        self.logs = Path(self.enterContext(tempfile.TemporaryDirectory())) / "logs"
        self.enterContext(mock.patch.object(saved_files, "LOGS", self.logs))
        self.enterContext(mock.patch.object(bugs, "_kept", {}))

    def reports(self) -> list[Path]:
        return sorted(self.logs.glob(logs.CRASHES))

    def test_the_message_names_the_file_and_the_file_has_the_traceback(self) -> None:
        why = bugs.said(raised(KeyError("types")))
        [kept] = self.reports()
        self.assertIn("a bug", why)
        self.assertTrue(why.endswith(kept.name), why)
        self.assertIn("KeyError: 'types'", kept.read_text(encoding="utf-8"))
        self.assertNotIn("types", why)
        self.assertEqual(names.cause(why), names.CRASHED)

    def test_an_alert_names_the_report_and_no_folder(self) -> None:
        why = names.short(bugs.said(raised(KeyError("types"))))
        self.assertIn(self.reports()[0].name, why)
        self.assertNotIn(str(self.logs), why)
        self.assertNotIn(os.sep, why)

    def test_the_report_has_the_names_of_the_options_the_system_and_the_version_of_python(self) -> None:
        with mock.patch.object(logs, "_now", None):
            logs.begin("run", ["--from", "/home/marisol/adverts.json", "-n"], ready=lambda: False)
            heading = bugs.keep({"": raised(KeyError("types"))}).read_text(encoding="utf-8").split("\n")[0]  # type: ignore[union-attr]
        self.assertIn(" run with --from, --dry-run. ", heading)
        self.assertNotIn("marisol", heading)
        for part in (f"rolecrawl {files.version()}", f"Python {platform.python_version()}", systems.described()):
            self.assertIn(part, heading)

    def test_one_that_comes_for_every_advert_has_one_report(self) -> None:
        def one(name: str) -> str:
            try:
                raise KeyError(name)
            except KeyError as e:
                return bugs.said(e)

        whys: list[str] = []
        threads = [threading.Thread(target=lambda n=n: whys.append(one(f"job {n}"))) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(whys), 8)
        self.assertEqual(len(set(whys)), 1)
        self.assertEqual(len(self.reports()), 1)

    def test_two_at_different_places_in_one_second_have_a_report_each(self) -> None:
        self.assertNotEqual(bugs.report(raised(KeyError("a"))), bugs.report(raised(ValueError("b"))))
        self.assertEqual(len(self.reports()), 2)
        for kept in self.reports():
            self.assertRegex(kept.name, logs.CRASH_DAY)  # so that it is deleted in its time

    def test_a_report_that_was_deleted_is_written_again(self) -> None:
        e = raised(KeyError("a"))
        first = bugs.report(e)
        assert first is not None
        first.unlink()
        second = bugs.report(e)
        self.assertTrue(second is not None and second.exists())

    def test_one_that_cannot_be_kept_is_still_told_as_a_bug(self) -> None:
        with mock.patch.object(files, "write_text", side_effect=OSError(errno.EROFS, "Read-only file system")):
            with self.assertLogs("rolecrawl.bugs", "WARNING") as logged:
                why = bugs.said(raised(KeyError("types")))
            with self.assertLogs("rolecrawl.bugs", "WARNING"):
                err = io.StringIO()
                with (
                    mock.patch.object(cli, "run", side_effect=KeyError("types")),
                    contextlib.redirect_stderr(err),
                    self.assertRaises(SystemExit),
                ):
                    cli.main(["status"])
        self.assertIn("a bug", why)
        self.assertNotIn("details", why)
        self.assertIn("Read-only file system", logged.output[0])
        self.assertIn("KeyError: 'types'", err.getvalue())  # the only place that has it
        self.assertIn("Please report it at", err.getvalue())

    def test_a_full_disk_is_no_bug_and_leaves_no_report(self) -> None:
        self.assertEqual(bugs.said(raised(OSError(errno.ENOSPC, "no room"))), files.DISK_FULL)
        self.assertEqual(self.reports(), [])


class Companies(unittest.TestCase):
    def test_the_list_of_companies_is_read_through_the_same_loader(self) -> None:
        """So AFileThatCannotBeRead holds for it: the shipped list alone is read by itself."""
        with mock.patch.object(saved_files, "load_state", return_value=[]) as load:
            job_boards.load_companies()
        load.assert_called_once_with("companies.json", [])


if __name__ == "__main__":
    unittest.main()
