"""Order Control exercises real SQLite persistence with synthetic providers."""
import concurrent.futures
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch
from urllib.error import HTTPError


def module(name):
    path = Path(__file__).resolve().parents[1] / "server" / (name+".py")
    spec = importlib.util.spec_from_file_location("test_"+name,path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


app = module("app")
control = module("order_control")
OID = "HNX-20261223-TESTONLY"
NOW = datetime(2026,12,26,6,5,tzinfo=timezone.utc)
UUID = "00000000-0000-4000-8000-000000000001"


class Fixture(unittest.TestCase):
    def setUp(self):
        storage = tempfile.TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        self.root = Path(storage.name)
        db = patch.object(app,"DB_PATH",str(self.root/"orders.sqlite3"))
        db.start()
        self.addCleanup(db.stop)
        self.connections = []
        open_db = app.db_connect
        def connect():
            connection = open_db()
            self.connections.append(connection)
            return connection
        cp = patch.object(app,"db_connect",side_effect=connect)
        cp.start()
        self.addCleanup(cp.stop)
        def close_connections():
            for conn in self.connections:
                try:
                    conn.close()
                except sqlite3.ProgrammingError:
                    pass
        self.addCleanup(close_connections)
        self.bot = Mock(return_value={})
        self.ctrl = control.Control(app,self.root/"control.sqlite3","100",self.bot,self.root/"legacy.json")
        self.addCleanup(self.ctrl.state.close)
        self.details = {"items":[{"slug":"dyson-v11","title":"Dyson V11","quantity":1,"price":4990}],
                        "delivery":{"method":"cdek-pvz","pvz_code":"ABC1","city":"Test"}}
        with app.db_connect() as conn:
            conn.execute("""INSERT INTO orders(id,status,payment_id,amount,created_at,updated_at,
                         customer_name,phone,email,details_json) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                         (OID,"pending","payment-01",5316,NOW.isoformat(),NOW.isoformat(),
                          "Fixture Customer","79990000000","fixture@example.invalid",json.dumps(self.details)))
        self.payment = {"id":"payment-01","status":"succeeded","paid":True,"test":False,
                        "amount":{"value":"5316.00","currency":"RUB"},
                        "metadata":{"order_id":OID},"captured_at":(NOW-timedelta(days=1)).isoformat()}

    def change(self, sql, args=()):
        with app.db_connect() as conn:
            conn.execute(sql,args)

    def order(self):
        return self.ctrl.read_orders()[0]

    def enable_shipping(self):
        p = patch.object(app,"CDEK_ORDERS_READY",True)
        p.start()
        self.addCleanup(p.stop)
        auto = patch.object(app,"CDEK_AUTO_CREATE_ENABLED",True)
        auto.start()
        self.addCleanup(auto.stop)

    def test_no_return_and_no_webhook_reconciles(self):
        with patch.object(app,"yookassa_request",return_value=self.payment),              patch.object(app,"refresh_cdek_shipment",return_value=False):
            self.ctrl.tick(NOW)
        self.assertEqual(self.order()["status"],"paid")
        self.assertEqual(self.order()["paid_at"],self.payment["captured_at"])
        messages = self.ctrl.state.execute("SELECT event FROM outbox").fetchall()
        self.assertIn("no-waybill:"+OID,{r[0] for r in messages})
        self.assertIn("no-handoff:"+OID,{r[0] for r in messages})

    def test_repeat_callback_has_one_durable_shipment_claim(self):
        self.enable_shipping()
        with patch.object(app,"yookassa_request",return_value=self.payment),              patch.object(app,"refresh_cdek_shipment",return_value=False),              patch.object(app,"cdek_order_request",return_value={"entity":{"uuid":UUID}}) as carrier:
            app.verify_payment("payment-01")
            app.verify_payment("payment-01")
            self.assertEqual(carrier.call_count,1)
            payload = carrier.call_args.args[2]
            self.assertEqual(payload["delivery_recipient_cost"]["value"],0)
            self.assertEqual(payload["packages"][0]["items"][0]["payment"]["value"],0)
        with app.db_connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM order_notifications").fetchone()[0],1)

    def test_wrong_id_amount_currency_order_and_test_payment_fail(self):
        for field, value in [("id","other"),("amount",{"value":"5316","currency":"USD"}),
                             ("amount",{"value":"4990","currency":"RUB"}),("metadata",{"order_id":"wrong"}),
                             ("test",True)]:
            with self.subTest(field=field), patch.object(app,"yookassa_request",return_value=dict(self.payment,**{field:value})):
                with self.assertRaises(app.ApiError):
                    app.reconcile_payment("payment-01",ship=False)
                self.assertEqual(self.order()["status"],"pending")

    def test_cancel_and_cumulative_refund(self):
        with patch.object(app,"yookassa_request",return_value=dict(self.payment,status="canceled",paid=False)):
            app.reconcile_payment("payment-01")
        self.assertEqual(self.order()["status"],"canceled")
        for amount,status in [("326","partially_refunded"),("5316","refunded")]:
            refund = dict(self.payment,refunded_amount={"value":amount,"currency":"RUB"})
            with patch.object(app,"yookassa_request",return_value=refund),patch.object(app,"create_cdek_shipment_safely") as ship:
                app.reconcile_payment("payment-01")
                ship.assert_not_called()
            self.assertEqual(self.order()["status"],status)

    def test_lost_carrier_response_then_existing_link_no_second_create(self):
        self.enable_shipping()
        self.change("UPDATE orders SET status='paid'")
        with patch.object(app,"refresh_cdek_shipment",return_value=False),              patch.object(app,"cdek_order_request",side_effect=TimeoutError) as carrier:
            with self.assertRaises(TimeoutError):
                app.create_cdek_shipment(OID)
            self.assertEqual(self.order()["cdek_status"],"uncertain")
            with self.assertRaises(app.ApiError):
                app.create_cdek_shipment(OID)
            self.assertEqual(carrier.call_count,1)
        entity={"uuid":UUID,"number":OID,"cdek_number":123456,
                "statuses":[{"code":"CREATED","date_time":NOW.isoformat()}]}
        with patch.object(app,"get_token",return_value="fixture"),              patch.object(app,"urlopen",return_value=io.BytesIO(json.dumps({"entity":entity}).encode())),              patch.object(app,"cdek_order_request") as carrier:
            self.assertEqual(app.create_cdek_shipment(OID)["number"],"123456")
            carrier.assert_not_called()
        self.assertIsNone(self.order()["shipping_handoff_at"])

    def test_carrier_network_error_blocks_creation_without_poisoning_claim(self):
        self.enable_shipping()
        self.change("UPDATE orders SET status='paid'")
        with patch.object(app,"refresh_cdek_shipment",side_effect=TimeoutError),              patch.object(app,"cdek_order_request") as carrier:
            with self.assertRaises(TimeoutError):
                app.create_cdek_shipment(OID)
            carrier.assert_not_called()
        self.assertIsNone(self.order()["cdek_status"])

    def test_carrier_explicit_missing_vs_other_error(self):
        for code in ("v2_entity_not_found_im_number","other_error"):
            error = HTTPError("https://example.invalid",400,"fixture",{},io.BytesIO(
                json.dumps({"requests":[{"errors":[{"code":code}]}]}).encode()))
            with patch.object(app,"get_token",return_value="fixture"),patch.object(app,"urlopen",side_effect=error):
                if code=="other_error":
                    with self.assertRaises(app.ApiError):
                        app.refresh_cdek_shipment(OID)
                else:
                    self.assertFalse(app.refresh_cdek_shipment(OID))

    def test_database_claim_persists_restart(self):
        self.change("UPDATE orders SET status='paid'")
        self.assertTrue(app.claim_cdek_creation(OID))
        self.assertFalse(app.claim_cdek_creation(OID))
        self.assertEqual(self.order()["cdek_status"],"creating")

    def test_already_linked_shipment_refreshes_number(self):
        self.enable_shipping()
        self.change("UPDATE orders SET status='paid',cdek_uuid=?",(UUID,))
        ent={"uuid":UUID,"number":OID,"cdek_number":123456,
             "statuses":[{"code":"RECEIVED_AT_SHIPMENT_WAREHOUSE","date_time":NOW.isoformat()}]}
        with patch.object(app,"get_token",return_value="fixture"),              patch.object(app,"urlopen",return_value=io.BytesIO(json.dumps({"entity":ent}).encode())),              patch.object(app,"cdek_order_request") as carrier:
            self.assertEqual(app.create_cdek_shipment(OID)["number"],"123456")
            carrier.assert_not_called()
        self.assertEqual(self.order()["shipping_handoff_at"],NOW.isoformat())

    def add_member(self):
        with self.ctrl.state:
            self.ctrl.state.execute("INSERT INTO members VALUES('200')")

    def test_cdek_transit_and_handoff_remove_order_from_work_queue(self):
        paid_at = (NOW - timedelta(days=2)).isoformat()
        self.change("UPDATE orders SET status='paid', paid_at=?, cdek_number='123456'", (paid_at,))
        scenarios = [
            ("created", None, False),
            ("accepted", None, False),
            ("ready_for_shipment_in_transit_city", None, True),
            ("sent_to_recipient_city", None, True),
            ("unknown", paid_at, True),
        ]
        for status, handoff_at, handed_off in scenarios:
            with self.subTest(status=status):
                self.change("UPDATE orders SET cdek_status=?, shipping_handoff_at=?", (status, handoff_at))
                order = self.order()
                self.assertEqual(self.ctrl.select([order], "pending", NOW), [] if handed_off else [order])
                self.assertEqual(self.ctrl.select([order], "alerts", NOW), [] if handed_off else [order])
                self.assertEqual(self.ctrl.select([order], "shipping", NOW), [order])
                self.assertIn(f"Передача СДЭК не подтверждена: {int(not handed_off)}",
                              self.ctrl.stats([order], NOW))
                self.ctrl.card("100", order)
                _, card = self.bot.call_args.args
                expected = "передан в СДЭК" if handed_off else "не взят в работу"
                self.assertIn(f"Обработка: {expected}", card["text"])
                buttons = [b["text"] for row in card["reply_markup"]["inline_keyboard"] for b in row]
                self.assertEqual("Взять в работу" in buttons, not handed_off)
                if handed_off:
                    self.assertFalse(self.ctrl.claim(order, "100", NOW))
        self.assertIsNone(self.ctrl.assignment(OID))

    def test_russian_menu_buttons_match_text_commands(self):
        self.add_member()

        def send_text(chat, text):
            self.bot.reset_mock()
            self.ctrl.handle({"message": {
                "chat": {"id": chat, "type": "private"},
                "from": {"id": chat},
                "text": text,
            }}, NOW)
            return self.bot.call_args

        _, menu = send_text(200, "/help").args
        rows = menu["reply_markup"]["keyboard"]
        self.assertTrue(all(len(row) == 2 for row in rows))
        labels = [button["text"] for row in rows for button in row]
        self.assertEqual(labels, list(control.COMMANDS.values()))

        for command, label in control.COMMANDS.items():
            with self.subTest(command=command):
                self.assertIn(f"/{command} — {label}", menu["text"])
                self.assertEqual(send_text(200, label), send_text(200, f"/{command}"))
        self.assertIsNone(send_text(300, labels[0]))

    def test_telegram_block_for_one_preserves_other_and_retry_after_restart(self):
        self.add_member()
        self.ctrl.enqueue("test","Fixture",NOW)
        self.bot.side_effect = lambda method,data: (_ for _ in ()).throw(RuntimeError()) if data["chat_id"]=="100" else {}
        self.ctrl.drain(NOW)
        delivery = {row["chat"]:row["sent"] for row in self.ctrl.state.execute("SELECT chat,sent FROM outbox")}
        self.assertIsNone(delivery["100"])
        self.assertIsNotNone(delivery["200"])
        self.bot.reset_mock(side_effect=True)
        resumed = control.Control(app,self.root/"control.sqlite3","100",self.bot,self.root/"legacy.json")
        try:
            resumed.drain(NOW+timedelta(minutes=2))
            self.assertEqual(self.bot.call_count,1)
            self.assertEqual(self.bot.call_args.args[1]["chat_id"],"100")
        finally:
            resumed.state.close()

    def test_webhook_conflict_and_telegram_unavailable(self):
        self.bot.return_value = {"url":"https://example.invalid"}
        with self.assertRaisesRegex(RuntimeError,"webhook"):
            self.ctrl.poll(NOW)
        self.assertEqual(self.bot.call_count,1)
        self.add_member()
        self.ctrl.enqueue("test","Fixture",NOW)
        self.bot.side_effect = TimeoutError
        self.ctrl.drain(NOW)
        self.assertEqual(self.ctrl.state.execute("SELECT count(*) FROM outbox WHERE sent IS NULL").fetchone()[0],2)

    def message(self, chat,text):
        return {"message":{"chat":{"id":chat,"type":"private"},"from":{"id":chat},"text":text}}

    def test_unauthorized_and_enrollment_requires_owner_confirmation(self):
        with patch.object(self.ctrl,"read_orders",side_effect=AssertionError("private data read")):
            self.ctrl.handle(self.message(999,"/orders"),NOW)
        self.bot.assert_not_called()
        invite = self.ctrl.issue_invite(NOW)
        self.ctrl.handle(self.message(200,"/start "+invite),NOW)
        self.assertFalse(self.ctrl.authorized("200"))
        def approve(user):
            self.ctrl.handle({"callback_query":{"id":"fixture","from":{"id":user},
                "message":{"chat":{"id":user,"type":"private"}},"data":"en:200"}},NOW)
        approve(999)
        self.assertFalse(self.ctrl.authorized("200"))
        approve(100)
        self.assertTrue(self.ctrl.authorized("200"))

    def test_parallel_claim_has_one_owner_and_no_payment_changes(self):
        self.add_member()
        self.change("UPDATE orders SET status='paid'")
        order = dict(self.order())
        def attempt(chat):
            other = control.Control(app,self.root/"control.sqlite3","100",self.bot,self.root/"legacy.json")
            try:
                return other.claim(order,chat,NOW)
            finally:
                other.state.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(attempt,("100","200"))),1)
        self.assertEqual(self.order()["status"],"paid")

    def test_legacy_ack_is_preserved_and_prevents_second_assignment(self):
        legacy = self.root/"legacy.json"
        original = json.dumps({OID:{"ack":True,"last_sent":0}})
        legacy.write_text(original)
        self.change("UPDATE orders SET status='paid'")
        self.assertFalse(self.ctrl.claim(self.order(),"100",NOW))
        self.assertTrue(self.ctrl.assignment(OID))
        self.assertEqual(legacy.read_text(),original)

    def test_daily_is_once_and_test_order_excluded(self):
        self.add_member()
        with self.ctrl.state:
            self.ctrl.state.execute("INSERT INTO test_orders VALUES(?)",(OID,))
        with patch.object(app,"yookassa_request",return_value=self.payment),              patch.object(app,"refresh_cdek_shipment",return_value=False):
            self.ctrl.tick(NOW)
            self.ctrl.tick(NOW+timedelta(minutes=5))
        rows = self.ctrl.state.execute("SELECT event,body FROM outbox").fetchall()
        self.assertEqual(len(rows),2)
        self.assertTrue(all("Подтверждено оплат: 0, 0 ₽" in r["body"] for r in rows))
