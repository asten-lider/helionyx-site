import importlib.util,json,re,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class ControlCenterCatalogTests(unittest.TestCase):
 def test_catalog_build_is_idempotent_and_source_prices_match(self):
  p=ROOT/'admin/catalog-snapshot.json';before=p.read_bytes();spec=importlib.util.spec_from_file_location('catalog',ROOT/'tools/build-control-center-catalog.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);data=m.build();self.assertEqual(p.read_bytes(),before)
  self.assertEqual(len(data['products']),19);self.assertEqual(sum(r['in_published_yml'] for r in data['products']),14)
  for row in data['products']:
   s=(ROOT/'products'/row['slug']/'index.html').read_text(encoding='utf8');product=next(json.loads(t) for t in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',s,re.S) if json.loads(t).get('@type')=='Product');self.assertEqual(row['price_rub'],(product.get('offers') or {}).get('price'));self.assertEqual(row['image'],product['image'][0])
 def test_new_control_views_have_no_mutating_api_calls_or_tracking(self):
  s=(ROOT/'admin/control-center.js').read_text(encoding='utf-8-sig')
  for token in ['method:', 'HELIONYX_ANALYTICS','localStorage','sessionStorage','/api/orders/','/api/admin/orders/']:self.assertNotIn(token,s)
  html=(ROOT/'admin/index.html').read_text(encoding='utf8');self.assertIn('noindex, nofollow, noarchive',html);self.assertEqual(html.count('data-control-view='),12)
if __name__=='__main__':unittest.main()
