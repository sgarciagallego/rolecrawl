<!-- Diátaxis: explanation -->
# 0093. How errors are said and logged

## Status

Accepted, 2026-12-30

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
| Whether a sign-in works | "Refused" and "could not be reached" are different answers. gh mixes them up, and its users complain | [gh issue 12891](https://github.com/cli/cli/issues/12891) |

Developers praise the Rust and Elm compilers for a clear cause and then a hint. They praise `brew doctor` and `flutter doctor` as health checks, and dislike warnings there that do not matter. No tool turned up that is praised for its logs, or for helping people who are not developers, so the words follow GOV.UK.

Two things limit the choice. What an AI says about a failure can quote the CV or a key. So it goes to `ai-error.log` and the day's reviews file, and never to a screen, a note or an alert ([threat model](../threat-model.md)). And the timers, cron lines and LaunchAgents on people's computers write to `pipeline.log` and `watch.log` by name.

## Decision

**We will build a stop from up to three parts, in this order:** what happened and why, what to do, and where the details are. The third is there only when a file was written that says more. At a terminal each part starts a line, and the first begins with `Error:`. In a note, an alert or a list they follow each other. An alert leaves out the path.

```text
Error: Your organisation does not allow Claude Code on its Claude subscription.
Ask its admin to turn on Claude Code. Or use an API key instead. Run `rolecrawl init --only ai`, and choose an AI with a key.
Details: ~/.local/state/rolecrawl/logs/ai-error.log
```

**We will take five writing rules from ASD-STE100,** as they suit someone who is stuck. A sentence has at most 25 words, or 20 when it says what to do. An instruction stands alone in its sentence, in the active voice, with any condition before it. One thing has one name throughout, and small words such as "the" stay in. Its dictionary stays out: it allows "check" only as a noun. A test checks what can be counted, and the checklist has the rest.

**We will name a cause that rolecrawl knows, in its own words.** Claude Code's own sentences decide first, as they say the most. Next comes [Anthropic's name](https://code.claude.com/docs/en/agent-sdk/typescript) for the failure, which `stream-json` output carries on the failed answer. That name can be broad. We saw `oauth_org_not_allowed` for a plan that has ended, a late payment and a missing seat too, so its words cover all of those. Last comes HTTP status 403 from Claude, which stops a run at the first call. For any other cause, the message says that rolecrawl does not know it, and names the file.

**We will give each cause a short name,** such as `ai-blocked-by-organisation`. One table in the code has them: the failures of an AI, and what stops a run. Any other stop is called `stopped`. The name is in the log, in `doctor --report` and in a new `cause` field of `status --json`, and not on the screen. [0057](0057-a-page-for-what-the-message-cannot-say.md) still holds: no numbers, and no page to look them up.

**We will keep the last failure of each command, and of each AI, in `last-failures.json`** in the state folder. It holds the time, the cause's name and rolecrawl's own words. The next success of that command, or the next answer of that AI, clears it. `status` shows a command that you ran by hand and that failed, for a week. Only a run, an AI or a card makes `ok` false there.

**`status` will judge a stop by its cause's name.** The line in `Status.md` carries the name in a hidden comment, beside the one that says which computer stopped ([0081](0081-whose-stop-it-is.md)). A line that an earlier version wrote is still judged by its words.

**We will log every command that changes something or calls the network or an AI.** `run`, `watch` and `discover` have their own files, and the others share a new `commands.log`. `status`, `doctor`, `why` and `demo` write none, as they only look. Each start is a line with the command, the names of its options and the versions, and never a value, a link or a company. Each end has the result, the cause's name and the exit code. A mistake in the settings is logged by its `summary`, which quotes no value. A time has its offset, as [RFC 3339](https://www.rfc-editor.org/rfc/rfc3339.txt) allows: `2026-12-29 18:00:03+00:00`. `ai-error.log` keeps every failure, each under such a line.

**We will remove what is older than 30 days,** crash reports included. A new setting, `keep_logs_days`, changes that, and 0 keeps everything. Nothing goes in the first 30 days after the update, so there is time to set it. Whoever opens a log cuts that one first, also before a run that then stops. It holds the state lock while it does, as two at once could empty the log. The part to keep is saved beside the log, which is then emptied and filled in place. That is close to logrotate's [`copytruncate`](https://github.com/logrotate/logrotate/blob/main/logrotate.8.in), and suits a file that another program holds open.

**We will add `--debug` to every command,** and `ROLECRAWL_DEBUG` will do the same. Its letter is `-g`, as `-d` is `--draft` ([0031](0031-a-short-form-for-each-option.md)). It shows on stderr the name of each program that was started, how it ended and what the cause is called. It never shows a program's arguments or what an AI said, as both can hold your details. A crash then shows its traceback and still writes its report.

**We will say only what was tested.** `doctor` still makes no call to an AI ([0051](0051-status-doctor-and-why.md)). It says that Claude Code reports a sign-in, and that only a real call shows whether the account may use it. When an AI that you use last refused your account, it shows ✗ with the time and exits 1. It also says that `init --only ai` tests the account again. Setup will send Claude Code the one short question that every other AI gets, also when it is the only one ready. That changes [0050](0050-setup-in-six-questions.md) and [0090](0090-setup-in-pages.md). The answer is one of four: it works, it refused, it could not be reached, or it was not tested.

**We will make outside text safe where it comes in.** `listings.job` turns a line break in a title, a company or a place into a space. A name of a file or folder is cleaned where it is shown. In a log, every line after an entry's first is indented, so none can pass for an entry.

**We will mend every wrong or missing cause that the audit found.** The issues list them all as acceptance criteria.

**We will promise only what a script needs:** exit codes, streams, options, the fields of `status --json`, and the names of the logs. The words of messages and the lines of logs may change.

We rejected:

- **One log for each run,** as npm, Claude Code and Codex have. It is easier to send to somebody. The two files that schedulers write to would have to be cut in place all the same, so there would be two ways.
- **Showing what the AI said,** as git and Docker do with a server's words. They do not send it a CV.
- **A code with a number for each error.** Rust's are praised, but [Futhark](https://futhark-lang.org/blog/2021-09-24-the-futhark-error-index.html), a small team, found stable numbers "not realistic".
- **All of ASD-STE100.** It "is not intended for general-purpose writing" ([its FAQ](https://asd-ste100.org/STE_faq.html)).

This is an Ask change, as it changes a convention, a setting, an option and how an AI is asked. It was checked against the [code](../checklists/code.md), [prompts](../checklists/prompts.md), [settings](../checklists/settings.md), [personal data](../checklists/personal-data.md), [board](../checklists/board.md), [terminal output](../checklists/terminal-output.md), [documentation](../checklists/documentation.md) and [contributing](../checklists/contributing.md) checklists.

## Consequences

- Someone who is stuck reads the cause and the next step, or the file that has them.
- Nothing is a breaking change by [our rules](../checklists/settings.md#a-breaking-change), and nobody has to do anything. A script that looks for `✗` or for the old words in a log will notice.
- The company block comes first, in a pull request of its own. The logs, the wrong causes and the wording follow, one each.
- Setup spends one short call of a Claude plan, and takes some seconds longer.
- Claude Code's answers are read from another format, so the golden cases have to run on it.
- Nobody here has a blocked account. A stand-in server showed what Claude Code makes of a refusal, and the server's own words are from Anthropic's documentation.
- The release notes have to say that logs are removed after 30 days, and how to keep them.
- A line written in the instant that a log is cut can be lost.
- [Terminal output](../terminal-output.md), [Commands](../../commands.md), [Where files live](../../files.md), [Settings](../../configuration.md), [Fixing problems](../../troubleshooting.md), the threat model and the bug form have to say the new things.
