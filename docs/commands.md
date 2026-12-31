<!-- Diátaxis: reference -->
[Guides](README.md) › [Look it up](README.md#look-it-up) · Go to the part you need

# Commands

Type `rolecrawl <command>` in a terminal, in any folder. [In a clone](install.md#from-a-clone), it is `./rolecrawl <command>`, and on Windows `python rolecrawl <command>`.

`rolecrawl` alone lists the commands, and `rolecrawl <command> --help` shows examples of one. Type one wrong, or by another tool's name, such as `update` or `logs`, and rolecrawl names the one you want. `rolecrawl --version` says which version you have.

| For | Go to |
|---|---|
| A command | [To start with](#commands-to-start-with) · [For every day](#commands-for-every-day) · [For when you need them](#commands-for-when-you-need-them) · [That start by themselves](#commands-that-start-by-themselves) |
| What to type | [Options for every command](#options-for-every-command) · [Short options](#short-options) · [Names](#names) |
| What comes back | [Output and exit codes](#output-and-exit-codes) · [In a script](#in-a-script) · [The status as JSON](#the-status-as-json) · [Causes](#causes) |
| What else counts | [Environment variables](#environment-variables) · [Deprecated commands](#deprecated-commands) |

<a id="commands-to-start-with"></a>

## Commands to start with

| Command | What it does |
|---|---|
| `rolecrawl demo` | Shows what rolecrawl does, with a made-up person and eight made-up adverts |
| `rolecrawl demo --folder <folder>` | The same, in a new folder that you name |
| `rolecrawl init` | Sets rolecrawl up. Later, checks your setup and moves what an older version saved |
| `rolecrawl init --only jobs` | Asks what drops an advert: the lowest pay, words in a title, kinds of role. Also which companies to check |
| `rolecrawl init --only skills` | Asks for your strengths, the skills you lack, the tools you could pick up, and what is outside your field |
| `rolecrawl init --only ai` | Asks which AI does the work, and [tests it](#what-setup-says-of-your-ai) |
| `rolecrawl init --from <your CV>` | Starts `Evidence.md` from your CV, word for word |
| `rolecrawl init --plain` | Asks in plain lines, one after the other, which suits a screen reader |
| `rolecrawl init --defaults` | Sets up without a question, for a machine with no terminal |
| `rolecrawl init --defaults --force` | The same, and changes notes from an older version without asking |
| `rolecrawl run` | Finds new adverts now, reviews them and adds the good ones to your board |
| `rolecrawl run --discover` | Looks for new companies afterwards, even when that is not due |
| `rolecrawl run --no-discover` | Does not look for new companies. A run takes one of these two |
| `rolecrawl run --no-review` | Lists the adverts that your AI assistant would review, and stops there |
| `rolecrawl run --dry-run --limit 5` | Has the AI rate five adverts, which can cost money, and adds none to the board |
| `rolecrawl run --from <file>` | Uses the adverts that an earlier run saved. `--from -` reads them from stdin |
| `rolecrawl schedule` | Runs rolecrawl at your `run_days` and `run_times`, and keeps the watcher going |
| `rolecrawl schedule --show` | Says when it runs, and whether anything watches the board |
| `rolecrawl schedule --off` | Stops both |

<a id="more-on-demo"></a>

### demo in detail

It needs no setup and no AI, downloads nothing, and reads none of your files. [Try rolecrawl on made-up adverts](tutorial.md) goes through it with you.

What it makes goes into a new folder, `~/rolecrawl-demo`, or `/documents/rolecrawl-demo` in a container. It stops if that is there already.

<a id="more-on-init"></a>

### init in detail

The first setup asks [these questions](install.md#what-setup-asks), one to a page, and then looks for jobs. It needs your CV.

Your settings are written after the last answer. If setup ends early, the next `rolecrawl init` goes on where it was. An API key goes into [the key file](files.md#the-key-file) as soon as the AI accepts it.

Once you are set up, it lists your answers. Choose the one to change, and then "Save the changes".

With `--only jobs` and `--only skills`, Enter keeps an answer as it is. The first names the words it sees most in titles, and the second the gaps that ruled out most adverts.

A key that you type for `--only ai` is hidden, and saved in [the key file](files.md#the-key-file) alone. Without one, the AI from before goes on doing the work, if it still answers.

<a id="what-setup-says-of-your-ai"></a>

### What setup says of your AI

Setup asks your AI one short question, which holds nothing of yours. It asks again when it goes on after a stop. It then says one of these:

| It says | What it means |
|---|---|
| "… works" | The AI answered, so it can rate jobs |
| "… refused" | The AI does not accept your account or the request. The message says why, and what to do |
| "… could not be reached" | No answer came. Check your connection, or try again later |
| "… was not tested" | Nothing could be asked, or the error is one that rolecrawl does not know |

If the AI does not work, you can choose it all the same. Setup then saves your answers, and does not search. Its last page starts with the command that tests the AI again, `rolecrawl init --only ai`.

With no key for the AI you choose there, setup tests the one from before. If that does not work either, your choice is saved, and no job is rated until the AI has its key.

<a id="more-on-init---plain"></a>

### init --plain in detail

Each question is a line of its own. Nothing on the screen is drawn again, and the heron at the start is left out.

Enter takes the answer in brackets, and `back` goes to the question before. For several from a list, type their numbers, as in `1, 4`.

At the question on your CV, type `find` and then the number of a file, as [Finding your CV](#finding-your-cv) says.

Then you see every answer, where typing a line's number changes it. Your settings are written once you accept them, and it asks before it searches.

Setup asks this way without the option too: on Windows, with the variable [`ACCESSIBLE`](#what-a-command-prints-and-asks), and in a terminal that cannot show the pages.

<a id="finding-your-cv"></a>

### Finding your CV

Setup looks for your CV only when you choose **Find it for me**, under the box, or type `find` in the plain mode.

- It looks in Documents, Downloads and Desktop, and the folders directly in them. In the container, it looks in `profile`.
- It reads names and dates, and opens no file until you pick it.
- It lists at most 10 files. Those named like a CV, or with your name, come first, and the newest first.
- On a Mac, the system may first ask whether your terminal may read each folder.

<a id="more-on-init---from"></a>

### init --from in detail

It reads a Word (`.docx`), OpenDocument (`.odt`), PDF, HTML or text file, without the AI. Word reads best. A PDF needs `pdftotext`, and one in two columns can come out in an odd order.

It also reads `.doc` and `.rtf` files, where [LibreOffice](https://www.libreoffice.org/) is installed to convert them. A Flatpak or Snap install is not used. LibreOffice opens a copy, has one minute, and gets no AI keys.

It leaves out what looks like your email address, phone number and street, so read the file before a run. An `Evidence.md` that you have filled in stays as it is, and the text goes to `Evidence from your CV.md` beside it. Once you are set up, `--from` does only this.

In a container, put the file in `profile/` first, and give its name alone.

<a id="more-on-init---defaults"></a>

### init --defaults in detail

Every setting that you have not set takes its default, nothing is scheduled, and the AI is not tested. In a first setup, the name is a made-up one, `Alex Example`, which it reminds you to change. Notes from an older version wait until you confirm, or add `--force`.

It never gives [older roles the same headings](older-roles.md), also with `--force`, as that takes calls to the AI.

Without `search_terms` in `config.toml`, it searches for your job titles. If you take hybrid or on-site work and have no `commutable`, it uses the town in `home`. When it has neither, it stops and says what to add.

<a id="more-on-run"></a>

### run in detail

Only a full run looks for new companies, once your board is up to date. One with `--no-review`, `--dry-run` or `--from` never does.

The adverts of a run are in `~/.cache/rolecrawl/listings/<date>_listings.json`. With `--from`, it does not check the network first.

A run says what it does as it goes, in sentences:

```text
Reading 1,318 job boards and feeds. This takes a few minutes.
Read 24,310 adverts. 2 of them are new and pass your rules, and the AI now reviews those.
Larkfield, Senior Frontend Engineer is rated High. The pay is £70,000 to £85,000 a year.
Fennelbridge, Web Developer is rated Medium. The advert gives no pay.
Added 2 roles to Shortlisted on your board, in 4 minutes.
```

Each role is named with its rating and its pay, and the last line says how many went onto your board. If a search for new companies follows, `Ctrl+C` stops only that search.

The reviews that failed are said just before that last line. Job boards that failed for the same reason share one line with their number. `pipeline.log` names each ([Read the end of a log](troubleshooting.md#read-the-end-of-a-log)).

The adverts that a run with `--from` leaves wait for the next run with the same file.

<a id="more-on-schedule"></a>

### schedule in detail

[Running rolecrawl](operations.md#schedule-it) has the steps for each system. On Linux without systemd, it prints lines for `crontab -e` instead, and `--off` says to remove them. From a copy that will not last, such as one that `uvx` started, it schedules nothing and says how to keep rolecrawl.

<a id="commands-for-every-day"></a>

## Commands for every day

| Command | What it does |
|---|---|
| `rolecrawl status` | Says what needs you and how to put it right. Then the runs, the watcher, the board and the AI |
| `rolecrawl status --json` | [The same as JSON](#the-status-as-json), for a script or a monitor |
| `rolecrawl doctor` | Tries each part of your setup now, and says what puts right the ones that do not work |
| `rolecrawl doctor --report` | The same for a bug report, without your names, files, addresses or settings |
| `rolecrawl why "Acme"` | Says what became of an advert, and which rule or reason left it out |
| `rolecrawl why "<link>"` | The same, for the advert with that link |
| `rolecrawl add <link>` | Adds an advert that you found, as a role in Shortlisted. It takes several links |
| `rolecrawl add --draft <link>` | The same, but in To draft, so that the watcher drafts it |
| `rolecrawl add --text <file> --company <name> <link>` | Takes the advert's text from a file, or from stdin with `--text -`. One link only |
| `rolecrawl add --dry-run <link>` | Says what your rules make of it. The AI is not asked, and nothing is added |
| `rolecrawl add -` | Reads the links from stdin, one a line. Empty lines and lines that start with `#` do not count |
| `rolecrawl draft "Acme"` | Writes and checks the role's CV and cover letter now, whatever its column |

`"Acme"` stands for a company's name, or any part of the role's folder name that no other role has.

<a id="more-on-status"></a>

### status in detail

It changes nothing and asks the AI nothing. A problem that it names is the last one there was, which may be over by now.

What it cannot find out is "not known". Your vault has five seconds to answer, and when that is too short to look at every note, it says so.

It names what cannot be read: [your own lists](customising.md#lists), rolecrawl's files, the notes of your roles, and any job board of yours. While `places.toml` is one of them, `status` cannot tell whether your `country`, `currency` and `fx_to_usd` are right, so it says nothing about them.

Any other command stops when it needs such a list. A run or a watcher that the schedule started then says so in `Status.md` and in [one alert](alerts.md#every-alert).

On Linux it reads the timer's files, so it does not see a timer that is enabled but stopped. `rolecrawl doctor` does.

<a id="what-status-says-of-a-failure"></a>

### What status says of a failure

A failure is named until it is put right:

| What failed | It is over once |
|---|---|
| A run | The next one works |
| An AI that refused a request | It answers, or says that a limit was reached |
| An AI whose key is missing | The key is in [the key file](files.md#the-key-file) |
| An AI's program that is missing or too old | A newer one is installed |
| A model that an AI refused | No setting names it |
| Any other command | It works, or a week has passed. It leaves `ok` true in the JSON |

What the AI stopped, such as a run, is over with it. Cards that wait for the AI then start again within 30 minutes.

What passes by itself, such as a limit of your plan, needs nobody. A failure of the network does not end a refusal.

<a id="more-on-doctor"></a>

### doctor in detail

`status` reads what has happened, and `doctor` finds out what works now. It takes ten seconds at most, as it asks each program and connection side by side. `rolecrawl init` ends with the same checks.

It changes none of your files and asks the AI nothing. So it sees a sign-in or a key, but not whether the AI accepts it, or whether your plan has calls left.

An AI that refused a request needs fixing until it answers one. To test the one that reviews adverts, run `rolecrawl init --only ai`. To test any other, draft or research a role.

With `--report`, it also has the time and the cause's name of each last failure.

The exit code is 1 when something you have set up cannot work, and 0 otherwise. A program that rolecrawl can do without, and a schedule you never set up, get a `-` and count as fine.

<a id="more-on-why"></a>

### why in detail

Words of the job's title after the company pick out one advert: `rolecrawl why "Acme frontend"`. It looks in your tracker and its archive, the bin, the AI's verdicts, and the adverts of the last `keep_run_files_days`.

A dropped advert is held to your settings as they are now, so ask again after a change. It says whether the advert gets through, or what else would drop it.

It changes nothing and asks the AI nothing. In a terminal a list ends after 25 adverts, and a pipe gets them all. When it knows nothing of an advert, it says where it looked, and the exit code is 1.

<a id="more-on-draft"></a>

### draft in detail

It stops when the role has no advert, the AI is out of reach or your master CV is still the template. The card then stays where it is. If you move the card as the draft starts, it asks you to run it again.

<a id="adding-an-advert-by-hand"></a>

### What add prints

[Adding an advert](add-an-advert.md) is the guide. At a terminal it says in a sentence what became of each link. In a pipe or a file you get one line for each on stdout: the outcome, a tab, then a path or the link.

| Outcome | Means | After the tab |
|---|---|---|
| `added` | The role is in your tracker | The path of its `Index` note |
| `already tracked` | It was there before, in `Roles/` or `Archive/`. Nothing was written | The path of its `Index` note |
| `would add` | With `--dry-run`: the advert was found and held to the rules | The link |
| `failed` | It could not be added, and the message on stderr says why | The link |
| `skipped` | The AI was out of reach before this link's turn | The link |

It never asks a question. The exit code is 0 when no line says `failed` or `skipped`, and 1 otherwise. It stops before the first link if `Evidence.md` still has the template's placeholders, unless you add `--dry-run`.

### What add writes for an advert's text

| Part | Where it comes from |
|---|---|
| Title | The first line with a letter or a digit, up to 120 characters, without `#` or the marks for bold |
| Company | `--company`, or else the job board's name for it, or else the link's host without `www.` |

The role's `Index` note says what a run would have done:

| When | What the note says |
|---|---|
| A run would have left it out | "Your rules" names the kinds of rule. The fold below has each setting, and your entry that matched |
| A run would have added it | "Your rules" says "Passes" |
| Neither the advert nor its review names a place | "Its place was not checked, as the advert gives none", also there |
| No run reads that company | To add its careers page to `watchlist`, under "Check before you apply" |

<a id="commands-for-when-you-need-them"></a>

## Commands for when you need them

| Command | What it does |
|---|---|
| `rolecrawl preview` | Prints your master CV and a sample letter in the look that is set, and opens both PDFs |
| `rolecrawl preview --theme banner` | The same in one theme, without styles of your own |
| `rolecrawl preview --all` | Prints your CV in every theme, without the letter |
| `rolecrawl preview --watch` | Prints again each time you save your settings, CV, fonts, logo or photo. Ctrl+C ends it |
| `rolecrawl preview --no-open` | Says where the PDFs are, and does not open them |
| `rolecrawl check "Acme"` | Checks an application's CV and letter: the page count, the wording, and each claim against your evidence |
| `rolecrawl check --claims "Acme"` | Checks the claims alone |
| `rolecrawl restore "Acme"` | Brings a role back from `Archive/`, into Shortlisted |
| `rolecrawl research "Acme"` | Researches the company in depth, for its `Company` and `Preparation` notes. A draft does this when needed |
| `rolecrawl export` | Writes every role as CSV on stdout, those in `Archive/` too |
| `rolecrawl export --output FILE` | Writes the CSV to a file, whose name must end in `.csv`. `--output -` is stdout |
| `rolecrawl calibrate` | Compares the AI's ratings with [what you decided](look-back.md#compare-the-ratings-with-your-decisions). It writes nothing |

<a id="more-on-preview"></a>

### preview in detail

It uses neither the AI nor the network, and changes nothing of yours. Until you fill in your master CV, it prints an invented person's. A value from `secrets_file` shows as its name, such as `[password]`.

With no screen, as over SSH, or with nobody at a terminal, it only says where the PDFs are. The exit code is 1 when no draft could be made from this master CV ([See how it looks](your-cv.md#see-how-it-looks)).

<a id="more-on-check---claims"></a>

### check --claims in detail

It holds every number and tool to your evidence file and your `claim_rules`. It also reads the years given to one skill, and how a letter's opening gives your years. The pages, `doc_bans` and the prose check are left out.

<a id="commands-that-start-by-themselves"></a>

## Commands that start by themselves

The schedule starts `watch`, a run starts `discover` when it is due, and `init` offers what `tracker` and `migrate` do.

| Command | What it does |
|---|---|
| `rolecrawl watch` | Acts on your board until you stop it ([What the watcher does](board-reference.md#what-the-watcher-does)) |
| `rolecrawl watch --runs` | Also starts the runs at `run_times`, for a machine with no systemd timer. Never use it beside `rolecrawl schedule` |
| `rolecrawl watch --once` | Looks at the board once, waits for the work that it starts, and stops |
| `rolecrawl discover` | Looks for new companies, and adds their job boards to your list. Never during a run |
| `rolecrawl discover --dry-run` | Lists the job boards that it would add |
| `rolecrawl collect` | Counts today's adverts on every job board, and saves none |
| `rolecrawl tracker` | Writes the views, property types and `rolecrawl status values.md` again, over your changes. Colours that you changed stay |
| `rolecrawl tracker --dry-run` | Lists those files, and writes none |
| `rolecrawl migrate` | Lists the notes in the oldest layout, one file a role, that would move into folders. So does `--dry-run` |
| `rolecrawl migrate --apply` | Moves them |

<a id="more-on-watch---once"></a>

### watch --once in detail

It leaves whatever must wait a while first. That is a card you add, a card you moved back or into Applied or Not applying, and anything for the bin. It says which cards it left.

<a id="more-on-discover"></a>

### discover in detail

Every five minutes it says how far it is, and at the end how many job boards it added to your list. `discover.log` has the name and the platform of each, as in `ashby:larkfield`.

<a id="more-on-collect"></a>

### collect in detail

It does not read the job feeds, which allow only a few readings a day. It stops with exit code 1 when over 80% of the job boards give no answer that it can read.

Every 15 seconds it says how many job boards it has read, and at the end how many failed for each reason. `commands.log` names each one that failed, with the reason. For a careers page it has the site alone, and not the whole address.

When no advert came in, one such job board is enough, unless another turned rolecrawl away. When none came in for any other reason, it counts 0 and ends with exit code 0.

Job boards that are gone, or that `robots.txt` closes, are named in the log alone, as every reading is without them.

<a id="options-for-every-command"></a>

## Options for every command

Put these before or after the command.

| Option | What it does |
|---|---|
| `-q`, `--quiet` | Prints only warnings, errors and results |
| `-g`, `--debug` | Also shows each program that it starts, the name of a stop's cause, and the details of a crash |
| `--no-input` | Never asks. `init` takes every default, and any other command says which option gives the answer it needs |
| `--no-color` | Prints without colour, as [`NO_COLOR=1`](https://no-color.org/) does for many tools |

<a id="short-options"></a>

## Short options

<!-- Written from src/rolecrawl/names.py by scripts/build_reference.py: change it there, then run that. -->

Every option can also be typed as one letter, except those that start with `--no-`. A letter means one thing in every command, and does what the full name does. In a script, use the full name: it explains itself.

| Full name | Letter | Taken by |
|---|---|---|
| `--help` | `-h` | Every command |
| `--version` | `-V` | `rolecrawl` alone |
| `--quiet` | `-q` | Every command |
| `--debug` | `-g` | Every command |
| `--dry-run` | `-n` | `add`, `run`, `discover`, `migrate`, `tracker` |
| `--force` | `-f` | `init` |
| `--output` | `-o` | `export` |
| `--folder` | `-F` | `demo` |
| `--defaults` | `-y` | `init` |
| `--plain` | `-P` | `init` |
| `--from` | `-i` | `init`, `run` |
| `--only` | `-O` | `init` |
| `--limit` | `-l` | `run` |
| `--discover` | `-D` | `run` |
| `--draft` | `-d` | `add` |
| `--text` | `-t` | `add` |
| `--company` | `-c` | `add` |
| `--claims` | `-C` | `check` |
| `--show` | `-s` | `schedule` |
| `--off` | `-x` | `schedule` |
| `--runs` | `-r` | `watch` |
| `--once` | `-1` | `watch` |
| `--apply` | `-a` | `migrate` |
| `--theme` | `-T` | `preview` |
| `--all` | `-A` | `preview` |
| `--watch` | `-w` | `preview` |
| `--json` | `-j` | `status` |
| `--report` | `-R` | `doctor` |

**Joining letters.** After the command, letters can share one hyphen: `run -nq` is `run --dry-run --quiet`. One that takes a value goes last, with its value after it: `run -nl 5` or `run -nl5`.

Keep the equals sign for the full name: `--limit=5`. A full name with one hyphen, such as `-limit`, is refused, even when cut short.

These have no letter:

| Option | Taken by | Why |
|---|---|---|
| `--no-color` | Every command | By custom, an option that turns something off is typed in full |
| `--no-input` | Every command | The same |
| `--no-review` | `run` | The same. The obvious letter, `-n`, is `--dry-run`, which does review |
| `--no-discover` | `run` | The same |
| `--no-open` | `preview` | The same |

<a id="output-and-exit-codes"></a>

## Output and exit codes

A command's result goes to standard output (stdout). Everything else goes to standard error (stderr): progress, questions, warnings and errors. A scheduled run sends both to `pipeline.log`.

A command that stops says why in its last lines, in this order:

```text
Error: Your organisation does not allow Claude Code on its Claude subscription.
Ask its admin to turn on Claude Code. Or use an API key instead. Run `rolecrawl init --only ai`, and choose an AI with a key.
Details: ~/.local/state/rolecrawl/logs/ai-error.log
```

`Error:` says what happened, the next line what to do, and `Details:` which file says more. There is no `Details:` when no file does.

| Exit code | Means |
|---|---|
| 0 | Done. For `check`, every document passed. For `status`, it could answer, even if something needs you |
| 1 | Stopped, and a message says why. For `check`, a document needs fixing. For `add`, a link was not added |
| 2 | The command line was wrong, such as an option that does not exist |
| 130 | Stopped with Ctrl+C |

A command also gives 1, with no message, when the program that reads its output closes it early, as `head` does. A run and the watcher go on with their work, which their log keeps. [Fixing problems](troubleshooting.md) has the messages that need more than they say.

### What each command gives on stdout

This is what a script gets. At a terminal, `add`, `discover --dry-run`, `export --output` and `research` say the same in a sentence.

| Command | Its result |
|---|---|
| `--help`, `help <command>`, `--version`, `version` | The help, or `rolecrawl` and the version |
| `add` | [One line for each link](#adding-an-advert-by-hand) |
| `calibrate`, `check`, `draft` | The report |
| `collect` | How many adverts, and how many sources were down |
| `doctor` | Each part of your setup, and what puts it right |
| `demo` | What became of each advert and why, the CV and the letter, and what to do next |
| `discover --dry-run` | A line for each job board: its platform, name and matching roles, with tabs between them |
| `export` | The CSV, or with `--output` the file's path |
| `migrate`, `tracker --dry-run` | What would change |
| `research` | The path of the note |
| `run --no-review` | The adverts, with a company's name cut at 24 characters and a title at 52 |
| `schedule`, `init` | On Linux without systemd, the lines for cron |
| `schedule --show` | When it runs or that it is paused, whether the board is watched, and any cron line that starts runs |
| `status` | How things stand, as text or JSON |
| `why` | What became of each advert that fits, the newest first |
| `run`, `watch`, `restore`, `tracker` | Nothing: what they did is on stderr |

<a id="colour-width-and-symbols"></a>

### What a line begins with

A line about how something stands begins with one of these words:

| Word | Colour | Means |
|---|---|---|
| `Error:` | Red | The command stopped |
| `Failed:` | Red | A check did not pass, or one part of the work failed and the rest went on |
| `Warning:` | Yellow | It is worth a look, and the work goes on |
| `Ok:` | Green | A check passed |
| `Note:` | Cyan | It is good to know, and you have nothing to do |
| `Details:` | Blue | The file that says more |

A line with none of them says what was done, or what happens now.

Lines are as wide as the window. A pipe or a file gets no colour, and lines of up to 88 characters. There, a line with one of these words stays whole, so that you can search for it.

If a character shows as `?`, as on some Windows consoles, set `PYTHONIOENCODING=utf-8`.

<a id="in-a-script"></a>

## In a script

Use an option's full name there, as it explains itself.

| To | Do this |
|---|---|
| Keep the result alone | `rolecrawl calibrate > report.md`, or a pipe: `rolecrawl discover --dry-run \| cut -f2` |
| Keep every message too | Add `2>&1`, as in `rolecrawl run >> run.log 2>&1` |
| See warnings and errors only | Add `--quiet` |
| Never wait for an answer | Add `--no-input` |
| Set up, and change older notes too | `rolecrawl init --defaults --force` |
| Tell success from failure | Read the exit code. For `status`, read `ok` in its JSON |
| Tell why a run stopped | Read `cause` in [the JSON of `status`](#the-status-as-json) |

These stay the same until a new major version, so a script may rely on them:

- the exit codes, and what goes to stdout and stderr
- the full names of commands and options
- the fields of the status as JSON
- the names of [the logs](files.md#logs).

The words of a message and the lines of a log can change in any version, `Error:` and the other labels among them. Never search them for a word. Read the exit code, or `cause` in the JSON.

<a id="the-status-as-json"></a>
<a id="fields-of-the-status-as-json"></a>

## The status as JSON

`rolecrawl status --json` prints one object, whose fields stay from one minor version to the next. A cause keeps its name as long. New fields and causes may come, so let a script pass over what it does not know.

| Field | What it holds |
|---|---|
| `ok` | `true` when `problems` is empty, so nothing that could be read needs you |
| `problems` | A list, each with `what` happened, the `fix` and its `cause`. It can name a role or a file |
| `stopped_commands` | Other commands that [failed in the last week](#what-status-says-of-a-failure), each with `command`, `at`, `what`, `fix` and `cause` |
| `last_run` | When the last run finished, to the minute. `null` when there was none, or `Status.md` cannot be read |
| `next_run` | When the next run starts. `null` when none is planned, or it cannot be told |
| `watcher` | `"running"`, `"stopped"`, `"not set up"` or `null`. One on another computer that shares the vault counts too |
| `board` | How many cards each status has, such as `{"Shortlisted": 4}`, without the empty ones. `null` when the vault cannot be read |
| `all_notes_read` | `false` when your vault was too slow for a look at every note. `null` when it cannot be read |
| `ai` | The AI and its calls, below |

A card whose `Index` cannot be read has no status, so it is in `problems` and not in `board`.

While `all_notes_read` is `false`, `ok` can be `true` though a note that was not looked at cannot be read. To hear of that too, check both.

A `cause` is one of [these names](#causes), such as `no-network`. A problem that is not a stop can have `null`.

A time has its offset from UTC, such as `2026-12-24T18:00:00+01:00`. Without settings, or with a mistake in them, `problems` says so and every field from `last_run` on is `null`.

| In `ai` | What it holds |
|---|---|
| `review`, `research`, `drafts` | The `provider` and `model` of each. `research` is `null` when its AI does none on the web |
| `calls_today`, `calls_limit` | Today's calls, and the most that a day may have |
| `cost_this_month`, `monthly_budget` | In US dollars. `null` for an AI that is not paid by use |

<a id="causes"></a>

## Causes

<!-- Written from names.py and ai.py by scripts/build_reference.py: change it there, then run that. -->

Each way to stop has a short name, for a script to read. It is `cause` in the JSON of `status`, and stands in brackets where a log says that a command stopped. `--debug` and `doctor --report` show it too.

A log has no brackets for `stopped` and `crash`, as its words say that already. `status` leaves out `interrupted`, `wrong-option` and `output-closed`, as nothing failed.

| Cause | What happened |
|---|---|
| `stopped` | Any stop that has no name of its own |
| `crash` | A fault in rolecrawl, with a crash report |
| `interrupted` | You stopped it, with Ctrl+C or Ctrl+D |
| `wrong-option` | An option, a word or a file that the command does not take |
| `output-closed` | The program that read its output closed it |
| `busy` | Another part of rolecrawl kept the shared files for too long |
| `run-going` | A run is going on |
| `watcher-going` | The board is being watched already |
| `search-going` | A search for new companies is going on |
| `call-limit` | The day's calls reached `max_calls_per_day` |
| `month-budget` | The month's cost reached `monthly_budget` |
| `vault-away` | The vault is not there, or cannot be used |
| `evidence` | The evidence file is missing, or is still the template |
| `settings` | A mistake in `config.toml` |
| `not-set-up` | There is no `config.toml` |
| `your-copy` | A mistake in your own copy of a prompt or a list |
| `damaged-file` | A file that rolecrawl saved is damaged |
| `older-data` | What an older version saved has to be moved or converted first |
| `no-network` | No job board could be reached |
| `no-adverts` | No job board gave an advert, or most gave an answer that cannot be read |
| `too-long` | The run went on for too long, so the watcher stopped it |
| `disk-full` | The disk is full |
| `disk-error` | The disk gave an error |
| `not-readable` | A file or folder that cannot be read |
| `not-writable` | A file or folder that cannot be written to |
| `note-changed` | A note was moved or changed meanwhile |

<details>
<summary>What are the causes of an AI's failure?</summary>

| Cause | Why the AI gave no answer |
|---|---|
| `ai-off` | Calls are switched off |
| `ai-missing` | Its program or package is not here |
| `ai-no-key` | None of its keys is set |
| `ai-blocked` | Something has to be put right first |
| `ai-unreached` | Nothing answers at its address, or there is no network |
| `ai-signed-out` | The sign-in, key or token was refused |
| `ai-way-in` | A cloud provider, a gateway or an organisation in between refused it |
| `ai-not-allowed` | The account is not accepted |
| `ai-no-access` | The account has no access, or its sign-in was taken back |
| `ai-not-enabled` | The organisation does not have it turned on, or something on the way refused it |
| `ai-blocked-by-organisation` | The organisation does not allow this program on its plan |
| `ai-no-usable-plan` | The plan has ended or is not paid, or gives this account no seat |
| `ai-request-not-allowed` | It refused the request, and its answer does not say why |
| `ai-key-required` | The organisation wants an API key in place of a sign-in |
| `ai-organisation-sign-in` | The sign-in to the organisation has ended |
| `ai-organisation-settings` | The settings that the organisation requires did not load |
| `ai-blocked-by-network` | A rule of the network stopped it on the way |
| `ai-version-too-old` | Its program is older than the organisation allows |
| `ai-no-credit` | The account is out of money |
| `ai-spent` | A limit on spending is reached, which someone has to raise |
| `ai-limit` | The plan is at its limit, which resets by itself |
| `ai-busy` | Its servers are busy, whatever your plan is |
| `ai-too-many` | Too many requests, and nothing says whose limit it is |
| `ai-no-model` | It does not have this model, or the account cannot use it |
| `ai-model-not-allowed` | The organisation does not allow this model |
| `ai-data-retention` | The model needs data retention, which the organisation does not have |
| `ai-refused` | It declined this one |
| `ai-cut-short` | It ran out of turns or tokens |
| `ai-slow` | It took too long |
| `ai-overloaded` | Its servers failed, or had no room |
| `ai-dropped` | The connection was lost before the answer was whole |
| `ai-unreadable` | An empty answer, or one in another form |
| `ai-used-tools` | It tried a tool where it may use none |
| `ai-no-search` | Research without a search, or from a site rolecrawl never reads |
| `ai-broken` | Any other failure |

</details>

<a id="names"></a>

## Names

<!-- Written from src/rolecrawl/names.py by scripts/build_reference.py: change it there, then run that. -->

Each action has one name on the board and on the command line, so the words you learn on one route find you the other.

| Action | On the board | On the command line |
|---|---|---|
| Add an advert you found | The plus on the To add column | `rolecrawl add <link>` |
| The advert's link | The card's "Advert link" field (`advert`) | `LINK` |
| Draft the role once it is added | The card's "Draft when added" checkbox (`draft_when_added`). The role is added at To draft | `--draft`, which also adds it at To draft |
| The company's name | The card's title | `--company` |
| The advert's text, when the page cannot be read | The card's body, below the properties | `--text` |
| Apply the rules only, writing nothing | Not on the board | `--dry-run` |
| The role was written | The card goes to Added, with a link in `added` | `added` |
| The tracker has the role already | The card goes to Added, with a link to that role | `already tracked` |
| It could not be added | The card goes to Add failed, with the reason in `why_failed` | `failed` |
| Draft the CV and cover letter | Move the card into To draft | `rolecrawl draft "<Company>"` |
| Bring back an archived role | Not on the board | `rolecrawl restore "<Company>"` |
| Check only an application's claims | Not on the board | `rolecrawl check --claims "<Company>"` |

<a id="environment-variables"></a>

## Environment variables

An option of a command wins over the setting it matches, as `--limit` does over `max_reviews_per_run`. Where you see "any value", what you set it to does not matter.

### The key of your AI

rolecrawl needs one only for the AI that you chose. Export it, or put it in [the key file](files.md#the-key-file).

| Variable | For |
|---|---|
| `ANTHROPIC_API_KEY` | `ai_provider = "anthropic"`, which also takes `ANTHROPIC_AUTH_TOKEN` in its place |
| `CLAUDE_CODE_OAUTH_TOKEN` | Claude Code where nobody can sign in, [such as a container](deployment.md#with-a-claude-plan). `claude setup-token` makes one |
| `OPENAI_API_KEY` | OpenAI |
| `GEMINI_API_KEY` | Gemini. Without it, `GOOGLE_API_KEY` is used |
| `MISTRAL_API_KEY`, `DEEPSEEK_API_KEY`, `XAI_API_KEY`, `OPENROUTER_API_KEY` | Mistral, DeepSeek, Grok and OpenRouter |
| `LLAMA_API_KEY`, `LM_API_TOKEN`, `ROLECRAWL_AI_KEY` | `llama-cpp`, `lm-studio` and `openai-compatible`, only when your server asks for a key |

### What a command prints and asks

| Variable | What it does |
|---|---|
| `NO_COLOR`, `FORCE_COLOR` | Turns colour off, or keeps it on in a pipe or a file. `TERM=dumb` turns it off too |
| `ROLECRAWL_NO_COLOR` | Any value: no colour from rolecrawl, whatever other tools do |
| `ACCESSIBLE` | Any value but `0`, `false` or `no`: `init` asks as with `--plain`. `TERM=dumb` does the same |
| `ROLECRAWL_NO_INPUT`, `ROLECRAWL_QUIET`, `ROLECRAWL_DEBUG` | Any value: the same as `--no-input`, `--quiet` and `--debug` |
| `COLUMNS` | The width for messages in a pipe or a file, up to 88 |
| `PYTHONIOENCODING` | `utf-8` keeps every character |

### What rolecrawl may do

| Variable | What it does |
|---|---|
| `ROLECRAWL_NO_AI` | Any value: no AI is asked, and a command that needs one says so and stops |
| `ROLECRAWL_NO_ALERTS` | Any value: no notification, and nothing sent to `notify_url` or `heartbeat_url` |

### Where files and programs are

| Variable | What it does |
|---|---|
| `ROLECRAWL_HOME` | The folder for your settings, in place of `~/.config/rolecrawl/`. It wins over `XDG_CONFIG_HOME` |
| `ROLECRAWL_CONFIG` | A settings file in place of `config.toml` |
| `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME`, `XDG_CACHE_HOME` | Move [the four folders](files.md#where-your-files-live), on every system. A relative path does not count |
| `CHROME_PATH` | The full path of the browser that prints PDFs, tried before any other. A wrong path stops the print |
| `PLAYWRIGHT_BROWSERS_PATH` | Where Playwright keeps its browsers |
| `NVM_DIR` | Where nvm keeps Node, `~/.nvm` unless you set it. Not read on Windows |
| `CODEX_HOME` | Where your own Codex keeps its sign-in, `~/.codex` unless you set it |

### Your network

| Variable | What it does |
|---|---|
| `SSL_CERT_FILE` | A file of certificates to trust, for a network that reads what passes through it. Codex has its own, `CODEX_CA_CERTIFICATE` |
| `http_proxy`, `https_proxy` | Used for the AI, `notify_url`, `heartbeat_url` and the list of companies. Adverts and pay are always read directly |
| `ANTHROPIC_BASE_URL`, `ANTHROPIC_CUSTOM_HEADERS` | For a gateway to Claude. The key file cannot set them ([Which account Claude Code uses](development/ai-calls.md#which-account-claude-code-uses)) |

rolecrawl sets `ROLECRAWL_HEADLESS`, `ROLECRAWL_LOG_CUT`, `ROLECRAWL_PROG`, `ROLECRAWL_PROGRAM` and `ROLECRAWL_TOLD` for the programs it starts, so leave those alone. It gives Codex no `CODEX_API_KEY`, and Claude Code no `CLAUDE_CODE_PLUGIN_DIRS`.

<a id="deprecated-commands"></a>

## Deprecated commands

A deprecated command works until the release that removes it, and says each time what to type instead. No command is deprecated at present.

`rolecrawl claims` was removed in 5.0.0. Use `rolecrawl check --claims "Acme"`, which prints the same and has the same exit codes.

---

[All guides](README.md)
