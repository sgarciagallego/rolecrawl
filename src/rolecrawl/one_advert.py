"""One advert, read from its address or from text you pasted (decision 0008)."""

from __future__ import annotations

import re
import urllib.parse as up
from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from . import ats, careers_pages, job_feeds, listings, sources, web
from .job_boards import ID, board_of, greenhouse_job, slug_ok
from .listings import Job, clean
from .sites import is_web, never_read

TITLE_MAX = 120  # characters of pasted text's first line kept as the title
# The board token in the address of Greenhouse's embed script, as an employer's page loads it. The page's own address
# does not hold the token. Greenhouse does not
# document this address, so reading a board from it is a best effort.
GREENHOUSE_EMBED = re.compile(r"greenhouse\.io/embed/job_(?:board|app)(?:/js)?\?(?:[^\"'<>\s?]*&)?for=([A-Za-z0-9_-]+)")
WORKABLE_SHORT = re.compile(r"https?://apply\.workable\.com/j/", re.I)  # the link its list gives: no company
# The code in either of its links, with the /j/ that posting_ids keeps before it
WORKABLE_CODE = re.compile(r"https?://apply\.workable\.com(?:/[^/?#]+)?(/j/[^/?#]+)", re.I)
# The names in a query that only say where you came from, so they never tell two jobs apart. The list is of these and
# not of the names that do, as each site has its own for that: id, job, or a number with no name.
CAME_FROM = re.compile(r"utm_.*|gh_src|lever-.*|src|source|ref|referr?er|gclid|fbclid|msclkid|mc_[ce]id", re.I)
LANGUAGE = re.compile(r"lang|language|locale|hl", re.I)  # one job can be there in several


class Outcome(StrEnum):
    """How reading one advert ended. `text_helps` says which of them the advert's own text, pasted, gets round."""

    FOUND = "found"
    BAD_ADDRESS = "bad address"  # not an http or https address
    NEVER_READ = "never read"  # a site in sites.NEVER_READ
    ROBOTS = "robots"  # the page's robots.txt turns rolecrawl away
    TOO_LONG = "too long"  # the link is too long to compare with its site's robots.txt
    NOT_PUBLIC = "not public"  # the address resolves to a private or local address
    UNREACHED = "not reached"  # no connection to the site: this computer is offline, or no such host is there
    NO_ANSWER = "no answer"  # an error status, no answer in time, or one over MAX_BODY
    NO_POSTING = "no posting"  # the page was read, and no posting on it matched the address
    ODD = "odd"  # the job board or the page answered in a form that rolecrawl cannot read
    EMPTY_TEXT = "empty text"  # the pasted text holds no words once cleaned


def text_helps(outcome: Outcome | None) -> bool:
    """Whether to ask for the advert's text. Not for a link to correct, nor for a site to try again once it is reached."""
    return outcome not in (None, Outcome.FOUND, Outcome.BAD_ADDRESS, Outcome.UNREACHED)


class Route(StrEnum):
    """Where a found advert was read from."""

    PASTED = "pasted"  # the text you gave; nothing was fetched
    BOARD = "board"  # a job board rolecrawl reads, so its company can be added to your list
    CAREERS = "careers"  # schema.org JobPosting markup on the page


@dataclass(frozen=True)
class Advert:
    """What `advert` found: an outcome always, and for FOUND the listing, how it was read and the board's listings.

    `others` holds every listing of the board, for the pay stage, or those a page has of this job (`entries_of`). It is
    empty for pasted text, and when a board was asked for the one posting.
    `board` is the {ats, slug} job board the advert's address is on, for direct.add_boards, on every route that
    found a listing; None when the address is on no board rolecrawl reads.
    """

    outcome: Outcome
    job: Job | None = None
    route: Route | None = None
    others: list[Job] = field(default_factory=list)
    board: dict[str, str] | None = None


def normalised(url: str) -> str:
    """An address as advert compares it: scheme and host in lower case, no fragment, no trailing slash, and no query but
    what Greenhouse names a posting by. That is gh_jid on an employer's page, and the company and the job in its own
    embed links. "" for one that cannot be read, such as https://[acme.example."""
    try:
        parts = up.urlsplit(url.strip())
    except ValueError:
        return ""
    host = parts.netloc.lower()
    embed = host.endswith(".greenhouse.io") and parts.path.split("/")[1:2] == ["embed"]
    names = {"gh_jid", "for", "token"} if embed else {"gh_jid"}
    query = up.urlencode(sorted((k, v) for k, v in up.parse_qsl(parts.query) if k in names))
    return up.urlunsplit((parts.scheme.lower(), host, parts.path.rstrip("/"), query, ""))


def saved_as(url: str) -> str:
    """The link that a role is saved with: on a job board rolecrawl reads, without what follows the part that names the job."""
    plain = normalised(url)
    return plain if board_of(plain) or WORKABLE_SHORT.match(url.strip()) else url.strip()


def known_as(url: str) -> str:
    """What two links to one job share: the number of a Greenhouse job, or the link that a role is saved with."""
    return greenhouse_job(url) or saved_as(url)


def posting_ids(url: str) -> set[str]:
    """The job ids `job_boards.job_ids` finds in an address's path, its gh_jid and an embed link's token, each widened to
    the whole word it sits in, so 123456abcdef and 123456fedcba are two ids, never one shared "123456"."""
    parts = up.urlsplit(normalised(url))
    numbers = up.urlencode([(k, v) for k, v in up.parse_qsl(parts.query) if k != "for"])  # that is the company
    where_ids = f"{parts.path}?{numbers}"
    out = set()
    for m in ID.finditer(where_ids):
        start, end = m.start(), m.end()
        if not m.group(0).startswith("/"):  # Workable's /j/<code> starts at its slash
            while start > 0 and where_ids[start - 1].isalnum():
                start -= 1
        while end < len(where_ids) and where_ids[end].isalnum():
            end += 1
        out.add(where_ids[start:end].lower())
    return out


def _page(url: str) -> str:
    """An address once normalised, without its scheme and the "www." of its host, which a redirect often adds."""
    return re.sub(r"\A[^/]*//(?:www\.)?", "", normalised(url))


def _one_job(j: Job) -> tuple[str, str, str] | None:
    """What two listings of one job share: page, title and words. None for one with no title or text to tell by."""
    told = j.get("title") and j.get("text")
    return (_page(j.get("url") or ""), j["title"], j["text"]) if told else None


def once_a_job(jobs: list[Job]) -> list[list[Job]]:
    """These listings by the job that each is of, as one can be there once for each place, all at one address.

    Workable's list gives a job so. Only the same title and the same words show that it is one job: any others at one
    address stay apart, and so do those with no text to tell by.
    """
    copies: dict[object, list[Job]] = {}
    for n, j in enumerate(jobs):
        copies.setdefault(_one_job(j) or n, []).append(j)
    return list(copies.values())


def in_every_place(copies: list[Job], its: Job) -> Job:
    """One job from its listings for each place, with every place and pay they give, as a reader joins several.

    It is for reading: `add.gate_it` judges the listings one by one, as a run does. It is the listing `its` with more in
    it, and keeps the fingerprint of that one, or the next run would take the job for an edited one.
    """
    if len(copies) == 1:
        return copies[0]

    def every(part: str, most: int) -> str:
        return "; ".join(dict.fromkeys(j[part] for j in copies if j[part]))[:most]

    joined = {"loc": every("loc", listings.MAX_FACT), "pay": every("pay", listings.MAX_NAME)}
    return its | joined | {"fingerprint": listings.fingerprint(its)}


def entries_of(j: Job, jobs: list[Job]) -> list[Job]:
    """The listings among `jobs` that `pick` made `j` of: itself, or one for each place."""
    its = _one_job(j)
    return [o for o in jobs if o is j or (its and _one_job(o) == its)]


def _said_after(url: str) -> set[tuple[str, str]]:
    """What an address says after its path, by name: in its query and in its fragment. Nothing for one nobody can read."""
    try:
        parts = up.urlsplit(url.strip())
    except ValueError:
        return set()
    query = up.parse_qsl(parts.query, keep_blank_values=True)  # a number can stand there without a name
    return {*query, *(("#", f) for f in [parts.fragment] if f)}


def before_apply(url: str) -> str:
    """The address of the job that an "/apply" page is of, or the same one when it is of no such page."""
    return re.sub(r"(?i)/apply/?(?=[?#]|\Z)", "", url.strip())


def _is_applied_for(url: str, its: str) -> bool:
    """Whether an "/apply" page is of the posting at `its`: the same address before that, with nothing that differs after.

    A site can number its jobs under one of CAME_FROM, so a number there has to be in both.
    """
    job, theirs = before_apply(url), dict(_said_after(its))
    if job == url.strip() or _page(job) != _page(its):
        return False
    for name, value in _said_after(url):
        may_lack = name.lower().startswith("utm_") or not re.search(r"\d", value)
        if theirs.get(name, value if may_lack else None) != value:
            return False
    return _told(url).items() <= _told(its).items()


def _told(url: str) -> dict[str, str]:
    """What an address says after its path that can name a job, by name: not one of CAME_FROM, nor a language.

    A value with no name is one too, and so is a fragment with a number in it. Any other is a part of the page.
    """
    told = {name if value else "": value or name for name, value in _said_after(url)}
    if not re.search(r"\d", told.get("#", "")):
        told.pop("#", None)
    return {n: v for n, v in told.items() if not CAME_FROM.fullmatch(n) and not LANGUAGE.fullmatch(n)}


def _names_another(url: str, its: str) -> bool:
    """Whether two addresses of one page name two jobs after its path: a name has another value in each, and none the same.

    A path that ends in an id names the job by itself.
    """
    yours, theirs = _told(url), _told(its)
    both = yours.keys() & theirs.keys()
    return bool(both) and all(yours[n] != theirs[n] for n in both) and not _own_ids(normalised(its).partition("?")[0])


def _own_ids(url: str) -> set[str]:
    """The ids of `posting_ids` that can be the job's own: in the last part of the path, or after it.

    One further up is the company's or a day's, as in "/acme-123456/jobs/dev".
    """
    path, _, query = normalised(url).partition("?")
    return posting_ids(f"https://x.example/{path.rsplit('/', 1)[-1]}?{query}")


def _same_number(url: str, its: str) -> bool | None:
    """Whether a posting's own id is in your link. None when it is, and something else in the two addresses differs.

    An id can be a day's or the company's as well as the job's. So the folders before it have to be the same, only one
    can have words beside it, nothing can follow it in the path, and both have to say the same after the path. "/jobs/4012345" and "/jobs/4012345-web" are one job by this. "/jobs/dev-20261228" and
    "/jobs/chef-20261228" are in doubt.
    """
    job = before_apply(url)
    ids = _own_ids(its) & (_own_ids(job) or posting_ids(job))
    if not ids:
        return False

    def where(address: str) -> tuple[list[str], str, list[str]] | None:
        """The folders before the id, the words beside it, and what follows. None when it is not in the path."""
        parts = _page(address).partition("?")[0].lower().split("/")
        at = next((n for n, part in enumerate(parts) if any(i in part for i in ids)), None)
        if at is None:
            return None
        words = re.sub("|".join(map(re.escape, ids)), "", parts[at])
        return parts[:at], words.strip("-_"), parts[at + 1 :]

    yours, theirs = where(job), where(its)
    if yours and theirs:
        folders, words, after = yours
        if folders != theirs[0] or after or (words and theirs[1] and words != theirs[1]):
            return None
    said = [{(name, value) for name, value in _told(one).items() if value.lower() not in ids} for one in (job, its)]
    return said[0] == said[1] or None


def _told_apart(url: str, there: list[list[Job]], silent: set[int]) -> list[list[Job]]:
    """Those of several jobs at one page that can be the one at `url`, by what follows the path of each address.

    Only a name that an address there has can tell them apart, so any other in your link counts for nothing. One of
    CAME_FROM counts when the others leave it open, and only when jobs there have different values for it, as on a site
    that numbers its jobs so. When one job alone has it, nothing shows which it is. A job with no address of its own
    (`silent`) can be the one at your link too, unless another's address says something that your link does.
    """
    yours = _said_after(url)
    theirs = [(copies, [_said_after(j["url"]) for j in copies if id(j) not in silent]) for copies in there]
    values: dict[str, list[str]] = {}  # of each name, one for each job that has it
    for _, said in theirs:
        for name, value in set().union(*said):
            values.setdefault(name, []).append(value)

    def at_yours(names: set[str]) -> list[list[Job]]:
        telling = {(name, value) for name, value in yours if name in names}
        found = [copies for copies, said in theirs if telling in [{p for p in one if p[0] in names} for one in said]]
        nameless = [copies for copies, said in theirs if not said]
        if not any(telling & one for _, said in theirs for one in said):
            return found + nameless
        told = all(name in names or CAME_FROM.fullmatch(name) for name, _ in yours)
        return found if told or not nameless else []

    names = {name for name in values if not CAME_FROM.fullmatch(name)}
    found = at_yours(names)
    if len(found) == 1 and any(name in names for name, _ in yours):
        return found
    if any(len(values.get(name, ())) == 1 for name, _ in yours if name not in names):
        return []
    return at_yours(names | {name for name, given in values.items() if len(set(given)) > 1})


def _beside_unnamed(url: str, there: list[list[Job]], named: list[list[Job]], silent: set[int]) -> list[list[Job]]:
    """Those that can be the one at `url` when one or more of `there`, the jobs at that page, have no address (`silent`).

    One with no address is the one there, unless another's address may name your link's job (`_same_number`). That one
    goes first when it alone does so and leaves no doubt, and with a doubt none is taken. When several have the id and
    none is sure, the id is no job's. One with no address that is on the page again under another id is not the one at your
    link either, unless it is the only one there.
    """
    holding = [(copies, sure) for copies in named if (sure := _same_number(url, copies[0]["url"])) is not False]
    exact = [copies for copies, sure in holding if sure and copies in there]
    if len(exact) == 1:
        return exact
    if len(holding) == 1 or any(sure for _, sure in holding):
        return [copies for copies, sure in holding if sure and len(holding) == 1]
    yours = _own_ids(url)
    others = [c[0] for c in named if yours and (ids := _own_ids(c[0]["url"])) and not ids & yours]
    again = {(j["title"], j["text"]) for j in others if j["title"] and j["text"]}
    left = [c for c in there if id(c[0]) not in silent or (c[0]["title"], c[0]["text"]) not in again] or there
    return left if len(left) == 1 else _told_apart(url, left, silent)


def pick(url: str, jobs: list[Job], slug: str = "", unnamed: list[Job] | None = None) -> Job | None:
    """The one listing among `jobs` that is the advert at `url`, or None when none is, or several could be.

    In order: the one that an "/apply" page is of (`_is_applied_for`); the same page (`_page`), and of several there the one that `_told_apart` finds; an id in the address that
    one listing alone holds; the one listing whose address the given one starts with, up to a "/", as an apply page's
    does. An id found in several listings' addresses, or in the board's own name (`slug`), never counts. A job listed
    once for each place is one listing (`once_a_job`). `unnamed` are those with no address of their own, which have your
    link in its place, so they are only at your link when no other's address may name it (`_beside_unnamed`).
    """
    silent = {id(j) for j in unnamed or []}
    each = [(copies, _page(copies[0].get("url") or "")) for copies in once_a_job(jobs)]
    named = [(copies, at) for copies, at in each if any(id(j) not in silent for j in copies)]
    want = _page(url)
    there = [copies for copies, at in each if at == want]
    applied = [copies for copies, _ in named if _is_applied_for(url, copies[0]["url"])]
    if len(applied) == 1 and all(at != want for _, at in named):
        same = applied
    elif len(named) < len(each):
        same = _beside_unnamed(url, there, [copies for copies, _ in named], silent)
    elif len(there) == 1:
        same = [] if all(_names_another(url, j["url"]) for j in there[0]) else there
    elif there:
        same = _told_apart(url, there, silent)
    else:
        held = Counter(i for copies, _ in named for i in posting_ids(copies[0].get("url") or ""))
        ids = {i for i in posting_ids(url) if held[i] == 1 and i not in slug.lower()}
        same = [copies for copies, _ in named if ids & posting_ids(copies[0].get("url") or "")]
        own = _own_ids(url)  # when the listing has another of its own, the one that both have is the company's
        same = [c for c in same if not own or not (its_own := _own_ids(c[0]["url"])) or own & its_own]
        path = normalised(url).partition("?")[0]
        same = same or [c for c, _ in named if any(path.startswith(f"{normalised(j.get('url') or '')}/") for j in c)]
    if len(same) != 1:
        return None
    # The one whose own address says the most of what your link does, or the first
    yours = _said_after(url)
    its = max(same[0], key=lambda j: 0 if id(j) in silent else len(yours & _said_after(j["url"])))
    return in_every_place(same[0], its)


def _odd(source: str, e: Exception | None) -> Advert:
    """What came of an answer that could not be read, with a line in the log that names the file with its traceback."""
    odd = sources.Unreadable()
    odd.met(source, e)
    odd.tell([source])
    return Advert(Outcome.ODD)


def _from_board(entry: dict[str, str], url: str) -> Advert | None:
    """The advert at `url` read through its board's own reader, or None to try the page itself next.

    ODD, with no job, also means to try the page, and that the board is the one to name when that has no advert either.
    A slug read from the address is checked first (`job_boards.slug_ok`), so an odd one never becomes a board's address.
    """
    if not slug_ok(entry):
        return None
    others: list[Job] = []
    try:
        if read_one := ats.ONE_POSTING.get(entry["ats"]):
            found = read_one(entry["slug"], url)
        else:
            others = ats.board(entry)
            found = pick(url, others, entry["slug"])
    except Exception as e:  # noqa: BLE001 - a board's answer is untrusted, and a bad one only means trying the page
        known = isinstance(e, sources.SourceDownError) and e.why != web.Refusal.ODD  # it is gone, busy or away
        return None if known else _odd(f"{entry['ats']}:{entry['slug']}", e)
    if not found or not found["title"] or not is_web(found["url"]):
        return None
    return Advert(Outcome.FOUND, found, Route.BOARD, others, entry)


# Markdown's marks round a whole line, as text copied from a web page into Obsidian has them. A heading's come first,
# with a space after them, and more may close it, with a space before those. So "C#" and "#1" are no headings.
_HEADING = re.compile(r"#{1,6}(?:\s+|$)")
_EMPHASIS = re.compile(r"(\*{1,3})([^*]+)\1|(_{1,3})([^_]+)\3")
# What ends a line besides a newline. `listings.printable` would make a space of it, or leave it out
_LINE_ENDS = re.compile(r"\r\n?|[\v\f\x1c-\x1e]")


def plain_title(line: str) -> str:
    """A line of Markdown without the marks round the whole of it: those of a heading, and of bold or italics."""
    for _ in range(3):  # a heading, bold and italics can each hold another
        line = line.strip()
        if m := _HEADING.match(line):
            line = line[m.end() :]
            opened = line.rstrip("#")
            line = line if opened and not opened[-1].isspace() else opened
        elif m := _EMPHASIS.fullmatch(line):
            line = m[2] or m[4]
    return line.strip()


def _pasted(url: str, text: str, company: str) -> Advert:
    """The advert from text you pasted: its first line with a letter or digit is the title, and nothing is fetched.

    That line loses the Markdown round it, and the advert begins with it. On a job board rolecrawl reads, the company
    falls back to the board's name and the address is normalised, as a run's crawl of that board names them, so the role
    is known again when a run finds it.
    """
    words = listings.printable(
        _LINE_ENDS.sub("\n", clean(text.translate(listings.WINDOWS_1252)))
    )  # in the order that job() has them
    titles = ((line, plain_title(line)) for line in words.splitlines())
    first, title = next((t for t in titles if any(map(str.isalnum, t[1]))), ("", ""))
    if not title:
        return Advert(Outcome.EMPTY_TEXT)
    address = saved_as(url)
    entry = None if never_read(url) else board_of(address)
    host = (up.urlsplit(url).hostname or "").removeprefix("www.")
    co = company.strip() or (entry["slug"].split("/")[0] if entry else host)
    listing = listings.job("pasted", co, title[:TITLE_MAX], "", "", address)
    listing["text"] = title + words.partition(first)[2]  # with your own Markdown in it, so it has no other shape
    return Advert(Outcome.FOUND, listing, Route.PASTED, board=entry)


def _from_page(url: str, company: str) -> Advert:
    """The advert from the page itself: a Greenhouse board it embeds, else its schema.org JobPosting markup.

    Workable's short link leads to the page that names the company, so its board is read first. When the
    board lacks the advert, a Workable page may show another job: markup counts only if its address holds the link's code.
    """
    page = web.fetch(url)
    if page.body is None:
        return Advert(REFUSED[page.refused])
    short = WORKABLE_SHORT.match(url)
    entry = board_of(normalised(page.url if short else url))
    if short and entry and (found := _from_board(entry, url)) and found.job:
        return found
    token = GREENHOUSE_EMBED.search(page.body) if "gh_jid" in up.urlsplit(url).query else None
    if token and (found := _from_board({"ats": "greenhouse", "slug": token.group(1)}, url)) and found.job:
        return found
    code = WORKABLE_CODE.match(url)
    in_full = set()  # the addresses that the markup itself gives in full
    unnamed: list[Job] = []  # those for which it gives none, which have your link

    def one(p: dict[str, Any]) -> Job | None:
        if code and code[1].lower() not in posting_ids(p.get("url") or ""):
            return None
        job = careers_pages.posting_job(p, url, company, page.url)
        if is_web(p.get("url") or ""):
            in_full.add(job["url"])
        elif not p.get("url"):
            unnamed.append(job)
        return job

    sources.forget_unread()
    jobs = sources.read_each(careers_pages.job_postings(page.body), one)
    alone = len(jobs) == 1 and not (_page(jobs[0]["url"]) == _page(url) and _names_another(url, jobs[0]["url"]))
    chosen = jobs[0] if alone else pick(url, jobs, unnamed=unnamed)
    if not chosen or not chosen["title"]:
        lost, why = sources.unread()  # the one you gave may be among them
        return _odd(f"careers:{url}", why) if lost else Advert(Outcome.NO_POSTING)
    entries = entries_of(chosen, jobs)
    # The markup's own url is untrusted. One that is not in full gives way to yours, as some sites give every job that of
    # the page that lists them. Where it told which of several postings is at your link, it is the one a run finds
    several = len({(j["title"], j["text"]) for j in jobs}) > 1  # one job can be there once for each of its places
    told = several and is_web(chosen["url"]) and _page(chosen["url"]) == _page(url)
    if not (chosen["url"] in in_full or told) or job_feeds.keeps_link(url):
        for j in (chosen, *entries):
            j["url"] = url.strip()
    # A board address whose reader missed still names its board, so its company is added like any other.
    return Advert(Outcome.FOUND, chosen, Route.CAREERS, entries, entry)


REFUSED = {
    web.Refusal.NOT_WEB: Outcome.BAD_ADDRESS,
    web.Refusal.ROBOTS: Outcome.ROBOTS,
    web.Refusal.NO_RULES: Outcome.ROBOTS,
    web.Refusal.TOO_LONG: Outcome.TOO_LONG,
    web.Refusal.NOT_PUBLIC: Outcome.NOT_PUBLIC,
    web.Refusal.UNREACHED: Outcome.UNREACHED,
    web.Refusal.BUSY: Outcome.NO_ANSWER,
    web.Refusal.GONE: Outcome.NO_ANSWER,
    web.Refusal.NO_ANSWER: Outcome.NO_ANSWER,
    web.Refusal.REFUSED: Outcome.NO_ANSWER,
    web.Refusal.ODD: Outcome.NO_ANSWER,
    web.Refusal.NONE: Outcome.NO_ANSWER,  # never given with no body, named so every reason has an outcome
}


def advert(url: str, text: str = "", company: str = "") -> Advert:
    """One advert from its address, or from text you pasted, in the shared listing shape, tried in this order:

    1. A site in sites.NEVER_READ is never fetched: its text has to be pasted.
    2. Pasted text is used as it is, and nothing is fetched.
    3. On a job board rolecrawl reads, its reader reads the board and the posting is picked out, so the
       listing keeps the address a later run's crawl gives it.
    4. Otherwise the page itself, through web.fetch: robots.txt and the public-address rule apply. Workable's
       short link names no company, so the page it leads to tells whose job board to read as in 3.
    5. Nothing found: the outcome says why.

    `company` names the company where the page or text does not; pasted text falls back to the address's host.
    """
    if not is_web(url.strip()):
        return Advert(Outcome.BAD_ADDRESS)
    if never_read(url) and not text.strip():
        return Advert(Outcome.NEVER_READ)
    if text.strip():
        return _pasted(url, text, company)
    # Normalised first, so a host typed in capitals names the same board as a run's lower-case one
    board = _from_board(entry, url.strip()) if (entry := board_of(normalised(url))) else None
    if board and board.job:
        return board
    page = _from_page(url.strip(), company)
    return board if board and page.job is None and page.outcome != Outcome.UNREACHED else page
