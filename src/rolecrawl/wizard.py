"""Setup on pages: the questions of questions.py, one to a page of pages.py, each finished one above it (decision 0090).

A question here says when it is asked, which page takes its answer and how that answer reads once it is given. What it
means for the settings is in questions.py, for both ways of asking. Nothing is printed while the pages are open: what
one has to say goes in Setup.said, for when they are done.
"""

from __future__ import annotations

import copy
import os
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from . import ai, answers, choose_ai, colours, files, find_cv, heron, llm, places, questions, systems, ui
from .asking import BackError
from .pages import INDENT, DoubtError, FindLine, Line, Option, Page, Pick, Tick, indented
from .questions import Setup, Step
from .screen import Screen
from .typing_box import Paths, Words

TITLE, INTRO = "Set up rolecrawl", "Job hunting made simple"
ROOM = (heron.WIDE, heron.HIGH + 11)  # columns and rows for the heron, with the title and the first question under it
SEARCH = "Search for jobs"  # what Enter does on the last page
CVS = tuple(kind for kind in find_cv.KINDS if kind not in (".pages", ".gdoc"))  # what convert.read takes
PICK_ONE = "Select at least one."
ANOTHER = "another"  # a country that rolecrawl does not know


@dataclass(frozen=True)
class Question:
    """One question on a page of its own."""

    step: Step
    tag: str  # four letters at most, so that every question starts in the same column
    label: str
    page: Callable[[Question, Setup, Any], Page]  # the last is what was half answered when somebody left it, or None
    answer: Callable[[Setup], str]  # as it stays on the screen
    asked: Callable[[Setup], bool] = lambda _: True
    renews: bool = False  # whether another answer here makes half an answer to a later question worthless

    def called(self, s: Setup) -> str:
        return self.label.format(ai=choose_ai.title(choose_ai.chosen(s.have)))


def at_least_one(chosen: list[str], why: str) -> list[str]:
    if not chosen:
        raise ValueError(why)
    return chosen


# ---------- the CV, and who and where you are ----------


def cv_page(q: Question, s: Setup, was: Any) -> Page:
    def read(typed: str) -> None:
        questions.take_cv(s, questions.the_cv(s, typed))
        if not s.before and s.name_from != "you":
            questions.found_name(s)

    example = "CV.docx" if systems.in_image() else str(Path.home() / "Documents" / "CV.docx")
    start = was if was is not None else str(s.cv.path) if s.cv else ""
    wait = "Reading your CV..."
    return FindLine(
        q.tag,
        q.label,
        read,
        ends=Paths(CVS),
        start=start,
        example=example,
        wait=lambda a: wait if a else "",
        row="Find it for me",
        note=questions.MAY_ASK if systems.system() == "darwin" else "",
        looking="Looking for your CV...",
        find=found_files,
    )


def found_files() -> tuple[list[Option], str]:
    found = find_cv.find(questions.account_name())
    if not found.files:
        raise ValueError(find_cv.nothing(found))
    return [Option(str(path), f"{ui.shown(path)} in {ui.short(path.parent)}") for path in found.files], find_cv.missed(
        found
    )


def name_page(q: Question, s: Setup, was: Any) -> Page:
    def read(typed: str) -> None:
        questions.take_name(s, questions.a_name(typed))

    return Line(q.tag, q.label, read, start=was if was is not None else s.have.get("applicant_name", ""))


def country_page(q: Question, s: Setup, was: Any) -> Page:
    def read(chosen: str) -> None:
        if chosen == ANOTHER:
            raise ValueError(
                "rolecrawl has to know the country first. Select one from the list, or press Ctrl+C to add it."
            )
        if not chosen:
            raise ValueError("A country is needed to find jobs.")
        questions.take_country(s, chosen)

    start = was or s.have.get("country") or places.here()
    note = f"To add it to rolecrawl, see \u201cAdd a country\u201d in {files.page('customising.md')}."
    options = [
        *([] if start else [Option("", "Select a country")]),
        *(Option(name, name) for name in sorted(places.COUNTRIES)),
        Option(ANOTHER, "Another country", note=note),
    ]
    return Pick(q.tag, q.label, read, options=options, start=start)


# ---------- the jobs ----------


def titles_page(q: Question, s: Setup, was: Any) -> Page:
    found, known = questions.cv_titles(s), questions.known_titles()
    spelt = {title.casefold(): title for title in known}  # as most adverts spell it

    def named(typed: str, _before: Sequence[str]) -> list[str]:
        return [spelt.get(title.casefold(), title) for title in questions.titles(typed)]

    def read(chosen: list[str]) -> None:
        s.have["job_titles"] = at_least_one(chosen, "Add at least one job title.")

    start = was if was is not None else s.have.get("job_titles") or found[:1]
    return Tick(
        q.tag,
        q.label,
        read,
        options=[Option(title, title) for title in found],
        start=start,
        named=named,
        ends=Words(known, 3),
        example="Data Engineer",
        other="Other:" if found else "Job title:",
        another="" if found else "Another job title:",
    )


def ways_page(q: Question, s: Setup, was: Any) -> Page:
    def read(chosen: list[str]) -> None:
        s.have["work_setup"] = at_least_one(chosen, PICK_ONE)

    start = was if was is not None else s.have.get("work_setup") or ["remote"]
    return Tick(q.tag, q.label, read, options=rows(questions.WAYS_ROWS), start=start)


def rows(of: dict[Any, str]) -> list[Option]:
    return [Option(str(value), label) for value, label in of.items()]


def asks_towns(s: Setup) -> bool:
    if not questions.in_an_office(s):
        return False
    known = questions.known_towns(s)
    if known.one_city:
        questions.take_the_city(s)
    return not known.one_city


def towns_page(q: Question, s: Setup, was: Any) -> Page:
    known, of_cv = questions.known_towns(s), questions.likely_town(s)

    def named(typed: str, before: Sequence[str]) -> list[str]:
        names = answers.towns(typed, known)
        new = [name for name in dict.fromkeys(names) if name not in before]  # the others were looked at then
        no_towns = questions.no_towns(s, new)
        if doubts := {name: why for name in new if (why := no_towns.get(name) or answers.reach([name]))}:
            raise DoubtError(questions.to_keep(doubts, "press {key} again"), names)
        return names

    def read(chosen: list[str]) -> None:
        questions.take_towns(s, at_least_one(chosen, "Add at least one town."))

    offered = [known.name(of_cv) or of_cv] if of_cv else []
    start = was if was is not None else s.have.get("commutable") or offered
    example = next((name for name in known.names if name not in {*start, *offered}), "")
    return Tick(
        q.tag,
        q.label,
        read,
        options=[Option(name, name) for name in offered],
        start=start,
        named=named,
        joins=known.joins,
        as_one=True,
        ends=Words(known.names, 2),
        example=example,
        other="Town:",
        another="Another town:",
    )


def distance_page(q: Question, s: Setup, was: Any) -> Page:
    def read(chosen: str) -> None:
        s.have["commute_distance"] = answers.setting("commute_distance", chosen) if chosen else ""

    adds = questions.distances(s)
    start = was if was in adds else questions.distance_now(s, list(adds))
    options = [Option(name, name, note=what) if name else Option("", what) for name, what in adds.items()]
    return Pick(q.tag, q.label, read, options=options, start=start)


def asks_distance(s: Setup) -> bool:
    asked = questions.in_an_office(s) and bool(questions.distances(s))
    if not asked:
        questions.no_distance(s)
    return asked


def asks_days(s: Setup) -> bool:
    if not questions.limits_days(s):
        questions.no_days(s)
    return questions.limits_days(s)


def days_page(q: Question, s: Setup, was: Any) -> Page:
    def read(chosen: str) -> None:
        s.have["office_days_max"] = int(chosen)

    start = was or str(s.have.get("office_days_max", 5))
    return Pick(q.tag, q.label, read, options=rows(questions.DAYS_ROWS), start=start)


def contracts_page(q: Question, s: Setup, was: Any) -> Page:
    def read(chosen: list[str]) -> None:
        questions.take_contracts(s, at_least_one(chosen, PICK_ONE))

    start = was if was is not None else questions.contracts(s)
    return Tick(q.tag, q.label, read, options=rows(questions.CONTRACT_ROWS), start=start)


def hours_page(q: Question, s: Setup, was: Any) -> Page:
    start = was or questions.hours(s)
    return Pick(q.tag, q.label, partial(questions.take_hours, s), options=rows(questions.HOURS_ROWS), start=start)


# ---------- the AI ----------

GROUPS = ("Use your plan", "Use an API key", "On this computer")


def group(row: ai.Provider) -> str:
    return GROUPS[0 if row.program_name else 2 if row.own_server else 1]


def ai_page(q: Question, s: Setup, was: Any) -> Page:
    now = ai.named(s.have)[1] if s.have.get("ai_provider") or s.have.get("claude_backend") else ""
    usable = choose_ai.usable(now)
    notes = choose_ai.NOTES
    options = [
        Option(row.name, choose_ai.label(row), group(row), notes.get(choose_ai.title(row), ""), warns=True)
        for row, _ in usable
    ]
    start = was or now or next((row.name for row, how in usable if how == "ready"), "")
    take = partial(take_ai, s, now, choose_ai.of_the_ai(s.have))
    why = choose_ai.tried.get(start)
    hint = choose_ai.result(ai.PROVIDERS[start], why) if why else ""
    return Pick(q.tag, q.label, take, hint=hint, options=options, start=start, wait=ai_wait)


def ai_wait(name: str) -> str:
    """What is said while an AI is tried at once, or "" for one whose key or model is asked for first."""
    row = ai.PROVIDERS[name]
    asked_later = needs_a_key(row) or (row.own_server and not row.pick)
    return "" if asked_later else choose_ai.trying(row)


def needs_a_key(row: ai.Provider) -> bool:
    return choose_ai.needs_key(row) and not choose_ai.has_key(row)


def take_ai(s: Setup, now: str, held: dict[str, Any], name: str) -> None:
    """The AI that was picked, once it can work or the next page asks for what it lacks.

    `now` did the work when the page opened, with the settings in `held`. Any other pick starts from config.toml, so
    that your own model and address are there again after a look at another AI.
    """
    row = ai.PROVIDERS[name]
    held = held if name == now else choose_ai.of_the_ai(s.before)
    same = bool(held.get("ai_provider") or held.get("claude_backend")) and ai.named(held)[1] == name
    for setting in choose_ai.of_the_ai(s.have):
        del s.have[setting]
    s.have |= held
    s.of_ai = choose_ai.use(s.have, row)
    if row.own_server:
        s.have["ai_url"] = (held.get("ai_url") if same else "") or choose_ai.server_url(row)
        if not same:
            s.have["review_model"] = ""
    if row.program_name:
        lacks, _ = choose_ai.not_ready(row)
        if lacks:
            raise ValueError(f"{lacks}. {choose_ai.how_to_sign_in(row)}")
    if not needs_a_key(row) and not asks_model(s):
        try_it(s, row)


def try_it(s: Setup, row: ai.Provider, given: str = "") -> None:
    """Ask it one short question. A key it refuses is asked for. Any other fault can pass, so the same answer again is taken."""
    why = choose_ai.try_out(s.whole())
    if why and why.fault in choose_ai.REFUSED and row.keys and not row.program_name:
        for name in row.keys:
            os.environ.pop(name, None)
        s.key_for = row.name
        if given:
            raise ValueError(f"{choose_ai.title(row)} refused that key. Copy the whole of it, or make another.")
        return  # the next page asks for one
    if why and s.doubted != (row.name, given):
        s.doubted = (row.name, given)
        raise ValueError(ai.with_more(choose_ai.result(row, why), "To go on with it, press Enter again."))
    s.of_ai.append(choose_ai.result(row, why))
    if not why and row.billed and not s.have.get("monthly_budget"):
        s.of_ai.append("To stop the AI at an amount each month, set monthly_budget in config.toml.")


def asks_model(s: Setup) -> bool:
    """Whether the AI is a server of your own, which can hold any model."""
    row = choose_ai.chosen(s.have)
    return row.own_server and not row.pick


def model_page(q: Question, s: Setup, was: Any) -> Page:
    row = choose_ai.chosen(s.have)

    def read(typed: str) -> None:
        if not answers.optional(typed):
            raise ValueError(f"A model is needed to use {choose_ai.title(row)}.")
        s.have["review_model"] = answers.setting("review_model", typed)
        try_it(s, row)

    start = was if was is not None else s.have.get("review_model") or ""
    return Line(q.tag, q.label, read, start=start, wait=lambda typed: choose_ai.trying(row) if typed else "")


def asks_key(s: Setup) -> bool:
    row = choose_ai.chosen(s.have)
    return s.key_for == row.name or needs_a_key(row)


def key_page(q: Question, s: Setup, was: Any) -> Page:  # noqa: ARG001, half a key is never kept
    row = choose_ai.chosen(s.have)
    name = choose_ai.title(row)

    def read(typed: str) -> None:
        key = typed.strip("'\" ")
        if not key and choose_ai.has_key(row):  # given before, and Esc has returned to it
            return
        if not key:
            raise ValueError(f"A key is needed to use {name}.")
        if not choose_ai.could_be_a_key(key):
            raise ValueError("That is no key: it has a space or another sign that none has.")
        os.environ[row.keys[0]] = key
        s.key_for = row.name
        try_it(s, row, key)
        if why := choose_ai.save_key(row, key):
            s.of_ai.append(f"{why}. Put {row.keys[0]}=<key> there.")

    hint = f"Get one at {row.key_page.removeprefix('https://')}." if row.key_page else ""
    return Line(
        q.tag, q.called(s), read, hint=hint, secret=True, wait=lambda typed: choose_ai.trying(row) if typed else ""
    )


# ---------- where it all goes ----------


def folder_page(q: Question, s: Setup, was: Any) -> Page:
    def read(chosen: str) -> None:
        if not chosen:
            raise ValueError("A folder is needed.")
        s.have["vault"] = questions.take_folder(s, chosen)

    now = was or s.have.get("vault", "")
    options = [Option(path, called) for path, called in questions.folders()]
    if not systems.in_image():
        new = options.pop()
        options.append(Option(new.value, new.label, note="Obsidian can open it as a vault at any time."))
    return Pick(q.tag, q.label, read, options=options, start=now, other="Another folder:", ends=Paths())


# ---------- what is asked only of someone who is set up ----------


def words_page(setting: str, read: Callable[[str], Any], q: Question, s: Setup, was: Any) -> Page:
    """A box for a setting in words. A list is typed with commas."""
    now = s.have.get(setting) or (questions.field_of(s.have["job_titles"]) if setting == "field" else "")
    shown = ", ".join(map(answers.quoted, now)) if isinstance(now, list) else now

    def take(typed: str) -> None:
        if typed != shown:  # read afresh, an entry with a comma in it would come back as two
            s.have[setting] = read(typed)

    return Line(q.tag, q.label, take, start=was if was is not None else shown)


def listed(names: Iterable[str]) -> str:
    """Several names on a line, apart from one another also where one has a comma: "Portland, OR; Salem, OR"."""
    several = list(names)
    return ("; " if any("," in name for name in several) else ", ").join(several)


def labels(of: dict[Any, str], chosen: Sequence[Any]) -> str:
    return ", ".join(label for value, label in of.items() if value in chosen)


QUESTIONS = (
    Question(
        questions.CV_STEP, "cv", questions.WHERE_CV, cv_page, lambda s: str(s.cv.path) if s.cv else "", renews=True
    ),
    Question(
        questions.CV_STEP,
        "name",
        questions.YOUR_NAME,
        name_page,
        lambda s: s.have.get("applicant_name", ""),
        asked=lambda s: not s.before and (s.name_from == "you" or not s.have.get("applicant_name")),
    ),
    Question(questions.NAME, "name", questions.YOUR_NAME, name_page, lambda s: s.have.get("applicant_name", "")),
    Question(questions.COUNTRY, "home", questions.HOME, country_page, lambda s: s.have.get("country", ""), renews=True),
    Question(questions.TITLES, "jobs", questions.JOBS, titles_page, lambda s: listed(s.have.get("job_titles") or [])),
    Question(
        questions.FIELD, "you", questions.YOUR_FIELD, partial(words_page, "field", answers.needed), questions.FIELD.line
    ),
    Question(
        questions.WAYS,
        "work",
        questions.WORK,
        ways_page,
        lambda s: labels(questions.WAYS_ROWS, s.have.get("work_setup") or []),
    ),
    Question(
        questions.WAYS,
        "town",
        questions.TOWNS,
        towns_page,
        lambda s: listed(s.have.get("commutable") or []),
        asked=asks_towns,
    ),
    Question(
        questions.WAYS,
        "area",
        questions.FAR,
        distance_page,
        lambda s: s.have.get("commute_distance") or questions.ONLY_THESE,
        asks_distance,
    ),
    Question(
        questions.WAYS,
        "days",
        questions.DAYS,
        days_page,
        lambda s: questions.DAYS_ROWS.get(s.have.get("office_days_max", 5), ""),
        asks_days,
    ),
    Question(
        questions.CONTRACT,
        "type",
        questions.CONTRACTS,
        contracts_page,
        lambda s: labels(questions.CONTRACT_ROWS, questions.contracts(s)),
    ),
    Question(
        questions.TIME, "time", questions.HOURS, hours_page, lambda s: questions.HOURS_ROWS.get(questions.hours(s), "")
    ),
    Question(questions.AI, "ai", choose_ai.WHICH, ai_page, lambda s: choose_ai.title(choose_ai.chosen(s.have))),
    Question(
        questions.AI, "ai", choose_ai.MODEL, model_page, lambda s: str(s.have.get("review_model") or ""), asks_model
    ),
    Question(questions.AI, "key", "Paste your {ai} key", key_page, lambda _: "*" * 12, asks_key),
    Question(questions.NOTES, "save", questions.SAVE, folder_page, lambda s: str(answers.on_disk(s.have["vault"]))),
    Question(
        questions.SEARCHES,
        "find",
        questions.SITES,
        partial(words_page, "search_terms", answers.searches),
        questions.SEARCHES.line,
    ),
)


# ---------- going through them ----------


def of_steps(steps: Iterable[Step]) -> list[Question]:
    return [q for step in steps for q in QUESTIONS if q.step.label == step.label]


def go_through(screen: Screen, s: Setup, asks: list[Question], last: str = "", back: bool = False) -> list[list[str]]:
    """Ask each of these on a page, from the first step that has no answer yet. The lines that each left on the screen.

    `last` is what Enter does on the last page. With `back`, Esc on the first one is a BackError for the caller.
    """
    steps = list(dict.fromkeys(q.step.label for q in asks))
    left: list[tuple[int, list[str]]] = []  # each question that is done, and its lines
    half: dict[int, Any] = {}  # what was half answered on a page that they went back from
    n, going_on = 0, True
    while n < len(asks):
        q = asks[n]
        if not q.asked(s):
            n += 1
            continue
        if going_on and q.step.label in s.answered:  # in a setup that was stopped
            left.append((n, finished(screen, s, q)))
            n += 1
            continue
        going_on = False
        s.answered = [label for label in s.answered if label != q.step.label]
        page = q.page(q, s, half.pop(n, None))
        page.step = numbered(steps, q, [asks[done] for done, _ in left])
        page.enter = last if last and n == len(asks) - 1 else page.enter
        page.back = back or bool(left)
        before = (s.cv, s.have.get("country"))
        try:
            page.ask(screen)
        except BackError as at:
            half[n] = at.args[0]
            if not left:
                raise
            n, lines = left.pop()
            screen.take_back(lines)
            continue
        if q.renews and before != (s.cv, s.have.get("country")):
            half.clear()
        left.append((n, finished(screen, s, q)))
        if not any(later.step.label == q.step.label and later.asked(s) for later in asks[n + 1 :]):
            s.answered = [*s.answered, q.step.label]
        s.keep()  # at once: when the terminal is closed, setup ends with no time to do it
        n += 1
    return [lines for _, lines in left]


def numbered(steps: list[str], q: Question, done: list[Question]) -> str:
    """Such as "Step 4 of 8". A question that hangs on another is a step within it, so that the total never changes."""
    if len(steps) == 1:
        return ""
    within = sum(other.step.label == q.step.label for other in done)
    return f"Step {steps.index(q.step.label) + 1}{' abcdef'[within].strip()} of {len(steps)}"


def finished(screen: Screen, s: Setup, q: Question) -> list[str]:
    """Leave the question on the screen with its answer."""
    lines = Page(q.tag, q.called(s)).finished(screen, q.answer(s))
    screen.leave(lines)
    return lines


def first(s: Setup) -> None:
    """The questions of a first setup. Every answer stays on the screen, so there is no page to check them on."""
    begins = not s.go_on() and s.cv is None  # from its first question: nothing was answered, or given with --from
    with Screen() as screen:
        to_try, alone = questions.ai_to_try(s)
        works = bool(to_try) and try_first(screen, s, to_try)
        steps = questions.steps_of(s, works=alone and works)
        # All answered, as in setup line by line that was stopped at its check: Enter still has to say "Search for jobs".
        s.answered = [label for label in s.answered if label != steps[-1].label]
        title = [f" {screen.look.paint(f' {TITLE} ', colours.HERE)}", f" {INTRO}"]
        screen.begin(title, heron.film(screen.look) if begins else [], ROOM)
        go_through(screen, s, of_steps(steps), SEARCH)
    s.have.setdefault("ai_provider", "claude-code")
    for title in s.have["job_titles"]:
        if found_too := questions.BROAD.get(title.casefold()):
            s.said.append(f"{title} alone also finds {found_too}.")


def try_first(screen: Screen, s: Setup, to_try: dict[str, Any]) -> bool:
    """Whether the AI in these settings works. If not, the page on the AI is asked and shows why, so its Enter goes on."""
    row = choose_ai.chosen(to_try)
    screen.draw([screen.look.paint(line, colours.GREY) for line in indented(choose_ai.trying(row), screen)])
    with screen.working():
        why = questions.try_first(s, to_try)
    if why:
        s.doubted = (row.name, "")
    else:
        s.of_ai.append(choose_ai.result(row, why))
    return why is None


def fill_gaps(s: Setup) -> None:
    """Ask for what an older config.toml lacks and nothing can stand in for."""
    if lacking := questions.gaps(s):
        ui.say("Your settings lack an answer that only you can give.")
        ui.say()
        with Screen() as screen:
            go_through(screen, s, of_steps(lacking))


def again(s: Setup) -> None:
    """Your answers as a list, for someone who is set up already, until nothing more is to be changed."""
    at, config = "", ui.short(files.config_path())
    done = "Every other setting is in {}."
    with Screen() as screen:
        while True:
            changed = s.have != s.before or s.cv is not None
            first_row = Option("", "Save the changes" if changed else "Change nothing", note=done.format(config))
            lines = [(step.label, f"{step.label}: {step.line(s) or 'nothing yet'}") for step in questions.PAGE]
            room = screen.width - INDENT - 2
            options = [first_row, *(Option(k, line, note=line if len(line) > room else "") for k, line in lines)]
            page = Pick("edit", "Select an answer to change", options=options, start=at, back=False)
            at = page.ask(screen)
            if not at:
                screen.leave(page.finished(screen, first_row.label))
                return
            change(screen, s, next(step for step in questions.PAGE if step.label == at))


def change(screen: Screen, s: Setup, step: Step) -> None:
    """Ask one step again, in the place of the list. Esc on its first page leaves its answer as it was."""
    was = copy.deepcopy(s.have), s.cv, s.name_from, list(s.said), list(s.of_ai)
    s.answered = [label for label in s.answered if label != step.label]
    try:
        for lines in reversed(go_through(screen, s, of_steps([step]), back=True)):
            screen.take_back(lines)
    except BackError:
        s.have, s.cv, s.name_from, s.said, s.of_ai = was
        s.keep()


def say_what_is_left(s: Setup) -> None:
    """What the pages could not say while they were open, each once. The settings are written by then."""
    for text in dict.fromkeys([*s.said, *s.of_ai]):
        ui.say(llm.once_set_up(text))
