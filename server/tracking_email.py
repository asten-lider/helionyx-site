#!/usr/bin/env python3
"""Send customer tracking emails from confirmed orders without modifying them."""

import hashlib
import os
import re
import smtplib
import sqlite3
import ssl
from contextlib import closing
from datetime import datetime, timezone
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from order_control import CDEK_LABELS, ORDER_ID


TRACKING_URL = "https://www.cdek.ru/ru/tracking/?order_id="
BATCH_SIZE = 5
MAX_ATTEMPTS = 5
ELIGIBLE = f"""
    o.status IN ('paid', 'fulfilled') AND o.payment_id <> ''
    AND julianday(o.paid_at) IS NOT NULL
    AND julianday(o.created_at) >= julianday(?)
    AND o.cdek_uuid <> '' AND COALESCE(o.cdek_error, '') = ''
    AND length(o.cdek_number) BETWEEN 6 AND 20
    AND o.cdek_number NOT GLOB '*[^0-9]*'
    AND o.cdek_status IN ({','.join('?' for _ in CDEK_LABELS)})
    AND NOT EXISTS (SELECT 1 FROM control.test_orders t WHERE t.order_id = o.id)
"""


def address(value):
    if not value or not value.isascii() or any(char.isspace() for char in value):
        raise ValueError("Invalid email address")
    try:
        parsed = Address(addr_spec=value)
    except HeaderParseError:
        raise ValueError("Invalid email address") from None
    if not parsed.username or not parsed.domain:
        raise ValueError("Invalid email address")
    return parsed


def tracking_message(sender, recipient, order_id, number, now):
    if not ORDER_ID.fullmatch(order_id) or not re.fullmatch(r"[0-9]{6,20}", number):
        raise ValueError("Invalid order or tracking number")
    message = EmailMessage()
    message["From"] = Address("HELIONYX", sender.username, sender.domain)
    message["To"] = recipient
    message["Subject"] = f"HELIONYX — накладная СДЭК для заказа {order_id}"
    message["Date"] = format_datetime(now)
    message_key = hashlib.sha256(f"{order_id}/{number}".encode("ascii")).hexdigest()
    message["Message-ID"] = f"<tracking.{message_key}@helionyx.pro>"
    message.set_content(
        f"Здравствуйте!\n\nДля заказа HELIONYX {order_id} оформлена накладная СДЭК.\n"
        f"Номер накладной: {number}\n"
        f"Отследить посылку: {TRACKING_URL}{number}\n\n"
        "Движение посылки появится в отслеживании после её приёмки СДЭК.\n"
        "Если у вас есть вопрос о заказе, свяжитесь с нами: https://helionyx.pro/contacts/\n"
    )
    return message


def send_smtp(message, host, port, username, password):
    """Return sent, retry for a known rejection, or review for uncertain acceptance."""
    try:
        client = smtplib.SMTP_SSL(host, port, timeout=10, context=ssl.create_default_context())
    except (OSError, smtplib.SMTPException):
        return "retry"
    try:
        try:
            client.login(username, password)
        except (OSError, smtplib.SMTPException):
            return "retry"
        try:
            client.send_message(message)
        except smtplib.SMTPRecipientsRefused as exc:
            code, _ = next(iter(exc.recipients.values()))
            return "retry" if 400 <= code < 500 else "review"
        except smtplib.SMTPResponseException as exc:
            return "retry" if 400 <= exc.smtp_code < 500 else "review"
        except (OSError, smtplib.SMTPException):
            # SMTP may have accepted DATA before the connection was lost.
            return "review"
        return "sent"
    finally:
        client.close()


def deliver(state_path, orders_path, control_path, start_at, sender, send, now):
    current = int(now.timestamp())
    eligibility = (start_at.isoformat(), *CDEK_LABELS)
    with closing(sqlite3.connect(state_path, timeout=10, uri=True)) as db:
        db.execute("PRAGMA main.journal_mode=WAL")
        for schema, path in (("orders_db", orders_path), ("control", control_path)):
            db.execute(f"ATTACH DATABASE ? AS {schema}", (Path(path).resolve().as_uri() + "?mode=ro",))
        db.execute("""CREATE TABLE IF NOT EXISTS tracking_delivery (
            order_id TEXT NOT NULL, number TEXT NOT NULL, state TEXT NOT NULL,
            attempts INTEGER NOT NULL, updated_at INTEGER NOT NULL, retry_at INTEGER NOT NULL,
            PRIMARY KEY (order_id, number)
        )""")
        candidates = db.execute(f"""
            SELECT o.id, o.cdek_number FROM orders_db.orders o
            LEFT JOIN tracking_delivery d ON d.order_id=o.id AND d.number=o.cdek_number
            WHERE {ELIGIBLE} AND (d.state IS NULL OR (d.state='retry' AND d.retry_at<=?))
            ORDER BY o.created_at, o.id LIMIT ?
        """, (*eligibility, current, BATCH_SIZE)).fetchall()
        for order_id, number in candidates:
            with db:
                claim = db.execute("""
                    INSERT INTO tracking_delivery VALUES (?, ?, 'sending', 1, ?, 0)
                    ON CONFLICT (order_id, number) DO UPDATE SET
                        state='sending', attempts=attempts+1, updated_at=excluded.updated_at
                    WHERE state='retry' AND retry_at<=excluded.updated_at
                    RETURNING attempts
                """, (order_id, number, current)).fetchone()
            if not claim:
                continue
            buyer = db.execute(f"""
                SELECT o.email FROM orders_db.orders o
                WHERE o.id=? AND o.cdek_number=? AND {ELIGIBLE}
            """, (order_id, number, *eligibility)).fetchone()
            if not buyer:
                with db:
                    db.execute("DELETE FROM tracking_delivery WHERE order_id=? AND number=?",
                               (order_id, number))
                continue

            attempts = claim[0]
            try:
                message = tracking_message(sender, address(buyer[0]), order_id, number, now)
            except ValueError:
                result = "review"
            else:
                result = send(message)
            if result == "retry" and attempts >= MAX_ATTEMPTS:
                result = "review"
            with db:
                db.execute("""UPDATE tracking_delivery SET state=?, updated_at=?, retry_at=?
                              WHERE order_id=? AND number=?""",
                           (result, current, current + 300 * 2 ** (attempts - 1), order_id, number))

        counts = dict(db.execute("SELECT state, count(*) FROM tracking_delivery GROUP BY state"))
    print("tracking_email " + " ".join(
        f"{status}={counts.get(status, 0)}" for status in ("sent", "retry", "review", "sending")
    ), flush=True)


def main():
    if os.environ.get("HELIONYX_TRACKING_ENABLED") != "1":
        return
    os.umask(0o077)
    try:
        start_at = datetime.fromisoformat(os.environ["HELIONYX_TRACKING_START_AT"])
        if start_at.tzinfo is None:
            raise ValueError
        sender = address(os.environ["HELIONYX_TRACKING_SMTP_FROM"])
        host = os.environ["HELIONYX_TRACKING_SMTP_HOST"]
        port = int(os.environ.get("HELIONYX_TRACKING_SMTP_PORT", "465"))
        username = os.environ["HELIONYX_TRACKING_SMTP_USER"]
        password = os.environ["HELIONYX_TRACKING_SMTP_PASSWORD"]
        if not host or not username or not password or not 1 <= port <= 65535:
            raise ValueError
    except (KeyError, ValueError):
        raise SystemExit("tracking_email configuration_invalid") from None
    deliver(
        "/var/lib/helionyx-tracking/delivery.sqlite3",
        "/var/lib/helionyx/orders.sqlite3",
        "/var/lib/helionyx/order-control.sqlite3",
        start_at, sender,
        lambda message: send_smtp(message, host, port, username, password),
        datetime.now(timezone.utc),
    )


if __name__ == "__main__":
    main()
