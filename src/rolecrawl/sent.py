"""What you sent is kept for keep_sent_days after you applied, and then goes to the bin (decision 0089).

The watcher and a run call put_away() every day, before the bin is emptied, so it takes your files away by itself. It is
for the CV and cover letter of a role in Applied or Rejected, or in Archive, with a date in `applied`. Wherever it is not
sure of that, of the date or of whose a file is, the file stays: a test in tests/test_sent.py holds each such case.

Nothing here deletes a file. binned.put() moves it, and the bin deletes nothing of it before the Log and the alert have
said so (binned.finish). What a stop cuts off before that is put right at a later look.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from contextlib import suppress
from datetime import date, datetime
from pathlib import Path
from typing import Any

from . import binned, cards, files, layout, names, notify, publish, roles, saved_files, ui, vault_files
from .index_note import Role
from .settings_file import Config

log = logging.getLogger(__name__)
SAID = "you sent the CV and cover letter longer ago than you keep them"  # how the line in the Log begins, which says that they went once
# In that line, the names of the two folders in the bin: the role's, and the one that begins with the time
_WENT = re.compile(
    rf"{SAID}[^\n]*?[/\\]([^/\\\n]+)[/\\]([0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}-[0-9]{{6}}) {binned.SENT_DRAFT}", re.I
)
OVER = (names.APPLIED, names.REJECTED)  # on the board, only these: in Interviewing or Offer you still need them
OVER_IN_ARCHIVE = (*OVER, names.NOT_APPLYING)  # any other was typed there, and may say that you need them


def put_away(cfg: Config) -> None:
    """Put what you sent more than keep_sent_days ago in the bin, say so in each role's Log, and send one alert.

    Once a day, whoever calls it. As in binned.empty(), it has to have been due at the look before this one too, so a
    clock that is wrong for a moment moves nothing. It never raises: what goes wrong is logged, and tried again the next
    day. Without the setting, or with 0, it only puts right what a stop had cut off.
    """
    days = cfg.get("keep_sent_days")
    if not isinstance(days, int) or isinstance(days, bool):
        days = 0
    gone: list[tuple[str, binned.Item]] = []
    try:
        before = None
        if days > 0:
            before = binned.look_before(binned.SENT)
        else:
            binned.forget_look(binned.SENT)
        cut_off = binned.unfinished(cfg)
        if before is None and not cut_off:
            return
        homes = _homes(cfg)
        for item in cut_off:
            if name := _put_right(cfg, item, homes):
                gone.append((name, item))
        if before:
            without = _without_documents(cfg, homes)
            for home, sharing in homes.items():
                if aside := _put_in_bin(cfg, home, sharing, days, before, without):
                    gone.append((home.name, aside))
    except (OSError, ValueError, SystemExit, saved_files.StateBusyError) as e:  # the vault being away is an OSError
        log.warning("what you sent was not all looked at today: %s", e)
    if gone:
        notify.sent_binned(cfg, [(name, item.until) for name, item in gone])
    for _, item in gone:
        with suppress(OSError):  # still unfinished then, so the next look says it again
            binned.finish(item.folder)


def _homes(cfg: Config) -> dict[Path, list[Role]]:
    """Each documents folder, with every role whose documents can be in it.

    A second role of a name goes to Archive with a date after it, and its documents can be under the name alone. So
    with documents_dir two roles can share a folder, and on Windows and macOS so can two names that differ only in case.
    A role whose Index note is missing or cannot be read may still need what is there, so all that it could share is
    left out. One that is left alone is there as any other: it can hold documents back, and nothing is done to its own.
    """
    homes: dict[Path, list[Role]] = {}
    sharing: dict[tuple[Any, ...], list[Role]] = {}
    unread: dict[tuple[Any, ...], str] = {}

    def left_out(index: Path, why: BaseException) -> None:
        name = files.utf8_safe(index.parent.name)
        log.warning("what you sent for %s stays, as its Index note could not be read: %s", name, why)
        unread.update(dict.fromkeys(map(_as_one, _places(cfg, index)), ""))

    for role in publish.tracked_roles(cfg, on_error=left_out, download=False):
        for home in _places(cfg, role.index):
            homes[home] = sharing.setdefault(_as_one(home), [])
            homes[home].append(role)
    if cfg.get("apps_dir"):
        for folder in (p for top in (cfg["roles_dir"], roles.archive_dir(cfg)) if top.is_dir() for p in top.iterdir()):
            index = folder / f"{roles.INDEX}.md"
            if folder.is_dir() and not index.exists():  # half synced, or named by hand
                for home in _places(cfg, index):
                    unread.setdefault(_as_one(home), binned.where(cfg, folder))
    for home in [home for home in homes if _as_one(home) in unread]:
        if (folder := unread[_as_one(home)]) and any(_has_documents(cfg, role, [home]) for role in homes[home]):
            log.warning("what you sent for %s stays, as %s has no Index note and may be about it", home.name, folder)
        del homes[home]
    return homes


def _left_alone(role: Role) -> bool:
    """Whether nothing is written or moved for this role, as its folder needs another name (roles.is_utf8)."""
    return not roles.is_utf8(role.index.parent)


def _as_one(home: Path) -> tuple[Any, ...]:
    """The same for two paths to one folder, as "Acme" and "ACME" are on Windows and macOS, and not on Linux."""
    try:
        there = home.stat()
    except OSError:  # most often as it does not exist
        return home.parent, binned.folded(home.name)
    return (there.st_dev, there.st_ino) if there.st_ino else (home.parent, binned.folded(home.name))


def _places(cfg: Config, index: Path) -> list[Path]:
    """Where the documents of the role with this Index note can be."""
    if not cfg.get("apps_dir"):
        return [index.parent]
    name = index.parent.name
    first = re.sub(f"{binned.DATE_ADDED}$", "", name)
    return [roles.documents_folder(cfg, n) for n in dict.fromkeys([name, first])]


def _put_right(cfg: Config, item: binned.Item, homes: Mapping[Path, Sequence[Role]]) -> str:
    """Put right what a stop cut off. Returns the role's name when its files are in the bin to stay, or "".

    Once a Log has said so, the others say it as well. Before that, every file goes back to where it was, and the look
    of today decides about it as about any other.
    """
    try:
        home, theirs = _whose(cfg, item.folder, homes)
        silent = [role for role in theirs if item.folder.name not in _log_of(role)]
        if len(silent) == len(theirs):
            binned.take_back(item.folder, home)
            return ""
        said = [_say(cfg, role, item) for role in silent]
        return item.folder.parent.name if all(said) and binned.holds_files(item.folder) else ""
    except (binned.BinError, OSError, ValueError) as e:
        with suppress(OSError):
            if binned.holds_files(item.folder):  # not once you have moved them out
                log.warning("a stop left what you sent in %s: %s", binned.where(cfg, item.folder), e)
        return ""


def _whose(cfg: Config, item: Path, homes: Mapping[Path, Sequence[Role]]) -> tuple[Path, list[Role]]:
    """The documents folder that an unfinished folder of the bin came from, as it is called now, and its roles.

    They are known by their adverts, as you may have renamed or archived one since, and another can have its name now.
    Raises BinError unless every one of them is found, none is left alone, and the folder is certain.
    """
    adverts = binned.adverts_of(item)
    for top in (cfg["roles_dir"], roles.archive_dir(cfg)):
        if (its := top / item.parent.name) not in homes and its.is_dir() and binned.is_of(cfg, item, its):
            raise binned.BinError(
                f"The Index note in {binned.where(cfg, its)}, where they were, cannot be read. Check that it is there."
            )
    every = {home: [r for r in those if cards.advert_in(r.text) in adverts] for home, those in homes.items()}
    same = {home: those for home, those in every.items() if binned.is_of(cfg, item, home)}
    for among in (same, every):  # two roles can have one advert, as when you added it again
        places = [home for home, those in among.items() if those]
        theirs = {r.index: r for home in places for r in among[home]}
        if "" not in adverts and adverts == {cards.advert_in(r.text) for r in theirs.values()}:
            was = roles.documents_folder(cfg, item.parent.name)
            if cfg.get("apps_dir") and was.is_dir():  # renaming a role leaves this one as it is
                places = [was]
            if odd := next(filter(_left_alone, theirs.values()), None):
                raise binned.BinError(names.short(roles.why_left_alone(odd.name)))
            if len(places) == 1:
                return places[0], list(theirs.values())
    raise binned.BinError(
        "It is not certain which role they are of, or its note cannot be read. They are not deleted. If you want them, "
        "move them out."
    )


def _drafted(cfg: Config, role: Role) -> set[str]:
    """The names a draft gives the documents of this role."""
    return set(roles.drafted_names(cfg["applicant_name"], role.get("company") or role.name))


def _has_documents(cfg: Config, role: Role, homes: Sequence[Path]) -> bool:
    """Whether one of these folders has documents with the names that a draft gives the role's."""
    with suppress(OSError):
        return any(binned.drafts_in(home, _drafted(cfg, role)) for home in homes)
    return False


def _without_documents(cfg: Config, homes: Mapping[Path, Sequence[Role]]) -> list[Role]:
    """The roles you applied for with no documents where theirs would be. One left alone may be one, whatever it says.

    With documents_dir, a role you rename leaves them in the folder of its old name, where they can pass for those of
    an archived role.
    """
    if not cfg.get("apps_dir"):
        return []
    every = {role.index: role for those in homes.values() for role in those}.values()
    sent = [
        role for role in every if role.get("status") in names.SENT or _day(role.get("applied")) or _left_alone(role)
    ]
    return [role for role in sent if not _has_documents(cfg, role, _places(cfg, role.index))]


def _put_in_bin(
    cfg: Config, home: Path, sharing: Sequence[Role], days: int, before: date, without: Sequence[Role]
) -> binned.Item | None:
    """Move what you sent from one documents folder to the bin when its days are over, and return where it is now.

    All of it goes or none does. It goes once: what you take out of the bin and put back is what you want to keep.
    A role that is left alone keeps what is its own, however old, as its Log cannot say where it went. It keeps what
    may be its own from an archived role too.
    """
    if any(map(_left_alone, sharing)):
        return None
    drafted = set[str]().union(*(_drafted(cfg, role) for role in sharing))
    try:
        found = _not_gone_before(cfg, home, binned.drafts_in(home, drafted), sharing)
        if not found:
            return None
        changed = max(map(_changed, found)).date()

        def over(role: Role) -> bool:
            since = _kept_since(role, changed)
            return since is not None and (before - since).days >= days

        if not all(map(over, sharing)):
            return None
        if all(role.archived for role in sharing):  # one on the board has this name, so they are its own
            there = {binned.folded(p.name) for p in found}
            named = [r for r in without if there & set(map(binned.folded, _drafted(cfg, r)))]
            may_be = [files.utf8_safe(r.name) for r in named if _left_alone(r) or not over(r)]
            if may_be:
                log.warning(
                    "what you sent for %s stays, as it may be that of %s, which has none. If it is not, move it to the "
                    "bin or delete it yourself",
                    home.name,
                    may_be[0],
                )
                return None
        if any(_changed(role.index).date() >= before for role in sharing):  # you may be at it
            return None
        binned.stop_if_held(found)
        why = f"You sent these more than {ui.counted(days, 'day')} ago, which is keep_sent_days in config.toml."
        adverts = {cards.advert_in(role.text) for role in sharing}
        aside = binned.put(cfg, home, binned.SENT_DRAFT, why, found, unfinished=adverts)
        said = [_say(cfg, role, aside) for role in sharing]
        if not any(said):
            binned.take_back(aside.folder, home)
        if not all(said):  # the next look has the others say it, before the alert and before the days start
            return None
    except (binned.BinError, files.PathTooLong, OSError, ValueError, OverflowError) as e:  # a file can have any date
        log.warning("what you sent for %s stays for now, and is tried again tomorrow: %s", home.name, e)
        return None
    for earlier in {p.parent for p in found} - {home}:
        with suppress(OSError):
            earlier.rmdir()
            earlier.parent.rmdir()  # only when they hold nothing else
    log.info("what you sent for %s more than %s ago went to the bin", home.name, ui.counted(days, "day"))
    return aside


def _changed(path: Path) -> datetime:
    """When a file was last changed."""
    return datetime.fromtimestamp(path.stat().st_mtime)


def _not_gone_before(cfg: Config, home: Path, found: Sequence[Path], sharing: Sequence[Role]) -> list[Path]:
    """These documents without those that went to the bin before, as a role's Log says, and that you put back.

    A folder of them counts as one: its files have not changed since they went. Raises BinError when a Log cannot be
    read, or could not say where they are now.
    """
    went = max((_went(cfg, home, role) for role in sharing), default=datetime.min)
    if went == datetime.min:
        return list(found)
    newer = {p.parent for p in found if _changed(p) > went}
    return [p for p in found if p.parent in newer]


def _went(cfg: Config, home: Path, role: Role) -> datetime:
    """When the role's documents last went from `home` to the bin, by its Log. The first time there is when it says none.

    A restored role can have two folders of them, and a line about the other one says nothing of this.
    """
    text = _log_of(role)
    other = {binned.folded(p.name) for p in _places(cfg, role.index)} - {binned.folded(home.name)}
    lines = _WENT.findall(text)
    times = [datetime.strptime(at, binned.STAMP) for name, at in lines if binned.folded(name) not in other]
    if len(lines) < text.casefold().count(SAID.casefold()):  # a line you changed: then any of them may have gone
        return datetime.max
    return max(times, default=datetime.min)


def _log_of(role: Role) -> str:
    """The note with the role's Log, or "" when there is none. Raises BinError when it cannot be read or written."""
    note = role.index.with_name(f"{roles.APPLICATION}.md")
    if files.in_cloud(note):
        raise binned.BinError(f"{note.name} is only in the cloud. Open it, so that it is downloaded.")
    binned.stop_if_it_cannot_say(note)
    return files.note_text(note) if note.is_file() else ""


def _kept_since(role: Role, changed: date) -> date | None:
    """The day the days count from, or None when the role keeps its documents whatever their age.

    It is the latest of three, so a year mistyped in `applied` takes nothing early. A sync tool can make a file look
    newer than it is, and then it only stays longer.
    """
    applied = _day(role.get("applied"))
    if applied is None or role.get("status") not in (OVER_IN_ARCHIVE if role.archived else OVER):
        return None
    return max(applied, _day(role.get("found")) or applied, changed)


def _day(text: str) -> date | None:
    """The date a property begins with, or None when it has none."""
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _say(cfg: Config, role: Role, aside: binned.Item) -> bool:
    """Say in a role's Log where its documents are, and take the links to them out of the same note. Whether it did.

    With no documents_dir, an archived role's documents are not where the note looks for them. So the links stay there.
    """
    folder = role.index.parent
    listed = cfg.get("apps_dir") or not role.archived
    line = f"{SAID}, so they are in the bin, `{binned.where(cfg, aside.folder)}`. {aside.until}."
    try:
        vault_files.change_note(
            folder / f"{roles.APPLICATION}.md",
            lambda now: layout.with_log_line(cfg, folder, now, line) if listed else layout.log_line(now, line),
            make=True,
        )
    except (OSError, ValueError, SystemExit) as e:
        log.warning("the Log of %s could not be written: %s", role.name, e)
        return False
    return True
