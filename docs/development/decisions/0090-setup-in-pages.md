<!-- Diátaxis: explanation -->
# 0090. Setup in pages

## Status

Accepted, 2026-12-28. [0093](0093-how-errors-are-said-and-logged.md) changes when step 7 is asked: also when Claude Code is the only AI ready and does not work.

It changes these parts of earlier decisions:

- [0050](0050-setup-in-six-questions.md): the number of questions, the page to check in a first setup, and the folder of `Evidence.md`.
- [0003](0003-the-command-line-follows-clig-dev.md): `init` gains the `--plain` that it left for a change of its own.

## Context

`./rolecrawl init` asks one line at a time. To pick from a list, you type numbers, as in `1, 4`. To go back, you type the word `back`. A path or a job title is typed whole, with nothing to complete it. The 13 questions that a first setup can ask come with 26 hints, 428 words in all.

Some answers also cannot be given, or mean something else than they say:

- **Part-time alone.** `employment_types` holds the kind of contract and the hours in one list, and has no word for full-time. Setup refuses `part-time` by itself. With `employment = "part-time only"` beside it, the AI reads "permanent, full-time or part-time; part-time only".
- **How far you would travel.** `commutable` matches the names you typed and no others, so someone in Leeds has to think of Bradford, Wakefield and every other town around it.

Established setup tools show one page for each question, and keep the finished ones above it. [Astro's](https://github.com/withastro/astro/tree/main/packages/create-astro), [Clack](https://github.com/bombshell-dev/clack), which Vite's setup uses, and [Inquirer](https://github.com/SBoudrias/Inquirer.js) all move through a list with the arrow keys and tick with Space. Clack completes a path with Tab.

Microsoft has the fullest guidance for the words of a wizard. It says to "prune your wizard text ruthlessly" ([wizards](https://learn.microsoft.com/en-us/windows/win32/uxguide/win-wizards)), and to put each main instruction "in the form of an imperative direction or specific question" ([UI text](https://learn.microsoft.com/en-us/windows/win32/uxguide/text-ui)).

A page that is drawn again does not suit everyone. A screen reader can read the whole of it again at each key. GitHub's command line tool therefore has a second way to ask, without redrawing ([GitHub](https://github.blog/engineering/user-experience/building-a-more-accessible-github-cli/)). Our own [checklist](../checklists/terminal-output.md) rules out redrawing altogether.

## Decision

**We will ask each question on a page of its own, in the terminal.** The arrow keys move, Space ticks, Tab completes, Enter goes on and Esc goes back. A finished question stays above with a tick and its answer. The foot of the page names the step, and what the keys do there.

**The same questions can be asked line by line, as they are today.** That is the plain mode. `init --plain` turns it on, and so does `ACCESSIBLE` with any value but `0`, `false` or `no`, or `TERM=dumb`. Windows gets it too, until someone has tried the pages there, and so does a terminal that cannot show their signs. Every answer that a page takes can be given in it, and no page is ever the only way. The checklist will allow a page that redraws only where a plain mode does the same.

**A first setup asks these, in eight steps:**

| Step | Question | Asked |
|---|---|---|
| 1 | Where is your CV? | Always |
| 2 | What country do you live in? | Always. It starts at the country of the computer's time zone |
| 3 | Which job titles do you want? | Always. Those on the CV are listed |
| 4 | How do you want to work? | Always |
| | Add the towns to search | For hybrid or on-site work. The town on the CV is ticked |
| | How far would you commute? | After the towns. It names towns that each distance adds |
| | At most, how many office days a week? | For hybrid work without on-site |
| 5 | What contract types would you accept? | Always |
| 6 | Do you want full-time or part-time work? | Always |
| 7 | Which AI should read your CV and rate jobs? | Unless Claude Code is the only one ready |
| | Paste your key | For an AI that needs one |
| 8 | Where should rolecrawl save your jobs and documents? | Always |

Your name is asked when neither the CV nor your account has it. A hint stays only where nobody could answer without it, which leaves one: where to get a key. A test will hold the wording to what a script can check of Microsoft's guidance, such as a question that asks two things.

**A first setup has no page to check.** Every answer is still on the screen, and Esc returns to any of them. Nothing is written before the last page, where Enter says "Search for jobs". It then looks for jobs at once. When you are set up already, `init` shows your answers as a list, and you choose the one to change.

**Two settings are new:**

- **`hours`** is `"full-time"`, `"part-time"` or `"either"`. Without it, `employment_types` says what it says today, `"part-time"` in it included. With `"part-time"`, the filter drops an advert whose job board calls it full-time and nothing else. The AI is told the hours in one phrase.
- **`commute_distance`** is a distance such as `"10 miles"` or `"20 km"`. Every town that near one in `commutable` counts as in reach. Without it, only the names in `commutable` do, as today. It is a straight line, not the time a journey takes.

**The towns ship with rolecrawl.** They are the 56,000 places of 1,000 people or more in the 16 countries it knows. They come from [GeoNames](https://www.geonames.org/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), with the other names of each, so Köln is found as Cologne. That adds about 700 KB to the download. Nothing about where you live is sent anywhere. A country that you added yourself has no such list, so its towns are typed and no distance is asked.

**`Evidence.md` and the master CV go in the tracker's folder, in a new setup.** You then find everything in one place, and can correct your evidence in Obsidian. A setup that exists keeps its files where they are. The folder may be synced to other devices, where your CV and letters go already.

**Your field follows from the job titles.** It is software engineering when a title says so, as today, and otherwise the titles themselves, until you write your own.

**Each colour is one of the terminal's own 16,** so your theme decides, and you can change it. There are two exceptions, both for contrast. One of these colours that has less than the [4.5 to 1](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) of WCAG 2.2 is made darker or lighter until it has that much. Grey is worked out from the theme's text and background where the theme's own is too faint. Neither is done on a terminal that has only its own 16. A terminal that does not say its colours gets no grey at all.

**It will be built in four pull requests,** so that each can be reviewed by itself. They are the pages with their tests, `hours`, the towns with `commute_distance`, and the new setup on top of them. Until the last one, `init` asks as it does today.

We rejected:

- **A library for prompts.** rolecrawl uses the standard library only, and the pages need no more than that.
- **Replacing the line-by-line questions.** They work with a screen reader today, and their tests guard what setup writes.
- **One list for contract and hours,** as some job sites have. It cannot say "part-time only".
- **The brand's orange for the labels.** Nobody could change it, and our checklist asks for the terminal's own colours.
- **A form in the browser,** for the reasons in 0050.

This was checked against the [code](../checklists/code.md), [settings](../checklists/settings.md), [terminal output](../checklists/terminal-output.md), [personal data](../checklists/personal-data.md), [prompts](../checklists/prompts.md), [vault writes](../checklists/vault-writes.md) and [documentation](../checklists/documentation.md) checklists.

## Consequences

- A first setup needs far less typing and reading: 12 questions in 78 words.
- It is not a breaking change. Nobody who is set up has to do anything, and `--defaults`, `--from`, `--only`, `--force` and `--no-input` stay as they are.
- There are two ways to ask each question, so a new question has to work in both. The tests run every question both ways.
- A page is harder to test than a line. So the tests press keys at random, cut the program off, shrink the window and give it broken files, before setup uses the pages.
- `hours` and `commute_distance` change what the AI is told, so those two pull requests need a golden run.
- Town names repeat, and a distance brings in towns that nobody chose. Both can keep an advert that is too far away, which is a smaller fault than losing one within reach.
- A wide search with few contract types can still find little. The end of the first search has to say which answer to widen.
- No one has tested the wording with people who are new to rolecrawl, a screen reader has not been tried, and neither has a Mac. Each comes before the release of the new setup.
- [Terminal output and prompts](../terminal-output.md) gains the rules for a page, and its checklist the exception for redrawing. [Settings](../../configuration.md), the README's quick start, [What it looks for](../../what-it-looks-for.md) and the [threat model](../threat-model.md) change with the parts they describe.
