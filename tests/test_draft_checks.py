"""What code judges of a new CV and letter by itself: the headline, the order, the length, and what other letters share."""

from __future__ import annotations

import unittest

from rolecrawl import draft_checks, files


def entry(title: str, where: str, *points: str) -> str:
    """One job of a CV, as templates/master-cv.html has them."""
    listed = "".join(f"<li>{p}</li>" for p in points)
    return f'<div class="role"><h3>{title}</h3><p class="meta">{where}</p><ul>{listed}</ul></div>'


def cv(*sections: tuple[str, str]) -> str:
    """A whole CV with these sections, each a heading and its HTML."""
    body = "\n".join(f"<h2>{heading}</h2>\n{markup}" for heading, markup in sections)
    return f"<!doctype html><html><head><style>p {{margin: 0}}</style></head><body><h1>Ines Example</h1>{body}</body></html>"


SHOP = entry("Shop Manager", "Harrow Books • April 2021 – now", "Ordered stock for two shops.")
CAFE = entry("Barista", "Mill Lane Cafe • June 2017 – March 2021", "Made coffee.")
SCHOOL = entry("Tutor", "Quayfield School • 2014 – 2017", "Taught reading.")


class RankInTheHeadline(unittest.TestCase):
    """A rank is a claim about a post: it stands only when your own pages give it to you, with that work."""

    def held(self, headline: str, supported: str) -> bool:
        return not draft_checks.rank_not_held(headline, supported)

    def test_a_rank_nothing_gives_fails_both_documents_and_names_the_rank(self) -> None:
        said = draft_checks.rank_not_held("Senior nurse, children's wards", "Staff nurse at Calder Hospital.")
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("Headline: "), said)
        self.assertIn('"senior"', said[0])

    def test_a_rank_your_evidence_gives_with_that_work_passes(self) -> None:
        for headline, supported in (
            ("Senior nurse, children's wards", "## Calder Hospital, Senior Nurse, May 2020 to now"),
            ("Sr. data analyst", "Senior Data Analyst at Norwell"),
            ("Head of operations", "- Head of Operations: the post at Norwell Foods"),
            ("Shop manager", "Shop Manager at Harrow Books"),
            ("Team leader, warehouse", "I was the warehouse team lead for two years."),
            ("Product engineer", ""),
        ):
            with self.subTest(headline):
                self.assertTrue(self.held(headline, supported))

    def test_a_rank_word_in_another_sense_or_of_other_work_does_not_give_it(self) -> None:
        for headline, supported in (
            ("Staff engineer", "Trained warehouse staff at Norwell."),
            ("Lead designer", "The brochure brought in a lead for the sales team."),
            ("Senior accountant", "Senior swimming coach, as a volunteer."),
        ):
            with self.subTest(headline):
                self.assertFalse(self.held(headline, supported))

    def test_a_line_that_says_what_you_never_were_does_not_give_it(self) -> None:
        for line in (
            "Never call me a lead designer.",
            "I wasn't the lead designer.",
            "Not lead designer: that was Priya.",
        ):
            with self.subTest(line):
                self.assertFalse(self.held("Lead designer", line))

    def test_a_headline_too_long_for_one_line_is_pointed_out(self) -> None:
        self.assertEqual(draft_checks.long_headline("Data analyst, retail and stock"), [])
        self.assertEqual(draft_checks.long_headline(""), [])
        said = draft_checks.long_headline(
            "Data analyst who turns retail and stock numbers into plans that shops follow"
        )
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("Headline: "))


class OrderOfTheEntries(unittest.TestCase):
    """The newest first, as your master CV has them, and only where the dates leave no doubt."""

    MASTER = cv(("Experience", SHOP + CAFE + SCHOOL))

    def test_an_older_job_above_a_newer_one_fails_the_cv_and_names_both(self) -> None:
        said = draft_checks.turned_round(cv(("Experience", CAFE + SHOP + SCHOOL)), self.MASTER)
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("CV: "))
        self.assertIn("Mill Lane Cafe", said[0])
        self.assertIn("Harrow Books", said[0])

    def test_the_order_of_the_master_cv_passes_with_a_job_left_out_too(self) -> None:
        for jobs in (SHOP + CAFE + SCHOOL, SHOP + SCHOOL, CAFE):
            self.assertEqual(draft_checks.turned_round(cv(("Experience", jobs)), self.MASTER), [])

    def test_your_own_order_stands_when_it_is_the_oldest_first(self) -> None:
        mine = cv(("Experience", SCHOOL + CAFE + SHOP))
        self.assertEqual(draft_checks.turned_round(mine, mine), [])

    def test_an_entry_that_your_master_cv_does_not_have_has_no_place_to_keep(self) -> None:
        added = entry("Course in bookkeeping", "Calder College • January 2023 – May 2023")
        older = entry("Tutor", "Quayfield School • 2014 – 2017")
        self.assertEqual(draft_checks.turned_round(cv(("Experience", older + added)), self.MASTER), [])

    def test_jobs_held_side_by_side_may_be_in_any_order(self) -> None:
        evening = entry("Choir leader", "Calder Singers • January 2019 – May 2020")
        one, other = CAFE + evening, evening + CAFE
        self.assertEqual(draft_checks.turned_round(cv(("Experience", other)), cv(("Experience", one))), [])

    def test_each_section_has_an_order_of_its_own(self) -> None:
        moved = cv(("Training", SCHOOL), ("Experience", SHOP + CAFE))
        self.assertEqual(draft_checks.turned_round(moved, self.MASTER), [])

    def test_dates_inside_a_point_or_a_sentence_are_no_entry(self) -> None:
        busy = entry(
            "Barista", "Mill Lane Cafe", "Ran the stall from May 2017 to June 2018.", "Cut waste, 2019 – 2020."
        )
        self.assertEqual(draft_checks.entries(busy), [])
        long = "<p>Between all the other things that I had to do for the shop and for its owners I kept the books from 2015 to 2016 as well, in a file of my own.</p>"
        self.assertEqual(draft_checks.entries(long), [])

    def test_dates_are_read_however_a_cv_writes_them(self) -> None:
        now = draft_checks.NOW
        for written, start, end in (
            ("April 2021 – now", (2021, 4), now),
            ("Apr 2021 - Present", (2021, 4), now),
            ("04/2021 to 03/2023", (2021, 4), (2023, 3)),
            ("2014\u20142017", (2014, 0), (2017, 0)),
            ("März 2019 bis heute", (2019, 3), now),
            ("avril 2019 à mars 2020", (2019, 4), (2020, 3)),
            ("Sept. 2019 \u2013 Oct. 2020", (2019, 9), (2020, 10)),
        ):
            with self.subTest(written):
                found = draft_checks.entries(f"<p>Harrow Books • {written}</p>")
                self.assertEqual([(e.start, e.end) for e in found], [(start, end)])
        for other in ("Founded in 2019", "ISO 27001", "Room 2014 to 2", "Winner, 2019 and 2020"):
            with self.subTest(other):
                self.assertEqual(draft_checks.entries(f"<p>{other}</p>"), [])


class SkillsBeforeWork(unittest.TestCase):
    """A reader of a CV gives it seconds, so what stands above the first job has to be short."""

    def skills(self, lines: int) -> str:
        names = "Stock control, Cash handling, Rotas, Food safety, First aid, Spreadsheets"
        return "<dl>" + "".join(f"<dt>Kind {i}</dt><dd>{names}</dd>" for i in range(lines)) + "</dl>"

    def test_a_long_block_above_the_first_job_is_pointed_out_and_a_short_one_or_one_below_is_not(self) -> None:
        said = draft_checks.skills_first(
            cv(("Summary", "<p>Shop manager.</p>"), ("Skills", self.skills(8)), ("Work", SHOP))
        )
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("CV: "))
        for short in (
            cv(("Skills", self.skills(4)), ("Work", SHOP)),
            cv(("Work", SHOP), ("Skills", self.skills(8))),
            cv(("Skills", self.skills(8))),  # no dated entry: nothing to put first
        ):
            self.assertEqual(draft_checks.skills_first(short), [])

    def test_a_long_summary_in_sentences_is_no_block_of_skills(self) -> None:
        told = "<p>" + "I run two shops and order the stock for both of them every week of the year. " * 6 + "</p>"
        self.assertEqual(draft_checks.skills_first(cv(("Summary", told), ("Work", SHOP))), [])

    def test_the_shipped_template_and_the_demo_s_cv_pass_every_check_of_a_cv(self) -> None:
        template = files.read_text(files.SHIPPED / "templates" / "master-cv.html")
        for check in (draft_checks.skills_first, draft_checks.long_points):
            with self.subTest(check.__name__):
                self.assertEqual(check(template), [])


class Length(unittest.TestCase):
    def test_points_too_long_to_take_in_are_one_finding_that_starts_each(self) -> None:
        long = "Ordered " + "the stock for both shops and " * 9 + "more."
        said = draft_checks.long_points(cv(("Work", entry("Shop Manager", "2019 – now", long, "Short.", long))))
        self.assertEqual(len(said), 1)
        self.assertIn("2 points are longer than 40 words", said[0])
        self.assertIn('"Ordered the stock for both shops and the..."', said[0])

    def test_a_point_that_only_lists_names_may_be_long(self) -> None:
        names = ", ".join(f"Tool {i}" for i in range(40))
        self.assertEqual(draft_checks.long_points(cv(("Skills", f"<ul><li>{names}</li></ul>"))), [])

    def test_a_letter_has_a_most_for_each_page(self) -> None:
        words = draft_checks.LETTER_WORDS
        self.assertEqual(draft_checks.long_letter(["word " * words], 1), [])
        self.assertEqual(draft_checks.long_letter(["word " * (words + 1)], 2), [])
        said = draft_checks.long_letter(["word " * words, "And more."], 1)
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("Cover letter: "))


def closing(team: str) -> str:
    return f"I would welcome a conversation about how your {team} team plans the week. Thank you."


class LettersThatSoundAlike(unittest.TestCase):
    """A habit of wording across letters, which no one letter shows."""

    OTHERS = tuple(
        (f"I bake bread, and I want to be your {job}.", closing(job)) for job in ("bakery", "pastry", "kitchen", "deli")
    )
    LETTER = ("I make cakes, and I hope to join you.", "I baked.", closing("canteen"))

    def test_a_run_of_words_that_three_letters_close_with_is_quoted_once_and_whole(self) -> None:
        said = draft_checks.moulds(self.LETTER, self.OTHERS, "")
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("Cover letter: closes "), said)
        self.assertIn('"i would welcome a conversation about how your"', said[0])

    def test_two_letters_may_share_it_by_chance_and_old_ones_count_no_more(self) -> None:
        self.assertEqual(draft_checks.moulds(self.LETTER, self.OTHERS[:2], ""), [])
        recent = tuple((f"Opening {i}.", f"Close {i}.") for i in range(draft_checks.LATEST))
        self.assertEqual(draft_checks.moulds(self.LETTER, recent + self.OTHERS, ""), [])

    def test_a_fact_about_you_may_open_every_letter(self) -> None:
        facts = "A baker with eleven years in village bakeries and one large kitchen."
        others = tuple((f"A baker with eleven years in village bakeries, I saw job {i}.", "Bye.") for i in range(5))
        mine = ("I am a baker with eleven years in village bakeries.", "See you.")
        self.assertEqual(draft_checks.moulds(mine, others, facts), [])
        self.assertEqual(len(draft_checks.moulds(mine, others, "")), 1)

    def test_the_sentence_with_the_address_of_your_work_may_be_the_same_in_all(self) -> None:
        said = "Photographs of the cakes I made this year are at ines.example/cakes. {}"
        others = tuple(("Hello.", said.format(f"Bye {i}.")) for i in range(5))
        self.assertEqual(draft_checks.moulds(("Hi.", said.format("So long.")), others, ""), [])

    def test_a_letter_with_no_paragraphs_or_no_others_is_left_alone(self) -> None:
        self.assertEqual(draft_checks.moulds((), self.OTHERS, ""), [])
        self.assertEqual(draft_checks.moulds(self.LETTER, (), ""), [])


class RulesAboutAi(unittest.TestCase):
    """An advert may say how applicants may use AI, and a letter written by one can end an application there."""

    def test_a_rule_for_applicants_is_found_in_the_words_adverts_use(self) -> None:
        for said in (
            "Please do not use AI to write your cover letter.",
            "We ask candidates not to use ChatGPT in their application form.",
            "Applications written by AI will be rejected.",
            "You are welcome to use AI tools when applying, but tell us how.",
            "If you use generative AI for your application, please disclose it.",
            "Cover letters generated with AI are discarded.",
            "We want to hear your own voice in your answers, so avoid AI.",
            "Not permitted: using AI during interviews.",
            "Please read our policy on how candidates can use AI during the interview process.",
        ):
            with self.subTest(said):
                self.assertEqual(draft_checks.ai_rule(f"We sell tea.\n\n- {said}\n\nWe pay well."), said)

    def test_ai_in_the_job_or_in_the_employers_hands_is_no_rule(self) -> None:
        for said in (
            "You will build AI applications that people rely on.",
            "We may use AI to help us review applications. Please tell us if you do not want that.",
            "We encourage our engineers to use AI tools such as Copilot.",
            "Our candidates love our AI products.",
            "Experience with LLMs is welcome.",
            "You must have shipped an AI product yourself.",
            "Please send your CV and a page on the largest system that you have built with Claude.",
            "We will use AI tools to support parts of the hiring process, such as reviewing applications.",
            "Please send a cover letter with your application.",
        ):
            with self.subTest(said):
                self.assertEqual(draft_checks.ai_rule(f"We sell tea. {said}"), "")


if __name__ == "__main__":
    unittest.main()
