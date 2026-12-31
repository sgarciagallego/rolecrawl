"""How log lines are written: in full in a log file, and as a plain sentence for a person at a terminal.

A line whose two texts differ carries the one for the screen with it (`on_screen`), and one that only helps to find a
fault goes to the log alone (LOG_ALONE). Any other is made a sentence, with a capital and a full stop.

Also what `--debug` shows of the programs that rolecrawl starts.
"""

from __future__ import annotations

import contextlib
import io
import logging
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import IO, Any, ClassVar, TextIO, cast

from . import files, ui

INDENT = "    "  # before each line of an entry but its first
# The entries of a watcher that is started again after a stop, until it is known to be no repeat of it (logs.begin).
# One list for the whole program, as every log file and each stream that goes to one has to wait with it
held: list[str] | None = None


class LogFormatter(logging.Formatter):
    """An entry of a log: its time with the offset from UTC, and each line after its first set in.

    So no line of what an entry quotes can pass for an entry. A full disk is said in a line: a traceback would hide the
    one thing to do, and is no sign of a bug.
    """

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:  # noqa: ARG002, N802 - logging's own
        """The time in the form of RFC 3339, as 2026-12-29 18:00:03+00:00."""
        return datetime.fromtimestamp(record.created).astimezone().isoformat(sep=" ", timespec="seconds")

    def format(self, record: logging.LogRecord) -> str:
        return set_in(super().format(record))

    def formatException(self, ei: Any) -> str:  # noqa: N802 - the name logging calls it by
        return "The disk is full." if files.disk_full(ei[1]) else super().formatException(ei)


def set_in(text: str) -> str:
    """`text` with each line after its first set in, and an escape for what would act on a terminal that shows it."""
    first, *more = (ui.seen(line) for line in ui.plain(text).splitlines() or [""])
    return "\n".join([first, *(f"{INDENT}{line}".rstrip() for line in more)])


# ---------- what a person at a terminal reads of it ----------


def on_screen(text: str) -> dict[str, str]:
    """For the `extra` of a line: what a person at a terminal reads in its place, in whole sentences.

    The log keeps the line itself, with the counts, seconds and reasons that find a fault.
    """
    return {"screen": text}


LOG_ALONE = on_screen("")  # for the `extra` of a line that only helps to find a fault
_many = 0  # how many parts of this program ask many sites now. Not of a thread, as those that ask are of a pool


@contextlib.contextmanager
def many_sites() -> Iterator[None]:
    """While many sites are asked at once, what goes wrong at one of them is for the log alone (`of_one_site`).

    Whoever asks them says at the end how many failed for each reason, as collect.tell_unread does.
    """
    global _many  # noqa: PLW0603 - see where it is made
    _many += 1
    try:
        yield
    finally:
        _many -= 1


def of_one_site() -> dict[str, str]:
    """For the `extra` of a line about one site: it is said when that site alone was asked, such as one you typed."""
    return LOG_ALONE if _many else {}


def for_a_person(record: logging.LogRecord) -> str:
    """What a line says on the screen: "" when it is for the log alone (LOG_ALONE).

    One that begins with what is filled in, such as the name of a company, keeps its first letter as it is.
    """
    screen: str | None = getattr(record, "screen", None)
    if screen is not None:
        return ui.ended(screen)
    if isinstance(record.args, tuple):  # an error that the system gave, without its number and path, which the log has
        of_its_own = [e.strerror or e if isinstance(e, OSError) else e for e in record.args]
        said = str(record.msg) % tuple(of_its_own) if of_its_own else str(record.msg)
    else:
        said = record.getMessage()
    return ui.ended(said) if str(record.msg).startswith("%") else ui.sentence(said)


class TerminalFormatter(LogFormatter):
    """Log lines for a person at a terminal: no time or level, as clig.dev asks ("Don't treat stderr like a log file").

    They are set as every line on the screen is (ui.lines). An error begins with "Warning:" as a warning does, since the
    work goes on. What stops a command is no line of a log here, and begins with "Error:".
    """

    def format(self, record: logging.LogRecord) -> str:
        text = for_a_person(record)
        if record.exc_info:
            text += "\n" + self.formatException(record.exc_info)
        lead = f"{ui.label(ui.WARNING, sys.stderr)} " if record.levelno >= logging.WARNING else ""
        return ui.lines(text, lead, sys.stderr, whole=True)


# Each entry in full, with its time, level and module: in a log file, and on stderr off a terminal.
LOG_FORMAT = LogFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s")


def entry(text: str, level: int = logging.INFO, at: datetime | None = None) -> str:
    """An entry that no logger writes, such as the start of a command: as LOG_FORMAT has it, with its line end."""
    record = logging.LogRecord("rolecrawl", level, "", 0, "%s", (text,), None)
    if at:
        record.created = at.timestamp()
    return LOG_FORMAT.format(record) + "\n"


if sys.platform == "win32":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    def appending(log: Path) -> io.FileIO:
        """A log, open so that each write goes to its end in one step, whatever other programs do to it meanwhile.

        Python goes to the end here and then writes, in two steps. A cut between them would leave a gap of empty bytes,
        and two programs could write over each other. A file that is open for appending alone has neither (CreateFileW,
        FILE_APPEND_DATA). Nor has it in a program that is given it as its stdout.
        """
        create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
        create.argtypes = [
            *(wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID),
            *(wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE),
        ]
        create.restype = wintypes.HANDLE
        read, append, shared, open_always, normal = 0x80000000, 0x4, 0x1 | 0x2 | 0x4, 4, 0x80
        handle = create(str(log), read | append, shared, None, open_always, normal, None)
        if handle in (None, wintypes.HANDLE(-1).value):
            raise ctypes.WinError(ctypes.get_last_error())
        return io.FileIO(msvcrt.open_osfhandle(handle, os.O_APPEND), "ab")

else:

    def appending(log: Path) -> io.FileIO:
        """A log, open so that each write goes to its end in one step, whatever other programs do to it (O_APPEND)."""
        return log.open("ab", buffering=0)


class LogFile(logging.FileHandler):
    """A log that says nothing of a full disk: Python's own would print a traceback for each line, over the message."""

    def _open(self) -> io.TextIOWrapper:
        """Open it as `appending` does, with \\n at the end of a line on every system, as the cut has it."""
        return io.TextIOWrapper(io.BufferedWriter(appending(Path(self.baseFilename))), encoding="utf-8", newline="\n")

    def emit(self, record: logging.LogRecord) -> None:
        if held is None:
            super().emit(record)
        else:
            held.append(self.format(record) + self.terminator)

    def handleError(self, record: logging.LogRecord) -> None:  # noqa: N802 - the name logging calls it by
        if not files.disk_full(sys.exc_info()[1]):
            super().handleError(record)


def setup_logging(log: Path | None = None) -> None:
    """Log to stderr, and append to `log` when given: `run`, `watch` and `discover` each keep one (logs.LOG_OF).

    On stderr in a terminal, in plain sentences, with no time or level (TerminalFormatter); elsewhere in full
    (LOG_FORMAT), as is the file. Under --quiet, stderr shows only warnings and errors, while the file
    keeps every line. When stderr already goes to the file, as under the systemd unit, the cron line and a run the
    watcher starts, only the file is written, so no line is there twice. A file that cannot be opened stops nothing.
    """
    if logging.root.handlers:  # set up already, when basicConfig would do nothing: open no file for it
        return
    to_stderr = logging.StreamHandler()
    if ui.styled(sys.stderr):
        to_stderr.setFormatter(TerminalFormatter())
        to_stderr.addFilter(lambda record: getattr(record, "screen", None) != "")  # LOG_ALONE
    else:
        to_stderr.setFormatter(LOG_FORMAT)
    if ui.quiet():  # -q hides what only says how things are going (clig.dev, Output)
        to_stderr.setLevel(logging.WARNING)
    handlers: list[logging.Handler] = [to_stderr]
    refused: OSError | None = None
    if log is not None:
        try:
            files.make_dir(log.parent)
            to_file = LogFile(log, encoding="utf-8")
        except OSError as e:
            refused = e
        else:
            to_file.setFormatter(LOG_FORMAT)
            handlers = [to_file] if same_file(sys.stderr, log) else [to_stderr, to_file]
    logging.basicConfig(level=logging.INFO, handlers=handlers)
    if refused:
        why = "the disk is full" if files.disk_full(refused) else refused.strerror
        logging.getLogger(__name__).warning("%s cannot be written: %s", ui.short(cast("Path", log)), why)


def same_file(stream: IO[str] | None, path: Path) -> bool:
    """Whether `stream` writes to the file at `path`. Not when either is missing, or the stream has no file."""
    if stream is None:
        return False
    try:
        return os.path.samestat(os.fstat(stream.fileno()), path.stat())
    except (AttributeError, OSError, ValueError):  # no fileno, a stream with no file or a closed one, no file yet
        return False


class Dated(io.TextIOBase):
    """A stream that goes to a log, on which each thing that is printed becomes an entry with its time.

    ui.py begins a warning, a failure and a stop with a word. Here the word becomes the entry's level. It is left out
    where the level says the same.
    """

    encoding = "utf-8"
    LEVELS: ClassVar[dict[str, int]] = {
        ui.WARNING: logging.WARNING,
        ui.FAILED: logging.ERROR,
        ui.STOP: logging.ERROR,
        ui.DEBUG: logging.DEBUG,
    }

    def __init__(self, stream: TextIO) -> None:
        super().__init__()
        self._stream, self._part = stream, threading.local()

    def write(self, text: str) -> int:
        """Keep what is written until its line ends, as print() writes the end by itself. Then it is one entry."""
        self._part.text = getattr(self._part, "text", "") + text
        if text.endswith("\n"):
            self.flush()
        return len(text)

    def flush(self) -> None:
        said, self._part.text = ui.plain(getattr(self._part, "text", "")).strip(), ""
        if said:
            word, _, rest = said.partition(" ")
            level = self.LEVELS.get(word) if rest else None
            said = entry(rest if level and word != ui.FAILED else said, level or logging.INFO)
            if held is None:
                self._stream.write(said)
            else:
                held.append(said)
        self._stream.flush()

    def fileno(self) -> int:
        return self._stream.fileno()

    def writable(self) -> bool:
        return True


def date_streams(log: Path) -> None:
    """Give each thing that is printed its time, where stdout or stderr goes to `log`, as the schedulers have it.

    The stream is opened again for appending. On Windows, a program that another one gave the file to writes where it
    last left off. After the log was cut, that would leave a gap of empty bytes.
    """
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if isinstance(stream, io.TextIOWrapper) and same_file(stream, log):
            stream.flush()
            with appending(log) as anew:
                os.dup2(anew.fileno(), stream.fileno())
            stream.reconfigure(encoding="utf-8", errors="backslashreplace", newline="\n")
            setattr(sys, name, Dated(cast("TextIO", stream)))


class _Shown(subprocess.Popen):  # type: ignore[type-arg]  # it stands in for the class itself, whatever a program prints
    """A program whose name `--debug` shows as it starts and as it ends. Its arguments can hold what is yours."""

    _name, _code, _began = "", None, False

    def __init__(self, args: Any, *rest: Any, **known: Any) -> None:
        self._name = program_name(args)
        ui.debug(f"{self._name} started")
        try:
            super().__init__(args, *rest, **known)
        except OSError as e:
            ui.debug(f"{self._name} could not be started: {e.strerror or type(e).__name__}")
            raise
        self._began = True

    @property
    def returncode(self) -> Any:
        return self._code

    @returncode.setter
    def returncode(self, code: int | None) -> None:
        # One that is missing can be found so only by the process that was to become it. That one's end is not the program's
        if code is not None and self._code is None and self._began:
            ui.debug(
                f"{self._name} was stopped by signal {-code}"
                if code < 0
                else f"{self._name} ended with exit code {code}"
            )
        self._code = code


def program_name(args: Any) -> str:
    """The name of the program in a command line, without its folder. One of rolecrawl's own has its command's name."""
    words = [args] if isinstance(args, (bytes, os.PathLike)) else args.split()[:1] if isinstance(args, str) else [*args]
    typed = [os.fsdecode(word) for word in words]
    if typed[1:3] == ["-m", "rolecrawl"]:
        return " ".join(["rolecrawl", *typed[3:4]])
    return Path(typed[0]).name if typed else ""


def show_programs() -> None:
    """Show each program that is started from now on, under `--debug`.

    In one place, as many functions start one, and so do Python's own modules, such as webbrowser.
    """
    subprocess.Popen = _Shown  # type: ignore[misc]  # a class in place of a class, for this one process
