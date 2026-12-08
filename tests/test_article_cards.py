"""Listing contract: future cards must supply the same complete, accessible structure."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote
import unittest

ROOT = Path(__file__).resolve().parents[1]

class Node:
    def __init__(self, tag='', attrs=()):
        self.tag, self.attrs, self.children, self.text = tag, dict(attrs), [], ''
    def find(self, tag=None, cls=None):
        return [n for c in self.children for n in [c, *c.find()]
                if (tag is None or n.tag == tag) and (cls is None or cls in n.attrs.get('class', '').split())]
    def content(self):
        return self.text + ''.join(c.content() for c in self.children)

class Tree(HTMLParser):
    def __init__(self, html):
        super().__init__(); self.root = Node(); self.stack = [self.root]; self.feed(html)
    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs); self.stack[-1].children.append(n)
        if tag not in {'img','meta','link','br','hr','input','source','wbr'}: self.stack.append(n)
    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]; break
    def handle_data(self, data): self.stack[-1].text += data

def errors(html):
    cards = Tree(html).root.find('article', 'article-card'); failures = []
    if not cards: return ['no cards']
    destinations = []
    for i, card in enumerate(cards):
        def require(condition, message):
            if not condition: failures.append(f'{i}: {message}')
        media = card.find('a', 'article-card__media'); body = card.find('div', 'article-card__body')
        require(len(media) == 1, 'one cover link required')
        require(len(body) == 1, 'one padded body required')
        if len(body) != 1 or len(media) != 1: continue
        title = body[0].find('h2'); category = body[0].find(cls='eyebrow'); desc = body[0].find('p'); button = body[0].find('a', 'button')
        require(len(title) == 1 and bool(title[0].content().strip()), 'title required')
        require(len(category) == 1 and bool(category[0].content().strip()), 'category required')
        require(len(desc) == 1 and bool(desc[0].content().strip()), 'description required')
        require(len(button) == 1 and button[0].content().strip() == 'Читать статью', 'read button required')
        links = title[0].find('a') if len(title) == 1 else []
        if len(links) != 1: failures.append(f'{i}: linked title required'); continue
        href = urljoin('https://helionyx.pro/articles/', links[0].attrs.get('href',''))
        destinations.append(href); u = urlsplit(href)
        require(u.netloc == 'helionyx.pro' and u.path.startswith('/articles/'), 'local article required')
        require((ROOT / unquote(u.path).lstrip('/') / 'index.html').is_file(), 'article exists')
        for link in media + button:
            require(urljoin('https://helionyx.pro/articles/', link.attrs.get('href','')) == href, 'links agree')
        images = media[0].find('img'); placeholders = media[0].find(cls='article-card__placeholder')
        require((len(images) == 1 and not placeholders) or (not images and len(placeholders) == 1 and bool(placeholders[0].content().strip())), 'image or explicit placeholder required')
        for image in images:
            src = urljoin('https://helionyx.pro/articles/', image.attrs.get('src','')); url = urlsplit(src)
            require(url.netloc == 'helionyx.pro' and (ROOT / unquote(url.path).lstrip('/')).is_file(), 'local cover exists')
            require(bool(image.attrs.get('alt','').strip()), 'cover alt required')
    if len(set(destinations)) != len(destinations): failures.append('duplicate destination')
    return failures

class ArticleCardsTests(unittest.TestCase):
    def setUp(self): self.html = (ROOT / 'articles/index.html').read_text(encoding='utf8')
    def test_all_current_and_future_cards_are_complete(self): self.assertEqual(errors(self.html), [])
    def test_missing_body_and_button_are_rejected(self):
        self.assertTrue(errors(self.html.replace('article-card__body','incomplete',1)))
        self.assertTrue(errors(self.html.replace('Читать статью','',1)))
    def test_broken_cover_and_destination_are_rejected(self):
        self.assertTrue(errors(self.html.replace('lifepo4-winter-helionyx.webp','missing.webp',1)))
        self.assertTrue(errors(self.html.replace('href="/articles/lifepo4-zimoy/"','href="/missing/"',1)))
    def test_explicit_no_image_placeholder_is_supported(self):
        import re
        fallback = re.sub(r'<img[^>]*>', '<span class="article-card__placeholder">HELIONYX · Полезный материал</span>', self.html, count=1)
        self.assertEqual(errors(fallback), [])
    def test_winter_article_is_first(self):
        first = Tree(self.html).root.find('article', 'article-card')[0]
        self.assertEqual(first.find('a')[0].attrs['href'], '/articles/lifepo4-zimoy/')

if __name__ == '__main__': unittest.main()
