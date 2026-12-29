#!/usr/bin/env python3
"""Проверка переносов при приёме перевода и правок без запросов к моделям."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from booktrans import build, pipeline as P


def quiet(*args, **kwargs):
    pass


def agent(*answers):
    stub = Mock(model="stub")
    stub.run.side_effect = [(text, dict(model="stub", cost_usd=0)) for text in answers]
    return stub


class Breaks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = tmp.name
        self.bid = "s01.b0001"
        self.block = dict(id=self.bid, kind="verse", text="First<br>Second<br>Third")
        self.chunks = P.make_chunks([self.block])

    def test_count_per_block(self):
        for mark in ("P", "V"):
            for old, new in [("A<br>B", "X Y"), ("A B", "X<br>Y"), ("A<br>B", "X<br>Y<br>Z")]:
                with self.subTest(mark=mark, old=old, new=new), self.assertRaisesRegex(ValueError, "b1"):
                    P._parse_translate(f"[[[{mark} b1]]]{new}", ["b1"], {"b1": old})
        # Первый блок верен, общее число то же, но перенос сменил блок.
        src = {"b0": "OK", "b1": "A<br>B", "b2": "C D"}
        with self.assertRaisesRegex(ValueError, "b1"):
            P._parse_translate("[[[P b0]]]OK\n[[[P b1]]]X Y\n[[[V b2]]]Z<br>W", list(src), src)

    def test_markup(self):
        text = "<a1>One</a1><BR/><b>Two</b>[^1]"
        reply = f"[[[P b1]]]{text}\n[[[NOTE b1 term]]]\nTERM: Two\nTEXT: Explanation"
        result, _ = P._parse_translate(reply, ["b1"], {"b1": "<a1>A</a1><br>B"})
        self.assertEqual(result["b1"], "<a1>One</a1><br><b>Two</b>[^1]")

    def test_retry_and_epub(self):
        stub = agent("[[[V s01.b0001]]]One Two<br>Three",
                     "[[[V s01.b0001]]]<i>One</i><BR />Two<br/>Three")
        P.translate(self.work, self.chunks, stub, "", "", 2, quiet)
        self.assertEqual(stub.run.call_count, 2)
        first, retry = [call.args[1] for call in stub.run.call_args_list]
        reason = retry.removeprefix(first)
        self.assertIn(self.bid, reason)
        self.assertIn("<br>", reason)
        self.assertRegex(reason, r"\b2\b.*\b1\b")
        self.assertEqual(P.all_translations(self.work)[0],
                         {self.bid: "<i>One</i><br>Two<br>Three"})
        path = str(Path(self.work) / "sample.epub")
        build.build_book(self.work, dict(title="Sample"), [self.block], None, path, quiet)
        with ZipFile(path) as z:
            body = "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".xhtml"))
        self.assertEqual(body.count("<i>One</i><br/>Two<br/>Three"), 1)

    def test_exhausted(self):
        stub = agent(*["[[[V s01.b0001]]]One Two Three"] * 2)
        with patch("booktrans.pipeline.time.sleep"):
            P.translate(self.work, self.chunks, stub, "", "", 2, quiet)
        self.assertEqual(stub.run.call_count, 2)
        self.assertEqual(P.all_translations(self.work)[0], {})

    def test_truncation_first(self):
        with self.assertRaises(P.Truncated):
            P._parse_translate("[[[V b1]]]X", ["b1"], {"b1": "A<br>" + "B" * 500})

    def revision_chunks(self, draft):
        blocks = [self.block, dict(id="s01.b0002", kind="p", text="Other")]
        P._save(self.work + "/tr/0001.json", dict(index=1, tr={self.bid: draft, "s01.b0002": "Keep"}))
        return P.make_chunks(blocks)

    def test_edit(self):
        # В оригинале два переноса, в имеющемся переводе один.
        chunks = self.revision_chunks("One<br>Two")
        editor = agent("[[[V s01.b0001]]]One Two", "[[[V s01.b0001]]]Edited<BR/>Two")
        P.edit(self.work, chunks, editor, "", "", 2, quiet)
        self.assertEqual(P.all_translations(self.work)[0], {self.bid: "Edited<br>Two", "s01.b0002": "Keep"})

    def test_verify(self):
        # Сверщику передан отредактированный вариант, а не черновик.
        chunks = self.revision_chunks("One Two")
        P._save(self.work + "/ed/0001.json", dict(index=1, notes="", edits={
            self.bid: dict(old="One Two", new="Edited<br>Two")}))
        verifier = agent(*(f"[[[VERDICT {self.bid} translation]]] Fix\n"
                           f"[[[P {self.bid}]]]{text}[[[/P {self.bid}]]]"
                           for text in ("X<br>Y<br>Z", "Checked<br />Two")))
        P.verify(self.work, chunks, verifier, "", "", 2, quiet, full=True)
        self.assertEqual(P.all_translations(self.work)[0], {self.bid: "Checked<br>Two", "s01.b0002": "Keep"})

    def test_regrow(self):
        blocks = [dict(id=i, kind="verse", text="A<br>" + "B" * 80) for i in ("b1", "b2")]
        stub = agent("[[[V b1]]]" + "X" * 80 + "\n[[[V b2]]]Y<BR/>" + "Z" * 80)
        result, count = P._regrow(stub, "", "", blocks, {"b1": "A<br>B", "b2": "C<br>D"}, 1, quiet)
        self.assertEqual(result, {"b1": "A<br>B", "b2": "Y<br>" + "Z" * 80})
        self.assertEqual(count, 1)

    def test_regrow_markers(self):
        verse, prose, table = "Line<br>" + "A" * 70, "C" * 70, "Cell | " + "B" * 70
        blocks = [dict(id="v", kind="verse", text=verse), dict(id="p", kind="p", text=prose),
                  dict(id="t", kind="table", text=table), dict(id="ok", kind="p", text="Keep")]
        # Переспрос идёт в порядке ответа, который отличается от порядка оригинала.
        draft = {"t": "X | Y", "ok": "Keep", "v": "X<br>Y", "p": "Z"}
        expected = f"[[[T t]]]\n{table}\n\n[[[V v]]]\n{verse}\n\n[[[P p]]]\n{prose}"
        stub = agent(expected)
        P._regrow(stub, "", "", blocks, draft, 1, quiet)
        prompt = stub.run.call_args.args[1]
        self.assertEqual(prompt[prompt.index("[[["):], expected)

    def test_canon(self):
        blocks = [self.block, dict(id="s01.b0002", kind="verse", text="Fourth<br>Last")]
        state = dict(sum={}, terms={})
        P.verse_learn(state, blocks, {self.bid: "Broken", "s01.b0002": "Known<BR/>End"})
        P._save(self.work + "/state.json", state, stamp=False)
        stub = agent("[[[V s01.b0001]]]One<br>Two<br>Three\n[[[V s01.b0002]]]New<br>End")
        P.translate(self.work, P.make_chunks(blocks), stub, "", "", 1, quiet)
        prompt = stub.run.call_args.args[1]
        self.assertIn("[[[V s01.b0002]]]\nFourth<br>Last", prompt)
        self.assertIn("[[[V s01.b0002]]]\nKnown<br>End", prompt)
        self.assertNotIn("Broken", prompt)
        self.assertEqual(P.all_translations(self.work)[0],
                         {self.bid: "One<br>Two<br>Three", "s01.b0002": "Known<br>End"})


if __name__ == "__main__":
    unittest.main()
