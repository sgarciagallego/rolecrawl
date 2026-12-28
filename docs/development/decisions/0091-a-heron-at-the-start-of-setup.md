<!-- Diátaxis: explanation -->
# 0091. A heron at the start of setup

## Status

Accepted, 2026-12-28

It changes one part of [0047](0047-a-mark-for-rolecrawl.md), which rejected a banner in the terminal.

## Context

A first setup opens with its title, the slogan and the first question ([0090](0090-setup-in-pages.md)). rolecrawl's mark is a heron ([0061](0061-the-mark-is-a-heron.md)), and nothing in the terminal shows one. 0047 rejected a banner there because "It would be noise in a script or a log". Setup had no pages then. A page is only drawn in a terminal that somebody is typing in, so what it shows never reaches a script or a log.

Several established tools open with a picture that moves. They differ most in whether you have to wait for it:

| Tool | What moves | For how long | What keeps it out of the way |
|---|---|---|---|
| [Copilot CLI](https://github.blog/engineering/from-pixels-to-characters-the-engineering-behind-github-copilot-clis-animated-ascii-banner/) | Its mascot, on the [first launch](https://raw.githubusercontent.com/github/copilot-cli/main/README.md) | Under 3 seconds | Startup goes on behind it. Screen reader mode leaves it out |
| [create-astro](https://cdn.jsdelivr.net/npm/@astrojs/cli-kit@0.4.1/dist/messages/index.js) | A face that talks, before the first question | About 4 seconds, by the pauses in its code | Most keys skip it, and so does [`--skip-houston`](https://raw.githubusercontent.com/withastro/astro/main/packages/create-astro/README.md) |
| [Codex](https://raw.githubusercontent.com/openai/codex/main/codex-rs/tui/src/onboarding/welcome.rs) | Its logo, above the ways to sign in | [10.8 seconds](https://raw.githubusercontent.com/openai/codex/main/codex-rs/tui/src/empty_state_animation/sequence.rs) | The choices never move. A window under 41 rows gets none |

What people object to is seeing one every time. Users of [Gemini CLI](https://github.com/google-gemini/gemini-cli/issues/2801) and [Claude Code](https://github.com/anthropics/claude-code/issues/39557) have asked for a way to hide the banner that each start shows.

Setup follows Microsoft's guidance, which is wary of such pictures. It says to ["Reconsider animated splash screens"](https://learn.microsoft.com/en-us/windows/win32/uxguide/vis-animations), to offer a way to skip one of more than three seconds, and to make nobody wait for one. It also says ["Don't use Welcome pages"](https://learn.microsoft.com/en-us/windows/win32/uxguide/win-wizards). WCAG 2.2 asks for a way to stop movement that [lasts more than five seconds](https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide.html) beside other content.

## Decision

**We will show a heron above the title of a first setup.** It strikes at a fish, swallows it, and then stands still in the pose of the mark. This takes 2.56 seconds and happens once.

**The first question is there from the start, and nobody waits.** The first key shows the last picture at once, and still counts as typed. A new size of the window stops the movement where it is.

**The heron is left out unless all of these are true:**

- It is a first setup with no answer yet. Someone who changes an answer, or goes on with a setup that was stopped, sees none.
- Setup asks on pages. So `--plain`, `ACCESSIBLE`, `TERM=dumb` and Windows never get it.
- The window has at least 64 columns and 27 rows, which is room for the heron, the title and the first question. The usual window of 80 by 24 is too low.
- The terminal draws a block one column wide. Some people who read Chinese, Japanese or Korean have it draw them two wide.

**It is drawn in the terminal's own colours,** by the rule of 0090. The bird has the colour of the text, with a yellow bill, and its wing is a shade halfway between the text and the background. A terminal that does not say its colours, or has only its own 16, gives the wing its own grey. With `NO_COLOR`, the whole picture has the colour of the text.

**The mark stays as it is.** This is a picture of the same bird, and it goes nowhere else. The README, the alerts and the link card keep the drawing of 0061, in orange.

**It gets no option and no setting.** It is shown once, for less than three seconds, and any key ends it.

**The frames are text, with one letter for each pixel.** `scripts/draw_heron.py` draws them with the standard library alone, into `src/rolecrawl/data/heron.txt`. A test compares the two. The file is 80 KB, and adds about 4 KB to the download. A module of its own, `heron.py`, turns a frame into lines, and `screen.py` draws them while it waits for a key.

We rejected:

- **A page of its own, or a question that waits for the heron.** Both are what Microsoft's guidance rules out.
- **A heron at every start, or in other commands.** That is what users of other tools ask to switch off.
- **A longer film,** in which it lets two fish pass before it strikes. It tells more of the mark's story, but takes 7 seconds.
- **A still picture.** It is less work, and takes the same 18 rows. The strike is what shows a bird that waits for the one worth taking.
- **The brand's orange.** 0090 keeps it out of the terminal, as nobody could change it.

This was checked against the [code](../checklists/code.md), [terminal output](../checklists/terminal-output.md), [settings](../checklists/settings.md), [documentation](../checklists/documentation.md) and [contributing](../checklists/contributing.md) checklists.

## Consequences

- Someone who sets up rolecrawl meets its heron, and can type their first answer just as soon as today.
- Many people will never see it: those on Windows, in a low window, or with a screen reader. They miss nothing that setup needs.
- Setup has more to put back in place. The tests have to press keys, paste, and change the window while the heron moves.
- It is decoration, and Microsoft's advice leans against that. Nothing depends on it, so it can be taken out without a trace.
- It has to be tried by hand on a Mac, in tmux and over a slow connection before it is released.
- It is not a breaking change, and a user has nothing to do.
- [Terminal output and prompts](../terminal-output.md#a-page-of-setup) gains the rules for it. [The mark](../documentation.md#the-mark) says where the bird in pixels is shown.
