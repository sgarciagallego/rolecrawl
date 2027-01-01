"""What code judges of a new CV and letter by itself: the headline, the order, the length, and what other letters share."""

from __future__ import annotations

import tomllib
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


NO_TITLES = cv(("Summary", "<p>Works with people.</p>"))


class RankInTheHeadline(unittest.TestCase):
    """A rank is a claim about a post: it stands only when one of your own titles gives it to you, with that work."""

    EVIDENCE = (
        "# Evidence\n\nReported to the Head of Operations.\n\n## Norwell Foods, Planner, May 2020 to now\n\n"
        "- Trained the warehouse staff with the Senior Buyer.\n\n"
        "## References\n\n### Dana Smith, Head of Operations, 2021\n\n- At Norwell Foods\n"
    )

    def said(self, headline: str, evidence: str, master: str = NO_TITLES) -> list[str]:
        return draft_checks.rank_not_held(headline, draft_checks.titles_held(evidence, master))

    def test_a_rank_no_title_gives_fails_both_documents_and_names_the_rank(self) -> None:
        said = self.said("Senior nurse, children's wards", "## Calder Hospital, Staff Nurse, May 2020 to now")
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("Headline: "), said)
        self.assertIn('"senior"', said[0])

    def test_a_rank_that_a_title_of_yours_gives_with_that_work_passes(self) -> None:
        for headline, evidence in (
            ("Senior nurse, children's wards", "## Calder Hospital, Senior Nurse, May 2020 to now"),
            ("Sr. data analyst", "## Norwell\n\nSenior Data Analyst, 2019 to 2021"),
            ("Head of operations", "## Titles I can use\n\n- Head of Operations: the post at Norwell Foods"),
            ("Shop manager", "## Titles I can use\n\n| Shop Manager | For retail |"),
            ("Team leader, warehouse", "## Norwell, Warehouse Team Lead (not full-time), 2019 to 2021"),
            ("Head baker", "## No 5 Bakery, Head Baker, 2019 to 2021"),
            ("CTO", "## Norwell, Chief Technology Officer, 2019 to 2021"),
            ("Chief executive", "## Norwell, CEO, 2019 to 2021"),
            ("Headteacher", "## Quayfield School, Head Teacher, 2019 to 2021"),
            ("Deputy headteacher", "## Quayfield School, Deputy Head Teacher, 2019 to 2021"),
            ("Senior buyer", "## Norwell, Buyer, 2019 to 2021\n\n- Promoted to Senior Buyer in 2020."),
            ("Product engineer", "## Norwell, Baker, 2019 to 2021"),
        ):
            with self.subTest(headline):
                self.assertEqual(self.said(headline, evidence), [])

    def test_a_title_in_the_master_cv_counts_however_it_stands_beside_its_dates(self) -> None:
        for markup in (
            entry("Shop Manager", "Harrow Books • April 2021 – now", "Ordered stock."),
            "<p><b>Shop Manager</b><br>Harrow Books, 2019 – now</p>",
            "<p>Harrow Books, 2019 – now</p><p>Shop Manager</p>",
            "<table><tr><td>Shop Manager</td><td>2019 – now</td></tr></table>",
        ):
            with self.subTest(markup):
                self.assertEqual(self.said("Shop manager", "", cv(("Work", markup))), [])
        called = cv(("Work", CAFE)).replace("</h1>", "</h1><p>Shop manager</p>")
        self.assertEqual(self.said("Shop manager", "", called), [])
        self.assertEqual(len(self.said("Shop manager", "", cv(("Work", CAFE)))), 1)

    def test_the_post_of_somebody_else_does_not_give_it(self) -> None:
        for headline in ("Head of operations", "Senior buyer"):
            with self.subTest(headline):
                self.assertEqual(len(self.said(headline, self.EVIDENCE)), 1)
        for title in (
            "Assistant to the Managing Director",
            "Planner, reporting to the Managing Director",
            "Assistant Managing Director",
            "Deputy Managing Director",
        ):
            with self.subTest(title):
                self.assertEqual(len(self.said("Managing director", f"## Norwell, {title}, 2019 to 2021")), 1)
        referee = cv(("Work", CAFE), ("References", "<h3>Dana Smith, Head Barista</h3><p>Since 2019 – now</p>"))
        self.assertEqual(len(self.said("Head barista", "", referee)), 1)

    def test_a_rank_word_of_other_work_or_that_the_list_denies_does_not_give_it(self) -> None:
        for headline, evidence in (
            ("Senior accountant", "## Calder Pool, Senior Swimming Coach, 2019 to 2021"),
            ("Lead designer", "## Titles I can use\n\n- Designer, never lead designer"),
            ("Lead designer", "## Titles I can use\n\n- Do not use lead designer\n- Designer"),
            ("CFO", "## Norwell, Chief Technology Officer, 2019 to 2021"),
            ("Headteacher", "## Quayfield School, Teacher, 2019 to 2021"),
        ):
            with self.subTest(headline, evidence=evidence):
                self.assertEqual(len(self.said(headline, evidence)), 1)

    def test_every_line_counts_when_no_title_can_be_told_from_the_rest(self) -> None:
        self.assertEqual(self.said("Head baker", "I have been the head baker of a village for years."), [])
        self.assertEqual(len(self.said("Head baker", "I bake.")), 1)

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

    def test_two_entries_are_compared_only_within_a_section_of_your_master_cv(self) -> None:
        old = entry("Course in baking", "Calder College • 2012 – 2013")
        new = entry("Course in bookkeeping", "Calder College • January 2018 – May 2018")
        studies = cv(("Experience", SHOP + CAFE), ("Education", old + new))  # the oldest first, as you chose
        self.assertEqual(draft_checks.turned_round(studies, studies), [])
        one_list = cv(("Experience", CAFE + SHOP), ("Education", old + new))
        self.assertEqual(len(draft_checks.turned_round(one_list, studies)), 1)
        joined = cv(("Experience and education", old + SHOP))  # your master CV never says which goes first
        self.assertEqual(draft_checks.turned_round(joined, studies), [])
        both_ways = cv(("Experience", SHOP + CAFE), ("Volunteering", CAFE + SHOP))  # and here it says both
        self.assertEqual(draft_checks.turned_round(cv(("Experience", CAFE + SHOP)), both_ways), [])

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
        demo = files.SHIPPED / "data" / "demo"
        shown = files.read_text(demo / "cv.html")
        letter = tomllib.loads(files.read_text(demo / "letter.toml"))["letter"]
        paragraphs = letter["paragraphs"]
        for page in (template, shown):
            for check in (draft_checks.skills_first, draft_checks.long_points, draft_checks.many_points):
                with self.subTest(check.__name__):
                    self.assertEqual(check(page), [])
        evidence = files.read_text(demo / "Evidence.md")
        self.assertEqual(draft_checks.asides(shown, paragraphs), [])
        self.assertEqual(draft_checks.three_times(paragraphs, shown), [])
        self.assertEqual(draft_checks.only_in_the_letter(paragraphs, shown, evidence, ""), [])
        self.assertIn("Learning Designer role", paragraphs[0])
        self.assertEqual(draft_checks.ends_on_thanks(paragraphs), [])
        self.assertEqual(draft_checks.long_letter(paragraphs, 1), [])


class StartOfAPoint(unittest.TestCase):
    """A reader goes down the first words of a list of points, so each starts with what you did."""

    TURNED = "Shops get their order by noon: moved the round to the night before."

    def said(self, *points: str, master: str = cv(("Work", SHOP)), lang: str = "en-GB") -> list[str]:
        page = cv(("Work", entry("Shop Manager", "2019 – now", *points))).replace("<html>", f'<html lang="{lang}">')
        return draft_checks.turned_points(page, master)

    def test_a_result_that_stands_before_the_work_is_pointed_out(self) -> None:
        for point in (
            self.TURNED,
            "Opening a stall takes an hour: I drew up one list for all of them.",
            "Two shops share one rota now: co-led the change.",
        ):
            with self.subTest(point):
                said = self.said("Cut waste by a third.", point)
                self.assertIn("CV: a point says what came of the work before what you did", said[0])
                self.assertIn(" ".join(point.split()[:5]), said[0])

    def test_a_point_that_starts_with_its_verb_or_a_label_stands(self) -> None:
        for point in (
            "Cut the time to open a stall to an hour, with one list for all of them.",
            "Led the move to one rota: trained two managers, and wrote the guide.",
            "Carefully moved the stock: counted it twice.",
            "Languages: learned Welsh.",
            "Ran a Phase I trial of the new till.",
            "Tools for the till: Excel and a scanner.",
        ):
            with self.subTest(point):
                self.assertEqual(self.said(point), [])

    def test_i_is_pointed_out_with_its_words(self) -> None:
        said = self.said("Opened a second shop, where I trained the staff.", "Ordered stock. I've cut waste.")
        self.assertEqual(
            said,
            ['CV: 2 points say "I": "I trained the", "I\'ve cut waste". Start with the verb, and leave the word out'],
        )

    def test_how_your_master_cv_writes_its_points_stands(self) -> None:
        mine = cv(("Work", entry("Shop Manager", "2019 – now", self.TURNED, "I ran a shop.", "I sold books.")))
        self.assertEqual(self.said("I bought the stock.", self.TURNED, master=mine), [])
        once = cv(("Work", entry("Shop Manager", "2019 – now", self.TURNED, "Ran a shop.", "Sold books.")))
        self.assertEqual(self.said(self.TURNED, master=once), [])
        self.assertEqual(len(self.said("Stalls open in an hour: wrote one list.", master=once)), 1)

    def test_a_cv_in_another_language_is_left_alone(self) -> None:
        self.assertEqual(self.said("Quando I clienti arrivano, I libri sono pronti.", lang="it"), [])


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


class PointsOfOneJob(unittest.TestCase):
    """A job with a long list of points is not read to its end, whatever the job is."""

    def test_a_job_with_ten_points_is_named_with_its_count(self) -> None:
        page = cv(
            (
                "Work",
                entry("Ward Nurse", "Quayfield Hospital • 2021 – now", *["Ran a clinic for two wards."] * 10) + SHOP,
            ),
            ("Earlier work", entry("Joiner", "Mill Lane • 2014 – 2017", *["Made oak doors for a chapel."] * 12)),
        )
        said = draft_checks.many_points(page)
        self.assertEqual(len(said), 2)
        self.assertTrue(said[0].startswith('CV: "Ward Nurse Quayfield Hospital'), said)
        self.assertIn("has 10 points", said[0])
        self.assertIn('"Joiner Mill Lane', said[1])
        self.assertIn("has 12 points", said[1])

    def test_nine_points_or_a_list_of_skills_stand(self) -> None:
        nine = entry("Ward Nurse", "Quayfield Hospital • 2021 – now", *["Ran a clinic for two wards."] * 9)
        skills = "<ul>" + "<li>Triage, Rotas, First aid</li>" * 12 + "</ul>"
        whole = cv(("Skills", skills), ("Work", nine + SHOP), ("Interests", "<ul>" + "<li>Chess</li>" * 12 + "</ul>"))
        self.assertEqual(draft_checks.many_points(whole), [])
        tools = entry("Ward Nurse", "Quayfield Hospital • 2021 – now", *["Scales, Excel, hoists, pumps"] * 12)
        groups = "<ul>" + "<li>Gave a talk to a group of parents.</li>" * 12 + "</ul>"  # no dates, so it is no job
        self.assertEqual(draft_checks.many_points(cv(("Talks", groups), ("Work", tools))), [])

    def test_a_job_written_as_plain_paragraphs_is_counted_from_its_own_dates(self) -> None:
        flat = (
            "<p><strong>Clerk</strong>, Harrow Council, 2019 – now</p><ul>"
            + "<li>Filed the plans of two parishes.</li>" * 11
            + "</ul>"
        )
        said = draft_checks.many_points(cv(("Work", flat)))
        self.assertEqual(len(said), 1)
        self.assertIn('"Clerk , Harrow Council', said[0])


class WhereWorkStands(unittest.TestCase):
    """That a piece of work is not finished belongs in the verb, in any kind of work."""

    def said(self, *points: str, letter: str = "") -> list[str]:
        return draft_checks.asides(cv(("Work", entry("Planner", "2019 – now", *points))), [letter])

    def test_what_tells_where_work_stands_is_quoted(self) -> None:
        for point, words in (
            ("Wrote the new rota, still in progress, for two wards.", "still in progress"),
            ("Built the stock list on a branch.", "on a branch"),
            ("Planned the shop that is not yet open, and has not launched.", "is not yet open"),
            ("Built a stock list, which has not launched.", "has not launched"),
            ("Drew a timetable that drivers will use once the new depot opens.", "once the new depot opens"),
            ("Made a handbook which isn't published.", "isn't published"),
            ("Wrote the guide, which is still being tested.", "is still being tested"),
            ("Typed all 400 recipes for a handbook that is still in progress.", "is still in progress"),
            ("Typed 400 recipes for a handbook (in progress, 90 pages so far).", "in progress"),
            ("Typed 400 recipes for a handbook, in progress, with two cooks.", "in progress"),
            ("Sent each old order to its new shelf once the new store opens.", "once the new store opens"),
            ("Typed 400 recipes that cooks will use once the shop goes live.", "once the shop goes live"),
            ("Drew a route map, not yet published, for carers.", "not yet published"),
            ("Made a rota, a work in progress, for drivers.", "a work in progress"),
            ("Wrote a guide that is yet to go live.", "is yet to go live"),
        ):
            with self.subTest(point):
                said = self.said(point)
                self.assertEqual(len(said), 1)
                self.assertTrue(said[0].startswith(f'CV: says where work stands: "{words}"'), said)
                letter = self.said(letter=point)
                self.assertTrue(letter[0].startswith("Cover letter: says where work stands"), letter)

    def test_a_clause_that_starts_with_the_work_is_read_in_a_letter(self) -> None:
        for sentence, words in (
            ("I built a booking app for the clinic and it is still being tested.", "is still being tested"),
            ("I built a booking app and it has not launched yet.", "has not launched"),
            ("Two of the tools are not yet live.", "are not yet live"),
            ("Both sites are still in progress.", "are still in progress"),
            ("The new rotas have not been published.", "have not been published"),
            ("It's still being tested.", "still being tested"),
            ("I made two guides, and they\u2019re not yet published.", "not yet published"),
            ("I built a booking app, and the app has not launched yet.", "has not launched"),
            ("I built two apps, but the second is not yet live.", "is not yet live"),
            ("I built three tools, two of which are not yet live.", "are not yet live"),
            ("I built an app for a clinic that's not yet live.", "not yet live"),
            ("I built a booking app; this is still being tested.", "is still being tested"),
            ("I built a booking app (this has not launched yet).", "has not launched"),
            ("The app is not yet live before the spring.", "is not yet live"),
            ("I built a booking app (this has not launched yet) before joining Acme.", "has not launched"),
            ("The app is not published yet without the payments part.", "is not published"),
            ("The app is not live and I built it before joining Acme.", "is not live"),
            ("This is not finished (I started it without a team).", "is not finished"),
            ("The app's still being tested.", "still being tested"),
            ("The app's not yet published.", "not yet published"),
            ("The app's still in progress.", "still in progress"),
        ):
            with self.subTest(sentence):
                said = self.said(letter=sentence)
                self.assertEqual(len(said), 1)
                self.assertTrue(said[0].startswith(f'Cover letter: says where work stands: "{words}". '), said)
        self.assertEqual(
            len(self.said("Built a booking app. It is still being tested.")), 1
        )  # a point's second sentence

    def test_a_habit_and_a_question_about_the_work_s_subject_stand_in_a_letter(self) -> None:
        for sentence in (
            "The orders that are still in progress go on the board.",
            "The vans are not released until I have checked the load.",
            "I check each page and it is not published by then.",
            "I read each page of the spring and autumn menus with a cook, and it is not published by then.",
            "The board shows which vans are not finished.",
            "I log the vans, and the board says which loads are not finished.",
            "I answer calls about rooms which are still in progress.",
            "I know who has not finished.",
            "The shop is not live when I start.",
            "I tell drivers that orders are not finished.",
            "The results are not released before a second check.",
            "My rotas are not published without the manager's approval.",
            "The board lists the kitchen's in progress orders.",
        ):
            with self.subTest(sentence):
                self.assertEqual(self.said(letter=sentence), [])

    def test_the_same_words_about_something_else_stand(self) -> None:
        for point in (
            "Kept the gates while the match is in progress.",
            "Ran the counter on a branch line station.",
            "Opened a shop that is still being used by 40 families.",
            "Trained two managers once the stock was counted.",
            "Found homes for people who did not live nearby.",
            "Built a board that shows which orders are in progress.",
            "Built a board that shows which order is still in progress.",
            "Sorted repairs into booked, in progress, done and paid.",
            "Labelled orders as late, still in progress or done.",
            "Tracked any repair that is in progress.",
            "Told customers about repairs that were still in progress.",
            "Cut work in progress by a third.",
            "Checked each van once the load is done.",
            "Opened the shop once the till is ready.",
            "Checked each page once it goes live.",
            "Checked every page of the summer and winter menus for faults once it goes live.",
            "Listed the rooms that are not in use.",
            "Found out why 40 orders were not finished.",
            "Chased orders not yet finished.",
            "Tested ovens that are still being built.",
            "Planned menus for shops yet to open.",
            "Kept every recipe on a branch.",
            "Built each part on its own branch.",
            "MSc in Nursing, in progress",  # what it is, and no work that was done
            "Diploma in Joinery, still in progress",
        ):
            with self.subTest(point):
                self.assertEqual(self.said(point), [])


class SaidTwice(unittest.TestCase):
    """A fact in three places, thanks that end every letter, and a name that only one of the pair has."""

    LETTER = ("I'm a nurse.", "At Quayfield Hospital I cut the wait from 50 minutes to 12, with 2,500 people a year.")

    def pair(self, summary: str, *points: str) -> list[str]:
        work = entry("Nurse", "Quayfield Hospital • 2021 – now", *points)
        return draft_checks.three_times(self.LETTER, cv(("Summary", f"<p>{summary}</p>"), ("Work", work)))

    def test_a_figure_in_all_three_places_is_named(self) -> None:
        said = self.pair(
            "Nurse who cut a wait to 12 minutes for 2,500 people.", "Cut the wait to 12 minutes.", "Saw 2,500."
        )
        where = "CV: gives a figure in the summary and again below it, and the letter has it too"
        self.assertEqual(said, [f'{where}: "12", "2,500". Give it once here'])

    def test_a_figure_in_two_places_a_year_and_a_name_s_number_stand(self) -> None:
        for summary, point in (
            ("Nurse who cut a wait to 12 minutes.", "Cut the wait by moving one desk."),
            ("Nurse for three wards.", "Cut the wait to 12 minutes."),
            ("Nurse since 2021.", "Joined in 2021."),
            ("Nurse with 30 beds.", "Ran 30 beds."),
        ):
            with self.subTest(summary):
                self.assertEqual(self.pair(summary, point), [])
        letter = ["I joined in 2021, and passed Level 12."]
        page = cv(("Summary", "<p>Nurse since 2021, Level 12.</p>"), ("Work", "<p>Level 12 in 2021</p>"))
        self.assertEqual(draft_checks.three_times(letter, page), [])

    def test_a_cv_that_starts_with_its_jobs_has_no_summary(self) -> None:
        page = cv(("Work", entry("Nurse", "Quayfield • 2021 – now", "Cut it to 12.")), ("More", "<p>To 12 again.</p>"))
        self.assertEqual(draft_checks.summary(page), "")
        self.assertEqual(draft_checks.three_times(self.LETTER, page), [])
        self.assertEqual(draft_checks.summary(cv(("Profile", "<p>A nurse.</p>"), ("Work", SHOP))), "Profile A nurse.")

    def test_a_letter_ends_on_something_said_and_not_on_stock_thanks(self) -> None:
        for last in (
            "Could we talk? Thank you for reading.",
            "I'd show you the plans. Many thanks.",
            "I'm grateful for the chance.",
            "With thanks.",
        ):
            with self.subTest(last):
                said = draft_checks.ends_on_thanks(["I plan rotas.", last])
                self.assertEqual(len(said), 1)
                self.assertTrue(said[0].startswith("Cover letter: ends on a stock line: "))
        for last in (
            "Thank you for reading. I could bring the plans to show you.",
            "Thank you for reading the long list of wards above, and I can bring the plans on any day.",
            "Could I show you the plans?",
        ):
            with self.subTest(last):
                self.assertEqual(draft_checks.ends_on_thanks([last]), [])
        self.assertEqual(draft_checks.ends_on_thanks([]), [])

    def test_a_time_or_a_place_is_no_client(self) -> None:
        page, evidence = (
            cv(("Work", "<p>Nurse</p>")),
            "Easter, Easter Monday, Open Day, Harbourton, Harbour Fair, Calder",
        )
        for said in (
            "Since Easter, the four labs have used it every day.",
            "They have used it a lot, and since Easter, the labs have too.",
            "I kept the shop open for Easter Monday, and ran the stall for the Open Day.",
            "In Harbourton, a farm asked for two more.",
            "Before the Harbour Fair, the stall had no rota.",
        ):
            with self.subTest(said):
                self.assertEqual(draft_checks.only_in_the_letter([said], page, evidence, ""), [])
        for said in ("At Calder, a farm, I kept the rota.", "I kept the rota for Calder."):
            with self.subTest(said):
                self.assertEqual(len(draft_checks.only_in_the_letter([said], page, evidence, "")), 1)

    def test_a_client_that_only_the_letter_names_is_named(self) -> None:
        evidence = (
            "- Built shelves for Calder & Co, a law firm.\n- Norwell Foods: three depots.\n- Mended doors in March.\n"
        )
        page = cv(("Work", entry("Joiner", "Mill Lane • 2019 – now", "Built shelves for a law firm.")))
        for said, missing in (
            ("I built the shelves for Calder & Co.", '"Calder & Co"'),
            (
                "At Norwell Foods, a wholesaler, I hung doors for the Calder & Co library.",
                '"Norwell Foods", "Calder & Co"',
            ),
            ("I mended doors for March, and built for Harrow House, a hotel.", ""),  # a month, and not in the evidence
            ("I built shelves for a law firm.", ""),
            ("At Mill Lane, a workshop, I built shelves.", ""),  # the CV has it
        ):
            with self.subTest(said):
                found = draft_checks.only_in_the_letter([said], page, evidence + "- Mill Lane", "")
                self.assertEqual(len(found), int(bool(missing)))
                if missing:
                    self.assertTrue(found[0].startswith(f"CV: never names {missing}, as the letter does"), found)
        advert = "Calder & Co is hiring."
        self.assertEqual(draft_checks.only_in_the_letter(["I'd work for Calder & Co."], page, evidence, advert), [])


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
            "Candidates must not use AI to answer.",
            "Fill in this form yourself, and try not to rely on AI.",
        ):
            with self.subTest(said):
                self.assertEqual(draft_checks.ai_rules(f"We sell tea.\n\n- {said}\n\nWe pay well."), [said])

    def test_ai_in_the_job_or_in_the_employers_hands_is_no_rule(self) -> None:
        for said in (
            "You will build AI applications that people rely on.",
            "We may use AI to help us review applications. Please tell us if you do not want that.",
            "We encourage our engineers to use AI tools such as Copilot.",
            "Our candidates love our AI products.",
            "Experience with LLMs is welcome.",
            "You must have shipped an AI product yourself.",
            "Candidates must have used AI tools at work.",
            "Applicants with AI experience are welcome to apply.",
            "Candidates without AI experience will not be considered.",
            "Applicants who build with Claude are encouraged to apply.",
            "Please send your CV and a page on the largest system that you have built with Claude.",
            "We will use AI tools to support parts of the hiring process, such as reviewing applications.",
            "Please send a cover letter with your application.",
        ):
            with self.subTest(said):
                self.assertEqual(draft_checks.ai_rules(f"We sell tea. {said}"), [])

    def test_the_surest_come_first_and_no_more_than_two_are_shown(self) -> None:
        loose = "Candidates who never use AI are rare."
        sure = "Do not use AI in your cover letter."
        other = "Answers written by AI in your application are rejected."
        self.assertEqual(draft_checks.ai_rules(f"{loose} {sure}"), [sure, loose])
        self.assertEqual(draft_checks.ai_rules(f"{loose} {sure} {other} {sure}"), [sure, other])


if __name__ == "__main__":
    unittest.main()
