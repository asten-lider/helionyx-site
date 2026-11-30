#!/usr/bin/env python3
"""Remove legacy ungated GA4. Analytics is owned by consent.js.
GA4 stays disabled pending a separate review of enhanced measurement/PII.
"""
import runpy
from pathlib import Path
module = runpy.run_path(str(Path(__file__).with_name('add-yandex-metrika.py')))
print('Unified consent entry point: %s pages updated; ungated GA4 removed' % module['install']())
