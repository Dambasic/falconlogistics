"""Excel workbook template generation and safe in-memory bulk import parser."""

from __future__ import annotations

import io
import re
import sqlite3
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from validation import clean_str, validate_shipment_payload

TEMPLATE_COLUMNS = [
    "BookingDate",
    "BookingType",
    "AwbNo",
    "ContentType",
    "ShipmentType",
    "ServiceType",
    "ShipmentMode",
    "CourierCompany",
    "ConsignorFullName",
    "ConsignorAddress",
    "ConsignorCity",
    "ConsignorPincode",
    "ConsignorState",
    "ConsignorCountry",
    "ConsignorMobileNo",
    "ConsignorEmailId",
    "ReceiverFullName",
    "ReceiverAddress",
    "ReceiverCity",
    "ReceiverPincode",
    "ReceiverState",
    "ReceiverCountry",
    "ReceiverMobileNo",
    "ReceiverEmailId",
    "RiskCoverType",
    "IsCOD",
    "ProductName",
    "NoOfPieces",
    "Length",
    "Width",
    "Height",
    "ActualWeight",
    "InvoiceVal",
    "OtherCharges",
    "IsFuelChargeApplied",
    "InvoiceNo",
    "EWayBillNo",
    "Rate",
]

# Maps normalized header names -> internal field names.
HEADER_TO_FIELD = {
    "bookingdate": "booking_date",
    "bookingtype": "booking_type",
    "awbno": "awb",
    "awb": "awb",
    "awbnumber": "awb",
    "contenttype": "content_type",
    "shipmenttype": "shipment_type",
    "servicetype": "service_type",
    "shipmentmode": "shipment_mode",
    "couriercompany": "courier_company",
    "courier": "courier_company",
    "consignorfullname": "consignor_name",
    "consignorname": "consignor_name",
    "sendername": "consignor_name",
    "consignoraddress": "consignor_address",
    "senderaddress": "consignor_address",
    "consignorcity": "consignor_city",
    "sendercity": "consignor_city",
    "consignorpincode": "consignor_pincode",
    "senderpincode": "consignor_pincode",
    "consignorstate": "consignor_state",
    "senderstate": "consignor_state",
    "consignorcountry": "consignor_country",
    "sendercountry": "consignor_country",
    "consignormobileno": "consignor_phone",
    "consignormobile": "consignor_phone",
    "consignorphone": "consignor_phone",
    "sendermobile": "consignor_phone",
    "senderphone": "consignor_phone",
    "consignoremailid": "consignor_email",
    "consignoremail": "consignor_email",
    "senderemail": "consignor_email",
    "receiverfullname": "receiver_name",
    "receivername": "receiver_name",
    "recipientname": "receiver_name",
    "consigneename": "receiver_name",
    "receiveraddress": "receiver_address",
    "recipientaddress": "receiver_address",
    "consigneeaddress": "receiver_address",
    "receivercity": "receiver_city",
    "recipientcity": "receiver_city",
    "consigneecity": "receiver_city",
    "receiverpincode": "receiver_pincode",
    "recipientpincode": "receiver_pincode",
    "consigneepincode": "receiver_pincode",
    "receiverstate": "receiver_state",
    "recipientstate": "receiver_state",
    "consigneestate": "receiver_state",
    "receivercountry": "receiver_country",
    "recipientcountry": "receiver_country",
    "consigneecountry": "receiver_country",
    "receivermobileno": "receiver_phone",
    "receivermobile": "receiver_phone",
    "receiverphone": "receiver_phone",
    "recipientmobile": "receiver_phone",
    "recipientphone": "receiver_phone",
    "consigneemobile": "receiver_phone",
    "receiveremailid": "receiver_email",
    "receiveremail": "receiver_email",
    "recipientemail": "receiver_email",
    "consigneeemail": "receiver_email",
    "riskcovertype": "risk_cover_type",
    "iscod": "is_cod",
    "productname": "product_name",
    "noofpieces": "pieces",
    "pieces": "pieces",
    "length": "length",
    "width": "width",
    "height": "height",
    "actualweight": "actual_weight",
    "weight": "actual_weight",
    "invoiceval": "invoice_val",
    "invoicevalue": "invoice_val",
    "othercharges": "other_charges",
    "isfuelchargeapplied": "is_fuel_charge_applied",
    "invoiceno": "invoice_no",
    "ewaybillno": "eway_bill_no",
    "rate": "rate",
    "codamount": "cod_amount",
}

REQUIRED_CANONICAL_HEADERS = {
    "booking_date",
    "booking_type",
    "courier_company",
    "consignor_name",
    "receiver_name",
    "actual_weight",
}


def _normalize_header(val: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", clean_str(val).lower())


def _clean_excel_cell(val: Any, field: str) -> Any:
    """Normalize numeric Excel cells cleanly (e.g., avoid '411001.0' for pincodes/phones/AWBs)."""
    if isinstance(val, float) and val.is_integer():
        if field in {
            "awb",
            "consignor_pincode",
            "receiver_pincode",
            "consignor_phone",
            "receiver_phone",
            "invoice_no",
            "eway_bill_no",
        }:
            return str(int(val))
    if isinstance(val, int) and field in {
        "awb",
        "consignor_pincode",
        "receiver_pincode",
        "consignor_phone",
        "receiver_phone",
        "invoice_no",
        "eway_bill_no",
    }:
        return str(val)
    return val


def _sample_rows() -> list[list[Any]]:
    today = date.today()
    return [
        [
            today.strftime("%d-%m-%Y"), "Credit without quotation", "FLC-BULK-2001", "NDOX", "Domestic", "Fasttrack", "Air", "Bluedart",
            "Sahyadri Precision Parts (Sample)", "Plot 14, MIDC Bhosari", "Pune", "411026", "Maharashtra", "India", "9820011001", "dispatch@sahyadri.example",
            "Nirman Retail Hub (Sample)", "Unit 8, Okhla Phase II", "New Delhi", "110020", "Delhi", "India", "9810022002", "receiving@nirman.example",
            "Company", "No", "Machined Aluminum Brackets", 2, 32, 24, 18, 4.5, 14500, 120, "Yes", "INV-2026-881", "EWB-551029384712", 950,
        ],
        [
            (today - timedelta(days=1)).strftime("%d-%m-%Y"), "Cash", "FLC-BULK-2002", "DOX", "Domestic", "Fasttrack", "Air", "DTDC",
            "Kaveri Legal Advisors (Sample)", "3rd Floor, MG Road", "Bengaluru", "560001", "Karnataka", "India", "9845033003", "ops@kaverilegal.example",
            "Apex Corporate Services (Sample)", "BKC G-Block, Bandra East", "Mumbai", "400051", "Maharashtra", "India", "9821044004", "admin@apexcorp.example",
            "Client", "No", "Signed Tender Dossier", 1, 34, 25, 4, 0.8, 0, 0, "No", "DOC-104", "", 420,
        ],
        [
            (today - timedelta(days=1)).strftime("%d-%m-%Y"), "Credit with quotation", "", "NDOX", "Domestic", "Regular", "Surface", "Falcon",
            "Deccan Agro Supplies (Sample)", "Gate 3, Chakan Industrial Area", "Pune", "410501", "Maharashtra", "India", "9765055005", "logistics@deccanagro.example",
            "Vindhya Distributors (Sample)", "Ring Road Warehouse 12", "Indore", "452010", "Madhya Pradesh", "India", "9826066006", "stores@vindhya.example",
            "No Risk", "No", "Irrigation Valves (24 units)", 6, 60, 45, 40, 28.0, 42000, 350, "Yes", "INV-2026-904", "EWB-881920394811", "",
        ],
    ]


def _style_workbook(wb: openpyxl.Workbook, rows: list[list[Any]]) -> None:
    ws = wb.active
    ws.title = "Shipments"
    header_fill = PatternFill(start_color="383080", end_color="383080", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="18162B")

    ws.append(TEMPLATE_COLUMNS)
    for col_idx, col_name in enumerate(TEMPLATE_COLUMNS, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")
        ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = max(len(col_name) + 5, 15)

    for r_idx, row in enumerate(rows, start=2):
        ws.append(row)
        for c_idx in range(1, len(TEMPLATE_COLUMNS) + 1):
            ws.cell(row=r_idx, column=c_idx).font = body_font

    ws.freeze_panes = "A2"

    inst = wb.create_sheet(title="Fields")
    instructions_rows = [
        ["Fields", "Value Format"],
        ["BookingDate", "DD-MM-YYYY (or YYYY-MM-DD)"],
        ["BookingType", '"Credit with quotation", "Credit without quotation", "FOD", "Cash"'],
        ["AwbNo", "Alpha Numeric (leave blank to auto-generate a unique AWB)"],
        ["ContentType", '"DOX", "NDOX"'],
        ["ShipmentType", '"Domestic", "International"'],
        ["ServiceType", '"Fasttrack", "Regular"'],
        ["ShipmentMode", '"Air", "Surface", "DP"'],
        [
            "CourierCompany",
            "DTDC, Falcon, Indian Post, Delhivery, ABP, Bluewings Cargo, Turrant Logistics, "
            "Skypack Logistics, Trackon, Shree Maruti, Shree Nandan, Shree Tirupati, Tej Couriers, "
            "Ekart, Xpressbees, Speed Post, Bluedart, DNS, vexpress, DPworld, GG, "
            "Tricargo Express Logistics, DHL, FedEx",
        ],
        ["ConsignorFullName / ReceiverFullName", "Alpha Numeric (required)"],
        ["ConsignorPincode / ReceiverPincode", "6 Digit Indian pincode (required for Domestic)"],
        ["ConsignorMobileNo / ReceiverMobileNo", "10 Digit"],
        ["ConsignorEmailId / ReceiverEmailId", "aa@aa.aa"],
        ["RiskCoverType", '"Client", "Company", "No Risk"'],
        ["IsCOD / IsFuelChargeApplied", "Yes, No"],
        ["Rate", "Numeric (Not mandatory for Credit with quotation)"],
    ]
    for r_i, pair in enumerate(instructions_rows, start=1):
        inst.append(pair)
        if r_i == 1:
            inst.cell(row=1, column=1).font = Font(bold=True, size=11, color="FFFFFF")
            inst.cell(row=1, column=2).font = Font(bold=True, size=11, color="FFFFFF")
            inst.cell(row=1, column=1).fill = header_fill
            inst.cell(row=1, column=2).fill = header_fill
        else:
            inst.cell(row=r_i, column=1).font = Font(bold=True)
    inst.column_dimensions["A"].width = 36
    inst.column_dimensions["B"].width = 86


def generate_template_workbook(dest_path: Path) -> None:
    """Create the downloadable blank import template (with official headers + Fields guide)."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()
    _style_workbook(wb, rows=[])
    wb.save(dest_path)


def generate_sample_workbook(dest_path: Path) -> None:
    """Create a synthetic sample import workbook matching the official template format."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()
    _style_workbook(wb, rows=_sample_rows())
    wb.save(dest_path)


def _generate_unique_awb(existing_awbs: set[str], seen_in_file: dict[str, int]) -> str:
    stamp = date.today().strftime("%Y%m%d")
    while True:
        candidate = f"FLC-{stamp}-{uuid.uuid4().hex[:6].upper()}"
        if candidate not in existing_awbs and candidate not in seen_in_file:
            return candidate


def parse_and_preview_workbook(
    file_bytes: bytes,
    conn: sqlite3.Connection,
    *,
    default_branch: str = "Pune",
    max_rows: int = 1000,
) -> dict[str, Any]:
    """
    Parse an uploaded .xlsx workbook in memory, map columns explicitly,
    validate every row, and detect existing or intra-file duplicate AWBs.
    """
    if not file_bytes or not file_bytes.startswith(b"PK"):
        raise ValueError("Invalid Excel file. Please upload a valid .xlsx workbook.")

    try:
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError(f"Could not read .xlsx workbook: {exc}") from exc

    try:
        ws = wb["Shipments"] if "Shipments" in wb.sheetnames else wb.active
        rows_iter = ws.iter_rows(values_only=True)
        try:
            raw_headers = next(rows_iter)
        except StopIteration:
            raise ValueError("The uploaded workbook is empty.")

        col_map: dict[int, str] = {}
        unmapped_headers: list[str] = []
        for idx, h in enumerate(raw_headers):
            h_str = clean_str(h)
            if not h_str:
                continue
            norm = _normalize_header(h_str)
            field = HEADER_TO_FIELD.get(norm)
            if field:
                if field not in col_map.values():
                    col_map[idx] = field
            else:
                unmapped_headers.append(h_str)

        missing_required = sorted(REQUIRED_CANONICAL_HEADERS - set(col_map.values()))
        if missing_required:
            raise ValueError(
                "Workbook is missing required columns from the Falcon template: "
                + ", ".join(missing_required)
                + ". Download the official template and keep row 1 headers intact."
            )

        existing_awbs = {
            row["awb"].upper()
            for row in conn.execute("SELECT awb FROM shipments").fetchall()
        }
        seen_in_file: dict[str, int] = {}

        preview_rows: list[dict[str, Any]] = []
        row_count = 0
        for row_num, raw_row in enumerate(rows_iter, start=2):
            if raw_row is None or all(clean_str(v) == "" for v in raw_row):
                continue
            row_count += 1
            if row_count > max_rows:
                raise ValueError(f"Workbook exceeds maximum limit of {max_rows} data rows per import.")

            raw_payload: dict[str, Any] = {"branch": default_branch, "status": "Booked"}
            for idx, field in col_map.items():
                if idx < len(raw_row):
                    raw_payload[field] = _clean_excel_cell(raw_row[idx], field)

            awb_autogenerated = False
            if not clean_str(raw_payload.get("awb")):
                raw_payload["awb"] = _generate_unique_awb(existing_awbs, seen_in_file)
                awb_autogenerated = True

            if "cod_amount" not in raw_payload and raw_payload.get("rate") not in (None, ""):
                raw_payload["cod_amount"] = raw_payload.get("rate")

            cleaned, field_errors = validate_shipment_payload(raw_payload, is_bulk=True)

            awb_upper = cleaned.get("awb", "").upper()
            if awb_upper:
                if awb_upper in existing_awbs:
                    field_errors["awb"] = f"AWB '{awb_upper}' already exists in the database."
                elif awb_upper in seen_in_file:
                    field_errors["awb"] = f"Duplicate AWB '{awb_upper}' (first seen on row {seen_in_file[awb_upper]})."
                else:
                    seen_in_file[awb_upper] = row_num

            error_list = [f"{k}: {v}" for k, v in field_errors.items()]
            is_valid = len(field_errors) == 0

            preview_rows.append(
                {
                    "row_number": row_num,
                    "awb": cleaned.get("awb") or clean_str(raw_payload.get("awb")),
                    "awb_autogenerated": awb_autogenerated,
                    "booking_date": cleaned.get("booking_date") or clean_str(raw_payload.get("booking_date")),
                    "booking_type": cleaned.get("booking_type") or clean_str(raw_payload.get("booking_type")),
                    "consignor_name": cleaned.get("consignor_name") or clean_str(raw_payload.get("consignor_name")),
                    "receiver_name": cleaned.get("receiver_name") or clean_str(raw_payload.get("receiver_name")),
                    "courier_company": cleaned.get("courier_company") or clean_str(raw_payload.get("courier_company")),
                    "rate": cleaned.get("rate"),
                    "valid": is_valid,
                    "errors": error_list,
                    "field_errors": field_errors,
                    "normalized": cleaned if is_valid else None,
                }
            )

        if not preview_rows:
            raise ValueError("No shipment rows found beneath the header row.")

        valid_count = sum(1 for r in preview_rows if r["valid"])
        invalid_count = len(preview_rows) - valid_count

        return {
            "sheet_name": ws.title,
            "total_rows": len(preview_rows),
            "valid_rows": valid_count,
            "invalid_rows": invalid_count,
            "unmapped_headers": unmapped_headers,
            "rows": preview_rows,
        }
    finally:
        wb.close()
