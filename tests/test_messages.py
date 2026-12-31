"""What rolecrawl says when it stops: the form of a stop, and what can be counted in the words of every message."""

from __future__ import annotations

import ast
import contextlib
import functools
import importlib
import io
import itertools
import logging
import os
import re
import unittest
from collections.abc import Iterator
from pathlib import Path
from types import FunctionType
from typing import Any, NamedTuple
from unittest import mock

from rolecrawl import ai, cli, files, index_note, llm, log_lines, names, roles, saved_files, settings, ui

from .support import AI_LOG
from .test_documentation import SENTENCE_WORDS, sentences, words


class AStop(unittest.TestCase):
    """At a terminal and in a file, a stop is "Error:" and up to three parts, each starting a line (decision 0093)."""

    WHAT = "Your organisation does not allow Claude Code on its Claude subscription."
    FIX = "Ask its admin to turn on Claude Code. Or use an API key instead."
    PATH = AI_LOG

    class Terminal(io.StringIO):
        encoding = "utf-8"

        def isatty(self) -> bool:
            return True

    def shown(self, text: str, columns: int = 0, **env: str) -> str:
        """What stderr gets for this stop: a terminal of so many columns, or a file."""
        to = self.Terminal() if columns else io.StringIO()
        clean = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "COLUMNS")}
        with (
            mock.patch.dict(os.environ, clean | {"COLUMNS": str(columns), "TERM": "xterm"} | env, clear=True),
            contextlib.redirect_stderr(to),
        ):
            ui.error(text)
        return to.getvalue()

    def plain(self, text: str, columns: int) -> str:
        """The same in a terminal of so many columns, without its codes for colour and bold."""
        return re.sub(r"\033\[[\d;]*m", "", self.shown(text, columns))

    def test_each_part_starts_a_line_and_the_path_comes_last(self) -> None:
        said = f"{self.WHAT} {self.FIX}{ai.DETAILS}{self.PATH}"
        whole = f"Error: {self.WHAT}\n{self.FIX}\nDetails: {self.PATH}\n"
        self.assertEqual(self.shown(said), whole)
        self.assertEqual(self.plain(said, 100), whole)

    def test_a_part_that_is_not_there_leaves_no_empty_line(self) -> None:
        for said, shown in (
            (self.WHAT, f"Error: {self.WHAT}\n"),
            (f"{self.WHAT} {self.FIX}", f"Error: {self.WHAT}\n{self.FIX}\n"),
            (f"{self.WHAT}{ai.DETAILS}{self.PATH}", f"Error: {self.WHAT}\nDetails: {self.PATH}\n"),
        ):
            with self.subTest(said):
                self.assertEqual(self.shown(said), shown)

    def test_the_colour_is_on_the_first_word_alone_and_a_file_has_none(self) -> None:
        self.assertEqual(self.shown(self.WHAT, 100), f"\033[31;1mError:\033[0m {self.WHAT}\n")
        self.assertNotIn("\033[31", self.shown(self.WHAT, 100, NO_COLOR="1"))
        self.assertNotIn("\033", self.shown(self.WHAT))

    def test_in_a_narrow_window_a_long_part_goes_on_at_the_left_edge(self) -> None:
        said = self.plain(f"{self.WHAT} {self.FIX}{ai.DETAILS}{self.PATH}", 40).splitlines()
        self.assertEqual(
            said,
            [
                "Error: Your organisation does not allow",
                "Claude Code on its Claude subscription.",
                "Ask its admin to turn on Claude Code. Or",
                "use an API key instead.",
                f"Details: {self.PATH}",  # the label is never left alone
            ],
        )

    def test_what_to_do_begins_at_the_first_sentence_that_tells_you_to_do_something(self) -> None:
        for happened, to_do in (
            ("The vault is not there.", "Connect the drive, then run this again."),
            ("The vault is not there. It was there before.", "If it is on a drive, connect that."),
            ("Every advert is rated against it.", "Replace them with your own facts first. To start it, run this."),
            ("No role matches it.", "Or use more of the name."),
            ("There is no command 'colect'.", "Did you mean collect?"),
            ("The key was refused (HTTP 401.)", "To fix it, sign in with version 2.1 of the program."),
            ("config.toml needs fixing:\n- pay: Give a number.\n- vault: Give a folder.", "Correct them there."),
            ('No role matches "Acme. Open to work".', "Check the spelling."),
            ("It checks its runs. Runs stop at midnight.", ""),
            ("Open Cosmos, Engineer - UK changed while the draft was starting.", "Run this again."),
            ("Check Point was moved.", "If it is in the archive, restore it first. Then run this again."),
            ("This month's budget is spent. Calls start again next month.", "To go on now, raise monthly_budget."),
        ):
            with self.subTest(happened):
                between = "\n" if "\n" in happened else " "
                found = ui.parts(f"{happened}{between}{to_do}".rstrip() + f"{ai.DETAILS}{self.PATH}")
                self.assertEqual(found, (happened, to_do, self.PATH))

    def test_a_stop_of_one_sentence_stays_beside_the_label(self) -> None:
        self.assertEqual(self.shown("Read AI is on the board."), "Error: Read AI is on the board.\n")

    def test_one_more_sentence_on_what_happened_goes_before_what_to_do(self) -> None:
        said = ui.and_said(f"{self.WHAT} {self.FIX}{ai.DETAILS}{self.PATH}", names.UNCHANGED)
        self.assertEqual(said, f"{self.WHAT} {names.UNCHANGED} {self.FIX}{ai.DETAILS}{self.PATH}")

    def test_ctrl_c_is_no_error(self) -> None:
        with (
            mock.patch.dict(os.environ),  # --quiet is kept there
            mock.patch.object(cli, "run", side_effect=KeyboardInterrupt),
            contextlib.redirect_stderr(io.StringIO()) as err,
            self.assertRaises(SystemExit) as stop,
        ):
            cli.main(["--quiet", "tracker"])
        self.assertEqual((stop.exception.code, err.getvalue()), (130, "\nStopped.\n"))


# ---------- the words of every message, as the code has them ----------

PACKAGE = {file.stem: ast.parse(file.read_text(encoding="utf-8")) for file in sorted(files.SHIPPED.glob("*.py"))}
FILLED_IN = "\ufffc"  # what stands for a part of a message that is known only when it is said: it counts as one word
Function = (ast.FunctionDef, ast.AsyncFunctionDef)


class Text(NamedTuple):
    """Words in the code: the module and the name at its top that they belong to, and whether they describe a command."""

    where: str
    line: int
    text: str
    describes: bool = False


def literal(node: ast.AST) -> str | None:
    """The text that this code writes, with FILLED_IN for what is not in the code. None when it is no text."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        return "".join(str(part.value) if isinstance(part, ast.Constant) else FILLED_IN for part in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        both = literal(node.left), literal(node.right)
        return None if both == (None, None) else "".join(FILLED_IN if part is None else part for part in both)
    return None


def left_open(node: ast.AST) -> Iterator[ast.AST]:
    """The parts of this text that FILLED_IN stands for, as they can hold texts of their own."""
    if isinstance(node, ast.JoinedStr):
        yield from (part.value for part in node.values if isinstance(part, ast.FormattedValue))
    elif isinstance(node, ast.BinOp):
        for part in (node.left, node.right):
            yield from left_open(part) if literal(part) is not None else [part]


def texts_in(module: str, tree: ast.Module) -> list[Text]:
    """Every text of a module that is no docstring, and the first paragraph of its docstring where --help shows that."""
    found: list[Text] = []

    def look(node: ast.AST, where: str, describes: bool) -> None:
        if isinstance(node, (ast.Module, ast.ClassDef, *Function)) and ast.get_docstring(node) is not None:
            inside: list[ast.AST] = [*node.body[1:]]
        else:
            inside = [*ast.iter_child_nodes(node)]
        if (text := literal(node)) is not None:
            found.append(Text(where, getattr(node, "lineno", 0), text, describes))
            inside = [*left_open(node)]
        help_text = isinstance(node, ast.Call) and ast.unparse(node.func).endswith("ui.parser")
        for part in inside:
            look(part, where, describes or help_text or (isinstance(part, ast.keyword) and part.arg == "help"))

    for node in tree.body[ast.get_docstring(tree) is not None :]:
        named = getattr(node, "name", "") or next((ast.unparse(at) for at in assigned_in(node)), "")
        look(node, f"{module}.{named}", describes=False)
    if "__doc__" in {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}:
        found.append(Text(f"{module}.__doc__", 1, str(ast.get_docstring(tree)).split("\n\n")[0], describes=True))
    return [said for said in found if words(said.text.replace(FILLED_IN, "X")) > 2]  # fewer is a key, a sign or a name


def assigned_in(node: ast.AST) -> list[ast.expr]:
    """What an assignment gives a value to."""
    return node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []


CONTRACTION = re.compile(
    r"\b(?:\w+n['’]t|(?:I|you|we|they|it|that|there|here|what|who|where|let|he|she|how|when)['’](?:s|re|ve|ll|d|m))\b",
    re.IGNORECASE,
)
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
CODE_NAME = re.compile(r"(?<![\w.<{(/%&?-])[a-z]+(?:_[a-z0-9]+)+(?![\w.(/=}%&])")
# Every name with "_" that a person can find for themselves: in config.toml, in a note, or in another program's settings.
KNOWN = {*settings.SETTINGS, *settings.OLD, *index_note.PROPERTIES, "careers_url", "skills_fit", "agentic_job_scout"}
KNOWN |= {"cli_auth_credentials_store"}


def faults(said: Text) -> list[str]:
    """What is wrong with the words of a message, of all that can be counted."""
    text = re.sub(r"https?://\S*[^\s.,;:)]", "link", said.text)  # so that a full stop after it ends the sentence
    if said.where == "settings.SETTINGS":  # a description in parts, each of which is read alone
        text = text.replace("; ", ".\n")
    found = []
    for sentence in sentences(text.replace(FILLED_IN, "X")):
        most = 20 if ui.parts(sentence.strip()).happened == "" and not said.describes else SENTENCE_WORDS
        if words(sentence) > most:
            found.append(f"{words(sentence)} words, and may have {most}: {sentence}")
    found += [f'"{short[0]}" is short for two words' for short in CONTRACTION.finditer(text)]
    found += [f"a control character: {found!r}" for found in CONTROL.findall(said.text)]
    found += [f"{name} is a name that only the code has" for name in CODE_NAME.findall(text) if name not in KNOWN]
    return found


FOR_THE_AI = "It is what the AI is asked, and no person reads it. A change there needs a golden run."
SIGNS = "It has the signs that move the cursor of a terminal or ask for its colours."
NO_WORDS = "It is a pattern, a list of words or a formula that the code reads, and no message."
IN_NOTES = "It is a sentence of the notes that people have already, and the code finds it there by its words."
# What the rules are not for, by the name at the top of its module, and why.
LET_OFF = {
    "colours.ASKED": SIGNS,
    "cv.STREET": NO_WORDS,
    "draft.BLOCKS": NO_WORDS,
    "draft.COMMON": NO_WORDS,
    "one_advert.CAME_FROM": NO_WORDS,
    "read_back.INLINE": NO_WORDS,
    "reformat._MARKET": NO_WORDS,
    "reformat.ask": FOR_THE_AI,
    "reformat.faults": FOR_THE_AI,
    "research.CELL": FOR_THE_AI,
    "research.FINDINGS": FOR_THE_AI,
    "research.LIGHT_SCHEMA": FOR_THE_AI,
    "research.light": FOR_THE_AI,
    "restructure.RESEARCH_FORM": IN_NOTES,
    "restructure.split_research": IN_NOTES,
    "review.review_one": FOR_THE_AI,
    "roles.EARLIER_RESEARCHED": IN_NOTES,
    "roles.RESEARCHED": IN_NOTES,
    "schedule.WATCH_KEY_FOR_API_ONLY": "It is a unit of an older version, which the code knows by its exact words.",
    "screen.Screen": SIGNS,
    "settings.SECTIONS": "It is a heading of config.example.toml, in the words of docs/configuration.md.",
    "tracker.NOTICE": NO_WORDS,
    "ui._NOTHING": NO_WORDS,
    "verify_claims.NEGATED": NO_WORDS,
}


class Words(unittest.TestCase):
    """What can be counted in every message (decision 0093): the length of a sentence, contractions, and signs that are no text.

    It reads the texts in the modules, so it finds a new message by itself. It cannot see the words that are put together
    from parts, or that come from a file in data/, from another program or from the system. Nor can it tell whether a
    message is clear: docs/development/checklists/terminal-output.md asks that of a person.
    """

    def test_every_message_keeps_to_what_can_be_counted(self) -> None:
        for module, tree in PACKAGE.items():
            for said in texts_in(module, tree):
                if said.where not in LET_OFF:
                    with self.subTest(f"{module}.py, line {said.line}"):
                        self.assertEqual(faults(said), [], said.text)

    def test_nothing_said_on_the_screen_has_a_bullet_or_parts_kept_apart_by_spaces_alone(self) -> None:
        def said(module: str, tree: ast.Module) -> Iterator[Text]:
            for call in ast.walk(tree):
                if isinstance(call, ast.Call) and re.match(r"ui\.(?!listing|beside|parser)", ast.unparse(call.func)):
                    yield from texts_in(module, ast.Module([ast.Expr(call)], []))

        wrong = re.compile(r"(?m)^[-•→✓✗!] |\S {2,}\S")
        for module, tree in PACKAGE.items():
            for text in said(module, tree):
                with self.subTest(f"{module}.py, line {text.line}"):
                    self.assertNotRegex(text.text, wrong)
        for code in ('ui.say(f"{a}  the board and the views")', 'ui.items([f"- {a} was moved there"])'):
            self.assertTrue([text for text in said("new", ast.parse(code)) if wrong.search(text.text)], code)

    def test_it_finds_each_fault_wherever_a_module_says_something(self) -> None:
        long = "word " * 25
        for code, fault in (
            (f'def f(): ui.say("Open the note, {long}.")', "words, and may have 20"),
            (f'def f(): ui.say("The note was open, {long}.")', "words, and may have 25"),
            ("SAID = {1: ['The note can\\'t be read.']}", "is short for two words"),
            ("def f(): log.error(f'{x} is here, and it\u2019s open.')", "is short for two words"),
            ("def f(): return 'A note: ' + (x or 'one with a bell \\a in it')", "a control character"),
            ("class A:\n def f(self): raise E('The roles_dir cannot be read.')", "a name that only the code has"),
        ):
            with self.subTest(code):
                found = [each for said in texts_in("new", ast.parse(code)) for each in faults(said)]
                self.assertIn(fault, "\n".join(found))

    def test_what_is_let_off_still_needs_it(self) -> None:
        broken = {t.where for module, tree in PACKAGE.items() for t in texts_in(module, tree) if faults(t)}
        self.assertEqual(sorted(LET_OFF.keys() - broken), [], "take it out of LET_OFF")


# ---------- each stop, as the code writes it ----------

STOPS: tuple[str, ...] = (
    "SystemExit",
    "exit",
    "InCloud",
    "PathTooLong",
    "SaidStop",
    "AlreadyRunning",
    "AIStopped",
    "ConfigError",
)
STOPS += ("DraftError", "ExportError", "RenderError", "SlowError", "UnreadableError", "NoPopplerError", "BinError")
STOPS += ("ClaudeError", "UnavailableError", "SignInError", "LimitError", "BudgetError", "CallLimitError", "MonthError")
STOPS += ("NotTextError", "DamagedError", "StateBusyError", "VaultAwayStop")
A_PART = "Its words are the end of a sentence, and what catches it says the rest and what to do."
CAUGHT = "It is always caught, and what catches it says what happened in words of its own."
# Every other kind of error in the package, and why its words are no whole message.
NO_STOPS = {
    "ai.Failed": "llm.WORDS has what is said of each.",
    "asking.BackError": CAUGHT,
    "connections.NotPublicError": CAUGHT,
    "connections.UnreachedError": CAUGHT,
    "draft.UnsafeTextError": "It is a bug when it happens, and is told as one.",
    "headings.DiskError": "It holds the files, and init.disk_stop has the words.",
    "llm.Misfit": "It goes to ai-error.log, and to the AI when it is asked once more.",
    "pages.DoubtError": "It asks for the same answer again, and stops nothing.",
    "reformat.FaultError": A_PART,
    "reformat.LeftError": A_PART,
    "reformat.RefusedError": A_PART,
    "roles.BusyError": CAUGHT,
    "roles.VaultAwayError": "It has its parts apart, and roles.VaultAwayStop puts them in order.",
    "sources.SourceDownError": CAUGHT,
    "ui.ReaderGoneError": "It ends the command, and nobody is there to read why.",
    "vault_files.NoteChangedError": CAUGHT,
    "web.RobotsRefusedError": CAUGHT,
}
JOINED = ("with_more", "and_said")  # what puts one sentence after another
AS_IT_IS = ("Reason", "with_details", "rstrip", "strip", "format", "without_details", "sentence")


class Stop(NamedTuple):
    """One way that a command can stop: where in the code, and the words, with FILLED_IN for what cannot be seen."""

    where: str
    line: int
    text: str


class Module:
    """A module of the package, to follow a name in it to the words that it stands for."""

    def __init__(self, name: str) -> None:
        self.name, self.tree = name, PACKAGE[name]
        self.values = vars(importlib.import_module(f"rolecrawl.{name}"))
        self.functions = {node.name: node for node in self.tree.body if isinstance(node, Function)}

    def stops(self) -> list[Stop]:
        """Every stop of this module, once for each way that its words can turn out."""
        return [
            Stop(f"{self.name}.{getattr(top, 'name', '')}", call.lineno, text)
            for top in self.tree.body
            for call in ast.walk(top)
            if isinstance(call, ast.Call) and call.args and ast.unparse(call.func).split(".")[-1] in STOPS
            if not (isinstance(call.args[0], ast.Constant) and not isinstance(call.args[0].value, str))  # an exit code
            for text in self.said(call.args[0], top)
        ]

    def said(self, node: ast.AST | None, top: ast.AST, deep: int = 6) -> list[str]:
        """What an expression inside `top` can say. FILLED_IN alone when the code does not show it."""
        ways: list[str] = []
        if deep == 0 or node is None:
            pass
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            ways = [node.value]
        elif isinstance(node, ast.JoinedStr):
            ways = self.joined([self.said(part, top, deep) for part in node.values], "")
        elif isinstance(node, ast.FormattedValue):
            ways = self.said(node.value, top, deep - 1)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            ways = self.joined([self.said(node.left, top, deep), self.said(node.right, top, deep)], "")
        elif isinstance(node, ast.IfExp):
            ways = self.said(node.body, top, deep) + self.said(node.orelse, top, deep)
        elif isinstance(node, (ast.Name, ast.Attribute)):
            ways = self.named(node, top, deep)
        elif isinstance(node, ast.Call):
            ways = self.called(node, top, deep)
        return [*dict.fromkeys(ways)][:60] or [FILLED_IN]

    def joined(self, parts: list[list[str]], between: str) -> list[str]:
        return [between.join(way) for way in itertools.islice(itertools.product(*parts), 60)]

    def value(self, node: ast.AST) -> Any:
        """What a name at the top of this module, or of one that it imports, stands for. None when it is none of these."""
        if isinstance(node, ast.Name):
            return self.values.get(node.id)
        return getattr(self.value(node.value), node.attr, None) if isinstance(node, ast.Attribute) else None

    def named(self, node: ast.Name | ast.Attribute, top: ast.AST, deep: int) -> list[str]:
        """What a name says: what this function gives it, or what it is at the top of a module."""
        name, ways = ast.unparse(node), []
        for at in ast.walk(top):
            if isinstance(at, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and at.value:
                to = at.targets if isinstance(at, ast.Assign) else [at.target]
                more = any(ast.unparse(part) == name for part in ast.walk(at.value) if isinstance(part, ast.Name))
                if name in map(ast.unparse, to) and not more:  # "why = with_more(why, …)" only adds to it
                    ways += self.said(at.value, top, deep - 1)
        found = self.value(node)
        return [way for way in ways if way] or ([str(found)] if isinstance(found, str) else [])

    def called(self, node: ast.Call, top: ast.AST, deep: int) -> list[str]:
        """What a call gives back: of what joins sentences, or of a function of the package, by what it returns."""
        name = ast.unparse(node.func).split(".")[-1]
        if name in JOINED:
            return [re.sub(r"\s+", " ", way) for way in self.joined([self.said(a, top, deep) for a in node.args], " ")]
        if name in AS_IT_IS:
            words_of = (
                node.func.value if isinstance(node.func, ast.Attribute) and name in AS_IT_IS[2:5] else node.args[0]
            )
            return self.said(words_of, top, deep)
        found = self.value(node.func)
        if not isinstance(found, FunctionType) or not found.__module__.startswith("rolecrawl."):
            return []
        its = MODULES(found.__module__.removeprefix("rolecrawl."))
        if (function := its.functions.get(found.__name__)) is None:
            return []
        gives = [at.value for at in ast.walk(function) if isinstance(at, ast.Return)]
        return [way for given in gives for way in its.said(given, function, deep - 1) if way]


MODULES = functools.cache(Module)
# Where the words of another message stand in a stop: at its start or its end, or as a sentence of their own.
ANOTHER = re.compile(rf"(?:^|[:.] |\n){FILLED_IN}(?:$| [A-Z{FILLED_IN}]|\n|\.$)")


def every_stop() -> list[Stop]:
    """The stops of every module whose words the code shows, in part at least."""
    found = [stop for name in PACKAGE if name != "__main__" for stop in MODULES(name).stops()]
    return [stop for stop in found if stop.text.strip(f"{FILLED_IN}~ ")]


def filled(text: str) -> str:
    """The words of a stop with something in each place that is filled in when it is said."""
    return re.sub(rf"{FILLED_IN}(?= [A-Z])", "It was.", text).replace(FILLED_IN, "X").strip()


# How each stop ends that says no next step, and why that is well.
NO_STEP = {
    "The message above says why, and what to do.": "What to do is there.",
    "The messages above say why, and what to do.": "What to do is there.",
    "Its card leaves Drafting when that draft ends.": "That work is going on already, and it says when it ends.",
    "Its card leaves Adding when that ends.": "That work is going on already, and it says when it ends.",
    f"came back without most of its sections, such as {FILLED_IN}.": "Each command that catches it says what to do.",
    "it is only in the cloud": "It is caught, and what lists the role says what to do.",
}


PASSED_ON = "It passes on words that were written, and are held to this, somewhere else."
BY_ITS_KIND = "This kind of error writes its own words, and test_an_error_that_writes_its_own_words tries them."
# Each stop whose words the code does not show at that place, by where it is and what it is given, and why that is well.
UNSEEN = {
    "add.main: e": BY_ITS_KIND,
    "binned.stop_if_it_cannot_say: e.summary": PASSED_ON,
    "cli.run: names.Reason('\\n'.join(mistakes.values()), cause=names.YOUR_COPY)": PASSED_ON,
    "cv._reader: said": PASSED_ON,
    "draft.look_first: stop": PASSED_ON,
    "draft.look_first: str(e)": PASSED_ON,
    "draft.preflight: str(e)": PASSED_ON,
    "draft.report: out.away": BY_ITS_KIND,
    "draft.report: out.moved": "test_draft.py holds its words to a next step.",
    "export.main: str(e)": PASSED_ON,
    "files.note_text: path": BY_ITS_KIND,
    "files.stop_if_too_long: stop": PASSED_ON,
    "init.stop_for_vault_away: e.says('the setup stopped here', f', then run {init} again')": BY_ITS_KIND,
    "job_boards.whole: saved_files.saved('companies.json')": BY_ITS_KIND,
    "llm.busy_call: limit": BY_ITS_KIND,
    "llm.count_call: limit": BY_ITS_KIND,
    "llm.stop_without_prices: names.Reason(f'{e}', short, cause=names.YOUR_COPY)": PASSED_ON,
    "preview.show: ' '.join(faults)": PASSED_ON,
    "research.main: str(e)": PASSED_ON,
    "research.still_there: e": BY_ITS_KIND,
    "roles.stop_without_vault: e": BY_ITS_KIND,
    "run.finish: e": BY_ITS_KIND,
    "run.end_dry_run: stop": PASSED_ON,
    "run.finish: stop": PASSED_ON,
    "run.write_roles: e": BY_ITS_KIND,
    "saved_files.load_state: p": BY_ITS_KIND,
    "schedule.stop_for: problem": PASSED_ON,
    "sent._whose: names.short(roles.why_left_alone(odd.name))": PASSED_ON,
    "status.why_unread: note": BY_ITS_KIND,
    "watch.day_limit_reached: llm.calls_limit()": BY_ITS_KIND,
    "watch.watch: e": BY_ITS_KIND,
    "watch.watch: watcher.for_init": PASSED_ON,
    "why.main: listings.printable(never_seen(cfg, asked, days))": "test_why.py holds its words to a next step.",
}


class Stops(unittest.TestCase):
    """Each stop in the code says what to do, and shows its parts in the order of decision 0093.

    It follows the words of a stop through names, choices and calls inside the package, and tries each way that they can
    turn out. Where words come from an error that was caught or from another program, it sees none: that message is held
    to this where it is written, or it cannot be tested here. So a stop that ends with such words is let through.
    """

    def test_each_stop_says_what_to_do(self) -> None:
        for stop in every_stop():
            if not stop.text.endswith((*NO_STEP,)) and not ANOTHER.search(stop.text):
                with self.subTest(f"{stop.where}, line {stop.line}"):
                    self.assertTrue(
                        ui.parts(filled(stop.text)).to_do,
                        f"{stop.text!r} has no next step. If it has one, add the word that it begins with to _VERBS in ui.py",
                    )

    def test_each_stop_shows_its_parts_in_order_each_on_a_line(self) -> None:
        for stop in every_stop():
            said = filled(stop.text)
            self.assertNotRegex(said, r"(?m)^(?:[ \t]|- )")
            parts = ui.parts(said)
            with self.subTest(f"{stop.where}, line {stop.line}"):
                details = f"Details: {parts.details}" if parts.details else ""
                first, then = (parts.happened, parts.to_do) if parts.happened else (parts.to_do, "")
                in_order = "\n".join(part for part in (f"Error: {first}", then, details) if part)
                self.assertEqual(AStop().shown(said).rstrip("\n"), in_order)

    def test_each_stop_is_written_with_a_capital_unless_a_name_comes_first(self) -> None:
        for stop in every_stop():
            if stop.text != "it is only in the cloud":  # NO_STEP: what lists the role says it after a colon
                with self.subTest(
                    f"{stop.where}, line {stop.line}"
                ):  # an error changes no letter, as it can begin with a role
                    self.assertEqual(filled(stop.text)[:1], ui.sentence(filled(stop.text))[:1], stop.text)

    def test_it_follows_the_words_of_a_stop_to_where_they_are(self) -> None:
        code = """
def f(x):
    why = "It is gone." if x else NOWHERE
    raise SystemExit(names.Reason(f"{why} Nothing was changed.", cause=x))
"""
        module = Module("ui")
        module.tree, module.values = ast.parse(code), module.values | {"NOWHERE": "It never was."}
        said = [stop.text for stop in module.stops()]
        self.assertEqual(said, ["It is gone. Nothing was changed.", "It never was. Nothing was changed."])

    def test_it_reads_the_stops_and_not_a_few_of_them(self) -> None:
        self.assertGreater(len({(stop.where, stop.line) for stop in every_stop()}), 150)

    def test_what_needs_no_step_has_none(self) -> None:
        without = [stop.text for stop in every_stop() if not ui.parts(filled(stop.text)).to_do]
        unused = [end for end in NO_STEP if not any(text.endswith(end) for text in without)]
        self.assertEqual(unused, [], "take it out of NO_STEP")

    def test_a_stop_whose_words_cannot_be_seen_is_known(self) -> None:
        unseen = set()
        for name in PACKAGE.keys() - {"__main__"}:
            module = MODULES(name)
            for top in module.tree.body:
                for call in ast.walk(top):
                    if (
                        not (isinstance(call, ast.Call) and call.args)
                        or ast.unparse(call.func).split(".")[-1] not in STOPS
                    ):
                        continue
                    given = call.args[0]
                    code = [at.value for at in ast.walk(given) if isinstance(at, ast.Constant)]
                    if (code and not any(isinstance(value, str) for value in code)) or ast.unparse(given) == "code":
                        continue  # an exit code, where the words have been said already
                    if not any(way.strip(f"{FILLED_IN}~ ") for way in module.said(given, top)):
                        unseen.add(f"{name}.{getattr(top, 'name', '')}: {ast.unparse(given)}")
        self.assertEqual(sorted(unseen), sorted(UNSEEN), "read where its words come from, then add it to UNSEEN")

    def test_an_error_that_writes_its_own_words_says_what_to_do(self) -> None:
        note = Path("Roles", "Acme", "Index.md")
        away = roles.VaultAwayError("Your vault is not at ~/Vault", "Your vault is away", "Connect its drive")
        for error in (
            files.NotTextError(note),
            saved_files.DamagedError(note),
            saved_files.DamagedError(note, " on line 3"),
            llm.CallLimitError(1),
            roles.VaultAwayStop(away),
            SystemExit(away.says("the setup stopped here", ", then run init again")),
        ):
            with self.subTest(type(error).__name__):
                parts = ui.parts(str(error))
                self.assertTrue(parts.happened and parts.to_do, parts)
                self.assertTrue(str(error)[0].isupper(), "nothing puts the capital there later (ui.error)")

    def test_every_kind_of_error_is_read_or_has_a_reason_not_to_be(self) -> None:
        kinds = {
            f"{name}.{kind.__name__}"
            for name in PACKAGE
            if name != "__main__"
            for kind in MODULES(name).values.values()
            if isinstance(kind, type) and issubclass(kind, BaseException) and kind.__module__ == f"rolecrawl.{name}"
        }
        unread = {kind for kind in kinds if kind.split(".")[1] not in STOPS}
        self.assertEqual(sorted(unread), sorted(NO_STOPS), "add a new one to STOPS, or to NO_STOPS with the reason")


# ---------- each line that a run, a search or the watcher logs, as a terminal shows it ----------

LEVELS = ("info", "warning", "error", "critical")
PLACE = re.compile(r"%[-+ #0]*\d*(?:\.\d+)?[a-z]")  # where a line of a log has something filled in


def is_logged(call: ast.AST) -> bool:
    """Whether this code writes a line to a log."""
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute) or call.func.attr not in LEVELS:
        return False
    return bool(re.search(r"(?:^|[._])log(?:ger)?$|getLogger\(.*\)$", ast.unparse(call.func.value)))


def shown_of(module: Module, call: ast.Call, top: ast.AST) -> list[str]:
    """What a terminal shows of a line that this code logs, for each way that its words turn out. Nothing for LOG_ALONE."""
    extra = next((each.value for each in call.keywords if each.arg == "extra"), None)
    if extra is not None and ast.unparse(extra).endswith("LOG_ALONE"):
        return []
    of_its_own = [
        each
        for each in ast.walk(extra or ast.Constant(0))
        if isinstance(each, ast.Call) and ast.unparse(each.func).endswith("on_screen")
    ]
    shown = []
    for text in (way for each in of_its_own for way in module.said(each.args[0], top)):
        record = logging.LogRecord("x", logging.INFO, "", 0, "", (), None)
        vars(record).update(log_lines.on_screen(text))
        shown.append(log_lines.for_a_person(record))
    if of_its_own:
        return [*dict.fromkeys(shown)]
    for line in module.said(call.args[0], top):
        for filled_in in itertools.islice(itertools.product(*(module.said(a, top) for a in call.args[1:])), 60):
            record = logging.LogRecord("x", logging.INFO, "", 0, PLACE.sub("%s", line), filled_in, None)
            shown.append(log_lines.for_a_person(record))
    return [*dict.fromkeys(shown)]


def every_line(name: str) -> list[Stop]:
    """Every line that this module logs and a terminal shows, whose words the code shows in part at least."""
    module = MODULES(name)
    # Of a class, each method by itself, as a name in one says nothing of the same name in another
    tops = [part for top in module.tree.body for part in (top.body if isinstance(top, ast.ClassDef) else [top])]
    return [
        Stop(f"{name}.{getattr(top, 'name', '')}", call.lineno, text)
        for top in tops
        for call in ast.walk(top)
        if isinstance(call, ast.Call) and is_logged(call)
        for text in shown_of(module, call, top)
        if text.strip(f"{FILLED_IN}~ .")
    ]


NAME_ALONE = "it begins with a name and a colon, and does not say what of it"


def ill_said(text: str) -> list[str]:
    """What is wrong with a line of a log as a person at a terminal reads it, of all that can be counted."""
    said = filled(names.split_details(text)[0])
    found = faults(Text("", 0, text))
    if ui.sentence(said)[:1] != said[:1]:
        found.append("it begins with a small letter")
    if small := re.search(r"[.?!] (?!(?:python |docker compose .*)?rolecrawl\b)[a-z]\w*(?![\w.])", said):
        found.append(f'a sentence begins with a small letter: "{small[0][2:]}"')
    if re.search(r"\S {2,}\S", said):
        found.append("two parts of it are kept apart by spaces")
    if ";" in said:
        found.append("it has a semicolon, where two sentences are clearer")
    if re.match(r"[A-Z][a-z]+(?: [a-z]+){0,2}: ", text):
        found.append("it begins as one with a label does")
    if re.match(rf"{FILLED_IN}(?:, {FILLED_IN})?: ", text):
        found.append(NAME_ALONE)
    if re.match(r"(?:Cannot|Could not|Not)\b", said):
        found.append("it does not say what could not, or was not")
    if re.search(r"\d[\d.]*s\b|%", said):
        found.append("it has seconds or a sign as a log has them")
    return found


class Lines(unittest.TestCase):
    """Each line that a log shows on the screen is a whole sentence, held to the rules for every message (decision 0094).

    It reads what a run, `collect`, `discover` and `watch` can log, and so every module, as each of these reaches most of
    them. Where a line passes on words from elsewhere, those are held to this where they are written.
    """

    def test_each_line_of_a_log_is_plain_sentences_on_the_screen(self) -> None:
        for name in PACKAGE.keys() - {"__main__"}:
            for line in every_line(name):
                with self.subTest(f"{line.where}, line {line.line}"):
                    found = ill_said(line.text)
                    if name == "add":  # it takes several links, so each line begins with the one that you typed
                        found = [fault for fault in found if fault != NAME_ALONE]
                    self.assertEqual(found, [], line.text)

    def test_it_finds_each_fault_of_a_line(self) -> None:
        for code, fault in (
            ('log.info("%s: at %s", a, b, extra=on_screen(f"added {a}."))', "small letter"),
            ('log.info("the board is read; trying again")', "semicolon"),
            ('log.info("include %-6s  %s", a, b)', "kept apart by spaces"),
            ('log.info("%s was read. next is %s", a, b)', 'a sentence begins with a small letter: "next"'),
            ('log.info("Good match: %s", a)', "as one with a label does"),
            ('log.info("%s: %s", a, b)', "a name and a colon"),
            ('log.info("cannot read it: %s", a)', "what could not"),
            ('log.info("x", extra=on_screen("Read in 0s."))', "seconds"),
            (f'log.warning("it was open, {"word " * 25}")', "words, and may have 25"),
            ('log.warning("the roles_dir cannot be read")', "a name that only the code has"),
        ):
            with self.subTest(code):
                module = Module("run")
                module.tree = ast.parse(code)
                call = next(each for each in ast.walk(module.tree) if is_logged(each))
                assert isinstance(call, ast.Call)
                found = [each for text in shown_of(module, call, module.tree) for each in ill_said(text)]
                self.assertIn(fault, "\n".join(found))
        module.tree = ast.parse('log.info("9 in 0s", extra=log_lines.LOG_ALONE)')
        self.assertEqual(shown_of(module, next(filter(is_logged, ast.walk(module.tree))), module.tree), [])  # type: ignore[arg-type]

    def test_it_reads_the_lines_and_not_a_few_of_them(self) -> None:
        found = {(line.where, line.line) for name in PACKAGE.keys() - {"__main__"} for line in every_line(name)}
        self.assertGreater(len(found), 120)
