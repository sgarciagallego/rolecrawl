<!-- Diátaxis: explanation -->
# 0084. Guides arranged by kind

## 🚦 Status

Accepted, 2026-12-26.

## 🧩 Context

[Decision 0083](0083-guides-that-stand-on-their-own.md) put what a step needs on the page of the step. It left open whether someone finds that page ([#559](https://github.com/sgarciagallego/rolecrawl/issues/559)).

So an AI agent that had never seen the guides was given 24 questions that a job seeker might ask. It could only follow links, as on GitHub. The first page it opened had the answer to 15, further pages to five more, and four had no full answer. What went wrong had few causes:

- **Pages to look things up in stood among the guides.** Settings, the rules for a draft and the checks competed with the guides on the same subject.
- **Titles said the same thing.** "Customising" and "Configuration" could not be told apart.
- **The page for changing the search had no pay in it,** and showed no way to ask for part-time work.
- **The way to the board on a phone** was under "On a server".

Most projects that we looked at keep the two kinds apart:

- **uv** has Getting started, Guides, Concepts and Reference, with the settings, the commands and the places of files in Reference ([its contents](https://raw.githubusercontent.com/astral-sh/uv/main/mkdocs.yml)). One page lists what uv can do, by task, with the guide for each ([features](https://raw.githubusercontent.com/astral-sh/uv/main/docs/getting-started/features.md)).
- **borgmatic,** which also runs on a schedule from a settings file, has a folder of how-to guides and one of reference ([its docs](https://github.com/borgmatic-collective/borgmatic/tree/main/docs)).
- **beets** has guides, then reference ([its contents](https://raw.githubusercontent.com/beetbox/beets/master/docs/index.rst)).
- **Django** goes by subject, with pages of every kind under each ([its contents](https://raw.githubusercontent.com/django/django/main/docs/index.txt)).

The number of pages was not the trouble. We have 37, and uv and borgmatic have more.

## 🎯 Decision

**We will follow uv: guides first, then pages that explain, then pages to look things up in.** The guides keep their groups by what the reader is doing. "Understand it" is uv's Concepts, and "Look it up" its Reference. What is sent, the sources and the limits are reference pages that stand in "Understand it", as people read them to know rolecrawl. [The contents page](../documentation.md#the-contents-page) has the rules, and a test holds the groups to them.

**We will start the contents with a table of what people want to do,** as uv's features page does.

**We will leave Fixing problems and Alerts among the guides,** though uv has its troubleshooting in Reference. The reader found both on the first click where they are.

**We will write a missing answer on the page that people open first,** or link to it from there.

**We will name a page by what only it has.** Configuration is now "Settings", and Customising is "Changing the prompts and lists".

We rejected:

- **Folders for each kind,** as uv has. The installed program and people's own settings files link to pages by address, and GitHub sends nobody on from a page that moved.
- **A website with search.** [Decision 0062](0062-guides-that-people-can-scan.md) turned it down, and nothing here needs one.
- **A glossary,** as Vue has. The words that the reader did not know were better explained, or replaced, where they stand.

This is an Ask change, as it changes a convention. It was checked against the [documentation](../checklists/documentation.md), [contributing](../checklists/contributing.md) and [code](../checklists/code.md) checklists.

## 📈 Consequences

What fresh agents found on the first page they opened, under the same rules:

| Questions | Before | After |
|---|---|---|
| The 24 that the changes were made for | 15 | 20 |
| 18 more, written before any page changed | 10 | 10 |

**So the arrangement alone made nothing easier to find, and nothing harder.** What helped with the 24 was writing the answers that were missing, on the page where the reader had looked first. The 18 showed more such gaps, which were filled after this count.

- Every old link still works, as no page moved and no anchor went.
- A new page has a place by its kind, which settles where it goes. A page that is both kinds has to be split, or named in the test with a reason.
- The table at the top repeats some of what the groups say, so a page that is renamed changes in two places. The test of links finds one that is missed.
- The evidence has a limit. One agent took each list once, and an agent reads more patiently than a person.
- A user has nothing to do.
