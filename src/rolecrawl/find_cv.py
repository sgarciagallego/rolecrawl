"""Looks for your CV among the names of your files, only when you ask for it (decision 0095).

It reads names and dates, and opens no file. A name that would act on the terminal is left out. It looks in Documents, Downloads and Desktop and the folders directly in
them, or in the profile folder of the container. Nothing that it lists is saved or sent anywhere.
"""

from __future__ import annotations

import os
import re
import stat
import sys
import time
import unicodedata
import uuid
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from . import screen, systems, ui

# The kinds that a CV comes in. A Pages file and a Google Docs link are listed too: picking one says how to export it.
KINDS = (".docx", ".doc", ".pdf", ".odt", ".rtf", ".md", ".txt", ".html", ".htm", ".xhtml", ".pages", ".gdoc")
# What a CV is called, without accents. A word counts when no letter stands beside it, but Chinese has no spaces.
WORDS = ("cv", "resume", "curriculum", "lebenslauf", "zyciorys", "curriculo", "meritforteckning", "biodata")
CHINESE = ("简历", "履历")
MOST = 10  # files listed
SECONDS = 5.0  # how long the search may take
FOLDERS = ("Documents", "Downloads", "Desktop")
XDG = dict(zip(("XDG_DOCUMENTS_DIR", "XDG_DOWNLOAD_DIR", "XDG_DESKTOP_DIR"), FOLDERS, strict=True))
# The same three on Windows, where OneDrive can move them: https://learn.microsoft.com/en-us/windows/win32/shell/knownfolderid
KNOWN_FOLDERS = (
    "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "374DE290-123F-4565-9164-39C4925E467B",
    "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
)


@dataclass(frozen=True)
class Found:
    """What a search came to."""

    files: list[Path]  # the likeliest first
    looked: list[Path]
    refused: list[Path]  # folders that could not be opened
    stopped: bool = False  # whether the time was up before all was read


def find(name: str) -> Found:
    """The files that may be your CV. `name` is the one on your account, or "".

    Those named like a CV, or with your name, come first, and each group has the newest first.
    """
    time_left = _Time(SECONDS)
    looked = folders()
    refused: list[Path] = []
    files: list[tuple[Path, float]] = []
    yours = [_plain(word) for word in (name or _windows_name()).replace(",", " ").split()]
    for folder in looked:
        files += _listed(folder, time_left, refused, deeper=True)
    ranked = sorted(files, key=lambda f: (not _named(f[0].stem, yours), -f[1]))
    return Found([path for path, _ in ranked[:MOST]], looked, refused, time_left.ran_out)


class _Time:
    """The time a search has. What it takes to open a folder is left out: a Mac asks your permission then, and waits."""

    def __init__(self, seconds: float) -> None:
        self.until, self.ran_out = time.monotonic() + seconds, False

    def up(self) -> bool:
        self.ran_out = self.ran_out or time.monotonic() > self.until
        return self.ran_out


def nothing(found: Found) -> str:
    """What to say when a search found no file: where it looked, and what to do."""
    said = f"No CV was found. rolecrawl looked in {_and(found.looked)}."
    return " ".join(filter(None, (said, missed(found), "Type the path of your file.")))


def missed(found: Found) -> str:
    """What the search could not read, or ""."""
    said = [f"It could not open {_and(found.refused)}."] if found.refused else []
    if found.stopped:
        said.append("The search took too long, so it stopped early.")
    return " ".join(said)


def _and(folders: list[Path]) -> str:
    names = [ui.short(folder) for folder in folders]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names) or "no folder"


def folders() -> list[Path]:
    """Where to look. A folder that is your whole home folder is left out."""
    if systems.in_image():
        return [Path("/profile")]
    home = Path.home()
    if systems.system() == "win32":
        named = [_known(folder) or home / usual for folder, usual in zip(KNOWN_FOLDERS, FOLDERS, strict=True)]
    else:
        given = _user_dirs() if systems.system() == "linux" else {}
        named = [given.get(usual, home / usual) for usual in FOLDERS]
    return [folder for folder in dict.fromkeys(named) if folder.resolve() != home.resolve()]


def _user_dirs() -> dict[str, Path]:
    """The folders that user-dirs.dirs names, read as data and never run as the script it looks like."""
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    out: dict[str, Path] = {}
    with suppress(OSError):
        for line in (config / "user-dirs.dirs").read_text(encoding="utf-8", errors="replace").splitlines():
            if (m := re.fullmatch(r'\s*(XDG_\w+_DIR)="((?:\\.|[^"\\])*)"\s*', line)) and m[1] in XDG:
                value = re.sub(r"\\(.)", r"\1", m[2])
                if value == "$HOME" or value.startswith(("$HOME/", "/")):  # the only two that it may hold
                    out[XDG[m[1]]] = Path(value.replace("$HOME", str(Path.home()), 1))
    return out


def _known(folder: str) -> Path | None:
    """Where Windows has this known folder, or None."""
    if sys.platform == "win32":
        import ctypes

        given = ctypes.c_wchar_p()
        wanted = ctypes.create_string_buffer(uuid.UUID(folder).bytes_le)
        try:
            if not ctypes.windll.shell32.SHGetKnownFolderPath(wanted, 0, None, ctypes.byref(given)) and given.value:
                return Path(given.value)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(given)
    return None


def _windows_name() -> str:
    """The full name on your Windows account, or "" elsewhere and where it has none."""
    if sys.platform == "win32":
        import ctypes

        size = ctypes.c_ulong(256)
        given = ctypes.create_unicode_buffer(size.value)
        if ctypes.windll.secur32.GetUserNameExW(3, given, ctypes.byref(size)) and " " in given.value:  # NameDisplay
            return given.value
    return ""


def _listed(folder: Path, time_left: _Time, refused: list[Path], deeper: bool) -> Iterator[tuple[Path, float]]:
    """Each file of a CV's kind in `folder`, and when it was changed. Hidden files and links to folders are left out."""
    if time_left.up():
        return
    try:
        opening = time.monotonic()
        try:
            listing = os.scandir(folder)
        finally:  # also when the answer to the Mac was no
            time_left.until += time.monotonic() - opening
        with listing as items:
            for item in items:
                if time_left.up():
                    return
                with suppress(OSError):  # gone meanwhile, or a link that leads nowhere
                    if item.name.startswith(".") or not screen.shown(item.name) or _hidden(item):
                        continue
                    package = item.name.lower().endswith(".pages")  # a folder on some disks
                    if item.is_dir(follow_symlinks=False) and not package:
                        if deeper and not item.is_junction():
                            yield from _listed(Path(item.path), time_left, refused, deeper=False)
                    elif Path(item.name).suffix.lower() in KINDS and (package or item.is_file()):
                        yield Path(item.path), item.stat().st_mtime
    except FileNotFoundError:
        return
    except OSError:
        refused.append(folder)


def _hidden(item: os.DirEntry[str]) -> bool:
    """Whether Windows hides it. Elsewhere a dot before the name does."""
    attributes = getattr(item.stat(follow_symlinks=False), "st_file_attributes", 0)
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0))


def _plain(text: str) -> str:
    """Without capitals and accents, so that "Résumé" is "resume"."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


def _named(stem: str, yours: list[str]) -> bool:
    """Whether the name of a file says that it is a CV, or holds all of your name."""
    plain = _plain(stem)

    def alone(word: str) -> bool:
        return bool(re.search(rf"(?<![^\W\d_]){re.escape(word)}(?![^\W\d_])", plain))

    return any(map(alone, WORDS)) or any(word in plain for word in CHINESE) or (bool(yours) and all(map(alone, yours)))
