#!/usr/bin/env python3
"""Проверка командной строки: этапы, номера кусков, замок папки, лог.

Всё это — механика запуска, которая не зовёт модель и ломается тихо:
пропущенный этап не падает, а просто не делается; снятый замок пускает
второй прогон в ту же папку; лишняя пустая строка в логе никого не
остановит, а читать его станет труднее.

    python3 tests/cli_check.py
"""
import contextlib
import io
import os
import shutil
import signal
import sys
import tempfile
from unittest.mock import Mock, patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

from booktrans import cli, extract, lang, pipeline          # noqa: E402
from booktrans.run import Run, chunk_numbers, locked        # noqa: E402

for k in list(os.environ):
    if k.startswith("BT_"):
        del os.environ[k]


def args(*argv):
    return cli.parser("ru").parse_args(["книга.epub", *argv])


def main():
    bad = seen = 0
    lang.set_ui("ru")

    def ok(name, cond, got=""):
        nonlocal bad, seen
        seen += 1
        print(f"  {name:52} {'совпадает' if cond else 'РАСХОЖДЕНИЕ'}"
              + ("" if cond else f"   вышло: {got}"))
        bad += not cond

    # ---- этапы
    got = cli.steps_of(args())
    ok("без ключей — все этапы по порядку", got == list(cli.STEPS), got)
    got = cli.steps_of(args("--only", "build"))
    ok("--only оставляет один", got == ["build"], got)
    got = cli.steps_of(args("--skip", "edit,verify"))
    ok("--skip выбрасывает названные",
       got == [s for s in cli.STEPS if s not in ("edit", "verify")], got)
    ok("notes — только через --only", "notes" not in cli.STEPS
       and cli.steps_of(args("--only", "notes")) == ["notes"])
    ok("формат картинок по умолчанию — auto", args().image_format == "auto")
    ok("формат картинок можно принудительно сделать PNG",
       args("--image-format", "png").image_format == "png")

    # ---- книжный указатель: публичный ключ, режимы и отсутствие старого имени
    ok("указатель по умолчанию — auto", args().book_index == "auto")
    for mode in ("auto", "translated", "bilingual", "omit"):
        got = args("--book-index", mode)
        ok("--book-index " + mode, got.book_index == mode, got.book_index)
    got = args("--bilingual", "--book-index", "translated")
    ok("вид указателя не зависит от двуязычия книги",
       got.bilingual and got.book_index == "translated")
    for option, value in (("--index", "omit"), ("--book-index", "unknown")):
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                args(option, value)
            except SystemExit as exc:
                ok(option + " " + value + " отклоняется", exc.code == 2)
            else:
                ok(option + " " + value + " отклоняется", False)

    # ---- объём книги и отдельный порог проверки языка
    def check_stop(name, check, messages, stop):
        messages.clear()
        try:
            check()
        except SystemExit as exc:
            ok(name, exc.code == 1 and stop in messages, messages)
        else:
            ok(name, stop is None, messages)

    def measure(prose, verses, words, stop=None, *, verse="one<br>two three"):
        messages = []
        run = Run(args(), ".", lambda line: messages.append(line.strip()), Mock(), [])
        run.meta = {}
        run.blocks = [{"kind": "title", "text": "Heading"}]
        run.blocks.extend({"kind": "p", "text": "one two three"} for _ in range(prose))
        run.blocks.extend({"kind": "verse", "text": verse} for _ in range(verses))
        name = f"{prose} p, {verses} verse, {words} слов"
        check_stop(name, run.measure, messages, stop)
        ok("счёт: " + name, lang.T("counts", prose + verses, words, 1, 1) in messages, messages)

    measure(20, 0, 61)
    measure(19, 1, 61)
    measure(0, 20, 61)
    measure(0, 19, 58, lang.T("stop_no_text", 19, 58))
    measure(0, 1, 499, lang.T("stop_no_text", 1, 499), verse="word " * 498)
    measure(0, 1, 500, verse="word " * 499)

    # ---- одна выборка для проверки языка до разметки и перед переводом
    def language(name, body, stop, *options):
        with tempfile.TemporaryDirectory() as work:
            a = args("--to", "en", *options)
            a.book = os.path.join(work, "book.fb2")
            with open(a.book, "w", encoding="utf-8") as f:
                f.write('<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">'
                        "<body><section><title><p>Heading</p></title>"
                        + body + "</section></body></FictionBook>")
            messages = []
            run = Run(a, work, lambda line: messages.append(line.strip()), Mock(), ["structure"])
            run.meta, run.blocks, _, _ = extract.read_book(a.book)
            with patch.object(pipeline, "detect_structure", return_value={}) as model:
                expected = lang.T("stop_same_lang", 1.0) if stop else None
                check_stop(name + "до разметки", run._styles, messages, expected)
                check_stop(name + "перед переводом", run.measure, messages, expected)
                ok(name + "запрос структуры", model.call_count == int(not stop))

    line = "The light was fading and the wind was blowing through the trees."
    para = f"<p>{line[:61]}</p>"
    verse = f"<poem><stanza><v>{line[:61]}</v></stanza></poem>"
    language("19 p и verse, ", para * 19 + verse, True)
    language("только стихи, ", verse * 20, True)
    language("19 p и 60 символов, ", para * 19 + f"<p>{line[:60]}</p>", False)
    language("20 p, ", para * 20, True)
    other = "<p>В саду под деревьями стояла деревянная скамейка, а за ней тихо журчала вода в ручье.</p>"
    language("ровно 90%, ", para * 18 + other * 2, False)
    language("принудительный перевод, ", para * 20, False, "--force-translate")

    # ---- номера кусков
    got = chunk_numbers("5, 6,41-43")
    ok("номера и диапазоны", got == {5, 6, 41, 42, 43}, got)

    # ---- язык и профили до разбора
    argv, ui = cli.expand(["книга.epub", "--ui", "ru"])
    ok("--ui читается до разбора", ui == "ru" and argv == ["книга.epub", "--ui", "ru"])
    d = tempfile.mkdtemp()
    p = os.path.join(d, "п.conf")
    with open(p, "w", encoding="utf-8") as stream:
        stream.write("--ui en\n--jobs 3\n")
    argv, ui = cli.expand(["книга.epub", "--profile", p])
    ok("профиль развёрнут в начало, язык взят из него",
       argv == ["--ui", "en", "--jobs", "3", "книга.epub"] and ui == "en", (argv, ui))

    # ---- замок папки
    lock = os.path.join(d, "running.pid")
    with locked(d, ["книга.epub", "--only", "build"]):
        with open(lock, encoding="utf-8") as stream:
            lock_text = stream.read()
        ok("замок записан своим pid",
           lock_text.split()[0] == str(os.getpid()))
        try:
            with locked(d):
                pass
            ok("второй прогон в ту же папку не пускается", False)
        except SystemExit:
            ok("второй прогон в ту же папку не пускается", True)
        ok("чужая попытка замка не снимает", os.path.exists(lock))
    ok("замок снят на выходе", not os.path.exists(lock))
    with open(lock, "w", encoding="utf-8") as stream:
        stream.write("999999999 мёртвый")     # такого процесса нет
    with locked(d):
        with open(lock, encoding="utf-8") as stream:
            lock_text = stream.read()
        ok("замок упавшего прогона перезаписывается",
           lock_text.split()[0] == str(os.getpid()))
    ok("снят и он", not os.path.exists(lock))
    try:
        with locked(d):
            raise SystemExit(1)
    except SystemExit:
        pass
    ok("замок снят и при выходе по ошибке", not os.path.exists(lock))

    # ---- лог
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        log = cli.Log()
        log("")
        log("")
        log("раз")
        log("")
        log("")
        log("два ", end="")
        log("три")
        log("\n\nчетыре")
    lines = out.getvalue().split("\n")
    ok("первая пустая строка печатается", lines[0] == "")
    ok("повторные пустые давятся",
       lines[1].endswith("раз") and lines[2] == "" and lines[3].endswith("два три"),
       lines)
    ok("штамп времени в начале строки",
       len(lines[1]) == len("00:00:00 раз") and lines[1][2] == lines[1][5] == ":",
       lines[1])
    ok("продолжение строки без штампа", "три" in lines[3] and lines[3].count(":") == 2,
       lines[3])
    ok("переводы строк в начале — штамп после них",
       lines[4] == "" and lines[5] == "" and lines[6].endswith("четыре")
       and lines[6][2] == ":", lines[4:7])

    # ---- код выхода: что вернул main(), то и увидит оболочка
    was = cli.main
    cli.main = lambda: 1
    ok("run() отдаёт код выхода main()", cli.run() == 1)
    cli.main = lambda: None
    ok("без кода — ноль", cli.run() is None)
    cli.main = was

    # ---- Ctrl+C: прощание, код 130, второе нажатие глушится
    was_sig, was_exit, codes = signal.getsignal(signal.SIGINT), os._exit, []

    def boom():
        raise KeyboardInterrupt
    cli.main, os._exit = boom, codes.append
    lang.set_ui("ru")                       # выбранный язык, а не BT_UI
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        cli.run()
    ok("Ctrl+C: прощание, код 130, второе Ctrl+C глушится",
       codes == [130] and "прервано" in err.getvalue()
       and signal.getsignal(signal.SIGINT) is signal.SIG_IGN, (codes, err.getvalue()))
    signal.signal(signal.SIGINT, was_sig)
    cli.main, os._exit = was, was_exit
    cli.pipeline.STOP.clear()

    shutil.rmtree(d, ignore_errors=True)
    print(f"\nслучаев: {seen}   с расхождениями: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
