#!/usr/bin/env python3
"""Make the lists of towns in src/rolecrawl/data/towns/ from GeoNames, one for each country in places.toml.

python3 scripts/build_towns.py FOLDER

FOLDER holds three files from https://download.geonames.org/export/dump/: cities500.zip, admin1CodesASCII.txt and
admin2Codes.txt. This fetches nothing. GeoNames is licensed under CC BY 4.0, and docs/data-sources.md credits it.
"""

from __future__ import annotations

import re
import sys
import zipfile
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from rolecrawl import places, towns  # noqa: E402 - the package is found through the line above

PEOPLE = 1000  # a smaller place is left out
WELL_KNOWN = 50_000  # a town of this many people has all its other names, such as Cologne for Köln
FAR_LARGER = 50  # how many times as many people another place has, for the name alone to mean that one
A_PART = "PPLX"  # and for a part of a city, which comes after every town
BROKEN = re.compile(r"\s*DUPLICATE OF\b.*")  # a note that someone left in a name
GONE = ("PPLH", "PPLQ", "PPLW", "PPLCH")  # GeoNames's codes for a place that nobody lives in now, or under that name


class Place(NamedTuple):
    people: int
    name: str
    code: str  # the country's
    north: str
    east: str
    first: str  # GeoNames's codes of its state or region, and of the county or district in that
    second: str
    others: list[str]
    also: list[str]  # its names in the other languages of the place, which are no less its own
    is_part: bool


def read(folder: Path) -> Iterator[Place]:
    """Every town in the world with enough people, from GeoNames's own columns."""
    with zipfile.ZipFile(folder / "cities500.zip") as whole:
        text = whole.read("cities500.txt").decode("utf-8")
    for line in text.rstrip("\n").split("\n"):
        f = line.split("\t")
        if int(f[14] or 0) >= PEOPLE and f[7] not in GONE:
            north, east = f"{float(f[4]):.3f}", f"{float(f[5]):.3f}"
            name, *also = re.split(r"\s*/\s*", BROKEN.sub("", f[1]).strip())  # "Arrasate / Mondrag\u00f3n" has two
            if also and ("(" in name or f[7] == A_PART):  # "Zürich (Kreis 11) / Oerlikon" is Oerlikon to everybody
                name, also[0] = also[0], name
            yield Place(int(f[14]), name, f[8], north, east, f[10], f[11], f[3].split(","), also, f[7] == A_PART)


def names(file: Path) -> dict[str, str]:
    """GeoNames's regions or districts by their code, such as GB.ENG."""
    return dict(line.split("\t")[:2] for line in file.read_text(encoding="utf-8").splitlines())


def other_names(place: Place) -> list[str]:
    """What else a town is called, in our letters. A code such as an airport's is no name.

    A smaller town has only the start of its full name, as people write it: Bexhill for Bexhill-on-Sea.
    """
    key = towns.as_read(place.name)
    found = {
        n: towns.as_read(n)
        for n in place.others
        if len(n) >= 4 and n[0].isupper() and not n.isupper() and all(ord(c) < 0x250 for c in n)
    }
    found |= {n: towns.as_read(n) for n in place.also}
    return sorted(
        n
        for n, other in found.items()
        if other != key and (n in place.also or place.people >= WELL_KNOWN or key.startswith(f"{other} "))
    )


def state_of(place: Place, region: str, codes: dict[str, str]) -> str:
    """The code of a town's state as an address has it, in a country whose addresses do."""
    return place.first if place.first in codes.values() else codes.get(towns.alike(region), "")


def rows(
    found: list[Place],
    country: str,
    same: dict[str, dict[str, int]],
    first: dict[str, str],
    second: dict[str, str],
) -> Iterator[str]:
    """A country's towns as lines of the list, the largest first."""
    codes = towns.states(country)
    alone = Counter(towns.as_read(p.name) for p in found)
    said: set[tuple[str, str]] = set()
    for p in sorted(found, key=lambda p: (p.is_part, -p.people, p.name, p.north)):
        key = towns.as_read(p.name)
        region = first.get(f"{p.code}.{p.first}", "")
        district = second.get(f"{p.code}.{p.first}.{p.second}", "")
        state = state_of(p, region, codes) if codes else ""
        most = max(same[key], key=lambda code: same[key][code])
        larger = most if same[key][most] >= FAR_LARGER * p.people else ""
        short = [towns.as_read(n) for n in other_names(p) if key.startswith(f"{towns.as_read(n)} ")]
        abroad = any(set(same.get(name, {})) - {p.code} for name in (key, *short))
        area = ""
        told_by = "" if p.code == "GB" else state  # an address in the UK has the county, and seldom England or Wales
        if (key, told_by) in said or (larger and not told_by):
            area = district if state or (key, region) in said else region
        said |= {(key, told_by), (key, area)}
        others = "|".join(other_names(p)) if alone[key] == 1 else ""
        yield "\t".join((p.name, state, area, p.north, p.east, larger or "+" * abroad, others)).rstrip("\t")


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(str(__doc__))
    folder = Path(sys.argv[1])
    first, second = names(folder / "admin1CodesASCII.txt"), names(folder / "admin2Codes.txt")
    of: dict[str, list[Place]] = defaultdict(list)
    same: dict[str, dict[str, int]] = defaultdict(dict)  # the people of the largest place with each name, by country
    for place in read(folder):
        of[place.code].append(place)
        its = same[towns.as_read(place.name)]
        its[place.code] = max(its.get(place.code, 0), place.people)
    for country, entry in places.COUNTRIES.items():
        lines = list(rows(of[entry["code"]], country, same, first, second))
        path = ROOT / "src/rolecrawl" / towns.file(entry["code"])
        path.parent.mkdir(exist_ok=True)
        path.write_text("\n".join([*towns.HEAD, *lines, ""]), encoding="utf-8", newline="\n")
        print(f"{country}: {len(lines):,} towns, {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
