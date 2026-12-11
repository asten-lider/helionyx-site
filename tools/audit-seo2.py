"""Read-only SEO contracts; exits nonzero on actionable source regressions."""
import ast
from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit, unquote
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = 'https://helionyx.pro'
VERIFY = 'google7d1972b2817bf201.html'

class Page(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True); self.tags = []; self.feed(text)
    def handle_starttag(self, tag, attrs): self.tags.append((tag, dict(attrs)))

def jsonld(text):
    return [json.loads(x) for x in re.findall(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', text, re.S|re.I)]

def checkout_prices(root):
    tree = ast.parse((root / 'server/app.py').read_text(encoding='utf8'))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'PRODUCTS' for t in node.targets):
            return {k:v[1] for k,v in ast.literal_eval(node.value).items()}
    raise ValueError('checkout catalog not found')

def audit(root=ROOT):
    issues = []; warnings = []; pages = {}; descriptions = []; titles = []; image_count = 0; missing_dimensions = 0; anchors = 0
    def fail(path, reason): issues.append([str(path), reason])
    for path in sorted(root.rglob('index.html')):
        rel = path.relative_to(root)
        if rel.parts[0] in {'.git','admin','ozon-analytics','tests'}: continue
        text = path.read_text(encoding='utf8'); parsed = Page(text)
        url = ORIGIN + '/' + (rel.parent.as_posix()+'/' if path.parent != root else '')
        pages[url] = (rel, text, parsed)
        if '\ufffd' in text: fail(rel, 'unicode_replacement_character')
        if not re.search(r'<html\b[^>]*lang=["\']ru["\']', text, re.I): fail(rel, 'html_lang_ru_missing')
        ids = [a['id'] for _,a in parsed.tags if a.get('id')]
        if any(n>1 for n in Counter(ids).values()): fail(rel, 'duplicate_html_id')
        meta = [a.get('content','') for t,a in parsed.tags if t=='meta' and a.get('name')=='description']
        if rel.parts[0]=='products': descriptions.extend(meta)
        titles.extend(re.findall(r'<title>(.*?)</title>', text, re.S))
        try: jsonld(text)
        except ValueError: fail(rel, 'invalid_jsonld')
        for t,a in parsed.tags:
            if t=='img':
                image_count += 1
                missing_dimensions += not (a.get('width') and a.get('height'))
    for url,(rel,text,parsed) in pages.items():
        base = next((urljoin(url,a['href']) for t,a in parsed.tags if t=='base' and a.get('href')),url)
        for t,a in parsed.tags:
            if t!='a' or not a.get('href'): continue
            target = urlsplit(urljoin(base,a['href']))
            if target.netloc!='helionyx.pro': continue
            anchors += 1
            key = target.scheme+'://'+target.netloc+target.path
            path = root / unquote(target.path).lstrip('/')
            if target.path.endswith('/'): path /= 'index.html'
            if not path.is_file(): fail(rel,'missing_link: '+a['href'])
            elif target.fragment and path.suffix=='.html':
                ids = {x.get('id') for _,x in Page(path.read_text(encoding='utf8')).tags}
                ids |= {x.get('name') for t,x in Page(path.read_text(encoding='utf8')).tags if t=='a'}
                if unquote(target.fragment) not in ids: fail(rel,'missing_anchor: '+a['href'])
    if len(titles)!=len(set(titles)): fail('pages','duplicate_title')
    if len(descriptions)!=len(set(descriptions)): fail('products','duplicate_description')
    expected = 'google-site-verification: '+VERIFY
    if not (root/VERIFY).is_file() or (root/VERIFY).read_text(encoding='utf8').strip()!=expected: fail(VERIFY,'verification_content')
    if len(list(root.rglob(VERIFY)))!=1: fail(VERIFY,'verification_duplicate')
    home = jsonld((root/'index.html').read_text(encoding='utf8'))
    for kind,identity in [('Organization','organization'),('WebSite','website')]:
        nodes = [d for d in home if isinstance(d,dict) and d.get('@type')==kind]
        if len(nodes)!=1 or nodes[0].get('name')!='HELIONYX' or nodes[0].get('@id')!=ORIGIN+'/#'+identity: fail('index.html','brand_identity_'+kind)
    catalog = (root/'catalog/index.html').read_text(encoding='utf8')
    frontend = (root/'assets/products.js').read_text(encoding='utf8')
    frontend, _ = json.JSONDecoder().raw_decode(frontend[frontend.index('['):])
    front_prices = {row['slug']:row['price'] for row in frontend}
    prices = checkout_prices(root); offers = 0
    for url,(rel,text,parsed) in pages.items():
        if rel.parts[0]!='products': continue
        slug = rel.parent.name; product = next((d for d in jsonld(text) if d.get('@type')=='Product'),None)
        if not product: fail(rel,'product_schema_missing'); continue
        if 'HELIONYX' not in re.search(r'<h1[^>]*>(.*?)</h1>',text,re.S)[1]: fail(rel,'brand_missing_h1')
        if not any(t=='a' and urlsplit(urljoin(ORIGIN+'/catalog/',a.get('href',''))).path=='/products/'+slug+'/' for t,a in Page(catalog).tags): fail(rel,'not_linked_from_catalog')
        offer = product.get('offers')
        if slug in prices:
            offers += 1
            if not offer or offer.get('priceCurrency')!='RUB' or float(offer.get('price',-1))!=prices[slug] or front_prices.get(slug)!=prices[slug]: fail(rel,'price_parity')
            if offer and offer.get('url')!=url: fail(rel,'offer_url')
        elif offer: fail(rel,'offer_without_checkout_price')
    sitemap = ET.parse(root/'sitemap.xml')
    locations = [x.text for x in sitemap.iter() if x.tag.endswith('}loc')]
    if len(locations)!=len(set(locations)): fail('sitemap.xml','duplicate_url')
    if any(not x.startswith(ORIGIN+'/') for x in locations): fail('sitemap.xml','wrong_origin')
    if ORIGIN+'/404.html' in locations or ORIGIN+'/'+VERIFY in locations: fail('sitemap.xml','utility_page_in_sitemap')
    warnings.append({'images_without_intrinsic_dimensions':missing_dimensions,'images_total':image_count})
    return {'pages':len(pages),'priced_products_compared':offers,'internal_links':anchors,'issues':issues,'warnings':warnings}

if __name__=='__main__':
    result = audit(); print(json.dumps(result,ensure_ascii=False,indent=2)); raise SystemExit(bool(result['issues']))
