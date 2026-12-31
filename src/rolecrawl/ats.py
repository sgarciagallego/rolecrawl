"""The applicant tracking systems (ATS) whose job boards rolecrawl reads, and the file that reads each."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable

from . import (
    ats_ashby,
    ats_breezy,
    ats_greenhouse,
    ats_hibob,
    ats_lever,
    ats_personio,
    ats_pinpoint,
    ats_recruitee,
    ats_smartrecruiters,
    ats_teamtailor,
    ats_workable,
    ats_workday,
    careers_pages,
    log_lines,
)
from .job_boards import slug_ok
from .listings import Job
from .sites import name_in_log

log = logging.getLogger(__name__)
# An address where the name of a job board belongs. "bolt/../x" is a mistyped name, and is shown whole.
ADDRESS = re.compile(r"//|[@?#\\]|^[^/]*\.[^/]*/")

# The reader for each ATS a company board can be on; careers pages are read by careers_pages.py.
READERS: dict[str, Callable[[str], list[Job]]] = {
    "greenhouse": ats_greenhouse.read,
    "ashby": ats_ashby.read,
    "lever": ats_lever.read,
    "workable": ats_workable.read,
    "recruitee": ats_recruitee.read,
    "pinpoint": ats_pinpoint.read,
    "smartrecruiters": ats_smartrecruiters.read,
    "workday": ats_workday.read,
    "teamtailor": ats_teamtailor.read,
    "personio": ats_personio.read,
    "hibob": ats_hibob.read,
    "breezy": ats_breezy.read,
}


def board(entry: dict[str, str]) -> list[Job]:
    """Every listing on one company's job board, read by the reader for its ATS.

    Raises SourceDownError when the board gives no answer, and ValueError when no reader knows its ATS, or its slug is
    one its ATS could never have (`job_boards.slug_ok`): the slug becomes part of the address, and could otherwise
    point it at another host.
    """
    ats, s = entry["ats"], entry["slug"]
    if ats == "careers":
        return careers_pages.careers_page(s, entry.get("name", ""))
    if not slug_ok(entry):
        why = (
            f"its name holds characters no {ats} address can" if ats in READERS else "rolecrawl reads no such platform"
        )
        # You can type an address there, with https:// or without, and no log has the rest of one
        named = (name_in_log(s if "//" in s else f"//{s}") or "a page") if ADDRESS.search(s) else s
        log.warning("skipped the %s job board %r: %s", ats, named, why, extra=log_lines.of_one_site())
        raise ValueError(f"{ats} job board {named!r} cannot be read: {why}")
    return READERS[ats](s)


# What reads one posting from its address, on a platform whose reader may leave it out: it searches, or skips titles.
ONE_POSTING = {"workday": ats_workday.posting, "smartrecruiters": ats_smartrecruiters.posting}
