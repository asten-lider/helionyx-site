"""Check crawlable product metadata and links without making network requests."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('public_seo', Path(__file__).resolve().parents[1] / 'tools/audit-public-seo.py')
audit_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit_module)


class PublicSeoTests(unittest.TestCase):
    def test_project_links_use_the_only_active_origin(self):
        import re
        root = Path(__file__).resolve().parents[1]
        for page in root.rglob('index.html'):
            if page.relative_to(root).parts[0] in {'admin', 'ozon-analytics', '.git'}:
                continue
            text = page.read_text(encoding='utf-8')
            for url in re.findall(r'https?://(?:www\.)?helionyx\.(?:pro|store)[^\s"<>]*', text):
                self.assertTrue(url.startswith('https://helionyx.pro/'), (str(page), url))

    def test_public_metadata_and_assets(self):
        report = audit_module.audit()
        self.assertEqual(report['products'], 19)
        self.assertEqual(report['duplicate_titles'], [])
        self.assertEqual(report['issues'], [])
