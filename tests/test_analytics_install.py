import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('installer', ROOT / 'deploy/add-yandex-metrika.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class AnalyticsInstallTests(unittest.TestCase):
    def test_every_public_page_has_one_consent_entry_and_no_ungated_tags(self):
        for page in ROOT.rglob('index.html'):
            if page.relative_to(ROOT).parts[0] in {'admin', 'ozon-analytics', '.git'}:
                continue
            text = page.read_text(encoding='utf-8')
            self.assertEqual(text.count(installer.TAG), 1, str(page))
            for legacy in ('mc.yandex.ru/metrika/tag.js', 'mc.yandex.ru/watch/', 'googletagmanager.com/gtag/js'):
                self.assertNotIn(legacy, text, str(page))

    def test_legacy_migration_preserves_content_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            page = root / 'index.html'
            page.write_text('<html><head><!-- Yandex.Metrika counter --><script>oldInit()</script></head><body><noscript><div><img src="https://mc.yandex.ru/watch/111263691" /></div></noscript><!-- /Yandex.Metrika counter --><main>Keep this content</main></body></html>', encoding='utf-8')
            self.assertEqual(installer.install(root), 1)
            self.assertEqual(installer.install(root), 0)
            text = page.read_text(encoding='utf-8')
            self.assertIn('<main>Keep this content</main>', text)
            self.assertNotIn('oldInit()', text)
            self.assertNotIn('mc.yandex.ru/watch', text)
