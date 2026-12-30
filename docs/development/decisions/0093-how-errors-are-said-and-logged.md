<!-- Diátaxis: explanation -->
# 0093. How errors are said and logged

## Status

Proposed

## Context

Somebody's company had blocked Claude Code on its Claude subscriptions. rolecrawl said that Claude "does not accept your account for now", and to run `claude` to see why ([issue 631](https://github.com/sgarciagallego/rolecrawl/issues/631)). The reason was in `ai-error.log`, which no message named.

An audit of all 126 modules found the same faults in other places:

- **The cause is lost.** Of the 23 ways a call to an AI can fail, 21 name no file, though 18 have just written one. `add` says only "Try again later". A bug in rolecrawl is blamed on the AI or on a job board.
- **The log has gaps.** A command that stops at a terminal leaves no reason in any log. Most commands have no log. `ai-error.log` keeps one failure. No line has a time zone, and nothing limits a log.
- **A check claims too much.** `doctor` and setup take a stored sign-in as proof that Claude Code works.
- **A line break in a job title makes a false line in a log.**

People already know how other tools do this:

| Question | What is common | Source |
|---|---|---|
| What a message says | What happened, then the fix. git, npm, pip, cargo, Homebrew and the AWS CLI begin with a word such as "error" | [GOV.UK](https://design-system.service.gov.uk/components/error-message/), [AWS](https://github.com/aws/aws-cli/blob/v2/awscli/errorformat.py) |
| Where the details are | npm and Homebrew print the log's path at the end | [npm](https://docs.npmjs.com/cli/v11/using-npm/logging) |
| What a log keeps | Time, level, command, version, reason and exit code | [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) |
| How long | gcloud, Claude Code and Homebrew remove logs after 30 days | [gcloud](https://docs.cloud.google.com/sdk/gcloud/reference/config/set) |
| What a cause is called | A short name for programs, beside words for people | [AIP-193](https://google.aip.dev/193) |
| Whether a sign-in works | Only a real request can tell | [gh issue 12891](https://github.com/cli/cli/issues/12891) |

Developers praise the Rust and Elm compilers for messages that give a clear cause and then a hint. No tool turned up that is praised for its logs, or for helping people who are not developers. So the words follow GOV.UK.

Two things limit the choice. What an AI says about a failure can quote the CV or a key. So it goes to `ai-error.log` and the day's reviews file, and never to a screen, a note or an alert ([threat model](../threat-model.md)). And the timers, cron lines and LaunchAgents on people's computers write to `pipeline.log` and `watch.log` by name.

## Decision

**We will build every stop from three parts, in this order:** what happened and why, what to do, and where the details are. At a terminal each starts a line, and the first begins with `Error:`. In a note, an alert or a list they follow each other. An alert leaves out the path.

```text
Error: Your organisation does not allow Claude Code on its Claude subscription.
Ask its admin to turn on Claude Code. Or use an API key: set ai_provider = "anthropic" in config.toml.
Details: ~/.local/state/rolecrawl/logs/ai-error.log
```

**We will take five writing rules from ASD-STE100,** as they suit someone who is stuck. A sentence has at most 25 words, or 20 when it says what to do. An instruction stands alone in its sentence, in the active voice, with any condition before it. One thing has one name throughout, and small words such as "the" stay in. Its dictionary stays out: it allows "check" only as a noun. A test checks what can be counted, and the checklist has the rest.

**We will name a cause that rolecrawl knows, in its own words.** Claude Code's `stream-json` output carries [Anthropic's name for it](https://code.claude.com/docs/en/agent-sdk/typescript), such as `oauth_org_not_allowed`. We will read that name first, and the documented sentences when there is none. For any other cause, the message says that rolecrawl does not know it, and names the file. A refusal with HTTP status 403 stops a run at the first call.

**We will give each cause a short name,** such as `ai-blocked-by-organisation`. It is in the log, `status --json` and `doctor --report`, and not on the screen. [0057](0057-a-page-for-what-the-message-cannot-say.md) still holds: no numbers, and no page to look them up.

**We will log every command that does work.** `run`, `watch` and `discover` keep their files, and the others share a new `commands.log`. Each start is a line with the command, its options without their values, and the versions. Each end has the result, the cause's name and the exit code. A time has its offset, as [RFC 3339](https://www.rfc-editor.org/rfc/rfc3339.txt) allows: `2026-12-29 18:00:03+00:00`. `ai-error.log` keeps every failure, each under such a line.

**We will remove what is older than 30 days,** crash reports included. A new setting, `keep_logs_days`, changes that, and 0 keeps everything. A log is cut in place, as logrotate's [`copytruncate`](https://github.com/logrotate/logrotate/blob/main/logrotate.8.in) does for a program that keeps its file open.

**We will add `--debug` to every command,** and `ROLECRAWL_DEBUG` will do the same. It shows on stderr which program was started, how it ended and what the cause is called. It never shows what an AI said. A crash then shows its traceback and still writes its report.

**We will say only what was tested.** `doctor` still makes no call to an AI ([0051](0051-status-doctor-and-why.md)). It says that Claude Code reports a sign-in, and that only a real call shows whether the account may use it. When the last call was refused, it says so. Setup will send Claude Code the one short question that every other AI gets, also when it is the only one ready. That changes [0050](0050-setup-in-six-questions.md) and [0090](0090-setup-in-pages.md). The answer is one of four: it works, it refused, it could not be reached, or it was not tested.

**We will make outside text safe in one place,** where it is printed or logged. Control characters and line breaks are made visible there.

**We will mend each wrong cause that the audit found.** Among them, a mistake in the settings will reach the alert and the heartbeat, and a bug in rolecrawl will say that it is one.

**We will promise only what a script needs:** exit codes, streams, options, the fields of `status --json`, and the names of the logs. The words of messages and the lines of logs may change.

We rejected:

- **One log for each run,** as npm, Claude Code and Codex have. It is easier to send to somebody. The two files that schedulers write to would have to be cut in place all the same, so there would be two ways. dnf also keeps one growing log, in the same state folder.
- **Showing what the AI said,** as git and Docker do with a server's words. They do not send it a CV.
- **A code with a number for each error.** Rust's are praised, but [Futhark](https://futhark-lang.org/blog/2021-09-24-the-futhark-error-index.html), a small team, found stable numbers "not realistic".
- **All of ASD-STE100.** It "is not intended for general-purpose writing" ([its FAQ](https://asd-ste100.org/STE_faq.html)).

This is an Ask change, as it changes a convention, a setting, an option and how an AI is asked. It was checked against the [code](../checklists/code.md), [prompts](../checklists/prompts.md), [settings](../checklists/settings.md), [personal data](../checklists/personal-data.md), [board](../checklists/board.md), [terminal output](../checklists/terminal-output.md), [documentation](../checklists/documentation.md) and [contributing](../checklists/contributing.md) checklists.

## Consequences

- Someone who is stuck reads the cause and the next step, or the file that has them.
- Nothing is a breaking change, and nobody has to do anything. A script that looks for `✗` or for the old words in a log will notice.
- The company block comes first, in a pull request of its own. The logs, the wrong causes and the wording follow, one each.
- Setup spends one short call of a Claude plan, and takes some seconds longer.
- Claude Code's answers are read from another format, so the golden cases have to run on it. Nobody here can try a real block. That part rests on Anthropic's documentation.
- Logs older than 30 days go at the first run after the update. The release notes have to say so, and how to keep them.
- A line written in the instant that a log is cut can be lost.
- [Terminal output](../terminal-output.md), [Commands](../../commands.md), [Where files live](../../files.md), [Settings](../../configuration.md), [Fixing problems](../../troubleshooting.md), the threat model and the bug form have to say the new things.
