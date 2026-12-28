"""Tests for restructure.py: older role folders brought to the current layout without losing anything."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

from rolecrawl import files, restructure, roles, ui, vault_files

from .support import CFG, named_not_in_utf8

INDEX = """---
company: "Acme"
role: "Frontend Engineer"
advert: "https://example.com/1"
source: "ashby"
remote: "Unclear"
employment: "Not stated"
skills_fit: "Medium"
mission: "Low"
status: Applied
posted: 2026-12-01
tags:
  - job-role
---

# Acme: Frontend Engineer

## Eligibility and pay

- **Listed as:** Remote (Remote)
- **Note:** A London visit each month.
- **Pay:** Stated in the advert.

## What they do

Widgets for schools.

## Why it fits

React is the core of the job.

## Gaps and notes

GraphQL, not evidenced; leading a team

## Check before applying

Whether applicants in the UK are accepted; whether it is permanent.

## Cover letter

- My own point about widgets.

## In this folder

- [[J/Roles/Acme, Frontend Engineer/Research|Company research]]
"""
AD = """---
tags:
  - job-advert
---

# Acme: Frontend Engineer

- **Location:** Remote (Remote)
- **Pay:** £70,000

---

We build widgets.

---

Not a rule, part of the advert.

---

Source: [ashby](https://example.com/1), copied 2026-12-18.
"""
RESEARCH = """---
tags:
  - job-research
---

# Acme, Frontend Engineer: company research

## Overview

Researched 2026-12-18 by Claude with web search. Check anything you'll rely on.

- **What they stand for:** Widgets for every school.
- **Recent news:** - Raised a seed round.
- Opened a Leeds office.
- **Red flags:** Not found

Sources:

- https://example.org/about

<!-- deep research -->

## In depth

Researched 2026-12-20 by Claude with web search. Check anything you'll rely on, and confirm the reasons to want the job before they're used.

### The company

A longer profile of Acme.

### Who to address

Not named in the advert.

### Tone

Informal: "come and build with us".

### Questions to ask them

How big is the team?

### Sources

- https://example.org/blog
"""


class OlderRoleFolders(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        vault = Path(self.tmp.name) / "vault"
        self.backups = Path(self.tmp.name) / "backups"  # outside the vault, as the real one is
        self.folder = vault / "J" / "Roles" / "Acme, Frontend Engineer"
        self.folder.mkdir(parents=True)
        for name, text in (("Index", INDEX), ("Ad", AD), ("Research", RESEARCH), ("Application Documents", "old")):
            (self.folder / f"{name}.md").write_text(text, encoding="utf-8")
        (vault / "Daily.md").write_text("[[J/Roles/Acme, Frontend Engineer/Research|Acme research]]", encoding="utf-8")
        self.vault = vault
        self.cfg = CFG | {
            "vault": str(vault),
            "roles_dir": vault / "J" / "Roles",
            "roles_folder": "J/Roles",
            "apps_dir": None,
        }

    def convert(self) -> dict[str, str]:
        shutil.rmtree(
            self.backups, ignore_errors=True
        )  # named by the second, and a test converts more than once in one
        with mock.patch.object(restructure, "BACKUPS", self.backups):
            self.backup, self.converted, self.relinked = restructure.apply(self.cfg)
        return {p.stem: p.read_text(encoding="utf-8") for p in self.folder.glob("*.md")}

    def test_the_folder_ends_with_the_four_current_notes_and_a_backup_of_the_old_ones(self) -> None:
        self.assertEqual([d.name for d in restructure.pending(self.cfg)], ["Acme, Frontend Engineer"])
        notes = self.convert()
        self.assertEqual(sorted(notes), ["Ad", "Application", "Company", "Index"])
        assert self.backup is not None
        self.assertEqual(
            (self.backup / "Roles" / self.folder.name / "Research.md").read_text(encoding="utf-8"), RESEARCH
        )
        self.assertEqual(restructure.pending(self.cfg), [])

    def test_a_title_in_an_older_note_is_carried_across_and_none_is_made_up(self) -> None:
        self.assertIn("\n# Acme: Frontend Engineer\n", self.convert()["Index"])
        for name in ("Company", "Application"):
            self.assertNotRegex((self.folder / f"{name}.md").read_text(encoding="utf-8"), r"(?m)^# ")

    def test_index_properties_are_renamed_and_your_own_values_kept_as_typed(self) -> None:
        index = self.convert()["Index"]
        head = index.split("\n---\n")[0]
        for line in ['skills: "Medium"', 'location: "Remote, country not stated"', "values:", "closes:"]:
            self.assertIn(line, head.splitlines())
        self.assertIn("status: Applied", head)  # typed in Obsidian without quotes: left exactly so
        for gone in ("skills_fit", "remote:", "mission"):
            self.assertNotIn(gone, head)

    def test_index_body_has_the_fixed_sections_with_each_fact_once(self) -> None:
        index = self.convert()["Index"]
        headings = [ln[3:] for ln in index.splitlines() if ln.startswith("## ")]
        self.assertEqual(headings, ["Summary", "Fit", "Before you apply", "My notes"])
        self.assertIn("## Summary\n\nWidgets for schools.", index)
        self.assertIn("- **Skills (Medium):** React is the core of the job.", index)
        self.assertIn("- **Gap:** GraphQL, not evidenced.\n- **Gap:** leading a team.", index)
        self.assertIn("- **Terms:** A London visit each month.", index)
        self.assertIn("- **Check:** Whether applicants in the UK are accepted.", index)
        self.assertNotIn("Listed as", index)
        self.assertNotIn("In this folder", index)

    def test_index_links_the_role_s_other_notes(self) -> None:
        links = (
            "[[J/Roles/Acme, Frontend Engineer/Ad|Advert]] · [[J/Roles/Acme, Frontend Engineer/Company|Company]] · "
            "[[J/Roles/Acme, Frontend Engineer/Application|Application]]"
        )
        self.assertIn(f"\n# Acme: Frontend Engineer\n\n{links}\n\n## Summary\n", self.convert()["Index"])

    def test_a_section_you_wrote_moves_under_my_notes_untouched(self) -> None:
        index = self.convert()["Index"]
        mine = index.split("## My notes")[1]
        self.assertIn("### Cover letter\n\n- My own point about widgets.", mine)

    def test_the_advert_is_kept_word_for_word_and_its_facts_become_properties(self) -> None:
        ad = self.convert()["Ad"]
        self.assertIn('advert: "https://example.com/1"', ad)
        self.assertIn("copied: 2026-12-18", ad)
        self.assertNotIn("**Location:**", ad)
        self.assertTrue(ad.rstrip().endswith("We build widgets.\n\n---\n\nNot a rule, part of the advert."))

    def test_research_is_split_between_the_company_and_the_application(self) -> None:
        notes = self.convert()
        company, application = notes["Company"], notes["Application"]
        self.assertIn("## Mission\n\nWidgets for every school.", company)
        self.assertIn("## Recent news\n\n- Raised a seed round.\n- Opened a Leeds office.", company)
        self.assertNotIn("Red flags", company)
        self.assertIn("- https://example.org/about\n- https://example.org/blog", company)
        earlier = roles.sections(company)[1][roles.EARLIER]
        self.assertEqual(roles.in_earlier(earlier), ("### The company\n\nA longer profile of Acme.", ""))
        self.assertIn("researched: 2026-12-18", company)
        self.assertIn("\nFull research by Claude with web search.", company)
        both = '## Who to address and tone\n\nNot named in the advert.\n\nInformal: "come and build with us".'
        self.assertIn(both, application)
        self.assertIn("## Questions to ask them\n\nHow big is the team?", application)
        self.assertNotIn(roles.WANT, application)
        self.assertIn("moved to the current note layout.", application.split("## Log")[1])

    def test_links_to_the_older_notes_follow_them(self) -> None:
        self.convert()
        self.assertEqual(
            (self.vault / "Daily.md").read_text(encoding="utf-8"),
            "[[J/Roles/Acme, Frontend Engineer/Company|Acme research]]",
        )
        self.assertEqual(self.relinked, 2)  # that note, and the role's own Index, which links to both older notes

    def test_a_copy_in_the_bin_stays_as_it_went_there(self) -> None:
        from rolecrawl import migrate

        old = self.vault / "J" / ".bin" / "Acme" / "2026-12-23-193500 Research" / "Company.md"
        text = "[[J/Roles/Acme, Frontend Engineer/Research|Acme research]] [[Old]]\n"
        old.parent.mkdir(parents=True)
        files.write_text(old, text)
        self.convert()
        migrate.relink(self.vault, self.cfg, {"Old": "New"}, apply=True)
        self.assertEqual(old.read_text(encoding="utf-8"), text)

    def test_a_folder_whose_name_is_not_utf8_waits_until_it_has_another_one(self) -> None:
        shutil.copytree(self.folder, self.folder.with_name("Zed"))
        odd = named_not_in_utf8(self, self.folder.with_name("Zed"))
        (odd / "Mine").mkdir()
        files.write_text(odd / "Mine" / "Calls.md", "[[J/Roles/Acme, Frontend Engineer/Research|Acme]]")
        before = {p.relative_to(odd): p.read_bytes() for p in odd.rglob("*.md")}
        self.assertEqual(restructure.pending(self.cfg), [self.folder])
        self.convert()
        self.assertEqual((self.converted, self.relinked), (1, 2))  # as with no such folder there
        self.assertEqual({p.relative_to(odd): p.read_bytes() for p in odd.rglob("*.md")}, before)
        self.assertEqual(restructure.pending(self.cfg), [])  # so no command waits for init
        renamed = odd.rename(odd.with_name("Café, Chef"))
        self.assertEqual(restructure.pending(self.cfg), [renamed])
        self.convert()
        self.assertEqual(restructure.pending(self.cfg), [])
        self.assertIn("/Company|", files.read_note(renamed / "Mine" / "Calls.md"))

    def test_a_stop_before_any_role_is_converted_leaves_the_next_init_work_and_no_old_link(self) -> None:
        with (
            mock.patch.object(restructure, "convert", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.convert()
        self.assertIn("/Company|", (self.vault / "Daily.md").read_text(encoding="utf-8"))
        self.assertEqual(len(restructure.pending(self.cfg)), 1)

    def test_a_note_that_is_not_utf8_is_named_and_the_rest_are_relinked(self) -> None:
        from rolecrawl import migrate

        (self.vault / "Another.md").write_bytes(b"caf\xe9 [[Old]]\n")
        with mock.patch.object(ui, "warn") as warn:
            self.convert()
            migrate.relink(self.vault, self.cfg, {"Old": "New"}, apply=True)
        self.assertEqual(warn.call_count, 2)
        self.assertIn("Another.md", warn.call_args.args[0])
        self.assertIn("/Company|", (self.vault / "Daily.md").read_text(encoding="utf-8"))

    def test_a_note_whose_links_change_keeps_its_own_line_endings(self) -> None:
        from rolecrawl import migrate, restructure

        note = self.vault / "Daily.md"
        note.write_bytes(b"Mine\r\n[[J/Roles/Acme, Frontend Engineer/Research]] [[Old]]\r\n")
        restructure.relink(self.cfg)
        migrate.relink(self.vault, self.cfg, {"Old": "New"}, apply=True)
        self.assertEqual(
            note.read_bytes(),
            b"Mine\r\n[[J/Roles/Acme, Frontend Engineer/Company]] [[J/Roles/New/Index|Old]]\r\n",
        )

    def test_a_folder_already_converted_is_left_alone(self) -> None:
        first = self.convert()
        self.assertEqual(self.convert(), first)
        self.assertEqual(self.converted, 0)

    def start_again(self, **there: str) -> None:
        """The older role as it was, with these notes in its folder too."""
        shutil.rmtree(self.folder)
        self.folder.mkdir()
        for name, text in ({"Index": INDEX, "Ad": AD, "Research": RESEARCH} | there).items():
            files.write_text(self.folder / f"{name}.md", text)

    def as_it_is_written(self, note: str, once: Callable[[Path], object]) -> Any:
        """Something happens to a note once its new text is worked out, and just before that is written."""
        real, waits = files.write_private, [note]

        def saved(path: Path, text: str) -> None:
            real(path, text)
            if path.parent.name != vault_files.WRITING or "skills_fit" in text.partition('"new"')[2]:
                return  # no note, or one that has only its links changed yet
            if Path(json.loads(text)["note"]).stem in waits:
                once(self.folder / f"{waits.pop()}.md")

        return mock.patch.object(files, "write_private", side_effect=saved)

    def test_what_you_save_in_a_note_as_it_is_converted_is_kept(self) -> None:
        def save(path: Path) -> None:
            with path.open("a", encoding="utf-8") as f:
                f.write("\n## Mine\n\nA line of mine.\n")

        for note in ("Index", "Ad"):
            with self.subTest(note):
                self.start_again()
                save(self.folder / f"{note}.md")
                before = self.convert()
                self.assertIn("A line of mine.", before[note])
                self.start_again()
                with self.as_it_is_written(note, save):
                    self.assertEqual(self.convert(), before)

    def test_what_you_save_in_research_after_it_was_read_waits_for_the_next_init(self) -> None:
        def save(_: Path) -> None:
            files.write_text(self.folder / "Research.md", RESEARCH + "\nA line of mine.\n")

        self.start_again()
        with self.as_it_is_written("Index", save):
            self.assertIn("A line of mine.", self.convert()["Research"])
        self.assertEqual([d.name for d in restructure.pending(self.cfg)], [self.folder.name])
        notes = self.convert()
        kept = "### The company\n\nA longer profile of Acme.\n\n### Sources\n\nA line of mine."
        self.assertEqual(self.earlier(notes["Company"]), kept)  # and what the note had already is not added again
        self.assertEqual(sorted(notes), ["Ad", "Application", "Company", "Index"])

    def earlier(self, note: str) -> str:
        """What a note keeps under Earlier research."""
        return roles.in_earlier(roles.sections(note)[1].get(roles.EARLIER, ""))[0]

    def test_each_line_of_research_that_has_no_place_in_the_new_notes_is_under_earlier_research(self) -> None:
        light = RESEARCH.partition("<!-- deep research -->")[0]
        table = "## Mine\n\n| Asked | Answer |\n|---|---|\n| Pay | Good |"
        for what, research, kept in (
            ("below the sources", f"{light}\nA line of mine.\n", "A line of mine."),
            ("a section above the deep research", RESEARCH.replace("<!-- deep", f"{table}\n\n<!-- deep"), table),
            ("above the first point", light.replace("- **What", "A line of mine.\n\n- **What", 1), "A line of mine."),
            ("above the first part of the deep research", RESEARCH.replace("### The", "Mine.\n\n### The", 1), "Mine."),
            ("a property", light.replace("tags:", "rating: 4\ntags:", 1), "rating: 4"),
            ("a note of your own", "# My title\n\nA line of mine.\n", "# My title\n\nA line of mine."),
            ("one that opens with a line across", "---\nA line of mine.\n", "A line of mine."),
            (
                "beside the date",
                light.replace("rely on.\n", "rely on. Mine.\n", 1),
                "Researched 2026-12-18 by Claude with web search. Check anything you'll rely on. Mine.",
            ),
        ):
            with self.subTest(what):
                self.start_again(Research=research)
                notes = self.convert()
                profile = "### The company\n\nA longer profile of Acme.\n\n" if "### The company" in research else ""
                self.assertEqual(self.earlier(notes["Company"]), profile + kept)
                self.assertEqual(sorted(notes), ["Ad", "Application", "Company", "Index"])

    def test_a_note_with_nothing_researched_in_it_says_that_and_nothing_of_the_older_form_is_kept(self) -> None:
        form = "---\ntags:\n  - job-research\n---\n\n# Acme: company research\n\n"
        never = f'{form}Not researched yet. Run `./scout research "Acme"` before you apply.\n'
        for research, kept in ((never, ""), ("A line of mine.\n", "A line of mine.")):
            with self.subTest(research):
                self.start_again(Research=research)
                company = self.convert()["Company"]
                self.assertIn(roles.NOT_RESEARCHED, company)
                self.assertNotIn("Quick research", company)
                self.assertEqual(self.earlier(company), kept)

    def test_research_for_a_note_that_is_there_already_is_kept_under_earlier_research(self) -> None:
        mine = "---\nmine: 1\n---\n\nMy own words.\n\n## Mission\n\nTheirs, as I see it.\n"
        found = {
            "Company": (
                "### Mission\n\nWidgets for every school.",
                "- Raised a seed round.",
                "A longer profile of Acme.",
            ),
            "Application": ("Not named in the advert.", "### Questions to ask them\n\nHow big is the team?"),
        }
        self.start_again()
        converted = self.convert()
        for there in (("Company",), ("Application",), ("Company", "Application")):
            with self.subTest(there):
                self.start_again(**dict.fromkeys(there, mine))
                notes = self.convert()
                for note, texts in found.items():
                    if note not in there:
                        self.assertEqual(notes[note], converted[note])
                        continue
                    self.assertTrue(notes[note].startswith(mine), notes[note])
                    for text in texts:
                        self.assertIn(text, self.earlier(notes[note]))
                self.assertEqual(sorted(notes), ["Ad", "Application", "Company", "Index"])
                self.assertEqual(restructure.pending(self.cfg), [])

    def test_a_note_that_a_sync_tool_brings_just_before_it_is_made_stops_init_and_is_kept_by_the_next(self) -> None:
        for note in ("Company", "Application"):
            with self.subTest(note):
                self.start_again()
                brought = self.as_it_is_written(note, lambda path: files.write_text(path, "My own words.\n"))
                with brought, self.assertRaises(vault_files.NoteChangedError):
                    self.convert()
                notes = self.convert()
                self.assertTrue(notes[note].startswith("My own words.\n"))
                self.assertIn("### ", self.earlier(notes[note]))

    def test_a_role_whose_conversion_was_stopped_ends_as_any_other_with_nothing_twice(self) -> None:
        def stop(_: Path) -> None:
            raise KeyboardInterrupt

        mine = "## Mission\n\nTheirs, as I see it.\n"
        for what, research in (
            ("as it was", RESEARCH.replace("**Red flags:** Not found", "**Red flags:** None found.")),
            ("a section of yours at the end", f"{RESEARCH}\n## Mine\n\nWords of mine.\n"),
            ("spaces at the end of a line", RESEARCH.replace("A longer", "Words of mine. \nA longer", 1)),
            (
                "spaces in a line for each note",
                RESEARCH.replace("for every", "for  \nevery").replace("How", "Now? \nHow"),
            ),
            ("a quote", RESEARCH.replace("A longer", "> Words of mine.\n>\n> More.\n\nA longer", 1)),
            ("a line in no part of it", RESEARCH.replace("<!-- deep", "## Mine\n\nWords of mine. \n\n<!-- deep")),
        ):
            for there in ({}, {"Company": mine}, {"Application": mine}, {"Company": mine, "Application": mine}):
                self.start_again(Research=research, **there)
                whole = self.convert()
                self.assertEqual("".join(whole.values()).count("Words of mine."), research.count("Words of mine."))
                for stopped_at in ("Company", "Application", "Ad", "Index"):
                    with self.subTest(what, stopped_at=stopped_at, there=[*there]):
                        self.start_again(Research=research, **there)
                        with self.as_it_is_written(stopped_at, stop), self.assertRaises(KeyboardInterrupt):
                            self.convert()
                        self.assertEqual(self.convert(), whole)
