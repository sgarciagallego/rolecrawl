<!-- Diátaxis: how-to -->
[Guides](README.md) › [Get started](README.md#get-started) · 6 minutes to read

# Installing rolecrawl

Every step on Linux, macOS and Windows, from nothing to a finished setup. Go to your system, and follow its steps.

<a id="choose-a-way"></a>

## Choose a way

The steps here use uv, which suits most people.

| Way | Choose it when | It needs |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | You want the simplest one | Nothing first, as it brings its own Python |
| [pipx](#with-pipx) | You use pipx already | Python 3.12 or later |
| [A clone](#from-a-clone) | You want to read or change the code | Python 3.12 or later, and Git |
| [A container](deployment.md) | It will run on a server | Docker or Podman |

You also need an AI assistant. The steps show the two that work on a plan, Claude and ChatGPT. For [any other](choosing-an-ai.md), leave step 3 out: setup asks which AI you use, and for its key.

You type each command in a terminal, and press `Enter`. When it prints no error and lets you type again, it has worked.

<a id="install-on-linux"></a>

## Install on Linux

Open the app called Terminal, or Konsole on KDE.

1. Install uv. On Fedora:

   ```sh
   sudo dnf install uv
   ```

   Elsewhere, use [uv's own installer](https://docs.astral.sh/uv/getting-started/installation/), and open a new terminal.
2. Install rolecrawl:

   ```sh
   uv tool install rolecrawl
   ```

3. Install the program of your AI, and sign in: [Codex](ais.md#install-codex-and-sign-in), or [Claude Code](https://code.claude.com/docs/en/setup). For that one, run `claude` once, and leave it with `/exit`.
4. Install Git, which finds more companies to read, and a browser, which prints your CV and letters.

   On Ubuntu, install Git alone, and take [Google Chrome](#a-browser-on-ubuntu). On Fedora or Debian:

   ```sh
   sudo dnf install git chromium
   sudo apt install git chromium
   ```
5. Install [Obsidian](https://obsidian.md) 1.14 or later, which shows the board.
6. Run the setup:

   ```sh
   rolecrawl init
   ```

Then answer [its questions](#what-setup-asks).

<a id="a-browser-on-ubuntu"></a>

### A browser on Ubuntu

Take [Google Chrome](https://www.google.com/chrome/) there, not `chromium`. Ubuntu's `chromium` [is a snap](https://ubuntu.com/blog/chromium-in-ubuntu-deb-to-snap-transition), which [has a `/tmp` of its own](https://snapcraft.io/docs/explanation/security/security-policies/). So it may not find the page to print.

If you have both, [show rolecrawl which one to use](#show-it-another-browser): `/usr/bin/google-chrome`.

<a id="install-on-macos"></a>

## Install on macOS

Press `Cmd`+`Space`, type "Terminal", and press `Enter`. [No person has tried a Mac yet](known-limits.md#tested-on), only the project's own tests.

1. Install [Homebrew](https://brew.sh), and do what it prints under "Next steps". Then install uv, and Git, which finds more companies to read:

   ```sh
   brew install uv git
   ```

2. Install rolecrawl:

   ```sh
   uv tool install rolecrawl
   ```

3. Install the program of your AI, and sign in. For ChatGPT, that is [Codex](ais.md#install-codex-and-sign-in). For Claude:

   ```sh
   curl -fsSL https://claude.ai/install.sh | bash
   claude
   ```

   Once you are signed in, type `/exit` to leave it.

4. Install a browser, which prints your CV and letters. Skip this if you have Chrome, Chromium or Edge in `/Applications`:

   ```sh
   brew install --cask google-chrome
   ```

5. Install [Obsidian](https://obsidian.md) 1.14 or later, which shows the board.
6. Run the setup:

   ```sh
   rolecrawl init
   ```

Then answer [its questions](#what-setup-asks).

<a id="install-on-windows"></a>

## Install on Windows

Press the `Windows` key, type "PowerShell", and press `Enter`. [No person has tried Windows yet](known-limits.md#tested-on), only the project's own tests.

1. Install uv, and Git, which finds more companies to read. Then close PowerShell and open it again, or it will not find them:

   ```powershell
   winget install --id=astral-sh.uv -e
   winget install Git.Git
   ```

2. Install rolecrawl:

   ```powershell
   uv tool install rolecrawl
   ```

3. Install the program of your AI, and sign in. For ChatGPT, that is [Codex](ais.md#install-codex-and-sign-in). For Claude:

   ```powershell
   irm https://claude.ai/install.ps1 | iex
   claude
   ```

   Once you are signed in, type `/exit` to leave it. Use these installers, not npm: rolecrawl refuses the `claude.cmd` or `codex.cmd` that npm gives.
4. Install Chrome, which prints your CV and letters. The Edge that comes with Windows works too, so you can skip this:

   ```powershell
   winget install Google.Chrome
   ```

5. Install [Obsidian](https://obsidian.md) 1.14 or later, which shows the board.
6. Run the setup:

   ```powershell
   rolecrawl init
   ```

Then answer [its questions](#what-setup-asks).

### What differs on Windows

- **Your settings and keys** are in `%APPDATA%\rolecrawl\` ([how to open it](your-files.md#open-your-settings)). Never share or sync that folder. The rest is in `%LOCALAPPDATA%\rolecrawl\`.
- **There are no desktop alerts.** To be told of new roles, [set `notify_url`](alerts.md).
- **You cannot develop rolecrawl there,** only use it.

[Linux, macOS and Windows](files.md#linux-macos-and-windows) lists every difference.

<a id="your-terminal-cannot-find-rolecrawl"></a>

## Your terminal cannot find rolecrawl

It says "command not found", or on Windows "not recognized". Run this, and open a new terminal:

```sh
uv tool update-shell
```

With pipx, it is `pipx ensurepath`. If it cannot find `uv`, `git` or `claude` just after you installed that, open a new terminal too.

<a id="what-setup-asks"></a>

## What setup asks

`rolecrawl init` asks one question at a time. Enter goes on, and Esc goes back.

| It asks for | What to give |
|---|---|
| Your CV | Drag the file onto the window. Word reads best. PDFs need [poppler](#optional-extras), but not on Macs |
| Your country | Where you live |
| Job titles | Two or three: tick those from your CV, and type others |
| How you want to work | Remote, hybrid or on-site, and the towns you can get to |
| Contract types | Permanent, fixed-term, and so on |
| Your hours | Full-time, part-time, or either |
| Your AI | The one to rate jobs, unless only Claude Code works |
| A folder | Your Obsidian vault, or a new folder, `Notes` |

**Setup needs a CV,** as every job is rated against it. If you have none, give it a text file with your jobs, skills and education.

On Windows, or with `rolecrawl init --plain` for a screen reader, it [asks in plain lines](commands.md#more-on-init---plain).

### After the questions

1. If your AI works, a search takes several minutes and downloads about 350 MB. The AI rates ten adverts, which a key pays for.
2. [Open the board, and correct your evidence](../README.md#quick-start), steps 5 and 6 of the quick start.
3. To search every day and watch your board, run `rolecrawl schedule`.

<a id="other-ways-to-install"></a>

## Other ways to install

<a id="with-pipx"></a>

### With pipx

1. Check that `python3 --version` says 3.12 or later, or `py --version` on Windows. Debian 12, Ubuntu 22.04 and some Macs have an older one: [use uv](#choose-a-way).
2. Install pipx with `sudo dnf install pipx`, `sudo apt install pipx` or `brew install pipx`. On Windows, [install Python first](https://pipx.pypa.io/stable/how-to/install-pipx.html):

   ```powershell
   winget install Python.Python.3.15
   ```

   Then open PowerShell again, and run:

   ```powershell
   py -m pip install --user pipx
   py -m pipx ensurepath
   ```

3. On Linux and macOS, run `pipx ensurepath`. On every system, open a new terminal.
4. Install rolecrawl:

   ```sh
   pipx install rolecrawl
   ```

The other steps are those of your system.

<a id="from-a-clone"></a>

### From a clone

This stands in for uv and `uv tool install`. Take the other steps for your system first, up to the setup. This makes a folder, `rolecrawl`, where your terminal is:

```sh
git clone https://github.com/sgarciagallego/rolecrawl.git
cd rolecrawl
./rolecrawl init
```

Then answer [its questions](#what-setup-asks). Where the guides say `rolecrawl`, type `./rolecrawl` in that folder. On Windows it is `python rolecrawl`, or `py rolecrawl` when `python` is not found or opens the Microsoft Store.

To change the code, go on with [CONTRIBUTING.md](../CONTRIBUTING.md).

<a id="optional-extras"></a>

## Optional extras

rolecrawl works without these.

| Extra | What it adds |
|---|---|
| poppler | Off a Mac, setup can read PDF CVs. The checks can read [your drafts as a program would](checks.md#what-a-program-reads) |
| [LibreOffice](commands.md#more-on-init---from) | Setup can read `.doc` and `.rtf` CVs |
| `notify-send`, on Linux | A notification after a run. macOS has this built in |
| [Node.js and a plugin](configuration.md#checks-on-your-cv-and-cover-letter) | One more check on the wording of your letters |

To install poppler, use the line for your system:

```sh
sudo dnf install poppler-utils            # Fedora
sudo apt install poppler-utils            # Debian and Ubuntu
brew install poppler                      # macOS
scoop install poppler                     # Windows, with Scoop
conda install -c conda-forge poppler      # Windows, with conda
```

<a id="finding-the-browser"></a>

## Finding the browser

rolecrawl prints with the first browser it finds. It tries `CHROME_PATH`, then these:

| System | Where it looks, in order |
|---|---|
| Linux | `chromium`, `chromium-browser`, `google-chrome`, `google-chrome-stable` and `chrome` on your `PATH` |
| macOS | The same, then Chrome, Chromium and Edge in `/Applications` |
| Windows | Chrome, Chromium and Edge, where their installers put them |

Last comes [Playwright](https://playwright.dev)'s Chromium, if you have it, in Playwright's own cache or in `PLAYWRIGHT_BROWSERS_PATH`.

<a id="show-it-another-browser"></a>
<a id="using-a-browser-it-cannot-find"></a>

### Show it another browser

1. Put the full path of the browser's program in `CHROME_PATH`. On Linux and macOS, add this to `~/.bashrc` or `~/.zshrc`:

   ```sh
   export CHROME_PATH="/opt/google/chrome/chrome"
   ```

   On Windows, use PowerShell:

   ```powershell
   setx CHROME_PATH "C:\Apps\Chrome\chrome.exe"
   ```

2. Open a new terminal, and run `rolecrawl doctor`. It says whether that browser makes a PDF.
3. On Linux, tell the scheduled runs too. Run `systemctl --user edit rolecrawl-watch.service`, and add these lines:

   ```ini
   [Service]
   Environment=CHROME_PATH=/opt/google/chrome/chrome
   ```

   Do the same for `rolecrawl.service`. Then run `systemctl --user restart rolecrawl-watch.service`.

On macOS, the watcher never sees `CHROME_PATH`, so put the browser in `/Applications`. On Windows, leave it where its installer put it. The key file `env` does not take it on any system.

---

[All guides](README.md)
