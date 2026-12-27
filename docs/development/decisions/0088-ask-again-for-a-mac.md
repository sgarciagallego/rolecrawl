<!-- Diátaxis: explanation -->
# 0088. Ask again for a Mac, and approve each release by hand

## Status

Accepted, 2026-12-27. It changes part of [0032](0032-macos-tests-are-optional-for-merging.md) and [0072](0072-every-run-on-main-finishes.md), which both rejected a workflow that asks again.

## Context

GitHub often has no Mac free for `Tests on macos-latest`. After about 15 minutes it cancels the job before its first step, and marks the commit as failed though nothing was tested. Since [0072](0072-every-run-on-main-finishes.md) no push stops a run on `main`, and want of a Mac is what is left. Of the 49 runs on `main` that followed it on 26 December 2026, 10 were marked as failed. In all 10, only a Mac was missing.

A job that is run again counts by its latest try. Other projects have a workflow that asks again:

| Project | Tries | Runs that found no Mac at first | Had one at a later try |
|---|---|---|---|
| [unordered_dense](https://github.com/martinus/unordered_dense/blob/main/.github/workflows/rerun-unacquired.yml) | 4 | 26 of 57 | 18 |
| [OpenAlgo](https://github.com/marketcalls/openalgo/blob/main/.github/workflows/ci-runner-retry.yml) | 3 | 55 of 213 | 32 |

Asking needs a token with `actions: write` ([GitHub](https://docs.github.com/api/article/body?pathname=/en/rest/authentication/permissions-required-for-github-apps)). That is why 0072 rejected it. The token can also start a workflow as an older tag has it, and the ones that publish build whatever they are told to. Someone who got hold of it could publish code that nobody merged. 0072 named what would close this: an approval by hand for each release.

GitHub has that as a setting. A job that names an environment waits until one of its required reviewers approves it ([GitHub](https://docs.github.com/api/article/body?pathname=/en/actions/reference/workflows-and-actions/deployments-and-environments)). The setting belongs to the environment and not to the workflow's file. So it holds for every older tag whose workflow names one, as all those of `publish-package.yml` do.

## Decision

**1. We will have the maintainer approve each release before it is published.** `publish-package.yml` waits in the environment `pypi`, and `publish-image.yml` in `ghcr`. The files on the GitHub release follow the package. Both have the maintainer as a required reviewer. The token cannot approve, as that takes a named reviewer and another permission, and it cannot change the setting.

**2. We will block the action `docker/login-action` in the repository's settings.** The copies of `publish-image.yml` in older tags name no environment. Since 5.0.1, the job that can publish also runs a script from whatever it is told to build. Every one of those copies logs in to the registry with that action. A repository can block an action by name ([GitHub](https://docs.github.com/api/article/body?pathname=/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository)), and a block "is evaluated last, overriding any other policy" ([GitHub](https://github.blog/changelog/2025-08-15-github-actions-policy-now-supports-blocking-and-sha-pinning-actions/)). So none of them can run, whoever starts it. The workflow on `main` logs in with Docker's own command.

**3. We will ask GitHub again when want of a Mac is all that failed a run.** `ask-again.yml` starts when CI fails, and `scripts/ask_again.py` holds the rule. The tests wait for a Mac up to four times.

**4. A failure on a Mac is never run again.** The script asks only when every job that did not pass is optional, was cancelled and has no steps. If an earlier try of that run failed on a Mac, it does not ask either. So that mark stays.

**5. When no Mac came in four tries, the job is skipped.** The script asks once more, and the job's `if:` in `ci.yml` skips it. GitHub then shows what happened: nothing was tested. A person who runs it again always gets the tests.

**6. The token never meets code that was not merged.** GitHub takes the workflow and the script from `main`, whatever branch CI ran on. The script reads what GitHub says about jobs, and downloads nothing else.

**7. The workflows that publish build only from a tag.** They read `refs/tags/` alone, so a branch or a pull request can never be named by mistake.

**8. The weekly repository audit checks the approvals.** The rest of this decision relies on a setting that an admin can change with no commit to show it. So it is a finding when an environment asks nobody, or anyone but the maintainer. GitHub shows the block only to an admin, so the quarterly review checks it with `--admin`.

[Approve a release](../releases-and-ci.md#approve-a-release) has the steps, and [When the tests fail on macOS](../releases-and-ci.md#when-the-tests-fail-on-macos) says what each result means.

### What an approval does not cover

**The files on a GitHub release.** The copies of `publish-package.yml` in older tags attach them without waiting. The token could start one, and some early copies replace the files that are there. They are built from that release's own tag, so nothing that was not merged can get in.

**What else the token can do.** `actions: write` also lets it cancel runs, delete them with their logs, and switch a workflow off. The weekly audit is one that it could switch off. None of this publishes or changes code, and the Actions page shows a workflow that is off.

### Rejected

| Option | Why not |
|---|---|
| Leave the mark, as 0072 does | Whoever looks has to open each run to learn that nothing failed |
| `continue-on-error` on the job | The job still marks the commit as failed, and a real failure would no longer fail the run |
| Skip the job after the first try | More commits would go untested on macOS |
| Ask without a limit | In a bad hour, each run would ask up to GitHub's limit of 50 |
| The approval alone | The older copies would still publish an image without asking |
| A new name for `publish-image.yml` | GitHub needs the file on `main` for its button. But "Once a workflow has run at least once, you can dispatch it against any branch or tag via the GitHub API" ([GitHub](https://docs.github.com/api/article/body?pathname=/en/actions/reference/workflows-and-actions/events-that-trigger-workflows)) |
| One approval for both | It needs one workflow in place of two, and a failed image would hold up the package |
| Macs with an Intel processor | 0072 says why |

## Consequences

**What becomes easier.** A mark on `main` means that a job failed, and more commits are tested on a Mac. No package and no image is published without a person, whoever or whatever started the workflow.

**What becomes harder:**

- Each release takes two approvals, one for the package and one for the image. Until then the release is on GitHub with its notes and source code, and nothing to install. After 30 days without one, GitHub ends the wait.
- A security fix waits for the maintainer too.
- No workflow here can use `docker/login-action`, which most guides to publishing an image give. A test refuses it, as the workflow would fail.
- The copies of `publish-image.yml` in older tags cannot be run by the maintainer either. An image is rebuilt with the workflow on `main`, which takes any tag from 5.0.1 on.
- A commit without a mark no longer says that a Mac ran the tests. The job shows as skipped when none did. The audit still reports 15 days without a result, and a release still asks for a look.
- A commit is marked for a moment between tries, and pending for up to an hour when no Mac comes.
- If a newer push arrives in the second between the script's look and its request, the older run could stop the newer one. A pull request then needs its run started again by hand.

**What only GitHub can show.** A workflow of this kind starts only from `main`, and an approval is asked for only at a release. So neither can be tried in full on a branch. The block can, by starting an older copy with a tag that does not exist, which publishes nothing either way. Without the block, it fails as it checks the tag out. With it, the job has to stop before that step, as a later step runs code from the tag. GitHub does start the workflow again after a run that it asked for: unordered_dense has third and fourth tries, asked for with the same token.

It was checked against the checklists for [code](../checklists/code.md), [contributing](../checklists/contributing.md), [documentation](../checklists/documentation.md), and [dependencies, workflows and releases](../checklists/dependencies-and-releases.md). Nobody who uses rolecrawl has to do anything.
