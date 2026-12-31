"""Tests for bugs.py: what is said of an error that nothing foresaw, and the report that a bug leaves."""

from __future__ import annotations

import contextlib
import errno
import functools
import io
import logging
import os
import platform
import sys
import tempfile
import threading
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import (
    add,
    bugs,
    cli,
    files,
    init,
    job_boards,
    llm,
    logs,
    names,
    publish,
    research,
    review,
    run,
    saved_files,
    settings_file,
    systems,
    ui,
)

from .support import CFG, TEST_CONFIG, listing, own_state_folder, settings_that_say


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
                try:
                    said = self.stop(load)
                finally:  # or one failure would leave the settings shut, and each file after it would fail too
                    path.unlink()
                    files.write_text(self.home / "config.toml", TEST_CONFIG.read_text(encoding="utf-8"))
                self.assertIn(f"{path.name} cannot be read: Permission denied. Give the user that rolecrawl", said)
                self.assertNotIn("cannot be written to", said)
                self.assertNotIn("is a bug", said)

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
        self.enterContext(mock.patch.multiple(bugs, _kept={}, _refused={}, _logged=set()))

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

    def test_each_bug_whose_report_cannot_be_kept_has_its_traceback_in_the_log_and_only_once(self) -> None:
        full = OSError(errno.EROFS, "Read-only file system")
        with (
            mock.patch.object(files, "write_text", side_effect=full) as write,
            self.assertLogs("rolecrawl.bugs") as logs,
        ):
            for _ in range(3):
                for e in (KeyError("types"), ValueError("a")):
                    self.assertNotIn("Details:", bugs.said(raised(e)))
        errors = [line for line in logs.output if line.startswith("ERROR")]
        self.assertEqual([line.count("Traceback (most recent call last)") for line in errors], [1, 1])
        self.assertIn("KeyError: 'types'", errors[0])
        self.assertIn("ValueError: a", errors[1])
        self.assertEqual(write.call_count, 2)  # the watcher can meet the same one every two seconds

    def test_a_report_that_could_not_be_kept_is_tried_again_an_hour_later_and_then_named(self) -> None:
        with (
            mock.patch("rolecrawl.bugs.time.monotonic", return_value=100.0) as clock,
            self.assertLogs("rolecrawl.bugs") as logs,
        ):
            with mock.patch.object(files, "write_text", side_effect=OSError(errno.EROFS, "Read-only file system")):
                self.assertIsNone(bugs.log_details(raised(KeyError("types"))))
            clock.return_value += bugs.RETRY_AFTER - 1
            self.assertIsNone(bugs.log_details(raised(KeyError("types"))))
            clock.return_value += 2
            kept = bugs.log_details(raised(KeyError("types")))
        assert kept is not None
        self.assertEqual(self.reports(), [kept])
        self.assertRegex(
            logs.output[-1], rf"KeyError at line \d+ .*|outside rolecrawl\. The details are in {kept.name}\."
        )
        self.assertNotIn("Traceback", logs.output[-1])

    def test_a_folder_for_the_settings_that_refuses_the_first_ones_is_named_and_is_no_bug(self) -> None:
        home = files.user_dir()
        for number in (errno.EACCES, errno.EROFS):  # as a folder that Docker made for root, and one mounted read-only
            refused = OSError(number, "no", str(home.parent / "tmpu7n3i81k"))  # in the nearest folder there is
            with (
                self.subTest(errno.errorcode[number]),
                mock.patch.object(tempfile, "TemporaryFile", side_effect=refused),
                self.assertRaises(OSError) as raised,
            ):
                init.first_settings(home / "config.toml", True, None)
            why = bugs.no_bug(raised.exception)
            self.assertIn("cannot be written to, so rolecrawl cannot save there.", str(why))
            self.assertEqual(names.cause(why), names.NOT_WRITABLE)
        self.assertFalse((home / "config.toml").exists())

    def test_a_stop_says_itself_what_to_do_and_is_no_bug(self) -> None:
        why = names.Reason("hosts.toml has a mistake on line 1.", "Correct hosts.toml.", cause=names.YOUR_COPY)
        note = files.NotTextError(Path("Notes") / "Acme" / "Ad.md")
        for stop, said, short in (
            (SystemExit(why), why, "Correct hosts.toml."),
            (SystemExit("/home/marisol/x is shut."), "/home/marisol/x is shut.", "It stopped, and the log says why."),
            (note, note.summary, names.short(note.summary)),
        ):
            with self.subTest(said):
                told = bugs.said(raised(stop))
                self.assertEqual((told, names.short(told), names.cause(told)), (said, short, names.cause(stop)))
        self.assertEqual(self.reports(), [])

    def test_what_a_drive_gives_for_a_file_in_your_vault_is_no_bug_and_what_rolecrawl_does_wrong_there_is(self) -> None:
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        note, other = home / "Vault" / "Roles" / "Acme" / "Index.md", home / "Elsewhere" / "Index.md"
        self.enterContext(settings_that_say(home, vault=str(home / "Vault")))
        for number, path, system, drives in (
            (errno.ETIMEDOUT, note, "linux", True),
            (errno.EHOSTUNREACH, note, "linux", True),
            (errno.ENODEV, note, "linux", True),
            (errno.ETIMEDOUT, other, "linux", False),
            (errno.EMFILE, note, "linux", False),  # too many files open
            (errno.ENAMETOOLONG, note, "linux", False),
            (errno.EINVAL, note, "linux", False),
            (errno.EINVAL, note, "win32", True),  # where it stands for each error of a drive on the network
        ):
            with self.subTest(errno.errorcode[number], path=path, system=system), mock.patch("sys.platform", system):
                why = bugs.no_bug(OSError(number, "Marisol", str(path)))
                self.assertEqual(why is not None, drives)
                if why:
                    self.assertEqual(names.cause(why), names.DISK_ERROR)
                    self.assertIn(
                        f"the drive that it is on gave an error: {os.strerror(number)}. Check that drive", why
                    )
                    told = f"Acme/Index.md could not be used: {os.strerror(number)}. Check the drive that it is on."
                    self.assertEqual(names.short(why), told)
                    self.assertNotIn("Marisol", why)

    def test_a_command_whose_report_cannot_be_kept_shows_the_traceback_and_logs_its_place_alone(self) -> None:
        err = io.StringIO()
        with (
            mock.patch.object(files, "write_text", side_effect=OSError(errno.EROFS, "Read-only file system")),
            mock.patch.object(cli, "run", side_effect=KeyError("types")),
            contextlib.redirect_stderr(err),
            mock.patch.object(cli, "logs_end", return_value=False) as end,
            self.assertLogs("rolecrawl", "WARNING"),
            self.assertRaises(SystemExit),
        ):
            cli.main(["calibrate"])
        self.assertIn("KeyError: 'types'", err.getvalue())
        self.assertNotIn("types", str(end.call_args))

    def test_a_full_disk_is_no_bug_and_leaves_no_report(self) -> None:
        self.assertEqual(bugs.said(raised(OSError(errno.ENOSPC, "no room"))), files.DISK_FULL)
        self.assertEqual(self.reports(), [])


class WhereABugIsTold(unittest.TestCase):
    """A bug in a review or in research is told as one, with the file that has its traceback, and not as the AI's."""

    def setUp(self) -> None:
        self.logs = Path(self.enterContext(tempfile.TemporaryDirectory())) / "logs"
        self.enterContext(mock.patch.object(saved_files, "LOGS", self.logs))
        self.enterContext(mock.patch.multiple(bugs, _kept={}, _refused={}, _logged=set()))
        self.quiet = self.enterContext(self.assertLogs("rolecrawl", "ERROR"))
        logging.getLogger("rolecrawl").error("tried")  # as not every test here logs one

    def reviewed(self, where: str, e: Exception) -> dict[str, Any]:
        with mock.patch.object(llm, "verdict", return_value={}), mock.patch(where, side_effect=e):
            return listing() | {"verdict": review.review_one(listing(), CFG, "evidence")}

    def names_the_report(self, said: str, last: bool = True) -> None:
        [kept] = self.logs.glob(logs.CRASHES)
        self.assertIn("Something went wrong in rolecrawl itself, which is a bug.", said)
        self.assertTrue(said.endswith(f"Details: {ui.short(kept)}") if last else kept.name in said, said)
        self.assertIn("KeyError", kept.read_text(encoding="utf-8"))
        self.assertNotIn("Marisol", said)

    def test_in_a_review_it_is_told_as_one_in_the_log_the_status_note_and_the_alert(self) -> None:
        for where in ("rolecrawl.llm.verdict", "rolecrawl.review.settle_location"):
            with self.subTest(where):
                failed = [self.reviewed(where, KeyError("Marisol")) for _ in range(3)]
                run.log_without_reasons(failed[:1], closed=False)
                self.names_the_report(self.quiet.output[-1])
                why = run.none_reviewed(failed, CFG)
                self.names_the_report(why)
                self.assertNotIn("the AI", why)
                self.assertNotIn("init --only ai", why)
                self.assertEqual(names.cause(why), names.CRASHED)
                self.names_the_report(names.short(why), last=False)
                self.assertNotIn(os.sep, names.short(why))
                for kept in self.logs.iterdir():
                    kept.unlink()

    def test_the_notes_list_says_so_too_in_its_own_few_words(self) -> None:
        self.assertEqual(
            publish.review_failure(self.reviewed("rolecrawl.review.settle_location", KeyError("Marisol"))).why,
            "something in rolecrawl went wrong",
        )

    def test_in_the_review_of_an_advert_you_add_nobody_is_told_to_try_later(self) -> None:
        why = add.why_review_failed(self.reviewed("rolecrawl.review.settle_location", KeyError("Marisol")))
        self.names_the_report(why)
        self.assertTrue(why.startswith("The advert was not reviewed. "), why)
        self.assertNotIn("Try again later", why)
        self.names_the_report(names.short(why), last=False)

    def test_what_is_no_bug_in_a_review_is_named_for_what_it_is(self) -> None:
        for e, cause, said in (
            (OSError(errno.ENOSPC, "no room"), names.DISK_FULL, "The disk is full"),
            (
                saved_files.StateBusyError("Another part of rolecrawl was busy."),
                names.BUSY,
                "Another part of rolecrawl",
            ),
        ):
            with self.subTest(cause):
                failed = self.reviewed("rolecrawl.llm.verdict", e)
                why = run.none_reviewed([failed], CFG)
                self.assertIn(said, why)
                self.assertNotIn("the AI", why)
                self.assertEqual(names.cause(why), cause)
                self.assertNotIn("the AI", publish.review_failure(failed).why)
        self.assertEqual(list(self.logs.glob("*")), [])

    def test_in_the_research_of_new_roles(self) -> None:
        jobs = [listing(), listing(co="Bolt")]
        with mock.patch.object(research, "research_one", side_effect=KeyError("Marisol")):
            [said] = research.research_jobs(jobs, CFG)
        self.assertIn("The companies of these new roles were not researched: ", said)
        self.names_the_report(said)

    def test_the_log_has_one_line_for_it_with_its_kind_and_its_place(self) -> None:
        for _ in range(3):
            self.reviewed("rolecrawl.review.settle_location", KeyError("Marisol"))
        [line] = self.quiet.output[1:]
        self.assertRegex(line, r"KeyError at line \d+ of review\.py\. The details are in crash-[\d-]+\.log\.")
        self.assertNotIn("Marisol", line)

    def test_when_no_report_can_be_kept_the_log_has_the_traceback(self) -> None:
        with mock.patch.object(files, "write_text", side_effect=OSError(errno.EROFS, "Read-only file system")):
            self.reviewed("rolecrawl.review.settle_location", KeyError("types"))
        self.assertIn("KeyError: 'types'", self.quiet.output[-1])


class Companies(unittest.TestCase):
    def test_the_list_of_companies_is_read_through_the_same_loader(self) -> None:
        """So AFileThatCannotBeRead holds for it: the shipped list alone is read by itself."""
        with mock.patch.object(saved_files, "load_state", return_value=[]) as load:
            job_boards.load_companies()
        load.assert_called_once_with("companies.json", [])


if __name__ == "__main__":
    unittest.main()
