#!/usr/bin/env python3
"""Полнота проходов в итоге прогона.

Кусок без файла правки (очередь редакторов опустела) или с отметкой обрыва
— недоделка, и прогон должен сказать о ней в конце; проход без единого
файла не начинался и недоделкой не считается.

    python3 tests/passes_check.py
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

from booktrans import pipeline as P                         # noqa: E402


def main():
    bad = cases = 0

    def ok(name, cond, got=""):
        nonlocal bad, cases
        cases += 1
        print(f"  {name:52} {'совпадает' if cond else 'РАСХОЖДЕНИЕ'}"
              + ("" if cond else f"   вышло: {got}"))
        bad += not cond

    ok("диапазоны для --chunks", P.chunk_ranges([10, 9, 1, 2, 3, 5]) == "1-3,5,9-10",
       P.chunk_ranges([10, 9, 1, 2, 3, 5]))
    chunks = [{"index": i, "blocks": [{"id": f"s01.b{i:04d}", "kind": "p", "text": "Text."}]}
              for i in (1, 2, 3)]
    # Четвёртый кусок — выброшенный указатель: модели в нём нечего дать.
    dropped = {"index": 4, "blocks": [{"id": "s09.b0001", "kind": "verse", "text": "AKT 7",
                                      "asis": True, "drop": True}]}
    with tempfile.TemporaryDirectory() as work:
        def put(sub, i, **extra):
            d = f"{work}/ru/{sub}"
            os.makedirs(d, exist_ok=True)
            with open(f"{d}/{i:04d}.json", "w", encoding="utf-8") as stream:
                json.dump({"index": i, **extra}, stream)

        ok("перевод ещё не начат", P.pass_gaps(work, chunks, "ru") == [])
        blocks = [c["blocks"][0] for c in chunks]
        a, b, c = [block["id"] for block in blocks]
        put("tr", 1, saved=2, tr={a: "A", b: "B"},
            src={block["id"]: P.fingerprint(block["text"]) for block in blocks[:2]})
        gaps = P.pass_gaps(work, chunks[:2], "ru")
        ok("оба куска готовы после разделения", gaps == [], gaps)
        merged = [dict(index=1, blocks=blocks)]
        gaps = P.pass_gaps(work, merged, "ru")
        ok("после объединения не хватает блока", gaps == [("tr", 0, 1, [1])], gaps)
        changed = dict(chunks[0], blocks=[dict(blocks[0], text="Updated.")])
        gaps = P.pass_gaps(work, [changed, chunks[1], dropped], "ru")
        ok("изменился оригинал при прежнем ID", gaps == [("tr", 1, 2, [1])], gaps)

        # Более старый файл с большим номером не отменяет свежий перевод.
        put("tr", 2, saved=1, tr={b: "Old"}, src={b: P.fingerprint("Old.")})
        put("tr", 3, tr={c: "C"})  # старый перевод без отпечатков
        ok("без правки вовсе — не недоделка", P.pass_gaps(work, chunks, "ru") == [])
        fp = {i: P.fingerprint(t) for i, t in ((a, "A"), (b, "B"), (c, "C"))}
        # При повторной правке в src остаётся отпечаток блока за местом обрыва.
        put("ed", 1, blocks=[a, b], src={a: fp[a], b: fp[b]}, stopped_at=1, edits={})
        put("vf", 1, src={a: fp[a]}, remark=P.fingerprint(""), edits={})
        gaps = P.pass_gaps(work, chunks, "ru")
        ok("правка: без файла и с обрывом — без результата",
           ("ed", 1, 3, [2, 3]) in gaps, gaps)
        ok("сверка считается отдельно", ("vf", 1, 3, [2, 3]) in gaps, gaps)
        ok("выброшенный раздел — не недоделка",
           P.pass_gaps(work, chunks + [dropped], "ru") == gaps,
           P.pass_gaps(work, chunks + [dropped], "ru"))
        ok("законченный перевод не в списке",
           not any(g[0] == "tr" for g in gaps), gaps)

        put("ed", 1, blocks=[a, b, c], src=fp, edits={})
        gaps = P.pass_gaps(work, chunks, "ru")
        ok("после разделения осталась только сверка", gaps == [("vf", 1, 3, [2, 3])], gaps)
        gaps = P.pass_gaps(work, merged, "ru")
        ok("частичная сверка объединённого куска", gaps == [("vf", 0, 1, [1])], gaps)
        ok("узкая сверка без замечаний не требуется",
           P.pass_gaps(work, chunks, "ru", full=False) == [])
        put("vf", 1, src=fp, remark=P.fingerprint(""), edits={})
        gaps = P.pass_gaps(work, chunks, "ru")
        ok("все проходы готовы после разделения", gaps == [], gaps)
        put("ed", 1, blocks=[a, b, c], src=fp, edits={}, notes=f"{b}: check this number")
        gaps = P.pass_gaps(work, chunks, "ru", full=False)
        ok("новое замечание меняет готовность узкой сверки", gaps == [("vf", 0, 1, [1])], gaps)
        put("ed", 1, blocks=[a, b, c], src=fp, edits={})
        put("tr", 2, saved=3, tr={b: "New"})
        gaps = P.pass_gaps(work, chunks, "ru")
        ok("обновлённый перевод требует правки и сверки",
           gaps == [("ed", 2, 3, [2]), ("vf", 2, 3, [2])], gaps)

    # Обрыв правки судится по абзацам прозы. Спорная сцена: 2 правки из 41, обе
    # в начале, дальше пусто — обрыв. Предметный указатель: одна опечатка в
    # начале куска из 24 коротких строк — не обрыв, там и править нечего.
    prose = {f"s01.b{n:04d}": "Длинный абзац художественной прозы, в котором редактору всегда есть что поправить: " + "слово " * 12
             for n in range(41)}
    pid = list(prose)
    ok("обрыв: две правки в начале прозаического куска",
       P.edit_stopped({pid[0]: "а", pid[1]: "б"}, pid, prose) == 2,
       P.edit_stopped({pid[0]: "а", pid[1]: "б"}, pid, prose))
    ok("здоровый кусок: правки идут до конца",
       P.edit_stopped({pid[0]: "а", pid[20]: "б", pid[39]: "в"}, pid, prose) == 0)
    index = {f"s99.b{n:04d}": f"<i>GENE{n}</i>, мутация гена {n}" for n in range(24)}
    iid = list(index)
    ok("указатель: одна правка в начале — не обрыв",
       P.edit_stopped({iid[3]: "правка"}, iid, index) == 0, P.edit_stopped({iid[3]: "правка"}, iid, index))
    mixed = dict(prose, **index)
    ok("смешанный кусок: короткие строки в счёт не идут",
       P.edit_stopped({pid[0]: "а"}, pid + iid, mixed) == 1
       and P.edit_stopped({pid[39]: "а", iid[2]: "б"}, pid + iid, mixed) == 0)
    ok("без правок — не обрыв, а «править нечего»", P.edit_stopped({}, pid, prose) == 0)

    print(f"\nслучаев: {cases}   с расхождениями: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
