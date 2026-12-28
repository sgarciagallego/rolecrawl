"""The towns of each country, how far apart they are, and which of them a job's location names.

`commute_distance` in config.toml adds the towns around those in `commutable`. They come from data/towns/, one list for
each country in places.toml, made from GeoNames by scripts/build_towns.py. Nothing is looked up online.

Someone who lives in a city can have a thousand towns around them, and nobody chose those one by one. So a location is
read more closely for them than for the names in `commutable`, which count wherever they stand in it. "Bradford on Avon"
is not Bradford, and "Boston, MA" is not the Boston in England.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from functools import lru_cache
from typing import Any, NamedTuple

from . import files, places

HEAD = (
    "# Towns with 1,000 people or more, the largest first. Made by scripts/build_towns.py from GeoNames",
    "# (https://www.geonames.org), licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).",
    "# Name, state, area where another town has the same name, latitude, longitude, the country of a far larger place",
    "# with that name, and other names.",
)
MILE = 1.609344  # in kilometres
DISTANCE = re.compile(r"\s*(\d+(?:[.,]\d+)?)\s*(?:(miles?|mi)|kms?|kilomet(?:re|er)s?)\s*", re.I)
EARTH = 6371.0088  # its mean radius in kilometres
APART = str.maketrans({"ł": "l", "ø": "o", "đ": "d", "æ": "ae", "œ": "oe", "’": None, "'": None, ".": None, "-": " "})
SHORT = {"saint": "st", "sainte": "ste", "fort": "ft", "mount": "mt"}  # as many addresses have it
SPELT_OUT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})  # Duesseldorf


class Town(NamedTuple):
    name: str
    state: str  # its code, in a country whose addresses have one
    area: str
    north: float
    east: float
    larger: str  # the code of the country where a far larger place has this name, or "". It can be the same country


def alike(name: str) -> str:
    """A name as it is compared: with no capitals, accents, dots or hyphens, and St for Saint."""
    plain = unicodedata.normalize("NFKD", name.casefold().translate(APART))
    words = "".join(c for c in plain if not unicodedata.combining(c)).split()
    return " ".join(SHORT.get(w, w) for w in words)


def km(distance: str) -> float:
    """The kilometres in a distance such as "10 miles" or "20 km", or 0 when it is not one."""
    found = DISTANCE.fullmatch(distance)
    return float(found[1].replace(",", ".")) * (MILE if found[2] else 1) if found else 0.0


def apart(a: Town, b: Town) -> float:
    """How many kilometres apart two towns are, in a straight line (the haversine formula)."""
    north, other = math.radians(a.north), math.radians(b.north)
    across = math.sin(math.radians(b.east - a.east) / 2) ** 2 * math.cos(north) * math.cos(other)
    return 2 * EARTH * math.asin(math.sqrt(math.sin((other - north) / 2) ** 2 + across))


def states(country: str) -> dict[str, str]:
    """The code of each state of a country, by its name and by the code itself."""
    named = places.STATE_NAMES.get(country, {})
    return {alike(name): code for code, name in named.items()} | {alike(code): code for code in named}


def file(code: str) -> str:
    """Where the list of a country is, by the country's code."""
    return f"data/towns/{code.lower()}.tsv"


class Map:
    """The towns of one country, each by every name it has. The largest comes first."""

    def __init__(self, text: str) -> None:
        self.towns: list[Town] = []
        self.named: dict[str, list[Town]] = defaultdict(list)
        also: list[tuple[Town, str]] = []
        for line in text.splitlines():
            if line.startswith("#"):
                continue
            name, state, area, north, east, larger, others = [*line.split("\t"), "", ""][:7]
            town = Town(name, state, area, float(north), float(east), larger)
            self.towns.append(town)
            self.named[alike(name)].append(town)
            also += [(town, other) for other in others.split("|") if other]
            if (spelt := name.casefold().translate(SPELT_OUT)) != name.casefold():
                also.append((town, spelt))
        own = set(self.named)  # a town's own name comes before another's second name
        for town, other in also:
            if (key := alike(other)) not in own and town not in self.named[key]:
                self.named[key].append(town)
        self.longest: dict[str, int] = defaultdict(lambda: 1)  # how many words a name has at most, by its first
        for key in self.named:
            word, more = key.partition(" ")[0], key.count(" ") + 1
            self.longest[word] = max(self.longest[word], more)


@lru_cache(maxsize=2)
def of(code: str) -> Map | None:
    """The map of a country by its code, or None for a country that you added to places.toml yourself."""
    path = files.SHIPPED / file(code)
    return Map(path.read_text(encoding="utf-8")) if path.is_file() else None


# ---------- what a location names ----------

# Where one place in a location ends and another starts: "Leeds; London", "Leeds / London", "Leeds or London". In capitals
# "OR" is Oregon.
NEXT_PLACE = re.compile(r"[;|/&+\n\u2022\u00b7]|\b(?:or|and)\b")
# Towns whose names are also words in a location, as in "Fully remote" and "Downtown Seattle". In a job's location each
# is the town only when its state or country comes straight after it: "Central, LA".
WORDS = frozenset(
    [
        "airport",
        "altstadt",
        "branch",
        "center",
        "central",
        "centre",
        "centro",
        "downtown",
        "friendly",
        "fully",
        "harbor",
        "home",
        "job",
        "midtown",
        "noord",
        "or",
        "uptown",
        "west",
    ]
)
READ = 2000  # letters of a location, which is far more than any has, as it is a stranger's text
WORD = re.compile(r"(?:[A-Za-z]\.){2,}|[^\W_]+(?:['\u2019][^\W_]+)*\.?")
AREAS = max(name.count(" ") + 1 for name in places.every_place())  # the most words that the name of one has


class Said(NamedTuple):
    """One name in a location: a town, a country or state, or a word that is neither."""

    words: str
    towns: tuple[Town, ...]
    is_area: bool
    joined: bool  # whether only a space parts it from what is before


@lru_cache(maxsize=4096)
def area(text: str) -> frozenset[str]:
    """The countries that the name of a country, a state or a region can mean, or none for any other name.

    A code is one only in capitals: "in" is a word. Latin America is a region with none of the countries here.
    """
    key = alike(text)
    of_region = {n for n, c in places.COUNTRIES.items() if key in map(alike, places.region_terms(c))}
    if of_region or key == "latin america":
        return frozenset(of_region or {text})
    return frozenset(places.area(text)[0]) if len(text) > 3 or text.isupper() else frozenset()


class Reach:
    """The towns within a distance of others, and whether a location names one of them."""

    def __init__(self, country: str, code: str, middle: list[str], distance: float) -> None:
        """`middle` are the names in `commutable`, and `distance` is in kilometres."""
        self.country, self.code, self.states, self.map = country, code, states(country), of(code)
        found = {name: [t for part in NEXT_PLACE.split(name) if (t := self.find(part))] for name in middle}
        self.unknown = [name for name, its in found.items() if not its]  # those on no map, so with nothing around them
        self.towns: dict[Town, tuple[float, Town]] = {}  # each within reach, with the nearest of `middle` and how far
        for town in self.map.towns if self.map else ():
            near = [m for its in found.values() for m in its if abs(town.north - m.north) * 110 <= distance]
            how_far, nearest = min(((apart(town, m), m) for m in near), default=(distance + 1, town))
            if how_far <= distance:
                self.towns[town] = how_far, nearest
        self.read_before: dict[tuple[str, str], list[Town]] = {}

    def find(self, name: str) -> Town | None:
        """The town that a name in `commutable` means, or None: the one in the area after it, or else the largest."""
        said = self.read(name)
        found = [(t, at) for at, one in enumerate(said) for t in one.towns if self.where(t, said, at) is not None]
        return next((t for t, at in found if self.in_its_area(t, said, at)), found[0][0] if found else None)

    def named(self, loc: str, based: str = "") -> list[Town]:
        """The towns within the distance that a job's location names. Many adverts of a run have the same location.

        `based` is where the job board puts the employer or its office. Nearly every board gives at least the country
        there, so it says which Boston a location of "Boston" is. It never names a town that the location does not.
        """
        if (loc, based) not in self.read_before:
            told = [self.read(part) for part in NEXT_PLACE.split(based[:READ])] if self.towns else []
            self.read_before[loc, based] = [
                town
                for said in (map(self.read, NEXT_PLACE.split(loc[:READ])) if self.towns else ())
                for at, one in enumerate(said)
                for town in one.towns
                if town in self.towns and self.fits(town, said, at, told)
            ]
        return self.read_before[loc, based]

    def how_far(self, loc: str, distance: str, based: str = "") -> str:
        """How far the nearest of those is, in the unit of `distance`: "Guiseley is 8 miles from Leeds"."""
        towns = [(*self.towns[town], town.name) for town in self.named(loc, based)]
        if not towns:
            return ""
        far, middle, name = min(towns)
        miles = "mi" in distance.lower()
        many = max(1, round(far / MILE if miles else far))
        unit = ("mile" if many == 1 else "miles") if miles else "km"
        return "" if name == middle.name else f"{name} is {many} {unit} from {middle.name}"

    def read(self, part: str) -> list[Said]:
        """The names in one part of a location, each as long as it can be: "Bradford on Avon", not Bradford."""
        if not self.map:
            return []
        words = list(WORD.finditer(part))
        said, at = [], 0
        while at < len(words):
            longest = max(self.map.longest.get(alike(words[at][0]), 1), AREAS)
            for many in range(min(longest, len(words) - at), 0, -1):
                text = " ".join(w[0] for w in words[at : at + many])
                towns, is_area = tuple(self.map.named.get(alike(text), ())), bool(area(text))
                if towns or is_area:
                    break
            joined = at > 0 and not part[words[at - 1].end() : words[at].start()].strip()
            said.append(Said(text, towns, is_area, joined))
            at += many
        return said

    def fits(self, town: Town, said: list[Said], at: int, told: list[list[Said]] | None = None) -> bool:
        """Whether a name in a job's location can be this town: by what stands around it, or else by the job board.

        With neither it can be any town of that name, unless a far larger place has it, or a state.
        """
        if (around := self.where(town, said, at)) is None:
            return False
        a_word = alike(said[at].words) in WORDS
        if a_word and (said[at].joined or not any(one.is_area for one in said[at + 1 : at + 2])):
            return False
        its_state = (
            any(self.states.get(alike(one.words)) == town.state for one in around) if town.state else bool(around)
        )
        if its_state or self.in_its_area(town, said, at):
            return True
        by_board = self.by_board(town, said[at], told or [])
        if by_board is not None and not a_word:
            return by_board
        a_state_too = said[at].is_area and said[at].words not in places.TOWN_TOO
        return not (town.larger or a_state_too or a_word)

    def by_board(self, town: Town, name: Said, told: list[list[Said]]) -> bool | None:
        """Whether the job board puts a name in this town, or None when it does not say.

        An address of the board's that has the same name decides: "Boston, Massachusetts, United States". Otherwise
        its countries do, unless yours has a far larger place of that name.
        """
        same = [(said, at) for said in told for at, one in enumerate(said) if town in one.towns]
        if same and not name.is_area:
            return any(self.where(town, said, at) is not None for said, at in same)
        homes = {country for said in told for one in said for country in area(one.words)}
        if not homes:
            return None
        return self.country in homes and (None if town.larger == self.code or name.is_area else True)

    def in_its_area(self, town: Town, said: list[Said], at: int) -> bool:
        """Whether the area that tells this town from others of its name stands after it: "Newport (Isle of Wight)"."""
        return bool(town.area) and " ".join(alike(one.words) for one in said[at + 1 :]).startswith(alike(town.area))

    def where(self, town: Town, said: list[Said], at: int) -> list[Said] | None:
        """The countries and states around a name that say where it is, or None when they put it elsewhere.

        The one after it counts, or else those before it: "US-MA-Boston".
        """
        after = at + 1
        while after < len(said) and said[after].joined and not said[after].is_area:
            after += 1  # the end of a longer name, or "office": "Brighton Beach, NY"
        around = [said[after]] if after < len(said) and self.says_where(said, after, town) else []
        if not around and all(one.is_area for one in said[:at]):
            around = [one for i, one in enumerate(said[:at]) if self.says_where(said, i, town)]
        return around if all(self.holds(one.words, town) for one in around) else None

    def says_where(self, said: list[Said], at: int, town: Town) -> bool:
        """Whether a name says where the town before it is.

        "Boston, New York" is two towns, and "Buffalo, New York" one. So is "Bellevue, Washington, United States".
        """
        one = said[at]
        a_town_too = one.words in places.TOWN_TOO and not any(after.is_area for after in said[at + 1 : at + 2])
        return one.is_area and (not a_town_too or self.holds(one.words, town))

    def holds(self, words: str, town: Town) -> bool:
        """Whether a town is in this country or state. CA is both California and Canada."""
        state = self.states.get(alike(words))
        return self.country in area(words) and (not state or state == town.state)


@lru_cache(maxsize=4)
def _reach(country: str, code: str, middle: tuple[str, ...], distance: float) -> Reach:
    return Reach(country, code, [*middle], distance)


def reach(cfg: dict[str, Any]) -> Reach | None:
    """The towns that `commute_distance` adds to `commutable`, or None when it adds none: without it, or with no map."""
    country, distance = str(cfg.get("country") or ""), km(str(cfg.get("commute_distance") or ""))
    code = str(places.COUNTRIES.get(country, {}).get("code") or "")
    given = cfg.get("commutable") or []
    middle = (given,) if isinstance(given, str) else tuple(given)
    return _reach(country, code, middle, distance) if distance and code and of(code) else None
