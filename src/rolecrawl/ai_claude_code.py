"""Claude through headless Claude Code (`claude -p`), on your own login.

It uses the Claude plan you already have (Pro, Max, Team), with no API key and no extra bill. ANTHROPIC_API_KEY and
ANTHROPIC_AUTH_TOKEN are never passed to it, whatever set them (`claude_env`). A cloud provider set up in your
environment, or your organisation's managed settings, can still choose what it bills.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Mapping
from typing import Any

from . import ai_program, files, systems
from .ai import PROVIDERS, STEPS, Answer, Ask, Failed, Fault, Provider, Signs, fault_in, model_said, named, sign_in
from .ai_anthropic import SIGNS as OF_CLAUDE
from .ai_anthropic import fault_of
from .sites import NEVER_READ, NEVER_READ_NAMES

# The two credentials Claude Code takes from the environment ahead of your plan and CLAUDE_CODE_OAUTH_TOKEN:
# the bearer token second and the key third, "In non-interactive mode (`-p`), the key is always used when
# present" (https://code.claude.com/docs/en/authentication.md#authentication-precedence). Neither is passed to
# it, whatever set it. First in that order are the cloud providers (CLAUDE_CODE_USE_BEDROCK and the like): they
# are passed through, as your own setup. An apiKeyHelper or env block in your user settings is never read
# (CC_COMMON's --setting-sources project); managed settings still apply.
API_CREDENTIALS = PROVIDERS["anthropic"].keys
# Where a withheld token was meant to go. With only the address set, "Requests still route through the gateway,
# but a saved claude.ai login remains the active credential" (https://code.claude.com/docs/en/llm-gateway.md),
# so your sign-in would be sent to it. They are left out with the token, and kept when no token was set.
GATEWAY = ("ANTHROPIC_BASE_URL", "ANTHROPIC_CUSTOM_HEADERS")
KEY_UNUSED = (
    "You have an API key or token set, which Claude Code is not given. "
    'To use it with the Anthropic API, set ai_provider = "anthropic" in config.toml.'
)


def claude_env(env: dict[str, str]) -> dict[str, str]:
    """`env` for a claude -p: your memory, CLAUDE.md files, git status and @file expansion off, and sign-in as it was.

    ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN are left out, and with either of them set, the gateway address and
    headers meant for it too. So Claude Code signs in with your login or CLAUDE_CODE_OAUTH_TOKEN, unless a cloud
    provider in your environment or your managed settings say otherwise. What each variable turns off, and
    where Claude Code documents it, is in docs/development/decisions/0011-claude-code-carries-only-what-rolecrawl-sends.md.
    """
    token = any(env.get(name) for name in API_CREDENTIALS)
    left_out = {"CLAUDE_CODE_PLUGIN_DIRS", *API_CREDENTIALS, *(GATEWAY if token else ())}
    kept = {k: v for k, v in env.items() if k not in left_out}  # plugins named in your environment, and the above
    off = (
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY",
        "CLAUDE_CODE_DISABLE_CLAUDE_MDS",
        "CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS",
        "CLAUDE_CODE_DISABLE_ATTACHMENTS",  # an @path in an advert stays text, never a file's contents
    )
    return kept | dict.fromkeys(off, "1")


def key_unused(settings: Mapping[str, Any]) -> bool:
    """Whether ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN is set and no step uses it: Claude Code is never given either."""
    used = {key for step in STEPS for key in PROVIDERS[named(settings, step)[1]].keys}
    return any(os.environ.get(name) for name in API_CREDENTIALS if name not in used)


# Your own Claude Code setup stays out of rolecrawl's calls (decision 0011). User settings are left out,
# with their hooks, plugins, output style and synced skills; the project source is the call's empty
# folder. The settings below turn off hooks and claude.ai connectors, and every AGENTS.md and rule file.
# Sign-in is untouched: --bare would drop it, and so would moving CLAUDE_CONFIG_DIR.
CC_SETTINGS = {
    "disableAllHooks": True,
    "disableClaudeAiConnectors": True,
    # The plugin's ID from Claude Code 2.1.285, and the one before it, which those versions still read
    "pluginConfigs": {
        plugin: {"options": {"instructionFiles": "managed-only"}}
        for plugin in ("cc-plugin-agents-md@builtin", "agents-md@builtin")
    },
}
CC_COMMON = [
    "--strict-mcp-config",
    "--no-session-persistence",
    "--setting-sources",
    "project",
    "--disable-slash-commands",
    "--settings",
    json.dumps(CC_SETTINGS),
]
# Claude Code reads the blocked sites' pages only through WebFetch, so each is denied there, the site and
# every subdomain (https://code.claude.com/docs/en/permissions). A deny wins over the allow before it.
# Its WebSearch takes no domain filter, so a blocked site can still appear in results; it can't be read.
# A * after a name is the text between two dots, so glassdoor.co.* is every such country and never glassdoor.example.com.
CC_SITES = [*NEVER_READ, *(f"{name}.{ending}" for name in NEVER_READ_NAMES for ending in ("*", "co.*", "com.*"))]
CC_BLOCKED = [rule for d in CC_SITES for rule in (f"WebFetch(domain:{d})", f"WebFetch(domain:*.{d})")]
CC_WEB = ["--tools", "WebSearch,WebFetch", "--allowedTools", "WebSearch", "WebFetch", "--disallowedTools", *CC_BLOCKED]
# The most turns one research call takes on Claude Code (decision 0010), light or deep. It is a brake on
# a call that loops, set well above what a research should need; it is no budget. A call that reaches it
# ends as an ordinary error, so that research fails and the rest carries on.
MAX_TURNS = 50
# One JSON object on each line. The `json` format gives the last of them alone, and so not Anthropic's name for a failure.
# `-p` takes `stream-json` only with `--verbose` (https://code.claude.com/docs/en/headless.md).
AS_EVENTS = ("--output-format", "stream-json", "--verbose")
RENEW_WAIT = 5.0  # seconds before the one more try, once another Claude Code was renewing the sign-in
# What rolecrawl knows better words for than the fault's own: the parts of what it says then, and what you read. {update}
# and {sign_in} are steps that differ in the container (`own_words`).
CREDITS = (
    ("usage credits required", "requires usage credits", "uses usage credits"),
    (
        "Your Claude plan does not include this model without usage credits. Turn them on in Claude Code with "
        "/usage-credits, or name another model in config.toml."
    ),
)
TOO_OLD = (
    ("does not support this model",),
    "The Claude Code here is too old for the model it was asked for. {update} Or name another model in config.toml.",
)
RENEWING = (
    ("another claude code process",),
    (
        "Claude Code could not renew its sign-in, as another Claude Code was renewing it. That is over in a minute. "
        "If it goes on, close the other Claude Code. If that does not help, {sign_in}."
    ),
)
DISK_FULL = (
    ("disk that holds the claude code config",),
    (
        "Claude Code could not renew its sign-in, as the disk with its settings folder is full, or your quota there is "
        "used up. Delete files you no longer need on that disk. Signing in again does not help."
    ),
)
# What Claude Code alone says when it fails, before what Claude says through it too.
SIGNS: Signs = (
    (
        Fault.BLOCKED_BY_ORGANISATION,
        None,
        (
            "disabled claude subscription access",
            "code access has not been granted",
        ),
    ),
    # It says "may", and is right: a gateway, a proxy or a firewall that answers 403 gives the same sentence
    # (https://code.claude.com/docs/en/claude-apps-gateway-deploy.md#troubleshooting)
    (Fault.NOT_ENABLED, None, ("code may not be enabled for your organization",)),
    (
        Fault.NO_USABLE_PLAN,
        None,
        ("use your claude subscription", "oauth authentication is currently not allowed for this organization"),
    ),
    (Fault.KEY_REQUIRED, None, ("your organization requires an api key",)),
    (Fault.ORGANISATION_SIGN_IN, None, ("usable organization sign-in", "readable organization sign-in")),
    (
        Fault.ORGANISATION_SETTINGS,
        None,
        ("remote managed settings to load", "load your organization", "start this session yet"),
    ),
    (
        Fault.VERSION_TOO_OLD,
        None,
        ("or later is required for your organization", "older than the minimum version required by your organization"),
    ),
    *OF_CLAUDE,
)
# Why the settings of an organisation did not load, which Claude Code says beside that they did not. Where none of these is
# there, they stay ORGANISATION_SETTINGS (https://code.claude.com/docs/en/errors.md#couldnt-load-your-organizations-settings).
# So does a fault of Anthropic's server: Claude Code never started, so it is no fault of one question (ai.ONE_QUESTION).
NOT_LOADED: Signs = (
    (Fault.BLOCKED_BY_NETWORK, None, ("from a network proxy",)),
    (Fault.UNREACHED, None, ("could not connect", "timed out", "network or server problem")),
    (Fault.SIGNED_OUT, None, ("session has expired",)),
)
# With no network, Claude Code 2.1.358 says "a network or server problem", so this computer may be online after all.
IF_ONLINE = "If it is online, try again in a few minutes. If that does not help, ask your organisation's admin."
# Anthropic's names for a failure (https://code.claude.com/docs/en/agent-sdk/typescript), when Claude Code's words are
# new. `server_error`, `invalid_request` and `unknown` are left out, as they say too little: the first also comes with no
# network.
NAMES = {
    "oauth_org_not_allowed": Fault.NO_USABLE_PLAN,  # it covers every reason that a plan cannot be used
    "account_on_hold": Fault.NOT_ALLOWED,
    "billing_error": Fault.NO_CREDIT,
    "rate_limit": Fault.TOO_MANY,
    "overloaded": Fault.OVERLOADED,
    "model_not_found": Fault.NO_MODEL,
    "max_output_tokens": Fault.CUT_SHORT,
    "cloud_credential_error": Fault.WAY_IN,
}
NAME = re.compile(r"[a-z_]{1,40}")
REFUSED = "authentication_failed"  # its name for every 401 and every 403, so the status says more
STATUS = re.compile(r"\bapi error: (\d{3})\b", re.I)  # where a version that has no field for the status gives it
# What it puts round the words of the server. With a 403 they mislead: that one is no matter of signing in again.
WRAPPING = re.compile(r"failed to authenticate\.?|please run /login", re.I)
SAID = 300  # characters of what it said that are kept


def ask(provider: Provider, question: Ask) -> Answer:
    """One `claude -p`, with web search and fetch when it may search, and no tool at all when it may not."""
    if question.searches:
        args = [*CC_WEB, "--max-turns", str(MAX_TURNS), "--append-system-prompt", question.rules]
    else:
        args = ["--tools", "", "--system-prompt", question.rules]
    # By its full path, found for each call. On Windows a bare name finds only an .exe.
    command = [ai_program.find(provider), "-p", *AS_EVENTS, "--model", question.model, *args, *CC_COMMON]
    if question.schema:
        command += ["--json-schema", json.dumps(question.schema)]
    prompt = f"{question.context}\n\n{question.prompt}" if question.context else question.prompt

    def run() -> dict[str, Any]:
        env = claude_env(ai_program.environment())
        return read_answer(ai_program.run(provider, command, prompt, env=env, timeout=question.timeout))

    try:
        out = run()
    except Failed as e:
        if e.detail != own_words(RENEWING[1]):
            raise
        time.sleep(RENEW_WAIT)  # rolecrawl starts three calls at once, so the other one can be its own
        out = run()
    if question.schema and (found := out.get("structured_output")):
        try:
            return Answer(text=json.dumps(found), model=out["model"])
        except RecursionError as e:  # Python reads JSON a little deeper than it writes it
            raise Failed(Fault.UNREADABLE) from e
    return Answer(text=str(out.get("result") or ""), model=out["model"])


def signed_in(provider: Provider, wait: float) -> bool | None:
    """What `claude auth status` says, or None when it does not. Nothing else it prints, such as your address, is read.

    A token that a server signs in with is judged by its first call, as this command can know only that there is one.
    Failed when the program is not here.
    """
    if ai_program.switched_off() or not (program := ai_program.find(provider)):
        return None
    if os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
        return None
    try:
        command = [program, "auth", "status"]
        done = ai_program.run(provider, command, "", env=claude_env(ai_program.environment()), timeout=wait)
        said = json.loads(done.stdout)
    except (Failed, OSError, ValueError, RecursionError):  # a version that answers in another way, or none in time
        return None
    answer = said.get("loggedIn") if isinstance(said, dict) else None
    return answer if isinstance(answer, bool) else None


def read_events(printed: str) -> tuple[list[dict[str, Any]], str, bool]:
    """The events that Claude Code printed, any other text beside them, and whether one is nested too deep to read."""
    events: list[dict[str, Any]] = []
    other, too_deep = [], False
    for line in printed.split("\n"):  # never splitlines: a text in JSON can hold other characters that end a line
        try:
            event = json.loads(line)
        except ValueError:
            event = None
        except RecursionError:
            too_deep = True
            continue
        if isinstance(event, dict):
            events.append(event)
        else:
            other.append(line)
    return events, "\n".join(other).strip(), too_deep


def read_answer(r: ai_program.Done) -> dict[str, Any]:
    """The last `result` event, which holds the answer, or the failure it reports: the exit code says nothing more.

    `model` in it is the model that wrote the answer. The event's own `modelUsage` can name others that only helped.
    """
    events, other, too_deep = read_events(r.stdout)
    out = next((event for event in reversed(events) if event.get("type") == "result"), None)
    if out is None:
        raise no_answer(r, other, too_deep)
    if out.get("subtype") == "error_max_turns":
        raise Failed(Fault.CUT_SHORT, f"Claude Code used all {MAX_TURNS} of its turns")
    if out.get("is_error"):
        said = out.get("result") or "; ".join(map(str, out.get("errors") or [])) or "Claude Code reported an error"
        status = out.get("api_error_status")
        raise failure(str(said), status if isinstance(status, int) else None, name_of_failure(events))
    message = last_message(events).get("message")
    return {**out, "model": model_said(message.get("model") if isinstance(message, dict) else None)}


def last_message(events: list[dict[str, Any]]) -> dict[str, Any]:
    """The event with the last thing that Claude said, or an empty one."""
    return next((event for event in reversed(events) if event.get("type") == "assistant"), {})


def name_of_failure(events: list[dict[str, Any]]) -> str:
    """What Anthropic calls the failure: the `error` of the last thing that Claude said.

    An `api_retry` event has an `error` too, for a try that may have been followed by one that worked.
    """
    name = str(last_message(events).get("error") or "")
    return name if NAME.fullmatch(name) else ""  # a log may hold it, so it is one of theirs or nothing


def no_answer(r: ai_program.Done, other: str, too_deep: bool) -> Failed:
    """The failure of a Claude Code that ended without a result, by what it printed beside its events."""
    said = r.stderr.strip() or other
    for text in (r.stderr.strip(), other[:SAID]):
        if (failed := failure(text, None)).fault is not Fault.BROKEN:
            return failed
    if r.returncode < 0 or r.returncode > 128:  # a signal ended it, as Ctrl+C does. A launcher adds 128 to its number
        return Failed(Fault.DROPPED, said[:SAID])
    # Only an answer that is there can be asked for again. Any other text is of a program in Claude Code's place, such as
    # one that says that this computer does not allow it.
    if r.returncode == 0 and (too_deep or any(line.startswith("{") for line in other.splitlines())):
        return Failed(Fault.UNREADABLE, said[:SAID])
    return Failed(Fault.BROKEN, said[:SAID] or f"Claude Code ended with exit code {r.returncode} and gave no answer")


def failure(said: str, status: int | None, name: str = "") -> Failed:
    """What went wrong, by Claude Code's own words, by Anthropic's `name` for it, or by the HTTP status it passes on."""
    if status is None and (found := STATUS.search(said)):
        status = int(found[1])
    if status is None and name == REFUSED:
        status = 401
    words, said = WRAPPING.sub("", said) if status == 403 else said, said[:SAID]
    for signs, own in (CREDITS, TOO_OLD, DISK_FULL, RENEWING):
        if any(sign in words.lower() for sign in signs):
            more = "" if own in (DISK_FULL[1], RENEWING[1]) else said  # those two say all that Claude Code did
            return Failed(Fault.BLOCKED, own_words(own), said=more, status=status, upstream=name)
    fault = fault_of(words, status, SIGNS, NAMES.get(name))
    then = ""
    if fault is Fault.ORGANISATION_SETTINGS and (reason := fault_in(words, None, NOT_LOADED)) is not Fault.BROKEN:
        fault, then = reason, IF_ONLINE if reason is Fault.UNREACHED else ""
    return Failed(fault, said, status=status, upstream=name, then=then)


def update() -> str:
    """How to have a newer Claude Code. The container's own is part of rolecrawl's image."""
    if systems.in_image():
        return f"Update rolecrawl's image on the server, as {files.page('deployment.md#updating')} says."
    return "Update it with `claude update`."


def own_words(text: str) -> str:
    """One of the texts above, with the steps that can be done where rolecrawl runs."""
    return text.replace("{update}", update()).replace("{sign_in}", sign_in(PROVIDERS["claude-code"]))
