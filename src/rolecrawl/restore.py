"""Bring an archived role back to the board, as Shortlisted."""

from __future__ import annotations

import errno
from pathlib import Path

from . import binned, cards, draft, files, names, roles, ui, vault_files, yaml_text
from .settings_file import Config, config


def restore(cfg: Config, name: str) -> Path:
    """Bring an archived role back to the board, as Shortlisted. `name` is, or uniquely contains, its folder's name."""
    hits = [d for d in sorted(roles.archive_dir(cfg).glob("*")) if d.is_dir() and name.lower() in d.name.lower()]
    exact = [d for d in hits if d.name.lower() == name.lower()]
    if not (exact or len(hits) == 1):
        raise ui.no_match(name, hits, roles.archive_dir(cfg), "archived role")
    folder = (exact or hits)[0]
    if not roles.is_utf8(folder):
        raise SystemExit(
            f"{ui.shown(folder)} cannot be restored, as the name of its folder is not UTF-8 text and no note "
            f"can link to it. Rename the folder in Archive/, then run {files.program()} restore again."
        )
    target = Path(cfg["roles_dir"]) / folder.name
    if target.exists():
        raise _taken(target)
    index = folder / f"{roles.INDEX}.md"
    text = files.note_text(index)
    vault_files.stop_if_cut(index, vault_files.held(index))  # it has no status to go by then
    was = yaml_text.frontmatter(text, "status")
    try:  # out of Archive, nothing else says that you may have applied for it
        binned.mark_restored(cfg, folder)
    except OSError as e:
        raise SystemExit(binned.not_marked(cfg, folder, e, "the role was not restored")) from e
    cards.restored(folder.name, text)
    try:
        # The status first: back on the board as Not applying, it would be archived again within seconds.
        ours = draft.set_status(index, names.SHORTLISTED, only_from=was)
        if ours:
            _move_back(folder, target)
    except BaseException:  # Ctrl+C too
        _put_back(index, text, target)
        raise
    if not ours:
        raise SystemExit(f"{ui.shown(folder)} changed while it was being restored. Run this again.")
    return target


def _taken(target: Path) -> SystemExit:
    """The stop for a role whose name another one has on the board."""
    return SystemExit(
        f"Your tracker's Roles folder already has {ui.shown(target)}, so the archived one cannot be restored over it. "
        "Rename or remove one of the two folders, then restore again."
    )


def _has_moved(folder: Path, target: Path) -> bool:
    # In this order, as Windows can say "not found" for a drive that has gone: the target is not found either then
    return files.is_gone(folder) and files.is_there(target)


def _move_back(folder: Path, target: Path) -> None:
    """Move a role's folder from Archive to the board, or stop with what to do about it."""
    try:
        roles.move(folder, target)
    except roles.BusyError:
        raise SystemExit(
            f"{ui.shown(folder)} could not be moved back: a file in it is open in another program. "
            f"Close it and run {files.program()} restore again."
        ) from None
    except OSError as e:
        if _has_moved(folder, target):  # a network drive can make a move and then refuse it (rename(2), Bugs)
            return
        if files.is_there(target):  # a sync tool made it meanwhile
            raise _taken(target) from e
        if files.disk_full(e) or e.errno in (errno.EIO, errno.EBUSY):  # cli.py says what to do about these
            raise
        raise SystemExit(
            f"{ui.shown(folder)} could not be moved from {ui.short(folder.parent)} to {ui.short(target.parent)}: "
            f"{e.strerror or e}. Check that both folders are there, and on the same drive. Check also that you can "
            f"write to them and to {ui.shown(folder)}. Then run {files.program()} restore again."
        ) from e


def _put_back(index: Path, before: str, target: Path) -> None:
    """Give a role that a stop left in Archive the status it had, unless you have changed it since.

    It is written as in `before`, the text of the note until then. When that fails, say which status to set by hand. It
    never raises, so you still hear what stopped the restore.
    """
    was = yaml_text.frontmatter(before, "status")
    try:
        if not _has_moved(index.parent, target) and not draft.set_status(
            index, was, only_from=names.SHORTLISTED, also=lambda now: yaml_text.as_in(before, now, "status")
        ):
            # A note cut short has no status to compare, and is Shortlisted once it is made whole
            vault_files.stop_if_cut(index, vault_files.held(index))
    except (OSError, SystemExit, KeyboardInterrupt) as e:
        why = f" ({e.strerror})" if isinstance(e, OSError) and e.strerror else ""
        by_hand = f'to "{yaml_text.read(before, "status") or was}" yourself, in {ui.short(index)}.'
        todo = f"Set it {by_hand}"
        if vault_files.is_unfinished(index):  # finish_writes leaves a note alone that you changed since
            todo = (
                f"Its note was cut short, so run {files.program()} restore again before you edit it. That makes the "
                f"note whole first. If the role is still in Archive after that, set its status {by_hand}"
            )
        ui.warn(f"The status that {ui.shown(index.parent)} had in Archive could not be put back{why}. {todo}")


def main() -> None:
    """./rolecrawl restore "<Company>": bring a role back from Archive/ to the board, as Shortlisted."""
    ap = ui.parser(
        f"Bring a role you moved to {names.NOT_APPLYING} back to the board, as {names.SHORTLISTED}.",
        [f'{files.program()} restore "Acme"'],
    )
    ap.add_argument("role", help="a company's name, or any unique part of the archived role's folder name")
    args = ap.parse_args()
    cfg = config()
    roles.stop_without_vault(cfg)
    target = restore(cfg, args.role)
    ui.ok(f"Restored {ui.shown(target)}", f"it is back on the board under {names.SHORTLISTED}")
