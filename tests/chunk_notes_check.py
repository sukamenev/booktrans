"""Проверки пояснений после смены нарезки."""
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from booktrans import build, pipeline as P


def quiet(*args, **kwargs):
    pass


def note(bid, text, term="Name", kind="term"):
    return dict(block=bid, kind=kind, term=term, text=text)


class ChunkNotes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = tmp.name
        self.blocks = [dict(id=k, kind="p", text="Name " + k * 2 + " word" * 29) for k in "ab"]

    def put(self, index, tr, *notes, saved=1):
        path = Path(self.work) / f"ru/tr/{index:04d}.json"
        P._save(str(path), dict(index=index, saved=saved, model="stub", tr=tr, footnotes=notes),
                keep=False, stamp=False)

    def translate(self, target, only, *notes, ext="html", version="new"):
        chunks = P.make_chunks(self.blocks, target)
        agent = Mock(model="stub")

        def reply(system, prompt, image=None):
            ids = re.findall(r"\[\[\[P (\w+)\]\]\]", prompt)
            out = "".join(f"[[[P {k}]]]\nName {k} {version} " + "word " * 29 + "\n" for k in ids)
            for n in notes:
                if n["block"] in ids:
                    out += "[[[NOTE {block} {kind}]]]\nTERM: {term}\nTEXT: {text}\n".format(**n)
            return out + "[[[META]]]\nSUMMARY: Test", dict(model="stub", cost_usd=0)

        agent.run.side_effect = reply
        result = P.translate(self.work, chunks, agent, "", "", 1, quiet, only=only, to="ru")
        self.assertEqual(agent.run.call_count, len(only or []))
        self.assertEqual(result, (agent.run.call_count, 0 if only else len(chunks), False))
        path = Path(self.work) / ("result." + ext)
        build.build_book(self.work, dict(title="Sample", target_lang="ru"), self.blocks, None, str(path), quiet)
        return path.read_text(encoding="utf-8")

    def test_retranslate(self):
        text = self.translate(100, [1], note("a", "Remove"), note("b", "Keep", "word"), note("b", "More", "new"))
        self.assertIn("Remove", text)
        text = self.translate(30, [1])
        self.assertNotIn("Remove", text)
        self.assertEqual(text.count("Keep"), 1)
        self.assertEqual(text.count("More"), 1)
        text = self.translate(30, [2], note("b", "Fresh"), version="fresh")
        self.assertNotIn("Keep", text)
        self.assertNotIn("More", text)
        self.assertEqual(text.count("Fresh"), 1)
        self.assertIn("Fresh", self.translate(30, [1]))
        self.assertEqual(P.all_translations(self.work, "ru")[0]["b"], "Name b fresh" + " word" * 29)
        self.assertNotIn("Fresh", self.translate(30, [2]))

    def test_repeated_term(self):
        self.assertIn("Later", self.translate(100, [1], note("b", "Later")))
        text = self.translate(30, [1], note("a", "Earlier"))
        self.assertEqual(text.count("Earlier"), 1)
        self.assertNotIn("Later", text)
        self.assertEqual(self.translate(30, [1]).count("Later"), 1)

    def test_removed_block(self):
        self.translate(100, [1], note("b", "Removed"), note("b", "Orphan", "word"))
        self.blocks.pop()
        text = self.translate(30, [1], note("a", "Visible"), ext="txt")
        self.assertEqual(text.count("Visible"), 1)
        self.assertNotIn("Removed", text)
        self.assertNotIn("Orphan", text)

    def test_move_and_resume(self):
        self.put(2, {"a": "Old"}, note("a", "Stale"))
        text = self.translate(30, [1, 2], note("a", "Fresh"))
        self.assertIn("Fresh", text)
        self.assertNotIn("Stale", text)
        tr = P.all_translations(self.work, "ru")[0]
        self.assertEqual(tr, {k: "Name " + k + " new" + " word" * 29 for k in "ab"})
        self.translate(30, None)

    def test_moved_source(self):
        def qa_log():
            lines = []
            build.qa(self.work, self.blocks, lines.append, to="ru")
            return "\n".join(lines)

        self.put(2, {"b": "Old"}, note("b", "Source b0001.", kind="source"))
        warning = build.lang.T("qa7_note", 1)
        self.assertIn(warning, qa_log())
        self.put(1, {"b": "New"}, saved=2)
        self.assertNotIn(warning, qa_log())
        self.assertEqual(P.all_notes(self.work, {"b": 0}, "ru"), {})
        log = []
        build.sources_report(self.work, log.append, to="ru")
        self.assertEqual(log, [])

    def test_source_order(self):
        self.blocks.reverse()
        self.blocks.insert(0, dict(id="h", kind="title", text="Chapter"))
        self.put(1, dict.fromkeys("abc", "word"), note("c", "Removed", kind="source"),
                 note("a", "Later", kind="source"), note("b", "First", kind="source"))
        _, details = build.details_lines(self.work, build.lang.book_strings("ru"), self.blocks, "ru")
        self.assertIn("— First", details)
        log = []
        build.sources_report(self.work, log.append, to="ru", blocks=self.blocks)
        for lines in (details, log):
            self.assertIn("First", "\n".join(lines))
            self.assertNotIn("Removed", "\n".join(lines))
            self.assertNotIn("Later", "\n".join(lines))

    def test_independent_note(self):
        for stamp in (1, 2):
            self.put(1, {"b": "word"}, note("b", "Fresh"), saved=stamp)
            self.put(2, {}, note("b", "Independent"), note("b", "Separate", "extra"), saved=3 - stamp)
            text = P.all_notes(self.work, {"b": 0}, "ru")["b"]["text"]
            self.assertIn("Fresh", text)
            self.assertIn("Separate", text)
            self.assertNotIn("Independent", text)


if __name__ == "__main__":
    unittest.main()
