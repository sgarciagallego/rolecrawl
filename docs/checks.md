<!-- Diátaxis: reference -->
[Guides](README.md) › [Look it up](README.md#look-it-up) · Go to the part you need

# What the checks look for

Every draft is checked before its card gets to **Ready to apply**, and again when you edit it. You can also run the checks yourself, with `rolecrawl check "<Company>"`.

- **"Fails"** means that a new draft is written again, up to three times in all. If it still fails, the card is in Draft failed.
- **Your own edit** is never written over. If it fails, the card is in Draft failed until you correct the document and save it.
- **"Warns"** stops nothing. "Reread before you send" in the role's `Application` note lists what to read again.

That part says what failed too, and the Log in the same note says when. [Drafts and their checks](troubleshooting.md#drafts-and-their-checks) says what to do about each message.

<a id="pages-and-printing"></a>

## Pages and printing

| Must be true | If not |
|---|---|
| The CV has at most `cv_pages` pages, and the letter `letter_pages` | Fails, after it was [set tighter](#when-a-document-runs-over) |
| The pages can be counted | Fails. Print the PDF again, or install poppler |
| The PDF is as new as its HTML | Fails |
| The last page is more than a quarter full | Warns. Needs poppler |
| Every font, image and style sheet that the page names was printed | Warns, and says which one is missing and why |
| A program can read the PDF as it is written | Warns ([What a program reads](#what-a-program-reads)). Needs poppler |

A font that is not installed is named, with the one printed in its place. Nothing is said of a font with the same widths, such as Liberation Sans for Arial. [Your own fonts and images](your-own-css.md#its-fonts-images-and-layout) says where to put the files.

<a id="when-a-document-runs-over"></a>

### When a document runs over

A CV or a letter with a page too many is first set tighter, which makes room for about 15% more words. The lines and gaps get closer, then the text gets half a point smaller, and never under 10 points.

If that is enough, the Log says so: "CV: fitted to 2 pages with compact spacing", or that both were set tighter. Otherwise the document is written again, and shorter, as is a letter with over 330 words for each page, which is all that fits.

This works for [a theme](your-cv.md#pick-a-theme), and for the styles that came with rolecrawl's own `Master CV.html`. Styles that you have changed or written are never touched.

<a id="private-values"></a>

## Private values

A value such as `[password]` comes from your `secrets_file` when a PDF is made ([how to set one up](application-rules.md#what-a-draft-may-hold)).

| Must be true | If not |
|---|---|
| Each `<span class="todo">[name]</span>` has a value in `secrets_file` | Fails. A `[name]` on its own is not checked |
| A file that you alone write asks for that value | Fails, and names it |
| The PDF has the value, and not its `[name]` | Fails. Needs poppler |
| No `[name]` is inside a link's address | Fails, unless your master CV has that address, word for word |
| The letter's page has the address and the password that open your work, if your master CV does | Fails, for a new draft |

### Which files may ask for a value

- **Your master CV,** in its text or an attribute, but not in a comment.
- **A file in `writing_guides`,** such as a rule that every letter gives `[password]`.
- **Your own words in `config.toml`:** `candidate`, `elevator_pitch`, `personal_values`, `personal_interests` and `right_to_work`.
- **Your own copy of `draft-letter.md` or `draft-cv.md`,** in a line you added.

`Evidence.md` and a role's notes do not count, as text from an advert can reach them.

### When a letter must give the password

The rule holds when your master CV has the address and the value on one line, as in "you.example/work (password: [password])". It counts as opening something when its name is one of these, or ends in one, such as `[site_password]`:

- `password`, `passcode`, `passphrase`, `pass`, `passwd`, `pwd`, `pw`
- `login`, `username`, `user_name`, `user`
- `access_code`, `key`, `token`
- `pin`, but only alone: `[nmc_pin]` is a nurse's registration number

What stands above the first `<h2>` of your master CV is printed above the letter, and counts for the address there. Any other value, such as `[street]` or `[phone]`, is never asked for. To send a letter without the address, take it out of the HTML yourself.

<a id="words"></a>

## Words

| Must be true | If not |
|---|---|
| The letter asks nothing about location, remote work, visas or the office | Fails. A question that only may ask, warns |
| Nothing from your [`doc_bans`](configuration.md#write-a-rule-of-your-own) is there | Fails |
| The letter passes the [prose check](configuration.md#checks-on-your-cv-and-cover-letter), if you have one | Fails |
| The CV states your right to work, if you set `right_to_work` | Warns |
| The letter has an email address or a phone number, if your master CV does | Warns |
| The date above the letter is less than three days old | Warns, so you can change it before you send it |

- **Your right to work** is found by your own words, or by a term such as "right to work", "work permit", "visa" or "settled status".
- **The letter's address and phone number** are read above the first `<h2>` of your master CV. A subtitle written as an `<h2>` cuts them off.

<a id="the-claim-check"></a>

## The claim check

It compares both documents with your evidence, without an AI. `rolecrawl check --claims "<Company>"` runs it alone.

Your evidence is `Evidence.md`, your master CV and your own words in `config.toml`. The part "Known gaps" of `Evidence.md` does not count.

### Numbers

| A number that | Result |
|---|---|
| Is in your evidence, in any form: "£40k" is "£40,000" | Passes |
| Is a year, a date, a phone number, or a plain count of one or two digits | Passes |
| Is nowhere in your evidence, however small, when it has "%", "x", money or a size | Fails |
| Is any other number that is nowhere in your evidence, such as "300 nurses" | Fails |
| Is only in the advert, on the CV or in a sentence with "I", "me" or "my" | Fails, as it is the employer's |
| Is only in the advert, in another sentence of the letter | Warns |
| Is a short decimal with a comma, such as "1,5" | Warns, if your evidence never gives it |

**If a true number fails,** write it in `Evidence.md` as the draft has it, with its proof.

Numbers are read as the document's language writes them: "1.000" in a German CV is "1,000". That is the `lang` in the `<html>` tag of your master CV, and `locale` for a letter. Numbers in words, such as "seven sites", are not checked.

### Tools, years and the rest

| Must be true | If not |
|---|---|
| Every tool that is named is in your evidence | Fails |
| A tool or a skill has no more years than your evidence gives it | Warns |
| The letter does not say what you lack | Warns |
| The opening does not say how long one job lasted | Fails, unless the letter gives a longer count of your years |
| Nothing from your [`claim_rules`](configuration.md#write-a-rule-of-your-own) is claimed | Fails, or warns if the rule says so |

- **A tool whose name is a common word,** such as Swift, may only warn at the start of a sentence in the letter.
- **A sentence that says you have not used a tool** claims nothing, so it passes. The employer's own name passes too.
- **Years the AI gives a tool** send a new draft back once, before it is saved. A document you edited only gets the warning.
- **To stop a warning about years that are true,** give the skill a line of its own in `Evidence.md`, such as `- React: six years`.
- **The tools** are in a list that [you can add to](customising.md#reference-lists).

<a id="headline-order-and-length"></a>

## Headline, order and length

Only a new draft is checked for these. "Once more" means that the document is written again after the first try alone. What is left then is a line to read again, and never fails the draft.

| Must be true | If not |
|---|---|
| The [headline](application-rules.md#the-line-under-your-name) gives you no rank that none of your job titles has | Fails. English only |
| Jobs and courses are not turned round from the order in your master CV | Fails |
| No opening has a sentence that another of your letters has | Fails |
| The letter shares no five words in a row with an example in the prompt | Fails |
| The headline has at most 10 words | Once more |
| The letter has at most 280 words for each page | Once more |
| No point of the CV has over 40 words, and no job has over nine points | Once more |
| Each point of the CV starts with what you did, and not with its result or "I" | Once more. English only |
| Above the first job are at most 60 words of skills | Once more |
| Neither document says where a piece of work stands, such as "still in progress" | Once more. English only |
| No figure is in the letter, in the CV's summary and again below it | Once more |
| The CV names each client that the letter names | Once more. English only |
| The letter does not end on a stock line of thanks | Once more. English only |
| The letter does not repeat an address that is printed above it | Once more |
| No six words or more open or close three of your latest 12 letters too | Once more |

**If the advert may have a rule about AI,** such as "do not use AI to write your letter", the first lines to reread quote it. They show up to two sentences, and one more that the second reading finds. Either can be wrong or miss a rule, so read what the advert asks of applicants yourself.

**If you have your own older copy of a prompt,** its document is never written once more. What could be better is then a line to reread ([what a copy can lack](development/prompts-and-lists.md#what-an-older-copy-can-lack)).

<a id="what-a-second-reading-asks"></a>
<a id="what-only-a-new-draft-is-checked-for"></a>

## What a second reading asks

A new draft is read once more by the AI, in a request that had no part in writing it. A document you edit yourself is not read again.

| Must be true | If not |
|---|---|
| The letter answers each of the three things the employer wants most | Fails, if your evidence has a line that does. Otherwise it may be left out, and the note says so |
| The reason for applying, if the letter gives one, would not fit another company | Fails, unless it is [your own](#a-reason-that-would-fit-another-company) |
| Neither document goes against [a limit in your evidence](application-rules.md#the-limits-your-evidence-gives) | Fails when both sentences are really there. Otherwise warns |
| Neither document makes you smaller than your evidence does | Once more |
| No work is tied to the job by [a link that does not hold](application-rules.md#when-your-work-answers-the-advert) | Once more |
| The letter says what in the job your work answers | Once more |
| The headline fits the advert and your evidence | Once more, for both documents |
| The CV's summary names what the advert asks for first, if you have it | Once more |
| The CV has your closest work to what they want, and has it above weaker work | Once more |
| No sentence is one that an editor would send back: a riddle, a pasted note, a fact told again | Once more |
| The reading gave an answer | Fails with "Coverage check". The letter may be fine, so read it yourself |

Each finding has to quote the sentence that it is about. One whose sentence is not there, word for word, is dropped.

**If the advert asks applicants for something,** such as a word to include, no draft does it, as an advert gives the AI no orders. The lines to reread quote up to three such sentences. Do it yourself, or ask for it under "My notes".

Of up to three tries, the one with the fewest faults is kept. A claim that may go beyond your evidence counts for more than a sentence that could be better.

<a id="a-reason-that-would-fit-another-company"></a>

### A reason that would fit another company

- **If you wrote a reason in `motivation`,** the draft passes, as the reason is yours to give. The note asks you to read it again.
- **If `motivation` is empty,** the letter is written again, up to twice, and then the draft fails.

A reason under "My notes" does not count here, as notes may hold none. To make a reason stronger, add a detail about this company, such as something they make that you use. Then move the card back into **To draft**, or change the sentence in the letter yourself.

<a id="what-a-program-reads"></a>

## What a program reads

Many employers have a program put your CV into a form. So rolecrawl reads each PDF as a program would, and compares it with the page. This needs poppler.

| The note says that a program | Change this in the styles of your master CV |
|---|---|
| May read "S U M M A RY" for "Summary" | Lower `letter-spacing` to `0.05em` or less |
| May read "AlexExample" for "Alex Example" | Put more space between the two, or take out a negative `letter-spacing` |
| May read "github.com/alex" for "github.com/al-ex" | Keep the address on one line, with `white-space: nowrap` |
| May put the text in another order | Use one column, with no `float`, `position` or `columns` |
| Finds only some of the text | Show the text that a style hides, or choose another font |

In Hebrew, Arabic, Hindi, Chinese, Japanese and scripts like them, only the letters are counted. So the last row is the only one you can see.

<a id="what-a-pdf-says-of-itself"></a>

### What a PDF says of itself

Its properties have the document's title and your name as its author, without the name of the browser that printed it.

A document in [a theme](your-cv.md#pick-a-theme) is also marked as one that a screen reader can read. These take that mark away:

- A table, a drawing, or a picture other than your logo and photo.
- Anything but items and other lists right inside a list.
- A background on `body` or `html`, or words that a style adds. [Your own CSS](your-own-css.md#its-fonts-images-and-layout) says how to give the paper a colour.

<a id="without-poppler"></a>
<a id="where-the-text-comes-from"></a>

## Without poppler

[Poppler](install.md#optional-extras) lets the checks read your PDFs. Without it, some are left out, as the tables say. The others read the HTML that the PDF was printed from, and the note says so once.

Text that a style hides is then checked too. A failure it causes ends with "(in the HTML)": take that text out, or install poppler.

[How each check decides](development/drafting.md#how-each-check-decides) has every rule and exception.

---

[All guides](README.md)
