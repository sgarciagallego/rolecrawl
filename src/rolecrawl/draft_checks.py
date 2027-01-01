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

# Words that give a title its rank. "Manager" is a kind of work too, and whoever did that work has the word for it.
RANKS = {
    "senior": "senior", "sr": "senior", "staff": "staff", "principal": "principal", "lead": "lead", "leader": "lead",
    "head": "head", "chief": "chief", "director": "director", "president": "president", "vp": "president",
    "manager": "manager", "supervisor": "supervisor",
}  # fmt: skip
DENIED = frozenset(("never", "not", "no", "avoid", "without"))


def rank_not_held(headline: str, supported: str) -> list[str]:
    """A failure for a rank in the headline that your evidence and master CV never give you with that work.

    It is held when they have it within three words of another word of the headline: "Senior Engineer" backs "Senior
    product engineer", and "warehouse staff" does not back "Staff engineer". English only.
    """
    mine = [RANKS.get(w, w) for w in words_of(headline)]
    work = set(mine) - set(RANKS) - {"of", "and", "the", "in", "for", "a", "an"}
    told = [[RANKS.get(w, w) for w in words_of(line)] for line in supported.splitlines()]

    def held(rank: str) -> bool:
        return any(
            word == rank
            and not any(w in DENIED or w.endswith("n't") for w in line[:i])
            and (not work or work & {*line[max(0, i - 3) : i], *line[i + 1 : i + 4]})
            for line in told
            for i, word in enumerate(line)
        )

    return [
        f'{HEADLINE}: "{headline}" gives you a rank that your evidence never gives you in that work: "{rank}". Use a '
        "title that it has, or leave the rank out"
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
    own order stands, whatever it is.
    """
    yours = {(e.start, e.end): i for i, e in reversed(list(enumerate(entries(_body(master)))))}
    bad = []
    for section in re.split(r"(?i)(?=<h2\b)", _body(cv)):
        listed = entries(section)
        for i, above in enumerate(listed):
            newer = next(
                (
                    below
                    for below in listed[i + 1 :]
                    if _later(below.start, above.start)
                    and _later(below.end, above.end)
                    and yours.get((below.start, below.end), len(yours)) < yours.get((above.start, above.end), -1)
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
        "short lines of what this advert asks for, and put the rest below the jobs"
    )
    return [said] if words > SKILL_WORDS else []


# ---------- length ----------


def long_points(cv: str) -> list[str]:
    """One finding for the points of a CV that are too long to take in at a glance, with how the first three start."""
    points = [_text(p) for p in re.findall(r"(?is)<li\b[^>]*>(.*?)</li\s*>", _body(cv))]
    long = [p for p in points if len(p.split()) > POINT_WORDS and not _listed(p)]
    if not long:
        return []
    many = "a point is" if len(long) == 1 else f"{len(long)} points are"
    shown = ", ".join(_start(p) for p in long[:3])
    return [f"CV: {many} longer than {POINT_WORDS} words. Give each one achievement, in at most 30: {shown}"]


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
# An application for a job, and never one that is a program
_APPLYING = re.compile(
    r"\b(?:applicants?|candidates?|(?:cover|covering|motivation) letters?|(?:your|this|a job|job|written) applications?"
    r"|application (?:form|process|questions?|answers?|materials?)|your (?:answers?|responses?)|interview(?:s|ing)?"
    r"|CVs?|r[ée]sum[ée]s?|when (?:you(?:['\u2019]re)? )?apply(?:ing)?)\b",
    re.I,
)
_A_RULE = re.compile(
    r"\b(?:do not|don['\u2019]t|not to|never|avoid|refrain|without|instead of|rather than|must|how (?:you|candidates|applicants) (?:can|may|should)|may not|cannot"
    r"|can['\u2019]t|not (?:be )?(?:allowed|permitted|accepted|considered)|prohibit\w*|disclos\w+|tell us|let us know"
    r"|own words|own voice|yourself|rely|reliance|disqualif\w+|reject\w*|discard\w*|allowed|permitted|welcome|free to"
    r"|fine to|encourage\w*|discourage\w*)\b",
    re.I,
)
_WRITTEN_BY_IT = re.compile(
    rf"(?:{_AI})(?:(?: tools?)? to (?:write|sound|answer|draft|generate|complete|fill|apply|help you)|[- ](?:generated|written))"
    rf"|(?:written|generated) (?:by|with|using) (?:{_AI})"
)
_THEIRS = re.compile(r"\b(?:we|our team)\b(?:['\u2019]ll| may| might| will| can| do| also)* use\b|\bour use of\b", re.I)


def ai_rule(advert: str) -> str:
    """The first sentence of an advert that plainly tells applicants whether or how to use AI, or "". English only.

    "We may use AI to read applications" is about the employer, and "you will build AI applications" about the job.
    """
    before = ""
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", advert):
        said = " ".join(sentence.split()).lstrip("-*•> ")
        if not said:
            continue
        here = bool(_APPLYING.search(said))
        rule = _A_RULE.search(said)
        plain = here and rule and re.search(_AI, said)
        sent = here or _APPLYING.search(before) or (rule and re.search(r"(?i)\bapplications?\b", said))
        by_it = sent and _WRITTEN_BY_IT.search(said)
        if (plain or by_it) and not _THEIRS.search(said):
            return said[:300]
        before = said
    return ""
