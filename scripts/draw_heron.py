#!/usr/bin/env python3
"""Draw the heron that opens a first setup, and write its frames to src/rolecrawl/data/heron.txt (decision 0091).

python3 scripts/draw_heron.py           write them
python3 scripts/draw_heron.py --show    print them instead, as letters

The bird has joints. Each frame poses it, and the shapes of that pose fill a small grid of pixels. So a change to how it
moves is a change to a pose, and nobody draws a frame by hand. A test compares the file with what this draws.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "src" / "rolecrawl" / "data" / "heron.txt"
ABOUT = """\
# The heron at the start of a first setup, drawn by scripts/draw_heron.py. Change that script, and never this file.
# Each frame is its time in milliseconds and then its rows, with one letter for each pixel:
# H the heron, D its shade, B its bill, G its near leg, g its far leg, R what the water mirrors, F the fish, S a splash,
# W and w bright and dim water, r and q bright and dim reeds, c the head of a reed, and . nothing.
"""

Point = tuple[float, float]

WIDE, HIGH = 64, 36  # pixels
PARTS = 8  # how many lines each row of pixels is measured on
SURFACE = 30  # the row of the water's surface
BED = 32.0  # where the feet stand
HIP = (21.0, 19.5)
NECK = 15.5  # how long the neck is, along its curve
LEG = 6.15  # each half of a leg
NEAR, FAR = (19.0, BED), (26.5, BED)  # the feet
FRAME = 80  # milliseconds
ROUND = 18.64  # seconds in which the wind and the water come round
BEGIN = 6.08  # where in that time the first pose is


def mix(a: float, b: float, share: float) -> float:
    return a + (b - a) * share


def between(a: Point, b: Point, share: float) -> Point:
    return mix(a[0], b[0], share), mix(a[1], b[1], share)


def ease(share: float) -> float:
    """The same way in the same time, with a slow start and a slow end."""
    share = min(max(share, 0.0), 1.0)
    return share * share * (3 - 2 * share)


def turn(point: Point, degrees: float, at: Point = (0.0, 0.0)) -> Point:
    """The point turned around the start, and then moved to `at`."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return at[0] + point[0] * c - point[1] * s, at[1] + point[0] * s + point[1] * c


def smooth(points: Sequence[Point], steps: int = 8, closed: bool = True) -> list[Point]:
    """A Catmull-Rom curve through the points."""

    def along(p: Sequence[Point], axis: int, t: float) -> float:
        a, b, c, d = (point[axis] for point in p)
        return 0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t**3)

    out, many = list[Point](), len(points)
    for n in range(many if closed else many - 1):
        around = [points[(n + k) % many if closed else min(max(n + k, 0), many - 1)] for k in (-1, 0, 1, 2)]
        out += [(along(around, 0, k / steps), along(around, 1, k / steps)) for k in range(steps)]
    return out if closed else [*out, points[-1]]


def spans(points: Sequence[Point], discs: Collection[tuple[Point, float]], y: float) -> Iterator[Point]:
    """From where to where the shape and the discs lie on this line, from left to right."""
    edges = pairwise([*points, *points[:1]])
    crossed = sorted(mix(a[0], b[0], (y - a[1]) / (b[1] - a[1])) for a, b in edges if (a[1] <= y) != (b[1] <= y))
    found = list(zip(crossed[::2], crossed[1::2], strict=True))
    for (x, middle), radius in discs:
        if abs(y - middle) < radius:
            half = math.sqrt(radius**2 - (y - middle) ** 2)
            found.append((x - half, x + half))
    start = end = -math.inf
    for left, right in sorted(found):
        if left > end:
            if end > start:
                yield start, end
            start, end = left, right
        end = max(end, right)
    if end > start:
        yield start, end


class Grid:
    """The pixels of a frame, each a letter."""

    def __init__(self) -> None:
        self.rows = [["."] * WIDE for _ in range(HIGH)]

    def put(self, at: Point, letter: str, only: str = "") -> None:
        """Set the pixel that this point is in. With `only`, just where one of those letters is."""
        x, y = math.floor(at[0]), math.floor(at[1])
        if 0 <= x < WIDE and 0 <= y < HIGH and (not only or self.rows[y][x] in only):
            self.rows[y][x] = letter

    def fill(
        self,
        points: Sequence[Point],
        letter: str,
        discs: Collection[tuple[Point, float]] = (),
        least: float = 0.5,
        only: str = "",
    ) -> set[tuple[int, int]]:
        """Fill a shape and these discs. A pixel belongs to them when this share of it is covered."""
        got = set()
        for y in range(HIGH):
            covered = [0.0] * WIDE
            for part in range(PARTS):
                for left, right in spans(points, discs, y + (part + 0.5) / PARTS):
                    for x in range(max(math.floor(left), 0), min(math.ceil(right), WIDE)):
                        covered[x] += (min(right, x + 1) - max(left, x)) / PARTS
            for x, share in enumerate(covered):
                if share >= least:
                    self.put((x, y), letter, only)
                    got.add((x, y))
        return got

    def line(self, a: Point, b: Point, letter: str) -> None:
        steps = max(*(abs(math.floor(b[axis]) - math.floor(a[axis])) for axis in (0, 1)), 1)
        for n in range(steps + 1):
            self.put(between(a, b, n / steps), letter)

    def tidy(self) -> None:
        """Take off single pixels that stick out of the bird, and fill single gaps in it."""
        for y in range(HIGH):
            for x in range(WIDE):
                beside = ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
                near = sum(0 <= i < WIDE and 0 <= j < HIGH and self.rows[j][i] != "." for i, j in beside)
                if self.rows[y][x] == "H" and near <= 1:
                    self.rows[y][x] = "."
                elif self.rows[y][x] == "." and near == 4:
                    self.rows[y][x] = "H"


# ---------- the bird, measured from its hip ----------

BODY = [
    *((6.3, -5.6), (2.5, -5.9), (-2.5, -4.4), (-7.5, -0.8), (-12.5, 3.6)),
    *((-7.5, 3.4), (-3.0, 3.6), (1.5, 3.6), (5.3, 1.8), (7.6, -1.6)),
]
WING = [(3.6, -3.4), (-1.5, -3.2), (-6.5, -0.2), (-12.5, 3.6), (-6.5, 2.2), (-1.5, 2.0), (2.6, 0.6)]
SKULL = [(0.4, -2.2), (3.4, -1.6), (3.4, 1.7), (0.0, 1.8)]  # from the middle of the head, as the bill is
BILL = [(2.6, -1.7), (10.2, 1.1), (10.2, 1.7), (2.6, 1.7)]
HINGE = (2.4, 1.2)
CAUGHT = (".x.", "xxx", "...", "xxx", ".x.", "x.x")  # the fish across the bill, which hides its middle


@dataclass(frozen=True)
class Pose:
    head: Point  # from the hip
    nod: float  # how far the bill points down, in degrees
    lean: float  # of the body, in degrees
    low: float = 0.0  # how far the hip is under where it is when the bird stands
    neck: float = NECK  # less when it is folded, as part of it goes in among the feathers
    gape: float = 0.0  # how far the bill is open, in degrees
    held: str = ""  # the fish: "across" the bill, or "up" as it is tossed
    swallowed: float | None = None  # how far down the neck the fish is, from 0 to 1
    blinks: bool = False

    def towards(self, other: Pose, share: float) -> Pose:
        """The pose on the way from this one to the other."""
        share = ease(share)
        return Pose(
            between(self.head, other.head, share),
            mix(self.nod, other.nod, share),
            mix(self.lean, other.lean, share),
            mix(self.low, other.low, share),
            mix(self.neck, other.neck, share),
        )


STANDS = Pose((9.0, -15.2), 0.0, -4.0)  # as the mark does
WATCHES = Pose((10.5, -13.8), 14.0, 3.0)
AIMS = Pose((11.5, -11.2), 34.0, 11.0, 0.8, 14.0)
COILS = Pose((8.6, -10.4), 40.0, 13.0, 1.4, 12.6)
STRIKES = Pose((16.0, -2.4), 44.0, 24.0, 1.4, 13.0)
HITS = Pose((19.6, 4.6), 50.0, 32.0, 1.4)
LIFTS = Pose((14.0, -9.0), 10.0, 8.0, 0.4, 14.5)
TOSSES = Pose((8.8, -12.4), -36.0, -5.0)


def neck_curve(base: Point, head: Point, length: float) -> list[Point]:
    """The neck between two points. It keeps its length, so it folds into an S as they come closer."""
    dx, dy = head[0] - base[0], head[1] - base[1]
    far = math.hypot(dx, dy) or 0.01
    across = (-dy / far, dx / far)  # to the front, when the head is above

    def curve(bend: float) -> list[Point]:
        one, two = between(base, head, 0.30), between(base, head, 0.72)
        return smooth(
            [
                base,
                (one[0] + across[0] * bend, one[1] + across[1] * bend),
                (two[0] - across[0] * bend * 0.85, two[1] - across[1] * bend * 0.85),
                head,
            ],
            10,
            closed=False,
        )

    low, high = 0.0, 7.0
    for _ in range(18):
        bend = (low + high) / 2
        low, high = (bend, high) if sum(math.dist(a, b) for a, b in pairwise(curve(bend))) < length else (low, bend)
    return curve(low)


def draw_leg(grid: Grid, hip: Point, foot: Point, letter: str) -> None:
    dx, dy = foot[0] - hip[0], foot[1] - hip[1]
    long = math.hypot(dx, dy)
    side = math.sqrt(max(LEG**2 - (min(long, LEG * 2 - 0.01) / 2) ** 2, 0))
    joint = (hip[0] + dx / 2 - dy / long * side, hip[1] + dy / 2 + dx / long * side)  # a bird's points back
    grid.line(hip, joint, letter)
    grid.line(joint, foot, letter)
    for toe in (1, -1):
        grid.put((foot[0] + toe, foot[1]), letter)


def draw_bird(grid: Grid, pose: Pose) -> None:
    hip = (HIP[0], HIP[1] + pose.low)
    base, head = turn((5.0, -3.6), pose.lean, hip), (hip[0] + pose.head[0], hip[1] + pose.head[1])
    draw_leg(grid, turn((-0.5, 2.4), pose.lean, hip), FAR, "g")
    draw_leg(grid, turn((0.5, 2.6), pose.lean, hip), NEAR, "G")
    body = grid.fill([turn(p, pose.lean, hip) for p in smooth(BODY)], "H")
    grid.fill([turn(p, pose.lean, hip) for p in smooth(WING)], "D", only="H")

    discs, curve = list[tuple[Point, float]](), neck_curve(base, head, pose.neck)
    for n, at in enumerate(curve):
        up = n / (len(curve) - 1)
        radius = mix(2.3, 1.55, min(up * 1.8, 1))
        if pose.swallowed is not None:
            radius += 1.25 * math.exp(-(((1 - up - pose.swallowed) / 0.13) ** 2))
        discs.append((at, radius))
    neck, folded = grid.fill([], "H", discs), pose.neck < NECK - 1
    for x, y in neck if folded else ():  # a shadow where it folds over the body
        for i, j in ((x - 1, y), (x, y + 1)):
            if (i, j) in body - neck and y > base[1] - 2 and i < base[0]:
                grid.put((i, j), "D", only="H")
    grid.tidy()
    skull = draw_head(grid, head, pose)
    for x, y in skull if folded else ():  # and one under the head, where the neck is folded behind it
        for i, j in ((x, y + 1), (x - 1, y + 1), (x - 1, y)):
            if (i, j) in neck - skull and j > head[1] + 1:
                grid.put((i, j), "D", only="H")
    grid.tidy()


def draw_head(grid: Grid, head: Point, pose: Pose) -> set[tuple[int, int]]:
    """The head of the mark: round at the back, flat under the bill, with a hole for an eye. The pixels of its skull."""

    def on_bill(point: Point, opened: float) -> Point:
        moved = turn((point[0] - HINGE[0], point[1] - HINGE[1]), opened, HINGE)
        return turn(moved, pose.nod, head)

    disc = (turn((0.0, -0.1), pose.nod, head), 2.25)
    skull = grid.fill([turn(p, pose.nod, head) for p in SKULL], "H", [disc], 0.45)
    upper, lower = pose.gape * -0.55, pose.gape * 0.45
    grid.fill([on_bill(p, upper) for p in BILL], "B", least=0.45)
    grid.line(turn(HINGE, pose.nod, head), on_bill((9.6, 1.2), upper), "B")
    if pose.gape > 4:
        grid.line(turn(HINGE, pose.nod, head), on_bill((9.0, 1.4), lower), "B")
    grid.put(turn((0.7, -0.5), pose.nod, head), "D" if pose.blinks else "E")
    if pose.held == "across":
        x, y = on_bill((7.6, 1.2), 0)
        stamp(grid, CAUGHT, (x - 1, y - 2), "F")
    elif pose.held == "up":  # it goes down head first
        for n in range(5):
            x, y = on_bill((5.0 + n, 0.6), 0)
            for i in (0, 1) if 0 < n < 4 else (0,):
                grid.put((x + i, y), "F")
    return skull


def stamp(grid: Grid, picture: Sequence[str], at: Point, letter: str) -> None:
    for j, row in enumerate(picture):
        for i, cell in enumerate(row):
            if cell == "x":
                grid.put((at[0] + i, at[1] + j), letter)


# ---------- the water, the reeds and the fish ----------

# Each reed: its column, its top, its letter, and whether it has a head.
REEDS = (
    *((2, 19, "q", False), (4, 11, "r", True), (7, 21, "r", False)),
    *((56, 20, "q", False), (58, 14, "r", True), (61, 9, "q", True), (62, 18, "r", False)),
)
# Each row of ripples: how far under the surface, how far apart, how long, how often they pass in a round, and the start.
RIPPLES = ((2, 21, 4, -2, 3), (4, 27, 6, 1, 11), (5, 18, 3, -1, 7))
SWIMS = (".xxx..x", "x.xxxxx", ".xxx..x"), (".xxx.x.", "x.xxxx.", ".xxx.x.")  # to the left, and it beats its tail
# Each drop of the splash: how far from the bill it starts, and how fast it goes across and down.
DROPS = (
    *((-0.7, -0.91, -2.23), (-1.71, 0.09, -2.74), (-1.77, 0.02, -3.33), (-0.27, -1.12, -3.24)),
    *((-0.3, 0.85, -3.18), (-1.11, 0.33, -1.69), (0.31, -0.27, -1.64), (-1.81, 0.93, -2.88)),
    *((-1.42, -0.99, -2.84), (1.26, -0.83, -2.35), (0.56, -0.33, -2.41), (-1.75, -1.15, -3.03)),
    (0.72, -0.19, -2.83),
)


@dataclass
class Water:
    """What moves in the water, frame by frame."""

    fish: float | None = WIDE + 1.0  # its column, until it is caught
    speed: float = -1.25
    ring: float | None = None  # how long ago the bill broke the surface, in frames
    drops: tuple[tuple[float, float, float, float], ...] = ()  # where each is, and how fast it goes

    def moves(self, frames: float) -> None:
        if self.fish is not None:
            self.fish += self.speed * frames
        if self.ring is not None:
            self.ring += frames
        fallen = ((x + dx * frames, y + dy * frames, dx, dy + 0.55 * frames) for x, y, dx, dy in self.drops)
        self.drops = tuple(drop for drop in fallen if drop[1] < SURFACE)


def draw_reeds(grid: Grid, seconds: float) -> None:
    """The wind moves the tops, and the feet stay."""
    for x, top, letter, headed in REEDS:
        wind = math.sin(seconds * math.tau * 3 / ROUND + x * 0.08) * 1.3
        bends = [x + round(wind * ((SURFACE - y) / (SURFACE - top)) ** 2) for y in range(top, SURFACE)]
        for y, column in enumerate(bends, top):
            grid.put((column, y), letter)
        if headed:
            for y in range(top + 1, top + 6):
                grid.put((bends[3], y), "c")
                grid.put((bends[3] + 1, y), "c")
            grid.put((bends[3], top), letter)
            if bends[6] != bends[3]:
                grid.put((bends[3], top + 6), letter)


def draw_water(grid: Grid, seconds: float, bird: Grid, water: Water, spot: float) -> None:
    for x in range(WIDE):  # the surface: bright dashes that drift
        grid.put((x, SURFACE), "W" if (x + int(seconds * 55 / ROUND)) % 11 < 6 else "w")
    for under, gap, size, times, start in RIPPLES:
        for x in range(WIDE):
            if (x + start + int(seconds * gap * times / ROUND)) % gap < size:
                grid.put((x, SURFACE + under), "w")
    for y in range(SURFACE + 1, HIGH):  # what stands above is seen in it, broken up
        off = round(0.8 * math.sin(seconds * math.tau * 9 / ROUND + y * 1.7))
        for x in range(max(off, 0), min(WIDE + off, WIDE)):
            if (y + x) % 2 == 0 and bird.rows[2 * SURFACE - y][x - off] in "HDBGg":
                grid.put((x, y), "R")
    if water.ring is not None and (far := 2 + water.ring * 1.5) < 17:  # a ring goes out from where the bill went in
        for side in (-1, 1):
            for k in range(3 if far < 9 else 2):
                grid.put((spot + side * (far + k), SURFACE), "S")
                if far < 8:
                    grid.put((spot + side * (far + k - 1), SURFACE + 1), "S")


def frame(pose: Pose, seconds: float, water: Water, spot: float) -> list[str]:
    """The whole picture, as its rows."""
    grid, bird = Grid(), Grid()
    draw_reeds(grid, seconds)
    draw_bird(bird, pose)
    draw_water(grid, seconds, bird, water, spot)
    if water.fish is not None:
        stamp(grid, SWIMS[int(seconds * 8 + SURFACE + 2) % 2 == 0], (water.fish, SURFACE + 2), "F")
    for y, row in enumerate(bird.rows):
        for x, letter in enumerate(row):
            if letter != ".":
                mirrored = y > SURFACE and letter in "Gg"  # the legs, seen through the water
                grid.rows[y][x] = "R" if mirrored else "." if letter == "E" else letter
    for drop in water.drops:
        grid.put(drop[:2], "S")
    return ["".join(row) for row in grid.rows]


# ---------- what it does ----------


def poses() -> Iterator[tuple[str, Pose]]:
    """Each pose in turn, one for each 80 milliseconds, and the part it belongs to."""
    for n in range(7):
        yield "aim", STANDS.towards(WATCHES, n / 6)
    for n in range(9):
        yield "aim", WATCHES.towards(AIMS, n / 8)
    for n in range(6):
        yield "aim", AIMS.towards(COILS, n / 5)
    yield "aim", COILS
    for _ in range(3):
        yield "wait", COILS
    yield from (("strike", STRIKES), ("hit", HITS), ("hit", HITS), ("hit", HITS))
    for n in range(6):
        yield "lift", replace(HITS.towards(LIFTS, (n + 1) / 6), held="across", gape=6)
    for _ in range(5):
        yield "swallow", replace(LIFTS, held="across", gape=6)
    for n in range(5):
        held, gape = ("across", 8) if n < 2 else ("up", 26)
        yield "swallow", replace(LIFTS.towards(TOSSES, (n + 1) / 5), held=held, gape=gape)
    yield "swallow", replace(TOSSES, held="up", gape=22)
    for n in range(11):
        yield "swallow", replace(TOSSES.towards(STANDS, (n - 3) / 7), swallowed=0.04 + n * 0.095, blinks=n in (2, 3))
    yield "stand", STANDS


FIRST = 7  # the pose that the film opens with, as the fish has to come nearer first
SLOW = ("aim", "swallow")  # the parts that are shown at twice their speed, so with every second pose


def film() -> list[tuple[int, list[str]]]:
    """Every frame: how long it stays, in milliseconds, and its rows."""
    out, water, seconds, spot, before, nth = list[tuple[int, list[str]]](), Water(), BEGIN, 0.0, "", 0
    for n, (part, pose) in enumerate(poses()):
        nth = nth + 1 if part == before else 0
        long = FRAME // 2 if part == "strike" or (part == "hit" and not nth) else FRAME
        if pose == COILS:
            water.speed = -0.12
        if part == "hit" and not nth:
            spot = HIP[0] + 25
            water.fish, water.ring = None, 0.0
            water.drops = tuple((spot + x, SURFACE - 1.0, dx, dy) for x, dx, dy in DROPS)
        if (part, nth) in (("lift", 1), ("lift", 3), ("swallow", 2)):  # one drop falls off the fish
            head = (HIP[0] + pose.head[0], HIP[1] + pose.low + pose.head[1])
            water.drops += ((head[0] + 7, head[1] + (5 if part == "swallow" else 4), 0.0, 0.2),)
        water.moves(long / FRAME)
        if n >= FIRST and (part not in SLOW or nth % 2):
            out.append((long, frame(pose, seconds, water, spot)))
        seconds, before = seconds + long / 1000, part
    return out


def text(frames: list[tuple[int, list[str]]]) -> str:
    return ABOUT + "".join(f"\n{long}\n" + "\n".join(rows) + "\n" for long, rows in frames)


def main() -> None:
    if sys.argv[1:] not in ([], ["--show"]):
        sys.exit(__doc__)
    drawn = text(film())
    if sys.argv[1:]:
        sys.stdout.write(drawn)
    else:
        FILE.write_text(drawn, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
