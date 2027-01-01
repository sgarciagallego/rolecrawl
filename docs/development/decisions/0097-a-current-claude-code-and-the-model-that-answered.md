<!-- Diátaxis: explanation -->
# 0097. A current Claude Code in the image, and the model that answered in the log

## Status

Accepted, 2027-01-01. The maintainer approved both parts in conversation that day, and delegated the acceptance of this note.

## Context

A model setting can hold a short name, such as `opus`. Claude Code turns it into a model, and each version of Claude Code can turn it into a newer one. On a desktop, Claude Code updates itself or comes with the system's updates. The image for a server holds a copy of its own, and that copy is as old as its pin ([issue 664](https://github.com/sgarciagallego/rolecrawl/issues/664)).

**The pin moves by hand.** The version and two hashes are `ARG` lines in the `Dockerfile`, which Dependabot cannot read. An audit speaks up once the pin is 30 days behind. A new model can come out in that time, and then `opus` is one model on a desktop and an older one on a server.

**Nothing shows it.** The log of a draft does not say which model wrote it. The settings say `opus` on both computers.

How established tools do this:

- **npm** keeps the version and a hash of every package in a lock file, those for other systems included ([package-lock.json](https://docs.npmjs.com/cli/v11/configuring-npm/package-lock-json)).
- **Dependabot** updates an npm lock file by running npm itself, with `npm install <package>@<version> --force --ignore-scripts --package-lock-only` ([its source](https://raw.githubusercontent.com/dependabot/dependabot-core/main/npm_and_yarn/lib/dependabot/npm_and_yarn/file_updater/npm_lockfile_updater.rb)). Run by hand with npm 11 and npm 12, that command moved Claude Code's package for every platform, with its hash. GitHub's documentation does not say that it covers packages for other platforms.
- **commitlint** lets a line of a commit be over 100 characters when it holds a link ([rules](https://raw.githubusercontent.com/conventional-changelog/commitlint/master/docs/reference/rules.md)). `scripts/check_commit_msg.py` follows commitlint and lacks that exception. Dependabot's first line for Claude Code has 101 characters, so the required check would refuse its pull request.

## Decision

**We will pin Claude Code in an npm lock file,** `deploy/claude-code/package-lock.json`. The installer reads the version and the hash from it, and still refuses a file that does not match. It fetches the package itself, so no npm goes in the image.

**Dependabot will propose a newer version each week,** 7 days after its release, as for every other pin. Its commits start with `fix`, where the others start with `build` or `ci`. So release-please makes a release, and the new version reaches a server. The maintainer still merges the update and approves the release.

**We will let two kinds of long line through in a commit,** as commitlint does. One holds a link, and the other is a trailer with an email address. This loosens a check. Without it, none of these updates could merge.

**The log will name each model that answered for a draft.** The name comes from the answer itself. Codex gives none, so the log then says nothing. A name taken from the settings would hide the very fault that the line is there to show. Claude Code lists the models it used in `modelUsage`, and that list can hold one that only helped. So the name is read from Claude's last message, which is the answer.

We rejected:

- **Full model names as the default,** such as `claude-opus-5-5`. They go out of date in the settings of every user, and someone has to notice.
- **The latest Claude Code at each build.** Nobody would have reviewed it, and two builds of one release could differ.
- **Claude Code updating itself in the container.** The program would change with no release, and with no hash checked by this project.
- **Renovate,** which can read an `ARG` line. Dependabot is here already.

This was checked against the checklists for [dependencies, workflows and releases](../checklists/dependencies-and-releases.md), [prompts](../checklists/prompts.md), [terminal output](../checklists/terminal-output.md), [code](../checklists/code.md) and [contributing](../checklists/contributing.md).

## Consequences

- A server that runs the latest image is a week or two behind Claude Code's newest version. The time that the merge and the release wait comes on top.
- There are more releases, up to one a week, and each waits for the maintainer's approval.
- A new version can change what `sonnet` or `opus` means with no change to the settings. That is the aim, and the log then shows it.
- `deploy/claude-code/` is an Ask path, as `requirements/` is. Dependabot's own pull requests are exempt from the change rules.
- A pull request builds the image for amd64 alone. So a wrong hash for arm64 is first seen when a release is built, which then stops before it publishes.
- What Claude Code is given was checked by hand on one version. With the version moving weekly, that check is part of the quarterly review.
- Nobody who runs rolecrawl has to do anything.
