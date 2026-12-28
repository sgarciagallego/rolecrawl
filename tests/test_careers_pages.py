"""Tests for careers_pages.py: the adverts and links of an employer's own page."""

from __future__ import annotations

import itertools
import unittest
from typing import Any
from unittest import mock

from rolecrawl import (
    careers_pages,
    changes,
    gate,
    listings,
    one_advert,
    sites,
    sources,
    web,
)

from .support import (
    CFG,
    PUBLIC,
    FakeNet,
    forget_sites,
    ld_json,
    own_state_folder,
    page,
    seconds,
)


class HostilePages(unittest.TestCase):
    """A page written to be slow to read is read as fast as any other of its size."""

    def test_job_markup_and_links_are_found_whatever_stands_around_them(self) -> None:
        page = """<script>var a = 1;</script><SCRIPT id=x type='application/ld+json'>{"@type": "JobPosting", "title": "A"}</Script>
        <script <script type="application/ld+json">[{"@type": "JobPosting", "title": "B"}]</script>
        <a href="/jobs/1">A</a><a href='/about'>B</a><a href="/careers/">C</a><a href="/x/roles/2#apply">D</a>
        <script type="application/ld+json">{"@type": "JobPosting", "title": "never closed"}"""
        self.assertEqual([p["title"] for p in careers_pages.job_postings(page)], ["A", "B"])
        self.assertEqual(careers_pages.job_links(page), ["/jobs/1"])

    def test_a_job_link_needs_no_slash_before_its_first_word(self) -> None:
        for href, counts in (
            ("jobs/1", True),
            ("careers/dev-1", True),
            ("./jobs/1", True),
            ("team/jobs/2", True),
            ("jobs/", False),
            ("jobs-we-love/1", False),
            ("mailto:jobs/x@acme.example", False),
        ):
            with self.subTest(href):
                self.assertEqual(careers_pages.job_links(f'<a href="{href}">x</a>'), [href] if counts else [])

    def test_a_page_written_to_be_slow_takes_under_a_second(self) -> None:
        for unit in ('<script type="application/ld+json">', "<script ", "<script", '<a href="/jobs/', "/jobs/", "<a "):
            for start in ("", 'href="'):
                page = start + unit * (200_000 // len(unit))
                with self.subTest(unit=unit, start=start):
                    took = seconds(lambda: (careers_pages.job_postings(page), careers_pages.job_links(page)))  # noqa: B023 - called at once
                    self.assertLess(took, 1)

    def test_an_employers_page_full_of_greenhouse_addresses_takes_under_a_second(self) -> None:
        page = "greenhouse.io/embed/job_board?" * 7_000
        self.assertLess(seconds(lambda: one_advert.GREENHOUSE_EMBED.search(page)), 1)
        self.assertEqual(one_advert.GREENHOUSE_EMBED.findall("greenhouse.io/embed/job_app?a=1&for=acme"), ["acme"])


class OneSite(unittest.TestCase):
    """A careers page and its links are one site, however their addresses are written."""

    def test_a_careers_page_and_its_links_with_their_usual_port_written_out_are_one_site(self) -> None:
        links = [
            "https://acme.example:443/jobs/1",
            "https://acme.example/jobs/2",
            "/jobs/3",
            "https://acme.example:8443/jobs/4",
            "https://[acme.example/jobs/5",  # no address at all, which costs none of the others
        ]
        with (
            mock.patch.object(sources, "must", return_value=""),
            mock.patch.object(careers_pages, "job_links", return_value=links),
            mock.patch.object(web, "allowed", return_value=True) as allowed,
            mock.patch.object(web, "fetch", return_value=web.Fetched(None, web.Refusal.BUSY)),
            self.assertRaises(sources.SourceDownError) as down,
        ):
            careers_pages.careers_page("https://acme.example:443/careers")
        plain = [f"https://acme.example/jobs/{n}" for n in (1, 2, 3)]
        self.assertEqual([call.args[0] for call in allowed.call_args_list], plain)
        self.assertEqual(str(down.exception), "https://acme.example/careers")  # whose host is the one to wait for


class APageThatHasMoved(unittest.TestCase):
    """A careers page whose address leads to one on another host, with the jobs there."""

    def read(self, *links: str, at: str = "/openings/", closed: str = "") -> list[str]:
        """The link of each job that is read, when the page has these links. Each page there holds one job.

        The robots.txt of the host `closed` leaves /jobs/1 out.
        """
        own_state_folder(self)  # where each robots.txt is saved
        forget_sites()
        self.addCleanup(forget_sites)
        body = "".join(f'<a href="{link}">Job</a>' for link in links)
        there = {
            "acme.example/careers": (301, {"Location": f"http://jobs.acme.example:80{at}"}, b""),
            f"jobs.acme.example{at}": page(body),
        } | {
            f"{host}{path}": page(ld_json({"title": f"{host}{path}"}))
            for host in ("acme.example", "jobs.acme.example", "third.example")
            for path in ("/jobs/1", "/jobs/2", "/openings/jobs/1", "/openings/3")
        }
        names = {host: [PUBLIC] for host in ("acme.example", "jobs.acme.example", "third.example")}
        rules = {f"{closed}/robots.txt": page("User-agent: *\nDisallow: /jobs/1\n")}
        self.net = FakeNet(names, there | rules)
        with self.net:
            return [j["url"] for j in careers_pages.careers_page("http://acme.example/careers", "Acme")]

    def test_its_links_are_joined_to_the_page_that_answered(self) -> None:
        new = "http://jobs.acme.example"
        found = self.read("/jobs/1", "./jobs/1", "//jobs.acme.example/jobs/2")
        self.assertEqual(found, [f"{new}/jobs/1", f"{new}/openings/jobs/1", f"{new}/jobs/2"])

    def test_the_jobs_on_its_host_are_read_and_those_on_the_host_you_gave_still(self) -> None:
        links = [
            "http://jobs.acme.example/jobs/1",
            "http://jobs.acme.example:80/openings/3",
            "http://acme.example/jobs/2",
        ]
        self.assertEqual(self.read(*links), [link.replace(":80", "") for link in links])

    def test_a_link_to_a_third_site_is_still_left_out(self) -> None:
        found = self.read("http://third.example/jobs/1", "http://jobs.acme.example:8080/jobs/1", "/jobs/2")
        self.assertEqual(found, ["http://jobs.acme.example/jobs/2"])
        self.assertNotIn("third.example", self.net.looked_up)

    def test_neither_address_of_the_page_itself_is_asked_for_again(self) -> None:
        links = ("/careers/all", "/careers/all/", "http://acme.example/careers", "http://acme.example/careers/")
        self.assertEqual(self.read(*links, "/jobs/1", at="/careers/all"), ["http://jobs.acme.example/jobs/1"])

    def test_each_page_is_asked_for_only_when_its_own_robots_txt_lets_rolecrawl_in(self) -> None:
        links = [f"http://{host}/jobs/{n}" for host in ("jobs.acme.example", "acme.example") for n in (1, 2)]
        for host, left in (("jobs.acme.example", links[1:]), ("acme.example", [*links[:2], links[3]])):
            with self.subTest(host):
                self.assertEqual(self.read(*links, closed=host), left)


PAGE = "https://acme.example/careers"
UK = {"@type": "Country", "name": "United Kingdom"}


def read(**markup: Any) -> listings.Job:
    """The listing of one posting on Acme's careers page."""
    return careers_pages.posting_job({"title": "Frontend Engineer", "description": "React."} | markup, PAGE, "Acme")


def place(country: Any, town: Any = "London") -> dict[str, Any]:
    return {"@type": "Place", "address": {"addressLocality": town, "addressCountry": country}}


def remote_for(where: Any) -> dict[str, Any]:
    return {"jobLocationType": "TELECOMMUTE", "applicantLocationRequirements": where}


class Places(unittest.TestCase):
    """Where a job is, in each shape that schema.org allows and Google's page on job postings shows."""

    def test_one_place_by_itself_reads_as_a_list_of_one(self) -> None:
        text = {"@type": "Place", "address": "1 High Street, London"}
        for markup, loc in (
            ({"jobLocation": place("GB")}, "London, GB"),
            ({"jobLocation": text}, "1 High Street, London"),
            (remote_for(UK), "Remote (United Kingdom)"),
            (remote_for(UK) | {"jobLocation": place("GB")}, "London, GB; Remote (United Kingdom)"),
        ):
            in_lists = {k: [v] if isinstance(v, dict) else v for k, v in markup.items()}
            with self.subTest(loc):
                self.assertEqual(read(**markup)["loc"], loc)
                alone, listed = read(**markup), read(**in_lists)
                self.assertEqual(alone | {"fingerprint_before": ""}, listed | {"fingerprint_before": ""})

    def test_a_remote_job_for_one_other_country_is_dropped_by_its_place(self) -> None:
        usa = {"@type": "Country", "name": "USA"}  # as on Google's page
        for where in (usa, [usa], "USA", ["USA"], UK, [usa, UK], "United Kingdom", ["USA", "United Kingdom"]):
            with self.subTest(where):
                _, dropped = gate.gate([read(**remote_for(where)) | {"age": 1}], CFG, set(), set())
                self.assertEqual(dropped, {} if "United Kingdom" in str(where) else {"location": 1})

    def test_the_places_people_may_live_in_can_be_plain_text(self) -> None:
        for where in ("USA", ["USA"], [{"@type": "Country", "name": "USA"}]):
            with self.subTest(where):
                self.assertEqual(read(**remote_for(where))["loc"], "Remote (USA)")
        self.assertEqual(read(**remote_for(["USA", UK]))["loc"], "Remote (USA); Remote (United Kingdom)")

    def test_a_country_reads_the_same_as_text_and_as_an_object_with_a_name(self) -> None:
        for country in ("GB", {"@type": "Country", "name": "GB"}, ["GB"], [{"@type": "Country", "name": "GB"}]):
            with self.subTest(country):
                self.assertEqual(read(jobLocation=place(country))["loc"], "London, GB")
                self.assertEqual(read(jobLocation=[place(country, "")])["loc"], "GB")
        for name in ("USA", {"@language": "en", "@value": "USA"}, ["USA"]):
            with self.subTest(name):
                self.assertEqual(read(**remote_for([{"@type": "Country", "name": name}]))["loc"], "Remote (USA)")

    def test_a_shape_that_says_nothing_gives_no_place_and_stops_nothing(self) -> None:
        empty: tuple[Any, ...] = (None, 5, 0, True, "", {}, {"@type": "Country"}, {"name": None}, {"name": 5})
        for nothing in (*empty, [], *([shape] for shape in empty)):
            with self.subTest(nothing):
                self.assertEqual(read(jobLocation=nothing, applicantLocationRequirements=nothing)["loc"], "")
                self.assertEqual(read(jobLocation=nothing, **remote_for(nothing))["loc"], "Remote")
                self.assertEqual(
                    read(jobLocation={"address": nothing}, **remote_for({"name": nothing}))["loc"], "Remote"
                )
                self.assertEqual(read(jobLocation=[place(nothing), place("GB")])["loc"], "London; London, GB")
                self.assertEqual(read(jobLocation=[{"address": nothing}, place("GB")])["loc"], "London, GB")

    def test_several_places_are_all_named_in_their_order(self) -> None:
        spots = [place("GB"), {"address": "Paris"}, place("DE", "Berlin")]
        found = read(jobLocation=spots, **remote_for([UK, {"@type": "State", "name": "Ohio, USA"}]))
        self.assertEqual(found["loc"], "London, GB; Paris; Berlin, DE; Remote (United Kingdom); Remote (Ohio, USA)")

    def test_an_advert_whose_place_is_now_read_does_not_count_as_edited(self) -> None:
        gb = {"@type": "Country", "name": "GB"}
        places: tuple[tuple[dict[str, Any], str], ...] = (  # with what 5.20.0 made of each
            ({"jobLocation": place("GB")}, ""),
            ({"jobLocation": [place(gb)]}, f"London, {gb}"),
            ({"jobLocation": [{"address": {"addressRegion": "Kent"}}], "jobLocationType": "TELECOMMUTE"}, "; Remote"),
            (remote_for(UK), "Remote"),
            (remote_for([{"name": ["UK"]}]), "Remote (['UK'])"),
            (remote_for("UK"), "Remote"),
            (remote_for(["UK", UK]), "Remote (United Kingdom)"),
        )
        monthly = {"currency": "GBP", "value": {"minValue": 6000, "maxValue": 7000, "unitText": "MONTH"}}
        for (markup, loc), pay in itertools.product(places, ({}, {"baseSalary": monthly})):
            with self.subTest(loc, pay=bool(pay)):
                found = read(**markup, **pay)
                self.assertNotEqual(found["loc"], loc)
                kept = {PAGE: changes.stored(found | {"loc": loc})}
                self.assertEqual(changes.flag_edited([found], {PAGE}, kept), [])
                self.assertEqual(kept[PAGE]["fp"], listings.fingerprint(found))  # so the next version needs no more


class Addresses(unittest.TestCase):
    """The address that a posting gives for itself."""

    def test_a_relative_address_is_joined_to_the_pages_own(self) -> None:
        for given, full in (
            ("/jobs/1", "https://acme.example/jobs/1"),
            ("jobs/1", "https://acme.example/jobs/1"),
            ("?gh_jid=4012345", "https://acme.example/careers?gh_jid=4012345"),
            ("#job-1", "https://acme.example/careers#job-1"),
            ("//jobs.acme.example/1", "https://jobs.acme.example/1"),
            ("jobs/1.html", "https://acme.example/jobs/1.html"),
            ("/1.html", "https://acme.example/1.html"),
            ("../jobs/1", "https://acme.example/jobs/1"),
            ("?ref=a.b", "https://acme.example/careers?ref=a.b"),
        ):
            with self.subTest(given):
                self.assertEqual(read(url=given)["url"], full)

    def test_every_advert_of_a_page_with_relative_addresses_is_kept(self) -> None:
        page = ld_json({"title": "Engineer", "url": "/jobs/1"}, {"title": "Designer", "url": "/jobs/2"})
        with mock.patch.object(web, "get", return_value=page):
            jobs = careers_pages.careers_page(PAGE, "Acme")
        self.assertEqual([j["url"] for j in jobs], ["https://acme.example/jobs/1", "https://acme.example/jobs/2"])

    def test_a_relative_address_is_joined_to_the_page_that_answered(self) -> None:
        forget_sites()
        self.addCleanup(forget_sites)
        body = ld_json({"title": "Engineer", "url": "/jobs/1"}, {"title": "Designer"})
        led = (301, {"Location": "http://careers.acme.example:80/"}, b"")
        names = {"acme.example": [PUBLIC], "careers.acme.example": [PUBLIC]}
        with FakeNet(names, {"acme.example/careers": led, "careers.acme.example/": page(body)}):
            jobs = careers_pages.careers_page("http://acme.example/careers", "Acme")
        self.assertEqual(
            [j["url"] for j in jobs],
            [
                "http://careers.acme.example/jobs/1",
                "http://acme.example/careers",
            ],  # with none, it keeps the one asked for
        )

    def test_a_job_alone_on_its_page_keeps_the_link_to_it_unless_it_gives_a_full_address(self) -> None:
        full = "https://jobs.acme.example/7"
        for own, expected in (
            ("/careers", [f"{PAGE}/1", f"{PAGE}/2"]),  # that of the page that lists them, on the page of every job
            ("undefined", [f"{PAGE}/1", f"{PAGE}/2"]),
            ("mailto:jobs@acme.example", [f"{PAGE}/1", f"{PAGE}/2"]),
            (None, [f"{PAGE}/1", f"{PAGE}/2"]),
            (full, [full, full]),
        ):
            with (
                self.subTest(own),
                mock.patch.object(web, "get", return_value='<a href="/careers/1">A</a><a href="/careers/2">B</a>'),
                mock.patch.object(web, "allowed", return_value=True),
                mock.patch.object(web, "fetch", return_value=web.Fetched(ld_json({"title": "Engineer", "url": own}))),
            ):
                self.assertEqual([j["url"] for j in careers_pages.careers_page(PAGE, "Acme")], expected)

    def test_a_job_marked_up_once_for_each_place_is_still_alone_on_its_page(self) -> None:
        job = {"title": "Engineer", "description": "React.", "url": "/careers"}
        body = ld_json(job | {"jobLocation": place("GB")}, job | {"jobLocation": place("DE", "Berlin")})
        with (
            mock.patch.object(web, "get", return_value='<a href="/careers/1">A</a><a href="/careers/2">B</a>'),
            mock.patch.object(web, "allowed", return_value=True),
            mock.patch.object(web, "fetch", return_value=web.Fetched(body)),
        ):
            jobs = careers_pages.careers_page(PAGE, "Acme")
        self.assertEqual([j["url"] for j in jobs], [f"{PAGE}/1"] * 2 + [f"{PAGE}/2"] * 2)

    def test_a_relative_address_on_a_jobs_own_page_is_joined_to_the_page_that_answered(self) -> None:
        body = ld_json({"title": "Engineer", "url": "/jobs/1"}, {"title": "Designer"})
        answer = web.Fetched(body, url="https://careers.acme.example/openings/1")
        with (
            mock.patch.object(web, "get", return_value='<a href="/jobs/1">Engineer</a>'),
            mock.patch.object(web, "allowed", return_value=True),
            mock.patch.object(web, "fetch", return_value=answer),
        ):
            jobs = careers_pages.careers_page(PAGE, "Acme")
        self.assertEqual(
            [j["url"] for j in jobs], ["https://careers.acme.example/jobs/1", "https://acme.example/jobs/1"]
        )

    def test_a_posting_with_no_address_has_the_pages(self) -> None:
        for markup in ({}, {"url": None}, {"url": ""}):
            with self.subTest(markup):
                self.assertEqual(read(**markup)["url"], PAGE)

    def test_a_full_address_stays_as_it_is_written(self) -> None:
        for full in ("https://jobs.acme.example/1", "HTTPS://acme.example/a/../jobs/1?#", "http://acme.example"):
            with self.subTest(full):
                self.assertEqual(read(url=full)["url"], full)

    def test_an_address_that_is_no_web_address_gets_no_further(self) -> None:
        for odd in (
            "javascript:alert(1)",
            " JavaScript:alert(1)",
            "mailto:jobs@acme.example",
            "data:text/html,x",
            "https:///jobs/1",
            "https:jobs/1",
            "https://[acme.example/jobs/1",
            "//[acme.example/jobs/1",
            "www.acme.example/jobs/1",
            "acme.example",
            "jobs@acme.example",
            "undefined",
            "null",
            "undefined/jobs/1",
            "None",
            "N/A",
            "false",
            "[object Object]",
            "{{ job.url }}",
            "/jobs/{id}",
            "https//acme.example/jobs/1",
        ):
            with self.subTest(odd):
                self.assertEqual(read(url=odd)["url"], odd)
                self.assertEqual(sites.host_of(read(url=odd)["url"]), "")  # so collect leaves it out
        self.assertFalse(sites.is_web(read(url="//me:pw@acme.example/jobs/1")["url"]))


class DeepNesting(unittest.TestCase):
    """Markup nested deeper than any page needs is not read, and stops nothing."""

    def test_a_block_nested_very_deep_costs_none_of_the_others(self) -> None:
        good = ld_json({"title": "Engineer"})
        for levels, (opens, closes) in itertools.product((1_200, 200_000), (("[", "]"), ('{"a":', "}"))):
            deep = f'<script type="application/ld+json">{opens * levels}1{closes * levels}</script>'
            with self.subTest(levels=levels, opens=opens):
                self.assertEqual(careers_pages.job_postings(deep), [])
                self.assertEqual([p["title"] for p in careers_pages.job_postings(deep + good + deep)], ["Engineer"])
                with mock.patch.object(web, "fetch", return_value=web.Fetched(deep)):
                    found = one_advert.advert("https://acme.example/jobs/1")
                self.assertEqual(found.outcome, one_advert.Outcome.NO_POSTING)

    def test_postings_come_in_the_order_of_the_page_wherever_they_are_nested(self) -> None:
        def job(title: str, **more: Any) -> dict[str, Any]:
            return {"@type": ["Thing", "JobPosting"], "title": title} | more

        page = ld_json({"title": "A", "@graph": [job("B", about=[[job("C")], job("D")]), job("E")], "next": job("F")})
        self.assertEqual("".join(p["title"] for p in careers_pages.job_postings(page)), "ABCDEF")
