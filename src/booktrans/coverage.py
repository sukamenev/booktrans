"""Проверка полноты импорта EPUB: python -m booktrans.coverage book.epub"""
import argparse
import contextlib
import json
import os
import posixpath
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from urllib.parse import unquote, urlsplit

from . import extract

STATUSES = ("preserved", "excluded", "missing", "unsupported")
SKIP = {"head", "script", "style", "template", "nav"}
BOUNDARY = {
    "body", "p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "pre",
    "ul", "ol", "dl", "dt", "dd", "table", "tr", "td", "th", "blockquote",
    "section", "article", "aside", "header", "footer", "figure", "figcaption",
    "hr", "br",
}


def _tag(node):
    return node.tag.rsplit("}", 1)[-1]


def _norm(text):
    text = unicodedata.normalize("NFC", text)
    # То же снятие переноса, что и в импорте: «self-\ndefense» — одно слово.
    text = re.sub(r"(?<=[^\W\d_])-[ \t]*\n\s*(?=[^\W\d_])", "-", text)
    return re.sub(r"\s+", " ", text).strip()


def _contents_page(root):
    """Страница в основном из коротких заголовков или ссылок — оглавление."""
    body = root.find("{*}body")
    entries = [e for e in body.iter()
               if _tag(e) in ("p", "h1", "h2", "h3", "h4", "h5", "h6")]
    if len(entries) < 5 or not all(len("".join(e.itertext()).strip()) <= 60 for e in entries):
        return False
    return (all(_tag(e) != "p" for e in entries)
            or sum(e.find(".//{*}a") is not None for e in entries) >= 0.8 * len(entries))


def _roles(el):
    return ((el.get("{http://www.idpf.org/2007/ops}type") or el.get("role") or "")
            .replace("doc-", "")).split()


def _chunks(body):
    """Абзацеподобные куски текста body: [(нормализованный текст, тег)]."""
    out, cur = [], []

    def flush(tag):
        if cur:
            text = _norm("".join(cur))
            cur.clear()
            if text:
                out.append((text, tag))

    stack = [("enter", body, "body")]
    while stack:
        event, node, tag = stack.pop()
        if event == "tail":
            if node.tail:
                cur.append(node.tail)
            continue
        if event == "exit":
            if _tag(node) in BOUNDARY:
                flush(tag)
            continue
        name = _tag(node)
        if name in SKIP or (name == "a" and "backlink" in _roles(node)):
            continue
        if name in BOUNDARY:
            flush(tag)
            tag = name
        if node.text:
            cur.append(node.text)
        stack.append(("exit", node, tag))
        for i in reversed(range(len(node))):
            child = node[i]
            stack.append(("tail", child, tag))
            stack.append(("enter", child, tag))
    flush(tag)
    return out


def read_source(path):
    """Независимо читает spine EPUB: документы с кусками текста и ошибки."""
    with zipfile.ZipFile(path) as archive:
        container = ET.fromstring(archive.read("META-INF/container.xml"))
        rootfile = container.find(".//{*}rootfile")
        opf = rootfile.attrib["full-path"]
        package = ET.fromstring(archive.read(opf))
        items = {item.get("id"): item for item in package.findall("{*}manifest/{*}item")}
        refs = [r.get("idref") for r in package.findall("{*}spine/{*}itemref")]
        if not refs:
            raise ValueError("нет spine")
        docs, sec = [], 0
        for doc, ref in enumerate(refs, 1):
            rec = {"doc": doc, "chunks": [], "exclude": None, "section": None, "error": None}
            item = items.get(ref)
            try:
                if item is None or "html" not in (item.get("media-type") or ""):
                    raise LookupError
                uri = urlsplit(item.attrib["href"])
                if uri.scheme or uri.netloc:
                    raise LookupError
                name = posixpath.normpath(posixpath.join(
                    posixpath.dirname(opf), unquote(uri.path, errors="strict")))
                root = ET.fromstring(archive.read(name))
                body = root.find("{*}body")
                if _tag(root) != "html" or body is None:
                    raise ValueError
            except LookupError:
                rec["error"] = "unsupported_resource"
                docs.append(rec)
                continue
            except (KeyError, ValueError, ET.ParseError, UnicodeDecodeError):
                rec["error"] = "unreadable_document"
                docs.append(rec)
                continue
            sec += 1
            rec["section"] = sec
            rec["chunks"] = _chunks(body)
            whole = " ".join(t for t, _ in rec["chunks"])
            if _contents_page(root):
                rec["exclude"] = "possible_contents"
            elif extract.JUNK_PAGE.match(whole) and len(whole.split()) < 120:
                rec["exclude"] = "junk_page"
            docs.append(rec)
    return docs


def _plain(text):
    text = re.sub(r"(?i)<br\s*/?>", " ", text)
    text = re.sub(r"</?[A-Za-z][^>]*>", "", text)
    return _norm(text.replace("\\|", "|"))


def _sections(blocks):
    parts = defaultdict(list)
    for block in blocks:
        if block["kind"] in ("image", "break"):
            continue
        match = re.match(r"s(\d+)\.", block["id"])
        if not match:
            continue
        text = _plain(block["text"])
        if text:
            parts[int(match.group(1))].append(text)
    return {sec: _norm(" ".join(parts_)) for sec, parts_ in parts.items()}


def _present(haystack, needle):
    """Есть ли фрагмент в тексте вывода целыми словами."""
    hay, need = haystack.casefold(), needle.casefold()
    if not need:
        return True
    start = 0
    while True:
        at = hay.find(need, start)
        if at < 0:
            return False
        left = at == 0 or not (need[0].isalnum() or need[0] == "_") \
            or not (hay[at - 1].isalnum() or hay[at - 1] == "_")
        end = at + len(need)
        right = end == len(hay) or not (need[-1].isalnum() or need[-1] == "_") \
            or not (hay[end].isalnum() or hay[end] == "_")
        if left and right:
            return True
        start = at + 1


def _result(status, counts, issues, documents, source_chars):
    return {
        "schema_version": 1,
        "status": status,
        "documents": documents,
        "source_characters": source_chars,
        "counts": counts,
        "issues": issues,
    }


def _issue(kind, reason, doc, start=None, characters=None, confidence="high"):
    return {"type": kind, "reason": reason, "document": doc,
            "start": start, "characters": characters, "confidence": confidence}


def audit_epub(path):
    counts = dict.fromkeys(STATUSES, 0)
    if os.path.splitext(path)[1].lower() != ".epub":
        return _result("incomplete", counts, [_issue("unsupported", "unreadable_package", None)],
                       None, None)
    try:
        docs = read_source(path)
    except Exception:
        return _result("incomplete", counts, [_issue("unsupported", "unreadable_package", None)],
                       None, None)
    issues = []
    for rec in docs:
        if rec["error"]:
            issues.append(_issue("unsupported", rec["error"], rec["doc"]))
    try:
        _, blocks, _, _ = extract.read_book(path)
    except (Exception, SystemExit):
        return _result("incomplete", counts, issues + [_issue("unsupported", "import_failed", None)],
                       len(docs), sum(counts.values()))
    sections = _sections(blocks)
    for rec in docs:
        if rec["error"]:
            continue
        haystack = sections.get(rec["section"], "")
        pos = 0
        for text, _tag_name in rec["chunks"]:
            start, size = pos, len(text)
            pos += size + 1
            if _present(haystack, text):
                counts["preserved"] += size
            elif rec["exclude"]:
                counts["excluded"] += size
            elif extract._watermark(text):
                counts["excluded"] += size
            elif extract._watermark_hint(text):
                counts["missing"] += size
                issues.append(_issue("missing", "possible_watermark", rec["doc"], start,
                                     size, "low"))
            else:
                counts["missing"] += size
                issues.append(_issue("missing", "no_output", rec["doc"], start, size))
    incomplete = any(rec["error"] for rec in docs)
    if incomplete:
        status = "incomplete"
    elif counts["missing"]:
        status = "differences_found"
    else:
        status = "covered"
    return _result(status, counts, issues, len(docs), sum(counts.values()))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Проверка полноты импорта EPUB")
    parser.add_argument("epub", metavar="EPUB")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    # Предупреждения библиотек тоже могут содержать имена файлов и текст.
    with open(os.devnull, "w") as sink, contextlib.redirect_stderr(sink), \
            contextlib.redirect_stdout(sink):
        result = audit_epub(args.epub)
    if args.json:
        print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    else:
        print({"covered": "Покрытие подтверждено",
               "differences_found": "Найдены расхождения",
               "incomplete": "Проверка неполна"}[result["status"]])
        print("Документов", result["documents"],
              "измерено символов", result["source_characters"])
        print(" ".join(f"{k}={v}" for k, v in result["counts"].items()))
        for issue in result["issues"]:
            print(" ".join(f"{k}={v}" for k, v in issue.items() if v is not None))
    return int(result["status"] == "incomplete")


if __name__ == "__main__":
    raise SystemExit(main())
