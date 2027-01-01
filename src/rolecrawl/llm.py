"""Calls to the AI for the review, research and drafting stages.

The settings name an AI and a model for each step, and `chosen` is the one place that reads them (decision 0049). Every
call is given what it answers, as `by`. ai.py holds the table of the AIs.

Three kinds of call, the same whatever answers:

- `verdict`: one request, no tools, an answer in the form of a JSON schema. Used to review adverts.
- `writing`: one request, no tools, Markdown back. Used by the writing step of deep research,
  which holds your evidence.
- `research`: the AI may search and read the web and hands back its findings, either as
  Markdown or, given a schema, as a dict matching it.

All three end in `_ask`, the one place that reaches an AI. What it needs is the same for every AI, so it is here: the
budget, the day's count, the cost of each answer and the message for each fault (`WORDS`). An answer in the form of a
schema is checked here too, and asked for once more when it does not fit (`usable`).

Every answer that is billed is priced (`cost`) and added to usage.json in your state folder, by month. Once a month's
total reaches `monthly_budget`, or the AI says the credit has run out, calls stop with a BudgetError, which
ends the run instead of failing one advert at a time.

Each `verdict`, `writing` and `research` call counts as one call that day, however many requests it makes, in
usage.json too. Asking once more, when an answer did not fit, is a call of its own. Each is counted before it is made, and once the day's count reaches `max_calls_per_day`, calls stop
with a CallLimitError until midnight (`count_call`).
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

from . import (
    ai,
    ai_anthropic,
    ai_claude_code,
    ai_program,
    files,
    last_failures,
    logs,
    names,
    saved_files,
    systems,
    ui,
)
from .saved_files import StateBusyError, load_state, update_state
from .settings import SETTINGS
from .settings_file import Config, config

MOST_REQUESTS = 12  # in one research call: each time the AI pauses and goes on, and one reminder to hand its answer in

# What answers in the AI's place, once `demo` has set it to its saved answers. No request is then made or counted.
# A global, as a question can come from any thread of a run.
saved: Callable[[ai.Ask], str] | None = None


# What an alert says when there is no shorter form of the reason, which Status.md has in full
COULD_NOT = "The AI could not be used. Status.md says why."


class ClaudeError(RuntimeError):
    """A call that came back without a usable answer. Its text is rolecrawl's own, so a note, an alert or a log can hold it.

    `fault` is what went wrong. `said` is what the AI said of it, which can quote what it was sent, a key or a path:
    only the day's file in reviews/ and the file `keep` writes have it. `why` is the text with its short form for an
    alert, which str() of an error drops. `reached` is as in ai.Failed.
    """

    def __init__(self, words: str, fault: ai.Fault = ai.Fault.BROKEN, said: str = "", reached: bool = True) -> None:
        super().__init__(words)
        self.fault, self.said, self.reached = fault, said, reached
        self.cause = getattr(words, "cause", "") or names.of_ai(fault.name)
        self.why = names.Reason(words, names.short(words, COULD_NOT), cause=self.cause)

    def next_run(self, partway: bool = False) -> str:
        """How the alert of a run that this stopped ends. It promises the next run only when nothing is needed first."""
        if self.fault in PASSES:  # and it may not have passed by then, as with a limit for the week
            return f"The next run tries {'the rest' if partway else 'again'}."
        return f"Once that is fixed, the next run {DOES[partway]}."


class UnavailableError(ClaudeError):
    """No call will work until something outside this run changes, so there is no point trying the next one.

    Whoever catches it stops the run or pauses the drafting and says why once, instead of
    failing every advert or every card with the same message.
    """


class BudgetError(UnavailableError):
    """No more calls this month: the budget is spent, or the AI says the credit has run out."""


class CallLimitError(BudgetError):
    """No more calls today: the day's count of calls has reached max_calls_per_day."""

    def __init__(self, limit: int) -> None:
        words = (
            f"Today's limit of {ui.counted(limit, 'call')} to the AI is reached. Calls start again at midnight, local "
            "time. To go on now, raise max_calls_per_day in config.toml."
        )
        super().__init__(names.Reason(words, f"{words.partition('.')[0]}.", cause=names.CALL_LIMIT))

    def next_run(self, partway: bool = False) -> str:
        return f"The first run after midnight {DOES[partway]}."


class MonthError(BudgetError):
    """No more calls this month: the month's total has reached monthly_budget. Its words say what to do or wait for."""

    def next_run(self, partway: bool = False) -> str:  # noqa: ARG002 - the same call as for any other stop
        return ""


class SignInError(UnavailableError):
    """The AI can't be reached as you: not signed in, or the key or token was refused."""


class LimitError(UnavailableError):
    """A limit is reached for now: your plan's, one on spending, or one on how many requests the AI's servers take."""


Fault = ai.Fault
PASSES = frozenset({Fault.LIMIT, Fault.BUSY, Fault.TOO_MANY})  # these pass by themselves. Any other waits for you
DOES = {False: "catches up", True: "does the rest"}  # what a run does after one that stopped, or that stopped partway
# The stop each fault is. Any other is an UnavailableError, or a ClaudeError when it is about one question alone.
KINDS_OF_STOP: dict[ai.Fault, type[ClaudeError]] = {
    Fault.MISSING: SignInError,
    Fault.NO_KEY: SignInError,
    Fault.SIGNED_OUT: SignInError,
    Fault.WAY_IN: SignInError,
    Fault.NOT_ALLOWED: SignInError,
    Fault.NO_ACCESS: SignInError,
    Fault.NOT_ENABLED: SignInError,
    Fault.BLOCKED_BY_ORGANISATION: SignInError,
    Fault.NO_USABLE_PLAN: SignInError,
    Fault.REQUEST_NOT_ALLOWED: SignInError,
    Fault.KEY_REQUIRED: SignInError,
    Fault.ORGANISATION_SIGN_IN: SignInError,
    Fault.ORGANISATION_SETTINGS: SignInError,
    Fault.NO_CREDIT: BudgetError,
    Fault.SPENT: LimitError,
    Fault.LIMIT: LimitError,
    Fault.BUSY: LimitError,
    Fault.TOO_MANY: LimitError,
}
# What you read for each fault: what happened, and what to do about it. The AI's own words are never in it: they are in
# a file (`keep`), and its path comes after these words (`explained`).
WORDS: dict[ai.Fault, str] = {
    Fault.OFF: "No AI is asked while ROLECRAWL_NO_AI is set. Unset it, then try again.",
    Fault.MISSING: "{detail}",
    Fault.NO_KEY: 'rolecrawl is set to use "{row.name}", which needs a key, and {key} is not set. Make a key at '
    "{row.key_page}, then put {key}=<key> in {env}.",
    Fault.BLOCKED: "{detail}",
    Fault.UNREACHED: "{ai} cannot be reached from this computer. Check that it is online, and that no firewall or proxy is "
    "in the way.",
    Fault.SIGNED_OUT: "{ai} is signed out. To fix it, {sign_in}.{unused}",
    Fault.WAY_IN: "The sign-in or key that is set up for {ai} was refused. If a cloud provider, a gateway or your "
    "organisation gives it, the person who looks after that can help. {look}{unused}",
    Fault.NOT_ALLOWED: "{ai} does not accept your account for now. {look}",
    Fault.NO_ACCESS: "{ai} gives your account no access, or your sign-in is no longer valid. To fix it, {sign_in}. If "
    "that does not help, ask your organisation's admin for access.",
    Fault.BLOCKED_BY_ORGANISATION: "Your organisation does not allow Claude Code on its Claude subscription. Ask its admin "
    "to turn on Claude Code. Or use an API key instead. {with_a_key}",
    Fault.NOT_ENABLED: "Claude Code may not be turned on for your organisation, or a gateway, proxy or firewall on the way "
    "refused it. Ask your organisation's admin whether it is turned on. If it is, ask the person who looks after the "
    "network. Or use an API key instead. {with_a_key}",
    Fault.NO_USABLE_PLAN: "Claude Code cannot use your Claude plan. It may have ended, a payment may be late, or you may "
    "have no seat. Check the plan at https://claude.ai/settings/billing. If your organisation pays for it, ask its admin "
    "to check the plan and your seat.",
    Fault.REQUEST_NOT_ALLOWED: "{ai} refused the request. The cause can be your plan, what your account or key may do, or "
    "a proxy on the way. {check}",
    Fault.KEY_REQUIRED: "Your organisation requires an API key for Claude. Ask its admin for one. Or make one at "
    "{claude_keys}. {claude_with_a_key}",
    Fault.ORGANISATION_SIGN_IN: "Claude Code has no working sign-in to your organisation. It may have ended, or your "
    "organisation may have removed you. To fix it, {sign_in}. If that does not help, ask your organisation's admin.",
    Fault.ORGANISATION_SETTINGS: "Claude Code did not start, as the settings that your organisation requires could not be "
    "loaded. Check that this computer is online. Then try again in a few minutes. If it goes on, ask your organisation's "
    "admin.",
    Fault.BLOCKED_BY_NETWORK: "A rule of your network blocks {ai}. Ask the person who looks after the network to allow it. "
    "Or use another network.",
    Fault.VERSION_TOO_OLD: "Your organisation requires a newer version of Claude Code. {update} If that does not help, ask "
    "your IT team for a newer version. Or use an API key instead. {with_a_key}",
    Fault.NO_CREDIT: "{ai} stopped the request, as the account is out of credit. Add some at {row.money_page}.",
    Fault.SPENT: "{ai} stopped at a limit on spending. Raise it at {row.money_page}, or ask the person who looks after your "
    "organisation's plan. Some of these limits reset by themselves.",
    Fault.LIMIT: "{ai}'s usage limit is reached for now{when}. Calls will work again when it resets.",
    Fault.BUSY: "{ai}'s servers are taking fewer requests for now. This is not your plan's limit. Calls will work again "
    "when it passes.",
    Fault.TOO_MANY: "{ai}, or a gateway on the way to it, takes no more requests for now. Calls will work again when it "
    "does.",
    Fault.NO_MODEL: '{ai} has no model called "{model}", or your account cannot use it. {correct}',
    Fault.MODEL_NOT_ALLOWED: 'Your organisation does not allow the model "{model}". Name another model in {settings} in '
    "config.toml. Your organisation's admin knows which ones you may use.",
    Fault.DATA_RETENTION: 'The model "{model}" needs data retention, which your organisation does not have. Name another '
    "model in {settings} in config.toml. Or ask your organisation's admin to turn on data retention.",
    Fault.REFUSED: "{ai} declined to answer this one.",
    Fault.CUT_SHORT: "{ai} stopped before it finished, as this one took more than fits in one call.",
    Fault.SLOW: "{ai} took too long to answer, so the call was stopped.",
    Fault.OVERLOADED: "{ai}'s servers had a fault, or were too busy to answer.",
    Fault.DROPPED: "The connection to {ai} was lost before its answer was whole.",
    Fault.UNREADABLE: "{ai}'s answer did not have the form that rolecrawl asked for.",
    Fault.USED_TOOLS: "{ai} tried to use a tool where it may use none, so its answer was thrown away.",
    Fault.NO_SEARCH: "{ai} did not search the web, or read a site that rolecrawl never reads, so its answer was thrown "
    "away.",
    Fault.BROKEN: "{ai} reported an error that rolecrawl does not know.",
}
logs.pages_of_ais |= logs.pages_in(WORDS.values())
# The same for an alert (names.Reason): what happened, and one next step when there is one. Whoever sends it says what
# comes of it (ClaudeError.next_run). It never names your model, which can hold the number of an account.
# A fault that is not here, or is about one question alone, has the words of COULD_NOT.
SHORT: dict[ai.Fault, str] = {
    Fault.NO_KEY: "{key} is not set. Status.md says where to make a key and where to put it.",
    Fault.UNREACHED: "{ai} cannot be reached. Check your internet connection.",
    Fault.SIGNED_OUT: "{ai} is signed out. {again}",
    Fault.WAY_IN: "{ai} refused your sign-in or key. {look}",
    Fault.NOT_ALLOWED: "{ai} does not accept your account for now. {look}",
    Fault.NO_ACCESS: "{ai} gives your account no access. {again} Or ask your organisation's admin.",
    Fault.NOT_ENABLED: "Claude Code may be off for your organisation, or blocked on the way. Status.md says what to do.",
    Fault.BLOCKED_BY_ORGANISATION: "Your organisation does not allow Claude Code on its Claude subscription. Ask its admin, "
    "or use an API key.",
    Fault.NO_USABLE_PLAN: "Claude Code cannot use your Claude plan. Check it at claude.ai/settings/billing.",
    Fault.REQUEST_NOT_ALLOWED: "{ai} refused the request. Status.md says what to check.",
    Fault.KEY_REQUIRED: "Your organisation requires an API key for Claude. Status.md says what to do.",
    Fault.ORGANISATION_SIGN_IN: "Claude Code has no working sign-in to your organisation. Status.md says what to do.",
    Fault.ORGANISATION_SETTINGS: "Claude Code could not load your organisation's settings. Status.md says what to do.",
    Fault.BLOCKED_BY_NETWORK: "A rule of your network blocks {ai}. Ask the person who looks after the network.",
    Fault.VERSION_TOO_OLD: "Your organisation requires a newer Claude Code. {update}",
    Fault.NO_CREDIT: "Your {ai} account is out of credit. Add some at {money}.",
    Fault.SPENT: "{ai} stopped at a limit on spending. Raise it at {money}.",
    Fault.LIMIT: "{ai}'s usage limit is reached{when}.",
    Fault.BUSY: "{ai}'s servers are busy. This is not your plan's limit.",
    Fault.TOO_MANY: "{ai} takes no more requests for now.",
    Fault.NO_MODEL: "{ai} has no model of that name. {correct}",
    Fault.MODEL_NOT_ALLOWED: "Your organisation does not allow the model in use. Name another one in {settings}.",
    Fault.DATA_RETENTION: "The model in use needs data retention. Name another one in {settings}.",
}
# When a limit resets, as an AI says it: "resets 3:45pm", "resets Mon 12:00am". Nothing else of its words is kept.
RESETS = re.compile(r"\bresets(?:,? (?:at|on|[A-Z][a-z]{2}|\d{1,4}(?::\d\d)?(?:[ap]m)?)(?![\w/]))+")


def wrong_with(failed: ai.Failed) -> str:
    """What is wrong with an answer that cannot be used. An adapter that throws one away does not say."""
    return failed.wrong if isinstance(failed, Misfit) else "it was empty, or not whole"


def named_in(model: str) -> list[str]:
    """The settings that name this model."""
    cfg = config()
    return [key for _, key in ai.STEPS.values() if cfg.get(key) == model]


def to_fill_in(provider: ai.Provider) -> str:
    """The setting that would name a model for this AI, when rolecrawl's own choice is in use."""
    cfg = config()
    steps = [step for step in ai.STEPS if chosen(cfg, step).provider.name == provider.name]
    return ai.model_named(cfg, steps[0] if steps else "review")[0]


def correct_model(provider: ai.Provider, model: str) -> names.Reason:
    """Where to correct the name of a model that an AI does not have."""
    if named := named_in(model):
        lines = "those lines" if len(named) > 1 else "that line"
        here = f"Correct {' and '.join(named)} in config.toml"
        return names.Reason(f"{here}, or remove {lines} to use the default.", f"{here}.")
    setting = to_fill_in(provider)
    return names.Reason(
        f"Set {setting} in config.toml to a model that it has.", f"Name one that it has in {setting} in config.toml."
    )


IN_SETUP = "when setup asks which AI to use"


def with_init(one: str) -> str:
    """The step to another AI for somebody who is set up."""
    return f"Run `{files.program()} init --only ai`, and choose {one}."


def another_ai(provider: ai.Provider, one: str = "an AI with a key", name: str = "") -> str:
    """The step from an AI that you may not use to another `one`, as it can be done where this is read.

    `init --only ai` needs settings, so a first setup names its own question instead. And that command changes
    ai_provider alone, so a setting that chose this AI for the research or the drafts is named. `name` is what to write
    there, when there is one answer.
    """
    if not files.config_path().exists():
        return f"Choose {one} {IN_SETUP}."
    cfg = config()
    by = [ai.named(cfg, step)[0] for step in ai.STEPS if chosen(cfg, step).provider.name == provider.name]
    own = " and ".join(setting for setting in by if setting in ("research_provider", "draft_provider"))
    if not own:
        return with_init(one)
    if chosen(cfg, "review").provider.name == provider.name:
        return f"{with_init(one)} Then take {own} out of config.toml, so that it does that work too."
    to = name or f'{one}, such as "anthropic"'
    return f"In config.toml, set {own} to {to}."


def once_set_up(words: str) -> str:
    """What a first setup said of its AI, for when it has ended: its question is a command from then on."""
    return re.sub(rf"Choose ([^.]+) {IN_SETUP}\.", lambda m: with_init(m[1]), words)


def last_failed() -> dict[str, dict[str, last_failures.Failure]]:
    """The last failures, in words that help now: some were kept by a first setup that has ended since."""
    found = last_failures.read()
    if not files.config_path().exists():
        return found
    return {
        kind: {name: failure._replace(words=once_set_up(failure.words)) for name, failure in failures.items()}
        for kind, failures in found.items()
    }


def explained(provider: ai.Provider, failed: ai.Failed, question: ai.Ask) -> ClaudeError:
    """The error for a fault, in rolecrawl's own words."""
    said = failed.said
    when = RESETS.search(said)
    kept = keep(provider, failed)
    correct = correct_model(provider, question.model) if failed.fault is Fault.NO_MODEL else ""
    of_a_model = failed.fault in OF_A_MODEL - {Fault.NO_MODEL}
    settings = " and ".join(named_in(question.model) or [to_fill_in(provider)]) if of_a_model else ""
    words = WORDS[failed.fault].format(
        ai=provider.label,
        row=provider,
        sign_in=ai.sign_in(provider),
        look=ai.look(provider),
        update=ai_claude_code.update(),
        with_a_key=another_ai(provider),
        claude_with_a_key=another_ai(provider, "Claude with a key", '"anthropic"'),
        detail=failed.detail,
        unused=f" {ai_claude_code.KEY_UNUSED}"
        if provider.name == "claude-code" and ai_claude_code.key_unused(config())
        else "",
        when=f" ({when[0]})" if when else "",
        model=question.model,
        correct=correct,
        key=next(iter(provider.keys), "its key"),
        env=ui.short(files.env_file()),
        check=provider.look_first or ai.look(provider),
        claude_keys=ai.PROVIDERS["anthropic"].key_page,
        settings=settings,
    )
    words = ai.with_more(words, failed.then) if failed.then else words
    if kept and (said or failed.fault is Fault.UNREADABLE):  # what was wrong can name a field, so the file alone has it
        words = f"{words.rstrip()}{ai.DETAILS}{ui.short(kept)}"
    ordinary = ClaudeError if failed.fault in ai.ONE_QUESTION else UnavailableError
    if question.prompt:  # a question that was asked, and no look at whether one can be
        keep_last(provider.name, failed.fault, words)
    short = in_short(provider, failed.fault, f" ({when[0]})" if when else "", names.short(correct), settings)
    why = names.Reason(words, short)
    return KINDS_OF_STOP.get(failed.fault, ordinary)(why, failed.fault, said, failed.reached)


# An AI, or something on the way to it, refused a request as yours. That a program or a key is missing is seen without
# asking, a limit passes by itself, and an organisation's settings often do not load because of the network
REFUSES_YOU = KINDS_OF_STOP.keys() - PASSES - {Fault.MISSING, Fault.NO_KEY, Fault.ORGANISATION_SETTINGS}

# What an AI says of one model, and WORDS name it. An answer of another model says nothing of that one
OF_A_MODEL = {Fault.NO_MODEL, Fault.MODEL_NOT_ALLOWED, Fault.DATA_RETENTION}

# An AI that says one of these answered the question, though its answer is of no use
ANSWERED = {Fault.REFUSED, Fault.CUT_SHORT, Fault.UNREADABLE, Fault.USED_TOOLS}
# and with one of these it has taken your account
TAKES_YOU = {Fault.LIMIT, *ANSWERED}


def keep_last(name: str, fault: ai.Fault, words: str) -> None:
    """Keep this as the last failure of an AI. One of REFUSES_YOU is kept beside it, until that AI takes your account."""
    for kind in (last_failures.AIS, *((last_failures.REFUSALS,) if fault in REFUSES_YOU else ())):
        last_failures.failed(kind, name, names.of_ai(fault.name), words)


def in_short(provider: ai.Provider, fault: ai.Fault, when: str, correct: str, settings: str) -> str:
    """The words of SHORT for a fault, or "" when it has none, or when the AI has no such page or key to name."""
    key, money = next(iter(provider.keys), ""), provider.money_page.partition(",")[0].removeprefix("https://")
    again = provider.sign_in_short or (key and f"Put a key that works in {key}.")
    if provider.renewed and os.environ.get(provider.renewed):
        again = provider.renew_short
    elif provider.renewed and systems.in_image():  # nobody can sign in there: a token stands in for it
        again = f"Put {provider.renewed} in .env on the server."
    look, update = provider.look_short, "Update it with claude update."
    if systems.in_image():
        look = look.replace("on the computer with rolecrawl", "on your own computer")
        update = "Update rolecrawl's image on the server."
    named = {Fault.NO_KEY: key, Fault.NO_CREDIT: money, Fault.SPENT: money}
    named |= dict.fromkeys((Fault.SIGNED_OUT, Fault.NO_ACCESS), again)
    words = SHORT.get(fault, "") if named.get(fault, "nothing to name") else ""
    return words.format(
        ai=provider.label,
        key=key,
        again=again,
        look=look,
        update=update,
        money=money,
        when=when,
        correct=correct,
        settings=settings,
    )


def keep(provider: ai.Provider, failed: ai.Failed) -> Path | None:
    """Add a failure to a log of its own, with what the AI said of it. The file, or None when it could not be written.

    That can quote anything, so nothing else repeats it. A message names the file, for whoever wants to read more.
    """
    known = (names.of_ai(failed.fault.name), f"HTTP {failed.status}" if failed.status else "", failed.upstream)
    unreadable = failed.fault is Fault.UNREADABLE
    said = failed.said or (f"The answer cannot be used: {wrong_with(failed)}." if unreadable else "")
    written = logs.ai_failed(f"{provider.label} ({provider.name})", known, said)
    return saved_files.LOGS / logs.AI_ERRORS if written else None


def month() -> str:
    return date.today().strftime("%Y-%m")


def spent(when: str | None = None) -> float:
    """US dollars of API use recorded for a month (this one by default)."""
    log: dict[str, dict[str, float]] = load_state("usage.json", {})
    return float(log.get(when or month(), {}).get("usd", 0.0))


EACH = ("input", "output", "cache_write", "cache_read")  # the four prices of a model
COUNTED = (*EACH, "over", "times", "web_search")  # every number in data/models.toml that a cost is made of


def prices(name: str) -> dict[str, Any]:
    """What one AI costs, by model, in US dollars for a million tokens, and `web_search` for a search (data/models.toml).

    Your own copy of the file is laid over the shipped one, so a model that was added since keeps its price. A line of
    yours that gives a model one number in place of its four prices is passed over, so no mistake there makes a paid AI free.
    A price that is no number, such as one in quotes, stops with the model it is for: nothing could be counted with it.
    """
    path, original = (ui.short(at / "data/models.toml") for at in (files.user_dir(), files.SHIPPED))
    shipped = files.read_toml(files.SHIPPED / "data/models.toml")["prices"].get(name, {})
    mine = files.reference("models")
    own = mine.get("prices", {}).get(name, {})
    if not isinstance(own, dict):
        raise SystemExit(
            f"{path} has no table of prices for {name}. Start it with [prices.{name}], as in {original}, "
            "or delete your copy to use that file instead."
        )
    if name == "anthropic" and "models" in mine:  # a copy from when only Claude had prices here
        if not isinstance(mine["models"], dict):
            raise SystemExit(
                f"{path} has a line models that is no table. Remove it, and put your prices of Claude under "
                f"[prices.{name}], as in {original}."
            )
        own = mine["models"] | ({"web_search": mine["web_search"]} if "web_search" in mine else {}) | own
    for key, price in own.items():
        one = {key: price} if key == "web_search" else price if isinstance(price, dict) else {}
        if any(type(n) not in (int, float) for line, n in one.items() if line in COUNTED):
            raise SystemExit(
                f"{path} has a price that is not a number, for {key} of {name}. Write it as a number, without quotes."
            )
    return dict(shipped | {key: price for key, price in own.items() if isinstance(price, dict) or key == "web_search"})


def stop_without_prices(name: str) -> None:
    """Refuse to ask an AI while your own copy of the prices has a mistake: its answer would be paid for, then lost."""
    try:
        prices(name)
    except (OSError, SystemExit) as e:
        short = f"Your own copy of the prices has a mistake. {files.program()} doctor names it."
        raise UnavailableError(names.Reason(f"{e}", short, cause=names.YOUR_COPY)) from None


DATED = re.compile(r"-\d{4}-?\d\d-?\d\d$")  # the day of a version, at the end of a model's name
_no_price: set[str] = set()  # the models this process has said it knows no price of


def cost(usage: ai.Usage, name: str) -> float:
    """What one answer of an AI cost in US dollars, by its token counts.

    A model with no price of its own costs what the dearest one there does, so it is never counted as free. A dated
    version of a model costs what the model does. An AI that is part of a plan has no prices at all, and costs nothing here.
    """
    also = sum(cost(part, name) for part in usage.also)
    if usage.usd is not None:
        return usage.usd + also
    table = prices(name)
    models = {model: price for model, price in table.items() if isinstance(price, dict)}
    if not models:
        return also
    dear_first = sorted(models.values(), key=lambda price: float(price.get("output", 0)), reverse=True)
    whole = [*(price for price in dear_first if price.keys() >= set(EACH)), dict.fromkeys(EACH, 0.0)]
    dearest = whole[0] | dear_first[0]  # one of yours may leave some of the four out
    price = models.get(usage.model) or models.get(DATED.sub("", usage.model))
    price = price or models.get("default")  # `default` is in copies of the older file alone
    if not price and usage.model not in _no_price:
        _no_price.add(usage.model)
        logging.getLogger(__name__).warning(
            "data/models.toml has no price for %s, so it is counted at the price of the dearest model there. "
            "Your own copy of that file can add it",
            usage.model,
        )
    price = dearest | {"times": 1} | price if price else dearest
    tokens = (
        usage.sent * price["input"]
        + usage.written * price["output"]
        + usage.stored * price["cache_write"]
        + usage.cached * price["cache_read"]
    )
    size = usage.sent + usage.stored + usage.cached
    if size > price.get("over", size):  # a long question that costs more
        tokens *= price["times"]
    return float(tokens / 1_000_000 + usage.searches * table.get("web_search", 0)) + also


def record(usage: ai.Usage | None, name: str) -> None:
    """Add one answer's tokens and cost to this month's total in usage.json. `name` is the AI's in ai.PROVIDERS."""
    if usage is None:
        return
    usd = cost(usage, name)
    parts = (usage, *usage.also)

    def add(log: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        m = log.setdefault(month(), {})
        for field, zero in (("usd", 0.0), ("calls", 0), ("input_tokens", 0), ("output_tokens", 0)):
            m.setdefault(field, zero)  # a month the day's count started holds only calls_by_day
        m["usd"] = round(m["usd"] + usd, 6)
        m["calls"] += 1
        m["input_tokens"] += sum(part.sent + part.stored + part.cached for part in parts)
        m["output_tokens"] += sum(part.written for part in parts)
        return log

    # Under the state lock, which also keeps threads apart: a run and the watcher's drafts both add to it.
    try:
        update_state("usage.json", add, {})
    except StateBusyError as e:  # the answer is paid for: keep it, and say the count is short
        logging.getLogger(__name__).warning("usage.json is missing $%.4f of API use: %s", usd, e)


# --- The day's count of calls (decision 0010) ------------------------------------
#
# A day is the local calendar day, as the schedule and you count them. Each count goes in usage.json
# under its month, as calls_by_day; earlier months' counts are dropped when a call is counted.
UNCOUNTED_LIMIT = 3  # calls made while the state lock stayed busy, before calls stop until one is counted
_scope = threading.local()  # this thread's open call: how deep inside one_call, and whether it is counted yet
_uncounted = {"calls": 0}  # calls this process made that the lock kept out of usage.json
_uncounted_lock = threading.Lock()


def today() -> date:
    """The local calendar day. Its own function, so tests can set the date."""
    return date.today()


def calls_limit() -> int:
    """max_calls_per_day, or its default when the settings leave it out; 0 means no limit."""
    return int(config().get("max_calls_per_day", SETTINGS["max_calls_per_day"].default) or 0)


def calls_on(log: dict[str, Any], day: date) -> int:
    """The calls counted on `day` in a usage.json already read."""
    return int(log.get(day.strftime("%Y-%m"), {}).get("calls_by_day", {}).get(day.isoformat(), 0))


def next_midnight() -> float:
    """The start of the next local day, as a time.time() value: when the day's count starts again."""
    return datetime.combine(today() + timedelta(days=1), datetime.min.time()).timestamp()


def calls_resume_at() -> float:
    """When calls start again, as a time.time() value, if today's limit is reached; 0 when it is not.

    Raises what config() or a damaged usage.json raises, so a caller never takes a file it could
    not read for an answer that the limit is lifted.
    """
    limit, day = calls_limit(), today()
    with _uncounted_lock:
        owed = _uncounted["calls"]
    if not limit or calls_on(load_state("usage.json", {}), day) + owed < limit:
        return 0.0
    return next_midnight()


def unreadable() -> UnavailableError:
    """The stop for a usage.json that cannot be read, so no call can be counted. Names no folder of yours."""
    return UnavailableError(
        names.Reason(
            "usage.json in the state folder is damaged and cannot be read, so calls to the AI cannot be counted. "
            "Move the file aside, and a new one is started.",
            cause=names.DAMAGED,
        )
    )


def count_call() -> bool:
    """Count one call against today's limit before it is made, or refuse it with CallLimitError.

    The check and the count are one change under the state lock, so a crash after it can only
    over-count. When the lock stays busy, the call goes ahead uncounted and is added to the next
    count; after UNCOUNTED_LIMIT such calls, calls stop until one can be counted. Returns whether
    it was written to usage.json, rather than owed.
    """
    limit, day = calls_limit(), today()
    taken = [0]  # the uncounted calls this count adds, taken under the state lock

    def add(log: dict[str, Any]) -> dict[str, Any]:
        key = day.strftime("%Y-%m")
        for other, m in log.items():  # old days are pruned: only this month's are kept
            if other != key and isinstance(m, dict):
                m.pop("calls_by_day", None)
        days = log.setdefault(key, {}).setdefault("calls_by_day", {})
        if limit and days.get(day.isoformat(), 0) >= limit:
            raise CallLimitError(limit)
        with _uncounted_lock:
            taken[0], _uncounted["calls"] = _uncounted["calls"], 0
        days[day.isoformat()] = days.get(day.isoformat(), 0) + 1 + taken[0]
        return log

    try:
        update_state("usage.json", add, {})
    except StateBusyError as e:
        busy_call(limit, day, e)
        return False
    except ValueError as e:  # usage.json is not JSON
        raise unreadable() from e
    except BaseException as e:  # nothing was saved: the calls taken are still owed
        with _uncounted_lock:
            _uncounted["calls"] += taken[0]
        if isinstance(e, OSError):
            short = "rolecrawl cannot save in its state folder. Check that it may write there."
            raise UnavailableError(
                names.Reason(
                    f"usage.json in the state folder cannot be saved ({e.strerror or names.NO_REASON}), so calls to "
                    "the AI cannot be counted. Check that rolecrawl may write to that folder, and that the disk has "
                    "room.",
                    files.DISK_FULL.short if files.disk_full(e) else short,
                    cause=names.DISK_FULL if files.disk_full(e) else names.NOT_WRITABLE,
                )
            ) from e
        raise
    return True


def give_back(day: date, in_file: bool) -> None:
    """Take one call off `day`'s count: the AI refused it before doing any work, so it used nothing up.

    Best effort: when the lock stays busy or the file is damaged, the call stays counted, which only over-counts.
    """
    if not in_file:
        with _uncounted_lock:
            _uncounted["calls"] = max(0, _uncounted["calls"] - 1)
        return

    def take(log: dict[str, Any]) -> dict[str, Any]:
        days = log.get(day.strftime("%Y-%m"), {}).get("calls_by_day", {})
        if days.get(day.isoformat(), 0) > 0:
            days[day.isoformat()] -= 1
        return log

    try:
        update_state("usage.json", take, {})
    except (StateBusyError, ValueError) as e:
        logging.getLogger(__name__).warning("a call the AI refused stays counted: %s", e)


def busy_call(limit: int, day: date, e: StateBusyError) -> None:
    """Let a call go ahead uncounted while the state lock stays busy, up to UNCOUNTED_LIMIT of them."""
    try:
        done = calls_on(load_state("usage.json", {}), day)  # read without the lock: saves are whole files
    except ValueError as bad:
        raise unreadable() from bad
    with _uncounted_lock:
        if limit and done + _uncounted["calls"] >= limit:
            raise CallLimitError(limit) from e
        if _uncounted["calls"] >= UNCOUNTED_LIMIT:
            raise UnavailableError(
                names.Reason(
                    f"Calls to the AI stopped: {UNCOUNTED_LIMIT} calls could not be counted against max_calls_per_day, "
                    "as another part of rolecrawl kept its shared files busy. Try again in a minute.",
                    cause=names.BUSY,
                )
            ) from e
        _uncounted["calls"] += 1
        owed = _uncounted["calls"]
    logging.getLogger(__name__).warning("a call to the AI went uncounted (%d so far): %s", owed, e)


@contextmanager
def one_call() -> Iterator[None]:
    """One call to the AI, however many requests it makes inside: `verdict` and `research` are one each.

    Only a second try, after an answer that did not fit, is a call more (`count_again`).

    It is counted by the first request inside it (`counted_request`), so a call refused before it
    reaches the AI, by the budget or a missing key, is never counted.
    """
    outermost = not getattr(_scope, "depth", 0)
    if outermost:
        _scope.depth, _scope.counted = 0, False
    _scope.depth += 1
    try:
        yield
    finally:
        _scope.depth -= 1


def count_again() -> None:
    """Make the next request a call of its own: it is counted, and refused when the day has no room for it."""
    _scope.counted = False


@contextmanager
def counted_request() -> Iterator[None]:
    """Count a request to the AI just before it is made, unless the call it belongs to is counted already.

    `_ask`, the only place that reaches an AI, uses it. So a new kind of call that forgets `one_call`
    is still counted, once for each request. When the request that counted the call is refused with
    no work done (signed out, the plan's limit, no credit, no program), the count is given
    back: an outage never uses up the day.
    """
    inside = getattr(_scope, "depth", 0) > 0
    if inside and _scope.counted:
        yield
        return
    day = today()
    in_file = count_call()
    if inside:
        _scope.counted = True
    try:
        yield
    except ai.Failed as e:
        if e.fault not in ai.ONE_QUESTION:
            give_back(day, in_file)
            if inside:
                _scope.counted = False
        raise


# --- The form of an answer ------------------------------------------------------
#
# What a schema here can say: "type", "properties", "required", "items", "enum" and "description", which every AI's own
# check of an answer takes (a test pins it). Some AIs check nothing, so each answer is held to its schema here.
KINDS: dict[str, tuple[type, str]] = {
    "object": (dict, "an object"),
    "array": (list, "a list"),
    "string": (str, "text"),
    "boolean": (bool, "true or false"),
}
ONCE_MORE = "An earlier answer to this could not be used: {}. Answer again, in full and in the form you were given."


class Misfit(ai.Failed):
    """An answer in another form than the one asked for. `wrong` says how, and quotes nothing of the answer."""

    def __init__(self, wrong: str) -> None:
        super().__init__(Fault.UNREADABLE)
        self.wrong = wrong


def fitted(value: Any, schema: Mapping[str, Any], name: str = "it") -> Any:
    """`value` as the schema wants it, or Misfit. A choice in other letters is given the schema's spelling."""
    kind, called = KINDS[schema["type"]]
    if not isinstance(value, kind):
        raise Misfit(f"{name} is not {called}")
    if choices := schema.get("enum"):
        same = [choice for choice in choices if choice.casefold() == str(value).strip().casefold()]
        if not same:
            raise Misfit(f"{name} is none of its choices")
        return same[0]
    if isinstance(value, list):
        return [fitted(part, schema["items"], f"number {n} of {name}") for n, part in enumerate(value, 1)]
    if not isinstance(value, dict):
        return value
    if missing := [key for key in schema.get("required", ()) if key not in value]:
        raise Misfit(f"{name} has no {', '.join(missing)}")
    parts = schema.get("properties", {})
    return {key: fitted(part, parts[key], key) if key in parts else part for key, part in value.items()}


def _without_stray_escapes(value: Any) -> Any:
    """An answer whose quotation marks the AI escaped twice, without the backslash that a reader would see before each."""
    if isinstance(value, str):
        return re.sub(r"\\+(?=[\"'\u201c\u201d\u2018\u2019])", "", value)
    if isinstance(value, list):
        return [_without_stray_escapes(part) for part in value]
    return {key: _without_stray_escapes(part) for key, part in value.items()} if isinstance(value, dict) else value


def usable(text: str, schema: Mapping[str, Any] | None) -> Any:
    """The answer that `text` holds: the text itself, or with a schema its JSON in that form. Misfit when it is neither."""
    if not text.strip():
        raise Misfit("it is empty")
    if not schema:
        return text
    try:
        return _without_stray_escapes(fitted(json.loads(text), schema))
    except ValueError:
        raise Misfit("it is not JSON") from None  # its own message can hold a part of the answer
    except RecursionError:  # in Python's own reader, or at a lesser depth in what tidies the answer
        raise Misfit("it is nested too deep to read") from None


class Chosen(NamedTuple):
    """What does a step: a row of ai.PROVIDERS, and the name of one of its models."""

    provider: ai.Provider
    model: str


def chosen(cfg: Config, step: str) -> Chosen:
    """The AI and the model for "review", "research" or "drafts" (ai.STEPS), or for "write-up" or "reading".

    "write-up" is the half of deep research that holds your evidence. It is done with the research, but never by an
    AI you named for research alone: that one is only for what is sent there, and the drafting AI has your evidence.
    "reading" checks a finished letter and CV. It is done as a review is, but never by an AI other than the one that
    wrote them, as you chose that one for your documents.
    """
    if step == "write-up":
        step = "research" if ai.named(cfg, "research")[1] == ai.named(cfg, "drafts")[1] else "drafts"
    elif step == "reading":
        step = "review" if ai.named(cfg, "review")[1] == ai.named(cfg, "drafts")[1] else "drafts"
    row = ai.PROVIDERS[ai.named(cfg, step)[1]]
    if row.own_server and cfg.get("ai_url"):
        row = replace(row, url=str(cfg["ai_url"]).rstrip("/"))
    return Chosen(row, ai.model_named(cfg, step)[1] or row.pick)


def current(cfg: Config) -> dict[str, dict[str, str] | None]:
    """What does each step, as names alone. Research is None when its AI does none on the web."""
    by = {step: chosen(cfg, step) for step in ai.STEPS}
    return {
        step: {"provider": row.name, "model": model} if step != "research" or row.web else None
        for step, (row, model) in by.items()
    }


def billed(cfg: Config) -> bool:
    """Whether any step is done by an AI that is paid by use."""
    return any(chosen(cfg, step).provider.billed for step in ai.STEPS)


def within_budget() -> None:
    """Refuse a request that would be billed once the month's total has reached monthly_budget."""
    budget = float(config().get("monthly_budget") or 0)
    if budget and spent() >= budget:
        words = (
            f"This month's API use has reached monthly_budget (${budget:.2f}). Calls start again next month. "
            "To go on now, raise monthly_budget in config.toml."
        )
        told = f"This month's budget of ${budget:.2f} is spent. Raise monthly_budget, or wait for next month."
        raise MonthError(names.Reason(words, told, cause=names.MONTH_BUDGET))


def _ask(provider: ai.Provider, question: ai.Ask, heard: Callable[[str], object] | None = None) -> Any:
    """The answer to one question: Markdown, or a dict in the form of its schema.

    It takes one request, or as many as the AI needs to finish. An answer in another form is asked for once more, told
    what was wrong with it, which counts as another call. With no room left for it in the day, you hear of that limit.
    Each request is refused when the month's budget is spent, counted just before it is made, and its cost recorded
    when it answers, whether or not the answer can be used. `heard` is given the name of the model that wrote the
    answer, when the AI says which it was.
    """
    if saved:
        return usable(saved(question), question.schema)
    if question.searches and not provider.web:
        raise explained(provider, ai.Failed(Fault.BLOCKED, ai.NO_WEB.format(provider.label)), question)
    stop_without_prices(provider.name)
    asked = question
    for _ in range(MOST_REQUESTS):
        size = len(f"{asked.rules}{asked.context}{asked.prompt}".encode())
        if provider.longest and size > provider.longest:  # the AI would answer about the part that reached it
            raise explained(provider, ai.Failed(Fault.CUT_SHORT), question)
        if provider.billed:
            within_budget()
        try:
            with counted_request():
                answer = ai.ask(provider, asked)
            record(answer.usage, provider.name)
            if answer.unfinished is None:
                found = usable(answer.text, question.schema)
                last_failures.worked(last_failures.AIS, provider.name)
                if heard and answer.model:
                    heard(answer.model)
                return found
        except ai.Failed as e:
            record(e.usage, provider.name)
            if e.fault in TAKES_YOU:
                last_failures.worked(last_failures.REFUSALS, provider.name)
            if e.fault is not Fault.UNREADABLE or not question.schema or asked.prompt != question.prompt:
                raise explained(provider, e, question) from None  # a log would show the AI's words with it
            asked = replace(question, prompt=f"{question.prompt}\n\n{ONCE_MORE.format(wrong_with(e))}")
            count_again()
        else:
            last_failures.worked(last_failures.REFUSALS, provider.name)
            asked = replace(asked, so_far=answer.unfinished)
    raise explained(provider, ai.Failed(Fault.CUT_SHORT), question)


@one_call()
def verdict(
    rules: str,
    prompt: str,
    schema: dict[str, Any],
    *,
    by: Chosen,
    context: str = "",
    effort: str | None = None,
    max_tokens: int = 16000,
    timeout: float = 240,
    heard: Callable[[str], object] | None = None,
) -> dict[str, Any]:
    """One structured answer: the response is JSON matching `schema`.

    `context` is cached on the API, so put what stays the same between calls there (the
    evidence, the writing guides) and what changes in `prompt`.
    """
    question = ai.Ask(
        rules=rules,
        prompt=prompt,
        context=context,
        schema=schema,
        model=by.model,
        effort=effort or "",
        max_tokens=max_tokens,
        timeout=timeout,
    )
    found: dict[str, Any] = _ask(by.provider, question, heard)
    return found


@one_call()
def writing(
    rules: str, prompt: str, *, by: Chosen, effort: str | None = None, max_tokens: int = 16000, timeout: float = 600
) -> str:
    """Markdown from one request with no tools, as `verdict` runs: the AI can search, fetch and run nothing.

    For a prompt that holds your own data beside text from outside, so nothing in that text
    can get the AI to send your data anywhere (decision 0010).
    """
    text: str = _ask(
        by.provider,
        ai.Ask(rules=rules, prompt=prompt, model=by.model, effort=effort or "", max_tokens=max_tokens, timeout=timeout),
    )
    return text


@one_call()
def research(
    rules: str,
    prompt: str,
    schema: dict[str, Any] | None = None,
    *,
    by: Chosen,
    effort: str | None = None,
    max_searches: int = 10,
    max_tokens: int = 16000,
    timeout: float = 300,
) -> dict[str, Any] | str:
    """Research with web search and fetch. Markdown back, or a dict matching `schema`.

    `timeout` applies to an AI's program; the `anthropic` package has its own.
    """
    found: dict[str, Any] | str = _ask(
        by.provider,
        ai.Ask(
            rules=rules,
            prompt=prompt,
            schema=schema,
            searches=max_searches,
            model=by.model,
            effort=effort or "",
            max_tokens=max_tokens,
            timeout=timeout,
        ),
    )
    return found


def asked_in(cfg: Config, steps: Iterable[str]) -> list[Chosen]:
    """Each AI and model that these steps of `chosen` ask, once. None for research by an AI that does none on the web."""
    return list(dict.fromkeys(chosen(cfg, s) for s in steps if s != "research" or not ai.no_web(cfg)))


def signed_in(by: Chosen, wait: float = 20) -> bool | None:
    """Whether an AI is ready to be asked as you: signed in, or with its key set. None when only a call can say.

    It asks the AI nothing. With no program, package, key or sign-in, it raises the error that a call would.
    """
    row = by.provider
    try:
        if row.name == "anthropic":
            ai_anthropic.client()  # it needs its package as well as its key
            return True
        if not row.program:
            return bool(ai.key(row)[0]) or None
        if ai_program.switched_off():  # a program that will not be asked need not be here
            return None
        ai_program.find(row)
        if row.lowest:
            ai_program.check_version(row)
        said = ai.signed_in(row, wait)
        if said is False:
            raise ai.Failed(Fault.SIGNED_OUT)
        return said
    except ai.Failed as e:
        raise explained(row, e, ai.Ask(rules="", prompt="", model=by.model)) from e


def signed_out(cfg: Config, steps: Iterable[str]) -> UnavailableError | None:
    """Why these steps cannot be done, when an AI they need has no program, package, key or sign-in. It makes no call.

    So it is with a mistake in your own copy of the prices, as no answer could be counted.
    """
    if saved:  # the demo's saved answers need no AI
        return None
    for by in asked_in(cfg, steps):
        try:
            stop_without_prices(by.provider.name)
            signed_in(by)
        except ClaudeError as why:
            return why if isinstance(why, UnavailableError) else None
    return None


def stop_if_signed_out(cfg: Config, *steps: str) -> None:
    """Stop a command that needs the AI before it fetches or changes anything, when the AI cannot be reached as you."""
    if stop := signed_out(cfg, steps):
        told = f"{names.short(stop.why)} {stop.next_run()}".strip()
        sys.exit(names.Reason(ui.and_said(str(stop), names.UNCHANGED), told, cause=stop.cause))


SHORT_QUESTION = ("Answer with the word OK, and nothing else.", "Do you answer?")


def first_question(cfg: Config) -> ClaudeError | None:
    """What is wrong with an AI that is being set up, or None once it answers one short question, in whatever words."""
    try:
        writing(*SHORT_QUESTION, by=chosen(cfg, "review"), max_tokens=64, timeout=60)
    except ClaudeError as e:
        return None if e.fault in ANSWERED else e
    return None


def out_of_reach(cfg: Config, steps: Iterable[str]) -> UnavailableError | None:
    """Why a piece of work cannot start yet, or None once the AI answers: one short question to each model it needs.

    `steps` are those of `chosen` that the work goes through. The watcher asks when a pause is over, before it moves a
    card, so a reason that lasts for days writes nothing in the vault. The question holds nothing of yours, and a
    refused one is not counted, as for any call.
    """
    for by in asked_in(cfg, steps):
        try:
            writing(*SHORT_QUESTION, by=by, max_tokens=64, timeout=120)
        except UnavailableError as e:
            return e
        except (Exception, SystemExit) as e:  # noqa: BLE001 - an ordinary failure: the work itself meets and reports it
            why = e if isinstance(e, ClaudeError) else type(e).__name__  # the others' own words can quote a setting
            logging.getLogger(__name__).warning("a question to see whether the AI answers failed: %s", why)
    return None
