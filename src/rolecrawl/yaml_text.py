"""The properties of a note, as text: read one or set one.

There are two readers, for two kinds of property. `frontmatter` is for what rolecrawl wrote, which is on one line,
and `set_field` writes it so. The exception there is `status`, which Obsidian may save as a list of one. `read` is
for what you type, which can wrap over several lines, by hand or because an editor wrapped it. It reads each form
that YAML allows a person to write, with the standard library alone, and says None for one it cannot read for certain.
"""

from __future__ import annotations

import json
import re
from datetime import date
from functools import lru_cache
from itertools import dropwhile, takewhile

NULLS = ("null", "Null", "NULL", "~")
_BLOCK = re.compile(r"[|>](?:[+-]?[1-9]?|[1-9][+-])(?:\s+#.*)?")  # the line that starts a block of text
_KEY = re.compile(r"(?![\"'#])\S.*?:(?:\s|$)|([\"']).*?\1\s*:(?:\s|$)")  # a line that is another property
_ITEM = re.compile(r"(\s*)-(?:\s+(.*))?$")
_SPECIAL = "[]{}&*!|>%@`,"  # what a bare value cannot start with: a list or map on one line, an anchor, a tag
# Escapes that YAML has in double quotes and JSON has not
_ESCAPE = re.compile(r"\\(?:x([0-9a-fA-F]{2})|U([0-9a-fA-F]{8})|(.))")
_ONLY_YAML = {
    "0": "\0",
    "a": "\a",
    "v": "\v",
    "e": "\x1b",
    " ": " ",
    "N": "\x85",
    "_": "\xa0",
    "L": "\u2028",
    "P": "\u2029",
}


def read(text: str, key: str) -> str | None:
    """A property's text, its lines joined with a space and a list's items with "; ".

    "" when it is missing, empty, null or ~. None when it is there and cannot be read for certain: a map, a list
    on one line, a quote never closed, the property given twice, or a line of it that is not indented.
    """
    lines = _lines(text)
    start, end = f"{key}:", len(key) + 1  # no pattern, as the watcher reads many properties of every note
    at = [i for i, line in enumerate(lines) if line.startswith(start) and (len(line) == end or line[end].isspace())]
    if len(at) != 1:
        return None if at else ""
    first, below = lines[at[0]][len(key) + 1 :].strip(), lines[at[0] + 1 :]
    flat_list = not first and next(filter(None, below), "").startswith("-")  # its items may start at the margin
    under = list(takewhile(lambda x: not x or x[0] in " \t" or (flat_list and _ITEM.match(x)), below))
    after = next((x for x in below[len(under) :] if x and x[0] != "#"), "")
    if after and not _KEY.match(after):
        # The end of a sentence wrapped without an indent, which YAML refuses, or more of a list below a comment: yours
        return None
    return _node(first, under)


@lru_cache(maxsize=4)  # the watcher reads many properties of one note, one after another
def _lines(text: str) -> tuple[str, ...]:
    """The lines of a note's properties, without the spaces that end them."""
    return tuple(line.rstrip() for line in text.split("\n---", 1)[0].split("\n"))


def keys(text: str) -> list[str]:
    """The names of a note's properties, in order, each as it is written."""
    found = (_KEY.match(line) for line in text.split("\n---", 1)[0].split("\n") if not line.startswith("-"))
    return [m[0].rstrip()[:-1].rstrip() for m in found if m]


def is_empty(text: str, key: str) -> bool:
    """Whether a property is missing or has no value, and no comment beside it, which would be words of yours."""
    return read(text, key) == "" and not any("#" in line for line in as_written(text, key))


def as_written(text: str, key: str) -> list[str]:
    """The lines of a property as they are, down to the next one, for showing what read() says None for."""
    lines = [line.strip("\r") for line in text.split("\n---", 1)[0].split("\n")]
    at = next((i for i, line in enumerate(lines) if line.startswith(f"{key}:")), len(lines))
    under = takewhile(lambda x: not _KEY.match(x), lines[at + 1 :])
    return [x for x in (line.strip() for line in [*(y[len(key) + 1 :] for y in lines[at : at + 1]), *under]) if x]


def _node(first: str, below: list[str]) -> str | None:
    """The text of a value that starts with `first` and goes on in the indented lines `below`."""
    if _BLOCK.fullmatch(first):
        return " ".join(" ".join(below).split())
    if not first or first[0] == "#":
        rest = list(dropwhile(lambda x: not x or x.lstrip()[0] == "#", below))
        if not rest:
            return ""
        if _ITEM.match(rest[0]):
            return _items(rest)
        return None if _KEY.match(rest[0].strip()) else _node(rest[0].strip(), rest[1:])
    if first[0] in "\"'":
        return _quoted(first, below)
    if first[0] in _SPECIAL or re.match(r"[-?:](?:\s|$)", first):
        return "" if first == "[]" and not any(below) else None
    words = []
    lines = [first, *(x.strip() for x in below if x)]
    for i, line in enumerate(lines):
        words.append(re.split(r"\s#", line, maxsplit=1)[0].strip())
        if (words[-1] != line or line[0] == "#") and i + 1 < len(lines):
            return None  # a comment ends a bare value, so what follows it is in no form YAML has
    said = " ".join(words)
    return "" if said in NULLS else said


def _items(lines: list[str]) -> str | None:
    """A list's items, each read as a value of its own."""
    margin = len(lines[0]) - len(lines[0].lstrip())
    items: list[tuple[str, list[str]]] = []
    for line in lines:
        m = _ITEM.match(line)
        if m and len(m[1]) == margin:
            items.append(((m[2] or "").strip(), []))
        else:
            items[-1][1].append(line)
    said = [_node(*item) for item in items]
    return None if None in said else "; ".join(filter(None, said))


def _quoted(first: str, below: list[str]) -> str | None:
    """The text between quotes, which may close on a later line. A backslash that ends a line joins it to the next."""
    whole, double = first, first[0] == '"'
    for line in (x.strip() for x in below):
        cut = double and (len(whole) - len(whole.rstrip("\\"))) % 2
        whole = whole[:-1] + line if cut else f"{whole} {line}".rstrip() if line else whole
    m = re.fullmatch(r'"((?:[^"\\]|\\.)*)"(?:\s+#.*)?' if double else r"'((?:[^']|'')*)'(?:\s+#.*)?", whole)
    if not m:
        return None
    if not double:
        return m[1].replace("''", "'")
    try:
        said = str(json.loads(f'"{_ESCAPE.sub(_as_json, m[1])}"', strict=False))
    except (ValueError, OverflowError):
        return None
    # Half of an emoji, as an escape can give, is a "?", or no file, bin or AI could be given the text
    return said.encode("utf-8", "replace").decode("utf-8")


def _as_json(m: re.Match[str]) -> str:
    """An escape as JSON writes it, or as it is: json.loads then refuses one that neither has."""
    if code := m[1] or m[2]:
        return json.dumps(chr(int(code, 16)))[1:-1]
    return json.dumps(_ONLY_YAML[m[3]])[1:-1] if m[3] in _ONLY_YAML else m[0]


# A status that Obsidian saved as a list of one, as it does for a card you drag where `status` counts as a list
# (board-and-watcher.md, What the board relies on in Obsidian). With two there is no telling which you meant, so nothing
# more may be in the list, whatever blank lines and comments come before it. A comment of yours in it counts as more:
# set_field would take it away with the list. The item can be at the margin too, as other editors write it.
LIST_OF_ONE = re.compile(
    r"""^status:[ \t]*\n[ \t]*-[ \t]+"?(.*?)"?[ \t]*$(?!(?:\n[ \t]*(?:#.*)?)*\n(?:[ \t]+\S|-))""", re.M
)


def frontmatter(text: str, field: str) -> str:
    """One frontmatter property of a note, unquoted, or "" if it isn't there. A status may also be a list of one."""
    top = text.split("\n---", 1)[0]
    m = re.search(rf'^{field}: "?(.*?)"?$', top, re.M)
    if field == "status" and not (m and m.group(1)):
        m = LIST_OF_ONE.search(top)
    return m.group(1) if m else ""


def _whole(field: str) -> str:
    """The pattern of a property's lines: its own, and those below that are part of it.

    Those are the indented ones, as when an editor wrapped the value. With nothing on its own line it can also be a
    list at the margin, in which blank lines and comments may stand between the items.
    """
    wrapped = r"[ \t]+\S.*"
    between = r"\n(?:[ \t]*\n|#.*\n)*"
    listed = rf"[ \t]*(?:#.*)?(?={between}-(?:\s|\Z))(?:{between}(?:-(?:[ \t].*)?|{wrapped})$)+"
    return rf"(?m)^{field}:(?:{listed}|.*(?:\n(?:[ \t]*\n)*{wrapped})*$)"


def whole(text: str, field: str) -> str:
    """A property as it is written, with every line that is part of it, or "" when it is not there."""
    found = re.search(_whole(field), text.partition("\n---")[0])
    return found[0] if found else ""


def set_field(text: str, field: str, value: str | bool | date) -> str:
    """Set one frontmatter property, adding it if missing. Booleans and dates are written bare, text quoted.

    All its lines go, as those left would join the new one. Comments at the margin are words of yours, so they stay.
    """
    head, sep, body = text.partition("\n---")
    line = f"{field}: {str(value).lower()}" if isinstance(value, bool | date) else f'{field}: "{value}"'
    if re.search(_whole(field), head):
        head = re.sub(_whole(field), lambda m: "\n".join([line, *_at_the_margin(m[0])]), head)
    else:
        head += "\n" + line
    return head + sep + body


def _at_the_margin(lines: str) -> list[str]:
    """The comments between the items of a list at the margin."""
    return [line for line in lines.split("\n") if line.startswith("#")]


def as_in(before: str, text: str, field: str) -> str:
    """`text` with a property as it is written in `before`: with its own quotes, lines and any comment beside it.

    set_field has made `text` from it, so a comment at the margin is there already.
    """
    was = "\n".join(line for line in whole(before, field).split("\n") if not line.startswith("#"))
    head, sep, body = text.partition("\n---")
    return (re.sub(_whole(field), lambda _: was, head) if was else head) + sep + body
