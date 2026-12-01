"""One-release safety helper. Never prints records, environment values or secrets."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
import urllib.request

SITE = Path('/var/www/helionyx')
BACKUP = Path('/var/tmp/helionyx-pr22-release-20261201')
STATE = BACKUP / 'state.json'
ARCHIVE = BACKUP / 'site-before.tar.gz'
DB = Path('/var/lib/helionyx/orders.sqlite3')
PROTECTED = ['/opt/helionyx-api/app.py', '/etc/helionyx-api.env',
             '/etc/systemd/system/helionyx-api.service', '/etc/nginx/snippets/helionyx-api.conf']


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def status():
    with urllib.request.urlopen('http://127.0.0.1:8787/api/health', timeout=10) as response:
        if response.status != 200:
            raise RuntimeError('API health check failed')
    count = inode = None
    try:
        connection = sqlite3.connect('file:' + str(DB) + '?mode=ro', uri=True)
    except sqlite3.OperationalError:
        connection = None
    if connection is not None:
        try:
            count = connection.execute('select count(*) from orders').fetchone()[0]
            if connection.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise RuntimeError('Database quick_check failed')
            inode = DB.stat().st_ino
        finally:
            connection.close()
    protected = {}
    for p in PROTECTED:
        try:
            protected[p] = digest(p)
        except PermissionError:
            protected[p] = None
    return {'protected': protected,
            'db_inode': inode, 'orders': count,
            'api_pid': subprocess.check_output(['systemctl', 'show', 'helionyx-api.service', '-p', 'MainPID', '--value'], text=True).strip(),
            'nginx_pid': subprocess.check_output(['systemctl', 'show', 'nginx', '-p', 'MainPID', '--value'], text=True).strip()}


def check_paths():
    if SITE.resolve() != SITE or not (SITE / 'index.html').is_file():
        raise RuntimeError('Unexpected site directory')
    if BACKUP.resolve() != BACKUP or BACKUP.is_symlink():
        raise RuntimeError('Unexpected backup directory')


def snapshot():
    check_paths()
    if STATE.exists() or ARCHIVE.exists():
        raise RuntimeError('Refusing to overwrite the pre-release snapshot')
    baseline = status()
    with tarfile.open(ARCHIVE, 'w:gz') as archive:
        for parent, dirs, files in os.walk(SITE, followlinks=False):
            dirs[:] = [d for d in dirs if d not in {'.git', '__pycache__'}]
            for name in files:
                path = Path(parent) / name
                if path.is_symlink():
                    raise RuntimeError('Snapshot requires review of a symlink')
                if name.startswith('.env') or path.suffix in {'.sqlite', '.sqlite3', '.db', '.pyc'}:
                    continue
                archive.add(path, arcname=path.relative_to(SITE).as_posix(), recursive=False)
    baseline['archive_sha256'] = digest(ARCHIVE)
    STATE.write_text(json.dumps(baseline), encoding='utf-8')
    os.chmod(STATE, 0o600)
    os.chmod(ARCHIVE, 0o600)
    print('PRE-RELEASE SNAPSHOT VERIFIED: ' + str(ARCHIVE))
    print('API healthy; readable protected fingerprints recorded privately; direct database access: ' + str(baseline['orders'] is not None))


def verify():
    check_paths()
    baseline = json.loads(STATE.read_text(encoding='utf-8'))
    if digest(ARCHIVE) != baseline['archive_sha256']:
        raise RuntimeError('Backup checksum mismatch')
    current = status()
    checks = {'protected_files_unchanged': current['protected'] == baseline['protected'],
              'readable_database_identity_unchanged': current['db_inode'] == baseline['db_inode'],
              'readable_order_count_not_decreased': baseline['orders'] is None or (current['orders'] is not None and current['orders'] >= baseline['orders']),
              'api_not_restarted': current['api_pid'] == baseline['api_pid'],
              'nginx_not_restarted': current['nginx_pid'] == baseline['nginx_pid']}
    print(json.dumps(checks))
    print('Direct database content verification available: ' + str(current['orders'] is not None))
    if not all(checks.values()):
        raise RuntimeError('Protected infrastructure verification failed')


def rollback():
    check_paths()
    baseline = json.loads(STATE.read_text(encoding='utf-8'))
    if digest(ARCHIVE) != baseline['archive_sha256']:
        raise RuntimeError('Backup checksum mismatch')
    # Restore static files only; keep all orders and the current API untouched.
    with tarfile.open(ARCHIVE, 'r:gz') as archive:
        members = archive.getmembers()
        for member in members:
            target = SITE / member.name
            if not member.isfile() or not target.resolve().is_relative_to(SITE):
                raise RuntimeError('Unsafe archive entry')
        for member in members:
            target = SITE / member.name
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + '.pr22-restore')
            with archive.extractfile(member) as source, temporary.open('wb') as out:
                while True:
                    block = source.read(1024 * 1024)
                    if not block:
                        break
                    out.write(block)
            os.chmod(temporary, member.mode & 0o777)
            os.replace(temporary, target)
    # Quarantine only the exact public files introduced by this approved release,
    # and only when absent from the pre-release archive. Never touch runtime data.
    introduced = ['tools/index.html', 'tools/autonomy/index.html', 'tools/energy/index.html',
                  'tools/solar/index.html', 'lab/index.html', 'lab/template/index.html',
                  'articles/skolko-rabotaet-lifepo4-100ah/index.html',
                  'articles/kak-vybrat-akkumulyator-robota-pylesosa/index.html',
                  'assets/calculator-math.js', 'assets/calculators.js', 'assets/calculators.css']
    before = {m.name for m in members}
    for name in introduced:
        target = SITE / name
        if name not in before and target.is_file():
            if target.is_symlink() or not target.resolve().is_relative_to(SITE):
                raise RuntimeError('Unsafe new-file rollback target')
            destination = BACKUP / 'quarantined' / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(target, destination)
    print('STATIC SITE RESTORED; orders and API not modified')
    verify()



def inspect_feeds():
    import xml.etree.ElementTree as ET
    import re
    result = []
    for suffix in ('*.xml', '*.yml', '*.jsonl', '*.csv', '*.tsv'):
        for path in SITE.rglob(suffix):
            relative = path.relative_to(SITE)
            if any(part.startswith('.') for part in relative.parts) or path.is_symlink():
                continue
            if path.stat().st_size > 5000000:
                continue
            entry = {'path': '/' + relative.as_posix()}
            try:
                text = path.read_text(encoding='utf-8-sig')
                if suffix in ('*.xml', '*.yml'):
                    tree = ET.fromstring(text)
                    if tree.tag != 'yml_catalog':
                        continue
                    entry['generated'] = tree.get('date')
                    entry['offers'] = [{'id': o.get('id'), 'available': o.get('available'), 'price': o.findtext('price'), 'url': o.findtext('url'), 'images': len(o.findall('picture'))} for o in tree.findall('.//offer')]
                elif suffix == '*.jsonl':
                    rows = [json.loads(line) for line in text.splitlines() if line.strip()]
                    entry['rows'] = len(rows)
                    entry['ids'] = [row.get('item_id') for row in rows]
                else:
                    entry['lines'] = len(text.splitlines())
                result.append(entry)
            except (ValueError, ET.ParseError, UnicodeError):
                entry['parse_error'] = True
                result.append(entry)
    print('PUBLIC_FEED_AUDIT: ' + json.dumps(result, ensure_ascii=True))

if __name__ == '__main__':
    os.umask(0o077)
    if BACKUP.exists() and (BACKUP.is_symlink() or BACKUP.stat().st_uid != os.geteuid()):
        raise RuntimeError('Unexpected backup owner')
    BACKUP.mkdir(mode=0o700, exist_ok=True)
    {'snapshot': snapshot, 'verify': verify, 'rollback': rollback, 'inspect': inspect_feeds}[sys.argv[1]]()
