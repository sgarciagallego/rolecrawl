"""The towns of each country, how far apart they are, and which of them a job's location names.

`commute_distance` in config.toml adds the towns around those in `commutable`. They come from data/towns/, one list for
each country in places.toml, made from GeoNames by scripts/build_towns.py. Nothing is looked up online.

Someone who lives in a city can have a thousand towns around them, and nobody chose those one by one. So a location is
read more closely for them than for the names in `commutable`, which count wherever they stand in it. "Bradford on Avon"
is not Bradford, and "Boston, MA" is not the Boston in England.
"""

from __future__ import annotations

import difflib
import math
import re
import unicodedata
from collections import defaultdict
from functools import cached_property, lru_cache
from typing import Any, NamedTuple

from . import files, listings, places

HEAD = (
    "# Towns with 1,000 people or more, the largest first, and then parts of cities. Made by scripts/build_towns.py from GeoNames",
    "# (https://www.geonames.org), licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).",
    "# Name, state, area where another town has the same name, latitude, longitude, the country of a far larger place",
    "# with that name or + for any abroad, and other names.",
)
MILE = 1.609344  # in kilometres
# In both cases without re.I, which the schema that an editor reads cannot say.
DISTANCE = re.compile(
    r"\s*(\d+(?:[.,]\d+)?)\s*(?:([Mm][Ii](?:[Ll][Ee][Ss]?)?)|[Kk][Mm][Ss]?|[Kk][Ii][Ll][Oo][Mm][Ee][Tt](?:[Rr][Ee]|[Ee][Rr])[Ss]?)\s*"
)
EARTH = 6371.0088  # its mean radius in kilometres
APART = str.maketrans(
    {
        "ł": "l",
        "ø": "o",
        "đ": "d",
        "æ": "ae",
        "œ": "oe",
        "’": None,
        "‘": None,
        "`": None,
        "'": None,
        ".": None,
        "-": " ",
    }
)
SHORT = {"saint": "st", "sankt": "st", "sainte": "ste", "fort": "ft", "mount": "mt"}  # as many addresses have it
SPELT_OUT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})  # Duesseldorf


class Town(NamedTuple):
    name: str
    state: str  # its code, in a country whose addresses have one
    area: str
    north: float
    east: float
    larger: str  # the code of the country where a far larger place has this name, or "". It can be the same country
    abroad: bool = False  # whether a place in another country has this name


def alike(name: str) -> str:
    """A name as it is compared: with no capitals, accents, dots or hyphens, and St for Saint."""
    plain = unicodedata.normalize("NFKD", name.casefold().translate(APART))
    words = "".join(c for c in plain if not unicodedata.combining(c)).split()
    return " ".join(SHORT.get(w, w) for w in words)


WORD = re.compile(r"(?:[A-Za-z]\.){2,}|[^\W_]+(?:['\u2018\u2019`][^\W_]+)*\.?")


def as_read(name: str) -> str:
    """A name word for word, as it is found in a location: with no brackets, slashes or commas."""
    return " ".join(alike(word) for word in WORD.findall(name))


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


ODD = re.compile(r"[\d/,]")  # what no name that a person would type has
PARTED = re.compile(r", | \(| (?=[A-Z]{2}$)")  # what is between a town and the state or area after it


class Map:
    """The towns of one country, each by every name it has. The largest comes first."""

    def __init__(self, text: str, by_state: bool = False) -> None:
        self.by_state = by_state  # whether every address has the state after the town
        self.towns: list[Town] = []
        self.named: dict[str, list[Town]] = defaultdict(list)
        also: list[tuple[Town, str]] = []
        for line in text.splitlines():
            if line.startswith("#"):
                continue
            name, state, area, north, east, larger, others = [*line.split("\t"), "", ""][:7]
            abroad = bool(larger)
            town = Town(name, state, area, float(north), float(east), larger.strip("+"), abroad)
            self.towns.append(town)
            self.named[own := as_read(name)].append(town)
            for other in (*others.split("|"), name.casefold().translate(SPELT_OUT)):
                if not (key := as_read(other)) or key == own:
                    continue
                if own.startswith(f"{key} "):  # Newcastle upon Tyne is no less Newcastle
                    self.named[key].append(town)
                else:
                    also.append((town, key))
        for town, key in also:  # a town's own name comes before what others call another
            if town not in self.named[key]:
                self.named[key].append(town)
        both = {name for t in self.towns for name in (t.name, t.area) if re.search(r"\s(?:and|or)\s", name)}
        names = "|".join(map(re.escape, sorted(both, key=len, reverse=True)))
        self.with_and = re.compile(rf"\b(?:{names})\b" if names else r"(?!)", re.I)  # each is one place
        self.longest: dict[str, int] = defaultdict(lambda: 1)  # how many words a name has at most, by its first
        for key in self.named:
            word, more = key.partition(" ")[0], key.count(" ") + 1
            self.longest[word] = max(self.longest[word], more)

    def called(self, town: Town) -> str:
        """What a person types for this town and no other: "Leeds", "Portland, ME" or "Newport (Isle of Wight)".

        "" when nothing tells it from a larger one.
        """
        same = self.named[as_read(town.name)]
        first = next(t for t in same if t.state == town.state)
        if self.by_state:
            return f"{town.name}, {town.state}" if first is town else ""
        if same[0] is town:
            return town.name
        if town.area:
            return f"{town.name} ({town.area})" if all(t is town or t.area != town.area for t in same) else ""
        return f"{town.name} {town.state}" if town.state and first is town else ""  # as the Swiss write it: "Buchs AG"

    @cached_property
    def listed(self) -> list[str]:
        """Every town that can be told from the others, as `called` has it, the largest first."""
        return [name for town in self.towns if not ODD.search(town.name) and (name := self.called(town))]


@lru_cache(maxsize=2)
def of(code: str) -> Map | None:
    """The map of a country by its code, or None for a country that you added to places.toml yourself."""
    path = files.SHIPPED / file(code)
    by_state = {c["code"] for name, c in places.COUNTRIES.items() if name in places.STATE_CODES}
    return Map(path.read_text(encoding="utf-8"), code in by_state) if path.is_file() else None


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
# What can stand beside a town in `commutable` and leave it the same town: "Greater Manchester", "City of London".
AROUND = WORDS | {"greater", "city", "of", "the", "in", "near", "around", "north", "south", "east", "inner", "outer"}
AROUND |= {"office", "town"}
STATES_TOO = frozenset(map(alike, places.TOWN_TOO))  # New York is a state and a city
A_TOWN_TOO = STATES_TOO | {"victoria"}  # and Victoria a state and a place in others
LONGEST_ADDRESS = 6  # names after a town that can still be of its address
READ = listings.MAX_FACT  # letters of a location: all that is kept of one, as it is a stranger's text
# What follows a state's code in an address. "BRADFORD - IN OFFICE" and "(ON-SITE)" have a word there.
AFTER_CODE = re.compile(r"\s*(?:$|[,;:()\[\]/|'\"]|\d{4})|\s[-\u2013]\s|-[A-Z][a-z]")
WORDS_TOO = ("IN", "ON", "OR", "CO")  # codes that are words before another: "Bradford, ON SITE"
WHOLE = re.compile(r"U\.?S\.?A?\.?|U\.?K\.?|GB|UAE")  # a code that means a country wherever it stands
COUNTRY_NEXT = re.compile(rf"\s+(?:{WHOLE.pattern}|{'|'.join(map(re.escape, places.COUNTRIES))})\b")  # "Dallas, GA USA"
AREAS = max(name.count(" ") + 1 for name in places.every_place())  # the most words that the name of one has


class Said(NamedTuple):
    """One name in a location: a town, a country or state, or a word that is neither."""

    words: str
    towns: tuple[Town, ...]
    is_area: bool
    joined: bool  # whether only a space parts it from what is before
    guess: bool = False  # whether it is a state's code that a word follows: "Dallas, GA Hybrid", "Houston, MD Anderson"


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


@lru_cache(maxsize=4096)
def is_whole(text: str) -> bool:
    """Whether a name is a country's, and not that of a state or a region."""
    return places.area(text)[1]


@lru_cache(maxsize=4096)
def is_in(town: str, state: str) -> bool:
    """Whether a state has a town of this name, in any country with a map. A country's own name is no state."""
    for country in area(state):
        code, its = states(country).get(alike(state)), of(str(places.COUNTRIES.get(country, {}).get("code") or ""))
        if code and its and any(t.state == code for t in its.named.get(alike(town), ())):
            return True
    return False


class Reach:
    """The towns within a distance of others, and whether a location names one of them."""

    def __init__(self, country: str, code: str, middle: list[str], distance: float) -> None:
        """`middle` are the names in `commutable`, and `distance` is in kilometres."""
        self.country, self.code, self.states, self.map = country, code, states(country), of(code)
        found = {name: self.middles(name) for name in middle}
        self.unknown = [name for name, its in found.items() if not its]  # those on no map, so with nothing around them
        self.towns: dict[Town, tuple[float, Town]] = {}  # each within reach, with the nearest of `middle` and how far
        for town in self.map.towns if self.map and any(found.values()) else ():
            near = [m for its in found.values() for m in its if abs(town.north - m.north) * 110 <= distance]
            how_far, nearest = min(((apart(town, m), m) for m in near), default=(distance + 1, town))
            if how_far <= distance:
                self.towns[town] = how_far, nearest
        self.read_before: dict[tuple[str, str], list[Town]] = {}

    # ---------- what you wrote ----------

    def middles(self, name: str) -> list[Town]:
        """The towns that an entry of `commutable` means: one, or several as in "Leeds or York"."""
        return [t for part in self.parts(name) if (t := self.find(part))]

    def find(self, name: str) -> Town | None:
        """The town that a name in `commutable` means, or None: the one in the area after it, or else the largest.

        A name that is not understood whole is on no map: measured from another place, it would lose jobs in silence.
        """
        said = self.read(name)
        for at, one in enumerate(said):
            if one.towns and self.meant(said, at):
                fits = [t for t in one.towns if self.where(t, said, at, yours=True) is not None]
                if exact := [t for t in fits if self.in_its_area(t, said, at)]:
                    return exact[0]
                known = [after.is_area or after.towns == one.towns or alike(after.words) in AROUND for after in said]
                end = next((n for n in range(at + 1, len(said)) if not said[n].joined), len(said))
                # "Bay Area" is no town called Bay, and "Newport, Shropshire" is one of several.
                whole = all(known[at + 1 : end]) and (all(known[end:]) or len(fits) == 1)
                return fits[0] if fits and whole else None
            if not one.is_area and alike(one.words) not in AROUND:
                return None
        return None

    def meant(self, said: list[Said], at: int) -> bool:
        """Whether you would mean this town: Wales is the country, also in "Wales, UK", and "Downtown Seattle" is Seattle."""
        one, after = said[at], said[at + 1 : at + 2]
        if one.is_area and alike(one.words) not in A_TOWN_TOO:
            return any(alike(other.words) in self.states for other in after)
        a_word = alike(one.words) in WORDS
        return not (a_word and any(other.towns and not other.is_area for other in after))

    def like(self, name: str) -> list[str]:
        """How to write each town of the name that an entry starts with, when there are several."""
        said = self.read(name)
        same = said[0].towns if said and self.map else ()
        return [called for t in same if self.map and (called := self.map.called(t))] if len(same) > 1 else []

    # ---------- what an advert says ----------

    def named(self, loc: str, based: str = "") -> list[Town]:
        """The towns within the distance that a job's location names. Many adverts of a run have the same location.

        `based` is where the job board puts the employer or its office. Nearly every board gives at least the country
        there, so it says which Boston a location of "Boston" is. It never names a town that the location does not.
        """
        if (loc, based) not in self.read_before:
            told = Told([self.read(part) for part in self.parts(based)]) if self.towns else Told([])
            self.read_before[loc, based] = [
                town
                for said in (map(self.read, self.parts(loc)) if self.towns else ())
                for at, one in enumerate(said)
                for town in one.towns
                if town in self.towns and self.fits(town, said, at, told)
            ]
        return self.read_before[loc, based]

    def parts(self, text: str) -> list[str]:
        """Each place in a location by itself. "Town and Country, MO" is one, and so is the area "Perth and Kinross"."""
        text, start, out = text[:READ], 0, []
        whole = [m.span() for m in self.map.with_and.finditer(text)] if self.map else []
        for between in NEXT_PLACE.finditer(text):
            if not any(a <= between.start() < b for a, b in whole):
                out.append(text[start : between.start()])
                start = between.end()
        return [*out, text[start:]]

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
                towns = tuple(self.map.named.get(alike(text), ()))
                start, end = words[at].start(), words[at + many - 1].end()
                is_area, guess = self.as_area(text, part, start, end)
                if is_area or towns:
                    break
            joined = at > 0 and not part[words[at - 1].end() : words[at].start()].strip()
            said.append(Said(text, towns, is_area, joined, guess))
            at += many
        return said

    def as_area(self, text: str, part: str, start: int, end: int) -> tuple[bool, bool]:
        """Whether these words of a location are a country or a state, and whether that is only a guess.

        A state's code is one only where an address has it, as many are words too: "Boston OR Leeds", "ON SITE".
        """
        if len(text) > 3 or WHOLE.fullmatch(text):  # Bern is a canton and a town, and says too little by itself
            a_state = alike(text) in self.states and not (self.map and self.map.named.get(alike(text)))
            return a_state or bool(area(text)), False  # "D.C." as well
        own = text.isupper() and alike(text) in self.states
        if not own and not area(text):
            return False, False
        if AFTER_CODE.match(part, end):
            return True, False
        likely = text not in WORDS_TOO or part[:start].rstrip().endswith(",")
        if COUNTRY_NEXT.match(part, end):
            return True, not likely
        guess = own and text not in WORDS_TOO and part[:start].rstrip().endswith(",")
        return guess, guess

    def fits(self, town: Town, said: list[Said], at: int, told: Told) -> bool:
        """Whether a name in a job's location can be this town: by what stands around it, or else by the job board.

        With neither it can be any town of that name, unless a far larger place has it, or a state.
        """
        if (around := self.where(town, said, at, told)) is None:
            return False
        a_word = alike(said[at].words) in WORDS
        if a_word and (said[at].joined or not any(one.is_area for one in said[at + 1 : at + 2])):
            return False
        by_state = (
            self.country in places.STATE_CODES
        )  # where every address has one. A Swiss one can leave the canton out
        its_state = any(self.states.get(alike(one.words)) == town.state for one in around) if by_state else bool(around)
        if its_state or self.in_its_area(town, said, at):
            return True
        by_board = self.by_board(town, said[at], told)
        if by_board is not None and not a_word:
            return by_board
        a_state_too = said[at].is_area and alike(said[at].words) not in (STATES_TOO if at else A_TOWN_TOO)
        return not (town.larger or a_state_too or a_word)

    def by_board(self, town: Town, name: Said, told: Told) -> bool | None:
        """Whether the job board puts a name in this town, or None when it does not say.

        An address of the board's that has the same name decides: "Boston, Massachusetts, United States". Otherwise its
        countries do, for a name that is in more than one: an employer in San Francisco can hire for Guiseley.
        """
        if (town, name.is_area) not in told.before:
            same = [(said, at) for said in told.parts for at, one in enumerate(said) if town in one.towns]
            if same and not name.is_area:
                found: bool | None = any(
                    self.where(town, said, at) is not None and self.country in (countries(said) or {self.country})
                    for said, at in same
                )
            elif not told.homes:
                found = None
            elif self.country in told.homes:
                found = None if town.larger == self.code or name.is_area else True
            else:
                found = False if town.abroad or name.is_area else None
            told.before[town, name.is_area] = found
        return told.before[town, name.is_area]

    def in_its_area(self, town: Town, said: list[Said], at: int) -> bool:
        """Whether the area that tells this town from others of its name stands after it: "Newport (Isle of Wight)"."""
        if not town.area:
            return False
        wanted = as_read(town.area)
        after = " ".join(alike(one.words) for one in said[at + 1 : at + 2 + wanted.count(" ")])
        return after.replace(" and ", " ").startswith(wanted.replace(" and ", " "))

    def where(
        self, town: Town, said: list[Said], at: int, told: Told | None = None, yours: bool = False
    ) -> list[Said] | None:
        """The countries and states around a name that say where it is, or None when they put it elsewhere.

        The one after it counts, or else those before it: "US-MA-Boston". A job is lost by None, so only what is surely
        of the same address gives it. With `yours`, for a name in `commutable`, whatever contradicts the town does.
        """
        after, end, sure, county = at + 1, min(len(said), at + 1 + LONGEST_ADDRESS), True, False
        while after < end and not said[after].is_area:
            # The end of a longer name, "office", the town's own name again, or its county: "Brighton Beach, NY",
            # "Hamburg, Hamburg", "Portland, Multnomah County, OR", "Newcastle, County Down".
            then = next((alike(one.words) for one in said[after + 1 : after + 2] if one.joined), "")
            county = county or then == "county"
            same = said[after].joined or town in said[after].towns or then == "county"
            same = same or (bool(then) and alike(said[after].words) in ("county", "co"))
            if said[after].towns and not same and alike(said[after].words) not in WORDS:
                break  # another town, so what stands after it says nothing of this one
            sure = sure and same  # a name on no list is its region, or a town abroad: "London, Dublin, Ireland"
            after += 1
        around = [said[after]] if after < len(said) and self.says_where(said, after, town) else []
        if not around and at <= LONGEST_ADDRESS and all(one.is_area for one in said[:at]):
            around = [one for i, one in enumerate(said[:at]) if self.says_where(said, i, town)]
        if all(self.holds(one.words, town) for one in around):
            return around
        own = any(alike(one.words) in self.states for one in around)
        # An employer in Edinburgh can put it in England. Such a state only tells towns of one name apart.
        a_slip = own and self.country not in places.STATE_CODES and len(said[at].towns) == 1
        if a_slip or (not yours and not (sure and not any(one.guess for one in around))):
            return []
        # "London, New York, USA" and "New York, Orange County, CA" are two places. "Bellevue, Washington, USA" is one, as
        # there is a Bellevue in that state.
        or_two = county or any(alike(one.words) in A_TOWN_TOO for one in around)
        if or_two and not yours and not any(is_in(said[at].words, one.words) for one in around):
            return []
        # Regions of other countries have codes too: MD is Madrid's in "Getafe, MD, Spain", and NH Haarlem's.
        # Where every address has a state, a code that is none of yours is abroad: "Vancouver, BC", for an American too.
        a_code = all(len(one.words) <= 3 and not WHOLE.fullmatch(one.words) for one in around)
        a_code = a_code and self.country not in places.STATE_CODES
        said_after = [area(one.words) for one in said[after + 1 :] if one.is_area]
        at_home = any(self.country in countries for countries in said_after) or bool(
            not said_after and told and told.homes == {self.country}
        )
        return [] if a_code and at_home and not own else None

    def says_where(self, said: list[Said], at: int, town: Town) -> bool:
        """Whether a name says where the town before it is.

        "Boston, New York" is two towns, and "Buffalo, New York" one. So is "Bellevue, Washington, United States". But
        "London, New York, NY", "London, Washington, DC" and "London, Singapore, Hong Kong" are more: what follows such a
        name is not the country that it is a state of.
        """
        one = said[at]
        if not one.is_area or alike(one.words) not in A_TOWN_TOO:
            return one.is_area
        after = next((other for other in said[at + 1 : at + 2] if other.is_area), None)
        if after and is_whole(after.words):
            return bool(area(after.words) & area(one.words)) or self.holds(one.words, town)
        state = self.states.get(alike(after.words)) if after else None
        its_own = bool(state) and any(t.state == state for t in one.towns)
        return not its_own and self.holds(one.words, town)

    def holds(self, words: str, town: Town) -> bool:
        """Whether a town is in this country or state. CA is both California and Canada."""
        state = self.states.get(alike(words))
        return state == town.state if state else self.country in area(words)


def countries(said: list[Said]) -> set[str]:
    """Every country that an address can be in, by the countries and states it names."""
    return {country for one in said if one.is_area for country in area(one.words)}


class Told:
    """Where the job board puts an employer: the names in each address, and the countries they are in."""

    def __init__(self, parts: list[list[Said]]) -> None:
        self.parts = parts
        self.homes = {country for said in parts for country in countries(said)}
        self.before: dict[tuple[Town, bool], bool | None] = {}  # what it says of each town, worked out once


@lru_cache(maxsize=4)
def _reach(country: str, code: str, middle: tuple[str, ...], distance: float) -> Reach:
    return Reach(country, code, [*middle], distance)


def reach(cfg: dict[str, Any]) -> Reach | None:
    """The towns that `commute_distance` adds to `commutable`, or None when it adds none: without it, or with no map."""
    distance = km(str(cfg.get("commute_distance") or ""))
    return _around(cfg, distance) if distance else None


def themselves(cfg: dict[str, Any]) -> Reach | None:
    """The towns in `commutable` alone, by any of their names: "Boston, Massachusetts" is "Boston, MA"."""
    return _around(cfg, 0) if cfg.get("commutable") else None


def _around(cfg: dict[str, Any], distance: float) -> Reach | None:
    country = str(cfg.get("country") or "United Kingdom")
    code = str(places.COUNTRIES.get(country, {}).get("code") or "")
    given = cfg.get("commutable") or []
    middle = (given,) if isinstance(given, str) else tuple(given)
    return _reach(country, code, middle, distance) if code and of(code) else None


def alone(names: list[str]) -> list[str]:
    """Each name without the state or area that a list of towns gives after it: Boston for "Boston, MA"."""
    return [n if n.lower().startswith("re:") else PARTED.split(n)[0] for n in names]


def forget() -> None:
    """Work everything out again, for a watcher whose places.toml has changed."""
    for kept in (area, is_whole, is_in, _reach):
        kept.cache_clear()


# ---------- the towns that setup asks for ----------


BOTH = 100  # kilometres: as far as anybody goes to work, so two towns this near can both be meant


class Known:
    """The towns of one country, for a question that asks for some of them. With no map of it, every name is taken."""

    def __init__(self, country: str) -> None:
        self.country = country
        code = str(places.COUNTRIES.get(country, {}).get("code") or "")
        self.map = of(code)
        self.reach = Reach(country, code, [], 0)

    @property
    def one_city(self) -> bool:
        """Whether the country is a single city, so that there is no town or distance to ask for."""
        return self.country == "Singapore"

    @property
    def names(self) -> list[str]:
        return self.map.listed if self.map else []

    def name(self, typed: str) -> str:
        """The town as it is listed, by any of its names, or "" when it is on no map."""
        said = self.reach.read(typed)
        town = self.reach.find(typed) if self.map else None
        whole = bool(town) and all(one.towns or one.is_area for one in said[:1])  # no other word stands before it
        return (self.map.called(town) or typed) if self.map and town and whole else ""

    def as_one(self, typed: str) -> str:
        """An answer with each town that has an "and" or an "or" in its own name put in quotes, as it is one."""
        if not self.map or not re.search(r"\s(?:and|or)\s", typed, re.I):
            return typed
        listed = "|".join(re.escape(name) for name in self.names if " and " in name)
        ones = f"(?:{listed})(?!\\w)|" if listed else ""
        quoted = r'"[^"]*"|\u201c[^\u201d]*\u201d'
        found = re.compile(rf"({quoted})|(?<!['\w])(?:{ones}{self.map.with_and.pattern})", re.I)
        return found.sub(lambda m: m[0] if m[1] else f'"{m[0]}"', typed)

    def within(self, town: str, state: str) -> str:
        """The town of this name in the state that is typed after it, as it is listed, or "" when it says no such thing.

        New York is a town too. It says where another one is only when the largest of that name is there, and so far
        away that nobody would mean both. So Buffalo is one, and "Boston, New York" and "Yonkers, New York" are two.
        """
        code = self.reach.states.get(alike(state)) or self.reach.states.get(alike(state.replace(".", "")))
        there = self.reach.find(f"{town}, {code}") if self.map and code else None
        if not self.map or not there or there.state != code:
            return ""
        too = self.reach.find(state) if len(state) != len(code) else None
        if too and too is not there and (there is not self.reach.find(town) or apart(there, too) <= BOTH):
            return ""
        return self.map.called(there)

    def joins(self, typed: str) -> bool:
        """Whether a comma after this belongs to the name, as in "Portland, OR"."""
        return alike(typed) in self.before_a_comma

    @cached_property
    def before_a_comma(self) -> frozenset[str]:
        """What stands before each comma in a town's name. Worked out once, as a paste asks for it at every comma."""
        return frozenset(name[: m.start()] for name in map(alike, self.names) for m in re.finditer(",", name))

    def closest(self, typed: str) -> str:
        """The town whose name is most like this one, or "" when none is."""
        its: dict[str, str] = {}
        for name in self.names:
            if name[:1].casefold() == typed[:1].casefold():
                its.setdefault(alike(PARTED.split(name)[0]), name)
        close = difflib.get_close_matches(alike(typed), its, 1, 0.75)
        return its[close[0]] if close else ""
