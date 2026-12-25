"""Проверка аудита EPUB без корпуса и модели."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
import unittest
import zipfile
from pathlib import Path

from flow_check import E, epub, xhtml

FLOW = 'Start<em>left<p id="x">Middle</p>right</em>end'
FIELDS = {(1, (1,), 'text'): 'Start', (1, (1, 0), 'text'): 'left',
          (1, (1, 0, 0), 'text'): 'Middle', (1, (1, 0, 0), 'tail'): 'right',
          (1, (1, 0), 'tail'): 'end'}


def package(path, *pages, repeat=False, navigation=False):
    items, refs = [], []
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('META-INF/container.xml',
                   '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="op/book.opf"/></rootfiles></container>')
        for i, body in enumerate(pages):
            items.append(f'<item id="d{i}" href="../part%20{i}.xhtml" '
                         'media-type="application/xhtml+xml"/>')
            refs.append(f'<itemref idref="d{i}" linear="no"/>')
            if body is not None:
                z.writestr(f'part {i}.xhtml', xhtml(body) if isinstance(body, str) else body)
        if repeat:
            refs.append(refs[0])
        if navigation:
            items.append('<item id="nav" href="nav.xhtml" properties="nav" '
                         'media-type="application/xhtml+xml"/>')
            z.writestr('op/nav.xhtml', xhtml('<nav>Index</nav>'))
        z.writestr('op/book.opf', '<package xmlns="http://www.idpf.org/2007/opf">'
                   '<manifest>' + ''.join(items) + '</manifest><spine>'
                   + ''.join(refs) + '</spine></package>')


class Audit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'sample.epub'

    def test_flow(self):
        package(self.path, FLOW)
        blocks = E.read_book(self.path)[1]
        self.assertEqual([b['text'] for b in blocks], ['Start<i>left</i>', 'Middle', '<i>right</i>end'])

    def test_registry(self):
        from booktrans import coverage as C
        package(self.path, FLOW, '<unknown>Other</unknown>', repeat=True)
        source = C.read_source(self.path)
        self.assertEqual({k: v for k, v in source.fields.items()
                          if k[0] == 1 and k[1][:1] == (1,)}, FIELDS)
        self.assertEqual(source.fields[2, (1, 0), 'text'], 'Other')
        self.assertEqual(source.fields[3, (1,), 'text'], 'Start')
        for bad in (None, b'<broken>', xhtml('<p>é</p>').encode('latin1')):
            package(self.path, bad, '<p>Contents</p>', '<p>Last</p>')
            source = C.read_source(self.path)
            self.assertEqual(list(source.errors), [1])
            self.assertEqual(source.fields[3, (1, 0), 'text'], 'Last')

    def inputs(self, *pages):
        from booktrans import coverage as C
        from booktrans.provenance import Collector
        if pages:
            package(self.path, *pages)
        audit = Collector()
        from unittest.mock import patch
        with patch.object(E.origin, 'Collector', side_effect=AssertionError):
            plain = E.read_book(self.path)
        traced = E.read_book(self.path, audit=audit)
        self.assertEqual(plain, traced)
        self.assertTrue(all(type(b['text']) is str for b in traced[1]))
        self.assertEqual(json.dumps(plain[:2]), json.dumps(traced[:2]))
        return C.read_source(self.path), traced[1], audit

    def test_trace(self):
        epub(self.path, FLOW + '<p><a href="#gone">Go</a><a href="#x">Back</a></p>'
             '<img src="pic.png"/><table><tr><th>A|B</th><td>C</td></tr></table>'
             '<pre>  a\n  b</pre><aside epub:type="footnote" id="n">Note</aside>',
             picture=True)
        source, blocks, audit = self.inputs()
        self.assertEqual(source.outside, 1)
        self.assertEqual([s.key for b in blocks[:3] for s in audit.blocks[b['id']] if s.key],
                         list(FIELDS))
        self.assertEqual(blocks[3]['text'], 'Go<a1>Back</a1>')
        self.assertTrue(blocks[-2]['asis'])
        self.assertEqual(blocks[-1]['kind'], 'p')
        for b in blocks:
            if b['kind'] != 'image':
                self.assertEqual(audit.blocks[b['id']][-1].hi, len(b['text']))

    def result(self, inputs, status='covered'):
        from booktrans.coverage import compare
        r = compare(*inputs)
        self.assertEqual(r['status'], status, r)
        source = inputs[0]
        groups = {}
        for key, text in source.fields.items():
            group = key[0], source.boundaries[key], source.rules[key]
            groups.setdefault(group, []).append(text)
        expected = sum(len(unicodedata.normalize('NFC', re.sub(r'\s+', ' ', ''.join(parts))))
                       for parts in groups.values())
        self.assertEqual(sum(r['counts'].values()), expected)
        return r

    def test_recursive_flow(self):
        data = self.inputs('<p>A<blockquote>B</blockquote>C</p>')
        _, blocks, trace = data
        self.assertEqual([(b['kind'], b['text']) for b in blocks], [('p', 'ABC')])
        self.assertEqual([(s.key, s.lo, s.hi) for s in trace.blocks[blocks[0]['id']]], [
            ((1, (1, 0), 'text'), 0, 1),
            ((1, (1, 0, 0), 'text'), 1, 2),
            ((1, (1, 0, 0), 'tail'), 2, 3)])
        # Штатный импорт не ставит пробелы вокруг вложенной цитаты.
        r = self.result(data, 'differences_found')
        self.assertCountEqual([i['output_start'] for i in r['issues']
                               if i['type'] == 'boundary_loss'], [1, 2])
        self.assertEqual(r['counts']['preserved'], 3)

    def test_copied_fields(self):
        import xml.etree.ElementTree as ET
        from booktrans.provenance import Collector

        body = ('A<script>Skip</script>B<pre>  A<ins>B</ins>C\n D</pre>'
                '<section epub:type="index"><ul><li>Parent<ul><li>Child</li></ul>'
                '</li></ul></section>')
        root = ET.fromstring(xhtml(body))
        original = ET.tostring(root)
        copy = Collector().document(1, root, 1)
        self.assertIsNot(root, copy)
        self.assertEqual(ET.tostring(root), original)
        self.assertTrue(all(type(s) is str for s in root.itertext()))
        data = self.inputs(body)
        self.result(data)
        _, blocks, trace = data
        self.assertEqual([b['text'] for b in blocks], ['AB', '  ABC\n D', 'Index', 'Parent', 'Child'])
        self.assertEqual([[s.key for s in trace.blocks[b['id']]] for b in blocks], [
            [(1, (1,), 'text'), (1, (1, 0), 'tail')],
            [(1, (1, 1), 'text'), (1, (1, 1, 0), 'text'), (1, (1, 1, 0), 'tail')],
            [None], [(1, (1, 2, 0, 0), 'text')], [(1, (1, 2, 0, 0, 0, 0), 'text')]])

    def test_empty_cell_markup_and_literal_tags(self):
        for tag in ('td', 'th'):
            for content in ('<i/>', '&lt;i&gt;&lt;/i&gt;'):
                with self.subTest(tag=tag, content=content):
                    data = self.inputs(f'<p>Main</p><table><tr><{tag}>{content}</{tag}>'
                                       '<td>B</td></tr></table>')
                    self.result(data)
                    b = data[1][-1]
                    spans = data[2].blocks[b['id']]
                    start = b['text'].index('<i>')
                    tags = [s for s in spans if start <= s.lo < start + 7]
                    if content == '<i/>':
                        self.assertEqual([s.rendered for s in tags], ['<i>', '</i>'])
                    else:
                        self.assertEqual([s.kind for s in tags], ['copy'])
                        self.assertEqual(tags[0].end - tags[0].start, 7)

    def test_normal(self):
        for body in (FLOW, '<p>ca<i>fé</i>  e\u0301<br/>line</p>',
                     '<p>A | B</p><table><tr><td>A|B</td><th>C</th></tr></table>',
                     '<p>Main</p><pre>  if a &lt; b:\n  pass</pre>'):
            self.result(self.inputs(body))
        data = self.inputs('<p>e\u0301</p>')
        data[1][0]['text'] = 'é'
        data[2].blocks['s01.b0001'][0].hi = 1
        self.assertEqual(self.result(data)['counts']['transformed'], 1)

    def test_exclusions(self):
        page = ('<script>script</script>tail<style>css</style><template>hidden</template>'
                '<p>Keep</p><aside epub:type="footnote" id="n">'
                '<a epub:type="backlink">1</a> Note<a epub:type="backlink">back</a></aside>')
        data = self.inputs(page, '<nav><p>Contents</p></nav>')
        r = self.result(data)
        self.assertEqual({i['reason'] for i in r['issues']},
                         {'head', 'script', 'style', 'template', 'backlink', 'nav'})
        self.assertEqual(data[1][-1]['text'], '1 Note')
        data = self.inputs('<p>Main</p><p>Left oceanofpdf Right</p>',
                           '<p>Contents</p>', '<p>Sign up today</p>')
        r = self.result(data, 'differences_found')
        self.assertEqual(r['counts']['missing'], 21)
        self.assertEqual([i['characters'] for i in r['issues'] if i['reason'] == 'watermark'], [])
        self.assertEqual([i['reason'] for i in r['issues'] if i['confidence'] == 'low'],
                         ['possible_watermark', 'possible_contents', 'possible_advertising'])

    def test_loss_near_exclusions(self):
        from booktrans.provenance import Text, slices

        cases = [(tag, f'Left<{tag}>Skip</{tag}>Right')
                 for tag in ('script', 'style', 'template', 'nav')]
        for tag in ('script', 'style'):
            cases.append((tag, f'Left<svg xmlns="http://www.w3.org/2000/svg">'
                          f'<{tag}>Skip</{tag}></svg>Right'))
        cases += [('head', '<p>Left</p><p>Right</p>'),
                  ('watermark', '<p>Left</p><p>oceanofpdf.com</p><p>Right</p>'),
                  ('navigation_outside_spine', '<p>Left</p><p>Right</p>')]
        for label in ('back', '<i>go</i>back', ''):
            cases.append(('backlink', '<aside epub:type="footnote" id="n">Left'
                          f'<a epub:type="backlink">{label}</a>Right</aside>'))
        for rule, body in cases:
            for word in ('Left', 'Right'):
                with self.subTest(rule=rule, body=body, word=word):
                    package(self.path, '<p>Main</p>' + body,
                            navigation=rule == 'navigation_outside_spine')
                    data = self.inputs()
                    clean = self.result(data)
                    if rule == 'navigation_outside_spine':
                        self.assertIn(rule, [e['reason'] for e in clean['issues']])
                    source, blocks, trace = data
                    key, = [k for k, value in source.fields.items() if value == word]
                    b, = [b for b in blocks if word in b['text']]
                    at = b['text'].index(word)
                    if b['text'] == word:
                        blocks.remove(b)
                        del trace.blocks[b['id']]
                    else:
                        text = Text(b['text'], trace.blocks[b['id']])
                        edited = slices(text, [(at, at + len(word), '')])
                        b['text'], trace.blocks[b['id']] = str(edited), edited.spans
                    r = self.result(data, 'differences_found')
                    self.assertEqual(r['counts']['missing'], len(word))
                    loss, = [i for i in r['issues'] if i['type'] == 'missing']
                    self.assertEqual((loss['document'], loss['path'], loss['field']), key)
                    self.assertEqual((loss['start'], loss['end']), (0, len(word)))

    def test_exclusion_context(self):
        # Совпадение локального имени в чужом пространстве имён ничего не доказывает.
        for tag in ('head', 'nav', 'script', 'style', 'template'):
            with self.subTest(tag=tag):
                body = f'<x:{tag} xmlns:x="urn:example">Story</x:{tag}>'
                r = self.result(self.inputs('<p>Main</p>' + body), 'differences_found')
                self.assertEqual(r['counts']['missing'], len('Story'))
        with self.subTest(tag='a'):
            body = ('<aside epub:type="footnote" id="n">Note'
                    '<x:a xmlns:x="urn:example" epub:type="backlink">Story</x:a></aside>')
            r = self.result(self.inputs('<p>Main</p>' + body), 'differences_found')
            self.assertEqual(r['counts']['missing'], len('Story'))
        data = self.inputs('<p>Main</p><head>Story</head>')
        self.result(data)
        self.assertEqual(data[1][-1]['text'], 'Story')
        del data[2].blocks[data[1].pop()['id']]
        r = self.result(data, 'differences_found')
        self.assertEqual(r['counts']['missing'], len('Story'))

    def test_page_hints_do_not_hide_loss(self):
        for label, reason in (('Contents', 'possible_contents'),
                              ('Sign up', 'possible_advertising')):
            with self.subTest(label=label):
                data = self.inputs(f'<p>{label}</p><p>Story</p>', '<p>Main</p><p>Lost</p>')
                del data[2].blocks[data[1].pop()['id']]
                r = self.result(data, 'differences_found')
                self.assertEqual(r['counts']['missing'], len('Lost'))
                self.assertEqual([(e['document'], e['confidence'], e['characters'])
                                  for e in r['issues'] if e['reason'] == reason],
                                 [(1, 'low', len(label)), (1, 'low', len('Story'))])

    def test_watermark_phrases(self):
        for phrase in ('scanned by', 'Scanned and proofed', 'downloaded from',
                       'this book was downloaded', 'free books at'):
            text = f'Left {phrase} right.'
            for body in (text, f'<em>{text}</em>'):
                with self.subTest(body=body):
                    data = self.inputs(f'<p>Main</p><p>{body}</p>')
                    r = self.result(data, 'differences_found')
                    self.assertEqual(r['counts']['missing'], len(text))
                    issue, = [i for i in r['issues'] if i['reason'] != 'head']
                    self.assertEqual((issue['type'], issue['reason'], issue['confidence']),
                                     ('missing', 'possible_watermark', 'low'))
                    self.assertEqual((issue['start'], issue['end']), (0, len(text)))

    def test_watermark_domains(self):
        for address in ('OceanOfPDF.com', 'https://www.oceanofpdf.com',
                        'https://oceanofpdf.com/', 'bookfrom.net'):
            with self.subTest(address=address):
                r = self.result(self.inputs(f'<p>Main</p><p>{address}</p>'))
                event, = [i for i in r['issues'] if i['reason'] != 'head']
                self.assertEqual((event['reason'], event['confidence'], event['characters']),
                                 ('watermark', 'high', len(address)))
                data = self.inputs(f'<p>Main</p><p>Left ({address}), right.</p>')
                r = self.result(data, 'differences_found')
                self.assertEqual(r['counts']['missing'], len(f'Left ({address}), right.'))
                event, = [i for i in r['issues'] if i['reason'] == 'possible_watermark']
                self.assertEqual(event['confidence'], 'low')

    def test_watermark_lookalikes(self):
        for text in ('preoceanofpdf.com', 'oceanofpdf.company', 'oceanofpdf.invalid',
                     'oceanofpdf.com.example', 'other-oceanofpdf.com', 'libgenetic',
                     'https://foreign.invalid/oceanofpdf.com'):
            with self.subTest(text=text):
                r = self.result(self.inputs(f'<p>Main</p><p>{text}</p>'), 'differences_found')
                self.assertEqual(r['counts']['missing'], len(text))
                self.assertFalse(any(e['reason'] == 'watermark' for e in r['issues']))

    def test_watermark_inline(self):
        for body in ('Text scanned  by hand.', 'Text scanned\nby hand.',
                     'Text scanned\u00a0by hand.', 'Text <i>scanned</i> by hand.'):
            with self.subTest(body=body):
                r = self.result(self.inputs(f'<p>Main</p><p>{body}</p>'), 'differences_found')
                self.assertEqual(r['counts']['missing'], len('Text scanned by hand.'))
                self.assertEqual({i['reason'] for i in r['issues'] if i['type'] == 'missing'},
                                 {'possible_watermark'})
        r = self.result(self.inputs('<p>Main</p><p>oceanofpdf<em>.com</em></p>'))
        marks = [e for e in r['issues'] if e['reason'] == 'watermark']
        self.assertEqual([e['characters'] for e in marks], [10, 4])
        r = self.result(self.inputs('<p>Main</p><p>oceanofpdf<i>.invalid</i></p>'),
                        'differences_found')
        self.assertEqual(r['counts']['missing'], len('oceanofpdf.invalid'))

    def test_partial_watermark(self):
        from unittest.mock import patch
        import re
        from booktrans.provenance import Text, slices

        # Сохранённый текст имеет приоритет. При разрыве карты конец
        # пропуска не должен превращаться в искусственную границу домена.
        for text in ('oceanofpdf.com', 'oceanofpdf.com.example', 'oceanofpdf.company'):
            with patch.object(E, 'WATERMARK', re.compile(r'(?!)')):
                data = self.inputs(f'<p>Main</p><p>{text}</p>')
            self.result(data)
            b = data[1][-1]
            stop = len('oceanofpdf') if text == 'oceanofpdf.com' else len('oceanofpdf.com')
            edited = slices(Text(b['text'], data[2].blocks[b['id']]), [(0, stop, '')])
            b['text'], data[2].blocks[b['id']] = str(edited), edited.spans
            self.assertEqual(self.result(data, 'differences_found')['counts']['missing'], stop)

    def test_possible_watermark_on_short_page(self):
        text = 'Contents scanned by hand.'
        r = self.result(self.inputs('<p>Main</p>', f'<p>{text}</p>'), 'differences_found')
        self.assertEqual(r['counts']['missing'], len(text))
        self.assertEqual([i['reason'] for i in r['issues'] if i['type'] == 'missing'],
                         ['possible_watermark'])

    def test_positions(self):
        for bad in (None, b'<broken>', xhtml('<p>é</p>').encode('latin1')):
            data = self.inputs(bad, '<p>Contents</p>', '<p>Last</p>')
            r = self.result(data, 'incomplete')
            self.assertEqual(r['counts']['missing'], 0)
            self.assertEqual(data[2].blocks[data[1][-1]['id']][0].key[0], 3)
            self.assertIsNone(next(i['characters'] for i in r['issues'] if i['type'] == 'unsupported'))

    def test_mismatch_and_independent_loss(self):
        d = self.inputs('<p>' + 'a'*1001 + '</p><p>Keep</p><p>Gone</p>')
        d[1][0]['text'] = 'b'*1001
        del d[2].blocks[d[1].pop()['id']]
        r = self.result(d, 'incomplete')
        self.assertEqual(r['counts']['ambiguous'], 1001)
        self.assertEqual(r['counts']['missing'], 4)

    def test_cli(self):
        from unittest.mock import patch
        from booktrans import coverage as C
        for pages, status, label in [
                (('<p>PrivateToken</p>',), 'covered', 'Покрытие подтверждено'),
                (('<p>PrivateToken</p>', '<p>Contents</p>'), 'differences_found', 'Найдены расхождения'),
                (('<p>PrivateToken</p>', None, '<p>Contents</p>'), 'incomplete', 'Проверка неполна'),
                ((b'<PrivateToken>',), 'incomplete', 'Проверка неполна')]:
            package(self.path, *pages)
            with patch('socket.socket.connect', side_effect=AssertionError), \
                    patch.object(E, 'read_book', wraps=E.read_book) as read:
                self.assertEqual(C.audit_epub(self.path)['status'], status)
                self.assertEqual(set(read.call_args.kwargs), {'audit'})
            outputs = []
            for flag in ([], ['--json'], ['--json']):
                run = subprocess.run([sys.executable, '-m', 'booktrans.coverage', str(self.path), *flag],
                                     cwd=self.path.parent, capture_output=True, text=True,
                                     env=dict(os.environ, PYTHONPATH=str(Path(E.__file__).parents[1])))
                self.assertEqual(run.stderr, '')
                self.assertEqual(run.returncode, int(status == 'incomplete'))
                for secret in ('PrivateToken', 'sample.epub', 'part 0', str(self.path.parent), 'Test'):
                    self.assertNotIn(secret, run.stdout)
                if flag:
                    outputs.append(run.stdout)
                    result = json.loads(run.stdout)
                    self.assertEqual(result['schema_version'], 1)
                    self.assertEqual(result['status'], status)
                else:
                    self.assertIn(label, run.stdout)
            self.assertEqual(*outputs)
            self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_removed(self):
        for pages, index, n, doc in [
                (('<p>One</p><p>Next</p>',), 1, 4, 1),
                (('<p>One</p>', '<p>Other</p>'), 1, 5, 2),
                (('<p>One</p><aside epub:type="footnote" id="n">Note</aside>',), 1, 4, 1),
                (('<p><a href="#n">One</a></p><aside epub:type="footnote" id="n">Note</aside>',),
                 1, 4, 1)]:
            data = self.inputs(*pages)
            self.result(data)
            del data[2].blocks[data[1].pop(index)['id']]
            r = self.result(data, 'differences_found')
            lost = [i for i in r['issues'] if i['type'] == 'missing']
            self.assertEqual([(i['characters'], i['document'], i['start']) for i in lost],
                             [(n, doc, 0)])
        data = self.inputs('<p>One word left</p>')
        from booktrans.provenance import Text, slices
        b = data[1][0]
        edited = slices(Text(b['text'], data[2].blocks[b['id']]), [(4, 9, '')])
        b['text'], data[2].blocks[b['id']] = str(edited), edited.spans
        r = self.result(data, 'differences_found')
        self.assertEqual(r['counts']['missing'], 5)
        data = self.inputs('<p>Main</p><table><tr><td>A</td><td>Cell</td></tr></table>')
        b = data[1][1]
        b['text'] = 'A'
        del data[2].blocks[b['id']][1:]
        self.assertEqual(self.result(data, 'differences_found')['counts']['missing'], 4)

    def test_order_and_copies(self):
        for pages in (('<p>One</p><p>Two</p>',), ('<p>One</p>', '<p>Two</p>')):
            data = self.inputs(*pages)
            data[1].reverse()
            r = self.result(data, 'differences_found')
            self.assertIn('reordered', {i['type'] for i in r['issues']})
        data = self.inputs('<p>One</p>', '<p>Two</p>')
        first, second = data[1]
        second['text'] = first['text']
        data[2].blocks[second['id']] = data[2].blocks[first['id']]
        r = self.result(data, 'differences_found')
        self.assertEqual((r['counts']['missing'], r['duplicate_characters']), (3, 3))
        self.assertEqual([(i['type'], i['document']) for i in r['issues'] if i['type'] != 'excluded'],
                         [('duplicated', 1), ('missing', 2)])
        data = self.inputs('<p>Same</p><p>Same</p>')
        self.result(data)
        a, b = data[2].blocks.values()
        b[0].key = a[0].key
        r = self.result(data, 'differences_found')
        self.assertEqual((r['counts']['missing'], r['duplicate_characters']), (4, 4))

    def test_glue(self):
        data = self.inputs('<p>One</p><p>Two</p>')
        second = data[1].pop()
        first = data[1][0]
        first['text'] += second['text']
        s, = data[2].blocks.pop(second['id'])
        s.lo, s.hi = 3, 6
        data[2].blocks[first['id']].append(s)
        r = self.result(data, 'differences_found')
        self.assertEqual([i['output_start'] for i in r['issues'] if i['type'] == 'boundary_loss'], [3])

    def test_note_order(self):
        data = self.inputs('<p><a href="#n">Main</a></p><aside epub:type="footnote" id="n">'
                           '<p>One</p><p>Two</p></aside><p>End</p>')
        self.result(data)
        data[1].append(data[1].pop(1))
        self.result(data)
        note = data[1][-1]
        note['text'] = 'Two One'
        first, _, last = data[2].blocks[note['id']]
        first.key, last.key = last.key, first.key
        r = self.result(data, 'differences_found')
        self.assertEqual([(e['block'], e['output_start']) for e in r['issues']
                          if e['type'] == 'reordered'], [(note['id'], 4)])

    def test_table_escape(self):
        from booktrans.output import _cells
        data = self.inputs('<p>Main</p><table><tr><td>A | B</td><td>C</td></tr></table>')
        self.result(data)
        b = data[1][-1]
        self.assertEqual(_cells(b['text']), ['A | B', 'C'])
        pos = b['text'].index('\\')
        b['text'] = b['text'].replace('\\', '')
        for s in data[2].blocks[b['id']]:
            s.lo -= s.lo > pos
            s.hi -= s.hi > pos
        self.assertEqual(_cells(b['text']), ['A', 'B', 'C'])
        r = self.result(data, 'incomplete')
        self.assertEqual([e['output_start'] for e in r['issues']
                          if e['reason'] == 'table_separator'], [pos])
        self.assertEqual(r['counts']['missing'], 0)

    def test_unicode_boundary(self):
        from booktrans.coverage import compare
        for word in ('Café', 'Cafe\u0301', 'अच्छी', 'Cafe<i>\u0301</i>'):
            with self.subTest(word=word):
                data = self.inputs('<p>Main</p><table><tr><td><p>' + word +
                                   '</p>World</td></tr></table>')
                r = compare(*data)
                self.assertEqual(r['status'], 'differences_found')
                plain = word.replace('<i>', '').replace('</i>', '')
                expected = len('TestMainWorld') + len(unicodedata.normalize('NFC', plain))
                self.assertEqual(sum(r['counts'].values()), expected)
                self.assertEqual([e['type'] for e in r['issues'] if e['type'] != 'excluded'],
                                 ['boundary_loss'])
        self.result(self.inputs('<p>Ca<i>fe\u0301</i>teria</p>'))
        self.result(self.inputs('<p>Main</p><table><tr><td><p>Cafe\u0301.</p>World</td></tr></table>'))

    def test_stale_formatted_offsets(self):
        for text in ('One <i></i> left', 'One <i>wo</i> left', 'One <i>words</i> left',
                     'One <i>words</i> lef'):
            with self.subTest(text=text):
                data = self.inputs('<p>One <em>word</em> left</p><p>Keep</p>')
                b = data[1][0]
                b['text'] = text
                r = self.result(data, 'incomplete')
                self.assertEqual(r['counts']['ambiguous'], len('One word left'))
                self.assertEqual(r['counts']['preserved'], len('Keep'))
                self.assertFalse(any(i['type'] in ('missing', 'extra') for i in r['issues']))
                error, = [i for i in r['issues'] if i['reason'] == 'stale_offsets']
                self.assertEqual((error['document'], error['block'], error['output_start'],
                                  error['output_end']), (1, b['id'], 0, len(text)))

    def test_long_formatted_mismatch(self):
        data = self.inputs('<p><em>' + 'a'*1001 + '</em></p><p>Keep</p>')
        data[1][0]['text'] = '<i>' + 'b'*1002 + '</i>'
        r = self.result(data, 'incomplete')
        self.assertEqual(r['counts']['ambiguous'], 1001)
        self.assertEqual(r['counts']['missing'], 0)

    def test_table_row_boundary(self):
        data = self.inputs('<p>Main</p><table><tr><td>A</td></tr><tr><td>B</td></tr></table>')
        self.result(data)
        b = data[1][-1]
        b['text'] = b['text'].replace('\n', ' ')
        r = self.result(data, 'incomplete')
        self.assertIn('table_separator', [e['reason'] for e in r['issues']])

    def test_space_after_mark(self):
        from booktrans.coverage import compare
        from booktrans.provenance import Text, slices
        data = self.inputs('<p>Cafe<i>\u0301 </i>World</p>')
        b = data[1][0]
        i = b['text'].index(' ')
        edited = slices(Text(b['text'], data[2].blocks[b['id']]), [(i, i+1, '')])
        b['text'], data[2].blocks[b['id']] = str(edited), edited.spans
        r = compare(*data)
        self.assertEqual(r['status'], 'differences_found')
        self.assertIn('boundary_loss', [e['type'] for e in r['issues']])

    def test_table_delimiter_kind(self):
        for replacement in (' ', ' \n '):
            data = self.inputs('<p>Main</p><table><tr><td>One</td><td>Two</td></tr></table>')
            b = data[1][-1]
            b['text'] = 'One' + replacement + 'Two'
            _, sep, tail = data[2].blocks[b['id']]
            sep.hi = tail.lo = 3 + len(replacement)
            tail.hi = len(b['text'])
            r = self.result(data, 'incomplete')
            self.assertIn('table_separator', [e['reason'] for e in r['issues']])

    def test_uncertain_origin(self):
        from booktrans.coverage import compare
        for mode in ('absent', 'invalid', 'partial'):
            with self.subTest(mode=mode):
                data = self.inputs('<p>Keep</p><p>Lost</p>', '<p>Other</p>')
                del data[2].blocks[data[1].pop(1)['id']]
                bid = data[1][-1]['id']
                span, = data[2].blocks[bid]
                if mode == 'absent':
                    del data[2].blocks[bid]
                elif mode == 'invalid':
                    span.end += 1
                else:
                    span.lo = span.start = 2
                r = self.result(data, 'incomplete')
                self.assertEqual(r, compare(*data))
                self.assertEqual(r['counts']['ambiguous'], 2 if mode == 'partial' else 5)
                self.assertEqual(r['counts']['missing'], 4)
                self.assertFalse(any(i['type'] == 'extra' for i in r['issues']))
                self.assertEqual([i['document'] for i in r['issues'] if i['type'] == 'missing'], [1])

    def test_wrong_origin_only(self):
        data = self.inputs('<p>First</p><p>Second</p>')
        first, second = data[2].blocks.values()
        first[0].key = second[0].key
        r = self.result(data, 'incomplete')
        self.assertEqual(r['counts']['ambiguous'], 5)
        self.assertEqual(r['counts']['missing'], 0)
        self.assertFalse(any(i['type'] in ('extra', 'reordered') for i in r['issues']))

    def test_foreign_address_does_not_hide_loss(self):
        for stale in (False, True):
            with self.subTest(stale=stale):
                data = self.inputs('<p>First</p>', '<p>Second</p><p>Lost</p>')
                first, second, _ = data[2].blocks.values()
                first[0].key = second[0].key
                if stale:
                    first[0].hi += 1
                del data[2].blocks[data[1].pop()['id']]
                r = self.result(data, 'incomplete')
                self.assertEqual([(i['document'], i['type'], i['characters']) for i in r['issues']
                                  if i['type'] in ('missing', 'ambiguous')],
                                 [(1, 'ambiguous', 5), (2, 'missing', 4)])

    def test_formatted_map_gap(self):
        data = self.inputs('<p>One <i>word</i> left</p><p>Gone</p>')
        del data[2].blocks[data[1].pop()['id']]
        data[2].blocks[data[1][0]['id']].clear()
        r = self.result(data, 'incomplete')
        # Без адреса нельзя установить, какой из двух исходных фрагментов выведен.
        self.assertEqual(r['counts']['missing'], 0)
        self.assertEqual(r['counts']['ambiguous'], len('One word leftGone'))
        self.assertEqual({e['path'] for e in r['issues'] if e['type'] == 'ambiguous'},
                         {(1, 0), (1, 0, 0), (1, 1)})
        self.assertFalse(any(i['type'] == 'extra' for i in r['issues']))

    def test_unmapped_visible_text(self):
        for body in ('<p>A</p><p>A</p>', '<p>Foo<br/>Bar</p>', '<p> abc </p>',
                     '<p>Main</p><table><tr><td>A|B</td><td>C</td></tr></table>'):
            with self.subTest(body=body):
                data = self.inputs(body)
                data[2].blocks.clear()
                r = self.result(data, 'incomplete')
                self.assertEqual(r['counts']['missing'], 0)
                self.assertFalse(any(i['type'] == 'extra' for i in r['issues']))

    def test_table_source_shape(self):
        from booktrans.provenance import Span
        for empty in (True, False):
            cells = '<td>One</td>' + ('<td/>' if empty else '') + '<td>Two</td>'
            data = self.inputs('<p>Main</p><table><tr>' + cells + '</tr></table>')
            self.result(data)
            b = data[1][-1]
            spans = data[2].blocks[b['id']]
            sep = ' | ' if empty else ' '
            b['text'] = 'One' + sep + 'Two'
            spans[1:-1] = [Span(None, 0, 0, 3, 3+len(sep), 'separator', sep)]
            spans[-1].lo = 3+len(sep)
            spans[-1].hi = len(b['text'])
            r = self.result(data, 'differences_found')
            self.assertIn('table_shape', [i['reason'] for i in r['issues']])
        self.result(self.inputs('<p>Main</p><table><tr><td>A</td></tr><tr><td/></tr>'
                                '<tr><td colspan="2">B<table><tr><td>C</td></tr></table>'
                                '</td></tr></table>'))

    def test_lost_table_kind(self):
        from booktrans.provenance import Span
        data = self.inputs('<p>Main</p><table><tr><td>One</td><td>Two</td></tr></table>')
        b = data[1][-1]
        b.update(kind='p', text='One Two')
        spans = data[2].blocks[b['id']]
        spans[1] = Span(None, 0, 0, 3, 4, 'separator', ' ')
        spans[-1].lo, spans[-1].hi = 4, 7
        r = self.result(data, 'differences_found')
        self.assertIn('table_shape', [i['reason'] for i in r['issues']])
        self.result(self.inputs('<p>Main</p><aside epub:type="footnote" id="n">'
                                '<table><tr><td>One</td><td>Two</td></tr></table></aside>'))

    def test_domain_between_breaks(self):
        data = self.inputs('<p>Main</p><p>One<br/>oceanofpdf.com<br/>Two</p>')
        r = self.result(data, 'differences_found')
        self.assertEqual(r['counts']['missing'], 20)
        self.assertFalse(any(i['reason'] == 'watermark' for i in r['issues']))

    def test_technical_context(self):
        for tag, text in [('pre', 'import zlib'), ('code', 'zlib'), ('p', 'zlib'),
                          ('pre', 'oceanofpdf.com'), ('code', 'oceanofpdf.com'),
                          ('p', 'Read oceanofpdf.com now')]:
            with self.subTest(tag=tag, text=text):
                body = f'<{tag}>{text}</{tag}>'
                if tag == 'code':
                    body = '<p>' + body + '</p>'
                r = self.result(self.inputs('<p>Main</p>' + body), 'differences_found')
                self.assertEqual(r['counts']['missing'], len(text))
                self.assertEqual([(e['reason'], e['confidence']) for e in r['issues']
                                  if e['type'] == 'missing'], [('possible_watermark', 'low')])

    def test_composite_loss(self):
        from booktrans.coverage import compare
        from booktrans.provenance import Text, slices
        for plain, markup in [('e\u0301', False), ('e\u0301', True), ('가', False)]:
            for index in (0, 1):
                with self.subTest(plain=plain, markup=markup, index=index):
                    body = plain[0] + '<i>' + plain[1] + '</i>' if markup else plain
                    data = self.inputs('<p>' + body + '</p>')
                    b = data[1][0]
                    pos = b['text'].index(plain[index])
                    edited = slices(Text(b['text'], data[2].blocks[b['id']]), [(pos, pos+1, '')])
                    b['text'], data[2].blocks[b['id']] = str(edited), edited.spans
                    r = compare(*data)
                    self.assertEqual(r['status'], 'differences_found')
                    self.assertEqual(sum(r['counts'].values()), 5)
                    self.assertEqual(r['counts']['missing'], 1)
                    self.assertEqual(r['counts']['preserved'], 0)

    def test_bad_map(self):
        from booktrans.provenance import Span
        for mutation in ('wrong', 'bounds', 'gap', 'text', 'markup'):
            data = self.inputs('<p>Word</p><p>Next</p>')
            first, second = data[1]
            a, b = data[2].blocks.values()
            if mutation == 'wrong':
                a[0].key = b[0].key
            elif mutation == 'bounds':
                a[0].end += 1
            elif mutation == 'gap':
                a.clear()
            elif mutation == 'text':
                first['text'] = 'Ward'
            else:
                first['text'] += ' Word'
                a.append(Span(None, 0, 0, 4, 9, 'markup'))
            r = self.result(data, 'incomplete')
            self.assertIn('invalid_map', {i['type'] for i in r['issues']})
            if mutation == 'markup':
                extra, = [i for i in r['issues'] if i['type'] == 'extra']
                self.assertEqual((extra['block'], extra['output_start'], extra['output_end']),
                                 (first['id'], 4, 9))
            if mutation == 'text':
                self.assertEqual(r['counts']['ambiguous'], len('Word'))
                self.assertEqual(r['counts']['preserved'], len('Next'))

    def test_review(self):
        from booktrans.provenance import Text, slices
        self.result(self.inputs('<p>self-\ndefense</p>'))
        data = self.inputs('<p>One word left</p>')
        data[1][0]['text'] = 'One left'
        r = self.result(data, 'incomplete')
        self.assertEqual(r['counts']['ambiguous'], len('One word left'))
        self.assertIn('stale_offsets', {i['reason'] for i in r['issues']})
        for page, start, end, issue in (
                ('<p>Main</p><aside epub:type="footnote" id="n"><p>'
                 '<a epub:type="backlink">1</a></p><p>Note</p></aside>', 0, 2, 'missing'),
                ('<p>One <i>Two</i></p>', 3, 4, 'boundary_loss'),
                ('<p>One<br/>Two</p>', 3, 7, 'boundary_loss'),
                ('<p>Main</p><table><tr><td>One</td><td>Two</td></tr></table>',
                 3, 6, 'boundary_loss')):
            data = self.inputs(page)
            self.result(data)
            b = data[1][-1]
            text = slices(Text(b['text'], data[2].blocks[b['id']]), [(start, end, '')])
            b['text'], data[2].blocks[b['id']] = str(text), text.spans
            r = self.result(data, 'differences_found')
            self.assertIn(issue, [i['type'] for i in r['issues']])


    def test_independent_weights(self):
        from booktrans.coverage import compare
        from booktrans.provenance import Span
        data = self.inputs('<p>One   Two</p>')
        data[2].blocks['s01.b0001'][1].end = 4
        self.assertEqual(compare(*data)['source_characters'], 11)
        for body, n in (('foo <span> </span> bar', 7), ('가', 1), ('e<i>\u0301</i>', 1)):
            r = compare(*self.inputs('<p>' + body + '</p>'))
            self.assertEqual(r['source_characters'], 4 + n)
            self.assertEqual(r['status'], 'covered')
        for body, value, kind in (('<p>One</p>', '<br>', 'markup'),
                                  ('<p>Main</p><table><tr><td>AB</td></tr></table>', ' | ', 'separator')):
            data = self.inputs(body)
            b = data[1][-1]
            s, = data[2].blocks[b['id']]
            b['text'] = b['text'][:1] + value + b['text'][1:]
            data[2].blocks[b['id']] = [Span(s.key, 0, 1, 0, 1),
                                       Span(None, 0, 0, 1, 1+len(value), kind),
                                       Span(s.key, 1, s.end, 1+len(value), len(b['text']))]
            self.assertIn('invalid_generated', [i['reason'] for i in
                          self.result(data, 'incomplete')['issues']])

    def test_single_character_losses(self):
        from copy import deepcopy
        from booktrans.provenance import Text, slices

        for body in ('<p>Alpha beta.</p>', '<p>Pre<i>Middle</i>Post</p>',
                     '<div>Left<p>Inside</p>Right</div>',
                     '<table><tr><th>Head</th><td>Value</td></tr></table>',
                     '<pre>Print 42</pre>', '<aside epub:type="footnote" id="n">Note'
                     '<a epub:type="backlink">back</a>Tail</aside>', '<p>Alpha<br/>Bravo</p>',
                     '<p>Пример 中文</p>', '<p>Same</p><p>Same</p>',
                     '<p>Before<a href="https://example.org">Link</a>After</p>'):
            original = self.inputs('<p>Keep</p>' + body)
            self.result(original)
            for j, block in enumerate(original[1][1:], 1):
                bid = block['id']
                for span in original[2].blocks[bid]:
                    if span.kind != 'copy':
                        continue
                    for pos in range(span.lo, span.hi):
                        if block['text'][pos].isspace():
                            continue
                        with self.subTest(body=body, block=bid, pos=pos):
                            data = deepcopy(original)
                            text = Text(block['text'], data[2].blocks[bid])
                            edited = slices(text, [(pos, pos + 1, '')])
                            data[1][j]['text'] = str(edited)
                            stale = self.result(data, 'incomplete')
                            self.assertGreater(stale['counts']['ambiguous'], 0)
                            data[2].blocks[bid] = edited.spans
                            r = self.result(data, 'differences_found')
                            loss, = [i for i in r['issues'] if i['type'] == 'missing']
                            self.assertEqual((loss['document'], loss['path'], loss['field']), span.key)
                            self.assertEqual((loss['start'], loss['characters']),
                                             (span.start + pos - span.lo, 1))


if __name__ == '__main__':
    unittest.main()
