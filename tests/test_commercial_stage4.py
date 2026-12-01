import datetime as dt,importlib.util,json,re,tempfile,unittest,csv
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def module(name):
 spec=importlib.util.spec_from_file_location(name.replace('-','_'),ROOT/'tools'/name);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
class CommercialReadinessTests(unittest.TestCase):
 def setUp(self):
  self.yml=module('build-yandex-yml.py');self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.out=Path(self.tmp.name)/'feed.xml';self.csv=Path(self.tmp.name)/'inventory.csv'
  self.rows=[]
  for p in sorted((ROOT/'products').glob('*/index.html')):
   data=self.yml.product_data(p);offer=data.get('offers') or {}
   if offer.get('price'):self.rows.append({'sku':data['sku'],'price_rub':str(offer['price']),'stock':'in_stock'})
  self.write_csv()
 def write_csv(self):
  with self.csv.open('w',newline='',encoding='utf8') as f:
   w=csv.DictWriter(f,fieldnames=['sku','price_rub','stock']);w.writeheader();w.writerows(self.rows)
 def export(self,date='2026-12-01'):self.yml.generate(ROOT,self.out,self.csv,date,as_of=dt.date(2026,12,1))
 def test_verified_matching_inventory_exports_only_priced_items(self):
  self.export();import xml.etree.ElementTree as ET
  offers=ET.parse(self.out).findall('.//offer');self.assertEqual(len(offers),17);self.assertNotIn('BATLFP',self.out.read_text(encoding='utf8'))
 def test_price_mismatch_does_not_overwrite_existing_feed(self):
  self.out.write_text('previous approved feed');self.rows[0]['price_rub']='1';self.write_csv()
  with self.assertRaisesRegex(ValueError,'price differs'):self.export()
  self.assertEqual(self.out.read_text(),'previous approved feed')
 def test_status_mismatch_is_blocked(self):
  self.rows[0]['stock']='out_of_stock';self.write_csv()
  with self.assertRaisesRegex(ValueError,'availability differs'):self.export()
 def test_verification_must_be_recent_and_not_future(self):
  for date in [None,'','2026-10-29','2026-12-02','bad']:
   with self.subTest(date=date),self.assertRaises(ValueError):self.export(date)
  self.assertFalse(self.out.exists())
 def test_missing_duplicate_and_unknown_inventory_are_blocked(self):
  self.rows.append(self.rows[0]);self.write_csv()
  with self.assertRaises(ValueError):self.export()
  self.rows=self.rows[:-1]+[{'sku':'UNKNOWN','price_rub':'100','stock':'in_stock'}];self.write_csv()
  with self.assertRaises(ValueError):self.export()
 def test_all_cards_have_mobile_actions_without_new_checkout_logic(self):
  report=module('audit-commercial-readiness.py').audit();self.assertEqual(len(report['products']),19)
  for p in report['products']:
   self.assertTrue(p['has_mobile_action']);self.assertTrue(p['has_purchase_summary']);self.assertTrue(p['has_price_label']);self.assertTrue(p['has_consultation_link'])
  code=(ROOT/'assets/purchase-help.js').read_text(encoding='utf-8-sig');self.assertNotIn('fetch(',code);self.assertNotIn('localStorage',code);self.assertNotIn('HELIONYX_ANALYTICS',code)
 def test_search_map_never_invents_dyson_v8_or_lfp_stock(self):
  data=json.loads((ROOT/'data/search-query-map-stage4.json').read_text(encoding='utf8'));self.assertEqual(len(data),10)
  v8=next(x for x in data if x['query']=='аккумулятор для Dyson V8');self.assertIsNone(v8['primary_url']);self.assertEqual(v8['status'],'no_confirmed_product')
  for item in data:
   if item['primary_url']:
    path=ROOT/item['primary_url'].removeprefix('https://helionyx.pro/');self.assertTrue(path.is_dir());self.assertIn('canonical', (path/'index.html').read_text(encoding='utf8'))
if __name__=='__main__':unittest.main()
