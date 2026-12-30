"""End-to-end tests for Falcon Logistics APIs, security, uploads, and bulk Excel import."""

from __future__ import annotations

import io
from pathlib import Path

import openpyxl
import pytest

from app import create_app
from excel_import import TEMPLATE_COLUMNS
from seed import seed_demo_data


@pytest.fixture()
def client(tmp_path: Path):
    db_path = tmp_path / "test.db"
    upload_dir = tmp_path / "uploads"
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-not-for-prod",
            "DATABASE_PATH": str(db_path),
            "UPLOAD_DIR": str(upload_dir),
            "SESSION_COOKIE_SECURE": False,
        }
    )
    seed_demo_data(db_path=db_path, upload_dir=upload_dir)
    with app.test_client() as test_client:
        yield test_client


def _get_csrf(client) -> str:
    res = client.get("/api/auth/session")
    assert res.status_code == 200
    return res.get_json()["csrf_token"]


def _login_admin(client) -> str:
    csrf = _get_csrf(client)
    res = client.post(
        "/api/auth/login",
        json={"email": "admin@falconlogistics.local", "password": "falcon123"},
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 200
    return res.get_json()["csrf_token"]


def test_public_pages_and_no_embedded_tracking_on_home(client):
    home = client.get("/")
    assert home.status_code == 200
    html = home.get_data(as_text=True)
    assert "Falcon Logistics" in html
    assert 'href="/track"' in html
    assert 'href="/about"' in html
    assert 'id="track-form"' not in html
    assert 'id="customers"' in html

    about = client.get("/about")
    assert about.status_code == 200
    about_html = about.get_data(as_text=True)
    assert "Hanumant Uttekar" in about_html
    assert 'id="customers"' in about_html
    assert 'id="journey"' in about_html
    assert 'id="track-form"' not in about_html

    track = client.get("/track")
    assert track.status_code == 200
    assert 'id="track-form"' in track.get_data(as_text=True)


def test_unauthenticated_protected_apis_rejected(client):
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/shipments").status_code == 401
    assert client.get("/api/users").status_code == 401
    assert client.get("/api/settings").status_code == 401


def test_csrf_enforced_on_mutations(client):
    _login_admin(client)
    res = client.post("/api/shipments", json={"awb": "FLC-NO-CSRF"})
    assert res.status_code == 403


def test_public_tracking_excludes_pii_and_serves_receipt(client):
    res = client.get("/api/public/track/FLC-SAMPLE-1001")
    assert res.status_code == 200
    body = res.get_json()
    assert body["awb"] == "FLC-SAMPLE-1001"
    assert body["has_receipt"] is True
    assert len(body["events"]) >= 4
    # Ensure no sender/recipient PII fields leak
    for pii_key in ("consignor_name", "consignor_phone", "receiver_name", "receiver_phone", "internal_note", "rate"):
        assert pii_key not in body

    rcpt = client.get(body["receipt_url"])
    assert rcpt.status_code == 200
    assert rcpt.mimetype == "image/png"


def test_create_shipment_with_receipt_and_status_timeline(client):
    csrf = _login_admin(client)
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64

    res = client.post(
        "/api/shipments",
        data={
            "awb": "FLC-TEST-9001",
            "booking_date": "2026-12-05",
            "booking_type": "Cash",
            "shipment_type": "Domestic",
            "courier_company": "Falcon Express",
            "shipment_mode": "Air",
            "content_type": "Parcel",
            "service_type": "Express",
            "vehicle_number": "mh14fl9001",
            "vehicle_type": "Pickup",
            "status": "Booked",
            "consignor_name": "Alpha Sender",
            "consignor_city": "Pune",
            "consignor_pincode": "411017",
            "receiver_name": "Beta Recipient",
            "receiver_city": "Mumbai",
            "receiver_pincode": "400001",
            "pieces": "2",
            "actual_weight": "3.5",
            "rate": "750",
            "is_cod": "0",
            "receipt": (io.BytesIO(png_bytes), "pod-test.png"),
        },
        headers={"X-CSRF-Token": csrf},
        content_type="multipart/form-data",
    )
    assert res.status_code == 201
    created = res.get_json()
    assert created["vehicle_number"] == "MH14FL9001"
    assert created["vehicle_type"] == "Pickup"
    assert created["has_receipt"] is True
    assert len(created["events"]) == 1

    # Update status atomically
    st_res = client.post(
        f"/api/shipments/{created['id']}/status",
        json={"status": "Delivered", "location": "Mumbai Hub", "note": "Signed at gate"},
        headers={"X-CSRF-Token": csrf},
    )
    assert st_res.status_code == 200
    updated = st_res.get_json()
    assert updated["status"] == "Delivered"
    assert len(updated["events"]) == 2
    assert updated["events"][-1]["status"] == "Delivered"

    # Public tracking reflects the new event and receipt
    pub = client.get("/api/public/track/FLC-TEST-9001").get_json()
    assert pub["status"] == "Delivered"
    assert len(pub["events"]) == 2
    assert pub["has_receipt"] is True

    # Invalid file magic bytes rejected
    bad = client.post(
        f"/api/shipments/{created['id']}/receipt",
        data={"receipt": (io.BytesIO(b"not-a-real-png"), "fake.png")},
        headers={"X-CSRF-Token": csrf},
        content_type="multipart/form-data",
    )
    assert bad.status_code == 400


def test_bulk_excel_preview_and_commit(client):
    csrf = _login_admin(client)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Shipments"
    ws.append(TEMPLATE_COLUMNS)
    # Row 2: Valid Credit with quotation (blank Rate allowed)
    row_valid = [""] * len(TEMPLATE_COLUMNS)
    idx = {name: i for i, name in enumerate(TEMPLATE_COLUMNS)}
    row_valid[idx["BookingDate"]] = "05-12-2026"
    row_valid[idx["BookingType"]] = "Credit with quotation"
    row_valid[idx["AwbNo"]] = "FLC-XLS-7001"
    row_valid[idx["ContentType"]] = "NDOX"
    row_valid[idx["ShipmentType"]] = "Domestic"
    row_valid[idx["ServiceType"]] = "Regular"
    row_valid[idx["ShipmentMode"]] = "Surface"
    row_valid[idx["CourierCompany"]] = "Falcon"
    row_valid[idx["ConsignorFullName"]] = "Gamma Corp"
    row_valid[idx["ConsignorCity"]] = "Pune"
    row_valid[idx["ConsignorPincode"]] = "411017"
    row_valid[idx["ReceiverFullName"]] = "Delta Stores"
    row_valid[idx["ReceiverCity"]] = "Surat"
    row_valid[idx["ReceiverPincode"]] = "395003"
    row_valid[idx["NoOfPieces"]] = 2
    row_valid[idx["ActualWeight"]] = 5.0
    ws.append(row_valid)

    # Row 3: Exact user sample format (credit without quotation, blank AWB -> auto-generated, ndox, Fasttrack, air, bluedart, blank cities + 6-digit pincodes, company)
    row_user_fmt = [""] * len(TEMPLATE_COLUMNS)
    row_user_fmt[idx["BookingDate"]] = "2026-08-07"
    row_user_fmt[idx["BookingType"]] = "credit without quotation"
    row_user_fmt[idx["AwbNo"]] = ""
    row_user_fmt[idx["ContentType"]] = "ndox"
    row_user_fmt[idx["ShipmentType"]] = "domestic"
    row_user_fmt[idx["ServiceType"]] = "Fasttrack"
    row_user_fmt[idx["ShipmentMode"]] = "air"
    row_user_fmt[idx["CourierCompany"]] = "bluedart"
    row_user_fmt[idx["ConsignorFullName"]] = "Test Consignor"
    row_user_fmt[idx["ConsignorPincode"]] = 411001
    row_user_fmt[idx["ReceiverFullName"]] = "ABS"
    row_user_fmt[idx["ReceiverPincode"]] = 110001
    row_user_fmt[idx["RiskCoverType"]] = "company"
    row_user_fmt[idx["NoOfPieces"]] = 1
    row_user_fmt[idx["ActualWeight"]] = 2
    row_user_fmt[idx["Rate"]] = 1000
    ws.append(row_user_fmt)

    # Row 4: Invalid (bad pincode & missing rate for Cash)
    row_bad = list(row_valid)
    row_bad[idx["AwbNo"]] = "FLC-XLS-7002"
    row_bad[idx["BookingType"]] = "Cash"
    row_bad[idx["ReceiverPincode"]] = "123"
    ws.append(row_bad)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    prev_res = client.post(
        "/api/shipments/import/preview",
        data={"file": (buf, "import.xlsx")},
        headers={"X-CSRF-Token": csrf},
        content_type="multipart/form-data",
    )
    assert prev_res.status_code == 200
    prev = prev_res.get_json()
    assert prev["total_rows"] == 3
    assert prev["valid_rows"] == 2
    assert prev["invalid_rows"] == 1
    assert prev["rows"][1]["awb_autogenerated"] is True
    assert prev["rows"][1]["normalized"]["booking_type"] == "Credit without quotation"
    assert prev["rows"][1]["normalized"]["content_type"] == "NDOX"
    assert prev["rows"][1]["normalized"]["courier_company"] == "Bluedart"
    assert prev["rows"][1]["normalized"]["risk_cover_type"] == "Company"

    valid_only = [r for r in prev["rows"] if r["valid"]]
    commit_res = client.post(
        "/api/shipments/import/commit",
        json={"rows": valid_only},
        headers={"X-CSRF-Token": csrf},
    )
    assert commit_res.status_code == 201
    assert commit_res.get_json()["imported_count"] == 2


def test_last_admin_protection_and_csv_export(client):
    csrf = _login_admin(client)
    users = client.get("/api/users").get_json()["users"]
    admin = next(u for u in users if u["email"] == "admin@falconlogistics.local")

    # Cannot demote the only active admin
    demote = client.put(
        f"/api/users/{admin['id']}",
        json={
            "name": admin["name"],
            "email": admin["email"],
            "phone": admin["phone"],
            "branch": admin["branch"],
            "role": "operator",
            "is_active": True,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert demote.status_code == 400

    csv_res = client.get("/api/shipments/export")
    assert csv_res.status_code == 200
    assert "FLC-SAMPLE-1001" in csv_res.get_data(as_text=True)


def test_admin_settings_hero_opacity_update_and_home_rendering(client):
    csrf = _login_admin(client)
    cur_res = client.get("/api/settings")
    assert cur_res.status_code == 200
    s = cur_res.get_json()["settings"]
    assert s["hero_bg_opacity"] == 24

    bad_res = client.put(
        "/api/settings",
        json={**s, "hero_bg_opacity": 150},
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_res.status_code == 400
    assert "hero_bg_opacity" in bad_res.get_json()["fields"]

    ok_res = client.put(
        "/api/settings",
        json={**s, "hero_bg_opacity": 42},
        headers={"X-CSRF-Token": csrf},
    )
    assert ok_res.status_code == 200
    assert ok_res.get_json()["settings"]["hero_bg_opacity"] == 42

    home_html = client.get("/").get_data(as_text=True)
    assert 'data-bg-opacity="42"' in home_html
    assert "--hero-bg-opacity: 0.42;" in home_html


def test_admin_homepage_background_and_opacity(client):
    assert client.get("/api/homepage-settings").status_code == 401
    csrf = _login_admin(client)

    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64

    # Reject non-image upload cleanly
    bad_bg = client.post(
        "/api/homepage-settings/background",
        data={"hero_bg_opacity": "35", "background_image": (io.BytesIO(b"%PDF-1.4\n"), "doc.pdf")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert bad_bg.status_code == 400

    # Update background image & opacity
    ok_bg = client.post(
        "/api/homepage-settings/background",
        data={"hero_bg_opacity": "36", "background_image": (io.BytesIO(png_bytes), "custom-bg.png")},
        content_type="multipart/form-data",
        headers={"X-CSRF-Token": csrf},
    )
    assert ok_bg.status_code == 200
    bg_body = ok_bg.get_json()
    assert bg_body["hero_bg_opacity"] == 36
    assert bg_body["hero_bg_is_custom"] is True
    assert bg_body["hero_bg_url"].startswith("/media/homepage/hp_")
    assert client.get(bg_body["hero_bg_url"]).status_code == 200

    # Home page renders custom background without removed slider
    home_html = client.get("/").get_data(as_text=True)
    assert bg_body["hero_bg_url"] in home_html
    assert 'data-bg-opacity="36"' in home_html
    assert 'id="hero-slider"' not in home_html

    # Reset background back to default
    rst_bg = client.post(
        "/api/homepage-settings/background",
        json={"hero_bg_opacity": 24, "reset_image": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert rst_bg.status_code == 200
    assert rst_bg.get_json()["hero_bg_is_custom"] is False


def test_vercel_entrypoint_and_serverless_showcase_boot(tmp_path, monkeypatch):
    import app as root_app_module

    db_file = tmp_path / "vercel_showcase.db"
    up_dir = tmp_path / "vercel_uploads" / "receipts"
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("DATABASE_URL_UNPOOLED", "")
    monkeypatch.setenv("POSTGRES_URL", "")
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("UPLOAD_DIR", str(up_dir))
    monkeypatch.setenv("SECRET_KEY", "test-vercel-secret-key")

    assert hasattr(root_app_module, "app")
    vercel_app = root_app_module.create_app()
    with vercel_app.test_client() as vc:
        assert vc.get("/").status_code == 200
        assert vc.get("/about").status_code == 200
        assert vc.get("/track").status_code == 200
        assert vc.get("/static/css/styles.css").status_code == 200
        track_res = vc.get("/api/public/track/FLC-SAMPLE-1001")
        assert track_res.status_code == 200
        assert track_res.get_json()["has_receipt"] is True

        # Remove local container disk files to verify media_blobs DB fallback (Vercel multi-instance)
        import shutil
        shutil.rmtree(up_dir, ignore_errors=True)
        rcpt_res = vc.get("/api/public/track/FLC-SAMPLE-1001/receipt")
        assert rcpt_res.status_code == 200
        assert rcpt_res.mimetype == "image/png"


def test_postgres_sql_translator():
    from db import sqlite_to_pg_sql

    sql_ins, ret = sqlite_to_pg_sql("INSERT INTO shipments (awb, notes) VALUES (?, 'what?')")
    assert ret is True
    assert sql_ins == "INSERT INTO shipments (awb, notes) VALUES (%s, 'what?') RETURNING id"

    sql_search, ret2 = sqlite_to_pg_sql("SELECT * FROM shipments WHERE awb LIKE ? AND receiver_name LIKE ?")
    assert ret2 is False
    assert sql_search == "SELECT * FROM shipments WHERE awb ILIKE %s AND receiver_name ILIKE %s"


def test_archive_and_permanent_delete_shipment(client):
    csrf = _login_admin(client)
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64

    created_res = client.post(
        "/api/shipments",
        data={
            "awb": "FLC-DEL-9901",
            "booking_date": "2026-12-28",
            "booking_type": "Cash",
            "shipment_type": "Domestic",
            "courier_company": "Falcon",
            "shipment_mode": "Air",
            "content_type": "NDOX",
            "service_type": "Fasttrack",
            "status": "Booked",
            "consignor_name": "Sender Co",
            "consignor_city": "Pune",
            "consignor_pincode": "411017",
            "receiver_name": "Receiver Co",
            "receiver_city": "Mumbai",
            "receiver_pincode": "400001",
            "pieces": "1",
            "actual_weight": "2.0",
            "rate": "400",
            "receipt": (io.BytesIO(png_bytes), "del-pod.png"),
        },
        headers={"X-CSRF-Token": csrf},
        content_type="multipart/form-data",
    )
    assert created_res.status_code == 201
    created = created_res.get_json()
    sid = created["id"]

    # Active shipment can also be deleted directly OR archived first
    res_auto = client.post(
        "/api/shipments",
        data={
            "awb": "",
            "booking_date": "2026-12-04",
            "booking_type": "Cash",
            "shipment_type": "Domestic",
            "courier_company": "Falcon",
            "shipment_mode": "Air",
            "content_type": "NDOX",
            "service_type": "Fasttrack",
            "status": "Booked",
            "consignor_name": "Auto AWB Sender",
            "consignor_city": "Pune",
            "receiver_name": "Auto AWB Receiver",
            "receiver_city": "Delhi",
            "pieces": "1",
            "actual_weight": "1.0",
        },
        headers={"X-CSRF-Token": csrf},
        content_type="multipart/form-data",
    )
    assert res_auto.status_code == 201
    auto_ship = res_auto.get_json()
    assert auto_ship["awb"].startswith("FLC-")
    direct_del = client.delete(f"/api/shipments/{auto_ship['id']}", headers={"X-CSRF-Token": csrf})
    assert direct_del.status_code == 200
    assert client.get(f"/api/shipments/{auto_ship['id']}").status_code == 404

    # Archive first and verify receipt blob exists in DB
    arch = client.post(f"/api/shipments/{sid}/archive", headers={"X-CSRF-Token": csrf})
    assert arch.status_code == 200
    assert client.get(f"/api/shipments/{sid}").get_json()["archived_at"] is not None

    from db import get_connection
    with client.application.app_context():
        conn = get_connection(client.application.config["DATABASE_PATH"])
        try:
            stored_name = conn.execute("SELECT receipt_stored_name FROM shipments WHERE id = ?", (sid,)).fetchone()[0]
            assert stored_name
            assert conn.execute("SELECT COUNT(*) FROM media_blobs WHERE stored_name = ?", (stored_name,)).fetchone()[0] == 1
        finally:
            conn.close()

    # Permanently delete archived shipment
    perm = client.delete(f"/api/shipments/{sid}", headers={"X-CSRF-Token": csrf})
    assert perm.status_code == 200
    assert perm.get_json()["ok"] is True

    # Gone completely from API & receipt route
    assert client.get(f"/api/shipments/{sid}").status_code == 404
    assert client.get(f"/api/shipments/{sid}/receipt").status_code == 404
    assert client.get("/api/public/track/FLC-DEL-9901").status_code == 404
    listed_all = client.get("/api/shipments?archived=all").get_json()["shipments"]
    assert all(s["id"] != sid for s in listed_all)

    # Verify DB rows, timeline events, and media_blobs are completely purged
    with client.application.app_context():
        conn = get_connection(client.application.config["DATABASE_PATH"])
        try:
            assert conn.execute("SELECT COUNT(*) FROM shipments WHERE id = ?", (sid,)).fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM shipment_status_events WHERE shipment_id = ?", (sid,)).fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM media_blobs WHERE stored_name = ?", (stored_name,)).fetchone()[0] == 0
        finally:
            conn.close()


def test_seo_endpoints_headers_and_rate_limiting(client):
    home = client.get("/")
    assert home.status_code == 200
    html = home.get_data(as_text=True)
    assert '<link rel="canonical"' in html
    assert 'application/ld+json' in html
    assert 'CourierService' in html
    assert home.headers["X-Content-Type-Options"] == "nosniff"
    assert home.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in home.headers["Permissions-Policy"]
    assert "object-src 'none'" in home.headers["Content-Security-Policy"]

    app_page = client.get("/app")
    assert app_page.status_code == 200
    assert "noindex, nofollow" in app_page.headers.get("X-Robots-Tag", "")
    assert "no-store" in app_page.headers.get("Cache-Control", "")
    assert "camera=(self)" in app_page.headers.get("Permissions-Policy", "")

    static_css = client.get("/static/css/public.min.css?v=24")
    assert static_css.status_code == 200
    assert "immutable" in static_css.headers.get("Cache-Control", "")

    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    robots_txt = robots.get_data(as_text=True)
    assert "Disallow: /app" in robots_txt
    assert "Sitemap:" in robots_txt

    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    sm_txt = sitemap.get_data(as_text=True)
    assert "<urlset" in sm_txt
    assert "/about</loc>" in sm_txt
    assert "/track</loc>" in sm_txt

    # Reject cross-site API calls via Fetch Metadata
    cross_site = client.get("/api/public/track/FLC-SAMPLE-1001", headers={"Sec-Fetch-Site": "cross-site"})
    assert cross_site.status_code == 403

    # Enforce login brute-force rate limit (15 failed attempts -> 429 on 16th)
    csrf = _get_csrf(client)
    for _ in range(15):
        r = client.post(
            "/api/auth/login",
            json={"email": "admin@falconlogistics.local", "password": "wrong-password"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 401
    blocked = client.post(
        "/api/auth/login",
        json={"email": "admin@falconlogistics.local", "password": "wrong-password"},
        headers={"X-CSRF-Token": csrf},
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_rbac_privilege_escalation_pagination_sqli_and_cache(client):
    csrf = _login_admin(client)

    # Admin cannot create a Super Admin account (privilege escalation prevention)
    esc = client.post(
        "/api/users",
        json={
            "name": "Rogue Super",
            "email": "super@falconlogistics.local",
            "phone": "+919820000001",
            "branch": "Pune",
            "role": "super_admin",
            "is_active": True,
            "password": "Password@123",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert esc.status_code == 403

    # Admin creates a Staff account cleanly
    staff_res = client.post(
        "/api/users",
        json={
            "name": "Warehouse Staff",
            "email": "staff@falconlogistics.local",
            "phone": "+919820000002",
            "branch": "Pune",
            "role": "staff",
            "is_active": True,
            "password": "StaffPass@123",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert staff_res.status_code == 201

    # DB-level pagination metadata works on /api/shipments
    page1 = client.get("/api/shipments?limit=2&page=1")
    assert page1.status_code == 200
    p1 = page1.get_json()
    assert p1["limit"] == 2
    assert p1["page"] == 1
    assert len(p1["shipments"]) == 2
    assert p1["total"] >= 4
    assert p1["has_prev"] is False
    assert p1["has_next"] is True

    page2 = client.get("/api/shipments?limit=2&page=2")
    p2 = page2.get_json()
    assert p2["page"] == 2
    assert p2["has_prev"] is True
    assert p2["shipments"][0]["id"] != p1["shipments"][0]["id"]

    # SQL injection payload in search / tracking safely returns empty or 404 without bypassing query
    sqli_search = client.get("/api/shipments?q=' OR '1'='1")
    assert sqli_search.status_code == 200
    assert sqli_search.get_json()["total"] == 0
    assert client.get("/api/public/track/' OR '1'='1").status_code == 404

    # Cache hit & invalidation test with in-memory store attached to CacheBackend
    cache_obj = client.application.extensions["cache"]
    backing = {}
    cache_obj.enabled = True
    cache_obj.backend = "mock-redis"
    cache_obj.get_json = lambda k: backing.get(k)
    cache_obj.set_json = lambda k, v, ttl_seconds=120: backing.__setitem__(k, v) or True
    cache_obj.delete = lambda *ks: [backing.pop(k, None) for k in ks]
    cache_obj.delete_prefix = lambda p: [backing.pop(k, None) for k in list(backing) if k.startswith(p)]

    assert client.get("/api/public/track/FLC-SAMPLE-1001").status_code == 200
    assert "falcon:v1:track:FLC-SAMPLE-1001" in backing

    # Update status -> invalidates tracking cache
    target_id = client.get("/api/shipments/by-awb/FLC-SAMPLE-1001").get_json()["id"]
    up = client.post(
        f"/api/shipments/{target_id}/status",
        json={"status": "In Transit", "location": "Nashik Hub"},
        headers={"X-CSRF-Token": csrf},
    )
    assert up.status_code == 200
    assert "falcon:v1:track:FLC-SAMPLE-1001" not in backing

    # Sign in as Staff: allowed on shipments, blocked (403) on /api/users & /api/settings PUT
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    csrf_staff = _get_csrf(client)
    login_staff = client.post(
        "/api/auth/login",
        json={"email": "staff@falconlogistics.local", "password": "StaffPass@123"},
        headers={"X-CSRF-Token": csrf_staff},
    )
    assert login_staff.status_code == 200
    csrf_staff = login_staff.get_json()["csrf_token"]
    assert client.get("/api/shipments").status_code == 200
    assert client.get("/api/users").status_code == 403
    assert client.put("/api/settings", json={"workspace_name": "Hack"}, headers={"X-CSRF-Token": csrf_staff}).status_code == 403

    # Gzip compression test in local/WSGI mode
    gz = client.get("/", headers={"Accept-Encoding": "gzip"})
    assert gz.status_code == 200
    assert gz.headers.get("Content-Encoding") == "gzip"


def test_multibox_dimensions_and_tracking_number(client):
    csrf = _login_admin(client)
    res = client.post(
        "/api/shipments",
        json={
            "awb": "LR-998877",
            "tracking_number": "TRK-554433",
            "booking_date": "2026-12-29",
            "booking_type": "FOD",
            "shipment_type": "Domestic",
            "courier_company": "Falcon",
            "shipment_mode": "Surface",
            "content_type": "NDOX",
            "service_type": "Fasttrack",
            "consignor_name": "Sender Box Co",
            "consignor_city": "Pune",
            "consignor_pincode": "411017",
            "receiver_name": "Receiver Box Co",
            "receiver_city": "Mumbai",
            "receiver_pincode": "400001",
            "pieces": 3,
            "actual_weight": 18.5,
            "rate": 1200,
            "other_charges": 150,
            "box_dimensions": [
                {"length": 30, "width": 20, "height": 15},
                {"length": 45, "width": 35, "height": 25},
                {"length": 50, "width": 40, "height": 30},
            ],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 201
    created = res.get_json()
    assert created["awb"] == "LR-998877"
    assert created["tracking_number"] == "TRK-554433"
    assert len(created["box_dimensions"]) == 3
    assert created["box_dimensions"][1]["width"] == 35
    assert created["length"] == 30

    # Lookup works by tracking_number on both public tracker and authenticated AWB scanner
    pub = client.get("/api/public/track/TRK-554433")
    assert pub.status_code == 200
    assert pub.get_json()["awb"] == "LR-998877"
    scan_by_track = client.get("/api/shipments/by-awb/TRK-554433")
    assert scan_by_track.status_code == 200
    assert scan_by_track.get_json()["awb"] == "LR-998877"

    # Freight / rate is optional even on Cash bookings
    no_rate = client.post(
        "/api/shipments",
        json={
            "awb": "FLC-OPT-FREIGHT",
            "booking_date": "2026-12-30",
            "booking_type": "Cash",
            "shipment_type": "Domestic",
            "courier_company": "Falcon",
            "shipment_mode": "Surface",
            "content_type": "NDOX",
            "service_type": "Fasttrack",
            "consignor_name": "Sender Simple",
            "consignor_city": "Pune",
            "consignor_pincode": "411018",
            "receiver_name": "Receiver Simple",
            "receiver_city": "Mumbai",
            "receiver_pincode": "400001",
            "pieces": 1,
            "actual_weight": 5.0,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert no_rate.status_code == 201
    assert no_rate.get_json()["rate"] is None


def _pdf_plain_text(pdf_bytes: bytes) -> str:
    """Decompress FlateDecode PDF content streams for exact assertion checks in tests."""
    import re
    import zlib

    chunks: list[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, re.DOTALL):
        try:
            raw = zlib.decompress(m.group(1))
            chunks.append(raw.decode("latin-1", "ignore"))
        except zlib.error:
            pass
    return "\n".join(chunks)


def test_multiple_invoices_parcels_pdf_zip_and_validation(client):
    import zipfile

    csrf = _login_admin(client)

    # Validation checks: negative invoice amount, empty invoice no, duplicate invoice no, non-positive parcel
    bad_payload = {
        "awb": "FLC-INV-VAL-01",
        "booking_date": "2026-12-29",
        "booking_type": "Cash",
        "shipment_type": "Domestic",
        "courier_company": "Falcon",
        "shipment_mode": "Surface",
        "content_type": "NDOX",
        "service_type": "Fasttrack",
        "consignor_name": "Sender Val",
        "consignor_city": "Pune",
        "consignor_pincode": "411017",
        "receiver_name": "Receiver Val",
        "receiver_city": "Mumbai",
        "receiver_pincode": "400001",
        "rate": 1000,
        "invoices": [
            {"invoice_number": "INV-DUP", "invoice_amount": -10, "eway_bills": ["EWB111"]},
            {"invoice_number": "INV-DUP", "invoice_amount": 500, "eway_bills": []},
        ],
        "parcels": [
            {"length": 0, "width": 10, "height": 10, "weight_per_box": 0, "box_count": 0},
        ],
    }
    bad_res = client.post("/api/shipments", json=bad_payload, headers={"X-CSRF-Token": csrf})
    assert bad_res.status_code == 400
    bad_fields = bad_res.get_json()["fields"]
    assert "invoice_0_amount" in bad_fields
    assert "invoice_1_number" in bad_fields
    assert "parcel_0_length" in bad_fields
    assert "parcel_0_weight" in bad_fields
    assert "parcel_0_boxes" in bad_fields

    # Exact verification scenario:
    # Invoice #1 = Rs 2,335 (2 E-Way bills), Invoice #2 = Rs 3,562 -> Total = Rs 5,897
    # Parcel #1: 45x45x45, 15 kg/box, 5 boxes (75 kg)
    # Parcel #2: 60x60x60, 5 kg/box, 9 boxes (45 kg) -> Total = 14 Boxes, 120 KG
    good_payload = {
        "awb": "FLC-MULTI-14",
        "booking_date": "2026-12-29",
        "booking_type": "Credit without quotation",
        "booking_action": "save",
        "customer_reference": "PO-9910-M",
        "shipment_type": "Domestic",
        "courier_company": "Falcon",
        "shipment_mode": "Surface",
        "content_type": "NDOX",
        "service_type": "Fasttrack",
        "status": "Booked",
        "consignor_name": "Apex Manufacturing",
        "consignor_city": "Pune",
        "consignor_pincode": "411026",
        "receiver_name": "Beta Warehousing",
        "receiver_city": "Bengaluru",
        "receiver_pincode": "560001",
        "product_name": "Precision Components",
        "rate": 4200,
        "invoices": [
            {
                "invoice_number": "1223",
                "invoice_amount": 2335,
                "eway_bills": ["EWB11002233", "EWB11002244"],
            },
            {
                "invoice_number": "12358",
                "invoice_amount": 3562,
                "eway_bills": ["EWB99887766"],
            },
        ],
        "parcels": [
            {"length": 45, "width": 45, "height": 45, "weight_per_box": 15, "box_count": 5},
            {"length": 60, "width": 60, "height": 60, "weight_per_box": 5, "box_count": 9},
        ],
    }

    # Verify individual PDF download BEFORE saving (draft flow) & separation of invoice data
    pdf_draft = client.post(
        "/api/invoices/pdf",
        json={
            "invoice_index": 1,
            "invoice": good_payload["invoices"][0],
            "shipment": {**good_payload, "total_boxes": 14, "total_weight": 120},
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert pdf_draft.status_code == 200
    assert pdf_draft.mimetype == "application/pdf"
    assert "Falcon_Invoice_1223.pdf" in pdf_draft.headers["Content-Disposition"]
    assert pdf_draft.data.startswith(b"%PDF-1.4")
    pdf1_text = _pdf_plain_text(pdf_draft.data)
    assert "1223" in pdf1_text
    assert "2,335.00" in pdf1_text
    assert "27AEAPV4146C2ZM" in pdf1_text
    assert "EWB11002233" in pdf1_text
    assert "EWB11002244" in pdf1_text
    assert "PO-9910-M" in pdf1_text
    assert "12358" not in pdf1_text
    assert "3,562.00" not in pdf1_text

    # Verify ZIP package download BEFORE saving
    zip_draft = client.post(
        "/api/invoices/zip",
        json={
            "invoices": good_payload["invoices"],
            "shipment": {**good_payload, "total_boxes": 14, "total_weight": 120},
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert zip_draft.status_code == 200
    assert zip_draft.mimetype == "application/zip"
    assert "Falcon_Invoices_FLC-MULTI-14.zip" in zip_draft.headers["Content-Disposition"]
    with zipfile.ZipFile(io.BytesIO(zip_draft.data)) as zf:
        names = zf.namelist()
        assert names == ["Falcon_Invoice_1223.pdf", "Falcon_Invoice_12358.pdf"]
        assert zf.read("Falcon_Invoice_1223.pdf").startswith(b"%PDF-1.4")
        pdf2_text = _pdf_plain_text(zf.read("Falcon_Invoice_12358.pdf"))
        assert "12358" in pdf2_text
        assert "3,562.00" in pdf2_text
        assert "EWB99887766" in pdf2_text
        assert "EWB11002233" not in pdf2_text

    # Save shipment & verify relational calculation results
    created_res = client.post("/api/shipments", json=good_payload, headers={"X-CSRF-Token": csrf})
    assert created_res.status_code == 201
    saved = created_res.get_json()
    sid = saved["id"]

    assert saved["total_boxes"] == 14
    assert saved["pieces"] == 14
    assert saved["total_weight"] == 120.0
    assert saved["actual_weight"] == 120.0
    assert saved["total_invoice_amount"] == 5897.0
    assert saved["invoice_val"] == 5897.0
    assert saved["invoice_no"] == "1223, 12358"
    assert saved["customer_reference"] == "PO-9910-M"
    assert len(saved["invoices"]) == 2
    assert saved["invoices"][0]["eway_bills"] == ["EWB11002233", "EWB11002244"]
    assert len(saved["parcels"]) == 2
    assert saved["parcels"][0]["total_weight"] == 75.0
    assert saved["parcels"][1]["total_weight"] == 45.0

    # Reopen saved shipment via GET & verify saved invoice PDF & ZIP endpoints
    reopened = client.get(f"/api/shipments/{sid}").get_json()
    assert reopened["total_boxes"] == 14
    assert reopened["total_weight"] == 120.0
    assert reopened["total_invoice_amount"] == 5897.0
    inv1_id = reopened["invoices"][0]["id"]
    assert client.get(f"/api/shipments/{sid}/invoices/{inv1_id}/pdf").data.startswith(b"%PDF-1.4")
    saved_zip = client.get(f"/api/shipments/{sid}/invoices/zip")
    assert saved_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(saved_zip.data)) as zf:
        assert len(zf.namelist()) == 2

    # Save and Book update (idempotent replacement -> no duplicate child rows)
    upd_payload = {
        **good_payload,
        "booking_action": "save_and_book",
    }
    upd_res = client.put(f"/api/shipments/{sid}", json=upd_payload, headers={"X-CSRF-Token": csrf})
    assert upd_res.status_code == 200
    upd = upd_res.get_json()
    assert upd["status"] == "Booked"
    assert len(upd["invoices"]) == 2
    assert len(upd["parcels"]) == 2


def test_parse_shipment_receipt_endpoint(client) -> None:
    # Unauthenticated with a session CSRF token must still be rejected with 401
    pub_csrf = _get_csrf(client)
    unauth = client.post(
        "/api/shipments/parse-receipt",
        json={"ocr_text": "LR No: FLC-999111"},
        headers={"X-CSRF-Token": pub_csrf},
    )
    assert unauth.status_code == 401

    csrf = _login_admin(client)

    # CSRF must be enforced
    no_csrf = client.post("/api/shipments/parse-receipt", json={"ocr_text": "LR No: FLC-999111"})
    assert no_csrf.status_code == 403

    # Full OCR + barcode parse test
    sample_ocr = """FALCON LOGISTICS
TRUCK NO : GJO6BY7724
Vehicle Type : Pickup
LR No: FLC-456313596 Tracking No: FLC-456313596
DATE : 30-12-2026
FROM : PUNE
TO : COIMBATORE
CONSIGNOR NAME & ADDRESS : ATLAS COPCO INDIA LTD ABDUL QADIR ATTAR
KWT PIMPRI PUNE 411019, PUNE, Maharashtra, 411019 · Mob: 9819419974
Dispatch From : Pune
CONSIGNEE NAME & ADDRESS : TRIDENT PENUMATICS PVT LTD
2 ND CROSS ROAD COIMBATORE, COIMBATORE, TAMILNADU, 641201 · Mob: 9766600480
1 BOX CONSIGNMENT MATERIAL 5 kg Courier Charges 4000.00
Falcon Air (Fasttrack) Dim: B1: 50x35x10 cm
INVOICE NO. : DC-261229-7374
COURIER : Falcon (Air)
CONTENT : NDOX SERVICE : Fasttrack
E-WAY BILL NO : 282360051816
Basis Of Booking : CASH
VALUE : Rs. 88500
"""
    res = client.post(
        "/api/shipments/parse-receipt",
        json={"ocr_text": sample_ocr, "barcode_value": "FLC-456313596"},
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 200
    data = res.get_json()
    ext = data["extracted"]
    assert data["filled_count"] >= 20
    assert ext["awb"] == "FLC-456313596"
    assert ext["vehicle_number"] == "GJ06BY7724"
    assert ext["vehicle_type"] == "Pickup"
    assert ext["booking_date"] == "2026-12-30"
    assert ext["shipment_mode"] == "Air"
    assert ext["service_type"] == "Fasttrack"
    assert ext["booking_type"] == "Cash"
    assert ext["consignor_name"].startswith("ATLAS COPCO")
    assert ext["consignor_pincode"] == "411019"
    assert ext["receiver_name"].startswith("TRIDENT")
    assert ext["receiver_pincode"] == "641201"
    assert ext["rate"] == 4000.0
    assert ext["invoices"][0]["invoice_number"] == "DC-261229-7374"
    assert ext["invoices"][0]["invoice_amount"] == 88500.0
    assert ext["invoices"][0]["eway_bills"] == ["282360051816"]
    assert ext["parcels"][0]["length"] == 50.0
    assert ext["parcels"][0]["width"] == 35.0
    assert ext["parcels"][0]["height"] == 10.0
    assert ext["parcels"][0]["weight_per_box"] == 5.0
    assert ext["parcels"][0]["box_count"] == 1

    # CSP on /app allows local WASM + worker without blocking offline Tesseract
    app_page = client.get("/app")
    assert app_page.status_code == 200
    csp = app_page.headers.get("Content-Security-Policy", "")
    assert "'wasm-unsafe-eval'" in csp
    assert "worker-src 'self' blob:" in csp
    html = app_page.get_data(as_text=True)
    assert "sf-receipt-scan-card" not in html
    assert "sf-scan-consignor-btn" in html
    assert "sf-scan-receiver-btn" in html
    assert "addr-scan-dialog" in html


def test_parse_shipment_address_endpoint(client) -> None:
    pub_csrf = _get_csrf(client)
    unauth = client.post(
        "/api/shipments/parse-address",
        json={"ocr_text": "ATLAS COPCO INDIA LTD", "target": "consignor"},
        headers={"X-CSRF-Token": pub_csrf},
    )
    assert unauth.status_code == 401

    csrf = _login_admin(client)
    consignor_crop = """CONSIGNOR
ATLAS COPCO INDIA LTD ABDUL QADIR ATTAR
KWT PIMPRI PUNE 411019, PUNE, Maharashtra, 411019 · Mob: 9819419974
Dispatch From : Pune"""
    res1 = client.post(
        "/api/shipments/parse-address",
        json={"ocr_text": consignor_crop, "target": "consignor"},
        headers={"X-CSRF-Token": csrf},
    )
    assert res1.status_code == 200
    ext1 = res1.get_json()["extracted"]
    assert ext1["name"].startswith("ATLAS COPCO")
    assert ext1["pincode"] == "411019"
    assert ext1["phone"] == "9819419974"
    assert ext1["city"] == "Pune"
    assert ext1["state"] == "Maharashtra"

    receiver_crop = """TRIDENT PENUMATICS PVT LTD
2 ND CROSS ROAD COIMBATORE, COIMBATORE, TAMILNADU, 641201 · Mob: 9766600480
dispatch@trident.example.com"""
    res2 = client.post(
        "/api/shipments/parse-address",
        json={"ocr_text": receiver_crop, "target": "receiver"},
        headers={"X-CSRF-Token": csrf},
    )
    assert res2.status_code == 200
    ext2 = res2.get_json()["extracted"]
    assert ext2["name"] == "TRIDENT PENUMATICS PVT LTD"
    assert ext2["pincode"] == "641201"
    assert ext2["phone"] == "9766600480"
    assert ext2["city"] == "Coimbatore"
    assert ext2["state"] == "Tamil Nadu"
    assert ext2["email"] == "dispatch@trident.example.com"


def test_google_drive_receipt_backup_and_sync(client, monkeypatch) -> None:
    import gdrive_storage

    monkeypatch.setenv("GOOGLE_DRIVE_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("GOOGLE_DRIVE_CLIENT_SECRET", "test-client-secret")
    gdrive_storage.clear_gdrive_caches()

    drive_files: dict[str, bytes] = {}
    counter = {"n": 0}

    monkeypatch.setattr(gdrive_storage, "refresh_access_token", lambda cid, csec, rtok: "mock-access-token")
    monkeypatch.setattr("app.refresh_access_token", lambda cid, csec, rtok: "mock-access-token")
    monkeypatch.setattr(
        gdrive_storage,
        "get_drive_about",
        lambda tok: {
            "email": "owner5tb@example.com",
            "display_name": "Falcon Owner",
            "limit_bytes": 5 * (1024**4),
            "usage_bytes": 2 * (1024**3),
        },
    )
    monkeypatch.setattr(
        "app.get_drive_about",
        lambda tok: {
            "email": "owner5tb@example.com",
            "display_name": "Falcon Owner",
            "limit_bytes": 5 * (1024**4),
            "usage_bytes": 2 * (1024**3),
        },
    )
    monkeypatch.setattr(
        gdrive_storage,
        "ensure_backup_folder",
        lambda tok, folder_id="", folder_name="Falcon Logistics Receipts Backup": ("folder-root-1", folder_name),
    )
    monkeypatch.setattr(
        "app.ensure_backup_folder",
        lambda tok, folder_id="", folder_name="Falcon Logistics Receipts Backup": ("folder-root-1", folder_name),
    )

    def fake_upload(conn, *, awb, raw_bytes, mime_type, original_name):
        counter["n"] += 1
        fid = f"drv-file-{counter['n']}"
        drive_files[fid] = raw_bytes
        return {
            "file_id": fid,
            "stored_name": f"gdrive:{fid}",
            "file_name": f"{awb}_{original_name}",
            "web_view_link": f"https://drive.google.com/file/d/{fid}/view",
            "mime_type": mime_type,
            "size_bytes": len(raw_bytes),
            "folder_id": "folder-root-1",
        }

    def fake_download(conn, file_id):
        if file_id not in drive_files:
            raise RuntimeError("not found")
        return drive_files[file_id], "image/png"

    monkeypatch.setattr("app.upload_receipt_to_drive", fake_upload)
    monkeypatch.setattr("app.download_file_from_drive", fake_download)

    csrf = _login_admin(client)

    # Connect Drive account via token verification endpoint
    conn_res = client.post(
        "/api/settings/gdrive/manual-token",
        json={"refresh_token": "mock-refresh-tok"},
        headers={"X-CSRF-Token": csrf},
    )
    assert conn_res.status_code == 200
    gd = conn_res.get_json()["gdrive"]
    assert gd["connected"] is True
    assert gd["account_email"] == "owner5tb@example.com"
    assert gd["quota_limit_bytes"] == 5 * (1024**4)

    # Upload a new shipment with a PNG receipt -> stored in Google Drive, NOT media_blobs
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00\x00\x04\x00\x01"
        b"\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    created_res = client.post(
        "/api/shipments",
        data={
            "awb": "FLC-GDRIVE-01",
            "booking_date": "2026-12-30",
            "booking_type": "Cash",
            "shipment_type": "Domestic",
            "courier_company": "Falcon",
            "shipment_mode": "Air",
            "content_type": "NDOX",
            "service_type": "Fasttrack",
            "status": "Booked",
            "consignor_name": "Drive Sender",
            "consignor_city": "Pune",
            "receiver_name": "Drive Receiver",
            "receiver_city": "Mumbai",
            "pieces": "1",
            "actual_weight": "2.0",
            "receipt": (io.BytesIO(png_bytes), "drive-pod.png"),
        },
        headers={"X-CSRF-Token": csrf},
        content_type="multipart/form-data",
    )
    assert created_res.status_code == 201
    created = created_res.get_json()
    sid = created["id"]
    assert created["has_receipt"] is True

    # Verify DB stored gdrive:<id> reference without duplicating into media_blobs
    from db import get_connection
    with client.application.app_context():
        c = get_connection(client.application.config["DATABASE_PATH"])
        try:
            row = c.execute("SELECT receipt_stored_name FROM shipments WHERE id = ?", (sid,)).fetchone()
            assert row["receipt_stored_name"] == "gdrive:drv-file-1"
            assert c.execute("SELECT COUNT(*) FROM media_blobs WHERE stored_name = 'gdrive:drv-file-1'").fetchone()[0] == 0
        finally:
            c.close()

    # Streaming works for both Ops API and public tracking
    ops_rcpt = client.get(f"/api/shipments/{sid}/receipt")
    assert ops_rcpt.status_code == 200
    assert ops_rcpt.data == png_bytes
    pub_rcpt = client.get("/api/public/track/FLC-GDRIVE-01/receipt")
    assert pub_rcpt.status_code == 200
    assert pub_rcpt.data == png_bytes

    # Deleting the shipment removes shipment row while preserving Drive file + backup log
    del_res = client.delete(f"/api/shipments/{sid}", headers={"X-CSRF-Token": csrf})
    assert del_res.status_code == 200
    assert "drv-file-1" in drive_files
    backups = client.get("/api/settings/gdrive/backups").get_json()["backups"]
    kept = [b for b in backups if b["awb"] == "FLC-GDRIVE-01"]
    assert len(kept) == 1
    assert kept[0]["status"] == "shipment_deleted"
    assert kept[0]["drive_file_id"] == "drv-file-1"

    # Syncing existing seeded DB receipts pushes FLC-SAMPLE-1001 to Google Drive
    sync_res = client.post("/api/settings/gdrive/sync", json={}, headers={"X-CSRF-Token": csrf})
    assert sync_res.status_code == 200
    assert sync_res.get_json()["synced_count"] >= 1




