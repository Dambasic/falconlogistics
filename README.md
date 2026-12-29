# Falcon Logistics — Courier Operations System

Complete courier booking, AWB tracking, receipt attachment, bulk Excel import, and team operations web application built with **Flask**, **SQLite**, **plain HTML/CSS/JavaScript**, and **openpyxl**.

## Project Surfaces

- **`/`** — Public Falcon Logistics landing page (services, company overview, contact info, and CTA to `/track`; no embedded tracking form).
- **`/track`** — Dedicated full-screen public AWB tracking page with status timeline and customer-visible receipt viewing (no sender/recipient PII exposed).
- **`/app`** — Protected team operations workspace with:
  1. **Overview** — Database-backed KPIs, 7-day shipment activity chart, operational snapshot, and recent bookings.
  2. **Shipments** — Search, filters, CSV export, create/edit booking form, receipt uploads, status timeline updates, and bulk `.xlsx` upload preview/import.
  3. **Users & team** — Admin-managed team directory with branch/role assignment, soft-delete/restore, and last-admin protection.
  4. **Settings** — Workspace contact info, booking defaults, and saved pickup addresses.
  - Top bar **Scan AWB** dialog supporting keyboard-wedge USB/Bluetooth barcode scanners, manual AWB entry, and opt-in camera scanning (`BarcodeDetector`).

---

## Local Installation & Setup

### 1. Create and activate a virtual environment

```bash
cd /Users/paarth/.gemini/antigravity/scratch/falcon-logistics
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` and set a strong `SECRET_KEY` (required for production):

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

### 3. Initialize demo data (local development only)

Run the local seed script to create a demo administrator, a demo operator, saved pickup hubs, Excel templates, and clearly labeled synthetic sample shipments:

```bash
python3 seed.py
```

Default local demo credentials (overridable via `DEMO_ADMIN_EMAIL` and `DEMO_ADMIN_PASSWORD` in `.env`):

- **Admin:** `admin@falconlogistics.local` / `falcon123`
- **Operator:** `ops@falconlogistics.local` / `ops12345`
- **Sample AWBs for `/track`:** `FLC-SAMPLE-1001` (includes sample receipt image), `FLC-SAMPLE-1002`, `FLC-SAMPLE-1003`, `FLC-SAMPLE-1004` (`Credit with quotation`).

> Change or remove demo accounts before exposing any instance outside local development.

### 4. Run the development server

```bash
python3 app.py
```

By default the server listens on `http://127.0.0.1:5050`.

### 5. Run automated tests

```bash
pytest -v
```

---

## Bulk Excel Import Template

- Blank template: `static/templates/Falcon_Logistics_Shipment_Import_Template.xlsx` (also downloadable from **Shipments → Download template**).
- Synthetic sample file: `static/templates/Falcon_Logistics_Sample_Import.xlsx`.

Both use the `Shipments` sheet with all supported columns (`BookingDate`, `BookingType`, `AwbNo`, `ContentType`, `ShipmentType`, `ServiceType`, `ShipmentMode`, `CourierCompany`, `ConsignorFullName`/address/city/pincode/state/country/`ConsignorMobileNo`/`ConsignorEmailId`, `ReceiverFullName`/address/city/pincode/state/country/`ReceiverMobileNo`/`ReceiverEmailId`, `RiskCoverType`, `IsCOD`, `ProductName`, `NoOfPieces`, `Length`, `Width`, `Height`, `ActualWeight`, `InvoiceVal`, `OtherCharges`, `IsFuelChargeApplied`, `InvoiceNo`, `EWayBillNo`, `Rate`). `Rate` may be left blank only when `BookingType` is `Credit with quotation`. Leave `AwbNo` blank on an import row to auto-generate a unique AWB.

---

## Database, Uploads & Backup Guidance

- **SQLite database:** `instance/falcon_logistics.db` (configurable via `DATABASE_PATH`). WAL mode and foreign keys are enabled automatically.
- **Receipt uploads:** Stored outside `static/` at `instance/uploads/receipts/` (configurable via `UPLOAD_DIR`) using generated UUID filenames (`rcpt_<hex>.<ext>`), magic-byte validation, and a 5 MB limit (`MAX_RECEIPT_SIZE_MB`).
- **Backups:** Back up both the SQLite database (using SQLite's online backup command so WAL frames are safely included) and the `instance/uploads/receipts/` directory together:

```bash
sqlite3 instance/falcon_logistics.db ".backup 'backups/falcon_logistics_$(date +%F).db'"
tar -czf backups/receipts_$(date +%F).tar.gz -C instance uploads
```

---

## Production Deployment Guidance

1. **Environment & Secrets:**
   - Set `FLASK_ENV=production`, a 64-char random `SECRET_KEY`, and `SESSION_COOKIE_SECURE=1`.
   - Never commit `.env` or `instance/` to version control.
2. **WSGI Server & HTTPS:**
   - Run behind a reverse proxy (Nginx / Caddy) terminating TLS/HTTPS and forwarding `X-Forwarded-*` headers to Gunicorn:
     ```bash
     gunicorn -w 4 -b 127.0.0.1:8000 app:app
     ```
3. **Migrations:**
   - Schema initialization and version tracking (`schema_migrations`) run automatically via `db.init_db()`. Back up the database before applying future schema updates.
4. **Integrations Not Enabled (Manual Workflows):**
   - **Live carrier APIs / GPS:** Status updates and courier routing are updated manually by operations staff or via Excel import (`Shipment → Update Status`).
   - **Email / SMS notifications:** Outbound email and SMS are not configured; administrators should share newly created user credentials through a secure channel and customers check updates via `/track`.
   - **Payment gateway:** `Cash`, `Credit`, `FOD`, `Credit with quotation`, and `COD` amounts are tracked operationally in records without online payment capture.

---

## Showcase Deployment on Vercel

The repository uses Vercel's zero-configuration Python/Flask layout (`app.py` exporting `app`, `requirements.txt`, and `.vercelignore`):

1. Push this project directory (`falcon-logistics`) to a GitHub repository.
2. In Vercel, click **Add New → Project** and import the repository (leave **Framework Preset** as **Other** / **Flask**).
3. Add environment variable `SECRET_KEY` (a 64-character random hex string) under **Project Settings → Environment Variables**.
4. Set `DATABASE_URL` (Neon Postgres connection string) and optionally `UPSTASH_REDIS_REST_URL` + `UPSTASH_REDIS_REST_TOKEN` (or `REDIS_URL`) for Redis caching, plus `PUBLIC_SITE_URL` / `GOOGLE_SITE_VERIFICATION` for SEO.

### RBAC Roles
- **`super_admin`:** Full system access, including managing `admin` and `super_admin` accounts.
- **`admin`:** Authorized operations and user management (`admin`, `staff`, `operator`, `viewer`); blocked from creating or modifying `super_admin` accounts.
- **`staff` / `operator`:** Shipment creation, editing, AWB scanning, status updates, receipt uploads, archive/restore, and bulk Excel import. Blocked from team/settings management.
- **`viewer`:** Read-only access to the operations workspace.
4. Deploy. On Vercel cold starts (`VERCEL=1`), the app stores showcase SQLite state in `/tmp/falcon_logistics.db` and seeds sample AWBs (`FLC-SAMPLE-1001` through `FLC-SAMPLE-1007`) automatically so `/`, `/about`, `/track`, and `/app` work immediately.

> Note: Vercel serverless `/tmp` storage is ephemeral and resets on cold starts. Use a persistent server + disk volume for live production operations.
