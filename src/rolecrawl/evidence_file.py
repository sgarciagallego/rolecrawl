"""Your evidence file: read whole, or a stop that says what it lacks."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from . import files, names, ui
from .settings_file import Config


def missing(evidence: Path) -> str:
    """What to say when your evidence file is not where the settings say."""
    return (
        f"evidence_file in config.toml names {ui.short(evidence)}, and there is no file there. Correct the path, or run "
        f"{files.program()} init to make a new one to fill in."
    )


def unfilled_evidence(cfg: Config) -> list[str]:
    """The template's [placeholders] still in the evidence file: with these left in, every review judges nothing."""
    evidence = Path(cfg["evidence_file"])
    if not evidence.is_file():
        why = names.Reason(
            missing(evidence),
            f"Your evidence file is not where config.toml says. Correct evidence_file, or run {files.program()} init to make "
            "a new one.",
            cause=names.EVIDENCE,
        )
        sys.exit(why)
    template = set(re.findall(r"\[[^\]\n]{4,}\]", files.find("templates/Evidence.md").read_text(encoding="utf-8")))
    yours = files.own_text(evidence)
    return sorted(p for p in template if p in yours)


def stop_for_unfilled_evidence(cfg: Config, then: str = "") -> None:
    """Stop while the evidence file still has three or more of the template's placeholders. `then` ends the alert."""
    if (left := unfilled_evidence(cfg)) and len(left) >= 3:
        why = names.Reason(
            f"{ui.short(Path(cfg['evidence_file']))} still has {len(left)} of the template's placeholders in "
            f"square brackets, such as {min((p for p in left if len(p) >= 10), key=len, default=left[0])}. Every advert is "
            f"rated against this file. {names.UNCHANGED} Replace them with your own facts first. To start the file from your "
            f"CV instead, run {files.program()} init --from <your CV>.",
            f"Your evidence file still has {len(left)} placeholders. Replace them with your own facts. {then}".strip(),
            cause=names.EVIDENCE,
        )
        sys.exit(why)


def read_evidence(path: Path) -> str:
    """The text of your evidence file, or a stop that says how to make one."""
    if not path.is_file():
        raise SystemExit(names.Reason(missing(path), cause=names.EVIDENCE))
    return files.own_text(path)
