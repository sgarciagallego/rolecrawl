<!-- Diátaxis: explanation -->
# 0085. The warning before the step

## 🚦 Status

Accepted, 2026-12-26.

## 🧩 Context

Decisions [0083](0083-guides-that-stand-on-their-own.md) and [0084](0084-guides-arranged-by-kind.md) put what a step needs on its page, and made the page easier to find. Neither asked what somebody takes in who only skims it ([#564](https://github.com/sgarciagallego/rolecrawl/issues/564)).

So two AI agents read the guides as pictures of what GitHub shows. One played an office worker on Windows who had never programmed. The other compared what the headings, the bold words and the first words of all 38 pages say with what the full text says. A third looked for studies of how people read. They found:

- **A cost or a warning often came after the command.** The guide for a server gave the command that starts a run, and then said that it costs money.
- **A summary said more than was true.** "What you typed stays" stood at the top of a page on which a corrected letter goes to the bin.
- **A figure had lost its unit.** Seven AIs cost "about $5" or similar, and only the top of a long page said that this is for a day.
- **The way without code came last,** after five steps in the code of a web page.

The best-supported finding in the studies is that people learn better when what belongs together stands close together. One review of [58 comparisons with 2,426 people](https://eric.ed.gov/?id=EJ1186641) found it, and so did one of [50 studies](https://eric.ed.gov/?id=EJ747512). In a third study, of 120 people, the first screen got [57% of the time](https://www.nngroup.com/articles/scrolling-and-attention/) spent on a page. None of them was about people who look for a job, or about pages on GitHub. That a warning should come first is our own judgement.

## 🎯 Decision

**We will put a cost, a warning or a need before the command that it is about.** [Steps that stand on their own](../documentation.md#steps-that-stand-on-their-own) has the rule.

**We will begin with the way that needs no code,** where there is one.

**We will write bold words that are true when read alone,** and give each figure its unit where it stands.

**We will keep the limits on words as they are.** We found no study that gives a number for a page, a list or a table cell, so ours stay our own judgement.

We rejected:

- **Shorter pages as an aim.** Where text was cut, it repeated another page or was for contributors. We found nothing that says how long a guide should be.
- **A test for the new rules.** No test can tell a warning from another sentence. The documentation checklist and a reader who has not seen the page have to.

This is an Ask change, as it changes a convention. It was checked against the [documentation](../checklists/documentation.md) and [contributing](../checklists/contributing.md) checklists.

## 📈 Consequences

- Someone who copies the commands from top to bottom passes the warnings first. We went through every guide for them, and may have missed some.
- Whoever changes a guide has one more thing to look at, which nothing checks for them.
- The evidence has a limit. The two readers were not people, and one of them read each page once.
- A user has nothing to do.
