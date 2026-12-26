<!-- Diátaxis: explanation -->
# 0087. A note that the file list leaves out

## Status

Accepted, 2026-12-26.

## Context

Obsidian offers a value for a property only once a note in the vault has it. So `Status values.md` holds every status ([0042](0042-a-card-moved-back-undoes-the-work.md)). Nobody needs to open that note, yet it stands beside the board in the file list ([#569](https://github.com/sgarciagallego/rolecrawl/issues/569)).

Four ways to hide it were tried in Obsidian 1.16.2, in a vault made for the trial. That vault had roles at three of the 13 statuses:

| Way | In the file list? | Statuses offered |
|---|---|---|
| As it was | Yes | 13 |
| Obsidian's Excluded files setting | Yes | 3 |
| A name that starts with a dot | No | 3 |
| A CSS rule for its row in the file list | No | 13 |

A row in the file list has the path of its file, and nothing from inside it. So a rule can go by the name alone, and would also hide a note of your own called `Status values.md`.

## Decision

**We will hide the note with a rule in the `job-tracker` snippet,** which rolecrawl already puts in the vault.

**We will call it `rolecrawl status values.md`,** a name that nobody gives a note of their own.

**We will rename only a note that rolecrawl wrote,** which it knows by a sentence in it. `init` asks first, and `tracker` does it with the rest of the board. What you wrote in the note goes with it. When it lacks a status it is written again, and a copy of it goes to the backups. A note that the system cannot open stops the step, so that a second is never written beside it.

[The files in the vault](../board-and-watcher.md) has the rules. We rejected:

- **A setting to leave the note out.** Without the note, Obsidian offers only the statuses that roles have.
- **The statuses in `Status.md`.** People read that note, and Obsidian would show its warning about the property's type there.
- **The tracker's folder in the rule.** The snippet would differ from vault to vault, and rolecrawl could no longer tell one you changed from its own.

This is an Ask change, as setup asks a question. It was checked against the [code](../checklists/code.md), [settings](../checklists/settings.md), [vault writes](../checklists/vault-writes.md), [board, notes and alerts](../checklists/board.md), [terminal output](../checklists/terminal-output.md) and [documentation](../checklists/documentation.md) checklists.

## Consequences

- The note shows where the snippet is off, on a device that does not sync `.obsidian`, and with a snippet you changed yourself.
- Search and the quick switcher still find it.
- The rule rests on names inside Obsidian that its help does not give. If they change, the note shows again and nothing else happens.
- Nobody has tried it on a phone.
- Someone who upgrades answers two questions in `init`. Nothing stops until they do.
- Going back to an earlier version needs [one rename](../../upgrading.md#go-back-to-an-older-version), or there are two notes. Then `init` and `tracker` say which one to delete.
