"""Isolated purchase state-machine prototype. No HTTP, providers or production imports.

Inputs named verified_* stand for provider responses supplied by TEST DOUBLES.
This model does not implement real webhook authentication or a deployable API.
Only a dedicated temporary test directory is permitted for the SQLite store.
"""
import json
from pathlib import Path
import sqlite3
import tempfile
import uuid
from contextlib import contextmanager


def integer(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError('Expected integer minor currency units / quantity')
    return value


class PurchaseModel:
    def __init__(self, path, catalog):
        self.path=Path(path).resolve()
        if not self.path.is_relative_to(Path(tempfile.gettempdir()).resolve()) or not self.path.parent.name.startswith('helionyx-purchase-prototype-'):
            raise ValueError('Prototype requires a dedicated temporary test directory')
        # Catalog is a test fixture of TRUSTED public names, not customer input.
        self.catalog=dict(catalog)
        with self.transaction() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS prototype_orders (
              id TEXT PRIMARY KEY, payment TEXT UNIQUE NOT NULL, paid_total INTEGER NOT NULL,
              goods_total INTEGER NOT NULL, shipping INTEGER NOT NULL, snapshot TEXT NOT NULL,
              consent_at_order INTEGER NOT NULL, consent_time INTEGER NOT NULL, status TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS prototype_events (
              order_id TEXT PRIMARY KEY, analytics_id TEXT UNIQUE NOT NULL, state TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS prototype_refunds (
              id TEXT PRIMARY KEY, order_id TEXT NOT NULL, amount INTEGER NOT NULL);''')

    @contextmanager
    def transaction(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.row_factory=sqlite3.Row
        try:
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def register_order(self, order_id, payment_id, items, shipping, consent, consent_time):
        integer(shipping);integer(consent_time)
        if type(consent) is not bool or not items or len(items)>19:
            raise ValueError('Invalid order fixture')
        snapshot=[];seen=set()
        for item in items:
            slug=item['slug']
            if slug not in self.catalog or slug in seen:
                raise ValueError('Unknown or duplicate catalog product')
            seen.add(slug)
            price=integer(item['price_kopecks'],1);quantity=integer(item['quantity'],1)
            if quantity>999:raise ValueError('Quantity out of range')
            snapshot.append({'id':slug,'name':self.catalog[slug],'brand':'HELIONYX','price_kopecks':price,'quantity':quantity})
        goods=sum(p['price_kopecks']*p['quantity'] for p in snapshot)
        with self.transaction() as db:
            db.execute('INSERT INTO prototype_orders VALUES (?,?,?,?,?,?,?,?,?)',(order_id,payment_id,goods+shipping,goods,shipping,json.dumps(snapshot,ensure_ascii=False),int(consent),consent_time,'pending'))

    def verified_payment(self, order_id, payment_id, *, amount, currency='RUB', status='succeeded', paid=True, test=False):
        integer(amount)
        with self.transaction() as db:
            row=db.execute('SELECT * FROM prototype_orders WHERE id=?',(order_id,)).fetchone()
            if not row or row['payment']!=payment_id or amount!=row['paid_total'] or currency!='RUB' or test is not False:
                raise ValueError('Payment mismatch')
            if status!='succeeded' or paid is not True:
                return False
            if row['status'] in ('refunded','partially_refunded'):
                return False
            db.execute("UPDATE prototype_orders SET status='paid' WHERE id=?",(order_id,))
            state='ready' if row['consent_at_order'] else 'blocked'
            db.execute('INSERT OR IGNORE INTO prototype_events VALUES (?,?,?)',(order_id,uuid.uuid4().hex,state))
            return True

    def claim(self, order_id, *, current_consent, now, consent_ttl=180*86400):
        integer(now);integer(consent_ttl,1)
        if type(current_consent) is not bool:raise ValueError('Consent must be explicit')
        with self.transaction() as db:
            row=db.execute('SELECT o.*, e.state,e.analytics_id FROM prototype_orders o JOIN prototype_events e ON e.order_id=o.id WHERE o.id=?',(order_id,)).fetchone()
            if not row or row['state']!='ready':return None
            consent_valid=row['consent_at_order'] and current_consent and 0<=now-row['consent_time']<consent_ttl
            if not consent_valid or row['status']!='paid':
                db.execute("UPDATE prototype_events SET state='blocked' WHERE order_id=?",(order_id,));return None
            # At-most-once dispatch: there is intentionally no automatic claim reset.
            changed=db.execute("UPDATE prototype_events SET state='claimed' WHERE order_id=? AND state='ready'",(order_id,)).rowcount
            if changed!=1:return None
            products=[{'id':p['id'],'name':p['name'],'brand':'HELIONYX','price':p['price_kopecks']/100,'quantity':p['quantity']} for p in json.loads(row['snapshot'])]
            return {'ecommerce':{'currencyCode':'RUB','purchase':{'actionField':{'id':row['analytics_id'],'revenue':row['goods_total']/100},'products':products}}}

    def verified_refund(self, refund_id, order_id, payment_id, *, amount, currency='RUB', status='succeeded'):
        integer(amount,1)
        with self.transaction() as db:
            row=db.execute('SELECT * FROM prototype_orders WHERE id=?',(order_id,)).fetchone()
            if not row or row['payment']!=payment_id or row['status']=='pending' or currency!='RUB':raise ValueError('Refund mismatch')
            old=db.execute('SELECT * FROM prototype_refunds WHERE id=?',(refund_id,)).fetchone()
            if old:
                if old['order_id']!=order_id or old['amount']!=amount:raise ValueError('Conflicting repeated refund')
                return False
            if status!='succeeded':return False
            total=db.execute('SELECT COALESCE(SUM(amount),0) FROM prototype_refunds WHERE order_id=?',(order_id,)).fetchone()[0]+amount
            if total>row['paid_total']:raise ValueError('Refund exceeds payment')
            db.execute('INSERT INTO prototype_refunds VALUES (?,?,?)',(refund_id,order_id,amount))
            db.execute('UPDATE prototype_orders SET status=? WHERE id=?',('refunded' if total==row['paid_total'] else 'partially_refunded',order_id))
            db.execute("UPDATE prototype_events SET state='blocked' WHERE order_id=? AND state='ready'",(order_id,))
            return True

    def financial_totals(self):
        with self.transaction() as db:
            gross=db.execute("SELECT COALESCE(SUM(paid_total),0) FROM prototype_orders WHERE status IN ('paid','partially_refunded','refunded')").fetchone()[0]
            refunds=db.execute('SELECT COALESCE(SUM(amount),0) FROM prototype_refunds').fetchone()[0]
            events=db.execute('SELECT COUNT(*) FROM prototype_events').fetchone()[0]
            return {'gross_kopecks':gross,'refunds_kopecks':refunds,'net_kopecks':gross-refunds,'event_records':events}
