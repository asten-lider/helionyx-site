"""Exercise the audit on broken fixtures, without executing the working backend."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('seo2', ROOT/'tools/audit-seo2.py')
seo = importlib.util.module_from_spec(spec); spec.loader.exec_module(seo)

def page(title, body='', nodes=()):
    return '<!doctype html><html lang="ru"><head><title>'+title+'</title><meta name="description" content="'+title+'">'+''.join('<script type="application/ld+json">'+json.dumps(n)+'</script>' for n in nodes)+'</head><body><h1>HELIONYX '+title+'</h1>'+body+'</body></html>'

class SeoTwoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.root = Path(self.temp.name)
        self.put('index.html',page('Store',nodes=[{'@type':'Organization','@id':seo.ORIGIN+'/#organization','name':'HELIONYX'},{'@type':'WebSite','@id':seo.ORIGIN+'/#website','name':'HELIONYX'}]))
        self.put('catalog/index.html',page('Catalog','<a href="/products/test/">Battery</a>'))
        self.product = {'@type':'Product','offers':{'price':100,'priceCurrency':'RUB','url':seo.ORIGIN+'/products/test/'}}
        self.put('products/test/index.html',page('Battery',nodes=[self.product]))
        self.put('assets/products.js','window.HELIONYX_PRODUCTS = '+json.dumps([{'slug':'test','price':100}])+';')
        self.put('server/app.py',"raise RuntimeError('Must never execute')\nPRODUCTS = {'test': ('Fixture', 100)}\n")
        self.put(seo.VERIFY,'google-site-verification: '+seo.VERIFY)
        self.put('sitemap.xml','<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>'+seo.ORIGIN+'/</loc></url></urlset>')
    def put(self,path,text):
        p=self.root/path; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(text,encoding='utf8')
    def reasons(self): return [r for _,r in seo.audit(self.root)['issues']]
    def test_valid_fixture_and_no_backend_execution(self): self.assertEqual(self.reasons(),[])
    def test_server_product_and_frontend_price_mismatch(self):
        self.put('assets/products.js','window.HELIONYX_PRODUCTS = [{"slug":"test","price":101}];')
        self.assertIn('price_parity',self.reasons())
    def test_offer_price_mismatch(self):
        self.product['offers']['price']=99;self.put('products/test/index.html',page('Battery',nodes=[self.product]))
        self.assertIn('price_parity',self.reasons())
    def test_base_and_fragment_links(self):
        self.put('other/index.html',page('Guide','<a href="catalog/#missing">Link</a>').replace('</head>','<base href="/"></head>'))
        self.assertTrue(any(x.startswith('missing_anchor:') for x in self.reasons()))
    def test_invalid_unicode_duplicate_ids_and_jsonld(self):
        self.put('other/index.html',page('Bad','<p id="same">\ufffd</p><p id="same"></p><script type="application/ld+json">broken</script>'))
        self.assertTrue({'unicode_replacement_character','duplicate_html_id','invalid_jsonld'} <= set(self.reasons()))
    def test_verification_file_is_exact_and_unique(self):
        self.put(seo.VERIFY,'wrong');self.assertIn('verification_content',self.reasons())
        self.put('nested/'+seo.VERIFY,'copy');self.assertIn('verification_duplicate',self.reasons())
    def test_real_source_contract(self): self.assertEqual(seo.audit()['issues'],[])

if __name__=='__main__': unittest.main()
