"""Повторное судейство через CLI без обращений к поставщикам."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from bench_check import MINI_KEY
from booktrans import agent, bench, cli, pipeline


class Agent:
    def __init__(self, name, model, effort=None):
        self.kind, self.model, self.effort = name, model, effort

    def run(self, system, prompt):
        calls.append((self.model, prompt))
        answer = answers.pop(0) if answers else GOOD
        return answer, {"model": self.model, "cost_usd": 0}


GOOD = "\n".join(f"[[[CHECK {cid} ok]]]" for cid in ("X1", "X2", "Y1"))
calls, answers, translations = [], [], []


def translate(run):
    translations.append(run.work)
    text = {b["id"]: "Перевод" for b in pipeline.translatable(run.chunks[0]["blocks"])}
    notes = [{"block": next(iter(text)), "term": "Термин", "text": "Пояснение"}]
    pipeline._save(str(Path(run.work) / "ru/tr/0001.json"),
                   dict(tr=text, model="gpt-test", footnotes=notes))
    return True


class Judge(unittest.TestCase):
    def setUp(self):
        for items in (calls, answers, translations):
            items.clear()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.root = folder / "benchmark-test.work"
        self.first = self.root / "run1/ru/bench.json"
        self.draft = self.first.parent / "tr/0001.json"
        self.source = folder / "set"
        self.source.mkdir()
        (self.source / "key.txt").write_text(MINI_KEY, encoding="utf-8")
        (self.source / "text.fb2").write_text(
            '<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">'
            '<body><section><title><p>Heading</p></title>'
            + ''.join(f'<p>Sample paragraph number {i}.</p>' for i in range(25))
            + '</section></body></FictionBook>', encoding="utf-8")
        for mock in (patch.object(bench.Models, "_agent", side_effect=Agent),
                     patch.object(bench.Run, "step_translate", translate)):
            mock.start()
            self.addCleanup(mock.stop)

    def invoke(self, *extra, saved=True, judge="claude:claude-test", status=0):
        args = ["booktrans", "--bench", str(self.source), "--to", "ru", "-w", str(self.root),
                "--retries", "1", "--judge", judge, "--translator"]
        args += ["none"] if saved else ["codex:gpt-test", "--bench-runs", "1"]
        before = len(calls)
        output = io.StringIO()
        with patch.object(sys, "argv", args + list(extra)), contextlib.redirect_stdout(output):
            code = cli.main()
        self.assertEqual(code or 0, status, output.getvalue())
        return len(calls) - before

    def report(self):
        return json.loads(max(self.root.glob("judgments-*.json")).read_text(encoding="utf-8"))

    def test_ordinary(self):
        self.assertEqual(self.invoke(saved=False), 1)
        original = self.first.read_bytes()
        self.assertEqual(self.invoke(saved=False, judge="codex:gpt-other"), 0)
        self.assertEqual(self.invoke("--judge-runs", "3"), 2)
        self.assertEqual(self.invoke("--judge-runs", "3", saved=False), 0)
        self.assertEqual(self.invoke(judge="codex:gpt-other"), 1)
        self.assertEqual(self.first.read_bytes(), original)
        self.assertEqual(len(translations), 1)
        self.assertEqual(len(list(bench.run_files(str(self.root.parent)))), 1)
        self.assertIn("Пояснение", calls[0][1])

    def test_new(self):
        self.assertEqual(self.invoke("--judge-runs", "1", saved=False), 1)
        self.assertFalse(self.first.exists())
        self.assertFalse(list(bench.run_files(str(self.root.parent))))
        self.assertEqual(self.invoke(saved=False), 1)
        self.assertEqual(self.invoke("--judge-runs", "3"), 2)
        self.assertEqual(self.invoke(saved=False), 0)

    def test_snapshot(self):
        self.invoke(saved=False)
        original = self.first.read_bytes()
        self.assertEqual(self.invoke("--judge-runs", "2"), 1)
        runs = next(iter(self.report()["judges"].values()))["runs"]
        files = [Path(f) for f in runs["run1"]["files"]]
        self.assertEqual(len(files), 2)
        self.assertEqual(self.first.read_bytes(), original)
        key = self.source / "key.txt"
        key.write_text(MINI_KEY.replace("9.9", "9.10"), encoding="utf-8")
        self.assertEqual(self.invoke(saved=False), 1)
        self.assertEqual(json.loads(files[0].read_bytes()), json.loads(original))
        key.write_text(MINI_KEY, encoding="utf-8")
        self.assertEqual(self.invoke("--judge-runs", "2"), 0)
        self.assertEqual(set(files), set((self.first.parent / "judgments").glob("*.json")))

    def test_endpoint(self):
        self.invoke(saved=False, judge="none")
        for url, count in [("http://localhost:8000/v1", 1), ("http://localhost:8000/v1/", 0),
                           ("http://localhost:9000/v1", 1), ("http://localhost:9000/private", 1),
                           ("https://localhost:9000/private", 1), ("http://localhost:8000/v1", 0)]:
            with patch.dict(os.environ, OPENAI_BASE_URL=url, OPENAI_API_KEY="offline-key"):
                self.assertEqual(self.invoke(judge="openai:test"), count, url)
        for path in self.root.rglob("*.json"):
            data = path.read_bytes()
            self.assertNotIn(b"/private", data)
            self.assertNotIn(b"offline-key", data)

    def test_endpoint_error(self):
        self.invoke(saved=False, judge="none")
        url = "https://localhost:9000/private"
        error = {"message": "Not found: " + url + "/chat/completions"}
        with patch.dict(os.environ, OPENAI_BASE_URL=url, OPENAI_API_KEY="offline-key"), \
                patch.object(bench.Models, "_agent", return_value=agent.OpenAIAgent("test")), \
                patch.object(agent, "openrouter_post", return_value=(404, [{"error": error}])):
            self.invoke(judge="openai:test", status=1)
        self.assertIn("run1", self.report()["errors"])
        for path in self.root.glob("judgments-*"):
            self.assertNotIn(b"/private", path.read_bytes())

    def test_deferred(self):
        self.assertEqual(self.invoke(saved=False, judge="none"), 0)
        data = self.draft.read_bytes()
        with patch.object(bench.Models, "first", side_effect=AssertionError):
            for n, count in [(2, 2), (2, 0), (3, 1), (1, 0)]:
                self.assertEqual(self.invoke("--judge-runs", str(n)), count)
        self.assertEqual(self.report()["completed"], 1)
        self.assertEqual(self.draft.read_bytes(), data)
        self.assertFalse(self.first.exists())
        self.assertEqual(self.invoke(saved=False), 1)

    def test_missing_block(self):
        (self.source / "key.txt").write_text(MINI_KEY.replace("X1 a 2 b0001", "X1 a 2 b9999"),
                                             encoding="utf-8")
        with self.assertRaises(SystemExit):
            self.invoke(saved=False, judge="none")
        self.assertFalse(calls)

    def test_three(self):
        self.assertEqual(self.invoke("--bench-runs", "3", "--judge-runs", "2", saved=False), 6)
        self.assertEqual(self.invoke("--judge-runs", "3"), 3)
        self.assertEqual(len(translations), 3)

    def test_failed_translation(self):
        def fail(run):
            (Path(run.work) / "ru/tr").mkdir(parents=True)
            pipeline.FAULT.kind = "model"
            return False

        with patch.object(bench.Run, "step_translate", fail):
            self.assertEqual(self.invoke("--judge-runs", "2", saved=False), 0)
        self.assertEqual(self.report()["failed"], ["run1"])
        self.assertFalse(self.first.exists())
        self.assertEqual(self.report()["mean"], 0)
        self.assertEqual(self.invoke("--judge-runs", "2", saved=False), 0)
        self.assertFalse(translations)

    def test_unknown_translator(self):
        self.invoke(saved=False)
        data = json.loads(self.draft.read_bytes())
        del data["model"]
        self.draft.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.invoke("--self-edit", "never"), 0)
        data["tr"][next(iter(data["tr"]))] = "Другой перевод"
        self.draft.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(SystemExit):
            self.invoke("--self-edit", "never")
        self.assertEqual(len(calls), 1)

    def test_invalid_input(self):
        self.invoke(saved=False, judge="none")
        data = json.loads(self.draft.read_bytes())
        for bad in [dict(data, tr={}), dict(data, footnotes=[{"block": "absent"}]),
                    dict(data, src={next(iter(data["tr"])): "stale"})]:
            self.draft.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(SystemExit):
                self.invoke()
        self.draft.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(SystemExit):
            self.invoke("--to", "de")
        (self.root / "run1/bench.fb2").write_text("changed", encoding="utf-8")
        with self.assertRaises(SystemExit):
            self.invoke()
        self.assertFalse(calls)

    def test_retry(self):
        answers.extend([GOOD, "incomplete"])
        self.assertEqual(self.invoke("--judge-runs", "2", saved=False, status=1), 2)
        self.assertEqual(self.report()["completed"], 1)
        self.assertEqual(self.invoke("--judge-runs", "2"), 1)

    def test_fallback(self):
        answers.extend([GOOD, GOOD, "incomplete", GOOD])
        chain = "claude:claude-test,codex:gpt-other"
        self.assertEqual(self.invoke("--judge-runs", "3", saved=False, judge=chain), 4)
        report = self.report()
        self.assertEqual(report["completed"], 3)
        self.assertEqual(set(report["judges"]), {"claude:claude-test:high", "codex:gpt-other:high"})
        self.assertNotIn("mean", report)
        self.assertEqual(self.invoke("--judge-runs", "3", judge=chain), 0)

    def test_command(self):
        self.invoke(saved=False, judge="none")
        self.assertEqual(self.invoke("--agent-cmd", "first", judge="cmd:test"), 1)
        self.assertEqual(self.invoke("--agent-cmd", "second", judge="cmd:test"), 1)
        self.assertEqual(self.invoke("--agent-cmd", "first", judge="cmd:test"), 0)

    def test_chunk_size(self):
        fb = self.source / "text.fb2"
        fb.write_text(fb.read_text(encoding="utf-8").replace("Sample ", "Sample " * 170),
                      encoding="utf-8")
        self.assertEqual(self.invoke("--chunk-words", "7000", saved=False), 1)
        self.assertEqual(self.invoke("--judge-runs", "2"), 1)

    def test_old(self):
        self.invoke(saved=False)
        old = json.loads(self.first.read_bytes())
        del old["compatibility"]
        self.first.write_text(json.dumps(old), encoding="utf-8")
        self.assertEqual(self.invoke(saved=False), 0)
        self.assertEqual(self.invoke("--judge-runs", "3"), 3)
        self.assertEqual(self.invoke("--judge-runs", "3"), 0)
        self.assertEqual(json.loads(self.first.read_bytes()), old)

    def test_change(self):
        self.invoke(saved=False)
        data = json.loads(self.draft.read_bytes())
        data["footnotes"][0]["text"] = "Другое"
        self.draft.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.invoke(), 1)
        self.assertEqual(self.invoke(), 0)
        (self.source / "key.txt").write_text(MINI_KEY.replace("RETRY code 3", "RETRY code 4"),
                                             encoding="utf-8")
        self.assertEqual(self.invoke(), 1)
        self.assertEqual(self.invoke(judge="claude:claude-test:low"), 1)
        with self.assertRaises(SystemExit):
            self.invoke("--self-edit", "never", judge="codex:gpt-other")

    def test_partial(self):
        import shutil
        self.invoke(saved=False, judge="none")
        shutil.copytree(self.root / "run1", self.root / "run3")
        (self.root / "run2").mkdir()
        self.assertEqual(self.invoke("--judge-runs", "2", status=1), 4)
        self.assertEqual(self.report()["completed"], 4)
        self.assertEqual(set(self.report()["errors"]), {"run2"})
        self.assertFalse((self.root / "run2/ru").exists())
        self.assertEqual(len(translations), 1)

    def test_invalid(self):
        for options in ["--judge-runs 1", "--bench --judge-runs 0", "--bench --judge-runs x",
                        "--bench --judge none --judge-runs 1", "--translator none",
                        "--bench --translator none", "--bench --translator none -w w --bench-runs 3",
                        "--bench --translator none -w w --judge none", "--bench --translator none,x"]:
            with patch.object(sys, "argv", ["booktrans"] + options.split()), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit), \
                    patch.object(bench, "run", side_effect=AssertionError):
                cli.main()

    def test_summary(self):
        key = bench.parse_key(MINI_KEY)

        def row(score, ok):
            return ("file", dict(score={"score": score}, judge={"provider": "a", "model": "b", "effort": ""},
                                 verdicts={"X1": [ok], "X2": [True], "Y1": [not ok]}))

        runs = {"run1": [row(80, True), row(90, False)], "run2": [row(60, True)]}
        report, _ = bench._summary(key, runs, 2, [], {})
        self.assertEqual(report["judges"]["a:b"]["mean"], 72.5)
        self.assertEqual((report["completed"], report["expected"]), (3, 4))
        runs = {"run1": [row(85, True), row(85, True), row(85, False)]}
        report, lines = bench._summary(key, runs, 3, [], {})
        self.assertIn("X1 2/3 first", str(lines))
        self.assertIn("Y1 1/3 third", str(lines))


if __name__ == "__main__":
    unittest.main(warnings="ignore")
