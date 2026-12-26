<!-- Diátaxis: explanation -->
# 0086. Headings without emojis

## Status

Accepted, 2026-12-26.

## Context

[Decision 0019](0019-documentation-that-stands-on-its-own.md) put one emoji before each `##` heading, as decoration ([#566](https://github.com/sgarciagallego/rolecrawl/issues/566)). Someone who listens to a page pays for it:

- **The name of the emoji comes first.** GitHub sends it as part of the heading's text. We gave headings to eSpeak NG, a voice that screen readers use. It said "compass Choose a way", "children crossing Every day" and "receipt Fill in your evidence". NVDA has a setting for [reading emojis by their names](https://raw.githubusercontent.com/nvaccess/nvda/master/user_docs/en/userGuide.md) too.
- **Headings are how most of them find their way.** In [WebAIM's survey](https://webaim.org/projects/screenreadersurvey10/) of people who use a screen reader, 72% begin a long page with its headings.
- **The name rarely helps.** A receipt says nothing about evidence.

We found no study of emojis in headings, for or against. [Wayne State University](https://accessibility.wayne.edu/news/using-emojis-53459) advises putting an emoji at the end of a sentence, so that it does not interrupt. uv, whose arrangement of guides ours follows, has none in its headings.

## Decision

**We will have no emoji in any heading** of the README, the guides, the pages for contributors or GitHub's templates. The changelog and the code of conduct keep theirs, as we do not write them by hand.

**We will keep every anchor that is there.** They were added because an emoji changes a heading's address. Released versions of rolecrawl print some of them, and PyPI needs those in the README. A new heading needs none, but for the two kinds that [the rule](../documentation.md#headings-and-their-addresses) names.

We rejected:

- **The emoji after the words.** It is heard last then, but still heard, and it still says nothing.
- **Hiding it from screen readers.** That needs HTML in every heading, and we have not checked that GitHub keeps it.

This is an Ask change, as it changes a convention. It was checked against the [documentation](../checklists/documentation.md), [contributing](../checklists/contributing.md) and [code](../checklists/code.md) checklists.

## Consequences

- A heading is heard, listed and searched for by its own words.
- Someone who looks at the page loses a splash of colour beside each part. The words and the pictures stay.
- An address with the emoji's hyphen, such as `#-quick-start`, no longer goes to its part. It still opens the page. Ours never used them.
- A user has nothing to do.
