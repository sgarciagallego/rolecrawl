<!-- Diátaxis: explanation -->
# 0094. A word in place of each mark

## Status

Accepted, 2026-12-31

## Context

[0093](0093-how-errors-are-said-and-logged.md) gave a stop the word `Error:`. Every other status kept a mark: ✓, ✗, ! or a dash. So a reader has two systems to learn, and `!` says nothing by itself. Lists have bullets, which are one more mark. Side notes are set in by two spaces, and so is the rest of a long line, which makes one sentence look like two things. What was done and its detail have only two spaces between them. Text is wrapped at 88 columns in a wider window. The lines of a run are not wrapped at all, so a terminal cuts a path in half.

Established tools do both:

| Way | Tools |
|---|---|
| A word and a colon | [Click](https://github.com/pallets/click/blob/main/src/click/exceptions.py) has `Error:`. [Poetry](https://github.com/python-poetry/poetry/blob/main/src/poetry/console/commands/check.py) has `Error:` and `Warning:`. [pip](https://github.com/pypa/pip/blob/main/src/pip/_internal/utils/logging.py) has both in capitals |
| A word for each check | [npm's doctor](https://github.com/npm/cli/blob/latest/lib/commands/doctor.js) has `Ok` and `Not ok`, [pre-commit](https://github.com/pre-commit/pre-commit/blob/main/pre_commit/commands/run.py) `Passed` and `Failed` |
| A mark | [gh](https://github.com/cli/cli/blob/trunk/pkg/iostreams/color.go) has ✓, ! and X. [Flutter's doctor](https://github.com/flutter/flutter/blob/master/packages/flutter_tools/lib/src/doctor_validator.dart) has ✓ and ✗ |

- For words: Nielsen Norman Group finds that [icons need a text label](https://www.nngroup.com/articles/icon-usability/), as few are understood by everybody. GitHub found that cues which are not letters or numbers can be [hard to interpret as speech](https://github.blog/engineering/user-experience/building-a-more-accessible-github-cli/).
- For marks: they are short, and [clig.dev](https://clig.dev/#output) allows them "where it makes things clearer". It also asks for no "log level labels (`ERR`, `WARN`, etc.)" by default. We read that as said of a log on a screen, where every line has one.

## Decision

**We will begin a line that has a status with a word, in bold and in colour,** and take the marks away:

| Label | Colour | When |
|---|---|---|
| `Error:` | Red | The command stopped |
| `Failed:` | Red | A check did not pass, or one part of the work failed and the rest goes on |
| `Warning:` | Yellow | It is worth a look, and the work goes on |
| `Ok:` | Green | A check passed, in a list where another could fail |
| `Note:` | Cyan | It is good to know, and nothing has to be done |
| `Details:` | Bright blue | The path of the file that says more |

Only the label has a colour. uv's [style guide](https://github.com/astral-sh/uv/blob/main/STYLE.md) has the same red, yellow, green and cyan. Bright blue is what [Ruff](https://github.com/astral-sh/ruff/blob/main/crates/ruff_db/src/diagnostic/stylesheet.rs) gives to `info`, and it keeps `Details:` apart from `Note:`.

**We will give no label to what a command did.** It is a sentence, such as "Wrote ~/Notes/Tracker.base: the board and the other views." That holds when the command did several things too. A line of progress has none either. clig.dev: "Don't overuse it".

**We will start every line on the screen at the left edge.** That goes for what is left of a line that was wrapped, for an item of a list and for a command to type. A line break in a job title could then start a line that reads `Error:`, so the screen quotes such a line with `>`. A log keeps the lines after an entry's first set in, so that none can pass for an entry (0093).

**We will print a list without bullets,** each item on a line of its own. Once one of several is wrapped, a blank line stands before each, so that you see where the one before it ends.

**We will never keep two parts of a line apart by spaces alone.** A colon or a full stop does that. A real table keeps its columns, such as your settings in `init` and the adverts of `run --no-review`.

**We will say a result in a sentence at a terminal,** where a script gets a bare path or columns with tabs. The script's line stays the same. [gh](https://github.com/cli/go-gh/blob/trunk/pkg/tableprinter/table.go) also prints one form for a person and one for a script.

**We will leave `--help` as Python's [argparse](https://docs.python.org/3/library/argparse.html) lays it out,** with its options set in, and the list of commands in the same way. Other Python programs show their help so, and people know where to look in it.

**We will wrap to the width of the window,** between words, and never inside a path, a link or a command. That holds for the lines of a run too. Where there is no window, the limit stays 88 columns.

**We will say what a run does in plain sentences on the screen,** with a capital first letter and what matters most near the end. Its log keeps the fuller lines, as they are there to find a fault with.

We rejected:

- **`Success:`.** clig.dev asks for output on success to be brief, and the sentence says it already.
- **`Ok:` for each file that a command wrote.** Nothing there could pass or fail, so the word would say nothing.
- **Labels in capitals or in lower case.** Capitals read as shouting, and our messages are sentences.
- **Labels in a column of their own.** It needs space between the label and the text, which a screen reader or a narrow window gains nothing from.

The pages of the first setup are drawn on a screen of their own ([0090](0090-setup-in-pages.md)), and keep how they look. This was checked against the [terminal output](../checklists/terminal-output.md), [code](../checklists/code.md), [documentation](../checklists/documentation.md) and [contributing](../checklists/contributing.md) checklists.

## Consequences

- There is one system to learn, and it reads the same in a file, without colour and aloud.
- A list of checks is a little harder to scan, as its texts no longer line up.
- A list with long items is taller, as blank lines part them.
- A line in a very wide window can be long.
- The lines that a run prints as it works keep their earlier words and columns until [issue 645](https://github.com/sgarciagallego/rolecrawl/issues/645) is done.
- Nobody has to do anything, and no exit code, stream, option or field of `status --json` changes. A script that looks for ✓, ✗, `!` or a bullet will notice. By [our rules](../checklists/settings.md#a-breaking-change) that is no breaking change, as 0093 promises no words.
- [Terminal output](../terminal-output.md) and [Commands](../../commands.md) have to say it.
