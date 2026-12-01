import importlib.util,json,tempfile,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
SPEC=importlib.util.spec_from_file_location('purchase_model',Path(__file__).parent/'prototypes/purchase_model.py');M=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(M)
class PurchasePrototypeTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(prefix='helionyx-purchase-prototype-');self.addCleanup(self.tmp.cleanup)
  self.model=M.PurchaseModel(Path(self.tmp.name)/'model.sqlite3',{'dyson-v7':'Аккумулятор для Dyson V7 / SV11','samsung-jet60':'Аккумулятор для Samsung Jet 60'})
  self.items=[{'slug':'dyson-v7','price_kopecks':319000,'quantity':2,'email':'private@example.invalid'}]
  self.register()
 def register(self,order='TEST-ORDER',payment='TEST-PAYMENT',consent=True):self.model.register_order(order,payment,self.items,31000,consent,1000)
 def paid(self,**kwargs):return self.model.verified_payment('TEST-ORDER','TEST-PAYMENT',amount=669000,**kwargs)
 def claim(self,**kwargs):return self.model.claim('TEST-ORDER',current_consent=True,now=1001,**kwargs)
 def test_only_actual_paid_snapshot_and_no_pii_or_capability_ids(self):
  self.paid();payload=self.claim();purchase=payload['ecommerce']['purchase'];self.assertEqual(purchase['actionField']['revenue'],6380);self.assertEqual(purchase['products'][0]['price'],3190);self.assertEqual(purchase['products'][0]['quantity'],2)
  raw=json.dumps(payload,ensure_ascii=False)
  for secret in ['TEST-ORDER','TEST-PAYMENT','private@example.invalid','email','shipping']:self.assertNotIn(secret,raw)
  self.assertEqual(self.model.financial_totals()['gross_kopecks'],669000)
 def test_snapshot_does_not_follow_mutated_input_or_catalog_price(self):
  self.items[0]['price_kopecks']=1;self.items[0]['quantity']=999;self.paid();self.assertEqual(self.claim()['ecommerce']['purchase']['products'][0]['quantity'],2)
 def test_pending_canceled_failed_capture_and_unpaid_have_no_purchase(self):
  for status in ['pending','canceled','payment_error','waiting_for_capture']:
   self.assertFalse(self.paid(status=status));self.assertIsNone(self.claim())
  self.assertFalse(self.paid(paid=False));self.assertEqual(self.model.financial_totals()['event_records'],0)
 def test_mismatched_amount_currency_payment_and_test_mode_are_rejected(self):
  for kwargs in [{'amount':1},{'currency':'USD'},{'payment_id':'UNRELATED'},{'test':True}]:
   args={'order_id':'TEST-ORDER','payment_id':'TEST-PAYMENT','amount':669000};args.update(kwargs)
   with self.assertRaises(ValueError):self.model.verified_payment(**args)
  self.assertEqual(self.model.financial_totals()['event_records'],0)
 def test_repeated_and_concurrent_webhooks_keep_one_record(self):
  with ThreadPoolExecutor(max_workers=8) as pool:list(pool.map(lambda _:self.paid(),range(16)))
  self.assertEqual(self.model.financial_totals()['event_records'],1)
 def test_refresh_parallel_tabs_and_devices_claim_only_once(self):
  self.paid()
  with ThreadPoolExecutor(max_workers=8) as pool:results=list(pool.map(lambda _:self.claim(),range(16)))
  self.assertEqual(sum(r is not None for r in results),1);self.assertIsNone(self.claim())
 def test_denied_at_order_never_replays_after_grant(self):
  self.register('DENIED','DENIED-PAY',False);self.model.verified_payment('DENIED','DENIED-PAY',amount=669000)
  self.assertIsNone(self.model.claim('DENIED',current_consent=True,now=1001))
 def test_revoked_expired_and_future_consent_block_permanently(self):
  for key,now,consent in [('REVOKED',1001,False),('EXPIRED',1000+180*86400,True),('FUTURE',999,True)]:
   self.register(key,key+'-PAY');self.model.verified_payment(key,key+'-PAY',amount=669000)
   self.assertIsNone(self.model.claim(key,current_consent=consent,now=now));self.assertIsNone(self.model.claim(key,current_consent=True,now=1002))
 def test_claim_loss_does_not_reset_for_automatic_retry(self):
  self.paid();self.assertIsNotNone(self.claim());self.paid();self.assertIsNone(self.claim())
 def test_refund_before_claim_blocks_and_paid_repeat_never_regresses(self):
  self.paid();self.model.verified_refund('REF1','TEST-ORDER','TEST-PAYMENT',amount=10000);self.assertIsNone(self.claim());self.assertFalse(self.paid())
 def test_refunds_after_claim_are_unique_and_financially_separate(self):
  self.paid();self.claim();self.model.verified_refund('REF1','TEST-ORDER','TEST-PAYMENT',amount=10000)
  self.assertFalse(self.model.verified_refund('REF1','TEST-ORDER','TEST-PAYMENT',amount=10000));self.model.verified_refund('REF2','TEST-ORDER','TEST-PAYMENT',amount=659000)
  totals=self.model.financial_totals();self.assertEqual(totals['net_kopecks'],0);self.assertEqual(totals['event_records'],1);self.assertIsNone(self.claim());self.assertFalse(self.paid())
 def test_refund_mismatch_cumulative_overflow_and_pending_are_rejected(self):
  with self.assertRaises(ValueError):self.model.verified_refund('R','TEST-ORDER','TEST-PAYMENT',amount=1)
  self.paid()
  for amount,currency,pay in [(669001,'RUB','TEST-PAYMENT'),(1,'USD','TEST-PAYMENT'),(1,'RUB','WRONG')]:
   with self.assertRaises(ValueError):self.model.verified_refund('R','TEST-ORDER',pay,amount=amount,currency=currency)
  self.model.verified_refund('R','TEST-ORDER','TEST-PAYMENT',amount=600000)
  with self.assertRaises(ValueError):self.model.verified_refund('R2','TEST-ORDER','TEST-PAYMENT',amount=100000)
  with self.assertRaises(ValueError):self.model.verified_refund('R','TEST-ORDER','TEST-PAYMENT',amount=1)
 def test_refund_claim_race_does_not_double_dispatch(self):
  self.paid()
  with ThreadPoolExecutor(max_workers=2) as pool:
   claim=pool.submit(self.claim);refund=pool.submit(self.model.verified_refund,'R','TEST-ORDER','TEST-PAYMENT',amount=669000);claim.result();refund.result()
  self.assertIsNone(self.claim());self.assertEqual(self.model.financial_totals()['net_kopecks'],0)
 def test_production_paths_and_float_minor_units_are_forbidden(self):
  with self.assertRaises(ValueError):M.PurchaseModel(Path.cwd()/'orders.sqlite3',{})
  for price in [1.5,-1,True]:
   with self.assertRaises(ValueError):self.model.register_order('BAD','BADPAY',[{'slug':'dyson-v7','price_kopecks':price,'quantity':1}],0,True,1000)
if __name__=='__main__':unittest.main()
