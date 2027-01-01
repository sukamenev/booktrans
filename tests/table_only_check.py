#!/usr/bin/env python3
"""Самостоятельная таблица при чтении HTML и EPUB и в готовой книге."""
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

from coverage_check import epub, xhtml
from booktrans import build, extract, pipeline

ONE = '<table><tr><td>A</td></tr></table>'
GRID = ('<table><tr><td colspan="2">Alpha</td></tr>'
        '<tr><td><i>Beta</i></td><td>Gamma</td></tr></table>')
BEFORE, AFTER = '<p>Before.</p>', '<p>After.</p>'


class TableOnlyCheck(unittest.TestCase):
    def read(self, ext, *pages):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        path = self.work / ('sample.' + ext)
        if ext == 'epub':
            epub(path, pages)
        else:
            path.write_text(xhtml(pages[0]), encoding='utf-8')
        return extract.read_book(str(path))

    def test_single_cell(self):
        for ext in ('html', 'epub'):
            with self.subTest(ext=ext):
                _, blocks, _, _ = self.read(ext, ONE)
                self.assertEqual(blocks, [dict(id='s01.b0001', kind='table', text='A')])

    def test_chapter(self):
        _, blocks, _, _ = self.read('epub', BEFORE, ONE, AFTER)
        self.assertEqual(blocks, [
            dict(id='s01.b0001', kind='p', text='Before.'),
            dict(id='s02.b0001', kind='table', text='A'),
            dict(id='s03.b0001', kind='p', text='After.'),
        ])

    def test_empty(self):
        for ext in ('html', 'epub'):
            for body in ('', ONE.replace('A', ' ')):
                with self.subTest(ext=ext, body=body), self.assertRaisesRegex(extract.BadBook, 'нет текста'):
                    self.read(ext, body)

    def test_grid(self):
        for ext, pages, bid in [
            ('html', [GRID], 's01.b0001'),
            ('epub', [GRID], 's01.b0001'),
            ('epub', [BEFORE, GRID, AFTER], 's02.b0001'),
            ('html', [BEFORE + GRID + AFTER], 's01.b0002'),
            ('epub', [BEFORE + GRID + AFTER], 's01.b0002'),
        ]:
            with self.subTest(ext=ext, bid=bid):
                meta, blocks, cover, images = self.read(ext, *pages)
                table = dict(id=bid, kind='table', text='Alpha\n<i>Beta</i> | Gamma',
                             spans=[[[2, 1]], [[1, 1], [1, 1]]])
                with self.subTest(stage='read'):
                    if bid == 's01.b0002':
                        self.assertEqual(blocks, [
                            dict(id='s01.b0001', kind='p', text='Before.'),
                            table,
                            dict(id='s01.b0003', kind='p', text='After.'),
                        ])
                    else:
                        self.assertEqual([b for b in blocks if b['kind'] == 'table'], [table])

                # Тождественный перевод без обращения к модели.
                meta['target_lang'] = 'ru'
                tr = Path(pipeline.lpath(str(self.work), 'tr', 'ru'))
                tr.mkdir(parents=True, exist_ok=True)
                data = {'tr': {b['id']: b['text'] for b in blocks}}
                (tr / '0001.json').write_text(json.dumps(data), encoding='utf-8')
                for fmt in ('html', 'epub'):
                    with self.subTest(output=fmt):
                        dest = self.work / ('out.' + fmt)
                        build.build_book(str(self.work), meta, blocks, cover, str(dest),
                                         lambda *a, **kw: None, images=images)
                        if fmt == 'epub':
                            with zipfile.ZipFile(dest) as z:
                                text = ''.join(z.read(n).decode() for n in z.namelist()
                                               if n.endswith('.xhtml'))
                        else:
                            text = dest.read_text(encoding='utf-8')
                        self.assertEqual(re.findall(r'<table\b.*?</table>', text, re.S), [GRID])


if __name__ == '__main__':
    unittest.main()
