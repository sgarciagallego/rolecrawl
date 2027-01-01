<!-- Diátaxis: explanation -->
# 0096. Drafts that claim enough

## Status

Accepted, 2027-01-01. It changes part of [0036](0036-drafts-keep-to-the-limits-in-the-evidence.md) (where a limit stands) and of [0037](0037-short-summaries-and-a-page-limit.md) (what sets a CV's length). It changes part of [0038](0038-letters-as-connected-prose.md) (the suggested openings) and of [0040](0040-letters-that-make-the-case.md) (the opening, the nearest work, and the length).

## Context

The drafts were checked in one direction only. The separate reading looks for claims that are too big, and for wants left unanswered. It never looks for a claim that is too small, or a link that does not hold. Anthropic says of such checks: "One-sided evals create one-sided optimization" ([evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)). Four faults came of it, each of which the code or a prompt asked for:

- **One label for every job.** Both prompts opened with the `candidate` setting, so a person who does three kinds of work was given one name for all of them. The CV had no place for a title under the name.
- **Links that do not hold.** The opening had to set the work "beside one fact the advert gives". All three example letters did so. A want left out failed the draft unless it was rated a gap, and the reading took "the nearest thing" as an answer.
- **Confessions.** A limit had to stay "wherever that work is used", so letters said who else did the rest and what was not launched yet.
- **Work that never arrives.** The CV kept to the master CV's own points, and nobody asked whether the evidence held something closer to this job.

What people who hire say:

- A first look at a CV takes "ten to twenty seconds", at names, companies and job history ([Michael Lopp](https://randsinrepose.com/archives/a-glimpse-and-a-hook/)). So the line under the name, and the work, have to come early.
- Titles "are typically not standardized" ([Holloway](https://www.holloway.com/g/technical-recruiting-hiring/sections/how-to-read-a-resume)). So a true name for a kind of work is no false claim. A past job title, or a level, is a fact that an employer can check.
- "Cite a couple of examples" ([MIT](https://capd.mit.edu/resources/how-to-write-an-effective-cover-letter/)). "A sharp, 3-paragraph cover letter beats a 1.5-page essay every time", and the bad one is "a list of everything the job post mentions" ([Checkly](https://www.checklyhq.com/blog/how-to-write-a-cover-letter/)). PostHog: "Five to ten sentences is fine" ([its newsletter](https://newsletter.posthog.com/p/how-to-get-a-job-at-a-startup)).
- "Drawing attention to your weaknesses" is a mistake ([Prospects](https://www.prospects.ac.uk/careers-advice/cvs-and-cover-letters/cover-letters)).

We found no controlled study of headlines or of the shape of a letter for salaried jobs. This is the judgement of people who hire, and they disagree on details.

## Decision

**A headline for each job.** The AI that writes the letter also chooses a headline: the kind of work this advert is for, which paid work in the evidence backs. It uses the titles under "Titles I can use" in `Evidence.md` when that section is there. Code puts the line under the name in both documents. It takes the place of an element with the class `headline`, if the master CV has one. The CV is given the headline that was chosen, so the two agree. Past job titles never change. `candidate` is no longer in the drafting prompts.

**The opening names no fact from the advert.** It says who the person is, the role, and their strongest true proof for it, in either order. A fact about the company belongs with the reason for applying. The example letters are new. No two of them start, give the reason and end in the same way.

**A link has to hold.** Work answers a want only if it is the same kind of work, and a stranger who is told what it answers agrees at once. "Tell me more" has to lead to a real story too. The letter then says in a few plain words which part of the job the work speaks to. A reader with many letters does not work that out. Otherwise the want is left out. One left out fails a draft only when the research rated it Strong, and the reading quotes the line of evidence that answers it.

**A limit sets the verb.** "Co-led", "built" and "built the interface of" are true and complete. No clause about the rest is added. A limit on a figure, or on how far the work reached, stays beside it in a word or two. Without it a true figure claims more, such as one that is an estimate. Every check on claims stays as it is.

**The reading looks both ways.** It is also given the advert and the headline, and reports:

| It reports | What counts |
|---|---|
| A link that does not hold | The sentence is in the letter |
| A statement that makes the writer smaller than the evidence does | The statement is in that document |
| A headline that the advert or the evidence does not support | The words that show it are there |
| Evidence closer to a want than anything on the CV | The line is in the evidence, and not on the CV |
| A point of the CV that stands below a weaker one | The CV has both, in that order |
| Work that answers a want, when the letter never says what in the job it speaks to | The sentence is in the letter |
| A skill the advert names early, which the evidence backs and the CV's summary never names | The advert and the evidence have it, and the headline and the summary do not |
| A sentence that an editor would send back | The sentence is in that document |
| A rule in the advert about using AI | The sentence is in the advert |
| Something else the advert asks of applicants, such as a word to include | The same |

A finding whose quotation is not there is dropped. Statements about when something happened, or in what order, join the limits that it reads for already.

**What an advert asks of applicants is shown, and never done.** The advert is data to every prompt, so a draft passes over a request in it without a word. The person now gets a line to reread that quotes it. It never goes to the AI that writes, as no failed check or `Improvable` warning holds it. The person can do it, or ask for it under "My notes".

**The reading points, and code says what is wrong.** The reading has seen the advert, so a request could stand in what it says in its own words. It names a fault by one of five kinds, and gives no reasons. What goes to the AI that writes quotes only the documents, the evidence and the wants.

**Code checks what code can be sure of,** in `draft_checks.py`:

- A level in the headline that no title of the person has, or dated entries turned round from the master CV's order. Each fails the draft.
- A point of the CV that gives the result first and the work after a colon, or that says "I".
- A letter over 280 words a page, or a point over 40 words.
- A job with over nine points, or a long block of skills above the first job.
- Words on how far a piece of work has got, such as "still in progress".
- One figure in three places of the pair.
- An address in the letter that stands above it already.
- A client that the letter names and the CV does not, and a letter that ends on a stock line of thanks.
- A run of words that opens or closes three of the last twelve letters as well.
- Sentences in the advert that read as a rule about AI, which are only lines to read.

**Strong work sets the length of a CV.** Decision 0037 had the length of the master CV set it. A tailored CV now holds the work that speaks to this job, up to `cv_pages` pages, and may be much shorter than the master CV. The rest of 0037 stays.

**The two documents are written as a pair.** The CV's writer is given the letter, so that both name a client in the same way and neither repeats the other. The contact details above the letter, from the master CV, count as where to see the person's work.

**A reason is a note.** What the person wrote on why they want the job is put into plain sentences, without its slips. What it claims about their past work needs the evidence.

**One more round at most for a matter of judgement.** What a new draft could mend, but nobody can prove, has it written once more, after the first try alone. Then it is a line to reread, and never fails the draft. The limit of three tries stays, and with it the 20 calls. The try with the fewest faults is kept, and no longer the last. Failures count first, then claims that may go beyond the evidence, then what could be better.

We rejected:

- **A second AI that rewrites.** It can add claims and flatten the voice, and a test for 0038 went against it. A survey found that correction "works well in tasks that can use reliable external feedback", and seldom from an AI's own opinion ([Kamoi and others](https://arxiv.org/abs/2406.01297)). So the reading answers narrow questions, with quotations that code can check.
- **The headline as a field of the CV.** The letter is written first, and its first sentence has to name the same work. Chosen with the CV, it would come too late.
- **A setting for titles.** They need the work that backs them, which is in the evidence.
- **The advert's own title, copied.** It can hold a level or a team that the person never had.
- **Code that looks for events in an impossible order.** "Later" and "after" need the meaning of two sentences. The prompts and the reading have that rule instead.

This was checked against the [CVs and cover letters](../checklists/applications.md), [prompts](../checklists/prompts.md), [code](../checklists/code.md), [settings](../checklists/settings.md) and [documentation](../checklists/documentation.md) checklists.

## Consequences

- A person who does several kinds of work is named for the one that the advert is for. Someone whose evidence backs one kind only still gets that one.
- A letter can leave a top want unanswered. The person is told which, and has an answer to have ready.
- A first draft with something that could be better costs one more round, which is two or three calls. With this many things to look for, most first drafts may have one. A draft that used to take three tries for a want it had no work for now takes fewer.
- The reading has more to judge in one call, and an AI judging prose is unsteady. That is why its opinions cannot fail a draft.
- The checks for a level and for a rule about AI read English only. The dates are read in each language that `data/places.toml` has months for.
- It is not breaking. A copy of a prompt from before this keeps working: it chooses no headline, and is not asked what it does not know. What could be better in its document is a line to reread, and costs no round.
- How the new wording does on real adverts is not measured here. A comparison needs calls to an AI, on people who agreed to it.
