<!-- Diátaxis: explanation -->
# 0089. How long documents are kept

## Status

Accepted, 2026-12-27. It changes two rules of [0041](0041-a-bin-that-empties-after-30-days.md). Those said that the documents of an archived role, and of a role you applied for, never go in the bin.

## Context

A CV and a cover letter have your name, address, phone number and history in them. The bin of 0041 takes away a draft that a newer one replaced, or whose card you moved back ([0042](0042-a-card-moved-back-undoes-the-work.md)). Two kinds stay for good:

- **Those of a role you turned down** ([#574](https://github.com/sgarciagallego/rolecrawl/issues/574)). Its notes move to `Archive/`, where the status no longer says whether you applied, so 0041 kept everything. But the watcher knows more before that move: where the card was, whether you moved it, and whether it was ever in Applied.
- **Those of a role you applied for** ([#575](https://github.com/sgarciagallego/rolecrawl/issues/575)). You need them for an interview, or to show what you sent. That need ends, and nothing took them away when it did.

We found no official period for someone looking for a job. Employers have guidance, and it names none either. The ICO's draft says that data protection law "does not specify timescales for keeping recruitment records", and that they are not to be kept longer than needed ([ICO](https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/employment/recruitment-and-selection/keeping-recruitment-records/)). It points to the time in which a candidate can bring a claim. In the UK, "You have 6 months minus 1 day for most claims" at an employment tribunal ([Acas](https://www.acas.org.uk/employment-tribunal-time-limits)).

## Decision

**We will put the draft of a role you turn down in the bin, just before the role is archived.** This is for a card moved to Not applying from Ready to apply or Draft failed. It rests on the tests that 0042 has for a card moved to Shortlisted, so the documents stay when any of them is in doubt. The role is archived either way, also when the bin cannot be used, and its Log says what became of them.

**We will keep what you sent for a number of days that you set, `keep_sent_days`.** After that it goes to the bin like anything else, and an alert says so. `init` suggests 365. A year covers a slow hiring process and then the six months of a claim. That figure is our own judgement, and the guide says so. Other countries have other limits, so it is a setting.

**Without the setting, everything you sent is kept.** Its default is `0`, and only `init` writes 365: in a new setup, or once you say yes in one that exists. People were told that these documents are never taken away. So an update alone never does it, also where updates install themselves.

**The days count from the latest of three:** the date in `applied`, the day the role was found, and the last change to its documents. So a mistyped year in `applied` takes nothing away early. A second application starts the time again once you type its date there, or have its documents drafted again. 0041 rejected a file's own time as its age, because a sync tool can change it. Here it can only make them stay longer.

**What you sent stays, whatever its age, when:**

- the card is in Interviewing or Offer, which is also where a job you accepted is
- the role is in `Archive/` with a status rolecrawl does not know, as you may have typed that you need them
- `applied` has no date, or one that cannot be read
- another role shares the documents folder, and its own time is not over
- the days were not over at the look before this one, on an earlier day, as with the bin itself
- it went to the bin before, and you put it back

**`Earlier documents` goes with the rest,** as it holds what you sent the first time. Your own files stay, and so do the role's notes and its advert.

We rejected:

- **Deleting at once.** The bin gives you 30 days more, and costs nothing.
- **Counting from the day you were rejected.** rolecrawl does not record it, and many employers never answer.
- **A setting for the roles you turn down.** `keep_binned_days` already says how long you have, and `0` keeps everything.
- **Clearing the roles that are in `Archive/` already.** Some were archived before the watcher kept a record, so nothing can tell which you applied for.
- **A default of 365 in the program.** The first run after an update would take away documents that people were promised would stay.

This was checked against the [code](../checklists/code.md), [settings](../checklists/settings.md), [personal data](../checklists/personal-data.md), [vault writes](../checklists/vault-writes.md), [board, notes and alerts](../checklists/board.md), [applications](../checklists/applications.md), [terminal output](../checklists/terminal-output.md) and [documentation](../checklists/documentation.md) checklists.

## Consequences

- `rolecrawl restore` brings back a role without its CV and letter. You take them out of the bin, or have them written again.
- A card you move to Not applying while no watcher runs keeps its documents. Once it is archived, only you can delete them.
- When `applied` has no date and nothing saw the card in Applied, a role counts as one you never applied for. Its documents then have the bin's 30 days.
- Turning down a job offer, and so archiving it, starts nothing new: the days still count from `applied`.
- The first documents anyone sent go a year after setup, so a fault in this could stay hidden until then. The tests set the clock forward instead. They also stop the move at every point, as nobody is there to see one that went wrong.
- It is not a breaking change. Nobody has to do anything, and nothing you sent goes until you say yes.
