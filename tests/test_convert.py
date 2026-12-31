"""A .doc or .rtf CV, converted on this computer before it is read."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from rolecrawl import convert, cv, files, init, questions, scratch, systems, wizard

# An invented CV with what a Word template often has: the name in a header, a table and a list.
JOBS = "".join(
    rf"\trowd\cellx6000\cellx9000\pard\intbl {role}\cell {years}\cell\row" + "\n"
    for role, years in (("Data Analyst at Nordwind", "2021 to 2024"), ("Intern at Blue Harbour", "2019 to 2020"))
)
SKILLS = "".join(
    rf"\pard{{\listtext\bullet\tab}}\ls1\ilvl0 {skill}\par" + "\n"
    for skill in ("Python and SQL for weekly reporting", "Dashboards that the sales team reads every morning")
)
RTF = (
    r"{\rtf1\ansi\deff0{\fonttbl{\f0 Arial;}}" + "\n"
    r"{\*\listtable{\list\listtemplateid1{\listlevel\levelnfc23\leveljc0{\leveltext\'01\u8226 ?;}{\levelnumbers;}}"
    r"\listid1}}{\*\listoverridetable{\listoverride\listid1\listoverridecount0\ls1}}" + "\n"
    r"{\header\pard Lena Hartmann\par}" + "\n"
    r"\pard Work experience\par" + "\n"
    r"\trowd\cellx6000\cellx9000"
    + "\n"
    + JOBS
    + r"\pard Skills\par"
    + "\n"
    + SKILLS
    + r"\pard I have built reports for two teams and like to make figures easy to read for everyone who uses them.\par}"
)
# What a CV converted by either program must still hold, word for word.
KEPT = ("Lena Hartmann", "Data Analyst at Nordwind", "2019 to 2020", "Python and SQL for weekly reporting")


class Folder(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def file(self, name: str, data: str | bytes) -> Path:
        path = self.folder / name
        path.write_bytes(data.encode() if isinstance(data, str) else data)
        return path

    def on(self, system: str, office: str | None = None) -> None:
        """A computer of this system, with LibreOffice at `office`, or without it."""
        self.enterContext(mock.patch.object(systems, "system", return_value=system))
        self.enterContext(mock.patch.object(convert, "_office", return_value=office))


class WhatIsConverted(Folder):
    def converted(self, path: Path) -> list[list[str]]:
        """The commands run to read this file, with a stand-in that writes what a converter would."""
        ran: list[list[str]] = []

        def run(command: list[str], work: Path) -> int:
            ran.append(command)
            (work / "cv.docx").write_bytes(b"")
            return 0

        with mock.patch.object(convert, "_run", run), mock.patch.object(cv, "read", return_value=["read"]):
            convert.read(path)
        return ran

    def test_only_a_file_that_begins_as_a_doc_or_an_rtf_is_converted(self) -> None:
        self.on("win32", "soffice")
        for name, data, importer in (
            ("CV.doc", cv.OLD_WORD + b"\0" * 600, "--infilter=MS Word 97"),
            ("CV.docx", b"\xef\xbb\xbf\n{\\rtf1 hello}", "--infilter=Rich Text Format"),
        ):
            with self.subTest(name):
                [command] = self.converted(self.file(name, data))
                self.assertIn(importer, command)
        for name, text in (("web.doc", "<html><body>hello</body></html>"), ("CV.rtf", "Lena Hartmann")):
            with self.subTest(name):
                self.assertEqual(self.converted(self.file(name, text)), [])

    def test_a_docx_with_a_password_is_not_converted(self) -> None:
        self.on("linux", "soffice")
        locked = self.file("CV.docx", cv.OLD_WORD + "EncryptedPackage".encode("utf-16-le"))
        with self.assertRaisesRegex(cv.UnreadableError, "has a password"):
            convert.read(locked)

    def test_without_a_program_that_converts_the_message_stays(self) -> None:
        self.on("linux")
        for name, data in (("CV.doc", cv.OLD_WORD), ("CV.rtf", b"{\\rtf1 hello}")):
            with self.subTest(name), self.assertRaisesRegex(cv.UnreadableError, f"cannot read {Path(name).suffix} "):
                convert.read(self.file(name, data))

    def test_libreoffice_gets_a_copy_and_a_locked_profile_and_the_folder_goes(self) -> None:
        self.on("win32", "soffice")
        mine = self.file("My CV.rtf", RTF)
        seen: list[Path] = []

        def run(command: list[str], work: Path) -> int:
            seen.append(work)
            self.assertEqual(command[-1], str(work / "cv.rtf"))
            self.assertEqual((work / "cv.rtf").read_bytes(), mine.read_bytes())
            self.assertIn(f"-env:UserInstallation={(work / 'profile').as_uri()}", command)
            profile = (work / "profile" / "user" / "registrymodifications.xcu").read_text(encoding="utf-8")
            for setting in ("DisableMacrosExecution", "MacroSecurityLevel", "BlockUntrustedRefererLinks"):
                self.assertIn(setting, profile)
            return 1

        with mock.patch.object(convert, "_run", run), self.assertRaises(cv.UnreadableError) as stop:
            convert.read(mine)
        self.assertEqual(str(stop.exception), convert.FAILED)
        self.assertTrue(scratch.OURS.fullmatch(seen[0].name))
        self.assertFalse(seen[0].exists())
        self.assertEqual(mine.read_bytes(), RTF.encode())

    def test_a_mac_without_libreoffice_uses_textutil_which_loads_nothing_else(self) -> None:
        self.on("darwin")
        with mock.patch.object(convert, "TEXTUTIL", str(self.file("textutil", ""))):
            [command] = self.converted(self.file("CV.rtf", RTF))
        self.assertIn("-noload", command)
        self.assertEqual(command[command.index("-format") + 1], "rtf")

    def test_a_program_that_cannot_start_or_takes_too_long_says_what_to_do(self) -> None:
        self.on("win32", "soffice")
        path = self.file("CV.rtf", RTF)
        for error, said in ((PermissionError(), convert.FAILED), (subprocess.TimeoutExpired("x", 1), convert.SLOW)):
            with (
                self.subTest(said),
                mock.patch.object(convert, "_run", side_effect=error),
                self.assertRaises(cv.UnreadableError) as stop,
            ):
                convert.read(path)
            self.assertEqual(str(stop.exception), said)


class TheProgram(Folder):
    def test_no_key_or_token_of_yours_is_passed_on(self) -> None:
        script = "import os, sys; sys.exit(3 if 'ANTHROPIC_API_KEY' in os.environ else 0)"
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "not-a-key"}):
            self.assertEqual(convert._run([sys.executable, "-c", script], self.folder), 0)

    def test_what_it_started_is_stopped_with_it_when_the_time_is_up(self) -> None:
        began, later = self.folder / "began", self.folder / "later"
        child = f"import pathlib, time; time.sleep(8); pathlib.Path({str(later)!r}).touch()"
        parent = (
            "import pathlib, subprocess, sys, time; "
            f"subprocess.Popen([sys.executable, '-c', {child!r}]); pathlib.Path({str(began)!r}).touch(); time.sleep(60)"
        )
        with mock.patch.object(convert, "SECONDS", 5), self.assertRaises(subprocess.TimeoutExpired):
            convert._run([sys.executable, "-c", parent], self.folder)
        self.assertTrue(began.exists())
        time.sleep(5)
        self.assertFalse(later.exists())

    @unittest.skipIf(sys.platform == "win32", "Windows sends neither signal")
    def test_a_kill_or_a_closed_window_stops_the_program_too(self) -> None:
        if sys.platform == "win32":
            self.skipTest("Windows sends neither signal")
        else:
            numbers = (signal.SIGTERM, signal.SIGHUP)
            for number in numbers:
                self.addCleanup(signal.signal, number, signal.signal(number, signal.SIG_DFL))
            with convert._ends_tidily():
                handler = signal.getsignal(signal.SIGHUP)
                assert callable(handler)
                with self.assertRaises(SystemExit) as stop:
                    handler(signal.SIGHUP, None)
            self.assertEqual(stop.exception.code, 128 + signal.SIGHUP)
            self.assertEqual([signal.getsignal(number) for number in numbers], [signal.SIG_DFL] * 2)

    def test_libreoffice_is_looked_for_on_path_and_never_taken_from_a_snap(self) -> None:
        here = self.file("soffice", "")
        for on_path, installed, found in (
            ("/usr/bin/soffice", [here], "/usr/bin/soffice"),
            ("/snap/bin/soffice", [here], str(here)),
            (None, [self.folder / "gone"], None),
        ):
            with (
                self.subTest(on_path),
                mock.patch.object(files, "program_path", return_value=on_path),
                mock.patch.object(convert, "_installed", return_value=installed),
            ):
                self.assertEqual(convert._office(), found)

    def test_each_system_has_its_installers_folders(self) -> None:
        cases: tuple[tuple[str, dict[str, str], str], ...] = (
            ("darwin", {}, "LibreOffice.app/Contents/MacOS/soffice"),
            ("win32", {"PROGRAMFILES": "Programs"}, "Programs/LibreOffice/program/soffice.exe"),
        )
        for system, root, ending in cases:
            with (
                self.subTest(system),
                mock.patch.object(systems, "system", return_value=system),
                mock.patch.dict(os.environ, root),
            ):
                self.assertTrue(any(p.as_posix().endswith(ending) for p in convert._installed()))

    def test_linux_runs_it_with_no_network_only_where_that_works(self) -> None:
        for code, before in ((0, ["/bin/unshare", "-rn"]), (1, [])):
            with (
                mock.patch.object(systems, "system", return_value="linux"),
                mock.patch.object(files, "program_path", return_value="/bin/unshare"),
                mock.patch.object(subprocess, "run", return_value=mock.Mock(returncode=code)),
            ):
                self.assertEqual(convert._offline(), before)


class SetupReadsIt(Folder):
    def test_both_ways_into_setup_convert_and_tab_offers_the_file(self) -> None:
        path = self.file("CV.rtf", RTF)
        words = ["word"] * cv.WORDS_LEAST
        with mock.patch.object(convert, "read", return_value=words) as read:
            self.assertEqual(init.read_cv(str(path)).lines, words)
            self.assertEqual(questions.the_cv(mock.Mock(), str(path)).lines, words)
        self.assertEqual(read.call_count, 2)
        self.assertLessEqual({".doc", ".rtf"}, set(wizard.CVS))


@unittest.skipUnless(convert._office(), "LibreOffice is not installed")
class WithLibreOffice(Folder):
    def test_an_rtf_and_a_doc_are_read_with_their_header_table_and_list(self) -> None:
        rtf = self.file("CV.rtf", RTF)
        office = convert._office()
        assert office
        with scratch.folder(scratch.CV) as work:
            command = convert._office_command(office, rtf, "Rich Text Format", work)
            command[command.index("docx")] = "doc"
            command[command.index("--outdir") + 1] = str(self.folder)
            self.assertEqual(convert._run(command, work), 0)
        doc = self.folder / "CV.doc"
        self.assertTrue(doc.read_bytes().startswith(cv.OLD_WORD))
        for path in (rtf, doc):
            with self.subTest(path.name):
                text = "\n".join(convert.read(path))
                for kept in KEPT:
                    self.assertIn(kept, text)
                self.assertIn("- Python and SQL", text)


@unittest.skipUnless(sys.platform == "darwin", "textutil is part of macOS")
class WithTextutil(Folder):
    def test_an_rtf_is_read_with_its_header_table_and_list(self) -> None:
        with mock.patch.object(convert, "_office", return_value=None):
            text = "\n".join(convert.read(self.file("CV.rtf", RTF)))
        for kept in KEPT:
            self.assertIn(kept, text, text)
        self.assertIn("- Python and SQL", text, text)


if __name__ == "__main__":
    unittest.main()
