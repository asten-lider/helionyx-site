#!/usr/bin/env python3
"""HANNA order reconciliation and Telegram controls. Never place under the webroot."""
import argparse
import hashlib
import http.client
import ipaddress
import json
import os
import re
import secrets
import socket
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

MSK = ZoneInfo("Europe/Moscow") if os.name != "nt" else timezone(timedelta(hours=3))
WATCH = Path("/var/lib/helionyx/order-control-legacy-acks.json")
PAGE = 5
COMMANDS = {
    "today": "Заказы сегодня",
    "orders": "Заказы за 7 дней",
    "paid": "Оплаченные",
    "pending": "Нужно взять в работу",
    "unpaid": "Неоплаченные",
    "shipping": "Доставка СДЭК",
    "alerts": "Проблемы с заказами",
    "stats": "Статистика",
}
COMMAND_BY_LABEL = {label: command for command, label in COMMANDS.items()}
PENDING = ("creating_payment", "pending", "payment_error")
PAID = ("paid", "fulfilled")
ORDER_ID = re.compile(r"HNX-[A-Z0-9-]{8,50}")
CDEK_HANDOFF_LABELS = {
    "received_at_shipment_warehouse": "Принят на склад отправителя",
    "ready_for_shipment_in_sender_city": "Готов к отправке в городе-отправителе",
    "taken_by_transporter_from_sender_city": "Сдан перевозчику в городе-отправителе",
    "sent_to_recipient_city": "Отправлен в город-получатель",
    "accepted_in_recipient_city": "Прибыл в город-получатель",
    "accepted_at_recipient_city_warehouse": "Принят на склад доставки",
    "taken_by_courier": "Выдан на доставку",
    "accepted_at_pick_up_point": "Принят в пункте выдачи",
    "accepted_at_transit_warehouse": "Принят на склад транзита",
    "ready_for_shipment_in_transit_city": "Выдан на отправку в городе-транзите",
    "taken_by_transporter_from_transit_city": "Сдан перевозчику в городе-транзите",
    "sent_to_transit_city": "Отправлен в город-транзит",
    "accepted_in_transit_city": "Прибыл в город-транзит",
    "delivered": "Вручён",
}
CDEK_LABELS = {
    "accepted": "Накладная принята системой СДЭК",
    "created": "Накладная создана",
    **CDEK_HANDOFF_LABELS,
}


def handed_to_cdek(order):
    return bool(order["shipping_handoff_at"] or (
        order["cdek_number"] and order["cdek_status"] in CDEK_HANDOFF_LABELS
    ))


def utcnow():
    return datetime.now(timezone.utc)


def stamp(value):
    return value.astimezone(timezone.utc).isoformat()


class Control:
    def __init__(self, app, state_path, owner, telegram, watch_path=WATCH):
        self.app, self.telegram, self.owner = app, telegram, str(owner)
        if not re.fullmatch(r"[1-9][0-9]{0,18}", self.owner):
            raise ValueError("Owner must be a private chat ID")
        self.watch_path = Path(watch_path)
        self.state = sqlite3.connect(state_path, timeout=10)
        self.state.row_factory = sqlite3.Row
        self.state.execute("PRAGMA journal_mode=WAL")
        self.state.executescript("""
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS members (chat TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS enrollment (id INTEGER PRIMARY KEY CHECK(id=1),
                digest TEXT NOT NULL, expires INTEGER NOT NULL, candidate TEXT);
            CREATE TABLE IF NOT EXISTS assignment (
                order_id TEXT PRIMARY KEY, chat TEXT NOT NULL, at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS checks (
                kind TEXT, order_id TEXT, next_at INTEGER NOT NULL, errors INTEGER NOT NULL,
                PRIMARY KEY(kind,order_id));
            CREATE TABLE IF NOT EXISTS outbox (
                event TEXT, chat TEXT, body TEXT, ready INTEGER NOT NULL,
                attempts INTEGER DEFAULT 0, sent INTEGER,
                PRIMARY KEY(event,chat));
            CREATE TABLE IF NOT EXISTS test_orders (order_id TEXT PRIMARY KEY);
        """)

    def read_orders(self):
        with closing(self.app.db_connect()) as conn:
            return conn.execute("""SELECT id, status, payment_id, amount, created_at, paid_at,
                        cdek_uuid, cdek_number, cdek_status, cdek_error, shipping_handoff_at,
                        json_remove(details_json, '$.customer', '$.delivery.address') AS details_json FROM orders ORDER BY created_at DESC,id DESC""").fetchall()

    def authorized(self, chat):
        return chat == self.owner or bool(self.state.execute(
            "SELECT 1 FROM members WHERE chat=?", (chat,)).fetchone())

    def recipients(self):
        return [self.owner] + [row[0] for row in self.state.execute(
            "SELECT chat FROM members WHERE chat<>?", (self.owner,))]

    def enqueue(self, event, body, now, chats=None):
        with self.state:
            self.state.executemany("""INSERT OR IGNORE INTO outbox(event,chat,body,ready)
                                       VALUES(?,?,?,?)""",
                                   [(event, chat, body, int(now.timestamp()))
                                    for chat in (self.recipients() if chats is None else chats)])

    def drain(self, now):
        current = int(now.timestamp())
        pending = self.state.execute("""SELECT * FROM outbox WHERE sent IS NULL AND ready<=?
                                        ORDER BY ready,event,chat LIMIT 40""", (current,)).fetchall()
        for row in pending:
            if not self.authorized(row["chat"]):
                continue
            args = (row["event"], row["chat"])
            try:
                self.telegram("sendMessage", {"chat_id":row["chat"],"text":row["body"]})
            except Exception:
                with self.state:
                    self.state.execute("""UPDATE outbox SET attempts=attempts+1,ready=?
                                          WHERE event=? AND chat=?""",
                                       (current+min(3600,30*2**min(row["attempts"],7)), *args))
                print("telegram_delivery_retry", flush=True)
            else:
                with self.state:
                    self.state.execute("UPDATE outbox SET sent=? WHERE event=? AND chat=?", (current,*args))

    def legacy(self, order_id):
        try:
            with self.watch_path.open(encoding="utf8") as handle:
                return bool(json.load(handle).get(order_id,{}).get("ack"))
        except FileNotFoundError:
            return False

    def assignment(self, order_id):
        row = self.state.execute("SELECT * FROM assignment WHERE order_id=?", (order_id,)).fetchone()
        if row:
            name = {"legacy":"Watchdog",self.owner:"Александр"}.get(row["chat"],"Евгений")
            date = datetime.fromisoformat(row["at"]).astimezone(MSK)
            return f"{name}, {date:%d.%m %H:%M}"
        return "подтверждено в Watchdog" if self.legacy(order_id) else None

    def claim(self, order, chat, now):
        if (not self.authorized(chat) or order["status"] != "paid"
                or handed_to_cdek(order) or self.legacy(order["id"])):
            return False
        with self.state:
            result = self.state.execute("INSERT OR IGNORE INTO assignment VALUES(?,?,?)",
                                        (order["id"], chat, stamp(now)))
            return result.rowcount == 1

    def tick(self, now):
        rows = self.read_orders()
        timestamp = int(now.timestamp())
        errors = 0
        for kind in ("payment", "shipping"):
            candidates = []
            for row in rows:
                if kind == "payment":
                    eligible = row["payment_id"] and row["status"] in (*PENDING,*PAID,"partially_refunded")
                else:
                    eligible = row["status"] in PAID and not row["shipping_handoff_at"]
                if not eligible:
                    continue
                check = self.state.execute("SELECT next_at,errors FROM checks WHERE kind=? AND order_id=?",
                                           (kind,row["id"])).fetchone()
                if check is None or check["next_at"] <= timestamp:
                    candidates.append((check["next_at"] if check else 0,row["id"],row,check))
            kind_started = time.monotonic()
            for _, oid, row, check in sorted(candidates)[:30]:
                if time.monotonic()-kind_started >= 70:
                    break
                try:
                    if kind == "payment":
                        self.app.reconcile_payment(row["payment_id"],ship=False)
                    elif row["status"] == "paid" and not row["cdek_uuid"] and not row["cdek_status"] and not row["cdek_error"]:
                        if self.app.CDEK_AUTO_CREATE_ENABLED:
                            self.app.create_cdek_shipment(oid)
                        else:
                            self.app.refresh_cdek_shipment(oid)
                    else:
                        self.app.refresh_cdek_shipment(oid)
                except Exception:
                    failures = (check["errors"] if check else 0)+1
                    errors += 1
                    print(f"reconciliation_error {kind} {oid}",flush=True)
                else:
                    failures = 0
                delay = min(1800,300*2**min(max(failures-1,0),3)) if failures else (
                    300 if kind=="shipping" or row["status"] in PENDING else 86400)
                with self.state:
                    self.state.execute("INSERT OR REPLACE INTO checks VALUES(?,?,?,?)",
                                       (kind,oid,timestamp+delay,failures))
        for row in self.commercial(self.read_orders()):
            if row["status"] not in PAID or not row["paid_at"]:
                continue
            oid = row["id"]
            elapsed = now-datetime.fromisoformat(row["paid_at"])
            if elapsed >= timedelta(minutes=30) and not row["cdek_number"]:
                self.enqueue("no-waybill:"+oid,f"{oid} · спустя 30 минут нет номера накладной СДЭК.",now)
            if elapsed >= timedelta(hours=24) and not handed_to_cdek(row):
                self.enqueue("no-handoff:"+oid,f"{oid} · спустя 24 часа нет подтверждения передачи СДЭК.",now)
            self.enqueue("paid:"+oid,f"Оплата подтверждена · {oid} · {row['amount']} ₽.",now,
                         chats=[chat for chat in self.recipients() if chat != self.owner])
        local = now.astimezone(MSK)
        if local.hour >= 9:
            self.enqueue("daily:"+local.date().isoformat(),self.stats(self.read_orders(),now,daily=True),now)
        failures = self.state.execute("SELECT count(*) FROM checks WHERE errors>=3").fetchone()[0]
        if failures:
            window = int(now.timestamp())//3600
            self.enqueue(f"integration:{window}",f"HELIONYX · Повторные ошибки сверки: {failures}. См. /alerts и журнал службы.",now)
        with self.state:
            self.state.execute("INSERT OR REPLACE INTO meta VALUES('last_reconcile',?)",(stamp(now),))
        print(f"reconciliation_completed provider_errors={errors}",flush=True)

    def commercial(self, rows):
        marked = {row[0] for row in self.state.execute("SELECT order_id FROM test_orders")}
        return [row for row in rows if row["id"] not in marked]

    def stats(self, rows, now, daily=False):
        rows = self.commercial(rows)
        today = now.astimezone(MSK).date()
        day = today-timedelta(days=1) if daily else today
        new = sum(self.local_date(r["created_at"])==day for r in rows)
        confirmed = [r for r in rows if self.local_date(r["paid_at"])==day]
        waiting = sum(r["status"] in PENDING for r in rows)
        paid = [r for r in rows if r["status"] in PAID]
        errors = self.state.execute("SELECT count(*) FROM checks WHERE errors>0").fetchone()[0]
        return (f"HELIONYX · {day:%d.%m.%Y} (МСК)\nНовые заказы: {new}\n"
                f"Подтверждено оплат: {len(confirmed)}, {sum(r['amount'] for r in confirmed)} ₽ до возвратов\n"
                f"Незавершённая оплата: {waiting}\nБез номера накладной: {sum(not r['cdek_number'] for r in paid)}\n"
                f"Передача СДЭК не подтверждена: {sum(not handed_to_cdek(r) for r in paid)}\n"
                f"Ошибки интеграций: {errors}")

    @staticmethod
    def local_date(value):
        if not value:
            return None
        dt = datetime.fromisoformat(value)
        return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(MSK).date()

    def select(self, rows, command, now):
        day = now.astimezone(MSK).date()
        if command == "today":
            return [r for r in rows if self.local_date(r["created_at"])==day]
        if command == "orders":
            return [r for r in rows if day-timedelta(days=6)<=self.local_date(r["created_at"])<=day]
        if command == "paid":
            return [r for r in rows if r["status"] in PAID]
        if command == "pending":
            return [r for r in rows if r["status"] == "paid"
                    and not handed_to_cdek(r) and not self.assignment(r["id"])]
        if command == "unpaid":
            return [r for r in rows if r["status"] in PENDING]
        if command == "shipping":
            return [r for r in rows if r["status"] in PAID or r["cdek_uuid"]]
        if command == "alerts":
            failures = {r[0] for r in self.state.execute("SELECT order_id FROM checks WHERE errors>0")}
            return [r for r in rows if r["id"] in failures or r["cdek_error"] or (
                r["status"] in PAID and r["paid_at"] and (
                    not r["cdek_number"] and now-datetime.fromisoformat(r["paid_at"])>=timedelta(minutes=30)
                    or not handed_to_cdek(r) and now-datetime.fromisoformat(r["paid_at"])>=timedelta(hours=24)))]
        return []

    def send(self, chat, body, keyboard=None):
        data = {"chat_id":chat,"text":body}
        if keyboard:
            data["reply_markup"] = keyboard
        try:
            self.telegram("sendMessage",data)
        except Exception:
            # Interactive replies are best effort; a blocked chat cannot stall polling.
            print("telegram_interactive_reply_failed",flush=True)

    def list_page(self, chat, command, page, now):
        rows = self.select(self.read_orders(),command,now)
        last = max(0,(len(rows)-1)//PAGE)
        page = min(page,last)
        shown = rows[page*PAGE:(page+1)*PAGE]
        buttons = [[{"text":r["id"],"callback_data":"v:"+r["id"]}] for r in shown]
        nav = []
        if page:
            nav.append({"text":"←","callback_data":f"p:{command}:{page-1}"})
        if page<last:
            nav.append({"text":"→","callback_data":f"p:{command}:{page+1}"})
        if nav:
            buttons.append(nav)
        lines = [f"{r['id']} · {r['amount']} ₽ · {r['status']}" for r in shown]
        self.send(chat,f"/{command} · {page+1}/{last+1}\n"+("\n".join(lines) or "Заказов нет."),
                  {"inline_keyboard":buttons} if buttons else None)

    def card(self, chat, row):
        details = json.loads(row["details_json"])
        items = []
        for item in details.get("items",[]):
            slug = item.get("slug","")
            sku = self.app.SHIPPING_PROFILES.get(slug,{}).get("sku",slug)
            items.append(f"{str(item.get('title') or slug)[:90]} · {sku} · {item.get('quantity')} шт. × {item.get('price')} ₽")
        delivery = details.get("delivery") or {}
        freight = (details.get("delivery_quote") or {}).get("amount","—")
        date = datetime.fromisoformat(row["created_at"]).astimezone(MSK)
        shipment = row["cdek_number"] or "—"
        cdek_status = CDEK_LABELS.get(row["cdek_status"], row["cdek_status"] or "—")
        handed_off = handed_to_cdek(row)
        processing = "передан в СДЭК" if handed_off else (
            self.assignment(row["id"]) or "не взят в работу"
        )
        link = f"\nhttps://www.cdek.ru/ru/tracking/?order_id={shipment}" if str(shipment).isdigit() else ""
        message = (f"{row['id']} · {date:%d.%m.%Y %H:%M} МСК\n"+"\n".join(items)+
                   f"\nТовары: {details.get('goods_total','—')} ₽\nДоставка: {freight} ₽"
                   f"\nИтого: {row['amount']} ₽ · Оплата: {row['status']}"
                   f"\nОбработка: {processing}"
                   f"\nГород: {str(delivery.get('city') or '—')[:100]} · ПВЗ: {delivery.get('pvz_code') or '—'}"
                   f"\nСДЭК: {shipment} · {cdek_status}"+link)
        actions = [("v", "Подробнее"), ("s", "Проверить доставку"), ("u", "Обновить статус")]
        if not handed_off:
            actions.insert(0, ("a", "Взять в работу"))
        keyboard = [[{"text": label, "callback_data": f"{prefix}:{row['id']}"}]
                    for prefix, label in actions]
        self.send(chat, message, {"inline_keyboard": keyboard})

    def issue_invite(self, now):
        token = secrets.token_urlsafe(18)
        with self.state:
            self.state.execute("INSERT OR REPLACE INTO enrollment VALUES(1,?,?,NULL)",
                               (hashlib.sha256(token.encode()).hexdigest(),int(now.timestamp())+900))
        return token

    def join(self, chat, token, now):
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.state:
            changed = self.state.execute("""UPDATE enrollment SET candidate=? WHERE id=1 AND digest=?
                            AND expires>=? AND (candidate IS NULL OR candidate=?)""",
                            (chat,digest,int(now.timestamp()),chat)).rowcount
        if changed:
            self.send(self.owner,f"Запрос подключения. Сверьте ID {chat} с Евгением лично.",
                      {"inline_keyboard":[[{"text":"Подтвердить Евгения","callback_data":"en:"+chat}]]})

    def handle(self, update, now):
        callback = update.get("callback_query") or {}
        msg = callback.get("message") if callback else update.get("message")
        if not isinstance(msg,dict):
            return
        chat_obj = msg.get("chat") or {}
        sender = (callback if callback else msg).get("from") or {}
        chat = str(chat_obj.get("id"))
        if chat_obj.get("type")!="private" or str(sender.get("id"))!=chat:
            return
        text = str(msg.get("text") or "")
        if not self.authorized(chat):
            if not callback and re.fullmatch(r"/start [A-Za-z0-9_-]{24}", text):
                self.join(chat,text.split(maxsplit=1)[1],now)
            elif not callback and text=="/start":
                self.send(chat,"Доступ подключает администратор HELIONYX.")
            return
        if callback:
            try:
                self.telegram("answerCallbackQuery",{"callback_query_id":callback["id"]})
            except Exception:
                # Telegram rejects answers to expired callback queries after downtime.
                print("telegram_callback_answer_failed",flush=True)
            data = str(callback.get("data") or "")
            if data.startswith("en:") and chat==self.owner:
                candidate = data[3:]
                with self.state:
                    matched = self.state.execute("""DELETE FROM enrollment WHERE candidate=?
                                         AND expires>=?""",(candidate,int(now.timestamp()))).rowcount
                    if matched:
                        self.state.execute("DELETE FROM members")
                        self.state.execute("INSERT INTO members VALUES(?)",(candidate,))
                if matched:
                    self.send(chat,"Евгений подключён.")
                return
            page = re.fullmatch(r"p:([a-z]+):([0-9]{1,6})",data)
            if page and page[1] in COMMANDS and page[1]!="stats":
                self.list_page(chat,page[1],int(page[2]),now)
                return
            action,_,oid = data.partition(":")
            if action not in ("a","v","s","u") or not ORDER_ID.fullmatch(oid):
                return
            row = next((r for r in self.read_orders() if r["id"]==oid),None)
            if not row:
                return
            if action=="a":
                self.claim(row,chat,now)
            elif action=="s":
                try:
                    self.app.refresh_cdek_shipment(oid)
                except Exception:
                    self.send(chat,"Статус СДЭК временно недоступен.")
            elif action=="u" and row["payment_id"]:
                try:
                    self.app.reconcile_payment(row["payment_id"],ship=False)
                except Exception:
                    self.send(chat,"Статус оплаты временно недоступен.")
            row = next(r for r in self.read_orders() if r["id"]==oid)
            self.card(chat,row)
            return
        text = text.strip()
        command = COMMAND_BY_LABEL.get(text)
        if command is None:
            command = text.split(maxsplit=1)[0].split("@")[0].lstrip("/") if text else ""
        if command in ("start","help"):
            buttons = [{"text": label} for label in COMMANDS.values()]
            keyboard = {
                "keyboard": [buttons[i:i+2] for i in range(0, len(buttons), 2)],
                "resize_keyboard": True,
            }
            help_lines = [f"/{name} — {label}" for name, label in COMMANDS.items()]
            self.send(chat, "HELIONYX · Контроль заказов\n\n" + "\n".join(help_lines), keyboard)
        elif command=="stats":
            self.send(chat,self.stats(self.read_orders(),now))
        elif command in COMMANDS:
            self.list_page(chat,command,0,now)

    def poll(self, now):
        if self.telegram("getWebhookInfo",{}).get("url"):
            raise RuntimeError("telegram_webhook_configured")
        offset = self.state.execute("SELECT value FROM meta WHERE key='offset'").fetchone()
        updates = self.telegram("getUpdates",{"offset":int(offset[0]) if offset else 0,
                                "timeout":0,"limit":30,"allowed_updates":["message","callback_query"]})
        for update in updates:
            # Keep the cursor on failure so the update is retried.
            self.handle(update,now)
            with self.state:
                self.state.execute("INSERT OR REPLACE INTO meta VALUES('offset',?)",
                                   (str(update["update_id"]+1),))


def telegram_client(token, ip):
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+",token):
        raise ValueError("Telegram bot is not configured")
    address = str(ipaddress.ip_address(ip)) if ip else None
    def call(method, payload):
        connection = http.client.HTTPSConnection("api.telegram.org",timeout=10)
        if address:
            def connect():
                raw = socket.create_connection((address,443),timeout=10)
                try:
                    connection.sock = connection._context.wrap_socket(raw,server_hostname="api.telegram.org")
                except Exception:
                    raw.close()
                    raise
            connection.connect = connect
        try:
            connection.request("POST","/bot"+token+"/"+method,
                               body=json.dumps(payload).encode("utf8"),
                               headers={"Content-Type":"application/json"})
            response = connection.getresponse()
            data = json.loads(response.read())
            if response.status!=200 or not data.get("ok"):
                raise RuntimeError("telegram_request_failed")
            return data["result"]
        finally:
            connection.close()
    return call


def main():
    import app
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("reconcile","telegram","invite","mark-test","health"))
    parser.add_argument("order",nargs="?")
    args = parser.parse_args()
    os.umask(0o077)
    control = Control(app,os.environ.get("HELIONYX_ORDER_CONTROL_DB","/var/lib/helionyx/order-control.sqlite3"),
                      os.environ["HELIONYX_TELEGRAM_CHAT_ID"],
                      telegram_client(os.environ["HELIONYX_TELEGRAM_BOT_TOKEN"],
                                      os.environ.get("HELIONYX_TELEGRAM_API_IP","")))
    now = utcnow()
    if args.mode=="reconcile":
        control.tick(now)
    elif args.mode=="telegram":
        try:
            control.poll(now)
        except Exception:
            print("telegram_poll_failed",flush=True)
            control.drain(now)
            raise RuntimeError("telegram_poll_failed") from None
        control.drain(now)
    elif args.mode=="invite":
        print(control.issue_invite(now))
    elif args.mode=="mark-test":
        if not args.order or not ORDER_ID.fullmatch(args.order) or not app.get_order(args.order):
            parser.error("Specify a verified test order ID")
        with control.state:
            control.state.execute("INSERT OR IGNORE INTO test_orders VALUES(?)",(args.order,))
    else:
        row = control.state.execute("SELECT value FROM meta WHERE key='last_reconcile'").fetchone()
        failures = control.state.execute("SELECT count(*) FROM checks WHERE errors>0").fetchone()[0]
        fresh = row and now-datetime.fromisoformat(row[0])<timedelta(minutes=15)
        print(json.dumps({"scheduler_fresh":bool(fresh),"provider_failures":failures}))
        if not fresh:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
