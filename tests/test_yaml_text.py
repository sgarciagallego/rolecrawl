"""Tests for yaml_text.py: a property you typed is read whole in each form YAML allows, or said to be unread."""

from __future__ import annotations

import unittest

from rolecrawl import yaml_text


def read(value: str, after: str = "role: x") -> str | None:
    """`motivation` as read from a note whose property is written as `value`, with another property below it."""
    return yaml_text.read(f"---\ncompany: Acme\nmotivation:{value}\n{after}\n---\n\nmotivation: body\n", "motivation")


class ReadingWhatYouTyped(unittest.TestCase):
    """A sentence comes back on one line, whole. What cannot be read for certain is None, never empty."""

    def test_a_sentence_reads_the_same_in_every_form(self) -> None:
        for value in (
            " My sister reads braille.",
            " My sister\n  reads\n\n    braille.",
            "\n  My sister\n  reads braille.",
            "\n\n  # why\n  My sister reads braille. # true",
            ' "My sister reads braille."',
            ' "My sister\n  reads braille." # true',
            '\n  "My sister\n\n  reads braille."',
            ' "My sister re\\\n  ads\\\n  \\ braille."',
            ' "My\\x20sister\\_reads\\tbraille."',
            " 'My sister\n  reads braille.'",
            " |\n  My sister\n  reads braille.",
            " |2-\n  My sister reads braille.",
            " >+\n  My sister\n\n  reads braille.\n",
            " >- # why\n  My sister reads braille.",
            "\n  >-\n    My sister reads braille.",
            "\n  - My sister\n    reads braille.",
            "\n- My sister reads braille.",
            "\n- My sister reads braille.\n\n# why, at the margin\n# and more",
        ):
            with self.subTest(value):
                said = read(value)
                self.assertIsNotNone(said)
                self.assertEqual(" ".join((said or "").split()), "My sister reads braille.")

    def test_it_reads_the_same_with_windows_line_ends_and_as_the_last_property(self) -> None:
        text = "---\r\nmotivation: My sister\r\n  reads braille.\r\n---\r\n"
        self.assertEqual(yaml_text.read(text, "motivation"), "My sister reads braille.")

    def test_quotes_and_hashes_inside_a_sentence_are_kept(self) -> None:
        for value, said in (
            (" 'It''s\n  C# I like'", "It's C# I like"),
            (' "They say \\"open\\"\n  and # mean it"', 'They say "open" and # mean it'),
            (" |\n  # one\n  key: two", "# one key: two"),
            (" One thing: the team", "One thing: the team"),
            (' "\\ud83d\\ude00 \\U0001F600"', "\U0001f600 \U0001f600"),
        ):
            self.assertEqual(read(value), said)

    def test_nothing_null_a_tilde_and_a_comment_alone_are_empty(self) -> None:
        for value in (
            "",
            " ",
            " null",
            " ~",
            " Null # later",
            " []",
            ' ""',
            " ''",
            " |-",
            " # later",
            "\n  null",
            "\n  -",
        ):
            with self.subTest(value):
                self.assertEqual(read(value), "")
        self.assertEqual(yaml_text.read("---\nrole: x\n---\n", "motivation"), "")
        self.assertEqual(read(' "null"'), "null")

    def test_the_names_of_the_properties_are_those_at_the_margin(self) -> None:
        note = """---
company: Acme
"why now": |
  because: of this
people:
- Ana: 1
  - Li
a:b: c
empty:
# not: one
---

body: text
"""
        self.assertEqual(yaml_text.keys(note), ["company", '"why now"', "people", "a:b", "empty"])
        for name, said in (('"why now"', "because: of this"), ("a:b", "c"), ("empty", "")):
            self.assertEqual(yaml_text.read(note, name), said)

    def test_a_property_is_empty_only_when_nothing_of_yours_stands_beside_it(self) -> None:
        for value in ("", " ", ' ""', " ''", " null", " ~"):
            with self.subTest(value):
                self.assertTrue(yaml_text.is_empty(f"---\napplied:{value}\nrole: x\n---\n", "applied"))
        self.assertTrue(yaml_text.is_empty("---\nrole: x\n---\napplied: in the text\n", "applied"))
        for value in (
            " 2026-12-09",
            " # ask Sam",
            "\n  2026-12-09",
            "\n  # ask Sam",
            "\napplied: 2026-12-09",
            " {a: b}",
        ):
            with self.subTest(value):
                self.assertFalse(yaml_text.is_empty(f"---\napplied:{value}\nrole: x\n---\n", "applied"))

    def test_half_of_an_emoji_typed_as_an_escape_is_a_question_mark_and_both_halves_are_the_emoji(self) -> None:
        self.assertEqual(read(r' "\ud800 Chef"'), "? Chef")
        self.assertEqual(read(r' "Chef \U0000DE00"'), "Chef ?")
        self.assertEqual(read(r' "\ud83d\ude00 Chef"'), "😀 Chef")

    def test_a_form_that_cannot_be_read_for_certain_is_none(self) -> None:
        for value in (
            " {why: braille}",
            " [braille, sister]",
            " &why braille",
            " *why",
            " !!str braille",
            " @braille",
            "\n  why: braille",
            "\n  - why: braille\n  - [a]",
            ' "never closed',
            " 'never closed\n  at all",
            ' "Great" is what they say',
            ' "no such \\q escape"',
            ' "past the last \\UFFFFFFFF character"',
            " My sister # reads\n  braille.",
            " My sister\nreads braille.",
            "\n  - My sister\n# why, at the margin\n  - reads braille",
            "\n- My sister\n\n# why, at the margin\n# and more\n- reads braille",
            "\n# why, at the margin\n  My sister reads braille",
            " once\nmotivation: twice",
            " |x\n  braille",
        ):
            with self.subTest(value):
                self.assertIsNone(read(value))


class ReadingOneNoteManyTimes(unittest.TestCase):
    def test_a_note_is_split_into_lines_once_for_all_that_is_read_of_it(self) -> None:
        yaml_text._lines.cache_clear()
        note = "---\nrole: Nurse\nrole_id: 7\nnotes:\u00a0wide\ntags:\n---\n"
        said = {key: yaml_text.read(note, key) for key in ("role", "role_id", "notes", "tags", "rol")}
        self.assertEqual(said, {"role": "Nurse", "role_id": "7", "notes": "wide", "tags": "", "rol": ""})
        self.assertEqual(yaml_text._lines.cache_info().misses, 1)


class SettingAProperty(unittest.TestCase):
    """A property is replaced whole, and every other line of the note stays as it is."""

    def test_a_list_at_the_margin_goes_whole_and_the_properties_can_still_be_read(self) -> None:
        for value, kept in (
            ("\n- Rejected", ""),
            (" \n- Rejected\n- To draft", ""),
            ("\n\n- Rejected\n\n  - more\n    of it\n-", ""),
            (" # mine\n- Rejected\n  # deeper", ""),
            ("\n- Rejected\n# why\n  and more", "\n# why"),
            ("\n# why\n- Rejected\n# more\n\n- To draft\n# below it", "\n# why\n# more\n# below it"),
        ):
            for after in ("\nrole: x\n- not of it", "\ntags:\n- job-role", ""):
                with self.subTest(value, after=after):
                    note = f"---\ncompany: Acme\nstatus:{value}{after}\n---\n\nstatus:\n- in the text\n"
                    now = yaml_text.set_field(note, "status", "Applied")
                    whole = f'---\ncompany: Acme\nstatus: "Applied"{kept}{after}\n---\n\nstatus:\n- in the text\n'
                    self.assertEqual(now, whole)
                    self.assertEqual(yaml_text.read(now, "status"), "Applied")

    def test_every_other_form_is_replaced_as_it_was_before(self) -> None:
        for value, left in (
            (" Rejected", ""),
            ("", ""),
            (' ""', ""),
            ("\n  - Rejected\n\n  - To draft", ""),
            (" Rejected\n  and more\n# why", "\n# why"),
            ("\n# why", "\n# why"),
            (" Rejected\n- no list of it", "\n- no list of it"),
            (" |\n  - Rejected", ""),
        ):
            with self.subTest(value):
                note = f"---\nstatus:{value}\nrole: x\n---\n"
                now = yaml_text.set_field(note, "status", "Applied")
                self.assertEqual(now, f'---\nstatus: "Applied"{left}\nrole: x\n---\n')

    def test_a_property_put_back_as_it_was_has_its_list_again_and_no_comment_twice(self) -> None:
        before = "---\nstatus:\n# why\n- Rejected\n# more\n- To draft\nrole: x\n---\n"
        now = yaml_text.set_field(before, "status", "Shortlisted")
        back = "---\nstatus:\n- Rejected\n- To draft\n# why\n# more\nrole: x\n---\n"
        self.assertEqual(yaml_text.as_in(before, now, "status"), back)
