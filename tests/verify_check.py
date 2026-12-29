#!/usr/bin/env python3
"""Проверка сверки замечаний редактора с оригиналом.

Редактор оригинала не видит: спорное по существу место он выписывает
замечанием. Сверщик видит обе стороны и выносит вердикт: ошибся автор —
сноска, ошибся перевод — исправление, пусто — снято, неясно — человеку.
Разбор обязан требовать вердикт на каждый блок и вещественное наполнение
при вердиктах author и translation.

    python3 tests/verify_check.py
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

from booktrans import pipeline as P                        # noqa: E402

OUT = """[[[VERDICT s09.b0003 author]]]
Автор сам называет все пять точек устойчивыми.

[[[NOTE s09.b0003 fact]]]
TERM: точек Лагранжа
TEXT: Ошибка автора: из пяти точек Лагранжа устойчивы только L4 и L5.
[[[/NOTE s09.b0003]]]

[[[VERDICT s39.b0011 translation]]]
В оригинале bulk — масса, а не объём.

[[[P s39.b0011]]]
…сотая часть массы Млечного Пути…
[[[/P s39.b0011]]]

[[[VERDICT s22.b0041 dismiss]]]
Так и в оригинале, движение допустимое.

[[[VERDICT s23.b0097 unsure]]]
Нужен источник, которого здесь нет.
"""
WANT = {"s09.b0003", "s39.b0011", "s22.b0041", "s23.b0097"}


def main():
    bad = seen = 0

    def ok(name, cond, got=""):
        nonlocal bad, seen
        seen += 1
        print(f"  {name:46} {'совпадает' if cond else 'РАСХОЖДЕНИЕ'}"
              + ("" if cond else f"   вышло: {got}"))
        bad += not cond

    v, n, f = P._parse_verify(OUT, WANT)
    ok("вердикт каждому блоку", {k: x[0] for k, x in v.items()} == {
        "s09.b0003": "author", "s39.b0011": "translation",
        "s22.b0041": "dismiss", "s23.b0097": "unsure"}, v)
    ok("сноска при вердикте author", n and n[0]["block"] == "s09.b0003"
       and n[0]["kind"] == "fact", n)
    ok("исправление при вердикте translation",
       f == {"s39.b0011": "…сотая часть массы Млечного Пути…"}, f)

    def rejected(out, want=WANT):
        try:
            P._parse_verify(out, want)
        except ValueError:
            return True
        return False

    ok("пропущенный вердикт отвергается",
       rejected(OUT.replace("[[[VERDICT s23.b0097 unsure]]]",
                            "[[[VERDICT s23.b0097 наверное]]]")))
    ok("author без сноски отвергается",
       rejected(OUT.replace("[[[NOTE s09.b0003 fact]]]",
                            "[[[NOTE s99.b9999 fact]]]")))
    ok("translation без исправления отвергается",
       rejected(OUT.replace("[[[P s39.b0011]]]", "[[[P s99.b9999]]]")))
    v, n, f = P._parse_verify(
        OUT + "\n[[[NOTE s22.b0041 fact]]]\nTERM: пульт\nTEXT: лишняя.\n"
              "\n[[[P s22.b0041]]]\nлишняя правка\n[[[/P s22.b0041]]]\n", WANT)
    ok("довесок вопреки вердикту отброшен", len(n) == 1 and len(f) == 1,
       (n, f))

    ok("замечание-отписка не сверяется", not P.has_notes("Нет."))
    ok("настоящее замечание сверяется",
       P.has_notes("s09.b0003: точек Лагранжа всего пять…"))

    # Правка сверщика ложится поверх перевода и редактуры при сборке.
    with tempfile.TemporaryDirectory() as w:
        for sub, body in (
            ("tr", {"index": 1, "tr": {"a": "перевод", "b": "цел"}}),
            ("ed", {"index": 1, "edits": {"a": {"old": "перевод",
                                                "new": "правка"},
                                          "b": {"old": "чужой черновик",
                                                "new": "сирота"}}}),
            ("vf", {"index": 1, "edits": {"a": {"old": "правка",
                                                "new": "сверено"}}}),
        ):
            os.makedirs(f"{w}/ru/{sub}")
            json.dump(body, open(f"{w}/ru/{sub}/0001.json", "w",
                                 encoding="utf-8"))
        tr, edited = P.all_translations(w, "ru")
        ok("сверка поверх редактуры в сборке",
           tr == {"a": "сверено", "b": "цел"} and edited == 2, (tr, edited))
        ok("правка-сирота не применяется", tr["b"] == "цел", tr["b"])
        ok("сверка поверх редактуры в куске",
           P.current(w, 1, "ru") == {"a": "сверено", "b": "цел"},
           P.current(w, 1, "ru"))
        # Сноска сверки помечается редакторской — сборка подпишет её
        # «Прим. ред.»; смесь с переводческой остаётся переводческой.
        json.dump({"index": 1, "footnotes": [
            {"block": "a", "kind": "fact", "term": "т1", "text": "правда."},
            {"block": "b", "kind": "term", "term": "т2", "text": "толк."}]},
            open(f"{w}/ru/vf/0001.json", "w", encoding="utf-8"))
        json.dump({"index": 1, "tr": {}, "footnotes": [
            {"block": "b", "kind": "term", "term": "т3", "text": "своя."}]},
            open(f"{w}/ru/tr/0002.json", "w", encoding="utf-8"))
        notes = P.all_notes(w, {"a": 0, "b": 1}, "ru")
        ok("сноска сверки — редакторская", notes["a"]["editor"] is True,
           notes["a"])
        ok("смесь остаётся переводческой", notes["b"]["editor"] is False,
           notes["b"])
        # Запечённая сверочная сноска: второй проход редактуры переносит её
        # в tr с пометкой в самой записи — голос остаётся редакторским.
        json.dump({"index": 3, "tr": {}, "footnotes": [
            {"block": "c", "kind": "fact", "term": "т4", "text": "истина.",
             "editor": True}]},
            open(f"{w}/ru/tr/0003.json", "w", encoding="utf-8"))
        notes = P.all_notes(w, {"a": 0, "b": 1, "c": 2}, "ru")
        ok("запечённая сноска сохраняет голос редактора",
           notes["c"]["editor"] is True, notes["c"])

    # Сверка параллелится: куски независимы, а исправления и счётчики — под
    # замком. Два куска с замечаниями, два потока — оба файла сверки на месте.
    import re as _re
    import shutil as _sh

    class Judge:
        model, kind = "судья", "стенд"

        def run(self, system, user):
            ids = sorted(set(_re.findall(r"### (s\d+\.b\d+)", user)))
            out = "\n\n".join(f"[[[VERDICT {i} dismiss]]]\nПусто, так и в "
                              "оригинале." for i in ids)
            return out, {"model": self.model, "cost_usd": 0}

    d = tempfile.mkdtemp()
    chunks2 = []
    for i in (1, 2):
        bid = f"s{i:02d}.b0001"
        chunks2.append({"index": i, "label": f"гл{i}",
                        "blocks": [{"id": bid, "kind": "p",
                                    "text": f"Original {i}."}]})
        os.makedirs(f"{d}/tr", exist_ok=True)
        json.dump({"index": i, "model": "стенд", "cost_usd": 0,
                   "tr": {bid: f"Перевод {i}."}},
                  open(f"{d}/tr/{i:04d}.json", "w", encoding="utf-8"),
                  ensure_ascii=False)
        os.makedirs(f"{d}/ed", exist_ok=True)
        json.dump({"index": i, "model": "правщик", "blocks": [bid],
                   "notes": f"Сомнение в блоке {bid}: сверить с оригиналом.",
                   "edits": {}},
                  open(f"{d}/ed/{i:04d}.json", "w", encoding="utf-8"),
                  ensure_ascii=False)
    done, skipped, fn, fx = P.verify(d, chunks2, Judge(), "", "задание", 1,
                                     lambda *a, **k: None, jobs=2)
    got_files = sorted(os.listdir(f"{d}/vf")) if os.path.isdir(f"{d}/vf") else []
    ok("параллельная сверка: оба куска сверены",
       done == 2 and got_files == ["0001.json", "0002.json"],
       (done, got_files))
    done2 = P.verify(d, chunks2, Judge(), "", "задание", 1,
                     lambda *a, **k: None, jobs=2)[0]
    ok("повторная сверка пропущена по отпечаткам", done2 == 0, done2)

    # Терпение — свойство всей цепочки. Первая модель под лимитом, запасная
    # упирается в лимит посреди вызова: кусок не бросается, а ждёт ту, что
    # освободится первой (час, а не четыре), и сверяется со второй попытки.
    from booktrans import agent as A
    A.LIMITS.forget()

    class Busy(Judge):
        model = "занятая"

        def run(self, system, user, image=None):
            raise A.RateLimited("usage limit reached, resets in 4h")

    class Flaky(Judge):
        model, calls = "запасная", 0

        def run(self, system, user, image=None):
            Flaky.calls += 1
            if Flaky.calls == 1:
                raise A.RateLimited("quota reached, resets in 1h")
            return Judge.run(self, system, user)

    quiet = lambda *a, **k: None                              # noqa: E731
    _sh.rmtree(f"{d}/vf")
    slept, real_sleep = [], P.time.sleep
    P.time.sleep = lambda sec: (slept.append(sec), A.LIMITS.forget())
    try:
        done5 = P.verify(d, chunks2[:1], A.WaitingAgent(Busy(), log=quiet), "",
                         "задание", 1, quiet,
                         fallback=[A.WaitingAgent(Flaky(), log=quiet)])[0]
    finally:
        P.time.sleep = real_sleep
        A.LIMITS.forget()
    ok("лимит посреди вызова запасной: кусок ждёт и сверяется",
       done5 == 1 and os.path.exists(f"{d}/vf/0001.json") and Flaky.calls == 2,
       (done5, Flaky.calls))
    ok("ждали ту, что освободится первой",
       len(slept) == 1 and 3500 < slept[0] < 3700, slept)

    # Судья в собственном деле: сверщик с моделью переводчика при
    # --self-edit never вычёркивается, кусок ждёт другого сверщика; запасной
    # другой модели берёт его.
    _sh.rmtree(f"{d}/vf")

    class SelfJudge(Judge):
        model = "стенд"

    done3 = P.verify(d, chunks2, SelfJudge(), "", "задание", 1,
                     lambda *a, **k: None, self_edit="never")[0]
    ok("переводчик не сверяет своё при never",
       done3 == 0 and not os.listdir(f"{d}/vf"), done3)
    done4 = P.verify(d, chunks2, SelfJudge(), "", "задание", 1,
                     lambda *a, **k: None, fallback=[Judge()], self_edit="never")[0]
    ok("запасной сверщик другой модели берёт кусок", done4 == 2, done4)

    # Очередь сверки — по номерам кусков, а не по возрасту файлов: ручная
    # правка одного куска не тасует порядок.
    order = []

    class Tally(Judge):
        def run(self, system, user):
            order.append(sorted(set(_re.findall(r"### (s\d+)", user))))
            return Judge.run(self, system, user)

    _sh.rmtree(f"{d}/vf", ignore_errors=True)
    os.utime(f"{d}/ed/0002.json", (1_000_000_000, 1_000_000_000))
    P.verify(d, chunks2, Tally(), "", "задание", 1, lambda *a, **k: None)
    ok("очередь по номерам при перепутанных возрастах",
       order == [["s01"], ["s02"]], order)

    # После смены нарезки замечания остаются в прежних файлах редактора.
    requests = []

    class Sweep(Judge):
        def run(self, system, user):
            requests.append((_re.findall(r"### (s\d+\.b\d+)", user),
                             _re.findall(r"Сомнение в блоке (s\d+\.b\d+)", user),
                             "уточнить." in user))
            return super().run(system, user)

    def sweep(chunks, **kw):
        requests.clear()
        P.verify(d, chunks, Sweep(), "", "задание", 1, lambda *a, **k: None, full=True, **kw)
        return sorted(requests)

    both = chunks2[0]["blocks"] + chunks2[1]["blocks"]
    merged = [dict(chunks2[0], blocks=both)]
    ids = [b["id"] for b in both]
    got = sweep(merged, only=[1])
    ok("при объединении остаются оба замечания", got == [(ids, ids, False)], got)
    _sh.rmtree(f"{d}/vf")
    os.remove(f"{d}/ed/0002.json")
    # После сверки AB без замечаний редактор добавил одно. При разделении
    # сверяем A вручную. Готовность B зависит от адресата замечания.
    for expected, target in enumerate(ids, 1):
        P._save(f"{d}/ed/0001.json", dict(blocks=ids, edits={}))
        sweep(merged, only=[1])
        P._save(f"{d}/ed/0001.json", dict(blocks=ids, edits={},
                notes=f"Сомнение в блоке {target}: уточнить."))
        gaps = P.pass_gaps(d, chunks2)
        ok(f"без сверки только кусок {expected}", gaps == [("vf", 1, 2, [expected])], gaps)
        sweep(chunks2, only=[1])
        got = sweep(chunks2)
        want = [([target], [target], True)] if target == ids[1] else []
        ok(f"после пересверки A замечание к {target}", got == want, got)
        _sh.rmtree(f"{d}/vf")

    P._save(f"{d}/ed/0001.json", dict(index=1, blocks=ids, edits={},
            notes="\n".join(f"Сомнение в блоке {i}: сверить." for i in ids)))
    got = sweep(chunks2, jobs=2)
    ok("после разделения у каждой пары своё замечание",
       got == [([i], [i], False) for i in ids], got)
    ok("повтор после разделения не нужен", not sweep(chunks2))
    got = sweep(chunks2, only=[2])
    ok("явно выбран второй новый кусок", got == [(ids[1:], ids[1:], False)], got)
    _sh.rmtree(f"{d}/vf")
    sweep(merged)
    ok("сверенный целиком кусок после разделения готов", not sweep(chunks2))
    P._save(f"{d}/ed/0002.json", dict(index=2, blocks=ids[1:], edits={},
                                     notes=f"Сомнение в блоке {ids[1]}: уточнить."))
    sweep(chunks2, only=[2])
    sweep(chunks2, only=[1])
    ok("перезапись первого не отменяет сверку второго", not sweep(chunks2))
    got = sweep(merged, only=[1])
    ok("старое замечание второго блока не возвращается", got == [(ids, ids, True)], got)
    ok("после объединения отдельная сверка B по-прежнему годится", not sweep(chunks2[1:]))
    _sh.rmtree(d, ignore_errors=True)

    # A / B / C → AB / C. В файле №2 лежит сноска к B, а записать надо C.
    note_order = {"s01.b0002": 1, "s01.b0003": 2}

    class Annotator(Judge):
        def run(self, system, user):
            out = "".join(f"[[[VERDICT {bid} author]]]\nОшибка автора.\n"
                          f"[[[NOTE {bid} fact]]]\nTERM: term {i}\nTEXT: Пояснение {i}.\n"
                          for i, bid in enumerate(note_order, 2) if bid in user)
            return out or "None", {"model": self.model, "cost_usd": 0}

    with tempfile.TemporaryDirectory() as work:
        parts = []
        for i in (1, 2, 3):
            bid = f"s01.b{i:04d}"
            parts.append(dict(index=i, blocks=[dict(id=bid, kind="p", text=f"Item {i}")]))
            P._save(f"{work}/tr/{i:04d}.json", dict(tr={bid: f"term {i}"}))
            P._save(f"{work}/ed/{i:04d}.json", dict(blocks=[bid], edits={}))
        joined = [dict(index=1, blocks=parts[0]["blocks"] + parts[1]["blocks"]),
                  dict(parts[2], index=2)]

        def check_parts(chunks, agent, full=True, **kw):
            return P.verify(work, chunks, agent, "", "", 1, lambda *a, **k: None, full=full, **kw)

        check_parts(parts, Annotator(), only=[1, 2])
        result = check_parts(joined, Annotator())
        notes = P.all_notes(work, note_order)
        ok("сверен только C, сноски B и C на месте",
           result[:2] == (1, 1) and set(notes) == set(note_order), (result, notes))
        check_parts(parts, Annotator(), only=[2])
        check_parts(joined, Judge(), only=[1])
        notes = P.all_notes(work, note_order)
        ok("пересверка AB снимает только сноску B", list(notes) == ["s01.b0003"], notes)
        with open(f"{work}/vf/0002.json", encoding="utf-8") as stream:
            src = json.load(stream)["src"]
        ok("вместе со сноской B снят её отпечаток, C сохранён", set(src) == {"s01.b0003"}, src)
        ok("сверку C повторять не нужно", check_parts(joined, Judge())[:2] == (0, 2))
        check_parts(joined, Judge(), only=[2])
        ok("пересверка C снимает его сноску", not P.all_notes(work, note_order))

        # Отпечаток B в AB не должен пережить смену перевода в другом файле.
        for text, agent in (("другой перевод", Judge()), ("term 2", Annotator())):
            P._save(f"{work}/tr/0002.json", dict(tr={"s01.b0002": text}))
            result = check_parts(parts, agent)
            ok(f"после смены перевода B сверяется только B ({text})", result[:2] == (1, 2), result)
        ok("при возврате перевода B сноска восстановлена",
           list(P.all_notes(work, note_order)) == ["s01.b0002"])

        # Текст тот же, но по новому замечанию у B появилась сноска.
        check_parts(joined, Judge(), only=[1])
        editor = f"{work}/ed/0002.json"
        P._save(editor, dict(blocks=["s01.b0002"], edits={}, notes="s01.b0002: уточнить факт"))
        check_parts(parts[:2], Annotator(), only=[2])
        P._save(editor, dict(blocks=["s01.b0002"], edits={}))
        result = check_parts(parts[:2], Judge())
        ok("снятое замечание B требует пересмотра сноски",
           result[:2] == (1, 1) and not P.all_notes(work, note_order), result)

        # У разных замечаний к одному блоку могут быть разные вердикты.
        for i in (1, 2):
            P._save(f"{work}/ed/{i:04d}.json", dict(edits={}, notes=f"s01.b0002: вопрос {i}"))
        check_parts(joined, Annotator(), full=False, only=[1])
        check_parts(joined, Judge(), full=False, only=[2])
        ok("узкая сверка не снимает сноску по другому замечанию",
           list(P.all_notes(work, note_order)) == ["s01.b0002"])

    # Полнотекстовый прочёс: вердикты обязательны только по замечаниям,
    # молчание по остальным парам — норма, находка идёт тем же форматом.
    sweep = WANT | {"s40.b0001", "s40.b0002", "s40.b0003"}
    v, n, f = P._parse_verify(
        OUT + "\n[[[VERDICT s40.b0002 translation]]]\nМера подменена.\n"
              "\n[[[P s40.b0002]]]\nшириной в милю\n[[[/P s40.b0002]]]\n",
        sweep, WANT)
    ok("молчание по чистым парам — норма",
       "s40.b0001" not in v and "s40.b0003" not in v, v)
    ok("находка прочёса принята", f.get("s40.b0002") == "шириной в милю", f)
    v, n, f = P._parse_verify(
        OUT + "\n[[[P s40.b0003]]]\nбез вердикта\n[[[/P s40.b0003]]]\n",
        sweep, WANT)
    ok("правка прочёса без вердикта отброшена", "s40.b0003" not in f, f)
    # Служебный отчёт, дописанный после закрывающего маркера, отброшен молча;
    # без закрывающего маркера исправление не принимается; идентификатор
    # блока внутри текста для книги отвергается на любом языке.
    v, n, f = P._parse_verify(
        OUT.replace("[[[/P s39.b0011]]]",
                    "[[[/P s39.b0011]]]\n\nОстальные абзацы расхождений"
                    " с оригиналом не дают."), WANT)
    ok("дописанное после маркера отброшено",
       f["s39.b0011"] == "…сотая часть массы Млечного Пути…", f)
    try:
        P._parse_verify(OUT.replace("\n[[[/P s39.b0011]]]", ""), WANT)
        ok("исправление без закрывающего маркера отвергается", False)
    except ValueError as e:
        ok("исправление без закрывающего маркера отвергается",
           "не закрыто" in str(e), e)
    try:
        P._parse_verify(
            OUT.replace("…сотая часть массы Млечного Пути…",
                        "…сотая часть массы (см. b0085) Млечного Пути…"), WANT)
        ok("идентификатор блока в тексте отвергается", False)
    except ValueError as e:
        ok("идентификатор блока в тексте отвергается", "служебн" in str(e), e)
    # Отчёт без идентификаторов, влезший между маркерами, выдаёт себя длиной:
    # исправление не бывает вдвое длиннее оригинала.
    size = {"s39.b0011": 40}
    try:
        P._parse_verify(
            OUT.replace("…сотая часть массы Млечного Пути…",
                        "…сотая часть массы Млечного Пути…\n\n"
                        + "Прилипший к абзацу разговор о работе. " * 6),
            WANT, size=size)
        ok("разросшееся исправление отвергается", False)
    except ValueError as e:
        ok("разросшееся исправление отвергается", "длиннее" in str(e), e)
    v, n, f = P._parse_verify(OUT, WANT, size=size)
    ok("обычное исправление проходит при мерке длины",
       f == {"s39.b0011": "…сотая часть массы Млечного Пути…"}, f)
    # Промах идентификатором: под своим номером приходит копия соседнего
    # абзаца, непохожая на прежний текст своего, — отвергается.
    twin_text = "Насекомые начали осыпаться, теряя хватку и способность держаться в воздухе, а я двинулась вперёд."
    snap = {"s39.b0011": "Сотая часть массы, о которой шла речь в докладе.",
            "s22.b0041": twin_text}
    try:
        P._parse_verify(
            OUT.replace("…сотая часть массы Млечного Пути…", twin_text),
            WANT, snap=snap)
        ok("копия соседнего абзаца отвергается", False)
    except ValueError as e:
        ok("копия соседнего абзаца отвергается", "повторяет" in str(e), e)
    v, n, f = P._parse_verify(OUT, WANT, snap=snap)
    ok("своё исправление при снимке проходит",
       f == {"s39.b0011": "…сотая часть массы Млечного Пути…"}, f)
    try:
        P._parse_verify(OUT.replace("[[[VERDICT s23.b0097 unsure]]]",
                                    "[[[VERDICT s40.b0001 dismiss]]]"),
                        sweep, WANT)
        ok("замечание без вердикта отвергается и в прочёсе", False)
    except ValueError:
        ok("замечание без вердикта отвергается и в прочёсе", True)

    # Кусок без замечаний: обычная сверка его пропускает, полнотекстовая
    # прочёсывает целиком и кладёт отпечатки на все блоки.
    class Sees:
        def run(self, system, user):
            if "three apples" not in user or "ясным" not in user:
                raise AssertionError("в промпте нет всех пар")
            return ("[[[VERDICT c1.b0001 translation]]]\nЧисло подменено.\n"
                    "[[[P c1.b0001]]]\nу меня три яблока\n[[[/P c1.b0001]]]\n",
                    {"model": "стенд", "cost_usd": 0})

    d = tempfile.mkdtemp()
    chunks3 = [{"index": 1, "label": "гл1", "blocks": [
        {"id": "c1.b0001", "kind": "p", "text": "I have three apples."},
        {"id": "c1.b0002", "kind": "p", "text": "The day was clear."}]}]
    os.makedirs(f"{d}/tr"); os.makedirs(f"{d}/ed")
    json.dump({"index": 1, "model": "стенд", "cost_usd": 0,
               "tr": {"c1.b0001": "у меня пять яблок",
                      "c1.b0002": "день был ясным"}},
              open(f"{d}/tr/0001.json", "w", encoding="utf-8"),
              ensure_ascii=False)
    json.dump({"index": 1, "model": "правщик", "notes": "", "edits": {}},
              open(f"{d}/ed/0001.json", "w", encoding="utf-8"),
              ensure_ascii=False)
    hush = lambda *a, **k: None
    ok("обычная сверка кусок без замечаний пропускает",
       P.verify(d, chunks3, Sees(), "", "задание", 1, hush)[0] == 0)
    done, _, fn, fx = P.verify(d, chunks3, Sees(), "", "задание", 1, hush,
                               full=True)
    vf = json.load(open(f"{d}/vf/0001.json", encoding="utf-8"))
    ok("прочёс без замечаний состоялся", done == 1 and fx == 1, (done, fx))
    ok("находка легла правкой",
       vf["edits"]["c1.b0001"]["new"] == "у меня три яблока", vf["edits"])
    ok("отпечатки на весь кусок",
       set(vf["src"]) == {"c1.b0001", "c1.b0002"}, vf["src"])
    ok("повторный прочёс пропущен по отпечаткам",
       P.verify(d, chunks3, Sees(), "", "задание", 1, hush, full=True)[1] == 1)
    _sh.rmtree(d, ignore_errors=True)

    print(f"\nПроверок: {seen}, расхождений: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
