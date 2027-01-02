<!-- Diátaxis: explanation -->
# 0099. A late approval moves no tag back

## Status

Accepted, 2027-01-02

## Context

Since [0088](0088-ask-again-for-a-mac.md), a release waits up to 30 days for the maintainer to approve its package and its image. Two things can go wrong in that time, and neither shows:

- **An older image can be approved after a newer one.** `publish-image.yml` gave each image the tags `<major>.<minor>`, `<major>` and `latest` whatever had come since. So `latest` went back to the older version, and a server that pulls it went back too.
- **An approval can be forgotten.** The release is then on GitHub with its notes, and cannot be installed.

Docker's own action for tags works them out from one tag, and does not know of the others. It takes an `enable` for each tag, and `latest` can be set to true or false ([docker/metadata-action](https://raw.githubusercontent.com/docker/metadata-action/master/README.md)).

## Decision

**1. Only the latest release moves the tags that others share.** Just before the push, `publish-image.yml` asks GitHub which release is the latest. Any other release gets the tag of its own version, and nothing more.

**2. The weekly dependencies audit looks for a release that was never published.** It looks once the latest release is 3 days old. A version that is not on PyPI is a finding, and so is an image that is not in the registry. Three days leave time for an approval, and a release seldom waits longer.

### Rejected

| Option | Why not |
|---|---|
| Refuse to publish an older release's image | Someone may have pinned that version, and the package of it is published either way |
| Compare the version with the tags in the registry | It needs the order of versions worked out by hand. GitHub says which release is the latest |
| A finding as soon as a release is made | Each release made just before an audit would be one |

## Consequences

- An approval can be given in any order, for a release made from this change on. GitHub runs the workflow as the release's own tag has it, so an older one that still waits moves `latest` as before. Reject it, then run `publish image` by hand with its tag.
- GitHub counts a new release as the latest unless told otherwise. So a patch for an older major version has to be published as not the latest. There are none today.
- When the newest release waits for its approval, `latest` stays at the one before it that was approved in time.
- To publish an older release's image again by hand moves no tag but its own.
- Only a release on GitHub shows that the workflow does this. A test compares the workflow with the rule.

It was checked against the checklists for [code](../checklists/code.md), [contributing](../checklists/contributing.md), [documentation](../checklists/documentation.md), and [dependencies, workflows and releases](../checklists/dependencies-and-releases.md).
