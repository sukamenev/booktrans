#!/usr/bin/env python3
"""Смешанный текст в контейнерах XHTML и HTML, без книг и запросов к модели.

    python3 tests/flow_check.py
"""
import base64
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))
from booktrans import extract as E

PIXEL = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAE'
    'hQGAhKmMIQAAAABJRU5ErkJggg==')


def xhtml(body, prefix=''):
    attr = f' epub:prefix="{prefix}"' if prefix else ''
    return ('<html xmlns="http://www.w3.org/1999/xhtml" '
            f'xmlns:epub="http://www.idpf.org/2007/ops" lang="en"{attr}>'
            '<head><title>Test</title></head><body>' + body + '</body></html>')


def epub(path, body, cover_body=None, picture=False, prefix=''):
    """Минимальная EPUB 3: обязательные метаданные — только заглушки."""
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip')
        z.writestr('META-INF/container.xml',
                    '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
                    '<rootfiles><rootfile full-path="book.opf" '
                    'media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr('book.opf',
                    '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
                    '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                    '<dc:identifier id="id">urn:test:flow</dc:identifier><dc:title>Test</dc:title>'
                    '<dc:language>en</dc:language>'
                    '<meta property="dcterms:modified">2000-01-01T00:00:00Z</meta></metadata>'
                    '<manifest><item id="ch" href="ch.xhtml" media-type="application/xhtml+xml"/>'
                    '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
                    + ('<item id="cover-page" href="cover.xhtml" media-type="application/xhtml+xml"/>'
                       if cover_body is not None else '')
                    + ('<item id="pic" href="pic.png" media-type="image/png"'
                       + (' properties="cover-image"' if cover_body is not None else '') + '/>'
                       if picture or cover_body is not None else '')
                    + '</manifest><spine>'
                    + ('<itemref idref="cover-page"/>' if cover_body is not None else '')
                    + '<itemref idref="ch"/></spine></package>')
        z.writestr('ch.xhtml', xhtml(body, prefix))
        z.writestr('nav.xhtml', xhtml('<nav epub:type="toc"><ol><li>'
                                     '<a href="ch.xhtml">Test</a></li></ol></nav>'))
        if cover_body is not None:
            z.writestr('cover.xhtml', xhtml(cover_body))
        if picture or cover_body is not None:
            z.writestr('pic.png', PIXEL)


def doc(body, styles=None):
    root = ET.fromstring(xhtml(body))
    return E._doc_blocks(root, styles, lambda href: href, {'watermarks': 0, 'junk_pages': 0})


class FlowCheck(unittest.TestCase):
    def read_synthetic(self, ext, body, styles=None, picture=False, prefix=''):
        options = {'ignore_cleanup_errors': True} if sys.version_info >= (3, 10) else {}
        with tempfile.TemporaryDirectory(**options) as directory:
            path = Path(directory) / ('test.' + ext)
            if ext == 'epub':
                epub(path, body, picture=picture, prefix=prefix)
            else:
                # Байтами: текстовый режим на Windows превратил бы \n в \r\n.
                path.write_bytes(xhtml(body, prefix).encode('utf-8'))
                if picture:
                    (path.parent / 'pic.png').write_bytes(PIXEL)
            return E.read_book(str(path), styles=styles)[1]

    def test_menu_items(self):
        for ext in ('epub', 'html'):
            for body, expected in [
                ('<div><menu><li>B</li></menu></div><p>C</p>', ['B', 'C']),
                ('<div><menu><li>B</li><li>B</li></menu></div>', ['B', 'B']),
            ]:
                with self.subTest(ext=ext, body=body):
                    blocks = self.read_synthetic(ext, body)
                    self.assertEqual([b['text'] for b in blocks], expected)
                    self.assertNotEqual(blocks[0]['id'], blocks[1]['id'])

    def test_menu_link(self):
        content = 'A<menu><li><a href="#target"><em>B</em></a></li><li id="target">C</li></menu>D'
        for ext in ('epub', 'html'):
            for wrapper in ('<div>{}</div>', '<ul><li>{}</li></ul>'):
                with self.subTest(ext=ext, wrapper=wrapper):
                    blocks = self.read_synthetic(ext, wrapper.format(content))
                    self.assertEqual([b['text'] for b in blocks], ['A', '<a1><i>B</i></a1>', 'C', 'D'])
                    self.assertEqual([b.get('links', []) for b in blocks],
                                     [[], ['#' + blocks[2]['id']], [], []])

    def test_existing_lists(self):
        link = '<a href="https://example.org/a"><em>B</em></a>'
        for ext in ('epub', 'html'):
            for body in ('<menu><li>{}</li></menu>',
                         '<div><menu><li><p>{}</p></li></menu></div>',
                         '<div><ul><li>{}</li></ul></div>',
                         '<div><ol><li>{}</li></ol></div>'):
                with self.subTest(ext=ext, body=body):
                    markup = body.format(link) + '<div>A<menu></menu>B</div>'
                    self.assertEqual(self.read_synthetic(ext, markup), [
                        {'id': 's01.b0001', 'kind': 'p', 'text': '<a1><i>B</i></a1>',
                         'links': ['https://example.org/a']},
                        {'id': 's01.b0002', 'kind': 'p', 'text': 'AB'}])

    def test_menu_in_template(self):
        body = '<div><template><menu><li></li></menu></template>A<menu></menu>B</div>'
        for ext in ('epub', 'html'):
            with self.subTest(ext=ext):
                self.assertEqual(self.read_synthetic(ext, body),
                                 [{'id': 's01.b0001', 'kind': 'p', 'text': 'AB'}])

    def test_menu_skip(self):
        body = '<div>A<menu><li class="omit">B</li><li>C</li></menu>D</div>'
        for ext in ('epub', 'html'):
            with self.subTest(ext=ext):
                blocks = self.read_synthetic(ext, body, styles={'li|omit': 'skip'})
                self.assertEqual([b['text'] for b in blocks], ['A', 'C', 'D'])

    def test_menu_styles(self):
        def samples(tag):
            body = f'<div class="outer">A<{tag}><li class="item">B</li><li>C</li></{tag}>D</div>'
            seen = {}
            E._scan_doc(ET.fromstring(xhtml(body)), seen)
            return {key: rec['samples'] for key, rec in seen.items()}

        self.assertEqual(samples('ul'), {('li', 'item'): ['B'], ('li', ''): ['C']})
        self.assertEqual(samples('menu'), samples('ul'))

    def test_mixed_containers(self):
        for tag in ('body', 'div', 'section', 'article', 'aside', 'main',
                    'header', 'footer', 'nav', 'blockquote', 'figure', 'figcaption', 'dd', 'dt', 'li'):
            body = 'A<em>B<strong>C</strong></em><p>D</p>E<span>F</span><p>G</p>H'
            if tag != 'body':
                body = f'<{tag}>{body}</{tag}>'
            if tag == 'figcaption':
                body = '<figure>' + body + '</figure>'
            if tag == 'li':
                body = '<ul>' + body + '</ul>'
            if tag in ('dt', 'dd'):
                # dt допускает flow content, кроме заголовков/sectioning/header/footer.
                body = '<dl>' + ('<dt>Term</dt>' if tag == 'dd' else '') + body + (
                    '<dd>Value</dd>' if tag == 'dt' else '') + '</dl>'
            with self.subTest(tag=tag):
                texts = [b[1] for b in doc(body)[0]]
                if tag == 'dd':
                    texts = texts[1:]
                if tag == 'dt':
                    texts = texts[:-1]
                self.assertEqual(texts, ['A<i>B<b>C</b></i>', 'D', 'EF', 'G', 'H'])

    def test_nested_list(self):
        got, _ = doc('<ul><li>A<ul><li>B</li><li>C</li></ul>D<p>E</p>F</li></ul>')
        self.assertEqual([b[1] for b in got], list('ABCDEF'))

    def test_links_and_anchors(self):
        got, anchors = doc('<div id="outer">A<a id="first" href="https://example.org/a"><em>B</em></a>'
                           '<p id="middle">C</p>D<a id="last" href="#middle"><b>E</b></a></div>')
        self.assertEqual([b[1] for b in got], ['A<a1><i>B</i></a1>', 'C', 'D<a1><b>E</b></a1>'])
        self.assertEqual([b[2] for b in got], [['https://example.org/a'], [], ['#middle']])
        self.assertEqual(anchors, {'outer': 0, 'first': 0, 'middle': 1, 'last': 2})

    def test_special_blocks_and_filters(self):
        body = ('A<aside epub:type="footnote" id="n"><p>N</p><p>O</p></aside>B'
                '<table><caption>C</caption><tr><td><p>D</p></td></tr></table>E'
                '<pre>F\n G</pre>H<hr/>I<img src="test.png"/>J'
                '<p class="omit">K</p>L<p>Downloaded from example.org</p>M')
        got, _ = doc(body, {'p|omit': 'skip'})
        self.assertEqual([(b[0], b[1]) for b in got], [
            ('p', 'A'), ('note', 'N O'), ('p', 'B'), ('p', 'C'), ('table', 'D'),
            ('p', 'E'), ('code', 'F\n G'), ('p', 'H'), ('break', ''), ('p', 'I'),
            ('image', 'test.png'), ('p', 'J'), ('p', 'L'), ('p', 'M')])

    def test_container_style(self):
        got, _ = doc('<div class="omit">A<p>B</p>C</div><p>D</p>', {'div|omit': 'skip'})
        # Как прежде: стиль контейнера не отменяет стиль дочернего абзаца.
        self.assertEqual([b[1] for b in got], ['B', 'D'])

    def test_epub_and_html(self):
        for body, expected in [('<blockquote>A</blockquote>', ['A']),
                               ('<blockquote><p>A</p></blockquote>', ['A']),
                               ('A<p>B</p>C<p>D</p>E', list('ABCDE'))]:
            for ext in ('epub', 'html'):
                with self.subTest(body=body, ext=ext):
                    blocks = self.read_synthetic(ext, body)
                    self.assertEqual([b['text'] for b in blocks], expected)

    def test_inline_only_and_nested_image(self):
        got, anchors = doc('A<em id="em">B<strong>C</strong></em>D'
                           '<span>E<img src="test.png"/>F</span>G')
        self.assertEqual([(b[0], b[1]) for b in got], [
            ('p', 'A<i>B<b>C</b></i>DE'), ('image', 'test.png'), ('p', 'FG')])
        self.assertEqual(anchors.get('em'), 0)

    def test_tree_unchanged(self):
        for body in ('A<em>B</em><p>C</p>D', '<div><main>A</main></div>',
                     '<a name="target"><p>A</p><p>B</p></a>',
                     '<svg xmlns="http://www.w3.org/2000/svg"><title>Image</title></svg>'):
            with self.subTest(body=body):
                root = ET.fromstring(xhtml(body))
                before = ET.tostring(root)
                for _ in range(2):
                    E._doc_blocks(root, None, lambda href: href, {'watermarks': 0, 'junk_pages': 0})
                    self.assertEqual(ET.tostring(root), before)

    def test_style_and_empty_anchor(self):
        got, anchors = doc('<blockquote class="v">A<br/>B<p>C</p>D</blockquote>'
                           '<a id="empty"/><em id="empty-em"/><p>E</p>', {'blockquote|v': 'verse'})
        self.assertEqual([(b[0], b[1]) for b in got], [
            ('verse', 'A<br>B'), ('p', 'C'), ('verse', 'D'), ('p', 'E')])
        self.assertEqual(anchors['empty'], 3)
        self.assertEqual(anchors['empty-em'], 3)

    def test_import_filters(self):
        body = ('A<script>BadScript</script>B<style>BadStyle</style>C'
                '<template><p>BadTemplate</p></template>D<p>E</p>F')
        for ext in ('epub', 'html'):
            with self.subTest(ext=ext):
                blocks = self.read_synthetic(ext, body)
                self.assertEqual([b['text'] for b in blocks], ['ABCD', 'E', 'F'])
        with self.assertRaises(E.BadBook):
            self.read_synthetic('epub', 'Contents<p>Entry</p>')

    def test_filters_inside_paragraph(self):
        cases = [
            ('<p>A<script>X</script>B</p>', '<p>AB</p>'),
            ('<p>A<style>X</style>B</p>', '<p>AB</p>'),
            ('<p>A<template>X</template>B</p>', '<p>AB</p>'),
            ('<p>A<em>C<script>X</script><style>Y</style>D<template>Z</template>E</em>B</p>',
             '<p>A<em>CDE</em>B</p>'),
            ('<p>A<em>C</em><style>X</style> B</p>', '<p>A<em>C</em> B</p>'),
            ('<p>A<em>B</em>C<script>X</script>D<style>Y</style>E</p>',
             '<p>A<em>B</em>CDE</p>'),
            ('<div>A<script>X</script>B</div>', '<div>AB</div>'),
            ('<p>A<template><p><a href="https://example.org/x">X</a></p></template>'
             'B<a href="https://example.org/y">Y</a></p><p>End</p>',
             '<p>AB<a href="https://example.org/y">Y</a></p><p>End</p>'),
            ('<p><a href="#hidden">Go</a></p><p>A<template><a id="hidden">X</a></template>B</p><p>End</p>',
             '<p><a href="#hidden">Go</a></p><p>AB</p><p>End</p>'),
        ]
        for ext in ('epub', 'html'):
            for body, clean in cases:
                with self.subTest(ext=ext, body=body):
                    self.assertEqual(self.read_synthetic(ext, body),
                                     self.read_synthetic(ext, clean))

    def test_import_link_binding(self):
        body = ('A<a href="https://example.org/q?k=v"><em>B</em></a>'
                '<p id="target">C</p>D<a href="#target"><strong>E</strong></a>'
                '<a href="#n" epub:type="noteref">1</a>'
                '<aside id="n" epub:type="footnote"><p>N</p></aside>F')
        for ext in ('epub', 'html'):
            with self.subTest(ext=ext):
                blocks = self.read_synthetic(ext, body)
                self.assertEqual([b['text'] for b in blocks], [
                    'A<a1><i>B</i></a1>', 'C', 'D<a1><b>E</b></a1><a2>1</a2>', 'N', 'F'])
                self.assertEqual(blocks[0]['links'], ['https://example.org/q?k=v'])
                self.assertEqual(blocks[2]['links'], ['#s01.b0002', '#n'])
                self.assertEqual(blocks[1]['anchors'], ['target'])
                self.assertEqual(blocks[3]['kind'], 'note')
                self.assertEqual(blocks[3]['note_id'], 'n')

    def test_existing_ids(self):
        body = ('<h1>Heading</h1><div><p id="p">A<em>B</em></p></div>'
                '<blockquote><p>C</p></blockquote><ul><li>D</li><li><p>E</p></li></ul>')
        for ext, sec in (('epub', 's01'), ('html', 's02')):
            blocks = self.read_synthetic(ext, body)
            self.assertEqual([(b['id'], b['text']) for b in blocks], [
                (sec + '.b0001', 'Heading'), (sec + '.b0002', 'A<i>B</i>'),
                (sec + '.b0003', 'C'), (sec + '.b0004', 'D'), (sec + '.b0005', 'E')])
            self.assertEqual(blocks[1].get('anchors'), ['p'])

    def test_consumed_flow_descendants(self):
        cases = [
            ('<div><main>A</main></div><p>Z</p>', ['A', 'Z']),
            ('<div><main>A</main>B</div><p>Z</p>', ['AB', 'Z']),
            ('<ul><li><dl><dt>A</dt><dd>B</dd></dl></li></ul><p>Z</p>', ['AB', 'Z']),
        ]
        for body, expected in cases:
            for ext in ('epub', 'html'):
                with self.subTest(body=body, ext=ext):
                    blocks = self.read_synthetic(ext, body)
                    self.assertEqual([(b['id'], b['text']) for b in blocks], [
                        ('s01.b0001', expected[0]), ('s01.b0002', expected[1])])
        for kind in ('subtitle', 'skip'):
            with self.subTest(kind=kind):
                got, _ = doc('<div class="mapped"><main>A</main></div><p>Z</p>',
                             {'div|mapped': kind})
                expected = [('subtitle', 'A'), ('p', 'Z')] if kind == 'subtitle' else [('p', 'Z')]
                self.assertEqual([(b[0], b[1]) for b in got], expected)

    def test_named_anchor_split(self):
        # name — поддерживаемый импортёром старый HTML, не требование EPUB 3.
        for attrs, prefix in [('name="target"', ''), ('name="target" id="alias"', ''),
                              ('name="target"', 'Start')]:
            with self.subTest(attrs=attrs, prefix=prefix):
                body = (f'<a {attrs}>{prefix}<p>A</p><p>B</p></a><p>C</p>'
                        '<p><a href="#target">Jump</a></p>')
                blocks = self.read_synthetic('html', body)
                self.assertEqual(blocks[-1]['links'], ['#s01.b0001'])
                self.assertIn('target', blocks[0].get('anchors', []))
                if 'id=' in attrs:
                    self.assertIn('alias', blocks[0]['anchors'])
                self.assertFalse(any(b.get('anchors') for b in blocks[1:]))

    def test_last_empty_anchor_for_styled_note(self):
        body = ('<p><a href="#n">1</a></p>{}<a id="page"></a><a id="n"></a>'
                '<p class="note">N</p>')
        for ext in ('epub', 'html'):
            for prefix in ('', 'A'):
                with self.subTest(ext=ext, prefix=prefix):
                    markup = body.format(prefix)
                    blocks = self.read_synthetic(ext, markup, styles={'p|note': 'note'})
                    self.assertEqual(blocks[0]['text'], '<a1>1</a1>')
                    self.assertEqual(blocks[0]['links'], ['#n'])
                    self.assertEqual([b['text'] for b in blocks[1:-1]], list(prefix))
                    self.assertEqual(blocks[-1]['kind'], 'note')
                    self.assertEqual(blocks[-1]['text'], 'N')
                    self.assertEqual(blocks[-1]['note_id'], 'n')
                    self.assertEqual(blocks[-1].get('anchors'), ['page', 'n'])

    def test_wrapper_anchor_after_text(self):
        cases = [
            ('A<ins id="t"> <ins id="inner"><p>B</p></ins></ins>C',
             ['A', 'B', 'C'], 1),
            ('A<ins id="t">B<p id="inner">C</p>D</ins>E', ['AB', 'C', 'DE'], 0),
        ]
        for ext in ('epub', 'html'):
            for body, texts, target in cases:
                with self.subTest(ext=ext, body=body):
                    blocks = self.read_synthetic(ext, body + '<p><a href="#t">Jump</a></p>')
                    self.assertEqual([b['text'] for b in blocks], texts + ['<a1>Jump</a1>'])
                    self.assertIn('inner', blocks[1]['anchors'])
                    self.assertIn('t', blocks[target]['anchors'])
                    self.assertEqual(blocks[-1]['links'], ['#' + blocks[target]['id']])

    def test_empty_anchor_after_text(self):
        cases = [
            ('A<a id="k"></a>', 1),
            ('A<span><a id="k"> </a></span> ', 1),
            ('A<a id="k"></a><em>C</em>', 0),
            ('A<a id="k"><em>C</em></a>', 0),
        ]
        for ext in ('epub', 'html'):
            for prefix, target in cases:
                with self.subTest(ext=ext, prefix=prefix):
                    body = prefix + '<p>B</p><p><a href="#k">Jump</a></p>'
                    blocks = self.read_synthetic(ext, body)
                    self.assertEqual(len(blocks), 3)
                    self.assertEqual(blocks[1]['text'], 'B')
                    self.assertEqual(blocks[target].get('anchors'), ['k'])
                    self.assertNotIn('anchors', blocks[1 - target])
                    self.assertEqual(blocks[-1]['links'], ['#' + blocks[target]['id']])

        # В конце документа якорь остаётся на последнем участке.
        for ext in ('epub', 'html'):
            with self.subTest(ext=ext, end=True):
                blocks = self.read_synthetic(ext, '<p><a href="#k">Jump</a></p>A<a id="k"></a>')
                self.assertEqual([b['text'] for b in blocks], ['<a1>Jump</a1>', 'A'])
                self.assertEqual(blocks[1].get('anchors'), ['k'])
                self.assertEqual(blocks[0]['links'], ['#s01.b0002'])
        blocks = self.read_synthetic('html', 'A<a name="k"></a><p>B</p>')
        self.assertEqual([b['text'] for b in blocks], ['A', 'B'])
        self.assertEqual(blocks[1].get('anchors'), ['k'])

    def test_link_split_at_image(self):
        for ext in ('epub', 'html'):
            for left, right in [('', ''), ('L', ''), ('', 'R'), ('L', 'R')]:
                with self.subTest(ext=ext, left=left, right=right):
                    body = (f'A<a href="https://example.org">{left}'
                            f'<img alt="pic" src="pic.png"/>{right}</a>B')
                    blocks = self.read_synthetic(ext, body, picture=True)
                    self.assertEqual([b['text'] for b in blocks], [
                        'A<a1>L</a1>' if left else 'A', 'pic.png',
                        '<a1>R</a1>B' if right else 'B'])
                    for block, label in ((blocks[0], left), (blocks[2], right)):
                        self.assertEqual(block.get('links', []),
                                         ['https://example.org'] if label else [])

    def test_markup_split_at_image(self):
        image = '<img alt="pic" src="pic.png"/>'
        link = '<a href="https://example.org">'
        cases = [
            (f'<em>L{image}R</em>', 'A<i>L</i>', '<i>R</i>B', []),
            (f'{link}<em>L{image}R</em></a>', 'A<a1><i>L</i></a1>',
             '<a1><i>R</i></a1>B', ['https://example.org']),
            (f'{link}{image}<span id="k"></span></a>', 'A', 'B', []),
        ]
        for ext in ('epub', 'html'):
            for markup, left, right, links in cases:
                with self.subTest(ext=ext, markup=markup):
                    blocks = self.read_synthetic(ext, 'A' + markup + 'B', picture=True)
                    self.assertEqual([b['text'] for b in blocks], [left, 'pic.png', right])
                    for block in (blocks[0], blocks[2]):
                        self.assertEqual(block.get('links', []), links)
                    if 'id="k"' in markup:
                        self.assertEqual(blocks[2].get('anchors'), ['k'])

    def test_verse_context(self):
        body = ('<p>Intro</p><blockquote epub:type="epigraph z3998:poem">'
                'First<br/>Second<p><a href="#end">Third</a></p>Last'
                '</blockquote><p id="end">End</p>')
        for ext in ('epub', 'html'):
            for styles in (None, {'p|': 'p'}):
                with self.subTest(ext=ext, styles=styles):
                    blocks = self.read_synthetic(ext, body, styles)
                    self.assertEqual([(b['kind'], b['text']) for b in blocks], [
                        ('p', 'Intro'), ('verse', 'First<br>Second'), ('verse', '<a1>Third</a1>'),
                        ('verse', 'Last'), ('p', 'End')])
                    self.assertEqual(blocks[2]['links'], ['#s01.b0005'])
                    self.assertEqual(blocks[-1]['id'], 's01.b0005')

    def test_verse_context_prefix(self):
        prefix = 'lit: https://www.daisy.org/z3998/2012/vocab/structure/ z3998: https://example.org/'
        body = ('<p class="v">A<br/>B</p><p epub:type="z3998:poem">C</p>'
                '<p epub:type="lit:poems">D</p><p epub:type="lit:lyrics">E</p>'
                '<p epub:type="lit:song">F</p><p epub:type="lit:hymn">G</p>')
        for ext in ('epub', 'html'):
            with self.subTest(ext=ext):
                blocks = self.read_synthetic(ext, body, prefix=prefix)
                self.assertEqual([b['kind'] for b in blocks], ['p'] * 3 + ['verse'] * 3)

    def test_verse_context_prefix_comma(self):
        prefix = 'z3998: http://www.daisy.org/z3998/2012/vocab/structure/'
        other = ' se: https://example.org/'
        body = '<blockquote epub:type="z3998:poem"><p>A<br/>B</p></blockquote>'
        for ext in ('epub', 'html'):
            with self.subTest(ext=ext):
                blocks = self.read_synthetic(ext, body, prefix=prefix + ',' + other)
                self.assertEqual(blocks[0]['kind'], 'verse')
                self.assertEqual(blocks, self.read_synthetic(ext, body, prefix=prefix + other))
                for suffix in (',', ',other' + other):
                    self.assertEqual(self.read_synthetic(ext, body, prefix=prefix + suffix)[0]['kind'], 'p')

    def test_verse_context_roles(self):
        body = ('<section epub:type="z3998:verse"><header><p>Head</p></header>'
                '<p class="part">Part</p><p class="omit">Skip</p>'
                '<p>Read <cite>Source</cite></p><p><i><cite>Book</cite></i></p>'
                '<section role="doc-endnotes"><ol><li>Annotation</li></ol></section></section>')
        blocks, _ = doc(body, {'p|part': 'subtitle', 'p|omit': 'skip'})
        self.assertEqual([b[0] for b in blocks], ['p', 'subtitle', 'verse', 'p', 'p'])

    def test_verse_page(self):
        body = ('<p><a href="#end">Contents</a><br/>Next</p>'
                '<img src="pic.png" alt="pic"/><p id="end"><em>Last</em></p>')
        blocks = self.read_synthetic('epub', body, {'p|': 'verse'}, picture=True)
        self.assertEqual([(b['kind'], b['text']) for b in blocks],
                         [('verse', '<a1>Contents</a1><br>Next'), ('image', 'pic.png'),
                          ('verse', '<i>Last</i>')])
        self.assertEqual(blocks[0]['links'], ['#s01.b0003'])
        self.assertEqual(blocks[2]['id'], 's01.b0003')

    def test_verse_on_filtered_pages(self):
        for tail, expected in [('<p>Contents unknown.</p>', ['Contents unknown.']),
                               ('<h2>Part</h2>' * 5, ['Part'] * 5)]:
            with self.subTest(tail=tail):
                body = '<p class="line">Line</p>' + tail
                blocks = self.read_synthetic('epub', body, {'p|line': 'verse'})
                self.assertEqual([b['text'] for b in blocks], ['Line'] + expected)

    def test_verse_on_another_page(self):
        # Карта стихов не должна отменять фильтры на соседней странице.
        for toc in ('<p>Contents</p>', '<h2>Part</h2>' * 5,
                    '<p><a href="https://example.org/">Part</a></p>' * 5):
            with self.subTest(toc=toc), tempfile.TemporaryDirectory() as d:
                path = Path(d) / 'test.epub'
                epub(path, '<p>Intro</p><p class="line">Line</p>', cover_body=toc)
                blocks = E.read_book(str(path), styles={'p|line': 'verse'})[1]
                self.assertEqual([b['text'] for b in blocks], ['Intro', 'Line'])

    def test_verse_outside_navigation(self):
        nav = ''.join(f'<nav epub:type="{kind}"><h2>Contents</h2><ol><li>Entry</li></ol></nav>'
                      for kind in ('toc', 'page-list', 'landmarks', 'lot'))
        body = (f'<section id="start">{nav}Intro<a href="#line">1</a>'
                '<p id="line"><a href="#start">Line</a></p></section>')
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'test.epub'
            epub(path, body + '<p>Downloaded from example.org</p>')
            meta, blocks, _, _ = E.read_book(str(path), styles={'p|': 'verse'})
        self.assertEqual(meta['_cleaned']['watermarks'], 1)
        self.assertEqual([(b['kind'], b['text']) for b in blocks],
                         [('p', 'Intro<a1>1</a1>'), ('verse', '<a1>Line</a1>')])
        self.assertEqual(blocks[0]['links'], ['#s01.b0002'])
        self.assertEqual(blocks[1]['links'], ['#s01.b0001'])
        blocks = self.read_synthetic('epub', 'First' + nav + 'Second', {'body|': 'verse'})
        self.assertEqual([b['text'] for b in blocks], ['First', 'Second'])

    def test_verse_navigation_controls(self):
        nav = '<nav epub:type="page-list"><h2>Contents</h2><ol><li>42</li></ol></nav>'
        with self.assertRaises(E.BadBook):
            self.read_synthetic('epub', nav + '<p>Entry</p>', {'li|': 'verse'})
        # Уже читавшаяся страница не должна потерять навигацию.
        body = '<p>Intro</p>' + nav + '<p class="line">Line</p>'
        blocks = self.read_synthetic('epub', body, {'p|line': 'verse'})
        self.assertEqual([b['text'] for b in blocks], ['Intro', 'Contents', '42', 'Line'])
        # При восстановлении отсеянной страницы оставляем только стих.
        blocks = self.read_synthetic('epub', nav + '<p epub:type="z3998:poem">Line</p>')
        self.assertEqual([(b['kind'], b['text']) for b in blocks], [('verse', 'Line')])

    def test_auto_verse_keeps_navigation(self):
        line = '<p id="line" epub:type="z3998:poem"><a href="#toc">Line</a></p>'
        for heading, count in [('Contents', 1), ('Part', 5)]:
            with self.subTest(heading=heading):
                heads = f'<h2><a href="#line">{heading}</a></h2>' * count
                blocks = self.read_synthetic('epub', line + f'<nav id="toc">{heads}</nav>')
                self.assertEqual(len(blocks), count + 1)
                self.assertEqual(blocks[0]['links'], ['#s01.b0002'])
                self.assertEqual(blocks[1]['links'], ['#s01.b0001'])
                self.assertEqual(blocks[0]['kind'], 'verse')

    def test_epigraph_page(self):
        motto = '<p class="epigraph" id="e"><em>First motto.</em></p>'
        for image in ('', '<img src="pic.png" alt=""/>'):
            with self.subTest(image=image), tempfile.TemporaryDirectory() as d:
                path = Path(d) / 'test.epub'
                epub(path, '<p>Read <a href="cover.xhtml#e">motto</a></p>', cover_body=image + motto)
                _, blocks, cover, _ = E.read_book(str(path))
                self.assertEqual(cover, PIXEL)
                self.assertEqual(blocks, [
                    {'id': 's01.b0001', 'kind': 'subtitle', 'text': '<i>First motto.</i>', 'anchors': ['e']},
                    {'id': 's02.b0001', 'kind': 'p', 'text': 'Read <a1>motto</a1>', 'links': ['#s01.b0001']}])

    def test_short_chapter(self):
        chapter = ('<h1>Contents of the box</h1>'
                   '<p id="box">Read <a href="ch.xhtml#end">more</a>.</p>')
        for page in (chapter, '<section epub:type="chapter">' + chapter + '</section>'):
            with self.subTest(page=page), tempfile.TemporaryDirectory() as d:
                path = Path(d) / 'test.epub'
                epub(path, '<p id="end"><a href="cover.xhtml#box">Back</a></p>', cover_body=page)
                meta, blocks, _, _ = E.read_book(str(path))
                self.assertEqual(meta['_cleaned']['junk_pages'], 0)
                self.assertEqual([b['text'] for b in blocks],
                                 ['Contents of the box', 'Read <a1>more</a1>.', '<a1>Back</a1>'])
                self.assertEqual(blocks[1]['links'], ['#s02.b0001'])
                self.assertEqual(blocks[2]['links'], ['#s01.b0002'])

    def test_chapter_with_one_word(self):
        short = self.read_synthetic('epub', '<h1>Contents of the box</h1><p>Mix.</p>')
        self.assertEqual([b['text'] for b in short], ['Contents of the box', 'Mix.'])

    def test_short_sentence_with_link(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'test.epub'
            page = '<h1>Contents of the box</h1><p>I <a href="ch.xhtml#x">agree</a>.</p>'
            epub(path, '<p id="x">Text</p>', cover_body=page)
            blocks = E.read_book(str(path))[1]
            self.assertEqual([b['text'] for b in blocks],
                             ['Contents of the box', 'I <a1>agree</a1>.', 'Text'])
            self.assertEqual(blocks[1]['links'], ['#s02.b0001'])

    def test_verse_only_in_nav(self):
        nav = '<nav epub:type="toc"><p class="v"><a href="ch.xhtml">Entry</a></p></nav>'
        for page, expected in [('<p class="epigraph">Motto</p>', ['Motto']),
                               ('<h1>Contents of the box</h1><p>Body</p>', ['Contents of the box', 'Body'])]:
            headed = nav.replace('<p class="v">', '<h1>Contents</h1><p class="v">')
            for body in (page + nav, headed + page):
                with self.subTest(body=body), tempfile.TemporaryDirectory() as d:
                    path = Path(d) / 'test.epub'
                    epub(path, '<p>Text</p>', cover_body=body)
                    blocks = E.read_book(str(path), styles={'p|v': 'verse'})[1]
                    self.assertEqual([b['text'] for b in blocks], expected + ['Text'])

    def test_filtered_pages(self):
        title = '<h1>Contents of part one</h1>'
        motto = '<p class="epigraph">Motto</p>'
        for page in ('<h1>Contents</h1><p>Chapter one</p>',
                     title + '<p><a href="ch.xhtml">Chapter one</a></p>',
                     title + '<p><a href="ch.xhtml">Topic</a> ... 12</p>',
                     title + '<p><a href="ch.xhtml">Topic</a> ... iv</p>',
                     title + '<p><a href="ch.xhtml">First</a> … p. 1</p>',
                     title + '<p>Chapter 1. <a href="ch.xhtml">First</a></p>',
                     title + '<a href="ch.xhtml"><p>Chapter one</p></a>',
                     title + '<p>Chapter 1: <a href="ch.xhtml">First</a></p>',
                     title + '<p><a href="ch.xhtml">First</a> … pp. 1–2</p>',
                     title + '<p><a href="ch.xhtml">First</a> iv.</p>',
                     title + '<p>Chapter 1: <a href="ch.xhtml">First</a> … pp. 1–2</p>',
                     title + '<p>I <a href="ch.xhtml">Chapter</a></p>',
                     title + '<ol><li>Chapter one</li></ol>',
                     title + '<ol><li>Part<ul><li>Chapter</li></ul></li></ol>',
                     '<nav epub:type="toc">' + title + '<p>Chapter one</p></nav>',
                     '<nav>' + motto + '</nav>', '<h3>Subtitle</h3>',
                     '<h1>Newsletter signup</h1><p>Read more</p>', motto):
            with self.subTest(page=page), tempfile.TemporaryDirectory() as d:
                path = Path(d) / 'test.epub'
                epub(path, '<p>Text</p>', cover_body=page)
                styles = {'p|epigraph': 'skip'} if page == motto else None
                blocks = E.read_book(str(path), styles=styles)[1]
                self.assertEqual(blocks, [{'id': 's02.b0001', 'kind': 'p', 'text': 'Text'}])

    def test_svg_cover(self):
        cover = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1">'
                 '<title>Cover</title><desc>Image description</desc>'
                 '<image href="pic.png" width="1" height="1"/></svg>')
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'test.epub'
            epub(path, '<p>A</p>', cover_body=cover)
            _, blocks, image, _ = E.read_book(str(path))
            self.assertEqual(image, PIXEL)
            self.assertEqual(blocks, [{'id': 's02.b0001', 'kind': 'p', 'text': 'A'}])

    def test_foreign_content(self):
        body = ('<p>A</p><svg xmlns="http://www.w3.org/2000/svg">'
                '<title>Diagram</title><desc>Description</desc><image href="pic.png"/>'
                '<foreignObject><main xmlns="http://www.w3.org/1999/xhtml">'
                '<p><em>Inner</em></p></main></foreignObject>'
                '</svg><math xmlns="http://www.w3.org/1998/Math/MathML"><mi>x</mi></math><p>B</p>')
        for ext in ('epub', 'html'):
            with self.subTest(ext=ext):
                blocks = self.read_synthetic(ext, body, picture=True)
                self.assertEqual([(b['kind'], b['text']) for b in blocks], [
                    ('p', 'A'), ('image', 'pic.png'), ('p', '<i>Inner</i>'), ('p', 'B')])

    def test_structural_and_transparent_containers(self):
        payload = ('<p id="target"><em>A<strong>B</strong></em>'
                   '<a href="https://example.org/q?k=v">C</a></p>')
        for tag in ('div', 'ins'):
            body = ('<p>Start</p>' + f'<{tag}>' * 20 + payload
                    + f'</{tag}>' * 20 + '<p><a href="#target">Back</a></p>')
            for ext in ('epub', 'html'):
                with self.subTest(tag=tag, ext=ext):
                    blocks = self.read_synthetic(ext, body)
                    self.assertEqual(blocks, [
                        {'id': 's01.b0001', 'kind': 'p', 'text': 'Start'},
                        {'id': 's01.b0002', 'kind': 'p',
                         'text': '<i>A<b>B</b></i><a1>C</a1>',
                         'links': ['https://example.org/q?k=v'], 'anchors': ['target']},
                        {'id': 's01.b0003', 'kind': 'p', 'text': '<a1>Back</a1>',
                         'links': ['#s01.b0002']}])

    def test_split_runs_and_dom(self):
        body = ('<ins id="outer">' + '<ins>' * 19
                + 'A<em>B</em><p id="middle">C</p>D<a href="#middle">E</a>'
                + '</ins>' * 20)
        root = ET.fromstring(xhtml(body))
        before = [(n.tag, dict(n.attrib), n.text, n.tail) for n in root.iter()]
        for _ in range(2):
            got, anchors = E._doc_blocks(root, None, lambda href: href,
                                        {'watermarks': 0, 'junk_pages': 0})
            self.assertEqual([b[1] for b in got], ['A<i>B</i>', 'C', 'D<a1>E</a1>'])
            self.assertEqual(anchors, {'outer': 0, 'middle': 1})
            self.assertEqual([(n.tag, dict(n.attrib), n.text, n.tail) for n in root.iter()], before)
        for ext in ('epub', 'html'):
            with self.subTest(ext=ext):
                blocks = self.read_synthetic(ext, body)
                self.assertEqual([b['id'] for b in blocks],
                                 ['s01.b0001', 's01.b0002', 's01.b0003'])
                self.assertEqual(blocks[-1]['links'], ['#s01.b0002'])

    def test_block_inside_paragraph(self):
        got, _ = doc('<p>A<blockquote>B</blockquote>C</p>')
        self.assertEqual([(b[0], b[1]) for b in got], [('p', 'ABC')])

    def test_atomic_blocks(self):
        body = ('<p>A<a href="#n" epub:type="noteref">1</a></p>'
                '<aside id="n" epub:type="footnote"><ins>N</ins></aside>'
                '<pre>  A<code>B</code>C\n D</pre>'
                '<table><tr><td><ins>T</ins></td></tr></table>')
        for ext in ('epub', 'html'):
            with self.subTest(ext=ext):
                blocks = self.read_synthetic(ext, body)
                self.assertEqual([(b['kind'], b['text']) for b in blocks], [
                    ('p', 'A<a1>1</a1>'), ('note', 'N'), ('code', '  ABC\n D'), ('table', 'T')])
                self.assertEqual(blocks[0]['links'], ['#n'])
                self.assertEqual(blocks[1]['note_id'], 'n')


if __name__ == '__main__':
    unittest.main()
