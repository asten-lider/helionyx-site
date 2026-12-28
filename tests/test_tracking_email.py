import concurrent.futures
import smtplib
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch


SERVER = Path(__file__).resolve().parents[1] / "server"
with patch.object(sys, "path", [str(SERVER), *sys.path]):
    import tracking_email as tracking


NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
START = NOW - timedelta(days=1)
ORDER = "HNX-20261228-FIXTURE01"
NUMBER = "1234567890"


class TrackingEmailTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.orders = self.root / "orders.sqlite3"
        self.control = self.root / "control.sqlite3"
        self.state = self.root / "delivery.sqlite3"
        self.sender = tracking.address("tracking@example.invalid")
        self.send = Mock(return_value="sent")
        self.output = StringIO()
        redirect = redirect_stdout(self.output)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        with closing(sqlite3.connect(self.orders)) as db:
            db.execute("""CREATE TABLE orders (
                id TEXT PRIMARY KEY, email TEXT, status TEXT, paid_at TEXT, payment_id TEXT,
                created_at TEXT, cdek_number TEXT, cdek_uuid TEXT, cdek_status TEXT, cdek_error TEXT
            )""")
        with closing(sqlite3.connect(self.control)) as db:
            db.execute("CREATE TABLE test_orders (order_id TEXT PRIMARY KEY)")

    def add_order(self, **changes):
        fields = {
            "id": ORDER, "email": "buyer@example.invalid", "status": "paid",
            "paid_at": NOW.isoformat(), "payment_id": "fixture",
            "created_at": NOW.isoformat(), "cdek_number": NUMBER, "cdek_uuid": "fixture",
            "cdek_status": "created", "cdek_error": None,
        }
        fields.update(changes)
        with closing(sqlite3.connect(self.orders)) as db, db:
            db.execute("INSERT OR REPLACE INTO orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       tuple(fields.values()))

    def tick(self, now=NOW):
        tracking.deliver(self.state, self.orders, self.control, START, self.sender, self.send, now)

    def state_of(self):
        with closing(sqlite3.connect(self.state)) as db:
            return db.execute("SELECT state, attempts FROM tracking_delivery").fetchone()

    def test_waits_for_waybill_then_sends_only_once(self):
        self.add_order(cdek_number=None)
        self.tick()
        self.send.assert_not_called()
        self.add_order()
        self.tick()
        self.tick(NOW + timedelta(hours=1))
        self.send.assert_called_once()
        message, = self.send.call_args.args
        self.assertEqual(str(message["To"]), "buyer@example.invalid")
        self.assertIn(tracking.TRACKING_URL + NUMBER, message.get_content())
        self.assertIn(ORDER, message.get_content())
        self.assertEqual(self.state_of(), ("sent", 1))
        self.assertNotIn("buyer@example.invalid", self.output.getvalue())

    def test_skips_unpaid_old_and_test_orders_and_invalid_shipments(self):
        for changes in (
            {"status": "pending"}, {"status": "refunded"}, {"paid_at": None},
            {"created_at": (START - timedelta(seconds=1)).isoformat()},
            {"cdek_uuid": None}, {"cdek_status": "removed"},
            {"cdek_error": "carrier error"}, {"cdek_number": "1234<script>"},
        ):
            with self.subTest(changes=changes):
                self.add_order(**changes)
                self.tick()
                self.send.assert_not_called()
        self.add_order(status="fulfilled")
        with closing(sqlite3.connect(self.control)) as db, db:
            db.execute("INSERT INTO test_orders VALUES (?)", (ORDER,))
        self.tick()
        self.send.assert_not_called()

    def test_retry_preserves_message_identity_and_rechecks_order(self):
        self.add_order()
        self.send.side_effect = ["retry", "sent"]
        self.tick()
        self.tick(NOW + timedelta(minutes=1))
        self.tick(NOW + timedelta(minutes=5))
        self.assertEqual(self.send.call_count, 2)
        first, second = [call.args[0] for call in self.send.call_args_list]
        self.assertEqual(first["Message-ID"], second["Message-ID"])
        self.assertEqual(self.state_of(), ("sent", 2))

    def test_cancelled_order_with_pending_retry_is_not_sent(self):
        self.add_order()
        self.send.return_value = "retry"
        self.tick()
        self.add_order(status="canceled")
        self.tick(NOW + timedelta(hours=1))
        self.send.assert_called_once()

    def test_uncertain_acceptance_and_interrupted_sends_are_not_retried(self):
        self.add_order()
        self.send.return_value = "review"
        self.tick()
        self.tick(NOW + timedelta(days=1))
        self.send.assert_called_once()
        self.assertEqual(self.state_of(), ("review", 1))
        with closing(sqlite3.connect(self.state)) as db, db:
            db.execute("UPDATE tracking_delivery SET state='sending'")
        self.tick(NOW + timedelta(days=2))
        self.send.assert_called_once()

    def test_parallel_workers_send_once(self):
        self.tick()  # Initialize the database before parallel discovery.
        self.add_order()
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            list(pool.map(self.tick, [NOW, NOW]))
        self.send.assert_called_once()

    def test_malformed_recipient_does_not_reach_smtp(self):
        self.add_order(email="person@example.invalid\r\nBcc: other@example.invalid")
        self.tick()
        self.send.assert_not_called()
        self.assertEqual(self.state_of(), ("review", 1))

    def test_smtp_distinguishes_rejection_and_disconnect(self):
        for error, expected in (
            (smtplib.SMTPDataError(451, b"try later"), "retry"),
            (smtplib.SMTPRecipientsRefused({"fixture": (550, b"rejected")}), "review"),
            (smtplib.SMTPServerDisconnected(), "review"),
            (None, "sent"),
        ):
            with self.subTest(error=type(error)):
                with patch.object(tracking.smtplib, "SMTP_SSL") as smtp:
                    smtp.return_value.send_message.side_effect = error
                    self.assertEqual(tracking.send_smtp(Mock(), "example.invalid", 465, "user", "fake"),
                                     expected)
                    smtp.return_value.close.assert_called_once()

    def test_worker_is_disabled_without_configuration(self):
        with patch.dict(tracking.os.environ, {}, clear=True), patch.object(tracking, "deliver") as deliver:
            tracking.main()
            deliver.assert_not_called()


if __name__ == "__main__":
    unittest.main()
