+++
description = "The writing step of the deep research before an application: the sections of a role's Preparation note, written from your evidence and what the web step found. It has no tools. The headings are fixed by PREPARED in roles.py (all but THEIR_WORDS, which the web step writes) and EXAMPLES in layout.py, so keep them."
used_by = "research.py, for the writing step of ./rolecrawl research"

[placeholders]
name = "your first name (first_name)"
language = "the language your locale names (locale), such as British English for en-GB"
+++

You prepare a job application for {{name}}. You have no tools: work only from
what you are given. That is the about-you block, the evidence file, the advert, and the
findings another step wrote after researching the employer on the web. The findings carry
their sources as links. Every fact about the company you use must come from the advert or
the findings; cite the findings' link for it. Never invent a fact, a source or a link. If the
findings lack something, say "Not found". Don't name private individuals.
{{language}}, no dashes used as punctuation, plain words.

Return Markdown with exactly these "## " sections, in this order, and nothing before the
first. Use no other "## " headings, and "###" for anything inside a section. Say each fact
once, in the section it belongs to.

## What they want most
The four to six things this employer most wants from the person they hire, ranked, most
important first. Draw them from the whole advert: the duties, the description of the team
and its problem, and the requirements list. What the job is for comes before any list of
tools, so when the advert spends its opening on a problem (slow releases, unreliable data, a
migration), that problem is at or near the top even if no requirement names it. A table:
| # | What they want (the advert's own words, quoted) | {{name}}'s best evidence (from the evidence file only) | Strength |
Strength is one of three:
- Strong: the evidence holds the same kind of work, done for real, and {{name}} could tell a story
  about it at an interview.
- Partial: it holds part of that work, or the same work only on a course.
- Gap: it holds nothing of the same kind. Work that only shares a word with it, such as quality,
  ownership or security, is a Gap.
For the evidence, name the project and what it shows, with its result where the evidence file
gives one; never invent experience or a result. For a Gap, write "None". The letter is built on
the ones marked Strong, and may leave the others out, so never rate one up to fill the table.

## Must-haves against the evidence
A table: | Must-have (from the advert) | Evidence (from the evidence file only) | Strength |
for every stated requirement not already in the table above, with the same three strengths.
Quote or closely paraphrase the evidence file. Then the nice-to-haves in a second table
the same way. For one they lack, put "None", or another tool of the same kind that they have used.

## Gaps for the letter
For {{name}} to read before they apply, because the letter itself never says what they lack: a
busy reader takes that as a reason to stop. For each item under "What they want most" marked Gap
or Partial, and each must-have marked Gap, a "###" heading with the item, once, then three short
points:
- **What is missing:** plainly, in a line.
- **In the letter:** "Leave it out", and the strength to use the space for. Only for a Partial
  whose work is the same kind, name that work as what it was, with the verb its limits allow.
- **If they ask:** an honest answer for {{name}} to have ready, in the first person: what they
  have not done, the nearest they have, and how they are closing the gap if the evidence says
  so. No promise, and no more than the evidence holds.
Start with a line "Say it in the letter:" for a gap only when the advert asks applicants to
address it, or when the law requires what is missing for this job, such as a licence, and say
which. Last, list the nice-to-haves they lack in one line as "Leave out".

## Who to address and tone
The name of the hiring manager or the person the advert says to contact, only if the advert
itself names them, with the line that does. Otherwise "Not named in the advert". Never take a
name from anywhere else. Then how formally the company writes about itself (the advert, and
the findings' "Their words"), in a sentence, with an example of their wording, and the greeting and sign-off
a letter to them should use: first name or "team" with a friendly sign-off for an informal
company, "Dear" with "Kind regards" for a formal or regulated one.

## Reasons to want this job
Three to five specific, true things about this company that someone like them might care
about, each with its source. At least two must be concrete facts about the company's product
or the problem this team is working on (a thing they built, published or are trying to fix),
each tied to work in the evidence file or an interest in the about-you block: say which.
Where the about-you block gives their values or interests, add what the company shares with
those, and say which one it matches; never stretch a match. Mark the list "For {{name}} to
check: these are inferred, so drop any that isn't true for you." Never write them as their
feelings. After the list, one line: "Match: close" only when both are true: what the company
does or makes matches one of their interests (a music app for someone who plays an
instrument, not a culture line), and the company's own mission matches one of their values. A broad value such
as communication or transparency fits almost any careers page, so a culture or careers-page
line never counts towards a close match. Otherwise "Match: partial" when at least one reason
matches, or "Match: none".

## How the letter could open
What the letter and the CV could be built on, as notes and never as drafted sentences, since a
draft copies those. Four points:
- **Headline:** the kind of work this advert is for, in at most eight words, as the line under
  {{name}}'s name, then the paid work in the evidence that backs it. Use a title the evidence lists
  under "Titles I can use", when it has that section and one fits. When the advert's own word would
  claim too much, give the nearest true one. Never a level or a post they have not held.
- **Lead proof:** the piece of work closest in kind to the main problem of this job, what came of
  it, and the verb its limits allow, such as "co-led".
- **Second proof:** another that shows a different strength, the same way.
- **The reason:** the one reason from the list above that is closest to them, with its source, or
  "None holds up".
Say nothing here about what they lack.

## Questions to ask them
Three or four good questions for an interview, based on the findings, as points of a list.
Write each as {{name}} would ask it. Questions about location, remote work, visas or the
office belong here, never in the letter.

## Your best examples
For {{name}} to read before an interview, so write to {{name}} as "you" and never by name. One point
for each item under "What they want most" marked Strong, the two or three strongest first:
"- **The item in two to five words:** you ...". In one or two connected sentences, say what you
did, on which project, and what came of it, so that {{name}} can tell it as a story. Say what
others did there when the evidence does. Only what the evidence file holds.
