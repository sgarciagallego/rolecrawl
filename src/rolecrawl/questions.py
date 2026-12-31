"""What ./rolecrawl init asks, in eight steps (decision 0090), and how each is asked line by line.

Each step is a Step: what it asks, and how its line on the page to check reads. wizard.py asks the same on pages, where
the terminal can show them. asking.py says how one is asked here, answers.py reads the answers, and init.py writes them
to config.toml. The questions that wait until they matter are in parts.py, and the settings that nothing asks for are in
BY_HAND, each described in docs/configuration.md.
"""

from __future__ import annotations

import contextlib
import copy
import json
import os
import re
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

from . import (
    answers,
    asking,
    choose_ai,
    convert,
    cv,
    demo,
    draft,
    files,
    find_cv,
    llm,
    names,
    places,
    saved_files,
    settings,
    systems,
    towns,
    ui,
)
from .verify_claims import TOOLS, tool_re

COMMAS = "Separate several with commas."
EXAMPLE_NAME = "Alex Example"  # the made-up person --defaults writes settings for
STOPPED_FILE = "init_answers.json"
CONVERTING = "Converting your CV, which can take up to a minute."
CV_FILE = "cv.json"  # where your CV is, in the state folder: its path, and never its text
FIND = "find"
MAY_ASK = "macOS may first ask whether your terminal may read each folder."
# What only you can say, and no question asks for: each has a good default, or waits until you draft a letter.
BY_HAND = (
    *("home", "elevator_pitch", "personal_values", "personal_interests", "right_to_work", "doc_bans", "locale"),
    *("writing_guides", "tracker_folder", "evidence_file", "master_cv", "documents_dir", "run_days", "run_times"),
    *("max_calls_per_day", "keep_logs_days"),
)


# What each question says, the same in both ways of asking.
WHERE_CV = "Where is your CV?"
YOUR_NAME = "What is your full name?"
HOME = "Which country do you live in?"
JOBS = "Which job titles do you want?"
WORK = "How do you want to work?"
TOWNS = "Add the towns to search"
FAR = "How far would you commute?"
DAYS = "At most, how many office days a week?"
CONTRACTS = "What contract types would you accept?"
HOURS = "Do you want full-time or part-time work?"
SAVE = "Where should rolecrawl save your jobs and documents?"
YOUR_FIELD = "What is your field?"
SITES = "What should job sites search for?"


GOING_ON = "Going on from the setup you stopped. Any answer you gave can be changed at the end."
SENT_DAYS = 365  # keep_sent_days in a new config.toml, and what an older one is offered (decision 0089)


IN_MILES = ("United Kingdom", "United States")  # where distances are in miles
MILES = ("5 miles", "10 miles", "15 miles", "25 miles", "50 miles")
ONLY_THESE = "Only in these towns"
KILOMETRES = ("10 km", "20 km", "30 km", "50 km", "100 km")


class Given(NamedTuple):
    """The CV you gave: where it is, and its lines."""

    path: Path
    lines: list[str]


@dataclass
class Setup:
    """A setup that is going on: the settings as they will be written, and the CV once one is given.

    Its answers are saved in STOPPED_FILE after each question, so one that ends halfway, however it ends, goes on where
    it was the next time. config.toml is not written until the page to check is accepted: a file with half the
    settings would be taken for a finished one.
    """

    have: dict[str, Any]
    before: dict[str, Any] = field(default_factory=dict)  # what config.toml holds: nothing in a first setup
    part: str = ""  # the part --only names, or "" for the setup itself
    how_to_install: Callable[[str], str] = str  # systems.hint, for the one program a question may need
    cv: Given | None = None
    name_from: str = ""  # what your name rests on, when you did not type it
    said: list[str] = field(default_factory=list)  # what a page could not say, for when the pages are done
    of_ai: list[str] = field(default_factory=list)  # the same about the AI, until another one is picked
    options: str = ""  # those of init to give again when it goes on, such as " --plain"
    checking: bool = False  # the page to check is on the screen, and a line of it is being changed
    answered: list[str] = field(default_factory=list)  # the steps that need no asking again
    key_for: str = ""  # the AI whose key was given on a page, or is needed there
    doubted: tuple[str, str] = ("", "")  # the AI that did not answer, and its key or model. The same again is taken

    @property
    def country(self) -> dict[str, Any]:
        return country_of(self.have)

    @property
    def kind(self) -> str:
        """What this setup is, as answers to one are of no use to another."""
        return self.part or ("again" if self.before else "first")

    def keep(self) -> str:
        """Save the answers so far, readable only by you. Why that failed, or "": it never stops a question."""
        now = {
            "part": self.kind,
            "answered": self.answered,
            "settings": {k: v for k, v in self.have.items() if self.before.get(k) != v},
            "cv": str(self.cv.path) if self.cv else "",
            "name_from": self.name_from,
        }
        try:
            # STOPPED_FILE, as a literal for the test of shared files
            saved_files.save_state("init_answers.json", now, private=True)
        except OSError as e:
            return e.strerror or names.NO_REASON
        return ""

    def whole(self) -> dict[str, Any]:
        """The settings so far as a whole config.toml, to try an AI with before there is one."""
        return self.have if self.before else new(self.have)

    def go_on(self) -> bool:
        """Take up the answers of a setup that was stopped, when there is one of the same part and it can be read."""
        try:
            kept = saved_files.load_state(STOPPED_FILE, {})
            if kept["part"] != self.kind or not (kept["settings"] or kept["cv"]):
                return False
            have = {k: answers.setting(k, v) for k, v in kept["settings"].items()}
            answered, name_from, source = list(kept["answered"]), str(kept["name_from"]), str(kept["cv"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return False  # damaged, or from an older version
        self.have |= have
        self.answered, self.name_from = answered, name_from
        if source and not self.cv:
            try:
                self.cv = the_cv(self, source)
            except ValueError:  # it has gone since, so it is asked for again
                self.answered = [label for label in answered if label != CV_STEP.label]
        cv_is_enough(self)
        return True

    def say_going_on(self) -> None:
        if self.go_on():
            ui.hint(GOING_ON)

    @contextlib.contextmanager
    def keeping(self) -> Iterator[None]:
        """Say that the answers are kept when the setup ends before they are written."""
        try:
            yield
        except BaseException:  # Ctrl+C, a folder that cannot be written to, or a fault in setup itself
            with contextlib.suppress(OSError):  # Ctrl+C stops a program that reads this too, and the answers are kept
                print(file=sys.stderr)
            if self.have == self.before and not self.cv:
                ui.say("Nothing was changed.")
            elif why := self.keep():  # once more: a disk that was full at an answer may have room now
                ui.warn(f"Your answers could not be kept ({why}), and nothing was changed")
            else:
                again = f"{files.program()} init{f' --only {self.part}' if self.part else ''}{self.options}"
                ui.say(f"Setup cancelled. To continue where you stopped, run {again}.")
            raise


def forget() -> None:
    """Take the saved answers away, once config.toml holds them."""
    with contextlib.suppress(OSError):  # the settings are written, so a file left here does no harm
        saved_files.saved(STOPPED_FILE).unlink(missing_ok=True)


def country_of(have: dict[str, Any]) -> dict[str, Any]:
    """What places.py knows about the country in these settings, or about the default one."""
    name = have["country"] if have.get("country") in places.COUNTRIES else "United Kingdom"
    entry = {"locale": "en-GB", "currency": "", **places.COUNTRIES[name]}
    return entry if have.get("currency") else entry | {"currency": places.own_line(name, "currency")}


class Step(NamedTuple):
    """One question, with those that hang on its answer, and its line on the page to check."""

    label: str
    asks: tuple[Callable[[Setup], None], ...]
    line: Callable[[Setup], str]
    lacks: Callable[[Setup], bool] = lambda _: False  # whether an older config.toml has to be asked for it

    def ask(self, s: Setup, first: int = 0) -> None:
        """Ask its questions from this one on."""

        def one(ask: Callable[[Setup], None]) -> None:
            ask(s)
            s.keep()  # at once: when the terminal is closed, setup ends with no time to do it

        asking.in_turn([partial(one, ask) for ask in self.asks], first)
        s.answered = [*dict.fromkeys([*s.answered, self.label])]
        s.keep()


# ---------- the questions of a first setup ----------


def the_cv(s: Setup, answer: str, converting: Callable[[], None] = lambda: None) -> Given:
    """The CV at this path. Nothing is rated without one, so setup needs it."""
    if not answers.optional(answer):
        raise ValueError("A CV is needed to rate jobs.")
    path = answers.on_disk(answers.path(cv.place(answer)))
    try:
        return Given(path, convert.read(path, converting))
    except cv.NoPopplerError:
        raise ValueError(
            f"Reading a PDF needs poppler: {s.how_to_install('poppler')}. Or give the Word file."
        ) from None
    except OSError as e:
        raise ValueError(f"{ui.short(path)} cannot be read: {e.strerror}.") from None


def take_cv(s: Setup, given: Given) -> None:
    """Take this CV, and leave out what only the CV before it said."""
    titles, town = cv_titles(s), cv_town(s)
    s.cv = given
    if s.before:
        return
    if kept := [t for t in s.have.get("job_titles") or [] if t not in titles or t in cv_titles(s)]:
        s.have["job_titles"] = kept
    else:
        s.have.pop("job_titles", None)
    if town and s.have.get("commutable") == [town] and town != cv_town(s):
        del s.have["commutable"]
        s.have.pop("home", None)


def ask_cv(s: Setup) -> None:
    here, give = "on this computer", "You can drag the file onto this window."
    if systems.in_image():
        here, give = "on this server", "Put it in the profile folder beside compose.yaml, then type its name here."
    asking.explain(f"rolecrawl reads it {here}. {give}", f"Or type {FIND}, and rolecrawl looks for it.")
    now = ui.short(s.cv.path) if s.cv else ""

    def read(typed: str) -> Given | None:
        """The CV at this path, or None to look for it."""
        if typed.casefold() == FIND:
            return None
        return the_cv(s, typed, partial(ui.say, CONVERTING))

    while not (given := asking.ask(WHERE_CV, now, read, told=lambda *_: "")):
        with contextlib.suppress(asking.BackError):  # "back" at the list returns to this question
            if given := pick_cv(s):
                break
    take_cv(s, given)
    text = "\n".join(given.lines)
    known = sum(bool(tool_re(tool).search(text)) for tool in TOOLS)
    tools = f", with {ui.counted(known, 'tool')} that rolecrawl knows" if known else ""
    ui.say(f"Read {cv.words(given.lines):,} words in {ui.shown(given.path)}{tools}.")


def pick_cv(s: Setup) -> Given | None:
    """The CV picked from those that a search lists, or None when it lists none."""
    if systems.system() == "darwin":
        ui.say(MAY_ASK)
    ui.say("Looking for your CV...")
    found = find_cv.find(account_name())
    if not found.files:
        ui.warn(find_cv.nothing(found))
        return None
    if said := find_cv.missed(found):
        ui.warn(said)
    asking.explain("These may be it, the likeliest first.", rows=tuple(ui.short(path) for path in found.files))

    def read(typed: str) -> Given:
        if not typed.isdecimal() or not 0 < int(typed) <= len(found.files):
            raise ValueError(f"Type a number from 1 to {len(found.files)}, or back.")
        return the_cv(s, str(found.files[int(typed) - 1]), partial(ui.say, CONVERTING))

    return asking.ask("Which file is your CV?", "", read, told=lambda *_: "")


def cv_is_enough(s: Setup) -> None:
    """Take the CV as answered in a first setup: with --from, or before setup was stopped. The name goes with it."""
    s.answered = [label for label in s.answered if label != CV_STEP.label or s.before]
    if s.cv and not s.before and (s.name_from == "you" or found_name(s)):
        s.answered = [CV_STEP.label, *s.answered]


def find_name(s: Setup) -> None:
    """Your name in a first setup, from the CV or from your account on this computer. It is asked when neither has one."""
    if s.before:
        return
    if s.name_from == "you":  # typed before, and "back" has returned to it
        if not s.checking:
            ask_name(s)
        return
    if not found_name(s):
        ask_name(s)


def found_name(s: Setup) -> bool:
    """Whether the CV or your account on this computer has your name, which is then taken."""
    found = {"your CV": cv.name(s.cv.lines) if s.cv else "", "your account on this computer": account_name()}
    s.name_from = next((where for where, name in found.items() if name), "")
    if s.name_from:
        s.have["applicant_name"] = found[s.name_from]
    return bool(s.name_from)


def a_name(typed: str) -> str:
    if not answers.optional(typed):
        raise ValueError("A name is needed for the CV and cover letters.")
    return str(answers.needed(typed))


def take_name(s: Setup, name: str) -> None:
    s.have["applicant_name"], s.name_from = name, "you"


def ask_name(s: Setup) -> None:
    take_name(s, asking.ask(YOUR_NAME, s.have.get("applicant_name", ""), a_name))


def account_name() -> str:
    """The full name on your account on this computer, or "" when it holds none, as a server's or a container's does."""
    if sys.platform == "win32":
        return ""
    import pwd

    try:
        name = pwd.getpwuid(os.getuid()).pw_gecos.split(",")[0].strip()
    except KeyError:
        return ""
    words = name.lower().split()
    return name if os.getuid() and len(words) > 1 and words[-1] not in ("user", "account", "administrator") else ""


def cv_line(s: Setup) -> str:
    """The CV that setup was given. Without one, the files of an earlier setup that stand in for it."""
    known = s.cv.path if s.cv else remembered_cv() if s.before else None
    if known or not s.before:
        return known.name if known else "none yet"
    # Only these two are read: an answer that settings.load would refuse must not end the page where it is corrected.
    evidence, master = (Path(settings.expand(s.have.get(k) or "")) for k in ("evidence_file", "master_cv"))
    rated = has(evidence, lambda: not cv.untouched(evidence))
    if master_filled_in(master):
        return f"{ui.shown(master)}, your master CV" + ("" if rated else f". {ui.shown(evidence)} is not filled in yet")
    return f"none needed, as {ui.shown(evidence)} is filled in" if rated else "none yet"


def master_filled_in(master: Path) -> bool:
    """Whether a master CV is there, and is neither empty nor still the template."""
    page = partial(files.read_text, master, errors="replace")
    return has(master, lambda: bool(page().strip()) and draft.UNFILLED not in page())


def has(path: Path, filled_in: Callable[[], bool]) -> bool:
    """Whether a file of yours is there and filled in. One that cannot be read is named later, where it is needed."""
    try:
        return path.is_file() and filled_in()
    except OSError:
        return False


def name_line(s: Setup) -> str:
    return str(s.have.get("applicant_name", "")) + (f", from {s.name_from}" if s.name_from not in ("", "you") else "")


def ask_country(s: Setup) -> None:
    now = s.have.get("country", "")
    guess = now or places.here()
    clock = " The guess comes from this computer's time zone." if guess and not now else ""
    take_country(s, asking.ask(HOME, guess, answers.country, hint=f"One of: {', '.join(places.COUNTRIES)}.{clock}"))


def take_country(s: Setup, name: str) -> None:
    """The country you live in. In a first setup, towns of another one go with it."""
    if not s.before and s.have.get("country") not in (None, name):
        for of_there in ("commutable", "home", "commute_distance"):
            s.have.pop(of_there, None)
    s.have["country"] = name


def country_line(s: Setup) -> str:
    return f"{s.have.get('country') or 'United Kingdom'}. Pay in {s.have.get('currency') or s.country['currency']}"


WAYS_ROWS = {"remote": "Remote", "hybrid": "Hybrid", "on-site": "On-site"}
WORK_SETUPS = tuple(WAYS_ROWS)
OFFICE = {"hybrid", "on-site"}  # the ones that need a place you could get to
CONTRACT_ROWS = {  # the hours are a question of their own, and part-time was among these before it was
    "permanent": "Permanent",
    "fixed-term": "Fixed-term",
    "contract": "Freelance or contractor",
    "internship": "Internship",
}
HOURS_ROWS = {"full-time": "Full-time", "part-time": "Part-time", "either": "Either"}
DAYS_ROWS = {5: "No limit", 4: "4 days", 3: "3 days", 2: "2 days", 1: "1 day"}
SEVERAL = "Type one or more numbers, such as 1, 2."


def numbers(chosen: list[str], of: tuple[str, ...]) -> str:
    """What is chosen now, as the numbers of the list on the screen: "1, 2"."""
    return ", ".join(str(of.index(c) + 1) for c in chosen if c in of)


def ask_ways(s: Setup) -> None:
    asking.explain(rows=tuple(WAYS_ROWS.values()))
    s.have["work_setup"] = asking.ask(
        WORK,
        numbers(s.have.get("work_setup") or ["remote"], WORK_SETUPS),
        lambda a: answers.options(a, WORK_SETUPS),
        hint=SEVERAL,
    )


def in_an_office(s: Setup) -> bool:
    return bool(OFFICE & set(s.have.get("work_setup") or []))


def known_towns(s: Setup) -> towns.Known:
    """The towns of the country you live in."""
    return towns.Known(s.have.get("country") or "United Kingdom")


def take_towns(s: Setup, chosen: list[str]) -> None:
    """The towns you could get to. The first is where you live, until you write that yourself."""
    if not s.have.get("home") or [s.have["home"]] == (s.have.get("commutable") or [])[:1]:
        s.have["home"] = chosen[0]
    s.have["commutable"] = chosen


def take_the_city(s: Setup) -> None:
    """Where a country is one city, it is within reach. Places of yours across the border stay."""
    city, yours = known_towns(s).country, s.have.get("commutable") or []
    if city not in yours:
        take_towns(s, [city, *yours])


def no_town(s: Setup, typed: str) -> tuple[str, bool]:
    """Why this may be no town, or "", and whether it surely is none. A small village can be right, so it can be kept."""
    known = known_towns(s)
    if not known.map or known.name(typed) or places.area(typed)[0] or typed.startswith("re:"):
        return "", False
    if re.search(r"(?i)\d|\b(?:miles?|kms?|within|near|around|close|radius)\b", typed):
        return "Only the town goes here. The next question asks how far.", True
    nearest = f" The closest name is {found}." if (found := known.closest(typed)) else ""
    return f"\u201c{typed}\u201d is not on the map of {answers.the(known.country)}.{nearest}", False


def no_towns(s: Setup, names: Iterable[str]) -> dict[str, str]:
    """Those of these names that may be no town, each with why. A stop when one surely is none."""
    found = {}
    for name in names:
        why, surely = no_town(s, name)
        if surely:
            raise ValueError(why)
        if why:
            found[name] = why
    return found


def to_keep(doubts: dict[str, str], how: str) -> str:
    """Why these may be a slip, and how to keep them. Each is named, as one that is not would be kept unseen."""
    them = f"\u201c{next(iter(doubts))}\u201d" if len(doubts) == 1 else "them"
    return f"{' '.join(doubts.values())} To keep {them}, {how}."


def ask_towns(s: Setup) -> None:
    if not in_an_office(s):
        return
    known, doubted = known_towns(s), ""
    if known.one_city:
        take_the_city(s)
        return

    def read(typed: str) -> list[str]:
        nonlocal doubted
        chosen = list(dict.fromkeys(answers.towns(typed, known)))
        if (doubts := no_towns(s, chosen)) and typed != doubted:
            doubted = typed
            raise ValueError(to_keep(doubts, "type the same again"))
        return chosen

    shown, reader = asking.as_it_is(s.have.get("commutable") or [], read)
    take_towns(s, asking.ask(TOWNS, shown or likely_town(s), reader, hint=COMMAS))
    if wide := answers.reach(s.have["commutable"]):
        ui.say(wide)


def distances(s: Setup) -> dict[str, str]:
    """Each distance to pick from, and the towns that it adds: "Adds Bradford, Wakefield and 12 more."."""
    known = known_towns(s)
    names = MILES if known.country in IN_MILES else KILOMETRES
    around = None if known.one_city else towns.reach(s.have | {"commute_distance": names[-1]})
    if not around:
        return {}
    if (now := s.have.get("commute_distance")) and now not in names:  # one that was written by hand
        names = tuple(sorted((*names, now), key=towns.km))
    own = {town for _, town in around.towns.values()}
    # Someone who is set up already keeps what they have, until they pick a distance.
    out = {"": ONLY_THESE} if s.before and not s.before.get("commute_distance") else {}
    for name in names:
        least = towns.km(name)
        # The largest first, as the map has them. A part of a city is no town to anyone who looks for one.
        added = [town.name for town, (far, _) in around.towns.items() if far <= least and town not in own]
        added = list(dict.fromkeys(added))
        few, more = added[:3], len(added) - 3
        text = f"{', '.join(few)} and {more} more" if more > 0 else ui.joined(few)
        out[name] = f"Adds {text}." if added else "Adds no other town."
    return out


def ask_distance(s: Setup) -> None:
    """How far from those towns an office can be. Not asked where no map says what is around them."""
    adds = distances(s) if in_an_office(s) else {}
    if not adds:
        no_distance(s)
        return
    names, now = list(adds), distance_now(s, list(adds))
    asking.explain(rows=tuple(f"{name}: {what}" if name else what for name, what in adds.items()))

    def read(typed: str) -> str:
        text = answers.needed(typed).rstrip(".")
        if text.isdecimal() and 1 <= int(text) <= len(names):
            return names[int(text) - 1]
        if not towns.km(text):
            raise ValueError(f"Type a number from 1 to {len(names)}, or a distance such as {names[2]}.")
        chosen: str = answers.setting("commute_distance", text)
        return chosen

    s.have["commute_distance"] = asking.ask(FAR, str(names.index(now) + 1) if now in names else now, read)


def no_distance(s: Setup) -> None:
    """Leave the distance out of a first setup that does not ask for it. One you have written stays."""
    if not s.before:
        s.have.pop("commute_distance", None)


def distance_now(s: Setup, names: list[str]) -> str:
    """The distance to start at. 10 miles is where Reed starts, and 20 km is the nearest to it."""
    return str(s.have.get("commute_distance") or ("" if "" in names else names[1]))


def likely_town(s: Setup) -> str:
    """The town you live in, from the settings or the top of the CV."""
    home = s.have.get("home")
    return answers.nearby(home) if home else cv_town(s)


def cv_town(s: Setup) -> str:
    """The town at the top of the CV, or "". No whole country or region is offered."""
    towns = [place for place in s.country["places"] if not answers.reach([place])]
    return cv.town(s.cv.lines, towns) if s.cv else ""


def limits_days(s: Setup) -> bool:
    """Whether a limit of office days says anything: who would be on-site every day takes any number of them."""
    ways = s.have.get("work_setup") or []
    return "hybrid" in ways and "on-site" not in ways


def no_days(s: Setup) -> None:
    """Leave the limit of office days out of a first setup that does not ask for it."""
    if not s.before:
        s.have.pop("office_days_max", None)


def ask_office_days(s: Setup) -> None:
    if not limits_days(s):
        no_days(s)
        return
    now = s.have.get("office_days_max", 5)
    s.have["office_days_max"] = asking.ask(DAYS, str(now), answers.office_days, hint="From 1 to 5. 5 is no limit.")


def ways_line(s: Setup) -> str:
    ways = s.have.get("work_setup") or ["remote"]
    text = ", ".join(ways).capitalize()
    if in_an_office(s):
        near = f"within {far} of" if (far := s.have.get("commute_distance")) else "near"
        text += f", {near} {', '.join(s.have.get('commutable') or ['no place yet'])}"
    if limits_days(s) and (days := s.have.get("office_days_max", 5)) < 5:
        text += f". Up to {days} office {'day' if days == 1 else 'days'} a week"
    return text


def contracts(s: Setup) -> list[str]:
    """The contract types you accept, without the hours that were among them before `hours` had a setting."""
    return [kind for kind in s.have.get("employment_types") or ["permanent"] if kind != "part-time"]


def take_contracts(s: Setup, chosen: list[str]) -> None:
    """The contract types. `part-time` among the old ones meant full-time or part-time, which `hours` says now."""
    if "part-time" in (s.have.get("employment_types") or []) and not s.have.get("hours"):
        s.have["hours"] = "either"
    s.have["employment_types"] = chosen


def ask_contracts(s: Setup) -> None:
    of = tuple(CONTRACT_ROWS)

    def read(typed: str) -> list[str]:
        if "part-time" in settings.kinds_named(settings.plain(typed)):
            raise ValueError("The next question asks for the hours. Pick only the contract types, such as 1, 3.")
        return answers.options(typed, of)

    asking.explain(rows=tuple(CONTRACT_ROWS.values()))
    take_contracts(s, asking.ask(CONTRACTS, numbers(contracts(s), of), read, hint=SEVERAL))


def hours(s: Setup) -> str:
    """The hours you want, also from settings that said them among the kinds of employment."""
    older = "either" if "part-time" in (s.have.get("employment_types") or []) else "full-time"
    return s.have.get("hours") or (older if s.before else "")


def take_hours(s: Setup, chosen: str) -> None:
    s.have["hours"] = chosen
    s.have["employment_types"] = contracts(s) or ["permanent"]


def ask_hours(s: Setup) -> None:
    of = tuple(HOURS_ROWS)

    def read(typed: str) -> str:
        text = answers.needed(typed).rstrip(".").casefold().replace(" ", "-")
        if text.isdecimal() and 1 <= int(text) <= len(of):
            return of[int(text) - 1]
        if (text := {"both": "either", "any": "either"}.get(text, text)) not in of:
            raise ValueError(f"Type a number from 1 to {len(of)}.")
        return text

    asking.explain(rows=tuple(HOURS_ROWS.values()))
    take_hours(s, asking.ask(HOURS, str(of.index(hours(s) or "full-time") + 1), read))


# A word that by itself finds other jobs too, and two that it finds.
BROAD = {
    "administrator": "Database Administrator and School Administrator",
    "analyst": "Credit Analyst and Policy Analyst",
    "architect": "Landscape Architect and Solutions Architect",
    "assistant": "Shop Assistant and Legal Assistant",
    "consultant": "Sales Consultant and Tax Consultant",
    "coordinator": "Events Coordinator and Transport Coordinator",
    "designer": "Interior Designer and Fashion Designer",
    "engineer": "Civil Engineer and Sales Engineer",
    "manager": "Shop Manager and Account Manager",
    "specialist": "Payroll Specialist and Marketing Specialist",
    "technician": "Dental Technician and Lift Technician",
}


def cv_titles(s: Setup) -> list[str]:
    return cv.titles(s.cv.lines) if s.cv else []


def known_titles() -> list[str]:
    """Job titles that Tab can complete (data/job-titles.txt)."""
    lines = files.read_text(files.SHIPPED / "data/job-titles.txt").splitlines()
    return [line for line in lines if line and not line.startswith("#")]


def titles(typed: str) -> list[str]:
    """The job titles in an answer. One that is known is one title, also with an "and" in it."""
    title = " ".join(typed.split())
    known = title.casefold() in map(str.casefold, known_titles())
    return answers.titles(f'"{title}"' if known else typed)


def ask_titles(s: Setup) -> None:
    now, found = s.have.get("job_titles") or [], cv_titles(s)
    shown, reader = asking.as_it_is(now or found[:1], titles)
    also = f" On your CV: {', '.join(found)}." if len(found) > 1 and not now else ""
    s.have["job_titles"] = asking.ask(JOBS, shown, reader, hint=f"Few words find more. {COMMAS}{also}")
    for title in s.have["job_titles"]:
        if found_too := BROAD.get(title.casefold()):
            ui.say(f"{title} alone also finds {found_too}.")


def ask_searches(s: Setup) -> None:
    """Asked only when no job title is in plain words, as a site would search for the * of one."""
    hint = f"In plain words, such as nurse or data engineer. {COMMAS}"
    s.have["search_terms"] = asking.ask(SITES, "", answers.searches, hint=hint)


def ask_field(s: Setup) -> None:
    hint = "In a few words, such as nursing or data engineering. An advert outside it is rated low."
    s.have["field"] = asking.ask(
        YOUR_FIELD, s.have.get("field") or field_of(s.have["job_titles"]), answers.needed, hint=hint
    )


def new_folder() -> str:
    """The folder that setup offers to make."""
    return "/vault" if systems.in_image() else "~/Notes"


def folders() -> list[tuple[str, str]]:
    """The folders to pick from, each with what it is called: your Obsidian vaults, and then a new one."""
    new = "Your vault" if systems.in_image() else "New folder"
    return [
        *((ui.short(vault), f"Obsidian vault: {ui.shown(vault)}") for vault in vaults()),
        (new_folder(), f"{new}: {new_folder()}"),
    ]


def take_folder(s: Setup, answer: str) -> str:
    """The folder that was picked or typed, or ValueError when nothing should or can be saved there."""
    now: str = s.have.get("vault", "")
    if s.before and answer == now:
        return now
    path = answers.folder(answer)
    if systems.in_image() and not files.shared_with_server(Path(path)):
        if not files.shared_with_server(Path(new_folder())):
            raise ValueError(
                f"No folder of the server's is at {new_folder()} yet. Press Ctrl+C, which keeps your answers. Name your "
                f"vault's folder as VAULT_DIR in .env, and run {files.program()} init again."
            )
        raise ValueError(
            f"Notes in {path} would be lost with the container. Give your vault, {new_folder()}, or a folder in it."
        )
    if demo.is_in(files.expanded(path)):
        raise ValueError("The demo is there, which you delete once you have seen it. Give a folder outside it.")
    at = files.expanded(path)
    there = next((p for p in (at, *at.parents) if p.exists()), at)
    if not there.is_dir():
        raise ValueError(f"{there} is a file. Give a folder.")
    if not os.access(there, os.W_OK | os.X_OK):
        raise ValueError(f"Nothing can be saved in {there}. Give a folder that is not locked.")
    board = at / tracker_folder(s.have | {"vault": path})
    if files.own_folder(board):
        raise ValueError(f"Your notes would go in {ui.short(board)}, in rolecrawl's own folder. Give another folder.")
    return path


def ask_notes(s: Setup) -> None:
    now: str = s.have.get("vault", "")
    of = [] if now else folders()

    def read(typed: str) -> str:
        """The folder of this number on the list, or the one typed."""
        text = typed.strip().rstrip(".")
        if now or not text.isdecimal():
            return take_folder(s, typed)
        if not 1 <= int(text) <= len(of):
            raise ValueError(f"{text} is not on the list. Type a number from 1 to {len(of)}, or a folder.")
        return take_folder(s, of[int(text) - 1][0])

    asking.explain(rows=tuple(name for _, name in of))
    s.have["vault"] = asking.ask(
        SAVE,
        now or "1",
        read,
        hint="" if now else "Type a number, or another folder.",
        told=lambda typed, chosen: "" if typed == chosen else f"Read as {chosen}.",
    )


def notes_line(s: Setup) -> str:
    if s.before:  # as every command finds it
        return ui.short(settings.board_in(s.have)["tracker_dir"])
    return ui.short(files.expanded(s.have["vault"]) / tracker_folder(s.have))


def tracker_folder(have: dict[str, Any]) -> str:
    """The folder in the vault for the board and all else. Nobody is asked for its name (decision 0092)."""
    named: str | None = have.get("tracker_folder")
    return settings.new_tracker_folder(str(have.get("vault") or new_folder())) if named is None else named


def vaults() -> list[Path]:
    """Obsidian's own list of vaults, the open one first and then the last used. It is read, and never written.

    What `demo` made is left out: the tutorial says to delete it, and real notes would go with it.

    Obsidian keeps it in its system folder ("Data storage" in its help), and as a Flatpak or a Snap in that one's own.
    """
    home = Path.home()
    kept = [
        Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config"),
        home / ".var/app/md.obsidian.Obsidian/config",
        home / "snap/obsidian/current/.config",
    ]
    if sys.platform == "darwin":
        kept = [home / "Library/Application Support"]
    elif sys.platform == "win32":
        kept = [Path(os.environ.get("APPDATA") or home / "AppData/Roaming")]
    found: list[tuple[bool, float, Path]] = []
    for folder in kept:
        try:
            listed = json.loads(files.read_text(folder / "obsidian" / "obsidian.json"))["vaults"].values()
            found += [(not v.get("open"), -float(v.get("ts") or 0), Path(v["path"])) for v in listed]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # none there, or in a shape this version does not know: the question goes on without it
    return list(dict.fromkeys(path for _, _, path in sorted(found) if path.is_dir() and not demo.is_in(path)))


CV_STEP = Step("Your CV", (ask_cv, find_name), cv_line)
NAME = Step("Your name", (ask_name,), name_line)
COUNTRY = Step("Where you live", (ask_country,), country_line)
TITLES = Step("Job titles", (ask_titles,), lambda s: ", ".join(s.have["job_titles"]))
WAYS = Step(
    "How you want to work",
    (ask_ways, ask_towns, ask_distance, ask_office_days),
    ways_line,
    lambda s: "work_setup" not in s.have or (in_an_office(s) and not s.have.get("commutable")),
)
CONTRACT = Step(
    "Contract types",
    (ask_contracts,),
    lambda s: ", ".join(CONTRACT_ROWS[kind] for kind in contracts(s) if kind in CONTRACT_ROWS),
    lambda s: "employment_types" not in s.have,
)
TIME = Step("Hours", (ask_hours,), lambda s: HOURS_ROWS.get(hours(s), ""))
AI = Step("The AI", (lambda s: choose_ai.ask_ai(s.have, s.whole),), lambda s: choose_ai.ai_line(s.have))
NOTES = Step("Where your jobs are saved", (ask_notes,), notes_line)
FIELD = Step("Your field", (ask_field,), lambda s: s.have.get("field") or field_of(s.have["job_titles"]))

SEARCHES = Step(
    "What job sites search for",
    (ask_searches,),
    lambda s: ", ".join(s.have.get("search_terms") or []),
    lambda s: not s.have.get("search_terms"),
)

EIGHT = (CV_STEP, COUNTRY, TITLES, WAYS, CONTRACT, TIME, AI, NOTES)  # what a first setup asks
PAGE = (CV_STEP, NAME, COUNTRY, TITLES, FIELD, WAYS, CONTRACT, TIME, AI, NOTES)  # what can be changed later


# ---------- going through them ----------


def claude_code_alone() -> bool:
    """Whether Claude Code is the only AI that is ready. It is then tried before the first question."""
    return choose_ai.ready() == [choose_ai.CLAUDE_CODE]


def ai_to_try(s: Setup) -> tuple[dict[str, Any], bool]:
    """The settings of the AI to try before the first question, or {}. And whether it is no question if it works.

    One that was picked in a setup that was stopped is tried again: that it refused is not kept, and it may work by now.
    """
    picked = choose_ai.of_the_ai(s.have)
    row = choose_ai.chosen(picked)
    alone = row.name == choose_ai.CLAUDE_CODE and AI.label not in s.answered and claude_code_alone()
    if not picked:
        return ({"ai_provider": row.name}, True) if alone else ({}, False)
    lacks_key = choose_ai.needs_key(row) and not choose_ai.has_key(row)
    return ({} if lacks_key else picked), alone


def try_first(s: Setup, to_try: dict[str, Any], say: bool = False) -> llm.ClaudeError | None:
    """What is wrong with that AI, which is then a question. The rest of the settings are those of a made-up person."""
    if why := choose_ai.try_out(defaults() | to_try, say):
        s.answered = [label for label in s.answered if label != AI.label]
    return why


def steps_of(s: Setup, works: bool) -> list[Step]:
    """The steps of a first setup. Which AI is no question when Claude Code is the only one that is ready, and `works`."""
    steps = [step for step in EIGHT if step is not AI or not works]
    cv_is_enough(s)
    return steps


def first_setup(s: Setup) -> None:
    """The questions one line at a time, and a page to check, for someone who has no settings yet."""
    from_cv, works = s.cv is not None, False
    goes_on = s.go_on()
    to_try, alone = ai_to_try(s)
    if to_try:
        why = try_first(s, to_try, say=True)
        choose_ai.say_result(choose_ai.chosen(to_try), why)
        works = alone and not why
    steps = steps_of(s, works)
    if from_cv:  # its other question, your name, goes with the next one
        steps = [COUNTRY._replace(asks=(find_name, ask_country)), *steps[2:]]
    ui.say(
        f"{len(steps)} questions, then a page to check your answers. Enter takes the answer in brackets, back returns "
        "to the question before, and Ctrl+C stops and keeps your answers."
    )
    if goes_on:
        ui.hint(GOING_ON)
    go_through(s, steps)
    s.have.setdefault("ai_provider", "claude-code")
    calls = settings.SETTINGS["max_calls_per_day"].default
    check(s, PAGE, f"Not asked, and used as they are: any salary, and up to {calls} calls to the AI a day.", steps[-1])


def go_through(s: Setup, steps: list[Step]) -> None:
    """Ask each step that has no answer yet, under a heading that says how far along it is."""

    done, first = next((n for n, step in enumerate(steps) if step.label not in s.answered), len(steps)), 0
    while done < len(steps):
        step = steps[done]
        ui.heading(f"{done + 1} of {len(steps)}. {step.label}" if len(steps) > 1 else step.label)
        try:
            step.ask(s, first)
        except asking.BackError:
            first = 0
            if done == 0:
                ui.warn("This is the first question.")
                continue
            done -= 1
            if find_name in steps[done].asks and s.name_from == "you":  # the CV was the question before your name
                first = 1
        else:
            done, first = done + 1, 0


def check(s: Setup, steps: tuple[Step, ...], note: str, last: Step | None = None) -> None:
    """Show every answer, and change any line by its number, until you say that it is right.

    `last` is the question that was asked last, which "back" returns to.
    """
    s.checking = True
    while True:
        ui.heading("Check your answers")
        for n, step in enumerate(steps, 1):
            ui.step(n, f"{step.label}: {step.line(s) or 'nothing yet'}")
        hint = f"{note} Type a number to change that line."
        while True:
            typed = ui.ask("Is this right?", "yes", hint=hint).strip().casefold().rstrip(".")
            if typed in ui.YES:
                return
            if typed.isdecimal() and 1 <= int(typed) <= len(steps):
                change(s, steps[int(typed) - 1])
                break
            if typed == asking.BACK and last:
                change(s, last)
                break
            ui.warn(f"Type a number from 1 to {len(steps)} to change that line, or press Enter when it is right.")
            hint = ""


def change(s: Setup, step: Step) -> None:
    """Ask one step again. "back" leaves its line as it was."""
    was = copy.deepcopy(s.have), s.cv, s.name_from, s.answered
    s.answered = [label for label in s.answered if label != step.label]  # half of it answered is not an answer
    ui.heading(step.label)
    try:
        step.ask(s)
    except asking.BackError:
        s.have, s.cv, s.name_from, s.answered = was
        s.keep()


def fill_gaps(s: Setup) -> None:
    """Ask for what an older config.toml lacks and nothing can stand in for."""
    if lacking := gaps(s):
        ui.say("Your settings lack an answer that only you can give.")
        go_through(s, lacking)


def gaps(s: Setup) -> list[Step]:
    """The steps that an older config.toml has no answer to."""
    if not s.have.get("search_terms") and (plain := settings.plain_titles(s.have.get("job_titles"))):
        s.have["search_terms"] = plain
    return [step for step in (*PAGE, SEARCHES) if step.lacks(s)]


def again(s: Setup) -> None:
    """The page to check, for someone who is set up already."""
    more = f"{files.program()} init --only jobs asks about pay and what to leave out, --only skills about your skills"
    check(s, PAGE, f"The other settings are in {ui.short(files.config_path())}. {more}.")


# ---------- what follows from the answers ----------

SOFTWARE = re.compile(
    r"\b(?:android|back[ -]?end|developer|devops|front[ -]?end|full[ -]?stack|ios|programmer|software|sre|web)\b", re.I
)


def field_of(titles: list[str]) -> str:
    """Your field as the job titles say it: an advert outside it is rated low."""
    return (
        "software engineering"
        if any(SOFTWARE.search(title) for title in titles)
        else ", ".join(searches(titles) or titles)
    )


def worked_out(have: dict[str, Any]) -> dict[str, Any]:
    """The settings that follow from others, until you write them yourself."""
    titles, country = have["job_titles"], have.get("country") or "United Kingdom"
    plain = searches(titles) or titles
    return {
        "first_name": answers.first_name(have["applicant_name"]),
        "candidate": f"{article(plain[0])} {plain[0]} in {answers.the(country)}",
        "search_terms": plain,
        "field": field_of(titles),
        "locale": country_of(have)["locale"],
    }


def followed(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """`after`, with each setting that followed from the old answers following from the new ones. Your own words stay."""
    if not before:
        return worked_out(after) | after
    old = worked_out(before)
    return after | {k: v for k, v in worked_out(after).items() if before.get(k) == after.get(k) == old[k]}


def searches(titles: list[str]) -> list[str]:
    """What job sites are asked for, from the job titles: without a *, which a site would search for, and "a or b" as two."""
    plain = [part.replace("*", "") for title in titles for part in re.split(r"\s+or\s+", title, flags=re.I)]
    return settings.plain_titles(plain)


def article(words: str) -> str:
    """The "a" or "an" that goes before these words, by their first letter: right for "iOS developer" and "UX designer"."""
    return "an" if words[:1].lower() in "aeio" else "a"


def remembered_cv() -> Path | None:
    """Where the CV you gave last is, or None when none was or the file is damaged."""
    try:
        return Path(saved_files.load_state(CV_FILE, {})["path"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def remember_cv(path: Path) -> None:
    """Keep where your CV is, to offer it later. Its text is never kept there."""
    with contextlib.suppress(OSError):  # it only saves typing
        saved_files.save_state("cv.json", {"path": str(path.absolute())}, private=True)


# ---------- with nobody to ask ----------


def unasked(have: dict[str, Any]) -> dict[str, Any]:
    """Each setting that nobody has to answer, at its default. These are the ones a new config.toml writes out."""
    lists: tuple[str, ...] = (
        "personal_values",
        "personal_interests",
        "never",
        "off_stack_must_haves",
        "adjacent_stack",
        "outside_field",
    )
    lists += ("title_exclude", "claim_rules", "writing_guides", "watchlist")
    return {k: [] for k in lists} | {
        "elevator_pitch": "",
        "right_to_work": "",
        "employment": "",
        "doc_bans": settings.SETTINGS["doc_bans"].default,
        "locale": country_of(have)["locale"],
        "max_calls_per_day": settings.SETTINGS["max_calls_per_day"].default,
        "documents_dir": "",
    }


def new(have: dict[str, Any]) -> dict[str, Any]:
    """A first config.toml with these answers, and the default of everything else in it."""
    # In the vault, where you find them and can correct them in Obsidian. A setup that exists keeps them where they are.
    # An AI is tried before the folder is known.
    tracker = tracker_folder(have)
    files_go = f"{str(have.get('vault') or new_folder()).rstrip('/')}/{tracker}".rstrip("/")
    return {
        **unasked(have),
        **files.read_toml(files.SHIPPED / "config.example.toml"),
        **{"home": "", "currency": "", "salary_floor": 0, "strengths": [], "ai_provider": "claude-code"},
        **{"tracker_folder": tracker, "run_days": "daily", "run_times": ["07:00"], "keep_sent_days": SENT_DAYS},
        **{"evidence_file": f"{files_go}/Evidence.md", "master_cv": f"{files_go}/Master CV.html"},
        **followed({}, have),
    }


def defaults() -> dict[str, Any]:
    """The settings of --defaults, which are about a made-up person: nobody is there to say who they are for."""
    titles = ["software engineer", "software developer"]
    return new(
        {
            "applicant_name": EXAMPLE_NAME,
            "country": "United Kingdom",
            "work_setup": ["remote"],
            "employment_types": ["permanent"],
            "job_titles": titles,
            "strengths": titles,
            "vault": "/vault" if systems.in_image() else "~/Notes",
        }
    )


def filled_in(raw: dict[str, Any]) -> dict[str, Any]:
    """What an older config.toml lacks, at its default, for --defaults. A stop when only you can say it."""
    out = {k: v for k, v in unasked(raw).items() if k not in raw}
    if not raw.get("search_terms") and (plain := settings.plain_titles(raw.get("job_titles"))):
        out["search_terms"] = plain
    ways = raw.get("work_setup") or ["remote"]
    out |= {
        k: v
        for k, v in {"home": "", "work_setup": ["remote"], "employment_types": ["permanent"]}.items()
        if k not in raw
    }
    if (office := OFFICE & set(ways)) and "commutable" not in raw:
        if not raw.get("home"):
            sys.exit(
                f"{' and '.join(sorted(office)).capitalize()} roles need a place you could get to. Add commutable to "
                f'{ui.short(files.config_path())}, such as commutable = ["Leeds"], or run {files.program()} init '
                "without --defaults to be asked."
            )
        out["commutable"] = answers.towns(answers.nearby(raw["home"]))
    if "hybrid" in ways and "office_days_max" not in raw:
        out["office_days_max"] = 2
    return out
