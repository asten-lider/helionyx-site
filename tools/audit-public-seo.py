"""Read-only audit of public HTML, sitemap and local assets (stdlib only)."""
import json
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, unquote, urljoin
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = 'https://helionyx.pro'


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def audit():
    issues = []
    pages = sorted(p for p in ROOT.rglob('index.html')
                   if p.relative_to(ROOT).parts[0] not in {'admin', 'ozon-analytics', '.git'})
    sitemap = {n.text for n in ET.parse(ROOT / 'sitemap.xml').iter()
               if n.tag.endswith('}loc')}
    titles = Counter()
    products = 0
    for path in pages:
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding='utf-8')
        page = Page(text)
        import re
        title = re.findall(r'<title>(.*?)</title>', text, re.S | re.I)
        titles.update(title)
        expected = ORIGIN + '/' + (rel.parent.as_posix() + '/' if rel.parent != Path('.') else '')
        canon = [a.get('href') for t, a in page.tags if t == 'link' and a.get('rel') == 'canonical']
        if canon and canon != [expected]:
            issues.append([str(rel), 'canonical', canon])
        if len(title) != 1 or not title[0].strip():
            issues.append([str(rel), 'title', title])
        if sum(t == 'h1' for t, a in page.tags) != 1:
            issues.append([str(rel), 'h1_count'])
        if not any(t == 'meta' and a.get('name') == 'description' and a.get('content') for t, a in page.tags):
            issues.append([str(rel), 'description_missing'])
        noindex = any(t == 'meta' and a.get('name') == 'robots' and 'noindex' in a.get('content', '') for t, a in page.tags)
        if not canon and not noindex:
            issues.append([str(rel), 'canonical_missing'])
        if not noindex and expected not in sitemap:
            issues.append([str(rel), 'not_in_sitemap'])
        if noindex and expected in sitemap:
            issues.append([str(rel), 'noindex_in_sitemap'])
        base = next((urljoin(expected, a.get('href', '')) for t, a in page.tags if t == 'base'), expected)
        for tag, attrs in page.tags:
            if tag == 'img' and 'alt' not in attrs:
                issues.append([str(rel), 'image_alt_missing', attrs.get('src')])
            for key in ('href', 'src'):
                url = attrs.get(key, '')
                parsed = urlsplit(urljoin(base, url))
                if not url or url.startswith('#') or parsed.scheme not in ('', 'http', 'https'):
                    continue
                if parsed.netloc and parsed.netloc != 'helionyx.pro':
                    continue
                target = ROOT / unquote(parsed.path.lstrip('/')) if parsed.path.startswith('/') or parsed.netloc else path.parent / unquote(parsed.path)
                if parsed.path.startswith('/api/'):
                    continue
                if target.is_dir():
                    target /= 'index.html'
                if not target.exists():
                    issues.append([str(rel), 'missing_local_target', url])
        schemas = []
        for block in re.findall(r'<script[^>]*type=[\"\']application/ld\+json[\"\'][^>]*>(.*?)</script>', text, re.S | re.I):
            try:
                schemas.append(json.loads(block))
            except ValueError:
                issues.append([str(rel), 'invalid_jsonld'])
        if rel.parts[0] == 'products':
            products += 1
            for required in ('Product', 'BreadcrumbList'):
                if not any(s.get('@type') == required for s in schemas if isinstance(s, dict)):
                    issues.append([str(rel), 'schema_missing', required])
    return {'pages': len(pages), 'products': products, 'duplicate_titles': [t for t, n in titles.items() if n > 1], 'issues': issues}


if __name__ == '__main__':
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
