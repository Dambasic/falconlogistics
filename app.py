"""Falcon Logistics — Flask web application, API endpoints, and security layer."""

from __future__ import annotations

import csv
import functools
import gzip
import hmac
import io
import json
import math
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import uuid
from collections import deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from xml.sax.saxutils import escape as xml_escape

try:
    import brotli as _brotli  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover — Vercel edge provides Brotli automatically
    _brotli = None

from cache import CacheBackend

from flask import (
    Flask,
    Response,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from db import (
    BASE_DIR,
    COURIER_PARTNERS,
    VALID_BOOKING_TYPES,
    VALID_CONTENT_TYPES,
    VALID_RISK_COVER_TYPES,
    VALID_ROLES,
    VALID_SERVICE_TYPES,
    VALID_SHIPMENT_MODES,
    VALID_SHIPMENT_TYPES,
    VALID_STATUSES,
    VALID_VEHICLE_TYPES,
    clear_gdrive_config,
    delete_media_blob,
    get_connection,
    init_db,
    is_serverless_env,
    load_media_blob,
    mark_receipt_backups_shipment_deleted,
    record_receipt_backup,
    resolve_db_path,
    resolve_postgres_dsn,
    save_gdrive_config,
    save_media_blob,
    transaction,
    utc_now_iso,
)
from excel_import import parse_and_preview_workbook
from gdrive_storage import (
    DEFAULT_BACKUP_FOLDER_NAME,
    build_oauth_authorize_url,
    clear_gdrive_caches,
    download_file_from_drive,
    ensure_backup_folder,
    exchange_code_for_tokens,
    get_active_gdrive_config,
    get_drive_about,
    optimize_receipt_bytes,
    refresh_access_token,
    upload_receipt_to_drive,
)
from receipt_parser import parse_address_block, parse_receipt_text
from pdf_export import (
    generate_invoice_pdf_bytes,
    generate_invoices_zip_bytes,
    sanitize_invoice_filename,
    sanitize_zip_filename,
)
from seed import ensure_excel_templates, seed_demo_data
from validation import (
    clean_str,
    detect_receipt_mime,
    validate_invoices_list,
    validate_pickup_address_payload,
    validate_settings_payload,
    validate_shipment_payload,
    validate_user_payload,
)


def _load_dotenv(env_path: Path) -> None:
    """Load simple KEY=VALUE lines from .env if present and not already set in os.environ."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _csv_safe(value: Any) -> str:
    """Neutralize spreadsheet formula-injection prefixes for exported CSV cells."""
    s = "" if value is None else str(value)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Application factory for Falcon Logistics."""
    _load_dotenv(BASE_DIR / ".env")
    _load_dotenv(BASE_DIR / ".env.local")

    app = Flask(
        __name__,
        static_folder=str(BASE_DIR / "static"),
        template_folder=str(BASE_DIR / "templates"),
    )
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    is_vercel = is_serverless_env()
    is_prod = os.environ.get("FLASK_ENV", "development").lower() == "production"
    secret_key = os.environ.get("SECRET_KEY", "").strip()
    if not secret_key or secret_key == "replace-with-a-random-64-char-hex-secret":
        if is_prod and not is_vercel and not (test_config and test_config.get("SECRET_KEY")):
            raise RuntimeError("SECRET_KEY environment variable must be set to a strong secret in production.")
        secret_key = secrets.token_hex(32)
        if not test_config:
            app.logger.warning("SECRET_KEY not configured; using an ephemeral development secret.")

    max_mb = int(os.environ.get("MAX_RECEIPT_SIZE_MB", "5"))
    default_upload = "/tmp/falcon_uploads/receipts" if is_vercel else "instance/uploads/receipts"
    upload_dir = Path(os.environ.get("UPLOAD_DIR", default_upload))
    if not upload_dir.is_absolute():
        upload_dir = BASE_DIR / upload_dir

    pg_dsn = resolve_postgres_dsn() if not (test_config and test_config.get("DATABASE_PATH")) else None
    db_target: str = pg_dsn if pg_dsn else str(resolve_db_path())

    app.config.update(
        SECRET_KEY=secret_key,
        DATABASE_PATH=db_target,
        UPLOAD_DIR=str(upload_dir),
        MAX_CONTENT_LENGTH=max_mb * 1024 * 1024,
        MAX_RECEIPT_BYTES=max_mb * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=is_prod or is_vercel or os.environ.get("SESSION_COOKIE_SECURE", "0") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
    )

    if test_config:
        app.config.update(test_config)

    Path(app.config["UPLOAD_DIR"]).mkdir(parents=True, exist_ok=True)
    homepage_media_dir = Path(app.config["UPLOAD_DIR"]).parent / "homepage"
    homepage_media_dir.mkdir(parents=True, exist_ok=True)
    app.config["HOMEPAGE_MEDIA_DIR"] = str(homepage_media_dir)
    init_db(app.config["DATABASE_PATH"])
    ensure_excel_templates()
    cache = CacheBackend()
    app.extensions["cache"] = cache

    def _invalidate_shipment_caches(awb: str | None = None) -> None:
        if awb:
            cache.delete(f"falcon:v1:track:{clean_str(awb).upper()}")
        else:
            cache.delete_prefix("falcon:v1:track:")
        cache.delete_prefix("falcon:v1:dash:")
        cache.delete("falcon:v1:shipments:couriers")

    def _invalidate_settings_caches() -> None:
        cache.delete("falcon:v1:pub:settings", "falcon:v1:pub:homepage")

    # On ephemeral Vercel showcase cold starts, seed demo tracking records & demo team once
    if (is_vercel or os.environ.get("AUTO_SEED_DEMO") == "1") and not test_config:
        conn_seed = get_connection(app.config["DATABASE_PATH"])
        try:
            user_count = conn_seed.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        finally:
            conn_seed.close()
        if user_count == 0:
            seed_demo_data(db_path=app.config["DATABASE_PATH"], upload_dir=app.config["UPLOAD_DIR"])

    # ---------- Request lifecycle & DB ----------

    def get_db() -> sqlite3.Connection:
        if "db" not in g:
            g.db = get_connection(app.config["DATABASE_PATH"])
        return g.db

    @app.teardown_appcontext
    def close_db(_exc: BaseException | None) -> None:
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def get_csrf_token() -> str:
        token = session.get("_csrf_token")
        if not token:
            token = secrets.token_urlsafe(32)
            session["_csrf_token"] = token
        return token

    def get_current_user() -> sqlite3.Row | None:
        if "current_user" in g:
            return g.current_user
        uid = session.get("user_id")
        if not uid:
            g.current_user = None
            return None
        row = get_db().execute(
            """
            SELECT id, name, email, phone, branch, role, is_active, deleted_at, created_at
            FROM users
            WHERE id = ? AND is_active = 1 AND deleted_at IS NULL
            """,
            (uid,),
        ).fetchone()
        if row is None:
            session.pop("user_id", None)
        g.current_user = row
        return row

    rate_lock = threading.Lock()
    rate_buckets: dict[str, deque[float]] = {}

    def _client_ip() -> str:
        forwarded = clean_str(request.headers.get("X-Forwarded-For"))
        if forwarded:
            return forwarded.split(",")[0].strip()
        return clean_str(request.remote_addr) or "unknown"

    def _rate_limit_check(bucket: str, limit: int, window_sec: int, *, record: bool = True) -> tuple[bool, int]:
        """Thread-safe sliding-window rate limiter; returns (allowed, retry_after_sec)."""
        now = time.monotonic()
        cutoff = now - window_sec
        with rate_lock:
            q = rate_buckets.get(bucket)
            if q is None:
                q = deque()
                rate_buckets[bucket] = q
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(window_sec - (now - q[0])) + 1)
                return False, retry_after
            if record:
                q.append(now)
            if len(rate_buckets) > 2048:
                stale = [k for k, vals in rate_buckets.items() if not vals or vals[-1] <= cutoff]
                for k in stale:
                    rate_buckets.pop(k, None)
            return True, 0

    def _rate_limit_reset(bucket: str) -> None:
        with rate_lock:
            rate_buckets.pop(bucket, None)

    @app.before_request
    def enforce_fetch_metadata_and_csrf() -> Any:
        # Reject unexpected cross-site browser API/XHR probes before touching auth or session
        if request.path.startswith("/api/"):
            sec_site = clean_str(request.headers.get("Sec-Fetch-Site")).lower()
            if sec_site == "cross-site":
                app.logger.warning("Security block cross-site API %s %s from %s", request.method, request.path, _client_ip())
                return jsonify({"error": "Cross-site API requests are not permitted."}), 403

        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            expected = session.get("_csrf_token")
            provided = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
            if not expected or not provided or not hmac.compare_digest(str(expected), str(provided)):
                app.logger.warning("Security block invalid CSRF %s %s from %s", request.method, request.path, _client_ip())
                return jsonify({"error": "Invalid or missing CSRF token. Refresh the page and try again."}), 403
        return None

    @app.after_request
    def apply_security_headers(response: Response) -> Response:
        is_https = request.is_secure or is_vercel or is_prod
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin-allow-popups")

        if request.path.startswith("/static/") or request.path in ("/favicon.ico", "/robots.txt", "/sitemap.xml"):
            response.headers.setdefault("Cross-Origin-Resource-Policy", "cross-origin")
        else:
            response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")

        if request.path == "/app" or request.path.startswith("/app/"):
            response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=(), payment=(), usb=()"
        else:
            response.headers.setdefault(
                "Permissions-Policy",
                "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
            )

        if is_https:
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains; preload",
            )

        is_app_route = (
            request.path == "/app"
            or request.path.startswith("/app/")
            or request.path.startswith("/static/js/vendor/tesseract/")
        )
        script_src = "script-src 'self' 'wasm-unsafe-eval'; " if is_app_route else "script-src 'self'; "
        worker_src = "worker-src 'self' blob:; " if is_app_route else "worker-src 'self'; "
        connect_src = "connect-src 'self' blob: data:; " if is_app_route else "connect-src 'self'; "
        csp = (
            "default-src 'self'; "
            "img-src 'self' data: blob:; "
            "style-src 'self' 'unsafe-inline'; "
            + script_src
            + worker_src
            + "font-src 'self'; "
            + connect_src
            + "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'self';"
        )
        if is_https:
            csp += " upgrade-insecure-requests;"
        response.headers.setdefault("Content-Security-Policy", csp)

        # Cache & search indexing policies
        if request.path.startswith("/static/"):
            if response.status_code == 200:
                if "v" in request.args:
                    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
                else:
                    response.headers["Cache-Control"] = "public, max-age=86400, stale-while-revalidate=604800"
        elif request.path.startswith("/api/") or request.path == "/app" or request.path.startswith("/app/"):
            response.headers["Cache-Control"] = "no-store, private"
            response.headers["Pragma"] = "no-cache"
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
            response.headers.add("Vary", "Cookie")
            response.headers.add("Vary", "Sec-Fetch-Site")
        elif request.path.startswith("/media/") or request.path.startswith("/download/"):
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        elif request.path in ("/", "/about", "/track"):
            response.headers.setdefault("Cache-Control", "public, max-age=0, must-revalidate")
            if request.path == "/track" and clean_str(request.args.get("awb")):
                response.headers["X-Robots-Tag"] = "noindex, follow"

        # Brotli / Gzip response compression for WSGI/local servers (Vercel edge handles br in prod)
        if (
            not is_vercel
            and not response.direct_passthrough
            and "Content-Encoding" not in response.headers
            and response.status_code == 200
        ):
            ctype = (response.mimetype or "").lower()
            if ctype in (
                "text/html",
                "text/css",
                "text/plain",
                "text/csv",
                "application/json",
                "application/javascript",
                "text/javascript",
                "application/xml",
                "image/svg+xml",
            ):
                accept_enc = request.headers.get("Accept-Encoding", "").lower()
                raw_data = response.get_data()
                if len(raw_data) >= 512:
                    if "br" in accept_enc and _brotli is not None:
                        response.set_data(_brotli.compress(raw_data, quality=4))
                        response.headers["Content-Encoding"] = "br"
                        response.headers["Content-Length"] = str(len(response.get_data()))
                        response.headers.add("Vary", "Accept-Encoding")
                    elif "gzip" in accept_enc:
                        response.set_data(gzip.compress(raw_data, compresslevel=5))
                        response.headers["Content-Encoding"] = "gzip"
                        response.headers["Content-Length"] = str(len(response.get_data()))
                        response.headers.add("Vary", "Accept-Encoding")

        return response

    @app.errorhandler(RequestEntityTooLarge)
    def handle_file_too_large(_err: RequestEntityTooLarge) -> tuple[Response, int]:
        limit_mb = int(app.config["MAX_RECEIPT_BYTES"] // (1024 * 1024))
        return jsonify({"error": f"Uploaded file exceeds the {limit_mb} MB size limit."}), 413

    # ---------- Auth decorators ----------

    def login_required(fn: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            user = get_current_user()
            if user is None:
                return jsonify({"error": "Authentication required."}), 401
            return fn(*args, **kwargs)

        return wrapper

    def role_required(*allowed_roles: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        effective_allowed = set(allowed_roles)
        if "admin" in effective_allowed:
            effective_allowed.add("super_admin")
        if "operator" in effective_allowed:
            effective_allowed.update({"staff", "admin", "super_admin"})

        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            @functools.wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                user = get_current_user()
                if user is None:
                    return jsonify({"error": "Authentication required."}), 401
                if user["role"] not in effective_allowed:
                    app.logger.warning(
                        "RBAC denied role=%s on %s %s from %s",
                        user["role"],
                        request.method,
                        request.path,
                        _client_ip(),
                    )
                    return jsonify({"error": "You do not have permission for this action."}), 403
                return fn(*args, **kwargs)

            return wrapper

        return decorator

    # ---------- Helpers ----------

    def _public_settings(conn: sqlite3.Connection) -> dict[str, Any]:
        cached = cache.get_json("falcon:v1:pub:settings")
        if isinstance(cached, dict):
            return cached
        row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
        if row is None:
            payload = {
                "workspace_name": "Falcon Logistics",
                "support_email": "contact@falconlogistic.in",
                "support_phone": "+91 9028 63 7494",
                "support_address": "Shop No 8, Wadhvani Plaza, Pimpri, Pune - 411018",
                "hero_bg_opacity": 24,
            }
        else:
            keys = row.keys()
            opacity = int(row["hero_bg_opacity"]) if "hero_bg_opacity" in keys and row["hero_bg_opacity"] is not None else 24
            payload = {
                "workspace_name": row["workspace_name"],
                "support_email": row["support_email"],
                "support_phone": row["support_phone"],
                "support_address": row["support_address"],
                "hero_bg_opacity": max(0, min(100, opacity)),
            }
        cache.set_json("falcon:v1:pub:settings", payload, ttl_seconds=300)
        return payload

    def _serialize_user(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "email": row["email"],
            "phone": row["phone"],
            "branch": row["branch"],
            "role": row["role"],
            "is_active": bool(row["is_active"]),
            "deleted_at": row["deleted_at"],
            "created_at": row["created_at"],
        }

    def _load_shipment_relations_map(
        conn: Any,
        shipment_ids: list[int],
    ) -> dict[int, dict[str, list[dict[str, Any]]]]:
        """Batch-load invoices, E-Way bills, and parcels for one or more shipments (zero N+1 queries)."""
        out: dict[int, dict[str, list[dict[str, Any]]]] = {
            sid: {"invoices": [], "parcels": []} for sid in shipment_ids
        }
        if not shipment_ids:
            return out

        placeholders = ", ".join("?" for _ in shipment_ids)
        inv_rows = conn.execute(
            f"""
            SELECT id, shipment_id, position, invoice_number, invoice_amount
            FROM shipment_invoices
            WHERE shipment_id IN ({placeholders})
            ORDER BY shipment_id ASC, position ASC, id ASC
            """,
            shipment_ids,
        ).fetchall()

        inv_map: dict[int, dict[str, Any]] = {}
        inv_ids: list[int] = []
        for ir in inv_rows:
            inv_id = int(ir["id"])
            sid = int(ir["shipment_id"])
            item = {
                "id": inv_id,
                "position": ir["position"],
                "invoice_number": ir["invoice_number"],
                "invoice_amount": round(float(ir["invoice_amount"] or 0.0), 2),
                "eway_bills": [],
            }
            inv_map[inv_id] = item
            inv_ids.append(inv_id)
            out[sid]["invoices"].append(item)

        if inv_ids:
            ewb_ph = ", ".join("?" for _ in inv_ids)
            ewb_rows = conn.execute(
                f"""
                SELECT invoice_id, eway_bill_number
                FROM shipment_invoice_eway_bills
                WHERE invoice_id IN ({ewb_ph})
                ORDER BY invoice_id ASC, position ASC, id ASC
                """,
                inv_ids,
            ).fetchall()
            for er in ewb_rows:
                parent = inv_map.get(int(er["invoice_id"]))
                if parent is not None:
                    parent["eway_bills"].append(er["eway_bill_number"])

        parcel_rows = conn.execute(
            f"""
            SELECT id, shipment_id, position, length, width, height, weight_per_box, box_count, total_weight
            FROM shipment_parcels
            WHERE shipment_id IN ({placeholders})
            ORDER BY shipment_id ASC, position ASC, id ASC
            """,
            shipment_ids,
        ).fetchall()
        for pr in parcel_rows:
            sid = int(pr["shipment_id"])
            out[sid]["parcels"].append(
                {
                    "id": int(pr["id"]),
                    "position": pr["position"],
                    "length": round(float(pr["length"]), 2),
                    "width": round(float(pr["width"]), 2),
                    "height": round(float(pr["height"]), 2),
                    "weight_per_box": round(float(pr["weight_per_box"]), 3),
                    "box_count": int(pr["box_count"]),
                    "total_weight": round(float(pr["total_weight"]), 3),
                }
            )
        return out

    def _save_shipment_relations(conn: Any, shipment_id: int, data: dict[str, Any], now: str) -> None:
        """Persist relational invoices, E-Way bills, and parcel dimensions atomically inside a transaction."""
        invoices = data.get("invoices")
        if isinstance(invoices, list):
            conn.execute("DELETE FROM shipment_invoices WHERE shipment_id = ?", (shipment_id,))
            for pos, inv in enumerate(invoices, start=1):
                cur_inv = conn.execute(
                    """
                    INSERT INTO shipment_invoices (shipment_id, position, invoice_number, invoice_amount, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (shipment_id, pos, inv["invoice_number"], inv["invoice_amount"], now, now),
                )
                inv_id = cur_inv.lastrowid
                for e_pos, ewb in enumerate(inv.get("eway_bills") or [], start=1):
                    conn.execute(
                        """
                        INSERT INTO shipment_invoice_eway_bills (invoice_id, position, eway_bill_number, created_at)
                        VALUES (?, ?, ?, ?)
                        """,
                        (inv_id, e_pos, ewb, now),
                    )
        elif data.get("invoice_no") or data.get("invoice_val") is not None or data.get("eway_bill_no"):
            conn.execute("DELETE FROM shipment_invoices WHERE shipment_id = ?", (shipment_id,))
            fallback_inv_no = clean_str(data.get("invoice_no")) or f"INV-{clean_str(data.get('awb'))}"
            fallback_amt = round(float(data["invoice_val"]), 2) if data.get("invoice_val") is not None else 0.0
            cur_inv = conn.execute(
                """
                INSERT INTO shipment_invoices (shipment_id, position, invoice_number, invoice_amount, created_at, updated_at)
                VALUES (?, 1, ?, ?, ?, ?)
                """,
                (shipment_id, fallback_inv_no[:64], fallback_amt, now, now),
            )
            inv_id = cur_inv.lastrowid
            if data.get("eway_bill_no"):
                for e_pos, ewb in enumerate([clean_str(x) for x in str(data["eway_bill_no"]).split(",") if clean_str(x)], start=1):
                    conn.execute(
                        """
                        INSERT INTO shipment_invoice_eway_bills (invoice_id, position, eway_bill_number, created_at)
                        VALUES (?, ?, ?, ?)
                        """,
                        (inv_id, e_pos, ewb[:64], now),
                    )

        parcels = data.get("parcels")
        if isinstance(parcels, list):
            conn.execute("DELETE FROM shipment_parcels WHERE shipment_id = ?", (shipment_id,))
            for pos, p in enumerate(parcels, start=1):
                conn.execute(
                    """
                    INSERT INTO shipment_parcels (
                        shipment_id, position, length, width, height, weight_per_box, box_count, total_weight, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        shipment_id,
                        pos,
                        p["length"],
                        p["width"],
                        p["height"],
                        p["weight_per_box"],
                        p["box_count"],
                        p["total_weight"],
                        now,
                        now,
                    ),
                )

    def _serialize_shipment(
        row: sqlite3.Row,
        relations: dict[str, list[dict[str, Any]]] | None = None,
    ) -> dict[str, Any]:
        has_receipt = bool(row["receipt_stored_name"])
        mime = row["receipt_mime_type"] or ""
        keys = row.keys()
        raw_boxes = row["box_dimensions"] if "box_dimensions" in keys else "[]"
        try:
            box_dims = json.loads(raw_boxes) if isinstance(raw_boxes, str) and raw_boxes else []
            if not isinstance(box_dims, list):
                box_dims = []
        except ValueError:
            box_dims = []

        rel_invoices = list((relations or {}).get("invoices") or [])
        rel_parcels = list((relations or {}).get("parcels") or [])

        # Backward-compatible fallback for historical shipments created prior to relational child tables
        if not rel_invoices and (row["invoice_no"] or row["invoice_val"] is not None or row["eway_bill_no"]):
            ewbs = [clean_str(x) for x in str(row["eway_bill_no"] or "").split(",") if clean_str(x)]
            rel_invoices = [
                {
                    "id": None,
                    "position": 1,
                    "invoice_number": clean_str(row["invoice_no"]),
                    "invoice_amount": round(float(row["invoice_val"]), 2) if row["invoice_val"] is not None else 0.0,
                    "eway_bills": ewbs,
                }
            ]

        if not rel_parcels:
            legacy_boxes = max(1, int(row["pieces"] or 1))
            legacy_wt = float(row["actual_weight"] or 0.5)
            per_box_wt = round(legacy_wt / legacy_boxes, 3) if legacy_boxes > 0 else legacy_wt
            first_l = row["length"] if row["length"] and row["length"] > 0 else (
                box_dims[0].get("length") if box_dims and box_dims[0].get("length") else None
            )
            first_w = row["width"] if row["width"] and row["width"] > 0 else (
                box_dims[0].get("width") if box_dims and box_dims[0].get("width") else None
            )
            first_h = row["height"] if row["height"] and row["height"] > 0 else (
                box_dims[0].get("height") if box_dims and box_dims[0].get("height") else None
            )
            if first_l and first_w and first_h:
                rel_parcels = [
                    {
                        "id": None,
                        "position": 1,
                        "length": round(float(first_l), 2),
                        "width": round(float(first_w), 2),
                        "height": round(float(first_h), 2),
                        "weight_per_box": per_box_wt,
                        "box_count": legacy_boxes,
                        "total_weight": round(legacy_wt, 3),
                    }
                ]

        total_boxes = sum(int(p["box_count"]) for p in rel_parcels) if rel_parcels else int(row["pieces"] or 1)
        total_weight = (
            round(sum(float(p["total_weight"]) for p in rel_parcels), 3)
            if rel_parcels
            else round(float(row["actual_weight"] or 0.0), 3)
        )
        total_invoice_amount = (
            round(sum(float(inv["invoice_amount"] or 0.0) for inv in rel_invoices), 2)
            if rel_invoices
            else (round(float(row["invoice_val"]), 2) if row["invoice_val"] is not None else 0.0)
        )

        return {
            "id": row["id"],
            "awb": row["awb"],
            "tracking_number": row["tracking_number"] if "tracking_number" in keys and row["tracking_number"] else "",
            "customer_reference": row["customer_reference"] if "customer_reference" in keys and row["customer_reference"] else "",
            "booking_date": row["booking_date"],
            "booking_type": row["booking_type"],
            "shipment_type": row["shipment_type"],
            "courier_company": row["courier_company"],
            "shipment_mode": row["shipment_mode"],
            "content_type": row["content_type"],
            "service_type": row["service_type"],
            "vehicle_number": row["vehicle_number"],
            "vehicle_type": row["vehicle_type"],
            "status": row["status"],
            "delivery_date": row["delivery_date"],
            "branch": row["branch"],
            "consignor_name": row["consignor_name"],
            "consignor_phone": row["consignor_phone"],
            "consignor_email": row["consignor_email"],
            "consignor_address": row["consignor_address"],
            "consignor_city": row["consignor_city"],
            "consignor_state": row["consignor_state"],
            "consignor_country": row["consignor_country"],
            "consignor_pincode": row["consignor_pincode"],
            "receiver_name": row["receiver_name"],
            "receiver_phone": row["receiver_phone"],
            "receiver_email": row["receiver_email"],
            "receiver_address": row["receiver_address"],
            "receiver_city": row["receiver_city"],
            "receiver_state": row["receiver_state"],
            "receiver_country": row["receiver_country"],
            "receiver_pincode": row["receiver_pincode"],
            "product_name": row["product_name"],
            "pieces": row["pieces"],
            "actual_weight": row["actual_weight"],
            "length": row["length"],
            "width": row["width"],
            "height": row["height"],
            "box_dimensions": box_dims,
            "parcels": rel_parcels,
            "invoices": rel_invoices,
            "total_boxes": total_boxes,
            "total_weight": total_weight,
            "total_invoice_amount": total_invoice_amount,
            "risk_cover_type": row["risk_cover_type"],
            "invoice_val": row["invoice_val"],
            "other_charges": row["other_charges"],
            "is_fuel_charge_applied": bool(row["is_fuel_charge_applied"]),
            "invoice_no": row["invoice_no"],
            "eway_bill_no": row["eway_bill_no"],
            "rate": row["rate"],
            "is_cod": bool(row["is_cod"]),
            "cod_amount": row["cod_amount"],
            "internal_note": row["internal_note"],
            "has_receipt": has_receipt,
            "receipt_original_name": row["receipt_original_name"] if has_receipt else None,
            "receipt_mime_type": mime if has_receipt else None,
            "receipt_is_image": has_receipt and mime.startswith("image/"),
            "receipt_size": row["receipt_size"] if has_receipt else None,
            "receipt_uploaded_at": row["receipt_uploaded_at"] if has_receipt else None,
            "receipt_url": f"/api/shipments/{row['id']}/receipt" if has_receipt else None,
            "is_sample": bool(row["is_sample"]),
            "archived_at": row["archived_at"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def _save_uploaded_media(
        file_storage: Any,
        *,
        target_dir: Path,
        prefix: str,
        allow_pdf: bool = True,
    ) -> tuple[str, str, str, int, bytes]:
        """Validate magic bytes & size, persisting upload safely with a UUID name."""
        original = secure_filename(file_storage.filename or "upload")
        ext = Path(original).suffix.lower()
        data = file_storage.read(app.config["MAX_RECEIPT_BYTES"] + 1)
        if not data:
            raise ValueError("Uploaded file is empty.")
        if len(data) > app.config["MAX_RECEIPT_BYTES"]:
            limit_mb = int(app.config["MAX_RECEIPT_BYTES"] // (1024 * 1024))
            raise ValueError(f"File exceeds maximum size of {limit_mb} MB.")

        mime = detect_receipt_mime(ext, data[:32])
        if not mime or (not allow_pdf and not mime.startswith("image/")):
            allowed_label = "PNG, JPG, WEBP, or PDF" if allow_pdf else "PNG, JPG, or WEBP image"
            raise ValueError(f"Unsupported or invalid file. Upload a valid {allowed_label}.")

        stored_name = f"{prefix}_{uuid.uuid4().hex}{ext}"
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            (target_dir / stored_name).write_bytes(data)
        except OSError:
            pass
        return stored_name, original or stored_name, mime, len(data), data

    def _save_receipt_file(
        file_storage: Any,
        *,
        conn: Any = None,
        awb: str = "",
    ) -> tuple[str, str, str, int, bytes | None, dict[str, Any] | None]:
        """Validate receipt upload, optimize oversized photos, and upload to Google Drive when linked."""
        original = secure_filename(file_storage.filename or "upload")
        ext = Path(original).suffix.lower()
        data = file_storage.read(app.config["MAX_RECEIPT_BYTES"] + 1)
        if not data:
            raise ValueError("Uploaded file is empty.")
        if len(data) > app.config["MAX_RECEIPT_BYTES"]:
            limit_mb = int(app.config["MAX_RECEIPT_BYTES"] // (1024 * 1024))
            raise ValueError(f"File exceeds maximum size of {limit_mb} MB.")

        mime = detect_receipt_mime(ext, data[:32])
        if not mime:
            raise ValueError("Unsupported or invalid file. Upload a valid PNG, JPG, WEBP, or PDF.")

        data, mime, opt_name = optimize_receipt_bytes(data, mime, original or f"receipt{ext}")
        opt_ext = Path(opt_name).suffix.lower() or ext

        if conn is not None:
            gd_cfg = get_active_gdrive_config(conn)
            if gd_cfg["connected"]:
                try:
                    drive_res = upload_receipt_to_drive(
                        conn,
                        awb=awb or "SHIPMENT",
                        raw_bytes=data,
                        mime_type=mime,
                        original_name=opt_name,
                    )
                    return drive_res["stored_name"], opt_name, mime, len(data), None, drive_res
                except Exception as exc:
                    app.logger.warning("Google Drive upload failed, falling back to DB blob: %s", exc)

        stored_name = f"rcpt_{uuid.uuid4().hex}{opt_ext}"
        target_dir = Path(app.config["UPLOAD_DIR"])
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            (target_dir / stored_name).write_bytes(data)
        except OSError:
            pass
        return stored_name, opt_name, mime, len(data), data, None

    def _serve_media_response(
        conn: sqlite3.Connection,
        directory: str,
        stored_name: str,
        *,
        mimetype: str,
        disposition: str | None = None,
        max_age: int | None = None,
    ) -> Any:
        if stored_name and stored_name.startswith("gdrive:"):
            file_id = stored_name.split(":", 1)[1].strip()
            if not file_id:
                return None
            try:
                blob_bytes, blob_mime = download_file_from_drive(conn, file_id)
            except Exception as exc:
                app.logger.warning("Google Drive download failed for %s: %s", file_id, exc)
                return None
            resp = Response(blob_bytes, mimetype=mimetype or blob_mime)
            if max_age is not None:
                resp.headers["Cache-Control"] = f"public, max-age={max_age}"
            if disposition:
                resp.headers["Content-Disposition"] = disposition
            return resp

        safe_stored = Path(stored_name).name
        target_dir = Path(directory)
        if (target_dir / safe_stored).is_file():
            resp = send_from_directory(
                str(target_dir),
                safe_stored,
                mimetype=mimetype,
                as_attachment=False,
                max_age=max_age,
            )
        else:
            blob = load_media_blob(conn, safe_stored)
            if not blob:
                return None
            blob_bytes, blob_mime = blob
            resp = Response(blob_bytes, mimetype=mimetype or blob_mime)
            if max_age is not None:
                resp.headers["Cache-Control"] = f"public, max-age={max_age}"
        if disposition:
            resp.headers["Content-Disposition"] = disposition
        return resp

    def _delete_media_on_disk(directory: str, stored_name: str | None) -> None:
        if not stored_name:
            return
        safe_name = Path(stored_name).name
        target = Path(directory) / safe_name
        try:
            if target.is_file():
                target.unlink()
        except OSError:
            pass

    def _delete_receipt_on_disk(stored_name: str | None) -> None:
        _delete_media_on_disk(app.config["UPLOAD_DIR"], stored_name)

    def _homepage_payload(conn: sqlite3.Connection) -> dict[str, Any]:
        """Return persisted hero background image and opacity."""
        cached = cache.get_json("falcon:v1:pub:homepage")
        if isinstance(cached, dict):
            return cached
        pub = _public_settings(conn)
        row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
        bg_stored = row["hero_bg_stored_name"] if row and "hero_bg_stored_name" in row.keys() else None
        bg_url = f"/media/homepage/{bg_stored}" if bg_stored else "/static/images/slides/slide-3-falcon.webp"

        payload = {
            "hero_bg_opacity": pub["hero_bg_opacity"],
            "hero_bg_url": bg_url,
            "hero_bg_fallback_url": "/static/images/slides/slide-3-falcon.jpg",
            "hero_bg_is_custom": bool(bg_stored),
        }
        cache.set_json("falcon:v1:pub:homepage", payload, ttl_seconds=300)
        return payload

    def _shipment_events(conn: sqlite3.Connection, row: sqlite3.Row) -> list[dict[str, Any]]:
        events = conn.execute(
            """
            SELECT id, status, location, note, event_at
            FROM shipment_status_events
            WHERE shipment_id = ?
            ORDER BY event_at ASC, id ASC
            """,
            (row["id"],),
        ).fetchall()
        if not events:
            return [
                {
                    "id": 0,
                    "status": row["status"],
                    "location": row["consignor_city"] or row["branch"],
                    "note": "Recorded shipment status",
                    "event_at": row["created_at"],
                }
            ]
        return [
            {
                "id": e["id"],
                "status": e["status"],
                "location": e["location"],
                "note": e["note"],
                "event_at": e["event_at"],
            }
            for e in events
        ]

    def _extract_payload() -> dict[str, Any]:
        if request.is_json:
            body = request.get_json(silent=True)
            return body if isinstance(body, dict) else {}
        return request.form.to_dict()

    def _build_shipment_filter(args: Any) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        archived = clean_str(args.get("archived") or "0").lower()
        if archived == "1":
            clauses.append("archived_at IS NOT NULL")
        elif archived != "all":
            clauses.append("archived_at IS NULL")

        q = clean_str(args.get("q"))
        if q:
            like = f"%{q}%"
            clauses.append(
                "("
                "awb LIKE ? OR receiver_name LIKE ? OR consignor_name LIKE ? OR "
                "consignor_city LIKE ? OR receiver_city LIKE ? OR "
                "consignor_pincode LIKE ? OR receiver_pincode LIKE ?"
                ")"
            )
            params.extend([like] * 7)

        status = clean_str(args.get("status"))
        if status and status.lower() != "all":
            clauses.append("status = ?")
            params.append(status)

        courier = clean_str(args.get("courier"))
        if courier and courier.lower() != "all":
            clauses.append("courier_company = ?")
            params.append(courier)

        branch = clean_str(args.get("branch"))
        if branch and branch.lower() != "all":
            clauses.append("branch = ?")
            params.append(branch)

        date_from = clean_str(args.get("date_from"))
        if date_from:
            clauses.append("booking_date >= ?")
            params.append(date_from)

        date_to = clean_str(args.get("date_to"))
        if date_to:
            clauses.append("booking_date <= ?")
            params.append(date_to)

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        return where_sql, params

    # ---------- HTML Surface & SEO Routes ----------

    def _site_origin() -> str:
        configured = os.environ.get("PUBLIC_SITE_URL", "").strip().rstrip("/")
        if configured:
            return configured
        if is_vercel and "falconlogistics-winj" in request.host:
            return "https://falconlogistics-winj.vercel.app"
        return request.url_root.rstrip("/")

    def _seo_context(canonical_path: str) -> dict[str, str]:
        origin = _site_origin()
        return {
            "site_url": origin,
            "canonical_url": f"{origin}{canonical_path}",
            "og_image": f"{origin}/static/images/slides/slide-3-falcon.jpg",
            "logo_url": f"{origin}/static/falcon-logo.png",
            "google_site_verification": os.environ.get("GOOGLE_SITE_VERIFICATION", "").strip(),
        }

    @app.get("/")
    def home_page() -> str:
        conn = get_db()
        contact = _public_settings(conn)
        homepage = _homepage_payload(conn)
        return render_template("index.html", contact=contact, homepage=homepage, seo=_seo_context("/"))

    @app.get("/media/homepage/<path:stored_name>")
    def serve_homepage_media(stored_name: str) -> Any:
        safe_name = Path(stored_name).name
        if safe_name != stored_name or not re.fullmatch(r"hp_[a-f0-9]+\.(png|jpg|jpeg|webp)", safe_name):
            return jsonify({"error": "Media file not found."}), 404
        resp = _serve_media_response(
            get_db(),
            app.config["HOMEPAGE_MEDIA_DIR"],
            safe_name,
            mimetype="",
            max_age=3600,
        )
        if resp is None:
            return jsonify({"error": "Media file not found."}), 404
        return resp

    @app.get("/about")
    def about_page() -> str:
        contact = _public_settings(get_db())
        return render_template("about.html", contact=contact, seo=_seo_context("/about"))

    @app.get("/track")
    def track_page() -> str:
        contact = _public_settings(get_db())
        initial_awb = clean_str(request.args.get("awb")).upper()
        return render_template("track.html", contact=contact, initial_awb=initial_awb, seo=_seo_context("/track"))

    @app.get("/robots.txt")
    def robots_txt() -> Response:
        origin = _site_origin()
        lines = [
            "User-agent: *",
            "Allow: /",
            "Allow: /about",
            "Allow: /track",
            "Disallow: /app",
            "Disallow: /app/",
            "Disallow: /api/",
            "Disallow: /media/",
            "Disallow: /download/",
            "",
            f"Sitemap: {origin}/sitemap.xml",
            "",
        ]
        return Response("\n".join(lines), mimetype="text/plain; charset=utf-8")

    @app.get("/sitemap.xml")
    def sitemap_xml() -> Response:
        origin = _site_origin()
        today_str = date.today().isoformat()
        entries = [
            ("/", today_str, "weekly", "1.0"),
            ("/track", today_str, "daily", "0.9"),
            ("/about", today_str, "monthly", "0.8"),
        ]
        url_nodes = []
        for path, lastmod, freq, prio in entries:
            loc = xml_escape(f"{origin}{path}")
            url_nodes.append(
                f"  <url>\n"
                f"    <loc>{loc}</loc>\n"
                f"    <lastmod>{lastmod}</lastmod>\n"
                f"    <changefreq>{freq}</changefreq>\n"
                f"    <priority>{prio}</priority>\n"
                f"  </url>"
            )
        xml_body = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(url_nodes)
            + "\n</urlset>\n"
        )
        return Response(xml_body, mimetype="application/xml; charset=utf-8")

    @app.get("/app")
    @app.get("/app/<path:subpath>")
    def workspace_page(subpath: str = "") -> str:
        csrf_token = get_csrf_token()
        return render_template(
            "app.html",
            csrf_token=csrf_token,
            options={
                "booking_types": list(VALID_BOOKING_TYPES),
                "shipment_types": list(VALID_SHIPMENT_TYPES),
                "shipment_modes": list(VALID_SHIPMENT_MODES),
                "content_types": list(VALID_CONTENT_TYPES),
                "service_types": list(VALID_SERVICE_TYPES),
                "statuses": list(VALID_STATUSES),
                "couriers": list(COURIER_PARTNERS),
                "risk_cover_types": list(VALID_RISK_COVER_TYPES),
                "vehicle_types": list(VALID_VEHICLE_TYPES),
                "roles": list(VALID_ROLES),
                "max_receipt_mb": int(app.config["MAX_RECEIPT_BYTES"] // (1024 * 1024)),
            },
        )

    @app.get("/favicon.ico")
    def favicon() -> Response:
        return send_from_directory(app.static_folder, "falcon-logo.png", mimetype="image/png")

    @app.get("/download/falcon-logistics.apk")
    def download_android_apk() -> Response | tuple[Response, int]:
        apk_path = BASE_DIR / "falcon-logistics.apk"
        if not apk_path.is_file():
            return jsonify({"error": "Android APK has not been built on this host."}), 404
        return send_file(
            apk_path,
            mimetype="application/vnd.android.package-archive",
            as_attachment=True,
            download_name="falcon-logistics.apk",
        )

    # ---------- Health & Auth API ----------

    @app.get("/api/options")
    @login_required
    def api_options() -> tuple[Response, int]:
        return jsonify(
            {
                "booking_types": list(VALID_BOOKING_TYPES),
                "shipment_types": list(VALID_SHIPMENT_TYPES),
                "shipment_modes": list(VALID_SHIPMENT_MODES),
                "content_types": list(VALID_CONTENT_TYPES),
                "service_types": list(VALID_SERVICE_TYPES),
                "statuses": list(VALID_STATUSES),
                "couriers": list(COURIER_PARTNERS),
                "risk_cover_types": list(VALID_RISK_COVER_TYPES),
                "vehicle_types": list(VALID_VEHICLE_TYPES),
                "roles": list(VALID_ROLES),
            }
        ), 200

    @app.get("/api/health")
    def health_check() -> tuple[Response, int]:
        try:
            get_db().execute("SELECT 1").fetchone()
            return jsonify({"status": "ok", "database": "ok", "cache": cache.status()}), 200
        except Exception:
            return jsonify({"status": "error", "database": "unavailable", "cache": cache.status()}), 500

    @app.get("/api/auth/session")
    def auth_session() -> Response:
        user = get_current_user()
        has_users = get_db().execute("SELECT COUNT(*) AS c FROM users WHERE deleted_at IS NULL").fetchone()["c"] > 0
        return jsonify(
            {
                "authenticated": user is not None,
                "user": _serialize_user(user) if user else None,
                "csrf_token": get_csrf_token(),
                "has_users": has_users,
            }
        )

    @app.post("/api/auth/login")
    def auth_login() -> tuple[Response, int]:
        login_bucket = f"login:{_client_ip()}"
        allowed, retry_after = _rate_limit_check(login_bucket, limit=15, window_sec=300, record=False)
        if not allowed:
            app.logger.warning("Rate limit exceeded on login from %s", _client_ip())
            resp = jsonify({"error": f"Too many sign-in attempts. Wait {retry_after} seconds and try again."})
            resp.headers["Retry-After"] = str(retry_after)
            return resp, 429

        body = _extract_payload()
        email = clean_str(body.get("email")).lower()
        password = str(body.get("password") or "")
        if not email or not password:
            _rate_limit_check(login_bucket, limit=15, window_sec=300, record=True)
            return jsonify({"error": "Email and password are required."}), 400

        row = get_db().execute(
            """
            SELECT id, name, email, phone, branch, role, password_hash, is_active, deleted_at, created_at
            FROM users
            WHERE email = ?
            """,
            (email,),
        ).fetchone()

        if row is None or not check_password_hash(row["password_hash"], password):
            _rate_limit_check(login_bucket, limit=15, window_sec=300, record=True)
            app.logger.warning("Failed login attempt from %s", _client_ip())
            return jsonify({"error": "Invalid email or password."}), 401
        if row["deleted_at"] is not None or not row["is_active"]:
            _rate_limit_check(login_bucket, limit=15, window_sec=300, record=True)
            return jsonify({"error": "This account is inactive. Contact your administrator."}), 403

        _rate_limit_reset(login_bucket)
        csrf_token = secrets.token_urlsafe(32)
        session.clear()
        session.permanent = True
        session["user_id"] = row["id"]
        session["_csrf_token"] = csrf_token
        g.current_user = row
        return jsonify({"user": _serialize_user(row), "csrf_token": csrf_token}), 200

    @app.post("/api/auth/logout")
    def auth_logout() -> Response:
        session.clear()
        new_csrf = get_csrf_token()
        resp = jsonify({"ok": True, "csrf_token": new_csrf})
        if request.is_secure or is_vercel or is_prod:
            resp.headers["Clear-Site-Data"] = '"cookies", "storage", "cache"'
        return resp

    # ---------- Public Tracking API (No PII) ----------

    def _public_route_label(city: str, state: str, country: str, pincode: str = "") -> str:
        parts = [p for p in (city or pincode, state) if p]
        if country and country.lower() != "india":
            parts.append(country)
        return ", ".join(parts) if parts else "Origin / Destination"

    @app.get("/api/public/track/<awb>")
    def public_track(awb: str) -> tuple[Response, int]:
        track_bucket = f"track:{_client_ip()}"
        allowed, retry_after = _rate_limit_check(track_bucket, limit=60, window_sec=60, record=True)
        if not allowed:
            resp = jsonify({"error": "Too many tracking lookups. Please wait a moment and try again."})
            resp.headers["Retry-After"] = str(retry_after)
            return resp, 429

        cleaned_awb = clean_str(awb).upper()
        if not cleaned_awb or len(cleaned_awb) > 40:
            return jsonify({"error": "Please enter a valid AWB number."}), 400

        cache_key = f"falcon:v1:track:{cleaned_awb}"
        cached_track = cache.get_json(cache_key)
        if isinstance(cached_track, dict):
            return jsonify(cached_track), 200

        conn = get_db()
        row = conn.execute(
            "SELECT * FROM shipments WHERE (awb = ? OR (tracking_number != '' AND tracking_number = ?)) AND archived_at IS NULL",
            (cleaned_awb, cleaned_awb),
        ).fetchone()
        if row is None:
            return jsonify({"error": f"No shipment found for AWB '{cleaned_awb}'."}), 404

        has_receipt = bool(row["receipt_stored_name"])
        mime = row["receipt_mime_type"] or ""
        events = _shipment_events(conn, row)

        payload_out = {
            "awb": row["awb"],
            "status": row["status"],
            "courier_company": row["courier_company"],
            "shipment_mode": row["shipment_mode"],
            "service_type": row["service_type"],
            "shipment_type": row["shipment_type"],
            "booking_date": row["booking_date"],
            "delivery_date": row["delivery_date"],
            "origin": _public_route_label(
                row["consignor_city"], row["consignor_state"], row["consignor_country"], row["consignor_pincode"]
            ),
            "destination": _public_route_label(
                row["receiver_city"], row["receiver_state"], row["receiver_country"], row["receiver_pincode"]
            ),
            "has_receipt": has_receipt,
            "receipt_is_image": has_receipt and mime.startswith("image/"),
            "receipt_name": row["receipt_original_name"] if has_receipt else None,
            "receipt_url": f"/api/public/track/{row['awb']}/receipt" if has_receipt else None,
            "events": events,
        }
        cache.set_json(cache_key, payload_out, ttl_seconds=120)
        return jsonify(payload_out), 200

    @app.get("/api/public/track/<awb>/receipt")
    def public_track_receipt(awb: str) -> Any:
        cleaned_awb = clean_str(awb).upper()
        row = get_db().execute(
            """
            SELECT receipt_stored_name, receipt_original_name, receipt_mime_type
            FROM shipments
            WHERE awb = ? AND archived_at IS NULL
            """,
            (cleaned_awb,),
        ).fetchone()
        if row is None or not row["receipt_stored_name"]:
            return jsonify({"error": "Receipt not found for this AWB."}), 404

        safe_dl = secure_filename(row["receipt_original_name"] or f"{cleaned_awb}-receipt")
        resp = _serve_media_response(
            get_db(),
            app.config["UPLOAD_DIR"],
            row["receipt_stored_name"],
            mimetype=row["receipt_mime_type"] or "application/octet-stream",
            disposition=f'inline; filename="{safe_dl}"',
        )
        if resp is None:
            return jsonify({"error": "Receipt file is unavailable."}), 404
        return resp

    # ---------- Dashboard Aggregates ----------

    @app.get("/api/dashboard")
    @login_required
    def dashboard_data() -> Response:
        conn = get_db()
        branch = clean_str(request.args.get("branch"))
        branch_key = branch.lower() if (branch and branch.lower() != "all") else "all"
        dash_cache_key = f"falcon:v1:dash:{branch_key}"
        cached_dash = cache.get_json(dash_cache_key)
        if isinstance(cached_dash, dict):
            return jsonify(cached_dash)

        branch_clause = "AND branch = ?" if (branch and branch.lower() != "all") else ""
        branch_params: list[Any] = [branch] if branch_clause else []

        today_dt = date.today()
        month_prefix = today_dt.strftime("%Y-%m")

        agg = conn.execute(
            f"""
            SELECT
                COUNT(*) AS total_shipments,
                SUM(CASE WHEN status IN ('Booked', 'Picked Up', 'In Transit', 'Out for Delivery') THEN 1 ELSE 0 END) AS in_motion_shipments,
                SUM(CASE WHEN status = 'Delivered' THEN 1 ELSE 0 END) AS delivered_shipments,
                COALESCE(SUM(CASE WHEN substr(booking_date, 1, 7) = ? THEN COALESCE(rate, 0) ELSE 0 END), 0) AS current_month_revenue,
                COALESCE(SUM(CASE WHEN is_cod = 1 AND status NOT IN ('Delivered', 'RTO') THEN cod_amount ELSE 0 END), 0) AS open_cod_amount,
                COALESCE(SUM(actual_weight), 0) AS total_weight
            FROM shipments
            WHERE archived_at IS NULL {branch_clause}
            """,
            [month_prefix, *branch_params],
        ).fetchone()

        status_counts = {s: 0 for s in VALID_STATUSES}
        for r in conn.execute(
            f"SELECT status, COUNT(*) AS c FROM shipments WHERE archived_at IS NULL {branch_clause} GROUP BY status",
            branch_params,
        ).fetchall():
            status_counts[r["status"]] = r["c"]

        # Seven-day activity
        days: list[dict[str, Any]] = []
        day_dates = [(today_dt - timedelta(days=offset)) for offset in range(6, -1, -1)]
        start_iso = day_dates[0].isoformat()
        end_iso = day_dates[-1].isoformat()
        day_rows = conn.execute(
            f"""
            SELECT booking_date, COUNT(*) AS cnt, COALESCE(SUM(COALESCE(rate, 0)), 0) AS rev
            FROM shipments
            WHERE archived_at IS NULL AND booking_date BETWEEN ? AND ? {branch_clause}
            GROUP BY booking_date
            """,
            [start_iso, end_iso, *branch_params],
        ).fetchall()
        day_map = {r["booking_date"]: r for r in day_rows}
        for d in day_dates:
            iso = d.isoformat()
            rec = day_map.get(iso)
            days.append(
                {
                    "date": iso,
                    "label": d.strftime("%a %d"),
                    "count": rec["cnt"] if rec else 0,
                    "revenue": round(float(rec["rev"]), 2) if rec else 0.0,
                }
            )

        recent = conn.execute(
            f"""
            SELECT id, awb, receiver_name, consignor_city, consignor_pincode, receiver_city, receiver_pincode,
                   courier_company, booking_date, status, rate
            FROM shipments
            WHERE archived_at IS NULL {branch_clause}
            ORDER BY booking_date DESC, id DESC
            LIMIT 8
            """,
            branch_params,
        ).fetchall()

        branches = [
            r["branch"]
            for r in conn.execute(
                "SELECT DISTINCT branch FROM shipments WHERE archived_at IS NULL ORDER BY branch"
            ).fetchall()
        ]

        dash_payload = {
            "today": today_dt.isoformat(),
            "total_shipments": agg["total_shipments"] or 0,
            "in_motion_shipments": agg["in_motion_shipments"] or 0,
            "delivered_shipments": agg["delivered_shipments"] or 0,
            "current_month_revenue": round(float(agg["current_month_revenue"] or 0), 2),
            "open_cod_amount": round(float(agg["open_cod_amount"] or 0), 2),
            "total_weight": round(float(agg["total_weight"] or 0), 2),
            "status_breakdown": status_counts,
            "seven_day_activity": days,
            "recent_shipments": [
                {
                    "id": r["id"],
                    "awb": r["awb"],
                    "receiver_name": r["receiver_name"],
                    "route": f"{r['consignor_city'] or r['consignor_pincode']} → {r['receiver_city'] or r['receiver_pincode']}",
                    "courier_company": r["courier_company"],
                    "booking_date": r["booking_date"],
                    "status": r["status"],
                    "rate": r["rate"],
                }
                for r in recent
            ],
            "branches": branches,
        }
        cache.set_json(dash_cache_key, dash_payload, ttl_seconds=60)
        return jsonify(dash_payload)

    # ---------- Shipments CRUD & Receipts ----------

    @app.get("/api/shipments")
    @login_required
    def list_shipments() -> Response:
        conn = get_db()
        where_sql, params = _build_shipment_filter(request.args)
        try:
            limit = min(max(int(request.args.get("limit", 25) or 25), 1), 500)
        except ValueError:
            limit = 25
        try:
            raw_page = request.args.get("page")
            if raw_page is not None and str(raw_page).strip() != "":
                page = max(int(raw_page), 1)
                offset = (page - 1) * limit
            else:
                offset = max(int(request.args.get("offset", 0) or 0), 0)
                page = (offset // limit) + 1
        except ValueError:
            offset = 0
            page = 1

        total = conn.execute(f"SELECT COUNT(*) AS c FROM shipments {where_sql}", params).fetchone()["c"]
        rows = conn.execute(
            f"""
            SELECT * FROM shipments
            {where_sql}
            ORDER BY booking_date DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()

        couriers = cache.get_json("falcon:v1:shipments:couriers")
        if not isinstance(couriers, list):
            couriers = [
                r["courier_company"]
                for r in conn.execute(
                    "SELECT DISTINCT courier_company FROM shipments WHERE archived_at IS NULL ORDER BY courier_company"
                ).fetchall()
            ]
            cache.set_json("falcon:v1:shipments:couriers", couriers, ttl_seconds=300)

        rel_map = _load_shipment_relations_map(conn, [int(r["id"]) for r in rows])

        total_pages = max(1, math.ceil(total / limit)) if limit > 0 else 1
        return jsonify(
            {
                "total": total,
                "limit": limit,
                "offset": offset,
                "page": page,
                "total_pages": total_pages,
                "has_prev": offset > 0,
                "has_next": (offset + len(rows)) < total,
                "shipments": [_serialize_shipment(r, rel_map.get(int(r["id"]))) for r in rows],
                "couriers": couriers,
            }
        )

    @app.get("/api/shipments/export")
    @login_required
    def export_shipments_csv() -> Response:
        conn = get_db()
        where_sql, params = _build_shipment_filter(request.args)
        rows = conn.execute(
            f"SELECT * FROM shipments {where_sql} ORDER BY booking_date DESC, id DESC",
            params,
        ).fetchall()

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "AWB",
                "BookingDate",
                "BookingType",
                "ShipmentType",
                "CourierCompany",
                "Mode",
                "Service",
                "ContentType",
                "VehicleNumber",
                "VehicleType",
                "Status",
                "SenderName",
                "SenderCity",
                "SenderPincode",
                "RecipientName",
                "RecipientCity",
                "RecipientPincode",
                "Pieces",
                "WeightKg",
                "RateINR",
                "IsCOD",
                "CODAmountINR",
                "DeliveryDate",
                "Branch",
            ]
        )
        for r in rows:
            writer.writerow(
                [
                    _csv_safe(r["awb"]),
                    _csv_safe(r["booking_date"]),
                    _csv_safe(r["booking_type"]),
                    _csv_safe(r["shipment_type"]),
                    _csv_safe(r["courier_company"]),
                    _csv_safe(r["shipment_mode"]),
                    _csv_safe(r["service_type"]),
                    _csv_safe(r["content_type"]),
                    _csv_safe(r["vehicle_number"]),
                    _csv_safe(r["vehicle_type"]),
                    _csv_safe(r["status"]),
                    _csv_safe(r["consignor_name"]),
                    _csv_safe(r["consignor_city"]),
                    _csv_safe(r["consignor_pincode"]),
                    _csv_safe(r["receiver_name"]),
                    _csv_safe(r["receiver_city"]),
                    _csv_safe(r["receiver_pincode"]),
                    r["pieces"],
                    r["actual_weight"],
                    "" if r["rate"] is None else r["rate"],
                    "Yes" if r["is_cod"] else "No",
                    r["cod_amount"] if r["is_cod"] else 0,
                    _csv_safe(r["delivery_date"]),
                    _csv_safe(r["branch"]),
                ]
            )

        csv_bytes = buf.getvalue().encode("utf-8-sig")
        return Response(
            csv_bytes,
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="falcon-shipments-export.csv"'},
        )

    @app.get("/api/shipments/by-awb/<awb>")
    @login_required
    def get_shipment_by_awb(awb: str) -> tuple[Response, int]:
        cleaned = clean_str(awb).upper()
        conn = get_db()
        row = conn.execute(
            "SELECT * FROM shipments WHERE (awb = ? OR tracking_number = ?) AND archived_at IS NULL",
            (cleaned, cleaned),
        ).fetchone()
        if row is None:
            return jsonify({"error": f"No active shipment found for AWB '{cleaned}'."}), 404
        rel_map = _load_shipment_relations_map(conn, [int(row["id"])])
        result = _serialize_shipment(row, rel_map.get(int(row["id"])))
        result["events"] = _shipment_events(conn, row)
        return jsonify(result), 200

    @app.get("/api/shipments/<int:shipment_id>")
    @login_required
    def get_shipment(shipment_id: int) -> tuple[Response, int]:
        conn = get_db()
        row = conn.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        if row is None:
            return jsonify({"error": "Shipment not found."}), 404
        rel_map = _load_shipment_relations_map(conn, [int(row["id"])])
        result = _serialize_shipment(row, rel_map.get(int(row["id"])))
        result["events"] = _shipment_events(conn, row)
        return jsonify(result), 200

    @app.post("/api/shipments")
    @role_required("admin", "operator")
    def create_shipment() -> tuple[Response, int]:
        payload = _extract_payload()
        booking_action = clean_str(payload.get("booking_action")).lower()
        if booking_action == "save_and_book":
            payload["status"] = "Booked"
        data, errors = validate_shipment_payload(payload, is_bulk=False, allow_auto_awb=True)

        conn = get_db()
        if not data.get("awb") and "awb" not in errors:
            stamp = datetime.now(timezone.utc).strftime("%y%m%d")
            while True:
                candidate = f"FLC-{stamp}{secrets.randbelow(9000) + 1000}"
                if not conn.execute("SELECT id FROM shipments WHERE awb = ?", (candidate,)).fetchone():
                    data["awb"] = candidate
                    break

        if data.get("awb") and conn.execute(
            "SELECT id FROM shipments WHERE awb = ?", (data["awb"],)
        ).fetchone():
            errors["awb"] = f"AWB '{data['awb']}' already exists."

        receipt_file = request.files.get("receipt") if not request.is_json else None
        receipt_meta: tuple[str, str, str, int, bytes | None, dict[str, Any] | None] | None = None
        if receipt_file and receipt_file.filename:
            if not errors:
                try:
                    receipt_meta = _save_receipt_file(receipt_file, conn=conn, awb=data["awb"])
                except ValueError as exc:
                    errors["receipt"] = str(exc)

        if errors:
            if receipt_meta and not str(receipt_meta[0]).startswith("gdrive:"):
                _delete_receipt_on_disk(receipt_meta[0])
            return jsonify({"error": "Please fix the highlighted fields.", "fields": errors}), 400

        user = get_current_user()
        now = utc_now_iso()
        stored_name, orig_name, mime_type, size_bytes, raw_bytes, drive_meta = (
            receipt_meta if receipt_meta else (None, None, None, None, None, None)
        )

        try:
            with transaction(conn):
                if stored_name and mime_type and raw_bytes is not None:
                    save_media_blob(conn, stored_name, mime_type, raw_bytes)
                cur = conn.execute(
                    """
                    INSERT INTO shipments (
                        awb, booking_date, booking_type, shipment_type, courier_company,
                        shipment_mode, content_type, service_type, vehicle_number, vehicle_type,
                        status, delivery_date, branch,
                        consignor_name, consignor_phone, consignor_email, consignor_address,
                        consignor_city, consignor_state, consignor_country, consignor_pincode,
                        receiver_name, receiver_phone, receiver_email, receiver_address,
                        receiver_city, receiver_state, receiver_country, receiver_pincode,
                        product_name, pieces, actual_weight, length, width, height, box_dimensions, tracking_number,
                        risk_cover_type, invoice_val, other_charges, is_fuel_charge_applied,
                        invoice_no, eway_bill_no, customer_reference, rate, is_cod, cod_amount, internal_note,
                        receipt_stored_name, receipt_original_name, receipt_mime_type, receipt_size, receipt_uploaded_at,
                        is_sample, created_by, created_at, updated_at
                    ) VALUES (
                        ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?,
                        ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?,
                        0, ?, ?, ?
                    )
                    """,
                    (
                        data["awb"], data["booking_date"], data["booking_type"], data["shipment_type"], data["courier_company"],
                        data["shipment_mode"], data["content_type"], data["service_type"], data["vehicle_number"], data["vehicle_type"],
                        data["status"], data["delivery_date"], data["branch"],
                        data["consignor_name"], data["consignor_phone"], data["consignor_email"], data["consignor_address"],
                        data["consignor_city"], data["consignor_state"], data["consignor_country"], data["consignor_pincode"],
                        data["receiver_name"], data["receiver_phone"], data["receiver_email"], data["receiver_address"],
                        data["receiver_city"], data["receiver_state"], data["receiver_country"], data["receiver_pincode"],
                        data["product_name"], data["pieces"], data["actual_weight"], data["length"], data["width"], data["height"], data["box_dimensions"], data["tracking_number"],
                        data["risk_cover_type"], data["invoice_val"], data["other_charges"], data["is_fuel_charge_applied"],
                        data["invoice_no"], data["eway_bill_no"], data["customer_reference"], data["rate"], data["is_cod"], data["cod_amount"], data["internal_note"],
                        stored_name, orig_name, mime_type, size_bytes, now if stored_name else None,
                        user["id"] if user else None, now, now,
                    ),
                )
                ship_id = cur.lastrowid
                if drive_meta and stored_name and orig_name and mime_type and size_bytes is not None:
                    record_receipt_backup(
                        conn,
                        shipment_id=int(ship_id),
                        awb=data["awb"],
                        original_name=orig_name,
                        mime_type=mime_type,
                        size_bytes=size_bytes,
                        drive_file_id=drive_meta["file_id"],
                        drive_web_link=drive_meta["web_view_link"],
                        storage_provider="gdrive",
                    )
                _save_shipment_relations(conn, int(ship_id), data, now)
                conn.execute(
                    """
                    INSERT INTO shipment_status_events (shipment_id, status, location, note, event_at, created_by)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ship_id,
                        data["status"],
                        f"{data['consignor_city']} ({data['branch']})" if data["consignor_city"] else data["branch"],
                        "Shipment booked & confirmed" if booking_action == "save_and_book" else "Shipment booking recorded",
                        now,
                        user["id"] if user else None,
                    ),
                )
        except Exception:
            if stored_name:
                _delete_receipt_on_disk(stored_name)
            raise

        created = conn.execute("SELECT * FROM shipments WHERE id = ?", (ship_id,)).fetchone()
        _invalidate_shipment_caches(created["awb"])
        rel_map = _load_shipment_relations_map(conn, [int(ship_id)])
        result = _serialize_shipment(created, rel_map.get(int(ship_id)))
        result["events"] = _shipment_events(conn, created)
        return jsonify(result), 201

    @app.put("/api/shipments/<int:shipment_id>")
    @role_required("admin", "operator")
    def update_shipment(shipment_id: int) -> tuple[Response, int]:
        conn = get_db()
        existing = conn.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        if existing is None:
            return jsonify({"error": "Shipment not found."}), 404

        payload = _extract_payload()
        booking_action = clean_str(payload.get("booking_action")).lower()
        if booking_action == "save_and_book" and clean_str(payload.get("status")) in ("", "Booked"):
            payload["status"] = "Booked"
        data, errors = validate_shipment_payload(payload, is_bulk=False)

        if data.get("awb") and conn.execute(
            "SELECT id FROM shipments WHERE awb = ? AND id != ?", (data["awb"], shipment_id)
        ).fetchone():
            errors["awb"] = f"AWB '{data['awb']}' is already assigned to another shipment."

        receipt_file = request.files.get("receipt") if not request.is_json else None
        remove_receipt = clean_str(payload.get("remove_receipt")) == "1"
        new_receipt_meta: tuple[str, str, str, int, bytes | None, dict[str, Any] | None] | None = None
        if receipt_file and receipt_file.filename:
            if not errors:
                try:
                    new_receipt_meta = _save_receipt_file(receipt_file, conn=conn, awb=data["awb"])
                except ValueError as exc:
                    errors["receipt"] = str(exc)

        if errors:
            if new_receipt_meta and not str(new_receipt_meta[0]).startswith("gdrive:"):
                _delete_receipt_on_disk(new_receipt_meta[0])
            return jsonify({"error": "Please fix the highlighted fields.", "fields": errors}), 400

        user = get_current_user()
        now = utc_now_iso()
        old_stored = existing["receipt_stored_name"]

        new_raw_bytes: bytes | None = None
        new_drive_meta: dict[str, Any] | None = None
        if new_receipt_meta:
            stored_name, orig_name, mime_type, size_bytes, new_raw_bytes, new_drive_meta = new_receipt_meta
            uploaded_at = now
        elif remove_receipt:
            stored_name = orig_name = mime_type = size_bytes = uploaded_at = None
        else:
            stored_name = existing["receipt_stored_name"]
            orig_name = existing["receipt_original_name"]
            mime_type = existing["receipt_mime_type"]
            size_bytes = existing["receipt_size"]
            uploaded_at = existing["receipt_uploaded_at"]

        status_changed = data["status"] != existing["status"]
        delivery_date = data["delivery_date"]
        if data["status"] == "Delivered" and not delivery_date:
            delivery_date = date.today().isoformat()

        try:
            with transaction(conn):
                if new_raw_bytes is not None and stored_name and mime_type:
                    save_media_blob(conn, stored_name, mime_type, new_raw_bytes)
                if new_drive_meta and orig_name and mime_type and size_bytes is not None:
                    record_receipt_backup(
                        conn,
                        shipment_id=shipment_id,
                        awb=data["awb"],
                        original_name=orig_name,
                        mime_type=mime_type,
                        size_bytes=size_bytes,
                        drive_file_id=new_drive_meta["file_id"],
                        drive_web_link=new_drive_meta["web_view_link"],
                        storage_provider="gdrive",
                    )
                if (new_receipt_meta or remove_receipt) and old_stored and old_stored != stored_name and not str(old_stored).startswith("gdrive:"):
                    delete_media_blob(conn, old_stored)
                conn.execute(
                    """
                    UPDATE shipments SET
                        awb = ?, booking_date = ?, booking_type = ?, shipment_type = ?, courier_company = ?,
                        shipment_mode = ?, content_type = ?, service_type = ?, vehicle_number = ?, vehicle_type = ?,
                        status = ?, delivery_date = ?, branch = ?,
                        consignor_name = ?, consignor_phone = ?, consignor_email = ?, consignor_address = ?,
                        consignor_city = ?, consignor_state = ?, consignor_country = ?, consignor_pincode = ?,
                        receiver_name = ?, receiver_phone = ?, receiver_email = ?, receiver_address = ?,
                        receiver_city = ?, receiver_state = ?, receiver_country = ?, receiver_pincode = ?,
                        product_name = ?, pieces = ?, actual_weight = ?, length = ?, width = ?, height = ?, box_dimensions = ?, tracking_number = ?,
                        risk_cover_type = ?, invoice_val = ?, other_charges = ?, is_fuel_charge_applied = ?,
                        invoice_no = ?, eway_bill_no = ?, customer_reference = ?, rate = ?, is_cod = ?, cod_amount = ?, internal_note = ?,
                        receipt_stored_name = ?, receipt_original_name = ?, receipt_mime_type = ?, receipt_size = ?, receipt_uploaded_at = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        data["awb"], data["booking_date"], data["booking_type"], data["shipment_type"], data["courier_company"],
                        data["shipment_mode"], data["content_type"], data["service_type"], data["vehicle_number"], data["vehicle_type"],
                        data["status"], delivery_date, data["branch"],
                        data["consignor_name"], data["consignor_phone"], data["consignor_email"], data["consignor_address"],
                        data["consignor_city"], data["consignor_state"], data["consignor_country"], data["consignor_pincode"],
                        data["receiver_name"], data["receiver_phone"], data["receiver_email"], data["receiver_address"],
                        data["receiver_city"], data["receiver_state"], data["receiver_country"], data["receiver_pincode"],
                        data["product_name"], data["pieces"], data["actual_weight"], data["length"], data["width"], data["height"], data["box_dimensions"], data["tracking_number"],
                        data["risk_cover_type"], data["invoice_val"], data["other_charges"], data["is_fuel_charge_applied"],
                        data["invoice_no"], data["eway_bill_no"], data["customer_reference"], data["rate"], data["is_cod"], data["cod_amount"], data["internal_note"],
                        stored_name, orig_name, mime_type, size_bytes, uploaded_at,
                        now, shipment_id,
                    ),
                )
                _save_shipment_relations(conn, shipment_id, data, now)
                if status_changed:
                    conn.execute(
                        """
                        INSERT INTO shipment_status_events (shipment_id, status, location, note, event_at, created_by)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            shipment_id,
                            data["status"],
                            data["receiver_city"] if data["status"] in ("Out for Delivery", "Delivered") else data["branch"],
                            clean_str(payload.get("status_note")) or f"Status updated to {data['status']}",
                            now,
                            user["id"] if user else None,
                        ),
                    )
        except Exception:
            if new_receipt_meta:
                _delete_receipt_on_disk(new_receipt_meta[0])
            raise

        if (new_receipt_meta or remove_receipt) and old_stored and old_stored != stored_name:
            _delete_receipt_on_disk(old_stored)

        updated = conn.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        _invalidate_shipment_caches(existing["awb"])
        _invalidate_shipment_caches(updated["awb"])
        rel_map = _load_shipment_relations_map(conn, [shipment_id])
        result = _serialize_shipment(updated, rel_map.get(shipment_id))
        result["events"] = _shipment_events(conn, updated)
        return jsonify(result), 200

    @app.post("/api/shipments/<int:shipment_id>/status")
    @role_required("admin", "operator")
    def update_shipment_status(shipment_id: int) -> tuple[Response, int]:
        conn = get_db()
        existing = conn.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        if existing is None:
            return jsonify({"error": "Shipment not found."}), 404

        body = _extract_payload()
        new_status = clean_str(body.get("status"))
        if new_status not in VALID_STATUSES:
            return jsonify({"error": f"Status must be one of: {', '.join(VALID_STATUSES)}."}), 400

        location = clean_str(body.get("location")) or existing["branch"]
        note = clean_str(body.get("note")) or f"Status updated to {new_status}"
        now = utc_now_iso()
        user = get_current_user()

        delivery_date = existing["delivery_date"]
        if new_status == "Delivered" and not delivery_date:
            delivery_date = date.today().isoformat()

        with transaction(conn):
            conn.execute(
                "UPDATE shipments SET status = ?, delivery_date = ?, updated_at = ? WHERE id = ?",
                (new_status, delivery_date, now, shipment_id),
            )
            conn.execute(
                """
                INSERT INTO shipment_status_events (shipment_id, status, location, note, event_at, created_by)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (shipment_id, new_status, location, note, now, user["id"] if user else None),
            )

        updated = conn.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        _invalidate_shipment_caches(updated["awb"])
        rel_map = _load_shipment_relations_map(conn, [shipment_id])
        result = _serialize_shipment(updated, rel_map.get(shipment_id))
        result["events"] = _shipment_events(conn, updated)
        return jsonify(result), 200

    # ---------- Invoice PDF & Multi-Invoice ZIP Endpoints ----------

    @app.post("/api/invoices/pdf")
    @login_required
    def download_draft_invoice_pdf() -> Response | tuple[Response, int]:
        body = request.get_json(silent=True) or {}
        inv_raw = body.get("invoice")
        if not isinstance(inv_raw, dict):
            return jsonify({"error": "Invoice payload is required."}), 400

        parsed_invs, errors, _ = validate_invoices_list([inv_raw], require_non_empty=True)
        if errors or not parsed_invs:
            first_msg = next((v for k, v in errors.items() if k != "invoices"), errors.get("invoices", "Invalid invoice data."))
            return jsonify({"error": first_msg, "fields": errors}), 400

        inv_idx = body.get("invoice_index") or 1
        try:
            inv_idx = max(1, int(inv_idx))
        except (TypeError, ValueError):
            inv_idx = 1

        shipment_ctx = body.get("shipment") if isinstance(body.get("shipment"), dict) else {}
        cfg = _public_settings(get_db())
        pdf_bytes = generate_invoice_pdf_bytes(parsed_invs[0], shipment_ctx, cfg, invoice_index=inv_idx)
        filename = sanitize_invoice_filename(parsed_invs[0]["invoice_number"], fallback_index=inv_idx)
        return Response(
            pdf_bytes,
            mimetype="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store, private",
            },
        )

    @app.post("/api/invoices/zip")
    @login_required
    def download_draft_invoices_zip() -> Response | tuple[Response, int]:
        body = request.get_json(silent=True) or {}
        raw_list = body.get("invoices")
        parsed_invs, errors, _ = validate_invoices_list(raw_list, require_non_empty=True)
        if errors or not parsed_invs:
            first_msg = next((v for k, v in errors.items() if k != "invoices"), errors.get("invoices", "Invalid invoices list."))
            return jsonify({"error": first_msg, "fields": errors}), 400

        shipment_ctx = body.get("shipment") if isinstance(body.get("shipment"), dict) else {}
        cfg = _public_settings(get_db())
        zip_bytes = generate_invoices_zip_bytes(parsed_invs, shipment_ctx, cfg)
        zip_name = sanitize_zip_filename(clean_str(shipment_ctx.get("awb")))
        return Response(
            zip_bytes,
            mimetype="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{zip_name}"',
                "Cache-Control": "no-store, private",
            },
        )

    @app.get("/api/shipments/<int:shipment_id>/invoices/<int:invoice_id>/pdf")
    @login_required
    def download_saved_invoice_pdf(shipment_id: int, invoice_id: int) -> Response | tuple[Response, int]:
        conn = get_db()
        row = conn.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        if row is None:
            return jsonify({"error": "Shipment not found."}), 404
        rel_map = _load_shipment_relations_map(conn, [shipment_id])
        serialized = _serialize_shipment(row, rel_map.get(shipment_id))
        target = next((inv for inv in serialized["invoices"] if inv.get("id") == invoice_id), None)
        if target is None:
            return jsonify({"error": "Invoice not found for this shipment."}), 404

        cfg = _public_settings(conn)
        pdf_bytes = generate_invoice_pdf_bytes(
            target,
            serialized,
            cfg,
            invoice_index=int(target.get("position") or 1),
        )
        filename = sanitize_invoice_filename(target["invoice_number"], fallback_index=int(target.get("position") or 1))
        return Response(
            pdf_bytes,
            mimetype="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store, private",
            },
        )

    @app.get("/api/shipments/<int:shipment_id>/invoices/zip")
    @login_required
    def download_saved_invoices_zip(shipment_id: int) -> Response | tuple[Response, int]:
        conn = get_db()
        row = conn.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        if row is None:
            return jsonify({"error": "Shipment not found."}), 404
        rel_map = _load_shipment_relations_map(conn, [shipment_id])
        serialized = _serialize_shipment(row, rel_map.get(shipment_id))
        invoices = [inv for inv in serialized["invoices"] if clean_str(inv.get("invoice_number"))]
        if not invoices:
            return jsonify({"error": "No invoices available for this shipment."}), 404

        cfg = _public_settings(conn)
        zip_bytes = generate_invoices_zip_bytes(invoices, serialized, cfg)
        zip_name = sanitize_zip_filename(serialized.get("awb"))
        return Response(
            zip_bytes,
            mimetype="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{zip_name}"',
                "Cache-Control": "no-store, private",
            },
        )

    @app.post("/api/shipments/<int:shipment_id>/receipt")
    @role_required("admin", "operator")
    def upload_shipment_receipt(shipment_id: int) -> tuple[Response, int]:
        conn = get_db()
        existing = conn.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        if existing is None:
            return jsonify({"error": "Shipment not found."}), 404

        file_storage = request.files.get("receipt")
        if not file_storage or not file_storage.filename:
            return jsonify({"error": "Select a PNG, JPG, WEBP, or PDF receipt file."}), 400

        try:
            stored_name, orig_name, mime_type, size_bytes, raw_bytes, drive_meta = _save_receipt_file(
                file_storage, conn=conn, awb=existing["awb"]
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        now = utc_now_iso()
        old_stored = existing["receipt_stored_name"]
        try:
            with transaction(conn):
                if raw_bytes is not None:
                    save_media_blob(conn, stored_name, mime_type, raw_bytes)
                if drive_meta:
                    record_receipt_backup(
                        conn,
                        shipment_id=shipment_id,
                        awb=existing["awb"],
                        original_name=orig_name,
                        mime_type=mime_type,
                        size_bytes=size_bytes,
                        drive_file_id=drive_meta["file_id"],
                        drive_web_link=drive_meta["web_view_link"],
                        storage_provider="gdrive",
                    )
                if old_stored and old_stored != stored_name and not str(old_stored).startswith("gdrive:"):
                    delete_media_blob(conn, old_stored)
                conn.execute(
                    """
                    UPDATE shipments
                    SET receipt_stored_name = ?, receipt_original_name = ?, receipt_mime_type = ?,
                        receipt_size = ?, receipt_uploaded_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (stored_name, orig_name, mime_type, size_bytes, now, now, shipment_id),
                )
        except Exception:
            _delete_receipt_on_disk(stored_name)
            raise

        if old_stored and old_stored != stored_name:
            _delete_receipt_on_disk(old_stored)

        updated = conn.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        _invalidate_shipment_caches(updated["awb"])
        return jsonify(_serialize_shipment(updated)), 200

    @app.delete("/api/shipments/<int:shipment_id>/receipt")
    @role_required("admin", "operator")
    def delete_shipment_receipt(shipment_id: int) -> tuple[Response, int]:
        conn = get_db()
        existing = conn.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        if existing is None:
            return jsonify({"error": "Shipment not found."}), 404

        old_stored = existing["receipt_stored_name"]
        now = utc_now_iso()
        with transaction(conn):
            if old_stored and not str(old_stored).startswith("gdrive:"):
                delete_media_blob(conn, old_stored)
            conn.execute(
                """
                UPDATE shipments
                SET receipt_stored_name = NULL, receipt_original_name = NULL, receipt_mime_type = NULL,
                    receipt_size = NULL, receipt_uploaded_at = NULL, updated_at = ?
                WHERE id = ?
                """,
                (now, shipment_id),
            )
        if old_stored and not str(old_stored).startswith("gdrive:"):
            _delete_receipt_on_disk(old_stored)
        updated = conn.execute("SELECT * FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        _invalidate_shipment_caches(updated["awb"])
        return jsonify(_serialize_shipment(updated)), 200

    @app.get("/api/shipments/<int:shipment_id>/receipt")
    @login_required
    def view_shipment_receipt(shipment_id: int) -> Any:
        row = get_db().execute(
            "SELECT receipt_stored_name, receipt_original_name, receipt_mime_type FROM shipments WHERE id = ?",
            (shipment_id,),
        ).fetchone()
        if row is None or not row["receipt_stored_name"]:
            return jsonify({"error": "Receipt not found."}), 404

        safe_dl = secure_filename(row["receipt_original_name"] or f"shipment-{shipment_id}-receipt")
        resp = _serve_media_response(
            get_db(),
            app.config["UPLOAD_DIR"],
            row["receipt_stored_name"],
            mimetype=row["receipt_mime_type"] or "application/octet-stream",
            disposition=f'inline; filename="{safe_dl}"',
        )
        if resp is None:
            return jsonify({"error": "Receipt file is unavailable."}), 404
        return resp

    @app.post("/api/shipments/<int:shipment_id>/archive")
    @role_required("admin", "operator")
    def archive_shipment(shipment_id: int) -> tuple[Response, int]:
        conn = get_db()
        row = conn.execute("SELECT id, awb FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        if row is None:
            return jsonify({"error": "Shipment not found."}), 404
        now = utc_now_iso()
        with transaction(conn):
            conn.execute("UPDATE shipments SET archived_at = ?, updated_at = ? WHERE id = ?", (now, now, shipment_id))
        _invalidate_shipment_caches(row["awb"])
        return jsonify({"ok": True}), 200

    @app.post("/api/shipments/<int:shipment_id>/restore")
    @role_required("admin", "operator")
    def restore_shipment(shipment_id: int) -> tuple[Response, int]:
        conn = get_db()
        row = conn.execute("SELECT id, awb FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        if row is None:
            return jsonify({"error": "Shipment not found."}), 404
        now = utc_now_iso()
        with transaction(conn):
            conn.execute("UPDATE shipments SET archived_at = NULL, updated_at = ? WHERE id = ?", (now, shipment_id))
        _invalidate_shipment_caches(row["awb"])
        return jsonify({"ok": True}), 200

    @app.delete("/api/shipments/<int:shipment_id>")
    @role_required("admin", "operator")
    def delete_shipment_permanently(shipment_id: int) -> tuple[Response, int]:
        """Permanently delete a shipment (active or archived), its timeline events, and its receipt blob/file."""
        conn = get_db()
        existing = conn.execute(
            "SELECT id, awb, archived_at, receipt_stored_name FROM shipments WHERE id = ?",
            (shipment_id,),
        ).fetchone()
        if existing is None:
            return jsonify({"error": "Shipment not found."}), 404

        stored_receipt = existing["receipt_stored_name"]
        with transaction(conn):
            if stored_receipt and not str(stored_receipt).startswith("gdrive:"):
                delete_media_blob(conn, stored_receipt)
            mark_receipt_backups_shipment_deleted(conn, shipment_id)
            conn.execute("DELETE FROM shipment_invoices WHERE shipment_id = ?", (shipment_id,))
            conn.execute("DELETE FROM shipment_parcels WHERE shipment_id = ?", (shipment_id,))
            conn.execute("DELETE FROM shipment_status_events WHERE shipment_id = ?", (shipment_id,))
            conn.execute("DELETE FROM shipments WHERE id = ?", (shipment_id,))
        if stored_receipt and not str(stored_receipt).startswith("gdrive:"):
            _delete_receipt_on_disk(stored_receipt)
        _invalidate_shipment_caches(existing["awb"])
        return jsonify({"ok": True, "deleted_id": shipment_id, "awb": existing["awb"]}), 200

    @app.post("/api/shipments/parse-receipt")
    @role_required("admin", "operator")
    def parse_shipment_receipt() -> tuple[Response, int]:
        """Parse OCR text & optional barcode value from a scanned receipt into shipment form fields."""
        payload = request.get_json(silent=True) or {}
        ocr_text = str(payload.get("ocr_text") or "")
        barcode_value = str(payload.get("barcode_value") or "")
        if not clean_str(ocr_text) and not clean_str(barcode_value):
            return jsonify({"error": "No receipt text or barcode could be read from the image."}), 400

        conn = get_db()
        settings_row = conn.execute("SELECT default_branch FROM settings WHERE id = 1").fetchone()
        default_branch = settings_row["default_branch"] if settings_row else "Pune"
        parsed = parse_receipt_text(
            ocr_text[:12000],
            barcode_value=barcode_value[:120],
            default_branch=default_branch,
        )
        return jsonify(parsed), 200

    @app.post("/api/shipments/parse-address")
    @role_required("admin", "operator")
    def parse_shipment_address() -> tuple[Response, int]:
        """Parse OCR text from a cropped address photo for either Consignor or Consignee."""
        payload = request.get_json(silent=True) or {}
        ocr_text = str(payload.get("ocr_text") or "")
        target = clean_str(payload.get("target") or "consignor").lower()
        if target not in ("consignor", "receiver"):
            target = "consignor"
        if not clean_str(ocr_text):
            return jsonify({"error": "No readable address text found in the cropped area."}), 400

        conn = get_db()
        settings_row = conn.execute("SELECT default_branch FROM settings WHERE id = 1").fetchone()
        default_branch = settings_row["default_branch"] if settings_row else "Pune"
        parsed = parse_address_block(ocr_text[:6000], default_branch=default_branch)
        parsed["target"] = target
        return jsonify(parsed), 200

    # ---------- Bulk Excel Import ----------

    @app.post("/api/shipments/import/preview")
    @role_required("admin", "operator")
    def import_preview() -> tuple[Response, int]:
        file_storage = request.files.get("file")
        if not file_storage or not file_storage.filename:
            return jsonify({"error": "Select an .xlsx workbook to preview."}), 400
        if not file_storage.filename.lower().endswith(".xlsx"):
            return jsonify({"error": "Only .xlsx Excel workbooks are supported."}), 400

        raw_bytes = file_storage.read(app.config["MAX_RECEIPT_BYTES"] * 2 + 1)
        if len(raw_bytes) > app.config["MAX_RECEIPT_BYTES"] * 2:
            return jsonify({"error": "Excel file is too large (10 MB max)."}), 413

        conn = get_db()
        settings_row = conn.execute("SELECT default_branch FROM settings WHERE id = 1").fetchone()
        default_branch = settings_row["default_branch"] if settings_row else "Pune"

        try:
            preview = parse_and_preview_workbook(raw_bytes, conn, default_branch=default_branch)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(preview), 200

    @app.post("/api/shipments/import/commit")
    @role_required("admin", "operator")
    def import_commit() -> tuple[Response, int]:
        body = _extract_payload()
        raw_rows = body.get("rows")
        if not isinstance(raw_rows, list) or not raw_rows:
            return jsonify({"error": "Select at least one valid row to import."}), 400

        conn = get_db()
        user = get_current_user()
        now = utc_now_iso()
        validated_rows: list[tuple[int | None, dict[str, Any]]] = []
        failures: list[dict[str, Any]] = []
        seen_awbs: set[str] = set()

        for entry in raw_rows:
            if not isinstance(entry, dict):
                continue
            row_num = entry.get("row_number")
            raw_payload = entry.get("normalized") if isinstance(entry.get("normalized"), dict) else entry
            cleaned, field_errors = validate_shipment_payload(raw_payload, is_bulk=True)
            awb = cleaned.get("awb", "").upper()
            if awb:
                if awb in seen_awbs:
                    field_errors["awb"] = f"Duplicate AWB '{awb}' in selection."
                elif conn.execute("SELECT id FROM shipments WHERE awb = ?", (awb,)).fetchone():
                    field_errors["awb"] = f"AWB '{awb}' already exists in the database."
            if field_errors:
                failures.append(
                    {
                        "row_number": row_num,
                        "awb": awb,
                        "errors": [f"{k}: {v}" for k, v in field_errors.items()],
                    }
                )
            else:
                seen_awbs.add(awb)
                validated_rows.append((row_num, cleaned))

        if not validated_rows:
            return jsonify({"error": "No valid rows to import.", "failures": failures}), 400

        imported_awbs: list[str] = []
        with transaction(conn):
            for _row_num, data in validated_rows:
                cur = conn.execute(
                    """
                    INSERT INTO shipments (
                        awb, booking_date, booking_type, shipment_type, courier_company,
                        shipment_mode, content_type, service_type, vehicle_number, vehicle_type,
                        status, delivery_date, branch,
                        consignor_name, consignor_phone, consignor_email, consignor_address,
                        consignor_city, consignor_state, consignor_country, consignor_pincode,
                        receiver_name, receiver_phone, receiver_email, receiver_address,
                        receiver_city, receiver_state, receiver_country, receiver_pincode,
                        product_name, pieces, actual_weight, length, width, height, box_dimensions, tracking_number,
                        risk_cover_type, invoice_val, other_charges, is_fuel_charge_applied,
                        invoice_no, eway_bill_no, rate, is_cod, cod_amount, internal_note,
                        is_sample, created_by, created_at, updated_at
                    ) VALUES (
                        ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?,
                        ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?,
                        0, ?, ?, ?
                    )
                    """,
                    (
                        data["awb"], data["booking_date"], data["booking_type"], data["shipment_type"], data["courier_company"],
                        data["shipment_mode"], data["content_type"], data["service_type"], data["vehicle_number"], data["vehicle_type"],
                        data["status"], data["delivery_date"], data["branch"],
                        data["consignor_name"], data["consignor_phone"], data["consignor_email"], data["consignor_address"],
                        data["consignor_city"], data["consignor_state"], data["consignor_country"], data["consignor_pincode"],
                        data["receiver_name"], data["receiver_phone"], data["receiver_email"], data["receiver_address"],
                        data["receiver_city"], data["receiver_state"], data["receiver_country"], data["receiver_pincode"],
                        data["product_name"], data["pieces"], data["actual_weight"], data["length"], data["width"], data["height"], data["box_dimensions"], data["tracking_number"],
                        data["risk_cover_type"], data["invoice_val"], data["other_charges"], data["is_fuel_charge_applied"],
                        data["invoice_no"], data["eway_bill_no"], data["rate"], data["is_cod"], data["cod_amount"], data["internal_note"],
                        user["id"] if user else None, now, now,
                    ),
                )
                ship_id = cur.lastrowid
                _save_shipment_relations(conn, int(ship_id), data, now)
                conn.execute(
                    """
                    INSERT INTO shipment_status_events (shipment_id, status, location, note, event_at, created_by)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ship_id,
                        data["status"],
                        data["consignor_city"] or data["branch"],
                        "Imported via bulk Excel upload",
                        now,
                        user["id"] if user else None,
                    ),
                )
                imported_awbs.append(data["awb"])

        _invalidate_shipment_caches(None)
        return jsonify(
            {
                "imported_count": len(imported_awbs),
                "imported_awbs": imported_awbs,
                "failures": failures,
            }
        ), 201

    # ---------- Users & Team API (Admin Only) ----------

    def _active_admin_count(conn: sqlite3.Connection, exclude_user_id: int | None = None) -> int:
        if exclude_user_id is not None:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM users WHERE role IN ('admin', 'super_admin') AND is_active = 1 AND deleted_at IS NULL AND id != ?",
                (exclude_user_id,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM users WHERE role IN ('admin', 'super_admin') AND is_active = 1 AND deleted_at IS NULL"
            ).fetchone()
        return row["c"]

    @app.get("/api/users")
    @role_required("admin")
    def list_users() -> Response:
        include_deleted = clean_str(request.args.get("include_deleted")) == "1"
        where = "" if include_deleted else "WHERE deleted_at IS NULL"
        rows = get_db().execute(
            f"""
            SELECT id, name, email, phone, branch, role, is_active, deleted_at, created_at
            FROM users
            {where}
            ORDER BY deleted_at IS NOT NULL, name ASC
            """
        ).fetchall()
        return jsonify({"users": [_serialize_user(r) for r in rows]})

    @app.post("/api/users")
    @role_required("admin")
    def create_user() -> tuple[Response, int]:
        payload = _extract_payload()
        data, errors = validate_user_payload(payload, is_create=True)
        actor = get_current_user()
        if data.get("role") == "super_admin" and (not actor or actor["role"] != "super_admin"):
            return jsonify({"error": "Only a Super Admin can create Super Admin accounts."}), 403

        conn = get_db()
        if data.get("email") and conn.execute("SELECT id FROM users WHERE email = ?", (data["email"],)).fetchone():
            errors["email"] = "A team member with this email already exists."

        if errors:
            return jsonify({"error": "Please fix the highlighted fields.", "fields": errors}), 400

        now = utc_now_iso()
        pw_hash = generate_password_hash(data["password"])
        with transaction(conn):
            cur = conn.execute(
                """
                INSERT INTO users (name, email, phone, branch, role, password_hash, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (data["name"], data["email"], data["phone"], data["branch"], data["role"], pw_hash, data["is_active"], now, now),
            )
            uid = cur.lastrowid

        created = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        return jsonify(_serialize_user(created)), 201

    @app.put("/api/users/<int:user_id>")
    @role_required("admin")
    def update_user(user_id: int) -> tuple[Response, int]:
        conn = get_db()
        existing = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if existing is None:
            return jsonify({"error": "Team member not found."}), 404

        payload = _extract_payload()
        data, errors = validate_user_payload(payload, is_create=False)
        actor = get_current_user()
        if (existing["role"] == "super_admin" or data.get("role") == "super_admin") and (
            not actor or actor["role"] != "super_admin"
        ):
            return jsonify({"error": "Only a Super Admin can manage Super Admin privileges."}), 403

        if data.get("email") and conn.execute(
            "SELECT id FROM users WHERE email = ? AND id != ?", (data["email"], user_id)
        ).fetchone():
            errors["email"] = "Another team member already uses this email."

        # Prevent removing the last active administrator's access
        will_be_active_admin = data["role"] in ("admin", "super_admin") and data["is_active"] == 1 and existing["deleted_at"] is None
        if existing["role"] in ("admin", "super_admin") and existing["is_active"] == 1 and not will_be_active_admin:
            if _active_admin_count(conn, exclude_user_id=user_id) == 0:
                errors["role"] = "Cannot demote or deactivate the only active administrator."

        if errors:
            return jsonify({"error": "Please fix the highlighted fields.", "fields": errors}), 400

        now = utc_now_iso()
        pw_hash = generate_password_hash(data["password"]) if data["password"] else existing["password_hash"]
        with transaction(conn):
            conn.execute(
                """
                UPDATE users
                SET name = ?, email = ?, phone = ?, branch = ?, role = ?, password_hash = ?, is_active = ?, updated_at = ?
                WHERE id = ?
                """,
                (data["name"], data["email"], data["phone"], data["branch"], data["role"], pw_hash, data["is_active"], now, user_id),
            )

        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return jsonify(_serialize_user(updated)), 200

    @app.delete("/api/users/<int:user_id>")
    @role_required("admin")
    def delete_user(user_id: int) -> tuple[Response, int]:
        conn = get_db()
        existing = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if existing is None:
            return jsonify({"error": "Team member not found."}), 404

        current = get_current_user()
        if existing["role"] == "super_admin" and (not current or current["role"] != "super_admin"):
            return jsonify({"error": "Only a Super Admin can archive a Super Admin account."}), 403
        if current and current["id"] == user_id:
            return jsonify({"error": "You cannot archive your own active administrator account."}), 400

        if existing["role"] in ("admin", "super_admin") and _active_admin_count(conn, exclude_user_id=user_id) == 0:
            return jsonify({"error": "Cannot archive the only active administrator."}), 400

        now = utc_now_iso()
        with transaction(conn):
            conn.execute(
                "UPDATE users SET is_active = 0, deleted_at = ?, updated_at = ? WHERE id = ?",
                (now, now, user_id),
            )
        return jsonify({"ok": True}), 200

    @app.post("/api/users/<int:user_id>/restore")
    @role_required("admin")
    def restore_user(user_id: int) -> tuple[Response, int]:
        conn = get_db()
        existing = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if existing is None:
            return jsonify({"error": "Team member not found."}), 404

        now = utc_now_iso()
        with transaction(conn):
            conn.execute(
                "UPDATE users SET is_active = 1, deleted_at = NULL, updated_at = ? WHERE id = ?",
                (now, user_id),
            )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return jsonify(_serialize_user(updated)), 200

    # ---------- Settings & Pickup Addresses ----------

    def _gdrive_status_summary(conn: Any) -> dict[str, Any]:
        gd = get_active_gdrive_config(conn)
        pending_count_row = conn.execute(
            "SELECT COUNT(*) AS c FROM shipments WHERE receipt_stored_name IS NOT NULL AND receipt_stored_name != '' AND receipt_stored_name NOT LIKE 'gdrive:%'"
        ).fetchone()
        backup_count_row = conn.execute("SELECT COUNT(*) AS c FROM receipt_backups").fetchone()
        quota_limit = None
        quota_usage = None
        email = gd["account_email"]
        if gd["connected"]:
            try:
                tok = refresh_access_token(gd["client_id"], gd["client_secret"], gd["refresh_token"])
                about = get_drive_about(tok)
                email = about["email"] or email
                quota_limit = about["limit_bytes"]
                quota_usage = about["usage_bytes"]
            except Exception:
                pass
        folder_id = gd["folder_id"]
        return {
            "oauth_ready": gd["oauth_ready"],
            "connected": gd["connected"],
            "source": gd["source"],
            "account_email": email,
            "folder_id": folder_id,
            "folder_name": gd["folder_name"],
            "folder_url": f"https://drive.google.com/drive/folders/{folder_id}" if folder_id else "https://drive.google.com",
            "quota_limit_bytes": quota_limit,
            "quota_usage_bytes": quota_usage,
            "pending_sync_count": int(pending_count_row["c"]) if pending_count_row else 0,
            "backed_up_count": int(backup_count_row["c"]) if backup_count_row else 0,
            "callback_url": url_for("gdrive_oauth_callback", _external=True),
        }

    @app.get("/api/settings")
    @login_required
    def get_settings() -> Response:
        conn = get_db()
        s = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
        addrs = conn.execute(
            "SELECT * FROM pickup_addresses ORDER BY is_default DESC, alias ASC"
        ).fetchall()
        return jsonify(
            {
                "settings": {
                    "workspace_name": s["workspace_name"],
                    "support_email": s["support_email"],
                    "support_phone": s["support_phone"],
                    "support_address": s["support_address"],
                    "default_branch": s["default_branch"],
                    "default_mode": s["default_mode"],
                    "default_service": s["default_service"],
                    "awb_print_copies": s["awb_print_copies"],
                    "hero_bg_opacity": int(s["hero_bg_opacity"]) if "hero_bg_opacity" in s.keys() and s["hero_bg_opacity"] is not None else 24,
                    "updated_at": s["updated_at"],
                },
                "gdrive": _gdrive_status_summary(conn),
                "pickup_addresses": [
                    {
                        "id": a["id"],
                        "alias": a["alias"],
                        "address": a["address"],
                        "city": a["city"],
                        "state": a["state"],
                        "country": a["country"],
                        "pincode": a["pincode"],
                        "is_default": bool(a["is_default"]),
                    }
                    for a in addrs
                ],
            }
        )

    @app.put("/api/settings")
    @role_required("admin")
    def update_settings() -> tuple[Response, int]:
        payload = _extract_payload()
        data, errors = validate_settings_payload(payload)
        if errors:
            return jsonify({"error": "Please fix the highlighted settings fields.", "fields": errors}), 400

        conn = get_db()
        now = utc_now_iso()
        with transaction(conn):
            conn.execute(
                """
                UPDATE settings
                SET workspace_name = ?, support_email = ?, support_phone = ?, support_address = ?,
                    default_branch = ?, default_mode = ?, default_service = ?, awb_print_copies = ?, hero_bg_opacity = ?, updated_at = ?
                WHERE id = 1
                """,
                (
                    data["workspace_name"],
                    data["support_email"],
                    data["support_phone"],
                    data["support_address"],
                    data["default_branch"],
                    data["default_mode"],
                    data["default_service"],
                    data["awb_print_copies"],
                    data["hero_bg_opacity"],
                    now,
                ),
            )
        _invalidate_settings_caches()
        return get_settings(), 200

    # ---------- Google Drive Storage & Permanent Backup Routes ----------

    @app.get("/api/settings/gdrive/connect")
    @role_required("admin")
    def gdrive_oauth_connect() -> Any:
        try:
            state = secrets.token_urlsafe(24)
            session["gdrive_oauth_state"] = state
            redirect_uri = url_for("gdrive_oauth_callback", _external=True)
            auth_url = build_oauth_authorize_url(redirect_uri=redirect_uri, state=state)
            return redirect(auth_url)
        except Exception as exc:
            return jsonify({"error": str(exc)}), 400

    @app.get("/api/settings/gdrive/callback")
    @role_required("admin")
    def gdrive_oauth_callback() -> Any:
        err = clean_str(request.args.get("error"))
        if err:
            return redirect("/app/settings?gdrive_error=" + err[:80])
        code = clean_str(request.args.get("code"))
        state = clean_str(request.args.get("state"))
        expected_state = session.pop("gdrive_oauth_state", None)
        if not code or not state or not expected_state or not hmac.compare_digest(state, expected_state):
            return redirect("/app/settings?gdrive_error=invalid_state")

        redirect_uri = url_for("gdrive_oauth_callback", _external=True)
        try:
            tokens = exchange_code_for_tokens(code=code, redirect_uri=redirect_uri)
            refresh_tok = clean_str(tokens.get("refresh_token"))
            access_tok = clean_str(tokens.get("access_token"))
            if not refresh_tok:
                # Re-use existing stored refresh token if user re-consented without revoking
                existing_cfg = get_active_gdrive_config(get_db())
                refresh_tok = existing_cfg.get("refresh_token") or ""
            if not refresh_tok:
                return redirect("/app/settings?gdrive_error=no_refresh_token")

            if not access_tok:
                gd_id, gd_sec = get_active_gdrive_config()["client_id"], get_active_gdrive_config()["client_secret"]
                access_tok = refresh_access_token(gd_id, gd_sec, refresh_tok)

            about = get_drive_about(access_tok)
            folder_id, folder_name = ensure_backup_folder(
                access_tok,
                folder_name=DEFAULT_BACKUP_FOLDER_NAME,
            )
            conn = get_db()
            with transaction(conn):
                save_gdrive_config(
                    conn,
                    refresh_token=refresh_tok,
                    folder_id=folder_id,
                    folder_name=folder_name,
                    account_email=about.get("email") or "",
                )
            clear_gdrive_caches()
            _invalidate_settings_caches()
            return redirect("/app/settings?gdrive=connected")
        except Exception as exc:
            app.logger.warning("Google Drive OAuth callback failed: %s", exc)
            return redirect("/app/settings?gdrive_error=oauth_failed")

    @app.post("/api/settings/gdrive/manual-token")
    @role_required("admin")
    def gdrive_save_manual_token() -> tuple[Response, int]:
        payload = _extract_payload()
        refresh_tok = clean_str(payload.get("refresh_token"))
        folder_id_in = clean_str(payload.get("folder_id"))
        if not refresh_tok:
            return jsonify({"error": "Paste a valid Google OAuth refresh token."}), 400
        cfg = get_active_gdrive_config()
        if not cfg["oauth_ready"]:
            return jsonify({"error": "Set GOOGLE_DRIVE_CLIENT_ID and GOOGLE_DRIVE_CLIENT_SECRET first."}), 400
        try:
            access_tok = refresh_access_token(cfg["client_id"], cfg["client_secret"], refresh_tok)
            about = get_drive_about(access_tok)
            folder_id, folder_name = ensure_backup_folder(
                access_tok,
                folder_id=folder_id_in,
                folder_name=DEFAULT_BACKUP_FOLDER_NAME,
            )
            conn = get_db()
            with transaction(conn):
                save_gdrive_config(
                    conn,
                    refresh_token=refresh_tok,
                    folder_id=folder_id,
                    folder_name=folder_name,
                    account_email=about.get("email") or "",
                )
            clear_gdrive_caches()
            _invalidate_settings_caches()
            return jsonify({"ok": True, "gdrive": _gdrive_status_summary(conn)}), 200
        except Exception as exc:
            return jsonify({"error": str(exc)}), 400

    @app.post("/api/settings/gdrive/disconnect")
    @role_required("admin")
    def gdrive_disconnect() -> tuple[Response, int]:
        conn = get_db()
        with transaction(conn):
            clear_gdrive_config(conn)
        clear_gdrive_caches()
        _invalidate_settings_caches()
        return jsonify({"ok": True, "gdrive": _gdrive_status_summary(conn)}), 200

    @app.post("/api/settings/gdrive/sync")
    @role_required("admin")
    def gdrive_sync_existing_receipts() -> tuple[Response, int]:
        """Migrate locally stored DB receipts into Google Drive and free Postgres media_blobs space."""
        conn = get_db()
        cfg = get_active_gdrive_config(conn)
        if not cfg["connected"]:
            return jsonify({"error": "Link your Google Drive account first before syncing."}), 400

        rows = conn.execute(
            """
            SELECT id, awb, receipt_stored_name, receipt_original_name, receipt_mime_type
            FROM shipments
            WHERE receipt_stored_name IS NOT NULL AND receipt_stored_name != ''
              AND receipt_stored_name NOT LIKE 'gdrive:%'
            ORDER BY id ASC
            LIMIT 25
            """
        ).fetchall()

        synced = 0
        failed = 0
        upload_dir = Path(app.config["UPLOAD_DIR"])
        for row in rows:
            old_name = row["receipt_stored_name"]
            raw_bytes: bytes | None = None
            mime = row["receipt_mime_type"] or "application/octet-stream"
            disk_file = upload_dir / Path(old_name).name
            if disk_file.is_file():
                raw_bytes = disk_file.read_bytes()
            else:
                blob = load_media_blob(conn, old_name)
                if blob:
                    raw_bytes, blob_mime = blob
                    mime = mime or blob_mime
            if not raw_bytes:
                failed += 1
                continue

            try:
                orig = row["receipt_original_name"] or Path(old_name).name
                raw_opt, mime_opt, name_opt = optimize_receipt_bytes(raw_bytes, mime, orig)
                drive_res = upload_receipt_to_drive(
                    conn,
                    awb=row["awb"],
                    raw_bytes=raw_opt,
                    mime_type=mime_opt,
                    original_name=name_opt,
                )
                with transaction(conn):
                    conn.execute(
                        """
                        UPDATE shipments
                        SET receipt_stored_name = ?, receipt_original_name = ?, receipt_mime_type = ?, receipt_size = ?
                        WHERE id = ?
                        """,
                        (drive_res["stored_name"], name_opt, mime_opt, len(raw_opt), row["id"]),
                    )
                    delete_media_blob(conn, old_name)
                    record_receipt_backup(
                        conn,
                        shipment_id=int(row["id"]),
                        awb=row["awb"],
                        original_name=name_opt,
                        mime_type=mime_opt,
                        size_bytes=len(raw_opt),
                        drive_file_id=drive_res["file_id"],
                        drive_web_link=drive_res["web_view_link"],
                        storage_provider="gdrive",
                    )
                _delete_receipt_on_disk(old_name)
                _invalidate_shipment_caches(row["awb"])
                synced += 1
            except Exception as exc:
                app.logger.warning("Drive sync failed for AWB %s: %s", row["awb"], exc)
                failed += 1

        return jsonify({"ok": True, "synced_count": synced, "failed_count": failed, "gdrive": _gdrive_status_summary(conn)}), 200

    @app.get("/api/settings/gdrive/backups")
    @role_required("admin")
    def gdrive_list_backups() -> tuple[Response, int]:
        conn = get_db()
        rows = conn.execute(
            """
            SELECT id, shipment_id, awb, original_name, mime_type, size_bytes,
                   drive_file_id, drive_web_link, storage_provider, status, created_at
            FROM receipt_backups
            ORDER BY id DESC
            LIMIT 50
            """
        ).fetchall()
        return (
            jsonify(
                {
                    "backups": [
                        {
                            "id": r["id"],
                            "shipment_id": r["shipment_id"],
                            "awb": r["awb"],
                            "original_name": r["original_name"],
                            "mime_type": r["mime_type"],
                            "size_bytes": r["size_bytes"],
                            "drive_file_id": r["drive_file_id"],
                            "drive_web_link": r["drive_web_link"],
                            "status": r["status"],
                            "created_at": r["created_at"],
                        }
                        for r in rows
                    ]
                }
            ),
            200,
        )

    # ---------- Admin Home Page Media & Opacity Endpoints ----------

    @app.get("/api/homepage-settings")
    @role_required("admin")
    def get_homepage_settings() -> Response:
        return jsonify(_homepage_payload(get_db()))

    @app.post("/api/homepage-settings/background")
    @role_required("admin")
    def update_homepage_background() -> tuple[Response, int]:
        conn = get_db()
        row = conn.execute("SELECT hero_bg_opacity, hero_bg_stored_name FROM settings WHERE id = 1").fetchone()
        old_stored = row["hero_bg_stored_name"] if row and "hero_bg_stored_name" in row.keys() else None

        if request.content_type and "multipart/form-data" in request.content_type:
            raw_opacity = request.form.get("hero_bg_opacity")
            reset_image = clean_str(request.form.get("reset_image")).lower() in {"1", "true", "yes"}
            bg_file = request.files.get("background_image")
        else:
            body = _extract_payload()
            raw_opacity = body.get("hero_bg_opacity")
            reset_image = bool(body.get("reset_image"))
            bg_file = None

        opacity_val = int(row["hero_bg_opacity"]) if row else 24
        if raw_opacity is not None and str(raw_opacity).strip() != "":
            try:
                parsed = int(str(raw_opacity).strip())
                if parsed < 0 or parsed > 100:
                    return jsonify({"error": "Hero background opacity must be between 0% and 100%."}), 400
                opacity_val = parsed
            except ValueError:
                return jsonify({"error": "Hero background opacity must be a whole number (0–100)."}), 400

        new_stored = old_stored
        uploaded_new: str | None = None
        uploaded_mime: str | None = None
        uploaded_bytes: bytes | None = None
        if reset_image:
            new_stored = None
        elif bg_file and bg_file.filename:
            try:
                uploaded_new, _, uploaded_mime, _, uploaded_bytes = _save_uploaded_media(
                    bg_file,
                    target_dir=Path(app.config["HOMEPAGE_MEDIA_DIR"]),
                    prefix="hp",
                    allow_pdf=False,
                )
                new_stored = uploaded_new
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400

        now = utc_now_iso()
        try:
            with transaction(conn):
                if uploaded_new and uploaded_mime and uploaded_bytes is not None:
                    save_media_blob(conn, uploaded_new, uploaded_mime, uploaded_bytes)
                if old_stored and old_stored != new_stored:
                    delete_media_blob(conn, old_stored)
                conn.execute(
                    "UPDATE settings SET hero_bg_opacity = ?, hero_bg_stored_name = ?, updated_at = ? WHERE id = 1",
                    (opacity_val, new_stored, now),
                )
        except Exception:
            if uploaded_new:
                _delete_media_on_disk(app.config["HOMEPAGE_MEDIA_DIR"], uploaded_new)
            raise

        if old_stored and old_stored != new_stored:
            _delete_media_on_disk(app.config["HOMEPAGE_MEDIA_DIR"], old_stored)

        _invalidate_settings_caches()
        return jsonify(_homepage_payload(conn)), 200

    @app.post("/api/pickup-addresses")
    @role_required("admin", "operator")
    def create_pickup_address() -> tuple[Response, int]:
        payload = _extract_payload()
        data, errors = validate_pickup_address_payload(payload)
        if errors:
            return jsonify({"error": "Please fix the highlighted address fields.", "fields": errors}), 400

        conn = get_db()
        now = utc_now_iso()
        with transaction(conn):
            if data["is_default"]:
                conn.execute("UPDATE pickup_addresses SET is_default = 0")
            cur = conn.execute(
                """
                INSERT INTO pickup_addresses (alias, address, city, state, country, pincode, is_default, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (data["alias"], data["address"], data["city"], data["state"], data["country"], data["pincode"], data["is_default"], now, now),
            )
            aid = cur.lastrowid
        row = conn.execute("SELECT * FROM pickup_addresses WHERE id = ?", (aid,)).fetchone()
        return jsonify(
            {
                "id": row["id"],
                "alias": row["alias"],
                "address": row["address"],
                "city": row["city"],
                "state": row["state"],
                "country": row["country"],
                "pincode": row["pincode"],
                "is_default": bool(row["is_default"]),
            }
        ), 201

    @app.put("/api/pickup-addresses/<int:addr_id>")
    @role_required("admin", "operator")
    def update_pickup_address(addr_id: int) -> tuple[Response, int]:
        conn = get_db()
        if conn.execute("SELECT id FROM pickup_addresses WHERE id = ?", (addr_id,)).fetchone() is None:
            return jsonify({"error": "Pickup address not found."}), 404

        payload = _extract_payload()
        data, errors = validate_pickup_address_payload(payload)
        if errors:
            return jsonify({"error": "Please fix the highlighted address fields.", "fields": errors}), 400

        now = utc_now_iso()
        with transaction(conn):
            if data["is_default"]:
                conn.execute("UPDATE pickup_addresses SET is_default = 0")
            conn.execute(
                """
                UPDATE pickup_addresses
                SET alias = ?, address = ?, city = ?, state = ?, country = ?, pincode = ?, is_default = ?, updated_at = ?
                WHERE id = ?
                """,
                (data["alias"], data["address"], data["city"], data["state"], data["country"], data["pincode"], data["is_default"], now, addr_id),
            )
        row = conn.execute("SELECT * FROM pickup_addresses WHERE id = ?", (addr_id,)).fetchone()
        return jsonify(
            {
                "id": row["id"],
                "alias": row["alias"],
                "address": row["address"],
                "city": row["city"],
                "state": row["state"],
                "country": row["country"],
                "pincode": row["pincode"],
                "is_default": bool(row["is_default"]),
            }
        ), 200

    @app.delete("/api/pickup-addresses/<int:addr_id>")
    @role_required("admin", "operator")
    def delete_pickup_address(addr_id: int) -> tuple[Response, int]:
        conn = get_db()
        if conn.execute("SELECT id FROM pickup_addresses WHERE id = ?", (addr_id,)).fetchone() is None:
            return jsonify({"error": "Pickup address not found."}), 404
        with transaction(conn):
            conn.execute("DELETE FROM pickup_addresses WHERE id = ?", (addr_id,))
        return jsonify({"ok": True}), 200

    return app


app = create_app()


if __name__ == "__main__":
    if "--seed-demo" in sys.argv:
        summary = seed_demo_data()
        print(
            f"Demo setup complete: {summary['users_created']} user(s) added, "
            f"{summary['shipments_created']} synthetic sample shipment(s) added."
        )
    else:
        host = os.environ.get("HOST", "0.0.0.0")
        port = int(os.environ.get("PORT", "5050"))
        debug = os.environ.get("FLASK_ENV", "development") != "production"
        app.run(host=host, port=port, debug=debug)
