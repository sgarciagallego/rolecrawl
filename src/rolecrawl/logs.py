"""The logs: which command keeps which, its start and its end in there, and how what is old is taken out.

`cli.py` calls `begin` before a command does anything, and `end` when it has stopped, however it stopped. One that only
looks keeps no log. A start names the options, and never what was typed with them: `clean` keeps that out of an end too.

A log is cut by whoever opens it, once a day (`cut`). Other programs can have it open, so it is emptied and filled in
place, as logrotate's copytruncate does, and what is to stay is saved beside it first (decision 0093). A log that cannot
be written never stops a command, so nothing here raises.
"""

from __future__ import annotations

import logging
import os
import platform
import re
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from io import FileIO
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import ai, files, last_failures, log_lines, names, saved_files, systems, ui

LOG_OF = {"run": "pipeline.log", "watch": "watch.log", "discover": "discover.log"}
OTHERS = "commands.log"  # of every other command that changes something or calls the network or an AI
NO_LOG = ("status", "doctor", "why", "demo")  # they only look, or work on what is made up
AI_ERRORS = "ai-error.log"
GRACE = timedelta(days=30)  # after an update to the first version that cuts, so there is time to set keep_logs_days
CUT = "ROLECRAWL_LOG_CUT"  # names the log that whoever started this program has cut and opened for it
CRASHES = "crash-*.log"
CRASH_DAY = re.compile(r"crash-(\d{4}-\d\d-\d\d)-")
# The start of an entry, also as versions before the offset wrote it
STARTS = re.compile(rb"^(\d{4}-\d\d-\d\d)[ T]\d\d:\d\d", re.M)
# The schedule starts it again half a minute after each stop, so a row of equal stops is written once a day
RESTARTED = "watch"
PREVIEWS = (names.DRY_RUN, "--no-review")  # one that fails or works says nothing of the command itself


# ---------- what is old ----------

_cut_on: dict[Path, date] = {}  # when this program last cut each log


def today() -> date:
    return date.today()


def days_kept() -> int | None:
    """keep_logs_days, or None while the settings cannot be read or have a mistake in it: then nothing is removed.

    Read from the file, as settings.py stops for a mistake in a list of your own, and a log is opened before that.
    """
    try:
        days = files.read_toml(files.config_path()).get("keep_logs_days", names.KEEP_LOGS_DAYS)
    except (OSError, SystemExit):
        return None
    return days if type(days) is int and days >= 0 else None


def oldest_kept() -> str:
    """The first day whose entries stay, or "" while nothing is to be removed."""
    days, now = days_kept(), today()
    if not days or now < last_failures.since(now) + GRACE or days >= now.toordinal():
        return ""
    return (now - timedelta(days=days)).isoformat()


def entries(log: bytes) -> list[tuple[str, bytes]]:
    """Each entry with its day and its lines. A line with no time belongs to the entry before it.

    What stands before the first entry goes with that one. With none, it has no day.
    """
    starts = list(STARTS.finditer(log))
    if not starts:
        return [("", log)] if log else []
    ends = [*(at.start() for at in starts[1:]), len(log)]
    found = [(at[1].decode(), log[at.start() : end]) for at, end in zip(starts, ends, strict=True)]
    before = log[: starts[0].start()]
    return [(found[0][0], before), *found] if before else found


def beside(log: Path) -> Path:
    """Where the part that stays is saved while a log is cut."""
    return log.with_name(f"{log.name}.kept")


def cut(log: Path) -> None:
    """Take out of a log what is older than keep_logs_days, once a day, and first end a cut that was stopped halfway.

    It holds the state lock, as two programs that cut one log at once could empty it. While that is busy, the cut waits
    for the next time.
    """
    if _cut_on.get(log) == today():
        return
    with suppress(OSError, saved_files.StateBusyError), saved_files.locked(0):
        _put_back(log)
        if (oldest := oldest_kept()) and log.exists():
            _take_out(log, oldest)
        _cut_on[log] = today()


def _take_out(log: Path, oldest: str) -> None:
    """Empty the log and fill it with what stays.

    1. What stays is saved beside it, whole or not at all, and again with each line that others wrote meanwhile.
    2. The log is emptied.
    3. It is filled again, at the end of what others have written since.
    4. What was saved is removed, once all of it is there.

    A stop before the end of 1 leaves the log as it was. After it, _put_back finds what was saved.
    """
    with log.open("r+b", buffering=0) as f:
        all_of_it = entries(to_a_line_end(f))
        kept = [lines for day, lines in all_of_it if not day or day >= oldest]
        if len(kept) == len(all_of_it):
            return
        stays = b"".join(kept)
        _save_beside(log, stays)
        for _ in range(TRIES):  # on the disk before the log is emptied, as a full one can stop the filling
            if not (since := to_a_line_end(f)):
                break
            stays += since
            _save_beside(log, stays)
        stays += to_a_line_end(f)  # of a program that never stops writing
        f.truncate(0)
    fill(log, stays)
    _put_back(log)


TRIES = 5  # to save what others write while a log is cut
HALF_A_LINE = 0.2  # seconds to wait for the rest of a line, which takes far less unless its program was stopped


def to_a_line_end(f: FileIO) -> bytes:
    """The rest of a log. A read can meet a line that another program is writing, so it goes on to the end of that."""
    said, until = read_on(f), time.monotonic() + HALF_A_LINE
    while said and not said.endswith(b"\n") and time.monotonic() < until:
        said += read_on(f)
    return said


def read_on(f: FileIO) -> bytes:
    return f.readall()


def _save_beside(log: Path, stays: bytes) -> None:
    half = log.with_name(f".{log.name}.tmp")
    try:
        with half.open("wb") as f:
            f.write(stays)
            files.to_disk(f)
        files.replace(half, beside(log))
    except OSError:  # a full disk above all, so nothing is left on it
        half.unlink(missing_ok=True)
        raise


def _put_back(log: Path) -> None:
    """End a cut that was stopped: whatever was saved and is not in the log goes back into it.

    It holds whether the log was not emptied yet, was empty, or was filled in part, and for lines written since.
    """
    if not (saved := beside(log)).exists():
        return
    there = Counter(lines.rstrip() for _, lines in entries(log.read_bytes() if log.exists() else b""))
    missing = []
    for _, lines in entries(saved.read_bytes()):
        if there[lines.rstrip()]:  # without its line end, which a write that was stopped can lack
            there[lines.rstrip()] -= 1
        else:
            missing.append(lines)
    if missing:
        fill(log, b"".join(missing))
    saved.unlink()


def fill(log: Path, lines: bytes) -> None:
    """Add these at the end of a log, and have them on the disk before what they were saved in is removed."""
    with log_lines.appending(log) as f:
        if not whole_lines(log):  # a write that was stopped partway
            lines = b"\n" + lines
        while lines:
            lines = lines[f.write(lines) or 0 :]
        files.to_disk(f)


def whole_lines(log: Path) -> bool:
    """Whether a log ends where a line does."""
    with log.open("rb") as f:
        if not f.seek(0, os.SEEK_END):
            return True
        f.seek(-1, os.SEEK_END)
        return f.read(1) == b"\n"


def remove_crash_reports() -> None:
    """Delete each crash report that is older than keep_logs_days."""
    with suppress(OSError):
        oldest = oldest_kept()
        for report in saved_files.LOGS.glob(CRASHES) if oldest else ():
            if (day := CRASH_DAY.match(report.name)) and day[1] < oldest:
                report.unlink(missing_ok=True)


# ---------- what is written ----------


def add(log: Path, text: str, level: int = logging.INFO, at: datetime | None = None) -> bool:
    """Add an entry to a log, once that is cut. Whether it was written."""
    try:
        files.make_dir(log.parent)
        cut(log)
        with log_lines.appending(log) as f:
            f.write(log_lines.entry(text, level, at).encode("utf-8", "backslashreplace"))
    except (OSError, ValueError):
        return False
    return True


@dataclass
class _Command:
    """The command that this program is."""

    name: str
    typed: list[str]
    ready: Callable[[], bool]  # whether init has moved what an older version saved
    began: datetime
    started: bool = False
    ended: bool = False
    stopped: datetime | None = None  # before the end of the command, when it went on for something else

    @property
    def looks(self) -> bool:
        """Whether it changes nothing, so that it leaves nothing in the logs folder either."""
        return self.name in NO_LOG

    @property
    def log(self) -> Path:
        return saved_files.LOGS / LOG_OF.get(self.name, OTHERS)

    @property
    def options(self) -> list[str]:
        return options_in(self.name, self.typed)

    def may_write(self) -> bool:
        """Whether older data is out of the way, as a new file here would block its move. The start is written then."""
        with suppress(OSError):
            if not self.started and self.ready():
                given = f"with {', '.join(self.options)}" if self.options else "with no option"
                start = f"{self.name} started {given}. {versions()}"
                if self.name == RESTARTED and not ui.watched(sys.stderr) and last_stop(self.log):
                    log_lines.held = [log_lines.entry(start, at=self.began)]
                else:
                    add(self.log, start, at=self.began)
                self.started = True  # also when it could not be written: its end can say more than a second try
                remove_crash_reports()
        return self.started


_now: _Command | None = None


def begin(command: str, typed: list[str], ready: Callable[[], bool]) -> None:
    """Cut the log of a command, and write in it that the command starts. `typed` is all that follows its name."""
    global _now  # noqa: PLW0603 - a program is one command
    _now = _Command(command, typed, ready, datetime.now())
    if _now.looks:
        return
    if os.environ.pop(CUT, "") == _now.log.name:
        _cut_on[_now.log] = today()
    _now.may_write()
    with suppress(OSError):
        log_lines.date_streams(_now.log)


def end(how: str, code: int, *, cause: str = "", words: str = "", level: int = logging.ERROR) -> bool:
    """Write how the command ended, once. Whether it is in the log."""
    if (now := _now) is None or now.ended:
        return False
    now.ended = True
    if now.looks or not now.may_write():
        return False
    named = f" ({cause})" if cause and cause not in (names.STOPPED, names.CRASHED) else ""  # which `how` says already
    said = f": {clean(words, now.typed, yours())}" if words else ""
    text = f"{now.name} {how}{named}, exit code {code}{said}"
    if log_lines.held is not None and last_stop(now.log) == without_time(log_lines.entry(text, level)):
        log_lines.held, written = None, True  # it is there already, from earlier today
    else:
        goes_on()
        written = add(now.log, text, level)
    if not any(option in PREVIEWS for option in now.options):
        if words and cause not in (names.INTERRUPTED, names.USAGE):
            last_failures.failed(last_failures.COMMANDS, now.name, cause, clean(words, now.typed), now.stopped)
        elif not code:
            last_failures.worked(last_failures.COMMANDS, now.name)
    return written


def stopped_now() -> None:
    """Note that the command failed now, for one that goes on with other work before it ends."""
    if _now:
        _now.stopped = datetime.now()


def goes_on() -> None:
    """Write what was held of a watcher that is started again, once it is known that this is no repeat of its last stop."""
    entries_held, log_lines.held = log_lines.held, None
    if entries_held and _now:
        with suppress(OSError), log_lines.appending(_now.log) as f:
            f.write("".join(entries_held).encode("utf-8", "backslashreplace"))


def last_stop(log: Path) -> bytes:
    """The last entry of a log, without its time, when that is a stop of the watcher earlier today. Else nothing."""
    with suppress(OSError):
        day, lines = (entries(log.read_bytes()) or [("", b"")])[-1]
        said = without_time(lines)
        if day == today().isoformat() and said.startswith(f"ERROR rolecrawl: {RESTARTED} ".encode()):
            return said
    return b""


def without_time(written: str | bytes) -> bytes:
    """An entry from its level on. Each crash has a report of its own, so the time in that one's name is left out too."""
    said = written if isinstance(written, bytes) else written.encode("utf-8", "backslashreplace")
    return re.sub(rb"crash-[\d-]+\.log", b"", said).split(b" ", 2)[-1].rstrip()


def done() -> None:
    """Write that the command did all of its work."""
    end("done", 0, level=logging.INFO)


def is_the_log(stream: object) -> bool:
    """Whether what is printed there already goes to the log of this command."""
    return isinstance(stream, log_lines.Dated)


def writes() -> bool:
    """Whether this command may write in the logs folder now."""
    return _now is None or _now.ended or (not _now.looks and _now.may_write())


def command_now() -> str:
    return _now.name if _now else "rolecrawl"


def versions() -> str:
    return f"rolecrawl {files.version()}, Python {platform.python_version()}, {systems.described()}"


def open_for(command: str, env: dict[str, str]) -> FileIO:
    """The log of a command that this one starts, cut and open, for all that the command prints.

    `env`, which it is started with, tells it so, and it leaves the file alone. On Windows it writes where it last left
    off, so a cut of its own would leave a gap of empty bytes.
    """
    log = saved_files.LOGS / LOG_OF[command]
    files.make_dir(log.parent)
    cut(log)
    env[CUT] = log.name
    return log_lines.appending(log)


def ai_failed(asked: str, known: Iterable[str], said: str) -> None:
    """Add a failure to ai-error.log: when, which AI, in which command, why, and what the AI said, which can quote anything.

    `known` starts with the name of the cause. What is empty in it is left out.
    """
    if writes():
        heading = f"{asked} failed in {command_now()} ({', '.join(filter(None, known))}). {versions()}"
        add(saved_files.LOGS / AI_ERRORS, f"{heading}\n{said}" if said else heading, logging.ERROR)


# ---------- what is kept out ----------

LINK = re.compile(r"\b[A-Za-z][A-Za-z0-9+.-]*://[^\s\"'<>)\]]*[^\s\"'<>)\].,;:!?]")


def options_in(command: str, typed: Iterable[str]) -> list[str]:
    """The long names of the options in a command line, and nothing else of it: also from letters and cut short names."""
    known, found = names.options_of(command), []
    for word in typed:
        if word == "--":
            break
        letters, _ = names.split_letters(word)
        found += [name for letter in letters for name, short in names.SHORT.items() if short == f"-{letter}"]
        name = word.partition("=")[0]
        if name in known:
            found.append(name)
        elif len(name) > 2 and len(meant := [option for option in known if option.startswith(name)]) == 1:
            found += meant  # as argparse takes it
    return list(dict.fromkeys(found))


def typed_in(typed: Iterable[str]) -> Iterator[tuple[str, bool]]:
    """Each value in a command line, and whether it stands by itself. All that follows a lone -- is one."""
    options_over = False
    for word in typed:
        letters, joined = names.split_letters(word)
        if options_over or not word.startswith("-"):
            yield word, True
        elif word == "--":
            options_over = True
        else:
            yield word.partition("=")[2] if word.startswith("--") else joined if letters else word, False


def yours_alone(folder: Path) -> bool:
    """Whether the name of a folder says something of you.

    Your home folder, those above it and those where rolecrawl keeps its files are the same for everybody.
    """
    kept = (files.user_dir(), saved_files.DATA, saved_files.STATE, saved_files.CACHE)
    here = folder.expanduser().absolute()
    everybodys = {way for own in (Path.home(), files.ROOT, *kept) for way in (own, own.resolve())}
    return not (any(own.is_relative_to(here) for own in everybodys) or any(here.is_relative_to(own) for own in kept))


def ways_to_name(value: str) -> tuple[set[str], set[str]]:
    """How a message can name a path, and each folder above it that says something of you."""
    itself, above = set[Path](), set[Path]()
    with suppress(OSError, RuntimeError, ValueError):
        given = Path(value)
        for path in (given, given.expanduser(), given.expanduser().absolute(), given.expanduser().resolve()):
            itself.add(path)
            above |= {folder for folder in path.parents if yours_alone(folder)}
    return shown(itself), shown(above - itself)


def shown(paths: Iterable[Path]) -> set[str]:
    """Each as a message writes it: whole, with ~ for your home folder, and as Python quotes it."""
    ways = {way for path in paths for way in (str(path), ui.short(path))}
    return ways | {way.replace("\\", "\\\\") for way in ways}


TYPED = "[what you typed]"
# What follows a folder that was typed, or one above it: to the end of the sentence, as a name can have spaces
BELOW = r"""(?:[\\/][^\n"`]*?(?=['"`\n]|[.,:;!?]?$|[.:;!?]\s))?"""


def values_in(typed: Iterable[str]) -> dict[str, bool]:
    """What was typed beside the names of the options, as a message can name it, and whether it is a folder or a file.

    A folder above a path that was typed counts as typed, and so does the site of a link.
    """
    found: dict[str, bool] = {}
    alone = []
    for value, by_itself in typed_in(typed):
        alone += [value] if by_itself else []
        if "://" in value:
            with suppress(ValueError):
                site = urlsplit(value)
                found |= dict.fromkeys((value, site.netloc, site.hostname or ""), False)
            continue
        itself, above = ways_to_name(value)
        found |= dict.fromkeys(itself | above, True) | {value: True}
        if len(Path(value).parts) > 1:
            found[Path(value).name] = False
    found.setdefault(" ".join(alone), False)  # a company of several words comes back as one
    return {value: is_path for value, is_path in found.items() if says_something(value)}


def says_something(value: str) -> bool:
    """Whether to look for this in a message. A number says nothing of you, and a lone letter or a - is all over one."""
    bare = value.strip(" ./\\~-")
    return bool(bare) and (len(bare) > 1 or value != bare) and not value.isdecimal()


# The kinds of setting that hold a number, or a word that rolecrawl chose. Any other can hold words of yours
NO_TEXT = frozenset({"number", "yes/no", "choice", "times", "days", "colour", "size"})


def texts(value: object) -> Iterator[str]:
    """Each text in the value of a setting, a currency in a table of rates included."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        yield from (name for name, each in value.items() if isinstance(each, (int, float)))
        for each in value.values():
            yield from texts(each)
    elif isinstance(value, list):
        for each in value:
            yield from texts(each)


def yours() -> dict[str, str]:
    """Each text of yours in config.toml, as a message can name it, with what stands in for it there."""
    known: dict[str, Any] = {}
    with suppress(ImportError, SystemExit):  # a mistake in a list of your own stops it as it loads: then all is yours
        from . import settings

        known = settings.SETTINGS
    raw: dict[str, Any] = {}
    with suppress(OSError, SystemExit):
        raw = files.read_toml(files.config_path())
    found: dict[str, str] = {}
    for name, value in raw.items():
        if (setting := known.get(name)) and (setting.kind in NO_TEXT or setting.choices):
            continue
        for text in set(texts(value)) - set(texts(setting.default if setting else None)):
            found[text] = f"[{name}]"
            with suppress(RuntimeError, ValueError):
                if "://" not in text and Path(text).expanduser().is_absolute():
                    itself, above = ways_to_name(text)
                    found = dict.fromkeys(above, f"[a folder of {name}]") | found | dict.fromkeys(itself, f"[{name}]")
    ours = {"rolecrawl", *(row.label for row in ai.PROVIDERS.values())}
    return {value: name for value, name in found.items() if len(value) > 2 and value not in ours}


def clean(words: str, typed: Iterable[str], settings: dict[str, str] | None = None) -> str:
    """rolecrawl's own words without what they quote: a link, what was typed, or the value of a setting.

    A link to rolecrawl's own pages, or to those of an AI, is no secret and stays.
    """
    typed = list(typed)
    pages = " ".join(row.key_page + " " + row.money_page + " " + row.status_page for row in ai.PROVIDERS.values())
    ours = (ui.ISSUES.removesuffix("/issues"), *LINK.findall(pages))
    hidden = {value: (TYPED, BELOW if is_path else "") for value, is_path in values_in(typed).items()}
    literally = {value for value, _ in typed_in(typed)}
    hidden |= {value: (name, "") for value, name in (settings or {}).items() if value not in literally}
    # In one pass, the longest first, so that nothing is looked for in what stands in for something else
    ways = sorted(hidden, key=len, reverse=True)
    find = "|".join([*(rf"((?<!\w){re.escape(way)}(?!\w){hidden[way][1]})" for way in ways), f"({LINK.pattern})"])

    def stand_in(found: re.Match[str]) -> str:
        at = (found.lastindex or 1) - 1
        if at < len(ways):
            return hidden[ways[at]][0]
        return found[0] if any(found[0].startswith(own) for own in ours) else "[link]"

    return re.sub(find, stand_in, words)
