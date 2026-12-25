#!/usr/bin/env python3
"""Проверка полноты импорта EPUB и фильтр водяных знаков.

    python3 tests/coverage_check.py
"""
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

from booktrans import coverage as C, extract as E       # noqa: E402


def xhtml(body):
    return ('<html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:epub="http://www.idpf.org/2007/ops" lang="en">'
            '<head><title>Test</title></head><body>' + body + '</body></html>')


def epub(path, pages):
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip')
        z.writestr('META-INF/container.xml',
                   '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
                   '<rootfiles><rootfile full-path="book.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>')
        items = ''.join(f'<item id="p{i}" href="p{i}.xhtml" '
                        f'media-type="application/xhtml+xml"/>' for i in range(1, len(pages) + 1))
        spine = ''.join(f'<itemref idref="p{i}"/>' for i in range(1, len(pages) + 1))
        z.writestr('book.opf',
                   '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<dc:identifier id="id">urn:test:coverage</dc:identifier>'
                   '<dc:title>Test</dc:title><dc:language>en</dc:language>'
                   '<meta property="dcterms:modified">2000-01-01T00:00:00Z</meta></metadata>'
                   '<manifest>' + items + '</manifest><spine>' + spine + '</spine></package>')
        for i, page in enumerate(pages, 1):
            data = page if isinstance(page, bytes) else xhtml(page).encode('utf-8')
            z.writestr(f'p{i}.xhtml', data)


class CoverageCheck(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.dir = Path(self._dir.name)
        self.path = self.dir / 'sample.epub'

    def tearDown(self):
        self._dir.cleanup()

    def audit(self, *pages, status='covered'):
        epub(self.path, pages)
        result = C.audit_epub(str(self.path))
        self.assertEqual(result['status'], status, result)
        return result

    def test_covered_and_mixed_content(self):
        r = self.audit('<p>First paragraph.</p><p>Second paragraph.</p>',
                       '<blockquote>A <em>quoted</em> sentence.</blockquote>')
        self.assertEqual(r['documents'], 2)
        self.assertEqual(r['counts']['missing'], 0)
        self.assertGreater(r['counts']['preserved'], 0)
        self.assertEqual(r['issues'], [])

    def test_missing_paragraph_and_watermark_hint(self):
        epub(self.path, ['<p>Keep this.</p><p>Lost without a trace.</p>'
                         '<p>The document was scanned by the operator.</p>'])
        _, blocks, _, _ = E.read_book(str(self.path))
        keep = [b for b in blocks if 'Lost' not in b['text'] and 'scanned' not in b['text']]
        with patch.object(C.extract, 'read_book', return_value=({}, keep, None, {})):
            r = C.audit_epub(str(self.path))
        self.assertEqual(r['status'], 'differences_found')
        self.assertEqual(r['counts']['missing'], len('Lost without a trace.') + len(
            'The document was scanned by the operator.'))
        self.assertEqual([(i['document'], i['reason'], i['confidence'], i['characters'])
                          for i in r['issues']],
                         [(1, 'no_output', 'high', len('Lost without a trace.')),
                          (1, 'possible_watermark', 'low',
                           len('The document was scanned by the operator.'))])

    def test_watermark_filter_keeps_prose(self):
        r = self.audit(
            '<p>First paragraph.</p><p>The document was scanned by the operator.</p>'
            '<p>She downloaded from the site and left.</p>'
            '<p>He bought free books from the stand.</p>',
            '<p>Downloaded from oceanofpdf.com</p><p>After the watermark.</p>'
            '<p>Scanned by CamScanner</p><p>This ebook was distributed for free.</p>',
            '<p>Code page.</p><pre>import zlib</pre>')
        _, blocks, _, _ = E.read_book(str(self.path))
        texts = [b['text'] for b in blocks]
        self.assertIn('The document was scanned by the operator.', texts)
        self.assertIn('She downloaded from the site and left.', texts)
        self.assertIn('He bought free books from the stand.', texts)
        self.assertIn('After the watermark.', texts)
        self.assertIn('import zlib', texts)
        self.assertNotIn('Downloaded from oceanofpdf.com', texts)
        self.assertNotIn('Scanned by CamScanner', texts)
        self.assertNotIn('This ebook was distributed for free.', texts)
        self.assertGreater(r['counts']['excluded'], 0)
        self.assertEqual(r['counts']['missing'], 0)

    def test_notes_tables_and_junk(self):
        r = self.audit(
            '<p>Main <a href="#n" epub:type="noteref">1</a> text.</p>'
            '<aside id="n" epub:type="footnote"><p>Note text '
            '<a epub:type="backlink">return</a></p></aside>'
            '<table><tr><td>Alpha</td><td>Beta</td></tr></table>',
            '<p>Contents</p>')
        self.assertEqual(r['status'], 'covered')
        self.assertEqual(r['issues'], [])

    def test_unreadable_and_unsupported(self):
        r = self.audit('<p>Good text.</p>', b'<broken>', status='incomplete')
        self.assertEqual(r['documents'], 2)
        self.assertEqual([(i['type'], i['reason'], i['document']) for i in r['issues']],
                         [('unsupported', 'unreadable_document', 2)])
        bad = self.dir / 'bad.epub'
        bad.write_bytes(b'not a zip')
        self.assertEqual(C.audit_epub(str(bad))['status'], 'incomplete')
        self.assertEqual(C.audit_epub(str(self.dir / 'no.txt'))['status'], 'incomplete')

    def test_cli_json_and_no_text_leak(self):
        epub(self.path, ['<p>PrivateToken paragraph.</p>',
                         '<p>Second page with PrivateToken.</p>'])
        run = subprocess.run([sys.executable, '-m', 'booktrans.coverage', str(self.path), '--json'],
                             cwd=self.dir, capture_output=True, text=True,
                             env=dict(os.environ, PYTHONPATH=str(Path(E.__file__).parents[1])))
        self.assertEqual(run.stderr, '')
        self.assertEqual(run.returncode, 0)
        result = __import__('json').loads(run.stdout)
        self.assertEqual((result['schema_version'], result['status']), (1, 'covered'))
        self.assertEqual(result['documents'], 2)
        for secret in ('PrivateToken', 'sample.epub', str(self.dir)):
            self.assertNotIn(secret, run.stdout)
        epub(self.path, ['<p>Good.</p>', b'<broken>'])
        run = subprocess.run([sys.executable, '-m', 'booktrans.coverage', str(self.path)],
                             cwd=self.dir, capture_output=True, text=True,
                             env=dict(os.environ, PYTHONPATH=str(Path(E.__file__).parents[1])))
        self.assertEqual(run.returncode, 1)
        self.assertIn('Проверка неполна', run.stdout)


if __name__ == '__main__':
    unittest.main()
