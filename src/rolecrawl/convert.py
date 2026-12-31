"""Turns a .doc or .rtf CV into .docx with a program this computer has, and reads that (decision 0095).

The program is LibreOffice, or textutil on a Mac without it. A file can come from anywhere, so the program gets a copy
of it in a private folder, is locked down as far as it allows, has no keys of yours and is stopped after a minute.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from . import ai_program, cv, files, scratch, systems

SECONDS = 60
# What a file begins with, and what each program calls that kind. Each is named, so neither program guesses it.
KINDS = ((cv.OLD_WORD, "doc", "MS Word 97"), (b"{\\rtf", "rtf", "Rich Text Format"))
SAVE_IT = "Open it, save it as .docx without a password, and give that file."
FAILED = f"rolecrawl could not convert this file, which may be damaged or have a password. {SAVE_IT}"
SLOW = f"Converting this file took more than a minute, so it was stopped. {SAVE_IT}"
TEXTUTIL = "/usr/bin/textutil"  # part of macOS
# No macros, at the highest level of security, and nothing fetched that a document from anywhere links to.
LOCKED_DOWN = "".join(
    f'<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="{name}" oor:op="fuse">'
    f"<value>{value}</value></prop></item>\n"
    for name, value in (
        ("DisableMacrosExecution", "true"),
        ("MacroSecurityLevel", "3"),
        ("BlockUntrustedRefererLinks", "true"),
    )
)
PROFILE = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<oor:items xmlns:oor="http://openoffice.org/2001/registry">\n'
    f"{LOCKED_DOWN}</oor:items>\n"
)


def read(path: Path, converting: Callable[[], None] = lambda: None) -> list[str]:
    """The lines of the CV in `path`, as cv.read gives them. A .doc or .rtf is converted first, where that can be done.

    Where it cannot, cv.read says what to give instead. `converting` is called before the wait for a conversion.
    """
    kind = _kind(path)
    office = _office() if kind else None
    textutil = TEXTUTIL if kind and not office and systems.system() == "darwin" and Path(TEXTUTIL).is_file() else None
    if not kind or not (office or textutil):
        return cv.read(path)
    ending, importer = kind
    converting()
    with scratch.folder(scratch.CV) as work:
        copy, made = work / f"cv.{ending}", work / "cv.docx"
        shutil.copyfile(path, copy)  # an OSError here is about your file, as the caller says
        if office:
            command = _office_command(office, copy, importer, work)
        else:
            command = [str(textutil), "-convert", "docx", "-noload", "-format", ending, "-output", str(made), str(copy)]
        try:
            done = _run(command, work)
        except subprocess.TimeoutExpired as e:
            raise cv.UnreadableError(SLOW) from e
        except OSError as e:
            raise cv.UnreadableError(FAILED) from e
        if done or not made.is_file():  # LibreOffice ends with 0 when it could not open the file
            raise cv.UnreadableError(FAILED)
        return cv.read(made)


def _kind(path: Path) -> tuple[str, str] | None:
    """What the file is, when it is one to convert: by what it holds, never by its name."""
    if path.suffix.lower() == ".pages" or not path.is_file() or path.stat().st_size > cv.FILE_MOST:
        return None
    with path.open("rb") as f:
        start = f.read(4096).lstrip(b"\xef\xbb\xbf \t\r\n")
    for magic, ending, importer in KINDS:
        if start.startswith(magic):
            # A .docx with a password is wrapped as a .doc is, and no program can open it without that.
            locked = magic == cv.OLD_WORD and "EncryptedPackage".encode("utf-16-le") in path.read_bytes()
            return None if locked else (ending, importer)
    return None


def _office() -> str | None:
    """LibreOffice's program: on PATH, or where its installers put it. A Snap runs apart from your files."""
    for name in ("soffice", "libreoffice"):
        if (found := files.program_path(name)) and not Path(found).as_posix().startswith("/snap/"):
            return found
    return next((str(path) for path in _installed() if path.is_file()), None)


def _installed() -> list[Path]:
    """Where LibreOffice's own installers put it on this system."""
    if systems.system() == "darwin":
        app = Path("Applications/LibreOffice.app/Contents/MacOS/soffice")
        return [Path("/") / app, Path.home() / app]
    if systems.system() == "win32":
        roots = (os.environ.get(name) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)"))
        return [Path(root) / "LibreOffice" / "program" / "soffice.exe" for root in roots if root]
    return sorted(Path("/opt").glob("libreoffice*/program/soffice"), reverse=True)


def _office_command(office: str, copy: Path, importer: str, work: Path) -> list[str]:
    """LibreOffice with a new profile of its own, so it also works while yours is open."""
    profile = work / "profile"
    (profile / "user").mkdir(parents=True)
    files.write_text(profile / "user" / "registrymodifications.xcu", PROFILE)
    return [
        *_offline(),
        office,
        f"-env:UserInstallation={profile.as_uri()}",
        "--headless",
        "--norestore",
        f"--infilter={importer}",
        "--convert-to",
        "docx",
        "--outdir",
        str(work),
        str(copy),
    ]


def _offline() -> list[str]:
    """What runs a program with no network, on a Linux that lets you make such a place. Else nothing."""
    if systems.system() == "linux" and (unshare := files.program_path("unshare")):
        with suppress(OSError, subprocess.TimeoutExpired):
            if subprocess.run([unshare, "-rn", "true"], capture_output=True, check=False, timeout=10).returncode == 0:
                return [unshare, "-rn"]
    return []


def _run(command: list[str], work: Path) -> int:
    """Its exit code. However this ends, the program and every process that it started are stopped."""
    temporary = dict.fromkeys(("TMPDIR", "TMP", "TEMP"), str(work))  # what it writes on the way goes with the folder
    with (
        _ends_tidily(),
        subprocess.Popen(
            command,
            cwd=work,
            env=ai_program.bare_env(**temporary),  # no key or token of yours
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # a group of its own, to stop as one
        ) as running,
    ):
        try:
            return running.wait(SECONDS)
        finally:
            _stop(running)


@contextmanager
def _ends_tidily() -> Iterator[None]:
    """A kill or a closed window ends rolecrawl the usual way meanwhile, so that what it started is stopped too.

    The program is in a group of its own, so neither reaches it. A signal that something else handles is left alone.
    """
    taken: list[signal.Signals] = []
    if sys.platform != "win32" and threading.current_thread() is threading.main_thread():
        for number in (signal.SIGTERM, signal.SIGHUP):
            if signal.getsignal(number) == signal.SIG_DFL:
                signal.signal(number, lambda ending, _: sys.exit(128 + ending))
                taken.append(number)
    try:
        yield
    finally:
        for number in taken:
            signal.signal(number, signal.SIG_DFL)


def _stop(running: subprocess.Popen[bytes]) -> None:
    """Stop the program and what it started: LibreOffice's launcher leaves its program running when it alone is ended."""
    if sys.platform == "win32":
        if running.poll() is None:
            taskkill = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "taskkill.exe"
            with suppress(OSError):
                subprocess.run([str(taskkill), "/T", "/F", "/PID", str(running.pid)], capture_output=True, check=False)
            running.kill()
    else:
        with suppress(OSError):  # none of the group is left
            os.killpg(running.pid, signal.SIGKILL)
