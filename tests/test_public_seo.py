"""Check crawlable product metadata and links without making network requests."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('public_seo', Path(__file__).resolve().parents[1] / 'tools/audit-public-seo.py')
audit_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit_module)


class PublicSeoTests(unittest.TestCase):
    def test_public_metadata_and_assets(self):
        report = audit_module.audit()
        self.assertEqual(report['products'], 19)
        self.assertEqual(report['duplicate_titles'], [])
        # Legal-page metadata and payment-result copy await separate approval.
        known = {('privacy/index.html', 'canonical_missing'),
                 ('payment-result/index.html', 'description_missing')}
        unexpected = [i for i in report['issues'] if (i[0].replace('\\', '/'), i[1]) not in known]
        self.assertEqual(unexpected, [])
