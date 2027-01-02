"""Tests for pdf_properties.py: a PDF names you and not a browser, and its pages stay as they were."""

from __future__ import annotations

import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

from rolecrawl import fonts, pdf_pages, pdf_properties, render, theme

from .support import CFG, browser_or_skip

PDFS = Path(__file__).parent / "pdfs"
CHROMIUM = sorted(PDFS.glob("chromium-*.pdf"))
DC = "{http://purl.org/dc/elements/1.1/}"
NAMES = {f"{DC}title": "title", f"{DC}creator": "author", "{http://www.aiim.org/pdfua/ns/id/}part": "PDF/UA"}


SAID = b"/NonStruct <</MCID 0 >>BDC\nBT\n<0024> Tj\nET\nEMC\n"  # a page's words, as Chromium paints and tags them


def laid_out(*things: bytes) -> bytes:
    """A PDF file of these objects, numbered from 1: first the properties, then the catalogue."""
    out, table = bytearray(b"%PDF-1.4\n%\xd3\xeb\xe9\xe1\n"), b"0000000000 65535 f \n"
    for n, thing in enumerate(things, 1):
        table += b"%010d 00000 n \n" % len(out)
        out += b"%d 0 obj\n%s\nendobj\n" % (n, thing)
    size, start = len(things) + 1, len(out)
    out += b"xref\n0 %d\n%strailer\n<</Size %d\n/Root 2 0 R\n/Info 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (
        size,
        table,
        size,
        start,
    )
    return bytes(out)


def small(info: bytes, link: bytes = b"", painted: bytes = SAID, elements: tuple[bytes, ...] = ()) -> bytes:
    """A PDF of one page as Chromium lays one out, with these properties and this link's address.

    The page paints `painted`. `elements` are those of its structure, from object 10 on, and the first holds the rest.
    """
    content = zlib.compress(painted)
    return laid_out(
        b"<<" + info + b">>",
        b"<</Type /Catalog\n/Pages 3 0 R\n/StructTreeRoot 8 0 R>>",
        b"<</Type /Pages\n/Count 1\n/Kids [4 0 R]>>",
        b"<</Type /Page\n/Parent 3 0 R\n/Annots [5 0 R]\n/Contents 7 0 R\n/StructParents 0>>",
        b"<</Type /Annot\n/Subtype /Link\n/A <</Type /Action\n/S /URI\n/URI "
        + (link or b"(https://a.example)")
        + b">>>>",
        b"<</Length 27>>\nstream\n/URI (not a link) >> endobj \nendstream",
        b"<</Filter /FlateDecode\n/Length %d>> stream\n%s\nendstream" % (len(content), content),
        b"<</Type /StructTreeRoot\n/K 10 0 R\n/ParentTreeNextKey 1\n/ParentTree 9 0 R>>",
        b"<</Type /ParentTree\n/Nums [0 10 0 R]>>",
        *(elements or (element(b"Document", 8, b"0"),)),
    )


def element(kind: bytes, parent: int, holds: bytes, more: bytes = b"") -> bytes:
    """An element of a PDF's structure, as Chromium writes one."""
    return b"<</Type /StructElem\n/S /%s%s\n/P %d 0 R\n/K %s>>" % (kind, more, parent, holds)


def structure(data: bytes) -> dict[int, tuple[str, list[int], int]]:
    """The elements of a PDF's structure by number: what each is, the elements in it, and the one it says it is in."""
    found = {}
    for n, whole in pdf_properties._objects(data)[0].items():
        if b"/StructElem" in whole:
            thing = re.sub(rb"\([^)]*\)", b"", whole)
            kind, above = re.search(rb"/S /(\w+)", thing), re.search(rb"/P (\d+) 0 R", thing)
            inside = re.search(rb"/K (.*?)>>\s*endobj|/K (\[[^\]]*\])", thing, re.DOTALL)
            assert kind
            assert above
            assert inside
            held = re.sub(rb"<<.*?>>", b"", inside[1] or inside[2], flags=re.DOTALL)
            found[n] = (kind[1].decode(), [int(c) for c in re.findall(rb"(\d+) 0 R", held)], int(above[1]))
    return found


def metadata(data: bytes) -> dict[str, str]:
    """What a PDF's metadata says, by the name of each element: its title, its author and the mark of PDF/UA."""
    found = re.search(rb"/Subtype /XML\n/Length (\d+)>>\nstream\n(.*?)\nendstream", data, re.DOTALL)
    assert found
    assert int(found[1]) == len(found[2])
    said = {}
    for element in ET.fromstring(found[2]).iter():  # noqa: S314 - written by the code under test
        words = "".join(element.itertext()).strip()
        if words and element.tag in NAMES:
            said[NAMES[element.tag]] = words
    return said


def link_texts(data: bytes) -> list[str]:
    return [bytes.fromhex(t.decode()).decode("utf-16") for t in re.findall(rb"/Contents <([0-9A-F]+)>", data)]


class Properties(unittest.TestCase):
    def test_a_pdf_names_you_and_no_browser(self) -> None:
        self.assertTrue(CHROMIUM)
        for pdf in CHROMIUM:
            with self.subTest(pdf.name):
                self.assertIn(b"HeadlessChrome", pdf.read_bytes())
                data = pdf_properties.finished(pdf.read_bytes(), "Zoë O'Brien & Co")
                self.assertNotIn(b"HeadlessChrome", data)
                self.assertNotIn(b"/Creator", data)
                self.assertIn(b"/Author <" + "\ufeffZoë O'Brien & Co".encode("utf-16-be").hex().upper().encode(), data)
                said = metadata(data)
                self.assertEqual(said["author"], "Zoë O'Brien & Co")
                self.assertTrue(said["title"])

    def test_its_pages_and_fonts_are_as_they_were_and_its_table_is_right(self) -> None:
        for pdf in CHROMIUM:
            with self.subTest(pdf.name), tempfile.TemporaryDirectory() as tmp:
                done = Path(tmp) / "a.pdf"
                done.write_bytes(pdf.read_bytes())
                self.assertTrue(pdf_properties.finish(done, "Alex Example"))
                self.assertEqual(pdf_pages.page_count(done), pdf_pages.page_count(pdf))
                self.assertEqual(fonts.printed(done), fonts.printed(pdf))
                self.assertEqual(pdf_pages.last_page_used(str(done)), pdf_pages.last_page_used(str(pdf)))
                before, _ = pdf_properties._objects(pdf.read_bytes())
                after, _ = pdf_properties._objects(done.read_bytes())  # which reads each object where the table says
                added = [thing for n, thing in after.items() if n not in before]
                self.assertEqual(sum(b"/Type /Metadata" in thing for thing in added), 1)
                self.assertTrue(all(b"/Metadata" in thing or b"/S /LBody" in thing for thing in added))
                streams = [n for n, thing in before.items() if b"stream" in thing]
                self.assertEqual([after[n] for n in streams], [before[n] for n in streams])

    def test_a_link_says_where_it_goes(self) -> None:
        for address, said in (
            (b"(mailto:alex@example.org)", "alex@example.org"),
            (b"(https://alex.example/)", "alex.example"),
            (b"(https://alex.example/my%20work\\(1\\))", "alex.example/my work(1)"),
            (b"(tel:+441134960142)", "+441134960142"),
            (b"(https://alex.example/Contents/1)", "alex.example/Contents/1"),
        ):
            with self.subTest(said):
                data = pdf_properties.finished(small(b"/Title (CV)", address), "Alex")
                self.assertEqual(link_texts(data), [said])
                self.assertIn(b"/URI (not a link) >> endobj ", data)

    def test_a_title_in_any_writing_is_kept(self) -> None:
        hexadecimal = b"/Title <" + "\ufeffZoë, CV (株式会社)".encode("utf-16-be").hex().encode() + b">"
        for info, title in (
            (hexadecimal, "Zoë, CV (株式会社)"),
            (b"/Title (Alex, CV \\(Tom \\& Co\\)\\041)", "Alex, CV (Tom & Co)!"),
            (b"/Producer (Skia)", ""),
        ):
            with self.subTest(title):
                data = pdf_properties.finished(small(info), "Alex")
                self.assertEqual(metadata(data).get("title", ""), title)
                self.assertIn(info, data)

    def test_the_mark_of_an_accessible_pdf_is_only_for_a_page_like_those_that_a_checker_passed(self) -> None:
        top = f'<html lang="en"><head><title>CV</title><style>{theme.MARK.format("clear")}</style></head>'
        plain = f"{top}<h1>Alex</h1><h2>Work</h2><h3>Engineer</h3><h2>More</h2>"
        for page, follows in (
            (plain, True),
            (f'{plain}<img class="logo" src="a.svg" alt="Alex">', True),
            (f'{plain}<img class="logo" src="a.svg" alt="">', False),
            (plain.replace(' lang="en"', ""), False),
            (plain.replace('"en"', '" "'), False),
            (plain.replace("<title>CV</title>", ""), False),
            (plain.replace("<title>CV</title>", "<title> </title>"), False),
            (f'{plain}<img src="chart.png" alt="A chart">', False),
            (f"{plain}<h4>Skipped</h4>", False),
            (plain.replace("h1", "h2"), False),
            (f"{plain}<table><tr><td>1</td></tr></table>", False),
            (f"{plain}<figure><p>1</p></figure>", False),
            (f"{plain}<pre>1</pre>", False),
            (plain.replace(theme.MARK.format("clear"), "h1 { color: teal }"), False),
            ("", False),
        ):
            with self.subTest(page[-60:]):
                self.assertEqual(pdf_properties.follows(page), follows)

    def test_a_link_that_cannot_be_described_takes_the_mark_away(self) -> None:
        for link, marked in ((b"", 1), (b"null", 0)):
            for accessible in (True, False):
                data = pdf_properties.finished(small(b"/Title (CV)", link), "Alex", accessible)
                self.assertEqual(metadata(data).get("PDF/UA"), "1" if marked and accessible else None)

    def test_what_a_list_item_says_is_in_a_body_beside_its_bullet(self) -> None:
        link = b"[16 0 R <</Type /OBJR\n/Obj 5 0 R\n/Pg 4 0 R>>]"
        page = small(
            b"/Title (CV)",
            elements=(
                element(b"Document", 8, b"[11 0 R 27 0 R]"),
                element(b"L", 10, b"[12 0 R 17 0 R 19 0 R 21 0 R 23 0 R]\n/A [<</O /List\n/ListNumbering /Disc>>]"),
                element(b"LI", 11, b"[13 0 R 14 0 R 15 0 R 24 0 R]"),  # a bullet, words, a link and a list
                element(b"Lbl", 12, b"0"),
                element(b"NonStruct", 12, b"1"),
                element(b"Link", 12, link),
                element(b"NonStruct", 15, b"2"),
                element(b"LI", 11, b"18 0 R"),  # no bullet
                element(b"NonStruct", 17, b"3"),
                element(b"LI", 11, b"20 0 R"),  # nothing but a bullet
                element(b"Lbl", 19, b"4"),
                element(b"LI", 11, b"[5 <</Type /MCR\n/Pg 4 0 R\n/MCID 6>> 22 0 R]", b"\n/Pg 4 0 R"),  # a background
                element(b"NonStruct", 21, b"7", b"\n/Alt (/P 21 0 R /K [9 0 R])"),
                element(b"LI", 11, b"8"),  # words of its own
                element(b"L", 12, b"[25 0 R]"),
                element(b"LI", 24, b"[26 0 R]"),
                element(b"Lbl", 25, b"9"),
                element(b"P", 10, b"10"),
            ),
        )
        data = pdf_properties.finished(page, "Alex", accessible=True)
        found = structure(data)
        for n, (kind, inside, _) in found.items():
            for child in inside:
                self.assertEqual(found[child][2], n, f"{child} says that it is in another than {n}")
            if kind == "LI":
                self.assertLessEqual({found[child][0] for child in inside}, {"Lbl", "LBody"})
        said = {n: [(found[child][0], found[child][1]) for child in found[n][1]] for n in (12, 17, 19, 21, 23)}
        self.assertEqual(said[12], [("Lbl", []), ("LBody", [14, 15, 24])])
        self.assertEqual(said[17], [("LBody", [18])])
        self.assertEqual(said[19], [("Lbl", [])])
        self.assertEqual(said[21], [("LBody", [22])])
        self.assertEqual(said[23], [])
        before, after = (pdf_properties._objects(d)[0] for d in (page, data))
        self.assertIn(b"/K [5 <</Type /MCR\n/Pg 4 0 R\n/MCID 6>> ", after[21])
        self.assertIn(b"/Alt (/P 21 0 R /K [9 0 R])", after[22])
        for n in (4, 7, 9, 10, 11, 13, 16, 19, 20, 23, 25, 26, 27):  # with the page and the table that leads back to it
            self.assertEqual(after[n], before[n], n)
        self.assertEqual(metadata(data)["PDF/UA"], "1")

    def test_a_list_that_has_bodies_is_left_alone(self) -> None:
        elements = (
            element(b"L", 8, b"[11 0 R]"),
            element(b"LI", 10, b"[12 0 R 13 0 R]"),
            element(b"Lbl", 11, b"0"),
            element(b"LBody", 11, b"1"),
        )
        page = small(b"/Title (CV)", elements=elements)
        self.assertEqual(structure(pdf_properties.finished(page, "Alex")), structure(page))

    def test_an_item_whose_words_say_they_are_elsewhere_leaves_the_pdf_as_it_is(self) -> None:
        elements = (element(b"LI", 8, b"11 0 R"), element(b"NonStruct", 9, b"0"))
        with self.assertRaisesRegex(ValueError, "which item"):
            pdf_properties.finished(small(b"/Title (CV)", elements=elements), "Alex")

    def test_bold_and_slanted_words_have_a_role_that_the_standard_knows(self) -> None:
        for kinds, roles in (
            ((b"Strong", b"Em"), b"/RoleMap <</Em /Span\n/Strong /Span>>"),
            ((b"Strong",), b"/RoleMap <</Strong /Span>>"),
            ((b"P",), b""),
        ):
            with self.subTest(kinds):
                top = element(b"Document", 8, b"[%s]" % b" ".join(b"%d 0 R" % n for n, _ in enumerate(kinds, 11)))
                page = small(b"/Title (CV)", elements=(top, *(element(kind, 10, b"0") for kind in kinds)))
                data = pdf_properties.finished(page, "Alex")
                self.assertIn(roles, pdf_properties._objects(data)[0][8])
                self.assertEqual(b"/RoleMap" in data, bool(roles))
        page = small(b"/Title (CV)", elements=(element(b"Em", 8, b"0"),))
        named = page.replace(b"/ParentTreeNextKey 1", b"/RoleMap <</Em /P>> ")
        self.assertEqual(len(named), len(page))  # so each object is still where the table says
        data = pdf_properties.finished(named, "Alex", accessible=True)
        self.assertEqual(re.findall(rb"/RoleMap.*", data), [b"/RoleMap <</Em /P>> "])
        self.assertNotIn("PDF/UA", metadata(data))

    def test_a_list_that_holds_more_than_items_takes_the_mark_away(self) -> None:
        for kind, marked in ((b"LI", True), (b"L", True), (b"P", False), (b"NonStruct", False)):
            with self.subTest(kind):
                elements = (element(b"L", 8, b"[11 0 R]"), element(kind, 10, b"0"))
                data = pdf_properties.finished(small(b"/Title (CV)", elements=elements), "Alex", accessible=True)
                self.assertEqual("PDF/UA" in metadata(data), marked)

    def test_the_mark_is_only_for_a_pdf_that_paints_nothing_outside_its_structure(self) -> None:
        fill = b"0 0 741 981 re\nf\n"
        for why, painted, marked in (
            ("words with a tag", SAID, True),
            ("nothing", b"", True),
            ("a colour behind the page", b"q\n/G3 gs\n" + fill + b"Q\n" + SAID, False),
            ("a colour that is said to be one", b"/Artifact BMC\n" + fill + b"EMC\n" + SAID, True),
            ("a part that ends before it starts", b"EMC\n" + fill, False),
            ("a part that never ends", SAID + b"/P <</MCID 1>> BDC\n", False),
            ("a picture within the page", b"BI /W 1 /H 1 ID x EI\n" + SAID, False),
            ("a part in a part", b"/P <</MCID 0>> BDC\n/Span BMC\nEMC\n" + fill + b"EMC\n", True),
            ("words after a part", SAID + b"BT\n[<0024>] TJ\nET\n", False),
            ("a place to paint in", b"0 0 9 9 re\nW* n\n" + SAID, True),
            ("letters that look like an order", b"(a f S \\) Do) pop\n/f gs\n" + SAID, True),
        ):
            with self.subTest(why):
                data = pdf_properties.finished(small(b"/Title (CV)", painted=painted), "Alex", accessible=True)
                self.assertEqual(metadata(data).get("PDF/UA"), "1" if marked else None)
        whole = small(b"/Title (CV)")
        for why, page in (
            ("no structure", whole.replace(b"/StructTreeRoot 8", b"/StructTreeRook 8")),
            ("no page that it knows", whole.replace(b"/Type /Page\n", b"/Kind /Page\n")),
            ("content that is cut short", whole.replace(zlib.compress(SAID)[-4:] + b"\nendstream", b"\nendstream    ")),
            ("content of another kind", whole.replace(b"/FlateDecode", b"/OtherDecode")),
            ("content that is damaged", whole.replace(zlib.compress(SAID)[:4], b"\0\0\0\0")),
            ("content in parts", whole.replace(b"/Contents 7 0 R\n", b"/Contents[7 0 R]")),
        ):
            with self.subTest(why):
                self.assertEqual(len(page), len(whole))  # so each object is still where the table says
                self.assertNotEqual(page, whole)
                self.assertNotIn("PDF/UA", metadata(pdf_properties.finished(page, "Alex", accessible=True)))

    def test_with_no_name_given_no_author_is_invented(self) -> None:
        data = pdf_properties.finished(small(b"/Title (CV)"), "")
        self.assertNotIn(b"/Author", data)
        self.assertNotIn("author", metadata(data))

    def test_a_pdf_it_cannot_follow_is_left_as_it_is(self) -> None:
        plain = small(b"/Title (CV)")
        done = pdf_properties.finished(plain, "Alex")
        for why, data in (
            ("object streams", (PDFS / "object-streams.pdf").read_bytes()),
            ("no PDF", b"no PDF"),
            ("cut short", plain[:-60]),
            ("a table that is wrong", plain.replace(b"%PDF-1.4\n", b"%PDF-1.4\n\n")),
            ("changed since it was printed", plain.replace(b"/Size 11", b"/Size 11\n/Prev 10")),
            ("metadata already", done),
        ):
            with self.subTest(why), tempfile.TemporaryDirectory() as tmp:
                pdf = Path(tmp) / "a.pdf"
                pdf.write_bytes(data)
                self.assertFalse(pdf_properties.finish(pdf, "Alex"))
                self.assertEqual(pdf.read_bytes(), data)


class PrintedForReal(unittest.TestCase):
    def test_what_is_printed_has_your_name_and_only_a_theme_has_the_mark(self) -> None:
        browser_or_skip(self)
        body = '<h1>Alex</h1><p><a href="mailto:alex@example.org">Write to me</a></p><h2>Work</h2><p>Some.</p>'
        body += '<ul><li><strong>Led</strong> a team</li><li>See <a href="https://alex.example">my work</a></li></ul>'
        with tempfile.TemporaryDirectory() as tmp:
            master = Path(tmp) / "Master CV.html"
            for look, css in (("theme", ""), ("own styles", "<style>h1 { color: teal }</style>")):
                with self.subTest(look):
                    page = f'<!doctype html><html lang="en"><head><title>Alex, CV</title>{css}</head><body>{body}</body></html>'
                    master.write_text(page, encoding="utf-8")
                    cfg = CFG | {
                        "master_cv_path": master,
                        "secrets_file": "",
                        "applicant_name": "Alex Example",
                        "look_set": (),
                    }
                    cv = Path(tmp) / "cv.html"
                    cv.write_text(theme.dressed(page, cfg, page), encoding="utf-8")
                    data = render.to_pdf(cv, cfg).read_bytes()
                    self.assertNotIn(b"HeadlessChrome", data)
                    self.assertEqual(link_texts(data), ["alex@example.org", "alex.example"])
                    found = structure(data)
                    items = [[found[c][0] for c in inside] for kind, inside, _ in found.values() if kind == "LI"]
                    self.assertEqual(items, [["Lbl", "LBody"]] * 2)
                    self.assertTrue(all(found[c][2] == n for n, (_, inside, _) in found.items() for c in inside))
                    self.assertIn(b"/RoleMap <</Strong /Span>>", data)
                    said = metadata(data)
                    self.assertEqual(said["title"], "Alex, CV")
                    self.assertEqual(said.get("PDF/UA"), "1" if look == "theme" else None)
