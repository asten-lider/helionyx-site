#!/usr/bin/env python3
import base64
import hmac
import http.client
import socket
import ipaddress
import json
import math
import os
import re
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

CDEK_API = "https://api.cdek.ru"
CLIENT_ID = os.environ.get("CDEK_CLIENT_ID", "").strip()
CLIENT_SECRET = os.environ.get("CDEK_CLIENT_SECRET", "").strip()
HOST = os.environ.get("HELIONYX_API_HOST", "127.0.0.1")
PORT = int(os.environ.get("HELIONYX_API_PORT", "8787"))
PUBLIC_URL = os.environ.get("HELIONYX_PUBLIC_URL", "https://helionyx.pro").rstrip("/")
DB_PATH = os.environ.get("HELIONYX_DB_PATH", "").strip()
ADMIN_TOKEN = os.environ.get("HELIONYX_ADMIN_TOKEN", "").strip()
CDEK_SENDER_NAME = os.environ.get("CDEK_SENDER_NAME", "HELIONYX").strip() or "HELIONYX"
CDEK_SENDER_PHONE = re.sub(r"\D", "", os.environ.get("CDEK_SENDER_PHONE", ""))
CDEK_SHIPMENT_POINT = os.environ.get("CDEK_SHIPMENT_POINT", "VRN5").strip()
CDEK_AUTO_CREATE_ENABLED = os.environ.get("CDEK_AUTO_CREATE_ENABLED", "0") == "1"
CDEK_ORDERS_READY = bool(
    CLIENT_ID
    and CLIENT_SECRET
    and DB_PATH
    and len(CDEK_SENDER_PHONE) >= 11
    and CDEK_SHIPMENT_POINT
)

YOOKASSA_API = "https://api.yookassa.ru/v3"
YOOKASSA_SHOP_ID = os.environ.get("YOOKASSA_SHOP_ID", "").strip()
YOOKASSA_SECRET_KEY = os.environ.get("YOOKASSA_SECRET_KEY", "").strip()
YOOKASSA_PAYMENTS_ENABLED = os.environ.get("YOOKASSA_PAYMENTS_ENABLED", "0") == "1"
YOOKASSA_RECEIPTS_ENABLED = os.environ.get("YOOKASSA_RECEIPTS_ENABLED", "0") == "1"
YOOKASSA_VAT_CODE = int(os.environ.get("YOOKASSA_VAT_CODE", "1"))
YOOKASSA_PAYMENT_MODE = os.environ.get("YOOKASSA_PAYMENT_MODE", "full_prepayment").strip()
PAYMENTS_READY = bool(
    YOOKASSA_SHOP_ID
    and YOOKASSA_SECRET_KEY
    and YOOKASSA_PAYMENTS_ENABLED
    and YOOKASSA_RECEIPTS_ENABLED
    and DB_PATH
)

TELEGRAM_BOT_TOKEN = os.environ.get("HELIONYX_TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("HELIONYX_TELEGRAM_CHAT_ID", "").strip()
TELEGRAM_API_IP = os.environ.get("HELIONYX_TELEGRAM_API_IP", "").strip()
_notification_lock = threading.Lock()

PRODUCTS = {
    "dyson-v7": ("Аккумулятор для Dyson V7 / SV11", 3190),
    "dyson-v6": ("Аккумулятор для Dyson V6", 3090),
    "dyson-v11": ("Аккумулятор для Dyson V11", 4990),
    "dreame-5200": ("Аккумулятор для Dreame D9 / F9, 5200 мАч", 2590),
    "samsung-jet90": ("Аккумулятор VCA-SBT90 для Samsung Jet 75 / 90", 4790),
    "exvac-3200": ("Аккумулятор INR18650 M26-4S1P, 3200 мАч", 2090),
    "mop2-lite": ("Аккумулятор для Xiaomi Vacuum-Mop 2 Lite", 2090),
    "mop2-3200": ("Аккумулятор для Xiaomi Vacuum-Mop 2", 1990),
    "xiaomi-g1": ("Аккумулятор для Xiaomi Vacuum-Mop Essential G1", 2090),
    "samsung-jet60": ("Аккумулятор для Samsung Jet 60", 4490),
    "lg-a9": ("Аккумулятор для LG CordZero A9", 3390),
    "samsung-jet70": ("Аккумулятор VCA-SBT90E для Samsung Jet 70 / 90E", 4490),
    "dreame-6400": ("Аккумулятор для Dreame D9 / F9, 6400 мАч", 2890),
    "xiaomi-1c-5200": ("Аккумулятор для Xiaomi Vacuum-Mop 1C, 5200 мАч", 2790),
    "roborock-6400": ("Аккумулятор для Roborock S5 / S6 / S7, 6400 мАч", 2990),
    "xiaomi-mopp-3200": ("Аккумулятор для Xiaomi Vacuum-Mop P / 2S / S10 / S12", 2290),
    "xiaomi-1c-6400": ("Аккумулятор для Xiaomi Vacuum-Mop 1C, 6400 мАч", 2990),
}

SHIPPING_PROFILES = {
    "dyson-v7": {"sku": "BATDYSV7", "weight": 480, "length": 16, "width": 10, "height": 14},
    "dyson-v6": {"sku": "BATDYSV6", "weight": 440, "length": 15, "width": 11, "height": 9},
    "dyson-v11": {"sku": "BATDYSV11", "weight": 775, "length": 20, "width": 11, "height": 13},
    "dreame-5200": {"sku": "BAT1T5200", "weight": 400, "length": 18, "width": 6, "height": 6},
    "samsung-jet90": {"sku": "BATJET90", "weight": 470, "length": 16, "width": 10, "height": 5},
    "exvac-3200": {"sku": "BATEXVAC660", "weight": 220, "length": 10, "width": 5, "height": 5},
    "mop2-lite": {"sku": "BATMOP2LITE", "weight": 220, "length": 10, "width": 5, "height": 5},
    "mop2-3200": {"sku": "BATMOP2", "weight": 320, "length": 18, "width": 6, "height": 5},
    "xiaomi-g1": {"sku": "BAT1G3200", "weight": 220, "length": 10, "width": 5, "height": 5},
    "samsung-jet60": {"sku": "BATJET60", "weight": 450, "length": 16, "width": 10, "height": 5},
    "lg-a9": {"sku": "BATLGA9", "weight": 450, "length": 12, "width": 12, "height": 7},
    "samsung-jet70": {"sku": "BATJET70", "weight": 450, "length": 16, "width": 10, "height": 5},
    "dreame-6400": {"sku": "BAT1T6500", "weight": 430, "length": 18, "width": 6, "height": 6},
    "xiaomi-1c-5200": {"sku": "BAT1C5200", "weight": 450, "length": 18, "width": 6, "height": 6},
    "roborock-6400": {"sku": "BATRO6500", "weight": 485, "length": 18, "width": 6, "height": 6},
    "xiaomi-mopp-3200": {"sku": "BATMOPP", "weight": 300, "length": 18, "width": 6, "height": 6},
    "xiaomi-1c-6400": {"sku": "BAT1C6500", "weight": 485, "length": 18, "width": 6, "height": 6},
}

_token = {"value": "", "expires_at": 0.0}
_token_lock = threading.Lock()
_cdek_order_lock = threading.Lock()
_cache = {}
_cache_lock = threading.Lock()
_requests = defaultdict(deque)
_requests_lock = threading.Lock()


class ApiError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def cache_get(key):
    with _cache_lock:
        item = _cache.get(key)
        if not item or item["expires_at"] <= time.time():
            _cache.pop(key, None)
            return None
        return item["value"]


def cache_set(key, value, ttl=900):
    with _cache_lock:
        _cache[key] = {"value": value, "expires_at": time.time() + ttl}


def get_token():
    if not CLIENT_ID or not CLIENT_SECRET:
        raise ApiError("CDEK API is not configured", 503)

    with _token_lock:
        if _token["value"] and _token["expires_at"] > time.time() + 60:
            return _token["value"]

        body = urlencode({
            "grant_type": "client_credentials",
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
        }).encode("utf-8")
        request = Request(
            CDEK_API + "/v2/oauth/token",
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
                "User-Agent": "HELIONYX/1.0",
            },
        )
        try:
            with urlopen(request, timeout=12) as response:
                payload = json.load(response)
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
            raise ApiError("Не удалось авторизоваться в СДЭК") from error

        token = payload.get("access_token")
        if not token:
            raise ApiError("СДЭК не вернул токен авторизации")
        _token["value"] = token
        _token["expires_at"] = time.time() + int(payload.get("expires_in", 3600))
        return token


def cdek_get(path, params):
    url = CDEK_API + path + "?" + urlencode(params, doseq=True)
    request = Request(
        url,
        method="GET",
        headers={
            "Authorization": "Bearer " + get_token(),
            "Accept": "application/json",
            "User-Agent": "HELIONYX/1.0",
        },
    )
    try:
        with urlopen(request, timeout=15) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code == 401:
            with _token_lock:
                _token["value"] = ""
                _token["expires_at"] = 0
        raise ApiError("СДЭК временно не отвечает на запрос") from error
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
        raise ApiError("Не удалось получить данные СДЭК") from error



def search_cities(query):
    cache_key = "cities:" + query.casefold()
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    cities = cdek_get("/v2/location/cities", {
        "country_codes": "RU",
        "city": query,
        "size": 20,
    })
    if not isinstance(cities, list):
        raise ApiError("СДЭК вернул некорректный список населённых пунктов")

    results = []
    seen = set()
    for item in cities:
        code = item.get("code")
        name = item.get("city")
        if not code or not name or code in seen:
            continue
        seen.add(code)
        results.append({
            "code": code,
            "name": name,
            "region": item.get("region") or "",
            "sub_region": item.get("sub_region") or "",
            "postal_codes": item.get("postal_codes") or [],
        })

    cache_set(cache_key, results, 86400)
    return results

def resolve_city(city_name):
    cache_key = "city:" + city_name.casefold()
    cached = cache_get(cache_key)
    if cached:
        return cached

    cities = cdek_get("/v2/location/cities", {
        "country_codes": "RU",
        "city": city_name,
        "size": 20,
    })
    if not isinstance(cities, list) or not cities:
        raise ApiError("Город не найден в справочнике СДЭК", 404)

    normalized = city_name.casefold().replace("ё", "е")
    city = next(
        (
            item for item in cities
            if str(item.get("city", "")).casefold().replace("ё", "е") == normalized
        ),
        cities[0],
    )
    result = {
        "code": city.get("code"),
        "name": city.get("city"),
        "region": city.get("region"),
    }
    if not result["code"]:
        raise ApiError("У города отсутствует код СДЭК", 502)
    cache_set(cache_key, result, 86400)
    return result


def pickup_points(city_name="", city_code=None):
    if city_code is not None:
        try:
            normalized_code = int(city_code)
        except (TypeError, ValueError) as error:
            raise ApiError("Некорректный код населённого пункта СДЭК", 400) from error
        city = {"code": normalized_code, "name": city_name, "region": ""}
    else:
        city = resolve_city(city_name)

    cache_key = "pvz:" + str(city["code"])
    cached = cache_get(cache_key)
    if cached:
        return {"city": city, "points": cached}

    raw_points = cdek_get("/v2/deliverypoints", {
        "city_code": city["code"],
        "type": "ALL",
        "lang": "rus",
    })
    if not isinstance(raw_points, list):
        raise ApiError("СДЭК вернул некорректный список ПВЗ")

    points = []
    for point in raw_points:
        if not point.get("is_handout", True):
            continue
        location = point.get("location") or point.get("address") or {}
        address = (
            location.get("address_full")
            or location.get("address")
            or point.get("address")
            or ""
        )
        latitude = location.get("latitude")
        longitude = location.get("longitude")
        coordinates = point.get("coordinates") or {}
        if latitude is None:
            latitude = coordinates.get("latitude")
        if longitude is None:
            longitude = coordinates.get("longitude")
        points.append({
            "code": point.get("code"),
            "name": point.get("name") or "Пункт СДЭК",
            "address": address,
            "type": point.get("type") or "PVZ",
            "work_time": point.get("work_time") or "",
            "latitude": latitude,
            "longitude": longitude,
        })

    points.sort(key=lambda item: (item["address"] or "", item["code"] or ""))
    cache_set(cache_key, points, 1800)
    return {"city": city, "points": points}



def cdek_post(path, payload):
    request = Request(
        CDEK_API + path,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": "Bearer " + get_token(),
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "HELIONYX/1.0",
        },
    )
    try:
        with urlopen(request, timeout=20) as response:
            return json.load(response)
    except HTTPError as error:
        raise ApiError("СДЭК не смог рассчитать доставку") from error
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
        raise ApiError("Не удалось получить расчёт доставки СДЭК") from error


def cdek_order_request(method, path, payload=None):
    request = Request(
        CDEK_API + path,
        data=None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method=method,
        headers={
            "Authorization": "Bearer " + get_token(),
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "HELIONYX/1.0",
        },
    )
    try:
        with urlopen(request, timeout=25) as response:
            return json.load(response)
    except HTTPError as error:
        description = ""
        try:
            details = json.loads(error.read().decode("utf-8"))
            messages = []
            for request_item in details.get("requests", []):
                for issue in request_item.get("errors", []):
                    if issue.get("message"):
                        messages.append(str(issue["message"]))
            if not messages and details.get("message"):
                messages.append(str(details["message"]))
            description = ": " + "; ".join(messages[:3]) if messages else ""
        except Exception:
            description = ""
        raise ApiError("СДЭК отклонил создание накладной" + description, 502) from error
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
        raise ApiError("Не удалось связаться со СДЭК для создания накладной", 502) from error


def build_shipping_package(items):
    if not isinstance(items, list) or not items:
        raise ApiError("Корзина пуста", 400)

    total_quantity = 0
    weight = 0
    length = 0
    width = 0
    height = 0
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise ApiError("Некорректный состав заказа", 400)
        slug = str(item.get("slug") or "")
        if slug in seen or slug not in SHIPPING_PROFILES:
            raise ApiError("Для товара не настроена упаковка", 400)
        seen.add(slug)
        try:
            quantity = int(item.get("quantity"))
        except (TypeError, ValueError) as error:
            raise ApiError("Некорректное количество товара", 400) from error
        if quantity < 1 or quantity > 5:
            raise ApiError("Некорректное количество товара", 400)
        profile = SHIPPING_PROFILES[slug]
        total_quantity += quantity
        weight += profile["weight"] * quantity
        length = max(length, profile["length"])
        width = max(width, profile["width"])
        height += profile["height"] * quantity

    if total_quantity > 10:
        raise ApiError("Для крупного заказа свяжитесь с нами", 400)
    return {
        "weight": weight,
        "length": length,
        "width": width,
        "height": height,
    }


def delivery_quote(city_code, delivery_method, items):
    try:
        city_code = int(city_code)
    except (TypeError, ValueError) as error:
        raise ApiError("Некорректные данные для расчёта доставки", 400) from error
    if city_code <= 0:
        raise ApiError("Некорректные данные для расчёта доставки", 400)
    if delivery_method not in ("cdek-pvz", "cdek-courier"):
        raise ApiError("Выберите способ доставки СДЭК", 400)

    package = build_shipping_package(items)
    sender = resolve_city("Воронеж")
    tariff_code = 136 if delivery_method == "cdek-pvz" else 137
    result = cdek_post("/v2/calculator/tariff", {
        "type": 1,
        "tariff_code": tariff_code,
        "from_location": {"code": sender["code"]},
        "to_location": {"code": city_code},
        "packages": [package],
    })
    raw_sum = result.get("total_sum") or result.get("delivery_sum")
    if raw_sum is None:
        raise ApiError("СДЭК не вернул стоимость доставки")
    amount = int(math.ceil(float(raw_sum)))
    if amount <= 0 or amount > 50000:
        raise ApiError("Получена некорректная стоимость доставки")
    return {
        "amount": amount,
        "tariff_code": tariff_code,
        "period_min": result.get("period_min"),
        "period_max": result.get("period_max"),
        "package": package,
    }


def normalize_phone(value):
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) == 10:
        digits = "7" + digits
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    if len(digits) < 11 or len(digits) > 15:
        raise ApiError("Проверьте номер телефона", 400)
    return digits


def validate_email(value):
    email = str(value or "").strip().lower()
    if len(email) > 120 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ApiError("Проверьте email для чека", 400)
    return email


def validate_text(value, name, minimum, maximum):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) < minimum or len(text) > maximum:
        raise ApiError("Проверьте поле «%s»" % name, 400)
    return text


def validate_order(payload):
    raw_items = payload.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise ApiError("Корзина пуста", 400)

    items = []
    total_quantity = 0
    goods_total = 0
    seen = set()
    for raw in raw_items:
        if not isinstance(raw, dict):
            raise ApiError("Некорректный состав заказа", 400)
        slug = str(raw.get("slug") or "")
        if slug in seen or slug not in PRODUCTS:
            raise ApiError("В корзине найден неизвестный товар", 400)
        seen.add(slug)
        try:
            quantity = int(raw.get("quantity"))
        except (TypeError, ValueError) as error:
            raise ApiError("Некорректное количество товара", 400) from error
        if quantity < 1 or quantity > 5:
            raise ApiError("Можно заказать от 1 до 5 единиц одной модели", 400)
        title, price = PRODUCTS[slug]
        items.append({"slug": slug, "title": title, "price": price, "quantity": quantity})
        total_quantity += quantity
        goods_total += price * quantity

    if total_quantity > 10 or goods_total > 200000:
        raise ApiError("Для крупного заказа свяжитесь с нами", 400)

    delivery_method = str(payload.get("deliveryMethod") or "")
    city_code = str(payload.get("cdekCityCode") or "").strip()
    city_name = validate_text(payload.get("deliveryCity"), "город", 2, 120)
    delivery = {
        "method": delivery_method,
        "city_code": city_code,
        "city": city_name,
    }
    if delivery_method == "cdek-pvz":
        delivery["pvz"] = validate_text(payload.get("cdekPvz"), "ПВЗ", 3, 180)
        pvz_match = re.match(r"^([A-Z0-9-]+)\s+[—-]\s+", delivery["pvz"], re.IGNORECASE)
        if not pvz_match:
            raise ApiError("Выберите пункт выдачи из списка СДЭК", 400)
        delivery["pvz_code"] = pvz_match.group(1).upper()
        delivery["address"] = ""
    elif delivery_method == "cdek-courier":
        delivery["address"] = validate_text(payload.get("deliveryAddress"), "адрес", 5, 240)
        delivery["pvz"] = ""
        delivery["pvz_code"] = ""
    else:
        raise ApiError("Выберите способ доставки", 400)

    customer = {
        "name": validate_text(payload.get("customerName"), "ФИО", 5, 120),
        "phone": normalize_phone(payload.get("phone")),
        "email": validate_email(payload.get("email")),
        "vacuum_model": re.sub(r"\s+", " ", str(payload.get("vacuumModel") or "")).strip()[:120],
    }
    quote = delivery_quote(city_code, delivery_method, items)
    return {
        "items": items,
        "total_quantity": total_quantity,
        "goods_total": goods_total,
        "delivery": delivery,
        "delivery_quote": quote,
        "total": goods_total + quote["amount"],
        "customer": customer,
    }


def db_connect():
    if not DB_PATH:
        raise ApiError("Хранилище заказов не настроено", 503)
    directory = os.path.dirname(DB_PATH)
    if directory:
        os.makedirs(directory, mode=0o750, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            status TEXT NOT NULL,
            payment_id TEXT,
            amount INTEGER NOT NULL,
            customer_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            email TEXT NOT NULL,
            details_json TEXT NOT NULL,
            settlement_receipt_id TEXT,
            fulfilled_at TEXT,
            cdek_uuid TEXT,
            cdek_number TEXT,
            cdek_status TEXT,
            cdek_error TEXT,
            cdek_created_at TEXT
        )
    """)
    columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(orders)").fetchall()
    }
    if "settlement_receipt_id" not in columns:
        connection.execute("ALTER TABLE orders ADD COLUMN settlement_receipt_id TEXT")
    if "fulfilled_at" not in columns:
        connection.execute("ALTER TABLE orders ADD COLUMN fulfilled_at TEXT")
    for column_name in ("cdek_uuid", "cdek_number", "cdek_status", "cdek_error", "cdek_created_at"):
        if column_name not in columns:
            connection.execute("ALTER TABLE orders ADD COLUMN %s TEXT" % column_name)
    for name in ("paid_at", "shipping_checked_at", "shipping_handoff_at"):
        if name not in columns:
            try:
                connection.execute("ALTER TABLE orders ADD COLUMN " + name + " TEXT")
            except sqlite3.OperationalError:
                if name not in {row["name"] for row in connection.execute("PRAGMA table_info(orders)")}:
                    raise
    connection.execute("""CREATE TABLE IF NOT EXISTS order_notifications (
        order_id TEXT PRIMARY KEY,
        sent_at TEXT,
        attempts INTEGER NOT NULL DEFAULT 0,
        next_attempt_at REAL NOT NULL DEFAULT 0
    )""")
    notification_columns = {row["name"] for row in connection.execute(
        "PRAGMA table_info(order_notifications)"
    )}
    if "attempts" not in notification_columns:
        connection.execute("ALTER TABLE order_notifications ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")
    if "next_attempt_at" not in notification_columns:
        connection.execute("ALTER TABLE order_notifications ADD COLUMN next_attempt_at REAL NOT NULL DEFAULT 0")
    connection.commit()
    try:
        os.chmod(DB_PATH, 0o600)
    except OSError:
        pass
    return connection



def archive_connect():
    """Keep correspondence in the private VPS SQLite database, never the site tree."""
    connection = db_connect()
    connection.execute("""CREATE TABLE IF NOT EXISTS private_deal_archives (
        deal_id TEXT PRIMARY KEY,
        archive_json TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""")
    connection.commit()
    return connection


def read_deal_archive():
    with archive_connect() as connection:
        row = connection.execute("SELECT archive_json, updated_at FROM private_deal_archives WHERE deal_id = ?", ("pittar-001",)).fetchone()
        return {"archive": json.loads(row["archive_json"]), "updated_at": row["updated_at"]} if row else {"archive": None, "updated_at": None}


def write_deal_archive(payload):
    if not isinstance(payload.get("events"), list) or not isinstance(payload.get("messages"), list):
        raise ApiError("Архив должен содержать массивы events и messages", 400)
    if len(payload["events"]) > 1000 or len(payload["messages"]) > 2000:
        raise ApiError("Превышено число записей", 400)
    archive = {"events": payload["events"], "messages": payload["messages"], "documents": payload.get("documents", [])}
    if not isinstance(archive["documents"], list) or len(archive["documents"]) > 2000:
        raise ApiError("Некорректный список документов", 400)
    if any(not isinstance(item, dict) for group in archive.values() for item in group):
        raise ApiError("Записи архива должны быть объектами", 400)
    stamp = datetime.now(timezone.utc).isoformat()
    with archive_connect() as connection:
        connection.execute("""INSERT INTO private_deal_archives (deal_id, archive_json, updated_at)
            VALUES (?, ?, ?) ON CONFLICT(deal_id) DO UPDATE SET archive_json=excluded.archive_json,
            updated_at=excluded.updated_at""", ("pittar-001", json.dumps(archive, ensure_ascii=False), stamp))
        connection.commit()
    return stamp

def new_order_id():
    return "HNX-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:12].upper()


def insert_order(order_id, order):
    now = datetime.now(timezone.utc).isoformat()
    with db_connect() as connection:
        connection.execute(
            """INSERT INTO orders
               (id, created_at, updated_at, status, amount, customer_name, phone, email, details_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                order_id,
                now,
                now,
                "creating_payment",
                order["total"],
                order["customer"]["name"],
                order["customer"]["phone"],
                order["customer"]["email"],
                json.dumps(order, ensure_ascii=False, separators=(",", ":")),
            ),
        )
        connection.commit()


def update_order(order_id, status, payment_id=None):
    now = datetime.now(timezone.utc).isoformat()
    with db_connect() as connection:
        connection.execute(
            """UPDATE orders
               SET status = ?, payment_id = COALESCE(?, payment_id), updated_at = ?
               WHERE id = ?
                 AND NOT (
                   status IN ('fulfilled', 'refunded', 'partially_refunded')
                   AND ? IN ('paid', 'pending', 'canceled', 'payment_error')
                 )""",
            (status, payment_id, now, order_id, status),
        )
        connection.commit()


def get_order(order_id):
    with db_connect() as connection:
        return connection.execute(
            "SELECT id, status, payment_id, amount, created_at FROM orders WHERE id = ?",
            (order_id,),
        ).fetchone()


def get_order_by_payment_id(payment_id):
    with db_connect() as connection:
        return connection.execute(
            "SELECT id, status, payment_id, amount, created_at FROM orders WHERE payment_id = ?",
            (payment_id,),
        ).fetchone()


def get_order_details(order_id):
    with db_connect() as connection:
        return connection.execute(
            """SELECT id, status, payment_id, amount, customer_name, phone, email,
                      details_json, created_at, settlement_receipt_id, fulfilled_at,
                      cdek_uuid, cdek_number, cdek_status, cdek_error, cdek_created_at
               FROM orders WHERE id = ?""",
            (order_id,),
        ).fetchone()


def list_recent_orders(limit=100):
    with db_connect() as connection:
        return connection.execute(
            """SELECT id, status, payment_id, amount, customer_name, phone, email,
                      details_json, created_at, settlement_receipt_id, fulfilled_at,
                      cdek_uuid, cdek_number, cdek_status, cdek_error, cdek_created_at
               FROM orders ORDER BY created_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()


def mark_order_fulfilled(order_id, receipt_id):
    now = datetime.now(timezone.utc).isoformat()
    with db_connect() as connection:
        connection.execute(
            """UPDATE orders
               SET status = ?, settlement_receipt_id = ?, fulfilled_at = ?, updated_at = ?
               WHERE id = ?""",
            ("fulfilled", receipt_id, now, now, order_id),
        )
        connection.commit()


def save_cdek_state(order_id, status, cdek_uuid=None, cdek_number=None, error_message=None):
    now = datetime.now(timezone.utc).isoformat()
    with db_connect() as connection:
        connection.execute(
            """UPDATE orders
               SET cdek_status = ?,
                   cdek_uuid = COALESCE(?, cdek_uuid),
                   cdek_number = COALESCE(?, cdek_number),
                   cdek_error = ?,
                   cdek_created_at = CASE
                       WHEN ? IS NOT NULL THEN COALESCE(cdek_created_at, ?)
                       ELSE cdek_created_at
                   END,
                   updated_at = ?
               WHERE id = ?""",
            (
                status,
                cdek_uuid,
                cdek_number,
                error_message,
                cdek_uuid,
                now,
                now,
                order_id,
            ),
        )
        connection.commit()


def cdek_result(row):
    return {
        "uuid": row["cdek_uuid"],
        "number": row["cdek_number"],
        "status": row["cdek_status"],
        "error": row["cdek_error"],
        "created_at": row["cdek_created_at"],
    }


def refresh_cdek_shipment(order_id):
    """Look up an existing shipment. Only the documented missing-order code means absent."""
    row = get_order_details(order_id)
    if not row:
        raise ApiError("Заказ не найден", 404)
    suffix = "/" + row["cdek_uuid"] if row["cdek_uuid"] else "?" + urlencode({"im_number": order_id})
    request = Request(CDEK_API + "/v2/orders" + suffix,
                      headers={"Authorization": "Bearer " + get_token(), "Accept": "application/json"})
    try:
        with urlopen(request, timeout=15) as response:
            data = json.load(response)
    except HTTPError as error:
        if error.code not in (400, 404) or row["cdek_uuid"]:
            raise ApiError("Не удалось однозначно проверить отправление", 502) from None
        data = json.load(error)
        codes = {item.get("code") for req in data.get("requests", []) for item in req.get("errors", [])}
        if not data.get("entity") and codes == {"v2_entity_not_found_im_number"}:
            return False
        raise ApiError("Не удалось однозначно проверить отправление", 502) from None
    entity = data.get("entity") or {}
    if any(entry.get("errors") for entry in data.get("requests",[])):
        raise ApiError("СДЭК вернул ошибки проверки отправления", 502)
    identifier = str(entity.get("uuid") or "")
    if not identifier or entity.get("number") != order_id or (row["cdek_uuid"] and identifier != row["cdek_uuid"]):
        raise ApiError("СДЭК вернул несогласованную запись заказа", 502)
    statuses = entity.get("statuses") or []
    latest = max(statuses, key=lambda item: item.get("date_time") or "", default={})
    status = str(latest.get("code") or "accepted").lower()
    number = entity.get("cdek_number") or None
    handoff_codes = {"RECEIVED_AT_SHIPMENT_WAREHOUSE", "ACCEPTED_AT_SENDER_WAREHOUSE",
                     "READY_FOR_SHIPMENT_IN_SENDER_CITY", "TAKEN_BY_COURIER", "DELIVERED"}
    handoffs = [item["date_time"] for item in statuses
                if item.get("code") in handoff_codes and item.get("date_time")]
    now = datetime.now(timezone.utc).isoformat()
    with db_connect() as conn:
        result = conn.execute("""UPDATE orders SET cdek_uuid=?, cdek_number=COALESCE(?, cdek_number),
                      cdek_status=?, cdek_error=NULL, shipping_checked_at=?,
                      shipping_handoff_at=COALESCE(shipping_handoff_at, ?)
                      WHERE id=? AND (cdek_uuid IS NULL OR cdek_uuid=?)
                      AND (cdek_number IS NULL OR ? IS NULL OR cdek_number=?)""",
                      (identifier, str(number) if number else None, status, now,
                       min(handoffs) if handoffs else None, order_id, identifier, number, number))
        if result.rowcount != 1:
            raise ApiError("Связь отправления изменилась", 409)
    return True


def claim_cdek_creation(order_id):
    """Durable, single-winner claim shared by webhook, worker, and admin."""
    with db_connect() as conn:
        result = conn.execute("""UPDATE orders SET cdek_status='creating', cdek_error=NULL
                  WHERE id=? AND status='paid' AND cdek_uuid IS NULL AND cdek_number IS NULL
                  AND COALESCE(cdek_status,'')='' AND COALESCE(cdek_error,'')=''""", (order_id,))
        return result.rowcount == 1


def create_cdek_shipment(order_id):
    if not CDEK_ORDERS_READY:
        raise ApiError("Создание накладных СДЭК ещё не настроено", 503)

    with _cdek_order_lock:
        row = get_order_details(order_id)
        if not row:
            raise ApiError("Заказ не найден", 404)
        if row["status"] not in ("paid", "fulfilled"):
            raise ApiError("Накладную можно создать только для оплаченного заказа", 409)
        if refresh_cdek_shipment(order_id):
            return cdek_result(get_order_details(order_id))
        if any(row[key] for key in ("cdek_uuid", "cdek_number", "cdek_status", "cdek_error")):
            raise ApiError("Предыдущая попытка требует сверки в СДЭК", 409)

        details = json.loads(row["details_json"])
        delivery = details.get("delivery") or {}
        package = build_shipping_package(details.get("items") or [])
        cdek_items = []
        for item in details.get("items") or []:
            profile = SHIPPING_PROFILES[item["slug"]]
            cdek_items.append({
                "name": item["title"][:255],
                "ware_key": profile["sku"],
                "payment": {"value": 0},
                "cost": item["price"],
                "weight": profile["weight"],
                "amount": item["quantity"],
            })

        payload = {
            "type": 1,
            "number": order_id,
            "tariff_code": 136 if delivery.get("method") == "cdek-pvz" else 137,
            "shipment_point": CDEK_SHIPMENT_POINT,
            "delivery_recipient_cost": {"value": 0},
            "comment": "Литий-ионный аккумулятор. UN38.3. Только наземная перевозка.",
            # For internet-store orders, omit sender so CDEK uses the
            # contractual sender's legal details instead of a third party.
            "recipient": {
                "name": row["customer_name"],
                "email": row["email"],
                "phones": [{"number": "+" + row["phone"]}],
            },
            "packages": [{
                "number": "1",
                "weight": package["weight"],
                "length": package["length"],
                "width": package["width"],
                "height": package["height"],
                "comment": "Аккумуляторы HELIONYX",
                "items": cdek_items,
            }],
        }
        if delivery.get("method") == "cdek-pvz":
            if not delivery.get("pvz_code"):
                raise ApiError("В заказе отсутствует код пункта выдачи СДЭК", 400)
            payload["delivery_point"] = delivery["pvz_code"]
        else:
            payload["to_location"] = {
                "code": int(delivery["city_code"]),
                "address": delivery["address"],
            }

        if not claim_cdek_creation(order_id):
            raise ApiError("Заказ уже обработан или требует сверки", 409)
        try:
            response = cdek_order_request("POST", "/v2/orders", payload)
            entity = response.get("entity") or {}
            cdek_uuid = str(entity.get("uuid") or "")
            cdek_number = str(entity.get("cdek_number") or "")
            request_state = ""
            requests = response.get("requests") or []
            if requests:
                request_state = str(requests[0].get("state") or "")
            if not cdek_uuid:
                raise ApiError("СДЭК не вернул идентификатор накладной")
            save_cdek_state(
                order_id,
                request_state.lower() or "accepted",
                cdek_uuid,
                cdek_number or None,
            )
        except Exception as error:
            save_cdek_state(order_id, "uncertain", error_message="Проверить прежнюю заявку в СДЭК")
            raise

        return cdek_result(get_order_details(order_id))


def create_cdek_shipment_safely(order_id):
    if not CDEK_AUTO_CREATE_ENABLED or not CDEK_ORDERS_READY:
        return
    try:
        create_cdek_shipment(order_id)
    except Exception as error:
        print("CDEK order error for %s: %s" % (order_id, type(error).__name__), flush=True)


def yookassa_request(method, path, payload=None, idempotence_key=None):
    credentials = base64.b64encode(
        ("%s:%s" % (YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY)).encode("utf-8")
    ).decode("ascii")
    headers = {
        "Authorization": "Basic " + credentials,
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "HELIONYX/1.0",
    }
    if idempotence_key:
        headers["Idempotence-Key"] = idempotence_key
    request = Request(
        YOOKASSA_API + path,
        data=None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method=method,
        headers=headers,
    )
    try:
        with urlopen(request, timeout=20) as response:
            return json.load(response)
    except HTTPError as error:
        try:
            details = json.load(error)
            description = details.get("description") or details.get("code")
        except Exception:
            description = None
        raise ApiError(
            "ЮKassa отклонила запрос%s" % (": " + description if description else ""),
            502,
        ) from error
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
        raise ApiError("Не удалось связаться с ЮKassa") from error


def receipt_items(order, payment_mode=None):
    items = []
    payment_mode = payment_mode or YOOKASSA_PAYMENT_MODE
    for item in order["items"]:
        items.append({
            "description": item["title"][:128],
            "quantity": float(item["quantity"]),
            "amount": {"value": "%.2f" % item["price"], "currency": "RUB"},
            "vat_code": YOOKASSA_VAT_CODE,
            "payment_mode": payment_mode,
            "payment_subject": "commodity",
            "measure": "piece",
        })
    items.append({
        "description": "Доставка СДЭК",
        "quantity": 1.0,
        "amount": {"value": "%.2f" % order["delivery_quote"]["amount"], "currency": "RUB"},
        "vat_code": YOOKASSA_VAT_CODE,
        "payment_mode": payment_mode,
        "payment_subject": "service",
        "measure": "piece",
    })
    return items


def create_yookassa_payment(order_id, order):
    payload = {
        "amount": {"value": "%.2f" % order["total"], "currency": "RUB"},
        "capture": True,
        "payment_method_data": {"type": "sbp"},
        "confirmation": {
            "type": "redirect",
            "return_url": PUBLIC_URL + "/payment-result/?order=" + order_id,
        },
        "description": "Заказ HELIONYX " + order_id,
        "metadata": {"order_id": order_id},
        "receipt": {
            "customer": {
                "full_name": order["customer"]["name"],
                "email": order["customer"]["email"],
                "phone": order["customer"]["phone"],
            },
            "items": receipt_items(order),
            "internet": True,
            "timezone": 2,
        },
    }
    payment = yookassa_request(
        "POST",
        "/payments",
        payload,
        idempotence_key=uuid.uuid4().hex,
    )
    confirmation_url = (payment.get("confirmation") or {}).get("confirmation_url")
    payment_id = payment.get("id")
    if not payment_id or not confirmation_url:
        raise ApiError("ЮKassa не вернула ссылку на оплату")
    return payment_id, confirmation_url


def create_settlement_receipt(order):
    if not order["payment_id"]:
        raise ApiError("У заказа отсутствует идентификатор платежа", 400)
    if order["settlement_receipt_id"]:
        return order["settlement_receipt_id"], "succeeded"
    if order["status"] != "paid":
        raise ApiError("Второй чек можно сформировать только для оплаченного заказа", 409)

    details = json.loads(order["details_json"])
    payload = {
        "customer": {
            "full_name": order["customer_name"],
            "email": order["email"],
            "phone": order["phone"],
        },
        "payment_id": order["payment_id"],
        "type": "payment",
        "send": True,
        "items": receipt_items(details, "full_payment"),
        "internet": True,
        "timezone": 2,
        "settlements": [{
            "type": "prepayment",
            "amount": {"value": "%.2f" % order["amount"], "currency": "RUB"},
        }],
    }
    receipt = yookassa_request(
        "POST",
        "/receipts",
        payload,
        idempotence_key=uuid.uuid5(
            uuid.NAMESPACE_URL,
            "https://helionyx.pro/receipts/settlement/" + order["id"],
        ).hex,
    )
    receipt_id = str(receipt.get("id") or "")
    status = str(receipt.get("status") or "")
    if not receipt_id:
        raise ApiError("ЮKassa не вернула номер второго чека")
    mark_order_fulfilled(order["id"], receipt_id)
    return receipt_id, status


def deliver_paid_order_notification(order_id):
    """Attempt a queued message; failures remain queued for retry."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return False
    with _notification_lock:
        try:
            with db_connect() as connection:
                # Prevent two threads delivering the same queued item concurrently.
                now = time.time()
                cursor = connection.execute(
                    """UPDATE order_notifications
                       SET next_attempt_at = ?
                       WHERE order_id = ? AND sent_at IS NULL AND next_attempt_at <= ?""",
                    (now + 30, order_id, now),
                )
                connection.commit()
                if cursor.rowcount != 1:
                    return False
            order = get_order_details(order_id)
            if not order or order["status"] not in ("paid", "fulfilled"):
                return False
            details = json.loads(order["details_json"])
            lines = [
                "✅ HELIONYX — оплачен заказ",
                "Номер: " + order_id,
                "Сумма: " + str(order["amount"]) + " ₽",
                "Товары:",
            ]
            lines.extend(
                "• " + str(item.get("title", "")) + " × " + str(item.get("quantity", 1))
                for item in (details.get("items") or [])
            )
            lines.append("Проверь заказ в защищённой админке.")
            payload = urlencode({"chat_id": TELEGRAM_CHAT_ID, "text": "\n".join(lines)}).encode("utf-8")
            if TELEGRAM_API_IP:
                # Connect to the explicitly configured IP while preserving
                # api.telegram.org for TLS certificate verification and SNI.
                ip = str(ipaddress.ip_address(TELEGRAM_API_IP))
                connection = http.client.HTTPSConnection("api.telegram.org", timeout=5)
                def connect_via_ip():
                    raw = socket.create_connection((ip, 443), timeout=5)
                    try:
                        connection.sock = connection._context.wrap_socket(
                            raw, server_hostname="api.telegram.org"
                        )
                    except Exception:
                        raw.close()
                        raise
                connection.connect = connect_via_ip
                try:
                    connection.request(
                        "POST",
                        "/bot" + TELEGRAM_BOT_TOKEN + "/sendMessage",
                        body=payload,
                        headers={"Content-Type": "application/x-www-form-urlencoded"},
                    )
                    response = connection.getresponse()
                    if response.status != 200:
                        raise ValueError("Telegram API returned HTTP %s" % response.status)
                    answer = json.loads(response.read())
                finally:
                    connection.close()
            else:
                request = Request(
                    "https://api.telegram.org/bot" + TELEGRAM_BOT_TOKEN + "/sendMessage",
                    data=payload,
                    method="POST",
                )
                with urlopen(request, timeout=5) as response:
                    answer = json.load(response)
            if not answer.get("ok"):
                raise ValueError("Telegram rejected notification")
            with db_connect() as connection:
                connection.execute(
                    """UPDATE order_notifications SET sent_at = ?
                       WHERE order_id = ? AND sent_at IS NULL""",
                    (datetime.now(timezone.utc).isoformat(), order_id),
                )
                connection.commit()
            return True
        except Exception as error:
            print("Order notification failed for %s: %s" % (order_id, type(error).__name__), flush=True)
            try:
                with db_connect() as connection:
                    connection.execute(
                        """UPDATE order_notifications
                           SET attempts = attempts + 1,
                               next_attempt_at = ?
                           WHERE order_id = ? AND sent_at IS NULL""",
                        (time.time() + 60, order_id),
                    )
                    connection.commit()
            except Exception as db_error:
                print("Notification retry update failed: %s" % type(db_error).__name__, flush=True)
            return False


def notification_worker():
    while True:
        try:
            if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID and DB_PATH:
                with db_connect() as connection:
                    ids = [
                        row["order_id"] for row in connection.execute(
                            """SELECT order_id FROM order_notifications
                               WHERE sent_at IS NULL AND next_attempt_at <= ?
                               ORDER BY next_attempt_at LIMIT 20""",
                            (time.time(),),
                        )
                    ]
                for order_id in ids:
                    deliver_paid_order_notification(order_id)
        except Exception as error:
            print("Notification worker failed: %s" % type(error).__name__, flush=True)
        time.sleep(30)



def reconcile_payment(payment_id, *, ship=True):
    payment = yookassa_request("GET", "/payments/" + payment_id)
    order_id = str((payment.get("metadata") or {}).get("order_id") or "")
    order = get_order(order_id)
    if not order or order["payment_id"] != payment_id or payment.get("id") != payment_id:
        raise ApiError("Платёж не связан с заказом", 400)
    amount = payment.get("amount") or {}
    refund = payment.get("refunded_amount") or {"value": "0", "currency": "RUB"}
    try:
        paid = Decimal(str(amount.get("value")))
        returned = Decimal(str(refund.get("value")))
        valid = (paid.is_finite() and returned.is_finite() and paid == order["amount"]
                 and 0 <= returned <= paid)
    except InvalidOperation:
        valid = False
    if not valid or amount.get("currency") != "RUB" or refund.get("currency") != "RUB" or payment.get("test") is not False:
        raise ApiError("Некорректные реквизиты платежа", 400)
    status = payment.get("status")
    if status not in ("succeeded", "canceled", "pending", "waiting_for_capture"):
        raise ApiError("Неизвестный статус платежа", 400)
    if status == "succeeded" and payment.get("paid") is True:
        captured = payment.get("captured_at")
        try:
            paid_at = datetime.fromisoformat(captured)
            if paid_at.tzinfo is None:
                raise ValueError
            captured = paid_at.astimezone(timezone.utc).isoformat()
        except (TypeError, ValueError):
            raise ApiError("Нет подтверждённого времени оплаты", 400) from None
        next_status = "refunded" if returned == paid else "partially_refunded" if returned else "paid"
        with db_connect() as conn:
            conn.execute("""UPDATE orders SET
                          status=CASE WHEN status='refunded' THEN status
                               WHEN status='partially_refunded' AND ?='paid' THEN status
                               WHEN status='fulfilled' AND ?='paid' THEN status ELSE ? END,
                          paid_at=COALESCE(paid_at, ?), updated_at=?
                          WHERE id=? AND payment_id=?""",
                         (next_status, next_status, next_status, captured,
                          datetime.now(timezone.utc).isoformat(), order_id, payment_id))
            conn.execute("""INSERT OR IGNORE INTO order_notifications(order_id,sent_at)
                            SELECT id,NULL FROM orders WHERE id=? AND status='paid'""",(order_id,))
        if ship and returned == 0 and get_order(order_id)["status"] == "paid":
            create_cdek_shipment_safely(order_id)
    elif status == "canceled":
        with db_connect() as conn:
            conn.execute("""UPDATE orders SET status='canceled', updated_at=?
                         WHERE id=? AND payment_id=? AND status IN ('creating_payment','pending','payment_error')""",
                         (datetime.now(timezone.utc).isoformat(), order_id, payment_id))
    return order_id, status


def verify_payment(payment_id):
    return reconcile_payment(payment_id)


def verify_refund(refund_id):
    refund = yookassa_request("GET", "/refunds/" + refund_id)
    payment_id = str(refund.get("payment_id") or "")
    order = get_order_by_payment_id(payment_id) if payment_id else None
    if not order or refund.get("id") != refund_id:
        raise ApiError("Возврат не связан с заказом", 400)
    if refund.get("status") == "succeeded":
        # Use the total refunded by YooKassa, not an individual refund webhook.
        reconcile_payment(payment_id, ship=False)
    return order["id"], refund.get("status")


def admin_authorized(handler):
    if len(ADMIN_TOKEN) < 32:
        return False
    authorization = handler.headers.get("Authorization") or ""
    expected = "Bearer " + ADMIN_TOKEN
    return hmac.compare_digest(authorization, expected)


def client_ip(handler):
    """Honor forwarding headers only from a local trusted reverse proxy."""
    peer = handler.client_address[0]
    try:
        if ipaddress.ip_address(peer).is_loopback:
            claimed = (handler.headers.get("X-Real-IP") or "").strip()
            if claimed:
                return str(ipaddress.ip_address(claimed))
    except ValueError:
        pass
    return peer


def rate_limited(ip):
    now = time.time()
    with _requests_lock:
        queue = _requests[ip]
        while queue and queue[0] < now - 60:
            queue.popleft()
        if len(queue) >= 30:
            return True
        queue.append(now)
        return False


class Handler(BaseHTTPRequestHandler):
    server_version = "HELIONYX"
    sys_version = ""

    def send_json(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self.send_json(200, {
                "ok": True,
                "service": "helionyx-api",
                "cdek_configured": bool(CLIENT_ID and CLIENT_SECRET),
                "cdek_orders_enabled": bool(CDEK_AUTO_CREATE_ENABLED and CDEK_ORDERS_READY),
                "yookassa_configured": bool(YOOKASSA_SHOP_ID and YOOKASSA_SECRET_KEY),
                "payments_enabled": PAYMENTS_READY,
            })
            return

        if parsed.path == "/api/payment/config":
            self.send_json(200, {
                "available": PAYMENTS_READY,
                "method": "sbp",
                "receipts_enabled": YOOKASSA_RECEIPTS_ENABLED,
                "message": (
                    "Оплата через СБП доступна."
                    if PAYMENTS_READY
                    else "СБП и чеки подключены. Завершаем техническую проверку оплаты."
                ),
            })
            return

        if parsed.path == "/api/admin/deals/pittar":
            if rate_limited(client_ip(self)):
                self.send_json(429, {"error": "Слишком много запросов. Попробуйте через минуту."})
                return
            if not admin_authorized(self):
                self.send_json(401, {"error": "Требуется ключ администратора"})
                return
            self.send_json(200, read_deal_archive())
            return

        if parsed.path == "/api/admin/orders":
            if rate_limited(client_ip(self)):
                self.send_json(429, {"error": "Слишком много запросов. Попробуйте через минуту."})
                return
            if not admin_authorized(self):
                self.send_json(401, {"error": "Требуется ключ администратора"})
                return
            orders = []
            for row in list_recent_orders():
                details = json.loads(row["details_json"])
                delivery = details.get("delivery") or {}
                orders.append({
                    "id": row["id"],
                    "status": row["status"],
                    "amount": row["amount"],
                    "customer_name": row["customer_name"],
                    "phone": row["phone"],
                    "email": row["email"],
                    "created_at": row["created_at"],
                    "fulfilled_at": row["fulfilled_at"],
                    "settlement_receipt_id": row["settlement_receipt_id"],
                    "cdek": cdek_result(row),
                    "items": [
                        {
                            "title": item.get("title"),
                            "quantity": item.get("quantity"),
                        }
                        for item in details.get("items", [])
                    ],
                    "delivery": {
                        "method": delivery.get("method"),
                        "city": delivery.get("city"),
                        "pvz": delivery.get("pvz"),
                        "pvz_code": delivery.get("pvz_code"),
                        "address": delivery.get("address"),
                    },
                })
            self.send_json(200, {"orders": orders})
            return

        order_match = re.fullmatch(r"/api/orders/(HNX-[A-Z0-9-]+)/status", parsed.path)
        if order_match:
            try:
                order = get_order(order_match.group(1))
                if not order:
                    self.send_json(404, {"error": "Заказ не найден"})
                    return
                if order["payment_id"] and order["status"] in ("creating_payment", "pending"):
                    verify_payment(order["payment_id"])
                    order = get_order(order["id"])
                self.send_json(200, {
                    "order_id": order["id"],
                    "status": order["status"],
                    "amount": order["amount"],
                    "created_at": order["created_at"],
                })
            except ApiError as error:
                self.send_json(error.status, {"error": str(error)})
            except Exception:
                self.send_json(500, {"error": "Не удалось проверить заказ"})
            return

        if parsed.path not in ("/api/cdek/cities", "/api/cdek/offices"):
            self.send_json(404, {"error": "Not found"})
            return

        ip = client_ip(self)
        if rate_limited(ip):
            self.send_json(429, {"error": "Слишком много запросов. Попробуйте через минуту."})
            return

        query = parse_qs(parsed.query)
        try:
            if parsed.path == "/api/cdek/cities":
                search = (query.get("q") or [""])[0].strip()
                if len(search) < 2 or len(search) > 100:
                    self.send_json(400, {"error": "Введите не менее двух букв."})
                    return
                self.send_json(200, {"cities": search_cities(search)})
                return

            city_name = (query.get("city") or [""])[0].strip()
            city_code = (query.get("city_code") or [""])[0].strip()
            if city_code:
                self.send_json(200, pickup_points(city_name, city_code))
                return
            if len(city_name) < 2 or len(city_name) > 100:
                self.send_json(400, {"error": "Выберите населённый пункт."})
                return
            self.send_json(200, pickup_points(city_name))
        except ApiError as error:
            self.send_json(error.status, {"error": str(error)})
        except Exception:
            self.send_json(500, {"error": "Внутренняя ошибка сервера."})

    def read_archive_body(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ApiError("Некорректный запрос", 400) from error
        if length < 2 or length > 4 * 1024 * 1024:
            raise ApiError("Архив должен быть меньше 4 МБ", 413)
        try:
            payload = json.loads(self.rfile.read(length))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ApiError("Некорректный JSON", 400) from error
        if not isinstance(payload, dict):
            raise ApiError("Некорректный формат архива", 400)
        return payload

    def read_json_body(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ApiError("Некорректный запрос", 400) from error
        if length < 2 or length > 65536:
            raise ApiError("Некорректный размер запроса", 400)
        try:
            payload = json.loads(self.rfile.read(length))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ApiError("Некорректный JSON", 400) from error
        if not isinstance(payload, dict):
            raise ApiError("Некорректный запрос", 400)
        return payload

    def do_POST(self):
        ip = client_ip(self)
        if rate_limited(ip):
            self.send_json(429, {"error": "Слишком много запросов. Попробуйте через минуту."})
            return

        try:
            if self.path == "/api/admin/deals/pittar/import":
                if not admin_authorized(self):
                    raise ApiError("Требуется ключ администратора", 401)
                archive = self.read_archive_body()
                timestamp = write_deal_archive(archive)
                self.send_json(200, {"ok": True, "updated_at": timestamp})
                return

            if self.path == "/api/cdek/quote":
                payload = self.read_json_body()
                quote = delivery_quote(
                    payload.get("cdekCityCode"),
                    payload.get("deliveryMethod"),
                    payload.get("items"),
                )
                self.send_json(200, quote)
                return

            if self.path == "/api/orders":
                if not PAYMENTS_READY:
                    raise ApiError(
                        "СБП и чеки подключены. Оплата откроется после технической проверки.",
                        503,
                    )
                payload = self.read_json_body()
                order = validate_order(payload)
                order_id = new_order_id()
                insert_order(order_id, order)
                try:
                    payment_id, confirmation_url = create_yookassa_payment(order_id, order)
                    update_order(order_id, "pending", payment_id)
                except Exception:
                    update_order(order_id, "payment_error")
                    raise
                self.send_json(201, {
                    "order_id": order_id,
                    "confirmation_url": confirmation_url,
                })
                return

            cdek_match = re.fullmatch(
                r"/api/admin/orders/(HNX-[A-Z0-9-]+)/cdek",
                self.path,
            )
            if cdek_match:
                if not admin_authorized(self):
                    self.send_json(401, {"error": "Требуется ключ администратора"})
                    return
                result = create_cdek_shipment(cdek_match.group(1))
                self.send_json(200, {"ok": True, "cdek": result})
                return

            fulfill_match = re.fullmatch(
                r"/api/admin/orders/(HNX-[A-Z0-9-]+)/fulfill",
                self.path,
            )
            if fulfill_match:
                if not admin_authorized(self):
                    self.send_json(401, {"error": "Требуется ключ администратора"})
                    return
                order = get_order_details(fulfill_match.group(1))
                if not order:
                    self.send_json(404, {"error": "Заказ не найден"})
                    return
                receipt_id, receipt_status = create_settlement_receipt(order)
                self.send_json(200, {
                    "ok": True,
                    "order_id": order["id"],
                    "status": "fulfilled",
                    "receipt_id": receipt_id,
                    "receipt_status": receipt_status,
                })
                return

            if self.path == "/api/yookassa/webhook":
                payload = self.read_json_body()
                event = str(payload.get("event") or "")
                object_id = str((payload.get("object") or {}).get("id") or "")
                if not object_id:
                    self.send_json(200, {"ok": True})
                    return
                if event in ("payment.succeeded", "payment.canceled"):
                    order_id, status = verify_payment(object_id)
                    self.send_json(200, {"ok": True, "order_id": order_id, "status": status})
                    return
                if event == "refund.succeeded":
                    order_id, status = verify_refund(object_id)
                    self.send_json(200, {"ok": True, "order_id": order_id, "status": status})
                    return
                self.send_json(200, {"ok": True})
                return

            self.send_json(404, {"error": "Not found"})
        except ApiError as error:
            self.send_json(error.status, {"error": str(error)})
        except Exception as error:
            print("POST error: %r" % error, flush=True)
            self.send_json(500, {"error": "Внутренняя ошибка сервера."})

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args), flush=True)


if __name__ == "__main__":
    threading.Thread(target=notification_worker, name="telegram-notifications", daemon=True).start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print("HELIONYX API listening on %s:%s" % (HOST, PORT), flush=True)
    server.serve_forever()
