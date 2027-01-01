<!-- Diátaxis: reference -->
[Guides](README.md) › [Keep it running](README.md#keep-it-running) · Go to the part you need

# Fixing problems

Most messages say what to do, so this page has only what needs more room than a message. Search it for two or three words of what you see, with `Ctrl+F`, or `Cmd+F` on a Mac. A "…" stands for a name, a number or a file.

`config.toml` has your settings, and [Your files](your-files.md#open-your-settings) says how to open it.

| It is about | Go to |
|---|---|
| You cannot tell | [Start here](#start-here) |
| Setup or settings | [Command not found](#your-terminal-cannot-find-rolecrawl) · [Setup asks again](#setup-keeps-asking-the-same-question) · [Settings and files](#settings-and-files) |
| The AI | [Signed out, or no answer](#the-ai-is-signed-out-or-cannot-be-reached) · [Other messages](#other-messages-about-the-ai) |
| A run | [No advert](#no-advert-came-in) · [No new role](#a-run-added-no-roles-or-not-the-one-you-expected) · [No run](#the-daily-run-did-not-happen) · [The schedule](#the-schedule) · [Lines in the log](#lines-in-the-log-that-need-nothing) |
| The board | [It is empty](#the-board-is-empty) · [A card does nothing](#you-moved-a-card-and-nothing-happened) · [Other cards](#other-problems-with-cards) · [Adding an advert](#adding-an-advert) |
| A CV or a letter | [No PDF](#no-pdf-was-made) · [Draft failed](#a-card-is-in-draft-failed) · [What the checks say](#what-the-checks-say) |
| None of these | [Report a problem](#report-a-problem) |

<a id="the-likeliest-problems"></a>
<a id="start-here"></a>

## Start here

1. **Read the last message to its end.** It names the setting, the file or the command to look at.
2. **If the message is gone, run `rolecrawl status`.** It says what needs you, how to put it right, and which commands failed lately.
3. **If that does not say enough, read the end of a log.** `pipeline.log` is about runs, `watch.log` about cards, and `commands.log` about other commands.
4. **Try each part of your setup with `rolecrawl doctor`.** It changes nothing, and names what puts right each part that does not work.

An advert, a role or a draft is not lost when something stops. The next run does what was left, or the watcher does it once you move the card again.

On your phone, `Status.md` beside the tracker says what needs you. It keeps a run that stopped until the next one works. For a command that failed, run `rolecrawl status` on that computer.

### Read the end of a log

On Linux and macOS:

```sh
tail -50 ~/.local/state/rolecrawl/logs/pipeline.log
tail -50 ~/.local/state/rolecrawl/logs/watch.log
tail -50 ~/.local/state/rolecrawl/logs/commands.log
```

On Windows, in PowerShell:

```powershell
Get-Content -Tail 50 $env:LOCALAPPDATA\rolecrawl\state\logs\pipeline.log
Get-Content -Tail 50 $env:LOCALAPPDATA\rolecrawl\state\logs\watch.log
Get-Content -Tail 50 $env:LOCALAPPDATA\rolecrawl\state\logs\commands.log
```

A command has a line for its start and one for its end, each with the time and its offset from UTC:

```text
2026-12-29 18:00:03+00:00 INFO rolecrawl: run started with no option. rolecrawl 5.21.0, Python 3.12.3, Ubuntu 24.04
2026-12-29 18:00:41+00:00 ERROR rolecrawl: run stopped (no-network), exit code 1: No network: …
```

The end says why the command stopped, after a name for [the cause](commands.md#causes) in brackets. A start with no end belongs to a command that is still at work, or that was killed, as when the computer went off.

<a id="setup-and-settings"></a>

## Setup and settings

### Your terminal cannot find rolecrawl

The message is "command not found", or on Windows "not recognized".

1. Run `uv tool update-shell`. With pipx, run `pipx ensurepath`.
2. Close the terminal and open a new one.

In a clone, type `./rolecrawl` in its folder, or `python rolecrawl` on Windows. If `python` opens the Microsoft Store there, type `py rolecrawl`.

### Setup keeps asking the same question

It could not read all of your answer, and says why beside the question.

- **A CV** is needed. It can be a text file with your jobs, skills and education. Setup can [look for it](commands.md#finding-your-cv).
- **A `.doc` or `.rtf` CV** needs [LibreOffice to convert it](commands.md#more-on-init---from). Or save it as `.docx` without a password, and give that.
- **A salary** is for a year, such as `60000`, `60k` or `3.5 LPA`. The lowest figure of a range counts.
- **A folder** is a full path, or one that is already in your home folder, such as `Documents/Notes`.

You can stop with `Ctrl+C`, as your answers are kept and `rolecrawl init` goes on from there. To start afresh, delete `init_answers.json` in [your state folder](files.md#history-and-logs) first.

<a id="settings-and-files"></a>

### Settings and files

| What you see | What to do |
|---|---|
| "config.toml needs fixing", in a log or an alert | Run `rolecrawl init` at a terminal, which says what is wrong. Until then, no run starts, and [no new watcher](alerts.md#a-watcher-that-stopped) |
| "…: not a setting", for one you never misspelt | A newer version wrote the file. [Upgrade rolecrawl](upgrading.md#upgrade), or [go back to an older version](upgrading.md#go-back-to-an-older-version) properly |
| "… cannot be written to, so rolecrawl cannot save there", "… cannot be read" or "… cannot be opened" | A command run with `sudo` may have taken that file or folder. `ls -ld` on it shows who owns it |
| "…/env: rolecrawl skipped line …" | Write that line of [the key file](files.md#the-key-file) as `OPENAI_API_KEY=<your key>`, with no `export` before it |
| "…/env could not be read as UTF-8 text" | Save the key file again as UTF-8, readable by you alone |
| "… uses …, which is missing from [placeholders]", or "lists …, which rolecrawl never fills in" | Your own copy of a prompt has a mistake. See [Prompts](customising.md#prompts) |
| "Left out …: its Index note could not be read", or "… is not in the CSV copy" | Open that role's `Index` in Obsidian and save it again. The other roles were exported |
| "No run can read … in your own list" | The line says what to correct in `companies.json`, or what to take out. `rolecrawl status` lists the platforms it knows |
| "rolecrawl leaves … alone, as the name of its folder is not UTF-8 text" | Rename that folder in `Roles/`, and type the odd letter again. No note can link to such a name |
| "… is not UTF-8 text, so links in it were left as they are" | Save that note again as UTF-8, then correct its links to renamed roles by hand |
| "A note could not be finished", in an alert | You changed the note while rolecrawl was stopped. Copy what is missing from the file that the alert names |

<a id="the-ai"></a>

## The AI

### The AI is signed out, or cannot be reached

The message names your AI assistant, and says how to sign in or where to look. On a plan, sign in again on the computer where rolecrawl runs, with `claude` for Claude Code or `codex login` for Codex.

- **At a usage limit,** wait.
- **When it cannot be reached,** open any web page. The network may want you to sign in to it first.
- **When a scheduled run has no key,** put it in [the key file](files.md#the-key-file). A run never sees the keys that your shell sets.
- **When a scheduled run cannot find the AI's program,** put the program in a folder where [your system looks](#where-a-scheduled-run-looks).

Cards wait in To add and To draft meanwhile, and nothing needs starting again. rolecrawl asks the AI a short question every 30 minutes and goes on once it answers. The next run covers the same adverts.

### Your organisation, plan or network says no

You are signed in, and Claude still refuses. rolecrawl then stops at the first question, and says who can change it. On a server that runs the container, the message gives the steps to take there.

To use an AI with a key instead, pick one when your first setup asks which AI to use. Once you are set up, `rolecrawl init --only ai` asks that again.

That command changes `ai_provider` alone. When `draft_provider` or `research_provider` chose Claude Code, the message names the one to change in `config.toml`.

| What you see | What to do |
|---|---|
| "Your organisation does not allow Claude Code on its Claude subscription" | Ask its admin to turn on Claude Code. Without that, [use an AI with a key](choosing-an-ai.md#use-an-ai-with-a-key) |
| "Claude Code may not be turned on for your organisation, or a gateway, proxy or firewall on the way refused it" | Ask your admin whether it is turned on. If it is, ask whoever looks after the network |
| "Claude gives your account no access, or your sign-in is no longer valid" | Sign in again first. If that does not help, ask your organisation's admin for access |
| "Claude Code cannot use your Claude plan" | Check the plan and its payments. On a work plan, ask the admin whether your seat includes Claude Code |
| "Claude does not accept your account for now" | Run `claude` on the computer where rolecrawl runs, as it can say why |
| "Claude refused the request" | Check your plan first. On a work network, ask whether a proxy or a firewall blocks Claude |
| "Your organisation requires an API key for Claude" | [Use Claude with a key](ais.md#use-claude-with-a-key) |
| "Claude Code has no working sign-in to your organisation" | Run `claude`, and sign in with your work account |
| "… the settings that your organisation requires could not be loaded" | Go online, on the work network or its VPN if there is one. Try again in a few minutes |
| "A rule of your network blocks Claude" | Try another network, such as your phone's. Only whoever looks after this one can change the rule |
| "Your organisation requires a newer version of Claude Code" | Run `claude update`. In the container, [update rolecrawl](deployment.md#updating) |
| "Your organisation does not allow the model …", or "The model … needs data retention" | Name another in [the model settings](configuration.md#how-the-ai-reviews) |

### Where a scheduled run looks

A scheduled run does not read your shell's `PATH`, so it can miss a program that your terminal finds.

- **On Linux,** it looks in the folders that `systemctl --user show-environment` prints after `PATH=`.
- **On macOS,** it looks in [a fixed list of folders](operations.md#schedule-it-on-macos).

### Today's limit of calls is reached

Calls start again at midnight. An ordinary day stays far below the limit, so look in To add and To draft first, for a flood of cards. If your days are that busy, raise `max_calls_per_day` in `config.toml`.

### Other messages about the AI

When a message ends with "Details:" and the path of `ai-error.log`, that file has the AI's own words, or what was wrong with its answer. The words can quote what the AI was sent, so take out what is personal before you show them to anyone.

If the path is that of a `crash-` file, the AI is not at fault, and rolecrawl is. [Report it](#report-a-problem).

| What you see | What to do |
|---|---|
| "… declined to answer this one", "stopped before it finished", "took too long to answer" or "did not have the form that rolecrawl asked for" | Nothing else failed, and the next run asks again. For a draft, move the card back into **To draft** |
| "… reported an error that rolecrawl does not know" | Read the file that the message names after "Details". If it goes on, [report it](#report-a-problem) |
| "… could not be started", with the system's reason | Start that program in a terminal of its own. If it does not start there, install it again |
| "None of the … adverts could be reviewed" or "The only advert could not be reviewed" | The message says why, and what to do. Each error is in `reviews/`, in your [data folder](files.md#what-is-worth-a-backup) |
| "Your Claude plan does not include this model without usage credits" | Take `[1m]` off the model's name in `config.toml`, if it is there. Otherwise do what the message says |
| "… never said what a question cost", in the log | Look at the true amount on the AI's own page. The month's total here can be too low |

An advert that the AI has declined twice is [not asked about again](development/pipeline.md#when-a-review-fails). [Choosing an AI](choosing-an-ai.md) has the set-up of each one.

<a id="runs"></a>

## Runs

### No advert came in

The message starts "No network", "No advert came in" or "Only … adverts came in", and nothing was changed.

1. Open any web page. If it does not load, your computer is offline.
2. If it does load, a firewall, a VPN or a DNS filter may block the job boards. Turn it off, or try another network.
3. Run it again, or leave it to the next run.

When the message says that the job boards and feeds were reached, refused to answer or asked rolecrawl to wait, your network is fine. Try again later, or at the time that it names. You can also look for more companies with `rolecrawl discover`.

When it says that they gave an answer that rolecrawl cannot read, a sign-in page may have answered in their place, as in a hotel. Sign in there, and run it again. If it goes on, [report it](#report-a-problem) with the file that the log names.

### A run added no roles, or not the one you expected

For one role, run `rolecrawl why "<company>"`, or give it the advert's link. It says what left the advert out, whether that was a rule or the AI, and how to let it through.

When it knows nothing of the advert, rolecrawl may not read that employer yet. [Add the company](what-it-looks-for.md#a-company-or-a-careers-page), or [add the advert](add-an-advert.md#from-the-command-line).

For the whole run, open the newest note in `Runs`, beside the tracker, and look in this order:

1. **Worth knowing:** some adverts could not be reviewed, and the next run tries again. Others fit on paper but lean on gaps.
2. **Turned down by the AI:** the AI read it, and says why it was left out.
3. **Kept out by your rules:** your rules dropped a role with a title like yours. Each line names the settings to change.

You can also have [an advert reviewed again](add-an-advert.md#review-a-role-again) that a run left out.

### The daily run did not happen

1. Run `rolecrawl status`. If the last run stopped, it says why.
2. Run `rolecrawl schedule --show`. If nothing is scheduled, run `rolecrawl schedule`.
3. If the computer was off or asleep, the run starts once it wakes. On macOS and Windows, that is on the same day only.
4. If none of these explains it, read the end of `pipeline.log`. A run that was cut off has a start there, and no end.

[Schedule it](operations.md#schedule-it) says what you can miss while the computer is off.

A run that added no role sends nothing to your phone, so silence can be good news.

<a id="the-schedule"></a>

### The schedule

| What you see | What to do |
|---|---|
| "systemd did not answer", or "Failed to connect to … bus" | Run the command from a terminal where you logged in as yourself, never under `su`, `sudo` or cron |
| The timer is installed but not started | Run `rolecrawl schedule` again, and read what systemd answers. No run starts until then |
| "Scheduled runs are paused", on macOS or Windows | Stop the watcher that you started yourself, then run `rolecrawl schedule` |
| "Scheduled runs are paused", in a container | [Resume the daily runs](deployment.md#pause-the-daily-runs) |
| "Task Scheduler did not register rolecrawl\watch" | Run `rolecrawl schedule` again, from a terminal you opened in your own account. Nothing was changed |
| "A run started at … is still going, so no other run can start" | Wait while `pipeline.log` grows. If it has stopped, end the process that the message names, or restart the container |
| "Another part of rolecrawl … kept its shared files busy", again and again | Look for a run that hangs, with `pgrep -af rolecrawl`, or `Get-Process python*` in PowerShell. Keep the state folder off network drives |

<a id="lines-in-the-log-that-need-nothing"></a>

### Lines in the log that need nothing

rolecrawl carries on by itself after each of these:

| The line | Why |
|---|---|
| "… gave no answer", "… refused to answer" or "… asked for fewer requests", with a number of job boards | They failed for the same reason, and the next run asks them again. The log names each |
| "asked for fewer requests, so it is left alone for now" | A site was busy. It is asked again, in this run or the next, once its time is over |
| "Refused to connect to …", "Refused a redirect from …", "A redirect from … leads to …" or "… not asked, as …" | A site led to a place rolecrawl never goes, such as an address on your own network |
| "Stopped reading …" | An answer was too large or too slow. If every site is slow, check your own connection |
| "could not be deleted from the bin today", "stays in the bin until it is downloaded" or "the bin was not emptied today" | It is tried again the next day |
| "watch.alive could not be written", "Status.md could not be written", "the day you applied for … could not be written yet" or "the documents of … could not be marked as sent" | The end of the line says why. When it is a full disk, free some space |

Two others are worth a look when they last for days:

- **"… gave an answer that rolecrawl cannot read" or "left out … advert from …":** the site changed its answers, or rolecrawl has a fault. [Report it](#report-a-problem) with that line, and with the file that it names.
- **A source that returns nothing,** under "Sources" in the run note: the company may have [moved to another job board](what-it-looks-for.md#a-company-or-a-careers-page).

A log that version 5.21 or an earlier one wrote says some of these in other words:

| In an older log | Now |
|---|---|
| "cannot write watch.alive" | "watch.alive could not be written" |
| "cannot write Status.md" | "Status.md could not be written" |
| "cannot fill in the day you applied for …" | "the day you applied for … could not be written yet" |
| "cannot mark the documents of …" | "the documents of … could not be marked as sent" |
| "left … out of the CSV copy" | "… is not in the CSV copy", under [Settings and files](#settings-and-files) |

<a id="cards-and-the-board"></a>

## Cards and the board

### The board is empty

- **No run has added a job yet:** find out [why it added none](#a-run-added-no-roles-or-not-the-one-you-expected), or start one with `rolecrawl run`.
- **You see a list of files:** open `Tracker.base`, in the folder `Rolecrawl`, and choose its **Pipeline** view. It needs Obsidian 1.14 or later.
- **You renamed the tracker's folder, or one above it:** see [Rename or move the tracker folder](operations.md#rename-or-move-the-tracker-folder).
- **Obsidian has another folder open:** open the vault that `vault` names in `config.toml`.
- **The cards are there without colours:** turn the `job-tracker` CSS snippet off and on, in Obsidian's Appearance settings.

A run that found the vault's drive missing made a new tracker folder in its place, in older versions of rolecrawl. Disconnect the drive, and look in the folder it is mounted on. Move each role's folder into your vault's `Roles/`, then delete the tracker folder left there.

### You moved a card, and nothing happened

The watcher acts on your cards. `rolecrawl schedule --show` says whether it is at work, and `rolecrawl schedule` starts it.

- **"The watcher is not answering":** the end of `watch.log` says why. If it does not, look at the free disk space, which can keep that line out.
- **The card went back by itself:** the AI [cannot be reached](#the-ai-is-signed-out-or-cannot-be-reached), or the vault was away for a moment.
- **You added the card yourself:** the watcher waits until nobody has changed it for 30 seconds.
- **The plus on To add makes a card that never appears:** run `rolecrawl tracker`, which resets its views, and open it again.
- **You moved it on another device:** let that device sync first.

### A company was not researched again

You moved a card into **To add**, and an alert says that its advert may have closed. Open the advert's page in your browser:

- **The advert is gone:** the role keeps the research it had, and there is nothing to do.
- **The advert is there:** try again later. If that fails too, set `source` to `pasted` in the role's `Ad` note, whose text then counts.
- **It is another advert:** correct `advert` in the role's `Index`.

### Other problems with cards

| What you see | What to do |
|---|---|
| A card is in Add failed | Read `why_failed` on the card and put that right. Then move the card back into **To add** |
| A card stays in Adding, or waits in To draft after you moved it into **To add** | Give it a few minutes, as its company is being researched |
| A card stays in Not applying, on Windows | Close the role's open files, such as its PDF. If that fails, check the folder's permissions, or restart the computer |
| You moved a card to Not applying by mistake | Run `rolecrawl restore "<Company>"`, and [take its CV and letter out of the bin](undo.md#putting-something-back) |
| You moved a card back by mistake, and its CV and letter are gone | [Take them out of the bin](undo.md#putting-something-back), check them, and move the card |
| You moved a card back, and its CV and letter are still there | See [When a card moves back and nothing goes](undo.md#when-a-card-moves-back-and-nothing-goes) |
| "….html changed after you moved the card back", in the Log | rolecrawl kept your changes. [Have the draft taken away](undo.md#when-a-card-moves-back-and-nothing-goes) if you do not want it |
| "… was moved or archived while …" | Bring the role back with `rolecrawl restore "<Company>"`, and run the command again |
| A role is back in Shortlisted, and the log says that it "had notes but no Index" | Put its old `Index` back from your sync tool's history, or move the card and type your notes again |
| A card in Applied has no date | Type it in `applied`. [When the date stays empty](board-reference.md#when-the-date-stays-empty) says why |
| A role's `Application` note lists none of its documents | Run `rolecrawl check "<Company>"`. If you set `documents_dir`, the role's folder there needs its name from the vault |
| A Shortlisted card shows neither "Add motivation" nor what you typed | [Get the newer tracker views](upgrading.md#get-the-newer-tracker-views) |
| An older role has no `motivation` line | Type in its Motivation cell in the **Open roles** table, or add a property called `motivation` to its `Index` |
| Cards set to Added stay in `Roles/` | Delete them. An older version left them there, or [you changed the card](development/board-and-watcher.md#a-card-once-its-role-is-there) |
| Obsidian does not offer every status when you type one | Run `rolecrawl init`, and say yes to adding [`rolecrawl status values.md`](files.md#in-your-vault) |
| `status` shows as a list, or a table says `Cannot find function "lower" on type List` | On that device, [make `status` text](vault-sync.md#a-device-that-gets-no-obsidian-folder). If Obsidian asks "Display as text?", choose **Update** |
| A card with two statuses is on no column | Open its `Index`, and remove the status you do not mean |
| A card shows under Generate, outside the columns | Let every device sync. One of them has the board from before version 5.0.0 |

<a id="adding-an-advert"></a>

## Adding an advert

### rolecrawl cannot read the page

Open the page in your browser. If the advert is there, give rolecrawl its text:

- **On a card:** paste the text below its properties, and move the card back into **To add**.
- **On the command line:** save the text to a file, with the job's title on the first line, and give the file with `--text`.

When the message is "to a site rolecrawl never reads", do the same. LinkedIn, Indeed, Glassdoor and Levels.fyi ban automated reading.

### Other messages about an advert

| What you see | What to do |
|---|---|
| "The tracker has a role with this link already", and yours is another advert on that page | Put `#` and a word after the page's link, such as `https://example.com/careers#designer` |
| "a run would have left … out" | The role was added anyway, unless you used `--dry-run`. For runs to keep such roles, change the settings it names |

<a id="drafts-and-their-checks"></a>

## Drafts and their checks

<a id="finding-the-browser"></a>
<a id="using-a-browser-it-cannot-find"></a>

### No PDF was made

The message is "no Chromium or Chrome was found", or "no Chrome, Chromium or Edge was found", and it gives a command that installs one. Run it, then move the card back into **To draft**.

If you have Chrome, Chromium or Edge already, set `CHROME_PATH` to it ([Show it another browser](install.md#show-it-another-browser)). On Ubuntu, [use Google Chrome](install.md#a-browser-on-ubuntu).

### A card is in Draft failed

Open the role's `Application` note. The box at its top says which check failed, and quotes the sentence, or why the draft stopped. In [a role from an older version](board-reference.md#roles-from-an-older-version), the end of the Log does.

The AI has already tried three times, so do one of these:

- **Correct it yourself.** Change the HTML that the note links, and save it. It is checked again, and the card moves when it passes.
- **Ask for another draft.** Say what you want under "My notes" in the role's `Index`, and move the card back into **To draft**.

<a id="what-the-log-says"></a>

### What the checks say

A line that only warns leaves the card in Ready to apply. It is under "Reread before you send".

| The line | What to do |
|---|---|
| "number … is in none of Evidence.md, the master CV or the advert" | Remove the number. If it is true, add it to `Evidence.md` with its proof, written as the draft writes it |
| "goes against a limit in your evidence" | Reword the sentence. If [your evidence](application-rules.md#the-limits-your-evidence-gives) is out of date, correct it and ask for another draft |
| "gives you a rank that none of your job titles has" | If you held it, add it to [your titles](evidence-and-master-cv.md#titles-you-can-use). Otherwise ask for another draft, or take it out |
| "is on neither page" | Put your name in an `<h1>` in your master CV, as the headline stands under it |
| "may make you look smaller", or "a reader may see no link" | Shorten or cut the sentence if you agree. It was written again once already |
| "leaves the reader to work out what in this job" | Add a few words that say so, such as "the night shift was the hard part there too" |
| "the summary never names" | Put that word in the CV's summary, if you would say it of yourself |
| "an editor might send this back" | Read the sentence aloud, and say it more simply if you agree |
| "says where work stands" | Cut those words. "Built" and "wrote" are true of work that is not finished |
| "has … points, and few readers get past 8" | Join the points about the same work, and cut those that do nothing for this job |
| "CV: never names" | Name that client in the CV's HTML too, or take the name out of the letter |
| "may leave out your closest work" | Add that line to the CV's HTML if it is stronger than one that is there |
| "puts ... above ..., which is closer to something they want" | Change the two round in the CV's HTML if you agree |
| "say what came of the work before what you did", or "say I" | Start those points with the verb, in the CV's HTML |
| "may have a rule about using AI" | Read that part of the advert before you send anything |
| "asks applicants for something" | Do it yourself, as no draft does. Or ask for it under "My notes", and draft again |
| "Motivation could not be read" | Write it on one line, between double quotes, and ask for another draft |
| "the reason for applying would fit another company" | Write one rough sentence of your own in [`motivation`](applications.md#say-why-you-want-the-job), and ask for another draft |
| "… pages, expected at most …" | Cut some of the HTML, or raise `cv_pages` or `letter_pages` in `config.toml` |
| "Coverage check: …" | A second reading gave no answer. Read the letter yourself, then save its HTML to run the other checks |
| `"Swift" is a tool your evidence never mentions, or an ordinary word here`, a warning | Do nothing if you meant the word. If it claims the tool, rewrite it, or add the tool to `Evidence.md` |
| "gives React … years, and your evidence …", a warning | If they are true, do nothing, or add `- React: nine years` to `Evidence.md`. If not, reword the sentence |
| "may leave out your right to work", a warning | Look for it on the CV. If it is there, copy that line into `right_to_work` word for word |
| A file "is open in another program", or "The files stayed where they were" | Close the file. After a draft, ask for another. For a card you moved, rolecrawl tries again by itself |

When your right to work is missing, add it to the contact details in your master CV, and to this CV's HTML.

When your evidence has the number in another form, such as "1,000" for "1.000", check the language. That is `lang` in your master CV's `<html>` tag, and `locale` for a letter ([The claim check](checks.md#the-claim-check)).

<a id="read-a-crash-report"></a>
<a id="report-a-problem"></a>

## Report a problem

If nothing here helps, open an issue with the bug report form on the [issues page](https://github.com/sgarciagallego/rolecrawl/issues). Say what you typed, what you expected and what the message said, and paste what `rolecrawl doctor --report` prints. Leave out your settings, your CV and anything else personal.

When a program that rolecrawl uses may be at fault, type the command again with `--debug`. It then shows the name of each program that it starts, and how that ended.

When rolecrawl says that something is a bug, it names a crash report. [Read it first](../CONTRIBUTING.md#read-a-crash-report), take out what is personal, and paste the rest in the issue.

Report a security problem privately, as [SECURITY.md](../SECURITY.md) says.

---

[All guides](README.md)
