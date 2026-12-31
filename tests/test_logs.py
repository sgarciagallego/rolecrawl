"""Tests for logs.py: how a log is cut and what a stop halfway leaves, and what each command writes of itself."""

from __future__ import annotations

import contextlib
import itertools
import os
import re
import subprocess
import sys
import threading
import time
import unittest
from collections.abc import Callable, Iterator
from datetime import date, timedelta
from io import FileIO
from pathlib import Path
from typing import IO
from unittest import mock

from rolecrawl import files, last_failures, log_lines, logs, saved_files

from .support import own_state_folder

SRC = Path(__file__).resolve().parent.parent / "src"
TODAY = date(2026, 12, 30)
OLD, KEPT = "2026-11-29", "2026-11-30"  # the last day that is removed on TODAY, and the first that stays


def entry(day: str, text: str, *more: str) -> str:
    return "\n    ".join([f"{day} 18:00:03+00:00 INFO rolecrawl.run: {text}", *more]) + "\n"


class ALog(unittest.TestCase):
    """A state folder of its own, on a day when what is older than 30 days may go."""

    def setUp(self) -> None:
        self.enterContext(mock.patch.object(saved_files, "LOGS", own_state_folder(self) / "logs"))
        saved_files.LOGS.mkdir()
        self.log = saved_files.LOGS / "pipeline.log"
        self.copy = logs.beside(self.log)
        self.days = 30
        self.enterContext(mock.patch.object(logs, "today", lambda: TODAY))
        self.enterContext(mock.patch.object(logs, "days_kept", lambda: self.days))
        self.enterContext(mock.patch.dict(logs._cut_on, {}, clear=True))
        last_failures.keep_since(TODAY - timedelta(days=400))

    def cut(self) -> str:
        logs._cut_on.clear()  # as a program that starts later has it
        logs.cut(self.log)
        return self.text()

    def text(self) -> str:
        return self.log.read_text(encoding="utf-8")

    def write(self, *entries: str) -> None:
        self.log.write_text("".join(entries), encoding="utf-8", newline="")


class WhatIsRemoved(ALog):
    def test_what_is_older_than_the_setting_goes_and_the_rest_stays_as_it_was(self) -> None:
        stays = (
            entry(KEPT, "stays", "with a second line", "2020-01-01 10:00:00 in what it quotes"),
            entry("2026-12-30", "new"),
        )
        self.write(entry(OLD, "goes", "and so does its second line"), *stays)
        self.assertEqual(self.cut(), "".join(stays))
        self.assertEqual(sorted(p.name for p in saved_files.LOGS.iterdir()), ["pipeline.log"])

    def test_a_line_of_an_earlier_version_goes_by_its_date_and_one_without_a_date_by_the_entry_it_follows(self) -> None:
        before = f"✗ no date\n{OLD} 18:00:03 INFO rolecrawl.run: goes\n✗ said by a stop\n"
        stays = f"{KEPT} 18:00:03 ERROR rolecrawl.run: stays\n✗ said by another\n"
        self.write(before, stays)
        self.assertEqual(self.cut(), stays)

    def test_a_log_with_no_date_in_it_is_left_alone(self) -> None:
        self.write("✗ no date\n✗ nor here\n")
        self.assertEqual(self.cut(), "✗ no date\n✗ nor here\n")

    def test_an_old_entry_after_newer_ones_goes_too_as_a_clock_can_be_set_back(self) -> None:
        self.write(entry("2031-01-01", "a clock that was wrong"), entry(OLD, "goes"), entry(KEPT, "stays"))
        self.assertEqual(self.cut(), entry("2031-01-01", "a clock that was wrong") + entry(KEPT, "stays"))

    def test_bytes_that_are_no_text_stay_as_they_are(self) -> None:
        stays = f"{KEPT} 18:00:03 INFO rolecrawl.run: Caf".encode() + b"\xe9\r\n"
        self.log.write_bytes(entry(OLD, "goes").encode() + stays)
        logs.cut(self.log)
        self.assertEqual(self.log.read_bytes(), stays)

    def test_0_keeps_everything_and_so_do_settings_that_cannot_be_read(self) -> None:
        for days in (0, None):
            with self.subTest(days):
                self.days = days  # type: ignore[assignment]  # as logs.days_kept gives it for a mistake
                self.write(entry("2001-01-01", "very old"))
                self.assertEqual(self.cut(), entry("2001-01-01", "very old"))

    def test_more_days_than_there_are_keeps_everything(self) -> None:
        self.days = 10**9
        self.write(entry("2001-01-01", "very old"))
        self.assertEqual(self.cut(), entry("2001-01-01", "very old"))

    def test_nothing_goes_in_the_first_30_days_after_the_update(self) -> None:
        saved_files.saved(last_failures.FILE).unlink()
        self.write(entry("2001-01-01", "very old"), entry("2026-12-30", "new"))
        for days, goes in ((0, False), (29, False), (30, True)):
            with self.subTest(days), mock.patch.object(logs, "today", lambda days=days: TODAY + timedelta(days=days)):
                self.assertEqual("very old" not in self.cut(), goes)

    def test_a_date_of_the_update_that_a_wrong_clock_saved_is_put_right(self) -> None:
        last_failures.keep_since(TODAY + timedelta(days=3000))
        self.assertEqual(last_failures.since(TODAY), TODAY)

    def test_a_log_is_looked_at_once_a_day(self) -> None:
        logs.cut(self.log)
        self.write(entry(OLD, "written since"))
        logs.cut(self.log)
        self.assertIn("written since", self.text())
        with mock.patch.object(logs, "today", lambda: TODAY + timedelta(days=1)):
            logs.cut(self.log)
        self.assertEqual(self.text(), "")

    def test_only_the_log_that_is_opened_is_cut(self) -> None:
        other = saved_files.LOGS / "watch.log"
        other.write_text(entry(OLD, "another log"), encoding="utf-8")
        self.write(entry(OLD, "goes"))
        self.cut()
        self.assertEqual(other.read_text(encoding="utf-8"), entry(OLD, "another log"))

    def test_while_the_state_is_busy_it_waits_for_the_next_time(self) -> None:
        self.write(entry(OLD, "goes"), entry(KEPT, "stays"))
        held = subprocess.Popen(
            [sys.executable, "-c", HOLDS_THE_LOCK], env=child_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE
        )
        assert held.stdin and held.stdout
        try:
            next_line(held, held.stdout)
            with mock.patch.object(time, "sleep", side_effect=AssertionError("it waits for the state")):
                self.assertIn("goes", self.cut())
        finally:
            held.communicate(timeout=60)
        logs.cut(self.log)  # the same program again: it was not counted as done
        self.assertEqual(self.text(), entry(KEPT, "stays"))


def next_line(program: subprocess.Popen[bytes], out: IO[bytes], within: float = 60) -> bytes:
    """The next line that a program writes. One that ended, or that wrote none in time, fails the test and says so."""
    over = threading.Timer(within, program.kill)
    over.start()
    try:
        said = out.readline()
    finally:
        over.cancel()
    if not said:
        raise AssertionError(f"it wrote no line in {within} seconds, or ended before. Exit code {program.wait(within)}")
    return said


def child_env() -> dict[str, str]:
    """For a program that uses the same state folder as this test."""
    return os.environ | {"PYTHONPATH": str(SRC), "STATE_OF_THE_TEST": str(saved_files.STATE)}


CHILD = """
import os, sys
from datetime import date
from pathlib import Path
from rolecrawl import last_failures, log_lines, logs, saved_files
saved_files.STATE = Path(os.environ["STATE_OF_THE_TEST"]); saved_files.LOGS = saved_files.STATE / "logs"
logs.today = lambda: date(2026, 12, 30)
logs.days_kept = lambda: 30
log = saved_files.LOGS / "pipeline.log"
"""
HOLDS_THE_LOCK = CHILD + "with saved_files.locked():\n    print('held', flush=True)\n    sys.stdin.read()\n"
CUTS = CHILD + "sys.stdin.read()\nlogs.cut(log)\n"
WRITES = (
    CHILD
    + """
import threading
done = threading.Event()
threading.Thread(target=lambda: (sys.stdin.read(), done.set())).start()
out = log_lines.appending(log)  # as LogFile and a log's own stdout have it
print("open", flush=True)
n = 0
while not done.is_set():
    out.write(f"2026-12-30 18:00:03+00:00 INFO rolecrawl.run: line {n}\\n".encode())
    n += 1
out.write(b"2026-12-30 18:00:03+00:00 INFO rolecrawl.run: the last\\n")
"""
)
# What a program does that the watcher starts: it writes to the handle that it was given, and to no file of its own.
WRITES_TO_STDOUT = (
    CHILD
    + """
logs.begin("run", [], lambda: True)
print("ready", file=sys.__stderr__, flush=True)
for word in sys.stdin:
    print("a line of", word.strip(), flush=True)
"""
)


if sys.platform == "win32":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    def write_from(place: int, said: bytes, f: FileIO) -> None:
        """A write by a program that last was here in the file, past the C library: that one goes to the end first."""
        kernel, handle = ctypes.WinDLL("kernel32"), wintypes.HANDLE(msvcrt.get_osfhandle(f.fileno()))
        kernel.SetFilePointerEx(handle, ctypes.c_longlong(place), None, 0)
        kernel.WriteFile(handle, said, len(said), ctypes.byref(wintypes.DWORD()), None)

else:

    def write_from(place: int, said: bytes, f: FileIO) -> None:
        """A write by a program that last was here in the file."""
        os.lseek(f.fileno(), place, os.SEEK_SET)
        os.write(f.fileno(), said)


class Stopped(BaseException):
    """What a kill is to the code: nothing after it is done, and no handler of an Exception sees it."""


class AStopHalfway(ALog):
    """At each step of a cut, a kill leaves everything that was to be kept, and the next cut ends the work."""

    def setUp(self) -> None:
        super().setUp()
        self.stays = [entry(KEPT, f"stays {n}", "more of it", "Traceback") for n in range(3)]
        self.write(entry(OLD, "goes"), *self.stays)

    def killed_in(self, target: object, name: str, first: Callable[..., object] | None = None) -> None:
        """Cut the log, and be killed where `name` would be called, after `first` when that is given."""

        def stop(*args: object, **known: object) -> None:
            if first:
                first(*args, **known)
            raise Stopped

        logs._cut_on.clear()
        with mock.patch.object(target, name, stop), contextlib.suppress(Stopped):
            logs.cut(self.log)
            self.fail(f"{name} was never reached")

    def assert_whole(self, *since: str) -> None:
        self.assertEqual(
            sorted(logs.entries(self.cut().encode())), sorted(logs.entries("".join([*self.stays, *since]).encode()))
        )
        self.assertEqual(sorted(p.name for p in saved_files.LOGS.iterdir()), ["pipeline.log"])

    def test_before_the_part_to_keep_is_saved(self) -> None:
        self.killed_in(files, "replace")
        self.assertIn("goes", self.text())
        self.assert_whole()

    def test_once_it_is_saved_and_before_the_log_is_emptied(self) -> None:
        self.killed_in(files, "replace", first=os.replace)
        self.assertTrue(self.copy.exists())
        self.assertIn("goes", self.text())
        new = entry("2026-12-30", "written since the stop")
        with self.log.open("a", encoding="utf-8", newline="") as f:
            f.write(new)
        self.assert_whole(new)

    def test_once_the_log_is_emptied(self) -> None:
        self.killed_in(logs, "fill")
        self.assertEqual(self.text(), "")
        self.assert_whole()

    def test_with_what_another_program_wrote_after_that(self) -> None:
        self.killed_in(logs, "fill")
        new = entry("2026-12-30", "written since the stop")
        self.write(new)
        self.assert_whole(new)

    def test_while_the_log_is_filled(self) -> None:
        for part in (0, 1, len(self.stays[0]) - 1, len(self.stays[0]), len(self.stays[0]) + 40):
            with self.subTest(part):
                self.write(entry(OLD, "goes"), *self.stays)

                def some(log: Path, _data: bytes, part: int = part) -> None:
                    with log.open("ab") as f:
                        f.write("".join(self.stays).encode()[:part])

                self.killed_in(logs, "fill", first=some)
                whole = self.cut()
                for stays in self.stays:
                    self.assertEqual(whole.count(stays), 1, whole)
                self.assertFalse(self.copy.exists())

    def test_before_the_saved_part_is_removed(self) -> None:
        self.killed_in(Path, "unlink")
        self.assertTrue(self.copy.exists())
        self.assert_whole()

    def test_a_second_stop_while_the_first_is_mended_loses_nothing_either(self) -> None:
        self.killed_in(logs, "fill")
        self.killed_in(logs, "fill")
        self.assertEqual(self.text(), "")
        self.assert_whole()

    def test_what_was_left_is_put_back_though_the_settings_cannot_be_read_now(self) -> None:
        self.killed_in(logs, "fill")
        self.days = None  # type: ignore[assignment]  # as in WhatIsRemoved
        self.assertEqual(self.cut(), "".join(self.stays))

    def test_a_full_disk_leaves_the_log_as_it_was(self) -> None:
        before = self.text()
        with mock.patch.object(files, "to_disk", side_effect=OSError(28, "No space left on device")):
            self.assertEqual(self.cut(), before)
        self.assertEqual(sorted(p.name for p in saved_files.LOGS.iterdir()), ["pipeline.log"])
        self.assert_whole()

    def test_a_disk_that_fills_up_once_the_log_is_emptied_loses_no_line_written_since(self) -> None:
        save, news = logs._save_beside, [entry("2026-12-30", f"written since {n}") for n in range(2)]
        left = list(news)

        def another_writes(log: Path, stays: bytes) -> None:
            save(log, stays)
            if left:
                with log.open("a", encoding="utf-8", newline="") as f:
                    f.write(left.pop(0))

        for target, name in ((logs, "fill"), (log_lines, "appending")):
            with self.subTest(name):
                self.write(entry(OLD, "goes"), *self.stays)
                left[:] = news
                logs._cut_on.clear()
                with (
                    mock.patch.object(logs, "_save_beside", another_writes),
                    mock.patch.object(target, name, side_effect=OSError(28, "No space left on device")),
                ):
                    logs.cut(self.log)
                self.assertEqual(self.text(), "")
                self.assert_whole(*news)

    def test_a_line_that_is_half_written_as_the_log_is_read_is_kept_whole(self) -> None:
        news, real = entry("2026-12-30", "in two halves"), logs.read_on
        for half in range(3):  # as the whole log is read, as what came since is, and just before it is emptied
            reads = itertools.count()

            def half_then_the_rest(f: FileIO, reads: Iterator[int] = reads, half: int = half) -> bytes:
                now = next(reads)
                if now in (half, half + 1):
                    with self.log.open("a", encoding="utf-8", newline="") as out:
                        out.write(news[:20] if now == half else news[20:])
                return real(f)

            with self.subTest(half=half):
                self.write(entry(OLD, "goes"), *self.stays)
                logs._cut_on.clear()
                with mock.patch.object(logs, "read_on", half_then_the_rest):
                    logs.cut(self.log)
                self.assert_whole(news)

    def test_a_line_that_is_half_written_as_the_log_is_filled_again_leaves_no_empty_line(self) -> None:
        news, real, looks = entry("2026-12-30", "in two halves"), logs.whole_lines, itertools.count()

        def half_then_the_rest(log: Path) -> bool:
            if (now := next(looks)) < 2:
                with log.open("a", encoding="utf-8", newline="") as out:
                    out.write(news[20:] if now else news[:20])
            return real(log)

        self.write(entry(OLD, "goes"), *self.stays)
        with mock.patch.object(logs, "whole_lines", half_then_the_rest):
            self.assertEqual(self.cut(), news + "".join(self.stays))

    def test_an_entry_after_a_line_that_nobody_ended_starts_on_a_new_line(self) -> None:
        torn = entry(KEPT, "the power went").rstrip("\n")
        with mock.patch.object(time, "sleep") as slept:
            for before, waits in ((torn, logs.LOOKS), (f"{torn}\n", 0), ("", 0)):
                with self.subTest(before=before):
                    self.write(before)
                    slept.reset_mock()
                    self.assertTrue(logs.add(self.log, "the next"))
                    first, *more = self.text().removeprefix(torn).lstrip("\n").splitlines()
                    self.assertTrue(first.endswith(" INFO rolecrawl: the next"), first)
                    self.assertEqual((more, slept.call_count), ([], waits))
                    self.assertEqual(self.text().count("\n"), 2 if before else 1)

    def test_a_line_that_nobody_ends_does_not_hold_the_cut_up(self) -> None:
        self.write(entry(OLD, "goes"), *self.stays, "2026-12-30 18:00:03+00:00 INFO rolecrawl.run: the power went")
        read, reads, clock = logs.read_on, itertools.count(1), itertools.count(0, logs.HALF_A_LINE / 4)

        def one_more(f: FileIO) -> bytes:
            self.assertLess(next(reads), 50, "it waits for the rest of the line without an end")
            return read(f)

        with (
            mock.patch.object(logs, "read_on", one_more),
            mock.patch.object(time, "monotonic", side_effect=lambda: next(clock)),
        ):
            self.cut()
        self.assertTrue(self.text().endswith("the power went"))
        self.assertNotIn("goes", self.text())

    def test_a_program_that_never_stops_writing_does_not_hold_the_cut_up(self) -> None:
        save, count = logs._save_beside, iter(range(1000))

        def another_writes(log: Path, stays: bytes) -> None:
            save(log, stays)
            with log.open("a", encoding="utf-8", newline="") as f:
                f.write(entry("2026-12-30", f"written since {next(count)}"))

        with mock.patch.object(logs, "_save_beside", another_writes):
            self.cut()
        written = next(count)
        self.assertLess(written, 20)
        self.assert_whole(*(entry("2026-12-30", f"written since {n}") for n in range(written)))

    def test_a_program_that_is_really_killed_leaves_it_whole_too(self) -> None:
        dies = CHILD + "logs.fill = lambda *_: os._exit(9)\nlogs.cut(log)\n"
        ended = subprocess.run([sys.executable, "-c", dies], env=child_env(), check=False, timeout=60)
        self.assertEqual((ended.returncode, self.text()), (9, ""))
        self.assert_whole()


class TheEndOfALog(ALog):
    """A log is written at its end in one step. In two, a cut between them leaves a gap, and another's line is written over."""

    def test_a_write_goes_to_the_end_wherever_its_program_last_was(self) -> None:
        for before, place in ((b"by another\n", 0), (b"by another\n", 5), (b"", 500), (b"after a cut\n", 500)):
            with self.subTest(before=before, place=place):
                self.log.write_bytes(before)
                with log_lines.appending(self.log) as f:
                    write_from(place, b"one\n", f)
                    write_from(place, b"two\n", f)
                self.assertEqual(self.log.read_bytes(), before + b"one\ntwo\n")

    def test_no_module_opens_a_log_for_appending_in_another_way(self) -> None:
        way = re.compile(r"""\.open\((?:mode=)?["']a|\bopen\([^)]*, ["']a[b+]*["']|logging\.FileHandler\(|O_APPEND""")
        found = [
            f"{path.name}: {line.strip()}"
            for path in (SRC / "rolecrawl").glob("*.py")
            for line in path.read_text(encoding="utf-8").splitlines()
            if way.search(line)
        ]
        ours = [line for line in found if line.startswith("log_lines.py: ")]
        self.assertIn('log_lines.py: return log.open("ab", buffering=0)', ours)
        # Another file that is added to: the key file, which nobody cuts
        elsewhere = [line for line in found if line not in ours]
        self.assertEqual([line.partition(":")[0] for line in elsewhere], ["files.py"])
        self.assertIn("0o600", elsewhere[0])


def end(program: subprocess.Popen[bytes]) -> None:
    """Leave nothing of a program behind, whatever became of its test."""
    program.kill()  # nothing, when it has ended
    program.wait(60)
    for pipe in (program.stdin, program.stdout, program.stderr):
        with contextlib.suppress(OSError):
            if pipe:
                pipe.close()


class TwoPrograms(ALog):
    def start(self, code: str, *args: str, **known: object) -> subprocess.Popen[bytes]:
        env = child_env() | {logs.CUT: "pipeline.log"}  # as the program that starts a run says it
        program: subprocess.Popen[bytes] = subprocess.Popen([sys.executable, "-c", code, *args], env=env, **known)  # type: ignore[call-overload]  # its many forms
        self.addCleanup(end, program)
        return program

    def test_that_cut_one_log_at_once_lose_nothing(self) -> None:
        stays = [entry(KEPT, f"stays {n}") for n in range(2000)]
        for _ in range(5):
            self.write(*(entry(OLD, f"goes {n}") for n in range(2000)), *stays)
            both = [self.start(CUTS, stdin=subprocess.PIPE) for _ in range(2)]
            for one in both:  # each waits for its stdin to close, so that both begin together
                assert one.stdin
                one.stdin.close()
            self.assertEqual([one.wait(60) for one in both], [0, 0])
            self.assertEqual(self.cut(), "".join(stays))

    def test_a_line_that_another_program_writes_meanwhile_is_never_torn_and_leaves_no_empty_bytes(self) -> None:
        self.write(*(entry(OLD, f"goes {n}") for n in range(3000)), *(entry(KEPT, f"stays {n}") for n in range(3000)))
        writer = self.start(WRITES, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        assert writer.stdin and writer.stdout
        next_line(writer, writer.stdout)
        self.assertNotIn("goes", self.cut())
        writer.stdin.close()
        self.assertEqual(writer.wait(60), 0)
        whole = self.log.read_bytes()
        self.assertNotIn(b"\0", whole)
        lines = [line.partition(" INFO rolecrawl.run: ") for line in whole.decode().splitlines()]
        self.assertEqual({at for at, _, _ in lines}, {f"{KEPT} 18:00:03+00:00", "2026-12-30 18:00:03+00:00"})
        said = [text for _, _, text in lines]
        self.assertEqual(sum(text.startswith("stays ") for text in said), 3000)
        self.assertEqual(said[-1], "the last")
        # What is written in the instant that a log is emptied can be lost (decision 0093): one gap, and never two
        there = sorted(int(text.removeprefix("line ")) for text in said if text.startswith("line "))
        self.assertLessEqual(sum(after - before > 1 for before, after in itertools.pairwise(there)), 1)
        self.assertEqual(len(there), len(set(there)))

    def test_a_cut_while_the_run_that_the_watcher_started_has_the_file_open_leaves_no_gap(self) -> None:
        self.write(*(entry(OLD, f"goes {n}") for n in range(500)), entry(KEPT, "stays"))
        with log_lines.appending(self.log) as out:  # as watch.daily_run gives it
            run = self.start(WRITES_TO_STDOUT, stdin=subprocess.PIPE, stdout=out, stderr=subprocess.PIPE)
        assert run.stdin and run.stderr
        next_line(run, run.stderr)
        run.stdin.write(b"before\n")
        run.stdin.flush()
        deadline = time.monotonic() + 30
        while "a line of before" not in self.text():
            self.assertIsNone(run.poll(), "it ended before it wrote its first line in the log")
            self.assertLess(time.monotonic(), deadline, "its first line is not in the log after 30 seconds")
            time.sleep(0.05)
        logs._cut_on.clear()
        logs.cut(self.log)
        run.stdin.write(b"after\n")
        run.stdin.close()
        self.assertEqual(run.wait(60), 0)
        whole = self.log.read_bytes()
        self.assertNotIn(b"\0", whole)
        for said in (b"stays", b"a line of before", b"a line of after"):
            self.assertEqual(whole.count(said), 1, whole)


class CrashReports(ALog):
    def test_those_older_than_the_setting_go_and_nothing_else_does(self) -> None:
        old, new, mine = (
            saved_files.LOGS / n
            for n in ("crash-2026-11-29-100000.log", "crash-2026-11-30-100000.log", "crash-mine.log")
        )
        for path in (old, new, mine):
            path.write_text("x", encoding="utf-8")
        logs.remove_crash_reports()
        self.assertEqual([p.exists() for p in (old, new, mine)], [False, True, True])

    def test_none_goes_in_the_first_30_days_or_with_0(self) -> None:
        old = saved_files.LOGS / "crash-2001-01-01-100000.log"
        old.write_text("x", encoding="utf-8")
        self.days = 0
        logs.remove_crash_reports()
        self.days = 30
        last_failures.keep_since(TODAY)
        logs.remove_crash_reports()
        self.assertTrue(old.exists())


class DaysKept(unittest.TestCase):
    def test_it_is_the_setting_or_its_default_and_none_for_a_mistake(self) -> None:
        own_state_folder(self)
        config = saved_files.STATE / "config.toml"
        self.enterContext(mock.patch.dict(os.environ, {"ROLECRAWL_CONFIG": str(config)}))
        for text, days in (
            ("", 30),
            ("keep_logs_days = 7", 7),
            ("keep_logs_days = 0", 0),
            ("keep_logs_days = -1", None),
            ('keep_logs_days = "7"', None),
            ("keep_logs_days = true", None),
            ("keep_logs_days = [", None),
        ):
            with self.subTest(text):
                files.write_text(config, text)
                self.assertEqual(logs.days_kept(), days)
        config.unlink()
        self.assertIsNone(logs.days_kept())
        self.assertEqual(files.config_path(), config)


if __name__ == "__main__":
    unittest.main()
