"""Read-only readiness evidence from public catalog data; never confirms physical stock."""
import csv
import datetime as dt
import importlib.util
import json
from pathlib import Path
import re
ROOT=Path(__file__).resolve().parents[1]

def load(name):
 spec=importlib.util.spec_from_file_location(name.replace('-','_'),ROOT/'tools'/name)
 m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def audit():
 openai=load('build-openai-feed.py'); rows=[]
 for path in sorted((ROOT/'products').glob('*/index.html')):
  text=path.read_text(encoding='utf-8');p=openai.extract_jsonld(text);offer=p.get('offers') or {};slug=path.parent.name
  rows.append({'slug':slug,'sku':p['sku'],'name':p['name'],'url':p['url'],'price_rub':offer.get('price'),'catalog_availability':offer.get('availability','price_and_supply_to_confirm'),
   'physical_stock_verified_today':False,'image_count':len(p.get('image',[])),
   'has_price_label':bool(re.search(r'class="product-price',text)),
   'has_warranty_in_html':'12 месяцев' in text,
   'has_delivery_information':'достав' in text.lower() or 'постав' in text.lower(),
   'has_consultation_link':'https://wa.me/' in text,
   'has_product_compatibility_link':f'/compatibility/#{slug}' in text,
   'has_purchase_summary':'purchase-confidence' in text,
   'has_mobile_action':'data-mobile-purchase' in text,
   'has_product_document':bool(re.search(r'/un38-3/[a-z0-9-]+\.pdf',text))})
 inventory=[]
 by_sku={p['sku']:p for p in rows}
 for path in sorted((ROOT/'data').glob('yandex-*.csv')):
  with path.open(encoding='utf-8-sig',newline='') as f:records=list(csv.DictReader(f))
  mismatches=[r['sku'] for r in records if r['sku'] not in by_sku or int(r['price_rub'])!=by_sku[r['sku']]['price_rub'] or (r['stock']=='in_stock')!=(by_sku[r['sku']]['catalog_availability']=='https://schema.org/InStock')]
  inventory.append({'file':str(path.relative_to(ROOT)),'rows':len(records),'mismatched_skus':mismatches,'current_owner_verification':False,'status':'historical_snapshot_not_ready_to_publish'})
 drafts=[openai.record(p) for p in sorted((ROOT/'products').glob('*/index.html'))];drafts=[r for r in drafts if r]
 return {'checked_on':dt.date.today().isoformat(),'products':rows,'inventory_files':inventory,
  'openai_draft':{'rows':len(drafts),'without_price_excluded':len(rows)-len(drafts),'missing_current_required_geo_fields':sorted({f for row in drafts for f in ['target_countries','store_country'] if f not in row}),'ru_integration_approved':False,'ready_to_submit':False},
  'other_implemented_product_formats':['Product/Offer JSON-LD on product pages'],'physical_inventory_note':'Catalog status is not an independent current stock verification.'}

if __name__=='__main__':print(json.dumps(audit(),ensure_ascii=False,indent=2))
