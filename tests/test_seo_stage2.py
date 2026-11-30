"""Verify navigation coverage and prevent accidental fitment-page proliferation."""
import importlib.util
from html.parser import HTMLParser
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('compatibility_builder', ROOT / 'tools/build-compatibility-page.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class Tags(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class StageTwoSeoTests(unittest.TestCase):
    def test_all_products_are_reachable_from_the_html_lookup(self):
        text = (ROOT / 'compatibility/index.html').read_text(encoding='utf-8')
        tags = Tags(text).tags
        anchors = {a.get('id') for _, a in tags if a.get('id')}
        for page in (ROOT / 'products').glob('*/index.html'):
            slug = page.parent.name
            self.assertIn(slug, anchors)
            self.assertIn('href="/products/' + slug + '/"', text)
            self.assertIn('/compatibility/#' + slug, page.read_text(encoding='utf-8'))

    def test_existing_model_codes_are_in_html_and_conflicts_are_explicit(self):
        import html
        text = html.unescape((ROOT / 'compatibility/index.html').read_text(encoding='utf-8'))
        for row in builder.records():
            for field in ['compatible_devices', 'compatible_codes', 'compatible_part_no']:
                for value in row[field]:
                    self.assertIn(value, text)
        self.assertEqual(builder.catalog_audit()['voltage_conflicts'], {'968670-02': ['dyson-v7', 'dyson-v11']})
        self.assertIn('разным напряжением', text)

    def test_model_selectors_have_their_own_intent(self):
        for guide, product in [('dyson-v7', 'dyson-v7'), ('xiaomi-vacuum-mop-1c', 'xiaomi-1c-5200'), ('dreame-l10s-ultra', 'dreame-5200')]:
            selector = (ROOT / 'akkumulyatory' / guide / 'index.html').read_text(encoding='utf-8')
            detail = (ROOT / 'products' / product / 'index.html').read_text(encoding='utf-8')
            self.assertNotEqual(re.search(r'<title>(.*?)</title>', selector)[1], re.search(r'<title>(.*?)</title>', detail)[1])
            self.assertIn('Порядок подбора перед заказом', selector)
            self.assertIn('BreadcrumbList', selector)

    def test_builder_is_idempotent(self):
        path = ROOT / 'compatibility/index.html'
        original = path.read_bytes()
        builder.build()
        self.assertEqual(path.read_bytes(), original)

    def test_no_url_per_original_part_number(self):
        self.assertEqual(len(list((ROOT / 'akkumulyatory').glob('*/index.html'))), 3)
        self.assertFalse((ROOT / 'part-numbers').exists())
