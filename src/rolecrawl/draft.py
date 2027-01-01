#!/usr/bin/env python3
"""Draft a role's CV and cover letter, check them, and say whether they are ready.

Usage:
  ./rolecrawl draft "<Company or part of the role folder name>"

Moving a card into To draft on the board does the same thing (see watch.py). One role at a
time, start to finish:

1. Research the role in depth if that hasn't been done: its Application note must say what
   the employer wants most, with your evidence for each item.
2. Draft the cover letter from the whole advert, that list, the company's profile, your
   evidence and your own words, following prompts/draft-letter.md and your writing guides. The
   same answer has the headline of both documents: the kind of work this advert is for.
3. Tailor your master CV to the role under that headline, following prompts/draft-cv.md.
4. Save both as HTML in the role's documents folder and print them to PDF.
5. Check them: the checks `./rolecrawl check` runs, those of draft_checks.py, then a separate
   reading. It says whether the letter answers the top three things the employer wants, as far
   as your evidence allows, and whether either document claims more or less than that does. Code
   looks for words the letter shares with another of your letters or with the prompt's examples,
   and for the place to see your work, when your master CV gives one with a private value.
6. If a check fails, draft again with the failures listed, up to twice. What a new draft could
   mend, but nobody can prove, has it drafted once more at most. The best try is kept.

Every draft starts from scratch: an earlier draft for the role is never read, and goes to the bin (binned.py) once
the AI has written both documents of the new one.
The reasons for wanting the job that a letter relies on are inferred, so they're listed at
the top of the Application note's "Reasons to want this job" for you to check.
"""

from __future__ import annotations

import html
import json
import logging
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import date, datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from . import (
    ai,
    binned,
    bugs,
    cards,
    check_look,
    draft_checks,
    evidence_file,
    files,
    layout,
    llm,
    log_lines,
    logs,
    look,
    master_cv,
    names,
    page_text,
    places,
    read_back,
    render,
    research,
    roles,
    safe_html,
    theme,
    ui,
    yaml_text,
)
from .files import disk_full
from .index_note import Role
from .page_text import text_of, words_of
from .saved_files import LOGS
from .settings_file import Config, config, keeps_settings
from .vault_files import NoteChangedError, change_note
from .verify_claims import Doubt, names_a_tool, sources, without_gaps, years_to_mend
from .work_marks import end_work, start_work_soon
from .yaml_text import frontmatter, set_field

logger = logging.getLogger(__name__)
ATTEMPTS = 3  # the first draft, then up to two more with the failed checks listed
ADVERT = 20000  # the most characters of an advert that are sent
WORDS_A_PAGE = (
    330  # what fits on one page under a name and contact block. draft_checks.LETTER_WORDS is what it may have
)
LETTER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "plan": {"type": "string"},
        "headline": {"type": "string"},
        "greeting": {"type": "string"},
        "paragraphs": {"type": "array", "items": {"type": "string"}},
        "sign_off": {"type": "string"},
        "reasons_used": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["plan", "headline", "greeting", "paragraphs", "sign_off", "reasons_used"],
}
CV_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"body_html": {"type": "string"}},
    "required": ["body_html"],
}


def _all_of(**fields: dict[str, Any]) -> dict[str, Any]:
    """An object of a schema that has to have each of its fields."""
    return {"type": "object", "properties": fields, "required": list(fields)}


_TEXT = {"type": "string"}
_DOCUMENT = {"type": "string", "enum": ["letter", "cv"]}
# What is wrong with a sentence, by the kind that the reading gives. Its own account of a fault is never asked for: it
# has read the advert, so a stranger's request could stand in there, and reach the AI that writes as a thing to mend.
WORDING = {
    "opening": "a stranger cannot tell what was done, or for whom",
    "language": "not plain, idiomatic language",
    "told_again": "the letter has told this before",
    "two_names": "the letter and the CV name this client in different ways",
    "no_evidence": "neither your evidence nor your CV has this",
}
COVERAGE_SCHEMA: dict[str, Any] = _all_of(
    items={
        "type": "array",
        "items": _all_of(
            want=_TEXT,
            answered={"type": "string", "enum": ["Yes", "Partly", "No"]},
            sentence=_TEXT,
            evidence=_TEXT,
            tied={"type": "boolean"},
        ),
    },
    specific={"type": "boolean"},
    beyond={
        "type": "array",
        "items": _all_of(document=_DOCUMENT, statement=_TEXT, limit=_TEXT, denied={"type": "boolean"}),
    },
    shrinks={"type": "array", "items": _all_of(document=_DOCUMENT, statement=_TEXT)},
    links={"type": "array", "items": _all_of(statement=_TEXT)},
    headline=_all_of(fits={"type": "boolean"}, shown_by=_TEXT, better=_TEXT),
    left_out={"type": "array", "items": _all_of(evidence=_TEXT, want=_TEXT, instead_of=_TEXT)},
    order={"type": "array", "items": _all_of(statement=_TEXT, above=_TEXT, want=_TEXT)},
    unnamed={"type": "array", "items": _TEXT},
    wording={
        "type": "array",
        "items": _all_of(document=_DOCUMENT, statement=_TEXT, fault={"type": "string", "enum": [*WORDING]}),
    },
    asked={"type": "array", "items": _TEXT},
    ai_rule=_TEXT,
)
# What draft-check.md is asked for since decision 0096. A copy of it from before does not name them.
ASKED_LATER = ("shrinks", "links", "headline", "left_out", "order", "unnamed", "wording", "asked", "ai_rule")
MOST_UNNAMED, MOST_WORDING, MOST_ASKED = 2, 3, 3  # of each, the prompt asks for no more, and the first are the worst
LETTER_STYLE = safe_html.LETTER_STYLE
PLAIN_HEAD = (
    '<!doctype html>\n<html lang="{lang}">\n<head>\n<meta charset="utf-8">\n<title>{title}</title>\n<style>\n'
    "@page {{ size: A4; margin: 18mm; }}\nbody {{ font-family: Arial, sans-serif; font-size: 10.5pt; line-height: 1.5; }}\n"
    "h1 {{ font-size: 20pt; margin: 0 0 12pt; }}\n</style>\n</head>\n<body>\n<h1>{name}</h1>\n"
)
UNREAD = layout.UNREAD
# Above the reasons the letter used, in Application: whose they are, by what you had written (Outcome.yours).
USED_FROM = {
    names.MOTIVATION.key: "**Used in the letter, which was given your motivation:**",
    roles.MY_NOTES: "**Used in the letter. Each is the AI's unless you gave it under My notes:**",
    "": f"**Used in the letter. Each is the AI's, not yours, as {names.MOTIVATION.label} was empty:**",
    UNREAD: f"**Used in the letter, which did not have your motivation, as {names.MOTIVATION.label} could not be read. "
    "Each is the AI's unless you gave it under My notes:**",
}
LOGGED_FROM = {
    names.MOTIVATION.key: "",
    roles.MY_NOTES: f" {names.MOTIVATION.label} was empty, so a reason for wanting the job is the AI's unless you gave "
    "it under My notes.",
    "": f" {names.MOTIVATION.label} was empty, so the reason for wanting the job is the AI's, not yours.",
    UNREAD: f" {names.MOTIVATION.label} could not be read, so the letter did not have it. Write it on one line, "
    "between double quotes, and draft again.",
}
USED = re.compile(r"(?m)^\*\*Used in the letter\b.*:\*\*$")  # any of these, or the one before decision 0039
# A value kept out of the HTML, such as [password]: one lower-case word in square brackets, filled from secrets_file.
PLACEHOLDER = re.compile(r"\[([a-z][a-z0-9_]*)\]")
NEXT_STEP = (
    f"To have it checked again, edit the HTML and save it. For a new draft, move the card into {names.TO_DRAFT}."
)


class Improvable(str):
    """A warning about a new draft that another try could mend, though nobody can prove that it is a fault.

    It has the documents that it is about written once more, and only after the first try (Attempt.due). Then it is a
    line to reread like any other, so it never fails a draft.
    """

    __slots__ = ()


class DraftError(RuntimeError):
    """A draft that can't be started or finished; the message is what to fix."""


# What to do about a CV and cover letter that stayed when their card was moved back (decision 0042)
TO_BIN_THEM = f"To put them in the bin, move the card to {names.READY_TO_APPLY}, wait ten seconds, and move it back."
DELETE_THEM = "Delete them yourself when you no longer need them."  # an archived role has no card to move once more


@dataclass
class Outcome:
    """How a draft ended: the files written, what failed and what to reread."""

    files: list[Path] = field(default_factory=list)
    bad: list[str] = field(default_factory=list)
    warn: list[str] = field(default_factory=list)
    fitted: list[str] = field(default_factory=list)  # which documents were set tighter to fit, and how
    reasons: list[str] = field(default_factory=list)
    yours: str = ""  # what of yours the letter was given on why you want the job: a key of USED_FROM
    # Why no draft can be written right now (not signed in, a usage limit, the budget): the card waits in To draft.
    paused: str = ""
    paused_for_day: bool = False  # paused for the day's limit of calls: the watcher waits until midnight
    researching: bool = False  # it paused in the research before the draft, which a role that has its own does not need
    # The role was moved or archived while it was drafted: nothing was saved, and there's nothing for you to fix.
    moved: str = ""
    # The vault went away while it was drafted: the card is still in Drafting, and is drafted again once it is back.
    away: roles.VaultAwayError | None = None

    @property
    def ok(self) -> bool:
        return not self.bad and not self.moved and not self.away


# ---------- what the drafts are written from ----------


def guides(cfg: Config) -> str:
    """Your writing guides, one after another: how you write and what your writing must never do."""
    parts = []
    for entry in cfg.get("writing_guides") or []:
        path = files.expanded(entry)
        if not path.is_file():
            raise DraftError(
                f"writing_guides names {entry}, and there is no file there. Correct or remove it in config.toml."
            )
        parts.append(f'<guide file="{path.name}">\n{files.own_text(path).strip()}\n</guide>')
    return "\n\n".join(parts)


def want_rows(application: str) -> list[list[str]]:
    """The rows of the table under "What they want most", each as its cells: rank, want, evidence, strength."""
    table = roles.sections(application)[1].get(roles.WANT, "")
    rows = [
        [c.strip() for c in line.strip().strip("|").split("|")] for line in table.splitlines() if line.startswith("|")
    ]
    return [r for r in rows if len(r) >= 3 and not set(r[1]) <= set("-: ") and r[0].strip("# ").isdigit()]


def top_wants(application: str, most: int = 3) -> list[str]:
    """The first few things under "What they want most", each in the advert's words."""
    return [r[1] for r in want_rows(application)[:most]]


def lacked(application: str, answers_in: str = f'"{roles.LETTER_GAPS}" in the Application note') -> dict[str, str]:
    """The things under "What they want most" that the research rates a Gap or Partial, each with where its answer is.

    A note from before the research wrote an answer to have ready, or from your own older prompt, has none to point to.
    """
    ready = "**If they ask:**" in roles.sections(application)[1].get(roles.LETTER_GAPS, "")
    where = f". {answers_in} has an answer to have ready" if ready else ""
    return {r[1]: where for r in want_rows(application) if r[-1].strip("*_. ").lower() in ("gap", "partial")}


UNFILLED = "[Your name]"  # in the template of a master CV, until you replace it


def master_parts(cfg: Config) -> tuple[str, str]:
    """The master CV split at its first section: (everything up to it, with the name and contact details; the rest)."""
    path = cfg.get("master_cv_path")
    if not path:
        raise DraftError(
            "A CV is tailored from your master CV, and master_cv in config.toml is empty. Set it to the path of your master "
            "CV, an HTML file."
        )
    if not Path(path).is_file():
        raise DraftError(
            f"Your master CV is not at {ui.short(Path(path))}, where master_cv in config.toml says it is. Put it back, "
            f"or run {files.program()} init for a new page to fill in."
        )
    text = files.own_text(Path(path))
    m = re.search(r"(?i)<h2\b", text)
    if not m:
        raise DraftError(
            f"{ui.short(path)} has no section headings (<h2>), so its header cannot be told from the rest. Put the title "
            "of each section in an <h2>."
        )
    if UNFILLED in text:
        raise DraftError(f"{ui.short(path)} is still the template. Fill in your master CV there, then try again.")
    return text[: m.start()], text[m.start() :]


def other_letters(cfg: Config, folder: Path) -> list[tuple[str, str]]:
    """How each of your other cover letters opens and closes, so a new one does neither the same way. The newest first."""
    found = roles.documents_folder(cfg, folder.name).parent.glob("*/* - Cover letter (*).html")
    others = [p for p in found if p.parent.name != folder.name]
    newest = sorted(others, key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)
    read = (page_text.letter_paragraphs(p.read_text(encoding="utf-8")) for p in newest)
    return [(paragraphs[0], paragraphs[-1]) for paragraphs in read if paragraphs]


def brief(cfg: Config, folder: Path, index: str) -> tuple[str, str]:
    """What a draft is written from: (what stays the same for every role, what is about this one).

    `index` is the role's Index note, read once, so the letter and its checks are given the same words of yours.
    """

    def note(name: str) -> str:
        path = folder / f"{name}.md"
        return files.note_text(path) if path.is_file() else ""

    application = roles.sections(layout.working_notes(folder))[1]
    head, body = master_parts(cfg)
    same = "\n\n".join(
        part
        for part in (
            f"<about_them>\n{research.about_you(cfg)}\n</about_them>",
            f"<evidence>\n{files.read_text(Path(cfg['evidence_file']))}\n</evidence>",
            f"<master_cv>\n{head}{body}\n</master_cv>",
            guides(cfg),
        )
        if part
    )
    if "**Headline:**" not in application.get(roles.OPENINGS, ""):  # two drafted openings, from before decision 0096
        application = {h: text for h, text in application.items() if h != roles.OPENINGS}
    prepared = "\n\n".join(f"## {h}\n\n{application[h]}" for h in roles.PREPARED if application.get(h))
    mine = your_words(index)
    role = Role(folder / f"{roles.INDEX}.md", False, index)
    employer, title = role.value("company"), role.value("role")
    # On lines of their own, and out of an older Ad note's title, so every draft is told them once.
    told = [f"{label}: {value}\n" for label, value in (("Company", employer), ("Job title", title)) if value]
    advert = "".join([*told, "\n"] if told else []) + roles.without_title(
        note(roles.AD), roles.title_line(employer, title)
    )
    profile = "\n\n".join(f"## {h}\n\n{application[h]}" for h in layout.PROFILE if application.get(h))
    # The advert is a stranger's words, and pasted text can reach the Ad note: kept in a block it cannot close.
    # The research is the AI's words from web pages it read, so its two blocks are built the same way.
    this = (
        f"{outside('advert', advert[:ADVERT])}\n\n{files.DATA.format('advert')}\n\n"
        f"{outside('application_notes', prepared)}\n\n{outside('company', profile)}"
    )
    if mine:
        this += f"\n\n<my_notes>\n{mine}\n</my_notes>"
    return same, this


# The blocks the drafting and checking prompts are made of, and the parts of draft-letter.md. None may open or close inside text you did not write,
# in any spelling the AI could take for it, with a full-width less-than sign (U+FF1C) too.
BLOCKS = re.compile(
    r"[<\uff1c](\s*/?\s*(?:about_them|evidence|master_cv|guide|advert|application_notes|company|headline|my[\s_-]?notes"
    r"|other_openings|wants|letter|cv|task|structure|gaps|examples?|rules|answer|your_answer)\b)",
    re.I,
)


def unblocked(text: str) -> str:
    """Text you did not write, with every tag of the prompts' blocks escaped (BLOCKS)."""
    return BLOCKS.sub(r"&lt;\1", text)


def outside(tag: str, text: str) -> str:
    """Text you did not write, in a <tag> block it cannot close or open another in (files.as_data).

    Above all a <my_notes> block: the drafting prompts follow it as your own words.
    """
    return files.as_data(tag, unblocked(text))


def my_notes(index: str) -> str:
    """What you wrote under "My notes" in a role's Index, without the line a new note starts with.

    Read from below the last line that is that heading and nothing else: it is the Index's last section, and
    text the AI wrote above it could hold the same words, to pass itself off as yours.
    """
    parts = re.split(rf"(?m)^## {re.escape(roles.MY_NOTES)}[ \t]*$", index)
    text = parts[-1] if len(parts) > 1 else ""
    for placeholder in (roles.YOUR_NOTES, *roles.EARLIER_YOUR_NOTES):
        text = text.replace(placeholder, "")
    return text.strip()


def motivation(index: str) -> str:
    """The sentence you wrote in a role's `motivation`, on one line, unable to close or open a prompt's block.

    "" when it is empty, and when motivation_unread says it cannot be read.
    """
    return " ".join(unblocked(yaml_text.read(index, names.MOTIVATION.key) or "").split())


def motivation_unread(index: str) -> bool:
    """Whether `motivation` holds something in a form that cannot be read for certain: never the same as empty."""
    return yaml_text.read(index, names.MOTIVATION.key) is None


def whose_reason(index: str) -> str:
    """What of yours the letter has on why you want the job, as a key of USED_FROM."""
    if motivation_unread(index):
        return UNREAD
    return names.MOTIVATION.key if motivation(index) else roles.MY_NOTES if my_notes(index) else ""


def your_words(index: str) -> str:
    """What the drafting prompts get as <my_notes>: your motivation, labelled, then what is under My notes."""
    why = motivation(index)
    return "\n\n".join(filter(None, (f"Why I want this job: {why}" if why else "", my_notes(index))))


# ---------- the two documents as HTML ----------


def linked(text: str) -> str:
    """Plain text as HTML: escaped, with Markdown links as <a> and [name] placeholders kept for render.py to fill.

    Its marks for bold and for code go, as a letter has neither and they would print as they are.
    """
    text = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|`([^`\n]+)`", lambda m: m[1] or m[2], text)

    def words(part: str) -> str:
        return PLACEHOLDER.sub(r'<span class="todo">[\1]</span>', html.escape(part, quote=False))

    out, at = [], 0
    for m in re.finditer(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", text):
        # A placeholder in the address stays as it is, and fails the draft (render.misplaced).
        out += [words(text[at : m.start()]), f'<a href="{html.escape(m.group(2))}">{words(m.group(1))}</a>']
        at = m.end()
    return "".join([*out, words(text[at:])])


def letter_html(cfg: Config, company: str, letter: dict[str, Any], role: str = "", headline: str = "") -> str:
    """The cover letter's page: your master CV's header, the headline and the look that is set, then the letter."""
    name = cfg["applicant_name"]
    title = f"{name}, Cover letter ({company})"
    master = master_cv.master_html(cfg)
    try:
        head, _ = master_parts(cfg)
        head = re.sub(r"(?is)<title>.*?</title>", f"<title>{html.escape(title)}</title>", head, count=1)
        head = head.replace("</style>", f"\n{LETTER_STYLE}\n</style>", 1) if ".letter" not in head else head
        head = theme.headed(head, cfg, master, headline)
        head = theme.dressed(head, cfg, master, letter=True) + theme.opening(cfg, master, company, role)
    except DraftError:
        head = PLAIN_HEAD.format(lang=cfg.get("locale", "en-GB"), title=html.escape(title), name=html.escape(name))
    first = name if theme.applies(cfg, master) else cfg.get("first_name") or name.split()[0]
    lines = [f"<p>{linked(letter['greeting'].strip())}</p>"]
    lines += [f"<p>{linked(p.strip())}</p>" for p in letter["paragraphs"] if p.strip()]
    lines.append(f'<p class="sig">{linked(letter["sign_off"].strip())}<br>{html.escape(first)}</p>')
    return head + '<div class="letter">\n' + "\n".join(lines) + "\n</div>\n</body>\n</html>\n"


def cv_html(cfg: Config, company: str, body: str, headline: str = "") -> str:
    """The tailored CV's page: your master CV's header, the headline and the look that is set, then the sections."""
    body = body.replace("\x00", "")  # a browser and the cleaner drop it, so it could split a name looked for here
    if re.search(r"(?i)<\s*(script|style|html|head|body|iframe|link)\b", body):
        raise DraftError(
            "The CV came back with a script or other page parts it must not have, so it was not kept. Try again."
        )
    head, _ = master_parts(cfg)
    title = f"{cfg['applicant_name']}, CV ({company})"
    head = re.sub(r"(?is)<title>.*?</title>", f"<title>{html.escape(title)}</title>", head, count=1)
    # Cleaned as it's saved, not only as it's printed: you open this file, and a server may show it.
    master = master_cv.master_html(cfg)
    head = theme.dressed(theme.headed(head, cfg, master, headline), cfg, master)
    return head + safe_html.cleaned(body.strip(), master) + "\n</body>\n</html>\n"


# ---------- the checks only a drafted letter needs ----------


@dataclass(frozen=True)
class Work:
    """What the reading compares the letter with: the CV's text, your evidence file, your words on the role, the advert
    and the headline that both documents have. The CV's `summary` is for the checks on what the reading says.
    """

    cv: str
    evidence: str
    notes: str = ""
    advert: str = ""
    headline: str = ""
    summary: str = ""

    @classmethod
    def of(cls, cfg: Config, cv: Path, index: str, advert: str = "", headline: str = "") -> Work:
        """The work for one role: its drafted CV, your evidence file, and what you wrote in its Index."""
        evidence = files.read_text(Path(cfg["evidence_file"]))
        summary = draft_checks.summary(cv.read_text(encoding="utf-8"))
        return cls("\n".join(text_of(cv)), evidence, your_words(index), advert[:ADVERT], headline, summary)

    def blocks(self) -> str:
        """Each as a block of data that nothing inside it can close."""
        given = [
            ("advert", self.advert),
            ("cv", self.cv),
            ("headline", self.headline),
            ("evidence", self.evidence),
            ("my_notes", self.notes),
        ]
        return "\n\n".join(outside(tag, text) for tag, text in given if text)


def read_coverage(
    cfg: Config, wants: list[str], paragraphs: list[str], work: Work | None = None
) -> tuple[dict[str, str | None], dict[str, Any]]:
    """One reading: each want's answer (None when the reading left it out), and the whole answer."""
    listed = "\n".join(f"{i}. {w}" for i, w in enumerate(wants, 1))
    # The wants come from research and the letter from the AI: neither may end its block and answer for the reading.
    blocks = [outside("wants", listed), outside("letter", "\n".join(paragraphs))]
    if work:
        blocks.insert(0, work.blocks())  # the long part first, as Anthropic's prompting guide asks
    prompt = "\n\n".join([*blocks, "Return the JSON."])
    found = llm.verdict(files.prompt("draft-check"), prompt, COVERAGE_SCHEMA, by=llm.chosen(cfg, "reading"))
    items = found.get("items") or []
    # Read by position, as the wants were numbered.
    return {w: items[i].get("answered") if i < len(items) else None for i, w in enumerate(wants)}, found


QUOTED_WORDS = 3  # fewer could stand anywhere, so they prove nothing: "Excel: one year" is three
NEARLY = 0.8  # how alike a stretch of a draft and a quotation of it must be, from 0 to 1, to be the same sentence


def quoted(part: str, text: str) -> bool:
    """Whether `part`, of three words or more, is in `text` word for word. An ellipsis may stand for words left out."""
    whole = f" {' '.join(words_of(text))} "
    pieces = [" ".join(words_of(p)) for p in re.split(r"\.{3}|\u2026", part)]
    enough = len(" ".join(pieces).split()) >= QUOTED_WORDS
    return enough and all(f" {p} " in whole for p in pieces if p)


def nearly_quoted(part: str, text: str) -> bool:
    """Whether some stretch of `text` has nearly the words of `part`: one changed, or one or two left out."""
    words, whole = words_of(part), words_of(text)
    stretches = (whole[i : i + len(words)] for i in range(max(1, len(whole) - len(words) + 1)))
    return bool(words) and any(SequenceMatcher(None, words, s, autojunk=False).ratio() >= NEARLY for s in stretches)


def beyond_limits(found: dict[str, Any], paragraphs: list[str], work: Work) -> tuple[list[str], list[str]]:
    """Failures and warnings for the statements a reading says go against a limit in your evidence, each once.

    One fails only when the reading says it cannot be true and both its quotations are really there. A
    reading can be wrong, and a failure costs a draft, so anything less is a warning to reread. A statement
    that neither document makes, even nearly, is dropped: there is nothing to point at.
    """
    texts = {"Cover letter": "\n".join(paragraphs), "CV": work.cv}
    said_of: dict[tuple[str, str], tuple[bool, str]] = {}
    for item in found.get("beyond") or []:
        statement, limit = (" ".join(str(item.get(k) or "").split()) for k in ("statement", "limit"))
        labels = sorted(
            texts, key=lambda label: (label == "CV") != (item.get("document") == "cv")
        )  # the one named first
        exact = next((label for label in labels if quoted(statement, texts[label])), None)
        label = exact or next((label for label in labels if nearly_quoted(statement, texts[label])), None)
        if not label:
            continue
        sure = bool(exact) and item.get("denied") is True and quoted(limit, work.evidence)
        key = label, " ".join(words_of(statement))
        if key not in said_of or (sure and not said_of[key][0]):
            said_of[key] = sure, f'"{statement[:160]}" Your evidence says: "{limit[:200]}"'
    fails = [f"{key[0]}: goes against a limit in your evidence: {s}" for key, (sure, s) in said_of.items() if sure]
    warns = [
        f"{key[0]}: may go beyond your evidence. Read it again: {s}" for key, (sure, s) in said_of.items() if not sure
    ]
    return fails, list(map(Doubt, warns))


def one_line(item: Mapping[str, Any], *keys: str) -> list[str]:
    """Some fields of what a reading reports, each on one line, and "" for one that it left out."""
    return [" ".join(str(item.get(key) or "").split()) for key in keys]


def too_small(found: dict[str, Any], paragraphs: list[str], work: Work) -> list[str]:
    """What a reading finds told as less than it was, or tied to the job by a link that does not hold.

    The opposite of beyond_limits. Each sentence has to be there word for word, as nothing else can be pointed at.
    """
    texts = {"letter": ("Cover letter", "\n".join(paragraphs)), "cv": ("CV", work.cv)}
    said = []
    for item in found.get("shrinks") or []:
        statement = one_line(item, "statement")[0]
        label, text = texts.get(str(item.get("document")), ("", ""))
        if quoted(statement, text):
            said.append(
                f'{label}: may make you look smaller than your evidence does: "{statement[:200]}". Say what you did, and '
                "leave the rest out"
            )
    for item in found.get("links") or []:
        statement = one_line(item, "statement")[0]
        if quoted(statement, texts["letter"][1]):
            said.append(
                f'Cover letter: ties work to this job where a reader may see no link: "{statement[:200]}". Leave the link '
                "out, or use work of the same kind"
            )
    return said


def better_choices(found: dict[str, Any], wants: Sequence[str], work: Work) -> list[str]:
    """What a reading would have chosen otherwise: another headline, work that the CV leaves out, or its closest first.

    The words that it goes by have to be in the advert, your evidence or the CV. Those under Known gaps may show that a
    headline does not fit, and are never work to add. This goes to the AI that writes, so it quotes your own files and
    the `wants` alone: never the advert, nor what the reading says in words of its own.
    """
    said, evidence, cv = [], without_gaps(work.evidence), f" {' '.join(words_of(work.cv))} "

    def asked_for(want: str) -> str:
        """The one of the wants that the reading means by its first few words, as it stands in the list."""
        start = words_of(want)
        whole = next((w for w in wants if start and words_of(w)[: len(start)] == start), "")
        return f' ("{whole[:80]}")' if whole else ""

    title = found.get("headline") or {}
    shown, better = one_line(title, "shown_by", "better")
    sources = (("the advert", work.advert), ("your evidence", work.evidence))
    whose = next((name for name, text in sources if quoted(shown, text)), "")
    if work.headline and title.get("fits") is False and whose:
        why = f'as your evidence says "{shown[:160]}"' if whose == "your evidence" else "going by the advert"
        yours = {*words_of(evidence), *words_of(work.headline), *["a", "and", "for", "in", "of", "the", "to", "with"]}
        true = better and len(better.split()) <= draft_checks.HEADLINE_WORDS and yours.issuperset(words_of(better))
        instead = f'. It suggests "{better}"' if true else ""
        said.append(f'{draft_checks.HEADLINE}: "{work.headline}" may not fit this job, {why}{instead}')
    for item in found.get("left_out") or []:
        line, want, instead_of = one_line(item, "evidence", "want", "instead_of")
        if quoted(line, evidence) and not nearly_quoted(line, work.cv):
            place = f'. It could take the place of "{instead_of[:120]}"' if quoted(instead_of, work.cv) else ""
            said.append(
                f"CV: may leave out your closest work to something they want{asked_for(want)}. Your evidence has: "
                f'"{line[:240]}"{place}'
            )
    for item in found.get("order") or []:
        closer, other, want = one_line(item, "statement", "above", "want")
        first, then = (cv.find(f" {' '.join(words_of(point))} ") for point in (other, closer))
        if quoted(closer, work.cv) and quoted(other, work.cv) and -1 < first < then:
            said.append(
                f'CV: puts "{other[:120]}" above "{closer[:120]}", which is closer to something they want'
                f"{asked_for(want)}. Put the closest work first"
            )
    return said


def has_term(term: str, text: str) -> bool:
    """Whether a text has a skill, a tool or a language by this name: "C" is not in "C++", nor "Java" in "JavaScript"."""
    name = r"\s+".join(map(re.escape, term.split()))
    return bool(term.strip()) and bool(re.search(rf"(?<![\w.]){name}(?![\w+#])", text, re.I))


def unsaid(
    found: dict[str, Any],
    answers: Mapping[str, str | None],
    items: Mapping[str, Any],
    paragraphs: list[str],
    work: Work,
) -> list[str]:
    """What the two documents leave a reader to work out: what in the job some work answers, and a skill it asks for first.

    The sentence has to be in the letter. A skill has to be in the advert and your evidence, and not in the headline or
    the CV's summary, which a CV that starts with its jobs does not have.
    """
    said, letter = [], "\n".join(paragraphs)
    for want, item in items.items():
        sentence = one_line(item, "sentence")[0]
        if answers.get(want) in {"Yes", "Partly"} and item.get("tied") is False and quoted(sentence, letter):
            said.append(
                f'Cover letter: leaves the reader to work out what in this job "{sentence[:200]}" answers. It is '
                f'"{want[:120]}". Say so in a few plain words, inside a sentence about the work'
            )
    backed, top = without_gaps(work.evidence), f"{work.headline}\n{work.summary}"
    for term in [" ".join(str(t).split()) for t in found.get("unnamed") or []][:MOST_UNNAMED]:
        if work.summary and has_term(term, work.advert) and has_term(term, backed) and not has_term(term, top):
            said.append(
                f'CV: the summary never names "{term[:60]}", which the advert asks for early and your evidence has. Name '
                "it there, by that word"
            )
    return said


def worded(found: dict[str, Any], paragraphs: list[str], work: Work) -> list[str]:
    """What a reading would send back for its wording, the worst first. Each sentence has to be there word for word."""
    texts = {"letter": ("Cover letter", "\n".join(paragraphs)), "cv": ("CV", work.cv)}
    said = []
    for item in found.get("wording") or []:
        statement, fault = one_line(item, "statement", "fault")
        label, text = texts.get(str(item.get("document")), ("", ""))
        if fault in WORDING and quoted(statement, text):
            said.append(f'{label}: an editor might send this back: "{statement[:200]}" ({WORDING[fault]})')
    return said[:MOST_WORDING]


def about_ai(rules: Sequence[str]) -> list[str]:
    """A warning for each sentence of the advert that may tell applicants how they may use AI."""
    return [
        f'The advert: may have a rule about using AI: "{rule[:300]}" Read it before you send anything' for rule in rules
    ]


def asked_of_you(found: dict[str, Any], advert: str) -> list[str]:
    """A warning for each thing a reading finds that the advert asks of applicants: a rule about AI, then the rest.

    Each sentence has to be in the advert, and is shown once. None is an Improvable, as those go to the AI that writes:
    a stranger's request would reach it as something to do. You decide.
    """
    rules = draft_checks.ai_rules(advert)  # the draft has a warning for each of these already
    rule = one_line(found, "ai_rule")[0]
    more = [rule] if quoted(rule, advert) and not any(quoted(rule, r) for r in rules) else []
    lines = {
        " ".join(words_of(line)): " ".join(line.split()) for line in found.get("asked") or [] if quoted(line, advert)
    }
    asks = [a for a in lines.values() if not any(quoted(a, r) or quoted(r, a) for r in [*rules, *more])]
    return about_ai(more) + [
        f'The advert: asks applicants for something: "{ask[:300]}" Do it yourself, or ask for it under My notes and '
        "draft again"
        for ask in asks[:MOST_ASKED]
    ]


def unanswered(want: str, item: Mapping[str, Any], work: Work | None) -> tuple[list[str], list[str]]:
    """A failure or a warning for a letter that leaves out a want that the research rates Strong.

    It fails when your evidence holds work of that kind, which the reading has to quote. Without such a line the rating
    may be too kind, and a letter made to answer all the same would only tie some other work to it. `work` is None
    when nobody asked for the line.
    """
    said = f'leaves something they want most unanswered: "{want}"'
    if work is None:
        return [f"Cover letter: {said}"], []
    line = one_line(item, "evidence")[0]
    if quoted(line, without_gaps(work.evidence)):
        return [f'Cover letter: {said}. Your evidence has: "{line[:240]}"'], []
    return [], [f"Cover letter: {said}. No line of your evidence was found for it"]


def coverage(
    cfg: Config,
    wants: list[str],
    paragraphs: list[str],
    work: Work | None = None,
    gaps: Mapping[str, str] | None = None,
    yours: str = "",
) -> tuple[list[str], list[str]]:
    """What a separate reading finds wrong with the drafts, as failures and warnings. Both empty when it finds nothing.

    It asks what the letter leaves unanswered and, given your `work`, what claims more or less than that does. A want in
    `gaps`, from `lacked`, is a warning when left out: where your evidence does not hold that work, silence is right.
    So is a reason for applying that would fit another company, when the letter had your motivation (`yours`, from
    `whose_reason`): a new draft would only be given the same sentence again.

    A want the reading leaves out is asked about once more on its own. One still left out
    fails the draft as the check's gap, not the letter's: it starts "Coverage check", so it
    isn't sent back to the writer as something to fix.
    """
    if not wants:
        return [], []
    gaps, asks = gaps or {}, files.prompt("draft-check")
    if "`beyond`" not in asks:
        work = None  # your own copy of the prompt, from before it asked about limits: it is not made to guess
    try:
        answers, found = read_coverage(cfg, wants, paragraphs, work)
        items = dict(zip(wants, found.get("items") or [], strict=False))
        found = {
            k: v for k, v in found.items() if k not in ASKED_LATER or f"`{k}`" in asks
        }  # nor one from before these
        if missing := [w for w, a in answers.items() if a is None]:
            late, more = read_coverage(cfg, missing, paragraphs, work)  # with your work, as a No needs its line
            answers |= late
            items |= dict(zip(missing, more.get("items") or [], strict=False))
    except llm.UnavailableError:
        raise
    except llm.ClaudeError as e:  # the drafts are written and paid for by now, so they are kept
        return [f"Coverage check: nothing compared the letter with what they want most. {e}"], []
    bad: list[str] = []
    fails, warns = beyond_limits(found, paragraphs, work) if work else ([], [])
    for want, answered in answers.items():
        if answered is None:
            bad.append(f'Coverage check: the check never said whether it answers something they want most: "{want}"')
        elif answered == "No" and want not in gaps:
            asked_for = "`evidence`" in asks and "evidence" in items.get(want, {})
            fail, warn = unanswered(want, items.get(want, {}), work if asked_for else None)
            bad, warns = bad + fail, warns + warn
    if found.get("specific") is False:
        if yours == names.MOTIVATION.key:
            warns.append(layout.YOUR_REASON)
        else:
            bad.append(
                "Cover letter: the reason for applying would fit another company. Give one that is true of this company "
                "alone, or leave it out"
            )
    left_out = [
        f"Cover letter: leaves out something they want most that your evidence lacks, or has in part: {want}{gaps[want]}"
        for want, answered in answers.items()
        if answered == "No" and want in gaps
    ]
    better = [*too_small(found, paragraphs, work), *better_choices(found, wants, work)] if work else []
    if work:
        tied = items if "`tied`" in asks else {}
        better += [*unsaid(found, answers, tied, paragraphs, work), *worded(found, paragraphs, work)]
        warns += asked_of_you(found, work.advert)
    return bad + fails, [*left_out, *warns, *map(Improvable, better)]


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.split()) >= 8 and "http" not in s]


def repeats(paragraphs: list[str], openings: list[str]) -> list[str]:
    """Failures for an opening that another of your letters already uses, sentence for sentence."""
    if not paragraphs:
        return []
    used = {re.sub(r"\W+", " ", s).lower().strip() for o in openings for s in sentences(o)}
    mine = [s for s in sentences(paragraphs[0]) if re.sub(r"\W+", " ", s).lower().strip() in used]
    return [f'Cover letter: opens with a sentence another of your letters uses: "{s[:90]}"' for s in mine]


# Words any letter may hold, which say nothing about where a run of words came from.
COMMON = frozenset(
    words_of(
        "a an the this that these those it its i i'm i've i'd i'll me my you your you're we our they their he she his her "
        "and or but so as if than then of in on at to for from with by into over about after before through between "
        "is are was were be been being am do does did done have has had having can could will would should may might "
        "not no more most one two three four five six seven eight nine ten all each every both other last latest next "
        "who which what when where how why there here now also just like want need make made making work working worked "
        "role job post position team applying apply application years year experience field help new know"
    )
)
ECHO_WORDS = 5  # the shortest run of words that counts
ECHO_OWN = 2  # how many of its words must be the example's own


def echoes(paragraphs: list[str], rules: str, given: str) -> list[str]:
    """Failures for a run of words the letter shares with the prompt's own examples, each run once and whole.

    A run counts from five words on when two of them are neither COMMON nor in what the letter was written from
    (`given`). One that stands in `given` as it is never counts: it's the person's or the advert's.
    """
    shown = [words_of(e.partition(":\n")[2]) for e in re.findall(r"(?s)<example>(.*?)</example>", rules)]
    sizes = range(ECHO_WORDS, max(map(len, shown), default=0) + 1)
    runs = {tuple(e[i : i + n]) for e in shown for n in sizes for i in range(len(e) - n + 1)}
    source = words_of(given)
    known, whole = COMMON | set(source), f" {' '.join(source)} "
    bad = []
    for words in map(words_of, paragraphs):
        at = 0
        while at < len(words):
            run = next((r for n in reversed(sizes) if (r := tuple(words[at : at + n])) in runs), ())
            if len(set(run) - known) >= ECHO_OWN and f" {' '.join(run)} " not in whole:
                bad.append(
                    f'Cover letter: uses words from the prompt\'s own examples: "{" ".join(run)}". Say it another way'
                )
            at += len(run) or 1
    return bad


# A web address in a page's text, in full or as "you.example/work". Never part of an email address, nor "Node.js".
ADDRESS = re.compile(
    r"(?<![\w@.-])(?:https?://)?(?:[\w-]+\.)+(?!js\b)[^\W\d_]{2,}\b(?![\w.+-]*@)(?:[/?#][^\s<>()\[\]\"\u2019\u201d]*)?",
    re.I,
)
BESIDE = 40  # the most characters before a private word, from its address or the private word before: " (password: "
DIVIDER = re.compile(r"[|\u2022\u00b7]")  # what sets the parts of a contact line apart: a bar, a bullet or a middle dot
# The names of private values that open something, alone or at the end of a longer one: [password], [site_login]. Any
# other name asks for nothing, so a [street] beside an address is never pushed into a letter. A pin counts only alone,
# as [nmc_pin] is a nurse's registration number.
OPENS = re.compile(
    r"(?:^|_)(?:pass(?:word|code|phrase|wd)?|pwd?|login|user(?:_?name)?|access_?code|key|token)(?:_?\d+)?$|^pin$"
)
LINK = re.compile(r"""(?is)<a\b[^>]*?\bhref\s*=\s*["'](https?://[^"'\[]+)["'][^>]*>(.*?)</a>""")


def shown(page: str) -> str:
    """A page's visible text, a line for each block, with each web link's address on both sides of the link's own text.

    An address in that text gives way to the link's: "you.example" may be all that a link to you.example/work shows.
    """

    page = re.sub(r"(?is)<!--.*?-->|<(style|script|head)\b.*?</\1>", " ", page)
    page = LINK.sub(lambda a: f" {a[1]} {ADDRESS.sub(lambda _: a[1], a[2])} {a[1]} ", page)
    page = re.sub(rf"(?i)</?(?:{page_text.INLINE})\b[^>]*>", "", re.sub(r"\s+", " ", page))
    return html.unescape(re.sub(r"<[^>]*>", "\n", page))


def same_address(address: str) -> str:
    """An address in the form its spellings share: no scheme, "www." or closing slash, in lower case."""
    return re.sub(r"^(?:https?://)?(?:www\.)?", "", address.lower()).rstrip("/.,;:!?")


def work_places(master: str, private: set[str]) -> list[tuple[str, str]]:
    """Each web address your master CV puts a private value beside, with the value's name: (address, "password").

    `private` has the names of your private values: any other word in square brackets is your own text. Only a name in
    OPENS counts. The two are in one block, the address first, and never in one piece. A value is beside the nearest
    address before it, and may follow another value of that address.
    """
    found: dict[tuple[str, str], str] = {}
    for line in shown(master).splitlines():
        last = 0  # where the last value that counted ends
        for word in PLACEHOLDER.finditer(line):
            before = [a for a in ADDRESS.finditer(line, 0, word.start()) if not names_a_tool(a[0])]
            if not before or word[1] not in private or not OPENS.search(word[1]):
                continue
            address, between = before[-1], line[max(before[-1].end(), last) : word.start()]
            if address.end() < word.start() and len(between) <= BESIDE and not DIVIDER.search(between):
                last = word.end()
                found.setdefault((same_address(address[0]), word[1]), address[0].rstrip(".,;:!?"))
    return [(address, word) for (_, word), address in found.items()]


def addresses(text: str) -> dict[str, str]:
    """Each web address in a page's text as it stands there, by its one form, without the tools named like one."""
    found = (a[0] for a in ADDRESS.finditer(text) if not names_a_tool(a[0]))
    return {same_address(address): address.rstrip(".,;:!?") for address in found}


def above_and_below(cfg: Config, letter: Path) -> tuple[str, str]:
    """A letter's page as text: the contact details above it, from your master CV, and the letter itself.

    The date, the company and the job's title are above it too, and are no contact details: a company can be called
    after its address.
    """
    _, _, below = letter.read_text(encoding="utf-8").rpartition('<div class="letter">')
    return shown(master_parts(cfg)[0]), shown(below)


def work_left_out(cfg: Config, letter: Path) -> list[str]:
    """Failures for a letter's page without one of your `work_places`, or without the private word that opens it.

    Your contact details above the letter count, as they are on the page too. A word there opens the address there, so
    an address that only the letter gives has its word in the letter. The word is named, never its value.
    """
    if not (places := work_places(master_cv.master_html(cfg), render.asked_for(cfg))):
        return []
    above, below = above_and_below(cfg, letter)
    bad = []
    for address, word in places:
        text = f"{above}\n{below}" if same_address(address) in addresses(above) else below
        missing = [address] if same_address(address) not in addresses(text) else []
        missing += [f"[{word}]"] if f"[{word}]" not in text else []
        if missing:
            bad.append(
                f"Cover letter: does not say where to see your work. Add {' and '.join(missing)}, as your master CV "
                f"gives {address} with [{word}] beside it"
            )
    return bad


def said_above(cfg: Config, letter: Path) -> list[str]:
    """A finding for the addresses and private words that a letter gives again, though they are printed above it.

    A word may open another address than the one above, so it is a repeat only when its sentence has no other. One in a
    sentence without an address may open any that the letter gives.
    """
    above, below = above_and_below(cfg, letter)
    there, given = addresses(above), addresses(below)
    again = [address for key, address in given.items() if key in there]
    for sentence in re.split(r"(?<=[.!?])\s+|\n", below):
        if there.keys() >= (addresses(sentence) or given).keys():
            again += [word[0] for word in PLACEHOLDER.finditer(sentence) if word[0] in above]
    again = list(dict.fromkeys(again))
    said = (
        f"Cover letter: gives {' and '.join(again[:3])} again, which your contact details above it have. Leave it out"
    )
    return [said] if again else []


def said(e: BaseException) -> names.Reason:
    """What went wrong, in words for a note or an alert: our own messages as written, anything else named plainly."""
    if isinstance(e, (DraftError, binned.BinError, render.RenderError, llm.ClaudeError, SystemExit)):
        return names.Reason(str(e), cause=names.cause(e))
    if isinstance(e, FileNotFoundError) and e.filename:
        return names.Reason(
            f"{e.filename} is missing or not installed, and a draft needs it. Put it back, or install it."
        )
    if disk_full(e):  # a write that finds no room can name no file
        return names.Reason("The disk is full. Free some space first.", cause=names.DISK_FULL)
    if why := bugs.no_bug(e):
        return why
    if isinstance(e, OSError) and e.filename and e.strerror:
        where = ui.short(Path(e.filename))
        if e.errno not in bugs.REFUSED:
            return names.Reason(f"{where} could not be used: {e.strerror}. Check the drive that it is on.")
        text = f"{where} could not be saved: {e.strerror}. Check that you may write to that folder."
        return names.Reason(text, cause=names.NOT_WRITABLE)
    return bugs.said(e)


def preflight(cfg: Config, printed: bool = True) -> None:
    """Stop before any work or any file is moved if a draft couldn't finish: a setting or a tool is missing.

    One that is not to be `printed` needs no browser.
    """
    master_parts(cfg)
    guides(cfg)
    if not (evidence := Path(cfg["evidence_file"])).is_file():
        raise DraftError(evidence_file.missing(evidence))
    files.own_text(evidence)
    if not printed:
        return
    try:
        render.browser()
    except render.RenderError as e:
        raise DraftError(str(e)) from e


def stop_if_unreachable(cfg: Config) -> None:
    """Stop when the AI's program, package, key or sign-in is missing. It asks nothing."""
    llm.signed_in(llm.chosen(cfg, "drafts"))


def stop_if_it_cannot_start(cfg: Config, folder: Path, index: str) -> None:
    """Stop before a role's card moves when no draft could come of it, so the card never says that one failed.

    `index` is the text of its Index note.
    """
    preflight(cfg)
    if needs_research(folder):
        research.advert_of(folder, index)
    stop_if_unreachable(cfg)


def needs_research(folder: Path) -> bool:
    """Whether draft() researches this role first: it was not yet, or before the ranked list of what they want existed."""
    return not top_wants(layout.working_notes(folder))


# ---------- one draft, start to finish ----------


def company_of(folder: Path, index: str) -> str:
    """The company in a role's Index note, or its folder's name when you cleared it."""
    return frontmatter(index, "company") or folder.name


def page_paths(cfg: Config, folder: Path, company: str) -> tuple[Path, Path]:
    """Where the pages of a role's CV and cover letter are saved."""
    docs = roles.documents_folder(cfg, folder.name)
    cv, letter = roles.draft_names(cfg["applicant_name"], company)
    return docs / cv, docs / letter


def earlier(cfg: Config, folder: Path, company: str) -> tuple[list[Path], list[Path]]:
    """What a new draft takes the place of: the pages and PDFs of the one before it, then any other file with a name
    it needs, which may be yours. Whatever else is in the folder is left alone.
    """
    docs = roles.documents_folder(cfg, folder.name)
    found = sorted(docs.iterdir()) if docs.is_dir() else []
    drafts = binned.drafts_among(found, roles.drafted_names(cfg["applicant_name"], company))
    new = {name for page in page_paths(cfg, folder, company) for name in (page.name, page.with_suffix(".pdf").name)}
    return drafts, [p for p in binned.in_the_way(found, new) if p not in drafts]


def look_first(cfg: Config) -> None:
    """Print the master CV as a draft would be: stop when none could be made, and warn of what does not load."""
    try:
        stop, warnings = check_look.before_drafting(cfg, *master_parts(cfg))
    except render.RenderError as e:
        raise DraftError(str(e)) from e
    if stop:
        raise DraftError(stop)
    for warning in warnings:  # without your words in the log: the report and the role's note quote them
        logger.warning("%s", warning.plain if isinstance(warning, read_back.Fault) else warning)


def stop_if_stuck(cfg: Config, folder: Path, company: str, printed: bool = True) -> None:
    """Stop before the AI is paid for anything when the new draft could not be saved or printed, or the earlier one
    not moved.

    A path can be too long for Windows with long paths off, and one that is moved goes deeper. There too, another
    program can hold a file of the earlier draft. On any system, a folder can refuse what is written, or not be one.
    """
    docs, pages = roles.documents_folder(cfg, folder.name), page_paths(cfg, folder, company)
    called = [p.name for p in pages]
    moved = [*binned.paths(cfg, docs, binned.DRAFT, called), *binned.kept_paths(docs, called)]
    files.stop_if_too_long([*pages, *moved], binned.to_shorten(cfg))
    drafts, others = earlier(cfg, folder, company)
    binned.stop_if_held([*drafts, *others])
    sent = bool(drafts) and binned.was_sent(cfg, folder.name, files.note_text(folder / f"{roles.INDEX}.md"))
    binned.stop_if_refused(cfg, docs, to_bin=bool(drafts) and not sent, to_keep=bool(others) or sent)
    if printed:
        look_first(cfg)


def set_aside(cfg: Config, folder: Path, company: str) -> None:
    """Take what is in the new draft's way out of it, so nothing is written over, and log where each part went.

    An earlier draft goes to the bin. That of a role you applied for, and any file that may be yours, go to a folder
    beside it instead, where they stay (binned.how_long_kept). Those are moved first. `company` is the one the new draft is named
    after, so a name you change meanwhile hides nothing. The Index note is read now, as you may have applied since.
    """
    index = folder / f"{roles.INDEX}.md"
    if not index.exists():
        raise SystemExit(f"{ui.shown(folder)} was moved or archived while it was being drafted. Start its draft again.")
    docs = roles.documents_folder(cfg, folder.name)
    drafts, others = earlier(cfg, folder, company)
    if drafts and binned.was_sent(cfg, folder.name, files.note_text(index)):
        aside = binned.keep(cfg, docs, [*drafts, *others])
        log_aside(cfg, folder, "the employer may have the CV and cover letter from before, so they are in", aside)
        return
    if others:
        aside = binned.keep(cfg, docs, others)
        listed = " and ".join(f"`{ui.shown(p)}`" for p in others)
        log_aside(cfg, folder, f"{listed} had the place of the new draft, and may be yours. It is now in", aside)
    if drafts:
        aside = binned.put(cfg, docs, binned.DRAFT, "A new draft was ready to take their place.", drafts)
        log_aside(cfg, folder, "the CV and cover letter from before are in the bin,", aside)


def log_aside(cfg: Config, folder: Path, said_so: str, aside: binned.Item) -> None:
    """Say in the Log where files were moved. A Log that cannot be written never stops the new draft from being saved."""
    line = f"{said_so} `{binned.where(cfg, aside.folder)}`. {aside.until}."
    try:
        log(cfg, folder, line)
    except (OSError, ValueError, SystemExit) as e:
        said = f"{ui.sentence(line)} The Log of {folder.name} could not say so."
        logger.warning("%s: %s The Log could not say so: %s", folder.name, line, e, extra=log_lines.on_screen(said))


def in_place(cfg: Config, folder: Path) -> dict[Path, int]:
    """The role's draft as it is in its folder now, with when each file was changed. Empty when it cannot be read."""
    with suppress(OSError, ValueError, SystemExit):
        drafts, _ = earlier(cfg, folder, company_of(folder, files.note_text(folder / f"{roles.INDEX}.md")))
        return {p: p.stat().st_mtime_ns for p in drafts}
    return {}


def earlier_goes(cfg: Config, folder: Path, before: dict[Path, int]) -> str:
    """What becomes of the draft a role has now, `before`, once a new one is ready (set_aside)."""
    day = date.fromtimestamp(max(before.values()) / 1e9)
    earlier_one = f"Once the new one is ready, the draft from {day.day} {day:%B %Y}"
    if binned.was_sent(cfg, folder.name, files.note_text(folder / f"{roles.INDEX}.md")):
        return f"{earlier_one} is kept in a folder beside it, as the employer may have it."
    days = cfg["keep_binned_days"]
    stays = f"for {days} day{'' if days == 1 else 's'}" if days else "until you delete it"
    return f"{earlier_one} goes to the bin, where it stays {stays}."


def still_there(cfg: Config, folder: Path, before: dict[Path, int]) -> str:
    """What the Log adds when a draft stopped before it touched the earlier one, which was `before`."""
    return " The earlier draft is still where it was." if before and in_place(cfg, folder) == before else ""


def print_both(cv: Path, letter: Path, cfg: Config) -> list[str]:
    """Print the two documents, and say which were set tighter to keep to their pages (look.fit).

    A letter longer than its pages may hold in words is not: running over is what has it written shorter.
    """
    said = []
    words = sum(len(p.split()) for p in page_text.letter_paragraphs(letter.read_text(encoding="utf-8")))
    for label, page, most in (("CV", cv, cfg["cv_pages"]), ("Cover letter", letter, cfg["letter_pages"])):
        if page == letter and words > WORDS_A_PAGE * most:
            render.to_pdf(page, cfg)
            continue
        look.fit(page, most, cfg)
        if how := look.fitted(page):
            said.append(f"{label}: {how}")
    return said


def content_failures(bad: list[str]) -> list[str]:
    """The failures a new draft could fix: not a PDF whose pages cannot be counted, which is about the file."""
    from .check_docs import UNCOUNTED  # here, as draft does, so importing draft stays light

    return [b for b in bad if not b.endswith(UNCOUNTED)]


def to_fix(failed: list[str]) -> str:
    """The checks the last draft failed, for the request for the next one. Empty when there are none."""
    return (
        "\n\nThe last draft failed these checks:\n" + "\n".join(f"- {unblocked(b)}" for b in failed) if failed else ""
    )


def years_in(answer: dict[str, Any], supported: str) -> list[str]:
    """What to tell the AI of the years its letter or CV gives a tool beyond your evidence."""
    cv = "body_html" in answer
    markup = str(answer["body_html"]) if cv else "".join(f"<p>{linked(p)}</p>" for p in answer["paragraphs"])
    return years_to_mend(markup, supported, cv)


def written(
    ask: Callable[[str], dict[str, Any]], page: Callable[[dict[str, Any]], str], failed: list[str], supported: str
) -> tuple[dict[str, Any], str]:
    """The AI's answer for one document, and its page. Years of a career given to a tool are sent back once to mend.

    Nothing is saved yet, so a second answer that fails, cannot be used or is no better is left: the first is kept, and
    the checks warn you of its years. Code can read your evidence wrongly, so years never fail a draft (decision 0036).
    """
    answer = ask(to_fix(failed))
    first = page(answer)
    if said := years_in(answer, supported):
        lines = "\n".join(f"- {unblocked(s)}" for s in said)
        mine = outside("your_answer", json.dumps(answer, ensure_ascii=False))
        try:
            again = ask(f"\n\nYou have answered this. Give the whole answer again, and change only:\n{lines}\n\n{mine}")
            second = page(again)
        except (llm.ClaudeError, DraftError) as e:
            logger.warning("kept an answer that gives a tool too many years, as the second had a problem: %s", e)
        else:  # one much shorter is no whole answer
            whole = len(json.dumps(again)) > len(json.dumps(answer)) / 2
            if whole and len(years_in(again, supported)) < len(said):
                return again, second
    return answer, first


DOCUMENTS = ("Cover letter", "CV")  # how a failure says which document it is about


def about(document: str, said: Sequence[str]) -> list[str]:
    """Those of some failures or warnings that are about one document. The headline is in both."""
    return [s for s in said if s.startswith((document, draft_checks.HEADLINE))]


@dataclass
class Attempt:
    """One try at both documents: what came of it, the headline they have, and their files as they were."""

    out: Outcome
    headline: str
    pages: dict[Path, bytes]

    def to_mend(self) -> tuple[list[str], list[str]]:
        """What a new draft could mend: the failures, and what nobody can prove to be a fault (Improvable)."""
        failed = [b for b in content_failures(self.out.bad) if any(about(d, [b]) for d in DOCUMENTS)]
        return failed, [w for w in self.out.warn if isinstance(w, Improvable)]

    def faults(self) -> tuple[int, int, int]:
        """How far this try is from a good one, to compare two by: its failures, its Doubts, then what could be better.

        So a try that reads better because it claims more never takes the place of one that keeps to your evidence.
        """
        return len(self.out.bad), sum(isinstance(w, Doubt) for w in self.out.warn), len(self.to_mend()[1])

    def due(self, first: bool) -> list[str]:
        """What to have mended in another draft: each failure, and just after the `first` try what could be better too.

        So nobody pays for more than one round of up to three calls for what a person might not mind.
        """
        failed, better = self.to_mend()
        return failed + better if first else failed

    def keep(self) -> None:
        """Save this try's files again over those of a later one. The PDFs last, as an older one means you edited a page."""
        for page in sorted(self.pages, key=lambda p: p.suffix == ".pdf"):
            page.write_bytes(self.pages[page])


@dataclass
class Assignment:
    """What both documents of one role are written from, and how each is asked for and checked."""

    cfg: Config
    folder: Path
    index: str  # the text of its Index note, read once
    printed: bool

    def __post_init__(self) -> None:
        cfg, self.company = self.cfg, company_of(self.folder, self.index)
        self.models: list[str] = []  # what each answer says wrote it
        self.saved_a_try = False  # whether a try has put its pages on disk
        self.cv, self.letter = page_paths(cfg, self.folder, self.company)
        self.same, self.this = brief(cfg, self.folder, self.index)
        self.supported, self.advert = sources(self.folder)
        evidence = files.read_text(Path(cfg["evidence_file"]))
        self.titles = draft_checks.titles_held(without_gaps(evidence), master_cv.master_html(cfg))
        self.others = other_letters(cfg, self.folder)
        who = {"name": cfg["first_name"], "candidate": cfg["candidate"], "language": places.language(cfg)}
        words = str(draft_checks.LETTER_WORDS * cfg["letter_pages"])
        self.letter_rules = files.prompt("draft-letter", words=words, **who)
        self.cv_rules = files.prompt("draft-cv", pages=str(cfg["cv_pages"]), **who)

    def ask(self, rules: str, schema: dict[str, Any], said: str, **more: Any) -> dict[str, Any]:
        effort = self.cfg.get("draft_effort")
        by = llm.chosen(self.cfg, "drafts")
        more |= {"context": self.same, "effort": effort, "timeout": 600, "heard": self.models.append}
        return llm.verdict(rules, said, schema, by=by, **more)

    def write_letter(self, failed: list[str], headline: str) -> tuple[dict[str, Any], str, str]:
        """The AI's letter, its page and the headline it has. A `headline` that is given is decided already."""
        latest = self.others[: draft_checks.LATEST]
        avoid = "\n".join(f"- Opens: {o[:300]}\n  Closes: {c[-300:]}" for o, c in latest) or "None yet."
        given = f"{self.this}\n\n{outside('other_openings', avoid)}{headline_block(headline)}"

        def chosen(answer: dict[str, Any]) -> str:
            asked = "`headline`" in self.letter_rules  # your own copy of the prompt may be from before it was
            return headline or (tidy(str(answer.get("headline") or "")) if asked else "")

        answer, page = written(
            lambda note: self.ask(
                self.letter_rules, LETTER_SCHEMA, f"{given}{note}\n\nWrite the letter and return the JSON."
            ),
            lambda said: letter_html(self.cfg, self.company, said, frontmatter(self.index, "role"), chosen(said)),
            failed,
            self.supported,
        )
        return answer, page, chosen(answer)

    def write_cv(self, failed: list[str], headline: str, letter: str) -> str:
        """The page of the AI's tailored CV, under the headline that the letter has. It is given that `letter`'s page."""
        paragraphs = page_text.letter_paragraphs(letter) if "<letter>" in self.cv_rules else []
        beside = f"\n\n{outside('letter', '\n'.join(paragraphs))}" if paragraphs else ""
        given = f"{self.this}{headline_block(headline)}{beside}"
        return written(
            lambda note: self.ask(
                self.cv_rules, CV_SCHEMA, f"{given}{note}\n\nTailor the CV and return the JSON.", max_tokens=24000
            ),
            lambda said: cv_html(self.cfg, self.company, str(said["body_html"]), headline),
            failed,
            self.supported,
        )[1]

    def attempt(self, wants: list[str], last: Attempt | None = None, faults: Sequence[str] = ()) -> Attempt:
        """Write both documents, or after the `last` try those that its `faults` are about, and check the two."""
        out = Outcome(yours=whose_reason(self.index), reasons=last.out.reasons if last else [])
        # A new headline is for both documents, so it is chosen again only when it is at fault.
        headline = last.headline if last and not any(f.startswith(draft_checks.HEADLINE) for f in faults) else ""
        new: dict[Path, str] = {}  # what the AI writes, held until it has written all it was asked for
        if not last or not self.letter.exists() or about("Cover letter", faults):
            answer, new[self.letter], headline = self.write_letter(about("Cover letter", faults), headline)
            out.reasons = [str(r) for r in answer.get("reasons_used") or []]
        if not last or not self.cv.exists() or about("CV", faults):
            letter = new.get(self.letter) or self.letter.read_text(encoding="utf-8")
            new[self.cv] = self.write_cv(about("CV", faults), headline, letter)
        if not last:  # only now does the earlier draft leave its place
            set_aside(self.cfg, self.folder, self.company)
            self.cv.parent.mkdir(parents=True, exist_ok=True)
        for page, text in new.items():
            files.write_text(page, text)
        self.saved_a_try = True
        out.fitted = print_both(self.cv, self.letter, self.cfg) if self.printed else []
        self.check(out, wants, headline)
        return Attempt(out, headline, {p: p.read_bytes() for p in self.saved()})

    def saved(self) -> list[Path]:
        """The pages and PDFs that there are of the two documents."""
        return [p for page in (self.cv, self.letter) for p in (page, page.with_suffix(".pdf")) if p.exists()]

    def check(self, out: Outcome, wants: list[str], headline: str) -> None:
        """Put in `out` what is wrong with the two documents as they are saved now."""
        from . import check_docs  # here: only drafting's own checks need it

        bad, warn = check_docs.check(self.cv.parent, (self.cv, self.letter), self.printed)
        cv, master = self.cv.read_text(encoding="utf-8"), master_cv.master_html(self.cfg)
        letter = self.letter.read_text(encoding="utf-8")
        paragraphs = page_text.letter_paragraphs(letter)
        mine = [
            *draft_checks.rank_not_held(headline, self.titles),
            *draft_checks.turned_round(cv, master),
            *repeats(paragraphs, [opening for opening, _ in self.others]),
            *echoes(paragraphs, self.letter_rules, f"{self.same}\n{self.this}"),
            *work_left_out(self.cfg, self.letter),
        ]
        evidence = files.read_text(Path(self.cfg["evidence_file"]))
        facts = f"{evidence}\n{master}\n{self.this}"
        better = [
            *draft_checks.long_headline(headline),
            *draft_checks.skills_first(cv),
            *draft_checks.turned_points(cv, master),
            *draft_checks.long_points(cv),
            *draft_checks.many_points(cv),
            *draft_checks.asides(cv, paragraphs),
            *draft_checks.three_times(paragraphs, cv),
            *draft_checks.only_in_the_letter(paragraphs, cv, evidence, self.advert),
            *draft_checks.ends_on_thanks(page_text.letter_paragraphs(letter, least=1)),
            *said_above(self.cfg, self.letter),
            *draft_checks.long_letter(paragraphs, self.cfg["letter_pages"]),
            *draft_checks.moulds(paragraphs, self.others, facts),
        ]
        gaps = lacked(layout.working_notes(self.folder), layout.answers_in(self.folder))
        work = Work.of(self.cfg, self.cv, self.index, self.advert, headline)
        unread, reread = coverage(self.cfg, wants, paragraphs, work, gaps, out.yours)
        out.bad = [*bad, *mine, *unread]
        found = [*warn, *reread, *map(Improvable, better)]
        out.warn = [
            *about_ai(draft_checks.ai_rules(self.advert)),
            *no_place(headline, cv),
            *(str(w) if isinstance(w, Improvable) and not self.may_mend(w) else w for w in found),
        ]

    def may_mend(self, said: str) -> bool:
        """Whether the prompt of each document that a warning is about asks for what it would have better.

        Your own copy from before decision 0096 may ask for the opposite. Then a new draft would cost three calls and
        mend nothing, so the warning is a line to reread and no more.
        """
        knows = {"Cover letter": "`headline`" in self.letter_rules, "CV": "<headline>" in self.cv_rules}
        return all(knows[document] for document in DOCUMENTS if about(document, [said]))


def tidy(headline: str) -> str:
    """A headline as the AI gave it, on one line and without marks or a full stop."""
    said = " ".join(re.sub(r"[*`]+", "", headline).split()).strip("\"' ")
    return re.sub(r"^#+ ", "", said).rstrip(" .")  # never the marks of "C#" or ".NET"


def no_place(headline: str, cv: str) -> list[str]:
    """A warning that the pages do not have the headline, as the master CV has no name for it to stand under."""
    said = (
        f'{draft_checks.HEADLINE}: "{headline}" is on neither page, as your master CV has no <h1> for it to stand under. '
        "Put your name in one"
    )
    top = re.split(r"(?i)<h2\b", cv)[0]  # a job further down may have the same title
    return [said] if headline and html.escape(headline, quote=False) not in top else []


def headline_block(headline: str) -> str:
    """The headline that is decided, for the request for a document. Empty when there is none."""
    return f"\n\n{outside('headline', headline)}" if headline else ""


def draft(cfg: Config, folder: Path, printed: bool = True) -> Outcome:
    """Draft, render and check the CV and cover letter for the role in `folder`, and keep the best of up to ATTEMPTS.

    Only `demo` asks for one that is not `printed`, where there is no browser: its pages stay as HTML.
    """
    from . import check_docs  # here: only drafting's own checks need it

    check_docs.load_settings()  # a mistake in config.toml stops it here, before anything is drafted

    preflight(cfg, printed)
    stop_if_stuck(cfg, folder, company_of(folder, files.note_text(folder / f"{roles.INDEX}.md")), printed)
    if needs_research(folder):
        research.deep(folder.name)
    wants = top_wants(layout.working_notes(folder))
    if not wants:
        raise DraftError(
            "The research came back incomplete, so nothing was drafted. Try again, as that does the research again."
        )
    if not (folder / f"{roles.INDEX}.md").exists():  # moved during the research: never make its folder again
        raise SystemExit(
            f"{ui.shown(folder)} was moved or archived while it was being researched. Start its draft again."
        )
    # Read only now: you may have written in it during the research
    role = Assignment(cfg, folder, files.note_text(folder / f"{roles.INDEX}.md"), printed)
    try:
        best = best_try(role, wants)
    finally:  # also when it stopped, as an earlier try can be kept then
        if role.saved_a_try:  # a draft that stopped before it wrote a page was written by nobody
            log_models(folder, role.models)
    best.out.files = role.saved()
    return best.out


def best_try(role: Assignment, wants: list[str]) -> Attempt:
    """The best of up to ATTEMPTS tries, with its files in place."""
    best = role.attempt(wants)
    for n in range(1, ATTEMPTS):
        if not (faults := best.due(first=n == 1)):
            break  # it passed, or only the coverage check or the page count fell short: a new draft would fix nothing
        try:
            tried = role.attempt(wants, best, faults)
        except roles.VaultAwayError:
            raise  # nothing can be recorded, so the card waits for the vault whatever there is
        except (llm.ClaudeError, DraftError, render.RenderError, OSError, SystemExit) as e:
            best.keep()
            if best.due(first=False):
                raise
            logger.warning(
                "kept the first draft of %s. The second, to make it better, stopped: %s", role.folder.name, said(e)
            )
            break
        if tried.faults() > best.faults():
            best.keep()
        else:
            best = tried
    return best


def log_models(folder: Path, models: list[str]) -> None:
    """Log which models answered for a draft, where the AI said.

    A short name in your settings, such as opus, can mean another model on another computer.
    """
    if not models:
        return
    line = f"the draft of {folder.name} was written by {' and '.join(dict.fromkeys(models))}"
    logger.info("%s", line, extra=log_lines.LOG_ALONE)
    if logs.command_now() == "draft":  # which has no log open for the line above, as the watcher has
        logs.add(LOGS / logs.OTHERS, line)


def record(cfg: Config, folder: Path, out: Outcome) -> None:
    """Write a draft's result into the role's Application note: reasons to check, documents and a log line."""

    def recorded(now: str) -> str:
        text = roles.application_note(cfg, folder.name, existing=now)
        if out.reasons:
            kept = USED.split(roles.sections(text)[1].get(roles.REASONS, ""))[0].strip()
            used = "\n".join(
                [
                    USED_FROM[out.yours],
                    "",
                    *[f"- {roles.inline(r)}" for r in out.reasons],
                    "",
                    "Keep only the ones true for you, then edit the letter.",
                ]
            )
            reasons = f"{kept}\n\n{used}" if kept and kept != roles.NOT_PREPARED else used
            text = roles.application_note(cfg, folder.name, {roles.REASONS: reasons}, text)
        warned = "; ".join(ai.without_details(w).rstrip(".") for w in out.warn)
        reread = f", with {len(out.warn)} to reread: {warned}" if out.warn else ""
        if out.ok:
            line = f"drafted the CV and cover letter; every check passed{reread}."
        else:  # with what to reread too: a recheck of your edit never asks again what the letter leaves out
            failed = "; ".join(out.bad).rstrip(".")
            line = f"the drafts were written but failed these checks: {failed}{reread}. {NEXT_STEP}"
        line = " ".join((f"{line.rstrip('.')}.", *(f"{how}." for how in out.fitted)))
        line = f"{line.rstrip('.')}.{LOGGED_FROM[out.yours]}" if out.reasons or out.yours == UNREAD else line
        return roles.log_line(text, ai.with_details(line, next((w for w in out.warn if ai.DETAILS in w), "")))

    if layout.fixed(folder):
        whose = layout.REREAD_FROM[out.yours] if out.reasons or out.yours == UNREAD else ""
        layout.record(cfg, folder, layout.Drafted(out.bad, out.warn, out.fitted, out.reasons, whose, NEXT_STEP))
        return
    change_note(folder / f"{roles.APPLICATION}.md", recorded, make=True)


def edited(cfg: Config, folder: Path) -> list[Path]:
    """The role's drafts whose HTML you've changed since its PDF was made."""
    docs = roles.documents_folder(cfg, folder.name)
    pages = files.named(docs, cfg["applicant_name"], " - *.html") if docs.is_dir() else []
    return sorted(
        p
        for p in pages
        if not p.with_suffix(".pdf").exists() or p.stat().st_mtime > p.with_suffix(".pdf").stat().st_mtime
    )


def recheck(cfg: Config, folder: Path) -> Outcome:
    """Print a role's edited drafts to PDF again, run the checks, and log the result in its Application note.

    An edit is yours, so nothing is redrafted: a check that fails is reported for you to fix.
    A role in Draft failed whose drafts now pass moves to Ready to apply.
    """
    from . import check_docs  # here: only drafting's own checks need it

    check_docs.load_settings()  # a mistake in config.toml stops it here, before anything is drafted

    out = Outcome()
    try:
        pages = edited(cfg, folder)
        for page in pages:
            render.to_pdf(page, cfg)
        out.bad, out.warn = check_docs.check(roles.documents_folder(cfg, folder.name))
        stopped = False
    except (Exception, SystemExit) as e:  # noqa: BLE001 - written where you'll see it, never lost in a log
        out.bad, stopped = [said(e)], True  # no check failed, so nothing is said to be wrong with your edit
    line = "your edit was printed to PDF again; " + (
        "every check passed" + (f", with {len(out.warn)} to reread: " + "; ".join(out.warn) if out.warn else ".")
        if out.ok
        else "it fails these checks: " + "; ".join(out.bad).rstrip(".") + ". Fix them in the HTML and save it again."
    )
    if stopped:
        line = ai.with_more(f"your edit could not be printed and checked: {out.bad[0]}", NEXT_STEP)
    if layout.fixed(folder):
        printed = "printed your edit to PDF again. " + (
            "Every check passed." if out.ok else f'It does not pass: "{layout.REREAD}" says why.'
        )
        if stopped:
            printed = f'your edit could not be printed and checked. "{layout.REREAD}" says why.'
        came_to = layout.Drafted(out.bad, out.warn, next_step=NEXT_STEP, log=printed, stopped=stopped)
        layout.record(cfg, folder, came_to, again=True)
    else:
        log(cfg, folder, line)
    index = folder / f"{roles.INDEX}.md"
    if out.ok:
        set_status(index, names.READY_TO_APPLY, only_from=names.DRAFT_FAILED)
    else:  # a card in Ready to apply must mean the documents are ready
        set_status(index, names.DRAFT_FAILED, only_from=names.READY_TO_APPLY)
    return out


class UnsafeTextError(ValueError):
    """Text that would break a note's properties, refused before anything is written."""


def set_status(
    index: Path,
    new: str,
    only_from: str,
    fields: Mapping[str, str | bool] | None = None,
    also: Callable[[str], str] | None = None,
) -> bool:
    """Set a role's status only if it still has the status `only_from`, reading the note again first.

    You may have moved the card since the work started, so your move wins. Every status change
    goes through here: a test checks that nothing else writes `status`. `fields` are properties
    set in the same write, so a status and what goes with it are one sync revision. Their text
    must be fixed words with no quotation mark, backslash or line break, as set_field writes it
    inside quotes as it is. `also` changes the note's text in that write too, where that depends on what the note says.
    """
    for key, value in (fields or {}).items():
        if isinstance(value, str) and any(c in value for c in '"\\\n'):
            raise UnsafeTextError(f"{key} would break the note's properties: it holds a quotation mark or a line break")
    found, name = "", index.parent.name
    as_it_was: Callable[[], None] | None = None

    def with_status(text: str) -> str:
        nonlocal found, as_it_was
        if as_it_was:  # you saved the note first, so what cards.told heard of was not written
            as_it_was()
            as_it_was = None
        found = frontmatter(text, "status")
        if found != only_from:
            return text
        out = set_field(text, "status", new)
        for key, value in (fields or {}).items():
            out = set_field(out, key, value)
        out = also(out) if also else out
        if index.stem == roles.INDEX:  # before the write, so a stop between the two never makes it look like yours
            as_it_was = cards.as_known(name)
            cards.told(name, new, out, was=only_from)
        return out

    try:
        change_note(index, with_status)
    except NoteChangedError:
        if as_it_was:
            as_it_was()
        raise
    return found == only_from


def log(cfg: Config, folder: Path, line: str, instead_of: str = "") -> None:
    """Add one line to the Log of the role's Application note, in the place of `instead_of` when that is there."""
    change_note(
        folder / f"{roles.APPLICATION}.md",
        lambda now: layout.with_log_line(cfg, folder, now, line, instead_of),
        make=True,
    )


def say_stopped(cfg: Config, folder: Path, why: str, more: str = "") -> None:
    """Say why a draft stopped at the top of the role's Application note, which a line in its Log points to.

    A role from before decision 0067 has it all in its Log. `more` is what became of the earlier draft.
    """
    try_again = f"Move the card into {names.TO_DRAFT} to try again."
    if not layout.fixed(folder):
        log(cfg, folder, ai.with_more(f"the draft stopped: {why}", f"{try_again}{more}"))
        return
    said = f'the draft stopped. "{layout.REREAD}" says why.{more}'
    layout.record(cfg, folder, layout.Drafted([why], next_step=try_again, log=said, stopped=True), again=True)


def no_note_left(cfg: Config, folder: Path) -> Outcome | None:
    """How a draft ends when its role has no note left to write to: the vault has gone, or you moved the role. Else None.

    No note is made again in either case.
    """
    try:
        roles.board_can_be_written(cfg)
    except roles.VaultAwayError as e:
        return Outcome(away=e)
    if Path(folder / f"{roles.INDEX}.md").exists():
        return None
    return Outcome(
        moved=f"{ui.shown(folder)} was moved or archived while it was drafted, so its notes were left as they are. "
        "If you still want the draft, start it again."
    )


def generate(cfg: Config, folder: Path, printed: bool = True) -> Outcome:
    """Draft a role's documents and move its card: to Ready to apply, or to Draft failed with the reason logged.

    When no draft can be written right now (the AI isn't signed in, a usage limit, the budget),
    the card goes back into To draft and the outcome says why, so it's drafted later, not failed. When the vault goes
    away meanwhile, the card cannot be moved, and the outcome says so in `away`.
    """
    index = folder / f"{roles.INDEX}.md"
    log(cfg, folder, f"drafting started at {datetime.now():%H:%M}. It usually takes {names.DRAFT_TAKES}.")
    before = in_place(cfg, folder)
    try:
        out = draft(cfg, folder, printed)
    except llm.UnavailableError as e:
        if gone := no_note_left(cfg, folder):
            return gone
        stays = still_there(cfg, folder, before)
        waits = ai.with_more(
            f"drafting is waiting: {e}",
            f"The card is back in {names.TO_DRAFT} and will be drafted once that is fixed.{stays}",
        )
        if layout.fixed(folder):  # the status note has the whole reason, and it can be the same one each day
            why = layout.sentence(names.short(e.why))
            waits = f"drafting is waiting, and the card is back in {names.TO_DRAFT}. {why}{stays}"
        log(cfg, folder, waits)
        researching = needs_research(folder)  # it writes nothing until all of it is there
        set_status(index, names.TO_DRAFT, only_from=names.DRAFTING)
        return Outcome(paused=e.why, paused_for_day=isinstance(e, llm.CallLimitError), researching=researching)
    except (Exception, SystemExit) as e:  # noqa: BLE001 - whatever stopped it is written where you'll see it
        if gone := no_note_left(cfg, folder):
            return gone
        why = said(e)
        out = Outcome(bad=[why])
        say_stopped(cfg, folder, why, still_there(cfg, folder, before))
    else:
        if gone := no_note_left(cfg, folder):
            return gone
        record(cfg, folder, out)
    if not set_status(index, names.READY_TO_APPLY if out.ok else names.DRAFT_FAILED, only_from=names.DRAFTING):
        text = files.note_text(index)
        now_at = frontmatter(text, "status")
        archived = now_at == names.NOT_APPLYING  # it is about to be
        if out.files and (archived or now_at in (names.SHORTLISTED, names.TO_ADD)):  # after a draft, these would go
            to = f"to {now_at}" if archived else f"back into {now_at}"
            line = f"the card moved {to} during its draft, so this CV and cover letter stay."
            sent = binned.was_sent(cfg, folder.name, text)  # then they stay wherever the card goes
            log(cfg, folder, line if sent else f"{line} {DELETE_THEM if archived else TO_BIN_THEM}")
    return out


def work_name(folder: Path) -> str:
    """What the draft of a role is called in work_marks.start_work, for the command and the watcher alike."""
    return f"draft {folder.name}"


def report(cfg: Config, folder: Path, out: Outcome, before: dict[Path, int]) -> None:
    """Print what a draft you asked for came to, or stop with why there is none to read.

    `before` is the draft the role had already: a page that differs from it is a new one, also when the work stopped
    after writing it.
    """
    if out.paused:
        waits = f"The card waits in {names.TO_DRAFT}. The watcher drafts it once the AI answers again."
        why = ui.and_said(ai.with_more(f"No draft was written: {out.paused}"), waits)
        why = ai.with_more(why, "Without the watcher, run this again when the AI answers.")
        sys.exit(names.Reason(why, cause=names.cause(out.paused)))
    if out.away:
        raise roles.VaultAwayStop(
            out.away, f"the draft of {ui.shown(folder)} stopped, and its card is still in {names.DRAFTING}"
        )
    if out.moved:
        sys.exit(out.moved)
    if not out.ok and not out.files and in_place(cfg, folder) == before:
        stands = f"The card is in {names.DRAFT_FAILED}.{still_there(cfg, folder, before)}"
        why = ui.and_said(ai.with_more(f"Nothing was drafted: {out.bad[0]}", *out.bad[1:]), stands)
        why = ai.with_more(why, f"To draft it again, run this again, or move the card into {names.TO_DRAFT}.")
        sys.exit(names.Reason(why, cause=names.cause(out.bad[0])))
    with ui.result():  # the report below is what was asked for: stdout
        ui.heading(ui.shown(folder))
        for b in out.bad:
            ui.fail(b)
        for w in out.warn:
            ui.warn(w)
        for how in out.fitted:
            ui.say(ui.sentence(how))
        ui.items([ui.short(f) for f in out.files])
        if not out.ok:
            sys.exit(
                f"The drafts need fixing before you send them, so the role is in {names.DRAFT_FAILED}. To see what to fix, "
                "read its Application note."
            )
        reread = (
            f'Read "{layout.REREAD}" and "{layout.REASON}" in the Application note.'
            if layout.fixed(folder)
            else f'Check the reasons at the top of the Application note\'s "{roles.REASONS}".'
        )
        ui.say(f"The drafts are ready, so the role is in {names.READY_TO_APPLY}. {reread}")


@keeps_settings
def main() -> None:
    ap = ui.parser(__doc__.split("\n\n")[0], [f'{files.program()} draft "Acme"'])
    ap.add_argument("role", help="a company's name, or any unique part of the role's folder name")
    args = ap.parse_args()
    cfg = config()
    folder = research.find_role(cfg, args.role)
    index = folder / f"{roles.INDEX}.md"
    text = files.note_text(index)
    was = frontmatter(text, "status")
    try:  # before the card leaves that column, and with it the only sign that you applied
        if was in names.SENT or folder.name in binned.unmarked():
            binned.mark(cfg, folder.name)
    except OSError as e:
        sys.exit(binned.not_marked(cfg, folder, e, "nothing was drafted"))
    research.stop_if_researched_again(folder)
    try:
        stop_if_it_cannot_start(cfg, folder, text)
    except (DraftError, llm.ClaudeError, SystemExit) as e:
        why = ai.with_more(f"Nothing was drafted: {said(e)}")
        why = ui.and_said(why, f"The card stays in {was}.") if was else why
        sys.exit(names.Reason(why, cause=names.cause(e)))
    if (work := start_work_soon(work_name(folder))) is None:
        if was == names.ADDING:
            sys.exit(f"{ui.shown(folder)} is being researched again. Its card leaves {names.ADDING} when that ends.")
        sys.exit(
            f"{ui.shown(folder)} is already being drafted, by the watcher or another command. Its card leaves "
            f"{names.DRAFTING} when that draft ends."
        )
    ui.say(f"Drafting {ui.shown(folder)}. This usually takes {names.DRAFT_TAKES}.")
    before = in_place(cfg, folder)
    if before:
        ui.say(earlier_goes(cfg, folder, before))
    try:
        out = generate(cfg, folder) if set_status(index, names.DRAFTING, only_from=was) else None
    except BaseException:  # Ctrl+C above all. Should this fail or be stopped too, the watcher finds the work cut off
        with suppress(OSError, ValueError):
            # Where it was, not To draft: a running watcher would start the draft you stopped again.
            set_status(index, names.TO_DRAFT if was == names.DRAFTING else was, only_from=names.DRAFTING)
            end_work(work)
            log(cfg, folder, f"the draft was stopped before it finished.{still_there(cfg, folder, before)}")
        raise
    end_work(work, cut=bool(out and out.away))  # so the watcher drafts it again, once the vault is back
    if out is None:
        sys.exit(f"{ui.shown(folder)} changed while the draft was starting. Run this again.")
    report(cfg, folder, out, before)


if __name__ == "__main__":
    main()
