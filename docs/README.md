<!-- Diátaxis: reference -->
# Guides

New here? Take the pages under [Get started](#get-started) in order. For one question, look in the table first.

The guides type `rolecrawl`, as uv and pipx install it. [In a clone](install.md#from-a-clone), type `./rolecrawl`. They call a job on your board a "role".

<a id="find-what-you-want-to-do"></a>

## 🧭 Find what you want to do

| You want to | Go to |
|---|---|
| Change the job titles, pay, hours or towns it looks for | [What rolecrawl looks for](what-it-looks-for.md) |
| Add a job that you found, or applied for already | [Adding an advert](add-an-advert.md) |
| Rule out a kind of work, or have stricter ratings | [Fewer cards](what-it-looks-for.md#fewer-cards-or-stricter-ratings) |
| Know why a job is not on your board | [Why it is not there](troubleshooting.md#a-run-added-no-roles-or-not-the-one-you-expected) |
| Change a sentence in a letter | [Correct the wording](applications.md#change-it) |
| Keep something out of every letter | [A rule of your own](configuration.md#write-a-rule-of-your-own) |
| Put right a draft that failed | [What the checks say](troubleshooting.md#what-the-checks-say) |
| Have letters in another language | [One language for all letters](configuration.md#letters-in-another-language) |
| Use the board on your phone | [On a phone](vault-sync.md#on-a-phone) |
| Know what a month costs, and set a limit | [What a month costs](choosing-an-ai.md#what-a-month-costs) |
| Know who gets to see your CV | [What stays and what is sent](privacy.md) |
| Find a file of yours | [Your files](your-files.md) |
| Run it now, stop it, move it to a new computer or remove it | [Running rolecrawl](operations.md) |

Below are all the pages: first those you follow, then those that explain, and last those you look things up in.

<a id="get-started"></a>

## 🚀 Get started

- **[Try rolecrawl on made-up adverts](tutorial.md):** see it work before you give it anything of yours
- **[Installing rolecrawl](install.md):** put it on Linux, macOS or Windows, and answer its questions
- **[Your evidence and your master CV](evidence-and-master-cv.md):** write down what you have done, for the AI to work from
- **[Choosing an AI](choosing-an-ai.md):** compare the AIs, what they cost, and the free ones, or change yours

<a id="every-day"></a>

## 🚸 Every day

- **[Daily use](daily-use.md):** go through the jobs it found, and see what moving a card does
- **[Drafting and checking an application](applications.md):** have a CV and a letter written, read them, change them and apply
- **[Adding an advert](add-an-advert.md):** add a job that you found yourself, also from LinkedIn
- **[Moving a card back, and the bin](undo.md):** undo a move, and get a file back
- **[Looking back](look-back.md):** see all your jobs in a spreadsheet, and whether its ratings match yours

<a id="make-it-yours"></a>

## 🎨 Make it yours

- **[What rolecrawl looks for](what-it-looks-for.md):** change the titles, pay, hours, places and companies, or get fewer cards
- **[Your CV in your own look](your-cv.md):** choose a theme, a colour or a font
- **[Your own CSS](your-own-css.md):** design the whole page, if you know how web pages are made
- **[Changing the prompts and lists](customising.md):** reword what the AI is asked, or add a country or a tool

<a id="keep-it-running"></a>

## 🔄 Keep it running

- **[Fixing problems](troubleshooting.md):** find what a message means, what to do about it, and what to read in the logs
- **[Running rolecrawl](operations.md):** schedule it, know what happens while your computer is off, stop it, back it up or uninstall it
- **[Alerts](alerts.md):** hear of new jobs and problems, on your computer or your phone
- **[Upgrading](upgrading.md):** get the newest version, or go back to an older one
- **[Give older roles the same headings](older-roles.md):** bring the notes of jobs from an older version up to date

<a id="on-a-server"></a>
<a id="on-other-devices"></a>

## 📡 On other devices

- **[Syncing your vault](vault-sync.md):** have the board on your phone, or on more than one computer
- **[Running on a server](deployment.md):** run it on a machine that is always on
- **[More for a server](server-extras.md):** move it there, and keep your documents there
- **[Self-hosted LiveSync](livesync.md):** sync with that Obsidian plugin, tried on a copy first
- **[Move LiveSync to your real database](livesync-move.md):** the step after that, once every check has passed

<a id="understand-it"></a>

## 💡 Understand it

- **[How it works](how-it-works.md):** know how jobs are found, left out and rated, and how a letter is kept true
- **[What stays and what is sent](privacy.md):** know what leaves your computer, and who gets it
- **[Data sources and terms](data-sources.md):** know which sites it reads, and by what rules
- **[Known limits](known-limits.md):** know what it cannot do, and what nobody has tried

<a id="look-it-up"></a>

## 📖 Look it up

- **[Your files](your-files.md):** each file that is yours, where it is and how to open it
- **[Settings](configuration.md):** every line that you can change in `config.toml`
- **[Reference](reference.md):** [each command](commands.md), [each column of the board](board-reference.md), and [the files that rolecrawl keeps for itself](files.md)
- **[The AIs, one by one](ais.md):** how to connect each one, and what its maker does with your data
- **[The rules for CVs and cover letters](application-rules.md):** what a draft holds, and what it never says
- **[What the checks look for](checks.md):** what makes a draft fail or get a warning

To change rolecrawl itself, read [Contributing](../CONTRIBUTING.md).
