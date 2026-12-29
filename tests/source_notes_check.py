"""Проверка адресов и содержимого авторских примечаний при полной сборке."""
import copy
import json
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from booktrans import build, extract, output

FORMATS = ("html", "epub", "md")
URL = "https://example.org/page?a=1&b=2#n1"


def source(root, fmt):
    path = root / ("input." + fmt)
    if fmt == "fb2":
        path.write_text("""<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0"
          xmlns:l="http://www.w3.org/1999/xlink"><body><section>
          <p>Paragraph <a type="note" l:href="#ref">1</a></p></section></body>
          <body name="notes"><section id="ref"><p>Original</p></section></body>
          </FictionBook>""", encoding="utf8")
    else:
        with ZipFile(path, "w") as z:
            z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf"/></rootfiles></container>')
            z.writestr("book.opf", """<package xmlns="http://www.idpf.org/2007/opf"><metadata/>
              <manifest><item id="c" href="c.xhtml" media-type="application/xhtml+xml"/></manifest>
              <spine><itemref idref="c"/></spine></package>""")
            z.writestr("c.xhtml", """<html xmlns="http://www.w3.org/1999/xhtml"
              xmlns:epub="http://www.idpf.org/2007/ops"><body>
              <p>Paragraph <a epub:type="noteref" href="#ref">1</a></p>
              <aside epub:type="footnote" id="ref"><p>Original</p></aside></body></html>""")
    return extract.read_book(str(path))[1]


def assemble(work, dest, blocks, **meta):
    log = []
    before = copy.deepcopy(blocks)
    build.build_book(str(work), dict(title="Test", **meta), blocks, None, str(dest), log.append)
    assert before == blocks
    return read_output(dest), log


def read_output(dest):
    fmt = dest.suffix[1:]
    if fmt == "epub":
        with ZipFile(dest) as z:
            docs = {Path(k).name: z.read(k).decode() for k in z.namelist()
                    if k.endswith((".xhtml", ".opf", ".ncx"))}
        for doc in docs.values():
            ET.fromstring(doc)
        return docs
    s = dest.read_text(encoding="utf8")
    if fmt == "fb2":
        ET.fromstring(s)
    return {fmt: s}


def render(root, blocks, fmt, notes=None, **meta):
    work = root / "work"
    work.mkdir(exist_ok=True)
    tr = {b["id"]: b["text"].replace("Original", "<i>Translated</i> & end")
          .replace("Source", "Target") for b in blocks}
    with patch.object(build, "all_translations", return_value=(tr, 0)), \
            patch.object(build, "all_notes", return_value=copy.deepcopy(notes or {})):
        return assemble(work, root / ("output." + fmt), blocks, target_lang="ru", **meta)


class Links(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.ids = []
        self.refs = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "a" and "href" in attrs:
            self.refs.append(attrs["href"])


class Notes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_direct_writers(self):
        # До поддержки авторских сносок эти сборщики брали номера из notes.
        items = [("p", "Body", "p", None, None, None)]
        notes = {"p": {"text": "Explanation"}}
        legacy = dict(note_seq=[("n1", 1, "Source", True), ("n2", 2, "Explanation", False)],
                      nid={"p": "n2"})
        for fmt in FORMATS:
            for extra in ({}, legacy):
                with self.subTest(fmt=fmt, legacy=bool(extra)):
                    dest = self.root / ("book." + fmt)
                    output.WRITERS["." + fmt](str(dest), {"title": "Test"}, items, notes,
                                              {}, "Note: ", **extra)
                    s = "".join(read_output(dest).values())
                    self.assertEqual(s.count("Note: Explanation"), 1)
                    self.assertNotIn("Source", s)
                    if fmt == "md":
                        self.assertIn("Body[^1]", s)
                        self.assertIn("[^1]: Note: Explanation", s)
                    else:
                        prefix = "notes.xhtml" if fmt == "epub" else ""
                        self.assertIn(f'href="{prefix}#n1"', s)
                        self.assertIn('<li id="n1">Note: Explanation', s)
                        if fmt == "html":
                            self.assertIn('id="r1"', s)
                            self.assertIn('href="#r1"', s)

    def test_import(self):
        for src in ("epub", "fb2"):
            blocks = source(self.root, src)
            self.assertEqual([b["kind"] for b in blocks], ["p", "note"], blocks)
            for fmt in FORMATS:
                with self.subTest(src=src, fmt=fmt):
                    docs, _ = render(self.root, blocks, fmt)
                    s = "".join(docs.values())
                    self.assertEqual((s.count("Translated"), s.count('id="n1"'),
                                      s.count("notes.xhtml#n1" if fmt == "epub" else "#n1")),
                                     (1, 1, 1))
                    self.assertIn("*Translated* & end" if fmt == "md" else
                                  "<i>Translated</i> &amp; end", s)
                    self.assertNotIn("Original", s)
                    if fmt == "epub":
                        self.check_package(docs)
                    if fmt != "md":
                        self.assertIn('<li id="n1"><i>Translated</i>', s)


    def test_heading_only(self):
        blocks = [dict(id="h", kind="title", text="Title <a1>see</a1>", links=["#key"]),
                  dict(id="sub", kind="subtitle", text="Return <a1>here</a1>", links=["#h"]),
                  dict(id="a", kind="note", note_id="key", text="Body")]
        for fmt in FORMATS:
            docs, _ = render(self.root, blocks, fmt)
            name, chapter = next((k, s) for k, s in docs.items() if "Return" in s)
            if fmt == "md":
                self.assertIn("[see](#n1)", chapter)
                self.assertIn("[here](#h)", chapter)
            else:
                prefix = name if fmt == "epub" else ""
                self.assertIn(f'href="{prefix}#h">here</a>', chapter)
                self.assertIn('href="notes.xhtml#n1">see' if prefix else 'href="#n1">see', chapter)
            self.assertEqual("".join(docs.values()).count("Body"), 1)

    def test_positions(self):
        for kind in ("title", "subtitle", "verse", "note"):
            for fmt in FORMATS + (("fb2",) if kind == "note" else ()):
                with self.subTest(kind=kind, fmt=fmt):
                    blocks = [dict(kind=kind, id="b", text="Source <a1>site</a1>", links=[URL])]
                    docs, _ = render(self.root, blocks, fmt)
                    self.assertIn(URL if fmt == "md" else URL.replace("&", "&amp;"),
                                  "".join(docs.values()))

    def test_destinations(self):
        blocks = [dict(id="p", kind="p", text="Pair <a1>1</a1> <a2>1</a2>",
                       links=["#alpha", "#beta"]),
                  dict(id="a", kind="note", note_id="alpha", text="First"),
                  dict(id="b", kind="note", note_id="beta", text="Second")]
        for fmt in FORMATS:
            docs, _ = render(self.root, blocks, fmt)
            s = "".join(docs.values())

            def check(doc):
                prefix = "notes.xhtml" if fmt == "epub" else ""
                self.assertEqual(re.findall(r'(?:href="|\()((?:notes\.xhtml)?#n\d+)["\)]', doc),
                                 [prefix + "#n1", prefix + "#n2"])
                for i, body in enumerate(("First", "Second"), 1):
                    self.assertEqual(doc.count(f'id="n{i}"'), 1)
                    start = f'<a id="n{i}"></a>[{i}] ' if fmt == "md" else f'<li id="n{i}">'
                    self.assertIn(start + body, doc)

            check(s)
            for broken in (s.replace("#n1", "", 1), s + '<a id="n2"></a>',
                           s.replace("#n1", "#tmp").replace("#n2", "#n1").replace("#tmp", "#n2"),
                           s.replace("First", "tmp").replace("Second", "First").replace("tmp", "Second")):
                with self.assertRaises(AssertionError):
                    check(broken)

    def test_translation_on_source_note(self):
        blocks = [dict(id="p", kind="p", text="See <a1>1</a1>", links=["#ref"]),
                  dict(id="a", kind="note", note_id="ref", text="Original")]
        folder = self.root / "tr"
        folder.mkdir()
        for with_note in (True, False):
            notes = [dict(block="a", kind="term", term="Alpha", text="Explanation")]
            data = dict(index=1, tr={"p": blocks[0]["text"], "a": "Alpha[^7] end"},
                        footnotes=notes if with_note else [])
            (folder / "0001.json").write_text(json.dumps(data), encoding="utf8")
            for fmt in FORMATS:
                with self.subTest(fmt=fmt, with_note=with_note):
                    docs, _ = assemble(self.root, self.root / ("book." + fmt), blocks)
                    s = docs["notes.xhtml" if fmt == "epub" else fmt]
                    self.assertEqual(s.count("Explanation"), int(with_note))
                    if not with_note:
                        self.assertIn("Alpha end", s)
                    elif fmt == "md":
                        self.assertIn("Alpha[^2] end", s)
                        self.assertRegex(s, r"\[\^2\]: .*Explanation")
                    else:
                        self.assertRegex(s, r'Alpha<sup><a href="(?:notes.xhtml)?#n2"[^>]*>\[2\]</a></sup> end')
                        self.assertRegex(s, r'<li id="n2">[^<]*Explanation')
                        if fmt == "html":
                            self.assertIn('id="r2"', s)
                            self.assertIn('href="#r2"', s)

    def test_dropped_term(self):
        blocks = [dict(id="d", kind="p", text="Alpha", drop=True),
                  dict(id="p", kind="p", text="See <a1>1</a1>", links=["#ref"]),
                  dict(id="a", kind="note", note_id="ref", text="Alpha")]
        folder = self.root / "tr"
        folder.mkdir()
        data = dict(index=1, tr={"d": "Alpha", "p": blocks[1]["text"], "a": "Alpha[^1]"},
                    footnotes=[dict(block="d", kind="term", term="Alpha", text="Excluded"),
                               dict(block="a", kind="term", term="Alpha", text="Included")])
        (folder / "0001.json").write_text(json.dumps(data), encoding="utf8")
        for fmt in FORMATS:
            with self.subTest(fmt=fmt):
                docs, _ = assemble(self.root, self.root / ("book." + fmt), blocks)
                s = "".join(v for k, v in docs.items() if fmt != "epub" or k.endswith(".xhtml"))
                self.assertNotIn("Excluded", s)
                self.assertEqual(s.count("Included"), 1)
                self.assertIn("Alpha[^2]" if fmt == "md" else 'id="n2"', s)

    def test_fb2_verse_lines(self):
        blocks = [dict(id="v", kind="verse", text="<i>Source<br>Second</i>")]
        docs, _ = render(self.root, blocks, "fb2")
        lines = ET.fromstring(docs["fb2"]).findall(".//{*}stanza/{*}v")
        self.assertEqual([v.findtext("{*}emphasis") for v in lines], ["Target", "Second"])

    def test_fb2_verse_explanation(self):
        blocks = [dict(id="v", kind="verse", text="First<br><a1>Source end</a1><br>Last",
                       links=[URL])]
        notes = {"v": dict(text="Explanation", terms=["Target"])}
        docs, _ = render(self.root, blocks, "fb2", notes, bilingual=True)
        root = ET.fromstring(docs["fb2"])
        lines = root.findall(".//{*}stanza/{*}v")
        self.assertEqual(len(root.findall(".//{*}v//{*}a[@type='note']")), 1)
        self.assertEqual(["".join(v.itertext()) for v in lines],
                         ["First", "Source end", "Last", "First", "Target end[1]", "Last"])
        self.assertEqual([v.get("id") for v in lines], ["v", None, None, None, None, None])
        links = lines[4].findall("{*}emphasis/{*}a")
        href = "{http://www.w3.org/1999/xlink}href"
        self.assertEqual([a.get(href) for a in links], [URL, "#n1"])
        self.assertEqual(links[1].get("type"), "note")
        self.assertIn("Explanation", "".join(root.find(".//{*}section[@id='n1']").itertext()))

    def test_verse_explanation(self):
        blocks = [dict(id="v", kind="verse", text="Source end<br>Last")]
        for fmt, mark in (("html", '<sup><a href="#n1"'), ("epub", '<sup><a href="notes.xhtml#n1"'),
                          ("md", "[^1]"), ("txt", " [1]"), ("tex", r"\footnote{")):
            for term, word, bilingual in (("Target", "Target", False), ("Target", "Target", True),
                                          ("Missing", "Last", False)):
                with self.subTest(fmt=fmt, term=term, bilingual=bilingual):
                    notes = {"v": dict(text="Explanation", terms=[term])}
                    docs, _ = render(self.root, blocks, fmt, notes, bilingual=bilingual)
                    s = "".join(docs.values())
                    self.assertEqual(s.count(word + mark), 1)
                    self.assertEqual(s.count("Explanation"), 1)

    def test_verse_explanation_after_link(self):
        blocks = [dict(id="v", kind="verse", text="<a1>Source[^7] end</a1><br>Last", links=[URL])]
        notes = {"v": dict(text="Explanation", terms=["Last"])}
        for fmt in FORMATS:
            for bilingual in (False, True):
                with self.subTest(fmt=fmt, bilingual=bilingual):
                    docs, _ = render(self.root, blocks, fmt, notes, bilingual=bilingual)
                    s = "".join(docs.values())
                    href = URL.replace("&", "&amp;")
                    marked = (f"[Target end]({URL})[^1]" if fmt == "md" else
                              f'<a href="{href}">Target end</a><sup>')
                    self.assertEqual(s.count(marked), 1)
                    self.assertEqual(s.count("Explanation"), 1)
                    self.assertEqual(s.count("Source end"), int(bilingual))
                    self.assertNotIn("[^7]", s)

    def test_paragraph_explanation_after_link(self):
        blocks = [dict(id="p", kind="p", text="See <a1>1[^7]</a1> end", links=["#ref"]),
                  dict(id="a", kind="note", note_id="ref", text="Alpha")]
        for fmt in FORMATS:
            with self.subTest(fmt=fmt):
                docs, _ = render(self.root, blocks, fmt, {"p": dict(text="Explanation")})
                s = "".join(docs.values())
                if fmt == "md":
                    self.assertIn("See [2](#n2)[^1] end", s)
                else:
                    prefix = "notes.xhtml" if fmt == "epub" else ""
                    self.assertIn(f'See <a href="{prefix}#n2">2</a><sup><a href="{prefix}#n1"', s)
                    self.assertIn("[1]</a></sup> end", s)

    def test_explanation_after_link(self):
        blocks = [dict(id="a", kind="note", text="<a1>Alpha[^7]</a1> end", links=[URL])]
        for fmt in FORMATS:
            docs, _ = render(self.root, blocks, fmt, {"a": dict(text="Explanation")},
                             pdf_note_pass=dict(linked=1, pending=0))
            s = "".join(docs.values())
            self.assertEqual(s.count("Explanation"), 1)
            if fmt == "md":
                self.assertIn(f'[Alpha]({URL})<a href="#translation-note-1">[+1]</a> end', s)
            else:
                self.assertIn("Alpha</a><sup>", s)
                self.assertIn("[+1]</a></sup> end", s)

    def test_formatted_labels(self):
        blocks = [dict(id="p", kind="p", text="See <a1><sup>9</sup></a1> <a2><i>9</i></a2>",
                       links=["#ref", "#ref"]),
                  dict(id="a", kind="note", note_id="ref", text="Site <a1>https://example.org</a1>",
                       links=[URL])]
        for fmt in (*FORMATS, "fb2"):
            with self.subTest(fmt=fmt):
                docs, _ = render(self.root, blocks, fmt)
                s = "".join(docs.values())
                self.assertNotIn('href="https://example.org"', s)
                if fmt != "fb2":
                    self.assertIn("<sup>1</sup>", s)
                    self.assertIn("*1*" if fmt == "md" else "<i>1</i>", s)

    def test_excluded(self):
        blocks = [dict(id="p", kind="p", text="See <a1>old</a1>", links=["#n1"]),
                  dict(id="a", kind="note", note_id="n1", text="Excluded", drop=True)]
        for fmt in (*FORMATS, "fb2"):
            with self.subTest(fmt=fmt):
                docs, _ = render(self.root, blocks, fmt, {"p": dict(text="Added")})
                s = "".join(docs.values())
                self.assertIn("See old", s)
                self.assertNotIn("Excluded", s)

    def test_duplicate(self):
        for fmt in (*FORMATS, "fb2"):
            for drop in (False, True):
                with self.subTest(fmt=fmt, drop=drop):
                    blocks = [dict(id="p", kind="p", text="Source <a1>word</a1>", links=["#n1"]),
                              dict(id="a", kind="note", text="Alpha", note_id="n1", drop=drop),
                              dict(id="b", kind="note", text="Beta", note_id="n1")]
                    notes = {"p": dict(text="Added", source_only=True)}
                    docs, log = render(self.root, blocks, fmt, notes)
                    self.assertEqual(docs, render(self.root, blocks, fmt, notes)[0])
                    s = "".join(docs.values())
                    self.assertEqual(any("Неоднознач" in l or "Ambiguous" in l for l in log), not drop)
                    self.assertEqual(s.count("Alpha"), int(not drop))
                    self.assertEqual(s.count("Beta"), 1)
                    self.assertEqual(s.count("Added"), 1)
                    if fmt == "md":
                        self.assertIn("[^1]: Added", s)
                        self.assertIn("[^1]", s.split("Target")[1].splitlines()[0])
                    else:
                        self.assertEqual(s.count('#n1"'), 1)
                        self.assertRegex(s, 'id="n1">(?:<title><p>1</p></title><p>)?Added')
                    if drop:
                        self.assertIn("#n2", s)
                        self.assertNotIn('id="n3"', s)
                    else:
                        self.assertIn("Target word", s)
                        self.assertLess(s.index("Alpha"), s.index("Beta"))

    def test_notes(self):
        blocks = [
            dict(id="h", kind="title", text="Source <a1>heading</a1>", links=["#n1"]),
            dict(id="p", kind="p", text="Pair <a1>1</a1> <a2>1</a2> <a3>again</a3>",
                 links=["part.xhtml#n1", "#other", "#n1"]),
            dict(id="a", kind="note", note_id="n1", text="Alpha <a1>forward</a1>",
                 links=["#other"]),
            dict(id="t", kind="p", text="Term <a1>local</a1> <a2>cite</a2>", links=["#h", "#n1"]),
            dict(id="b", kind="note", note_id="other",
                 text="Beta <a1>back</a1> <a2>section</a2> <a3>site</a3>",
                 links=["#n1", "#only", URL]),
            dict(id="only", kind="title", text="Destination"),
            dict(id="sub", kind="subtitle", text="Source <a1>sub</a1>", links=["#h"]),
            dict(id="v", kind="verse", text="Source <a1>line</a1> <a2>web</a2>",
                 links=["#n1", URL]),
        ]
        for fmt in (*FORMATS, "fb2"):
            for separate in (False, True):
                with self.subTest(fmt=fmt, separate=separate):
                    docs, _ = render(self.root, blocks, fmt, {"t": dict(text="Added")},
                                     bilingual=True, pdf_note_pass=dict(linked=int(separate), pending=0))
                    s = "".join(docs.values())
                    for body in ("Alpha", "Beta", "Added"):
                        self.assertEqual(s.count(body), 1)
                    for anchor, body in (("n1", "Alpha"), ("n3", "Beta")):
                        self.assertRegex(s, f'id="{anchor}"[^>]*>(?:</a>|<title><p>[0-9]+</p></title><p>)?(?:\\[\\d+\\] )?{body}')
                    for anchor in ("n1", "n3", "only"):
                        self.assertEqual(s.count(f'id="{anchor}"'), 1)
                    self.assertIn("Примечания", s)
                    self.assertIn("[+1]" if separate else ("[^2]" if fmt == "md" else "[2]"), s)
                    prefix = "notes.xhtml" if fmt == "epub" else ""
                    chapter = next(k for k, v in docs.items() if 'id="only"' in v) if prefix else ""
                    def link(label, url):
                        if fmt == "md":
                            return f"[{label}]({url})"
                        attr = 'l:href' if fmt == 'fb2' else 'href'
                        return f'<a {attr}="' + url.replace("&", "&amp;") + '">' + label + '</a>'
                    for label, url in (("forward", prefix+"#n3"), ("back", prefix+"#n1"),
                                       ("section", chapter+"#only"), ("site", URL)):
                        self.assertIn(link(label, url), docs.get("notes.xhtml", s))
                    if fmt == "fb2":
                        continue
                    self.assertEqual(s.count(link("web", URL)), 2)
                    for label in ("heading", "line", "again", "cite"):
                        self.assertEqual(s.count(link(label, prefix+"#n1")), 2)
                    pair = "Pair " + link("1", prefix + "#n1") + " " + link("3", prefix + "#n3")
                    self.assertEqual(s.count(pair), 2)
                    if fmt == "html":
                        page = Links(s)
                        self.assertEqual(len(page.ids), len(set(page.ids)))
                        self.assertTrue(all(u[1:] in page.ids for u in page.refs if u.startswith("#")))
                        self.assertIn('href="#n2"', s)
                        self.assertIn('href="#r1"' if separate else 'href="#r2"', s)
                    if fmt == "epub":
                        self.check_package(docs)
                    if fmt == "md":
                        self.assertIn('id="translation-note-1"' if separate else '[^2]: ', s)
                        self.assertIn('# <a id="h"></a>', s)
                        self.assertNotIn("    Source", s)
                        try:
                            import mistune
                        except ImportError:
                            continue
                        md = mistune.create_markdown(escape=False, plugins=["footnotes"])
                        html = md(s)
                        self.assertRegex(html, r'<h1><a id="h"></a>Source <a href="#n1">heading</a>')
                        self.assertNotIn("<pre>", html)
                        self.assertEqual(html.count('<a href="#n1">line</a>'), 2)
                        page = Links(html)
                        self.assertTrue(all(u[1:] in page.ids for u in page.refs if u.startswith("#")))

    def check_package(self, docs):
        opf = ET.fromstring(docs["content.opf"])
        ids = [e.get("id") for e in opf.findall(".//{*}item") if e.get("href") == "notes.xhtml"]
        self.assertEqual(len(ids), 1)
        self.assertEqual([e.get("idref") for e in opf.findall(".//{*}itemref")].count(ids[0]), 1)
        for key in ("nav.xhtml", "toc.ncx"):
            self.assertEqual(docs[key].count("notes.xhtml"), 1)
            self.assertNotIn("&lt;a1", docs[key])


if __name__ == "__main__":
    unittest.main()
