import importlib.util,io,json,re,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('admin_security_server',ROOT/'server/app.py');app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
class Fake:
 def __init__(self,path,authorization=''):
  self.path=path;self.headers={'Authorization':authorization,'Content-Length':'2'};self.client_address=('192.0.2.90',1000);self.rfile=io.BytesIO(b'{}');self.responses=[]
 def send_json(self,status,data):self.responses.append((status,data))
 def read_json_body(self):raise AssertionError('Unauthenticated request read body')
 def read_archive_body(self):raise AssertionError('Unauthenticated request read archive')
class AdminSecurityTests(unittest.TestCase):
 def test_missing_or_wrong_key_cannot_read_private_endpoints(self):
  with patch.object(app,'ADMIN_TOKEN','T'*64),patch.object(app,'rate_limited',return_value=False),patch.object(app,'list_recent_orders',side_effect=AssertionError('No private read')),patch.object(app,'read_deal_archive',side_effect=AssertionError('No private read')):
   for path in ['/api/admin/orders','/api/admin/deals/pittar']:
    for authorization in ['', 'Bearer incorrect']:
     h=Fake(path,authorization);app.Handler.do_GET(h);self.assertEqual(h.responses[0][0],401)
 def test_unauthenticated_mutations_never_reach_providers_or_database(self):
  with patch.object(app,'ADMIN_TOKEN','T'*64),patch.object(app,'rate_limited',return_value=False),patch.object(app,'create_cdek_shipment',side_effect=AssertionError('Provider forbidden')),patch.object(app,'create_settlement_receipt',side_effect=AssertionError('Provider forbidden')),patch.object(app,'write_deal_archive',side_effect=AssertionError('DB forbidden')):
   for path in ['/api/admin/deals/pittar/import','/api/admin/orders/HNX-TEST/cdek','/api/admin/orders/HNX-TEST/fulfill']:
    h=Fake(path);app.Handler.do_POST(h);self.assertEqual(h.responses[0][0],401)
 def test_auth_requires_long_configured_key_and_exact_header(self):
  with patch.object(app,'ADMIN_TOKEN','short'):self.assertFalse(app.admin_authorized(Fake('/', 'Bearer short')))
  with patch.object(app,'ADMIN_TOKEN','T'*64):
   self.assertTrue(app.admin_authorized(Fake('/','Bearer '+'T'*64)));self.assertFalse(app.admin_authorized(Fake('/','bearer '+'T'*64)));self.assertFalse(app.admin_authorized(Fake('/','Bearer '+'T'*63)))
 def test_bruteforce_limiter_is_tested_offline(self):
  ip='192.0.2.254';app._requests.pop(ip,None);self.addCleanup(lambda:app._requests.pop(ip,None))
  with patch.object(app.time,'time',return_value=1000):
   self.assertTrue(all(not app.rate_limited(ip) for _ in range(30)));self.assertTrue(app.rate_limited(ip))
  with patch.object(app.time,'time',return_value=1061):self.assertFalse(app.rate_limited(ip))
 def test_admin_has_no_tracker_or_embedded_bearer_secret(self):
  for p in (ROOT/'admin').rglob('*'):
   if p.suffix not in {'.js','.html','.json'}:continue
   s=p.read_text(encoding='utf-8-sig');self.assertNotRegex(s,r'Bearer\s+[A-Za-z0-9_-]{32,}');self.assertNotIn('mc.yandex.ru',s);self.assertNotIn('googletagmanager.com',s);self.assertNotIn('data-helionyx-consent',s)
 def test_public_admin_snapshot_has_no_stock_fabrication(self):
  d=json.loads((ROOT/'admin/catalog-snapshot.json').read_text(encoding='utf8'));self.assertEqual(len(d['products']),19)
  for p in d['products']:self.assertIsNone(p['stock_quantity']);self.assertIsNone(p['stock_verified_on'])
if __name__=='__main__':unittest.main()
