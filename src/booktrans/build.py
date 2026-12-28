"""Сборка fb2 и проверки."""
import base64
import json
import os
import re
import xml.etree.ElementTree as ET
from collections import Counter
from xml.sax.saxutils import escape

from . import lang, output, pictures
from .pipeline import _blockmap as pipe_blockmap
from .pipeline import (all_notes, all_translations, chunk_files, fingerprint,
                       has_notes, lpath)
from .pipeline import mkparent, strip
from .tune import CAPTION

# Оговорка у цитаты, приведённой по чужому переводу. Умолчание на случай,
# если в правилах языка строки нет: молчать тут нельзя — читатель примет
# цитату за сверенную.
SOURCE_CAVEAT = ("Авторство перевода указано машиной по памяти и с изданием не сверено.")
# Вводная строка к списку цитат в «Деталях перевода».
DETAILS_SOURCES = ("Цитаты приведены по опубликованным переводам. Авторство указано машиной по памяти и с изданиями не сверено — проверьте, если это "
                   "важно:")


# Отбивка между смысловыми кусками служебного раздела. Пустая строка: писать
# в неё нечего, а каждый сборщик знает, чем её у себя изобразить.
ABOUT_GAP = ""


def _date(ts, code="ru"):
    return lang.fmt_date(ts, code)


def _work_span(work, code="ru", to=""):
    """Когда книгу переводили — по времени файлов кусков, а не по моменту
    сборки: пересобрать fb2 можно и через год."""
    times = []
    for sub in ("tr", "ed", "nt"):
        d = lpath(work, sub, to)
        if os.path.isdir(d):
            times += [os.path.getmtime(os.path.join(d, n))
                      for n in os.listdir(d) if n.endswith(".json")]
    if not times:
        return ""
    a, b = _date(min(times), code), _date(max(times), code)
    return a if a == b else f"{a} — {b}"


def _models(work, to=""):
    out = set()
    for sub in ("tr", "ed", "nt"):
        d = lpath(work, sub, to)
        if not os.path.isdir(d):
            continue
        for n in sorted(os.listdir(d)):
            if n.endswith(".json"):
                m = json.load(open(os.path.join(d, n), encoding="utf-8")).get("model")
                if m:
                    out.add(m)
    return sorted(out)

def version(code="ru"):
    """Чем именно переведена книга — для раздела «О переводе».

    Читатель, нашедший в переводе ошибку, должен понимать, к какой именно
    сборке она относится: конвейер меняется, и «переведено BookTrans» через
    год не значит ничего.

    Установлен из индекса — номер версии. Взят из репозитория — дата
    последнего изменения: номер там всё равно стоит от прошлого выпуска и
    соврал бы. Нет ни того ни другого — дата самого файла, который перевод
    и делал.

    Возвращает пару: выпуск ли это (тогда номер) и что именно писать.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    if not os.path.isdir(os.path.join(os.path.dirname(os.path.dirname(here)), ".git")):
        try:
            from importlib.metadata import version as _v
            return True, _v("booktrans")
        except Exception:                             # noqa: BLE001
            pass
    try:
        import subprocess
        r = subprocess.run(["git", "-C", here, "log", "-1", "--format=%ct"],
                           capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            return False, lang.fmt_date(float(r.stdout.strip()), code)
    except Exception:                                 # noqa: BLE001
        pass
    return False, lang.fmt_date(os.path.getmtime(os.path.join(here, "cli.py")), code)


def release_version():
    """Номер выпуска — из индекса, а нет его, так из pyproject рабочей копии."""
    try:
        from importlib.metadata import version as _v
        return _v("booktrans")
    except Exception:                                 # noqa: BLE001
        pass
    p = os.path.join(os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))), "pyproject.toml")
    try:
        m = re.search(r'^version\s*=\s*"([^"]+)"', open(p, encoding="utf-8").read(), re.M)
        return m.group(1) if m else "?"
    except OSError:
        return "?"


def banner(code="ru"):
    """Строка, какой конвейер представляется при запуске.

    Номер выпуска и, если работаем из репозитория, дата сборки: по ней видно,
    что это не выпущенная версия, а рабочая копия.
    """
    out = f"{PIPELINE} {release_version()}"
    release, ver = version(code)
    if not release:
        out += f" ({ver})"
    return out + " — " + lang.T("tagline")


def _ranges(nums):
    """1,2,3,7 → «1–3, 7»."""
    out, nums = [], sorted(nums)
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if j == i else f"{nums[i]}–{nums[j]}")
        i = j + 1
    return ", ".join(out)


def _chapter_of(blocks):
    """Идентификатор блока → номер главы. Главой считаем заголовок верхнего
    уровня; всё до первого заголовка относим к нулевой, служебной."""
    out, n = {}, 0
    for b in blocks:
        if b["kind"] == "title":
            n += 1
        out[b["id"]] = n
    return out


def _pass_models(work, sub, key, chapter, to=""):
    """Какие главы какой моделью пройдены: {модель: {глава: сколько блоков}}."""
    out, total = {}, {}
    d = lpath(work, sub, to)
    if not os.path.isdir(d):
        return out, total
    for n in sorted(os.listdir(d)):
        if not n.endswith(".json"):
            continue
        x = json.load(open(os.path.join(d, n), encoding="utf-8"))
        model = x.get("model") or "?"
        ids = x.get(key) or []
        if isinstance(ids, dict):
            ids = list(ids)
        for i in ids:
            ch = chapter.get(i)
            if ch:
                out.setdefault(model, {}).setdefault(ch, 0)
                out[model][ch] += 1
                total[ch] = total.get(ch, 0) + 1
    return out, total


def _pass_share(work, sub, key, to=""):
    """Сети прохода долями сделанного, от большей к меньшей.

    Считаем по блокам, а не по файлам кусков: один блок лежит в двух файлах,
    когда нарезка сдвинулась, и работа досталась той модели, что записала
    его последней. Порядок записи и берём — по нему же собирается книга.
    """
    who = {}
    for _, p in chunk_files(lpath(work, sub, to)):
        x = json.load(open(p, encoding="utf-8"))
        model = x.get("model") or "?"
        for i in x.get(key) or []:
            who[i] = model
    n = Counter(who.values())
    total = sum(n.values())
    return [(m, c / total) for m, c in n.most_common()] if total else []


def _models_line(work, sub, key, st, label, to=""):
    """Строка «Перевод: сеть (вся книга)» или с долями, если сетей несколько.

    Долю округляем не ниже процента: модель, взявшая один кусок из трёхсот,
    сделала мало, но сделала, и «0 %» об этом сказало бы неправду.
    """
    share = _pass_share(work, sub, key, to)
    if not share:
        return ""
    if len(share) == 1:
        names = f"{share[0][0]} ({st['details_all']})"
    else:
        names = ", ".join(f"{m} ({max(1, round(f * 100))} %)" for m, f in share)
    return label.format(models=names)


def _pass_line(work, sub, key, chapter, st, label, to=""):
    """Строка вида «Перевод: opus — главы 1–15; gemini — глава 16 (частично)»."""
    by, total = _pass_models(work, sub, key, chapter, to)
    if not by:
        return ""
    if len(by) == 1:
        return label.format(models=f"{next(iter(by))} ({st['details_all']})")
    parts = []
    for model, chs in sorted(by.items()):
        whole = [c for c, k in chs.items() if k == total[c]]
        part = [c for c in chs if c not in whole]
        bits = []
        if whole:
            bits.append(st["details_chapters"].format(chapters=_ranges(whole)))
        if part:
            bits.append(st["details_partly"].format(chapters=_ranges(part)))
        parts.append(f"{model} — {', '.join(bits)}")
    return label.format(models="; ".join(parts))


def details_lines(work, st, blocks, to=""):
    """Раздел «Детали перевода» в конце книги.

    Читателю эти сведения в начале книги не нужны, а тому, кто найдёт в
    переводе огрех, нужны обязательно: по ним видно, какая модель делала
    именно это место.
    """
    chapter = _chapter_of(blocks)
    body = []
    p = os.path.join(work, "source.json")
    if os.path.exists(p):
        src = json.load(open(p, encoding="utf-8"))
        if src.get("reader"):
            body.append(st["details_reader"].format(reader=src["reader"]))
        if src.get("formatter"):
            body.append(st["details_format"].format(models=src["formatter"]))
        if src.get("fixer"):
            body.append(st["details_fix"].format(models=src["fixer"]))
    p = lpath(work, "scout.json", to)
    if os.path.exists(p):
        m = json.load(open(p, encoding="utf-8")).get("model")
        if m:
            body.append(st["details_scout"].format(models=m))
    for sub, key, name in (("tr", "tr", "details_translate"),
                           ("ed", "blocks", "details_edit"),
                           ("vf", "src", "details_verify")):
        line = _pass_line(work, sub, key, chapter, st, st[name], to)
        if line:
            body.append(line)
    if not body:
        return "", []
    body.append(st["details_caveat"])
    # Цитаты по чужим переводам — списком, чтобы взявшийся сверять видел
    # объём работы, а не искал сноски по всей книге. У самой цитаты стоит
    # своя оговорка; здесь она не повторяется.
    src = _by_work(_source_items(work, to))
    if src:
        body.append(st.get("details_sources", DETAILS_SOURCES))
        for work_name, group in src:
            body.append("— " + group[0]["text"])
    return st["details_title"], body


def about_lines(work, st, code, to=""):
    """Служебный раздел «О переводе»: заголовок и абзацы.

    Собирается в одном месте, потому что нужен всем форматам: читатель
    epub или txt имеет такое же право знать, чем и когда переведена книга,
    как читатель fb2.
    """
    span = _work_span(work, code, to)
    release, when = version(code)
    num = release_version()
    if release:
        # Выпуск: номер точен, а даты сборки в пакете не записано — и
        # подставлять вместо неё день установки значило бы соврать.
        ver = st.get("about_release", "версия {version}").format(version=num)
    else:
        # Рабочая копия: номер в pyproject уже поднят под следующий выпуск,
        # поэтому одного его мало. Рядом идёт дата последнего изменения — по
        # ней и видно, что сборка не выпущенная. Слово «версия» тут нужно:
        # «(16 августа 2026)» читается как дата перевода, а это не она.
        ver = st.get("about_version", "версия {version} от {date}").format(
            version=num, date=when)
    who = f"<b>{PIPELINE}</b> ({ver}, {PIPELINE_URL})"
    # Чем и когда переведено — в начале книги, до оговорок: читатель решает
    # по этому, стоит ли читать дальше. Подробная разбивка по главам осталась
    # в «Деталях перевода» в конце — здесь она заняла бы полстраницы номеров.
    #
    # Раздел идёт четырьмя смысловыми кусками, между ними отбивка: девять
    # абзацев подряд читалка fb2 рисует сплошной стеной, и найти в ней нужную
    # строку нельзя. Пустая строка в списке и означает эту отбивку.
    groups = [
        [st["about_made"].format(pipeline=who)],
        [st.get("about_community", "")],
        [_models_line(work, "tr", "tr", st, st["details_translate"], to),
         _models_line(work, "ed", "blocks", st, st["details_edit"], to),
         _models_line(work, "vf", "src", st, st["details_verify"], to),
         st["about_date"].format(date=span) if span else ""],
        [st["about_quality"], st["about_caveat"], st.get("about_notes", "")],
        # Отказ от ответственности — своим куском: он не про качество
        # перевода, а про то, чего у читателя нет вовсе, и сливаться с
        # оговорками о ритмике и сносках ему не следует.
        [st.get("about_disclaimer", "")],
    ]
    body = []
    for g in groups:
        g = [x for x in g if x]
        if not g:
            continue
        if body:
            body.append(ABOUT_GAP)
        body += g
    return st["about_title"], body


def out_name(meta, fallback, with_series=False):
    """Имя выходного файла: «Фамилия Имя. Заглавие».

    Так книги называют в библиотеках, и в файловом списке они выстраиваются
    по авторам сами собой. Как имя делится на фамилию и остальное — см.
    output.author_parts: то же правило у карточки fb2.

    Заглавия нет вовсе — берём имя исходного файла и приписываем код языка.
    Без этого перевод fb2 в fb2 затёр бы сам исходник: имя-то одно и то же.
    """
    title = meta.get("title_target") or meta.get("title")
    if not title:
        code = meta.get("target_lang") or "tr"
        return f"{fallback}_{code}"
    # По ключу --name-series в имя входит цикл с номером: книги одного цикла
    # тогда выстраиваются по порядку чтения, а не по алфавиту заглавий.
    if with_series:
        ser = meta.get("series_target") or meta.get("series")
        no = re.sub(r"\.0$", "", str(meta.get("series_no") or "").strip())
        # Номер — двумя цифрами: список файлов сортируется по буквам, и
        # «10» без нуля вставала между «1» и «2». Дробные и нечисловые
        # номера («3.5», «II») не трогаем.
        if no.isdigit():
            no = no.zfill(2)
        if ser:
            title = f"{ser} {no}. {title}" if no else f"{ser}. {title}"
    given, surname, alias = output.author_parts(
        meta.get("author_target") or meta.get("author") or "", meta.get("author_surname"))
    who = " ".join(x for x in (surname, given) if x)
    if alias:
        who = f"{who} ({alias})" if who else f"({alias})"
    # Имя, кончающееся инициалом, точку уже несёт: «Tolkien J. R. R. Книга».
    name = (f"{who} {title}" if who.endswith(".") else f"{who}. {title}") if who else title
    # Двоеточие в заглавии — почти всегда «: », и типографская замена ему —
    # тире: «Xeelee: Endurance» → «Зили — Выносливость». Прочим запрещённым
    # знакам осмысленной замены нет, их глушит общая строка ниже.
    name = name.replace(": ", " — ")
    # знаки, недопустимые в именах файлов, и лишние пробелы
    name = re.sub(r'[/\\:*?"<>|\x00-\x1f]', "-", name)
    return re.sub(r"\s+", " ", name).strip(" .")[:180]


HEAD_KINDS = ("title", "subtitle")

# FB2 не знает <i> и <b> — в стандарте это <emphasis> и <strong>.
# Модель работает с привычной ей html-нотацией, а сборщик переводит её
# в разметку fb2.
FB2_INLINE = {
    "i": "emphasis", "em": "emphasis",
    "b": "strong", "strong": "strong",
    "s": "strikethrough", "del": "strikethrough", "strike": "strikethrough",
    "sub": "sub", "sup": "sup", "code": "code",
}

NOTE_PREFIX = "Прим. переводчика: "
EDITOR_NOTE = "Прим. ред."
PIPELINE = "BookTrans"
PIPELINE_URL = "https://github.com/sukamenev/booktrans"


def esc(s, links=None, notes_map=None):
    """Экранирует текст, разворачивая обратно инлайновую разметку.

    Номерные ярлыки <a1>..</a1> заменяются на настоящие ссылки: URL хранится
    в блоке и через модель не проходил, поэтому доезжает побайтово.
    """
    import html as _html
    s = _html.unescape(s)
    s = escape(output.math_text(s))            # простая формула — текстом
    s = re.sub(r"&lt;br\s*/?&gt;", " ", s)       # внутри <p> fb2 переноса нет
    # Сложная формула — картинкой: метку ставит сборка (см. output._inline).
    s = re.sub(r'&lt;imgmath name="([^"&]+)"/&gt;', r'<image l:href="#\1"/>', s)
    for src, dst in FB2_INLINE.items():
        s = s.replace(f"&lt;{src}&gt;", f"<{dst}>").replace(f"&lt;/{src}&gt;", f"</{dst}>")
    if links:
        for i, url in enumerate(links, 1):
            if not url:
                continue
            if "#" in url and not url.startswith("http"):
                # Ссылка на авторскую сноску: адрес внутри книги, и на выходе
                # он должен указывать на нашу собственную нумерацию. Ссылка
                # бывает и в соседний файл — берём только якорь.
                tgt = (notes_map or {}).get(url.split("#", 1)[1])
                if tgt:
                    anchor, num = tgt
                    # Видимый номер тоже наш: в оригинале сноска могла быть
                    # 332-й, а у нас она шестая, и читатель, нажав «332»,
                    # попадал бы не туда.
                    s = re.sub(rf"&lt;a{i}&gt;.*?&lt;/a{i}&gt;",
                               f'<a l:href="#{anchor}" type="note">[{num}]</a>',
                               s, flags=re.S)
                    continue
                # Ссылка на сноску, которой нет (например, текст сноски был в
                # конце главы и распознался как обычный абзац). Оставляем как
                # простой текст, убирая битую синюю ссылку.
                if url.startswith("#n"):
                    s = re.sub(rf"&lt;a{i}&gt;(.*?)&lt;/a{i}&gt;", r"\1", s, flags=re.S)
                    continue
                if not url.startswith("#"):
                    continue
                # Перекрёстная ссылка внутри книги: цель — блок, и его
                # идентификатор проставлен при сборке.
                s = s.replace(f"&lt;a{i}&gt;", f'<a l:href="{escape(url)}">')
                s = s.replace(f"&lt;/a{i}&gt;", "</a>")
                continue
            s = s.replace(f"&lt;a{i}&gt;", f'<a l:href="{escape(url)}">')
            s = s.replace(f"&lt;/a{i}&gt;", "</a>")
    s = re.sub(r"&lt;/?a\d+&gt;", "", s)      # ярлык без адреса — снять
    return re.sub(r'\[([^\]]+)\]\((https?://[^)]+)\)', r'<a l:href="\2">\1</a>', s)


def link_targets(blocks):
    """Блоки, на которые ссылаются изнутри книги: им нужен `id` в выходном
    файле, иначе ссылка ведёт в пустоту."""
    return {u[1:] for b in blocks for u in b.get("links", ())
            if u.startswith("#")}


def _note_key(url):
    # Относительная ссылка EPUB может вести в другой документ книги.
    if url.startswith("//") or re.match(r"^[a-zA-Z][\w+.-]*:", url):
        return ""
    return url.partition("#")[2]


def _anchor_explanation(text, bid, note, *, outside_link=True):
    """Оставить один знак пояснения и при необходимости вынести его за ссылку."""
    if not isinstance(note, dict):
        return output.strip_note_marks(text)
    text = output.anchor_note(text, bid, note.get("terms"))
    if not outside_link:
        return text
    token = output.NOTE_AT.format(bid)
    return re.sub(r"<a(\d+)>.*?</a\1>",
                  lambda m: m[0].replace(token, "") + token if token in m[0] else m[0],
                  text, flags=re.S)


def _resolve_notes(text, links, notes_map):
    """Сопоставить позиции в тексте с адресами, сохранив словесные подписи."""
    resolved = list(links or ())
    for i, url in enumerate(resolved, 1):
        target = notes_map.get(_note_key(url))
        if target:
            anchor, num = target
            resolved[i - 1] = "#" + anchor
            text = re.sub(rf"(<a{i}>(?:\s|<[a-z]+>|\[)*)\d+"
                          rf"((?:\s|</[a-z]+>|\])*</a{i}>)",
                          rf"\g<1>{num}\g<2>", text)
    return text, resolved


def build_book(work, meta, blocks, cover, dest, log, partial=False, images=None,
               source_pdf=None, image_format="auto"):
    from . import indexing
    blocks, index_tr = indexing.assemble(work, blocks, meta, partial)
    # Язык перевода — свойство прогона, и он же выбирает языковую часть
    # рабочей папки: `tr_ru` против `tr_de`.
    to = meta.get("target_lang", "")
    targets = link_targets(blocks)

    def aid(b):
        """Атрибут `id`, если на блок ссылаются изнутри книги."""
        return f' id="{b["id"]}"' if b["id"] in targets else ""

    tr, edited = all_translations(work, to)
    tr.update(index_tr)
    if edited:
        log("  " + lang.T("applied_edits", edited))

    # заголовки — из таблицы, чтобы одинаковые совпадали дословно
    hp = lpath(work, "headings.json", to)
    if os.path.exists(hp):
        heads = {k: v for k, v in json.load(open(hp, encoding="utf-8")).items()
                 if not k.startswith("_")}
        # Ключ ищем и по голому тексту тоже: в заголовке бывает ярлык ссылки
        # на сноску, и от того, разбирали книгу до или после его появления,
        # таблица заголовков не должна ломаться.
        key = lambda t: re.sub(r"\s+", "", strip(t))
        bare = {key(k): v for k, v in heads.items()}
        for b in blocks:
            if b["kind"] not in HEAD_KINDS or b.get("index"):
                continue
            v = heads.get(b["text"]) or bare.get(key(b["text"]))
            if v is not None:
                tr[b["id"]] = v

    # сквозные правки — точными строками: regex ломает согласование
    fp = lpath(work, "fixups.json", to)
    if os.path.exists(fp):
        n = 0
        for rule in json.load(open(fp, encoding="utf-8")).get("rules", []):
            # правило может быть привязано к одному блоку: слово бывает верным
            # в одном месте и неверным в другом, глобальная замена тут вредна
            scope = rule.get("blocks")
            for a, b in rule.get("pairs", {}).items():
                keys = scope if scope else list(tr)
                c = sum(tr[k].count(a) for k in keys if k in tr)
                if c:
                    for k in keys:
                        if k in tr:
                            tr[k] = tr[k].replace(a, b)
                    n += c
        if n:
            log("  " + lang.T("sweep_fixes", n))

    # Список литературы и листинги в книгу идут как есть: они не переводились
    # и непереведёнными не считаются. В листинге переведены комментарии — их
    # ставит на место code.swap, кода не касаясь.
    listings = pipe_blockmap(lpath(work, "code.json", to))
    for b in blocks:
        if b.get("drop"):
            continue
        if b.get("asis"):
            tr.setdefault(b["id"], listings.get(b["id"], b["text"]))
    missing = [b["id"] for b in blocks
               if not b.get("drop") and b["kind"] not in ("break", "image")
               and b["id"] not in tr]
    if missing and not partial:
        raise SystemExit(f"не переведено {len(missing)} блоков, например {missing[:6]}")
    src = {b["id"]: b["text"] for b in blocks}
    asis_ids = {b["id"] for b in blocks if b.get("asis")}
    b_asis = asis_ids.__contains__          # листинги и библиография: оригинал и так
    for i in missing:
        tr[i] = src[i]
    if missing:
        log("  " + lang.T("preview_left", len(missing)))

    # A legacy work directory already has translated paragraphs. Rebind
    # only marks we can find in them, on copies for the current export.
    # This fallback and source_pdf plumbing can be removed from 2027-02-01.
    pdf_notes = meta.get("pdf_note_pass")
    if source_pdf and pdf_notes is None:
        from copy import deepcopy
        from . import pdfnotes
        blocks = deepcopy(blocks)
        linked, pending = pdfnotes.bind(pdfnotes.read_anchors(source_pdf), blocks, tr)
        pdf_notes = {"linked": linked, "pending": pending}
    if pdf_notes and (pdf_notes["linked"] or pdf_notes["pending"]):
        log("  " + lang.T("pdf_note_links", pdf_notes["linked"], pdf_notes["pending"]))
    separate = bool(pdf_notes and pdf_notes["linked"])

    # Строки для читателя — на языке перевода, и нужны они обоим путям: и
    # сборщику fb2 ниже, и писателям остальных форматов. Берутся до сносок:
    # оговорка у цитаты — тоже строка для читателя.
    code = meta.get("target_lang", "ru")
    st = lang.book_strings(code)
    # сборка нужного формата по расширению. `.fb2.zip` — двойное: fb2 в
    # архиве, как его и раздают библиотеки. Оно вдвое легче: fb2 — простой
    # XML-файл, и картинки в нём лежат текстом, в base64.
    ext = os.path.splitext(dest)[1].lower()
    if ext == ".zip":
        ext = os.path.splitext(os.path.splitext(dest)[0])[1].lower() + ext
    linked = ext in (".epub", ".html", ".htm", ".md", ".markdown", ".fb2", ".fb2.zip")
    keys = Counter(b.get("note_id") or b["id"] for b in blocks
                   if linked and b["kind"] == "note" and not b.get("drop"))
    excluded = {b.get("note_id") or b["id"] for b in blocks
                if linked and b["kind"] == "note" and b.get("drop")} - keys.keys()
    ambiguous = {key for key, count in keys.items() if count > 1}
    if ambiguous:
        log("  " + lang.T("ambiguous_notes", len(ambiguous)))
    unavailable = ambiguous | excluded
    if unavailable:
        blocks = [dict(b, links=["" if _note_key(u) in unavailable else u for u in b["links"]])
                  if b.get("links") else b for b in blocks]
    if separate and not keys:
        st = dict(st, notes_title=st.get("translation_notes_title", st.get("notes_title", "Notes")))

    # Многоточия — к одному виду, если правила языка его задают. Правится
    # только собранная книга: слои перевода и правок лежат как были.
    glyph = lang.field(code, "ellipsis")
    if glyph:
        mark = lang.field(code, "ellipsis_after_mark")
        keep = {b["id"] for b in blocks if b.get("asis")}
        for k in tr:
            if k not in keep:
                tr[k] = lang.ellipsis(tr[k], glyph, mark)

    order = {b["id"]: i for i, b in enumerate(blocks)}
    dropped = {b["id"] for b in blocks if linked and b.get("drop")}
    notes = all_notes(work, order, to, excluded=dropped)
    notes = {k: v for k, v in notes.items() if k in tr}
    if glyph:
        for v in notes.values():
            if isinstance(v, dict) and isinstance(v.get("text"), str):
                v["text"] = lang.ellipsis(v["text"], glyph, mark)
    # Сноска сверки говорит от имени редактора: подпись курсивом в конце, как
    # принято в книгах. Переводческий префикс ей не нужен — флаг source_only
    # у всех писателей значит ровно «префикс не ставить».
    for v in notes.values():
        if v.get("editor"):
            v["text"] = (v["text"].rstrip()
                         + f' — <i>{st.get("editor_note", EDITOR_NOTE)}</i>')
            v["source_only"] = True
    # Оговорка про цитату — здесь, до развилки по форматам: она нужна читателю
    # любой книги, а не только fb2.
    say = st.get("source_caveat", SOURCE_CAVEAT)
    for v in notes.values():
        if v.get("source") and say and say not in v["text"]:
            v["text"] = v["text"].rstrip() + " " + say

    # Сноски бывают двух родов: авторские, пришедшие из самой книги, и
    # предложенные конвейером. Нумерация у них общая и идёт по порядку
    # текста — читателю всё равно, кто какую поставил.
    note_seq = []            # (якорь, номер, текст, из_книги_ли)
    nid = {}                 # блок -> якорь (сноска конвейера)
    notes_map = {}           # якорь из epub -> наш якорь (авторская)
    source_notes = {}       # якорь -> (ID исходного блока, ссылки)
    render_source_notes = linked and ext not in (".fb2", ".fb2.zip")
    added_no = 0
    for b in blocks:
        if linked and b.get("drop"):
            continue
        if b["kind"] == "note":
            a = f"n{len(note_seq) + 1}"
            key = b.get("note_id") or b["id"]
            if key not in ambiguous:
                notes_map[key] = (a, len(note_seq) + 1)
            bid = b["id"]
            if linked:
                source_notes[a] = (bid, b.get("links") or [])
            body = tr.get(bid, b["text"])
            if render_source_notes:
                body = _anchor_explanation(body, bid, notes.get(bid))
            note_seq.append((a, len(note_seq) + 1, body, True))
            if not render_source_notes:
                continue
        # У авторской сноски может быть своё переводческое пояснение.
        if b["id"] in notes:
            a = f"n{len(note_seq) + 1}"
            nid[b["id"]] = a
            v = notes[b["id"]]
            added_no += 1
            note_seq.append((a, added_no if separate else len(note_seq) + 1,
                             v["text"] if isinstance(v, dict) else v,
                             bool(isinstance(v, dict) and v.get("source_only"))))
    if linked:
        notes = {bid: notes[bid] for bid in nid}
    # Все адреса известны, в том числе для циклических ссылок.
    for i, (anchor, num, body, source) in enumerate(note_seq):
        if anchor in source_notes:
            bid, links = source_notes[anchor]
            body, links = _resolve_notes(body, links, notes_map)
            source_notes[anchor] = (bid, links)
            note_seq[i] = (anchor, num, body, source)
    if notes:
        log("  " + lang.T("notes_n", len(notes)))

    if ext in output.WRITERS:
        if ext != ".txt" and images:
            blocks, images = pictures.prepare(blocks, images, image_format)
        head, body = about_lines(work, st, code, to)
        
        meta_items = []
        if ext != ".tex":
            # For non-TeX formats, the user requested metadata to be explicitly visible
            # on the first page (title page equivalent).
            meta_items.append(("title", meta.get("title_target") or meta.get("title") or "Книга", "_meta_title", None, None, 1))
            # Имя автора — на языке перевода, как и заглавие: на титуле
            # «Узурпация» под именем «Sue Burke» читается так, будто перевели
            # половину. Издательство и год остаются как есть — это выходные
            # данные оригинала, по ним книгу ищут.
            who = meta.get("author_target") or meta.get("author")
            if who: meta_items.append(("p", who, "_meta_author", None, None, None))
            # Цикл на титуле нужен затем же, зачем он на бумажном: без него
            # читатель не знает, которую из трёх книг держит, а у файлов
            # цикла заглавия сходятся.
            ser = meta.get("series_target") or meta.get("series")
            if ser:
                no = str(meta.get("series_no") or "").strip()
                meta_items.append(("p", f"{ser}, {no}" if no else ser,
                                   "_meta_series", None, None, None))
            if meta.get("edition"): meta_items.append(("p", meta["edition"], "_meta_edition", None, None, None))
            if meta.get("publisher"): meta_items.append(("p", meta["publisher"], "_meta_pub", None, None, None))
            if meta.get("year"): meta_items.append(("p", meta["year"], "_meta_year", None, None, None))
        
        items = meta_items + [("title", head, "_about", None, None, 1)]
        items += [("gap" if t == ABOUT_GAP else "p", t, f"_about{i}", None, None, None)
                  for i, t in enumerate(body)]
        # У картинки в тексте лежит имя файла, а не проза, и перевода у неё
        # нет. Возьми мы `tr`, вышла бы пустая строка — картинки паковались в
        # книгу, но в тексте на них не оставалось ни одной ссылки.
        items += [(b["kind"],
                   b["text"] if b["kind"] == "image" else tr.get(b["id"], ""),
                   b["id"], b.get("links"), b.get("spans"), b.get("level"))
                  for b in blocks if not b.get("drop")]

        bilingual = meta.get("bilingual")

        def prepare_text(kind, text, bid, links):
            supports_links = kind in ("p", "verse", "title", "subtitle")
            original = src.get(bid, "") if bilingual and supports_links else ""
            resolve_note_links = render_source_notes and supports_links and bool(source_notes and links)
            # Знак пояснения ставим только в переводе, до перенумерации ссылок.
            if kind == "p":
                text = _anchor_explanation(text, bid, notes.get(bid), outside_link=resolve_note_links)
            if resolve_note_links:
                if original:
                    original, _ = _resolve_notes(original, links, notes_map)
                text, links = _resolve_notes(text, links, notes_map)
            return original, text, links

        bi_titles = {}
        prepared = []
        for kind, text, bid, links, *rest in items:
            original, text, links = prepare_text(kind, text, bid, links)
            output_kind = kind
            if original and original.strip():
                if kind in ("p", "verse") and not b_asis(bid):
                    original_kind, output_kind = ("orig", "ptr") if kind == "p" else ("origv", "vtr")
                    prepared.append((original_kind, output.strip_note_marks(original),
                                     bid + "_orig", links, None, None))
                elif kind in ("title", "subtitle") and bid not in index_tr and original != text:
                    # В оглавление идёт перевод, оригинал остаётся второй строкой заголовка.
                    bi_titles[bid] = original
            if kind not in ("p", "image") and isinstance(text, str):
                text = output.strip_note_marks(text)
            prepared.append((output_kind, text, bid, links, *rest))
        items = prepared
        dhead, dbody = details_lines(work, st, blocks, to)
        if dhead:
            items += [("title", dhead, "_details", None, None, 1)]
            items += [("p", t, f"_details{i}", None, None, None) for i, t in enumerate(dbody)]
        # Обложку получают все сборщики. Перечислять форматы поимённо здесь
        # было ошибкой: fb2 и tex в список не попали, и книга выходила без
        # обложки, хотя место под неё в обоих сборщиках есть. Кому она не
        # нужна, тот примет её в `**kw` и не заметит.
        kw = {"cover": cover}
        if ext == ".pdf":
            kw["tmp"] = work        # черновики LaTeX — в рабочую папку книги

        kw.update({
            "source_notes": source_notes,
            "note_seq": note_seq, "nid": nid, "notes_map": notes_map,
            "separate_note_labels": separate,
            "bi_titles": bi_titles,
            # Сборщик сам считает, сколько картинок вложил: из набора в книгу
            # идёт не всё, и сказать об этом может только он.
            "log": log, "lang": lang,
        })

        if ext in (".fb2", ".fb2.zip"):
            kw.update({
                "blocks": blocks, "tr": tr, "partial": partial,
                "bilingual": bool(meta.get("bilingual")),
                "bilingual_style": meta.get("bilingual_style") or "light",
                "about_head": head, "about_body": body,
                "details_head": dhead, "details_body": dbody,
                "esc": esc, "span_attr": output.span_attr
            })
        output.WRITERS[ext](dest, meta, items, notes, images or {},
                            st.get("note_prefix", NOTE_PREFIX).rstrip() + " ",
                            st, **kw)
        log(lang.T("built_file", dest, f"{os.path.getsize(dest) / 1024 / 1024:.1f}",
                   sum(1 for b in blocks if b["kind"] == "p")))
        
        return
    else:
        raise ValueError(f"Unknown format: {ext}")


# Разряды тысяч разделяют по-разному: «7,386» по-английски, «7386» или
# «7 386» по-русски, «7.386» по-немецки. Перед сверкой группы склеиваем,
# иначе честный перевод выглядит потерей двух чисел из трёх.
SEPS = ",.\u00a0\u202f\u2009 '\u2019"      # запятая, точка, пробелы, апостроф
GROUPED = re.compile(rf"\b\d{{1,3}}(?:[{re.escape(SEPS)}]\d{{3}})+(?!\d)")
GSEP = re.compile(rf"[{re.escape(SEPS)}]")


def _nums(t, group=True):
    # Теги заменяем пробелом, а не пустотой: «0,4.<sup>116</sup>» иначе даёт
    # «0,4.116», и разделитель разрядов склеивает число с номером сноски в
    # несуществующее 4116 — проверка ругалась на здоровый перевод.
    t = strip(t, " ")
    # Указатель сноски `[^1]` — не число текста.
    t = re.sub(r"\[\^\d+\]", " ", t)
    if group:
        t = GROUPED.sub(lambda m: GSEP.sub("", m.group()), t)
    return Counter(re.findall(r"\d+", t))


def _compound(t, n):
    """Число, слипшееся дефисом со словом: «88-страничный», «2-D skin cells».

    Это составное определение, и языки пишут его по-разному: английский
    разворачивает число в слова (eighty-eight-page), русский оставляет
    цифрой, — так что цифра честно пропадает в одну сторону и появляется в
    другую. Проверка считала это ошибкой, и на хорошо переведённой книге
    раздел краснел на пустом месте.

    Число только впереди: «COVID-19» и «MP-3» — обозначения, там цифра
    обязана уцелеть.

    Дефис необязателен: «3D» и «2D» пишутся слитно, а по-русски это
    «трёхмерный» и «двумерный». На книге о восприятии таких мест вышло
    пятнадцать — больше половины всего раздела. Прописная буква одна: у
    «5km» цифру терять нельзя, это мера.
    """
    return bool(re.search(rf"(?<![\w-]){re.escape(n)}-[^\W\d_]", t)
                or re.search(rf"(?<![\w-]){re.escape(n)}[A-ZА-ЯЁ](?![\w])", t))


# «part 1», «chapter 2» — отсылка внутрь самой книги, и по-русски она пишется
# словом: «в первой части». Десятилетие тоже: «the 1980s and ’90s» → «в
# восьмидесятых и девяностых». Число тут не сведение, а часть речи, и терять
# его не страшно; а вот тонуть настоящей потере среди сорока таких строк —
# страшно: раздел перестают читать.
SPELLED = (r"(?i)\b(?:part|chapter|book|volume|section|step|rule|principle)\s+{n}\b",
           # Десятилетие и век, азы «Parahumans 101», порядковое «5th»: словом.
           r"\b{n}[’']?s\b", r"[’']{n}0?s\b", r"(?i)\b[a-z]{2,}\s+(?={n}\b)101\b",
           r"\b{n}(?:st|nd|rd|th)\b")


def _spelled(s, n):
    return any(re.search(p.replace("{n}", re.escape(n)), s) for p in SPELLED)


# Мера, которую перевод обязан пересчитать, и мера, в которую он пересчитывает.
# Пересчёт меняет само число: «165 pounds» → «75 кг». Для проверки это выглядит
# сразу двумя бедами — цифра пропала и цифра появилась, — и оба раза напрасно.
IMPERIAL = (r"(?:pounds?|lbs?|ounces?|oz|inch(?:es)?|feet|foot|ft|yards?|miles?|"
            r"mph|mpg|psi|"
            r"gallons?|pints?|quarts?|acres?|fahrenheit|°\s?F)\b")
METRIC = (r"(?:кг|килограмм|г|грамм|см|сантиметр|мм|миллиметр|м|метр|км|километр|"
          r"л|литр|мл|гектар|градус|°\s?C|цельси|kg|cm|mm|km|ml|[gml])\w*\b")
# «98 degrees Fahrenheit», «сорок градусов Цельсия»: между числом и самой мерой
# стоит слово, и без него правило видит мерой «degrees».
GAP = r"\s*(?:degrees?\s+|градусов?\s+|по\s+)?"
HAS_METRIC = re.compile(rf"\d{GAP}{METRIC}", re.I)
HAS_IMPERIAL = re.compile(rf"\d{GAP}{IMPERIAL}|[a-z]\s+{IMPERIAL}", re.I)


def _power(t, n):
    """Число собралось обратно в степень: «1031» → «10<sup>31</sup>».

    Распознавание роняет верхний индекс, и в оригинале от 10³¹ остаётся
    «1031». Перевод возвращает степень на место — и проверка, снимающая теги
    пробелом, видит «10 31» и объявляет число пропавшим. Починку в ошибки
    записывать нельзя: цифры все на месте, изменилась только разметка.
    """
    return "<sup>" in t and n in Counter(re.findall(r"\d+", strip(t, "")))


def _measure(s, t, n, back=False):
    """Число изменилось, потому что меру пересчитали в систему СИ.

    Проверять надо обе стороны: без пересчёта в переводе это была бы честная
    потеря числа, а без имперской меры в оригинале — честная прибавка.
    Число, стоящее перед самой мерой, ищем точно; остальные числа блока
    правило не покрывает, и потеря среди них останется видна.
    """
    # Дробь «2,3 килограмма» разбирается на 2 и 3: обе половины — перед мерой.
    num = rf"(?<!\d){re.escape(n)}(?:[.,]\d+)?{GAP}"
    if back:       # число появилось в переводе: перед единицей СИ
        return bool(re.search(num + METRIC, t, re.I) and HAS_IMPERIAL.search(s))
    return bool(re.search(num + IMPERIAL, s, re.I) and HAS_METRIC.search(t))


# Время суток: английский пишет «2pm», «9:41 PM», русский — «14:00», «21:41».
# Час меняется, и проверка видела тут и пропажу цифры, и появление новой.
AMPM = re.compile(r"(?<![\d:])(\d{1,2})(:\d\d)?\s*([ap])\.?m\b", re.I)


def _clock(s, t, n, back=False):
    """Число — час 12-часовой записи, переписанный по 24-часовому кругу."""
    seen = set()
    for h, mins, ap in AMPM.findall(s):
        if not 1 <= int(h) <= 12:
            continue
        h24 = int(h) % 12 + (12 if ap.lower() == "p" else 0)
        if back:        # новое число перевода — этот час или его «:00»
            seen |= {str(h24), f"{h24:02d}"} | (set() if mins else {"00"})
        elif h == n and {str(h24), f"{h24:02d}"} & set(_nums(t)):
            return True
    return back and n in seen


def _ocr_digit(s, n):
    """Пропавшая цифра — это порча распознавания, а не потеря в переводе.

    В распознанном тексте цифра стоит на месте буквы: «1 have attended» — это
    I, «World War 11» — II, «5t. Paul» — St. Переводчик читает их верно и в
    перевод цифру не несёт, а проверка считала это ошибкой. На живой книге из
    девяноста таких сообщений верным не оказалось ни одного, и раздел, всегда
    красный, перестают читать вовсе.

    Спрашиваем только у распознанных книг: в набранной цифра стоит там, где
    её поставил автор, и пропасть ей не с чего.
    """
    if re.search(rf"[^\W\d_]{re.escape(n)}|{re.escape(n)}[^\W\d_]", s):
        return True          # приклеена к букве: 5t. Paul, fun7ishing, l3
    return len(n) <= 2       # одиночная на месте буквы: 1, 11, 5


def _more(log, n, T):
    """Сколько осталось за кадром. Молчаливый обрыв списка читается как
    «это всё», и человек проверяет восемь строк вместо двадцати двух."""
    if n > 0:
        log("     " + T("qa_more", n))


def _cut(s, n):
    """Обрезка по границе слова: обрывок посреди слова читать нечем."""
    s = " ".join(s.split())
    if len(s) <= n:
        return s
    return s[:n].rsplit(" ", 1)[0].rstrip(" ,;:.—-") + "…"


def review_report(work, log, T=None, to=""):
    T = T or lang.T
    """Места, которые просит посмотреть глазами.

    Редактор пишет такие замечания в каждом куске, но раньше они оседали в
    файлах и до человека не доходили. А это единственное, что машина сама
    проверить не может: сомнительный термин, двусмысленное место, оборот,
    в котором она не уверена.
    """
    items = []
    d = lpath(work, "ed", to)
    if os.path.isdir(d):
        for n in sorted(os.listdir(d)):
            if not n.endswith(".json"):
                continue
            x = json.load(open(os.path.join(d, n), encoding="utf-8"))
            t = (x.get("notes") or "").strip()
            if not has_notes(t):
                continue
            # Сверенное замечание показываем резолюциями сверщика: что
            # подтвердилось сноской, что исправлено, что снято. Человеку
            # остаётся только нерешённое — и след, чем кончилось остальное.
            vp = os.path.join(lpath(work, "vf", to), n)
            if os.path.exists(vp):
                v = json.load(open(vp, encoding="utf-8"))
                if v.get("remark") == fingerprint(t):
                    t = v.get("notes") or t
            items.append((x.get("index"), t))
    p = lpath(work, "review.md", to)
    if not items:
        # Замечания помечены номером куска. Убрали редактуру — файл обязан
        # уйти с ней: от прежней нарезки он остался бы лежать как свежий и
        # показывал бы совсем на другие места книги.
        if os.path.exists(p):
            os.unlink(p)
        return
    log("")
    log(T("review_head", len(items)))
    # В консоли — первая мысль замечания, целиком — в файле рядом с кусками.
    # Замечание бывает на полстраницы, и вываливать сорок таких в поток значит
    # смыть остальной отчёт.
    with open(mkparent(p), "w", encoding="utf-8") as f:
        for idx, t in items:
            f.write(f"## {idx:04d}\n\n{t}\n\n")
    for idx, t in items:
        log("  " + T("review_item", f"{idx:04d}", _cut(t, 300)))
    log("  " + T("review_file", p))


def unfinished_edits(work, log, T=None, to=""):
    """Куски, где правка оборвалась и кусок остался наполовину нетронутым.

    Файл редактуры при этом записан, и возобновление сочтёт кусок готовым —
    сам он никогда не переделается. Поэтому список нужен в конце каждого
    прогона, а не только в тот раз, когда обрыв случился.
    """
    T = T or lang.T
    items = []
    d = lpath(work, "ed", to)
    if not os.path.isdir(d):
        return
    for n in sorted(os.listdir(d)):
        if not n.endswith(".json"):
            continue
        x = json.load(open(os.path.join(d, n), encoding="utf-8"))
        if x.get("stopped_at"):
            items.append((x.get("index"), x["stopped_at"], len(x.get("blocks") or [])))
    if not items:
        return
    log("")
    log(T("edits_unfinished", len(items)))
    for idx, at, total in items:
        log("  " + T("edits_unfinished_item", f"{idx:04d}", at, total))
    log("  " + T("edits_unfinished_hint",
                 ",".join(str(i) for i, _, _ in items)))


# Название произведения в пояснении редактора: первое, что взято в кавычки
# или в звёздочки. Пишет он свободным текстом — «У. Джеймс, „Принципы
# психологии“, глава IX, перевод И. И. Лапшина», — и название единственное,
# что в этих пояснениях стоит одинаково.
WORK = re.compile(r"[«\"“„]([^«»\"“”„]{3,80})[»\"”“]|\*([^*\n]{3,80})\*")


def _source_items(work, to=""):
    """Цитаты, приведённые по чужому переводу: по одной на понятие."""
    out, seen = [], set()
    for sub, key in (("tr", "footnotes"), ("ed", "footnotes"), ("nt", "notes")):
        d = lpath(work, sub, to)
        if not os.path.isdir(d):
            continue
        for n in sorted(os.listdir(d)):
            if not n.endswith(".json"):
                continue
            for it in json.load(open(os.path.join(d, n), encoding="utf-8")).get(key) or []:
                if it.get("kind") == "source" and it["term"].lower() not in seen:
                    seen.add(it["term"].lower())
                    out.append(it)
    return out


def _by_work(items):
    """Цитаты, сгруппированные по названию произведения.

    Порядок сохраняем: первое появление задаёт место группы в списке. Без
    названия — своя группа на каждую, такие ни с чем не сверяются.
    """
    out, at = [], {}
    for it in items:
        m = WORK.search(it["text"])
        key = (m.group(1) or m.group(2)).strip(" .,;:") if m else None
        if key and key.lower() in at:
            out[at[key.lower()]][1].append(it)
            continue
        if key:
            at[key.lower()] = len(out)
        out.append((key or it["term"], [it]))
    return out


def sources_report(work, log, T=None, to=""):
    T = T or lang.T
    """Все цитаты, приведённые по чужому переводу, — списком.

    Поиск источника агенту недоступен, и проверить, действительно ли текст
    взят из издания, машина не может. Значит, единственная надёжная проверка —
    человеческая, и список нужен, чтобы она заняла минуты, а не чтение всей
    книги.
    """
    items = []
    for sub, key in (("tr", "footnotes"), ("ed", "footnotes"), ("nt", "notes")):
        d = lpath(work, sub, to)
        if not os.path.isdir(d):
            continue
        for n in sorted(os.listdir(d)):
            if n.endswith(".json"):
                for it in json.load(open(os.path.join(d, n), encoding="utf-8")).get(key) or []:
                    if it.get("kind") == "source":
                        items.append(it)
    if not items:
        return
    log("")
    log(T("sources_head", len(items)))
    seen, uniq = set(), []
    for it in items:
        k = it["term"].lower()
        if k not in seen:
            seen.add(k)
            uniq.append(it)

    def one(it, pad=""):
        flag = "  !! по памяти" if "памят" in it["text"].lower() else ""
        log(f"{pad}  [{it['block']}] {it['term']}{flag}")
        log(f"{pad}      {_cut(it['text'], 150)}")

    for work, group in _by_work(uniq):
        # Одну и ту же книгу редактор приписывает разным переводчикам, а одну
        # и ту же фразу передаёт в двух кусках по-разному — куски правятся
        # порознь и друг друга не видят. Существует ли перевод, машина
        # проверить не может, но противоречие внутри книги видно и без
        # вывода: достаточно поставить такие места рядом.
        if len(group) < 2:
            one(group[0])
            continue
        log("  " + T("sources_same", work, len(group)))
        for it in group:
            one(it, "  ")
    log("  " + T("sources_hint"))


def usage_report(work, log, T=None, to=""):
    T = T or lang.T
    """Что израсходовано: по моделям и по проходам.

    Считается по файлам кусков, а не по счётчику в памяти: пересборка через
    неделю покажет то же самое, и прерванный прогон не потеряет учёт.
    """
    rows = {}

    def add(step, name, x):
        k = (step, name, x.get("model") or "?")
        r = rows.setdefault(k, {"n": 0, "usd": 0.0, "in": 0, "cached": 0, "out": 0})
        r["n"] += 1
        r["usd"] += x.get("cost_usd") or 0
        tok = x.get("tokens") or {}
        for f in ("in", "cached", "out"):
            r[f] += tok.get(f) or 0

    # Порядок проходов — конвейерный, а не алфавитный: сводка читается как
    # история прогона.
    for step, (sub, name) in enumerate((("tr", T("pass_tr")), ("ed", T("pass_ed")),
                                        ("vf", T("pass_vf")), ("nt", T("pass_nt")))):
        d = lpath(work, sub, to)
        if not os.path.isdir(d):
            continue
        for n in sorted(os.listdir(d)):
            if not n.endswith(".json"):
                continue
            x = json.load(open(os.path.join(d, n), encoding="utf-8"))
            add(step, name, x)
    ip = lpath(work, "index.json", to)
    if os.path.exists(ip):
        with open(ip, encoding="utf-8") as stream:
            for x in json.load(stream).get("usage", []):
                add(4, T("pass_index"), x)
    if not rows:
        return
    # Токены — тысячами, кэш — долей входа; пусто там, где поставщик счёта
    # не называет.
    kilo = lambda v: f"{v / 1000:.0f}" if v else ""      # noqa: E731
    share = lambda r: f"{100 * r['cached'] / r['in']:.0f}" if r["in"] else ""  # noqa: E731

    def line(name, model, r):
        log(f"  {name:12s} {model:22s} {r['n']:9d} {kilo(r['in']):>11s} "
            f"{share(r):>8s} {kilo(r['out']):>12s} {r['usd']:8.2f}")

    log("")
    log(T("usage"))
    log(f"  {T('usage_pass'):12s} {T('usage_model'):22s} {T('usage_reqs'):>9s} "
        f"{T('usage_in'):>11s} {T('usage_cached'):>8s} {T('usage_out'):>12s} {'$':>8s}")
    tot = {"n": 0, "usd": 0.0, "in": 0, "cached": 0, "out": 0}
    for (_, name, model), r in sorted(rows.items()):
        line(name, model, r)
        for k in tot:
            tot[k] += r[k]
    line(T("usage_sum"), "", tot)
    log("  " + T("usage_note_scout"))
    log("  " + T("usage_note_sub"))


def _script_of_text(texts):
    """Какой письменностью написан оригинал, если язык книги не указан.

    В pdf его нет почти никогда, и проверка на непереведённые куски молча
    пропускалась: «пропущено — оригинал и перевод пишутся одной
    письменностью (?)». Считать буквы дешевле и вернее, чем гадать.
    """
    best, most = None, 0
    joined = " ".join(list(texts)[:400])
    for name, rng in lang.SCRIPTS.items():
        n = len(re.findall(f"[{rng}]", joined))
        if n > most:
            best, most = name, n
    return best if most >= 200 else None


def _meta(work):
    """Что чтение записало о книге. Нет файла — нечего и говорить."""
    try:
        return json.load(open(f"{work}/book.json", encoding="utf-8")).get("meta") or {}
    except (OSError, ValueError):
        return {}


def qa(work, blocks, log, T=None, src_lang=None, to="ru", ocr=False):
    T = T or lang.T
    src = {b["id"]: b["text"] for b in blocks
           if b["kind"] not in ("break", "image") + HEAD_KINDS
           and not b.get("asis")}
    tr, edited = all_translations(work, to)
    problems = 0

    log(T("qa1"))
    missing = [i for i in src if i not in tr]
    if missing:
        problems += len(missing)
        log("   " + T("qa1_bad", len(missing), len(src), missing[:6]))
    else:
        log("   " + T("qa1_ok", len(src)) + (T("qa1_edited", edited) if edited else ""))
    # Полнота считалась от собранной книги, а до неё текст успевает пропасть:
    # разметка выбрасывает колонтитулы и оглавление, а заодно, случается, и
    # авторские абзацы. Сверять это может только чтение — там ещё виден
    # исходник, — но сказать вслух должны проверки.
    meta = _meta(work)
    if meta.get("dropped"):
        log("   " + T("qa1_dropped", meta["dropped"], meta.get("dropped_words", 0)))
    if meta.get("skip_undone"):
        log("   " + T("qa1_undone", meta["skip_undone"]))

    log(T("qa2"))
    lost, junk, word, gained = [], set(), set(), []
    spelled, si, sup, clock = set(), set(), set(), set()
    for i, s in src.items():
        if i not in tr:
            continue
        # Тот же знак бывает и разделителем разрядов, и десятичной запятой:
        # «.003 per cent» → «0,003 процента». Какое прочтение верное, из текста
        # не видно, поэтому число считаем уцелевшим, если оно нашлось хоть при
        # одном из двух.
        a, b = _nums(s), _nums(tr[i]) | _nums(tr[i], group=False)
        bad = sorted(a - b)
        if ocr:
            junk |= {i for x in bad if _ocr_digit(s, x)}
            bad = [x for x in bad if not _ocr_digit(s, x)]
        word |= {i for x in bad if _compound(s, x)}
        bad = [x for x in bad if not _compound(s, x)]
        spelled |= {i for x in bad if _spelled(s, x)
                    or lang.spelled_out(tr[i], x, to)}
        bad = [x for x in bad if not (_spelled(s, x)
                                      or lang.spelled_out(tr[i], x, to))]
        si |= {i for x in bad if _measure(s, tr[i], x)}
        bad = [x for x in bad if not _measure(s, tr[i], x)]
        clock |= {i for x in bad if _clock(s, tr[i], x)}
        bad = [x for x in bad if not _clock(s, tr[i], x)]
        sup |= {i for x in bad if _power(tr[i], x)}
        bad = [x for x in bad if not _power(tr[i], x)]
        if bad:
            lost.append((i, bad))
        # Обратная сторона: цифра, которой в оригинале не было. Сверить её не
        # с чем — ни оригинала, ни источника у машины нет, — а появиться она
        # может и от правки распознанной даты, и от пересчёта в другие
        # единицы. Поэтому не ошибка, а строка «посмотрите глазами».
        new = sorted(_nums(tr[i]) - (a | _nums(s, group=False)))
        word |= {i for x in new if _compound(tr[i], x)}
        new = [x for x in new if not _compound(tr[i], x)]
        # Оригинал пишет число словом, перевод — цифрой: «двенадцати лет» →
        # «12 years». Это выбор записи, а не взявшееся ниоткуда сведение.
        spelled |= {i for x in new if lang.spelled_out(s, x, src_lang)}
        new = [x for x in new if not lang.spelled_out(s, x, src_lang)]
        si |= {i for x in new if _measure(s, tr[i], x, back=True)}
        new = [x for x in new if not _measure(s, tr[i], x, back=True)]
        clock |= {i for x in new if _clock(s, tr[i], x, back=True)}
        new = [x for x in new if not _clock(s, tr[i], x, back=True)]
        if new:
            gained.append((i, new))
    if lost:
        problems += len(lost)
        log("   " + T("qa2_bad", len(lost)))
        for i, x in lost[:8]:
            log(f"     {i}  {x}")
        _more(log, len(lost) - 8, T)
    elif not (junk or word):
        log("   " + T("qa2_ok"))
    if junk:
        log("   " + T("qa2_ocr", len(junk)))
    if word:
        log("   " + T("qa2_word", len(word)))
    if spelled:
        log("   " + T("qa2_spelled", len(spelled)))
    if si:
        log("   " + T("qa2_si", len(si)))
    if clock:
        log("   " + T("qa2_clock", len(clock)))
    if sup:
        log("   " + T("qa2_sup", len(sup)))
    if gained:
        log("   " + T("qa2_new", len(gained)))
        for i, x in gained[:5]:
            log(f"     {i}  {x}")
        _more(log, len(gained) - 5, T)

    log(T("qa3"))
    # Отклонение считаем от собственной середины книги, а не от готовых
    # границ: русский текст длиннее английского примерно на десятую часть,
    # а китайский короче русского втрое, и одни и те же пороги пометили бы
    # всю книгу целиком.
    ratios = {i: len(strip(tr[i])) / len(strip(s))
              for i, s in src.items() if i in tr and len(strip(s)) >= 40}
    odd = []
    if ratios:
        mid = sorted(ratios.values())[len(ratios) // 2] or 1.0
        for i, r in ratios.items():
            if r / mid < 0.55 or r / mid > 2.2:
                odd.append((round(r, 2), i))
        log("   " + T("qa3_mid", f"{mid:.2f}"))
    if odd:
        log("   " + T("qa3_bad", len(odd)))
        for r, i in sorted(odd)[:8]:
            log(f"     {i}  ({r})")
        _more(log, len(odd) - 8, T)
    else:
        log("   " + T("qa3_ok"))

    log(T("qa4"))
    # Ищем в переводе куски, написанные письменностью оригинала. Если
    # оригинал и перевод пишутся одинаково (немецкий → французский),
    # искать нечего — проверку пропускаем, а не выдаём книгу целиком.
    ssc, tsc = lang.script_of(src_lang) or _script_of_text(src.values()), lang.script_of(to)
    if ssc and tsc and ssc != tsc:
        rng = lang.SCRIPTS[ssc]
        pat = re.compile(rf"[{rng}]{{4,}}")
        # Идём по блокам книги, а не по переводам: перевод есть и у того, что
        # потом пометили `asis`, — в книгу он не пойдёт, и спрашивать с него
        # нечего.
        left = [i for i in src if i in tr and len(pat.findall(strip(tr[i]))) >= 3]
        if left:
            log("   " + T("qa4_bad", len(left)))
            # Показываем найденное, а не начало блока. Начало почти всегда на
            # языке перевода, и по нему не видно, на что правило сработало:
            # на именах, на названиях в сноске или на абзаце, который остался
            # непереведённым. Раздел из-за этого читать было нечем.
            for i in left[:8]:
                found, seen = [], set()
                for w in pat.findall(strip(tr[i])):
                    if w.lower() not in seen:
                        seen.add(w.lower())
                        found.append(w)
                log(f"     {i}: {_cut(' · '.join(found), 80)}")
            _more(log, len(left) - 8, T)
        else:
            log("   " + T("qa4_none"))
    else:
        log("   " + T("qa4_skip", ssc or "?"))

    # Раздела нет вовсе, когда нет правил: строка «правил нет» в каждом
    # Ссылка на сноску — единственное место, где потеря видна наверняка:
    # номер стоит и в оригинале, и в переводе, сверять его не с чем не надо.
    # Пропадает она молча, сноска остаётся в конце книги без хозяина, а
    # проверка чисел ловила такое вперемешку с десятками ложных тревог.
    log(T("qa5"))
    marks = re.compile(r"<sup>\s*(\d+)\s*</sup>")
    lost_ref = []
    for i, s in src.items():
        if i not in tr:
            continue
        gone = Counter(marks.findall(s)) - Counter(marks.findall(tr[i]))
        if gone:
            lost_ref.append((i, sorted(gone.elements())))
    total_ref = sum(len(marks.findall(s)) for s in src.values())
    if lost_ref:
        problems += len(lost_ref)
        log("   " + T("qa5_bad", sum(len(x[1]) for x in lost_ref), total_ref))
        for i, ns in lost_ref[:8]:
            log(f"     {i}: {', '.join(ns)}")
        _more(log, len(lost_ref) - 8, T)
    else:
        log("   " + T("qa5_ok", total_ref))

    # прогоне ничего не проверяет и читается как замечание. Про terms.json
    # сказано в README, там ему и место.
    rules = {}
    tp = lpath(work, "terms.json", to)
    if os.path.exists(tp):
        rules = {k: v for k, v in json.load(open(tp, encoding="utf-8")).items()
                 if not k.startswith("_")}
    if rules:
        log(T("qa6"))
        for en, ru in rules.items():
            ids = [i for i, s in src.items() if re.search(re.escape(en), s, re.I)]
            bad = [i for i in ids if i in tr and not re.search(ru, tr[i], re.I)]
            if bad:
                problems += len(bad)
                log("   " + T("qa6_bad", repr(en), ru, len(bad), len(ids)))
                for i in bad[:4]:
                    log(f"     {i}: {strip(tr[i])[:90]}")

    # Служебная речь в готовом тексте: идентификаторы блоков и маркеры
    # конвертов не имеют права дожить до сборки. На живой книге отчёт
    # сверщика приклеился к исправлению абзаца и уехал к читателю.
    # Имена по справочнику: оригинал в блоке есть, перевода нет ни в одной
    # форме. Сверка получает то же самое замечанием и чинит или снимает;
    # здесь — остаток после неё, глазами.
    log(T("qa8"))
    rp = lpath(work, "scout.md", to)
    if os.path.exists(rp):
        from .pipeline import name_gaps, split_ref
        rows = split_ref(open(rp, encoding="utf-8").read())[1]
        gaps = name_gaps(rows, src, tr, to)
        per = Counter()
        for i, pairs in gaps.items():
            for o, t in pairs:
                per[(o, t)] += 1
        if per:
            log("   " + T("qa8_bad", sum(per.values()), len(gaps)))
            for (o, t), n in per.most_common(8):
                ex = next(i for i, ps in gaps.items() if (o, t) in ps)
                log(f"     {o} → «{t}»: {n} ({ex})")
            _more(log, len(per) - 8, T)
        else:
            log("   " + T("qa8_ok"))
    else:
        log("   " + T("qa8_none"))

    log(T("qa7"))
    svc = re.compile(r"\bs\d+\.b\d+\b|\bb\d{4}\b|\[\[\[")
    dirty = [i for i, t in tr.items() if i in src and svc.search(t)]
    ndirty = []
    for sub in ("tr", "ed", "vf", "nt"):
        for _, p_ in chunk_files(lpath(work, sub, to)):
            for fn in (json.load(open(p_, encoding="utf-8")).get("footnotes")
                       or []):
                if svc.search(fn.get("text", "") + fn.get("term", "")):
                    ndirty.append(fn.get("block"))
    # Задвоенный абзац: сверка промахнулась идентификатором — и соседний
    # блок стал копией. Авторские рефрены короче и не идут стеной подряд.
    dup, prev = [], ("", None)
    for b in blocks:
        i = b["id"]
        if i not in tr or i not in src:
            continue
        cur_ = " ".join(tr[i].split()).casefold()
        if len(cur_) > 80 and cur_ == prev[0] \
                and " ".join(src[i].split()).casefold() != \
                    " ".join(src.get(prev[1], "").split()).casefold():
            dup.append((prev[1], i))
        prev = (cur_, i)
    if dirty or ndirty or dup:
        problems += len(dirty) + len(ndirty) + len(dup)
        if dirty:
            log("   " + T("qa7_bad", len(dirty)))
            for i in dirty[:6]:
                log(f"     {i}: {strip(tr[i])[:90]}")
        if ndirty:
            log("   " + T("qa7_note", len(ndirty)))
        if dup:
            log("   " + T("qa7_dup", len(dup)))
            for a, b_ in dup[:6]:
                log(f"     {a} = {b_}")
    else:
        log("   " + T("qa7_ok"))

    log("")
    log(T("qa_total", problems))
    return problems
