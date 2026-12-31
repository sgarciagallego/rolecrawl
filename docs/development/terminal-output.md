<!-- Diátaxis: reference -->
# Terminal output and prompts

Read this before changing what a command prints or asks. Everything a person reads goes through `src/rolecrawl/ui.py`; a command never prints ANSI codes of its own. Only [a page of setup](#a-page-of-setup) is drawn by `screen.py`. The command line follows the [Command Line Interface Guidelines](https://clig.dev/), apart from [a few exceptions](#where-rolecrawl-departs-from-cligdev). [Decision 0003](decisions/0003-the-command-line-follows-clig-dev.md) says why it follows them.

<a id="which-stream"></a>

## Which stream

clig.dev's basics: "The primary output for your command should go to `stdout`" and "Log messages, errors, and so on should all be sent to `stderr`" ([clig.dev](https://clig.dev/#the-basics)).

- **Every `ui` helper writes to stderr,** apart from a question at a terminal ([Questions](#questions)). Progress, headings, confirmations, hints, warnings and errors are messages.
- **A command's result goes to stdout:** the report it was asked for, a list, a path, lines to copy. Write it inside `with ui.result():`, where the same helpers write to stdout, or one plain line at a time with `ui.out(text)`. [Commands](../commands.md#output-and-exit-codes) lists each command's result. A list puts one record on each line, so another program can read it. Where that record is a bare path or has tabs, use `ui.record(row, sentence)`. A person at a terminal gets the sentence, and a program the row, as [gh](https://github.com/cli/go-gh/blob/trunk/pkg/tableprinter/table.go) does.
- **A command whose job is to change something has no result:** what it did is a message. `git` does the same: "Switched to branch" is on stderr.
- **Logs** (`logging`) go to stderr. At a terminal a line is [a plain sentence](#a-line-of-a-log-on-the-screen), with no time or level ("Don't treat `stderr` like a log file"). A warning and an error both begin with `Warning:` there, as the work goes on. Off a terminal each line has the time, level and module, as it does in every log ([What an entry holds](shared-files.md#what-an-entry-of-a-log-holds)).
- **No log line is written twice.** `run`, `watch`, `discover` and `collect` also write their own log file, unless stderr already goes to it (`log_lines.same_file`). So a Windows task, which redirects nothing, still leaves a log. The error that a command stops with is then in the log's entry of its end alone (`cli.stop`).
- **A stream may be missing.** Under `pythonw.exe`, which runs the watcher on Windows, Python has no stdout or stderr. `cli.replace_missing` puts a stream that goes nowhere in its place, before anything is printed.
- **Threads print no result.** Work done in parallel hands its results back to the main thread, which prints them. A thread may log a warning, as one whole line.
- **`-g` or `--debug`** (`ROLECRAWL_DEBUG`) adds lines that start with `debug:` on stderr (`ui.debug`). They have the name of each program that is started, how it ended, and what the cause of a stop is called. Never add a program's arguments or what an AI said, as both can hold your details.
- **`-q` or `--quiet`** (`ROLECRAWL_QUIET`) drops `say`, `heading`, `ok`, `note`, `items`, `step`, `pairs`, `say_each` and `hint` on stderr, and `INFO` log lines. Warnings, errors and results always show.

### A line of a log on the screen

`run`, `collect`, `discover` and `watch` say what they do through the log. Someone at a terminal wants to know how things go, and someone with the file wants to find a fault. So one line can have two texts:

```python
why = f"The run stopped before its end. The end of {ui.short(LOGS / 'pipeline.log')} says why."
log.error("the run stopped with exit code %d", code, extra=log_lines.on_screen(why))
```

| The line | Write |
|---|---|
| Both readers need the same | One text. `log_lines.for_a_person` gives it a capital and a full stop on the screen |
| The log has counts, seconds, a path or an exit code that a person does not need | `extra=log_lines.on_screen("…")`, with the whole sentence for the screen |
| It only helps to find a fault | `extra=log_lines.LOG_ALONE` |
| It is about one site, and that site can be one of many | `extra=log_lines.of_one_site()`. The screen gets it when that site alone was asked, such as a link that you typed |

- **Whoever asks many sites at once** does so inside `with log_lines.many_sites():`. It then says how many failed for each reason, in one line for each (`collect.tell_unread`). That line is a warning, as `--quiet` hides the rest. Threads share the count, as those that ask belong to a pool.
- **One search departs from that.** A run looks for the employer's own copy of an advert (`direct.resolve`), and gives no number of those that failed. Most of the addresses that it tries are guesses, and nobody can do anything about them. The advert keeps the text it had.
- **The log's text has every fact that the screen gets.** The text for the screen is seen at a terminal alone. Only the value of a setting is left out, and the log names the setting in its place.
- **An error of the system** loses its number and its path on the screen, and keeps both in the log.
- **Say a time with `ui.lasting`,** as in "40 seconds" and "4 minutes". Leave out a count of 0 and a time under a second.
- **Say pay with `pay.said`,** which has the currency and "converted to" as the notes do.
- **The last line of a run says how many roles it added.** The reviews that failed stand just before it, and also before the reason when the run stops early, from the first review on (`run.unreviewed_told_if_stopped`). The search for new companies comes after, on a day that has one.

The scheduled run, the watcher's daily run and the container all capture both streams, so moving a line between them never loses it. A script would notice, though, so a move is a [breaking change](checklists/settings.md#a-breaking-change). Tests pin each command's streams: its result on stdout and nothing else.

<a id="output"></a>

## Output

| Use | Helper | Looks like |
|---|---|---|
| A section | `ui.heading("Tools")` | A blank line, then bold text |
| What a command did, or any other paragraph | `ui.say(...)` | A sentence, with no label |
| What stops the command | [`sys.exit(...)`](#errors-and-exit-codes) | Red `Error:`, then up to three parts |
| A check that did not pass, or one part of the work that failed while the rest goes on | `ui.fail("See them", "The vault is not there.")` | Red `Failed:`, the text, then the detail as a sentence |
| Something worth a look | `ui.warn(...)` | Yellow `Warning:` |
| A check that passed, in a list where another could fail | `ui.ok(...)` | Green `Ok:` |
| Something good to know, with nothing to do | `ui.note(...)` | Cyan `Note:` |
| A list | `ui.items([...])` | Each item on a line of its own, with no bullet. Once one of several is wrapped, a blank line stands before each |
| Numbered steps | `ui.step(1, ...)` | `1. ` and the text |
| A name and what is said of it | `ui.say_each([(name, text), ...])` | `Last run: today at 07:04`, with the name dimmed |
| A table of names and values | `ui.pairs([(name, value), ...])` | Two aligned columns, each value cut to one line |
| A side note | `ui.hint(...)` | Dimmed |
| A reason that can come without a capital or a full stop | `ui.sentence(...)` | A sentence. A name such as `rolecrawl`, `evidence_file` or eBay keeps its small letter |
| The same, when it begins with a name from outside, such as a company's | `ui.ended(...)` | A full stop at its end, and no other change |
| A path | `ui.short(path)` | Your home folder shown as `~` |
| The name of a role, a note or a folder | `ui.shown(path)` | On one line, with `\n` or `\x1b` for what would end it or act on the terminal |

These follow the [Command Line Interface Guidelines](https://clig.dev/#output):

- **A status is a word, in bold and in its colour** ([decision 0094](decisions/0094-a-word-in-place-of-each-mark.md)). `LABELS` in `ui.py` has the words. Only the word is coloured, so nothing depends on seeing the colour. No other module types a label into a message.
- **`Ok:` is for a check, never for what a command did.** `doctor` has it for each part of your setup, as any of them could fail. A file that was written gets a sentence: "Wrote ~/Notes/Tracker.base: the board and the other views."
- **Every line starts at the left edge.** So does the rest of a line that was wrapped, an item of a list and a command to type. Set groups apart with a heading or a blank line. A log and the traceback of `--debug` keep their own form.
- **No bullets, and no two parts of a line with only spaces between them.** Use a colon, or make it two sentences. Columns are for a table, in `ui.pairs` and `run --no-review`.
- **`--help` keeps the layout of Python's argparse,** and the list of commands has the same (`ui.listing`). There, options and commands are set in, and what they do has a column of its own.
- **Lines wrap between words to the width of the window.** Where there is no window, such as in a pipe, the limit is 88 columns. A line with a status stays whole there, as does an item in a result, also when it ends in `Details:` and a path. So `grep` finds a line with all it says.
- **Styling and wrapping follow the stream** a line goes to.
- **What a person clicks or copies stays in one piece.** Wrapping never splits a link, an option's name or a path from `ui.short`, in a message or in `--help`. It keeps a command whole in these shapes: `rolecrawl` or `docker compose` with one word, or any single word, and the options after it. `docker compose run --rm` before `rolecrawl` stays with it. An option can have a number as its value. After `rolecrawl` or `docker compose`, text in quotes, a web address or a `<placeholder>` stays too. A line goes over the width where one is longer. Any other command can break at a space, such as one with a second plain word or a file name after an option. To write one in a message, add its shape to `_COMMAND` in `ui.py` and to the `InOnePiece` tests. `ui` knows only the paths that this program gave to `ui.short`. So `status` gives it those of your setup and your roles first, as a failure that another command saved can name one.
- **No text passes for a line of a log or for a status.** A title, a name or an answer can hold a line break. What follows can look like an entry, or begin with a label such as `Error:`. `ui` puts `> ` before such a line, also when a colour, another kind of space or an invisible character hides how it begins. It shows any other control character as its escape. A name from the disk goes through `ui.shown` as well, so that it stays on one line. A title can end in `Details:` and a path too, so only the path of rolecrawl's own `ai-error.log` or crash report gets that label (`names.split_details`).
- **Nothing in a command to type can run by itself.** A stranger may have written a role's name, so put it in with `files.argument`, which quotes it for the shell of this system.
- **Colour only for a person.** Styling is on when the stream a line goes to is a terminal, judged for stdout and stderr separately. It is off when that stream is piped or redirected, or with `TERM=dumb`. On Windows the console must also accept escape codes, which `ui` turns on first. No other module may. A console that refuses gets plain text unless `FORCE_COLOR` is set. Setting [`NO_COLOR`](https://no-color.org/) or `ROLECRAWL_NO_COLOR` to any value, or `--no-color`, turns colour off but keeps bold and dim. Setting [`FORCE_COLOR`](https://force-color.org/) turns styling on when output is not a terminal. When both are set, `NO_COLOR` wins, as in [Python's own rules](https://docs.python.org/3/using/cmdline.html#using-on-controlling-color).
- **A character that a stream cannot show becomes `?`,** and never stops the command (`cli.replace_unshowable`).
- **Say what changed.** When a command writes a file, it says which one, by its short path.
- **Brief on success.** One line per thing done; detail only when something needs fixing.
- **Say what to do next.** Setup and errors name the command to run. `schedule --show` and `Status.md` show how things stand.
- **Say something at once.** Before anything slow (the network, the AI, a long wait), say what's happening. A wait of minutes shows progress, a line at a time and never an animation. clig.dev: "Responsive is more important than fast" ([clig.dev](https://clig.dev/#robustness-guidelines)).

<a id="errors-and-exit-codes"></a>

## Errors and exit codes

Stop a command with `sys.exit("message")`. `cli.py` shows the message on stderr, last on screen where it's read, and exits with code 1. `ui.error` gives it this form, in a terminal and in a file alike:

```text
Error: Your organisation does not allow Claude Code on its Claude subscription.
Ask its admin to turn on Claude Code. Or use an API key instead. Run `rolecrawl init --only ai`, and choose an AI with a key.
Details: ~/.local/state/rolecrawl/logs/ai-error.log
```

1. **What happened, and why.** What was kept or changed goes here too, as in "Nothing was changed."
2. **What to do.** It starts at the first sentence that tells the reader to do something.
3. **`Details:` and a path,** when a file was written that says more. The path stays last, as people look for it there.

Begin the message with a capital, unless a name comes first. `ui.error` changes no letter, as a message can begin with the name of a role. A test looks at each one.

Type neither `Error:` nor the line breaks into a message. The same words go to a note, an alert or a list, where the parts follow each other. An alert leaves the path out, as nobody can open it from a phone.

- **To add what happened,** use `ui.and_said`. It puts the sentence before what to do.
- **To add what to do to an AI's message,** use `ai.with_more`, which keeps the path last.
- **When a fix starts with a verb that no fix had before,** add it to `_VERBS` in `ui.py`. A test says so.

A stop is the only thing with `Error:`. A check in `doctor` and a step of setup have `Failed:`, as each is one line among others. An error in the log of a run has `Warning:` on the screen, and keeps its level in the log file. `Ctrl+C` is no error, so the command says "Stopped."

Every stop is logged, by the name of its cause ([decision 0093](decisions/0093-how-errors-are-said-and-logged.md)). `CAUSES` in `names.py` has the names. A failure of an AI is called by its member of `ai.Fault`, as in `ai-signed-out`, so that needs no entry there.

- **When a stop has a name there, give it:** `sys.exit(names.Reason("…", cause=names.VAULT_AWAY))`. Any other is called `stopped`.
- **Add a name** when `status` has to judge the stop, or a script would act on it. A name never changes, as scripts read it.
- **When the message sends the reader to what is on the screen,** give the log words of its own with `log=`.

A mistake on the command line is answered by `ui.Parser` (every `ui.parser()`) and `cli.py`: the usage, then the error last. When a command or option is close to one that exists, the error ends "Did you mean …?". A word that other tools use, such as `update` or `logs`, gets an answer instead: what to do here, with this computer's paths. `GUESSES` in `cli.py` holds the answers. Such a word is never a second name for a command, as two names for one thing confuse ([clig.dev](https://clig.dev/#subcommands)). It leaves the table once it becomes a command. When there is no answer and nothing is close, an unknown command gets the full list. A command that needs an argument and gets none shows its description and examples too, and where `--help` is.

A crash is a fault in rolecrawl. Its traceback goes to a file, which the message names. The message also links to the bug form, with the version and the command filled in. `--debug` shows the traceback on screen too.

Work that goes on after an error that nothing foresaw, such as a review among others, gives its reason with `bugs.said(e)`. That tells a bug from a full disk or a file that cannot be read, and keeps the traceback of a bug. Log that reason, never the traceback beside it (`log.exception`), as people paste the end of a log. Never put such an error down to the AI, a site or a note without asking it. Whoever reads that repairs the wrong thing.

What a site gave and rolecrawl cannot read is the fault of either, so `sources.Unreadable` says that.

| Code | Means |
|---|---|
| 0 | Done |
| 1 | Stopped with a message. With no message when the program that reads the output closes it early, as `head` does (`ui.writing`) |
| 2 | The command line was wrong, such as an unknown command (as argparse does) |
| 130 | Stopped with Ctrl+C or Ctrl+D, with no traceback (128 plus SIGINT's number, as shells report it) |

A new code goes here and in [Commands](../commands.md#output-and-exit-codes), which is for whoever writes a script.

### The words of a message

Write a message in the [documentation standard's](documentation.md#style) plain English. Someone who reads one may be stuck, so it follows five rules of [ASD-STE100](https://en.wikipedia.org/wiki/Simplified_Technical_English) as well ([decision 0093](decisions/0093-how-errors-are-said-and-logged.md)):

| Rule | Instead of | Write |
|---|---|---|
| At most 25 words in a sentence, or 20 when it says what to do | One sentence with the fault and its repair | Two sentences |
| An instruction has a sentence of its own, and speaks to the reader | "The file is newer than the PDF, so re-render it" | "Save the HTML again" |
| A condition comes before what to do | "Move it if that is wrong" | "If that is wrong, move it" |
| One thing has [one name](documentation.md#names) | "network connection", "timed run" | "internet connection", "scheduled run" |
| Small words stay in | "no browser found" | "no browser was found" |

Four more are our own:

- **No contraction,** so "it is" and "you have" as well as "cannot".
- **No name that only the code has,** such as a field of the AI's answer or the class of an exception. When the system gave no reason, say `names.NO_REASON`.
- **A count of one is singular.** `ui.counted(n, "card")` does that.
- **A stop says what to do,** unless it is plain news, such as that a role is being drafted already.

`tests/test_messages.py` reads the texts in the code, so it holds a new message to what can be counted. `Words` has the length of a sentence, contractions, control characters and names with `_`. `Lines` holds each line of a log to the same on the screen, and to being whole sentences. `Stops` asks each stop for what to do, and for its parts in order. Each says in its docstring what it cannot see. `LET_OFF` and `NO_STEP` there name the exceptions, each with its reason. The [checklist](checklists/terminal-output.md#errors) has what only a person can judge.

Search the code and the tests for the words before you change them, as some are recognised. `status` knows a stop that passes by itself by its words, also in a `Status.md` that an earlier version wrote. `reformat` knows a line of a role's Log the same way.

### Names in a message

A message names a file by the path it really has, from `files.py`, never by a typed `~/.config` path. It differs on Windows, and with `ROLECRAWL_HOME`. A message that says how to install a program takes the words from `systems.hint(program)`. It gives one command where the system is known (`systems.PACKAGES`), and otherwise the ways in `systems.HINTS`.

Name the program with `files.program()`, never by typing `./rolecrawl` into a message. It gives `rolecrawl` for a copy installed with pipx or pip, and `./rolecrawl` in a clone, or `python rolecrawl` in a clone on Windows. In the container it gives `docker compose run --rm rolecrawl`, which is typed on the server. `Messages` in `tests/test_documentation.py` checks that. Text written into a file that outlives the command follows these rules:

| Where | Names the program |
|---|---|
| A note in the vault, such as `Status.md` | With `files.program()`, for the copy that wrote it, which is the one to run. A run started by the timer or a cron line finds it too |
| A comment `init` adds to `config.toml` | With `files.program()`, as you typed it |
| A setting's help, which `config.example.toml` and `config.schema.json` are built from | In words, such as "the schedule command", as a generated file cannot know how you installed it |
| The systemd units and the cron line | Never: they start `python3 -m rolecrawl`, which works for both |

Docstrings, comments and the pages for contributors keep `./rolecrawl`, as they are read in a clone. The pages for users say `rolecrawl` ([Steps that stand on their own](documentation.md#steps-that-stand-on-their-own)).

`-h`, `--help`, `help <command>`, `-V`, `--version` and `version` print to stdout and exit 0, as the [GNU coding standards](https://www.gnu.org/prep/standards/html_node/Command_002dLine-Interfaces.html) ask. A command's help leads with its examples, then its options, then the web addresses of the docs, of [Fixing problems](../troubleshooting.md) and of the issues. `./rolecrawl` alone lists the commands in groups, by when someone needs them, with `demo`, `init` and `run` first and the same three addresses last. A new command joins a group in `GROUPS`, below `COMMANDS` in `cli.py`. A command in no group is not listed, and a test fails.

<a id="options-every-command-takes"></a>

## Options every command takes

`cli.py` takes these from anywhere on the line and passes each on as an environment variable, so a command it starts honours them too:

| Option | Variable |
|---|---|
| `--no-color` | `NO_COLOR` |
| `--no-input` | `ROLECRAWL_NO_INPUT` |
| `-q`, `--quiet` | `ROLECRAWL_QUIET` |
| `-g`, `--debug` | `ROLECRAWL_DEBUG` |

A new option every command needs goes in `GLOBAL_OPTIONS`, not in each parser, and in `EVERY_COMMAND` in `names.py`. Its name and letter follow the steps below.

### Adding an option

1. **Give it a full name,** such as `--quiet`, and never a letter only. clig.dev: "Have full-length versions of all flags", as the full version "is useful in scripts where you want to be verbose and descriptive" ([clig.dev](https://clig.dev/#arguments-and-flags)). Use the standard name where there is one. The command's `add_argument` gives this name alone.
2. **Choose its letter.** Every option has one, except those that start with `--no-`, as their obvious letter, `-n`, is `--dry-run` ([decision 0031](decisions/0031-a-short-form-for-each-option.md)). Take the first of these that is free:

   - the letter a documented standard gives, such as `-n` or `-f` in clig.dev
   - the one a well-known tool uses in the same way
   - the first letter of the name, or its capital where the small one is taken, as with `-D` and `-C`

   A letter means one thing in the whole program, and no command has both a letter and its capital. So a slip between them stops with an error. Leave `-p` (port), `-u` (user) and `-v` (verbose or version) free, as they mean that in other tools. Two letters are chosen another way. `-x` is `--off`, as `-o` was taken and `-O` is too like it. `-g` is `--debug`, as `-d` is `--draft` and `-D` is `--discover`.
3. **Enter it in `names.py`:**

   | Table | What goes there |
   |---|---|
   | `SHORT` | Its letter. `ui.Parser` adds it to the command, so `--help` shows both |
   | `WITH_VALUE` | The option, when it has a letter and takes a value. Joined letters, such as `-nl5`, are read with it |
   | `NO_SHORT` | A `--no-…` option, with the reason it has no letter |
   | `NAMES` or `COMMAND_LINE_ONLY` | A row in `NAMES` when the board does the same thing, or else the option under its command |

4. **Document it** in [Commands](../commands.md), by its full name. Examples, scripts and cron lines use full names too. Then run `python3 scripts/build_reference.py`, which writes the letter into [Short options](../commands.md#short-options).
5. **Run the tests.** `LongAndShortOptions` in `tests/test_documentation.py` fails when a name, a letter or a table entry is missing, or when a letter has two meanings. `CommandsInReference` fails when Reference leaves the option out.

`ui.Parser` refuses a full name typed with one hyphen, and suggests the right one. Without that, `-company=Acme` would be `-c` with a value of "ompany=Acme". Code that looks for an option in text someone typed elsewhere, as `schedule` does with your crontab, reads letters with `names.split_letters`. A command asks its parser, never `sys.argv`.

### What an option may do

- **`--output FILE` writes a result to a file,** as clig.dev names it: "Output file." ([clig.dev](https://clig.dev/#arguments-and-flags)). With `-`, it goes to stdout.
- **A command that reads stdin should say so** when stdin is a terminal, as `run --from -` does. Otherwise it looks stuck.
- **A role's name is the one thing given without an option,** on the commands that act on a role. `add` takes links the same way.
- **An option takes a value or it does not.** None has a value you may leave out.
- **No option takes a password, a key or a token,** as a command line is kept in the shell's history and shown to other users. Only the question on which AI to use asks for a key, through `ui.ask_hidden`. What is typed never shows, and goes into the key file alone. A terminal that cannot hide it is not asked.
- **The default suits most people.**
- **Commands have one level.** A second would need its words to match across every command.
- **An option never changes its meaning.** A new meaning is a new option.

An option that shows what would change is called `--dry-run`. It shows that on stdout, and changes nothing. `add`, `discover` and `tracker` have one. `migrate` previews unless given `--apply`, and takes `--dry-run` too. It rewrites notes, so a preview first is the safe default, and `--apply` keeps its name. `schedule --show` says what is set up. The `preview` command is something else: it shows how your documents look, and has no change to hold back.

Something that is hard to undo is confirmed first, with a flag that confirms it for a script: `init --force`.

<a id="deprecating-a-command-or-option"></a>

## Deprecating a command or option

A command or option a user may have typed into a script is an interface. Renaming one follows clig.dev's [Future-proofing](https://clig.dev/#future-proofing): "Keep changes additive where you can" and "Warn before you make a non-additive change". Here that means:

1. **Add the new name in a minor release,** doing exactly what the old one did. The old name keeps working as an alias.
2. **Warn on each use of the old name,** as clig.dev asks: "when they pass the flag you're looking to deprecate, tell them it's going to change soon", and "tell them how to do it". The `feat` commit that adds the new name says so, and release-please puts it in the changelog. The warning is one line on stderr, through `ui.warn`, which writes every message there. It says what to type instead and the release that removes it, always in the form "… is deprecated, and is removed in …. Use … instead." (`cli.deprecation`). Nothing on stdout changes, so a script reading the result sees no difference. Logs and journals get the line too, as stderr is where a script's warnings are read.
3. **Stop warning once they use the new name.** The new name prints no warning, as clig.dev asks.
4. **Hide the old name, but document it.** It is left off the list `./rolecrawl` shows. Its `--help` gives the same line under its usage line, and prints no warning on stderr as well. [Commands](../commands.md#deprecated-commands) lists it once, under Deprecated commands, with what replaces it and when it goes.
5. **Remove it in the next major release,** as [Releases and CI](releases-and-ci.md#versions) asks for a change of name. Typing the old name then gets the error for an unknown command, which suggests the new name. A command's name must match exactly: a shortened one is never accepted.

For a command, add it to `DEPRECATED` in `cli.py`, with what to type instead and the release that removes it. `cli.py` prints the warning, and `cli.deprecation(name)` gives the line for its `--help`. A test holds each entry to its row in Commands. To remove one, move it from `DEPRECATED` to `REMOVED`, with what to type instead, and say so in Reference. For example, `claims` became `check --claims` in 5.0.0.

<a id="questions"></a>

## Questions

Setup asks each question in two ways: on [a page](#a-page-of-setup), or as a plain line. This part is about the plain line, which every command can use.

Ask with `asking.ask`, which asks again for an answer it cannot read, and with `ui.confirm` for yes or no. A question looks like this:

```text

Such as: Full right to work in the country, no sponsorship needed. Leave your nationality out.
? What's your right to work, as your CV should state it? (optional)
```

- **The question is short and plain**, ending in a question mark: "Which town or area do you live in?", not "Where you live, as a town or area".
- **Examples and rules go in the hint**, the dim line above it, after a blank line so it reads as part of this question: `hint="Such as gambling or defence."`. A list's hint ends "Separate several with commas."
- **The default is in brackets**, and Enter takes it. With no default, a question that can be skipped says `(optional)`. One that cannot says nothing, and Enter is answered with "This one needs an answer."
- **A default has a reason, and the hint says what it is:** "The guess comes from your CV." With no reason, there is no default.
- **`back` returns to the question before**, with its answer as the default. At the first question it says so.
- **A page to check comes before anything is written.** Each answer has a numbered line, and typing the number asks it again. Enter accepts the page.
- **Yes or no shows `[Y/n]` or `[y/N]`**, the capital being what Enter answers, and the question names its subject: "Move your data now?", not "Move it now?".
- **Never require a prompt.** Without a terminal, or with `--no-input`, `ui.ask` and `ui.confirm` stop rather than wait. `./rolecrawl init` with `--no-input` takes every default, as `--defaults` does; without a terminal and without either, it stops and says to use `--defaults`.
- **The question goes to the terminal.** At a terminal it is written to stdout, where Python's line editing works. When stdout is a file or a pipe it is written to stderr, so it never lands in the result. The hint is always on stderr.
- **Only `init` asks.** Every other command takes what it needs from its options and the settings.
- **Colour in a question is marked for line editing** only when Python has `readline`, which Windows does not. The marks would show as stray characters there (`ui.paint`).
- **Ctrl+C always works**, at any question.

<a id="a-page-of-setup"></a>

### A page of setup

A page is one question that is drawn again in its place at each key ([decision 0090](decisions/0090-setup-in-pages.md)). `pages.py` has the kinds, and `wizard.py` has the page of each question:

| Kind | Takes |
|---|---|
| `Line` | One typed answer. A secret one shows a star for each letter |
| `FindLine` | A `Line` with a row under it that looks for the answer, and a `Pick` of what it finds |
| `Pick` | One of a list, which can end in a box for a folder that is not listed |
| `Tick` | Check boxes, which can end in a box. What is typed there becomes a check box |

All of them type into the same `Box`, in `typing_box.py`. It holds the text, and what Tab completes: words from a list, or paths.

- **Every question on a page can also be asked with `asking.ask`.** A screen reader gets that one, so a page is never the only way to answer. `screen.usable()` says whether pages can be used. They cannot on Windows, with `ACCESSIBLE` or `TERM=dumb`, or where the terminal cannot show their signs. `--plain` turns them off as well. `BothWays` in `tests/test_wizard.py` gives the same answers both ways, and compares the settings.
- **Its words follow Microsoft's guidance** on [wizards](https://learn.microsoft.com/en-us/windows/win32/uxguide/win-wizards) and [interface text](https://learn.microsoft.com/en-us/windows/win32/uxguide/text-ui). The label is one question, or one instruction such as "Add the towns to search". A hint stays only where nobody could answer without it. An option has a note only when its name says too little. `faults` in `tests/test_wizard.py` checks what a script can.
- **A page has a `read`, as `asking.ask` does.** It returns the answer as the settings hold it, or raises `ValueError` with what to do instead. A `Tick` gives it the list of what is ticked, and the other two give it text.
- **`named` of a `Tick` checks each answer that is typed there.** It raises `DoubtError` for what may be a slip, and the same answer given again is then taken.
- **The foot names the keys that do something now,** apart from the arrows on a list.
- **Colours come from `Look.paint` in `colours.py`,** by name. Each is one of the terminal's own 16, with two exceptions. One that is too faint for the theme's background is made darker or lighter, to the contrast WCAG 2.2 asks for. Grey is worked out when the theme's own cannot be read well. A terminal that has only its own 16 colours gets neither, and one that does not say what they look like gets no grey.
- **The terminal is always put back as it was,** after an error, a kill or a closed window as well. Only `Screen` in `screen.py` changes it, inside its `with`.
- **Pasted text presses no key.** A line break in it ends an answer in a `Tick`, and is a space elsewhere. So a pasted list cannot answer the questions after it. A line that is refused is left out and named. A list of more than 200 pieces is refused whole, as it is the wrong clipboard.
- **A page never keeps anyone waiting.** What `named` does is done again at every comma, so it looks up only the names that are new. The tests paste long lists, and allow 5 seconds. GitHub's computers can take ten times as long as yours.
- **xterm older than version 354 can lose a line above the page** when its window is made narrower. It cuts its lines off instead of folding them, and does not say its name.
- **A first setup opens with a heron that moves** ([decision 0091](decisions/0091-a-heron-at-the-start-of-setup.md)). The next part has its rules.
- **Test a page with `Window` in `tests/window.py`.** It keeps the window as a real terminal would, and fails when a line is left behind or is too wide. `RandomKeys` in `tests/test_pages.py` presses keys at random. After a change to how a page is drawn, try more of them with `ROLECRAWL_SEEDS=0-200 python3 -m unittest tests.test_pages.RandomKeys`.

<a id="the-heron-above-the-first-question"></a>

### The heron above the first question

It strikes at a fish, swallows it, and then stands as the mark does. `heron.py` turns its frames into lines, and `Screen.play` draws them while the first page waits for a key.

- **Nobody waits for it.** The question is there from the start. The first key or paste shows the last picture at once, and still counts.
- **A new size of the window stops it where it is.** tmux can then move a row out of a window that still had room for it. So nothing above the question is drawn again.
- **It takes less than 3 seconds, once.** [Microsoft](https://learn.microsoft.com/en-us/windows/win32/uxguide/vis-animations) asks for a way to skip a longer one. A test adds up the frames.
- **It is for a first setup with no answer yet,** in a window of at least 64 columns and 29 rows (`wizard.ROOM`). A lower one has no room for the first question under it.
- **Whoever is asked line by line never gets it.** That is also what a screen reader gets.
- **A terminal that draws `▀` two columns wide gets none.** Some people who read Chinese, Japanese or Korean set theirs so. `Screen.columns_of` asks the terminal.
- **Its colours follow the rule for a page,** with one more: a shade halfway between the text and the background (`SHADE` in `colours.py`). It is too faint for words. Where it cannot be worked out, the terminal's own grey takes its place. With `NO_COLOR` everything has the colour of the text.
- **Nothing else in the terminal moves.** Another picture there needs a decision of its own.

Its frames are in `src/rolecrawl/data/heron.txt`. To change how it looks or moves, change a pose in `scripts/draw_heron.py`, then draw them again:

```sh
python3 scripts/draw_heron.py
```

Then look at it in a terminal with a dark theme and in one with a light theme. A test fails while the file is not what the script draws.

<a id="running-setup-again"></a>

## Running setup again

A second `./rolecrawl init` keeps what is set, as `npm init` (it is "strictly additive", [npm](https://docs.npmjs.com/cli/v11/commands/npm-init/)) and [`aws configure`](https://docs.aws.amazon.com/cli/latest/reference/configure/) (Enter keeps the current value) do:

1. **Missing:** it asks only for what the file lacks and nothing can stand in for, such as the contract types.
2. **The answers:** those of the first setup, as a list. On a page, you choose the one to change, and the first row saves or leaves all as it is. In plain lines, Enter accepts them, and a number changes its line.
3. **Saved:** only when something changed. The file is backed up, then updated in place. An answer fills in its setting's line, commented out or not, however many lines the value takes. A setting the file has no line for goes into its own group, with the comment a new file gives it (`settings.place`). Nothing is ever added twice or tacked on at the end.

With `--defaults` it lists what is set in place of the page, and fills in what is missing with its default.

A setting that follows from an answer, such as `search_terms` from the job titles, follows a changed answer too. Once you have written it yourself, it never does (`questions.followed`).

<a id="which-question-asks-for-a-setting"></a>

### Which question asks for a setting

A setting that only the user can answer goes in one of these places, and a test looks for it:

| Place | For |
|---|---|
| The eight steps, `questions.EIGHT`, with a page for each question in `wizard.QUESTIONS` | What no advert can be found or rated without. Adding one needs a design note |
| `--only jobs`, in `parts.PARTS` | What drops an advert, which is easier to say after seeing a list |
| `--only skills`, in `parts.PARTS` | How to weigh the evidence, which is easier to say after seeing ratings |
| `questions.BY_HAND` | What has a good default, or waits until a letter is drafted. [Settings](../configuration.md) describes it |

### What setup says of the AI

Setup says only what it has tested. It asks the AI one short question (`llm.first_question`), and `choose_ai.answer` has the four things that it can say of the result. Every fault is in one of them, and a test holds each. A new fault counts as a refusal unless you put it elsewhere.

When Claude Code is the only AI that is ready, it is tested before the first question. So the number of steps is right from the start. If it works, setup does not ask which AI to use. If it does not, that question comes in its usual place, with the reason, and the first search waits.

A first setup that goes on after a stop tests the AI that was picked, whichever others are ready (`questions.ai_to_try`). The file of the stopped setup does not hold that an AI refused, and it may work by then. If it still refuses, the question is asked again.

<a id="checking-a-change"></a>

## Checking a change

Tests use `TerminalOutput.Tty`, a `StringIO` that says it's a terminal, to check styling. A command's test captures both streams and checks its result is on stdout and nothing else is. The helpers are tested in `Streams` in `tests/test_ui.py`, and each command in its own tests. To see a change for real without touching your own settings, run it with `scripts/sandboxed.sh`.

<a id="where-rolecrawl-departs-from-cligdev"></a>

## Where rolecrawl departs from clig.dev

The exceptions, with the reason for each:

| clig.dev asks for | rolecrawl | Why |
|---|---|---|
| Man pages | None | A tool that makes them is a dependency, and a copy kept by hand drifts. `--help` and the docs say the same |
| `--plain`, when output for people is hard for a program to read | None. The table of `run --no-review` cuts long names to fit | It would be a new option, so it needs a `feat` of its own. The `--plain` of `init` is about how it asks |
| `--json` on every command | `status` alone has it, as a monitor or an assistant reads how things stand. `export` writes CSV | No script is known to need it elsewhere |
| A pager for a lot of text | None | No command prints more than a screen or two for a person to read. A longer result, such as `export`, is meant for a file or a pipe |
| A dry run before a bulk change | None on `restore`, `draft`, `research` and `schedule` | Each is a small thing you asked for by name. clig.dev calls such a change mild: "You might want to prompt for confirmation, you might not" ([clig.dev](https://clig.dev/#arguments-and-flags)) |
| A dry run that changes nothing and prints the result | `run --dry-run` reviews for real, so it uses your plan or your budget. It writes no notes and remembers no adverts, and reports on stderr | `run --no-review` is the preview on stdout |
| A question before something is replaced | `tracker` replaces its base file and its styles without asking | You asked for exactly that, and it has `--dry-run` |
| Consent before another program's settings change | `tracker` adds the types of its properties to Obsidian's `types.json` without asking | The same. Every other entry stays |
| One-letter options only for the common ones | Every option has one, except the `--no-…` ones | There is one rule to remember. One table holds the letters, so none is used twice |
| Standard names for options | `migrate --apply` and `init --defaults` keep their own | A new name would break the scripts that use them |
| No shortened names | An option may be cut short while it is clear, such as `--no-rev`. A command may not | clig.dev's rule is about commands. Python accepts the short options, and refusing them would break whoever types them |
| `DEBUG` | `ROLECRAWL_DEBUG` | Other tools read `DEBUG` in their own ways. clig.dev also says "Avoid commandeering widely used names" ([clig.dev](https://clig.dev/#environment-variables)) |
| No secrets in environment variables | The key or token of your AI, such as `OPENAI_API_KEY`, is read from there, or from [the key file](../files.md#the-key-file) | Anthropic's own library and Claude Code read them there, and a container is set up that way |
| A single binary | A Python package and a container image | It needs Python anyway |

Two of its other points have no test. No command depends on a server this project runs, so an old version keeps working. Output for people may change in any release, as long as it stays on its stream.
