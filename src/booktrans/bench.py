"""Бенчмарк перевода: одна модель, один нашпигованный ловушками текст, судья с
ключом ответов и балл, который считает код.

    booktrans --bench --to ru --translator claude:claude-sonnet-5:high

Меряется только переводчик: без разведки (её решения об именах и роде были
бы подсказками) и без редактора. Судья не оценивает перевод «на глаз», а
отвечает да/нет по контрольным точкам ключа — где какая ловушка посажена и
что считается верным. Балл области = сумма очков пройденных точек; сверх
ключа штрафуются отсебятина, непереведённое и (кодом) порча структуры и
чужая письменность. Итог нормируется к 100: сумма очков ключа не обязана
быть круглой. Число точек ограничивает не счёт, а судья — ему нужно
удержать весь ключ и весь текст за один запрос; сколько точек он выдерживает,
не теряя качества вердиктов, проверяется опытом на каждом новом судье.

Текст и ключ лежат в пакете сжатыми: репозиторий публичный, и открытый ключ
ответов рано или поздно попал бы в обучающую выборку той модели, которую
им же меряют. Исходники набора — у владельца, вне репозитория.
"""
import argparse
import concurrent.futures as cf
import contextlib
import datetime
import glob
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import agent as agent_mod, extract, lang, pipeline
from .build import release_version
from .models import Models, family, parse_chain
from .run import Run, locked

HERE = os.path.dirname(os.path.abspath(__file__))
SETS = os.path.join(HERE, "bench")
TEXT, KEY = "text.fb2", "key.txt"
JUDGE_DEFAULT = "codex:gpt-6.2-sol:medium,claude:claude-opus-5-5:medium"
# Греческие буквы законны в любом переводе: «γ Кассиопеи» — не чужой язык.
ALWAYS_SCRIPT = r"Ͱ-Ͽ"

T = lang.T


# ------------------------------------------------------------------ набор

def pack(src_dir, out):
    """Собрать набор из папки с text.fb2 и key.txt в один сжатый файл."""
    data = {n: open(os.path.join(src_dir, n), encoding="utf-8").read()
            for n in (TEXT, KEY)}
    key = parse_key(data[KEY])              # битый ключ не упаковываем
    _, blocks, _, _ = extract.read_book(os.path.join(src_dir, TEXT))
    far = penalty_max_index(key)
    if far > len(blocks):                   # ключ ссылается на блок, которого нет в тексте
        raise ValueError(f"key refers to b{far:04d}, text has {len(blocks)} blocks")
    blob = zlib.compress(json.dumps(data, ensure_ascii=False).encode("utf-8"), 9)
    with open(out, "wb") as f:
        f.write(blob)
    return len(blob)


def load_set(spec):
    """Набор по имени: `en` (или пусто) — из пакета; путь к папке с text.fb2
    и key.txt — распакованный набор, свой или сгенерированный."""
    spec = spec or "en"
    if os.path.isdir(spec):
        data = {n: open(os.path.join(spec, n), encoding="utf-8").read()
                for n in (TEXT, KEY)}
        name = os.path.basename(os.path.normpath(spec))
    else:
        path = spec if os.path.isfile(spec) else os.path.join(SETS, spec + ".bin")
        if not os.path.exists(path):
            have = sorted(os.path.splitext(f)[0] for f in os.listdir(SETS)
                          if f.endswith(".bin"))
            raise SystemExit(T("bench_no_set", spec, ", ".join(have)))
        data = json.loads(zlib.decompress(open(path, "rb").read()).decode("utf-8"))
        name = os.path.splitext(os.path.basename(path))[0]
    key = parse_key(data[KEY])
    return {"name": name, "text": data[TEXT], "key": key}


# ------------------------------------------------------------------- ключ

CHECK_LINE = re.compile(r"^(\w+)\s+(\w+)\s+(\d+)\s+(\S+)\s+::\s+(.+)$")


def _blocks_of(s):
    """`b0008,b0010-b0012` → ['b0008', 'b0010', 'b0011', 'b0012']."""
    out = []
    for tok in s.split(","):
        m = re.fullmatch(r"b(\d+)-b(\d+)", tok)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            out += [f"b{i:04d}" for i in range(a, b + 1)]
        elif re.fullmatch(r"b\d+", tok):
            out.append(tok)
        else:
            raise ValueError(f"bad block ref {tok!r}")
    return out


PENALTY_LINE = re.compile(r"^(\S+)\s+(judge|code)\s+(\d+)\s+(\d+)\s+::\s+(.+)$")


def parse_key(text):
    """Ключ судьи: области, точки с весами, штрафы, темы сносок.

    Максимум области — сумма весов её точек, максимум ключа — сумма по всем:
    ничего не объявляется дважды. Штраф описан в ключе целиком — кто его
    считает (судья или код), цена случая и потолок в тех же очках, что веса
    точек, что считается одним случаем; из этих строк собирается промпт
    судьи."""
    lines = text.splitlines()
    if not lines or not lines[0].startswith("booktrans-bench-key "):
        raise ValueError("not a booktrans bench key")
    key = {"version": lines[0].split()[1], "source": "", "title": "",
           "areas": [], "penalties": {}, "checks": [], "notes": []}
    names, sec = [], None
    for raw in lines[1:]:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            sec = line[1:-1]
            continue
        if sec is None:
            k, _, v = line.partition(" ")
            if k in ("source", "title"):
                key[k] = v.strip()
            continue
        if sec == "areas":
            code, _, name = line.partition(" ")
            if not name.strip() or name.split()[0].isdigit():
                raise ValueError(f"area {code}: `code name` expected; the maximum is derived from the checks")
            names.append((code, name.strip()))
        elif sec == "penalties":
            m = PENALTY_LINE.match(line)
            if not m:
                raise ValueError(f"bad penalty line: {line[:40]}")
            code, who, per, cap, what = m.groups()
            key["penalties"][code] = {"who": who, "per": int(per), "cap": int(cap), "text": what}
        elif sec == "notes":                     # темы, к которым сноска допустима
            key["notes"].append(line)
        elif sec == "checks":
            m = CHECK_LINE.match(line)
            if not m:
                raise ValueError(f"bad check line: {line[:40]}")
            cid, area, pts, blocks, want = m.groups()
            if int(pts) < 1:
                raise ValueError(f"check {cid}: weight must be 1 or more")
            key["checks"].append({"id": cid, "area": area, "points": int(pts),
                                  "blocks": _blocks_of(blocks), "text": want})
    ids = [c["id"] for c in key["checks"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate check ids")
    got = {}
    for c in key["checks"]:
        if c["area"] not in dict(names):
            raise ValueError(f"check {c['id']}: unknown area {c['area']}")
        got[c["area"]] = got.get(c["area"], 0) + c["points"]
    key["areas"] = [(code, got.get(code, 0), name) for code, name in names]
    key["max"] = sum(got.values())
    if not key["max"] or not key["source"]:
        raise ValueError("empty key")
    return key


def penalty_max_index(key):
    """Самый дальний блок, на который ссылается ключ, — для сверки с текстом."""
    return max((int(b[1:]) for c in key["checks"] for b in c["blocks"]), default=0)


# -------------------------------------------------------- проверки кодом

def foreign(text, scripts):
    """Буквы письменности, которая не исходная и не целевая. Слова без
    перевода — латиница в русском — дело судьи; иероглиф посреди русской
    фразы — дефект без вопросов, и код видит его надёжнее судьи."""
    allowed = "".join(lang.SCRIPTS[s] for s in scripts if s in lang.SCRIPTS)
    ok = re.compile(f"[{allowed}{ALWAYS_SCRIPT}]")
    return [ch for ch in text if ch.isalpha() and not ok.match(ch)]


TAGS = re.compile(r"<(/?)([a-z]+)[^>]*>")


def code_checks(blocks, tr, source, to):
    """Штрафы, которые считает код: STRUCT — блок без перевода, перевод без
    блока, разошедшиеся теги разметки; SCRIPT — блоки с чужой письменностью.
    Возвращает [(код штрафа, блок, пояснение)]."""
    out = []
    want = {b["id"]: b for b in blocks if b["kind"] in ("p", "verse")}
    for bid, b in want.items():
        t = tr.get(bid)
        if not t or not t.strip():
            out.append(("STRUCT", bid, "missing"))
            continue
        src_tags = sorted(n for s, n in TAGS.findall(b["text"]) if not s)
        tr_tags = sorted(n for s, n in TAGS.findall(t) if not s)
        if src_tags != tr_tags:
            out.append(("STRUCT", bid, f"tags {src_tags} -> {tr_tags}"))
    for bid in tr:
        if bid not in want:
            out.append(("STRUCT", bid, "extra"))
    scripts = [lang.script_of(source), lang.script_of(to)]
    for bid, t in tr.items():
        bad = foreign(t, scripts)
        if bad:
            out.append(("SCRIPT", bid, "".join(bad[:8])))
    return out


# --------------------------------------------------------------- судья

def penalty_lines(key):
    """Штрафы, которые ищет судья, — правилами и строками формата, из ключа.
    Градации одного штрафа (ADD-minor, ADD-major) собраны в один пункт."""
    bases = {}
    for code, p in key["penalties"].items():
        if p["who"] != "judge":
            continue
        base, _, grade = code.partition("-")
        bases.setdefault(base, []).append((grade, p))
    rules, fmts = [], []
    for base, items in bases.items():
        if len(items) == 1 and not items[0][0]:
            rules.append(f"- `{base}` — {items[0][1]['text']}.")
            fmts.append(f"    [[[{base} s01.b0012]]] цитата и суть")
        else:
            rules.append(f"- `{base}`: " + "; ".join(f"`{g}` — {p['text']}" for g, p in items) + ".")
            fmts += [f"    [[[{base} s01.b0012 {g}]]] цитата и суть" for g, _ in items]
    return "\n".join(rules), "\n".join(fmts)


def judge_system(key, to, ui):
    """Системная часть судьи: порядок работы из промпта, штрафы — из ключа."""
    rules, fmts = penalty_lines(key)
    return lang.prompt("bench_judge")[0].format(
        to=lang.lang_name(to), ui=lang.lang_name(ui),
        penalty_rules=rules, penalty_fmt=fmts)


def judge_prompt(key, blocks, tr, footnotes):
    """Пользовательская часть запроса судье: ключ, потом текст парами."""
    lines = [T("bench_p_key")]
    for c in key["checks"]:
        lines.append(f"{c['id']} [{c['area']} {c['points']}] "
                     f"{','.join(c['blocks'])} :: {c['text']}")
    if key.get("notes"):
        lines += ["", T("bench_p_notes")] + [f"- {n}" for n in key["notes"]]
    lines += ["", T("bench_p_text")]
    notes = {}
    for n in footnotes or []:
        notes.setdefault(n.get("block"), []).append(
            f"{n.get('term', '')} — {n.get('text', '')}".strip(" —"))
    for b in blocks:
        # Заголовки судье тоже нужны: точка о перекличке названия с текстом
        # без названия не судится.
        if b["kind"] not in ("p", "verse", "title"):
            continue
        lines += ["", f"<<<{b['id']}>>>", f"SRC: {b['text']}",
                  f"TRG: {tr.get(b['id'], '')}"]
        for n in notes.get(b["id"], []):
            lines.append(f"NOTE: {n}")
    return "\n".join(lines)


VERDICT = re.compile(r"\[\[\[CHECK\s+(\w+)\s+(ok|fail)\]\]\]\s*(.*)", re.I)
PENALTY = re.compile(r"\[\[\[(?!CHECK\b|NOTE\b)([A-Z]+)(?:-(minor|major))?\s+(s\d+\.b\d+)(?:\s+(minor|major))?\]\]\]\s*(.*)")
REMARK = re.compile(r"\[\[\[NOTE\s+(s\d+\.b\d+)\]\]\]\s*(.*)")


def parse_verdict(out, key):
    """Ответ судьи → {точка: (пройдена, причина)}, штрафы, замечания.
    Точка без вердикта — не «пропуск», а незаконченный ответ: перечисляется
    в ошибке, и повтор запроса просит именно её."""
    verdicts, pens, remarks = {}, [], []
    for line in out.splitlines():
        m = VERDICT.search(line)
        if m:
            verdicts[m.group(1).upper()] = (m.group(2).lower() == "ok",
                                            m.group(3).strip())
            continue
        m = REMARK.search(line)
        if m:
            remarks.append((m.group(1), m.group(2).strip()))
            continue
        m = PENALTY.search(line)
        if m:
            kind, g1, bid, g2, quote = m.groups()
            grade = g1 or g2
            # Штраф без градаций пишется голым кодом; с градациями — по
            # умолчанию младшая. Незнакомый ключу код остаётся в записи,
            # в счёт его не берёт score().
            code = kind if kind in key["penalties"] else f"{kind}-{grade or 'minor'}"
            pens.append((code, bid, quote.strip()))
    ids = [c["id"] for c in key["checks"]]
    missing = [i for i in ids if i not in verdicts]
    if missing:
        raise ValueError(T("bench_missing", len(missing), ", ".join(missing[:12])))
    return {i: verdicts[i] for i in ids}, pens, remarks


def score(key, verdicts, pens):
    """Очки по областям минус штрафы — в одних очках ключа, потом нормировка
    к 100: цена штрафа читается рядом с весом точки («отсебятина-major — как
    две проваленные точки веса 4»). Потолок общий для градаций одного штрафа
    (ADD-minor и ADD-major); штраф, которого ключ не знает, не считается."""
    areas = {code: 0 for code, _, _ in key["areas"]}
    for c in key["checks"]:
        if verdicts.get(c["id"], (False,))[0]:
            areas[c["area"]] += c["points"]
    groups = {}
    for code, bid, note in pens:
        p = key["penalties"].get(code)
        if not p:
            continue
        g = groups.setdefault(code.split("-")[0], {"n": 0, "raw": 0, "cap": 0})
        g["n"] += 1
        g["raw"] += p["per"]
        g["cap"] = max(g["cap"], p["cap"])
    penalty = {g: min(v["raw"], v["cap"]) for g, v in groups.items()}
    raw = sum(areas.values()) - sum(penalty.values())
    # Один знак после запятой: при максимуме ключа не в сто очков доля не
    # целая, а при ста — читается тем же числом.
    norm = round(100 * max(0, raw) / key["max"], 1)
    return {"areas": areas, "penalty": penalty, "counts": {g: v["n"] for g, v in groups.items()},
            "raw": raw, "score": norm, "max": key["max"]}


# --------------------------------------------------------------- отчёт

def _who(a):
    """Провайдер, модель и усилие агента — три поля отчёта. У моделей по сети
    ещё и адрес точки: одна и та же модель у разных роутеров — разные
    замеры, роутер мог подсунуть и модель подешевле."""
    kind = getattr(a, "kind", "?")
    w = {"provider": kind, "model": getattr(a, "model", None) or "?",
         "effort": getattr(a, "effort", None) or ""}
    url = (agent_mod.openai_url() if kind == "openai"
           else agent_mod.OPENROUTER_URL if kind == "openrouter" else "")
    if url:
        w["endpoint"] = urllib.parse.urlsplit(url).hostname or url
    return w


def _spec(w):
    p = w["provider"] + (f"@{w['endpoint']}" if w.get("endpoint") else "")
    return ":".join(x for x in (p, w["model"], w["effort"]) if x)


def report_md(r, ui):
    """Отчёт: первая строка — нормированный балл, дальше подробности."""
    T = lang.set_ui(ui)
    key = r["key"]

    def area_name(code, name):
        # Название области на языке интерфейса; нет перевода — из ключа.
        label = T(f"bench_area_{code}")
        return name if label == f"bench_area_{code}" else label

    names = {code: area_name(code, name) for code, _, name in key["areas"]}
    runs = r.get("runs") or [r]
    med = r.get("mean", r["score"]["score"])
    lines = [f"# {med:.1f} / 100", "",
             T("bench_r_head", r["set"], key["version"], r["booktrans"]),
             T("bench_r_date", r["date"]),
             T("bench_r_translator", _spec(r["translator"])),
             T("bench_r_judge", _spec(r["judge"])),
             T("bench_r_lang", key["source"], r["to"]),
             T("bench_r_raw", r["score"]["raw"], sum(r["score"]["penalty"].values()),
               r["score"]["max"], f"{100 * sum(r['score']['penalty'].values()) / r['score']['max']:.1f}")]
    if len(runs) > 1:
        lines += ["", "## " + T("bench_r_runs", len(runs)), "",
                  "| # | " + T("bench_r_col_points") + " | raw | penalty | fail | attempts | $ | min |",
                  "|---|---|---|---|---|---|---|---|"]
        for i, x in enumerate(runs, 1):
            sc = x["score"]
            lines.append(f"| {i} | {sc['score']:.1f} | {sc['raw']} | {-sum(sc['penalty'].values())} | "
                         f"{sum(1 for v in x['verdicts'].values() if not v[0])} | {x.get('attempts', 1)} | "
                         f"{_money(x['cost']['translate'])} / {_money(x['cost']['judge'])} | "
                         f"{_mins(x['time']['translate'])} / {_mins(x['time']['judge'])} |")
        lines.append("")
        lines.append(T("bench_r_mean", f"{med:.1f}", f"{min(sc for sc in r['scores']):.1f}",
                       f"{max(sc for sc in r['scores']):.1f}", os.path.basename(r["work"])))
    lines += ["", "## " + T("bench_r_areas"), "",
             "| " + T("bench_r_col_area") + " | " + T("bench_r_col_points") + " |",
             "|---|---|"]
    for code, mx, _ in key["areas"]:
        lines.append(f"| {names[code]} | {r['score']['areas'][code]} / {mx} |")
    failed = [(c, r["verdicts"][c["id"]][1]) for c in key["checks"]
              if not r["verdicts"][c["id"]][0]]
    lines += ["", "## " + T("bench_r_failed", len(failed), len(key["checks"])), ""]
    for c, why in failed:
        lines.append(f"- **{c['id']}** ({names.get(c['area'], c['area'])}, "
                     f"{c['points']}; {','.join(c['blocks'][:4])}) — {why}")
    lines += ["", "## " + T("bench_r_penalties"), ""]
    if not r["penalties"]:
        lines.append(T("bench_r_none"))
    for code, bid, note in r["penalties"]:
        lines.append(f"- {code} {bid}: {note}")
    if r["remarks"]:
        lines += ["", "## " + T("bench_r_remarks"), ""]
        lines += [f"- {bid}: {note}" for bid, note in r["remarks"]]
    lines += ["", "## " + T("bench_r_run"), "",
              T("bench_r_cost", _money(r["cost"]["translate"]), _mins(r["time"]["translate"]),
                _money(r["cost"]["judge"]), _mins(r["time"]["judge"]))]
    for role in ("translate", "judge"):
        tok = (r.get("tokens") or {}).get(role)
        if tok:
            lines.append(T(f"bench_r_tokens_{role}", tok.get("in", 0), tok.get("cached", 0),
                           tok.get("out", 0), tok.get("reasoning", 0)))
    if r.get("attempts", 1) > 1:
        lines.append(T("bench_r_attempts", r["attempts"]))
    lines += [T("bench_r_footnotes", r["footnotes"]),
              T("bench_r_work", r["work"]), "",
              "## " + T("bench_r_row"), "", table_row(r)]
    return "\n".join(lines) + "\n"


def _money(x):
    return f"${x:.2f}" if isinstance(x, (int, float)) else "—"


def _mins(sec):
    return f"{sec / 60:.1f}" if sec is not None else "—"


def table_row(r):
    """Строка для docs/bench/results-<пара>.md: дата, переводчик, судья,
    версии, итог, области, штрафы."""
    s = r["score"]
    scores = r.get("scores") or [s["score"]]
    med = r.get("mean", s["score"])
    spread = f"{len(scores)} ({min(scores):.0f}–{max(scores):.0f})" if len(scores) > 1 else "1"
    # Попытки по прогонам: «1/1/2» — третий перевод принят со второго захода.
    tries = "/".join(str(x.get("attempts", 1)) for x in (r.get("runs") or [r]))
    cells = [r["date"][:10], _spec(r["translator"]), f"{med:.1f}", spread, tries]
    cells += [str(s["areas"][code]) for code, _, _ in r["key"]["areas"]]
    cells += [str(-sum(s["penalty"].values())) if s["penalty"] else "0",
              r["booktrans"], r["key"]["version"], _spec(r["judge"])]
    return "| " + " | ".join(cells) + " |"


def table_head(key):
    cells = ["date", "translator", "score", "runs", "attempts"] + [code for code, _, _ in key["areas"]]
    cells += ["penalty", "booktrans", "test", "judge"]
    return "| " + " | ".join(cells) + " |\n|" + "---|" * len(cells)


# ------------------------------------------------------------------ прогон

def judges(args, models, translator):
    """Цепочка судей. Судья одной семьи с переводчиком допущен по умолчанию:
    на проверке 1.4.0 самосуд себе не льстил (GPT-6 Sol поставил себе меньше,
    чем ему дал Opus), а вычёркивать его — значит отдавать целую семью
    моделей запасному судье с другой шкалой; один судья на всех важнее.
    `--self-edit never` возвращает запрет, `last` ставит родню в конец."""
    if (args.judge or "").strip().lower() == "none":
        return [], []                    # только перевод: суд — потом, в ту же папку
    fam = family(getattr(translator, "model", None))
    chain = parse_chain(args.judge or JUDGE_DEFAULT, args.agent)
    mode = getattr(args, "self_edit", None) or "allow"
    out, kin, dropped = [], [], []
    for name, m, eff in chain:
        # у agy усилие вшито в имя модели, а иные его модели ключа не знают вовсе
        a = models._agent(name, m, eff or (None if name == "agy" else "high"))
        same = family(m) == fam
        (out if not same or mode == "allow" else kin if mode == "last" else dropped).append(a)
    out += kin
    if not out:
        sys.exit(T("bench_judge_family", fam, args.judge or JUDGE_DEFAULT))
    return out, dropped


def mean(xs):
    """Итог серии — среднее, а не медиана. Книга из тридцати кусков выйдет
    средней по качеству, и каждая провальная глава в ней останется; медиана
    трёх прогонов худший выбрасывает целиком, а с ним и ноль за срыв модели."""
    return round(sum(xs) / len(xs), 1)


def _file_log(path):
    """Лог прогона — в файл: три перевода идут разом, и в общем логе их
    строки перемешались бы; в общий лог уходят только итоги."""
    def log(msg="", end="\n"):
        with open(path, "a", encoding="utf-8") as f:
            f.write(msg + end)
    return log


def _check_blocks(key, blocks):
    ids = {b["id"] for b in blocks}
    missing = [c["id"] for c in key["checks"]
               for b in c["blocks"] if not any(i.endswith("." + b) for i in ids)]
    if missing:
        sys.exit(T("bench_key_blocks", ", ".join(sorted(set(missing))[:8])))


@dataclass
class Draft:
    work: str
    blocks: list
    translation: dict
    translator: dict
    translation_time: Optional[float] = None


def _one(args, models, bench, work, who, log, main):
    """Штатный прогон с возобновлением по версии ключа."""
    key, T = bench["key"], lang.T
    os.makedirs(work, exist_ok=True)
    done = pipeline.lpath(work, "bench.json", args.to)
    if os.path.exists(done):
        # Прогон уже судился: повторный запуск в ту же папку досуживает
        # только то, что не доехало, а не платит за готовое второй раз.
        r = json.load(open(done, encoding="utf-8"))
        if r.get("key", {}).get("version") == key["version"]:
            main("  " + T("bench_run_kept", os.path.basename(work), f"{r['score']['score']:.1f}"))
            return dict(r, key=key)
    with locked(work, sys.argv[1:]):
        started = time.time()
        draft = _translate(args, models, bench, work, log, main)
        if draft is None:
            return _failed(args, bench, key, work, models.first("translator"),
                           time.time() - started, who, main)
        if not who:
            return None
        _, evaluate = _request(args, bench, draft, log, main, who=who)
        return evaluate(done)


def _translate(args, models, bench, work, log, main):
    """Черновик одного прогона. Только срыв модели даёт ноль."""
    book = os.path.join(work, "bench.fb2")
    with open(book, "w", encoding="utf-8") as f:
        f.write(bench["text"])
    a = _args_for(args, book)
    t0 = time.time()
    pipeline.note_version(work)
    r = Run(a, work, log, models, ["translate"])
    r.book()
    r.user_prompt()
    r.merge_meta()
    r.measure()
    if len(r.chunks) != 1:
        sys.exit(T("bench_chunks", len(r.chunks)))
    pipeline.FAULT.kind = None
    ok = r.step_translate()
    t_tr = time.time() - t0
    files = pipeline.chunk_files(pipeline.lpath(work, "tr", args.to))
    # Несделанный кусок конвейер пропускает, и шаг перевода может закончиться
    # «успешно» без перевода — поэтому судьба прогона решается по файлу, а не
    # по ответу шага. Модель сорвалась сама — прогон в серии нулём: иначе
    # модель, которая срывается каждый третий раз, выглядела бы надёжной.
    # Сбой роутера или лимит — не её вина, и прогон не в счёт.
    if not ok or not files:
        if getattr(pipeline.FAULT, "kind", None) == "model":
            return None
        sys.exit(T("bench_unfinished"))
    tr_json = json.load(open(files[-1][1], encoding="utf-8"))
    blocks = r.chunks[0]["blocks"]
    _check_blocks(bench["key"], blocks)
    translator = models.first("translator")
    # Имя модели в файле куска бывает пустым (haiku у claude): в лог и отчёт
    # тогда идёт имя из ключа --translator.
    if not tr_json.get("model"):
        tr_json["model"] = _who(translator)["model"]
    main("  " + T("bench_run_translated", os.path.basename(work), _mins(t_tr),
                  agent_mod.label(tr_json)))
    return Draft(work, blocks, tr_json, dict(_who(translator), model=tr_json["model"]), t_tr)


def _request(args, bench, draft, log, main, *, who=None, models=None, previous=()):
    """Один и тот же запрос для всех независимых оценок черновика."""
    key = bench["key"]
    work, blocks, tr_json = draft.work, draft.blocks, draft.translation
    translator, t_tr = draft.translator, draft.translation_time
    tr, footnotes = tr_json.get("tr", {}), tr_json.get("footnotes", [])
    code_pen = code_checks(blocks, tr, key["source"], args.to)
    # Лишние заходы за ответом по форме — тоже изъян модели: кусок стоил
    # конвейеру вдвое-втрое дороже, чем у той, что отвечает с первого раза.
    code_pen += [("RETRY", "s01", f"attempt {n}")
                 for n in range(2, int(tr_json.get("attempts") or 1) + 1)]
    system = "\n\n---\n\n".join(x for x in (
        judge_system(key, args.to, args.ui),
        lang.prompt("units")[0],
        (lang.prompt("sys_rules")[0] + "\n\n" + lang.rules(args.to))
        if lang.rules(args.to) else "") if x)
    prompt = judge_prompt(key, blocks, tr, footnotes)
    data = json.dumps([bench["name"], args.to, system, prompt, key, code_pen], sort_keys=True)
    fingerprint = hashlib.sha256(data.encode()).hexdigest()
    if who is None:
        # В tr иногда нет имени модели. Отчёту доверяем только для того же входа.
        for old in previous:
            if old.get("compatibility", {}).get("input") != fingerprint:
                continue
            model = old["translator"]["model"]
            if model != "?" and translator["model"] in ("?", model):
                translator = old["translator"]
                t_tr = old["time"]["translate"]
                break
        if translator["model"] == "?" and args.self_edit == "never":
            raise ValueError(T("bench_unknown"))
        who, _ = judges(args, models, argparse.Namespace(**translator))
    chain = [_who(a) for a in who]
    # Шаблон команды и аргументы агента могут содержать секреты.
    for entry in chain:
        options = {"cmd": args.agent_cmd, "agy": getattr(args, "agy_args", [])}.get(entry["provider"])
        if entry["provider"] == "openai":
            options = agent_mod.openai_url().rstrip("/")
        if options:
            entry["options"] = hashlib.sha256(json.dumps(options).encode()).hexdigest()
    signature = {"input": fingerprint, "chain": chain}

    def evaluate(path):
        log("")
        log(f"=== {T('bench_judging', agent_mod.label(who[0]))} ===")
        t1 = time.time()
        (verdicts, pens, remarks), meta, _ = pipeline._chain_run(
            who, system, prompt, args.retries, lambda out: parse_verdict(out, key), log)
        t_j = time.time() - t1
        pens = pens + code_pen
        s = score(key, verdicts, pens)
        judge = _who(who[meta.get("chain_index", 0)])
        if meta.get("model"):
            judge = dict(judge, model=meta["model"], effort=meta.get("effort") or judge["effort"])
        result = {
            "score": s, "key": key, "set": bench["name"], "to": args.to,
            "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "booktrans": release_version(),
            "translator": translator, "compatibility": signature,
            "judge": judge, "verdicts": verdicts, "penalties": pens, "remarks": remarks,
            "code_checks": code_pen, "footnotes": len(footnotes),
            "attempts": int(tr_json.get("attempts") or 1),
            "cost": {"translate": tr_json.get("cost_usd"), "judge": meta.get("cost_usd")},
            # Токены — когда агент их сообщает. У agy бывает счётчик токенов
            # без цены, поэтому в отчёте может быть расход токенов без суммы.
            "tokens": {"translate": tr_json.get("tokens"), "judge": meta.get("tokens")},
            "time": {"translate": t_tr, "judge": t_j}, "work": work,
        }
        pipeline._save(str(path), _slim(result), keep=False, stamp=False)
        main("  " + T("bench_run_judged", os.path.basename(work), f"{s['score']:.1f}",
                      len(key["checks"]) - sum(1 for v in verdicts.values() if v[0]),
                      -sum(s["penalty"].values())))
        return result
    return signature, evaluate


def _failed(args, bench, key, work, translator, t_tr, who, main):
    """Итог прогона, в котором модель так и не выдала перевод: все точки
    провалены, балл ноль. Лежит на диске, как осуждённый: повторный запуск
    в ту же папку его не переигрывает."""
    verdicts = {c["id"]: (False, lang.T("bench_model_failed")) for c in key["checks"]}
    s = score(key, verdicts, [])
    result = {
        "score": s, "key": key, "set": bench["name"], "to": args.to,
        "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "booktrans": release_version(), "translator": _who(translator),
        "judge": _who(who[0]) if who else {"provider": "", "model": "—", "effort": ""},
        "verdicts": verdicts, "penalties": [], "remarks": [], "code_checks": [],
        "footnotes": 0, "attempts": int(args.retries), "failed": "model",
        "cost": {"translate": None, "judge": None}, "tokens": {"translate": None, "judge": None},
        "time": {"translate": t_tr, "judge": 0}, "work": work,
    }
    json.dump(_slim(result), open(pipeline.lpath(work, "bench.json", args.to), "w",
                                  encoding="utf-8"), ensure_ascii=False, indent=1)
    main("  " + lang.T("bench_run_model_failed", os.path.basename(work)))
    return result


def _args_for(args, book):
    """Ключи прогона перевода: та же командная строка, но книга — текст
    набора, проход — один, разведки нет."""
    a = argparse.Namespace(**vars(args))
    a.book, a.only, a.chunks, a.scout = book, "translate", None, None
    return a


def _slim(r):
    """Итог в json без полного ключа: он большой и лежит в пакете."""
    k = r["key"]
    return dict(r, key={"version": k["version"], "source": k["source"],
                        "areas": k["areas"], "max": k["max"]})


def _saved(args, bench, sub):
    """Без Run.book и step_translate: ни записи исходника, ни перевода заголовков."""
    source = sub / "bench.fb2"
    if source.read_text(encoding="utf-8") != bench["text"].replace("\r\n", "\n"):
        raise ValueError(T("bench_wrong_source"))
    _, blocks, _, _ = extract.read_book(str(source))
    # Перевод уже сделан одним куском. Текущий --chunk-words к нему не относится.
    blocks = [b for b in blocks if not b.get("index")]
    _check_blocks(bench["key"], blocks)
    files = pipeline.chunk_files(str(sub / args.to / "tr"))
    if not files:
        raise ValueError(T("bench_bad_draft", args.to))
    tr = json.loads(Path(files[-1][1]).read_text(encoding="utf-8"))
    needed = {b["id"]: pipeline.fingerprint(b["text"]) for b in pipeline.translatable(blocks)}
    text = tr.get("tr", {})
    notes = tr.get("footnotes", [])
    if (not needed or any(not text.get(i, "").strip() for i in needed)
            or any(tr.get("src", {}).get(i, fp) != fp for i, fp in needed.items())
            or not isinstance(notes, list)
            or any(n.get("block") not in text or not n.get("text", "").strip() for n in notes)):
        raise ValueError(T("bench_bad_draft", args.to))
    info = {"provider": "?", "model": tr.get("model") or "?", "effort": ""}
    return Draft(str(sub), blocks, tr, info)


def _history(folder, signature, records, primary):
    """Снимок штатного вердикта нужен только при первом обращении к серии."""
    matches = [(p, r) for p, r in records if r.get("compatibility") == signature]
    if not matches and primary.get("compatibility") == signature and not primary.get("failed"):
        path = folder / f"{time.time_ns()}.json"
        pipeline._save(str(path), primary, keep=False, stamp=False)
        matches.append((path, primary))
    return matches


def _repeat(args, models, bench, root, log, n=None):
    target = args.judge_runs or 1
    if n is None:
        subs = sorted((p for p in root.glob("run*") if p.is_dir()
                       and re.fullmatch(r"run[1-9][0-9]*", p.name)), key=lambda p: int(p.name[3:]))
    else:
        subs = [root / f"run{i+1}" for i in range(n)]
    plans, errors, failed = {}, {}, []

    def prepare(sub):
        folder = sub / args.to
        primary = folder / "bench.json"
        old = json.loads(primary.read_text(encoding="utf-8")) if primary.exists() else {}
        history = folder / "judgments"
        failure = history / "failed.json"
        trace = _file_log(sub / "bench.log")
        if not n or pipeline.chunk_files(str(folder / "tr")):
            draft = _saved(args, bench, sub)
        else:
            version = bench["key"]["version"]
            if old.get("failed") and old["key"]["version"] == version:
                return None
            if failure.exists() and json.loads(failure.read_text(encoding="utf-8"))["version"] == version:
                return None
            draft = _translate(args, models, bench, str(sub), trace, log)
            if draft is None:
                pipeline._save(str(failure), {"version": version}, keep=False, stamp=False)
                log(T("bench_run_model_failed", sub.name))
                return None
        records = [(p, json.loads(p.read_text(encoding="utf-8")))
                   for p in sorted(history.glob("[0-9]*.json"))]
        sig, evaluate = _request(args, bench, draft, trace, log, models=models,
                                 previous=[r for _, r in records] + [old])
        return evaluate, _history(history, sig, records, old)[:target]

    def judge(sub):
        evaluate, records = plans[sub]
        folder = sub / args.to / "judgments"
        for _ in range(len(records), target):
            path = folder / f"{time.time_ns()}.json"
            records.append((path, evaluate(path)))

    def collect(jobs):
        for sub, future in jobs.items():
            try:
                result = future.result()
            except (Exception, SystemExit) as e:
                # Ответ поставщика может содержать закрытый адрес или параметры запроса.
                errors[sub.name] = T("bench_judge_error", type(e).__name__) if sub in plans else str(e)
                log("  " + T("bench_run_failed", sub.name, str(e)))
            else:
                yield sub, result

    # Держим замки от чтения черновиков до сохранения последнего ответа.
    with contextlib.ExitStack() as locks, cf.ThreadPoolExecutor(n) as pool:
        for sub in subs:
            if n:
                sub.mkdir(exist_ok=True)
            locks.enter_context(locked(str(sub), sys.argv[1:]))
        for sub, plan in collect({sub: pool.submit(prepare, sub) for sub in subs}):
            if plan is None:
                failed.append(sub.name)
            else:
                plans[sub] = plan
        ready = sum(len(records) for _, records in plans.values())
        log(T("bench_plan", len(plans), ready, target * len(plans) - ready))
        if not plans and not failed:
            sys.exit(T("bench_unfinished"))
        list(collect({sub: pool.submit(judge, sub) for sub in plans}))

    runs = {sub.name: records for sub, (_, records) in plans.items()}
    report, lines = _summary(bench["key"], runs, target, failed, errors)
    name = root / f"judgments-{args.to}-{time.time_ns()}"
    pipeline._save(str(name) + ".json", report, keep=False, stamp=False)
    Path(str(name) + ".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for line in lines:
        log(line)
    log(T("bench_saved", str(name) + ".md", str(name) + ".json"))
    return int(bool(errors))


def _summary(key, runs, target, failed, errors):
    groups = {}
    for name, records in runs.items():
        for path, r in records:
            groups.setdefault(_spec(r["judge"]), {}).setdefault(name, []).append((path, r))
    count = sum(map(len, runs.values()))
    total = len(runs) * target
    report = dict(target=target, completed=count, expected=total, failed=failed,
                  errors=errors, judges={})
    lines = [T("bench_coverage", count, total, len(failed))]
    if errors or failed or count < total:
        lines.append(T("bench_partial"))
    lines.extend(T("bench_run_failed", name, msg) for name, msg in errors.items())
    if len(groups) > 1:
        lines.append(T("bench_mixed"))
    for judge, drafts in groups.items():
        lines.extend(["", "## " + judge])
        rows = {}
        means = [0] * len(failed)
        for name, records in drafts.items():
            scores = [r["score"]["score"] for _, r in records]
            avg = sum(scores) / len(scores)
            means.append(avg)
            changes = {}
            for c in key["checks"]:
                hits = sum(r["verdicts"][c["id"]][0] for _, r in records)
                if 0 < hits < len(scores):
                    changes[c["id"]] = dict(text=c["text"], passed=hits, total=len(scores))
            rows[name] = dict(scores=scores, mean=avg, min=min(scores), max=max(scores),
                              inconsistent=changes, files=[str(p) for p, _ in records])
            spread = T("bench_spread", f"{min(scores)}–{max(scores)}", len(changes))
            lines.append(f"- {name} ({len(scores)}): {scores} → {avg:.1f}, "
                         + (spread if len(scores) > 1 else "—"))
            for cid, c in changes.items():
                lines.append(f"  - {cid} {c['passed']}/{c['total']} {c['text']}")
        report["judges"][judge] = dict(mean=mean(means), runs=rows)
        lines.append(T("bench_average", mean(means)))
    if failed and not groups:
        report["mean"] = 0
        lines.append(T("bench_average", 0))
    return report, lines


def run(args, log):
    """Весь бенчмарк: рабочая папка, N прогонов перевода и суда, среднее,
    отчёт. Прогоны идут разом, каждый пишет свой лог в своей папке."""
    T = lang.T
    bench = load_set(args.bench if args.bench != "-" else None)
    key = bench["key"]
    if args.to == key["source"]:
        sys.exit(T("bench_same_lang", key["source"]))
    if args.to not in lang.available_langs():
        sys.exit(f"нет правил для языка {args.to!r}; есть: "
                 f"{', '.join(lang.available_langs())}")
    models = Models(args, log)
    models.check()
    if (args.translator or "").strip().lower() == "none":
        return _repeat(args, models, bench, Path(args.work), log)
    translator = models.first("translator")
    who, dropped = judges(args, models, translator)
    for d in dropped:
        log("  " + T("bench_judge_dropped", agent_mod.label(d)))

    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
    # Испытуемый — в имени папки: рядом лежат прогоны разных моделей, и
    # различать их по дате неудобно. Косые, двоеточия и прочее, чего не
    # терпят Windows или Linux, — в дефисы; точка на конце Windows тоже не даёт.
    tag = re.sub(r"[^\w.-]+", "-", _spec(_who(translator))).strip("-.")
    base = f"benchmark-{key['source']}-{args.to}-{tag}-{stamp}"
    work = args.work or base + ".work"
    os.makedirs(work, exist_ok=True)
    n = 3 if args.bench_runs is None else max(1, args.bench_runs)
    if args.judge_runs is not None:
        return _repeat(args, models, bench, Path(work), log, n)
    log("")
    log("  " + T("bench_start", bench["name"], key["version"],
                 agent_mod.label(translator),
                 agent_mod.label(who[0]) if who else "—", n))
    subs = [os.path.join(work, f"run{i}") for i in range(1, n + 1)]
    results = [None] * n
    errors = []

    def job(i):
        try:
            results[i] = _one(args, models, bench, subs[i], who,
                              _file_log(os.path.join(subs[i], "bench.log")), log)
        except SystemExit as e:                   # прогон встал: остальные идут
            errors.append((subs[i], str(e)))
        except BaseException as e:                # noqa: BLE001
            errors.append((subs[i], repr(e)))
    with cf.ThreadPoolExecutor(n) as ex:
        for i in range(n):
            os.makedirs(subs[i], exist_ok=True)
            ex.submit(job, i)
    for sub, err in errors:
        log("  " + T("bench_run_failed", os.path.basename(sub), err.splitlines()[0][:200]))
    if not who:
        # Переводы готовы, суд отложен: тот же запуск с судьёй и `-w` в эту
        # папку переводить заново не станет.
        if errors:
            sys.exit(T("bench_unfinished"))
        log("  " + T("bench_translated_only", work))
        return
    done = [r for r in results if r]
    if not done:
        sys.exit(T("bench_unfinished"))

    scores = [r["score"]["score"] for r in done]
    med = mean(scores)
    # Разбивка по областям и провалы — у прогона, ближайшего к среднему.
    mid = min(done, key=lambda r: (abs(r["score"]["score"] - med), -r["score"]["score"]))
    final = dict(mid, runs=[_slim(r) for r in done], mean=med,
                 scores=scores, work=work,
                 date=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
    md = report_md(final, args.ui)
    lang.set_ui(args.ui)
    out_json = os.path.join(work, "bench.json")
    json.dump(_slim(final), open(out_json, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    report = os.path.join(os.path.dirname(os.path.abspath(work)) if args.work else ".",
                          os.path.splitext(os.path.basename(work))[0] + ".md")
    with open(report, "w", encoding="utf-8") as f:
        f.write(md)
    log("")
    for line in md.splitlines():
        log("  " + line)
    log("")
    log("  " + T("bench_saved", report, out_json))
    return 1 if errors else 0


# ------------------------------------------------------------- статистика

def _ver_ok(v, want):
    """Версия — точно; точка на конце — вся ветка: `1.4.` берёт 1.4 и 1.4.x.
    Звёздочки нет: zsh на `1.4.*` без совпавших файлов падает."""
    return any(v == w.rstrip(".") or v.startswith(w) if w.endswith(".") else v == w
               for w in want)


def run_files(root="."):
    """bench.json отдельных прогонов под root. Сводка серии (в ней `runs`)
    повторяет вердикты одного из прогонов и в счёт не идёт, как и прогон,
    где сломалась модель: его судья не видел."""
    for f in sorted(glob.glob(os.path.join(root, "benchmark-*.work", "**", "bench.json"),
                              recursive=True)):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if "runs" in d or d.get("failed") or not d.get("verdicts"):
            continue
        yield f, d


def stats(versions, root="."):
    """Доля прохождения каждой точки ключа. Модель — одна серия (переводчик
    с усилием и точкой), вес у всех серий равный: у кого прогонов больше,
    тот долю не перетягивает. По языкам перевода — порознь."""
    by_to = {}
    for _, d in run_files(root):
        k = d.get("key") or {}
        v = k.get("version", "") if isinstance(k, dict) else str(k)
        if not _ver_ok(v, versions):
            continue
        g = by_to.setdefault(d.get("to", "?"), {"series": {}, "checks": {}, "runs": 0})
        g["runs"] += 1
        for c in k.get("checks", []) if isinstance(k, dict) else []:
            g["checks"][c["id"]] = (c["area"], c["text"])
        g["series"].setdefault(_spec(d["translator"]), []).append(d["verdicts"])
    out = {}
    for to, g in by_to.items():
        rows = []
        for cid in sorted({c for runs in g["series"].values() for v in runs for c in v}):
            shares, hits, seen = [], 0, 0
            for runs in g["series"].values():
                got = [v[cid][0] for v in runs if cid in v]
                if got:
                    shares.append(sum(got) / len(got))
                    hits += sum(got)
                    seen += len(got)
            area, text = g["checks"].get(cid, ("?", ""))
            rows.append({"id": cid, "area": area, "text": text,
                         "models": sum(shares) / len(shares), "runs": hits / seen,
                         "series": len(shares)})
        rows.sort(key=lambda r: (-r["models"], r["id"]))
        out[to] = {"runs": g["runs"], "series": len(g["series"]), "rows": rows}
    return out


def run_stats(args, log):
    """`--bench-stats [ВЕРСИИ]`: без версии — версия встроенного ключа."""
    spec = args.bench_stats
    if spec == "-":
        spec = load_set(None)["key"]["version"]
    want = [w.strip() for w in spec.split(",") if w.strip()]
    res = stats(want, args.work or ".")
    if not res:
        sys.exit(T("bench_stats_none", ", ".join(want), os.path.abspath(args.work or ".")))
    easy = 0.95
    for to, g in sorted(res.items()):
        log("")
        log("  " + T("bench_stats_head", to, ", ".join(want), g["runs"], g["series"]))
        log("")
        log("  | " + T("bench_stats_cols") + " |")
        log("  |---|---|---:|---:|---:|---|")
        for r in g["rows"]:
            mark = " ◆" if r["models"] >= easy else ""
            log(f"  | {r['id']} | {r['area']} | {r['models']:.0%}{mark} | {r['runs']:.0%} "
                f"| {r['series']} | {r['text'][:90]} |")
        n = sum(r["models"] >= easy for r in g["rows"])
        log("")
        log("  " + T("bench_stats_easy", n, f"{easy:.0%}"))
    return 0
