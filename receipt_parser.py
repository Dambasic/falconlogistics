"""Courier receipt / Lorry Receipt / Invoice OCR text parser for auto-filling shipments."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from db import COURIER_PARTNERS, VALID_VEHICLE_TYPES
from validation import clean_str

INDIAN_STATES = (
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chhattisgarh",
    "Delhi",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jammu and Kashmir",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "TamilNadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
    "Chandigarh",
    "Puducherry",
)

_PIN_RE = re.compile(r"\b([1-9]\d{5})\b")
_PHONE_RE = re.compile(r"(?:\+?91[\-\s]?)?\b([6-9]\d{9})\b")
_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_VEH_NO_RE = re.compile(r"\b([A-Z]{2})[\s\-]?([0-9O]{1,2})[\s\-]?([A-Z]{0,3})[\s\-]?([0-9O]{3,4})\b")
_DIM_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*[xX×*]\s*(\d+(?:\.\d+)?)\s*[xX×*]\s*(\d+(?:\.\d+)?)\s*(?:cm|CM)?"
)


def _normalize_date_str(raw: str) -> str | None:
    s = clean_str(raw).replace("/", "-")
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d-%m-%y", "%m-%d-%Y"):
        try:
            dt = datetime.strptime(s, fmt)
            if 2000 <= dt.year <= 2100:
                return dt.date().isoformat()
        except ValueError:
            continue
    for fmt in ("%b %d, %Y", "%d %b %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(clean_str(raw), fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _clean_vehicle_ocr(m: re.Match[str]) -> str:
    st, dist, series, num = m.groups()
    dist_clean = dist.replace("O", "0")
    num_clean = num.replace("O", "0")
    series_clean = re.sub(r"[^A-Z]", "", series.upper())
    candidate = f"{st}{dist_clean}{series_clean}{num_clean}"
    if 8 <= len(candidate) <= 11 and any(ch.isdigit() for ch in num_clean):
        return candidate
    return ""


def _extract_state(block: str) -> str:
    compact = re.sub(r"[^a-z]", "", block.lower())
    for st in INDIAN_STATES:
        if re.sub(r"[^a-z]", "", st.lower()) in compact:
            if st.lower() == "tamilnadu":
                return "Tamil Nadu"
            return st
    return ""


def _clean_party_chunk(chunk: str, known_city: str = "") -> dict[str, str]:
    """Extract name, phone, pincode, state, city, and street address from a Consignor/Consignee text block."""
    raw_lines = [clean_str(ln).strip("|-\\/") for ln in chunk.splitlines() if clean_str(ln).strip("|-\\/ ")]
    if not raw_lines:
        return {"name": "", "phone": "", "pincode": "", "state": "", "city": known_city, "address": ""}

    # Remove label prefix from first line (handle heading-only "CONSIGNOR" on its own line too)
    first = re.sub(
        r"^(?:CONSIGNOR|CONSIGNEE|SENDER|SHIPPER|RECEIVER|RECIPIENT|BILL\s*TO|SHIP\s*TO)"
        r"(?:\s+NAME)?(?:\s*(?:&|AND)\s*ADDRESS)?\s*[:\-]*\s*",
        "",
        raw_lines[0],
        flags=re.IGNORECASE,
    ).strip()

    rest_lines = raw_lines[1:]
    if not first and rest_lines:
        first = rest_lines[0]
        rest_lines = rest_lines[1:]

    joined_all = " ".join([first, *rest_lines]).strip()
    joined_rest = " ".join(rest_lines).strip() if rest_lines else first

    # Extract phone and pincode
    phone_m = _PHONE_RE.search(joined_all)
    phone = phone_m.group(1) if phone_m else ""

    pins = _PIN_RE.findall(joined_all)
    pincode = pins[-1] if pins else ""
    state = _extract_state(joined_all)

    # Extract city: look before state or pincode, else known FROM/TO city
    city = clean_str(known_city)
    if not city:
        if state:
            state_pat = r"\s*".join(re.escape(ch) for ch in state.replace(" ", ""))
            m_city = re.search(rf"([A-Za-z][A-Za-z ]{{2,22}})\s*,?\s*{state_pat}", joined_all, re.IGNORECASE)
            if m_city:
                cand = clean_str(m_city.group(1)).split(",")[-1].strip()
                if cand and len(cand) >= 3 and not any(w in cand.lower() for w in ("road", "cross", "street", "plot", "nagar")):
                    city = cand.title()
        if not city and pincode:
            m_pre_pin = re.search(rf"([A-Za-z][A-Za-z ]{{2,20}})\s*,?\s*{pincode}", joined_all)
            if m_pre_pin:
                cand = clean_str(m_pre_pin.group(1)).split(",")[-1].strip()
                if cand and len(cand) >= 3 and cand.lower() not in ("pin", "india", "maharashtra", "tamilnadu"):
                    city = cand.title()

    # Clean street address without trailing Mob: / Phone: noise
    addr_clean = re.sub(
        r"\b(?:Mob|Mobile|Phone|Ph|Tel)\.?\s*[:\-]?\s*(?:\+?\d[\d\-\s]{6,15})?",
        "",
        joined_rest,
        flags=re.IGNORECASE,
    )
    addr_clean = re.sub(r"\s*[,·]+\s*$", "", addr_clean).strip()

    return {
        "name": first[:100],
        "phone": phone,
        "pincode": pincode,
        "state": state,
        "city": city,
        "address": addr_clean[:240],
    }


def _find_section_slice(lines: list[str], start_patterns: tuple[str, ...], stop_patterns: tuple[str, ...]) -> str:
    start_idx: int | None = None
    for idx, ln in enumerate(lines):
        if any(re.search(pat, ln, re.IGNORECASE) for pat in start_patterns):
            start_idx = idx
            break
    if start_idx is None:
        return ""
    collected = [lines[start_idx]]
    for ln in lines[start_idx + 1 : start_idx + 6]:
        if any(re.search(pat, ln, re.IGNORECASE) for pat in stop_patterns):
            break
        collected.append(ln)
    return "\n".join(collected)


def parse_receipt_text(
    raw_text: str,
    *,
    barcode_value: str = "",
    default_branch: str = "Pune",
) -> dict[str, Any]:
    """
    Extract structured shipment, invoice, E-Way bill, and parcel fields from receipt OCR text.
    """
    text = str(raw_text or "")
    lines = [clean_str(ln) for ln in text.splitlines() if clean_str(ln)]
    extracted: dict[str, Any] = {}

    # 1. AWB / LR & Tracking Number
    clean_bc = clean_str(barcode_value).upper()
    if clean_bc:
        if "awb=" in clean_bc.lower() or clean_bc.startswith("HTTP"):
            m_url = re.search(r"[?&]AWB=([^&#\s]+)", clean_bc, re.IGNORECASE)
            if m_url:
                clean_bc = m_url.group(1).upper()
        extracted["awb"] = clean_bc[:40]
        extracted["tracking_number"] = clean_bc[:40]

    m_lr = re.search(
        r"(?:LR\s*(?:NO|NUMBER)|AWB\s*(?:NO|NUMBER)?|DOCKET\s*(?:NO|NUMBER)|CN\s*NO)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-_/]{3,32})",
        text,
        re.IGNORECASE,
    )
    if m_lr and not extracted.get("awb"):
        cand = m_lr.group(1).upper().strip(".-")
        if any(ch.isdigit() for ch in cand):
            extracted["awb"] = cand

    m_trk = re.search(
        r"TRACKING\s*(?:NO|NUMBER)?\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-_/]{3,32})",
        text,
        re.IGNORECASE,
    )
    if m_trk:
        cand = m_trk.group(1).upper().strip(".-")
        if any(ch.isdigit() for ch in cand):
            extracted["tracking_number"] = cand
            if not extracted.get("awb"):
                extracted["awb"] = cand

    # 2. Booking Date
    m_date = re.search(
        r"(?:BOOKING\s*DATE|LR\s*DATE|INVOICE\s*DATE|DATE)\s*[:\-]?\s*(\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{4}[-/]\d{1,2}[-/]\d{1,2}|[A-Za-z]{3,9}\s+\d{1,2},\s*\d{4})",
        text,
        re.IGNORECASE,
    )
    if m_date:
        iso = _normalize_date_str(m_date.group(1))
        if iso:
            extracted["booking_date"] = iso
    else:
        for d_m in re.finditer(r"\b(\d{2}[-/]\d{2}[-/]\d{4}|\d{4}[-/]\d{2}[-/]\d{2})\b", text):
            iso = _normalize_date_str(d_m.group(1))
            if iso:
                extracted["booking_date"] = iso
                break

    # 3. Vehicle / Truck No & Vehicle Type
    m_truck_line = re.search(r"(?:TRUCK|VEHICLE)\s*(?:NO|NUMBER)?\s*[:\-]?\s*([A-Z0-9 \-]{6,16})", text, re.IGNORECASE)
    if m_truck_line:
        vm = _VEH_NO_RE.search(m_truck_line.group(1).upper())
        if vm:
            veh = _clean_vehicle_ocr(vm)
            if veh:
                extracted["vehicle_number"] = veh
    if "vehicle_number" not in extracted:
        for vm in _VEH_NO_RE.finditer(text.upper()):
            veh = _clean_vehicle_ocr(vm)
            if veh and not veh.startswith(("IN", "NO", "TO")):
                extracted["vehicle_number"] = veh
                break

    for vt in VALID_VEHICLE_TYPES:
        if vt.lower() in text.lower():
            extracted["vehicle_type"] = vt
            break

    # 4. Courier, Mode, Service, Content, Booking Type
    m_courier = re.search(r"COURIER\s*(?:PARTNER|COMPANY)?\s*[:\-]?\s*([A-Za-z][A-Za-z &]{1,28})", text, re.IGNORECASE)
    if m_courier:
        raw_c = clean_str(m_courier.group(1)).split("(")[0].strip()
        for partner in COURIER_PARTNERS:
            if partner.lower() in raw_c.lower():
                extracted["courier_company"] = partner
                break
    if "courier_company" not in extracted:
        for partner in COURIER_PARTNERS:
            if partner.lower() != "falcon" and re.search(rf"\b{re.escape(partner)}\b", text, re.IGNORECASE):
                extracted["courier_company"] = partner
                break
        if "courier_company" not in extracted and re.search(r"\bFalcon\b", text, re.IGNORECASE):
            extracted["courier_company"] = "Falcon"

    m_mode_ctx = re.search(
        r"(?:COURIER\s*[:\-]?\s*[^()\n]*\(\s*(Air|Surface|DP)\s*\)"
        r"|(?:SHIPMENT\s*)?MODE\s*[:\-]\s*(Air|Surface|DP)"
        r"|PRODUCT\s*[:\-]\s*(Air|Surface|DP))",
        text,
        re.IGNORECASE,
    )
    if m_mode_ctx:
        chosen_mode = next((g for g in m_mode_ctx.groups() if g), "")
        if chosen_mode:
            extracted["shipment_mode"] = "DP" if chosen_mode.upper() == "DP" else chosen_mode.title()
    elif re.search(r"\bAir\b|\bAir\s*Cargo\b|\bBy\s*Air\b", text, re.IGNORECASE):
        extracted["shipment_mode"] = "Air"
    elif re.search(r"\bSurface\b|\bBy\s*Road\b|\bSurface\s*Cargo\b", text, re.IGNORECASE):
        extracted["shipment_mode"] = "Surface"

    if re.search(r"\bFast\s*track\b|\bExpress\b|\bPriority\b", text, re.IGNORECASE):
        extracted["service_type"] = "Fasttrack"
    elif re.search(r"\bRegular\b|\bStandard\b", text, re.IGNORECASE):
        extracted["service_type"] = "Regular"

    if re.search(r"\bNDOX\b|\bNon[\-\s]?Doc", text, re.IGNORECASE):
        extracted["content_type"] = "NDOX"
    elif re.search(r"\bDOX\b|\bDocuments?\b", text, re.IGNORECASE):
        extracted["content_type"] = "DOX"

    if re.search(r"Basis\s*Of\s*Booking\s*[:\-]?\s*FOD|\bTo\s*Pay\b", text, re.IGNORECASE):
        extracted["booking_type"] = "FOD"
    elif re.search(r"Credit\s+with\s+quotation", text, re.IGNORECASE):
        extracted["booking_type"] = "Credit with quotation"
    elif re.search(r"Credit\s+without\s+quotation|\bCREDIT\b", text, re.IGNORECASE):
        extracted["booking_type"] = "Credit without quotation"
    elif re.search(r"Basis\s*Of\s*Booking\s*[:\-]?\s*CASH|\bCASH\b", text, re.IGNORECASE):
        extracted["booking_type"] = "Cash"

    # 5. Route FROM / TO
    m_from = re.search(r"\bFROM\s*[:\-]\s*([A-Za-z][A-Za-z ]{2,24})", text, re.IGNORECASE)
    from_city = clean_str(m_from.group(1)).title() if m_from else ""
    if from_city and from_city.lower() not in ("the", "destination", "pune"):
        pass
    m_to = re.search(r"\bTO\s*[:\-]\s*([A-Za-z][A-Za-z ]{2,24})", text, re.IGNORECASE)
    to_city = clean_str(m_to.group(1)).title() if m_to else ""
    if to_city and to_city.lower() in ("or", "the", "be", "anyone"):
        to_city = ""

    m_disp = re.search(r"Dispatch\s*From\s*[:\-]\s*([A-Za-z][A-Za-z ]{2,24})", text, re.IGNORECASE)
    if m_disp:
        extracted["branch"] = clean_str(m_disp.group(1)).title()
        if not from_city:
            from_city = extracted["branch"]

    # 6. Consignor & Consignee
    consignor_slice = _find_section_slice(
        lines,
        (r"^CONSIGNOR", r"^SHIPPER\b", r"^SENDER\b"),
        (
            r"^CONSIGNEE",
            r"^RECEIVER",
            r"^RECIPIENT",
            r"^Dispatch\s*From",
            r"^No\.?\s*Of\s*Packages",
            r"^Description\b",
            r"^CONSIGNMENT\s+MATERIAL",
            r"^\d+\s*(?:BOX|BOXES|PKGS?|PCS|DOX)\b",
        ),
    )
    if consignor_slice:
        c_info = _clean_party_chunk(consignor_slice, known_city=from_city)
        for k, v in c_info.items():
            if v:
                extracted[f"consignor_{k}"] = v
    elif from_city:
        extracted["consignor_city"] = from_city

    consignee_slice = _find_section_slice(
        lines,
        (r"^CONSIGNEE", r"^RECEIVER\b", r"^RECIPIENT\b", r"^SHIP\s*TO\b"),
        (
            r"^No\.?\s*Of\s*Packages",
            r"^Description\b",
            r"^Weight\b",
            r"^Product\b",
            r"^INVOICE\b",
            r"^CONSIGNMENT\s+MATERIAL",
            r"^\d+\s*(?:BOX|BOXES|PKGS?|PCS|DOX)\b",
            r"\bDim\s*[:\-]",
        ),
    )
    if consignee_slice:
        r_info = _clean_party_chunk(consignee_slice, known_city=to_city)
        for k, v in r_info.items():
            if v:
                extracted[f"receiver_{k}"] = v
    elif to_city:
        extracted["receiver_city"] = to_city

    if not extracted.get("consignor_city") and default_branch and extracted.get("consignor_name"):
        extracted["consignor_city"] = default_branch

    # 7. Invoices & E-Way Bills
    inv_numbers: list[str] = []
    for m_inv in re.finditer(
        r"INVOICE\s*(?:NO|NUMBER|#)\.?\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-_/]{1,30})",
        text,
        re.IGNORECASE,
    ):
        cand = clean_str(m_inv.group(1)).upper().strip(".-")
        if cand and cand not in ("DATE", "VALUE", "AMOUNT", "RS") and cand not in inv_numbers:
            inv_numbers.append(cand)

    inv_amt: float | None = None
    m_val = re.search(
        r"(?:INVOICE\s*(?:VALUE|AMT|AMOUNT)|DECLARED\s*VALUE|VALUE)\s*[:\-]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d{1,2})?)",
        text,
        re.IGNORECASE,
    )
    if m_val:
        try:
            inv_amt = round(float(m_val.group(1).replace(",", "")), 2)
        except ValueError:
            inv_amt = None

    ewb_numbers: list[str] = []
    for m_ewb in re.finditer(
        r"E[\-\s]?WAY\s*(?:BILL)?\s*(?:NO|NUMBER)?\s*[:\-]?\s*([A-Z0-9\-]{6,22})",
        text,
        re.IGNORECASE,
    ):
        cand = clean_str(m_ewb.group(1)).upper()
        if any(ch.isdigit() for ch in cand) and cand not in ewb_numbers:
            ewb_numbers.append(cand)
    # Fallback standalone 12-digit E-Way bill numbers
    for m_ewb12 in re.finditer(r"\b(\d{12})\b", text):
        cand12 = m_ewb12.group(1)
        if cand12 not in ewb_numbers:
            ewb_numbers.append(cand12)

    if inv_numbers or inv_amt is not None or ewb_numbers:
        if inv_numbers:
            extracted["invoices"] = [
                {
                    "invoice_number": no,
                    "invoice_amount": inv_amt if (idx == 0 and inv_amt is not None) else 0.0,
                    "eway_bills": ewb_numbers if idx == 0 else [],
                }
                for idx, no in enumerate(inv_numbers)
            ]
        else:
            extracted["invoices"] = [
                {
                    "invoice_number": extracted.get("awb", ""),
                    "invoice_amount": inv_amt if inv_amt is not None else 0.0,
                    "eway_bills": ewb_numbers,
                }
            ]

    # 8. Parcels: Boxes, Weight, Dimensions
    boxes = 1
    m_pkg = re.search(
        r"(?:NO\.?\s*OF\s*PACKAGES|PIECES|BOX\s*QTY|BOXES)\s*[:\-]?\s*(\d{1,4})|\b(\d{1,4})\s*(?:BOX|BOXES|DOX|PKGS?|PCS)\b",
        text,
        re.IGNORECASE,
    )
    if m_pkg:
        raw_b = m_pkg.group(1) or m_pkg.group(2)
        if raw_b and int(raw_b) >= 1:
            boxes = int(raw_b)

    total_wt: float | None = None
    m_wt = re.search(
        r"(?:ACTUAL\s*WEIGHT|CHARGED\s*WEIGHT|WEIGHT)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(?:KGS?|kg)?|\b(\d+(?:\.\d+)?)\s*KGS?\b",
        text,
        re.IGNORECASE,
    )
    if m_wt:
        raw_w = m_wt.group(1) or m_wt.group(2)
        if raw_w:
            try:
                wt_val = float(raw_w)
                if 0 < wt_val <= 50000:
                    total_wt = wt_val
            except ValueError:
                pass

    dims = _DIM_RE.findall(text)
    if dims or total_wt is not None or m_pkg:
        parcels: list[dict[str, Any]] = []
        if dims:
            per_entry_boxes = boxes if len(dims) == 1 else 1
            per_box_wt = round((total_wt or 1.0) / max(1, boxes), 3) if total_wt else 1.0
            for d_l, d_w, d_h in dims[:10]:
                parcels.append(
                    {
                        "length": round(float(d_l), 2),
                        "width": round(float(d_w), 2),
                        "height": round(float(d_h), 2),
                        "weight_per_box": per_box_wt,
                        "box_count": per_entry_boxes,
                    }
                )
        else:
            per_box_wt = round((total_wt or 1.0) / max(1, boxes), 3)
            parcels.append(
                {
                    "length": 10.0,
                    "width": 10.0,
                    "height": 10.0,
                    "weight_per_box": per_box_wt,
                    "box_count": boxes,
                }
            )
        extracted["parcels"] = parcels

    # 9. Freight & COD
    m_frt = re.search(
        r"(?:COURIER\s*CHARGES|FREIGHT\s*CHARGES|TOTAL\s*FREIGHT|TOTAL\s*CHARGES|SUB\s*TOTAL)[ \t]*[:\-]?[ \t]*(?:Rs\.?|INR|₹)?[ \t]*([\d,]+(?:\.\d{1,2})?)"
        r"|FREIGHT[ \t]*[:\-][ \t]*(?:Rs\.?|INR|₹)?[ \t]*([\d,]+(?:\.\d{1,2})?)",
        text,
        re.IGNORECASE,
    )
    if m_frt:
        r_raw = m_frt.group(1) or m_frt.group(2) or ""
        try:
            r_num = round(float(r_raw.replace(",", "")), 2)
            if r_num > 0:
                extracted["rate"] = r_num
        except ValueError:
            pass

    m_cod = re.search(r"COD\s*(?:Collectable|Amount|Amt)?\s*[:\-]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d{1,2})?)", text, re.IGNORECASE)
    if m_cod:
        try:
            cod_num = round(float(m_cod.group(1).replace(",", "")), 2)
            if cod_num > 0:
                extracted["is_cod"] = True
                extracted["cod_amount"] = cod_num
        except ValueError:
            pass

    # 10. Product Description
    m_prod = re.search(
        r"(?:Content\s*Specification|Product\s*(?:Name|Description)?|Material\s*Description|Goods\s*Description)\s*[:\-]\s*([^\n]{2,80})",
        text,
        re.IGNORECASE,
    )
    if m_prod:
        p_txt = clean_str(m_prod.group(1))
        if p_txt and p_txt.lower() not in ("weight", "rate", "freight", "actual", "charged", "description"):
            extracted["product_name"] = p_txt[:80]
    elif re.search(r"\bCONSIGNMENT\s+MATERIAL\b", text, re.IGNORECASE):
        extracted["product_name"] = "CONSIGNMENT MATERIAL"

    filled_fields = [k for k, v in extracted.items() if v not in (None, "", [], {})]
    return {
        "extracted": extracted,
        "filled_fields": filled_fields,
        "filled_count": len(filled_fields),
        "raw_text": text[:6000],
    }


def parse_address_block(raw_text: str, *, default_branch: str = "Pune") -> dict[str, Any]:
    """Extract structured name, phone, email, city, pincode, state, and address from a cropped address block."""
    text = str(raw_text or "")
    raw_lines = [clean_str(ln).strip("|-\\/ ") for ln in text.splitlines() if clean_str(ln).strip("|-\\/ ")]
    extracted: dict[str, Any] = {}
    if not raw_lines:
        return {"extracted": extracted, "filled_fields": [], "filled_count": 0, "raw_text": ""}

    cleaned_lines: list[str] = []
    for idx, ln in enumerate(raw_lines):
        if idx == 0:
            stripped = re.sub(
                r"^(?:CONSIGNOR|CONSIGNEE|SENDER|SHIPPER|RECEIVER|RECIPIENT|BILL\s*TO|SHIP\s*TO|DELIVER\s*TO|FROM|TO|ADDRESS)"
                r"(?:\s+NAME)?(?:\s*(?:&|AND)\s*ADDRESS)?\s*[:\-]*\s*",
                "",
                ln,
                flags=re.IGNORECASE,
            ).strip()
            if stripped:
                cleaned_lines.append(stripped)
            continue
        m_df = re.match(r"^Dispatch\s*From\s*[:\-]\s*([A-Za-z][A-Za-z ]{2,24})", ln, re.IGNORECASE)
        if m_df:
            if not extracted.get("city"):
                extracted["city"] = clean_str(m_df.group(1)).title()
            continue
        if re.match(r"^(?:GST|GSTIN)\s*[:\-]?", ln, re.IGNORECASE):
            continue
        cleaned_lines.append(ln)

    if cleaned_lines:
        chunk_info = _clean_party_chunk("\n".join(cleaned_lines), known_city=extracted.get("city", ""))
        for k in ("name", "phone", "pincode", "state", "city", "address"):
            if chunk_info.get(k):
                extracted[k] = chunk_info[k]
        m_email = _EMAIL_RE.search(" ".join(cleaned_lines))
        if m_email:
            extracted["email"] = m_email.group(1).lower()
        if not extracted.get("address") and len(cleaned_lines) == 1:
            extracted["address"] = cleaned_lines[0][:240]

    filled_fields = [k for k, v in extracted.items() if v not in (None, "", [], {})]
    return {
        "extracted": extracted,
        "filled_fields": filled_fields,
        "filled_count": len(filled_fields),
        "raw_text": text[:3000],
    }
