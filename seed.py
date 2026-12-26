"""Local demo setup script — creates sample admin, operator, pickup hubs, and synthetic shipments."""

from __future__ import annotations

import io
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw
from werkzeug.security import generate_password_hash

from db import BASE_DIR, get_connection, init_db, is_serverless_env, save_media_blob, transaction, utc_now_iso
from excel_import import generate_sample_workbook, generate_template_workbook


def _create_sample_receipt_image(upload_dir: Path) -> tuple[str, int, bytes]:
    """Create a synthetic sample receipt PNG in the protected upload directory and return bytes."""
    stored_name = f"sample_{uuid.uuid4().hex}.png"

    img = Image.new("RGB", (680, 420), (252, 251, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 660, 400], outline=(56, 48, 128), width=3)
    draw.rectangle([20, 20, 660, 86], fill=(56, 48, 128))
    draw.text((40, 44), "FALCON LOGISTICS - SYNTHETIC SAMPLE RECEIPT", fill=(255, 255, 255))
    lines = [
        "AWB: FLC-SAMPLE-1001",
        "Status: Delivered (Sample Record)",
        "Origin Hub: Pune, Maharashtra",
        "Destination Hub: New Delhi, Delhi",
        "Courier Partner: Falcon Express (Air / Express)",
        "Pieces: 2   |   Weight: 3.40 kg",
        "Note: Synthetic demonstration attachment for local testing.",
    ]
    y = 118
    for line in lines:
        draw.text((44, y), line, fill=(24, 22, 43))
        y += 36
    draw.rectangle([44, 348, 280, 382], fill=(251, 150, 98))
    draw.text((58, 358), "CUSTOMER-VISIBLE COPY", fill=(24, 22, 43))

    buf = io.BytesIO()
    img.save(buf, "PNG")
    png_bytes = buf.getvalue()
    try:
        upload_dir.mkdir(parents=True, exist_ok=True)
        (upload_dir / stored_name).write_bytes(png_bytes)
    except OSError:
        pass
    return stored_name, len(png_bytes), png_bytes


def ensure_excel_templates() -> None:
    """Ensure downloadable template and sample workbooks exist under static/templates."""
    tpl_dir = BASE_DIR / "static" / "templates"
    tpl_path = tpl_dir / "Falcon_Logistics_Shipment_Import_Template.xlsx"
    sample_path = tpl_dir / "Falcon_Logistics_Sample_Import.xlsx"
    if tpl_path.is_file() and sample_path.is_file():
        return
    try:
        if not tpl_path.is_file():
            generate_template_workbook(tpl_path)
        if not sample_path.is_file():
            generate_sample_workbook(sample_path)
    except OSError:
        pass


def seed_demo_data(db_path: str | Path | None = None, upload_dir: str | Path | None = None) -> dict[str, int]:
    """Populate database with a local demo admin, operator, pickup hubs, and synthetic sample shipments."""
    init_db(db_path)
    ensure_excel_templates()

    default_upload = "/tmp/falcon_uploads/receipts" if is_serverless_env() else "instance/uploads/receipts"
    resolved_upload = Path(upload_dir) if upload_dir else Path(os.environ.get("UPLOAD_DIR", default_upload))
    if not resolved_upload.is_absolute():
        resolved_upload = BASE_DIR / resolved_upload

    admin_email = os.environ.get("DEMO_ADMIN_EMAIL", "admin@falconlogistics.local").strip().lower()
    admin_password = os.environ.get("DEMO_ADMIN_PASSWORD", "falcon123")
    admin_name = os.environ.get("DEMO_ADMIN_NAME", "Falcon Operations Admin").strip()

    now_dt = datetime.now(timezone.utc)
    now = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    conn = get_connection(db_path)
    created_users = 0
    created_shipments = 0
    try:
        with transaction(conn):
            # 1. Users
            if conn.execute("SELECT id FROM users WHERE email = ?", (admin_email,)).fetchone() is None:
                conn.execute(
                    """
                    INSERT INTO users (name, email, phone, branch, role, password_hash, is_active, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'admin', ?, 1, ?, ?)
                    """,
                    (admin_name, admin_email, "+91-9820000001", "Pune", generate_password_hash(admin_password), now, now),
                )
                created_users += 1

            ops_email = "ops@falconlogistics.local"
            if conn.execute("SELECT id FROM users WHERE email = ?", (ops_email,)).fetchone() is None:
                conn.execute(
                    """
                    INSERT INTO users (name, email, phone, branch, role, password_hash, is_active, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'operator', ?, 1, ?, ?)
                    """,
                    ("Aarav Kulkarni (Demo Ops)", ops_email, "+91-9820000002", "Mumbai", generate_password_hash("ops12345"), now, now),
                )
                created_users += 1

            admin_row = conn.execute("SELECT id FROM users WHERE email = ?", (admin_email,)).fetchone()
            admin_id = admin_row["id"] if admin_row else None

            # 2. Pickup addresses
            if conn.execute("SELECT COUNT(*) AS c FROM pickup_addresses").fetchone()["c"] == 0:
                conn.execute(
                    """
                    INSERT INTO pickup_addresses (alias, address, city, state, country, pincode, is_default, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'India', ?, 1, ?, ?)
                    """,
                    ("Pune Main Hub", "Office 422/2217, Sant Tukaram Nagar, Pimpri Colony", "Pune", "Maharashtra", "411017", now, now),
                )
                conn.execute(
                    """
                    INSERT INTO pickup_addresses (alias, address, city, state, country, pincode, is_default, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'India', ?, 0, ?, ?)
                    """,
                    ("Mumbai Bhiwandi Hub", "Plot 18, Logistics Park, Bhiwandi Bypass", "Mumbai", "Maharashtra", "421302", now, now),
                )

            # 3. Synthetic sample shipments
            sample_defs = [
                {
                    "awb": "FLC-SAMPLE-1001",
                    "days_ago": 4,
                    "booking_type": "Cash",
                    "shipment_type": "Domestic",
                    "courier_company": "Falcon",
                    "shipment_mode": "Air",
                    "content_type": "NDOX",
                    "service_type": "Fasttrack",
                    "status": "Delivered",
                    "delivery_days_ago": 1,
                    "branch": "Pune",
                    "consignor_name": "Meridian Instruments (Sample)",
                    "consignor_phone": "+91-9820111101",
                    "consignor_email": "dispatch@meridian.example",
                    "consignor_address": "Plot 22, Bhosari MIDC",
                    "consignor_city": "Pune",
                    "consignor_state": "Maharashtra",
                    "consignor_pincode": "411026",
                    "receiver_name": "Northstar Labs (Sample)",
                    "receiver_phone": "+91-9811222201",
                    "receiver_email": "receiving@northstar.example",
                    "receiver_address": "Block C-14, Okhla Industrial Phase I",
                    "receiver_city": "New Delhi",
                    "receiver_state": "Delhi",
                    "receiver_pincode": "110020",
                    "product_name": "Calibration Gauges",
                    "pieces": 2,
                    "actual_weight": 3.4,
                    "rate": 1150.0,
                    "is_cod": 0,
                    "cod_amount": 0.0,
                    "internal_note": "[Sample] Synthetic delivered shipment with customer-visible receipt.",
                    "with_receipt": True,
                    "events": [
                        ("Booked", "Pune Hub", "Shipment booked at Pune counter", 4, 10),
                        ("In Transit", "Mumbai Air Gateway", "Manifested on evening air freight", 3, 19),
                        ("Out for Delivery", "New Delhi South Hub", "Assigned to local delivery courier", 1, 9),
                        ("Delivered", "New Delhi", "Delivered and signed at receiving desk", 1, 15),
                    ],
                },
                {
                    "awb": "FLC-SAMPLE-1002",
                    "days_ago": 2,
                    "booking_type": "Credit without quotation",
                    "shipment_type": "Domestic",
                    "courier_company": "Bluedart",
                    "shipment_mode": "Air",
                    "content_type": "DOX",
                    "service_type": "Fasttrack",
                    "status": "Out for Delivery",
                    "delivery_days_ago": None,
                    "branch": "Pune",
                    "consignor_name": "Sahyadri Legal LLP (Sample)",
                    "consignor_phone": "+91-9820111102",
                    "consignor_email": "desk@sahyadrilegal.example",
                    "consignor_address": "Suite 502, FC Road",
                    "consignor_city": "Pune",
                    "consignor_state": "Maharashtra",
                    "consignor_pincode": "411004",
                    "receiver_name": "Crescent Holdings (Sample)",
                    "receiver_phone": "+91-9845222202",
                    "receiver_email": "mailroom@crescent.example",
                    "receiver_address": "14th Floor, Residency Road",
                    "receiver_city": "Bengaluru",
                    "receiver_state": "Karnataka",
                    "receiver_pincode": "560025",
                    "product_name": "Signed Contract Folder",
                    "pieces": 1,
                    "actual_weight": 0.6,
                    "rate": 480.0,
                    "is_cod": 0,
                    "cod_amount": 0.0,
                    "internal_note": "[Sample] Priority document pouch.",
                    "events": [
                        ("Booked", "Pune Hub", "Picked up from sender office", 2, 11),
                        ("In Transit", "Pune Airport Cargo", "Departed for Bengaluru hub", 2, 21),
                        ("Out for Delivery", "Bengaluru Central", "Out for morning delivery run", 0, 8),
                    ],
                },
                {
                    "awb": "FLC-SAMPLE-1003",
                    "days_ago": 1,
                    "booking_type": "FOD",
                    "shipment_type": "Domestic",
                    "courier_company": "Delhivery",
                    "shipment_mode": "Surface",
                    "content_type": "NDOX",
                    "service_type": "Regular",
                    "status": "In Transit",
                    "delivery_days_ago": None,
                    "branch": "Mumbai",
                    "consignor_name": "Konkan Artisans Co (Sample)",
                    "consignor_phone": "+91-9821111103",
                    "consignor_email": "orders@konkanartisans.example",
                    "consignor_address": "Gala 7, Lower Parel",
                    "consignor_city": "Mumbai",
                    "consignor_state": "Maharashtra",
                    "consignor_pincode": "400013",
                    "receiver_name": "Malabar Emporium (Sample)",
                    "receiver_phone": "+91-9895222203",
                    "receiver_email": "store@malabaremporium.example",
                    "receiver_address": "MG Road Arcade",
                    "receiver_city": "Kochi",
                    "receiver_state": "Kerala",
                    "receiver_pincode": "682016",
                    "product_name": "Packaged Retail Merchandise",
                    "pieces": 3,
                    "actual_weight": 8.2,
                    "rate": 920.0,
                    "is_cod": 1,
                    "cod_amount": 4250.0,
                    "internal_note": "[Sample] COD parcel shipment.",
                    "events": [
                        ("Booked", "Mumbai Bhiwandi Hub", "Shipment scanned at origin hub", 1, 14),
                        ("In Transit", "Pune Linehaul", "In transit via western corridor surface linehaul", 0, 6),
                    ],
                },
                {
                    "awb": "FLC-SAMPLE-1004",
                    "days_ago": 0,
                    "booking_type": "Credit with quotation",
                    "shipment_type": "Domestic",
                    "courier_company": "Falcon",
                    "shipment_mode": "Surface",
                    "content_type": "NDOX",
                    "service_type": "Regular",
                    "status": "Booked",
                    "delivery_days_ago": None,
                    "branch": "Pune",
                    "consignor_name": "Atlas Hydraulics (Sample)",
                    "consignor_phone": "+91-9765111104",
                    "consignor_email": "shipping@atlashydraulics.example",
                    "consignor_address": "Sector 10, PCNTDA",
                    "consignor_city": "Pune",
                    "consignor_state": "Maharashtra",
                    "consignor_pincode": "411026",
                    "receiver_name": "Kaveri Engineering (Sample)",
                    "receiver_phone": "+91-9840222204",
                    "receiver_email": "stores@kaverieng.example",
                    "receiver_address": "Ambattur Industrial Estate",
                    "receiver_city": "Chennai",
                    "receiver_state": "Tamil Nadu",
                    "receiver_pincode": "600058",
                    "product_name": "Industrial Valve Assembly",
                    "pieces": 4,
                    "actual_weight": 22.5,
                    "rate": None,
                    "is_cod": 0,
                    "cod_amount": 0.0,
                    "internal_note": "[Sample] Credit with quotation — rate pending commercial approval.",
                    "events": [
                        ("Booked", "Pune Hub", "Booking created; awaiting commercial quotation rate", 0, 10),
                    ],
                },
                {
                    "awb": "FLC-SAMPLE-1005",
                    "days_ago": 3,
                    "booking_type": "Cash",
                    "shipment_type": "Domestic",
                    "courier_company": "DTDC",
                    "shipment_mode": "Air",
                    "content_type": "NDOX",
                    "service_type": "Fasttrack",
                    "status": "Exception",
                    "delivery_days_ago": None,
                    "branch": "Pune",
                    "consignor_name": "Vega Optics (Sample)",
                    "consignor_phone": "+91-9822111105",
                    "consignor_email": "care@vegaoptics.example",
                    "consignor_address": "Kothrud Industrial Estate",
                    "consignor_city": "Pune",
                    "consignor_state": "Maharashtra",
                    "consignor_pincode": "411038",
                    "receiver_name": "Deccan Vision Clinic (Sample)",
                    "receiver_phone": "+91-9849222205",
                    "receiver_email": "desk@deccanvision.example",
                    "receiver_address": "Jubilee Hills Road 36",
                    "receiver_city": "Hyderabad",
                    "receiver_state": "Telangana",
                    "receiver_pincode": "500033",
                    "product_name": "Optical Lenses Box",
                    "pieces": 1,
                    "actual_weight": 1.8,
                    "rate": 640.0,
                    "is_cod": 1,
                    "cod_amount": 1800.0,
                    "internal_note": "[Sample] Delivery rescheduled — recipient office closed on first attempt.",
                    "events": [
                        ("Booked", "Pune Hub", "Fragile parcel booked", 3, 12),
                        ("In Transit", "Hyderabad Hub", "Arrived at destination city hub", 2, 7),
                        ("Out for Delivery", "Jubilee Hills Station", "Out for delivery", 1, 10),
                        ("Exception", "Jubilee Hills Station", "Premises closed; re-attempt scheduled", 1, 17),
                    ],
                },
                {
                    "awb": "FLC-SAMPLE-1006",
                    "days_ago": 5,
                    "booking_type": "Credit without quotation",
                    "shipment_type": "International",
                    "courier_company": "DHL",
                    "shipment_mode": "Air",
                    "content_type": "DOX",
                    "service_type": "Fasttrack",
                    "status": "Delivered",
                    "delivery_days_ago": 2,
                    "branch": "Mumbai",
                    "consignor_name": "Orion Exports (Sample)",
                    "consignor_phone": "+91-9820111106",
                    "consignor_email": "docs@orionexports.example",
                    "consignor_address": "Nariman Point",
                    "consignor_city": "Mumbai",
                    "consignor_state": "Maharashtra",
                    "consignor_pincode": "400021",
                    "receiver_name": "Thames Maritime Ltd (Sample)",
                    "receiver_phone": "+44-2079460123",
                    "receiver_email": "ops@thamesmaritime.example",
                    "receiver_address": "18 Bishopsgate",
                    "receiver_city": "London",
                    "receiver_state": "Greater London",
                    "receiver_country": "United Kingdom",
                    "receiver_pincode": "EC2N 4BQ",
                    "product_name": "Bill of Lading Originals",
                    "pieces": 1,
                    "actual_weight": 0.4,
                    "rate": 2950.0,
                    "is_cod": 0,
                    "cod_amount": 0.0,
                    "internal_note": "[Sample] International air document shipment.",
                    "events": [
                        ("Booked", "Mumbai Hub", "International export dossier accepted", 5, 11),
                        ("In Transit", "Mumbai International Gateway", "Cleared export customs", 4, 22),
                        ("Delivered", "London EC2N", "Delivered to reception desk", 2, 14),
                    ],
                },
                {
                    "awb": "FLC-SAMPLE-1007",
                    "days_ago": 6,
                    "booking_type": "Cash",
                    "shipment_type": "Domestic",
                    "courier_company": "Falcon",
                    "shipment_mode": "Surface",
                    "content_type": "NDOX",
                    "service_type": "Regular",
                    "status": "RTO",
                    "delivery_days_ago": None,
                    "branch": "Pune",
                    "consignor_name": "Surya Apparel (Sample)",
                    "consignor_phone": "+91-9823111107",
                    "consignor_email": "returns@suryaapparel.example",
                    "consignor_address": "Market Yard",
                    "consignor_city": "Pune",
                    "consignor_state": "Maharashtra",
                    "consignor_pincode": "411037",
                    "receiver_name": "Jaipur Craft House (Sample)",
                    "receiver_phone": "+91-9829222207",
                    "receiver_email": "desk@jaipurcraft.example",
                    "receiver_address": "MI Road",
                    "receiver_city": "Jaipur",
                    "receiver_state": "Rajasthan",
                    "receiver_pincode": "302001",
                    "product_name": "Apparel Carton",
                    "pieces": 1,
                    "actual_weight": 2.5,
                    "rate": 540.0,
                    "is_cod": 0,
                    "cod_amount": 0.0,
                    "internal_note": "[Sample] Returned to origin after customer cancellation.",
                    "events": [
                        ("Booked", "Pune Hub", "Shipment booked", 6, 10),
                        ("In Transit", "Jaipur Hub", "Reached Jaipur sorting hub", 4, 15),
                        ("RTO", "Jaipur Hub", "Return to origin initiated on consignee request", 2, 12),
                    ],
                },
            ]

            for item in sample_defs:
                if conn.execute("SELECT id FROM shipments WHERE awb = ?", (item["awb"],)).fetchone() is not None:
                    continue

                bdate = (now_dt - timedelta(days=item["days_ago"])).date().isoformat()
                ddate = (
                    (now_dt - timedelta(days=item["delivery_days_ago"])).date().isoformat()
                    if item.get("delivery_days_ago") is not None
                    else ""
                )

                stored_name = None
                orig_name = None
                mime_type = None
                size_bytes = None
                uploaded_at = None
                if item.get("with_receipt"):
                    stored_name, size_bytes, png_bytes = _create_sample_receipt_image(resolved_upload)
                    orig_name = "sample-receipt-FLC-SAMPLE-1001.png"
                    mime_type = "image/png"
                    uploaded_at = now
                    save_media_blob(conn, stored_name, mime_type, png_bytes)

                cur = conn.execute(
                    """
                    INSERT INTO shipments (
                        awb, booking_date, booking_type, shipment_type, courier_company,
                        shipment_mode, content_type, service_type, status, delivery_date, branch,
                        consignor_name, consignor_phone, consignor_email, consignor_address,
                        consignor_city, consignor_state, consignor_country, consignor_pincode,
                        receiver_name, receiver_phone, receiver_email, receiver_address,
                        receiver_city, receiver_state, receiver_country, receiver_pincode,
                        product_name, pieces, actual_weight, risk_cover_type,
                        rate, is_cod, cod_amount, internal_note,
                        receipt_stored_name, receipt_original_name, receipt_mime_type, receipt_size, receipt_uploaded_at,
                        is_sample, created_by, created_at, updated_at
                    ) VALUES (
                        ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, 'India', ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, 'Owner Risk',
                        ?, ?, ?, ?,
                        ?, ?, ?, ?, ?,
                        1, ?, ?, ?
                    )
                    """,
                    (
                        item["awb"], bdate, item["booking_type"], item["shipment_type"], item["courier_company"],
                        item["shipment_mode"], item["content_type"], item["service_type"], item["status"], ddate, item["branch"],
                        item["consignor_name"], item["consignor_phone"], item["consignor_email"], item["consignor_address"],
                        item["consignor_city"], item["consignor_state"], item["consignor_pincode"],
                        item["receiver_name"], item["receiver_phone"], item["receiver_email"], item["receiver_address"],
                        item["receiver_city"], item["receiver_state"], item.get("receiver_country", "India"), item["receiver_pincode"],
                        item["product_name"], item["pieces"], item["actual_weight"],
                        item["rate"], item["is_cod"], item["cod_amount"], item["internal_note"],
                        stored_name, orig_name, mime_type, size_bytes, uploaded_at,
                        admin_id, now, now,
                    ),
                )
                ship_id = cur.lastrowid
                created_shipments += 1

                for ev_status, ev_loc, ev_note, ev_days_ago, ev_hour in item["events"]:
                    ev_dt = (now_dt - timedelta(days=ev_days_ago)).replace(hour=ev_hour, minute=15, second=0)
                    conn.execute(
                        """
                        INSERT INTO shipment_status_events (shipment_id, status, location, note, event_at, created_by)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (ship_id, ev_status, ev_loc, ev_note, ev_dt.strftime("%Y-%m-%dT%H:%M:%SZ"), admin_id),
                    )
    finally:
        conn.close()

    return {"users_created": created_users, "shipments_created": created_shipments}


if __name__ == "__main__":
    summary = seed_demo_data()
    print(
        f"Demo setup complete: {summary['users_created']} user(s) added, "
        f"{summary['shipments_created']} synthetic sample shipment(s) added."
    )
