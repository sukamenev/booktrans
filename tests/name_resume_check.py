#!/usr/bin/env python3
"""Возобновление полной сверки после исправления имён из справочника."""
import json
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


BID = "s01.b0001"
FIX = f"[[[P {BID}]]]\nАнна пришла.\n[[[/P {BID}]]]"
SINGLE = f"[[[VERDICT {BID} translation]]]\nИмя восстановлено.\n{FIX}"
EDITOR = f"{BID}: проверить дату."
BOTH = (f"[[[VERDICT {BID}#1 author]]]\nОшибка в дате.\n"
        f"[[[NOTE {BID}#1 fact]]]\nTERM: дата\nTEXT: Уточнение даты.\n[[[/NOTE {BID}#1]]]\n"
        f"[[[VERDICT {BID}#2 translation]]]\nИмя восстановлено.\n{FIX}")


class NameResume(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = tmp.name
        self.vf = Path(self.work, "vf", "0001.json")
        Path(self.work, "scout.md").write_text(
            "## NAMES — Имена\n\n| Anna | Анна | | |\n| Boris | Борис | | |\n", encoding="utf-8")
        self.block = dict(id=BID, kind="p", text="Anna came.")
        self.chunks = [dict(index=1, blocks=[self.block])]
        self.save()

    def save(self, text="Она пришла.", notes=""):
        P._save(f"{self.work}/tr/0001.json", dict(index=1, tr={BID: text}))
        P._save(f"{self.work}/ed/0001.json", dict(index=1, blocks=[BID], notes=notes, edits={}))

    def verify(self, answer="", **kw):
        agent = Mock(model="stub", kind="stub")
        agent.run.return_value = answer, dict(model="stub", cost_usd=0)
        P.verify(self.work, self.chunks, agent, "", "", 1, quiet, full=True, **kw)
        return [call.args[1] for call in agent.run.call_args_list]

    def check_resume(self, answer):
        self.assertEqual(len(self.verify(answer)), 1)
        self.assertEqual(P.all_translations(self.work)[0][BID], "Анна пришла.")
        gaps = P.pass_gaps(self.work, self.chunks)
        saved = self.vf.read_bytes()
        calls = self.verify()
        self.assertEqual((gaps, len(calls)), ([], 0),
                         [re.findall(r"^s\d+\.b\d+.*", p, re.M) for p in calls])
        self.assertEqual(self.vf.read_bytes(), saved)
        return json.loads(saved)

    def ready_neighbor(self):
        other = "s02.b0001"
        self.chunks.append(dict(index=2, blocks=[dict(id=other, kind="p", text="Morning.")]))
        P._save(f"{self.work}/tr/0002.json", dict(index=2, tr={other: "Утро."}))
        P._save(f"{self.work}/ed/0002.json", dict(index=2, blocks=[other], edits={}))
        self.verify(only=[2])

    def pending(self):
        self.assertEqual(P.pass_gaps(self.work, self.chunks),
                         [("vf", len(self.chunks) - 1, len(self.chunks), [1])])
        prompt, = self.verify()
        self.assertIn(BID, prompt)
        return prompt

    def test_replaced_gap(self):
        self.ready_neighbor()
        self.block["text"] = "Anna and Boris came."
        self.save("Борис пришёл.")
        self.verify(SINGLE)
        self.assertEqual(P.all_translations(self.work)[0][BID], "Анна пришла.")
        self.assertRegex(self.pending(), rf"(?m)^{re.escape(BID)}: .*Boris")

    def test_missing_verdict(self):
        self.ready_neighbor()
        self.block["text"] = "Anna and Boris came."
        self.save(notes=EDITOR)
        self.verify(BOTH)  # Нет ответа по Борису.
        self.assertFalse(self.vf.exists())
        self.assertIn("Она пришла.", self.pending())

    def test_changed_text(self):
        self.verify(SINGLE)
        self.save("Анна вернулась.")
        self.assertIn("Анна вернулась.", self.pending())

    def test_changed_notes(self):
        self.verify(SINGLE)
        self.save(notes=EDITOR)
        self.assertIn(EDITOR, self.pending())

    def test_restored(self):
        vf = self.check_resume(SINGLE)
        self.assertEqual(vf["remark"], P.fingerprint(""))
        self.assertEqual(vf["src"][BID], P.fingerprint("Анна пришла."))
        prompt, = self.verify(only=[1])
        self.assertIn("Анна пришла.", prompt)

    def test_editor_note(self):
        self.save(notes=EDITOR)
        vf = self.check_resume(BOTH)
        self.assertEqual(vf["remark"], P.fingerprint(EDITOR))
        build.review_report(self.work, quiet)
        review = Path(self.work, "review.md").read_text(encoding="utf-8")
        self.assertIn("Ошибка в дате.", review)
        self.assertIn("Имя восстановлено.", review)
        dest = Path(self.work, "sample.html")
        build.build_book(self.work, dict(title="Sample"), [self.block], None, str(dest), quiet)
        html = dest.read_text(encoding="utf-8")
        self.assertEqual(html.count("Анна пришла."), 1)
        self.assertEqual(html.count("Уточнение даты."), 1)

    def test_old_result(self):
        self.save("Анна пришла.")
        P._save(str(self.vf), dict(index=1, remark=P.fingerprint(""), edits={},
                                   src={BID: P.fingerprint("Анна пришла.")}))
        saved = self.vf.read_bytes()
        self.assertEqual(P.pass_gaps(self.work, self.chunks), [])
        self.assertEqual(self.verify(), [])
        self.assertEqual(self.vf.read_bytes(), saved)

    def test_partial(self):
        self.block["text"] = "Anna and Boris came."
        self.save(notes=EDITOR)
        vf = self.check_resume(BOTH + f"\n[[[VERDICT {BID}#3 dismiss]]]\nДопустимо.")
        remark, _, _ = P.claims_text(EDITOR, {BID: [("Boris", "Борис")]}, [BID])
        self.assertEqual(vf["remark"], P.fingerprint(remark))
        self.assertIn(f"{BID}#3:", vf["notes"])
        self.assertEqual(vf["footnotes"][0]["block"], BID)


if __name__ == "__main__":
    unittest.main()
