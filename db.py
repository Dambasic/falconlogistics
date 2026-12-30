"""Database initialization, schema migrations, and dual SQLite/PostgreSQL helpers for Falcon Logistics."""

from __future__ import annotations

import os
import queue
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover — fallback when psycopg isn't installed locally
    psycopg = None  # type: ignore[assignment]
    dict_row = None  # type: ignore[assignment]

BASE_DIR = Path(__file__).resolve().parent

VALID_ROLES = ("super_admin", "admin", "staff", "operator", "viewer")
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

_SERIAL_ID_TABLES = {
    "users",
    "pickup_addresses",
    "shipments",
    "shipment_status_events",
    "shipment_invoices",
    "shipment_invoice_eway_bills",
    "shipment_parcels",
}
_QMARK_OR_QUOTE_RE = re.compile(r"('(?:''|[^'])*'|\?)")


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format (seconds precision)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_serverless_env() -> bool:
    """Return True when running inside a read-only serverless runtime such as Vercel."""
    return os.environ.get("VERCEL") == "1" or bool(os.environ.get("VERCEL_ENV"))


def resolve_postgres_dsn(db_path: str | Path | None = None) -> str | None:
    """Return normalized PostgreSQL DSN when configured (and not overridden by explicit SQLite path)."""
    if db_path is not None:
        s = str(db_path).strip()
        if s.startswith(("postgres://", "postgresql://")):
            return "postgresql://" + s.split("://", 1)[1]
        return None
    if os.environ.get("FALCON_FORCE_SQLITE") == "1":
        return None
    for env_key in ("DATABASE_URL", "POSTGRES_URL", "POSTGRES_PRISMA_URL"):
        raw = os.environ.get(env_key, "").strip()
        if raw.startswith(("postgres://", "postgresql://")):
            return "postgresql://" + raw.split("://", 1)[1]
    return None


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


class CompatRow(dict):
    """Row mapping supporting both dict key lookup (`row['id']`) and positional indexing (`row[0]`)."""

    def __init__(self, data: dict[str, Any]) -> None:
        super().__init__(data)
        self._values = list(data.values())

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def sqlite_to_pg_sql(sql: str) -> tuple[str, bool]:
    """Translate parameterized SQLite statements cleanly for PostgreSQL."""
    # Convert ? placeholders outside quoted strings to %s
    out: list[str] = []
    last_end = 0
    for m in _QMARK_OR_QUOTE_RE.finditer(sql):
        start, end = m.span()
        segment = sql[last_end:start]
        segment = re.sub(r"\bLIKE\b", "ILIKE", segment, flags=re.IGNORECASE)
        out.append(segment)
        token = m.group(0)
        out.append("%s" if token == "?" else token)
        last_end = end
    tail = re.sub(r"\bLIKE\b", "ILIKE", sql[last_end:], flags=re.IGNORECASE)
    out.append(tail)
    converted = "".join(out).strip()

    needs_returning = False
    m_insert = re.match(r"^\s*INSERT\s+INTO\s+([a-zA-Z0-9_]+)\b", converted, re.IGNORECASE)
    if m_insert and m_insert.group(1).lower() in _SERIAL_ID_TABLES:
        if not re.search(r"\bRETURNING\b", converted, re.IGNORECASE):
            converted = converted.rstrip(";") + " RETURNING id"
            needs_returning = True

    return converted, needs_returning


class PostgresCompatCursor:
    """Thin wrapper mimicking sqlite3.Cursor over a psycopg cursor."""

    def __init__(self, raw_cursor: Any, lastrowid: int | None = None) -> None:
        self._cur = raw_cursor
        self.lastrowid = lastrowid

    def fetchone(self) -> CompatRow | None:
        row = self._cur.fetchone()
        return CompatRow(row) if row is not None else None

    def fetchall(self) -> list[CompatRow]:
        return [CompatRow(r) for r in self._cur.fetchall()]


_pg_pool_lock = threading.Lock()
_pg_pools: dict[str, queue.LifoQueue[Any]] = {}


def _get_pg_pool(dsn: str) -> queue.LifoQueue[Any]:
    with _pg_pool_lock:
        pool = _pg_pools.get(dsn)
        if pool is None:
            pool = queue.LifoQueue(maxsize=6)
            _pg_pools[dsn] = pool
        return pool


class PostgresCompatConnection:
    """Thin pooled wrapper mimicking sqlite3.Connection over psycopg for seamless Postgres persistence."""

    def __init__(self, dsn: str) -> None:
        if psycopg is None:
            raise RuntimeError("psycopg[binary] must be installed to connect to PostgreSQL.")
        self._dsn = dsn
        self._pool = _get_pg_pool(dsn)
        self._conn = None
        while True:
            try:
                candidate = self._pool.get_nowait()
            except queue.Empty:
                break
            try:
                if not candidate.closed:
                    candidate.rollback()
                    self._conn = candidate
                    break
            except Exception:
                try:
                    candidate.close()
                except Exception:
                    pass
        if self._conn is None:
            self._conn = psycopg.connect(dsn, autocommit=False, row_factory=dict_row)
        self.is_postgres = True

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> PostgresCompatCursor:
        pg_sql, needs_returning = sqlite_to_pg_sql(sql)
        cur = self._conn.cursor()
        cur.execute(pg_sql, tuple(params) if params else ())
        last_id: int | None = None
        if needs_returning:
            row = cur.fetchone()
            if row is not None:
                last_id = int(row["id"])
        return PostgresCompatCursor(cur, lastrowid=last_id)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        conn = self._conn
        if conn is None:
            return
        try:
            if not conn.closed:
                conn.rollback()
                self._pool.put_nowait(conn)
                return
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass


def get_connection(db_path: str | Path | None = None) -> Any:
    """Open a configured PostgreSQL (if DATABASE_URL is set) or SQLite connection."""
    pg_dsn = resolve_postgres_dsn(db_path)
    if pg_dsn:
        return PostgresCompatConnection(pg_dsn)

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
def transaction(conn: Any) -> Iterator[Any]:
    """Execute database statements atomically inside a transaction."""
    try:
        if not getattr(conn, "is_postgres", False):
            conn.execute("BEGIN;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def save_media_blob(conn: Any, stored_name: str, mime_type: str, data: bytes) -> None:
    """Persist uploaded receipt or homepage media bytes into media_blobs for cross-instance serving."""
    now = utc_now_iso()
    if getattr(conn, "is_postgres", False):
        conn.execute(
            """
            INSERT INTO media_blobs (stored_name, mime_type, data, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (stored_name) DO UPDATE
            SET mime_type = EXCLUDED.mime_type, data = EXCLUDED.data, created_at = EXCLUDED.created_at
            """,
            (stored_name, mime_type, data, now),
        )
    else:
        conn.execute(
            """
            INSERT OR REPLACE INTO media_blobs (stored_name, mime_type, data, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (stored_name, mime_type, data, now),
        )


def load_media_blob(conn: Any, stored_name: str) -> tuple[bytes, str] | None:
    """Read persisted media bytes from media_blobs when not present on local container disk."""
    row = conn.execute(
        "SELECT data, mime_type FROM media_blobs WHERE stored_name = ?",
        (stored_name,),
    ).fetchone()
    if row is None:
        return None
    return bytes(row["data"]), str(row["mime_type"])


def delete_media_blob(conn: Any, stored_name: str | None) -> None:
    """Remove obsolete blob data when a receipt or background is replaced or removed."""
    if not stored_name:
        return
    conn.execute("DELETE FROM media_blobs WHERE stored_name = ?", (stored_name,))


def save_gdrive_config(
    conn: Any,
    *,
    refresh_token: str,
    folder_id: str,
    folder_name: str,
    account_email: str,
) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        UPDATE settings
        SET gdrive_refresh_token = ?, gdrive_folder_id = ?, gdrive_folder_name = ?,
            gdrive_account_email = ?, updated_at = ?
        WHERE id = 1
        """,
        (refresh_token, folder_id, folder_name, account_email, now),
    )


def clear_gdrive_config(conn: Any) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        UPDATE settings
        SET gdrive_refresh_token = '', gdrive_account_email = '', updated_at = ?
        WHERE id = 1
        """,
        (now,),
    )


def record_receipt_backup(
    conn: Any,
    *,
    shipment_id: int | None,
    awb: str,
    original_name: str,
    mime_type: str,
    size_bytes: int,
    drive_file_id: str,
    drive_web_link: str,
    storage_provider: str = "gdrive",
) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO receipt_backups (
            shipment_id, awb, original_name, mime_type, size_bytes,
            drive_file_id, drive_web_link, storage_provider, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
        """,
        (
            shipment_id,
            awb,
            original_name,
            mime_type,
            int(size_bytes),
            drive_file_id,
            drive_web_link,
            storage_provider,
            now,
        ),
    )


def mark_receipt_backups_shipment_deleted(conn: Any, shipment_id: int) -> None:
    conn.execute(
        "UPDATE receipt_backups SET shipment_id = NULL, status = 'shipment_deleted' WHERE shipment_id = ?",
        (shipment_id,),
    )


SQLITE_SCHEMA_SQL = """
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
    role TEXT NOT NULL DEFAULT 'operator' CHECK (role IN ('super_admin', 'admin', 'staff', 'operator', 'viewer')),
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    deleted_at TEXT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    workspace_name TEXT NOT NULL DEFAULT 'Falcon Logistics',
    support_email TEXT NOT NULL DEFAULT 'contact@falconlogistic.in',
    support_phone TEXT NOT NULL DEFAULT '+91 9028 63 7494',
    support_address TEXT NOT NULL DEFAULT 'Shop No 8, Wadhvani Plaza, Pimpri, Pune - 411018',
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
    box_dimensions TEXT NOT NULL DEFAULT '[]',
    tracking_number TEXT NOT NULL DEFAULT '',
    risk_cover_type TEXT NOT NULL DEFAULT 'Company',
    invoice_val REAL NULL,
    other_charges REAL NOT NULL DEFAULT 0.0,
    is_fuel_charge_applied INTEGER NOT NULL DEFAULT 0 CHECK (is_fuel_charge_applied IN (0, 1)),
    invoice_no TEXT NOT NULL DEFAULT '',
    eway_bill_no TEXT NOT NULL DEFAULT '',
    customer_reference TEXT NOT NULL DEFAULT '',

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
CREATE INDEX IF NOT EXISTS idx_shipments_active_booking ON shipments(archived_at, booking_date DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_shipments_active_status_branch ON shipments(archived_at, branch, status);
CREATE INDEX IF NOT EXISTS idx_shipments_courier ON shipments(courier_company);
CREATE INDEX IF NOT EXISTS idx_users_role_active ON users(role, is_active, deleted_at);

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

CREATE TABLE IF NOT EXISTS shipment_invoices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shipment_id INTEGER NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 1,
    invoice_number TEXT NOT NULL COLLATE NOCASE,
    invoice_amount REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (shipment_id, invoice_number)
);

CREATE INDEX IF NOT EXISTS idx_shipment_invoices_ship ON shipment_invoices(shipment_id, position, id);

CREATE TABLE IF NOT EXISTS shipment_invoice_eway_bills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER NOT NULL REFERENCES shipment_invoices(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 1,
    eway_bill_number TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_invoice_ewb_invoice ON shipment_invoice_eway_bills(invoice_id, position, id);

CREATE TABLE IF NOT EXISTS shipment_parcels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shipment_id INTEGER NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 1,
    length REAL NOT NULL,
    width REAL NOT NULL,
    height REAL NOT NULL,
    weight_per_box REAL NOT NULL,
    box_count INTEGER NOT NULL DEFAULT 1,
    total_weight REAL NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_shipment_parcels_ship ON shipment_parcels(shipment_id, position, id);

CREATE TABLE IF NOT EXISTS media_blobs (
    stored_name TEXT PRIMARY KEY,
    mime_type TEXT NOT NULL,
    data BLOB NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS receipt_backups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shipment_id INTEGER NULL,
    awb TEXT NOT NULL,
    original_name TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    drive_file_id TEXT NOT NULL DEFAULT '',
    drive_web_link TEXT NOT NULL DEFAULT '',
    storage_provider TEXT NOT NULL DEFAULT 'gdrive',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_receipt_backups_awb ON receipt_backups(awb, id DESC);
"""

POSTGRES_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER PRIMARY KEY,
        applied_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        phone TEXT NOT NULL DEFAULT '',
        branch TEXT NOT NULL DEFAULT 'Pune',
        role TEXT NOT NULL DEFAULT 'operator' CHECK (role IN ('super_admin', 'admin', 'staff', 'operator', 'viewer')),
        password_hash TEXT NOT NULL,
        is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
        deleted_at TEXT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS settings (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        workspace_name TEXT NOT NULL DEFAULT 'Falcon Logistics',
        support_email TEXT NOT NULL DEFAULT 'contact@falconlogistic.in',
        support_phone TEXT NOT NULL DEFAULT '+91 9028 63 7494',
        support_address TEXT NOT NULL DEFAULT 'Shop No 8, Wadhvani Plaza, Pimpri, Pune - 411018',
        default_branch TEXT NOT NULL DEFAULT 'Pune',
        default_mode TEXT NOT NULL DEFAULT 'Air',
        default_service TEXT NOT NULL DEFAULT 'Fasttrack',
        awb_print_copies INTEGER NOT NULL DEFAULT 2 CHECK (awb_print_copies BETWEEN 1 AND 10),
        hero_bg_opacity INTEGER NOT NULL DEFAULT 24 CHECK (hero_bg_opacity BETWEEN 0 AND 100),
        hero_bg_stored_name TEXT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS homepage_slides (
        slot INTEGER PRIMARY KEY CHECK (slot BETWEEN 1 AND 3),
        kicker TEXT NOT NULL,
        title TEXT NOT NULL,
        alt_text TEXT NOT NULL DEFAULT '',
        stored_name TEXT NULL,
        default_image_url TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS pickup_addresses (
        id SERIAL PRIMARY KEY,
        alias TEXT NOT NULL,
        address TEXT NOT NULL,
        city TEXT NOT NULL,
        state TEXT NOT NULL,
        country TEXT NOT NULL DEFAULT 'India',
        pincode TEXT NOT NULL,
        is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS shipments (
        id SERIAL PRIMARY KEY,
        awb TEXT NOT NULL UNIQUE,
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
        actual_weight DOUBLE PRECISION NOT NULL DEFAULT 0.5,
        length DOUBLE PRECISION NULL,
        width DOUBLE PRECISION NULL,
        height DOUBLE PRECISION NULL,
        box_dimensions TEXT NOT NULL DEFAULT '[]',
        tracking_number TEXT NOT NULL DEFAULT '',
        risk_cover_type TEXT NOT NULL DEFAULT 'Company',
        invoice_val DOUBLE PRECISION NULL,
        other_charges DOUBLE PRECISION NOT NULL DEFAULT 0.0,
        is_fuel_charge_applied INTEGER NOT NULL DEFAULT 0 CHECK (is_fuel_charge_applied IN (0, 1)),
        invoice_no TEXT NOT NULL DEFAULT '',
        eway_bill_no TEXT NOT NULL DEFAULT '',
        customer_reference TEXT NOT NULL DEFAULT '',

        rate DOUBLE PRECISION NULL,
        is_cod INTEGER NOT NULL DEFAULT 0 CHECK (is_cod IN (0, 1)),
        cod_amount DOUBLE PRECISION NOT NULL DEFAULT 0.0,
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
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_shipments_awb ON shipments(awb)",
    "CREATE INDEX IF NOT EXISTS idx_shipments_status ON shipments(status)",
    "CREATE INDEX IF NOT EXISTS idx_shipments_booking_date ON shipments(booking_date)",
    "CREATE INDEX IF NOT EXISTS idx_shipments_archived ON shipments(archived_at)",
    "CREATE INDEX IF NOT EXISTS idx_shipments_active_booking ON shipments(archived_at, booking_date DESC, id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_shipments_active_status_branch ON shipments(archived_at, branch, status)",
    "CREATE INDEX IF NOT EXISTS idx_shipments_courier ON shipments(courier_company)",
    "CREATE INDEX IF NOT EXISTS idx_users_role_active ON users(role, is_active, deleted_at)",
    """
    CREATE TABLE IF NOT EXISTS shipment_status_events (
        id SERIAL PRIMARY KEY,
        shipment_id INTEGER NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
        status TEXT NOT NULL,
        location TEXT NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '',
        event_at TEXT NOT NULL,
        created_by INTEGER NULL REFERENCES users(id) ON DELETE SET NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_status_events_shipment ON shipment_status_events(shipment_id, event_at, id)",
    """
    CREATE TABLE IF NOT EXISTS shipment_invoices (
        id SERIAL PRIMARY KEY,
        shipment_id INTEGER NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
        position INTEGER NOT NULL DEFAULT 1,
        invoice_number TEXT NOT NULL,
        invoice_amount DOUBLE PRECISION NOT NULL DEFAULT 0.0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (shipment_id, invoice_number)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_shipment_invoices_ship ON shipment_invoices(shipment_id, position, id)",
    """
    CREATE TABLE IF NOT EXISTS shipment_invoice_eway_bills (
        id SERIAL PRIMARY KEY,
        invoice_id INTEGER NOT NULL REFERENCES shipment_invoices(id) ON DELETE CASCADE,
        position INTEGER NOT NULL DEFAULT 1,
        eway_bill_number TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_invoice_ewb_invoice ON shipment_invoice_eway_bills(invoice_id, position, id)",
    """
    CREATE TABLE IF NOT EXISTS shipment_parcels (
        id SERIAL PRIMARY KEY,
        shipment_id INTEGER NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
        position INTEGER NOT NULL DEFAULT 1,
        length DOUBLE PRECISION NOT NULL,
        width DOUBLE PRECISION NOT NULL,
        height DOUBLE PRECISION NOT NULL,
        weight_per_box DOUBLE PRECISION NOT NULL,
        box_count INTEGER NOT NULL DEFAULT 1,
        total_weight DOUBLE PRECISION NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_shipment_parcels_ship ON shipment_parcels(shipment_id, position, id)",
    """
    CREATE TABLE IF NOT EXISTS media_blobs (
        stored_name TEXT PRIMARY KEY,
        mime_type TEXT NOT NULL,
        data BYTEA NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS receipt_backups (
        id SERIAL PRIMARY KEY,
        shipment_id INTEGER NULL,
        awb TEXT NOT NULL,
        original_name TEXT NOT NULL,
        mime_type TEXT NOT NULL,
        size_bytes INTEGER NOT NULL DEFAULT 0,
        drive_file_id TEXT NOT NULL DEFAULT '',
        drive_web_link TEXT NOT NULL DEFAULT '',
        storage_provider TEXT NOT NULL DEFAULT 'gdrive',
        status TEXT NOT NULL DEFAULT 'active',
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_receipt_backups_awb ON receipt_backups(awb, id DESC)",
)


def init_db(db_path: str | Path | None = None) -> None:
    """Initialize database schema (SQLite or PostgreSQL) and ensure default settings exist."""
    conn = get_connection(db_path)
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

    try:
        if getattr(conn, "is_postgres", False):
            for stmt in POSTGRES_SCHEMA_STATEMENTS:
                conn.execute(stmt)
            conn.execute("ALTER TABLE settings ADD COLUMN IF NOT EXISTS hero_bg_opacity INTEGER NOT NULL DEFAULT 24")
            conn.execute("ALTER TABLE settings ADD COLUMN IF NOT EXISTS hero_bg_stored_name TEXT NULL")
            conn.execute("ALTER TABLE settings ADD COLUMN IF NOT EXISTS gdrive_refresh_token TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE settings ADD COLUMN IF NOT EXISTS gdrive_folder_id TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE settings ADD COLUMN IF NOT EXISTS gdrive_folder_name TEXT NOT NULL DEFAULT 'Falcon Logistics Receipts Backup'")
            conn.execute("ALTER TABLE settings ADD COLUMN IF NOT EXISTS gdrive_account_email TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE shipments ADD COLUMN IF NOT EXISTS vehicle_number TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE shipments ADD COLUMN IF NOT EXISTS vehicle_type TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE shipments ADD COLUMN IF NOT EXISTS box_dimensions TEXT NOT NULL DEFAULT '[]'")
            conn.execute("ALTER TABLE shipments ADD COLUMN IF NOT EXISTS tracking_number TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE shipments ADD COLUMN IF NOT EXISTS customer_reference TEXT NOT NULL DEFAULT ''")
            conn.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check")
            conn.execute(
                "ALTER TABLE users ADD CONSTRAINT users_role_check CHECK (role IN ('super_admin', 'admin', 'staff', 'operator', 'viewer'))"
            )
            for slot, kicker, title, alt_text, default_url, ts in default_slides:
                conn.execute(
                    """
                    INSERT INTO homepage_slides (slot, kicker, title, alt_text, stored_name, default_image_url, updated_at)
                    VALUES (?, ?, ?, ?, NULL, ?, ?)
                    ON CONFLICT (slot) DO NOTHING
                    """,
                    (slot, kicker, title, alt_text, default_url, ts),
                )
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (1, ?) ON CONFLICT (version) DO NOTHING",
                (now,),
            )
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (2, ?) ON CONFLICT (version) DO NOTHING",
                (now,),
            )
            row = conn.execute("SELECT id, support_address, support_email FROM settings WHERE id = 1").fetchone()
            if row is None:
                conn.execute("INSERT INTO settings (id, updated_at) VALUES (1, ?)", (now,))
            else:
                if "422/2217" in (row["support_address"] or "") or "Kashish Pride" in (row["support_address"] or ""):
                    conn.execute(
                        "UPDATE settings SET support_address = ?, updated_at = ? WHERE id = 1",
                        ("Shop No 8, Wadhvani Plaza, Pimpri, Pune - 411018", now),
                    )
                if (row["support_email"] or "").strip().lower() in ("", "fcspmp@gmail.com"):
                    conn.execute(
                        "UPDATE settings SET support_email = ?, updated_at = ? WHERE id = 1",
                        ("contact@falconlogistic.in", now),
                    )
            conn.commit()
            return

        # SQLite path
        conn.executescript(SQLITE_SCHEMA_SQL)
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(settings)").fetchall()}
        if "hero_bg_opacity" not in cols:
            conn.execute(
                "ALTER TABLE settings ADD COLUMN hero_bg_opacity INTEGER NOT NULL DEFAULT 24 CHECK (hero_bg_opacity BETWEEN 0 AND 100)"
            )
        if "hero_bg_stored_name" not in cols:
            conn.execute("ALTER TABLE settings ADD COLUMN hero_bg_stored_name TEXT NULL")
        if "gdrive_refresh_token" not in cols:
            conn.execute("ALTER TABLE settings ADD COLUMN gdrive_refresh_token TEXT NOT NULL DEFAULT ''")
        if "gdrive_folder_id" not in cols:
            conn.execute("ALTER TABLE settings ADD COLUMN gdrive_folder_id TEXT NOT NULL DEFAULT ''")
        if "gdrive_folder_name" not in cols:
            conn.execute("ALTER TABLE settings ADD COLUMN gdrive_folder_name TEXT NOT NULL DEFAULT 'Falcon Logistics Receipts Backup'")
        if "gdrive_account_email" not in cols:
            conn.execute("ALTER TABLE settings ADD COLUMN gdrive_account_email TEXT NOT NULL DEFAULT ''")
        shipment_cols = {row["name"] for row in conn.execute("PRAGMA table_info(shipments)").fetchall()}
        if "vehicle_number" not in shipment_cols:
            conn.execute("ALTER TABLE shipments ADD COLUMN vehicle_number TEXT NOT NULL DEFAULT ''")
        if "vehicle_type" not in shipment_cols:
            conn.execute("ALTER TABLE shipments ADD COLUMN vehicle_type TEXT NOT NULL DEFAULT ''")
        if "box_dimensions" not in shipment_cols:
            conn.execute("ALTER TABLE shipments ADD COLUMN box_dimensions TEXT NOT NULL DEFAULT '[]'")
        if "tracking_number" not in shipment_cols:
            conn.execute("ALTER TABLE shipments ADD COLUMN tracking_number TEXT NOT NULL DEFAULT ''")
        if "customer_reference" not in shipment_cols:
            conn.execute("ALTER TABLE shipments ADD COLUMN customer_reference TEXT NOT NULL DEFAULT ''")

        users_ddl = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'").fetchone()
        if users_ddl and "super_admin" not in (users_ddl["sql"] or ""):
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.executescript(
                """
                BEGIN;
                CREATE TABLE users_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    phone TEXT NOT NULL DEFAULT '',
                    branch TEXT NOT NULL DEFAULT 'Pune',
                    role TEXT NOT NULL DEFAULT 'operator' CHECK (role IN ('super_admin', 'admin', 'staff', 'operator', 'viewer')),
                    password_hash TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                    deleted_at TEXT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                INSERT INTO users_new (id, name, email, phone, branch, role, password_hash, is_active, deleted_at, created_at, updated_at)
                SELECT id, name, email, phone, branch, role, password_hash, is_active, deleted_at, created_at, updated_at FROM users;
                DROP TABLE users;
                ALTER TABLE users_new RENAME TO users;
                CREATE INDEX IF NOT EXISTS idx_users_role_active ON users(role, is_active, deleted_at);
                COMMIT;
                """
            )
            conn.execute("PRAGMA foreign_keys = ON;")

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
        if conn.execute("SELECT version FROM schema_migrations WHERE version = 2").fetchone() is None:
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (2, ?)",
                (now,),
            )
        cur = conn.execute("SELECT id, support_address, support_email FROM settings WHERE id = 1")
        row = cur.fetchone()
        if row is None:
            conn.execute("INSERT INTO settings (id, updated_at) VALUES (1, ?)", (now,))
        else:
            if "422/2217" in (row["support_address"] or "") or "Kashish Pride" in (row["support_address"] or ""):
                conn.execute(
                    "UPDATE settings SET support_address = ?, updated_at = ? WHERE id = 1",
                    ("Shop No 8, Wadhvani Plaza, Pimpri, Pune - 411018", now),
                )
            if (row["support_email"] or "").strip().lower() in ("", "fcspmp@gmail.com"):
                conn.execute(
                    "UPDATE settings SET support_email = ?, updated_at = ? WHERE id = 1",
                    ("contact@falconlogistic.in", now),
                )
        conn.commit()
    finally:
        conn.close()
