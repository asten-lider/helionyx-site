import json,re,unittest
from pathlib import Path
from html.parser import HTMLParser
ROOT=Path(__file__).resolve().parents[1]
class StageThreeTests(unittest.TestCase):
 def test_template_is_not_indexed_or_presented_as_results(self):
  s=(ROOT/'lab/template/index.html').read_text(encoding='utf8')
  self.assertIn('noindex, follow',s);self.assertNotIn('https://helionyx.pro/lab/template/',(ROOT/'sitemap.xml').read_text(encoding='utf8'))
  self.assertIn('Не заполнено',s);self.assertIn('Результатов испытаний нет',s)
 def test_new_pages_have_static_content_and_one_consent_loader(self):
  for route in ['tools','tools/autonomy','tools/energy','tools/solar','lab','articles/skolko-rabotaet-lifepo4-100ah','articles/kak-vybrat-akkumulyator-robota-pylesosa']:
   s=(ROOT/route/'index.html').read_text(encoding='utf8');self.assertIn('https://helionyx.pro/'+route+'/',s)
   self.assertIn('BreadcrumbList',s);self.assertEqual(s.count('data-helionyx-consent'),1);self.assertNotIn('mc.yandex.ru/metrika/tag.js',s)
   self.assertGreater(len(re.sub('<[^>]*>','',s)),1500)
 def test_calculators_do_not_call_order_or_external_apis(self):
  for filename in ['calculators.js','calculator-math.js']:
   s=(ROOT/'assets'/filename).read_text(encoding='utf8');self.assertNotIn('fetch(',s);self.assertNotIn('XMLHttpRequest',s);self.assertNotIn('/api/',s)
 def test_new_articles_match_the_production_enrichment_contract(self):
  for slug in ['skolko-rabotaet-lifepo4-100ah','kak-vybrat-akkumulyator-robota-pylesosa']:
   s=(ROOT/'articles'/slug/'index.html').read_text(encoding='utf8')
   self.assertIn('class="article-copy"',s);self.assertIn('id="article"',s)
   nodes=[json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>',s,re.S)]
   articles=[n for n in nodes if n.get('@type')=='Article'];self.assertEqual(len(articles),1);self.assertGreater(len(articles[0]['articleBody']),1500)
 def test_energy_article_reuses_original_url(self):
  p=ROOT/'articles/volty-ampery-mah-i-wh-prostymi-slovami/index.html';s=p.read_text(encoding='utf8')
  self.assertIn('/tools/energy/',s);self.assertIn('voltu_i_amperu.jpg',s);self.assertIn('74,88',s)
  self.assertFalse((ROOT/'articles/ah-mah-wh').exists())
if __name__=='__main__':unittest.main()
