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
    data["internal_note"] = clean_str(payload.get("internal_note"))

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
