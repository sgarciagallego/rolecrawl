"""What a source answered: each advert it gave, read by itself, and whether it is down or has none."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Collection, Iterable, Mapping
from typing import Any

# Feeds are untrusted XML: the expat bundled with Python 3.12+ refuses entity-expansion bombs, and
# ElementTree never fetches external entities, so the S314 warnings on its parse calls are waived.
from xml.etree import ElementTree

from . import ai, bugs, names, ui, web
from .listings import Job
from .web import Refusal

_log = logging.getLogger(__name__)
_unread = threading.local()  # `count`: adverts this thread's source gave that could not be read, and the last `error`


def forget_unread() -> None:
    """Begin with another source on this thread."""
    _unread.count, _unread.error = 0, None


def unread() -> tuple[int, Exception | None]:
    """How many adverts this thread's source gave that could not be read, and why the last of them could not."""
    return getattr(_unread, "count", 0), getattr(_unread, "error", None)


def read_each(adverts: Iterable[Any], read: Callable[[Any], Job | None]) -> list[Job]:
    """The listing `read` makes of each advert a source gave, without those it returns None for.

    One it cannot read is counted for `collect`, which names the source, and never costs the others.
    """
    out = []
    for advert in adverts:
        try:
            listing = read(advert)
        except Exception as e:  # noqa: BLE001 - a board's answer is untrusted: any part can be missing or odd
            _unread.count, _unread.error = unread()[0] + 1, e
            continue
        if listing:
            out.append(listing)
    return out


EITHER = "Either the site changed its answers, or rolecrawl has a fault."
REPORT = "If it goes on, please report it"


class Unreadable:
    """What job boards and feeds gave that rolecrawl could not read, told once for each platform, however many there are.

    One error of each platform is kept, and no more: an error holds on to the whole answer that it met. It is the last
    one, as a job board that is asked twice is told of only when the second answer is no better.
    """

    def __init__(self) -> None:
        self.errors: dict[str, tuple[str, Exception]] = {}  # by platform: the source, and why

    def met(self, source: str, e: Exception | None) -> None:
        """Remember why this source could not be read. None is for an advert that lacks a title or a link."""
        if e:
            self.errors[source.partition(":")[0]] = (source, e)

    def tell(self, odd: Collection[str], left_out: Mapping[str, int] | None = None) -> None:
        """Log a line for each platform, with the file that has a traceback of each.

        `odd` are the sources whose whole answer could not be read, and `left_out` how many adverts of the others.
        """
        some = left_out or {}
        platforms = dict.fromkeys(source.partition(":")[0] for source in (*odd, *some))
        errors = {platform: e for platform, e in self.errors.items() if platform in platforms}
        kept = bugs.keep(dict(errors.values())) if errors else None
        for platform in platforms:
            whole = [source for source in odd if source.partition(":")[0] == platform]
            part = {source: n for source, n in some.items() if source.partition(":")[0] == platform}
            known = errors.get(platform)
            said = []
            if whole:
                said.append(f"{_group(platform, whole, known)} gave an answer that rolecrawl cannot read.")
            if part:
                n = sum(part.values())
                said.append(
                    f"left out {n:,} advert{'s' if n != 1 else ''} from {_group(platform, list(part), known)}: the "
                    "title, the link or another part was missing or in an odd form."
                )
            said.append(EITHER)
            if known:
                said.append(f"{REPORT} with the file that has the details." if kept else f"{REPORT}.")
            _log.warning("%s", " ".join(said) + (f"{ai.DETAILS}{ui.short(kept)}" if known and kept else ""))


def _group(platform: str, those: list[str], known: tuple[str, Exception] | None) -> str:
    """Some sources of one platform: "greenhouse:acme", or "3 job boards on Greenhouse (such as greenhouse:acme)".

    The one it names is the one whose traceback is kept, where that is among them.
    """
    if platform not in names.PLATFORMS:
        return f"the job feed {platform}"
    example = known[0] if known and known[0] in those else those[0]
    if len(those) == 1:
        return example
    what = "careers pages" if platform == "careers" else f"job boards on {names.PLATFORMS[platform]}"
    return f"{len(those):,} {what} (such as {example})"


class SourceDownError(Exception):
    """A source didn't answer, as opposed to answering with no jobs. `jobs` is what it gave before it stopped.

    `why` is the reason for the last request of this thread, unless another is given.
    """

    def __init__(self, url: str, jobs: list[Job] | None = None, why: Refusal | None = None) -> None:
        super().__init__(url)
        self.jobs = jobs or []
        self.why = why or web.why_no_answer()


def must(url: str) -> str:
    body = web.get(url)
    if body is None:
        raise SourceDownError(url)
    return body


def must_json(url: str) -> Any:
    d = web.get_json(url)
    if d is None:
        raise SourceDownError(url)
    return d


def detail(url: str, key: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    """The details of one posting, which hold an object under `key`, or {} when the source has none for it.

    Raises SourceDownError when they could not be read for a reason that passes. Without its text an advert would be
    reviewed on its title alone, and then remembered as reviewed.
    """
    d = web.get_json(url, headers=headers)
    if isinstance(d, dict) and isinstance(d.get(key), dict):
        return d
    if web.why_no_answer() in web.FOR_NOW:  # an answer without them too: ODD
        raise SourceDownError(url)
    return {}


def read_with_details(found: list[Any], read: Callable[[Any], Job | None]) -> list[Job]:
    """`read_each` for a board whose adverts each take a request more (`detail`).

    Raises SourceDownError with the whole ones when any could not be read, so the board is asked again.
    """
    lost: list[SourceDownError] = []

    def one(advert: Any) -> Job | None:
        try:
            return read(advert)
        except SourceDownError as e:
            lost.append(e)
            return None

    jobs = read_each(found, one)
    if lost:
        raise SourceDownError(str(lost[0]), jobs, lost[0].why)
    return jobs


def must_list(url: str, key: str) -> dict[str, Any]:
    """An answer that holds a list under `key`, empty or not. Anything else is an error page, or a new form.

    Taken for a job board with no adverts, such a page would have the roles you track there closed (liveness.check).
    """
    d = must_json(url)
    if not isinstance(d, dict) or not isinstance(d.get(key), list):
        raise SourceDownError(url)
    return d


def must_xml(url: str, root: str) -> ElementTree.Element:
    """An answer that is XML under `root`. Anything else is unread, as for `must_list`."""
    try:
        found = ElementTree.fromstring(must(url))  # noqa: S314 - see the import
    except ElementTree.ParseError as e:
        raise SourceDownError(url) from e
    if found.tag != root:
        raise SourceDownError(url)
    return found
