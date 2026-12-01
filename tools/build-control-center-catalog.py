"""Build a read-only admin view from PUBLIC catalog + dated public feed evidence."""
from pathlib import Path
import json,re,csv
from urllib.parse import urljoin
ROOT=Path(__file__).resolve().parents[1]

def build():
 feed=json.loads((ROOT/'data/published-yml-stage5.json').read_text(encoding='utf8'))
 known={}
 for name,date in [('yandex-verified-2026-10-28.csv','2026-10-28'),('yandex-17-draft-2026-10-29.csv','2026-10-29')]:
  with (ROOT/'data'/name).open(encoding='utf-8-sig',newline='') as f:
   for row in csv.DictReader(f):known.setdefault(row['sku'],date)
 rows=[]
 for path in sorted((ROOT/'products').glob('*/index.html')):
  text=path.read_text(encoding='utf8');slug=path.parent.name
  product=next(json.loads(x) for x in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',text,re.S) if json.loads(x).get('@type')=='Product')
  offer=product.get('offers') or {};sku=product['sku'];priced=offer.get('price') is not None
  docs=sorted(set(urljoin(product['url'],x) for x in re.findall(r'href="([^"]*documents/un38-3/[^"?#]+\.pdf)"',text)))
  issues=[]
  if slug=='dyson-v11':issues.append('На контроле: нормированная ёмкость V11 и номер 968670-02.')
  if slug=='dyson-v7':issues.append('Номер 968670-02 требует сверки; не выбирать только по номеру.')
  if slug=='samsung-jet60':issues.append('На изображении 6 месяцев, в HTML 12 месяцев гарантии. Нужно подтверждение владельца.')
  if not priced:issues.append('Пробная партия; нет отдельного UN38.3 готовой LiFePO4 сборки в публичном архиве.')
  in_feed=sku in feed['offer_ids']
  rows.append({'slug':slug,'sku':sku,'name':product['name'],'url':product['url'],'image':product['image'][0],
    'price_rub':offer.get('price'),'catalog_status': 'В наличии на сайте' if offer.get('availability')=='https://schema.org/InStock' else 'Подготовка партии; цена уточняется',
    'stock_quantity':None,'stock_verified_on':None,'historical_stock_date':known.get(sku),
    'in_published_yml':in_feed,'yml_reason':'Включён в опубликованный фид' if in_feed else 'Нет подтверждённой цены, подготовка партии' if not priced else 'Есть цена в каталоге, отсутствует в действующем YML; требуется сверка остатков',
    'warranty_months':12 if '12 месяцев' in text else None,'documents':docs,'document_status':'UN38.3 привязан к модели' if docs else 'Документы готовой сборки требуют подтверждения','review_notes':issues})
 result={'source':'Public Product JSON-LD and dated public YML evidence; not a warehouse system','catalog_count':len(rows),'feed':feed,'products':rows}
 assert len(rows)==19 and len({r['sku'] for r in rows})==19
 (ROOT/'admin/catalog-snapshot.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
 return result
if __name__=='__main__':print('Public read-only catalog built:',build()['catalog_count'])
