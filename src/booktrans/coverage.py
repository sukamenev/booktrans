"""Независимая проверка текста EPUB. python -m booktrans.coverage book.epub"""
import argparse
import contextlib
import json
import os
import posixpath
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from bisect import bisect_right
from collections import defaultdict, deque
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit

from . import extract


@dataclass
class Source:
    resources: dict = field(default_factory=dict)
    fields: dict = field(default_factory=dict)
    boundaries: dict = field(default_factory=dict)
    rules: dict = field(default_factory=dict)
    notes: dict = field(default_factory=dict)
    errors: dict = field(default_factory=dict)
    multiline: set = field(default_factory=set)
    technical: set = field(default_factory=set)
    tables: dict = field(default_factory=dict)
    cells: dict = field(default_factory=dict)
    outside: int = 0
    contents: set = field(default_factory=set)


def _tag(node):
    return node.tag.rsplit('}', 1)[-1]


def _table_layout(table, path, rows, cells):
    """Считаем исходные ячейки, без разворачивания colspan и rowspan."""
    stack = [(table, path)]
    while stack:
        node, here = stack.pop()
        if node is not table and _tag(node) == 'table':
            continue
        if _tag(node) == 'tr':
            row = [(i, child) for i, child in enumerate(node) if _tag(child) in ('td', 'th')]
            if any(t.strip() for _, child in row for t in child.itertext()):
                for col, (i, _) in enumerate(row):
                    cells[here + (i,)] = (path, len(rows), col)
                rows.append(len(row))
            continue
        for i in reversed(range(len(node))):
            stack.append((node[i], here + (i,)))


def _register(source, doc, root):
    """Индексы с нуля. Событие tail наследует контекст родителя."""
    if _tag(root) != 'html' or root.find('{*}body') is None:
        raise ValueError
    # Независимый признак страницы коротких заголовков или ссылок.
    entries = [e for e in root.find('{*}body').iter()
               if _tag(e) in ('p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6')]
    if (len(entries) >= 5 and all(len(''.join(e.itertext()).strip()) <= 60 for e in entries)
            and (all(_tag(e) != 'p' for e in entries)
                 or sum(e.find('.//{*}a') is not None for e in entries) >= .8 * len(entries))):
        source.contents.add(doc)
    # Только последняя подпись после текста примечания является переходом.
    backlinks = {}
    note_fields = defaultdict(list)
    boundary = 0
    previous_line = None
    cells = {}
    stack = [('enter', root, (), None, None, None, False)]
    while stack:
        event, node, path, rule, note, cell, technical = stack.pop()
        tag = _tag(node)
        if event == 'enter':
            stack.append(('tail', node, path, rule, note, cell, technical))
            technical = technical or tag in ('code', 'pre')
            cell = cells.get(path, cell)
            if tag == 'table' and cell is None and note is None:
                source.tables[doc, path] = []
                _table_layout(node, path, source.tables[doc, path], cells)
            if tag in ('p', 'div', 'li', 'td', 'th', 'br', 'pre', 'hr', 'section',
                       'aside', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'tr', 'blockquote'):
                if tag != 'br':
                    previous_line = None
                boundary += 1
                stack.append(('break', node, path, rule, note, cell, technical))
            roles = (node.get('{http://www.idpf.org/2007/ops}type')
                     or node.get('role', '').replace('doc-', '')).split()
            html = node.tag == '{http://www.w3.org/1999/xhtml}' + tag or (
                root.tag == 'html' and node.tag == tag)
            if node.tag in ('{http://www.w3.org/2000/svg}script', '{http://www.w3.org/2000/svg}style'):
                rule = tag
            elif html and (tag in ('script', 'style', 'template', 'nav')
                           or tag == 'head' and len(path) == 1):
                rule = tag
            if set(roles).intersection(('footnote', 'note', 'endnote', 'rearnote')):
                note = (path, node.get('id'))
            if note and html and tag == 'a' and 'backlink' in roles:
                backlinks[note] = path
            for i in reversed(range(len(node))):
                stack.append(('enter', node[i], path + (i,), rule, note, cell, technical))
            event = 'text'
        elif event == 'break':
            if tag != 'br':
                previous_line = None
            boundary += 1
            continue
        value = getattr(node, event)
        if value:
            key = doc, path, event
            source.fields[key] = value
            if technical:
                source.technical.add(key)
            if cell is not None:
                source.cells[key] = cell
            # br разделяет слова, но сам по себе не делает адрес отдельным блоком.
            if not rule and value.strip():
                if previous_line is not None and previous_line != boundary:
                    source.multiline.update(((doc, previous_line), (doc, boundary)))
                previous_line = boundary
            source.boundaries[key] = boundary
            source.rules[key] = rule
            source.notes[key] = note[1] if note else None
            if note and value.strip():
                note_fields[note].append(key)
    for note, prefix in backlinks.items():
        keys = note_fields[note]
        if keys and keys[-1][1][:len(prefix)] == prefix and keys[0][1][:len(prefix)] != prefix:
            for key in reversed(keys):
                if key[1][:len(prefix)] != prefix:
                    break
                # tail самой ссылки лежит за </a>. Хвосты её детей ещё внутри.
                if key[1] == prefix and key[2] == 'tail':
                    continue
                source.rules[key] = 'backlink'


def read_source(path):
    source = Source()
    with zipfile.ZipFile(path) as archive:
        container = ET.fromstring(archive.read('META-INF/container.xml'))
        opf = container.find('.//{*}rootfile').attrib['full-path']
        package = ET.fromstring(archive.read(opf))
        items = {item.get('id'): item for item in package.findall('{*}manifest/{*}item')}
        refs = [r.get('idref') for r in package.findall('{*}spine/{*}itemref')]
        if not refs:
            raise ValueError
        outside = set(items).difference(refs)
        source.outside = sum('nav' in items[k].get('properties', '').split() for k in outside)
        for doc, ref in enumerate(refs, 1):
            source.resources[doc] = None
            try:
                item = items[ref]
                uri = urlsplit(item.attrib['href'])
                if uri.scheme or uri.netloc or item.get('media-type') not in (
                        'application/xhtml+xml', 'text/html'):
                    source.errors[doc] = 'unsupported_resource'
                    continue
                name = posixpath.normpath(posixpath.join(posixpath.dirname(opf),
                                                         unquote(uri.path, errors='strict')))
                source.resources[doc] = name
                _register(source, doc, ET.fromstring(archive.read(name)))
            except Exception:
                source.errors[doc] = 'unreadable_document'
    return source


STATUSES = ('preserved', 'transformed', 'excluded', 'missing', 'ambiguous', 'unsupported')


def normalize(text):
    return unicodedata.normalize('NFC', re.sub(r'\s+', ' ', text))


def _weights(text, keys, source, ranges):
    """Одна единица на символ NFC. Утрата любой составляющей имеет приоритет."""
    if unicodedata.is_normalized('NFC', text):
        if text == normalize(text):
            return range(len(text) + 1)
        return [0] + [m.end() for m in re.finditer(r'\s+|\S', text)]
    # При выборе владельца составного символа непокрытая позиция важнее.
    state = bytearray(len(text))
    base = 0
    for key in keys:
        for part in ranges[key]:
            state[base+part.start:base+part.end] = b'\x01' * (part.end-part.start)
        base += len(source.fields[key])

    ends = [0]
    for word in re.finditer(r'\s+|\S+', text):
        if word.group().isspace():
            ends.append(word.end())
            continue
        # Каноническая перестановка сохраняет порядок одинаковых знаков.
        # Очереди связывают их с позициями даже при разрыве инлайновым тегом.
        positions = defaultdict(deque)
        for i, char in enumerate(word.group(), word.start()):
            for unit in unicodedata.normalize('NFD', char):
                positions[unit].append(i)
        for char in unicodedata.normalize('NFC', word.group()):
            indices = (positions[unit].popleft() for unit in unicodedata.normalize('NFD', char))
            owner = min(indices, key=state.__getitem__)
            ends.append(owner + 1)
    return sorted(ends)


def _groups(source):
    """Общие границы для нормализации и распознавания исключений до разбиения картой."""
    groups = defaultdict(list)
    for key in source.fields:
        groups[key[0], source.boundaries[key], source.rules[key]].append(key)
    for keys in groups.values():
        text = ''.join(source.fields[k] for k in keys)
        yield keys, text


class Report:
    def __init__(self, documents):
        self.counts = dict.fromkeys(STATUSES, 0)
        self.issues = []
        self.documents = documents
        self.duplicates = 0
        self.incomplete = self.different = False

    def add(self, kind, reason, key=None, start=None, end=None, size=None,
            block=None, lo=None, hi=None, doc=None, confidence='high'):
        if block and not re.fullmatch(r's[0-9]+[.]b[0-9]+', block):
            block = None
        if kind in ('unsupported', 'ambiguous', 'invalid_map'):
            self.incomplete = True
        elif kind != 'excluded' or confidence != 'high':
            self.different = True
        if kind == 'duplicated':
            self.duplicates += size
        if key:
            doc, path, attr = key
        else:
            path = attr = None
        self.issues.append(dict(type=kind, reason=reason, document=doc, path=path,
                                field=attr, start=start, end=end, characters=size,
                                block=block, output_start=lo, output_end=hi,
                                confidence=confidence))

    def result(self):
        self.issues.sort(key=lambda e: (e['document'] or 0, e['path'] or (),
                                        e['field'] or '', e['start'] or 0,
                                        e['block'] or '', e['output_start'] or 0, e['type']))
        status = 'incomplete' if self.incomplete else (
            'differences_found' if self.different else 'covered')
        return dict(schema_version=1, status=status, documents=self.documents,
                    source_characters=sum(self.counts.values()) if self.documents else None,
                    counts=self.counts, duplicate_characters=self.duplicates, issues=self.issues)


def _generated(block, span, value, stack):
    kind = block['kind']
    if kind == 'code':
        return False
    if span.kind == 'separator':
        return (kind == 'table' and value in (' | ', '\n') or
                value == ' ' and 0 < span.lo < span.hi < len(block['text']))
    if span.kind != 'markup':
        return False
    if value == 'Index':
        return block.get('index', {}).get('heading') and value == block['text']
    if value == '<br>':
        return 0 < span.lo < span.hi < len(block['text'])
    match = re.fullmatch(r'<(/?)(i|b|sup|sub|s|code|a[1-9][0-9]*)>', value)
    if not match:
        return False
    close, tag = match.groups()
    if close:
        return bool(stack and stack.pop() == tag)
    if tag.startswith('a') and kind != 'table' and int(tag[1:]) > len(block.get('links', ())):
        return False
    stack.append(tag)
    return True


@dataclass(frozen=True)
class Match:
    start: int
    end: int
    status: str
    block: str
    lo: int
    hi: int


class Comparison:
    def __init__(self, source, trace):
        self.source = source
        self.trace = trace
        self.report = Report(len(source.resources))
        self.errors = source.errors.copy()
        self.ranges = defaultdict(list)
        self.rank = {k: i for i, k in enumerate(source.fields)}
        self.previous = {}
        self.last = None
        self.spacing = {}
        space = 0
        for key, raw in source.fields.items():
            self.spacing[key] = space
            if raw.isspace():
                space += 1
        # Без адреса нельзя отличить пропуск от разрыва карты в этом документе.
        self.unmapped_docs = set()
        self.suspect = set()

    def table_separators(self, bid, text, spans):
        # Те же границы, что при чтении строк и ячеек в output._cells.
        actual = {m.start(): m.group() for m in re.finditer(r'(?<!\\)\||\n', text)}
        expected = {}
        for span in spans:
            if span.kind == 'separator' and span.key is None:
                value = span.rendered or text[span.lo:span.hi]
                if value == ' | ':
                    expected[span.lo + 1] = '|'
                elif value == '\n':
                    expected[span.lo] = '\n'
        for pos in sorted(actual.keys() | expected.keys()):
            if actual.get(pos) == expected.get(pos):
                continue
            self.report.add('invalid_map', 'table_separator', block=bid, lo=pos, hi=pos+1)

        # Даже согласованная карта может потерять пустую ячейку.
        # Проверяем и форму строк, и принадлежность текста ячейкам.
        rows = [1]
        positions = [(0, 0)]
        for char in actual.values():
            if char == '\n':
                rows.append(1)
            else:
                rows[-1] += 1
            positions.append((len(rows)-1, rows[-1]-1))
        cuts = list(actual)
        for s in spans:
            cell = self.source.cells.get(s.key)
            if cell is None:
                continue
            path, row, col = cell
            doc = s.key[0]
            if (rows != self.source.tables[doc, path]
                    or positions[bisect_right(cuts, s.lo)] != (row, col)):
                self.report.add('structure', 'table_shape', block=bid, doc=doc,
                                lo=s.lo, hi=s.hi)
                break

    def block(self, b):
        bid, text = b['id'], b['text']
        spans = self.trace.blocks.get(bid, ())
        doc = self.trace.sections.get(bid.partition('.')[0])
        if spans and (spans[-1].hi != len(text) or any(
                s.kind == 'markup' and s.rendered and text[s.lo:s.hi] != s.rendered
                for s in spans)):
            self.report.add('invalid_map', 'stale_offsets', block=bid, doc=doc, lo=0, hi=len(text))
            keys = {s.key for s in spans if s.key is not None}
            if not keys or any(k not in self.rank or k[0] != doc for k in keys):
                self.unmapped_docs.add(doc)
            else:
                self.suspect.update(keys)
            return
        if b['kind'] == 'table':
            self.table_separators(bid, text, spans)
        elif self.source.cells:
            for s in spans:
                if s.key in self.source.cells:
                    self.report.add('structure', 'table_shape', s.key, s.start, s.end,
                                    block=bid, lo=s.lo, hi=s.hi)
                    break
        cursor = 0
        stack = []
        self.last = None
        nearest = next(((s.key, s.start) for s in spans if s.key in self.rank), (None, None))
        following = {}
        after = None
        for index in reversed(range(len(spans))):
            s = spans[index]
            if s.key in self.rank:
                after = s.key, s.start
            elif s.key is None:
                following[index] = after
        before = None
        for index, s in enumerate(spans):
            if not (cursor <= s.lo < s.hi <= len(text)):
                self.unmapped_docs.add(doc)
                self.report.add('invalid_map', 'output_bounds', block=bid, lo=s.lo, hi=s.hi)
                continue
            if cursor < s.lo:
                self.report.add('invalid_map', 'unmapped_output', block=bid, doc=doc, lo=cursor, hi=s.lo)
                self.unmapped_docs.add(doc)
            cursor = s.hi
            value = text[s.lo:s.hi]
            key = s.key
            if key is None:
                after = following[index]
                splits_word = False
                if before and after and (s.kind == 'separator' or value == '<br>'):
                    left, end = before
                    right, start = after
                    splits_word = (left == right and end == start or
                                   left != right and left[0] == right[0]
                                   and self.source.boundaries[left] == self.source.boundaries[right]
                                   and not self.source.fields[left][end:].isspace()
                                   and not self.source.fields[right][:start].isspace())
                if splits_word or not _generated(b, s, value, stack):
                    self.report.add('invalid_map', 'invalid_generated', block=bid, lo=s.lo, hi=s.hi)
                    key, at = nearest
                    self.report.add('extra', 'unexpected_text', key, at, at,
                                    len(normalize(value)), bid, s.lo, s.hi)
                if value == '<br>' or s.kind == 'separator':
                    self.last = None
                continue
            if key[0] in self.errors:
                continue
            raw = self.source.fields.get(key, '')
            if not 0 <= s.start < s.end <= len(raw) or s.kind not in ('copy', 'normalize'):
                self.report.add('invalid_map', 'source_bounds', key, s.start, s.end,
                                None, bid, s.lo, s.hi)
                self.unmapped_docs.add(doc)
                continue
            before = nearest = key, s.end
            expected = raw[s.start:s.end]
            if b['kind'] == 'table' and value == '\\|' and expected == '|':
                value = '|'
            if (s.kind == 'normalize' and value == '-'
                    and re.fullmatch(r'-[ \t]*\n\s*', expected)):
                expected = '-'
            if normalize(value) != normalize(expected):
                self.report.add('invalid_map', 'text_mismatch', key, s.start, s.end,
                                len(normalize(expected)), bid, s.lo, s.hi)
                if key[0] == doc:
                    self.suspect.add(key)
                else:
                    self.unmapped_docs.add(doc)
                self.last = None
                continue
            note = self.source.notes[key]
            moved = (b['kind'] == 'note' and note and note == b.get('note_id')
                     and doc == key[0])
            if b['kind'] == 'note' and not moved:
                self.report.add('invalid_map', 'note_identity', key, s.start, s.end,
                                len(normalize(value)), bid, s.lo, s.hi)
            order = self.rank[key], s.start
            pos = key, s.start, s.end, len(normalize(value)), bid, s.lo, s.hi
            # Переносится вся сноска, порядок внутри неё остаётся значимым.
            stream = (key[0], note) if moved else None
            if stream in self.previous and order < self.previous[stream]:
                self.report.add('reordered', 'source_order', *pos)
            self.previous[stream] = order
            if self.last and value[0].isalnum():
                prev, end = self.last
                if (key[0] != prev[0] or self.source.boundaries[key] != self.source.boundaries[prev]
                        or (key == prev and raw[end:s.start].isspace())
                        or (key != prev and (self.spacing[key] > self.spacing[prev]
                            or self.source.fields[prev][end:].isspace() or raw[:s.start].isspace()))):
                    self.report.add('boundary_loss', 'joined_words', key, s.start, s.start,
                                    1, bid, s.lo, s.lo)
            # Знак может оказаться в отдельном инлайновом поле.
            # Если весь диапазон состоит из знаков, сохраняем предыдущую основу.
            for char in reversed(value):
                if not unicodedata.category(char).startswith('M'):
                    self.last = (key, s.end) if char.isalnum() else None
                    break
            else:
                if self.last:
                    self.last = (key, s.end)
            status = ('transformed' if s.kind != 'copy' or normalize(expected) != expected
                      or value != expected else 'preserved')
            self.ranges[key].append(Match(s.start, s.end, status, bid, s.lo, s.hi))
        if cursor < len(text):
            self.report.add('invalid_map', 'unmapped_output', block=bid, doc=doc, lo=cursor, hi=len(text))
            self.unmapped_docs.add(doc)
        if stack:
            self.report.add('invalid_map', 'unclosed_markup', block=bid)

    def account_group(self, keys, text, hint):
        # Внутри слова разметка не создаёт границу. Ищем адрес в целом
        # фрагменте, затем возвращаемся к смещениям отдельных text и tail.
        offsets = _weights(text, keys, self.source, self.ranges)
        if not self.source.rules[keys[0]] and any(not self.ranges[k] for k in keys):
            line = keys[0][0], self.source.boundaries[keys[0]]
            standalone = (line not in self.source.multiline
                          and not any(k in self.source.technical or self.ranges[k] for k in keys))
            hint = _context_hint(text, standalone, hint)
        base = 0
        for key in keys:
            raw = self.source.fields[key]
            self.account(key, raw, hint, base, offsets)
            base += len(raw)

    def account(self, key, raw, hint, base, offsets):
        def weight(start, end):
            return bisect_right(offsets, base+end) - bisect_right(offsets, base+start)

        # Разбиваем по концам интервалов. Каждая позиция имеет один основной статус.
        events = defaultdict(list)
        events[0], events[len(raw)] = [], []
        for i, item in enumerate(self.ranges[key]):
            events[item.start].append((i, True))
            events[item.end].append((i, False))
        active = {}
        points = sorted(events)
        for a, b in zip(points, points[1:]):
            for i, opening in events[a]:
                if opening:
                    active[i] = self.ranges[key][i]
                else:
                    del active[i]
            if key[0] in self.errors:
                self.report.counts['unsupported'] += weight(a, b)
            elif active:
                first, *copies = sorted(active)
                size = weight(a, b)
                primary = active[first]
                self.report.counts[primary.status] += size
                for i in copies:
                    copy = active[i]
                    lo, hi = copy.lo, copy.hi
                    if copy.end - copy.start == hi - lo:
                        lo, hi = lo+a-copy.start, lo+b-copy.start
                    self.report.add('duplicated', 'reused_source', key, a, b, size, copy.block, lo, hi)
            else:
                value = normalize(raw[a:b])
                status, reason, confidence = _omission(value, self.source.rules[key], hint)
                if key in self.suspect or (key[0] in self.unmapped_docs and not self.source.rules[key]
                                           and not value.isspace()):
                    status, reason, confidence = 'ambiguous', 'unknown_origin', 'low'
                size = weight(a, b)
                self.report.counts[status] += size
                if status != 'transformed':
                    self.report.add(status, reason, key, a, b, size, confidence=confidence)

    def compare(self, blocks):
        for doc, name in self.source.resources.items():
            if doc not in self.errors and (self.trace.resources.get(doc) != name
                                           or doc not in self.trace.parsed):
                self.errors[doc] = 'resource_mismatch'
        for doc in sorted(set(self.trace.resources).difference(self.source.resources)):
            self.errors[doc] = 'extra_resource'
        for doc, reason in self.errors.items():
            self.report.add('unsupported', reason, doc=doc)
        for _ in range(self.source.outside):
            self.report.add('excluded', 'navigation_outside_spine')
        seen = set()
        for b in blocks:
            if b['kind'] in ('image', 'break'):
                continue
            if b['id'] in seen:
                self.report.add('invalid_map', 'duplicate_id', block=b['id'])
            seen.add(b['id'])
            self.block(b)
        for bid in self.trace.blocks.keys() - seen:
            self.report.add('invalid_map', 'unknown_block', block=bid)

        # Если адрес уже занят подтверждённым текстом, ошибочная ссылка
        # не указывает, какой из оставшихся диапазонов был выведен.
        for key in self.suspect:
            if self.ranges[key]:
                self.unmapped_docs.add(key[0])
        pages = defaultdict(list)
        for key, raw in self.source.fields.items():
            if not self.source.rules[key] and raw.strip():
                pages[key[0]].append(raw)
        hints = {doc: 'possible_contents' for doc in self.source.contents}
        for doc, parts in pages.items():
            text = ' '.join(parts).strip()
            if len(text.split()) < 120:
                if re.match(r'(table of contents|contents|begin reading)', text, re.I):
                    hints[doc] = 'possible_contents'
                elif re.match(r'(thank you for buying|newsletter|sign up)', text, re.I):
                    hints[doc] = 'possible_advertising'
        for keys, text in _groups(self.source):
            self.account_group(keys, text, hints.get(keys[0][0]))
        return self.report.result()


# Высокая уверенность допустима только для самостоятельного адреса.
DOMAIN = re.compile(
    r"(?:https?://)?(?:www\.)?(?:oceanofpdf\.com|lib\.rus\.ec|bookfrom\.net|"
    r"dokumen\.pub|vdoc\.pub|litres\.ru/pages/biblio|planetebook\.com|"
    r"epubbooks\.com|pdfdrive\.com|royallib\.com|libgen\.(?:is|rs)|flibusta\.is|"
    r"annas-archive\.org|z-library\.sk|ebook-hunter\.org)/?", re.I)
POSSIBLE_WATERMARK = re.compile(
    r"\b(?:oceanofpdf|libgen|z-?lib(?:rary)?|anna'?s[- ]archive|epubbooks|"
    r"planetebook|ebook-?hunter|pdfdrive|flibusta|royallib|downloaded (from|by)|"
    r"scanned (by|and proofed)|this (e-?)?book was (distributed|downloaded)|"
    r"free e?books? (at|from))\b", re.I)


def _context_hint(text, standalone, hint):
    value = normalize(text).strip()
    if standalone and DOMAIN.fullmatch(value):
        return 'watermark'
    if DOMAIN.search(value) or POSSIBLE_WATERMARK.search(value):
        return 'possible_watermark'
    return hint


def _omission(value, rule, hint):
    if rule:
        return 'excluded', rule, 'high'
    if value.isspace():
        return 'transformed', 'spacing', 'high'
    if hint == 'watermark':
        return 'excluded', hint, 'high'
    if hint == 'possible_watermark':
        return 'missing', hint, 'low'
    if hint:
        return 'excluded', hint, 'low'
    return 'missing', 'no_output', 'high'


def compare(source, blocks, trace):
    return Comparison(source, trace).compare(blocks)


def audit_epub(path):
    from .provenance import Collector
    source = None
    reason = 'unreadable_package'
    try:
        if os.path.splitext(path)[1].lower() != '.epub':
            raise ValueError
        source = read_source(path)
        reason = 'import_failed'
        trace = Collector()
        _, blocks, _, _ = extract.read_book(path, audit=trace)
        reason = 'comparison_failed'
        return compare(source, blocks, trace)
    except (Exception, SystemExit):
        report = Report(len(source.resources) if source else None)
        report.add('unsupported', reason)
        if source:
            for doc, error in source.errors.items():
                report.add('unsupported', error, doc=doc)
            report.counts['unsupported'] = sum(
                len(normalize(text)) for _, text in _groups(source))
        return report.result()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Проверка импорта EPUB')
    parser.add_argument('epub', metavar='EPUB')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    # Предупреждения библиотек тоже могут содержать имена файлов и текст.
    with open(os.devnull, 'w') as sink, contextlib.redirect_stderr(sink), contextlib.redirect_stdout(sink):
        result = audit_epub(args.epub)
    if args.json:
        print(json.dumps(result, sort_keys=True))
    else:
        print({'covered': 'Покрытие подтверждено', 'differences_found': 'Найдены расхождения',
               'incomplete': 'Проверка неполна'}[result['status']])
        print('Документов', result['documents'], 'измерено символов', result['source_characters'],
              'лишних копий в символах', result['duplicate_characters'])
        print(' '.join(f'{k}={v}' for k, v in result['counts'].items()))
        for issue in result['issues']:
            print(' '.join(f'{k}={v}' for k, v in issue.items() if v is not None))
    return int(result['status'] == 'incomplete')


if __name__ == '__main__':
    raise SystemExit(main())
