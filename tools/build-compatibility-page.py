"""Build useful HTML lookup from the existing catalog, without new fitment claims."""
import html
import json
from collections import defaultdict
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = 'https://helionyx.pro'


def records():
    return [r for p in sorted((ROOT / 'deploy').glob('helionyx-batteries-[1-4].json'))
            for r in json.loads(p.read_text(encoding='utf-8'))['records']]


def catalog_audit():
    rows = records()
    parts = defaultdict(list)
    for row in rows:
        for part in row['compatible_part_no']:
            parts[part.casefold()].append(row['slug'])
    voltages = {r['slug']: r['nominal_voltage'] for r in rows}
    shared = {p: slugs for p, slugs in parts.items() if len(slugs) > 1}
    return {'vacuum_products': len(rows), 'lifepo4_products': 2,
            'model_claims': sum(len(r['compatible_devices']) for r in rows),
            'unique_device_codes': len({c.casefold() for r in rows for c in r['compatible_codes']}),
            'unique_part_numbers': len(parts), 'shared_part_numbers': shared,
            'voltage_conflicts': {p: slugs for p, slugs in shared.items()
                                  if len({voltages[s] for s in slugs}) > 1}}


def product(slug):
    text = (ROOT / 'products' / slug / 'index.html').read_text(encoding='utf-8')
    return next(json.loads(b) for b in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', text, re.S)
                if json.loads(b).get('@type') == 'Product')


def root_links(fragment):
    def replace(match):
        value = html.unescape(match[2])
        absolute = urljoin(ORIGIN + '/', value)
        if absolute.startswith(ORIGIN + '/'):
            parsed = urlsplit(absolute)
            absolute = parsed.path + ('?' + parsed.query if parsed.query else '') + ('#' + parsed.fragment if parsed.fragment else '')
        return match[1] + html.escape(absolute, quote=True) + '"'
    return re.sub(r'((?:href|src)=")(.*?)"', replace, fragment)


def page(route, title, description, content, kind='WebPage'):
    source = (ROOT / 'index.html').read_text(encoding='utf-8')
    header = root_links(re.search(r'<header\b.*?</header>', source, re.S)[0])
    footer = root_links(re.search(r'<footer\b.*?</footer>', source, re.S)[0])
    # The existing homepage preparation step may insert this link. Normalize it
    # so rebuilding after that step produces the same lookup page.
    footer = re.sub(r'\s*<a href="/articles/">Полезные статьи</a>', '', footer)
    footer = footer.replace('<a href="/catalog/">Каталог</a>', '<a href="/catalog/">Каталог</a><a href="/articles/">Полезные статьи</a>', 1)
    if 'href="/about/"' not in footer:
        footer = footer.replace('<h3>Покупателям</h3>', '<h3>Покупателям</h3><a href="/compatibility/">Совместимость и маркировки</a><a href="/about/">О бренде HELIONYX</a><a href="/documents/">Документы и испытания</a>')
    cart = root_links(re.search(r'<div class="cart-overlay".*?</aside>', source, re.S)[0])
    breadcrumb = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': 1, 'name': 'HELIONYX', 'item': ORIGIN + '/'},
        {'@type': 'ListItem', 'position': 2, 'name': title, 'item': ORIGIN + route}]}
    schema = {'@context': 'https://schema.org', '@type': kind, 'name': title, 'url': ORIGIN + route, 'inLanguage': 'ru-RU'}
    return f'''<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} | HELIONYX</title><meta name="description" content="{html.escape(description, quote=True)}">
<link rel="canonical" href="{ORIGIN + route}"><meta name="robots" content="index, follow, max-image-preview:large">
<link rel="stylesheet" href="/assets/site.css"><link rel="stylesheet" href="/assets/knowledge.css">
<script type="application/ld+json">{json.dumps(schema, ensure_ascii=False)}</script>
<script type="application/ld+json">{json.dumps(breadcrumb, ensure_ascii=False)}</script>
  <script defer src="/assets/consent.js" data-helionyx-consent></script>
</head><body class="knowledge-page">{header}<main>
<section class="section"><div class="container knowledge-copy"><p><a href="/">Главная</a> / {html.escape(title)}</p><h1>{html.escape(title)}</h1><p>{html.escape(description)}</p>{content}</div></section>
</main>{footer}{cart}<script src="/assets/products.js"></script><script src="/assets/site.js"></script></body></html>
'''


def build():
    rows = records()
    conflicts = catalog_audit()['voltage_conflicts']
    content = '''<section><h2>Сначала проверьте маркировку</h2><ol><li>Найдите полную модель и код пылесоса на шильдике.</li><li>Сверьте номер старого аккумулятора и номинальное напряжение.</li><li>Сравните корпус, крепление, разъём и число контактов. Одинаковое название линейки не гарантирует одинаковый аккумулятор.</li></ol><p>Ниже приведены сведения существующего каталога HELIONYX. Это справочник для предварительного подбора, а не результат независимой проверки каждого устройства. При сомнении <a href="/contacts/">обратитесь за технической консультацией</a>.</p></section>
<nav aria-label="Модели аккумуляторов" class="knowledge-index">'''
    slugs = [r['slug'] for r in rows] + ['batlfp12100', 'batlfp12100h']
    for slug in slugs:
        content += f'<a href="#{slug}">{html.escape(product(slug)["name"])}</a>'
    content += '</nav><h2>Для роботов и вертикальных пылесосов</h2>'
    for row in rows:
        slug = row['slug']
        name = product(slug)['name']
        def values(key):
            return '; '.join(html.escape(str(v)) for v in row[key])
        part_values = []
        for part in row['compatible_part_no']:
            suffix = ' — требует дополнительной сверки' if part.casefold() in conflicts else ''
            part_values.append(html.escape(part + suffix))
        warning = '<p class="knowledge-note">В базе этот номер встречается у аккумуляторов с разным напряжением. Не выбирайте товар только по номеру: нужна проверка модели, напряжения и крепления.</p>' if any(p.casefold() in conflicts for p in row['compatible_part_no']) else ''
        content += f'''<section class="knowledge-product" id="{slug}"><h3><a href="/products/{slug}/">{html.escape(name)}</a></h3>
<dl><dt>Модели из каталога</dt><dd>{values('compatible_devices')}</dd><dt>Коды устройств</dt><dd>{values('compatible_codes')}</dd><dt>Номера старых аккумуляторов из базы</dt><dd>{'; '.join(part_values)}</dd><dt>Номинальное напряжение</dt><dd>{row['nominal_voltage']} В</dd></dl>{warning}<p><a href="/products/{slug}/">Характеристики, наличие и заказ</a> · <a href="/documents/un38-3/">Документы UN38.3 по моделям</a></p></section>'''
    content += '<h2 id="autonomous">LiFePO4 для автономного питания</h2><p>Это отдельное направление: выбор по энергопотреблению, зарядной системе и ограничениям BMS. Таблица моделей пылесосов к этим батареям не относится.</p>'
    for slug in slugs[-2:]:
        content += f'<section class="knowledge-product" id="{slug}"><h3><a href="/products/{slug}/">{html.escape(product(slug)["name"])}</a></h3><p>Пробная партия в подготовке, цена уточняется. <a href="/products/{slug}/">Параметры и условия поставки</a>. <a href="/documents/#lifepo4">Статус технических документов</a>.</p></section>'
    content += '<section><h2>Полезные инструкции</h2><p><a href="/akkumulyatory/xiaomi-vacuum-mop-1c/">Подбор для Xiaomi 1C / 2C</a> · <a href="/akkumulyatory/dreame-l10s-ultra/">Подбор для Dreame L10s Ultra</a> · <a href="/akkumulyatory/dyson-v7/">Подбор для Dyson V7</a></p><p><a href="/articles/pochemu-robot-pylesos-bystro-razryazhaetsya/">Почему пылесос быстро разряжается</a> · <a href="/articles/volty-ampery-mah-i-wh-prostymi-slovami/">Как сравнивать В, мАч и Вт·ч</a></p></section>'
    target = ROOT / 'compatibility' / 'index.html'
    target.parent.mkdir(exist_ok=True)
    target.write_text(page('/compatibility/', 'Совместимость аккумуляторов: модели и маркировки', 'Подбор HELIONYX по модели пылесоса, коду устройства и номеру старого аккумулятора. Справочник 17 Li-ion моделей и двух LiFePO4 батарей.', content, 'CollectionPage'), encoding='utf-8')
    return catalog_audit()


if __name__ == '__main__':
    print(json.dumps(build(), ensure_ascii=False, indent=2))
