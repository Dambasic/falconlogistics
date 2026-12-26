"""Database initialization, schema migrations, and connection helpers for Falcon Logistics."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator
from contextlib import contextmanager

BASE_DIR = Path(__file__).resolve().parent

VALID_ROLES = ("admin", "operator", "viewer")
VALID_BOOKING_TYPES = (
    "Cash",
    "Credit without quotation",
    "Credit with quotation",
    "FOD",
)
VALID_SHIPMENT_TYPES = ("Domestic", "International")
VALID_SHIPMENT_MODES = ("Air", "Surface", "DP")
VALID_CONTENT_TYPES = ("DOX", "NDOX")
VALID_SERVICE_TYPES = ("Fasttrack", "Regular")
VALID_RISK_COVER_TYPES = ("Client", "Company", "No Risk")
VALID_VEHICLE_TYPES = (
    "Pickup",
    "Three Wheeler Tempo",
    "Tata Ace / Mini Truck",
    "14ft Canter",
    "17ft / 19ft Truck",
    "20ft / 24ft Container",
    "32ft SXL / MXL",
    "Two Wheeler",
    "Delivery Van",
    "Air Cargo",
    "Other",
)
VALID_STATUSES = (
    "Booked",
    "Picked Up",
    "In Transit",
    "Out for Delivery",
    "Delivered",
    "Exception",
    "RTO",
)

COURIER_PARTNERS = (
    "Falcon",
    "DTDC",
    "Bluedart",
    "Delhivery",
    "Indian Post",
    "Speed Post",
    "Ekart",
    "Xpressbees",
    "Trackon",
    "Shree Maruti",
    "Shree Nandan",
    "Shree Tirupati",
    "Tej Couriers",
    "ABP",
    "Bluewings Cargo",
    "Turrant Logistics",
    "Skypack Logistics",
    "DNS",
    "vexpress",
    "DPworld",
    "GG",
    "Tricargo Express Logistics",
    "DHL",
    "FedEx",
)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format (seconds precision)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_serverless_env() -> bool:
    """Return True when running inside a read-only serverless runtime such as Vercel."""
    return os.environ.get("VERCEL") == "1" or bool(os.environ.get("VERCEL_ENV"))


def resolve_db_path(custom_path: str | None = None) -> Path:
    """Resolve SQLite database path from explicit value, env var, or serverless /tmp."""
    raw = custom_path or os.environ.get("DATABASE_PATH", "").strip()
    if not raw:
        raw = "/tmp/falcon_logistics.db" if is_serverless_env() else "instance/falcon_logistics.db"
    p = Path(raw)
    if not p.is_absolute():
        p = BASE_DIR / p
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def get_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Open a configured SQLite connection with foreign keys enabled."""
    resolved = Path(db_path) if db_path else resolve_db_path()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(resolved), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
    except sqlite3.OperationalError:
        pass
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Execute database statements atomically inside a transaction."""
    try:
        conn.execute("BEGIN;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    phone TEXT NOT NULL DEFAULT '',
    branch TEXT NOT NULL DEFAULT 'Pune',
    role TEXT NOT NULL DEFAULT 'operator' CHECK (role IN ('admin', 'operator', 'viewer')),
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    deleted_at TEXT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    workspace_name TEXT NOT NULL DEFAULT 'Falcon Logistics',
    support_email TEXT NOT NULL DEFAULT 'fcspmp@gmail.com',
    support_phone TEXT NOT NULL DEFAULT '+91 9028 63 7494',
    support_address TEXT NOT NULL DEFAULT 'Kashish Pride, Spine Road, Moshi, Pune, India - 412105',
    default_branch TEXT NOT NULL DEFAULT 'Pune',
    default_mode TEXT NOT NULL DEFAULT 'Air',
    default_service TEXT NOT NULL DEFAULT 'Fasttrack',
    awb_print_copies INTEGER NOT NULL DEFAULT 2 CHECK (awb_print_copies BETWEEN 1 AND 10),
    hero_bg_opacity INTEGER NOT NULL DEFAULT 24 CHECK (hero_bg_opacity BETWEEN 0 AND 100),
    hero_bg_stored_name TEXT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS homepage_slides (
    slot INTEGER PRIMARY KEY CHECK (slot BETWEEN 1 AND 3),
    kicker TEXT NOT NULL,
    title TEXT NOT NULL,
    alt_text TEXT NOT NULL DEFAULT '',
    stored_name TEXT NULL,
    default_image_url TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pickup_addresses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alias TEXT NOT NULL,
    address TEXT NOT NULL,
    city TEXT NOT NULL,
    state TEXT NOT NULL,
    country TEXT NOT NULL DEFAULT 'India',
    pincode TEXT NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shipments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    awb TEXT NOT NULL UNIQUE COLLATE NOCASE,
    booking_date TEXT NOT NULL,
    booking_type TEXT NOT NULL DEFAULT 'Cash',
    shipment_type TEXT NOT NULL DEFAULT 'Domestic',
    courier_company TEXT NOT NULL DEFAULT 'Falcon',
    shipment_mode TEXT NOT NULL DEFAULT 'Air',
    content_type TEXT NOT NULL DEFAULT 'NDOX',
    service_type TEXT NOT NULL DEFAULT 'Fasttrack',
    vehicle_number TEXT NOT NULL DEFAULT '',
    vehicle_type TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Booked',
    delivery_date TEXT NOT NULL DEFAULT '',
    branch TEXT NOT NULL DEFAULT 'Pune',

    consignor_name TEXT NOT NULL,
    consignor_phone TEXT NOT NULL DEFAULT '',
    consignor_email TEXT NOT NULL DEFAULT '',
    consignor_address TEXT NOT NULL DEFAULT '',
    consignor_city TEXT NOT NULL DEFAULT '',
    consignor_state TEXT NOT NULL DEFAULT '',
    consignor_country TEXT NOT NULL DEFAULT 'India',
    consignor_pincode TEXT NOT NULL DEFAULT '',

    receiver_name TEXT NOT NULL,
    receiver_phone TEXT NOT NULL DEFAULT '',
    receiver_email TEXT NOT NULL DEFAULT '',
    receiver_address TEXT NOT NULL DEFAULT '',
    receiver_city TEXT NOT NULL DEFAULT '',
    receiver_state TEXT NOT NULL DEFAULT '',
    receiver_country TEXT NOT NULL DEFAULT 'India',
    receiver_pincode TEXT NOT NULL DEFAULT '',

    product_name TEXT NOT NULL DEFAULT '',
    pieces INTEGER NOT NULL DEFAULT 1,
    actual_weight REAL NOT NULL DEFAULT 0.5,
    length REAL NULL,
    width REAL NULL,
    height REAL NULL,
    risk_cover_type TEXT NOT NULL DEFAULT 'Company',
    invoice_val REAL NULL,
    other_charges REAL NOT NULL DEFAULT 0.0,
    is_fuel_charge_applied INTEGER NOT NULL DEFAULT 0 CHECK (is_fuel_charge_applied IN (0, 1)),
    invoice_no TEXT NOT NULL DEFAULT '',
    eway_bill_no TEXT NOT NULL DEFAULT '',

    rate REAL NULL,
    is_cod INTEGER NOT NULL DEFAULT 0 CHECK (is_cod IN (0, 1)),
    cod_amount REAL NOT NULL DEFAULT 0.0,
    internal_note TEXT NOT NULL DEFAULT '',

    receipt_stored_name TEXT NULL,
    receipt_original_name TEXT NULL,
    receipt_mime_type TEXT NULL,
    receipt_size INTEGER NULL,
    receipt_uploaded_at TEXT NULL,

    is_sample INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0, 1)),
    archived_at TEXT NULL,
    created_by INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_shipments_awb ON shipments(awb);
CREATE INDEX IF NOT EXISTS idx_shipments_status ON shipments(status);
CREATE INDEX IF NOT EXISTS idx_shipments_booking_date ON shipments(booking_date);
CREATE INDEX IF NOT EXISTS idx_shipments_archived ON shipments(archived_at);

CREATE TABLE IF NOT EXISTS shipment_status_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shipment_id INTEGER NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    event_at TEXT NOT NULL,
    created_by INTEGER NULL REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_status_events_shipment ON shipment_status_events(shipment_id, event_at, id);
"""


def init_db(db_path: str | Path | None = None) -> None:
    """Initialize database schema and ensure default settings row exists."""
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(settings)").fetchall()}
        if "hero_bg_opacity" not in cols:
            conn.execute(
                "ALTER TABLE settings ADD COLUMN hero_bg_opacity INTEGER NOT NULL DEFAULT 24 CHECK (hero_bg_opacity BETWEEN 0 AND 100)"
            )
        if "hero_bg_stored_name" not in cols:
            conn.execute("ALTER TABLE settings ADD COLUMN hero_bg_stored_name TEXT NULL")
        shipment_cols = {row["name"] for row in conn.execute("PRAGMA table_info(shipments)").fetchall()}
        if "vehicle_number" not in shipment_cols:
            conn.execute("ALTER TABLE shipments ADD COLUMN vehicle_number TEXT NOT NULL DEFAULT ''")
        if "vehicle_type" not in shipment_cols:
            conn.execute("ALTER TABLE shipments ADD COLUMN vehicle_type TEXT NOT NULL DEFAULT ''")
        now = utc_now_iso()
        default_slides = [
            (
                1,
                "Falcon Fleet & Hub",
                "Integrated air, road & hub dispatch",
                "Falcon Logistics purple express truck parked by warehouse hub with cargo aircraft overhead at sunset",
                "/static/images/slides/slide-3-falcon.webp",
                now,
            ),
            (
                2,
                "Global Network",
                "Multimodal highway, sea & air corridors",
                "Global freight network combining express highway trucks, cargo airplane, and container port at sunrise",
                "/static/images/slides/slide-1-network.webp",
                now,
            ),
            (
                3,
                "Air Cargo",
                "Priority palletized air freight loading",
                "Air cargo freight aircraft loading wrapped industrial pallets with ground logistics team at dusk",
                "/static/images/slides/slide-2-cargo.webp",
                now,
            ),
        ]
        for slot, kicker, title, alt_text, default_url, ts in default_slides:
            conn.execute(
                """
                INSERT OR IGNORE INTO homepage_slides (slot, kicker, title, alt_text, stored_name, default_image_url, updated_at)
                VALUES (?, ?, ?, ?, NULL, ?, ?)
                """,
                (slot, kicker, title, alt_text, default_url, ts),
            )
        cur = conn.execute("SELECT version FROM schema_migrations WHERE version = 1")
        if cur.fetchone() is None:
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (1, ?)",
                (now,),
            )
        cur = conn.execute("SELECT id, support_address FROM settings WHERE id = 1")
        row = cur.fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO settings (id, updated_at) VALUES (1, ?)",
                (now,),
            )
        elif "422/2217" in (row["support_address"] or ""):
            conn.execute(
                "UPDATE settings SET support_address = ?, updated_at = ? WHERE id = 1",
                ("Kashish Pride, Spine Road, Moshi, Pune, India - 412105", now),
            )
        conn.commit()
    finally:
        conn.close()
