"""What to say of an error that nothing foresaw: what a disk or a drive refused, or else a bug in rolecrawl.

`said` tells them apart, for work that goes on, such as the reason for one advert that was not reviewed. `no_bug` has
the first kind alone, for a command that ends.

A bug is told as one, and never as a fault of the AI, a site or a note. `report` keeps its traceback in a file of its own
in the logs folder, and the message names that file. A traceback can quote an advert or a note, so it is anywhere else only
when that file could not be written, as it would be lost otherwise: on the screen when a command ends with it
(cli.perform), and in the log for work that goes on. So nothing else logs one (`log.exception`): a test checks.
"""

from __future__ import annotations

import errno
import logging
import os
import sys
import threading
import time
import traceback
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from . import ai, files, logs, names, saved_files, ui

_log = logging.getLogger(__name__)

REFUSED = (errno.EACCES, errno.EPERM, errno.EROFS)
# What no drive gives, so it is a bug even for a file in your vault: a wrong name or kind of file, and too much open
OURS = {
    *(errno.EEXIST, errno.EISDIR, errno.ENOTDIR, errno.ENOTEMPTY, errno.ENAMETOOLONG),
    *(errno.EBADF, errno.EMFILE, errno.ENFILE, errno.ENOMEM),
}
WRONG = "Something went wrong in rolecrawl itself, which is a bug."
Lines = tuple[object, ...]  # the kind of an error and the lines it came from, as one can come for every advert
_kept: dict[Lines, Path] = {}
_refused: dict[Lines, float] = {}  # when no report of it could be written, by time.monotonic()
RETRY_AFTER = 3600.0  # seconds, as the watcher can meet the same one every two seconds
_logged: set[Path | Lines] = set()  # the reports that the log names already, and what it has the traceback of
_keeping = threading.Lock()  # some reviews run side by side


def said(e: BaseException, log: bool = True) -> names.Reason:
    """Why an error that nothing foresaw stopped something: what was refused, or that it is a bug, with its report.

    The log gets its details once (log_details). Not without `log`, for a command that ends with it, as cli.perform logs
    that. A stop, which is for a command you run, says itself what to do.
    """
    if isinstance(e, SystemExit):
        stop = getattr(e, "summary", "") or e.code
        return names.Reason(str(stop), names.short(stop, "It stopped, and the log says why."), cause=names.cause(e))
    if isinstance(e, (saved_files.StateBusyError, saved_files.DamagedError)):  # each says itself what to do
        busy = "Another part of rolecrawl was busy for too long."
        return names.Reason(str(e), str(getattr(e, "summary", busy)), cause=e.cause)
    if why := no_bug(e):
        return why
    return a_bug(log_details(e) if log else report(e))


def log_details(e: BaseException) -> Path | None:
    """Log the kind of an error, its place and its report, or its traceback when no report could be written. Once for each."""
    kept = report(e)
    if (which := kept or _lines(e)) not in _logged:
        _logged.add(which)
        details = f" The details are in {kept.name}." if kept else ""
        _log.error("%s %s.%s", type(e).__name__, place(e), details, exc_info=None if kept else e)
    return kept


def a_bug(kept: Path | None) -> names.Reason:
    """What to say of a bug whose traceback is in this file, or is nowhere when even that could not be written."""
    if kept is None:
        return names.Reason(f"{WRONG} Please report it.", f"{WRONG} Please report it.", cause=names.CRASHED)
    return names.Reason(
        f"{WRONG} Please report it, with the file that has the details.{ai.DETAILS}{ui.short(kept)}",
        f"{WRONG} The details are in {kept.name}.",
        cause=names.CRASHED,
    )


# ---------- the report of a bug ----------


def report(e: BaseException) -> Path | None:
    """The file with the traceback of this error: a new one, or that of an earlier error from the same lines.

    None when it cannot be written, which is tried again after RETRY_AFTER.
    """
    here: dict[str, Path] = e.__dict__  # a run tells of an error before the command ends with it, some lines further up
    lines = _lines(e)
    with _keeping:
        kept = here.get("kept_in") or _kept.get(lines)
        if not (kept and kept.exists()):
            if time.monotonic() - _refused.get(lines, float("-inf")) < RETRY_AFTER:
                return None
            kept = keep({"": e})
        if kept:
            here["kept_in"] = _kept[lines] = kept
        else:
            _refused[lines] = time.monotonic()
        return kept


def _lines(e: BaseException) -> Lines:
    return type(e), *((f.filename, f.lineno) for f in traceback.extract_tb(e.__traceback__))


def keep(errors: Mapping[str, BaseException]) -> Path | None:
    """Write one report with the traceback of each error under its name, or None when that cannot be written."""
    told = [(f"{name}\n\n" if name else "") + "".join(traceback.format_exception(e)) for name, e in errors.items()]
    heading = f"{files.program()} {logs.started_as()}. {logs.versions()}"
    try:
        files.make_dir(saved_files.LOGS)
        kept = _free_name(datetime.now())
        files.write_text(kept, "\n".join([heading, "", *told]))
    except OSError as cannot:
        _log.warning("the details of a bug could not be saved: %s", cannot.strerror or type(cannot).__name__)
        return None
    return kept


def _free_name(now: datetime) -> Path:
    """The name of a new report, with a number at its end when two are written in one second."""
    path, n = saved_files.LOGS / f"crash-{now:%Y-%m-%d-%H%M%S}.log", 1
    while path.exists():
        n += 1
        path = path.with_name(f"crash-{now:%Y-%m-%d-%H%M%S}-{n}.log")
    return path


def place(e: BaseException) -> str:
    """Where in rolecrawl a bug is: the last line of its own that led to it, as in "at line 12 of watch.py"."""
    ours = [f for f in traceback.extract_tb(e.__traceback__) if Path(f.filename).parent == Path(__file__).parent]
    return f"at line {ours[-1].lineno} of {Path(ours[-1].filename).name}" if ours else "outside rolecrawl"


# ---------- what is no bug ----------


def no_bug(e: BaseException) -> names.Reason | None:
    """What to say of an error that a disk gave, or that a note gave by moving or refusing a write. None for any other."""
    if files.disk_full(e):  # a write that finds no room can name no file
        return files.DISK_FULL
    if not isinstance(e, OSError) or not e.filename:
        return None
    path = Path(os.fsdecode(e.filename))
    if e.errno == errno.EIO:
        return names.Reason(
            f"The disk gave an error at {ui.short(path)}, so this stopped. Check that disk or drive, then run it again.",
            "The disk gave an error. Check that disk or drive.",
            cause=names.DISK_ERROR,
        )
    if why := not_readable(path):
        return why
    if folder := refused_folder(e):
        return names.Reason(
            f"{folder} cannot be written to, so rolecrawl cannot save there. Give it back to the user rolecrawl "
            f"runs as, or make it writable, then try again. In a container, see {files.page('deployment.md#folders')}",
            "A folder that rolecrawl saves in cannot be written to. Give it back to the user that rolecrawl runs as.",
            cause=names.NOT_WRITABLE,
        )
    return in_the_vault(e, path)


def not_readable(path: Path) -> names.Reason | None:
    """What to say of a file that is there and that this system does not let rolecrawl read, or None.

    When a folder above the file is shut, the file's own rights change nothing, so it names that folder.
    """
    try:
        path.stat()
        if not path.is_file():
            return None
        with path.open("rb"):
            return None
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as e:
        why, refused = e.strerror or type(e).__name__, e.errno in REFUSED
    shut = next((folder for folder in reversed(path.parents) if not _opens(folder)), None)
    what, it = (
        (f"{ui.short(shut)} cannot be opened", "that folder") if shut else (f"{ui.short(path)} cannot be read", "it")
    )
    fix = f"Give the user that rolecrawl runs as access to {it}, then try again."
    if not refused:
        fix = "Check the drive or the link that it is on, then try again."
    elif sys.platform == "win32":
        fix = f"Another program may have it open. Close it there, or give your account access to {it}, then try again."
    return names.Reason(
        f"{what}: {why}. {fix}",
        f"{ui.shown(shut or path)} cannot be {'opened' if shut else 'read'}: {why}.",
        cause=names.NOT_READABLE,
    )


def _opens(folder: Path) -> bool:
    try:
        return os.access(folder, os.X_OK) or not folder.is_dir()
    except OSError:  # one above it is shut, and is named in its place
        return True


def refused_folder(e: OSError) -> Path | None:
    """The one of rolecrawl's own folders that this system would not let it write in, if that is what `e` says."""
    if e.errno not in REFUSED or not e.filename:
        return None
    own = (files.user_dir(), saved_files.DATA, saved_files.STATE, saved_files.CACHE)
    path = Path(os.fsdecode(e.filename))
    # A folder that could not be made can be one above them, as /data/state is above /data/state/rolecrawl.
    if not any(path == o or o in path.parents or path in o.parents for o in own):
        return None
    return next((p for p in (path, *path.parents) if p.is_dir()), path)


def in_the_vault(e: OSError, path: Path) -> names.Reason | None:
    """What to say of a note or a document that moved, that another program holds, or whose drive gave an error.

    None when `path` is in neither of your folders, or when the error is of rolecrawl's own making.
    """
    try:
        cfg = files.read_toml(files.config_path())
        yours = [files.expanded(str(folder)) for name in ("vault", "documents_dir") if (folder := cfg.get(name))]
    except (OSError, SystemExit):
        return None
    inside = next(
        (path.relative_to(folder) for folder in yours if folder.is_absolute() and folder in path.parents), None
    )
    if inside is None:
        return None
    called = ui.shown("/".join(inside.parts[-2:]))  # an alert names a role and its note, and never where your vault is
    if isinstance(e, FileNotFoundError):
        return names.Reason(
            f"{ui.short(path)} was moved, renamed or deleted while rolecrawl was using it, so this stopped. Run it again.",
            f"{called} was moved, renamed or deleted while rolecrawl was using it.",
            cause=names.NOTE_CHANGED,
        )
    if e.errno == errno.EBUSY:  # vault_files.NoteChangedError, or a write that was cut off and is not finished yet
        return names.Reason(
            f"{ui.short(path)} was being changed by another program, so it was left as it is and this stopped. "
            "Wait a moment, then run it again.",
            f"{called} was being changed by another program, so it was left as it is.",
            cause=names.NOTE_CHANGED,
        )
    if e.errno in REFUSED:
        return names.Reason(
            f"{ui.short(path)} cannot be written to, so this stopped. Another program may have it open, or it belongs to "
            "another user. Close it there or make it writable, then run this again.",
            f"{called} cannot be written to. Another program may have it open, or it belongs to another user.",
            cause=names.NOT_WRITABLE,
        )
    # Windows gives EINVAL for each error of a drive that has no number of its own, and elsewhere it is a wrong name
    if e.errno is None or e.errno in OURS or (e.errno == errno.EINVAL and sys.platform != "win32"):
        return None
    words = os.strerror(e.errno)  # never the error's own, which can hold anything
    return names.Reason(
        f"{ui.short(path)} could not be used, as the drive that it is on gave an error: {words}. Check that drive, then "
        "run this again.",
        f"{called} could not be used: {words}. Check the drive that it is on.",
        cause=names.DISK_ERROR,
    )
