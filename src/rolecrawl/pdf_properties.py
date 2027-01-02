"""What a PDF says of itself: whose it is, its title, where each link goes, and what its lists and bold words are.

A browser writes its own name and version where a program looks for what made the document, no author, and links
that a screen reader can only read out as "link". Its lists and bold words are not tagged as the standard has them.
This writes the file again with those put right, and every page as it was. It reads only the plain PDF that Chromium
writes. Any other, or one it does not follow, is left as it is.

The parts are named in PDF 32000-1:2008: 14.3.3 has the author and the title, 14.3.2 the same as metadata, 12.5.2 a
link's `Contents`, 14.8.4.3.3 the parts of a list, and 14.7.3 the map of roles. PDF/UA-1 (ISO 14289-1) asks for all
but the author, and for a mark that the document follows it.
"""

from __future__ import annotations

import html
import itertools
import re
import zlib
from pathlib import Path
from urllib.parse import unquote

from . import fonts, theme

START = re.compile(rb"startxref\s+(\d+)\s+%%EOF\s*\Z")
TABLE = re.compile(rb"xref\s+0 (\d+)\s+((?:\d{10} \d{5} [nf][ \r\n]{2})+)trailer\s*(<<.*?>>)\s*startxref", re.DOTALL)
STRING = rb"(\((?:\\.|[^\\()])*+\)|<[0-9A-Fa-f\s]*>)"  # in brackets with escapes, or in hexadecimal
MADE_BY = re.compile(rb"\s*/(?:Creator|Author)\s*" + STRING, re.DOTALL)
TITLE = re.compile(rb"/Title\s*" + STRING, re.DOTALL)
ADDRESS = re.compile(rb"/URI\s*(\((?:\\.|[^\\()])*+\))", re.DOTALL)
LINK = re.compile(rb"\d+ 0 obj\s*<<\s*/Type /Annot\s*/Subtype /Link\b")
KIND = re.compile(rb"\d+ 0 obj\s*<<\s*/Type /StructElem\s*/S /([^\s/<>\[\]()]+)")
CHILDREN = re.compile(rb"/K\s*(\[.*?\]|\d+ 0 R\b)", re.DOTALL)
CHILD = re.compile(rb"<<.*?>>|(\d+) 0 R\b|\d+", re.DOTALL)  # another element, by its number, or something on the page
TREE = re.compile(rb"/StructTreeRoot\s+(\d+) 0 R\b")
# The names that Chromium gives to elements and PDF 1.7 does not have, each with the standard one that it stands for.
ROLES = {b"Em": b"Span", b"Strong": b"Span"}
PAGE = re.compile(rb"\d+ 0 obj\s*<<\s*/Type /Page\b")
# In a page's content: where a tagged part starts and ends, and each operator that paints something
PAINTING = re.compile(rb"(?<![\w/*])(?:(BDC|BMC)|(EMC)|[fbB]\*?|[FSs'\"]|sh|Do|BI|T[jJ])(?![\w*])")
ESCAPE = re.compile(rb"\\([0-7]{1,3}|\r\n|.)", re.DOTALL)
ESCAPED = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f", b"\n": b"", b"\r": b"", b"\r\n": b""}
UNREADABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")  # what XML cannot hold
METADATA = """\
<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{title}</rdf:li></rdf:Alt></dc:title>
{author}</rdf:Description>{mark}
</rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""
AUTHOR = "<dc:creator><rdf:Seq><rdf:li>{}</rdf:li></rdf:Seq></dc:creator>\n"
MARK = """
<rdf:Description rdf:about="" xmlns:pdfuaid="http://www.aiim.org/pdfua/ns/id/">
<pdfuaid:part>1</pdfuaid:part>
</rdf:Description>"""
# The elements of the pages whose prints a checker passed: the CVs and the letter it comes with, in each theme. Beside
# them, those that only set words apart. Any other, such as a table, may need more than a program can judge.
TRIED = frozenset((
    "html", "head", "meta", "title", "style", "link", "body", "header", "div", "img", "h1", "h2", "h3", "p",
    "ul", "li", "dl", "dt", "dd", "a", "br", "time", "span", "b", "em", "i", "small", "strong"
))  # fmt: skip
TITLED = re.compile(r"(?i)<title\b[^>]*>\s*[^\s<]")


def follows(page: str) -> bool:
    """Whether a page may be marked as PDF/UA-1, which is a promise that a program checks only in part.

    Only one in a theme, whose prints a checker passed. It says its language and its title, and has no element that
    the themes were not tried with, no image but your logo and photo, and no heading that skips a level.
    """
    if not theme.MARKED.search(page) or not TITLED.search(page):
        return False
    elements = fonts.Page(page).elements
    levels = [int(e.tag[1]) for e in elements if re.fullmatch("h[1-6]", e.tag)]
    pictures = [e for e in elements if e.tag == "img"]
    return (
        any(e.tag == "html" and e.attributes.get("lang", "").strip() for e in elements)
        and levels[:1] == [1]
        and all(below - above <= 1 for above, below in itertools.pairwise(levels))
        and all(e.tag in TRIED for e in elements)
        and all({"logo", "photo"} & e.classes and e.attributes.get("alt") for e in pictures)
    )


def _text(string: bytes) -> str:
    """A PDF's string as text (7.9.2)."""
    if string.startswith(b"<"):
        digits = re.sub(rb"\s", b"", string[1:-1])
        raw = bytes.fromhex((digits + b"0" * (len(digits) % 2)).decode())
    else:
        raw = ESCAPE.sub(
            lambda m: bytes([int(m[1], 8) & 255]) if m[1][:1].isdigit() else ESCAPED.get(m[1], m[1]), string[1:-1]
        )
    if raw.startswith((b"\xfe\xff", b"\xff\xfe")):
        return raw.decode("utf-16")
    return raw.decode("latin-1")


def _string(text: str) -> bytes:
    """Text as a PDF's string, in hexadecimal, so that nothing in it needs an escape."""
    return b"<" + ("\ufeff" + text).encode("utf-16-be").hex().upper().encode() + b">"


def _with(thing: bytes, entry: bytes) -> bytes:
    """An object with one more entry in its dictionary."""
    at = thing.rindex(b">>")
    return thing[:at] + b"\n" + entry + thing[at:]


def _objects(data: bytes) -> tuple[dict[int, bytes], bytes]:
    """The objects of a PDF by number, in the order of the file, and its trailer. A ValueError when it is not plain."""
    start = START.search(data)
    table = TABLE.match(data, int(start[1])) if start else None
    if not start or not table or b"/Prev" in table[3] or b"/Encrypt" in table[3]:
        raise ValueError("not a PDF with one plain table of its objects")
    entries = [table[2][i : i + 20].split() for i in range(0, len(table[2]), 20)]
    places = sorted((int(at), n) for n, (at, _, kind) in enumerate(entries) if kind == b"n")
    ends = [at for at, _ in places[1:]] + [int(start[1])]
    objects = {n: data[at:end] for (at, n), end in zip(places, ends, strict=True)}
    if any(not thing.startswith(b"%d 0 obj" % n) or b"endobj" not in thing[-12:] for n, thing in objects.items()):
        raise ValueError("an object is not where the table says")
    return objects, table[3]


def _without_strings(thing: bytes) -> bytes:
    """An object with each of its strings blank and as long as it was, so that no word in one is taken for a key."""
    return re.sub(STRING, lambda m: b" " * len(m[0]), thing)


def _kind(thing: bytes) -> bytes:
    """What an element of the structure is, such as LI, or b"" for any other object."""
    found = KIND.match(thing)
    return found[1] if found else b""


def _give_lists_bodies(objects: dict[int, bytes]) -> None:
    """Put what each list item says in an element of its own, LBody, as the standard has it beside the bullet, Lbl.

    Chromium has the two side by side in the item. Only elements move. What is painted for the item itself, such as its
    background, stays in it, so the table that leads from the page to the structure stays right.
    """
    for n, item in list(objects.items()):
        children = CHILDREN.search(_without_strings(item)) if _kind(item) == b"LI" else None
        if not children:
            continue
        parts = list(CHILD.finditer(children[1]))
        moved = [int(p[1]) for p in parts if p[1] and _kind(objects[int(p[1])]) not in (b"Lbl", b"LBody")]
        if not moved:
            continue
        body = max(objects) + 1
        for child in moved:
            above = list(re.finditer(rb"/P %d 0 R\b" % n, _without_strings(objects[child])))
            if len(above) != 1:
                raise ValueError("an element of a list does not say which item it is in")
            start, end = above[0].span()
            objects[child] = b"%s/P %d 0 R%s" % (objects[child][:start], body, objects[child][end:])
        kept = [p[0] for p in parts if not p[1] or int(p[1]) not in moved]
        kept.insert(parts.index(next(p for p in parts if p[1] and int(p[1]) == moved[0])), b"%d 0 R" % body)
        start, end = children.span()
        objects[n] = b"%s/K [%s]%s" % (item[:start], b" ".join(kept), item[end:])
        objects[body] = b"%d 0 obj\n<</Type /StructElem\n/S /LBody\n/P %d 0 R\n/K [%s]>>\nendobj\n" % (
            body,
            n,
            b" ".join(b"%d 0 R" % child for child in moved),
        )


def _only_items_in_lists(objects: dict[int, bytes]) -> bool:
    """Whether each list holds nothing but items, as the standard asks. A <p> right inside a <ul> is no item."""
    for thing in objects.values():
        held = CHILDREN.search(_without_strings(thing)) if _kind(thing) == b"L" else None
        inside = [int(p[1]) for p in CHILD.finditer(held[1]) if p[1]] if held else []
        if any(_kind(objects[n]) not in (b"L", b"LI", b"Caption") for n in inside):
            return False
    return True


def _name_roles(objects: dict[int, bytes], tree: int) -> bool:
    """Say which standard element each of Chromium's own names stands for. Returns whether each now has one."""
    used = sorted(ROLES.keys() & {_kind(thing) for thing in objects.values()})
    if b"/RoleMap" in objects[tree]:
        return not used  # what another map says of them is not read
    if used:
        roles = b"\n".join(b"/%s /%s" % (name, ROLES[name]) for name in used)
        objects[tree] = _with(objects[tree], b"/RoleMap <<" + roles + b">>")
    return True


def _painted(objects: dict[int, bytes], page: bytes) -> bytes | None:
    """What a page paints, without the letters, or None when it is not as Chromium writes it."""
    content = re.search(rb"/Contents (\d+) 0 R\b", page)
    thing = objects[int(content[1])] if content else b""
    packed = re.search(rb"/FlateDecode\b.*?\bstream\r?\n(.*)endstream", thing, re.DOTALL)
    unpack = zlib.decompressobj()
    try:
        said = unpack.decompress(packed[1]) if packed else b""
    except zlib.error:  # None says so to who asked, and the PDF gets no mark
        return None
    return _without_strings(said) if unpack.eof else None


def _all_tagged(objects: dict[int, bytes]) -> bool:
    """Whether all that the pages paint is in their structure. The background of a whole page, for one, is not.

    False as well when that cannot be told.
    """
    pages = [_painted(objects, thing) for thing in objects.values() if PAGE.match(thing)]
    for painted in pages:
        inside = 0  # how many tagged parts are open
        for part in PAINTING.finditer(painted or b""):
            inside += bool(part[1]) - bool(part[2])
            if inside < 0 or not (part[1] or part[2] or inside):
                return False
        if painted is None or inside:
            return False
    return bool(pages)


def finished(data: bytes, author: str, accessible: bool = False) -> bytes:
    """A PDF from Chromium with its author, its title as metadata, what each link goes to, and its lists put right.

    `accessible` marks it as a PDF/UA-1 document, when each of its links could be described, its lists hold only
    items, and all that it paints is in its structure. A ValueError when it cannot be read, or has metadata already.
    """
    objects, trailer = _objects(data)
    number = {name: re.search(rb"/%s\s+(\d+) 0 R" % name, trailer) for name in (b"Root", b"Info")}
    if not (root := number[b"Root"]) or not (info := number[b"Info"]):
        raise ValueError("no catalogue or no properties")
    about, catalogue = int(info[1]), int(root[1])
    if b"/Metadata" in objects[catalogue]:
        raise ValueError("it has metadata already")
    head = data[: data.index(b"%d 0 obj" % next(iter(objects)))]
    if tree := TREE.search(objects[catalogue]):
        _give_lists_bodies(objects)
        named_all = _name_roles(objects, int(tree[1]))
        accessible = accessible and named_all and _only_items_in_lists(objects) and _all_tagged(objects)
    else:
        accessible = False
    named = TITLE.search(objects[about])
    title = UNREADABLE.sub("", _text(named[1])) if named else ""
    objects[about] = MADE_BY.sub(b"", objects[about])
    if author := UNREADABLE.sub("", author):
        objects[about] = _with(objects[about], b"/Author " + _string(author))
    for n, thing in objects.items():
        if not LINK.match(thing) or b"/Contents" in ADDRESS.sub(b"", thing):  # an address may have that word in it
            continue
        if address := ADDRESS.search(thing):
            where = re.sub(r"(?i)^(?:mailto:|tel:|https?://)", "", unquote(_text(address[1]))).rstrip("/")
            objects[n] = _with(thing, b"/Contents " + _string(where))
        else:  # to another place in the document, which has no address to give
            accessible = False
    said = METADATA.format(
        title=html.escape(title),
        author=AUTHOR.format(html.escape(author)) if author else "",
        mark=MARK if accessible else "",
    )
    xmp, new = said.encode(), max(objects) + 1
    objects[catalogue] = _with(objects[catalogue], b"/Metadata %d 0 R" % new)
    objects[new] = b"%d 0 obj\n<</Type /Metadata\n/Subtype /XML\n/Length %d>>\nstream\n%s\nendstream\nendobj\n" % (
        new,
        len(xmp),
        xmp,
    )
    return _file(head, objects, trailer)


def _file(head: bytes, objects: dict[int, bytes], trailer: bytes) -> bytes:
    """A PDF file of these objects, with a table that says where each is."""
    out, where = bytearray(head), {}
    for n, thing in objects.items():
        where[n] = len(out)
        out += thing
    size, start = max(objects) + 1, len(out)
    rows = [b"%010d 00000 n \n" % where[n] if n in where else b"0000000000 65535 f \n" for n in range(size)]
    out += b"xref\n0 %d\n%s" % (size, b"".join(rows))
    out += b"trailer\n%s\nstartxref\n%d\n%%%%EOF\n" % (re.sub(rb"/Size \d+", b"/Size %d" % size, trailer), start)
    return bytes(out)


def finish(pdf: Path, author: str, accessible: bool = False) -> bool:
    """Put right what a PDF says of itself, or leave it exactly as the browser wrote it. Returns whether it did."""
    try:
        pdf.write_bytes(finished(pdf.read_bytes(), author, accessible))
    except (ValueError, KeyError):
        return False
    return True
