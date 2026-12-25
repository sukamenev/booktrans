"""Временные координаты EPUB. Координаты живут в копии дерева до сборки блоков."""
import copy
import re
from dataclasses import dataclass


@dataclass
class Span:
    key: tuple  # (spine, path, field) или None для вставок
    start: int
    end: int
    lo: int
    hi: int
    kind: str = 'copy'
    rendered: str = ''  # разметка или результат преобразования до последующих правок


class Text(str):
    """Участок до присвоения ID. Срезы относятся к выходным смещениям."""

    def __new__(cls, value, spans):
        obj = super().__new__(cls, value)
        obj.spans = spans
        return obj

    def __getnewargs__(self):
        # При копировании записей указателя сохраняем адрес исходного поля.
        return str(self), self.spans


def combine(parts, sep=''):
    """Обычные строки идут через str.join без построения карты."""
    if len(parts) == 1:
        return parts[0]
    if not any(isinstance(part, Text) for part in parts):
        return sep.join(parts)
    return join(parts, sep)


def join(parts, sep=''):
    strings, spans = [], []
    offset = 0
    for i, part in enumerate(parts):
        if i and sep:
            strings.append(sep)
            spans.append(Span(None, 0, 0, offset, offset + len(sep), 'separator'))
            offset += len(sep)
        strings.append(part)
        if isinstance(part, Text):
            for s in part.spans:
                if (spans and s.key and spans[-1].key == s.key and spans[-1].end == s.start
                        and spans[-1].kind == s.kind == 'copy'):
                    spans[-1].end = s.end
                    spans[-1].hi = offset + s.hi
                else:
                    spans.append(Span(s.key, s.start, s.end, offset + s.lo, offset + s.hi, s.kind))
        elif part:
            spans.append(Span(None, 0, 0, offset, offset + len(part),
                              'separator' if part.isspace() else 'markup'))
        offset += len(part)
    return Text(''.join(strings), spans)


def slices(text, edits):
    """Применить упорядоченные замены за один проход по диапазонам."""
    parts = []
    index = 0

    def piece(a, b):
        nonlocal index
        spans = []
        while index < len(text.spans):
            s = text.spans[index]
            if s.lo >= b:
                break
            lo, hi = max(a, s.lo), min(b, s.hi)
            if hi > lo:
                left = lo - s.lo if s.kind == 'copy' else 0
                right = s.hi - hi if s.kind == 'copy' else 0
                spans.append(Span(s.key, s.start + left, s.end - right, lo-a, hi-a, s.kind))
            if s.hi > b:
                break
            index += 1
        return Text(text[a:b], spans)

    pos = 0
    for a, b, replacement in edits:
        parts.append(piece(pos, a))
        if replacement in (' ', '-', '\\|'):
            old = piece(a, b)
            if old.spans and old.spans[0].key:
                s = old.spans[0]
                replacement = Text(replacement, [
                    Span(s.key, s.start, s.end, 0, len(replacement), 'normalize')])
        parts.append(replacement)
        pos = b
    parts.append(piece(pos, len(text)))
    return join(parts)


def sub(pattern, replacement, text):
    if not isinstance(text, Text):
        return re.sub(pattern, replacement, text)
    return slices(text, ((m.start(), m.end(), replacement) for m in re.finditer(pattern, text)
                         if m.group() != replacement))


def replace(text, old, new):
    if not isinstance(text, Text):
        return text.replace(old, new)
    return sub(re.escape(old), new, text)


def trim(text, chars=None, right=False):
    if not isinstance(text, Text):
        return text.rstrip(chars) if right else text.strip(chars)
    start = 0 if right else len(text) - len(text.lstrip(chars))
    end = max(start, len(text.rstrip(chars)))
    return slices(text, [(0, start, ''), (end, len(text), '')])


class Collector:
    def __init__(self):
        self.resources = {}
        self.parsed = set()
        self.sections = {}
        self.blocks = {}

    def document(self, doc, root, section):
        self.sections[f"s{section:02d}"] = doc
        self.parsed.add(doc)
        root = copy.deepcopy(root)
        stack = [(root, ())]
        while stack:
            node, path = stack.pop()
            for attr in ('text', 'tail'):
                value = getattr(node, attr)
                if value:
                    span = Span((doc, path, attr), 0, len(value), 0, len(value))
                    setattr(node, attr, Text(value, [span]))
                elif attr == 'text' and node.tag.rsplit('}', 1)[-1] in ('td', 'th'):
                    # Даже без текста ячейка может породить несколько тегов.
                    # Пустая строка включает учёт разметки без фиктивного адреса.
                    node.text = Text('', [])
            stack.extend((child, path + (i,)) for i, child in enumerate(node))
        return root

    def save(self, block, text):
        if block['kind'] not in ('image', 'break'):
            spans = join([text]).spans
            for span in spans:
                if span.kind != 'copy':
                    span.rendered = text[span.lo:span.hi]
            self.blocks[block['id']] = spans
