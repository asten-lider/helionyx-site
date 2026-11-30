#!/usr/bin/env python3
"""Install the single consent-gated analytics entry point; safe to run twice."""
from pathlib import Path
import re
ROOT = Path(__file__).resolve().parents[1]
TAG = '<script defer src="/assets/consent.js" data-helionyx-consent></script>'

def install(root=ROOT):
    changed = 0
    for page in sorted(root.rglob('*.html')):
        rel = page.relative_to(root)
        if any(p.startswith('.') for p in rel.parts) or rel.parts[0] in {'admin', 'ozon-analytics'}:
            continue
        if len(rel.parts) == 1 and rel.name.startswith(('google', 'yandex')):
            continue
        text = page.read_text(encoding='utf-8')
        original = text
        text = re.sub(r'<!-- Yandex[.]Metrika counter -->\s*<script\b[^>]*>.*?</script>', '', text, flags=re.S)
        text = re.sub(r'<!-- Google Analytics 4 -->.*?<!-- End Google Analytics 4 -->', '', text, flags=re.S)
        # Legacy body noscript can be separated from the head block.
        text = re.sub(r'<noscript>\s*<div>\s*<img[^>]+mc[.]yandex[.]ru/watch/111263691[^>]*>\s*</div>\s*</noscript>\s*(?:<!-- /Yandex[.]Metrika counter -->)?', '', text, flags=re.S)
        text = re.sub(r'<script\b[^>]*src=["\'][^"\']*assets/consent[.]js[^"\']*["\'][^>]*>\s*</script>', '', text, flags=re.I)
        if '</head>' not in text:
            raise ValueError(f'Missing head: {rel}')
        text = re.sub(r'\s*</head>', '\n  ' + TAG + '\n</head>', text, count=1)
        if text != original:
            page.write_text(text, encoding='utf-8')
            changed += 1
    return changed

if __name__ == '__main__':
    print(f'Consent-gated Metrika entry point: {install()} pages updated')
