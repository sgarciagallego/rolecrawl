"""Reads an employer's own careers page, whose jobs are marked up as schema.org JobPosting."""

from __future__ import annotations

import contextlib
import json
import logging
import re
import urllib.parse as up
from collections.abc import Callable, Iterator
from functools import partial
from typing import Any

from . import listings, log_lines, sources, web
from .listings import Job
from .sites import host_of, is_web, never_read, without_own_port
from .web import Refusal

log = logging.getLogger(__name__)

SCRIPT = re.compile(r"(?i)<script([^>]*)>")
LD_JSON = re.compile(r'(?is).type=["\']application/ld\+json["\']')
HREF = re.compile(r'(?i)href=["\']([^"\'#]*)["\']')
# What stands where an address should and is none: a site or an email without its scheme, one with a slip in its scheme,
# or a template's empty value or gap. A file beside the page, such as 1.html, looks like a site, so it counts as none too
NO_ADDRESS = re.compile(r"(?i)[^/?#]*\w\.\w|(?:undefined|null|none|false|n/a|https?)(?![^/?#])|[^?#]*[\[\]{}]")
JOB_PATH = re.compile(r"(?is)(?:\A|/)(?:jobs?|careers?|positions?|roles?|vacanc(?:y|ies)|openings?)/.")


def ld_json(html: str) -> Iterator[str]:
    """What each JSON-LD script in a page holds, going over the page once, however many scripts it opens."""
    for part in re.split(r"(?i)</script>", html)[:-1]:  # what follows the last closing tag closes no script
        tags = part.rfind(">") + 1  # an opening tag past here never ends
        if opened := next((m for m in SCRIPT.finditer(part, 0, tags) if LD_JSON.search(m[1])), None):
            yield part[opened.end() :]


def job_links(html: str) -> list[str]:
    """The address of each link in a page whose path looks like a job's."""
    return [href for href in HREF.findall(html) if JOB_PATH.search(href)]


def job_postings(html: str) -> list[dict[str, Any]]:
    """Every schema.org JobPosting in a page's JSON-LD, including inside lists and @graph."""
    found: list[dict[str, Any]] = []
    for block in ld_json(html or ""):
        try:
            nodes = [json.loads(block.strip())]
        except (ValueError, RecursionError):  # the second for one nested deeper than Python reads
            continue
        while nodes:  # a loop, as a function that calls itself stops at some 1,000 levels
            node = nodes.pop()
            if isinstance(node, dict):
                kind = node.get("@type")
                if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
                    found.append(node)
                node = list(node.values())
            if isinstance(node, list):
                nodes += reversed(node)  # the last is taken next, so the page's own order is kept
    return found


# What Google's page on job postings allows as `unitText`, the time that a salary is for, and a word that means the last
PERIODS = {time.upper(): per for time, per in listings.PER.items()} | {"ANNUAL": "per year"}


def salary(posting: dict[str, Any]) -> tuple[str, str]:
    """The pay in a posting's markup, and the same as 5.17.5 gave it, for `listings.once_read`.

    schema.org allows a number, an amount or a price. 5.17.5 knew an amount with its figures in a table inside it.
    """
    base = posting.get("baseSalary")
    amount = base if isinstance(base, dict) else {"value": base}
    table = isinstance(amount.get("value"), dict)
    ends = amount["value"] if table else amount
    parts = (("minValue", "minPrice"), ("maxValue", "maxPrice"), ("value", "price"))
    low, high, exact = (ends.get(value) or ends.get(price) for value, price in parts)
    first = low or exact
    if not first or not (table or (isinstance(first, (str, int, float)) and re.search(r"\d", str(first)))):
        return "", ""  # none, or no figure, such as "Competitive"
    before = listings.pay_before(first, high or "", amount.get("currency")) if table else ""
    unit = str(ends.get("unitText") or "").strip()
    unit = unit.upper() if unit.upper() in PERIODS else unit
    currency = amount.get("currency") or amount.get("priceCurrency") or posting.get("salaryCurrency")
    last = high or ("" if low else exact)
    return listings.pay_named(listings.figure(first), listings.figure(last), currency, unit, PERIODS), before


def in_list(value: Any) -> list[Any]:
    """The parts of a property, which schema.org lets a page give as a list or, when there is one, by itself."""
    return value if isinstance(value, list) else [value]


def named(value: Any) -> list[str]:
    """Each name that a property gives, as text or as an object with a name.

    JSON-LD can write a text as an object too, with its language beside it (`@value`).
    """
    found = (v.get("name") or v.get("@value") if isinstance(v, dict) else v for v in in_list(value))
    return [name for name in found if name and isinstance(name, str)]


def places_of(
    posting: dict[str, Any],
    in_list: Callable[[Any], list[Any]] = in_list,
    named: Callable[[Any], list[str]] = named,
) -> list[str]:
    """Where a job is, and where those who do it from home may live."""
    places = []
    for loc in in_list(posting.get("jobLocation")):
        addr = loc.get("address") if isinstance(loc, dict) else None
        if isinstance(addr, dict):
            places.append(", ".join([*named(addr.get("addressLocality")), *named(addr.get("addressCountry"))]))
        elif isinstance(addr, str):
            places.append(addr)
    for req in in_list(posting.get("applicantLocationRequirements")):
        places += [f"Remote ({name})" for name in named(req.get("name") if isinstance(req, dict) else req)]
    if posting.get("jobLocationType") == "TELECOMMUTE" and not any("Remote" in x for x in places):
        places.append("Remote")
    return places


def location(posting: dict[str, Any]) -> tuple[str, str]:
    """The places in a posting's markup as one line, and the same as 5.20.0 gave it, for `listings.once_read`.

    5.20.0 read only the objects in a list, and wrote a name that was no text as Python does.
    """

    def objects(value: Any) -> list[Any]:
        return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []

    before = places_of(posting, objects, lambda v: [str(v)] if v else [])
    return "; ".join(filter(None, places_of(posting))), "; ".join(before)


def own_address(url: str, answered: str) -> str:
    """The address that a posting gives for itself, in full: a relative one is joined to the page that `answered`.

    One that leads to no web page, such as mailto:, stays as it is, so that whoever takes the listing refuses it.
    """
    with contextlib.suppress(ValueError):  # such as //[acme.example
        relative = not up.urlsplit(url).scheme and not NO_ADDRESS.match(url.strip())
        if relative and is_web(full := up.urljoin(answered, url)):
            return full
    return url


def posting_job(p: dict[str, Any], page_url: str, company: str, answered: str = "") -> Job:
    """One JobPosting as a listing, from the page at `page_url`, or at `answered` when that led to another."""
    org = p.get("hiringOrganization")
    co = (org.get("name") if isinstance(org, dict) else org) or company
    where, where_before = location(p)
    pay, pay_before = salary(p)
    kind = p.get("employmentType")
    listing = listings.job(
        "careers",
        co,
        p.get("title"),
        where,
        p.get("datePosted"),
        own_address(p["url"], answered or page_url) if p.get("url") else page_url,
        pay,
        ", ".join(kind) if isinstance(kind, list) else kind,
        p.get("description"),
    )
    # 5.17.6 to 5.20.0 read the pay as this does, so an advert whose place changes was last kept with this pay
    before = {"pay": pay_before} if where == where_before else {"loc": where_before}
    listing = listings.once_read(listing, **before)
    return listings.with_links(listing, *(str(org.get(k)) for k in ("sameAs", "url") if isinstance(org, dict)))


def only_job(p: dict[str, Any], page_url: str, company: str, answered: str) -> Job:
    """A JobPosting on a page with no other job. The link that led there stays, unless the posting names a site itself.

    Some sites give every job the relative address of the page that lists them, which would make them all one advert.
    """
    return posting_job(p if host_of(p.get("url") or "") else p | {"url": None}, page_url, company, answered)


def careers_page(url: str, company: str = "", max_pages: int = 30) -> list[Job]:
    """Listings from a careers page that marks its jobs up with schema.org JobPosting.

    Reads the page itself, then up to `max_pages` job links on the same site, since many
    careers pages only put the markup on each job's own page. For a page that has moved, that is the site that answered,
    or the one that was asked. When robots.txt closes the site a job link redirects to, or that site cannot be reached,
    SourceDownError carries the jobs that were read: the source answered only in part, so no role of it is taken for
    closed.
    """
    url = without_own_port(url)
    if never_read(url):  # run.watchlist_boards leaves one out; a row in companies.json reaches here
        log.warning(
            "Skipped the careers page of %s: it is on a site rolecrawl never reads",
            company or "a company",
            extra=log_lines.of_one_site(),
        )
        raise sources.SourceDownError(url, why=Refusal.ROBOTS)
    html = sources.must(url)
    answered = web.answered_at(url)
    jobs = sources.read_each(job_postings(html), lambda p: posting_job(p, url, company, answered))
    if jobs:
        return jobs
    itself = {address.rstrip("/") for address in (url, answered)}
    hosts = {host_of(address) for address in itself}
    links = []
    for href in job_links(html):
        try:
            link = without_own_port(up.urljoin(answered, href))
        except ValueError:  # such as https://[acme.example: one bad link never costs the page
            continue
        if host_of(link) in hosts and link.rstrip("/") not in itself and link not in links:
            links.append(link)
    closed: Refusal | None = None
    for link in links[:max_pages]:
        if not web.allowed(link):  # the page's own robots.txt leaves this one out, such as a form to apply
            continue
        found = web.fetch(link)
        # One that passes is worth a second try, whatever the others say
        if found.refused in {Refusal.ROBOTS, *web.FOR_NOW} and closed not in web.FOR_NOW:
            closed = found.refused
        postings = job_postings(found.body or "")
        # A job can be there once for each of its places
        alone = len({(str(p.get("title")), str(p.get("description"))) for p in postings}) == 1
        read = partial(only_job if alone else posting_job, page_url=link, company=company, answered=found.url)
        jobs += sources.read_each(postings, read)
    if closed:
        raise sources.SourceDownError(url, jobs, closed)
    return jobs
