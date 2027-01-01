#!/usr/bin/env python3
"""Позиционные номера FB2 до первого заголовка и после него."""
import json
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from booktrans import build, extract, pipeline as P  # noqa: E402

FB = extract.FB
XL = "http://www.w3.org/1999/xlink"
LINES = [f"Verse{i}" for i in range(1, 5)]
PARAS = [f"Para{i}" + " word" * 16 for i in range(1, 23)]


def translated(text):
    return (text.replace("Verse", "Строка").replace("Para", "Абзац")
            .replace(" word", " слово").replace("Note", "Сноска"))


class Stub:
    model = "stub"
    calls = 0

    def run(self, system, prompt, image=None):
        self.calls += 1
        rows = re.findall(r"(\[\[\[[PVT] [^\]]+\]\]\])\n([^\n]+)", prompt)
        body = "".join(f"{tag}\n{translated(text)}\n" for tag, text in rows)
        return body + "[[[META]]]\nSUMMARY: ok\n", {"model": self.model, "cost_usd": 0}


def book(path, first=False, note=False):
    head = "<title><p>First</p></title>" if first else ""
    lines = LINES.copy()
    notes = ""
    if note:
        lines[0] = '<emphasis>Verse1</emphasis><a type="note" l:href="#n">[1]</a>'
        notes = '<body name="notes"><section id="n"><p>Note</p></section></body>'
    verse = "".join(f"<v>{line}</v>" for line in lines)
    prose = "".join(f"<p>{p}</p>" for p in PARAS)
    path.write_text(
        f'<FictionBook xmlns="{FB[1:-1]}" xmlns:l="{XL}"><body>'
        f'<section>{head}<poem><stanza>{verse}</stanza></poem></section>'
        f'<section><title><p>Next</p></title>{prose}</section>'
        f'</body>{notes}</FictionBook>', encoding="utf-8")
    return extract.read_book(str(path))[1]


def translate(work, blocks, agent):
    P.translate(work, P.make_chunks(blocks, 800), agent, "", "", 1, lambda *a, **kw: None)


class BlockIds(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = tmp.name
        self.path = Path(self.work) / "input.fb2"

    def test_internal_links(self):
        # Первые три позиции вступления раньше совпадали с первой главой.
        self.path.write_text(
            f'<FictionBook xmlns="{FB[1:-1]}" xmlns:l="{XL}"><body>'
            '<section><p>A</p><p>B</p><p>C</p><p id="s01.b0004">Intro</p></section>'
            '<section><title><p>First</p></title>'
            '<p id="s01.b0002"><a l:href="#s02.b0002">Next</a></p>'
            '<p><a l:href="#s01.b0004">Back</a></p></section>'
            '<section><title><p>Second</p></title><p id="s02.b0002">End</p>'
            '<p><a l:href="#s01.b0002">First chapter</a>'
            '<a type="note" l:href="#s00.b0004">[1]</a></p></section>'
            '</body><body name="notes"><section id="s00.b0004"><p>Note</p></section>'
            '</body></FictionBook>', encoding="utf-8")
        blocks = extract.read_book(str(self.path))[1]
        dest = self.path.with_suffix(".out.fb2")
        build.build_book(self.work, {}, blocks, None, str(dest), lambda *a: None, partial=True)
        root = ET.parse(dest)
        body = root.find(FB + "body")
        note, = (a for a in body.iter(FB + "a") if a.get("type") == "note")
        ref = note.get(f"{{{XL}}}href")
        section, = root.findall(f".//{FB}section[@id='{ref[1:]}']")
        self.assertEqual(section.findtext(FB + "p"), "Note")
        for label, expected in (("Next", "End"), ("Back", "Intro"), ("First chapter", "Next")):
            with self.subTest(label=label):
                link, = (a for a in body.iter(FB + "a") if a.text == label)
                target = link.get(f"{{{XL}}}href")
                paragraph, = body.findall(f".//{FB}p[@id='{target[1:]}']")
                self.assertEqual("".join(paragraph.itertext()), expected)
        self.assertEqual([b["id"] for b in blocks[4:-1]],
                         ["s01.b0001", "s01.b0002", "s01.b0003", "s02.b0001", "s02.b0002", "s02.b0003"])

    def test_positions(self):
        blocks = book(self.path)
        self.assertEqual([b["kind"] for b in blocks],
                         ["break"] + ["verse"] * 4 + ["break", "title"] + ["p"] * 22)
        self.assertEqual([b["text"] for b in P.translatable(blocks)], LINES + PARAS)
        self.assertEqual((len({b["id"] for b in blocks}),
                          len({b["id"] for b in P.translatable(blocks)})), (29, 26))

    def test_headings(self):
        blocks = book(self.path, first=True)
        self.assertEqual([b["id"] for b in blocks],
                         [f"s01.b{i:04d}" for i in range(1, 8)] +
                         [f"s02.b{i:04d}" for i in range(1, 24)])
        for heads in (False, True):
            title = "<title><p>Title</p></title>" if heads else ""
            self.path.write_text(
                f'<FictionBook xmlns="{FB[1:-1]}"><body><section><p>A</p></section>'
                f'<section>{title}<p>B</p></section><section>{title}<p>C</p></section>'
                '</body></FictionBook>', encoding="utf-8")
            blocks = extract.read_book(str(self.path))[1]
            self.assertEqual(blocks, extract.read_book(str(self.path))[1])
            ids = [b["id"] for b in blocks]
            if heads:
                self.assertEqual(len(set(ids)), 5)
            else:
                self.assertEqual(ids, ["s01.b0001", "s01.b0002", "s01.b0003"])

    def check_book(self, first=False, note=False):
        blocks = book(self.path, first, note)
        agent = Stub()
        translate(self.work, blocks, agent)
        heads = {"First": "Начало", "Next": "Глава"}
        (self.path.parent / "headings.json").write_text(json.dumps(heads), encoding="utf-8")
        dest = self.path.parent / "output.fb2"
        for partial in (False, True):
            with self.subTest(partial=partial):
                build.build_book(self.work, {}, blocks, None, str(dest), lambda *a: None, partial=partial)
                root = ET.parse(dest)
                body = root.find(FB + "body")
                verses = list(body.iter(FB + "v"))
                lines = [translated(s) for s in LINES]
                if note:
                    lines[0] += "[1]"
                    self.assertEqual(verses[0].findtext(FB + "emphasis"), "Строка1")
                    link, = verses[0].iter(FB + "a")
                    target = link.get(f"{{{XL}}}href")
                    self.assertTrue(target.startswith("#"))
                    section, = root.findall(f".//{FB}section[@id='{target[1:]}']")
                    self.assertEqual(section.findtext(FB + "p"), "Сноска")
                self.assertEqual(["".join(v.itertext()) for v in verses], lines)
                sections = body.findall(FB + "section")
                chapter = next(s for s in sections if s.find(".//" + FB + "v") is not None)
                prose = sections[sections.index(chapter) + 1]
                self.assertEqual(chapter.findtext(f"{FB}title/{FB}p"), "Начало" if first else None)
                self.assertEqual(prose.findtext(f"{FB}title/{FB}p"), "Глава")
                self.assertEqual(["".join(p.itertext()) for p in prose.findall(FB + "p")],
                                 [translated(p) for p in PARAS])
                self.assertEqual(len(list(prose.iter(FB + "a"))), 0)
        expected = {b["id"]: translated(b["text"]) for b in P.translatable(blocks)}
        self.assertEqual(len(expected), 26 + note)
        self.assertEqual(P.all_translations(self.work)[0], expected)
        calls = agent.calls
        reread = extract.read_book(str(self.path))[1]
        P.reanchor(self.work, reread, "", lambda *a: None)
        translate(self.work, reread, agent)
        self.assertEqual(agent.calls, calls)
        self.assertEqual(P.all_translations(self.work)[0], expected)

    def test_late_title(self):
        self.check_book()

    def test_two_titles(self):
        self.check_book(first=True)

    def test_note(self):
        self.check_book(note=True)


if __name__ == "__main__":
    unittest.main(testRunner=unittest.TextTestRunner(stream=sys.stdout))
