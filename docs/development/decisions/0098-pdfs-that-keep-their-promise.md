<!-- Diátaxis: explanation -->
# 0098. Accessible PDFs that keep their promise, with text at the left

## Status

Accepted, 2027-01-01. The maintainer asked for both parts in conversation that day, and delegated the acceptance of this note. It changes one part of [0055](0055-the-look-of-a-cv-from-settings.md): the `classic` theme no longer has the name in the middle.

## Context

A document in a theme is marked as PDF/UA-1, the standard for PDFs that a screen reader can read. The mark is a promise, and it was not always kept ([issue 677](https://github.com/sgarciagallego/rolecrawl/issues/677)). The prints that had passed a checker held only plain words in their lists. [veraPDF](https://verapdf.org/) was run on more, printed by Chromium 153 and 156:

- **A link or bold words in a list item fail.** Chromium puts what an item says right beside its bullet. The standard allows an item only two kinds of part, a bullet (`Lbl`) and a body (`LBody`). Chromium never writes a body, whatever the HTML.
- **`<strong>` and `<em>` fail anywhere.** They become elements called `Strong` and `Em`, which PDF 1.7 does not have. A PDF may use names of its own, if a role map says which standard one each stands for. Chromium writes no map.
- **A background on `body` or `html` fails.** It is painted once on each page, with nothing to say what it is. No theme has one. But a style on `<body>` in someone's master CV, or their own copy of a theme, can add one, and the PDF was still marked.

The `classic` theme also had the name and the contact details in the middle. GOV.UK's advice for readers with dyslexia is to ["align text to the left and keep a consistent layout"](https://accessibility.blog.gov.uk/2016/09/02/dos-and-donts-on-designing-for-accessibility/).

How others do this: veraPDF's rules quote the standard, which asks that a name of one's own is mapped to "the nearest functionally equivalent standard type" ([the rules](https://raw.githubusercontent.com/veraPDF/veraPDF-validation-profiles/integration/PDF_UA/PDFUA-1.xml)). The parts of a list are in [PDF 32000-1](https://opensource.adobe.com/dc-acrobat-sdk-docs/pdfstandards/PDF32000_2008.pdf), 14.8.4.3.3.

## Decision

**We will put the structure right after the print,** in `pdf_properties.py`, which already writes the PDF again with its author and its links. Each list item gets a body, and the two names get a role map. This is done for every PDF, in a theme or not, as it helps whoever reads it. What the pages paint is never touched.

**We will mark a PDF only when all that it paints is in its structure.** The program reads each page's content for that, with the standard library. So a background or added words take the mark away, wherever the style came from. So does a list that holds more than items, and a page that the program cannot read.

**A document in styles of its own stays without the mark.** The checks that a program can make would not be enough. It cannot tell whether colours can be read, or whether what looks like a heading is one.

**All text in the themes starts at the left.** In `classic`, a logo and a photo then stand at the right, as in the other two. The CV of the demo changes in the same way.

We rejected:

- **Changing the HTML before the print.** No markup that was tried made Chromium write a body. Turning `<strong>` into `<b>` would pass, and lose what the word meant.
- **Another program that makes or mends PDFs,** such as WeasyPrint or pikepdf. It would be a dependency, for two small faults.
- **Taking away a person's background when it is printed.** It is their look. [Your own CSS](../../your-own-css.md#its-fonts-images-and-layout) says how to keep the colour and have a PDF that passes.
- **Running veraPDF in CI.** It needs Java and a browser, and the tests use neither. The tests have Chromium's layout of a PDF in them, and the [checklist](../checklists/applications.md) asks for veraPDF after a change to a theme.

This was checked against the [CVs and cover letters](../checklists/applications.md), [code](../checklists/code.md), [documentation](../checklists/documentation.md) and [contributing](../checklists/contributing.md) checklists.

## Consequences

- A CV with links and bold words in its lists passes veraPDF in every theme. A person still has to judge the rest, as a program checks only a part of the standard.
- Someone who uses `classic` gets the name at the left from the next draft or preview. The contact details can wrap sooner beside a logo or a photo, and move the rest down by a line. Nobody has to do anything.
- A master CV whose own styles centre its text still prints that way. So does one from version 5.14.0 or older whose styles nobody changed, until one of the settings for the look is set.
- If Chromium comes to write bodies or a role map itself, they are left alone. A layout that the program does not follow is left as the browser wrote it, and has no mark.
