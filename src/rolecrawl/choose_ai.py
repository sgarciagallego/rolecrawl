"""Which AI does the work: a question of ./rolecrawl init, and all that init --only ai asks (decisions 0050 and 0090).

What it says of each AI comes from its row in ai.PROVIDERS, so a new row is offered here by itself.
"""

from __future__ import annotations

import os
import socket
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import urlsplit

from . import ai, answers, asking, files, llm, settings, settings_file, systems, ui

# The ways to have an AI, as a person thinks of them, and the rows that are each.
GROUPS: tuple[tuple[str, Callable[[ai.Provider], bool]], ...] = (
    ("With a plan you already pay for", lambda row: bool(row.program_name)),
    ("With a key, which you pay for by use", lambda row: not row.program_name and not row.own_server),
    ("On your own computer, which has to be a strong one", lambda row: row.own_server),
)
WHICH = "Which AI should read your CV and rate jobs?"
# first_know of ai.py in one short sentence, for a page of setup. Only what changes who can read or keep the CV, or can cost
# money that nobody expects.
NOTES = {
    "Codex": "Codex may spend credits you have bought once your plan runs out.",
    "DeepSeek": "DeepSeek stores your CV in China, and trains on it unless you opt out.",
    "Gemini": "People at Google may read your CV unless you turn billing on.",
    "Mistral": "Mistral trains on your CV unless you opt out.",
}
MODEL = "Which of its models should it use?"
REFUSED = (ai.Fault.SIGNED_OUT, ai.Fault.WAY_IN)
CLAUDE_CODE = "claude-code"
Fault = ai.Fault
NOT_REACHED = (Fault.UNREACHED, Fault.BLOCKED_BY_NETWORK, Fault.SLOW, Fault.BUSY, Fault.OVERLOADED, Fault.DROPPED)
# Nothing was asked, or what came back says nothing of the account. rolecrawl's own limits are BROKEN too
NOT_TESTED = (Fault.OFF, Fault.MISSING, Fault.NO_KEY, Fault.BLOCKED, Fault.NO_SEARCH, Fault.BROKEN)
NOT_ASKED = "was not tested"
# What was wrong with each AI that this setup has tried, None for nothing. For the whole process, as the questions fill it
# and what init does after them reads it, with no object that both have
tried: dict[str, llm.ClaudeError | None] = {}
AGAIN = "init --only ai"  # it needs settings: see later()
SERVER = "host.docker.internal"  # the name compose.yaml gives the server, inside the container


def later() -> str:
    """How to come back to the question on the AI, to follow "to use another AI,". A first setup has to end before that."""
    first = "" if files.config_path().exists() else "finish setup, and "
    return f"{first}run {files.program()} {AGAIN}"


def title(row: ai.Provider) -> str:
    """What a person calls it: "Claude Code", or "Gemini"."""
    return row.program_name or row.label


def first_know(row: ai.Provider) -> str:
    """What someone could regret not knowing before they choose it, or "" when its row says nothing."""
    return str(getattr(row, "first_know", ""))


def answer(why: llm.ClaudeError | None) -> str:
    """What the short question showed of an AI. Setup says one of these four, and no more than was tested."""
    if why is None:
        return "works"
    if why.fault in NOT_REACHED or not why.reached:
        return "could not be reached"
    asked = why.fault is Fault.BLOCKED and why.said  # the AI's own words, and rolecrawl knows what to do about them
    return NOT_ASKED if why.fault in NOT_TESTED and not asked else "refused"


def when_tested(why: llm.ClaudeError) -> str:
    """The same of an AI that did not work, for what is said of it later: "refused when it was tested"."""
    ended = answer(why)
    return ended if ended == NOT_ASKED else f"{ended} when it was tested"


def result(row: ai.Provider, why: llm.ClaudeError | None) -> str:
    """The same as a sentence or more, with the reason: "Claude Code works.", or "Claude Code refused. Your …"."""
    return ai.with_more(f"{title(row)} {answer(why)}.", *([str(why)] if why else []))


def has_key(row: ai.Provider) -> bool:
    return any(os.environ.get(name) for name in row.keys)


def needs_key(row: ai.Provider) -> bool:
    """Whether it cannot work without a key. A server of your own can, until it refuses."""
    return bool(row.keys) and not row.key_optional and not row.own_server


def not_ready(row: ai.Provider) -> tuple[str, str]:
    """What an AI lacks on this computer, and what to do about it. Two empty texts when it lacks nothing."""
    if row.program_name:
        try:
            if ai.signed_out(row):
                return f"{title(row)} is signed out", f"To fix it, {ai.sign_in(row)}"
        except ai.Failed as e:
            here = "cannot be used in the container" if systems.in_image() else "is not on this computer"
            lacks = here if e.fault is ai.Fault.MISSING else "cannot be used yet"
            return f"{title(row)} {lacks}", e.detail
    elif needs_key(row) and not has_key(row):
        return f"{title(row)} has no key yet", f"Make one at {row.key_page}"
    return "", ""


def ready() -> list[str]:
    """The AIs that can work at once: one that is signed in, or has its key. One of your own computer is never known to."""
    return [name for name, row in ai.PROVIDERS.items() if not row.own_server and not not_ready(row)[0]]


def answers_at(url: str) -> bool:
    """Whether a server of your own is running at this address. Nothing is sent to it."""
    at = urlsplit(url)
    try:
        with socket.create_connection((at.hostname or "", at.port or 80), timeout=0.3):
            return True
    except (OSError, ValueError):
        return False


def server_url(row: ai.Provider) -> str:
    """The usual address of a server of your own, as this process reaches it."""
    return row.url.replace("localhost", SERVER) if systems.in_image() else row.url


def state(row: ai.Provider) -> str:
    """ "ready" when an AI can work at once, "here" when it can once you sign in or give its key, or "away"."""
    if row.program_name:
        try:
            return "here" if ai.signed_out(row) else "ready"
        except ai.Failed as e:
            return "away" if e.fault is ai.Fault.MISSING else "here"
    if row.own_server:
        return "here" if row.url and answers_at(server_url(row)) else "away"
    return "ready" if has_key(row) else "here"


def usable(now: str) -> list[tuple[ai.Provider, str]]:
    """The AIs that can be used on this computer, each with its state, and the one that does the work `now` in any case.

    A plan's program comes first, then the ones with a key by their name, and then your own servers.
    """
    rows = [row for _, belongs in GROUPS for row in sorted(filter(belongs, ai.PROVIDERS.values()), key=title)]
    with ThreadPoolExecutor() as pool:  # each program takes a moment to say whether somebody is signed in
        states = list(pool.map(state, rows))
    return [(row, how) for row, how in zip(rows, states, strict=True) if how != "away" or row.name == now]


def label(row: ai.Provider) -> str:
    """An AI as a page lists it: with the plan it needs, or what a day costs."""
    if row.program_name:
        best = " (recommended)" if row.name == "claude-code" else ""
        return f"{title(row)}, with a {row.label} plan{best}"
    return f"{title(row)}, about {row.a_day} a day" if row.a_day else title(row)


def how_to_sign_in(row: ai.Provider) -> str:
    """What to do about an AI that is signed out, beside an open page of setup."""
    if systems.in_image() and row.sign_in_server:  # a container has only the variables that it was started with
        return f"To fix it, press Ctrl+C, and {ai.sign_in(row)}. Then run {files.program()} init again."
    return row.sign_in_short.replace(" on the computer with rolecrawl", " in another window") + " Then press Enter."


def about(row: ai.Provider, is_ready: bool) -> str:
    """One line on an AI: what it costs, what it cannot do, and whether it was checked here."""
    if row.program_name:
        costs = "Counts towards your plan's limits"
    elif row.own_server:
        costs = "Costs nothing"
    else:
        costs = f"About {row.a_day} for a full day" if row.a_day else "You pay for what is used"
    line = f"{title(row)}: {costs}.{'' if row.web else ' No company research.'}"
    if not row.checked:
        line += " Not checked yet."
    return line + (" Ready to use." if is_ready and not tried.get(row.name) else "")


def chosen(have: dict[str, Any]) -> ai.Provider:
    return ai.PROVIDERS[ai.named(have)[1]]


def ai_line(have: dict[str, Any]) -> str:
    """The AI on the page to check, with what it still lacks."""
    row = chosen(have)
    others = {title(ai.PROVIDERS[ai.named(have, step)[1]]): step for step in ("research", "drafts")}
    others.pop(title(row), None)
    text = title(row) + ("" if row.program_name or row.own_server else ", paid by use")
    text += "".join(f". {name} does the {step}" for name, step in others.items())
    lacks = not_ready(row)[0]
    if not lacks and (why := tried.get(row.name)):
        lacks = f"It {when_tested(why)}"
    return f"{text}. {lacks}" if lacks else text


def ask_ai(have: dict[str, Any], whole: Callable[[], dict[str, Any]]) -> None:
    """Ask which AI does the work, put it in `have`, and see that it answers.

    `whole` gives the settings so far as a whole config.toml, for the one short question that tries it.
    """
    can = ready()
    rows: list[ai.Provider] = []
    for group, belongs in GROUPS:
        if some := [row for row in ai.PROVIDERS.values() if belongs(row)]:
            asking.explain(f"{group}:")
            for row in some:
                rows.append(row)
                ui.step(len(rows), about(row, row.name in can))
    now = ai.named(have)[1] if have.get("ai_provider") or have.get("claude_backend") else next(iter(can), "")

    def pick(answer: str) -> ai.Provider:
        """The row with this number or this name."""
        text = answers.needed(answer).rstrip(".").casefold()
        if text.isdecimal() and 1 <= int(text) <= len(rows):
            return rows[int(text) - 1]
        if named := [row for row in rows if text in (row.name, title(row).casefold())]:
            return named[0]
        raise ValueError(f"Type a number from 1 to {len(rows)}.")

    row = asking.ask(
        WHICH,
        str([r.name for r in rows].index(now) + 1) if now else "",
        pick,
        hint=f"{files.page('choosing-an-ai.md')} compares them.",
        told=lambda _typed, picked: f"{title(picked)}.",
    )
    if know := first_know(row):
        ui.warn(know)
    was = dict(have)
    for line in use(have, row):
        ui.say(line)
    if row.own_server:
        ask_server(have, row, row.name == now)
    if not get_ready(have, row, whole) and row.name != now and now in can:
        picked = dict(have)
        have.clear()
        have.update(was)
        if not (have.get("ai_provider") or have.get("claude_backend")):
            have["ai_provider"] = now
        if still_works(chosen(have), whole):
            ui.say(f"{title(chosen(have))} goes on doing the work until then.")
            return
        have.clear()
        have.update(picked)
        ui.say(f"{title(row)} is chosen all the same. Until it is ready, no job is rated.")


def still_works(row: ai.Provider, whole: Callable[[], dict[str, Any]]) -> bool:
    """Whether the AI from before answers. A sign-in does not show it, so it is asked, unless this setup did already."""
    if row.name not in tried and (why := try_out(whole(), say=True)):
        say_result(row, why)
    return tried[row.name] is None


def use(have: dict[str, Any], row: ai.Provider) -> list[str]:
    """Name this AI in the settings, and take out a model or an address that only another AI has. Returns what to say."""
    have["ai_provider"], out = row.name, []
    if have.get("claude_backend"):
        have["claude_backend"] = ""  # the older name of ai_provider
    for step, (_, model) in ai.STEPS.items():
        if have.get(model) and settings.another_ai(have[model], ai.PROVIDERS[ai.named(have, step)[1]]):
            out.append(f"{model} was {have[model]}, which {title(row)} does not have. rolecrawl picks one instead.")
            have[model] = ""
    if have.get("ai_url") and not any(ai.PROVIDERS[ai.named(have, step)[1]].own_server for step in ai.STEPS):
        have["ai_url"] = ""
    return out


def address(typed: str) -> str:
    """Where a server of your own answers, whole."""
    if not typed.lower().startswith(("http://", "https://")):
        host = SERVER if systems.in_image() else "localhost"
        raise ValueError(f"Give the whole address, such as http://{host}:11434/v1.")
    if settings.in_the_clear(typed):
        raise ValueError("Use https:// there, or your evidence would cross the internet unencrypted.")
    return typed


def ask_server(have: dict[str, Any], row: ai.Provider, same: bool) -> None:
    """Where an AI on your own computer answers, and which of its models to use when rolecrawl has no choice for it.

    `same` says that it did the work before, so the settings hold its own address and model.
    """
    now, usual, hint = have.get("ai_url") if same else "", server_url(row), ""
    if systems.in_image():
        hint = (
            f"In a container, localhost is the container itself. {SERVER} is this server, and the AI on it has to "
            "answer on more than its own localhost."
        )
    have["ai_url"] = asking.ask("At which address does it answer?", now or usual, address, hint=hint)
    if not row.pick:
        now = have.get("review_model") if same else ""
        have["review_model"] = asking.ask(MODEL, now or "", answers.needed)


def get_ready(have: dict[str, Any], row: ai.Provider, whole: Callable[[], dict[str, Any]]) -> bool:
    """Take its key when it needs one, and try it at once. What is wrong is said, and setup goes on.

    Returns False when it has no program, sign-in or key, so it can do nothing yet.
    """
    if row.program_name:
        lacks, fix = not_ready(row)
        if lacks:
            ui.warn(lacks, f"{fix.rstrip('.')}. Then {later()}.")
            return False
    typed, needed = "", needs_key(row)
    while True:
        if needed and not has_key(row) and not (typed := ask_key(row)):
            return False
        why = try_out(whole(), say=True)
        if why and why.fault in REFUSED and row.keys and not row.program_name:
            if has_key(row):
                ui.warn(f"{title(row)} refused that key. Copy the whole of it, or make another.")
            else:
                ui.warn(f"{title(row)} asks for a key. It is the one you gave that server.")
            for name in row.keys:
                os.environ.pop(name, None)
            needed = True
            continue
        if typed:
            keep_key(row, typed)
        say_result(row, why)
        if why:
            ui.say(f"It is set all the same. To test it again, or to use another AI, {later()}.")
        elif row.billed and not have.get("monthly_budget"):
            ui.say("To stop it at an amount each month, set monthly_budget in config.toml.")
        return True


def say_result(row: ai.Provider, why: llm.ClaudeError | None) -> None:
    """Show what the short question showed, line by line."""
    if why:
        ui.warn(f"{title(row)} {answer(why)}", str(why))
    else:
        ui.ok(f"{title(row)} {answer(why)}")


def ask_key(row: ai.Provider) -> str:
    """The key you paste, set for this process, or "" when you have none yet."""
    file = ui.short(files.env_file())
    make = f"Make one at {row.key_page}. " if row.key_page else ""
    hint = (
        f"{make}It is saved in {file}, which only you can read, and sent to {title(row)} alone. "
        "Nothing shows while you paste it."
    )
    none = f"Without a key it rates nothing. Once you have one, {later()}."
    while True:
        typed = ui.ask_hidden(f"What is your {title(row)} key?", "optional", hint)
        if typed is None:
            ui.warn(f"This terminal would show the key, so it is not asked for. Put {row.keys[0]}=<key> in {file}.")
            return ""
        if typed.strip("'\"").casefold() == asking.BACK:
            raise asking.BackError
        key = typed.strip("'\" ")
        if not key:
            ui.say(none)
            return ""
        if could_be_a_key(key):
            os.environ[row.keys[0]] = key
            return key
        ui.warn("That is no key: it has a space or another sign that none has")
        hint = ""


def could_be_a_key(typed: str) -> bool:
    """Whether this can be a key at all: no maker's has a space or an accent."""
    return bool(typed) and typed.isascii() and typed.isprintable() and " " not in typed


def keep_key(row: ai.Provider, key: str) -> None:
    """Save the key in the key file, and nowhere else."""
    if why := save_key(row, key):
        ui.warn(f"{why}.", f"Put {row.keys[0]}=<key> there yourself.")
    else:
        ui.say(f"Saved the key in {ui.short(files.env_file())}, which only you can read.")


def save_key(row: ai.Provider, key: str) -> str:
    """Save the key in the key file. Why that failed, or ""."""
    try:
        files.save_key(row.keys[0], key)
    except OSError as e:
        return f"The key could not be saved in {ui.short(files.env_file())}: {e.strerror}"
    return ""


def trying(row: ai.Provider) -> str:
    """What is said while an AI is tried, which can take a minute."""
    return f"Asking {title(row)} one short question..."


def of_the_ai(have: dict[str, Any]) -> dict[str, Any]:
    """The settings that only one AI may have: its name, address and models."""
    names = ("ai_provider", "claude_backend", "ai_url", *(model for _, model in ai.STEPS.values()))
    return {name: have[name] for name in names if name in have}


def try_out(raw: dict[str, Any], say: bool = False) -> llm.ClaudeError | None:
    """What is wrong when the AI in these settings, which may not be written yet, is asked one short question."""
    cfg = settings.load(raw)
    row = llm.chosen(cfg, "review").provider
    if say:
        ui.say(trying(row))
    settings_file.keep_settings(cfg)
    try:
        tried[row.name] = why = llm.first_question(cfg)
    finally:
        settings_file.keep_settings(None)
    return why
