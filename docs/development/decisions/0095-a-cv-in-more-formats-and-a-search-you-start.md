<!-- Diátaxis: explanation -->
# 0095. A CV in more formats, and a search that you start

## Status

Accepted, 2026-12-31. It changes one rejection in [0050](0050-setup-in-six-questions.md), looking through your folders for a CV.

## Context

Setup needs your CV before anything else. People who tried rolecrawl said this step is harder than it should be. You have to know where the file is. It also has to be in a format that rolecrawl reads.

**Formats.** rolecrawl reads Word (`.docx`), OpenDocument, PDF, HTML and text. It turns away `.doc` and `.rtf`, which [Greenhouse](https://support.greenhouse.io/hc/en-us/articles/360052218132) takes from applicants. Many computers can already convert both:

- macOS has [`textutil`](https://keith.github.io/xcode-man-pages/textutil.1.html), which reads `.doc` and `.rtf` and writes `.docx`.
- [LibreOffice](https://www.libreoffice.org/) does the same on Linux, macOS and Windows. In a trial, version 26.8 converted an invented CV from each format in under 2 seconds, and rolecrawl read every word.

**PDF.** A PDF needs poppler's `pdftotext`, so the first question can end in installing a program. Every Mac can read the text of a PDF already, through [PDFKit](https://developer.apple.com/documentation/pdfkit/pdfdocument/string).

**What similar tools do.** [Reactive Resume](https://docs.rxresu.me/guides/importing-resumes.md) turns `.doc` away, and [Resume Matcher](https://github.com/srbhr/Resume-Matcher) asks for PDF or Word. The Python library [textract](https://textract.readthedocs.io/en/stable/installation.html) hands `.doc` and `.rtf` to outside programs. None of the tools we read searches your computer for a CV.

**The risk in converting.** A converter opens a file that could have come from anywhere. LibreOffice has [fixed flaws](https://www.libreoffice.org/about-us/security/advisories/) where opening a document ran code, or fetched web addresses and local files. [Gotenberg](https://github.com/gotenberg/gotenberg/security/advisories), a widely used conversion service, has had flaws of this kind. In one, its checks trusted the name of a file, while LibreOffice went by what the file held. [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html) advises a size limit, a name that the program chooses, and a sandbox where there is one.

**Finding the file.** [0050](0050-setup-in-six-questions.md) rejected a search, because "A tool should not search someone's files unasked". The [command line guidelines](https://clig.dev/) agree: reading files that you did not pass to a program "should usually be explicit". [Apple](https://developer.apple.com/design/human-interface-guidelines/privacy) advises asking for access only when somebody uses the feature that needs it. Since [0090](0090-setup-in-pages.md), Tab completes a path, and you can drag a file onto the window. Both still need you to know where the file is, or to open a file manager.

## Decision

### Convert `.doc` and `.rtf` where the computer can

**We will convert these two formats with LibreOffice, and with `textutil` on a Mac that has none.** rolecrawl looks for LibreOffice on `PATH` and where its installers put it. A Flatpak or Snap install is not used, as each runs apart from your files. With no converter, the message stays as it is today. Nothing is installed for you. LibreOffice comes first because it is the one tried. Word templates often keep your name in a header, so `textutil` is used only once a trial shows that it keeps headers, tables and lists.

- **Only a copy is opened.** It goes in a temporary folder that only you can read, under a name that rolecrawl chooses. The folder is deleted once the text is read. If rolecrawl is killed first, the next command deletes it. Your file is never changed.
- **What the file holds decides.** Only a file that begins as a `.doc` or an `.rtf` is converted. The converter is told which of the two it is, so it cannot take the file for another kind. In a trial, LibreOffice then refused a web page that was named `.doc`.
- **LibreOffice is locked down.** It gets a new profile in that folder, with macros off and links from untrusted documents blocked. So it also works while you have LibreOffice open. On Linux, it also runs with no network, where the system allows that.
- **`textutil` loads nothing else.** It is run with `-noload`.
- **No secrets are passed on.** Neither converter is given your AI keys or tokens.
- **Limits:** 50 MB, one minute and 10,000 words. When the time is up, the converter and every process that it started are stopped. Ending only the program that was started left LibreOffice running in a trial.

This also covers `init --from`, and drafting a master CV later, as both read the file the same way. The temporary folder is the kind that rolecrawl already sweeps up after itself. So converting sits above `cv.py` in [the layers](../../../scripts/layers.toml), and the folder gets a kind of its own.

### Read a PDF on a Mac without poppler

**Where poppler is missing on a Mac, we will read the PDF with PDFKit,** through `osascript`. Poppler stays the first choice, as it is tested and handles columns. This is built only if a test on the macOS runner reads every word of our sample CVs in the right order. That takes in a CV in two columns. If it does not, the message stays.

### Offer to look for the CV

**We will offer to look for your CV, and look only when you choose that.** The page gains a row under the box, "Find it for me", also when the box holds a path. The down arrow reaches it when no names are offered for Tab, and Enter chooses it. What is found shows as a list to pick from, and Esc goes back to the box. In the plain mode, you type `find`, as you type `back` today, and then the number of a file. The question says so.

- **Where:** Documents, Downloads and Desktop, and the folders directly inside them. Their names change with the system's language, and OneDrive can move them. So rolecrawl reads `user-dirs.dirs` on Linux, as [data and never as a script](https://wiki.freedesktop.org/Software/xdg-user-dirs/). On Windows it asks for the [known folders](https://learn.microsoft.com/en-us/windows/win32/api/shlobj_core/nf-shlobj_core-shgetknownfolderpath). A folder that turns out to be your whole home folder is skipped. In a container, it looks in the `profile` folder alone.
- **What is read:** names and dates of files. No file is opened until you pick it. Hidden files and links to folders are skipped, and the search stops after 5 seconds.
- **What is listed:** files of a kind that a CV comes in, at most 10. That takes in Pages files and `.gdoc` links, so that picking one says how to export it. Nothing that was listed is saved or sent anywhere.
- **In what order:** first the files named like a CV, or with the name on your account, then the others. Each group has the newest first. One list by date alone would put a CV from last year under this week's downloads.
- **The words for a CV** come with your name because of how people are told to [name the file](https://www.prospects.ac.uk/careers-advice/cvs-and-cover-letters/how-to-write-a-cv/), such as `Joe-Smith-CV`. They are `cv`, `resume`, `résumé`, `curriculum`, `Lebenslauf`, `życiorys`, `currículo`, `currículum`, `meritförteckning`, `biodata`, `简历` and `履历`, with and without their accents. A word counts only when it stands by itself in the name, except the Chinese ones, as Chinese has no spaces. India's own languages and Tamil have no word here. We expect CVs in India and Singapore to be named in English, which we have not checked.
- **When it finds nothing,** or a folder cannot be opened, rolecrawl says which folders it looked in, and you give the path as before. On a Mac, the system may first ask whether your terminal may read each folder. The choice says so there.

### How it will be built

In three pull requests: converting, then PDF on a Mac, then the search. The search comes last, as it needs the list of kinds that can be read.

We rejected:

- **The system's own window for choosing a file.** It finds a file with any name, but it needs one version for each system and another program on some Linux desktops. It does not work over SSH or in a container.
- **Searching the whole computer, or inside files.** It is slow, and reads what has nothing to do with a CV.
- **Converting a PDF with LibreOffice when poppler is missing.** In the trial, it added a line of hundreds of digits and lost the bullets.
- **A library or a reader of our own for PDF, `.doc` or `.rtf`.** rolecrawl uses the standard library only. A parser of our own would be much code, for formats that the computer can often read.
- **Turning `.doc` away for good,** as Reactive Resume does. Employers' systems still take it, so people still have such files.
- **Requiring a new enough LibreOffice.** Linux systems mend flaws under older version numbers, and the file is your own CV.
- **Pages files.** `textutil` does not read them, and we have no file to try LibreOffice with. The message keeps saying how to export one.
- **Google Docs.** A `.gdoc` file holds a link and no text. The message keeps saying how to download the document.

This was checked against the [code](../checklists/code.md), [terminal output](../checklists/terminal-output.md), [personal data](../checklists/personal-data.md) and [documentation](../checklists/documentation.md) checklists.

## Consequences

- A `.doc` or `.rtf` CV works with LibreOffice from your system's packages or its own installer, and on a Mac once `textutil` is tried. The container has no converter, so converting does not change there.
- A PDF still needs poppler on Linux and Windows. On a Mac it may not, once the test has passed.
- A CV whose name has none of the words, and not yours, comes after those that do. With many of either, it can be left off.
- rolecrawl starts to list your files, when you ask it to. The [threat model](../threat-model.md) gains that, and the converter, which opens your file with another program.
- `textutil`, PDFKit, LibreOffice on a Mac and on Windows, and the folders there are untried. The pull requests add tests that run `textutil` and PDFKit on the macOS runner. Those checks are optional for merging, so they are read by hand first. Someone tries the rest before a release.
- No setting is added and no new dependency, and nobody who is set up has to do anything.
- Some pages name the formats or the file to give, and change with it. They are the [README](../../../README.md), the [tutorial](../../tutorial.md), [Commands](../../commands.md), [Your evidence and master CV](../../evidence-and-master-cv.md) and [Troubleshooting](../../troubleshooting.md). [Privacy](../../privacy.md) says that your folders are listed when you ask.
