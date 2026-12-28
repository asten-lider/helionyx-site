#!/usr/bin/env python3
"""Independent reminder for paid orders not yet acknowledged by HELIONYX staff.
Read-only access to orders.sqlite3. State persisted separately.
"""
import argparse
import http.client
import ipaddress
import json
import os
import re
import socket
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

DB = Path(os.getenv("HELIONYX_DB_PATH", "/var/lib/helionyx/orders.sqlite3"))
STATE = Path("/var/lib/helionyx/order-watch-state.json")
CONTROL = Path(os.getenv("HELIONYX_ORDER_CONTROL_DB", "/var/lib/helionyx/order-control.sqlite3"))
ORDER_ID_RE = re.compile(r"^HNX-[0-9A-Z-]{8,80}$")
INTERVAL_SECONDS = 3600


def read_state():
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}


def save_state(data):
    STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".watch-", dir=str(STATE.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump(data, output, ensure_ascii=False, sort_keys=True)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(name, 0o600)
        os.replace(name, STATE)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def telegram(message):
    token = os.getenv("HELIONYX_TELEGRAM_BOT_TOKEN", "")
    chat = os.getenv("HELIONYX_TELEGRAM_CHAT_ID", "")
    if not token or not chat:
        raise RuntimeError("Telegram not configured")
    body = urlencode({"chat_id": chat, "text": message}).encode("utf-8")
    ip = os.getenv("HELIONYX_TELEGRAM_API_IP", "").strip()
    if ip:
        addr = str(ipaddress.ip_address(ip))
        connection = http.client.HTTPSConnection("api.telegram.org", timeout=10)
        def pinned_connect():
            raw = socket.create_connection((addr, 443), timeout=10)
            try:
                connection.sock = connection._context.wrap_socket(raw, server_hostname="api.telegram.org")
            except Exception:
                raw.close()
                raise
        connection.connect = pinned_connect
        try:
            connection.request("POST", "/bot" + token + "/sendMessage",
                               body=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
            response = connection.getresponse()
            result = json.loads(response.read())
            if response.status != 200 or not result.get("ok"):
                raise RuntimeError("Telegram send failed")
        finally:
            connection.close()
    else:
        request = Request("https://api.telegram.org/bot" + token + "/sendMessage",
                          data=body, method="POST")
        with urlopen(request, timeout=10) as response:
            if not json.load(response).get("ok"):
                raise RuntimeError("Telegram send failed")


def shared_acknowledgements():
    if not CONTROL.is_file():
        return set()
    with sqlite3.connect(f"file:{CONTROL}?mode=ro", uri=True, timeout=5) as conn:
        exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='assignment'").fetchone()
        return {row[0] for row in conn.execute("SELECT order_id FROM assignment")} if exists else set()


def mirror_legacy_ack(order_id):
    # root owns the legacy state; keep control database WAL ownership with the shop.
    if not CONTROL.is_file():
        return
    import pwd
    account = pwd.getpwnam("www-data")
    if os.geteuid() == 0:
        import subprocess
        subprocess.run(["runuser", "-u", account.pw_name, "--", sys.executable, "-c",
                        "import sqlite3,sys,datetime; c=sqlite3.connect(sys.argv[1]); "
                        "c.execute('INSERT OR IGNORE INTO assignment VALUES(?,?,?)',"
                        "(sys.argv[2],'legacy',datetime.datetime.now(datetime.timezone.utc).isoformat())); c.commit()",
                        str(CONTROL),order_id], check=True)


def pending_paid():
    if not DB.is_file():
        raise RuntimeError("Orders DB unavailable")
    with sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5) as conn:
        return conn.execute(
            "SELECT id, created_at, amount FROM orders WHERE status = 'paid' ORDER BY created_at"
        ).fetchall()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ack", help="Acknowledge an order taken into work (not an order/payment status change)")
    parser.add_argument("--test", action="store_true", help="Send a harmless test notification")
    args = parser.parse_args()
    if args.ack:
        if not ORDER_ID_RE.fullmatch(args.ack):
            parser.error("Invalid order ID")
        state = read_state()
        state[args.ack] = {"ack": True, "last_sent": state.get(args.ack, {}).get("last_sent", 0)}
        save_state(state)
        mirror_legacy_ack(args.ack)
        print("Acknowledged", args.ack)
        return
    if args.test:
        telegram("✅ HELIONYX: контроль заказов подключён. Тестовое уведомление.")
        print("Test Telegram notification sent")
        return
    state = read_state()
    shared = shared_acknowledgements()
    now = time.time()
    orders = pending_paid()
    known_ids = {row[0] for row in orders}
    # Garbage-collect entries for orders no longer in paid status after 30 days.
    for order_id in list(state):
        if order_id not in known_ids and now - state[order_id].get("last_sent", 0) > 30 * 86400:
            del state[order_id]
    sent = 0
    for order_id, created_at, amount in orders:
        record = state.get(order_id, {})
        if order_id in shared or record.get("ack") or now - record.get("last_sent", 0) < INTERVAL_SECONDS:
            continue
        try:
            telegram(
                "🚨 HELIONYX — ОПЛАЧЕННЫЙ ЗАКАЗ НЕ ВЗЯТ В РАБОТУ!\n"
                f"Заказ: {order_id}\nДата: {created_at}\nСумма: {amount} ₽\n"
                "Повторяем каждый час до подтверждения обработки. "
                "Проверьте заказ и СДЭК."
            )
        except Exception:
            print("Telegram unavailable; will retry on next run", file=sys.stderr)
            continue
        state[order_id] = {"ack": False, "last_sent": now}
        save_state(state)
        sent += 1
    save_state(state)
    print(f"Paid open orders: {len(orders)}; alerts sent: {sent}")


if __name__ == "__main__":
    main()
