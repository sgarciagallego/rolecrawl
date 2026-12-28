<!-- Diátaxis: explanation -->
# 0092. The folder in your vault is called Rolecrawl

## Status

Accepted, 2026-12-28

## Context

Setup makes one folder in the user's vault, for the board, the notes on roles, the evidence and the master CV. It is called `Job search`, and the setting `tracker_folder` can name another. Setup never asks for the name ([0090](0090-setup-in-pages.md)), so nearly everyone gets the default.

The name does not say which program made the folder. Somebody can well have a `Job search` folder of their own, in a vault or on a desktop. rolecrawl would then put its files among theirs.

Established tools name the folder they make after themselves:

- **Readwise,** which writes notes into an Obsidian vault as rolecrawl does, puts them in [`Readwise`](https://raw.githubusercontent.com/readwiseio/obsidian-readwise/master/src/main.ts).
- **Zotero** keeps its library in [`Zotero`](https://www.zotero.org/support/zotero_data), in the home folder.

Not all do. Obsidian's Web Clipper names its folder after what is in it, [`Clippings`](https://raw.githubusercontent.com/obsidianmd/obsidian-clipper/main/src/managers/template-manager.ts).

A new default must not move anyone's board. Setup writes `tracker_folder` into `config.toml`, so those setups keep their name. A `config.toml` written by hand can leave it out, and then follows the default.

## Decision

**We will call the folder `Rolecrawl` in a new setup.** It has a capital letter, as `Roles` and `Archive` inside it do. The program keeps its small letter everywhere else.

**An earlier setup keeps the folder it has:**

- With `tracker_folder` in `config.toml`, nothing changes.
- Without it, a `Job search` folder in the vault goes on being used. `keep_old_tracker` in `settings.py` does this for `Job Scout`, an earlier default, and will look for both. Once `Rolecrawl` has a `Roles` folder, that one is used, as a sync can leave the old folder behind.
- The next `rolecrawl init` writes the folder it found there into `config.toml`. The board then stays in it on another computer too, before the vault has synced.
- A watcher that started while the vault was away looks for the folder again once it is back.
- A first setup in a vault where rolecrawl's `Roles` folder is already in `Job search` goes on with that folder. Otherwise somebody who sets up again would get a second, empty board.

**A vault that would put `Rolecrawl` in rolecrawl's own folder is refused.** On macOS and Windows, `Rolecrawl` and a clone called `rolecrawl` are usually one folder.

**The name will be written once,** as the default in `SETTINGS`. Today `questions.py` repeats it three times.

**Words that are not the folder's name stay.** `Job search tracker.base` is the board's name from before 5.1.0, and is still found. The title of an old run note stays too.

We rejected:

- **Renaming the folder for the user.** A rename from outside Obsidian does not update the links and embeds, as [0018](0018-tracker-file-names-and-no-title-headings.md) found for the board.
- **`rolecrawl`, with a small letter.** It is how the project writes its name, but would be the one folder there without a capital.
- **A question about it in setup.** The default suits nearly everyone, and the setting is there for the others.

This is an Ask change, as it changes a setting. It was checked against the [settings](../checklists/settings.md), [code](../checklists/code.md), [documentation](../checklists/documentation.md) and [vault writes](../checklists/vault-writes.md) checklists.

## Consequences

- The folder says whose it is, and is unlikely to meet one the user made.
- `Rolecrawl` says less about what is inside than `Job search` did. The board in it is still called `Tracker`.
- It is not a breaking change, and nobody has to do anything. Someone who wants the new name follows [Rename or move the tracker folder](../../operations.md#rename-or-move-the-tracker-folder). That guide now names `evidence_file` and `master_cv` too, which point into the folder since 5.20.0.
- The guides will say `Rolecrawl`, while earlier setups have `Job search`. [Settings](../../configuration.md#files-and-folders) and [Where your files are](../../your-files.md#where-they-are) will say so once each.
- Two earlier names need support until a major release.
- The README, fourteen guides, the settings template and its schema name the folder, and change with it.
