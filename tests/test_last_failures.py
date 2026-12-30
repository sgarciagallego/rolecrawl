"""Tests for last_failures.py: what failed last, until it works again."""

from __future__ import annotations

import errno
import json
import unittest
from datetime import date, datetime
from unittest import mock

from rolecrawl import files, last_failures, saved_files
from rolecrawl.last_failures import AIS, COMMANDS, REFUSALS

from .support import own_state_folder


class LastFailures(unittest.TestCase):
    def setUp(self) -> None:
        own_state_folder(self)
        self.file = saved_files.saved(last_failures.FILE)

    def test_a_failure_stays_until_that_one_works_again(self) -> None:
        last_failures.failed(COMMANDS, "add", "vault-away", "Your vault is not there.")
        last_failures.failed(COMMANDS, "run", "no-network", "No network.")
        last_failures.failed(AIS, "claude-code", "ai-signed-out", "It is signed out.")
        self.assertEqual(
            {k: [*v] for k, v in last_failures.read().items()},
            {COMMANDS: ["add", "run"], AIS: ["claude-code"], REFUSALS: []},
        )
        last_failures.worked(COMMANDS, "add")
        last_failures.worked(AIS, "claude-code")
        last_failures.worked(AIS, "codex")
        found = last_failures.read()
        self.assertEqual({k: [*v] for k, v in found.items()}, {COMMANDS: ["run"], AIS: [], REFUSALS: []})
        failure = found[COMMANDS]["run"]
        self.assertEqual((failure.cause, failure.words), ("no-network", "No network."))
        self.assertLess(abs((datetime.now() - failure.at).total_seconds()), 60)

    def test_the_last_one_takes_the_place_of_the_one_before(self) -> None:
        for cause in ("vault-away", "no-network"):
            last_failures.failed(COMMANDS, "run", cause, "words")
        self.assertEqual(last_failures.read()[COMMANDS]["run"].cause, "no-network")

    def test_a_refusal_stays_beside_a_later_failure_until_that_ai_answers(self) -> None:
        last_failures.failed(REFUSALS, "claude-code", "ai-signed-out", "It is signed out.")
        last_failures.failed(AIS, "claude-code", "ai-unreached", "It cannot be reached.")
        last_failures.worked(AIS, "codex")
        found = last_failures.read()
        self.assertEqual(found[REFUSALS]["claude-code"].cause, "ai-signed-out")
        self.assertEqual(found[AIS]["claude-code"].cause, "ai-unreached")
        last_failures.worked(AIS, "claude-code")
        self.assertEqual(last_failures.read(), {COMMANDS: {}, AIS: {}, REFUSALS: {}})

    def test_the_time_is_that_of_the_stop_when_the_command_went_on_after_it(self) -> None:
        last_failures.failed(COMMANDS, "run", "stopped", "words", at=datetime(2026, 12, 24, 7, 1))
        self.assertEqual(last_failures.read()[COMMANDS]["run"].at, datetime(2026, 12, 24, 7, 1))

    def test_the_time_is_saved_with_its_offset(self) -> None:
        last_failures.failed(COMMANDS, "add", "stopped", "words")
        at = json.loads(self.file.read_text(encoding="utf-8"))[COMMANDS]["add"]["at"]
        self.assertRegex(at, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d[+-]\d\d:\d\d$")

    def test_what_works_and_had_not_failed_writes_nothing(self) -> None:
        last_failures.worked(AIS, "codex")
        self.assertFalse(self.file.exists())

    def test_a_damaged_file_is_read_as_empty_and_started_again(self) -> None:
        for text in ("{", "null", "[]", '{"commands": 3}', '{"commands": {"add": 3, "run": {"at": "x"}}}', "[" * 99999):
            with self.subTest(text[:40]):
                self.file.write_text(text, encoding="utf-8")
                self.assertEqual(last_failures.read(), {COMMANDS: {}, AIS: {}, REFUSALS: {}})
                last_failures.worked(COMMANDS, "draft")
                last_failures.failed(COMMANDS, "draft", "stopped", "words")
                self.assertEqual([*last_failures.read()[COMMANDS]], ["draft"])

    def test_one_that_cannot_be_saved_stops_nothing(self) -> None:
        for refused in (
            OSError(errno.ENOSPC, "full"),
            PermissionError(errno.EACCES, "no"),
            saved_files.StateBusyError("busy"),
        ):
            with self.subTest(refused), mock.patch.object(files, "write_whole", side_effect=refused):
                last_failures.failed(COMMANDS, "add", "stopped", "words")
                self.assertEqual(last_failures.since(date(2026, 12, 30)), date(2026, 12, 30))
        self.assertFalse(self.file.exists())

    def test_the_day_of_the_update_is_kept_and_failures_leave_it_alone(self) -> None:
        self.assertEqual(last_failures.since(date(2026, 12, 30)), date(2026, 12, 30))
        last_failures.failed(COMMANDS, "add", "stopped", "words")
        last_failures.worked(COMMANDS, "add")
        self.assertEqual(last_failures.since(date(2027, 1, 30)), date(2026, 12, 30))


if __name__ == "__main__":
    unittest.main()
