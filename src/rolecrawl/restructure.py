"""Bring role folders from the older layout to the current one (see roles.py).

Offered by `./rolecrawl init`, which shows what will change and asks first. Until it's done,
every other command stops: a run would write new roles beside old ones the tracker can't read.

For each role folder still in the older layout:

- Index.md: `skills_fit` becomes `skills`, `remote` becomes `location` in words, `mission`
  gives way to `values` (empty until the role is rated), and `closes` is added. The body is
  rewritten into Summary, Fit, Before you apply and My notes. A section it doesn't
  recognise is yours, so it moves under My notes untouched. So does a line of yours in a
  section that goes.
- Ad.md: the location, pay and employment lines go when they have no word of yours, and the
  source line becomes properties. The advert text is kept word for word.
- Research.md becomes Company.md (the company) and Application.md (what the letter needs). What it
  has for one of them that is there already goes in that note, under Earlier research. So does any
  line that has no place in either, in Company.md.
- Application Documents.md goes: Application.md lists the documents, and has what you typed there
  under Earlier research.

A folder that has no Index stays as it is, and `init` names it: nothing says which role it is.

The whole Roles folder is copied to backups/restructure-roles-<date>/ in your data folder
(~/.local/share/rolecrawl) before anything changes, and no note is changed in place: each new
note is written, then the old one removed.
"""

from __future__ import annotations

import re
import shutil
import textwrap
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import suppress
from datetime import datetime
from functools import partial
from pathlib import Path

from . import binned, files, properties, roles, ui, yaml_text
from .saved_files import BACKUPS, note_lock
from .settings_file import Config, config
from .vault_files import CHANGE_TRIES, NoteChangedError, change_note, write_note
from .yaml_text import frontmatter

# Folders in the vault whose Markdown files are not notes of it: a copy in the bin stays as it went there.
NOT_NOTES = {".obsidian", ".trash", binned.NAME}
OLD_RESEARCH, OLD_DOCUMENTS = roles.OLD_NOTES
DEEP_START = "<!-- deep research -->"
IN_FOLDER = "In this folder"
# What the older layout called a section of an Index, by the name it has after it
OLD_SECTIONS = {roles.SUMMARY: "What they do", roles.FIT: "Why it fits", roles.GAPS: "Gaps and notes"}
OLD_PROPERTIES = re.compile(r"^(skills_fit|remote|mission):", re.M)
# Where each part of the older deep research goes in Application.md.
DEEP_TO_APPLICATION = {
    "Their words": roles.THEIR_WORDS,
    "Must-haves against the evidence": roles.MUST_HAVES,
    "Gaps for the letter": roles.LETTER_GAPS,
    "Who to address": roles.ADDRESS,
    "Tone": roles.ADDRESS,
    "Possible reasons to want this job": roles.REASONS,
    "How the letter could open": roles.OPENINGS,
    "Questions to ask them": roles.QUESTIONS,
}
# What the light research's points were called before they matched Company.md's sections.
OLD_LABELS = {
    "What they stand for": "Mission",
    "Values and culture": "Values",
    "What engineers say": "What employees say",
}
STAMP = re.compile(r"(?m)^Researched (\d{4}-\d{2}-\d{2}) by Claude.*\n?")
# The lines that rolecrawl put around the research in a Research note. Any other is research, or yours.
RESEARCH_FORM = re.compile(
    r"""(?m)^(?:---|tags:|[ ]*- job-research|# .*: company research|## (?:Overview|In depth)|Sources:"""
    rf"""|{DEEP_START}|Not researched yet\. Run `\./(?:scout|rolecrawl) research ".*"` before you apply\."""
    r"""|Researched [\d-]+ by Claude with web search\. Check anything you'll rely on"""
    r"""(?:, and confirm the reasons to want the job before they're used)?\.)[ \t]*$"""
)
# The same for an Application Documents note, which rolecrawl wrote again at each run, but for its links to your files
DOCUMENTS_FORM = re.compile(
    r"""(?m)^(?:---|tags:|[ ]*- job-documents|# .*: application documents|Folder: \[.*\]\(<file://.*>\)"""
    r"""|No documents folder is set\. Set `documents_dir` in config\.(?:json|toml) to keep tailored CVs here\."""
    r"""|Nothing yet\. Files you save in the folder above are listed here after the next run\."""
    r"""|Written by the pipeline: edits here are replaced\. Put notes in Index instead\.)[ \t]*$"""
)
# The links that it put under "In this folder" in an Index, whose notes relink() has renamed by then
FOLDER_LINK = re.compile(
    r"- \[\[[^\[\]|]*/(?:Ad|Research|Company|Application Documents|Application)"
    r"\|(?:The advert, word for word|Company research|Application documents)\]\]\s*"
)
# The lines that it put above the advert in an Ad note, each at most once
AD_FACTS = re.compile(r"- \*\*Location:\*\* (.*)(?:\n- \*\*Pay:\*\* (.*))?(?:\n- \*\*Employment:\*\* (.*))?")
# A word that job boards have for the employment. Any of them can stand there, whatever the Index has: it had one of two,
# "Permanent full-time" and "Not stated"
EMPLOYMENT = re.compile(
    r"(?:full|part|fixed)(?:time|term)?|time|term|perm(?:anent)?|regular|contract(?:or)?|freelancer?|temp(?:orary)?"
    r"|intern(?:ship)?|trainee(?:ship)?|apprentice(?:ship)?|working|student|volunteer|seasonal|casual|per|diem"
    r"|employ(?:ee|ment)|salar(?:y|ied)|hourly|other|or|and|vollzeit|teilzeit|voltijd|deeltijd|heltid|deltid"
    r"|temps|plein|partiel|jornada|tiempo|complet[ao]?|parcial|tempo|pieno|parziale"
)
# The two lines with the advert's own location, and what each said when there was none
AD_PLACE, NO_AD_PLACE = re.compile(r"(?m)^- \*\*Location:\*\* ?(.*)$"), "not given"
LISTED_AS, NOT_LISTED = re.compile(r"(?m)^- \*\*Listed as:\*\* ?(.*)$"), "no location given"
# The line that it put below the advert
AD_SOURCE = re.compile(r"\n+---\n+Source: \[[^\]\n]*\]\(\S*\)(?:, copied \d{4}-\d{2}-\d{2}\.)?\Z")
MISSION = {"High", "Medium", "Low", ""}  # what it wrote in that property. Anything else is yours
_ADDRESS = re.compile(r"://|\bwww\.")
_NO_WORDS = re.compile(r"[\s|:`~=*_+#>-]*")  # a blank line, or one that only gives form, as the rule of a table does


def old_notes(folder: Path) -> bool:
    """Whether a role folder still has a note that only the older layout had."""
    return any((folder / f"{note}.md").exists() for note in (OLD_RESEARCH, OLD_DOCUMENTS))


def old_layout(folder: Path, skip_cloud: bool = False) -> bool:
    """Whether a role folder still has an older note or older properties. Never one with no Index (without_index).

    The Index is read through files.read_note, so one only in the cloud is downloaded or stops, naming it. With
    `skip_cloud`, for the watcher's check every minute, one only in the cloud is left unread and counts once downloaded.
    """
    index = folder / f"{roles.INDEX}.md"
    if not index.exists():
        return False
    if old_notes(folder):
        return True
    if skip_cloud and files.in_cloud(index):
        return False
    return bool(OLD_PROPERTIES.search(files.read_note(index).split("\n---", 1)[0]))


def pending(cfg: Config, skip_cloud: bool = False) -> list[Path]:
    """The role folders still in the older layout, without those left alone (roles.is_utf8, without_index).

    `skip_cloud` is for the watcher, as in old_layout.
    """
    return [d for d in _folders(cfg) if old_layout(d, skip_cloud)]


def without_index(cfg: Config) -> list[Path]:
    """The folders with an older note and no Index. They stay as they are, and no command waits for them."""
    return [d for d in _folders(cfg) if old_notes(d) and not (d / f"{roles.INDEX}.md").exists()]


def _folders(cfg: Config) -> list[Path]:
    if not cfg["roles_dir"].is_dir():
        return []
    return [d for d in sorted(cfg["roles_dir"].iterdir()) if roles.is_utf8(d) and d.is_dir()]


def pending_now() -> bool:
    """Whether any role needs converting, for the check before each command. False when there are no settings yet."""
    try:
        return bool(pending(config()))
    except files.InCloud:  # a note to check that the system will not download: the command stops, naming it
        raise
    except (OSError, SystemExit):  # a vault that cannot be read: the command's own check says so
        return False


def location_words(remote: str) -> str:
    """The older `remote` value as the words `location` now holds."""
    if remote in ("", "Unclear"):
        return "Remote, country not stated"
    return "Remote, worldwide" if remote == "Worldwide" else f"Remote, {remote}"


def yours_in_properties(head: str) -> tuple[str, dict[str, str]]:
    """An older Index's frontmatter with `remote` and `mission` on a line each, and what you wrote there, by property.

    new_properties puts others in their place, and the lines of a list would join those.
    """
    yours = {}
    for field in ("remote", "mission"):
        # A comment at the margin stays where it is (yaml_text.set_field)
        was = "\n".join(line for line in yaml_text.whole(head, field).split("\n") if not line.startswith("#"))
        said = yaml_text.read(head, field)
        if was and not re.fullmatch(r'\w+:[ \t]*"?[^"#\n]*"?[ \t]*', was):
            head = yaml_text.set_field(head, field, (said or "").replace('"', "'"))
            if said is None or "#" in was:
                yours[field] = was
        if field == "mission" and said not in MISSION:
            yours[field] = was
    return head, {field: was.partition(":")[2].strip() for field, was in yours.items()}


def new_properties(head: str) -> str:
    """Index's frontmatter with the renamed properties, every other line as it was."""
    out = []
    for line in head.splitlines():
        if line.startswith("skills_fit:"):
            out.append("skills:" + line[len("skills_fit:") :])
        elif line.startswith("remote:"):
            out.append(f'location: "{location_words(line[7:].strip().strip(chr(34)))}"')
        elif line.startswith("mission:"):
            out.append("values:")
        else:
            out.append(line)
    posted = next((n for n, line in enumerate(out) if line.startswith("posted:")), None)
    if posted is not None and not re.search(r"^closes:", head, re.M):  # below all the lines of it
        out.insert(posted + yaml_text.whole(head, "posted").count("\n") + 1, "closes:")
    return "\n".join(out)


def as_bullets(text: str, label: str = "") -> list[str]:
    """Points separated by semicolons or lines, as list items, each with a bold label when one is given."""
    points = [re.sub(r"^- ", "", p.strip()).rstrip(".") for p in re.split(r";\s+|\n+", text or "") if p.strip()]
    return [f"- **{label}:** {p}." if label else f"- {p[0].upper()}{p[1:]}" for p in points]


def yours_in_sections(old: dict[str, str]) -> dict[str, str]:
    """What you wrote in the sections of an older Index that go, by heading: new_index has no other place for it."""

    def without(heading: str, ours: Callable[[str], object]) -> str:
        left = "\n".join("" if ours(line) else line for line in old.get(heading, "").splitlines())
        return textwrap.dedent(re.sub(r"\n{3,}", "\n\n", left)).strip()

    yours = {
        "Eligibility and pay": without("Eligibility and pay", lambda line: line.startswith("- ")),
        IN_FOLDER: without(IN_FOLDER, FOLDER_LINK.fullmatch),
    }
    # A section of yours with the name of a new one, beside the older one that becomes it
    yours |= {new: old[new] for new, older in OLD_SECTIONS.items() if old.get(older) and new in old}
    return {heading: text for heading, text in yours.items() if text}


def same_place(in_ad: str, in_index: str) -> bool:
    """Whether the lines AD_PLACE and LISTED_AS still say the same, as they did when rolecrawl wrote them."""
    return in_ad.strip() == in_index.strip() or (in_ad.strip(), in_index.strip()) == (NO_AD_PLACE, NOT_LISTED)


def is_new_ad(text: str) -> bool:
    """Whether an Ad has its link as its first property, as new_ad writes it."""
    return text.startswith("---\nadvert:")


def is_listed_as(line: str, ad: str) -> bool:
    """Whether a line of an Index is LISTED_AS as rolecrawl wrote it: the Ad beside it says the same.

    A new Ad has the location only when the two differed (new_ad). With no Ad there is nothing to go by.
    """
    listed, place = LISTED_AS.match(line), AD_PLACE.search(ad)
    if not listed:
        return False
    return same_place(place[1], listed[1]) if place else is_new_ad(ad)


def new_index(text: str, link_line: str, ad: str) -> str:
    """An older Index.md in the current layout, by the text of the Ad beside it, older or new, or "" when it has none.

    A title already in the note is carried across as it is.
    """
    head, _, rest = text.partition("\n---\n")
    top, old = roles.sections(rest)
    yours = yours_in_sections(old)
    old = {heading: body for heading, body in old.items() if heading not in yours or heading not in OLD_SECTIONS}
    skills = frontmatter(text, "skills_fit") or frontmatter(text, "skills")
    title = roles.first_title(top)
    kept_top = "\n".join(line for line in top.splitlines() if line.strip() and line != title)
    before = [
        line.replace("**Note:**", "**Terms:**")
        for line in old.get("Eligibility and pay", "").splitlines()
        if line.startswith("- ") and not is_listed_as(line, ad)
    ]
    before += as_bullets(old.get("Listing age", ""), "Advert age")
    before += as_bullets(old.get("Advert edited", ""), "Advert edited")
    before += as_bullets(old.get("Check before applying", ""), "Check")
    before += [line for line in old.get(roles.BEFORE, "").splitlines() if line.strip()]
    known = {
        "Eligibility and pay", "What they do", "Why it fits", "Gaps and notes", "Listing age", "Advert edited",
        "Check before applying", IN_FOLDER, roles.SUMMARY, roles.FIT, roles.GAPS, roles.BEFORE, roles.DETAILS,
        roles.MY_NOTES,
    }  # fmt: skip
    mine = [kept_top] if kept_top else []
    mine += [old[roles.MY_NOTES]] if old.get(roles.MY_NOTES) else []
    head, typed = yours_in_properties(head)
    unknown = [(h, b) for h, b in old.items() if h not in known]
    mine += [f"### {h}\n\n{b}" for h, b in (*unknown, *yours.items(), *typed.items())]
    why = old.get("Why it fits", "")
    gaps = as_bullets(old.get(roles.GAPS) or old.get("Gaps and notes", ""), "Gap")
    fit = old.get(roles.FIT) or "\n".join(
        [
            f"- **Skills ({skills}):** {why}" if why else f"- **Skills ({skills}):** not recorded.",
            "- **Values:** not rated.",
        ]
    )
    body = {
        roles.SUMMARY: old.get(roles.SUMMARY) or old.get("What they do") or "",
        roles.FIT: "\n".join([fit, *(g for g in gaps if g != "- **Gap:** None found.")]),
        roles.BEFORE: "\n".join(before),
        roles.DETAILS: old.get(roles.DETAILS, ""),
    }
    body = {h: text for h, text in body.items() if text.strip()} | {
        roles.MY_NOTES: "\n\n".join(mine) or roles.YOUR_NOTES
    }
    titled = [title, ""] if title else []
    return roles.with_sections("\n".join([new_properties(head), "---", "", *titled, link_line, ""]), body)


def nothing_typed(facts: str, index: str) -> bool:
    """Whether the lines above an older advert are as rolecrawl wrote them, by the older Index beside it.

    It wrote the location and the pay word for word in both. The employment there was the job board's, such as
    "FullTime", and the review's in the Index, so that line is told by EMPLOYMENT: any other word is yours.
    """
    ours = AD_FACTS.fullmatch("\n".join(line for line in facts.splitlines() if line.strip()))
    listed = LISTED_AS.search(index)
    if not ours or not listed or not same_place(ours[1], listed[1]):
        return False
    pay = yaml_text.read(index, "pay_advertised") or ""
    return " ".join((ours[2] or "").split()) in ("", " ".join(pay.split())) and all(
        EMPLOYMENT.fullmatch(word) for word in re.findall(r"[^\W_]+", (ours[3] or "").lower())
    )


def new_ad(text: str, index: str) -> str:
    """An older Ad.md as the advert alone, with its link, source and copy date as properties. A title already there stays.

    So does what you wrote in it: properties of yours, a line above the advert, and a word that you added to one there.
    """
    top, _, body = text.partition("\n---\n") if text.startswith("---\n") else ("", "", text)
    yours = properties.without_tag(f"{top}\n---\n", properties.OWN_TAGS[roles.AD]).split("\n")[1:-2]
    title = roles.first_title(body)
    body = roles.without_title(body, title).strip()
    copied = re.search(r"copied (\d{4}-\d{2}-\d{2})", body)
    body = AD_SOURCE.sub("", body).strip()  # now properties
    facts, rule, advert = body.partition("\n---\n")
    if rule and nothing_typed(facts, index):
        body = advert.strip()
    ours = {
        "advert": f'advert: "{frontmatter(index, "advert")}"',
        "source": f'source: "{frontmatter(index, "source")}"',
        "copied": f"copied: {copied.group(1) if copied else ''}".rstrip(),
    }
    kept = [line for key, line in ours.items() if key not in yaml_text.keys("\n".join(yours))]
    head = ["---", *kept, *yours, "---", "", *([title, ""] if title else [])]
    return "\n".join([*head, body, ""])


def lines_not_in(there: str | Counter[str], text: str) -> str:
    """The lines of `text` that `there` has not, whatever spaces and quote marks stand around them. "" when it has all.

    A line that is twice in `text` and once in `there` comes back once. A Counter (counted) loses each line that is
    found in it, so that several texts can be looked for one after the other. A line without words goes with the one
    above it.
    """
    has, out, new = there if isinstance(there, Counter) else counted(there), [], False
    for line in text.splitlines():
        if not _NO_WORDS.fullmatch(line):
            words = _words(line)
            new = not has[words]
            has[words] -= 0 if new else 1
        if new:
            out.append(line)
    return "\n".join(out).strip()


def counted(text: str) -> Counter[str]:
    """How many times a text has each line, for lines_not_in."""
    return Counter(map(_words, text.splitlines()))


def _words(line: str) -> str:
    """A line as it is compared: a heading is the same at any depth, as Preparation has them one deeper."""
    return re.sub(r"^#+(?=\s)", "#", " ".join(line.lstrip("> \t").split()))


def each_source_once(lines: list[str]) -> list[str]:
    """The lines below "Sources". What has no address there is yours, and so is all from a heading on: as often as it is."""
    out: list[str] = []
    yours = False
    for line in lines:
        yours = yours or line.startswith("#")
        if yours or line not in out or not _ADDRESS.search(line):
            out.append(line)
    return out


def split_research(text: str) -> tuple[dict[str, str], dict[str, str], str, str]:
    """An older Research.md as (Company sections, Application sections, depth, date researched).

    Each line that has no place in a section is in Company's EARLIER, so none is lost when Research goes.
    """
    body = text.partition("\n---\n")[2] if text.startswith("---\n") else text
    stamp = STAMP.search(body)
    body = STAMP.sub("", body).replace(
        "Check anything you'll rely on, and confirm the reasons to want the job before they're used.", ""
    )
    light_md, _, deep_md = body.partition(DEEP_START)
    if not deep_md and "## In depth" in light_md:
        light_md, _, deep_md = light_md.partition("## In depth")
    company: dict[str, str] = {}
    overview = roles.sections(light_md)[1].get("Overview", "")
    points, _, listed = overview.partition("Sources:")
    earlier, placed = [], []
    # Each point runs from its bold label to the next one, so a point that is itself a list stays whole.
    for m in re.finditer(r"(?ms)^- \*\*(.+?):\*\* (.*?)(?=^- \*\*.+?:\*\* |\Z)", points):
        heading, found = OLD_LABELS.get(m.group(1), m.group(1)), m.group(2).strip()
        placed.append(m.group())
        if heading not in roles.COMPANY_SECTIONS:
            earlier.append(f"### {m.group(1)}\n\n{found}")
        elif found != roles.NOT_FOUND:
            company[heading] = f"{company[heading]}\n\n{found}" if heading in company else found
    sources = [line for line in listed.splitlines() if line.startswith("- ")]
    placed += sources
    application: dict[str, str] = {}
    parts = re.split(r"(?m)^### +(.+?) *$", deep_md.replace("## In depth", ""))
    for heading, raw in zip(parts[1::2], parts[2::2], strict=True):
        part = raw.strip()
        placed.append(f"### {heading}\n{raw}")
        if heading == "Sources":
            sources += [line for line in part.splitlines() if line.strip()]
        elif heading in DEEP_TO_APPLICATION:
            to = DEEP_TO_APPLICATION[heading]
            application[to] = f"{application[to]}\n\n{part}" if to in application else part
        else:  # "The company", and anything the older prompt wasn't asked for
            earlier.append(f"### {heading}\n\n{part}")
    if sources:
        company["Sources"] = "\n".join(each_source_once(sources))
    depth = "deep" if deep_md.strip() else ("light" if company or earlier else "")
    if rest := lines_not_in("\n".join(placed), RESEARCH_FORM.sub("", text)):
        earlier.append(rest)
    if earlier:
        company[roles.EARLIER] = "\n\n".join(earlier)
    return company, application, depth, stamp.group(1) if stamp else ""


def typed_in_documents(text: str) -> str:
    """The lines of an older Application Documents.md that are yours."""
    title = re.search(r"(?m)^# (.*): application documents[ \t]*$", text)
    yours = roles.your_documents(DOCUMENTS_FORM.sub("", text), title[1] if title else "")
    return re.sub(r"\n{3,}", "\n\n", yours)


def not_yet_in(there: str, found: dict[str, str]) -> dict[str, str]:
    """What the older notes have for each heading of a new one, without the lines that are `there` already."""
    has = counted(there)
    new = {heading: lines_not_in(has, text) for heading, text in found.items()}
    return {h: text for h, text in new.items() if text and (h == roles.EARLIER or not roles.nothing(text))}


def with_older(note: str, found: dict[str, str], beside: str = "") -> str:
    """A note that was there already, with the lines that the older ones have for it, and it has not, under EARLIER.

    It has all of them when init was stopped partway, and the note is one that it had written. `beside` is the text of
    another note that can have them.
    """
    if not (new := not_yet_in(f"{note}\n{beside}", found)):
        return note
    parts = [text if heading == roles.EARLIER else f"### {heading}\n\n{text}" for heading, text in new.items()]
    top, body = roles.sections(note)
    return roles.with_sections(top, body | {roles.EARLIER: roles.with_earlier(body.get(roles.EARLIER, ""), parts)})


def convert(folder: Path, cfg: Config) -> None:
    """Bring one role folder to the current layout: new notes written, then the older ones removed.

    You can save a note meanwhile. An older one that you did stays, and the next init takes what is new in it.
    """
    name = folder.name
    index_path = folder / f"{roles.INDEX}.md"
    index = files.note_text(index_path)
    links = " · ".join(
        roles.link(cfg, name, note, label)
        for note, label in ((roles.AD, "Advert"), (roles.COMPANY, "Company"), (roles.APPLICATION, "Application"))
    )
    paths = [folder / f"{note}.md" for note in (OLD_RESEARCH, OLD_DOCUMENTS)]
    research, documents = older = [files.note_text(path) if path.exists() else "" for path in paths]
    company, application, depth, when = split_research(research)
    if typed := typed_in_documents(documents):
        application[roles.EARLIER] = typed
    company_path = folder / f"{roles.COMPANY}.md"
    if company_path.exists():
        change_note(company_path, partial(with_older, found=company))
    else:
        earlier = company.pop(roles.EARLIER, "")
        note = roles.company_note(company, depth, when)
        if depth:  # a note this old is from when Claude was the only AI
            note = note.replace(roles.RESEARCHED[depth], roles.BY_CLAUDE[depth], 1)
        if earlier:
            note += f"\n## {roles.EARLIER}\n\n{roles.with_earlier(earlier)}\n"
        write_note(company_path, note, None)
    # In the format of today, the in-depth part of a Research is in Preparation
    prepared_path, application_path = folder / f"{roles.PREPARATION}.md", folder / f"{roles.APPLICATION}.md"
    prepared = files.note_text(prepared_path) if prepared_path.exists() else ""
    if application_path.exists():
        change_note(application_path, partial(with_older, found=application, beside=prepared))
    else:
        if prepared:
            application = not_yet_in(prepared, application)
        if earlier := application.get(roles.EARLIER, ""):
            application[roles.EARLIER] = roles.with_earlier(earlier)
        note = roles.log_line(roles.application_note(cfg, name, application), "moved to the current note layout.")
        write_note(application_path, note, None)

    ad = folder / f"{roles.AD}.md"
    advert = files.note_text(ad) if ad.exists() else ""

    def index_now(text: str) -> str:
        if OLD_PROPERTIES.search(text.split("\n---", 1)[0]) or re.search(rf"(?m)^## +{IN_FOLDER} *$", text):
            return properties.brought_up(cfg, index_path, new_index(text, links, advert))
        return text

    if ad.exists():
        change_note(ad, lambda text: text if is_new_ad(text) else new_ad(text, index))
    change_note(index_path, index_now)
    for path, read in zip(paths, older, strict=True):
        if path.exists() and files.note_text(path) == read:
            path.unlink(missing_ok=True)


def notes_with_links(vault: Path, cfg: Config) -> Iterator[Path]:
    """Every note whose links may be changed: none of NOT_NOTES, and none of a role left alone (roles.is_utf8)."""
    board = vault / cfg["roles_folder"]
    homes = {board, roles.archive_dir(cfg | {"roles_dir": board})}
    for note in vault.rglob("*.md"):
        left_alone = any(p.parent in homes and not roles.is_utf8(p) for p in note.parents)
        if not (left_alone or NOT_NOTES & set(note.parts)):
            yield note


def relinked(note: Path, change: Callable[[str], str], write: bool = True) -> bool:
    """Change the links in any note of yours, and say whether it has any to change. One you save meanwhile is read again."""
    with note_lock():
        for _ in range(CHANGE_TRIES):
            if (text := text_to_relink(note)) is None or (new := change(text)) == text:
                return False
            if not write:
                return True
            with suppress(NoteChangedError):
                write_note(note, new, text.encode("utf-8"))
                return True
    ui.warn(f"{ui.short(note)} kept changing, so links in it were left as they are")
    return False


def text_to_relink(note: Path) -> str | None:
    """The text of any note of yours, with its own line endings, or None with a warning when it is not UTF-8."""
    try:
        return note.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        ui.warn(f"{ui.short(note)} is not UTF-8 text, so links in it were left as they are")
        return None


def relink(cfg: Config) -> int:
    """Point links to a role's Research or Application Documents note at Company or Application. Returns notes changed.

    A folder that has no Index keeps its older notes, so the links to those stay, and those in its own notes.
    """
    pattern = re.compile(
        r"(\[\["
        + re.escape(cfg["roles_folder"])
        + r"/([^\]|#/]*)/)("
        + OLD_RESEARCH
        + "|"
        + OLD_DOCUMENTS
        + r")(?=[|#\]])"
    )

    left = {folder.name for folder in without_index(cfg)}
    vault = Path(cfg["vault"])
    theirs = {vault / cfg["roles_folder"] / name for name in left}

    def new_name(m: re.Match[str]) -> str:
        if m[2] in left:
            return m[0]
        return m[1] + (roles.COMPANY if m[3] == OLD_RESEARCH else roles.APPLICATION)

    notes = (note for note in notes_with_links(vault, cfg) if theirs.isdisjoint(note.parents))
    return sum(relinked(note, partial(pattern.sub, new_name)) for note in notes)


def apply(cfg: Config) -> tuple[Path | None, int, int]:
    """Back up the Roles folder, then convert every older role folder. Returns (backup, roles converted, notes relinked).

    With nothing to convert it does nothing, and there is no backup.
    """
    todo = pending(cfg)
    if not todo:
        return None, 0, 0
    files.make_dir(BACKUPS)
    backup = BACKUPS / f"restructure-roles-{datetime.now():%Y-%m-%d-%H%M%S}"
    shutil.copytree(cfg["roles_dir"], backup / "Roles")
    relinked = relink(cfg)  # first: once no folder is left to convert, a later init would not come back for the links
    for folder in todo:
        convert(folder, cfg)
    return backup, len(todo), relinked
