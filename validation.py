"""Shared validation, normalization, and receipt verification helpers."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any

from db import (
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
)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
AWB_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_/]{2,39}$")
VEHICLE_NO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 \-_/]{1,23}$")
INDIAN_PIN_RE = re.compile(r"^\d{6}$")
INTL_PIN_RE = re.compile(r"^[A-Za-z0-9\- ]{3,12}$")

ALLOWED_RECEIPT_EXTENSIONS = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}

BOOKING_TYPE_ALIASES = {
    "cash": "Cash",
    "credit": "Credit without quotation",
    "credit without quotation": "Credit without quotation",
    "credit_without_quotation": "Credit without quotation",
    "fod": "FOD",
    "credit with quotation": "Credit with quotation",
    "credit_with_quotation": "Credit with quotation",
    "quotation": "Credit with quotation",
}

SHIPMENT_TYPE_ALIASES = {
    "domestic": "Domestic",
    "international": "International",
    "intl": "International",
}

SHIPMENT_MODE_ALIASES = {
    "air": "Air",
    "surface": "Surface",
    "road": "Surface",
    "dp": "DP",
    "rail": "Surface",
    "sea": "Surface",
}

CONTENT_TYPE_ALIASES = {
    "dox": "DOX",
    "documents": "DOX",
    "document": "DOX",
    "doc": "DOX",
    "ndox": "NDOX",
    "non-documents": "NDOX",
    "non documents": "NDOX",
    "nondoc": "NDOX",
    "parcel": "NDOX",
    "fragile": "NDOX",
}

SERVICE_TYPE_ALIASES = {
    "fasttrack": "Fasttrack",
    "fast track": "Fasttrack",
    "express": "Fasttrack",
    "priority": "Fasttrack",
    "same day": "Fasttrack",
    "sameday": "Fasttrack",
    "regular": "Regular",
    "standard": "Regular",
}

RISK_COVER_ALIASES = {
    "client": "Client",
    "owner risk": "Client",
    "company": "Company",
    "carrier risk": "Company",
    "no risk": "No Risk",
    "none": "No Risk",
}

STATUS_ALIASES = {
    "booked": "Booked",
    "order booked": "Booked",
    "picked up": "Picked Up",
    "picked-up": "Picked Up",
    "pickup": "Picked Up",
    "dispatched": "Picked Up",
    "in transit": "In Transit",
    "in-transit": "In Transit",
    "out for delivery": "Out for Delivery",
    "delivered": "Delivered",
    "exception": "Exception",
    "rto": "RTO",
}


def clean_str(val: Any) -> str:
    """Convert value to stripped string, handling None gracefully."""
    if val is None:
        return ""
    return str(val).strip()


def parse_bool(val: Any) -> bool:
    """Parse boolean-like form/Excel values (True, 1, yes, y)."""
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    s = clean_str(val).lower()
    return s in {"1", "true", "yes", "y", "on"}


def parse_iso_date(val: Any) -> str | None:
    """Parse YYYY-MM-DD, DD-MM-YYYY, DD/MM/YYYY, or datetime/date into YYYY-MM-DD."""
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    s = clean_str(val)
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def parse_float(val: Any) -> float | None:
    """Parse float or return None if empty; raise ValueError if invalid."""
    if val is None or clean_str(val) == "":
        return None
    if isinstance(val, bool):
        raise ValueError("Invalid numeric value")
    return float(str(val).replace(",", "").strip())


def parse_int(val: Any) -> int | None:
    """Parse integer or return None if empty; raise ValueError if invalid."""
    if val is None or clean_str(val) == "":
        return None
    if isinstance(val, bool):
        raise ValueError("Invalid integer value")
    f = float(str(val).replace(",", "").strip())
    if not f.is_integer():
        raise ValueError("Must be a whole number")
    return int(f)


def validate_phone(phone: str) -> bool:
    """Check that phone contains 7 to 15 digits when provided."""
    digits = re.sub(r"\D", "", phone)
    return 7 <= len(digits) <= 15


def validate_email(email: str) -> bool:
    """Check basic email syntax."""
    return bool(EMAIL_RE.match(email))


def validate_pincode(pin: str, country: str = "India", shipment_type: str = "Domestic") -> bool:
    """Validate 6-digit Indian pincode for domestic/India addresses, flexible for international."""
    is_india = clean_str(country).lower() in {"", "india", "in"} and clean_str(shipment_type).lower() != "international"
    if is_india:
        return bool(INDIAN_PIN_RE.match(pin))
    return bool(INTL_PIN_RE.match(pin))


def canonicalize_choice(raw: Any, aliases: dict[str, str], allowed: tuple[str, ...]) -> str | None:
    """Normalize a choice value against aliases and allowed canonical options."""
    s = clean_str(raw)
    if not s:
        return None
    mapped = aliases.get(s.lower())
    if mapped and mapped in allowed:
        return mapped
    for opt in allowed:
        if opt.lower() == s.lower():
            return opt
    return None


def validate_invoices_list(
    raw_invoices: Any,
    *,
    require_non_empty: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, str], float]:
    """Validate structured invoice items with amounts and multiple E-Way bill numbers."""
    errors: dict[str, str] = {}
    parsed: list[dict[str, Any]] = []
    seen_numbers: set[str] = set()

    items: Any = raw_invoices
    if isinstance(raw_invoices, str):
        try:
            items = json.loads(raw_invoices)
        except ValueError:
            errors["invoices"] = "Invoices payload must be valid JSON."
            return parsed, errors, 0.0

    if not isinstance(items, list):
        errors["invoices"] = "Invoices must be a list."
        return parsed, errors, 0.0

    if require_non_empty and len(items) == 0:
        errors["invoices"] = "At least one invoice is required."
        return parsed, errors, 0.0

    total_amount = 0.0
    for idx, entry in enumerate(items[:100]):
        if not isinstance(entry, dict):
            errors[f"invoice_{idx}_number"] = f"Invoice #{idx + 1} format is invalid."
            continue

        inv_no = clean_str(entry.get("invoice_number") if "invoice_number" in entry else entry.get("invoice_no"))[:64]
        if not inv_no:
            errors[f"invoice_{idx}_number"] = f"Invoice #{idx + 1} number cannot be empty."
        else:
            norm_no = inv_no.lower()
            if norm_no in seen_numbers:
                errors[f"invoice_{idx}_number"] = f"Duplicate invoice number '{inv_no}' in this shipment."
            seen_numbers.add(norm_no)

        raw_amt = entry.get("invoice_amount") if "invoice_amount" in entry else entry.get("amount")
        inv_amt: float | None = None
        if raw_amt is None or clean_str(raw_amt) == "":
            errors[f"invoice_{idx}_amount"] = f"Enter Invoice #{idx + 1} amount (0 or higher)."
        else:
            try:
                inv_amt = parse_float(raw_amt)
                if inv_amt is None or inv_amt < 0 or inv_amt > 1000000000:
                    errors[f"invoice_{idx}_amount"] = f"Invoice #{idx + 1} amount cannot be negative."
                else:
                    inv_amt = round(inv_amt, 2)
            except ValueError:
                errors[f"invoice_{idx}_amount"] = f"Invoice #{idx + 1} amount must be a valid number."

        raw_ewbs = entry.get("eway_bills") if "eway_bills" in entry else entry.get("eway_bill_no")
        ewb_list: list[str] = []
        if isinstance(raw_ewbs, list):
            ewb_candidates = [clean_str(x) for x in raw_ewbs]
        elif isinstance(raw_ewbs, str):
            ewb_candidates = [clean_str(x) for x in re.split(r"[,;\n]+", raw_ewbs)]
        else:
            ewb_candidates = []

        seen_ewb: set[str] = set()
        for ewb_idx, candidate in enumerate(ewb_candidates[:25]):
            if not candidate:
                continue
            if len(candidate) > 64 or not re.match(r"^[A-Za-z0-9\-_/ ]{2,64}$", candidate):
                errors[f"invoice_{idx}_eway_{ewb_idx}"] = (
                    f"Invoice #{idx + 1} E-Way Bill '{candidate}' must be 2–64 alphanumeric characters."
                )
            else:
                upper_ewb = candidate.upper()
                if upper_ewb not in seen_ewb:
                    seen_ewb.add(upper_ewb)
                    ewb_list.append(upper_ewb)

        amt_clean = round(inv_amt, 2) if inv_amt is not None and inv_amt >= 0 else 0.0
        total_amount += amt_clean
        parsed.append(
            {
                "position": idx + 1,
                "invoice_number": inv_no,
                "invoice_amount": amt_clean,
                "eway_bills": ewb_list,
            }
        )

    if errors and "invoices" not in errors:
        errors["invoices"] = "Please fix the highlighted invoice fields."
    return parsed, errors, round(total_amount, 2)


def validate_parcels_list(raw_parcels: Any) -> tuple[list[dict[str, Any]], dict[str, str], int, float]:
    """
    Validate dynamic parcel dimension entries.
    Note: Weight entered per parcel entry represents the weight of ONE BOX.
    Total shipment weight = sum(weight_per_box * box_count).
    """
    errors: dict[str, str] = {}
    parsed: list[dict[str, Any]] = []

    items: Any = raw_parcels
    if isinstance(raw_parcels, str):
        try:
            items = json.loads(raw_parcels)
        except ValueError:
            errors["parcels"] = "Parcel dimensions payload must be valid JSON."
            return parsed, errors, 0, 0.0

    if not isinstance(items, list) or len(items) == 0:
        errors["parcels"] = "At least one parcel dimension entry is required."
        return parsed, errors, 0, 0.0

    total_boxes = 0
    total_weight = 0.0

    for idx, entry in enumerate(items[:100]):
        if not isinstance(entry, dict):
            errors[f"parcel_{idx}_length"] = f"Parcel #{idx + 1} format is invalid."
            continue

        dims: dict[str, float] = {}
        for dim_key, label in (("length", "Length"), ("width", "Width"), ("height", "Height")):
            try:
                val = parse_float(entry.get(dim_key))
                if val is None or val <= 0 or val > 10000:
                    errors[f"parcel_{idx}_{dim_key}"] = f"Parcel #{idx + 1} {label} must be greater than 0."
                    dims[dim_key] = 0.0
                else:
                    dims[dim_key] = round(val, 2)
            except ValueError:
                errors[f"parcel_{idx}_{dim_key}"] = f"Parcel #{idx + 1} {label} must be a valid number."
                dims[dim_key] = 0.0

        raw_wt = entry.get("weight_per_box") if "weight_per_box" in entry else entry.get("weight")
        wt_per_box = 0.0
        try:
            w_val = parse_float(raw_wt)
            if w_val is None or w_val <= 0 or w_val > 50000:
                errors[f"parcel_{idx}_weight"] = f"Parcel #{idx + 1} weight per box must be greater than 0."
            else:
                wt_per_box = round(w_val, 3)
        except ValueError:
            errors[f"parcel_{idx}_weight"] = f"Parcel #{idx + 1} weight per box must be a valid number."

        raw_boxes = entry.get("box_count") if "box_count" in entry else entry.get("boxes")
        box_count = 0
        try:
            b_val = parse_int(raw_boxes)
            if b_val is None or b_val < 1 or b_val > 100000:
                errors[f"parcel_{idx}_boxes"] = f"Parcel #{idx + 1} boxes must be a positive whole number."
            else:
                box_count = b_val
        except ValueError:
            errors[f"parcel_{idx}_boxes"] = f"Parcel #{idx + 1} boxes must be a whole number."

        row_total_wt = round(wt_per_box * box_count, 3) if (wt_per_box > 0 and box_count >= 1) else 0.0
        total_boxes += box_count
        total_weight += row_total_wt
        parsed.append(
            {
                "position": idx + 1,
                "length": dims["length"],
                "width": dims["width"],
                "height": dims["height"],
                "weight_per_box": wt_per_box,
                "box_count": box_count,
                "total_weight": row_total_wt,
            }
        )

    if errors and "parcels" not in errors:
        errors["parcels"] = "Please fix the highlighted parcel dimension fields."
    return parsed, errors, total_boxes, round(total_weight, 3)


def validate_shipment_payload(
    payload: dict[str, Any],
    *,
    is_bulk: bool = False,
    require_booking_date: bool = True,
) -> tuple[dict[str, Any], dict[str, str]]:
    """
    Validate and normalize a shipment booking payload.
    Returns (cleaned_data, field_errors).
    """
    errors: dict[str, str] = {}
    data: dict[str, Any] = {}

    # AWB
    awb = clean_str(payload.get("awb")).upper()
    if not awb:
        errors["awb"] = "AWB number is required."
    elif not AWB_RE.match(awb):
        errors["awb"] = "AWB must be 3–40 characters (letters, numbers, -, _, /)."
    data["awb"] = awb

    # Booking Date
    raw_bdate = payload.get("booking_date")
    if clean_str(raw_bdate) == "" and not require_booking_date:
        data["booking_date"] = date.today().isoformat()
    else:
        bdate = parse_iso_date(raw_bdate)
        if not bdate:
            errors["booking_date"] = "Valid booking date (YYYY-MM-DD) is required."
        data["booking_date"] = bdate or ""

    # Delivery Date (optional)
    raw_ddate = payload.get("delivery_date")
    if clean_str(raw_ddate):
        ddate = parse_iso_date(raw_ddate)
        if not ddate:
            errors["delivery_date"] = "Delivery date must be a valid date (YYYY-MM-DD)."
        data["delivery_date"] = ddate or ""
    else:
        data["delivery_date"] = ""

    # Choice fields
    booking_type = canonicalize_choice(
        payload.get("booking_type") or ("Cash" if not is_bulk else ""),
        BOOKING_TYPE_ALIASES,
        VALID_BOOKING_TYPES,
    )
    if not booking_type:
        errors["booking_type"] = f"Booking type must be one of: {', '.join(VALID_BOOKING_TYPES)}."
    data["booking_type"] = booking_type or ""

    shipment_type = canonicalize_choice(
        payload.get("shipment_type") or "Domestic",
        SHIPMENT_TYPE_ALIASES,
        VALID_SHIPMENT_TYPES,
    )
    if not shipment_type:
        errors["shipment_type"] = f"Shipment type must be one of: {', '.join(VALID_SHIPMENT_TYPES)}."
    data["shipment_type"] = shipment_type or "Domestic"

    shipment_mode = canonicalize_choice(
        payload.get("shipment_mode") or "Air",
        SHIPMENT_MODE_ALIASES,
        VALID_SHIPMENT_MODES,
    )
    if not shipment_mode:
        errors["shipment_mode"] = f"Mode must be one of: {', '.join(VALID_SHIPMENT_MODES)}."
    data["shipment_mode"] = shipment_mode or "Air"

    content_type = canonicalize_choice(
        payload.get("content_type") or "NDOX",
        CONTENT_TYPE_ALIASES,
        VALID_CONTENT_TYPES,
    )
    if not content_type:
        errors["content_type"] = f"Content type must be one of: {', '.join(VALID_CONTENT_TYPES)}."
    data["content_type"] = content_type or "NDOX"

    service_type = canonicalize_choice(
        payload.get("service_type") or "Fasttrack",
        SERVICE_TYPE_ALIASES,
        VALID_SERVICE_TYPES,
    )
    if not service_type:
        errors["service_type"] = f"Service type must be one of: {', '.join(VALID_SERVICE_TYPES)}."
    data["service_type"] = service_type or "Fasttrack"

    status = canonicalize_choice(
        payload.get("status") or "Booked",
        STATUS_ALIASES,
        VALID_STATUSES,
    )
    if not status:
        errors["status"] = f"Status must be one of: {', '.join(VALID_STATUSES)}."
    data["status"] = status or "Booked"

    courier_raw = clean_str(payload.get("courier_company"))
    if not courier_raw:
        errors["courier_company"] = "Courier partner is required."
        data["courier_company"] = ""
    else:
        matched_courier = next((c for c in COURIER_PARTNERS if c.lower() == courier_raw.lower()), None)
        data["courier_company"] = matched_courier or courier_raw

    data["branch"] = clean_str(payload.get("branch")) or "Pune"

    vehicle_number = clean_str(payload.get("vehicle_number")).upper()
    if vehicle_number and not VEHICLE_NO_RE.match(vehicle_number):
        errors["vehicle_number"] = "Vehicle number must be 2–24 letters, digits, spaces, or hyphens."
    data["vehicle_number"] = vehicle_number

    raw_vehicle_type = clean_str(payload.get("vehicle_type"))
    if raw_vehicle_type:
        matched_vtype = next((v for v in VALID_VEHICLE_TYPES if v.lower() == raw_vehicle_type.lower()), None)
        if not matched_vtype:
            errors["vehicle_type"] = f"Vehicle type must be one of: {', '.join(VALID_VEHICLE_TYPES)}."
        data["vehicle_type"] = matched_vtype or raw_vehicle_type
    else:
        data["vehicle_type"] = ""

    # Sender (Consignor)
    data["consignor_name"] = clean_str(payload.get("consignor_name"))
    if not data["consignor_name"]:
        errors["consignor_name"] = "Sender name is required."
    data["consignor_phone"] = clean_str(payload.get("consignor_phone"))
    if data["consignor_phone"] and not validate_phone(data["consignor_phone"]):
        errors["consignor_phone"] = "Enter a valid sender phone number (7–15 digits)."
    data["consignor_email"] = clean_str(payload.get("consignor_email"))
    if data["consignor_email"] and not validate_email(data["consignor_email"]):
        errors["consignor_email"] = "Enter a valid sender email address."
    data["consignor_address"] = clean_str(payload.get("consignor_address"))
    data["consignor_city"] = clean_str(payload.get("consignor_city"))
    data["consignor_state"] = clean_str(payload.get("consignor_state"))
    data["consignor_country"] = clean_str(payload.get("consignor_country")) or "India"
    data["consignor_pincode"] = clean_str(payload.get("consignor_pincode"))
    if data["consignor_pincode"]:
        if not validate_pincode(data["consignor_pincode"], data["consignor_country"], data["shipment_type"]):
            errors["consignor_pincode"] = "Sender pincode must be a valid 6-digit Indian pincode."
    elif is_bulk and data["shipment_type"] == "Domestic":
        errors["consignor_pincode"] = "Sender 6-digit pincode is required for domestic imports."
    if not data["consignor_city"] and not data["consignor_pincode"]:
        errors["consignor_city"] = "Sender city or pincode is required."

    # Recipient (Receiver)
    data["receiver_name"] = clean_str(payload.get("receiver_name"))
    if not data["receiver_name"]:
        errors["receiver_name"] = "Recipient name is required."
    data["receiver_phone"] = clean_str(payload.get("receiver_phone"))
    if data["receiver_phone"] and not validate_phone(data["receiver_phone"]):
        errors["receiver_phone"] = "Enter a valid recipient phone number (7–15 digits)."
    data["receiver_email"] = clean_str(payload.get("receiver_email"))
    if data["receiver_email"] and not validate_email(data["receiver_email"]):
        errors["receiver_email"] = "Enter a valid recipient email address."
    data["receiver_address"] = clean_str(payload.get("receiver_address"))
    data["receiver_city"] = clean_str(payload.get("receiver_city"))
    data["receiver_state"] = clean_str(payload.get("receiver_state"))
    data["receiver_country"] = clean_str(payload.get("receiver_country")) or "India"
    data["receiver_pincode"] = clean_str(payload.get("receiver_pincode"))
    if data["receiver_pincode"]:
        if not validate_pincode(data["receiver_pincode"], data["receiver_country"], data["shipment_type"]):
            errors["receiver_pincode"] = "Recipient pincode must be a valid 6-digit Indian pincode."
    elif is_bulk and data["shipment_type"] == "Domestic":
        errors["receiver_pincode"] = "Recipient 6-digit pincode is required for domestic imports."
    if not data["receiver_city"] and not data["receiver_pincode"]:
        errors["receiver_city"] = "Recipient city or pincode is required."

    # Package & Dimensions
    data["product_name"] = clean_str(payload.get("product_name"))
    raw_risk = payload.get("risk_cover_type")
    if clean_str(raw_risk):
        risk = canonicalize_choice(raw_risk, RISK_COVER_ALIASES, VALID_RISK_COVER_TYPES)
        if not risk:
            errors["risk_cover_type"] = f"Risk cover must be one of: {', '.join(VALID_RISK_COVER_TYPES)}."
        data["risk_cover_type"] = risk or "Company"
    else:
        data["risk_cover_type"] = "Company"
    data["invoice_no"] = clean_str(payload.get("invoice_no"))
    data["eway_bill_no"] = clean_str(payload.get("eway_bill_no"))
    data["tracking_number"] = clean_str(payload.get("tracking_number")).upper()[:64]
    data["customer_reference"] = clean_str(payload.get("customer_reference"))[:80]
    data["internal_note"] = clean_str(payload.get("internal_note"))

    raw_parcels = payload.get("parcels")
    has_structured_parcels = "parcels" in payload and raw_parcels not in (None, "")
    if has_structured_parcels:
        parsed_parcels, parcel_errors, calc_boxes, calc_weight = validate_parcels_list(raw_parcels)
        errors.update(parcel_errors)
        data["parcels"] = parsed_parcels
        data["pieces"] = calc_boxes if calc_boxes >= 1 else 1
        data["actual_weight"] = calc_weight
        if parsed_parcels:
            data["length"] = parsed_parcels[0]["length"]
            data["width"] = parsed_parcels[0]["width"]
            data["height"] = parsed_parcels[0]["height"]
            data["box_dimensions"] = json.dumps(
                [
                    {
                        "length": p["length"],
                        "width": p["width"],
                        "height": p["height"],
                        "weight_per_box": p["weight_per_box"],
                        "box_count": p["box_count"],
                    }
                    for p in parsed_parcels
                ]
            )
        else:
            data["length"] = None
            data["width"] = None
            data["height"] = None
            data["box_dimensions"] = "[]"
    else:
        data["parcels"] = None
        try:
            pieces = parse_int(payload.get("pieces"))
            if pieces is None:
                pieces = 1
            if pieces < 1 or pieces > 100000:
                errors["pieces"] = "Pieces must be between 1 and 100,000."
            data["pieces"] = pieces
        except ValueError:
            errors["pieces"] = "Pieces must be a whole number."
            data["pieces"] = 1

        try:
            weight = parse_float(payload.get("actual_weight"))
            if weight is None:
                errors["actual_weight"] = "Actual weight (kg) is required."
                data["actual_weight"] = 0.0
            elif weight <= 0 or weight > 50000:
                errors["actual_weight"] = "Actual weight must be greater than 0 and up to 50,000 kg."
                data["actual_weight"] = weight
            else:
                data["actual_weight"] = round(weight, 3)
        except ValueError:
            errors["actual_weight"] = "Actual weight must be a valid number."
            data["actual_weight"] = 0.0

        for dim_key, label in (("length", "Length"), ("width", "Width"), ("height", "Height")):
            try:
                v = parse_float(payload.get(dim_key))
                if v is not None and (v < 0 or v > 10000):
                    errors[dim_key] = f"{label} must be between 0 and 10,000 cm."
                data[dim_key] = round(v, 2) if v is not None else None
            except ValueError:
                errors[dim_key] = f"{label} must be a valid number."
                data[dim_key] = None

        raw_boxes = payload.get("box_dimensions")
        parsed_boxes: list[dict[str, float | None]] = []
        if raw_boxes not in (None, "", []):
            box_list: Any = raw_boxes
            if isinstance(raw_boxes, str):
                try:
                    box_list = json.loads(raw_boxes)
                except ValueError:
                    errors["box_dimensions"] = "Box dimensions must be valid JSON."
                    box_list = []
            if isinstance(box_list, list):
                for idx, entry in enumerate(box_list[:200], start=1):
                    if not isinstance(entry, dict):
                        continue
                    try:
                        bl = parse_float(entry.get("length"))
                        bw = parse_float(entry.get("width"))
                        bh = parse_float(entry.get("height"))
                    except ValueError:
                        errors["box_dimensions"] = f"Box {idx} dimensions must be valid numbers."
                        break
                    for val in (bl, bw, bh):
                        if val is not None and (val < 0 or val > 10000):
                            errors["box_dimensions"] = f"Box {idx} dimensions must be between 0 and 10,000 cm."
                            break
                    if any(v is not None for v in (bl, bw, bh)):
                        parsed_boxes.append(
                            {
                                "length": round(bl, 2) if bl is not None else None,
                                "width": round(bw, 2) if bw is not None else None,
                                "height": round(bh, 2) if bh is not None else None,
                            }
                        )
            if parsed_boxes:
                if data["length"] is None and parsed_boxes[0]["length"] is not None:
                    data["length"] = parsed_boxes[0]["length"]
                if data["width"] is None and parsed_boxes[0]["width"] is not None:
                    data["width"] = parsed_boxes[0]["width"]
                if data["height"] is None and parsed_boxes[0]["height"] is not None:
                    data["height"] = parsed_boxes[0]["height"]
        elif any(data[k] is not None for k in ("length", "width", "height")):
            parsed_boxes.append({"length": data["length"], "width": data["width"], "height": data["height"]})

        data["box_dimensions"] = json.dumps(parsed_boxes)

    raw_invoices = payload.get("invoices")
    has_structured_invoices = "invoices" in payload and raw_invoices not in (None, "")
    if has_structured_invoices:
        parsed_invoices, inv_errors, total_inv_val = validate_invoices_list(raw_invoices, require_non_empty=True)
        errors.update(inv_errors)
        data["invoices"] = parsed_invoices
        data["invoice_val"] = total_inv_val
        data["invoice_no"] = ", ".join(inv["invoice_number"] for inv in parsed_invoices)
        all_ewbs = [ewb for inv in parsed_invoices for ewb in inv["eway_bills"]]
        data["eway_bill_no"] = ", ".join(all_ewbs)
    else:
        data["invoices"] = None
        try:
            inv_val = parse_float(payload.get("invoice_val"))
            if inv_val is not None and inv_val < 0:
                errors["invoice_val"] = "Invoice value cannot be negative."
            data["invoice_val"] = round(inv_val, 2) if inv_val is not None else None
        except ValueError:
            errors["invoice_val"] = "Invoice value must be a valid number."
            data["invoice_val"] = None

    try:
        other_charges = parse_float(payload.get("other_charges"))
        if other_charges is None:
            other_charges = 0.0
        elif other_charges < 0:
            errors["other_charges"] = "Other charges cannot be negative."
        data["other_charges"] = round(other_charges, 2)
    except ValueError:
        errors["other_charges"] = "Other charges must be a valid number."
        data["other_charges"] = 0.0

    data["is_fuel_charge_applied"] = 1 if parse_bool(payload.get("is_fuel_charge_applied")) else 0

    # Rate: allowed blank ONLY for 'Credit with quotation'
    try:
        rate = parse_float(payload.get("rate"))
        if rate is None:
            if data["booking_type"] == "Credit with quotation":
                data["rate"] = None
            else:
                errors["rate"] = "Shipment charge is required unless Booking Type is 'Credit with quotation'."
                data["rate"] = None
        elif rate < 0 or rate > 10000000:
            errors["rate"] = "Shipment charge must be between 0 and 10,000,000."
            data["rate"] = rate
        else:
            data["rate"] = round(rate, 2)
    except ValueError:
        errors["rate"] = "Shipment charge must be a valid number."
        data["rate"] = None

    # COD
    is_cod = parse_bool(payload.get("is_cod"))
    data["is_cod"] = 1 if is_cod else 0
    try:
        cod_amount = parse_float(payload.get("cod_amount"))
        if is_cod:
            if cod_amount is None or cod_amount <= 0:
                errors["cod_amount"] = "COD amount must be greater than 0 when COD is selected."
                data["cod_amount"] = 0.0
            else:
                data["cod_amount"] = round(cod_amount, 2)
        else:
            data["cod_amount"] = 0.0
    except ValueError:
        errors["cod_amount"] = "COD amount must be a valid number."
        data["cod_amount"] = 0.0

    return data, errors


def detect_receipt_mime(ext: str, header_bytes: bytes) -> str | None:
    """Verify file magic bytes match allowed receipt formats (PNG, JPEG, WEBP, PDF)."""
    ext = ext.lower()
    if ext not in ALLOWED_RECEIPT_EXTENSIONS:
        return None
    if ext == ".png" and header_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if ext in {".jpg", ".jpeg"} and header_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if ext == ".webp" and len(header_bytes) >= 12 and header_bytes[:4] == b"RIFF" and header_bytes[8:12] == b"WEBP":
        return "image/webp"
    if ext == ".pdf" and header_bytes.lstrip().startswith(b"%PDF-"):
        return "application/pdf"
    return None


def validate_user_payload(payload: dict[str, Any], *, is_create: bool = True) -> tuple[dict[str, Any], dict[str, str]]:
    """Validate team member payload."""
    errors: dict[str, str] = {}
    data: dict[str, Any] = {}

    data["name"] = clean_str(payload.get("name"))
    if not data["name"]:
        errors["name"] = "Full name is required."

    data["email"] = clean_str(payload.get("email")).lower()
    if not data["email"]:
        errors["email"] = "Email address is required."
    elif not validate_email(data["email"]):
        errors["email"] = "Enter a valid email address."

    data["phone"] = clean_str(payload.get("phone"))
    if data["phone"] and not validate_phone(data["phone"]):
        errors["phone"] = "Enter a valid phone number (7–15 digits)."

    data["branch"] = clean_str(payload.get("branch")) or "Pune"

    vehicle_number = clean_str(payload.get("vehicle_number")).upper()
    if vehicle_number and not VEHICLE_NO_RE.match(vehicle_number):
        errors["vehicle_number"] = "Vehicle number must be 2–24 letters, digits, spaces, or hyphens."
    data["vehicle_number"] = vehicle_number

    raw_vehicle_type = clean_str(payload.get("vehicle_type"))
    if raw_vehicle_type:
        matched_vtype = next((v for v in VALID_VEHICLE_TYPES if v.lower() == raw_vehicle_type.lower()), None)
        if not matched_vtype:
            errors["vehicle_type"] = f"Vehicle type must be one of: {', '.join(VALID_VEHICLE_TYPES)}."
        data["vehicle_type"] = matched_vtype or raw_vehicle_type
    else:
        data["vehicle_type"] = ""

    role = clean_str(payload.get("role")).lower()
    if role not in VALID_ROLES:
        errors["role"] = f"Role must be one of: {', '.join(VALID_ROLES)}."
    data["role"] = role if role in VALID_ROLES else "operator"

    data["is_active"] = 1 if parse_bool(payload.get("is_active", True)) else 0

    password = payload.get("password")
    if password is not None:
        password = str(password)
    if is_create:
        if not password or len(password) < 8:
            errors["password"] = "Initial password must be at least 8 characters."
        data["password"] = password or ""
    else:
        if password:
            if len(password) < 8:
                errors["password"] = "New password must be at least 8 characters."
            data["password"] = password
        else:
            data["password"] = ""

    return data, errors


def validate_settings_payload(payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Validate workspace settings payload."""
    errors: dict[str, str] = {}
    data: dict[str, Any] = {}

    data["workspace_name"] = clean_str(payload.get("workspace_name"))
    if not data["workspace_name"]:
        errors["workspace_name"] = "Workspace name is required."

    data["support_email"] = clean_str(payload.get("support_email"))
    if not data["support_email"] or not validate_email(data["support_email"]):
        errors["support_email"] = "Enter a valid support email address."

    data["support_phone"] = clean_str(payload.get("support_phone"))
    if not data["support_phone"] or not validate_phone(data["support_phone"]):
        errors["support_phone"] = "Enter a valid support phone number."

    data["support_address"] = clean_str(payload.get("support_address"))
    if not data["support_address"]:
        errors["support_address"] = "Support address is required."

    data["default_branch"] = clean_str(payload.get("default_branch")) or "Pune"

    mode = canonicalize_choice(payload.get("default_mode"), SHIPMENT_MODE_ALIASES, VALID_SHIPMENT_MODES)
    if not mode:
        errors["default_mode"] = "Select a valid default shipment mode."
    data["default_mode"] = mode or "Air"

    service = canonicalize_choice(payload.get("default_service"), SERVICE_TYPE_ALIASES, VALID_SERVICE_TYPES)
    if not service:
        errors["default_service"] = "Select a valid default service type."
    data["default_service"] = service or "Fasttrack"

    try:
        copies = parse_int(payload.get("awb_print_copies"))
        if copies is None or copies < 1 or copies > 10:
            errors["awb_print_copies"] = "AWB print copies must be between 1 and 10."
        data["awb_print_copies"] = copies if copies is not None else 2
    except ValueError:
        errors["awb_print_copies"] = "AWB print copies must be a whole number."
        data["awb_print_copies"] = 2

    raw_opacity = payload.get("hero_bg_opacity", 24)
    if raw_opacity == "" or raw_opacity is None:
        raw_opacity = 24
    try:
        opacity = parse_int(raw_opacity)
        if opacity is None or opacity < 0 or opacity > 100:
            errors["hero_bg_opacity"] = "Hero background opacity must be between 0% and 100%."
        data["hero_bg_opacity"] = opacity if opacity is not None else 24
    except ValueError:
        errors["hero_bg_opacity"] = "Hero background opacity must be a whole number between 0 and 100."
        data["hero_bg_opacity"] = 24

    return data, errors


def validate_pickup_address_payload(payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Validate pickup address payload."""
    errors: dict[str, str] = {}
    data: dict[str, Any] = {}

    for field, msg in (
        ("alias", "Address alias is required."),
        ("address", "Street address is required."),
        ("city", "City is required."),
        ("state", "State is required."),
    ):
        val = clean_str(payload.get(field))
        if not val:
            errors[field] = msg
        data[field] = val

    data["country"] = clean_str(payload.get("country")) or "India"
    data["pincode"] = clean_str(payload.get("pincode"))
    if not data["pincode"]:
        errors["pincode"] = "Pincode / postal code is required."
    elif not validate_pincode(data["pincode"], data["country"], "Domestic" if data["country"].lower() == "india" else "International"):
        errors["pincode"] = "Enter a valid 6-digit Indian pincode."

    data["is_default"] = 1 if parse_bool(payload.get("is_default")) else 0
    return data, errors
