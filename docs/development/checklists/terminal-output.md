<!-- Diátaxis: reference -->
# Checklist: terminal output and commands

Use this for a new command or option, and for any change to what a command prints or asks. A new command is Ask tier ([Workflow](../workflow.md)). The details are in [Terminal output and prompts](../terminal-output.md); the sources are listed in [Sources](../sources.md).

<a id="a-command"></a>

## A command

- [ ] **A new command is a `main()` listed in `COMMANDS` in `cli.py`, and in the group of `GROUPS` where someone would look for it.** `--help` shows the groups in that order. Another command is started with `files.command()`, never by path to `./rolecrawl`.
  Source: project rule, AGENTS.md's Conventions; clig.dev, "Display the most common flags and commands at the start of the help text" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
- [ ] **Its parser comes from `ui.parser()`, with at least one example.** `--help` shows the examples before the options, and links the docs.
  Source: clig.dev, "Lead with examples. Users tend to use examples over other forms of documentation" and "In help text, link to the web version of the documentation" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
- [ ] **`--help` writes nothing and changes nothing:** the parser is the first thing `main()` runs.
  Source: project rule, the comment on `cli.run`, which reads no settings for `--help`.
- [ ] **Every command and option has its entry in [Commands](../../commands.md),** and every command and option there exists. A test compares them.
  Source: OpenSSF Best Practices `documentation_interface` ([criteria](https://raw.githubusercontent.com/coreinfrastructure/best-practices-badge/main/docs/criteria.md)); clig.dev, Documentation, "Provide web-based documentation" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
- [ ] **A flag with a standard name uses it,** such as `--dry-run`, `--force`, `--help`, `--version`, and an option every command needs goes in `GLOBAL_OPTIONS` in `cli.py`.
  Source: clig.dev, "Use standard names for flags, if there is a standard" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
- [ ] **Each option has a full name, and a letter in `SHORT` in `names.py` unless it starts with `--no-`.** A letter means one thing in every command, and is the standard one where there is one ([Adding an option](../terminal-output.md#adding-an-option)). Examples use the full name. A test checks the names and both tables.
  Source: clig.dev, "Have full-length versions of all flags" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)); project rule, [decision 0031](../decisions/0031-a-short-form-for-each-option.md).
- [ ] **One name for each action and thing, wherever you meet it.** Columns, card fields, properties, commands, options, result words, messages, alerts and docs headings use the same word for the same thing. Where the board and the command line do the same thing, their words match. A released name wins over an unreleased one, and renaming a released one waits for a major version unless its earlier name still works ([Versions](../releases-and-ci.md#versions)). Each name you meet in more than one place is typed once, in `names.py`, and read from there. Each option of every command has a row in its `NAMES`, or is in `COMMAND_LINE_ONLY`. A test holds an option's word to its card field's label, and `NAMES` writes [Names](../../commands.md#names) in the reference.
  Source: clig.dev, "Be consistent across subcommands. Use the same flag names for the same things" and "Where possible, a CLI should follow patterns that already exist" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)); project rule, so that someone who learns one route finds the other.
- [ ] **A new name is the one other tools use, and is like no other here.** Look at what they call it first. Where that differs from a name already released, weigh the standard against the cost of a rename ([Choosing a name](../documentation.md#choosing-a-name)). No two commands have names that could be mistaken for each other.
  Source: clig.dev, "Don't have ambiguous or similarly-named commands" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)); project rule, [decision 0009](../decisions/0009-one-vocabulary.md).
- [ ] **No option takes a password, a key or a token.**
  Source: clig.dev, "Do not read secrets directly from flags" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
- [ ] **It asks before it changes another program's settings,** and says exactly what it will change. `tracker` is the exception: it adds its properties' types to Obsidian's `types.json` ([exceptions](../terminal-output.md#where-rolecrawl-departs-from-cligdev)).
  Source: clig.dev, "ask the user for consent and tell them exactly what you're doing" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
- [ ] **A renamed command or option keeps its old name as a deprecated alias until the next major release.** Each use warns on stderr with what to type instead, and its `--help` says so. Reference lists it under Deprecated commands ([Deprecating a command or option](../terminal-output.md#deprecating-a-command-or-option)).
  Source: clig.dev, "Warn before you make a non-additive change ... Make sure there's a way they can modify their usage today to make it future-proof, and tell them how to do it" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
- [ ] **An option that shows what would change is called `--dry-run`.** It shows that on stdout, and changes nothing. A command that makes a large or bulk change offers one. `run --dry-run` is the exception: it reports on stderr ([exceptions](../terminal-output.md#where-rolecrawl-departs-from-cligdev)). Something hard to undo is confirmed first, with a flag (`--force`) that confirms it for a script.
  Source: clig.dev, "Confirm before doing anything dangerous ... requiring them to pass `-f` or `--force` otherwise" and "`-n`, `--dry-run`: Dry run" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
- [ ] **A file option takes `-` for stdin or stdout.**
  Source: clig.dev, "If input or output is a file, support `-` to read from `stdin` or write to `stdout`" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).

<a id="output"></a>

## Output

- [ ] **Everything a person reads goes through `ui.py`.** No raw ANSI codes. Only `screen.py` and `colours.py` write their own, for [a page of setup](../terminal-output.md#a-page-of-setup).
  Source: project rule, AGENTS.md's Conventions.
- [ ] **The command's result, and only that, goes to stdout,** inside `with ui.result():` or through `ui.out()`. Everything else (progress, confirmations, hints, warnings, errors, logs) goes to stderr, which every `ui` helper does by default. A question goes to the terminal ([Questions](../terminal-output.md#questions)). The result is listed in [Commands](../../commands.md#output-and-exit-codes), and a test checks nothing else reaches stdout.
  Source: clig.dev, "The primary output for your command should go to `stdout`" and "Send messaging to `stderr`. Log messages, errors, and so on should all be sent to `stderr`" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
- [ ] **Before anything slow, it says what it is doing,** and something that takes minutes shows progress.
  Source: clig.dev, "Responsive is more important than fast. Print something to the user in <100ms" and "Show progress if something takes a long time" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
- [ ] **Under `--quiet`, only warnings, errors and the result show.** A message that only reports progress uses `say`, `ok`, `note`, `hint` or a log line at `INFO`, which `--quiet` hides.
  Source: clig.dev, "you can provide a `-q` option to suppress all non-essential output" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
- [ ] **A command that writes a file says which one, by its short path.**
  Source: clig.dev, "If you change state, tell the user" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
- [ ] **Colour is off when the stream a line goes to is not a terminal.** It is also off with `NO_COLOR` or `ROLECRAWL_NO_COLOR` set to a value, with `TERM=dumb`, and with `--no-color`.
  Source: clig.dev, "Disable color if your program is not in a terminal or the user requested it" and "It's best to individually check" each stream ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)); NO_COLOR, "a `NO_COLOR` environment variable that, when present and not an empty string ... prevents the addition of ANSI color" ([NO_COLOR](https://raw.githubusercontent.com/jcs/no_color/master/index.md)).
- [ ] **A line with a status begins with a word from `LABELS` in `ui.py`,** through `ui.fail`, `ui.warn`, `ui.ok` or `ui.note`, so colour never carries meaning alone. `Ok:` is for a check in a list where another could fail. What a command did is a sentence with no label. There is no ✓, ✗, `!` or bullet.
  Source: WCAG 2.2, 1.4.1 "Use of Color", "Color is not used as the only visual means of conveying information" ([WCAG 2.2 data](https://raw.githubusercontent.com/w3c/wai-wcag-quickref/gh-pages/_data/wcag22.json)); project rule, [decision 0094](../decisions/0094-a-word-in-place-of-each-mark.md).
- [ ] **Every line starts at the left edge, and no two parts of it have only spaces between them.** The exceptions are `--help`, a table and a log. Look at it at 60 columns too, where a list has to show where each item ends.
  Source: project rule, [Output](../terminal-output.md#output) and [decision 0094](../decisions/0094-a-word-in-place-of-each-mark.md).
- [ ] **A line of a log is a plain sentence on the screen,** and the log keeps the counts, seconds and reasons. One that only helps to find a fault goes to the log alone. Many sites that fail for one reason are one line with their number.
  Source: clig.dev, "Don't treat `stderr` like a log file, at least not by default" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)); project rule, [A line of a log on the screen](../terminal-output.md#a-line-of-a-log-on-the-screen).
- [ ] **Output is plain lines, each added after the last.** Nothing moves the cursor, redraws a line or spins, so a screen reader reads it in order. The one exception is [a page of setup](../terminal-output.md#a-page-of-setup), with [the heron](../terminal-output.md#the-heron-above-the-first-question) above the first one. Every question on a page can be asked line by line as well.
  Source: WCAG2ICT, on text applications: "terminal application use of “soft cursors” and “highlight bars” may bypass those analysis techniques and cause failures of success criteria" ([WCAG2ICT](https://www.w3.org/TR/wcag2ict-22/)); GitHub, "constant screen redraws for visual or other effects can be tricky to correctly interpret as speech" ([GitHub](https://github.blog/engineering/user-experience/building-a-more-accessible-github-cli/)).
- [ ] **A colour is one of the terminal's own, on its own background,** so the reader's theme decides the contrast. On [a page of setup](../terminal-output.md#a-page-of-setup), one that is too faint to read is made darker or lighter. That needs a terminal that can show more than its own 16. [The heron](../terminal-output.md#the-heron-above-the-first-question) is a picture, so it may put one colour on another, and has a shade of its own.
  Source: WCAG2ICT, on 1.4.3 Contrast: "relying on the terminal application client to render the text with sufficient contrast against the background" ([WCAG2ICT](https://www.w3.org/TR/wcag2ict-22/)).

<a id="errors"></a>

## Errors

- [ ] **A command stops with `sys.exit("message")`,** which `cli.py` shows as an error and turns into exit code 1.
  Source: project rule, AGENTS.md's Conventions; clig.dev, "Return zero exit code on success, non-zero on failure" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
- [ ] **The message says what happened and why, then what to do,** in plain words. `ui.error` adds `Error:` and the line breaks, so the message itself is like this one: "Lots is not a whole number. Type one such as 400."
  Source: clig.dev, "Catch errors and rewrite them for humans" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)); project rule, [decision 0093](../decisions/0093-how-errors-are-said-and-logged.md).
- [ ] **What it tells the reader to do would work,** and is the first thing to try. Someone who is no developer could follow it. It asks for nothing when it is only news.
  Source: project rule, [The words of a message](../terminal-output.md#the-words-of-a-message).
- [ ] **Each instruction has a sentence of its own, in the active voice.** A condition comes before it, as in "If that is wrong, move it." No small word such as "the" is left out.
  Source: ASD-STE100, by way of [decision 0093](../decisions/0093-how-errors-are-said-and-logged.md).
- [ ] **It uses the names that other messages and the guides use.** It has no word that only the code has, and says one thing in the singular: "1 card waits".
  Source: ASD-STE100, by way of [decision 0093](../decisions/0093-how-errors-are-said-and-logged.md); project rule, [Names](../documentation.md#names).
- [ ] **A message that something recognises by its words is still recognised,** also as an earlier version wrote it. `status` reads lines of `Status.md`, and `reformat` reads a role's Log.
  Source: project rule, [The words of a message](../terminal-output.md#the-words-of-a-message).
- [ ] **A missing tool, file, folder or setting is a stop that says what to do,** never a crash report.
  Source: clig.dev, "Catch errors and rewrite them for humans" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)); project rule, [decision 0005](../decisions/0005-bring-the-project-up-to-its-standards.md).
- [ ] **An error that nothing foresaw is told through `bugs.said`,** and a site's unreadable answer through `sources.Unreadable`. Neither is put down to the AI, a site or a note.
  Source: project rule, [Errors and exit codes](../terminal-output.md#errors-and-exit-codes) and [decision 0093](../decisions/0093-how-errors-are-said-and-logged.md).
- [ ] **The name of a role, a note or a folder is shown with `ui.shown`.** A line break or an escape code in it then does nothing.
  Source: project rule, [Output](../terminal-output.md#output) and [decision 0093](../decisions/0093-how-errors-are-said-and-logged.md).
- [ ] **A message that says how to install a program reads it from `systems.hint`,** so it suits the system it runs on.
  Source: project rule, [Terminal output and prompts](../terminal-output.md#errors-and-exit-codes).
- [ ] **No message uses a contraction, and every message names the program with `files.program()`,** never `./rolecrawl` typed out. A test checks both.
  Source: GOV.UK, [use clear language](https://guidance.publishing.service.gov.uk/writing-to-gov-uk-standards/writing-guidelines/clear-language/), "avoid negative contractions like 'can't' or 'don't'"; project rule, [The words of a message](../terminal-output.md#the-words-of-a-message).
- [ ] **A new error message says by itself what to do.** It has an entry in [Fixing problems](../../troubleshooting.md) only when a person needs more than it can hold, such as steps to find the cause. A page it names is given with `files.page()`, as an installed copy has no `docs/`.
  Source: project rule, [Documentation](../documentation.md#what-every-change-owes).

<a id="questions"></a>

## Questions

- [ ] **Questions use `ui.ask` and `ui.confirm`, and follow [Questions](../terminal-output.md#questions):** short and plain, examples in the hint, the default in brackets, `[Y/n]` naming its subject.
  Source: project rule, [Terminal output and prompts](../terminal-output.md).
- [ ] **No command needs a prompt to work.** Without a terminal, or with `--no-input`, it takes its defaults or stops and says which flag to use instead.
  Source: clig.dev, Interactivity, "Only use prompts or interactive elements if `stdin` is an interactive terminal" and "If `--no-input` is passed, don't prompt or do anything interactive" ([clig.dev](https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/content/_index.md)).
