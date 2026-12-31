"""Tests for direct.py: the employer's own advert in place of a job board's, and what is known of companies that have none."""

from __future__ import annotations

import itertools
import unittest
from collections.abc import Mapping
from typing import Any

from .support import forget_sites, listing, on_a_screen, one_day


class DirectPostings(unittest.TestCase):
    def test_unread_platform_needs_a_200_for_the_full_name(self) -> None:
        from unittest import mock

        from rolecrawl import direct

        def fake(url: str, timeout: float = 15) -> int:  # noqa: ARG001 - the same signature as direct.status
            return 200 if url == "https://join.com/companies/save-my-exams" else 404

        with mock.patch.object(direct, "status", side_effect=fake) as st:
            self.assertEqual(direct.unread_platform("Save My Exams"), "Join: https://join.com/companies/save-my-exams")
        self.assertFalse(any(c.args[0].endswith("/save") for c in st.call_args_list))  # no first-word guess

    def test_board_only_history_counts_days_and_coverage_adds_up(self) -> None:
        from unittest import mock

        from rolecrawl import direct
        from rolecrawl.publish import coverage_lines

        self.enterContext(one_day(direct))
        store: dict[str, Any] = {}
        jobs = [
            listing(src="himalayas", co="Acme", board_only=True),
            listing(src="himalayas", co="Beta", via="himalayas", direct=True),
            listing(src="ashby", co="Gamma"),
        ]
        with (
            mock.patch.object(direct, "load_state", side_effect=store.get),
            mock.patch.object(direct, "save_state", side_effect=store.__setitem__),
            mock.patch.object(direct, "unread_platform", return_value="Join: https://join.com/companies/acme"),
        ):
            direct.remember_board_only([jobs[0]])
            direct.remember_board_only([jobs[0]])  # the same day twice counts once
        h = store["board_only.json"]["acme"]
        self.assertEqual(len(h["days"]), 1)
        self.assertEqual(jobs[0]["platform"], "Join: https://join.com/companies/acme")
        cov = direct.coverage(jobs)
        self.assertEqual(cov, {"employer": 1, "board_and_direct": 1, "board_only": 1})
        text = "\n".join(coverage_lines({"coverage": cov, "board_only_history": store["board_only.json"]}))
        self.assertIn("2 (66%) were on", text)
        self.assertIn("matched. 1 was only on job boards.", text)
        self.assertIn("**Acme**, 1 day;", text)
        self.assertIn("Join 1", text)
        self.assertEqual(coverage_lines({"coverage": None}), [])  # a rerun from saved adverts measures nothing

    def test_board_only_history_keeps_30_days_and_rechecks_unknown_platforms(self) -> None:
        from datetime import date, timedelta
        from unittest import mock

        from rolecrawl import direct

        old = (date.today() - timedelta(days=40)).isoformat()
        week = (date.today() - timedelta(days=8)).isoformat()
        store: dict[str, dict[str, Any]] = {
            "board_only.json": {"acme": {"name": "Acme", "days": [old, week], "platform": None, "probed": week}}
        }
        with (
            mock.patch.object(direct, "load_state", side_effect=store.get),
            mock.patch.object(direct, "save_state", side_effect=store.__setitem__),
            mock.patch.object(direct, "unread_platform", return_value="Join: x") as probe,
        ):
            direct.remember_board_only([listing(src="himalayas", co="Acme", board_only=True)])
        h = store["board_only.json"]["acme"]
        self.assertNotIn(old, h["days"])
        self.assertEqual(len(h["days"]), 2)
        probe.assert_called_once()
        self.assertEqual(h["platform"], "Join: x")

    def test_a_company_is_written_down_as_missing_only_when_every_site_was_asked(self) -> None:
        from unittest import mock

        from rolecrawl import direct, pace, sources

        store: dict[str, Any] = {}

        def board(entry: dict[str, str]) -> Any:
            if resting and entry["ats"] == "lever" and "acme" in entry["slug"]:
                pace.note_refused_by("api.lever.co")
            raise sources.SourceDownError("https://api.lever.co/x")

        def status(url: str) -> int | None:
            if resting and "acme" in url:
                pace.note_refused_by("join.com")
            return None

        for resting, written in ((True, {"bolt"}), (False, {"acme", "bolt"})):
            jobs = [listing(src="himalayas", co="Acme"), listing(src="himalayas", co="Bolt")]
            with (
                self.subTest(resting=resting),
                mock.patch.object(direct, "load_state", side_effect=store.get),
                mock.patch.object(direct, "save_state", side_effect=store.__setitem__),
                mock.patch.object(direct, "board", board),
                mock.patch.object(direct, "status", status),
            ):
                self.assertEqual(direct.resolve(jobs, workers=1), jobs)
                self.assertEqual(set(store["direct_misses.json"]), written)
                self.assertEqual({co for co, h in store["board_only.json"].items() if h.get("probed")}, written)

    def missed(
        self,
        *jobs: dict[str, Any],
        before: tuple[str, ...] = (),
        listed: tuple[tuple[str, str], ...] = (),
        there: Mapping[tuple[str, str], tuple[str, ...]] | None = None,
        days: int = 0,
    ) -> set[str]:
        """The companies written down as having no job board of their own, after a run with these adverts.

        `there` has the titles on each job board that there is: Acme's, with a Data Engineer alone. `listed` are in the
        list of companies. `before` were written down so many `days` ago. What was asked for, what was added to that list
        and how many days ago each company was written down is in `asked`, `added` and `days_ago`.
        """
        from datetime import date, timedelta
        from unittest import mock

        from rolecrawl import direct

        boards = {("ashby", "acme"): ("Data Engineer",)} if there is None else there
        self.asked: list[tuple[str, str]] = []

        def board(entry: dict[str, str]) -> list[dict[str, Any]]:
            self.asked.append((entry["ats"], entry["slug"]))
            if self.asked[-1] not in boards:
                raise ValueError(entry)
            return [listing(title=title, url=ASHBY) for title in boards[self.asked[-1]]]

        then = (date.today() - timedelta(days=days)).isoformat()
        store: dict[str, Any] = {"direct_misses.json": dict.fromkeys(before, then)}
        with (
            mock.patch.object(direct, "load_state", side_effect=store.get),
            mock.patch.object(direct, "save_state", side_effect=store.__setitem__),
            mock.patch.object(direct, "load_companies", return_value=[{"ats": a, "slug": s} for a, s in listed]),
            mock.patch.object(direct, "add_companies", return_value=[]) as added,
            mock.patch.object(direct, "remember_board_only"),
            mock.patch.object(direct, "board", side_effect=board),
        ):
            direct.resolve(list(jobs), workers=1)
        self.added = [(e["ats"], e["slug"]) for e in added.call_args.args[0]]
        misses = store["direct_misses.json"]
        self.days_ago = [(date.today() - date.fromisoformat(day)).days for day in misses.values()]
        return set(misses)

    def test_a_company_looked_for_this_week_is_still_looked_for_on_a_job_board_in_your_list(self) -> None:
        monzo = {("lever", "monzo"): ("Data Engineer",), ("ashby", "monzobank"): ("Chef",)}
        fits = listing(src="remotive", co="Monzo Bank", title="Data Engineer", url="https://remotive.com/3")
        for listed, asked, added in (
            ((("lever", "Monzo"),), [("lever", "monzo")], [("lever", "monzo")]),  # as the board's name is written there
            (
                (("greenhouse", "monzo"), ("lever", "monzo")),
                [("greenhouse", "monzo"), ("lever", "monzo")],
                [("lever", "monzo")],
            ),
            ((("lever", "acme"),), [], []),
            ((), [], []),
        ):
            with self.subTest(listed):
                written = self.missed(dict(fits), before=("monzo bank",), listed=listed, there=monzo)
                self.assertEqual((written, self.added), ({"monzo bank"}, added))
                self.assertEqual(
                    self.asked[: len(asked) or None], asked
                )  # and the guesses before it, as its title fits

    def test_a_job_board_in_your_list_can_be_another_companys(self) -> None:
        fits = listing(src="remotive", co="Mercury", title="Data Engineer", url="https://remotive.com/3")
        there = {("ashby", "mercury"): ("Chef",), ("lever", "mercury"): ("Data Engineer",)}
        self.assertEqual(self.missed(dict(fits), listed=(("ashby", "mercury"),), there=there), set())
        self.assertEqual(self.added, [("lever", "mercury")])
        # The guess that fits the whole name comes first, in your list or not
        fits["co"], there = (
            "Acme Health",
            {("ashby", "acme"): ("Data Engineer",), ("lever", "acmehealth"): ("Data Engineer",)},
        )
        self.assertEqual(self.missed(dict(fits), listed=(("ashby", "acme"),), there=there), set())
        self.assertEqual(self.added, [("lever", "acmehealth")])

    def test_in_that_week_a_guess_that_fits_better_still_goes_before_a_job_board_in_your_list(self) -> None:
        role = listing(src="remotive", co="Clear Street", title="Software Engineer", url="https://remotive.com/3")
        theirs = {("greenhouse", "clear"): ("Software Engineer",)}
        own = {("ashby", "clearstreet"): ("Software Engineer",)}
        for there, added in (
            (theirs | own, [("ashby", "clearstreet")]),
            (theirs, [("greenhouse", "clear")]),  # as in any other week
            ({("greenhouse", "clear"): ("Chef",)} | own, []),
        ):
            with self.subTest(sorted(there)):
                before = ("clear street",)
                self.missed(dict(role), before=before, listed=(("greenhouse", "clear"),), there=there)
                self.assertEqual(self.added, added)
                if not added:
                    self.assertEqual(self.asked, [("greenhouse", "clear")])  # the others are asked only when one fits

    def test_a_company_is_written_down_when_no_guess_has_the_role_and_for_a_week_from_then(self) -> None:
        there = listing(src="himalayas", co="Acme", title="Data Engineer", url="https://himalayas.app/1")
        other = listing(src="remotive", co="Acme", title="Accountant", url="https://remotive.com/2")
        for jobs in ((there, other), (other, there)):
            with self.subTest(jobs[0]["title"]):
                self.assertEqual(self.missed(*map(dict, jobs)), {"acme"})
                self.assertEqual(self.added, [("ashby", "acme")])  # where the next run looks for the others
        for days, ago in ((3, 3), (8, 0)):
            with self.subTest(days=days):
                self.missed(dict(other), before=("acme",), days=days, listed=(("ashby", "acme"),))
                self.assertEqual(self.days_ago, [ago])

    def test_a_company_whose_posting_is_in_doubt_is_not_written_down_and_its_job_board_is_not_added(self) -> None:
        job = listing(src="remotive", co="Acme", title="Data Engineer", url="https://remotive.com/3")
        other = listing(src="remotive", co="Acme", title="Accountant", url="https://remotive.com/2")
        for titles in (("Senior Data Engineer",), ("Data Engineer, Platform", "Data Engineer, Growth")):
            there = {("ashby", "acme"): titles, ("lever", "acme"): ("Data Engineer",)}
            with self.subTest(titles):
                self.assertEqual(self.missed(dict(job), there=there), set())
                self.assertEqual((self.asked, self.added), ([("ashby", "acme")], []))
                self.assertEqual(self.missed(dict(job), dict(other), there=there), set())
                self.assertEqual(self.missed(dict(other), dict(job), there=there), set())

    def test_run_note_text_from_boards_cannot_add_links(self) -> None:
        from rolecrawl.publish import md_text, md_url

        self.assertNotIn("](", md_text("x](https://evil.example) [y"))
        self.assertEqual(md_url("https://a.b/c d"), "<https://a.b/c%20d>")

    def test_hibob_board_reads_the_job_ad_feed(self) -> None:
        from unittest import mock

        from rolecrawl import ats, web

        feed = {
            "jobAdDetails": [
                {
                    "id": "e404548d-07b8-4d81-80d3-52f5f6686ba2",
                    "title": "Senior Software Engineer",
                    "site": "Remote (UK)",
                    "workspaceType": "Remote",
                    "country": "United Kingdom",
                    "publishedAt": "2026-12-10T15:52:47Z",
                    "employmentType": "Permanent",
                    "description": "<p>React and Next.js</p>",
                }
            ]
        }
        with mock.patch.object(web, "get_json", return_value=feed) as get:
            (j,) = ats.board({"ats": "hibob", "slug": "acme"})
        self.assertEqual(get.call_args.kwargs["headers"], {"companyIdentifier": "acme"})
        self.assertEqual(j["url"], "https://acme.careers.hibob.com/jobs/e404548d-07b8-4d81-80d3-52f5f6686ba2")
        self.assertEqual((j["employment"], j["date"]), ("Permanent", "2026-12-10"))
        self.assertIn("Remote (UK)", j["loc"])

    def test_board_link_to_an_ats_counts_as_direct(self) -> None:
        from rolecrawl import direct

        self.assertEqual(
            direct.ats_of("https://jobs.ashbyhq.com/bjakcareer/78d7e682"), {"ats": "ashby", "slug": "bjakcareer"}
        )
        self.assertIsNone(direct.ats_of("https://himalayas.app/companies/micro1/jobs/x"))

    def test_slug_guesses_and_role_match(self) -> None:
        from rolecrawl import direct

        self.assertEqual(direct.slug_guesses("Save My Exams Ltd"), ["savemyexams", "save-my-exams", "save"])
        a = listing(co="Acme", title="Senior Frontend Engineer (Remote, UK)")
        self.assertTrue(direct.titles_fit(a, listing(co="acme", title="Senior Frontend Engineer")))
        self.assertFalse(direct.titles_fit(a, listing(co="acme", title="Backend Engineer")))

    def test_a_careers_page_jobposting_becomes_a_listing(self) -> None:
        from unittest import mock

        from rolecrawl import careers_pages, web

        page = """<html><script type="application/ld+json">{"@context": "https://schema.org", "@graph": [
            {"@type": "JobPosting", "title": "Frontend Engineer", "datePosted": "2026-12-10",
             "hiringOrganization": {"@type": "Organization", "name": "Acme", "sameAs": "https://acme.test/", "url": null},
             "jobLocationType": "TELECOMMUTE", "applicantLocationRequirements": [{"@type": "Country", "name": "United Kingdom"}],
             "employmentType": "FULL_TIME", "url": "https://acme.test/jobs/1",
             "baseSalary": {"@type": "MonetaryAmount", "currency": "GBP", "value": {"minValue": 65000, "maxValue": 80000}},
             "description": "<p>React and TypeScript.</p>"}]}</script></html>"""
        with mock.patch.object(web, "get", return_value=page):
            jobs = careers_pages.careers_page("https://acme.test/careers")
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual(
            (j["co"], j["title"], j["url"], j["date"]),
            ("Acme", "Frontend Engineer", "https://acme.test/jobs/1", "2026-12-10"),
        )
        self.assertEqual(j["loc"], "Remote (United Kingdom)")
        self.assertEqual(j["links"], ["https://acme.test"])
        self.assertEqual(j["pay"], "65000-80000 GBP")
        self.assertIn("React and TypeScript.", j["text"])

    def test_careers_page_follows_job_links(self) -> None:
        from unittest import mock

        from rolecrawl import careers_pages, web

        listing_page = (
            '<a href="/jobs/frontend-engineer">Frontend Engineer</a><a href="https://other.test/jobs/x">x</a>'
        )
        job_page = '<script type="application/ld+json">{"@type": "JobPosting", "title": "Frontend Engineer"}</script>'
        pages = {"https://acme.test/careers": listing_page, "https://acme.test/jobs/frontend-engineer": job_page}
        with (
            mock.patch.object(web, "get", side_effect=pages.get),
            mock.patch.object(web, "allowed", return_value=True),
            mock.patch.object(web, "fetch", side_effect=lambda u: web.Fetched(pages.get(u))),
        ):
            jobs = careers_pages.careers_page("https://acme.test/careers", "Acme")
        self.assertEqual([(j["co"], j["url"]) for j in jobs], [("Acme", "https://acme.test/jobs/frontend-engineer")])

    def test_a_job_link_that_leads_to_a_closed_site_keeps_the_others_and_reports_the_page_down(self) -> None:
        from unittest import mock

        from rolecrawl import careers_pages, sources, web

        page = "".join(f'<a href="/jobs/{n}">{n}</a>' for n in ("engineer-1", "engineer-2", "apply-3"))
        job_page = '<script type="application/ld+json">{"@type": "JobPosting", "title": "Frontend Engineer"}</script>'
        found = {
            "https://acme.test/jobs/engineer-1": web.Fetched(job_page),
            "https://acme.test/jobs/engineer-2": web.Fetched(None, web.Refusal.ROBOTS),
        }
        with (
            mock.patch.object(web, "get", return_value=page),
            mock.patch.object(web, "allowed", side_effect=lambda u: "apply" not in u),
            mock.patch.object(web, "fetch", side_effect=found.__getitem__),
        ):
            for refused in (web.Refusal.ROBOTS, *web.FOR_NOW):
                found["https://acme.test/jobs/engineer-2"] = web.Fetched(None, refused)
                with self.subTest(refused), self.assertRaises(sources.SourceDownError) as down:
                    careers_pages.careers_page("https://acme.test/careers", "Acme")
                self.assertEqual([j["url"] for j in down.exception.jobs], ["https://acme.test/jobs/engineer-1"])
            found["https://acme.test/jobs/engineer-2"] = web.Fetched(None, web.Refusal.GONE)
            self.assertEqual(len(careers_pages.careers_page("https://acme.test/careers", "Acme")), 1)  # one dead link


class TheSameRoleAtTheEmployer(unittest.TestCase):
    """Which of an employer's own postings a feed's advert gives way to. With any doubt, it gives way to none."""

    def found(self, title: Any, *there: Any, loc: str = "") -> Any:
        """The number of the posting, among those with these titles in this order, that stands in for the feed's."""
        from unittest import mock

        from rolecrawl import direct

        postings = [listing(title=t, url=f"https://jobs.ashbyhq.com/acme/{n}") for n, t in enumerate(there)]
        with mock.patch.object(direct, "board", return_value=postings):
            feed = listing(src="remotive", title=title, url="https://remotive.com/1", loc=loc)
            match, entry = direct.find_direct(feed)
        self.assertTrue(entry or not match)
        return match and postings.index(match)

    def test_the_exact_title_wins_wherever_it_is_in_the_list(self) -> None:
        others = ["Senior Data Engineer", "Data Engineer, Platform", "Data Engineer, Payments"]
        for n in range(len(others) + 1):
            there = [*others[:n], "Data Engineer", *others[n:]]
            with self.subTest(there):
                self.assertEqual(self.found("Data Engineer (Remote, UK)", *there), n)

    def test_the_same_title_at_another_level_gives_way_to_no_other_title(self) -> None:
        for title, *there in (
            ("Account Executive", "Account Executive (Mid-Market)", "Account Executive, Enterprise"),
            ("Frontend Developer", "Frontend Developer, Payments", "Frontend Developer (Vue 3)"),
            ("Data Engineer", "Data Engineer (Senior)", "Data Engineer, Platform"),
        ):
            with self.subTest(title, there=there):
                self.assertIsNone(self.found(title, *there))
        self.assertEqual(self.found("Data Engineer", "Data Engineer (Senior)", "Data Engineer"), 1)

    def test_a_role_in_doubt_at_its_own_company_is_not_taken_from_another(self) -> None:
        from unittest import mock

        from rolecrawl import direct

        feed = listing(src="remotive", co="Acme Health Care", title="Data Engineer", url="https://remotive.com/1")
        another = listing(title="Data Engineer", url=ASHBY)
        for own, found in (
            (["Data Engineer, Platform", "Data Engineer, Payments"], None),
            (["Senior Data Engineer"], None),
            (["Data Engineer (Senior)", "Chef"], None),
            (["Chef"], another),  # nothing like it, so the first guess of the name may be wrong
            ([], another),
        ):
            postings = [listing(title=t, url=f"https://jobs.ashbyhq.com/acmehealthcare/{t}") for t in own]
            there = {("ashby", "acmehealthcare"): postings, ("greenhouse", "acme"): [another]}
            with (
                self.subTest(own),
                mock.patch.object(direct, "board", side_effect=lambda e, there=there: there.get((e["ats"], e["slug"]))),
            ):
                match, entry = direct.find_direct(feed)
                where = ("greenhouse", "acme") if found else ("ashby", "acmehealthcare")
                self.assertEqual((match, entry), (found, dict(zip(("ats", "slug"), where, strict=True))))

    def test_a_title_that_holds_the_other_as_whole_words_is_the_same_role(self) -> None:
        for one, other in (("Data Engineer", "Data Engineer, Platform"), ("QA", "QA Analyst")):
            with self.subTest(one):
                self.assertEqual(self.found(one, "Chef", other), 1)
                self.assertEqual(self.found(other, "Chef", one), 1)

    def test_a_title_inside_a_longer_word_is_another_role(self) -> None:
        for one, other in (("IT", "Recruiter"), ("Engineer", "Engineering Buyer")):
            with self.subTest(one, other=other):
                self.assertIsNone(self.found(one, other))
                self.assertIsNone(self.found(other, one))

    def test_none_is_taken_when_two_titles_could_be_meant(self) -> None:
        self.assertIsNone(self.found("Data Engineer", "Data Engineer, Platform", "Data Engineer, Payments"))
        self.assertIsNone(self.found("Data Engineer, Platform", "Data Engineer", "Engineer, Platform"))
        # One title that is there twice is no doubt about the role, and one of another level is not meant
        self.assertEqual(self.found("Data Engineer", "Data Engineer, Platform", "Data Engineer, Platform"), 0)
        self.assertEqual(self.found("Data Engineer", "Lead Data Engineer", "Data Engineer, Platform"), 1)

    def test_a_title_with_the_sign_of_another_language_is_another_role(self) -> None:
        titles = ["C++ Engineer", "C# Engineer", "C Engineer"]
        for order in itertools.permutations(titles):
            for title in titles:
                with self.subTest(title, there=order):
                    self.assertEqual(self.found(title, *order), order.index(title))
                    self.assertIsNone(self.found(title, *(t for t in order if t != title)))
        self.assertEqual(self.found("C#/.NET Developer", "C++ Developer", "C# / .NET Developer (Remote)"), 1)
        self.assertEqual(self.found("C++ Engineer", "C# Engineer, Tools", "C++ Engineer, Tools"), 1)
        self.assertIsNone(self.found("Engineer", "C++ Engineer", "C# Engineer"))

    def test_of_titles_that_differ_in_brackets_the_one_with_the_words_of_the_feed_s_is_taken(self) -> None:
        for title, there, n in (
            ("Data Engineer (Payments)", ["Data Engineer (Platform)", "Data Engineer (Payments)"], 1),
            ("Data Engineer (payments)", ["Data Engineer (Platform)", "Data Engineer (Payments, Remote)"], 1),
            ("Data Engineer, Payments", ["Data Engineer (Platform)", "Data Engineer (Payments)"], 1),
            ("Data Engineer (Payments) (m/f/d)", ["Data Engineer (Platform)", "Data Engineer (Payments)"], 1),
            ("Data Engineer", ["Data Engineer (Platform)", "Data Engineer"], 1),
            ("Data Engineer (Leeds)", ["Data Engineer (York)", "Data Engineer (Leeds)"], 1),
            ("Engineer (C#)", ["Engineer (C++)", "Engineer (C#)"], 1),
        ):
            for order in (there, there[::-1]):
                with self.subTest(title, there=order):
                    self.assertEqual(self.found(title, *order), order.index(there[n]))

    def test_the_same_words_in_brackets_settle_nothing_when_the_rest_of_the_titles_differs(self) -> None:
        bare, payments, remote = "Data Engineer", "Data Engineer (Payments)", "Data Engineer (Remote)"
        for title, there, wanted in (
            ("Data Engineer, Payments", [bare, payments], payments),
            ("Data Engineer, Payments (Remote)", [remote, payments], None),  # it has the words of both
            ("Data Engineer, Payments (Remote)", [remote, "Data Engineer (Platform)"], remote),
            ("Data Engineer, Payments", [bare, "Data Engineer (Platform)"], None),  # and here of none
            ("Data Engineer (Remote)", [f"{bare}, Web (Remote)", f"{bare}, Web (Payments)"], f"{bare}, Web (Remote)"),
        ):
            for order in (there, there[::-1]):
                with self.subTest(title, there=order):
                    self.assertEqual(self.found(title, *order), order.index(wanted) if wanted else None)

    def test_a_sign_in_brackets_tells_two_roles_apart_as_one_outside_them_does(self) -> None:
        for title, *there in (
            ("Engineer (C++)", "Engineer (C#)"),
            ("Engineer (C++)", "Engineer (C#)", "Engineer (C#)"),
            ("Engineer (C++, Remote)", "Engineer (C, Remote)"),
            ("C++ Engineer", "Engineer (C#)"),
            ("Engineer (F#)", "Engineer, Tools (C#)"),
            ("Engineer (C++)", "Engineer", "Engineer (C#)"),
        ):
            with self.subTest(title, there=there):
                self.assertIsNone(self.found(title, *there))
        for title, *there in (
            ("Engineer (C++)", "Engineer (C++)", "Engineer (C#)"),
            ("Engineer (C++)", "Engineer (C/C++)"),  # one of the two is the same
            ("Engineer (C++)", "Engineer"),  # one that names none can be the role, as before
            ("Engineer", "Engineer (C#)"),
            ("Engineer (Remote)", "Engineer, Tools (C#)"),
        ):
            with self.subTest(title, there=there):
                self.assertEqual(self.found(title, *there), 0)

    def test_two_titles_that_differ_after_sixty_letters_are_two_roles(self) -> None:
        long = "Senior Staff Software Engineer, Machine Learning Infrastructure"
        ads, search = f"{long}, Ads", f"{long}, Search"
        for order in ([ads, search], [search, ads]):
            with self.subTest(order):
                self.assertEqual(self.found(search, *order), order.index(search))
                self.assertIsNone(self.found(long, *order))
        self.assertIsNone(self.found(search, ads))
        self.assertEqual(self.found(f"{search} (Remote)", ads, search), 1)

    def test_the_place_of_the_feed_s_advert_says_which_of_two_places_in_brackets_is_meant(self) -> None:
        there = ["Data Engineer (York)", "Data Engineer (Leeds)"]
        self.assertEqual(self.found("Data Engineer", *there, loc="Leeds, United Kingdom"), 1)
        self.assertIsNone(self.found("Data Engineer", *there, loc="Leeds or York"))
        self.assertIsNone(self.found("Data Engineer", *there, loc="United Kingdom"))

    def test_none_is_taken_when_no_title_or_more_than_one_has_the_words_in_the_feed_s_brackets(self) -> None:
        payments, platform = "Data Engineer (Payments)", "Data Engineer (Platform)"
        for title in ("Data Engineer", "Data Engineer (Search)", "Data Engineer (Payments, Platform)"):
            with self.subTest(title):
                self.assertIsNone(self.found(title, payments, platform))
                self.assertIsNone(self.found(title, platform, payments))
        self.assertIsNone(self.found("Data Engineer (Search)", "Data Engineer", platform))
        self.assertIsNone(self.found("Data Engineer (Tools)", "Data Engineer (Web Tools)", "Data Engineer (App Tools)"))

    def test_another_level_is_another_role_even_when_it_is_the_only_one(self) -> None:
        levels = ["Senior", "Junior", "Lead", "Staff", "Principal", "Head", "Graduate", "Grad", "Intern", "Internship"]
        levels += ["Trainee", "Apprentice", "Associate", "Assistant", "Deputy", "Founding", "Mid", "Entry", "Director"]
        levels += ["Chief", "VP", "Distinguished", "SENIOR", "lead", "Sr.", "Jr.", "Snr", "Jnr", "Midweight"]
        levels += ["Intermediate", "Interns", "Graduates", "Apprentices", "Trainees"]
        titles = [f"{level} Data Engineer" for level in levels]
        titles += ["Data Engineer, Graduate Programme", "Mid-level Data Engineer", "Data Engineer (Senior)"]
        for title in titles:
            with self.subTest(title):
                self.assertIsNone(self.found("Data Engineer", title))
                self.assertIsNone(self.found(title, "Data Engineer"))
        self.assertIsNone(self.found("Senior Data Engineer", "Senior Staff Data Engineer", "Senior Data Engineer II"))

    def test_a_number_that_gives_the_level_is_read_however_it_is_written(self) -> None:
        titles = ["Engineer I", "Engineer II", "Engineer III (Remote)", "Engineer IV", "Engineer V", "Engineer 2"]
        titles += [
            "Engineer 2 - Platform",
            "Engineer - II",
            "Engineer, II",
            "Engineer (II)",
            "Engineer-2",
            "Engineer, I",
        ]
        titles += ["Level 2 Support Engineer", "Tier 1 Support Engineer", "Level I Engineer", "Band 6 Engineer"]
        titles += ["Band 8a Engineer", "Grade 7 Engineer", "Engineer (Level 3)", "L5 Engineer", "Engineer (IC4)"]
        for title in titles:
            with self.subTest(title):
                self.assertIsNone(self.found("Engineer", title))
                self.assertIsNone(self.found(title, "Engineer"))

    def test_the_same_level_is_the_same_role_however_it_is_written(self) -> None:
        for one, other in (
            ("Senior Data Engineer", "SENIOR Data Engineer, Platform"),
            ("Senior Data Engineer", "Data Engineer (Senior)"),
            ("Marketing Intern", "Marketing Intern (Summer Internship)"),
            ("Marketing Intern", "Marketing Intern (Interns 2027)"),
            ("Support Engineer 2", "Support Engineer (Level 2)"),
            ("Nurse", "Staff Nurse"),  # the name of a job, as cv.py has it
            ("Data Engineer", "Data Engineer (6-month contract, 4 days a week)"),
            ("Data Engineer", "Data Engineer (0.8 FTE)"),
            ("Data Engineer", "Data Engineer (24/7)"),
            ("Data Engineer", "Data Engineer (m/v/x)"),
            ("Data Engineer", "Data Engineer (v/m)"),
            ("Data Engineer", "Data Engineer (m / v / x)"),
            ("Recruiter", "Recruiter (D&I)"),
            ("Utvecklare", "Utvecklare i Lund"),
        ):
            with self.subTest(one, other=other):
                self.assertEqual(self.found(one, other), 0)
                self.assertEqual(self.found(other, one), 0)

    def test_an_empty_title_on_either_side_matches_nothing(self) -> None:
        for empty in ("", None, "  "):
            with self.subTest(empty):
                self.assertIsNone(self.found("Data Engineer", empty))
                self.assertIsNone(self.found(empty, "Data Engineer"))
                self.assertIsNone(self.found(empty, empty))
                self.assertEqual(self.found("Data Engineer", empty, "Data Engineer"), 1)

    def test_an_advert_with_no_match_keeps_the_feeds_link_and_text(self) -> None:
        from unittest import mock

        from rolecrawl import direct

        feed = listing(src="remotive", title="Data Engineer", url="https://remotive.com/1", text="The feed's copy.")
        senior = listing(title="Senior Data Engineer", url=ASHBY, text="Another role's advert.")
        saved: dict[str, Any] = {}
        with (
            mock.patch.object(direct, "load_state", return_value={}),
            mock.patch.object(direct, "save_state", side_effect=saved.__setitem__),
            mock.patch.object(direct, "add_companies", return_value=[]) as added,
            mock.patch.object(direct, "remember_board_only"),
            mock.patch.object(direct, "board", return_value=[senior]),
        ):
            self.assertEqual(direct.resolve([feed]), [feed])
        self.assertEqual((feed["url"], feed["src"]), ("https://remotive.com/1", "remotive"))
        self.assertEqual((feed["title"], feed["text"]), ("Data Engineer", "The feed's copy."))
        self.assertTrue(feed["board_only"])
        self.assertEqual(saved["direct_misses.json"], {})  # it has a job board, or seems to
        added.assert_called_once_with([])

    def test_the_exact_title_without_a_link_gives_no_other_role(self) -> None:
        from unittest import mock

        from rolecrawl import direct

        there = [listing(title="Data Engineer", url=""), listing(title="Data Engineer, Platform", url=ASHBY)]
        another = [listing(title="Data Engineer", url=ASHBY)]  # on the next job board that the name leads to
        with mock.patch.object(direct, "board", side_effect=[there, another]):
            found = direct.find_direct(listing(src="remotive", title="Data Engineer"))
            self.assertEqual(found, (None, {"ats": "ashby", "slug": "acme"}))


class StatusChecks(unittest.TestCase):
    """direct.status asks as politely as web.get: robots.txt, the site's gap, and a 429 waited out once."""

    def setUp(self) -> None:
        forget_sites()
        self.addCleanup(forget_sites)

    @staticmethod
    def answer(status: int) -> Any:
        from unittest import mock

        resp = mock.MagicMock()
        resp.__enter__.return_value = resp
        resp.status = status
        return resp

    @staticmethod
    def busy(wait: str) -> Exception:
        import urllib.error

        return urllib.error.HTTPError("https://busy.example/x", 429, "Too Many Requests", {"Retry-After": wait}, None)  # type: ignore[arg-type]

    def test_checks_on_one_site_are_spaced_by_its_crawl_delay(self) -> None:
        from unittest import mock

        from rolecrawl import connections, direct, web

        web._robots["https://slow.example"] = (None, 1.0)
        with (
            mock.patch.object(connections.NO_REDIRECT_OPENER, "open", return_value=self.answer(200)),
            mock.patch("time.sleep") as slept,
        ):
            direct.status("https://slow.example/a")
            direct.status("https://slow.example/b")
        self.assertGreaterEqual(slept.call_args.args[0], 0.9)

    def test_too_many_requests_waits_as_asked_once_then_the_site_is_left_alone(self) -> None:
        from unittest import mock

        from rolecrawl import connections, direct, web

        web._robots["https://busy.example"] = (None, 0.0)
        now = [1000.0]
        answers = [self.busy("2"), self.answer(200), self.busy("2")]
        with (
            mock.patch.object(connections.NO_REDIRECT_OPENER, "open", side_effect=answers) as asked,
            mock.patch("time.sleep", side_effect=lambda s: now.__setitem__(0, now[0] + s)),
            mock.patch("time.monotonic", side_effect=lambda: now[0]),
            self.assertLogs("rolecrawl.pace", "WARNING"),
        ):
            self.assertEqual(direct.status("https://busy.example/x"), 200)
            self.assertGreaterEqual(now[0], 1002)
            self.assertEqual(direct.status("https://busy.example/x"), 429)  # a second refusal
            self.assertIsNone(direct.status("https://busy.example/x"))  # not asked again
        self.assertEqual(asked.call_count, 3)


class NewBoardsInResolve(unittest.TestCase):
    """A job feed's link to a SmartRecruiters, Teamtailor or Breezy posting now counts as the employer's own."""

    def test_a_feed_link_to_a_newly_recognised_board_is_direct_and_its_board_is_added(self) -> None:
        from unittest import mock

        from rolecrawl import direct

        jobs = [
            listing(src="himalayas", co="Acme", url="https://acme.teamtailor.com/jobs/3681317-frontend-engineer"),
            listing(src="remotive", co="Bolt", url="https://bolt.breezy.hr/p/aa5aa1ecfe83-frontend-engineer"),
            listing(src="jobicy", co="Core", url="https://jobs.smartrecruiters.com/Core/743999900097990-frontend"),
            listing(
                src="ashby", co="Own", url="https://acme.teamtailor.com/jobs/1"
            ),  # already the employer's: untouched
        ]
        with (
            mock.patch.object(direct, "load_state", return_value={}),
            mock.patch.object(direct, "save_state"),
            mock.patch.object(direct, "add_companies", return_value=[]) as added,
            mock.patch.object(direct, "remember_board_only"),
            mock.patch.object(direct, "find_direct") as probe,
        ):
            only = direct.resolve(jobs)
        self.assertEqual(only, [])
        probe.assert_not_called()  # nothing left to guess a board for
        for j in jobs[:3]:
            self.assertTrue(j["direct"])
            self.assertEqual(j["via_url"], j["url"])  # the posting's address is kept
        self.assertNotIn("direct", jobs[3])
        self.assertEqual(
            added.call_args.args[0],
            [
                {"ats": "teamtailor", "slug": "acme"},
                {"ats": "breezy", "slug": "bolt"},
                {"ats": "smartrecruiters", "slug": "Core"},
            ],
        )


class GreenhouseEmbedLinks(unittest.TestCase):
    """A job feed's link to Greenhouse's embedded form names the company in its query, or not at all."""

    def test_the_company_is_added_when_the_link_names_it_and_its_job_board_is_looked_for_when_not(self) -> None:
        from unittest import mock

        from rolecrawl import direct

        link = "https://boards.greenhouse.io/embed/job_app?token=4000000"
        named = listing(src="remotive", co="Acme", url=f"{link}&for=acme")
        unnamed = listing(src="remotive", co="Bolt", url=link)
        own = listing(src="greenhouse", co="bolt", url="https://boards.greenhouse.io/bolt/jobs/4000000")
        there = {"greenhouse": [own]}
        with (
            mock.patch.object(direct, "load_state", return_value={}),
            mock.patch.object(direct, "save_state"),
            mock.patch.object(direct, "add_companies", return_value=[]) as added,
            mock.patch.object(direct, "remember_board_only"),
            mock.patch.object(direct, "board", side_effect=lambda e: there.get(e["ats"], [])) as asked,
        ):
            self.assertEqual(direct.resolve([named, unnamed]), [])
        self.assertEqual({c.args[0]["slug"] for c in asked.call_args_list}, {"bolt"})
        self.assertEqual((named["url"], unnamed["url"]), (f"{link}&for=acme", own["url"]))
        self.assertEqual(
            added.call_args.args[0], [{"ats": "greenhouse", "slug": "acme"}, {"ats": "greenhouse", "slug": "bolt"}]
        )


HIMALAYAS = "https://himalayas.app/companies/acme/jobs/frontend-engineer?utm_source=api"
ASHBY = "https://jobs.ashbyhq.com/acme/0b6e3a2c-1111-4c3d-9e8f-123456789abc"


class AFeedThatKeepsItsLink(unittest.TestCase):
    """Himalayas' terms ask that its link is the one to apply with, so only the employer's text is used."""

    def resolved(self, src: str, feeds: Any = None, employers: Any = None) -> tuple[dict[str, Any], Any]:
        from unittest import mock

        from rolecrawl import direct

        feed = listing(src=src, url=HIMALAYAS, text="The feed's short copy.", pay="") | (feeds or {})
        match = listing(src="ashby", co="acme", url=ASHBY, text="The employer's whole advert.", pay="£70,000")
        match |= employers or {}
        with (
            mock.patch.object(direct, "load_state", return_value={}),
            mock.patch.object(direct, "save_state"),
            mock.patch.object(direct, "add_companies", return_value=[]) as added,
            mock.patch.object(direct, "remember_board_only"),
            mock.patch.object(direct, "find_direct", return_value=(match, {"ats": "ashby", "slug": "acme"})),
        ):
            self.assertEqual(direct.resolve([feed]), [])
        return feed, added

    def test_the_himalayas_link_stays_and_the_employers_text_is_used(self) -> None:
        j, added = self.resolved("himalayas")
        self.assertEqual((j["url"], j["src"], j["employer_page"]), (HIMALAYAS, "himalayas", ASHBY))
        self.assertEqual((j["text"], j["pay"]), ("The employer's whole advert.", "£70,000"))
        added.assert_called_once_with([{"ats": "ashby", "slug": "acme"}])  # its later roles still come direct

    def test_the_job_boards_that_it_finds_are_said_in_a_sentence_and_each_advert_in_the_log_alone(self) -> None:
        from unittest import mock

        from rolecrawl import direct

        with self.assertLogs("rolecrawl.direct", "INFO") as logs:
            self.resolved("himalayas")
        self.assertIn("direct posting for ", logs.output[0])
        self.assertEqual(on_a_screen(logs.records), [])
        for new, says in (
            (1, "Found the job board of 1 more company. The next run reads it too."),
            (3, "Found the job boards of 3 more companies. The next run reads them too."),
        ):
            boards = [{"ats": "ashby", "slug": f"acme{n}"} for n in range(new)]
            with (
                self.subTest(new),
                mock.patch.object(direct, "add_companies", return_value=boards),
                self.assertLogs("rolecrawl.direct", "INFO") as logs,
            ):
                direct.add_boards(boards)
                self.assertEqual(on_a_screen(logs.records), [says])
                self.assertIn("ashby:acme0", logs.output[0])

    def test_another_feeds_link_gives_way_to_the_employers(self) -> None:
        j, _ = self.resolved("remotive")
        self.assertEqual((j["url"], j["via_url"], j["src"]), (ASHBY, HIMALAYAS, "ashby"))
        self.assertNotIn("employer_page", j)

    def test_the_text_comes_with_its_own_headings_and_the_links_of_both_adverts_are_kept(self) -> None:
        feed = {"shape": "#", "links": ["https://acme.example"]}
        match = {"shape": " ", "links": ["https://blog.acme.example", "https://acme.example"]}
        j, _ = self.resolved("remotive", feed, match)
        self.assertEqual((j["shape"], j["links"]), (" ", ["https://acme.example", "https://blog.acme.example"]))
        j, _ = self.resolved("remotive", feed, {"text": ""})  # the feed's text stays, and so do its headings
        self.assertEqual((j["text"], j["shape"]), ("The feed's short copy.", "#"))

    def test_the_day_that_the_employer_says_the_advert_closes_comes_with_its_text(self) -> None:
        self.assertEqual(self.resolved("remotive", None, {"closes": "2026-12-31"})[0]["closes"], "2026-12-31")
        self.assertNotIn("closes", self.resolved("remotive")[0])

    def test_the_employers_same_copy_the_next_day_is_no_edit_and_a_change_of_theirs_is(self) -> None:
        from pathlib import Path
        from unittest import mock

        from rolecrawl import changes, roles

        whole = {"src": "ashby", "co": "acme", "url": ASHBY, "text": "The employer's whole advert.", "pay": ""}
        for said in ({"pay": "£60,000"}, {"title": "Frontend Engineer (m/f/d)"}, {"loc": "Remote"}):
            with self.subTest(said):
                j, _ = self.resolved("remotive", said, {"pay": "", "loc": "" if "loc" in said else "London"})
                self.assertEqual({k: j[k] for k in said}, said)  # what the AI read
                prints: dict[str, dict[str, str]] = {}
                changes.remember([j | {"verdict": {"decision": "include"}}], prints)
                tomorrow = listing(**whole | {"loc": "" if "loc" in said else "London"})
                later = tomorrow | {"pay": "£70,000"}
                self.assertEqual(changes.flag_edited([tomorrow], {ASHBY}, prints), [])
                self.assertEqual(changes.flag_edited([later], {ASHBY}, prints), [later])
                with (
                    mock.patch.object(
                        roles, "read_notes", return_value=[(Path("Acme"), f"---\nadvert: {ASHBY}\n---\n")]
                    ),
                    mock.patch.object(roles, "name_of", return_value="Acme"),
                    mock.patch.object(changes, "change_field"),
                ):
                    told = [changes.mark_tracked({}, [copy], prints) for copy in (j, tomorrow, later)]
                self.assertEqual(told, [[], [], ["Acme"]])

    def test_the_copy_at_the_link_that_stays_is_the_one_known_as_the_version_before_read_it(self) -> None:
        both = {"fingerprint_before": "feed"}, {"fingerprint_before": "employer"}
        for src, before in (("remotive", "employer"), ("himalayas", "feed")):
            self.assertEqual(self.resolved(src, *both)[0]["fingerprint_before"], before)

    def test_a_posting_without_a_link_never_stands_in_for_the_feeds(self) -> None:
        from unittest import mock

        from rolecrawl import direct

        feed, match = listing(src="remotive", url=HIMALAYAS), listing(src="ashby", url=ASHBY)
        for there, found in (([match | {"url": ""}], None), ([match | {"url": ""}, match], match)):
            with mock.patch.object(direct, "board", return_value=there):
                self.assertEqual(direct.find_direct(feed)[0], found)

    def test_an_advert_of_a_feed_that_moves_to_the_employers_link_is_paid_for_once(self) -> None:
        from rolecrawl import changes

        def feed(text: str) -> dict[str, Any]:
            return listing(src="remotive", url=HIMALAYAS, text=text, pay="")

        prints: dict[str, dict[str, str]] = {}
        changes.remember([feed("Old words.") | {"verdict": {"decision": "exclude"}}], prints)
        # The feed's words change, and by now the employer's job board is known
        self.assertEqual(len(changes.flag_edited([feed("The feed's short copy.")], {HIMALAYAS}, prints)), 1)
        j, _ = self.resolved("remotive")
        changes.remember([j | {"verdict": {"decision": "exclude"}}], prints)
        seen = {HIMALAYAS, ASHBY}
        self.assertEqual(changes.flag_edited([feed("The feed's short copy.")], seen, prints), [])
        self.assertEqual(len(changes.flag_edited([feed("New words.")], seen, prints)), 1)

    def test_the_feeds_same_copy_the_next_day_is_no_edit(self) -> None:
        from rolecrawl import changes

        j, _ = self.resolved("himalayas")
        prints: dict[str, dict[str, str]] = {}
        changes.remember([j | {"verdict": {"decision": "include"}}], prints)
        tomorrow = listing(src="himalayas", url=HIMALAYAS, text="The feed's short copy.", pay="")
        self.assertEqual(changes.flag_edited([tomorrow], {HIMALAYAS}, prints), [])
        tomorrow["text"] = "The feed's new copy."
        self.assertEqual(changes.flag_edited([tomorrow], {HIMALAYAS}, prints), [tomorrow])

    def test_a_run_remembers_the_employers_page_too(self) -> None:
        from unittest import mock

        from rolecrawl import run

        j, _ = self.resolved("himalayas")
        j["verdict"] = {"decision": "include"}
        with mock.patch.object(run, "update_state") as update:
            run.remember_reviewed([j], {})
        self.assertLessEqual({HIMALAYAS, ASHBY}, set(update.call_args.args[1]([])))
