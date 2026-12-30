"""The last failure of each command and of each AI, in last-failures.json, until that one works again (decision 0093).

`status` shows them, and `doctor` an AI that refused your account. Each has its time, the name of its cause (names.cause)
and rolecrawl's own words, so nothing here ever quotes an AI. An AI that refused your account has that kept beside its
last failure: a network that is down later says nothing of the account. A failure that cannot be saved is left out: what
stopped a command matters more than a record of it, so nothing here raises.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from datetime import date, datetime
from typing import Any, NamedTuple

from . import saved_files

FILE = "last-failures.json"
COMMANDS, AIS, REFUSALS = "commands", "ais", "refusals"  # the last are of an AI too: when it last refused your account
SINCE = "logs_kept_since"  # the day of the update from which logs are cut (logs.GRACE)
WAIT = 5.0  # seconds for the lock on the shared files: a command never waits a minute for this


class Failure(NamedTuple):
    """One that has not been followed by a success."""

    at: datetime
    cause: str
    words: str


def read() -> dict[str, dict[str, Failure]]:
    """Each last failure, by COMMANDS, AIS or REFUSALS and then by name. An entry in another form than rolecrawl's is left out."""
    found: dict[str, dict[str, Failure]] = {COMMANDS: {}, AIS: {}, REFUSALS: {}}
    kept = _load()
    for kind, failures in found.items():
        entries = kept.get(kind)
        for name, entry in entries.items() if isinstance(entries, dict) else ():
            with suppress(KeyError, TypeError, ValueError, OverflowError):
                at = datetime.fromisoformat(entry["at"]).astimezone().replace(tzinfo=None)  # as `status` has its times
                failures[name] = Failure(at, str(entry["cause"]), str(entry["words"]))
    return found


def failed(kind: str, name: str, cause: str, words: str, at: datetime | None = None) -> None:
    """Keep this as the last failure of a command or an AI, in place of the one before. `at` is now unless it is given."""
    entry = {"at": in_full(at) if at else now(), "cause": cause, "words": words}
    _change(lambda kept: kept | {kind: _entries(kept, kind) | {name: entry}})


def worked(kind: str, name: str) -> None:
    """Forget the last failure of a command or an AI, as it has worked since."""
    kinds, held = (AIS, REFUSALS) if kind == AIS else (kind,), _load()
    if any(name in _entries(held, each) for each in kinds):  # no lock and no write for an AI that has not failed
        _change(lambda kept: kept | {k: {n: e for n, e in _entries(kept, k).items() if n != name} for k in kinds})


def since(today: date) -> date:
    """The day from which logs are kept for a time and then cut. It is today when no day is kept, or one still to come."""
    with suppress(TypeError, ValueError):
        if (kept := date.fromisoformat(_load().get(SINCE, ""))) <= today:
            return kept
    keep_since(today)  # a day ahead was saved while the clock was wrong, and no log would be cut until then
    return today


def keep_since(day: date) -> None:
    _change(lambda kept: kept | {SINCE: day.isoformat()})


def now() -> str:
    return in_full(datetime.now())


def in_full(at: datetime) -> str:
    """A time with its offset, as every log has it."""
    return at.astimezone().isoformat(sep=" ", timespec="seconds")


def _entries(kept: dict[str, Any], kind: str) -> dict[str, Any]:
    entries = kept.get(kind)
    return entries if isinstance(entries, dict) else {}


def _load() -> dict[str, Any]:
    """What the file holds, or nothing when it cannot be read."""
    with suppress(OSError):
        return dict(saved_files.load_state(FILE, {}))
    return {}


def _change(change: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
    """Save what `change` makes of the file. One that is damaged is started again (saved_files.FETCHED_AGAIN)."""
    with suppress(OSError, saved_files.StateBusyError), saved_files.locked(WAIT):
        saved_files.update_state(FILE, change, {})
