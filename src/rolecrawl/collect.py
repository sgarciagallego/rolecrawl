"""Stage 1, collect: pull listings from job boards and feeds into one list.

Every listing comes out in the same shape:
  {src, co, title, loc, date, url, pay, employment, text}

Sources are public APIs and feeds. The sites in sites.NEVER_READ, such as LinkedIn and Indeed,
are left out on purpose: their terms ban automated collection.

`ats.py` reads the company job boards, `job_feeds.py` the feeds, and `one_advert.py` one advert that you give it.
"""

from __future__ import annotations

import contextlib
import logging
import math
import sys
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from . import (
    ats,
    bugs,
    files,
    job_feeds,
    logs,
    names,
    pace,
    sites,
    sources,
    ui,
    wanted_jobs,
    web,
    work_marks,
)
from .connections import got_through
from .job_boards import load_companies, never_read, readable
from .listings import Job
from .log_lines import LOG_ALONE, many_sites, on_screen, setup_logging
from .saved_files import LOGS, load_state, save_state, saved
from .web import Refusal

log = logging.getLogger(__name__)
PROGRESS_EVERY = 15  # seconds between progress lines while reading
Task = tuple[Callable[[Any], list[Job]], Any]
READING = "read"  # the mark of a program that is reading the job boards (work_marks.start_work)


def collect(extra: Iterable[dict[str, str]] = (), feeds: bool = True) -> tuple[list[Job], dict[str, dict[str, Any]]]:
    """Every listing from the company boards, feeds and search sites, and each source's health.

    `feeds` is off for the `collect` command: a feed allows only a few readings a day, and they are kept for the runs.
    A search for new companies gives way to it, also when it is not for a run (discover.py).
    """
    work = work_marks.start_work_soon(READING)  # None beside another reading, whose mark does for both
    try:
        with many_sites():
            return read_sources(extra, feeds)
    finally:
        if work is not None:
            work_marks.end_work(work)


def read_sources(extra: Iterable[dict[str, str]], feeds: bool) -> tuple[list[Job], dict[str, dict[str, Any]]]:
    """What `collect` gives."""
    wanted_jobs.load()
    companies = load_companies()
    have = {(c["ats"], c["slug"].lower()) for c in companies}
    companies += [c for c in extra if (c["ats"], c["slug"].lower()) not in have]
    tasks: list[Task] = [(ats.board, c) for c in companies]
    last_read = load_state("feeds.json", {}) if feeds else {}
    with_feeds = feeds and job_feeds.feeds_due()
    if with_feeds:
        # Job feeds publish how often they may be read (data/hosts.toml), so a second run the same day leaves them out.
        tasks += feed_tasks()

    reader = Reader()
    tasks = unread_first(tasks)
    of, what = say_reading([name(t) for t in tasks])
    results = {n: (n, out, found) for n, out, found in read_all([tasks], reader.read, of, what)}
    boards = [t for t in tasks if isinstance(t[1], dict)]
    if again := to_ask_again(boards, {n: found for n, (_, _, found) in results.items()}):
        # Not each of them was refused: the fault can be a reader's own, or the answer had an odd form
        refused_by = set().union(*(reader.refused_by.get(name(t), ()) for t in again))
        results |= ask_again(again, results, reader.read, refused_by)
    health = {n: found for n, _, found in results.values()}
    reader.odd.tell(
        [n for n, found in health.items() if found.get("why") == Refusal.ODD],
        {n: found["left_out"] for n, found in health.items() if found.get("left_out")},
    )
    jobs = job_feeds.each_once([j for _, out, _ in results.values() for j in out])
    tell_unread(health, whole=not network_fault(jobs, health))
    tell_never_read()
    if with_feeds and reader.unreached.issuperset(n for n in health if n.split(":")[0] in job_feeds.JOB_FEEDS):
        save_state("feeds.json", last_read)  # no feed was asked, so the run after this one reads them
    return jobs, health


NO_RUN_CAN = "no run can read it, whatever it answers"


class Reader:
    """Reads one source after another, on many threads at once, and keeps what is said of those that failed."""

    def __init__(self) -> None:
        self.unreached: set[str] = set()  # each source whose site no connection was made to
        self.refused_by: dict[str, set[str]] = {}  # the hosts that could have refused, for each source that failed
        self.odd = sources.Unreadable()

    def read(self, t: Task) -> Read:
        """What one source gives, and its health. The log gets why it could not be read, and tell_unread the number."""
        source, sent = name(t), begin_source()
        out, why, failed = self.ask(t)
        whole = [j for j in out if sites.host_of(j["url"]) and j["title"]]
        unasked = why == Refusal.BUSY and web.requests_sent() == sent  # as its site rests since before
        found: dict[str, Any] = {"count": len(out), "ok": not failed} | ({"why": why} if why else {})
        if unasked:
            found["asked"] = False
        if pace.had_no_turn():
            found["cut"] = True  # by the end of the second try (ask_again)
        unread, last = sources.unread()
        if left_out := unread + len(out) - len(whole):
            self.odd.met(source, last)
            # With nothing readable, the source is as good as down. liveness.check never closes a role for one left out.
            found |= {"ok": not failed and bool(whole), "left_out": left_out, "usable": len(whole)}
        if not found["ok"]:
            because = failed or "no advert that it gave could be read"
            log.info("%s was not read: %s", sources.in_log(source), because, extra=LOG_ALONE)
        if rest := pace.rests_until(self.refused_by.get(source, ())):
            found["until"] = rest
        return source, whole, found

    def ask(self, t: Task) -> tuple[list[Job], str, str]:
        """The adverts that a source gives, the reason in its health when it failed, and why it did, for the log."""
        source, sent = name(t), web.requests_sent()
        try:
            return t[0](t[1]), "", ""
        except sources.SourceDownError as e:
            if e.why == Refusal.ODD:
                self.odd.met(source, e)
            self.refused_by[source] = pace.refused_by() | {sites.host_of(str(e))}
            if not got_through(str(e)):
                self.unreached.add(source)
            failed = str(e.why)
            if isinstance(t[1], dict) and not readable(t[1]):
                failed = NO_RUN_CAN
            elif web.requests_sent() > sent and web.why_no_answer() == e.why:
                failed = web.why_it_failed()  # with its HTTP status, if it has one
            return e.jobs, str(e.why), failed  # the pages read before it stopped are kept
        except Exception as e:  # noqa: BLE001 - one bad source never stops the run
            if isinstance(t[1], dict) and not readable(t[1]):  # ats.board has said why it was not asked
                return [], "", NO_RUN_CAN
            self.odd.met(source, e)
            return [], str(Refusal.ODD), f"{Refusal.ODD} ({type(e).__name__} {bugs.place(e)})"


def name(t: Task) -> str:
    """What a source is called in a run's health: "greenhouse:acme", or a job feed with what it is asked for."""
    a = t[1]
    if isinstance(a, dict):
        return f"{a['ats']}:{a['slug']}"
    return f"{t[0].__name__ if hasattr(t[0], '__name__') and t[0].__name__ != '<lambda>' else 'himalayas'}:{a}"


def unread_first(tasks: list[Task]) -> list[Task]:
    """What the last run could not read, and then the rest. So a site that stops partway never leaves out the same ones."""
    last = load_state("source_health.json", {})
    return sorted(tasks, key=lambda t: last.get(name(t), {}).get("why") not in web.FOR_NOW)


def say_reading(asked: list[str]) -> tuple[int, str]:
    """Say how many job boards and feeds are read now, before the slow part. How many there are, and what to call them."""
    those = set(map(source_of, asked))
    what = "job boards" if those.isdisjoint(job_feeds.JOB_FEEDS) else "job boards and feeds"
    said = f"Reading {len(those):,} {what}. This takes a few minutes." if len(those) != 1 else "Reading 1 job board."
    log.info("reading %s %s", f"{len(those):,}", what, extra=on_screen(said))
    return len(those), what


NOT_PUBLIC = str(Refusal.NOT_PUBLIC)
TOLD = web.FOR_NOW - {Refusal.ODD} | {Refusal.NOT_PUBLIC}  # sources.Unreadable tells of the odd ones


def tell_unread(health: dict[str, dict[str, Any]], whole: bool) -> None:
    """Say how many job boards and feeds were not read for each reason, one line for each. The log has each of them.

    One alone is named, as it can be a careers page that you typed. Not `whole` is for when so few answered that what
    follows says it (network_fault), but for the one reason that it does not know. One that is gone, or that robots.txt
    closes, is in the run note and the log alone, as every run is without it.

    Each is a warning, as today's adverts there are missing, and `--quiet` leaves a warning on the screen.
    """
    answered = answers(health)
    unread: dict[str, set[str]] = {}
    for name, h in health.items():
        if (why := h.get("why", "")) in TOLD and not answered[source_of(name)]:
            unread.setdefault(why, set()).add(source_of(name))
    for why, those in sorted(unread.items(), key=lambda each: -len(each[1])):
        if why != NOT_PUBLIC and not whole:
            continue
        one, feeds = len(those) == 1, not those.isdisjoint(job_feeds.JOB_FEEDS)
        who = sources.called(*those) if one else f"{len(those):,} job boards{' and feeds' if feeds else ''}"
        if why == NOT_PUBLIC:
            its = "its address is not public, or is" if one else "their addresses are not public, or are"
            log.warning("%s %s not asked, as %s on your own network", who, "was" if one else "were", its)
        else:
            log.warning("%s %s", who, DID[why].format(them="it" if one else "them"))


def tell_never_read() -> None:
    """Name the job boards in your own list that no run can read. Only you can correct them, so each run says it."""
    if those := never_read():
        path = ui.short(saved("companies.json"))
        log.warning(
            "%s in companies.json cannot be read by any run",
            ui.counted(len(those), "job board"),
            extra=on_screen(
                f"No run can read {ui.counted(len(those), 'job board')} in your own list: {ui.joined(those)}. "
                f"Correct the platform or the name in {path}, or take {'it' if len(those) == 1 else 'them'} out."
            ),
        )


def feed_tasks() -> list[Task]:
    """Each reading of a job feed: some are asked for each of your search terms."""
    return [
        *((lambda a: job_feeds.himalayas(*a), (q, p)) for q in wanted_jobs.QUERIES for p in (1, 2, 3)),
        *((job_feeds.jobicy, t) for t in ("", *wanted_jobs.QUERIES[:5])),
        (job_feeds.remotive, None),
        (job_feeds.remoteok, None),
        (job_feeds.arbeitnow, None),
        (job_feeds.hn_hiring, None),
        *((job_feeds.wwr, feed) for feed in job_feeds.WWR_FEEDS),
        *((job_feeds.workable_search, q) for q in wanted_jobs.QUERIES[:7]),
    ]


def begin_source() -> int:
    """Forget what an earlier source left on this thread. How many requests it has sent, to tell whether this one asks."""
    sources.forget_unread()
    pace.refused_by()
    pace.had_no_turn()
    return web.requests_sent()


Read = tuple[str, list[Job], dict[str, Any]]  # a source's name, its adverts, and its health


def read_all(
    lanes: list[list[Task]],
    run: Callable[[Task], Read],
    of: int,
    what: str = "job boards",
    threads: int = 24,
    ends: float = math.inf,
) -> list[Read]:
    """What each source gave, many read at once, with a line now and then to say how far it is: how many `of` them.

    Each lane has `threads` of its own, so none waits for another. A source whose turn comes after `ends`, by
    time.monotonic, is not asked, and is left out of the answer.
    """
    results: list[Read] = []
    shown, read_now = time.monotonic(), set[str]()

    def in_time(t: Task) -> Read | None:
        return run(t) if time.monotonic() < ends else None

    with contextlib.ExitStack() as stack:
        pools = [stack.enter_context(ThreadPoolExecutor(threads)) for _ in lanes]
        for done in as_completed([ex.submit(in_time, t) for ex, lane in zip(pools, lanes, strict=True) for t in lane]):
            if (read := done.result()) is None:
                continue
            results.append(read)
            read_now.add(source_of(read[0]))
            if time.monotonic() - shown >= PROGRESS_EVERY:  # a long silence reads as a hang (clig.dev)
                shown = time.monotonic()
                log.info("read %s of %s %s", f"{len(read_now):,}", f"{of:,}", what)
    return results


SECOND_TRY_SECONDS = 1200  # nothing is asked in a second try after this, so a run never waits long for a few


def to_ask_again(boards: list[Task], health: dict[str, dict[str, Any]]) -> list[Task]:
    """The company job boards to ask a second time, once the sites that refused have had their rest.

    A site can be busy for a minute, or answer too late. Without a second try, that costs a day of its adverts. A job
    board that is gone, or that robots.txt closes, is not asked again, and nor is a feed, which sets how often it may
    be read. With most of them unread the network is the likely cause, and the run stops for that (network_fault).
    """
    again = [t for t in boards if health[name(t)].get("why") in web.FOR_NOW]
    down, asked = sources_down(health, network=True)
    return again if down <= MAX_SOURCES_DOWN * asked else []


def ask_again(
    again: list[Task], first: dict[str, Read], run: Callable[[Task], Read], refused_by: set[str]
) -> dict[str, Read]:
    """What these job boards give the second time, once the hosts that refused have had their rest."""
    rest, boards = pace.rest_left(refused_by), ui.counted(len(again), "job board")
    wait = f" in {ui.counted(math.ceil(rest / 60), 'minute')}, as some sites asked for fewer requests" if rest else ""
    them = "it" if len(again) == 1 else "them"
    said = f"{boards} could not be read. rolecrawl asks {them} once more{wait or ' now'}."
    log.info("asking %s again%s", boards, wait, extra=on_screen(said))
    time.sleep(rest)
    lanes: dict[str, list[Task]] = {}  # one for each platform, so a slow one never uses up the time of the others
    for t in again:
        lanes.setdefault(t[1]["ats"], []).append(t)
    second = {}
    with web.second_try(SECOND_TRY_SECONDS) as ends:
        for n, out, found in read_all(list(lanes.values()), run, len(again), threads=6, ends=ends):
            cut = found.pop("cut", False) or time.monotonic() >= ends
            if not found["ok"]:  # what either try gave
                if first[n][2].get("asked", True):
                    found.pop("asked", None)
                read = {j["url"] for j in out}
                out.extend(j for j in first[n][1] if j["url"] not in read)
                found["count"] = len(out)
                if "usable" in found:
                    found["usable"] = len(out)
                if cut:  # by our own limit, so the first reason is the site's
                    found["why"] = first[n][2]["why"]
            second[n] = n, out, found
    read_now = sum(found["ok"] for _, _, found in second.values())
    log.info(
        "read %s of those %s on the second try",
        f"{read_now:,}",
        f"{len(again):,}",
        extra=on_screen(second_time(read_now, len(again))),
    )
    return second


def second_time(read: int, of: int) -> str:
    """What came of asking so many job boards once more."""
    if of == 1:
        return "It could be read this time." if read else "It could not be read this time either."
    if not read:
        return "None of them could be read this time either."
    return f"{'All' if read == of else f'{read:,}'} of them could be read this time."


REACHED = {Refusal.BUSY, Refusal.REFUSED}  # the site itself said so: this computer's network is not at fault
NOT_READ = "an answer that rolecrawl cannot read"
# On the screen, robots.txt has no name: few people who look for a job know it
DID = sources.BOARDS_DID | {str(Refusal.NO_RULES): "could not say whether a program may read {them}"}
MAX_SOURCES_DOWN = 0.8  # above this share, assume our network failed rather than the boards


def source_of(name: str) -> str:
    """The one source that a name in a run's health is for: a job feed has a name for each search."""
    kind = name.split(":")[0]
    return kind if kind in job_feeds.JOB_FEEDS else name


def sources_down(health: dict[str, dict[str, Any]], network: bool = False) -> tuple[int, int]:
    """How many sources gave no answer at all, and how many there are.

    With `network`, only what says something of this computer's own: a site that answered "wait" or "no" was reached,
    and one that rests since before was not asked.

    A job feed is one source however many searches it was asked: with a short company list, one feed's
    searches outnumber the rest, and that feed being down would look like a lost network.
    """
    answered = answers(health, network)
    return sum(not ok for ok in answered.values()), len(answered)


def answers(health: dict[str, dict[str, Any]], network: bool = False) -> dict[str, bool]:
    """Whether each source answered, for sources_down."""
    answered: dict[str, bool] = {}
    for name, h in health.items():
        source = source_of(name)
        reached = network and h.get("why") in REACHED
        if reached and not h.get("asked", True):
            continue
        answered[source] = answered.get(source, False) or bool(h.get("ok")) or reached
    return answered


def odd_answers(health: dict[str, dict[str, Any]]) -> int:
    """How many of the sources that are down did answer, in a form that rolecrawl cannot read."""
    odd = {
        source_of(n) for n, h in health.items() if h.get("why") == Refusal.ODD or (h.get("left_out") and not h["ok"])
    }
    answered = answers(health, network=True)
    return sum(not answered.get(source, True) for source in odd)


def network_fault(jobs: list[Job], health: dict[str, dict[str, Any]], more: str = " The log says more.") -> str:
    """What to say when so few sources answered that this computer's network is the likely cause, or "".

    `more` says where the line about the answers that could not be read is (sources.Unreadable).
    """
    down, asked = sources_down(health, network=True)
    reached = jobs or any(h.get("why") in REACHED and h.get("asked", True) for h in health.values())
    if not down or (reached and down <= MAX_SOURCES_DOWN * asked):
        return ""
    came = f"Only {len(jobs):,} advert{'s' if len(jobs) != 1 else ''} came in" if jobs else "No advert came in"
    boards = (
        "job boards and feeds" if any(name.split(":")[0] in job_feeds.JOB_FEEDS for name in health) else "job boards"
    )
    odd = odd_answers(health)
    if 2 * odd > down:  # they were reached, though it can be the network that answered in their place
        unread = f"{odd:,} of {asked:,} {boards} gave {NOT_READ}."
        return names.Reason(
            f"{came}: {unread} If your network has a sign-in page, sign in there. Then run this again. If it goes on, "
            f"either the sites changed their answers, or rolecrawl has a fault.{more}",
            f"{unread} The next run tries again.",
            cause=names.NO_ADVERTS,
        )
    none = f"{down - odd:,} of {asked:,} {boards} gave no answer{f' and {odd:,} gave {NOT_READ}' if odd else ''}."
    return names.Reason(
        f"{came}: {none} Check your internet connection, then run this again.",
        f"{none} Check your internet connection. The next run tries again.",
        cause=names.NO_NETWORK,
    )


def none_came_in(health: dict[str, dict[str, Any]]) -> names.Reason:
    """What to say when no advert came in, and the network is not the cause (network_fault)."""
    refused, resting = (
        {source_of(name) for name, h in health.items() if h.get("why") == why}
        for why in (Refusal.REFUSED, Refusal.BUSY)
    )
    silent, _ = sources_down(health, network=True)
    odd = odd_answers(health)
    if not (refused or resting or silent):
        return names.Reason(
            "No advert came in, though the job boards and feeds were reached. Nothing was changed. Try again later.",
            "No job board gave an advert, which is unusual. The next run tries again.",
            cause=names.NO_ADVERTS,
        )
    did = {
        "refused to answer": len(refused),
        "gave no answer": silent - odd,
        f"gave {NOT_READ}": odd,
        "asked rolecrawl to wait": len(resting),
    }
    (what, n), *more = [(what, n) for what, n in did.items() if n]
    of = f"{n:,} of {len(set(map(source_of, health))):,} job boards and feeds {what}"
    asked = ui.joined([of, *(f"{n:,} {what}" for what, n in more)])
    until = max((h.get("until", 0.0) for h in health.values() if h.get("why") == Refusal.BUSY), default=0.0)
    by = f", the longest until {pace.in_words(until)}" if until else ""
    return names.Reason(
        f"No advert came in: {asked}{by}. Nothing was changed. Run this again {'then' if until else 'later'}.",
        f"{asked}. The next run tries again.",
        cause=names.NO_ADVERTS,
    )


def main() -> None:
    ui.parser(
        "Download today's adverts from every job board, and count them. Nothing is reviewed or saved. "
        "The job feeds are left for the runs, as a feed allows only a few readings a day.",
        [f"{files.program()} collect"],
    ).parse_args()
    wanted_jobs.load()  # a mistake in config.toml stops it before anything is printed
    setup_logging(LOGS / logs.OTHERS)
    ui.say("The job feeds are not read: a feed allows only a few readings a day, and they are kept for the runs.")
    jobs, health = collect(feeds=False)
    if why := network_fault(jobs, health, more=""):
        if names.cause(why) == names.NO_ADVERTS:  # someone waits for this command, so the lines are on the screen
            why = names.Reason(ui.and_said(why, "The lines above say more."), cause=names.NO_ADVERTS, log=why)
        sys.exit(why)
    down, _ = sources_down(health)
    with ui.result():  # the count is what was asked for: stdout
        answered = f"{ui.counted(down, 'source')} could not be read." if down else "Every source answered."
        ui.say(f"Found {ui.counted(len(jobs), 'advert')}. {answered}")


if __name__ == "__main__":
    main()
