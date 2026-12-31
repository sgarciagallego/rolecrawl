"""One question of setup to a page, drawn again in its place at each key (decision 0090).

A page is a label and what takes the answer: a box, a list to pick one from, check boxes, or check boxes that you can add
to. The keys at the foot say what each does there. Enter gives the answer to `read`, which returns it as the settings
hold it, or raises ValueError with what to do instead, as for asking.ask. The same questions can be asked line by line
in asking.py, which is what a screen reader gets.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from .asking import BackError
from .colours import BOLD, CYAN, EXAMPLE, GREEN, GREY, HERE, RED, YELLOW
from .screen import RESIZED, STOP, Pasted, Screen, cells, clip, laid, wrapped
from .typing_box import Box, Words, alike

INDENT = 9  # where the question starts, and everything under it, as in Astro's setup
MARGIN = INDENT - 2  # where the pointer goes, so that what it points at stays in line with the question
LONGEST_TAG = 4  # letters, so that its box is two columns from the question
WINDOW = 9  # how many options show at once
LISTED = 7  # how many suggestions do
SPACE = "{} is not selected. Press Space to select it, or Enter to go on without it."
NAMED = 3  # how many lines of a paste that were left out are named
MOST_PASTED = 200  # pieces of a paste: "Austin, TX, USA" is three. More is the wrong clipboard, and would take minutes


class DoubtError(ValueError):
    """For `named` of a Tick: why an answer may be a slip. The same one given again is taken, as `names` has it.

    {key} in it stands for the key to press again.
    """

    def __init__(self, why: str, names: Sequence[str]) -> None:
        super().__init__(why)
        self.names = names


class Body(NamedTuple):
    """What a page shows under its label."""

    lines: list[str]
    row: int  # the one you are on
    column: int | None = None  # of the cursor, when something is typed there


@dataclass(frozen=True)
class Option:
    """One answer to pick."""

    value: str
    label: str
    group: str = ""  # the heading it is under
    note: str = ""  # shown while you are on it
    warns: bool = False  # whether the note is a warning


@dataclass
class Page:
    """A question, with the box or the list that takes its answer."""

    tag: str  # its short name, in the box on the left
    label: str
    read: Callable[[Any], Any] = lambda answer: answer
    hint: str = ""
    step: str = ""  # such as "Step 2 of 8"
    enter: str = "Next"
    back: bool = True  # whether a question comes before it
    wait: Callable[[Any], str] = lambda _: ""  # what to say while `read` takes its time with an answer, or ""
    busy: str = field(default="", init=False)  # what is said now

    def ask(self, screen: Screen) -> Any:
        """The answer, as `read` returns it. BackError holds what was answered so far, for when they return."""
        error = ""
        while True:
            if box := self.box():
                box.look()
            if not screen.waiting:  # when more is typed already, the page is drawn after it
                screen.draw(*self.fitted(screen, error))
            key = screen.key()
            if not isinstance(key, Pasted):
                if key == STOP:
                    screen.leave(self.head(screen, "left"))
                    raise KeyboardInterrupt
                nowhere = key == "esc" and not self.back and not (box and box.menu)  # there is no page before this one
                if key == RESIZED or nowhere:
                    continue
            try:
                error = ""
                if isinstance(key, Pasted):
                    self.paste(key)
                elif self.act(screen, key):
                    return self.taken(screen)
            except ValueError as e:
                error = str(e)

    def taken(self, screen: Screen) -> Any:
        """What `read` makes of the answer. The page says what goes on while that takes its time, and Ctrl+C stops it."""
        answer = self.answer()
        self.busy = self.wait(answer)
        if not self.busy:
            return self.read(answer)
        try:
            screen.draw(self.fitted(screen, "")[0])
            with screen.working():
                return self.read(answer)
        except KeyboardInterrupt:
            screen.leave(self.head(screen, "left"))
            raise
        finally:
            self.busy = ""

    def fitted(self, screen: Screen, error: str) -> tuple[list[str], tuple[int, int] | None]:
        """The page and its cursor, with as many options as leave it shorter than the window. In a very low one, a part."""
        top, foot = self.head(screen), self.foot(screen)
        under = [screen.look.paint(line, RED) for line in indented(f"▶ {error}", screen)] if error else []
        for window, end in [*((n, foot) for n in range(WINDOW, 0, -1)), (1, [])]:
            body, start = self.body(screen, window), 0
            lines = [*top, *body.lines, *under, *end]
            if screen.rows(lines) < screen.height:
                break
        else:  # the question, the row you are on, and why an answer was refused
            most = max(2, screen.height - 2 - screen.rows(top))
            under = under if len(under) <= most else [under[0], *under[1 - most :]]  # its end says what to do
            room = max(1, screen.height - 1 - screen.rows([*top, *under]))
            start = max(0, body.row - room + 1)
            lines = [*top, *body.lines[start : start + room], *under]
        return lines, None if body.column is None else (len(top) + body.row - start, body.column)

    def head(self, screen: Screen, state: str = "now") -> list[str]:
        """The tag and the label, with the hint under it. A tick shows that it is done."""
        paint = screen.look.paint
        tag = {
            "now": paint(f" {self.tag} ", HERE),
            "done": f"{paint('✓', GREEN)} {paint(self.tag, GREY)}",
            "left": f"  {paint(self.tag, GREY)}",
        }[state]
        first, *rest = indented(self.label, screen)
        if state == "now":
            first, rest = paint(first.strip(), BOLD), [paint(line, BOLD) for line in rest]
            rest += [paint(line, GREY) for line in indented(self.hint, screen)] if self.hint else []
        return [f" {tag}{' ' * max(1, INDENT - 3 - len(self.tag))}{first.strip()}", *rest]

    def foot(self, screen: Screen) -> list[str]:
        """Which step it is, and what the keys do now, with a dot between them."""
        paint, lines, used = screen.look.paint, [""], 0
        if self.busy:
            return ["", *(paint(line, GREY) for line in indented(self.busy, screen))]
        for key, does in [(self.step, ""), *self.keys()]:
            size = len(f"{key} {does}".strip())
            if not size:
                continue
            if used and INDENT + used + 3 + size > screen.width:  # a key stays beside what it does
                lines, used = [*lines, ""], 0
            shown = f"{paint(key, BOLD)} {paint(does, GREY)}" if does else paint(key, GREY)
            lines[-1] += paint(" • ", GREY) * bool(used) + shown
            used += size + 3 * bool(used)
        return ["", *(" " * INDENT + line for line in lines)]

    def keys(self) -> list[tuple[str, str]]:
        """The keys that do something now, but for the arrows on a list, which anybody tries first.

        Those that come and go are last, so that the others stay where they are.
        """
        box = self.box()
        closes = bool(box and box.menu)
        esc = [("Esc", "Close list")] if closes else [("Esc", "Back")] if self.back else []
        tab = [("↑↓", "Move")] if closes else [("Tab", box.tab)] if box and box.tab else []
        return [("Enter", (box and box.enter) or self.enter), *esc, ("Ctrl+C", "Cancel"), *tab]

    def finished(self, screen: Screen, shown: str) -> list[str]:
        """The question as it stays on the screen, with its answer."""
        return self.head(screen, "done") + [screen.look.paint(line, CYAN) for line in indented(shown, screen)]

    # What each kind of page does in its own way.

    def box(self) -> Box | None:
        """The box that is being typed in, if any."""
        return None

    def body(self, screen: Screen, window: int) -> Body:
        """What is under the label, with this many options at most."""
        raise NotImplementedError

    def press(self, key: str) -> bool:
        """Do what a key does. True when it gives the answer."""
        raise NotImplementedError

    def act(self, screen: Screen, key: str) -> bool:  # noqa: ARG002, only a page that shows another needs the screen
        """As press, for a key that takes more than the page itself."""
        return self.press(key)

    def paste(self, text: str) -> None:
        """Take pasted text, all at once. In a box for one answer, a line break in it is a space."""
        if box := self.box():
            box.insert(" ".join(text.splitlines()))

    def answer(self) -> Any:
        raise NotImplementedError


def indented(text: str, screen: Screen) -> list[str]:
    return [" " * INDENT + line for line in wrapped(text, screen.width - INDENT)]


def suggestions(box: Box, screen: Screen, left: int, taken: int) -> list[str]:
    """The open list, right under what is typed, as it belongs to it. The pointer is at `left`, the names two after it.

    It is quieter than what is typed, so that the two are not read as one list.
    """
    if not box.menu:
        return []
    paint = screen.look.paint
    most = max(3, min(LISTED, screen.height - taken - 8))
    start = max(0, min(box.on - most // 2, len(box.menu) - most))
    rest, room, lines = len(box.menu) - start - most, screen.width - left - 2, []
    for n, name in enumerate(box.menu[start : start + most], start):
        text = clip(box.ends.called(name), room)
        lines.append(f"{paint('›', CYAN)} {paint(text, CYAN)}" if n == box.on else f"  {paint(text, GREY)}")
    above = [paint(f"  ↑ {start} more", GREY)] if start else []
    below = [paint(f"  ↓ {rest} more", GREY)] if rest > 0 else []
    return [" " * left + line for line in (*above, *lines, *below)]


@dataclass
class Line(Page):
    """One box for one answer. A secret one shows a star for each letter."""

    ends: Words = field(default_factory=Words)
    start: str = ""
    example: str = ""  # shown while the box is empty. Enter does not give it
    secret: bool = False

    def __post_init__(self) -> None:
        self.typed = Box(self.ends, self.start)

    def box(self) -> Box | None:
        return self.typed

    def body(self, screen: Screen, window: int) -> Body:  # noqa: ARG002, a box has no options to leave out
        box, paint, room = self.typed, screen.look.paint, screen.width - INDENT - 1
        typed = "*" * len(box.text) if self.secret else box.text
        whole = typed + ("" if self.secret else box.grey)
        if not box.text:
            example = " " * INDENT + paint(clip(self.example, room), EXAMPLE)
            return Body([example, *suggestions(box, screen, MARGIN, 2)], 0, INDENT)
        lines, row, column = [], 0, INDENT
        for n, (a, b) in enumerate(laid(whole + " ", room)):
            own = max(min(len(typed), b), a)
            grey = whole[own:b]
            lines.append(" " * INDENT + whole[a:own] + (paint(grey, EXAMPLE) if grey else ""))
            if a <= box.at < b:
                row, column = n, INDENT + cells(typed[a : box.at])
        return Body(lines + suggestions(box, screen, MARGIN, len(lines) + 1), row, column)

    def press(self, key: str) -> bool:
        if self.typed.press(key):
            return False
        if key == "esc":
            raise BackError("" if self.secret else self.typed.text.strip())
        return key == "enter"

    def answer(self) -> str:
        return self.typed.text.strip()


@dataclass
class FindLine(Line):
    """A box, and under it a row that looks for the answer and lists what it finds."""

    row: str = ""  # what the row says
    note: str = ""  # shown while you are on it
    looking: str = ""  # what is said while it looks
    # The options to pick from, and what else to say above them. ValueError with what to do when there is none.
    find: Callable[[], tuple[Sequence[Option], str]] = lambda: ([], "")

    def __post_init__(self) -> None:
        super().__post_init__()
        self.on_row = False

    def box(self) -> Box | None:
        return None if self.on_row else self.typed

    def keys(self) -> list[tuple[str, str]]:
        keys = super().keys()
        return [("Enter", "Look"), *keys[1:]] if self.on_row else keys

    def body(self, screen: Screen, window: int) -> Body:
        lines, at, column = super().body(screen, window)
        if self.typed.menu:  # the names that Tab offers are what the arrows move in
            return Body(lines, at, column)
        paint = screen.look.paint
        pointer = paint("›", CYAN) if self.on_row else " "
        lines = [*lines, "", f"{' ' * MARGIN}{pointer} {paint(self.row, CYAN) if self.on_row else self.row}"]
        if not self.on_row:
            return Body(lines, at, column)
        row = len(lines) - 1
        return Body([*lines, *(paint(line, GREY) for line in indented(self.note, screen) if self.note)], row, None)

    def press(self, key: str) -> bool:
        if not self.on_row:
            if key == "down" and not self.typed.menu:
                self.on_row = True
                return False
            return super().press(key)
        if key in ("up", "esc"):
            self.on_row = False
        elif len(key) == 1 and not key.isspace():  # typing starts in the box, wherever the mark is
            self.on_row = False
            self.typed.press(key)
        return False

    def paste(self, text: str) -> None:
        self.on_row = False
        super().paste(text)

    def act(self, screen: Screen, key: str) -> bool:
        if not (self.on_row and key == "enter"):
            return self.press(key)
        self.busy = self.looking
        try:
            screen.draw(self.fitted(screen, "")[0])
            with screen.working():
                options, said = self.find()
        except KeyboardInterrupt:
            screen.leave(self.head(screen, "left"))
            raise
        finally:
            self.busy = ""
        listed = Pick(self.tag, self.label, options=options, hint=said, step=self.step, enter=self.enter)
        try:
            chosen = listed.ask(screen)
        except BackError:
            return False
        self.on_row = False
        self.typed.clear()
        self.typed.put(chosen)
        return True


@dataclass
class Pick(Page):
    """A list to pick one from. With `other`, the last row is a box for a folder that is not listed."""

    options: Sequence[Option] = ()
    start: str = ""
    other: str = ""
    ends: Words = field(default_factory=Words)

    def __post_init__(self) -> None:
        values = [o.value for o in self.options]
        typed = self.start if self.other and self.start not in values else ""
        self.typed, self.at = Box(self.ends, typed), values.index(self.start) if self.start in values else 0
        self.at = len(values) if typed else self.at
        self.search = ""  # the start of a name, typed to go to it
        if not self.options and not self.other:
            raise ValueError(f"the page {self.tag} has nothing to pick from")

    @property
    def typing(self) -> bool:
        return self.at == len(self.options)

    def box(self) -> Box | None:
        return self.typed if self.typing else None

    def mark(self, n: int, screen: Screen) -> str:
        """What is before the label of an option: the pointer and the mark, as wide as MARGIN and four more."""
        return " " * INDENT + (screen.look.paint("●", GREEN) if n == self.at else "○") + " "

    def body(self, screen: Screen, window: int) -> Body:
        lines, group, at, column = [], "", 0, None
        paint, count = screen.look.paint, len(self.options) + bool(self.other)
        start = max(0, min(self.at - window // 2, count - window))
        if start:
            lines += [paint(line, GREY) for line in indented(f"↑ {start} more", screen)]
        for n, option in enumerate(self.options[start : start + window], start):
            if option.group != group:
                group = option.group
                lines += ["", *(paint(line, BOLD) for line in indented(group, screen))]
            at = len(lines) if n == self.at else at
            lines.append(self.mark(n, screen) + clip(option.label, screen.width - INDENT - 2))
        if self.other and start + window >= count:
            row, end = self.other_row(screen)
            at, column = (len(lines), end) if self.typing else (at, None)
            lines.append(row)
            lines += suggestions(self.typed, screen, INDENT, len(lines) + 1) if self.typing else []
        if (rest := count - start - window) > 0:
            lines += [paint(line, GREY) for line in indented(f"↓ {rest} more", screen)]
        if not self.typing and (note := self.options[self.at].note):
            how = YELLOW if self.options[self.at].warns else GREY
            lines += ["", *(paint(line, how) for line in indented(note, screen))]
        return Body(lines, at, column)

    def other_row(self, screen: Screen) -> tuple[str, int]:
        """The row with the box, and the column of its cursor."""
        name = clip(self.other, max(screen.width - INDENT - 9, 0))
        text, grey, column = self.typed.in_a_row(screen.width - INDENT - 3 - len(name))
        end = screen.look.paint(grey, EXAMPLE) if grey else ""
        return f"{self.mark(len(self.options), screen)}{name} {text}{end}", INDENT + 3 + len(name) + column

    def press(self, key: str) -> bool:
        if self.typing and self.typed.press(key):
            return False
        if key == "esc":
            raise BackError(self.answer())
        if key in ("up", "left", "down", "right"):
            self.move(-1 if key in ("up", "left") else 1)
        elif len(key) == 1 and (
            not key.isspace() or self.search
        ):  # Space alone ticks nothing here, and changes nothing
            if self.other:  # typing starts in the box, wherever the mark is
                self.at = len(self.options)
                self.typed.press(key)
            else:
                self.find(key)
        return key == "enter"

    def paste(self, text: str) -> None:
        self.at = len(self.options) if self.other else self.at
        super().paste(text)

    def move(self, step: int) -> None:
        self.at, self.search = (self.at + step) % (len(self.options) + bool(self.other)), ""

    def find(self, letter: str) -> None:
        """To the first name that starts with the letters typed since the last move, or holds them."""
        names = [alike(o.label) for o in self.options]
        for wanted in (self.search + alike(letter), alike(letter).strip()):
            if not wanted:
                return
            starts = [n for n, name in enumerate(names) if name.startswith(wanted)]
            if found := starts or [n for n, name in enumerate(names) if wanted in name]:
                self.at, self.search = found[0], wanted
                return

    def answer(self) -> str:
        return self.typed.text.strip() if self.typing else self.options[self.at].value


@dataclass
class SoFar:
    """What the commas in the box of a Tick have ended, as long as nothing else has: "Leeds, UK" is read together."""

    typed: str = ""
    names: list[str] = field(default_factory=list)  # that it gave
    ticked: dict[str, bool] = field(default_factory=dict)  # and whether it put each on the list too
    left_off: set[str] = field(default_factory=set)  # what a paste gave that is on no map

    def whole(self, text: str) -> str:
        return f"{self.typed}, {text}" if self.typed else text

    def goes_on(self, text: str, names: Sequence[str]) -> None:
        self.typed, self.names = self.whole(text), list(names)


@dataclass
class Tick(Page):
    """Check boxes. With `named`, the last row is a box, and what is typed there becomes a check box too.

    So the row with the cursor in it takes text, and every other row is a check box, whoever wrote it: Space ticks it.
    """

    options: Sequence[Option] = ()
    start: Sequence[str] = ()  # the values that are ticked
    # What was typed, as it is listed: one name, or several. ValueError or DoubtError when it is not. With `as_one`,
    # all that is typed between commas is read together as it grows, and the names it gave before come with it.
    named: Callable[[str, Sequence[str]], Sequence[str]] | None = None
    as_one: bool = False  # whether what follows a comma can say more of what is before it, as in "Leeds, UK"
    joins: Callable[[str], bool] = lambda _: False  # whether a comma after this belongs to it, as in "Portland, OR"
    other: str = ""  # what the box is called
    another: str = ""  # and what it is called once something is listed above it, when that differs
    example: str = ""
    ends: Words = field(default_factory=Words)

    def __post_init__(self) -> None:
        listed = [o.value for o in self.options]
        self.options = [*self.options, *(Option(v, v) for v in self.start if v not in listed)]
        self.ticked, self.at, self.typed, self.doubted = set(self.start), 0, Box(self.ends), ""
        self.moved = False
        self.knows = False  # they have used Space here, or were told about it
        self.listed = {alike(o.value): o.value for o in self.options}
        self.so_far = SoFar()
        self.ends.had = [*self.listed.values()]
        if not self.options and not self.named:
            raise ValueError(f"the page {self.tag} has nothing to tick")

    @property
    def typing(self) -> bool:
        return self.at == len(self.options)

    def box(self) -> Box | None:
        return self.typed if self.typing else None

    def keys(self) -> list[tuple[str, str]]:
        return [*([] if self.typing else [("Space", "Select")]), *super().keys()]

    def row(self, screen: Screen, here: bool, ticked: bool, text: str) -> str:
        paint = screen.look.paint
        pointer, mark = paint("›", CYAN) if here else " ", paint("■", GREEN) if ticked else "□"
        return f"{' ' * MARGIN}{pointer} {mark} {text}"

    def body(self, screen: Screen, window: int) -> Body:
        paint, room = screen.look.paint, screen.width - INDENT - 3
        count = len(self.options) + bool(self.named)
        start = max(0, min(self.at - window // 2, count - window))
        lines = [paint(line, GREY) for line in indented(f"↑ {start} more", screen)] if start else []
        for n, option in enumerate(self.options[start : start + window], start):
            lines.append(self.row(screen, n == self.at, option.value in self.ticked, clip(option.label, room)))
        at, column = self.at - start + bool(start), None
        if self.named and start + window >= count:
            row, end = self.box_row(screen, room)
            lines.append(row)
            column = INDENT + 2 + end if self.typing else None
            if self.typed.menu:
                lines += suggestions(self.typed, screen, INDENT, len(lines) + 1)
            elif self.typed.text:  # the next box, at the first letter, which shows that another can be typed
                lines.append(self.row(screen, False, False, self.empty(screen, room, more=True)))
        elif (rest := count - start - window) > 0:
            lines += [paint(line, GREY) for line in indented(f"↓ {rest} more", screen)]
        return Body(lines, at, column)

    def named_as(self, room: int, more: bool = False) -> str:
        """What the box is called. `more` for the next one, which shows while this one is typed in."""
        name = self.another if self.another and (more or self.options) else self.other
        return clip(name, room) + " " * bool(name)

    def empty(self, screen: Screen, room: int, more: bool = False) -> str:
        """What an empty box shows: its name, and an example that is not listed already."""
        name = self.named_as(room, more)
        here = {alike(self.typed.text), *self.listed}
        example = "" if alike(self.example) in here else clip(self.example, room - cells(name))
        return name + (screen.look.paint(example, EXAMPLE) if example else "")

    def box_row(self, screen: Screen, room: int) -> tuple[str, int]:
        """The row with the box, and the column of its cursor after the mark."""
        if not self.typed.text:
            return self.row(screen, self.typing, False, self.empty(screen, room)), cells(self.named_as(room))
        text, grey, column = self.typed.in_a_row(room)
        end = screen.look.paint(grey, EXAMPLE) if grey else ""
        return self.row(screen, self.typing, True, text + end), column

    def press(self, key: str) -> bool:
        if self.typing and self.write(key):
            return False
        if key == "esc":
            raise BackError(self.kept())
        if key == "enter":
            return self.go_on()
        if key in ("up", "down"):
            self.move(key)
        elif key.isspace() and not self.typing:
            self.ticked ^= {self.options[self.at].value}
            self.knows = True
        elif (
            len(key) == 1 and key != "," and not key.isspace() and self.named
        ):  # typing starts in the box, wherever the mark is
            self.at = len(self.options)
            self.typed.press(key)
        return False

    def write(self, key: str) -> bool:
        """What a key does while the cursor is in the box. False when the key is the page's."""
        if key == "," and self.ends_here():
            self.add(key)
            self.at = len(self.options)
            return True
        return (key.isspace() and not self.typed.text) or self.typed.press(key)

    def ends_here(self) -> bool:
        """Whether a comma where the cursor is ends the answer, rather than being a part of it."""
        text = self.typed.text
        return self.typed.at < len(text) or not (self.joins(text) or text.count('"') % 2)

    def paste(self, text: str) -> None:
        """Each line and each comma ends an answer. One that is refused is left out, and the others go on after it."""
        if not self.named:
            return
        if sum(bool(piece.strip()) for piece in text.replace("\n", ",").replace(";", ",").split(",")) > MOST_PASTED:
            raise ValueError("This list is too long. Paste a part of it.")
        self.at, left_out = len(self.options), []

        def take(key: str) -> None:
            typed, self.doubted = self.typed.text.strip(), ""  # twice in one paste is not the same answer given again
            try:
                self.add(key)
            except ValueError as e:
                left_out.append(typed)
                if isinstance(e, DoubtError) and key == "," and self.as_one:  # "MA" still says where "Smallville" is
                    self.so_far.left_off |= {alike(name) for name in e.names if name not in self.so_far.names}
                    self.so_far.goes_on(typed, e.names)
                else:
                    self.end_row()
                self.typed.clear()

        def insert(piece: str) -> None:  # as when it is typed, no space starts an answer
            self.typed.insert(piece if self.typed.text else piece.lstrip())

        for n, line in enumerate(text.split("\n")):
            if n:
                take("paste")
            first, *others = line.split(",")
            insert(first)
            for piece in others:
                if self.ends_here():
                    take(",")
                else:
                    self.typed.insert(",")
                insert(piece)
        self.at, self.doubted = len(self.options), ""
        if left_out:
            more = f" and {len(left_out) - NAMED} more" if len(left_out) > NAMED else ""
            raise ValueError(f"Not added: {', '.join(left_out[:NAMED])}{more}. Type each one to see why.")

    def add(self, key: str) -> None:
        """Make each name in the box a check box that is ticked, or tick the one that says the same."""
        text = " ".join(self.typed.text.split())
        if not text or not self.named:
            self.typed.clear()
            self.end_row()
            return
        doubt = ""
        try:
            names = self.named(self.so_far.whole(text), self.so_far.names)
        except DoubtError as e:
            names, doubt = e.names, str(e)
        except ValueError:
            if not self.so_far.typed:
                raise
            self.end_row()  # it says nothing of what is before it, so it is read by itself
            self.add(key)
            return
        if any(alike(name) in self.so_far.left_off for name in names[len(self.so_far.names) :]):
            self.end_row()  # what a paste left out is typed again, to see why
            self.add(key)
            return
        if doubt and text != self.doubted:
            self.doubted = text
            raise DoubtError(doubt.replace("{key}", "the comma" if key == "," else key.title()), names)
        meant = {alike(name): name for name in names if alike(name) not in self.so_far.left_off}
        self.take_back([same for same in self.so_far.ticked if same not in meant])  # "Bangor, Wales" is another Bangor
        for same, name in meant.items():
            if same not in self.listed:
                self.listed[same] = name
                self.options = [*self.options, Option(name, name)]
                self.so_far.ticked[same] = True
            elif self.listed[same] not in self.ticked:
                self.so_far.ticked[same] = False
            self.ticked.add(self.listed[same])
        self.ends.had = [*self.listed.values()]
        self.typed.clear()
        self.so_far.goes_on(text, names)
        if key != "," or not self.as_one:
            self.end_row()

    def end_row(self) -> None:
        """Start afresh: what is typed next says nothing of what is above it."""
        self.so_far = SoFar()

    def take_back(self, names: list[str]) -> None:
        """Leave these as they were before the row, as what followed them says that they were not meant."""
        if not names:
            return
        for same in names:
            self.ticked.discard(self.listed[same])
            if self.so_far.ticked.pop(same):
                del self.listed[same]
        self.options = [o for o in self.options if alike(o.value) in self.listed]

    def kept(self) -> list[str]:
        """The answers so far, with one that is half typed when it is no mistake."""
        try:
            self.doubted = " ".join(self.typed.text.split())  # they are leaving, so a doubt is not asked about
            self.add("esc")
        except ValueError:
            self.typed.clear()
        return self.answer()

    def go_on(self) -> bool:
        """Whether Enter gives the answer. On a box that is not ticked it asks first, as many take it for the key that ticks."""
        typing = self.typing
        if not typing and self.moved and not self.knows and self.options[self.at].value not in self.ticked:
            self.knows = True
            raise ValueError(SPACE.format(self.options[self.at].label))
        self.add("enter")
        self.at = len(self.options) if typing else self.at
        return True

    def move(self, key: str) -> None:
        count = len(self.options) + bool(self.named)
        if not self.typed.text:
            self.at, self.moved = (self.at + (-1 if key == "up" else 1)) % count, True
            self.end_row()
            return
        self.add(key)  # down is to the next empty box, and up to the row above the one that was typed in
        self.at = max(min(self.at, len(self.options)) - 1, 0) if key == "up" else len(self.options)

    def answer(self) -> list[str]:
        return [o.value for o in self.options if o.value in self.ticked]
