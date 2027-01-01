"""What code alone can judge of a new CV and letter, beyond their pages, their claims and the rules every one follows.

Each check returns sentences for the person who drafts, each starting with the document that it is about. draft.py
decides which of them fail a draft, and which have it written once more. Nothing here knows a profession. What needs
the meaning of a sentence is asked in prompts/draft-check.md instead.
"""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from typing import NamedTuple

from . import page_text, places
from .page_text import words_of

HEADLINE = "Headline"  # what a sentence about the line under your name starts with: both documents have it
HEADLINE_WORDS = 10  # the prompt asks for eight at most, and a line of an A4 page holds about ten
LETTER_WORDS = 280  # for each page: what is read to its end. WORDS_A_PAGE in draft.py is what fits on one
POINT_WORDS = 40  # the prompt asks for 30 at most, which is two printed lines
JOB_POINTS = 9  # the prompt asks for 8 at most in the newest job
SKILL_WORDS = 60  # four short lines of them have about 40


def _body(page: str) -> str:
    """A page from its first section on, without what is never printed. All of it when it has no section."""
    page = re.sub(r"(?is)<!--.*?-->|<(style|script|head)\b.*?</\1\s*>", " ", page)
    first = re.search(r"(?i)<h2\b", page)
    return page[first.start() :] if first else page


def _text(markup: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def _start(text: str, most: int = 8) -> str:
    """The first words of a text, in quotation marks, to find it by."""
    words = text.split()
    return f'"{" ".join(words[:most])}{"..." if len(words) > most else ""}"'


# ---------- the headline ----------

# Words that give a title its rank, and how a title may shorten or join them
RANKS = frozenset((
    "senior", "staff", "principal", "lead", "head", "chief", "director", "president", "manager", "supervisor", "dean",
    "matron",
))  # fmt: skip
SHORT = {
    "sr": "senior", "leader": "lead", "vp": "vice president", "ceo": "chief executive", "cto": "chief technology",
    "cfo": "chief financial", "coo": "chief operating", "cio": "chief information", "cmo": "chief marketing",
    "cpo": "chief product", "ciso": "chief security", "headteacher": "head teacher", "headmaster": "head teacher",
    "headmistress": "head teacher",
}  # fmt: skip
BELOW = frozenset(("deputy", "assistant", "associate", "trainee", "vice"))  # a post under the one that is named
THEIRS = re.compile(r"(?i)\b(?:references|referees)\b")  # a section of other people's titles
MAY_USE = re.compile(r"(?i)titles i can use\b")  # the section of your evidence that lists them
# What stands after these is somebody else's post: "Assistant to the Director", "reporting to the Head of Operations"
WHOSE = re.compile(
    r"(?i)\b(?:(?:to|for|with|under|by)\s+(?:the|an?|our|my|their)|(?:report\w*|assistant|secretary|pa|advis[eo]r)\s+to)\b"
    r"[^,;|(\u2022\u00b7]*"
)
HELD = re.compile(
    r"(?i)\b(?:promoted|appointed|hired|employed|worked|acted)\s+(?:to|as)\s+([^.;:,(]*)"
)  # in any sentence
TITLE_WORDS = 12  # a line beside some dates with more is a sentence


def _lines(markup: str) -> list[str]:
    """The text of some HTML, a line for each block and without the points of its lists."""
    markup = re.sub(r"(?is)<li\b.*?</li\s*>", "\n", markup)
    lines = re.split(r"(?i)</?(?:p|h\d|d[dtl]|div|t[rd]|section|article|ul|ol)\b[^>]*>|<br[^>]*>|\n\s*\n", markup)
    return [said for line in lines if (said := _text(line))]


def _beside_dates(lines: Sequence[str]) -> list[str]:
    """The dated lines of some text, and the short ones right above and below each: an employer, a title."""
    dated = {i for i, line in enumerate(lines) if STRETCH.search(line) and len(line.split()) <= ENTRY_WORDS}
    near = {n for i in dated for n in (i - 1, i + 1) if 0 <= n < len(lines)}
    return [
        line
        for i, line in enumerate(lines)
        if i in dated or (i in near and len(line.split()) <= TITLE_WORDS and not line.endswith("."))
    ]


def titles_held(evidence: str, master: str) -> list[str]:
    """Each line of your evidence and your master CV that names a post of yours: a dated one, or one right beside it.

    So do what stands under your name, the headings inside a section of your CV, the lines under "Titles I can use"
    before their colon, and a sentence that says what you were promoted to or worked as. Other prose and a referee's
    title do not count, as the post in them may be anybody's. Where none of these is found, every line counts, as the
    titles must be written some other way.
    """
    found, lines, listed, level, skip = [], [], False, 0, False
    for line in filter(None, map(str.strip, evidence.splitlines())):
        if heading := re.match(r"(#{1,6})\s+(.*)", line):
            if not level or len(heading[1]) <= level:
                listed, skip = bool(MAY_USE.match(heading[2])), bool(THEIRS.search(heading[2]))
                level = len(heading[1]) if listed or skip else 0
            if not level:
                lines.append(heading[2])
                found += [heading[2]] if re.search(r"\b(?:19|20)\d\d\b", heading[2]) else []
        elif listed:  # the first cell of a table, or "Designer, never lead designer: ...", which names one
            title = re.split(r"(?i):|\b(?:never|not|no|avoid|without)\b", line.strip("| ").partition("|")[0])[0]
            found += [title] if len(title.split()) <= TITLE_WORDS else []
        elif not level:
            found += HELD.findall(line)
            lines += [] if re.match(r"[-*+]\s", line) else [line]
    above = re.sub(r"(?is)<!--.*?-->|<(style|script|head|h1)\b.*?</\1\s*>", " ", re.split(r"(?i)<h2\b", master)[0])
    found += [line for line in _lines(above) if RANKS & set(_in_full(line))]  # what you call yourself
    for section in re.split(r"(?i)(?=<h2\b)", _body(master)):
        if not THEIRS.search(_text(section.partition("</h2")[0])):
            found += map(_text, re.findall(r"(?is)<h[3-6]\b[^>]*>(.*?)</h[3-6]\s*>", section))
            found += [*_beside_dates(_lines(section)), *HELD.findall(_text(section))]
    titles = [*found, *_beside_dates(lines)] or [*evidence.splitlines(), *page_text.sentences(_body(master))]
    return list(dict.fromkeys(WHOSE.sub(" ", said) for said in titles))


def _in_full(text: str) -> list[str]:
    return [word for w in words_of(text) for word in SHORT.get(w, w).split()]


def rank_not_held(headline: str, titles: Sequence[str]) -> list[str]:
    """A failure for a rank in the headline that none of your `titles_held` gives you with that work.

    It is held when one has it within three words of another word of the headline: "Senior Engineer" backs "Senior
    product engineer", and "Senior swimming coach" does not. A deputy's title does not back the post above it. English
    only.
    """
    mine = _in_full(headline)
    work = set(mine) - RANKS - BELOW - {"of", "and", "the", "in", "for", "a", "an"}
    told = [_in_full(title) for title in titles]

    def under(line: list[str]) -> set[str]:
        """Which words right before a rank put the post below it. One before an "and" belongs to another title."""
        return set(BELOW) & set(line[-1:] if line[-1:] in (["and"], ["or"]) else line[-2:])

    def held(rank: str) -> bool:
        return any(
            word == rank
            and under(line[:i]) <= set(mine)
            and (not work or work & {*line[max(0, i - 3) : i], *line[i + 1 : i + 4]})
            for line in told
            for i, word in enumerate(line)
        )

    return [
        f'{HEADLINE}: "{headline}" gives you a rank that none of your job titles has for that work: "{rank}". Use a '
        "title that your evidence has, or leave the rank out"
        for rank in dict.fromkeys(w for w in mine if w in RANKS)
        if not held(rank)
    ]


def long_headline(headline: str) -> list[str]:
    """A finding for a headline that will not stand on one line."""
    n = len(headline.split())
    said = f'{HEADLINE}: "{headline}" has {n} words, and it has to stand on one line. Use at most 8'
    return [said] if n > HEADLINE_WORDS else []


# ---------- the order of the CV ----------

Month = tuple[int, int]  # a year, and its month or 0 when none is given


def _months() -> dict[str, int]:
    """The number of each month by its name, in every language that data/places.toml has, and as English cuts it short.

    A name that is another month in another language, such as "listopad", is left out.
    """
    found: dict[str, set[int]] = {"sept": {9}}
    for form in places.DATES.values():
        for n, name in enumerate(form.get("months", ()), 1):
            found.setdefault(name.casefold(), set()).add(n)
    for n, name in enumerate(places.DATES["en"]["months"], 1):
        found.setdefault(name[:3].casefold(), set()).add(n)
    return {name: min(ns) for name, ns in found.items() if len(ns) == 1}


MONTHS = _months()
NOW = (9999, 12)
_POINT = r"(?:(?P<{0}m>[^\W\d_]+)\.?,?\s+(?:de\s+)?|(?P<{0}n>0?[1-9]|1[0-2])\s?[/.]\s?)?(?P<{0}y>(?:19|20)\d\d)"
# "April 2019 to now", "03/2019 - 05/2021", "2019-2021". Nothing else counts: a year alone may be any kind of date.
STRETCH = re.compile(
    rf"(?<!\d){_POINT.format('a')}\s*(?:[-\u2010-\u2015]|\b(?:to|until|till|bis|à|au|a|al|tot|til)\b)\s*"
    rf"(?:{_POINT.format('b')}(?!\d)|(?P<now>now|today|present|current|date|ongoing|heute|aujourd['\u2019]hui|présent"
    r"|presente|actualidad|hoy|oggi|heden|atual|hoje|nu|nå)\b)",
    re.I,
)
ENTRY_WORDS = 25  # a line with more is a sentence, and its dates may be those of anything


class Entry(NamedTuple):
    """One dated line of a CV, such as a job or a course: when it started and ended, and the line."""

    start: Month
    end: Month
    text: str


def _month(m: re.Match[str], part: str) -> Month:
    number = m[f"{part}n"]
    return int(m[f"{part}y"]), int(number) if number else MONTHS.get((m[f"{part}m"] or "").casefold(), 0)


def entries(markup: str) -> list[Entry]:
    """The dated lines of some of a CV's HTML, in its order. A point in a list is none: it is about the job above it."""
    found = []
    for line in page_text.sentences(re.sub(r"(?is)<li\b.*?</li\s*>", "\n", markup)):
        m = STRETCH.search(line)
        if m and len(line.split()) <= ENTRY_WORDS:
            found.append(Entry(_month(m, "a"), NOW if m["now"] else _month(m, "b"), line))
    return found


def _later(a: Month, b: Month) -> bool:
    """Whether `a` is surely after `b`: in one year, only when both give a month."""
    return a[0] > b[0] or (a[0] == b[0] and a[1] > b[1] > 0)


def turned_round(cv: str, master: str) -> list[str]:
    """A failure for each section that puts an older entry above a newer one, where your master CV has them newest first.

    An entry is newer only when it both started and ended later, so jobs held side by side are never turned round. Your
    own order stands, whatever it is: two entries are compared only when one section of your master CV has both.
    """
    yours = [
        {(e.start, e.end): i for i, e in reversed(list(enumerate(entries(section))))}
        for section in re.split(r"(?i)(?=<h2\b)", _body(master))
    ]

    def newest_first(above: Entry, below: Entry) -> bool:
        """Whether your master CV has these two the other way round, in each section that has both."""
        old, new = (above.start, above.end), (below.start, below.end)
        places_of = [(order[new], order[old]) for order in yours if new in order and old in order]
        return bool(places_of) and all(first < then for first, then in places_of)

    bad = []
    for section in re.split(r"(?i)(?=<h2\b)", _body(cv)):
        listed = entries(section)
        for i, above in enumerate(listed):
            newer = next(
                (
                    below
                    for below in listed[i + 1 :]
                    if _later(below.start, above.start) and _later(below.end, above.end) and newest_first(above, below)
                ),
                None,
            )
            if newer:
                bad.append(
                    f"CV: puts {_start(above.text)} above {_start(newer.text)}, which is newer. Keep the newest first, "
                    "as your master CV has them"
                )
                break
    return bad


def _listed(line: str) -> bool:
    """Whether a line of text only lists names, such as tools or skills: a few words between each comma and the next."""
    parts = [p for p in re.split(r"[,;|/\u2022\u00b7]|\band\b", line) if p.strip()]
    return len(line.split()) <= 4 or (len(parts) >= 3 and len(line.split()) / len(parts) <= 4)


def skills_first(cv: str) -> list[str]:
    """A finding for a long block of skills between the top of a CV and its first dated entry.

    A CV with no dates in it has no job to put first, so nothing is said of it.
    """
    sections = re.split(r"(?i)(?=<h2\b)", _body(cv))
    first = next((i for i, section in enumerate(sections) if STRETCH.search(_text(section))), 0)
    above = [re.sub(r"(?is)<h2\b.*?</h2\s*>", " ", section) for section in sections[:first]]
    words = sum(len(line.split()) for section in above for line in page_text.sentences(section) if _listed(line))
    said = (
        f"CV: {words} words of skills stand above the first job, and a quick reader may get no further. Keep at most four "
        "short lines of what this advert asks for, or move the whole section below the jobs"
    )
    return [said] if words > SKILL_WORDS else []


# ---------- how a point starts ----------

# What a verb of finished work looks like in English. A word such as "need" counts too, which does no harm here.
_DID = (
    r"(?:(?:re|co|out|over|under)-?)?(?:[a-z]{2,}ed|led|built|made|ran|wrote|won|cut|set|held|kept|took|gave|brought|drew"
    r"|taught|grew|found|sold|bought|met|chose|saw|drove|spoke|began|put|hit|dealt|did|got|sent|spent|went|flew)"
)
_STARTS_DONE = re.compile(rf"\W*(?:\w+ly )?{_DID}\b", re.I)
_THEN_DONE = re.compile(rf"(?:\w+ly |I |I['\u2019]ve )?{_DID}\b|I\b")  # "...: moved the stock", "...: I moved it"
_AS_I = re.compile(r"(?:^|(\S+)\s+)(I(?:['\u2019](?:ve|m|d|ll))? [a-z]\w* ?\w*)")  # never the I of "Phase I trial"


def _points_that(points: Sequence[str], does: str, do: str, instead: str) -> list[str]:
    """One finding for some points of a CV, with how the first three start. None for no points."""
    many = f"a point {does}" if len(points) == 1 else f"{len(points)} points {do}"
    return [f"CV: {many}: {', '.join(map(_start, points[:3]))}. {instead}"] if points else []


def _points(cv: str) -> list[str]:
    return [_text(p) for p in re.findall(r"(?is)<li\b[^>]*>(.*?)</li\s*>", _body(cv))]


def _says_i(point: str) -> str:
    """The words from an "I" on, or "" when a point has none."""
    return next((m[2] for m in _AS_I.finditer(point) if not (m[1] or "")[:1].isupper()), "")


def _result_first(point: str) -> str:
    """What stands before the colon of a point that only then says what was done, or "" when it is no such point."""
    before, _, after = point.partition(": ")
    turned = len(before.split()) >= 3 and _THEN_DONE.match(after) and not _STARTS_DONE.match(before)
    return before if turned else ""


def turned_points(cv: str, master: str) -> list[str]:
    """Findings for the points that say what came of the work and only then what you did, and for those that say "I".

    A reader goes down the first words of a list, and there they have to find the work. A point that your master CV has
    so stands, and so do all when it writes most of them that way. A CV in another language than English is left alone.
    """
    if re.search(r"""(?i)<html\b[^>]*\blang\s*=\s*["']?(?!en\b)[a-z]""", cv):
        return []
    mine, theirs, found = _points(cv), _points(master), []
    for wrong, does, do, instead in (
        (
            _result_first,
            "says what came of the work before what you did",
            "say what came of the work before what you did",
            "Start with the verb, and say the result later in the same sentence",
        ),
        (_says_i, 'says "I"', 'say "I"', "Start with the verb, and leave the word out"),
    ):
        if 2 * len([p for p in theirs if wrong(p)]) <= len(theirs):
            said = [(p, words) for p in mine if (words := wrong(p)) and not any(words in point for point in theirs)]
            shown = [words if wrong is _says_i else p for p, words in said]
            found += _points_that(shown, does, do, instead)
    return found


# What tells where a piece of work stands, which makes it smaller: "still in progress", "once the new shop opens". It is
# an aside about your own work only where it is set apart (", still in progress", "and it is still being tested"), where
# it says of one thing that it "is" so, or where a clause starts with what it is about ("Two of the tools are not yet
# live"). What the work itself was about has none of these: "which orders are in progress", "once the load is done".
_DONE = r"(?:live|launched|released|finished|published|opened|(?<=yet )(?:open|in use)|in use yet)\b"
_AHEAD = (
    r"yet to (?:launch|open|go live|be \w+ed)\b"
    r"|still (?:being|to be) (?:built|tested|written|finished|developed|made|designed|reviewed|rolled out)\b"
)
_IS = (  # what may follow "is" or "has"
    rf"(?: (?:still|now|currently))? (?:in progress\b|a work in progress\b|{_AHEAD}|(?:not|yet) (?:yet )?(?:been )?{_DONE})"
    rf"|n['\u2019]t (?:yet )?(?:been )?{_DONE}"
)
# After a noun, "'s" may be a possessive, as in "the kitchen's in progress orders".
_S = r"(?:(?:(?<=\bit)|(?<=\bthis)|(?<=\bthat)|(?<=\bwhich))['\u2019]s|['\u2019]s(?! in progress \w))"
_ONE = rf"(?: (?:is|has)|{_S})(?:{_IS})"
_SOME = rf"(?: (?:is|has|are|have)|{_S}|['\u2019](?:re|ve))(?:{_IS})"
_AND = r"(?:and|but|though|although)"
_SET = r"[,;(\u2013\u2014] ?"  # what sets words apart
_SUBJECT = (  # what a clause starts with when it is about a piece of work
    r"(?:The|My|Our|Its|This|That|These|Those|It|They|Both|One|Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten|\d+"
    r"|(?:Some|Most|Part|Half) of)\b"
)
_NOT_WHICH = r"(?<!\bthat)(?<!\bwhich)(?<!\bwho)"  # "the orders that are still in progress" tells which orders
_HABIT = r"(?![^,.;]*\b(?:until|unless|when|whenever|while)\b)"  # "the vans are not released until I check the load"
# "Results are not released before a second check" is a routine. With "yet" it says where the work stands.
_NEGATED = re.compile(r"\bnot\b|n['\u2019]t\b")
_UNTIL_THEN = re.compile(r"(?:(?!\b(?:and|but|though|although)\b)[^,.;()\u2013\u2014])*\b(?:before|without)\b", re.I)
_YET = re.compile(r"[^,.;]*\byet\b", re.I)
_STANDS = re.compile(
    rf"(?:^|{_SET}(?:{_AND} )?)"
    rf"(?P<apart>(?:still |now |currently )in progress\b|(?:still )?a work in progress\b|not yet {_DONE}|{_AHEAD})(?! or\b)"
    r"|[,(] ?(?P<alone>in progress)(?=\W*$|[,;)])(?!, (?:and |or )?[\w-]+(?:\W*$|[,)]|(?: and| or) ))"
    rf"|\b(?:that|which)(?P<one>{_ONE})"
    rf"|{_SET}(?:it|this|they|(?:{_AND} )?(?:(?:[\w-]+ of )?which|that)|{_AND})?(?P<which>{_SOME}){_HABIT}"
    rf"|^{_SUBJECT}[^,;]*?{_NOT_WHICH}(?P<start>{_SOME}){_HABIT}"
    rf"|\b{_AND} {_SUBJECT}(?: [\w'\u2019-]+){{0,4}}?{_NOT_WHICH}(?P<clause>{_SOME}){_HABIT}"
    r"|\b(?P<branch>on a (?:(?:separate|feature|side|development|test) )?branch)(?=\W*$|[,;.)]| until| for now)"
    r"|\b(?P<once>once (?:(?:the|its|their|that)\b(?: [\w'\u2019-]+){1,4}?|it|they) "
    r"(?:launch(?:es)?|goes live|go live|(?:is|are) (?:live|released))\b"
    r"|once (?:it|(?:the|its|their) new(?: [\w'\u2019-]+){1,3}?) opens?\b)",
    re.I,
)
# Before such words, what makes them about the work's subject: "while a match is in progress", "any repair that is"
_ABOUT = re.compile(
    r"\b(?:while|when|whenever|who|what|where|whether|if|which(?= \w))\b[^,;]*$|\b(?:each|every|any|no)\b(?: [\w-]+){0,4} ?$",
    re.I,
)
_ROUTINE = re.compile(r"\b(?:each|every|any|always)\b", re.I)  # "checked each page once it goes live"


def _stands(line: str) -> list[str]:
    """The words of a sentence that say how far a piece of the person's own work has got."""
    said = []
    for m in _STANDS.finditer(line):
        kind = m.lastgroup or ""
        before = line[: m.start(kind)]
        repeated = kind in {"once", "branch", "clause"} and " new " not in m[kind] and _ROUTINE.search(before)
        routine = repeated or (
            _NEGATED.search(m[kind]) and _UNTIL_THEN.match(line, m.end(kind)) and not _YET.match(line, m.start(kind))
        )
        if not routine and (kind in {"once", "branch"} or not _ABOUT.search(before)):
            said.append(re.sub(r"^['\u2019]\w+", "", m[kind]).strip())  # "it's still in progress"
    return said


def asides(cv: str, paragraphs: Sequence[str]) -> list[str]:
    """Findings for the words that say where a piece of work stands, in the points of a CV and in a letter.

    The verb says what you did, and is true however far the work is. A course that is "in progress" stands, as only a
    point that starts with what you did counts. English only.
    """
    said = {
        "CV": [s for p in _points(cv) if _STARTS_DONE.match(p) for s in _sentences(p)],
        "Cover letter": [s for p in paragraphs for s in _sentences(p)],
    }
    found = []
    for document, lines in said.items():
        words = list(dict.fromkeys(words for line in lines for words in _stands(line)))
        if words:
            quoted = ", ".join(f'"{w}"' for w in words[:3])
            found.append(f"{document}: says where work stands: {quoted}. Say what you did, and leave the rest out")
    return found


def _sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.!?])\s+", text)


# ---------- length ----------


def many_points(cv: str) -> list[str]:
    """A finding for each job of a CV with more points than people read. A list of names, such as tools, has none."""
    jobs: list[tuple[str, list[str]]] = []
    for section in re.split(r"(?i)(?=<h2\b)", _body(cv)):
        jobs.append(("", []))  # what stands before a section's first dates belongs to no job
        for i, part in enumerate(re.split(r"(?is)<li\b[^>]*>(.*?)</li\s*>", section)):
            if i % 2:  # a point, and between two of them what may start the next job
                jobs[-1][1].append(_text(part))
            elif STRETCH.search(_text(part)):
                jobs.append((_start(_text(re.split(r"(?i)(?=<h[3-6]\b)|</h2\s*>", part)[-1])), []))
    counts = [(job, sum(not _listed(point) for point in points)) for job, points in jobs if job]
    return [
        f"CV: {job} has {n} points, and few readers get past {JOB_POINTS - 1}. Join those about the same work, and leave "
        "out what does nothing for this job"
        for job, n in counts
        if n > JOB_POINTS
    ]


def long_points(cv: str) -> list[str]:
    """One finding for the points of a CV that are too long to take in at a glance, with how the first three start."""
    long = [p for p in _points(cv) if len(p.split()) > POINT_WORDS and not _listed(p)]
    than = f"longer than {POINT_WORDS} words"
    return _points_that(long, f"is {than}", f"are {than}", "Give each one achievement, in at most 30 words")


def long_letter(paragraphs: Sequence[str], pages: int) -> list[str]:
    """A finding for a letter that has more words than people read to the end."""
    words, most = sum(len(p.split()) for p in paragraphs), LETTER_WORDS * pages
    said = f"Cover letter: has {words} words, and may have {most}. Leave whole facts out, as the CV has them"
    return [said] if words > most else []


# ---------- letters that sound alike ----------

LATEST = 12  # how many of your other letters a new one is held against, the newest first
ALIKE_WORDS = 6  # the shortest run of words that counts
ALIKE_IN = 3  # how many of those letters have to have it: one or two may be chance
ALIKE_NEW = 3  # how many of its words must be no part of a fact about you, such as "six years of teaching"
FACT_WORDS = 4  # the shortest run that is taken from your evidence, and so is a fact and no habit
# A sentence that says where to see your work. Each letter needs it, so it may be the same in all.
WHERE = re.compile(r"https?://|\bwww\.|\w\.[a-z]{2,}\b|\[[a-z]", re.I)


# ---------- what is said twice ----------

# A figure of two digits or more, such as "2,500" or "64%", with the word before it when that is a name ("Level 12")
_FIGURE = re.compile(r"(?<![\w.,])([A-Z][\w-]* )?(\d[\d.,]*\d%?|\d%)(?!\w)")
_YEAR = re.compile(r"(?:19|20)\d\d")
_THANKS = re.compile(
    r"\W*(?:many |with )?(?:thanks|thank you|i (?:really )?appreciate|i(?:['\u2019]m| am) grateful)\b", re.I
)
THANKS_WORDS = 12  # a longer sentence says something more than thanks


def _figures(text: str) -> list[str]:
    """The figures in a text that are no year, nor the number in a name. A word such as "Cut" before one is no name."""
    counts = (m for m in _FIGURE.finditer(text) if not m[1] or _STARTS_DONE.match(m[1]))
    return [m[2] for m in counts if not _YEAR.fullmatch(m[2])]


def _sections(cv: str) -> list[str]:
    return [part for part in re.split(r"(?i)(?=<h2\b)", _body(cv)) if _text(part)]


def summary(cv: str) -> str:
    """The text of a CV's first section, or "" when that has dates in it: the jobs come first, and nothing sums up."""
    first = _text(next(iter(_sections(cv)), ""))
    return "" if STRETCH.search(first) else first


def three_times(paragraphs: Sequence[str], cv: str) -> list[str]:
    """A finding for the figures that the letter, the CV's summary and another part of the CV all have."""
    letter, below = _figures(" ".join(paragraphs)), _figures(_text(" ".join(_sections(cv)[1:])))
    same = [f for f in dict.fromkeys(_figures(summary(cv))) if f in letter and f in below]
    shown = ", ".join(f'"{f}"' for f in same[:4])
    said = (
        f"CV: gives a figure in the summary and again below it, and the letter has it too: {shown}. Give it once here"
    )
    return [said] if same else []


def ends_on_thanks(paragraphs: Sequence[str]) -> list[str]:
    """A finding for a letter whose last words are a stock line of thanks, in a paragraph of any length. English only."""
    last = _sentences(paragraphs[-1].strip())[-1] if paragraphs else ""
    said = f"Cover letter: ends on a stock line: {_start(last, 12)}. End on the offer or the question before it"
    return [said] if _THANKS.match(last) and len(last.split()) <= THANKS_WORDS else []


_CAPITAL = r"[A-Z][\w&'\u2019-]*"
_NAME = rf"{_CAPITAL}(?: (?:(?:&|of|and|the) )?{_CAPITAL})*"
_BEFORE = re.compile(
    r"(?:At|In|On|By|For|From|With|When|While|After|Before|Since|As|And|But|The|Then|Here|There|Both|Last) "
)
# What makes such a name a time or a place instead: "Since Easter, the four labs", "In Harbourton, a farm", "Open Day"
_WHEN = re.compile(r"\b(?:in|on|since|after|before|until|till|during|last|next)(?: the)? $", re.I)
_DAYS = frozenset(
    [
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
        "day",
        "week",
        "weekend",
        "eve",
        "year",
        "easter",
        "christmas",
        "lent",
        "ramadan",
        "eid",
        "diwali",
        "hanukkah",
        "passover",
        "halloween",
        "spring",
        "summer",
        "autumn",
        "winter",
    ]
)
# Whom work was for, as a letter says it: "for Calder & Co", or "Norwell Foods, a wholesaler"
_FOR_WHOM = re.compile(rf"\b[Ff]or (?:the )?({_NAME})|\b({_NAME}), (?:an?|the|another) ")


def only_in_the_letter(paragraphs: Sequence[str], cv: str, evidence: str, advert: str) -> list[str]:
    """A finding for the names of clients and employers in the letter that the CV never gives.

    A reader looks for the letter's work in the CV, and cannot find it under "a law firm". A name counts when your
    evidence has it so and the advert does not.
    """
    page, theirs = (f" {' '.join(words_of(text))} " for text in (_text(cv), advert))
    found = []
    said = " ".join(paragraphs)
    for m in _FOR_WHOM.finditer(said):
        whole = _BEFORE.sub("", m[1] or m[2])  # "At Norwell Foods, a wholesaler"
        name = re.sub(r"['\u2019]s?$", "", whole)
        said_as = words_of(name)
        words = f" {' '.join(said_as)} "
        if name not in evidence or not said_as or re.search(r"-[a-z]", name):
            continue
        if said_as[-1] in _DAYS or words.strip() in MONTHS:
            continue
        if m[2] and _WHEN.search(said[: m.end(2) - len(whole)]):
            continue
        if words not in page and words not in theirs:
            found.append(f'"{name}"')
    names = ", ".join(dict.fromkeys(found))
    missing = f"CV: never names {names}, as the letter does. Name it there too, with the same few words on what it is"
    return [missing] if found else []


def _told(paragraph: str) -> list[str]:
    return words_of(" ".join(s for s in re.split(r"(?<=[.!?])\s+", paragraph) if not WHERE.search(s)))


def moulds(paragraphs: Sequence[str], others: Sequence[tuple[str, str]], facts: str) -> list[str]:
    """A finding for an opening and one for a close that share a run of words with several of your latest letters.

    `others` has the first and the last paragraph of each, the newest letter first. `facts` is your evidence and what is
    about this job: "six years of teaching" may be in every letter, and the sentence around it may not.
    """
    told = words_of(facts)
    known = {tuple(told[i : i + FACT_WORDS]) for i in range(len(told) - FACT_WORDS + 1)}
    found = []
    for does, at in (("opens", 0), ("closes", -1)) if paragraphs else ():
        mine = _told(paragraphs[at])
        theirs = [f" {' '.join(_told(other[at]))} " for other in others[:LATEST]]
        fact = {
            i + n
            for i in range(len(mine) - FACT_WORDS + 1)
            if tuple(mine[i : i + FACT_WORDS]) in known
            for n in range(FACT_WORDS)
        }
        runs = ((i, i + n) for n in range(len(mine), ALIKE_WORDS - 1, -1) for i in range(len(mine) - n + 1))
        for start, end in runs:
            run = " ".join(mine[start:end])
            same = sum(f" {run} " in t for t in theirs)
            if same >= ALIKE_IN and len(set(range(start, end)) - fact) >= ALIKE_NEW:
                found.append(
                    f'Cover letter: {does} with words that {same} of your latest letters have there too: "{run}". Say it '
                    "another way"
                )
                break
    return found


# ---------- what the advert says about AI ----------

_AI = (
    r"\b(?:AI|A\.I\.|[Aa]rtificial [Ii]ntelligence|Chat ?GPT|GPT|LLMs?|[Ll]arge [Ll]anguage [Mm]odels?|[Gg]enerative"
    r"|Copilot|Claude|Gemini)\b"
)
# AI as what the job or the applicant's past is about, such as "AI experience", and not as something to write with
_AI_WORK = re.compile(
    rf"{_AI}(?:[- ](?:tools?|systems?))?[- ](?:experience|skills?|knowledge|background|literacy|engineers?|developers?|teams?"
    r"|products?|platforms?|compan(?:y|ies)|start-?ups?|features?|applications?|projects?)\b"
)
# An application for a job, and never one that is a program
_PAGES = re.compile(
    r"\b(?:(?:cover|covering|motivation) letters?|(?:your|this|a job|job|written) applications?"
    r"|application (?:form|process|questions?|answers?|materials?)|this form|your (?:answers?|responses?)|interview(?:s|ing)?"
    r"|CVs?|r[ée]sum[ée]s?|when (?:you(?:['\u2019]re)? )?apply(?:ing)?)\b",
    re.I,
)
_PEOPLE = re.compile(r"\b(?:applicants?|candidates?)\b", re.I)
_FORBIDS = re.compile(
    r"\b(?:(?:do|must|should|may) not|don['\u2019]t|not to|never|avoid|refrain|cannot|can['\u2019]t|not (?:be )?(?:allowed"
    r"|permitted|accepted|considered)|how (?:you|candidates|applicants) (?:can|may|should)|prohibit\w*|disclos\w+"
    r"|own words|own voice|disqualif\w+|reject\w*|discard\w*)\b",
    re.I,
)
# As common in what an advert asks of a person: "must", "welcome". They count beside what an applicant writes.
_ALLOWS = re.compile(
    r"\b(?:must|without|instead of|rather than|allowed|permitted|welcome|free to|fine to|encourage\w*|discourage\w*"
    r"|yourself|rely|reliance|tell us|let us know)\b",
    re.I,
)
_WRITTEN_BY_IT = re.compile(
    rf"(?:{_AI})(?:(?: tools?)? to (?:write|sound|answer|draft|generate|complete|fill|apply|help you)|[- ](?:generated|written))"
    rf"|(?:written|generated) (?:by|with|using) (?:{_AI})"
)
_THEIRS = re.compile(r"\b(?:we|our team)\b(?:['\u2019]ll| may| might| will| can| do| also)* use\b|\bour use of\b", re.I)
AI_RULES = 2  # how many of its sentences are shown


def ai_rules(advert: str) -> list[str]:
    """The sentences of an advert that plainly tell applicants whether or how to use AI, the surest first.

    "We may use AI to read applications" is about the employer, and "you must know AI tools" about the job. A sentence
    that only names applicants has to forbid something, as "applicants must" and "are welcome" say what the job needs.
    English only.
    """
    found: list[tuple[bool, str]] = []
    before = ""
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", advert):
        said = " ".join(sentence.split()).lstrip("-*•> ")
        if not said:
            continue
        pages, forbids = bool(_PAGES.search(said)), bool(_FORBIDS.search(said))
        rule = forbids or bool(_ALLOWS.search(said))
        plain = re.search(_AI, _AI_WORK.sub(" ", said)) and ((pages and rule) or (forbids and _PEOPLE.search(said)))
        sent = pages or _PAGES.search(before) or (rule and re.search(r"(?i)\bapplications?\b", said))
        if (plain or (sent and _WRITTEN_BY_IT.search(said))) and not _THEIRS.search(said):
            found.append((not pages, said[:300]))
        before = said
    return [said for _, said in sorted(dict.fromkeys(found), key=lambda f: f[0])][:AI_RULES]
