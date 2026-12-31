"""What the commands print in a terminal: headings, status lines, prompts and colour.

It follows the Command Line Interface Guidelines (https://clig.dev/#output) and the NO_COLOR
and FORCE_COLOR conventions (https://no-color.org/, https://force-color.org/):

- Messages go to stderr: status lines, headings, hints, questions and errors. A command's result
  (a report, a list, a path) goes to stdout, written inside `with result():` or with out(), so
  it can be piped on its own.
- Styling only in a terminal, judged for each stream: piped or redirected output, and TERM=dumb,
  get plain text.
- NO_COLOR or ROLECRAWL_NO_COLOR (any non-empty value), or --no-color, turns colour off but keeps
  bold and dim, as NO_COLOR asks; FORCE_COLOR turns styling on where there's no terminal. NO_COLOR
  wins over FORCE_COLOR, as in Python itself.
- -q or --quiet (ROLECRAWL_QUIET) hides messages that only say how things are going; warnings,
  errors and results still show.
- A line that has a status begins with a word for it, in bold and in colour (LABELS), so nothing depends on seeing
  the colour. Only the word is coloured. What stops a command begins with "Error:", and each of its parts starts a
  line (error()).
- Every line starts at the left edge, also what is left of one that was wrapped, and a list has no bullets. A line
  wraps between words to the width of the window, or to 88 columns where there is none. A link, a path from short(), an
  option's name and a command in a shape _COMMAND knows stay in one piece, on a longer line where they have to.
- --help is laid out as argparse does it, and so is the list of commands.

This module imports only names.py from the package, so any module can use it.
"""

from __future__ import annotations

import argparse
import contextlib
import difflib
import errno
import getpass
import io
import os
import re
import stat
import sys
import warnings
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, NamedTuple, NoReturn, TextIO

try:  # arrow keys and history in prompts; absent on Windows, where input() still works
    import readline
except ImportError:
    readline = None  # type: ignore[assignment]

from . import names

WIDTH = 88  # the longest line prose is wrapped to where there is no window
BOLD, DIM, RED, GREEN, YELLOW, CYAN, BRIGHT_BLUE = "1", "2", "31", "32", "33", "36", "94"
COLOURS = {RED, GREEN, YELLOW, CYAN, BRIGHT_BLUE}
# What a line with a status begins with, and its colour (decision 0094)
STOP, FAILED, WARNING, OK, NOTE, DETAILS = "Error:", "Failed:", "Warning:", "Ok:", "Note:", names.DETAILS.strip()
LABELS = {STOP: RED, FAILED: RED, WARNING: YELLOW, OK: GREEN, NOTE: CYAN, DETAILS: BRIGHT_BLUE}
DEBUG = "debug:"  # before each line that --debug adds
DOCS = "https://github.com/sgarciagallego/rolecrawl/blob/main/docs/commands.md"
ISSUES = "https://github.com/sgarciagallego/rolecrawl/issues"
PAGES = "https://github.com/sgarciagallego/rolecrawl/blob/main/docs/"
MORE = f"docs: {DOCS}\nfix a problem: {PAGES}troubleshooting.md\nreport a problem: {ISSUES}"  # every --help ends so


GLOBAL_FLAGS = ["--no-color", "--no-input", "--quiet", "--debug"]  # cli.py takes these from any command line
_results = False  # True inside `with result():`, where lines are the command's result, for stdout
# Windows: whether the console behind stdout (1) or stderr (2) took escape codes, asked once each
_CONSOLES: dict[int, bool] = {}
# The paths short() has given that hold a space: lines() cannot tell where one ends from the text around it.
_SPACED: set[str] = set()
_OPTION = r"--?[A-Za-z][\w-]*(?:[= ]\d+)?"
_INSTALLERS = "apk|apt|brew|dnf|git|npm|pacman|pipx|uv tool|winget|zypper"
_ARGUMENTS = rf"""(?: (?:{_OPTION}|"[^"]*"|'[^']*'|<[^>]*>|https?://\S+))*"""
# What to type, as messages write it: words in backticks, a command of rolecrawl's, Docker's or pip's, one that installs
# or updates a program, or any word with the options after it.
_COMMAND = re.compile(
    rf"`[^`\n]+`|(?:python |docker compose run --rm )?\S*\brolecrawl (?:[a-z]+|--help){_ARGUMENTS}"
    rf"|docker compose [a-z]+{_ARGUMENTS}|(?:& )?(?:\"[^\"]*\"|\S+) -m pip install{_ARGUMENTS} [a-z]+"
    rf"|(?:sudo )?(?:{_INSTALLERS}) (?:install|upgrade|pull){_ARGUMENTS}(?: [\w.-]+)?|launchctl bootout \S+"
    rf"|schtasks(?: /\w+(?: [^\s/]\S*)?)+|\S+(?: {_OPTION})+"
)
_HELD = "\0"  # stands for a space no line may end at, while text is wrapped
_CODES = re.compile(r"\033\[[0-9;]*m")
_SPACES = re.compile(r"[ \t]+")
# What acts on a terminal, ends a line or turns the rest of it round, but for a line break and a tab: control characters,
# the marks that open or close a direction of writing, and half of a surrogate pair, which UTF-8 cannot hold.
_ACTS = "\x00-\x08\x0b-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069\ud800-\udfff"
_IN_A_NAME = re.compile(f"[\t\n{_ACTS}]")
_IN_A_TEXT = re.compile(f"({_CODES.pattern})|[{_ACTS}]")
# What shows nothing: each character that Unicode calls Default_Ignorable_Code_Point, the marks of an annotation, and the
# blank pattern of braille
_NOTHING = (
    "\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f\u2800\u3164"
    "\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff"
)
_BLANK = rf"[\s{_NOTHING}]*"


def _reads_as(*signs: str) -> str:
    """A pattern for these signs one after the other, also with something between them that shows nothing."""
    return f"[{_NOTHING}]*".join(signs)


# What an entry of a log (log_lines.LogFormatter) or a line with a label begins with, as a person sees it
_BEGINS_ONE = "|".join(
    (
        _reads_as(*(r"\d" if sign == "0" else r"[\sT]" if sign == " " else sign for sign in "0000-00-00 00:00:00")),
        *(rf"{_reads_as(*word)}(?=[\s\0{_NOTHING}]|\Z)" for word in (*LABELS, DEBUG)),
    )
)
_AS_ONE = re.compile(rf"{_BLANK}(?:{_BEGINS_ONE})")


class ReaderGoneError(BrokenPipeError):
    """The program that reads the output closed it early, as `head` does, or a pager that you quit. It is no bug."""


@contextlib.contextmanager
def writing() -> Iterator[None]:
    """For a write to stdout or stderr, and for nothing else: ReaderGoneError when nobody reads it any more."""
    try:
        yield
    except OSError as e:
        # Windows can say EINVAL for it, as for many real faults: a network drive that goes away under a file, too
        if isinstance(e, BrokenPipeError) or (sys.platform == "win32" and e.errno == errno.EINVAL and _to_a_pipe()):
            raise ReaderGoneError(*e.args) from e
        raise


def _to_a_pipe() -> bool:
    """Whether stdout or stderr goes to another program."""
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(OSError, ValueError):  # a stream with no file, as in a test
            if stat.S_ISFIFO(os.fstat(stream.fileno()).st_mode):
                return True
    return False


def let_go() -> None:
    """Have what is left to write go nowhere where nobody reads it any more, so that Python ends with no traceback.

    The note on SIGPIPE in Python's `signal` module says to do this. Any other fault, such as a full disk, Python says.
    """
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(OSError):
            try:
                with writing():
                    stream.flush()
            except ReaderGoneError:
                with Path(os.devnull).open("wb") as nowhere:
                    os.dup2(nowhere.fileno(), stream.fileno())


def target() -> TextIO:
    """Where the next line goes: stdout inside `with result():`, stderr for every message."""
    return sys.stdout if _results else sys.stderr


@contextlib.contextmanager
def result() -> Iterator[None]:
    """Write what's printed in this block to stdout, as the command's result, instead of to stderr."""
    global _results  # noqa: PLW0603 - one switch for the whole module, as print's file= would be for one call
    with writing():
        sys.stderr.flush()  # so messages already written stay above the result on a shared screen or log
    before, _results = _results, True
    try:
        yield
    finally:
        _results = before
        with writing():
            sys.stdout.flush()


def quiet() -> bool:
    """Whether -q or --quiet asked for no messages beyond warnings, errors and results."""
    return bool(os.environ.get("ROLECRAWL_QUIET"))


@contextlib.contextmanager
def hushed() -> Iterator[None]:
    """Say only what is wrong for a while, as --quiet does: for the steps of setup that nobody has to follow."""
    before = os.environ.get("ROLECRAWL_QUIET")
    os.environ["ROLECRAWL_QUIET"] = "1"
    try:
        yield
    finally:
        os.environ.pop("ROLECRAWL_QUIET")
        if before is not None:
            os.environ["ROLECRAWL_QUIET"] = before


def shown(of: Path | str) -> str:
    """The name of a file or a folder, to show in a line. What would end the line or act on the terminal is its escape.

    Such a name is rare, as rolecrawl makes none and neither does Obsidian. Yet every system but Windows takes it.
    """
    return _IN_A_NAME.sub(_escape, of.name if isinstance(of, Path) else of)


def _escape(found: re.Match[str]) -> str:
    return found[0].encode("unicode_escape").decode("ascii")


def seen(text: str) -> str:
    """Text of one line or several with an escape for all that would act on a terminal, but for rolecrawl's colours."""
    return _IN_A_TEXT.sub(lambda found: found[1] or _escape(found), text.replace("\r\n", "\n"))


def _harmless(text: str, lead: str = "") -> str:
    """The same after `lead`, in which no line of `text` can pass for an entry of a log or for one with a label.

    A title or a name can hold a line break. A line that begins as one of those does is quoted, as "> Error: …". A colour
    or a character that shows nothing makes no difference to that.
    """
    first, *more = seen(text).split("\n")
    return "\n".join([lead + first if lead else _quoted(first), *map(_quoted, more)])


def _quoted(line: str) -> str:
    return f"> {line.lstrip()}" if _AS_ONE.match(plain(line)) else line


def _emit(text: str = "", essential: bool = False) -> None:
    """What lines() made, to stdout or stderr as target() says; a message that isn't essential is
    dropped under --quiet."""
    if not _results and not essential and quiet():
        return
    with writing():
        print(text, file=target())


def out(text: str = "") -> None:
    """One plain line of the command's result, on stdout: a path, a row, a line to copy.

    Flushed at once, so a program reading a pipe gets each line as it is written.
    """
    with writing():
        print(_harmless(text), file=sys.stdout, flush=True)


def record(row: str, sentence: str) -> None:
    """One result on stdout: a sentence for a person at a terminal, and the same `row` as ever for a program.

    Leave `sentence` empty when stderr has told the person already.
    """
    if not watched(sys.stdout):
        out(row)
    elif sentence:
        with result():
            say(sentence)


def no_colour() -> bool:
    return bool(os.environ.get("NO_COLOR") or os.environ.get("ROLECRAWL_NO_COLOR"))


def styled(stream: TextIO | None = None) -> bool:
    """Whether to style text written to `stream` (the one the next line goes to, by default) at all."""
    s = stream or target()
    console = hasattr(s, "isatty") and s.isatty() and (sys.platform != "win32" or _console_takes_codes(s))
    if os.environ.get("FORCE_COLOR") and not no_colour():
        return True
    if os.environ.get("TERM") == "dumb":
        return False
    return console


def _console_takes_codes(stream: TextIO) -> bool:
    """On Windows, whether the console behind `stream` shows escape codes, turning them on first.

    As CPython's own REPL does: ENABLE_VIRTUAL_TERMINAL_PROCESSING through SetConsoleMode, after
    GetConsoleMode. A stream with no file behind it is not a console, so it is styled as before.
    """
    try:
        fd = stream.fileno()
    except (AttributeError, OSError, ValueError):
        return True
    if fd not in _CONSOLES:
        _CONSOLES[fd] = fd in (1, 2) and _virtual_terminal(-11 if fd == 1 else -12)
    return _CONSOLES[fd]


def _virtual_terminal(std_handle: int) -> bool:
    """Turn on escape codes for the standard handle (-11 stdout, -12 stderr); False if Windows refuses."""
    try:
        import ctypes

        # getattr: windll exists only on Windows, so mypy on Linux would flag ctypes.windll
        kernel32 = getattr(ctypes, "windll").kernel32  # noqa: B009
        handle = kernel32.GetStdHandle(std_handle)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        on = 0x0004  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        return bool(mode.value & on or kernel32.SetConsoleMode(handle, mode.value | on))
    except Exception:  # noqa: BLE001, any failure means plain text: colour must never stop a command
        return False


def coloured(stream: TextIO | None = None) -> bool:
    """Whether colour is wanted as well: styled, and no NO_COLOR."""
    return styled(stream) and not no_colour()


def paint(text: str, *codes: str, stream: TextIO | None = None, prompt: bool = False) -> str:
    """`text` in the given styles, or plain when styling is off for `stream`.

    In a prompt, the escape codes are marked as zero-width for readline, so line editing
    still knows where the cursor is. Without readline, as on Windows, they are left unmarked.
    """
    if not styled(stream):
        return text
    keep = [c for c in codes if c not in COLOURS or coloured(stream)]
    if not keep:
        return text
    start, end = f"\033[{';'.join(keep)}m", "\033[0m"
    if prompt and readline is not None:  # only readline reads the markers; elsewhere they print
        start, end = f"\001{start}\002", f"\001{end}\002"
    return f"{start}{text}{end}"


def symbol(fancy: str, plain: str, stream: TextIO | None = None) -> str:
    """`fancy` if the stream's encoding can show it, otherwise `plain`."""
    try:
        fancy.encode((stream or target()).encoding or "ascii")
    except (UnicodeEncodeError, LookupError):
        return plain
    return fancy


def label(word: str, stream: TextIO | None = None) -> str:
    """One of LABELS as a line begins with it: in bold and in its colour."""
    return paint(word, LABELS[word], BOLD, stream=stream)


def width(stream: TextIO | None = None) -> int:
    """How wide to wrap what goes to `stream` (the one the next line goes to, by default): its window, else WIDTH."""
    to = stream or target()
    try:
        columns = os.get_terminal_size(to.fileno()).columns
    except (OSError, ValueError, AttributeError, io.UnsupportedOperation):
        columns = 0
    if columns > 0:
        return columns
    # Not a terminal, or one that does not know its size, such as some serial lines and containers: COLUMNS if set, else
    # WIDTH. Never stdout's terminal, which shutil would measure.
    try:
        columns = int(os.environ.get("COLUMNS", WIDTH))
    except ValueError:
        columns = WIDTH
    if columns <= 0:
        return WIDTH
    return columns if watched(to) else min(columns, WIDTH)


def lines(text: str, lead: str = "", stream: TextIO | None = None, whole: bool = False) -> str:
    """`text` as it is shown, after `lead`: each line from the left edge, and wrapped between words to width().

    The path at its end of a file that says more (names.DETAILS) starts a line of its own, after its label. With `whole`,
    nothing is wrapped off a terminal, so grep finds a line with all it says.
    """
    to = stream or target()
    said, path = names.split_details(text)
    columns = 0 if whole and not watched(to) else width(to)
    shown = [_fold(line.lstrip(" \t"), columns) for line in _harmless(said, lead).split("\n")]
    return "\n".join([*shown, *([f"{label(DETAILS, to)} {seen(path)}"] if path else [])])  # never the label alone


def _fold(line: str, columns: int) -> str:
    """One line cut between words into lines of up to `columns`, or left as it is with 0.

    A link, a path from short(), an option's name and a command in a shape _COMMAND knows are never split, so each can be
    clicked or copied. A line goes over the width where one is longer. Colour codes take no room, and a word that is only
    codes shows nothing, so it is left out.
    """
    if not columns or len(plain(line)) <= columns:
        return line
    folded: list[str] = []
    room = 0
    for word in filter(plain, _hold(line).split(" ")):
        long = len(plain(word))
        if folded and long < room:
            folded[-1] += f" {word}"
            room -= long + 1
        else:
            folded.append(word)
            room = columns - long
    return "\n".join(folded).replace(_HELD, " ")


def _hold(text: str) -> str:
    """`text` with _HELD for each space that no line may end at, in colour or not.

    Those are in a path from short() and in a command that _COMMAND knows. They are also what sets a column apart, and
    what stands before a word that would pass for a label, or a time for an entry of a log, at the start of a line.
    """
    held = plain(text)
    for spaced in sorted(_SPACED, key=len, reverse=True):
        held = held.replace(spaced, spaced.replace(" ", _HELD))
    held = _COMMAND.sub(lambda found: found[0].replace(" ", _HELD), held)
    held = re.sub(rf" {{2,}}| (?={_BLANK}(?:{_BEGINS_ONE}))", lambda found: _HELD * len(found[0]), held)
    characters = iter(held)  # as many as before, so each code goes back where it was
    return re.sub(rf"({_CODES.pattern})|.", lambda found: found[1] or next(characters), text, flags=re.S)


def watched(stream: TextIO) -> bool:
    """Whether a person reads `stream` at a terminal. A log or a program gets each line whole, to search or to read.

    Windows says that NUL is a terminal. The watcher's messages go there when it runs without a window
    (cli.replace_missing), so its name tells it apart.
    """
    return hasattr(stream, "isatty") and stream.isatty() and getattr(stream, "name", "") != os.devnull


def short(path: Path | str) -> str:
    """A path with your home folder as ~, as you'd type it."""
    home = str(Path.home())
    p = shown(str(path))
    short_one = "~" + p[len(home) :] if p == home or p.startswith(home + os.sep) else p
    if " " in short_one:
        _SPACED.add(short_one)
    return short_one


def counted(n: int, thing: str) -> str:
    """A number with its noun, such as "1 note" or "3 notes"."""
    return f"{n:,} {thing}{'' if n == 1 else 's'}"


def lasting(seconds: float) -> str:
    """How long something took, as a sentence has it: in seconds up to a minute, and then in whole minutes."""
    whole = int(seconds + 0.5)
    return counted(whole, "second") if whole < 60 else counted((whole + 30) // 60, "minute")


def joined(words: Sequence[str], last: str = "and") -> str:
    """Words as a sentence lists them: "a, b and c"."""
    return f" {last} ".join(filter(None, (", ".join(words[:-1]), *words[-1:])))


# A name that keeps its small letter where it begins a sentence: the program, a setting, a file, or one such as eBay
_NAME = re.compile(r"rolecrawl\b|[a-z]+(?:_\w|[A-Z])|[\w./-]+\.[a-z]{2,4}\b")


def sentence(text: str) -> str:
    """A reason in rolecrawl's own words, or the system's, with a capital and a full stop. Either can come without them.

    A text that begins with a name from outside, such as a company's, goes to ended(), which changes no letter of it.
    """
    text = text.strip()
    return ended(text if _NAME.match(text) else f"{text[:1].upper()}{text[1:]}")


def ended(text: str) -> str:
    """The text with a full stop at its end, unless it has one."""
    text = text.strip()
    ends = names.split_details(text)[1] or re.search(r"[.!?:][\"'”’)*_]*$", text)  # a stop would join the path
    return f"{text}{'' if ends or not text else '.'}"


def command(text: str) -> str:
    """A command to type, in bold."""
    return paint(text, BOLD)


def say(text: str = "", essential: bool = False) -> None:
    """A paragraph, wrapped. Leave `text` empty for a blank line. `essential` shows it under --quiet too."""
    _emit(lines(_joined(text)) if text else "", essential and bool(text))


def _joined(text: str) -> str:
    """A text as one paragraph: what follows a line break goes on in the same line."""
    return re.sub(r"\s*\n\s*", " ", text.strip())


def heading(text: str) -> None:
    """A section heading, after a blank line."""
    _emit()
    _emit(lines(paint(text, BOLD)))


def _status(word: str, text: str, more: str = "", essential: bool = False) -> None:
    """`text` after its label, and then `more`, a sentence or several on why or on what to do."""
    ends = " " if text.endswith((".", "?", "!", ":")) else ". "
    _emit(lines(f"{text}{ends}{more}" if more else text, f"{label(word)} ", whole=True), essential)


def ok(text: str, more: str = "") -> None:
    """A check that passed, in a list where another could fail: "Ok: …". What a command did is a sentence, with say()."""
    _status(OK, text, more)


def fail(text: str, more: str = "") -> None:
    """A check of several that failed, or a step while the work goes on, and how to fix it: "Failed: …". Shown under
    --quiet too."""
    _status(FAILED, text, more, essential=True)


def warn(text: str, more: str = "") -> None:
    """Something worth a look that doesn't stop anything: "Warning: …". Shown under --quiet too."""
    _status(WARNING, text, more, essential=True)


def note(text: str, more: str = "") -> None:
    """Something good to know, with nothing to do, such as a part you have not set up: "Note: …"."""
    _status(NOTE, text, more)


def items(texts: Sequence[str]) -> None:
    """A list: each on a line of its own. Once one of several is wrapped, a blank line stands before each of them, so that
    you see where it ends.

    In a result read by a program, on a stdout that is no terminal, each stays one line, with the path at its end if a
    file says more. So a line that grep finds has all of it.
    """
    one_line = _results and not watched(target())
    shown = [_harmless(_joined(text)) if one_line else lines(_joined(text)) for text in texts]
    apart = len(shown) > 1 and any("\n" in one for one in shown)
    for one in shown:
        _emit(f"\n{one}" if apart else one)


def cut(text: str, room: int) -> str:
    """A value of a table on one line, and cut where it is longer than its column."""
    one_line, dots = " ".join(seen(text).split()), symbol("…", "...")
    return one_line if len(one_line) <= room else one_line[: room - len(dots)].rstrip() + dots


def pairs(rows: list[tuple[str, str]]) -> None:
    """Names and values in two aligned columns, the names dimmed and each value cut to one line."""
    if not rows:
        return
    pad = max(len(name) for name, _ in rows)
    room = max(width() - pad - 2, 20)
    for name, value in rows:
        _emit(f"{paint(name.ljust(pad), DIM)}  {cut(value, room)}")


def beside(lead: str, text: str) -> str:
    """`text` after `lead`, wrapped under its own start as argparse does it, with room for a few words however narrow.

    Whole where a program reads it, so grep finds a line with all it says.
    """
    if not watched(target()):
        return lead + text
    start = len(plain(lead))
    return lead + _fold(text, max(width() - start, 20)).replace("\n", "\n" + " " * start)


def listing(rows: Sequence[tuple[str, str]], *codes: str) -> str:
    """Names in the given styles, each with what it is beside it: a part of --help, set in as argparse does it."""
    pad = max(len(name) for name, _ in rows)
    return "\n".join(beside(f"  {paint(name.ljust(pad), *codes)}  ", about) for name, about in rows)


def say_each(rows: Sequence[tuple[str, str]]) -> None:
    """Names, dimmed, each with what is said of it on the same line: "Last run: today at 07:04"."""
    for name, about in rows:
        _emit(lines(about, f"{paint(f'{name}:', DIM)} ", whole=True))


def step(number: int, text: str) -> None:
    """A numbered step."""
    _emit(lines(_joined(text), f"{number}. "))


def hint(text: str) -> None:
    """A dim aside, such as what to type."""
    _emit(paint(lines(_joined(text)), DIM))


# ---------- what stops a command, in its parts (decision 0093) ----------

# What a sentence that tells you to do something begins with, once a condition is passed over. A stop whose next step
# begins with another verb fails Stops in tests/test_messages.py, which says to add it here.
_VERBS = (
    "add|allow|answer|ask|build|change|check|choose|clear|close|connect|copy|correct|create|delete|download|edit|fill|find"
    "|fix|free|give|install|keep|leave|let|load|look|make|move|name|open|paste|pick|point|press|put|raise|read|remove|rename|replace|report"
    "|restart|restore|run|save|see|select|set|sign|start|stop|take|try|turn|type|unset|update|use|wait|write"
)
_BEFORE_IT = "after|before|for|from|if|in|on|once|otherwise|to|until|when|while|with|without"
_NEXT_STEP = re.compile(
    r"(?:^|(?<=[.?!)\"'”’`] ))(?=(?-i:[A-Z]))"  # where a sentence begins
    rf"(?:(?:first|or|please|then),? )?(?:(?:{_BEFORE_IT})\b(?:[^.?!\n]|[.?!](?! ))*?, )?(?:(?:{_VERBS})\b|did you mean\b)",
    re.I,
)


class Parts(NamedTuple):
    """A message as a stop shows it: what happened and why, what to do, and the path of the file that says more."""

    happened: str
    to_do: str = ""
    details: str = ""


def parts(text: str) -> Parts:
    """A message in its parts. What to do begins with the first sentence that tells you to do something.

    One in quotes is no such sentence, as the name of a role can read like one. Nor is one in a list, where a mistake has
    its own repair beside it: that is each line between one that ends with a colon and the last. The first sentence of
    all counts only when no other does, as a message can begin with a name: "Open Cosmos changed while the draft was
    starting. Run this again."
    """
    said, path = names.split_details(text)
    start, begins_so, listed = 0, False, False
    *before, last = said.splitlines(keepends=True) or [""]
    for line in (*before, last):
        for found in () if listed and line is not last else _NEXT_STEP.finditer(line):
            if line.count('"', 0, found.start()) % 2 == 0:
                if not (at := start + found.start()):
                    begins_so = True
                    continue
                return Parts(said[:at].rstrip(), said[at:], path)
        start += len(line)
        listed = listed or line.endswith(":\n")
    return Parts("", said, path) if begins_so else Parts(said, "", path)


def and_said(text: str, more: str) -> str:
    """A message with one more sentence on what happened, before what it says to do."""
    happened, to_do, path = parts(text)
    return " ".join(filter(None, (happened, more, to_do))) + (names.DETAILS + path if path else "")


def error(text: str) -> None:
    """A message that stops a command, on stderr, the last thing on screen: "Error:", then each part on a line."""
    happened, to_do, path = parts(text)
    said = "\n".join(filter(None, (happened, to_do))) + (names.DETAILS + path if path else "")
    said = lines(said, f"{label(STOP, sys.stderr)} ", sys.stderr, whole=True)
    with contextlib.suppress(OSError):  # a result that cannot be written, as on a full disk, never costs the message
        sys.stdout.flush()  # anything already printed as a result comes first, so this stays last
    with writing():
        print(said, file=sys.stderr)


def debug(text: str) -> None:
    """A line that only --debug shows, on stderr: a name or a number, and never an argument or what an AI said."""
    if os.environ.get("ROLECRAWL_DEBUG"):
        with contextlib.suppress(OSError):  # it is an extra, so it stops nothing
            sys.stderr.write(f"{DEBUG} {text}\n")
            sys.stderr.flush()


def plain(text: str) -> str:
    """The text without its colours."""
    return _CODES.sub("", text)


def _prompt(question: str, extra: str) -> str:
    if not interactive():  # never wait on input nobody can type (clig.dev, Interactivity)
        raise SystemExit(
            f'"{question}" needs an answer, and there is no terminal to ask it on (or --no-input was given). '
            "Run it in a terminal, or see its --help for the option that answers it."
        )
    # input() writes its question to stdout, where readline needs it to edit the line. When stdout
    # is a file or a pipe, the question goes to stderr instead, so it isn't mixed into the result.
    on_screen = sys.stdout.isatty()
    to = sys.stdout if on_screen else sys.stderr
    shown = (
        paint("?", CYAN, BOLD, prompt=on_screen, stream=to) + " " + paint(question, BOLD, prompt=on_screen, stream=to)
    )
    if extra:
        shown += " " + paint(extra, DIM, prompt=on_screen, stream=to)
    sys.stderr.flush()
    if on_screen:
        return input(shown + " ").strip()
    print(shown, end=" ", file=to, flush=True)
    return input().strip()


def ask(question: str, default: str = "", note: str = "", hint: str = "") -> str:
    """Ask in the terminal: `hint` (examples, rules) dimmed on the line above, then the question,
    with the default dimmed in brackets, or else `note`, such as "optional"."""
    if hint:  # after a blank line, so the hint reads as part of this question, not the last one
        print(file=sys.stderr)
        print(paint(lines(_joined(hint), stream=sys.stderr), DIM, stream=sys.stderr), file=sys.stderr)
    return _prompt(question, f"[{default}]" if default else (f"({note})" if note else "")) or default


def ask_hidden(question: str, note: str = "", hint: str = "") -> str | None:
    """As `ask`, for a key: what is typed never shows, and is in no history. None when this terminal cannot hide it."""
    if not interactive():
        return None
    if hint:
        print(file=sys.stderr)
        print(paint(lines(_joined(hint), stream=sys.stderr), DIM, stream=sys.stderr), file=sys.stderr)
    shown = f"{paint('?', CYAN, BOLD, stream=sys.stderr)} {paint(question, BOLD, stream=sys.stderr)}"
    if note:
        shown += f" {paint(f'({note})', DIM, stream=sys.stderr)}"
    sys.stderr.flush()
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)  # it would go on, and show the key
        try:
            return getpass.getpass(f"{shown} ").strip()
        except getpass.GetPassWarning:
            return None


YES = ("y", "yes", "yep", "yeah", "sure", "ok", "okay")
NO = ("n", "no", "nope")


def confirm(question: str, default: bool = False) -> bool:
    """A yes or no question, shown [Y/n] or [y/N]: the capital is what Enter gives. Any other answer is asked again."""
    while typed := _prompt(question, "[Y/n]" if default else "[y/N]"):
        answer = typed.lower().rstrip(".!")
        if answer in YES + NO:
            return answer in YES
        warn("Type y for yes or n for no.")
    return default


def interactive() -> bool:
    """Whether there's someone at a terminal to answer questions, and --no-input wasn't given."""
    return sys.stdin.isatty() and not os.environ.get("ROLECRAWL_NO_INPUT")


def say_paste(what: str) -> None:
    """Before reading stdin: at a terminal, say what to paste and how to end it, even under --quiet, as a question is."""
    if sys.stdin.isatty():
        end = "Ctrl+Z, then Enter," if sys.platform == "win32" else "Ctrl+D"
        _emit(lines(f"Paste {what}. To end, press {end} on a new line."), essential=True)


def suggest(word: str, choices: Sequence[str]) -> str:
    """Did you mean …?' for the closest of `choices` to a mistyped `word`, or nothing."""
    close = difflib.get_close_matches(word, list(choices), n=1, cutoff=0.6)
    return f" Did you mean {close[0]}?" if close else ""


class HelpFormatter(argparse.RawDescriptionHelpFormatter):
    """argparse's layout, with its texts wrapped as every message is: argparse splits words at a hyphen."""

    def _split_lines(self, text: str, width: int) -> list[str]:
        return _fold(" ".join(text.split()), width).split("\n")  # from Python 3.14 the text can hold colour codes

    def _fill_text(self, text: str, width: int, indent: str) -> str:
        return "".join(f"{indent}{_fold(line, width)}\n" for line in text.split("\n"))


class Typed(NamedTuple):
    """A text that was typed for a command, and what its --help calls such a one, as FILE or LINK."""

    value: str
    kind: str


# What the parser of this command has read, for logs.clean. Before that only the parser can quote what was typed, and
# what it says of a mistake is in no log. One list for the program: each command makes its own parser in its main(), and
# what logs its end has only the words that it stopped with
what_was_typed: list[Typed] = []


class Parser(argparse.ArgumentParser):
    """argparse, with its mistakes shown as clig.dev asks: what to type instead, and the error last."""

    examples: list[str]

    def add_argument(self, *args: Any, **kwargs: Any) -> argparse.Action:
        """The option with its letter from names.SHORT put first, so that no command types one itself."""
        letters = [names.SHORT[a] for a in args if a in names.SHORT and names.SHORT[a] not in args]
        return super().add_argument(*letters, *args, **kwargs)

    def print_help(self, file: Any = None) -> None:
        """The help, written before the command ends, so that a reader that has gone is known in time."""
        with writing():
            super().print_help(file)
            (file or sys.stdout).flush()

    def parse_known_args(self, args: Any = None, namespace: Any = None) -> Any:
        """argparse's reading of the command line, once no full name in it was typed with one hyphen."""
        given = list(sys.argv[1:] if args is None else args)
        for typed in given[: given.index("--")] if "--" in given else given:
            if self.one_hyphen(typed):
                self.error(f"unrecognized arguments: {typed}")
        read, left = super().parse_known_args(given, namespace)
        for action in self._actions:
            found = getattr(read, action.dest, None)
            if action.choices is None and found != action.default:  # a choice is a word of rolecrawl's own
                values = found if isinstance(found, list) else [found]
                texts = [value for value in values if isinstance(value, str) and value not in ("", "-")]  # - is stdin
                what_was_typed.extend(Typed(text, str(action.metavar)) for text in texts)
        return read, left

    def one_hyphen(self, typed: str) -> str:
        """The full name that `typed` is with a hyphen missing, whole or cut short, or "".

        argparse would read -company=Acme as -c with the value "ompany=Acme", and carry on. Letters that this
        command has, and that take no value, are never one: -sh is -s and -h.
        """
        word = typed.split("=", 1)[0]
        if len(word) < 3 or word.startswith("--") or not word.startswith("-"):
            return ""
        flags = {o[1] for a in self._actions if a.nargs == 0 for o in a.option_strings if not o.startswith("--")}
        if set(typed[1:]) <= flags:
            return ""
        return next((o for o in self.full_names() if o.startswith(f"-{word}")), "")

    def full_names(self) -> list[str]:
        """Every full name this command takes, with those every command takes."""
        return [o for a in self._actions for o in a.option_strings if o.startswith("--")] + GLOBAL_FLAGS

    def error(self, message: str) -> NoReturn:
        given = sys.argv[1:]
        sys.stdout.flush()
        if not given and self.description:  # nothing typed at all: a short help, as clig.dev asks
            print(lines(self.description.split("\n\n", 1)[0], stream=sys.stderr), file=sys.stderr)
            print(file=sys.stderr)
        print(lines(self.format_usage().rstrip("\n"), stream=sys.stderr), file=sys.stderr)
        if not given and self.examples:
            print("\n".join(["", "examples:", *self.examples]), file=sys.stderr)
        hint = ""
        if message.startswith("unrecognized arguments:"):
            words = message.split(":", 1)[1].split()
            options = [w for w in given if w.startswith("-") and w != "-"]  # a "-" alone is a word, as in "Acme - UK"
            one_name = [a.nargs for a in self._actions if not a.option_strings] == [None]
            if unknown := [w for w in words if w in options]:
                message = f"There is no option {unknown[0]}"
            elif one_name and not options:
                message = f'A name of more than one word goes in quotes: {self.prog} "{" ".join(given)}"'
            else:
                message = f'Nothing here takes "{" ".join(words)}"'
            for word in words:
                meant = self.one_hyphen(word)
                if hint := f" Did you mean {meant}?" if meant else suggest(word, self.full_names()):
                    break
        # argparse begins its own with a small letter, as "argument --days: expected one argument"
        error(f"{message[:1].upper()}{message[1:]}.{hint} To see the options and examples, run {self.prog} --help.")
        raise SystemExit(2)


def parser(description: str, examples: list[str] | None = None) -> argparse.ArgumentParser:
    """A command's argument parser: named as you typed it (./rolecrawl run), its examples first, then its
    options, then where the full docs are, as clig.dev asks ("Lead with examples")."""
    prog = os.environ.get("ROLECRAWL_PROG") or None
    shown = description
    if examples:
        shown += "\n\nexamples:\n" + "\n".join(f"  {e}" for e in examples)
    built = Parser(
        prog=prog,
        description=shown,
        epilog=MORE,
        formatter_class=HelpFormatter,
    )
    if no_colour() and hasattr(built, "color"):  # Python 3.14+ colours help itself and reads only NO_COLOR
        built.color = False
    built.examples = examples or []
    return built


def no_match(name: str, hits: list[Path], where: Path, kind: str = "role") -> SystemExit:
    """The stop for a name that matches no folder, or more than one: what was looked for, where, and what to do."""
    if not hits:
        return SystemExit(
            f'No {kind} matches "{name}" in {short(where)}. Check the spelling, or use part of a folder name there.'
        )
    found = "\n".join(shown(d) for d in hits[:10])
    return SystemExit(f'"{name}" matches {len(hits)} {kind}s. Use more of the name, to pick one of:\n{found}')
