"""Pure-Python invoice PDF generator and ZIP packager for Falcon Logistics."""

from __future__ import annotations

import io
import re
import zipfile
import zlib
from pathlib import Path
from typing import Any

from PIL import Image

from validation import clean_str

BASE_DIR = Path(__file__).resolve().parent
LOGO_PATH = BASE_DIR / "static" / "falcon-logo.png"

# Standard A4 portrait dimensions in points (72 pt/inch)
PAGE_W = 595.28
PAGE_H = 841.89

_LOGO_CACHE: tuple[int, int, bytes] | None = None


def _get_logo_rgb_stream() -> tuple[int, int, bytes] | None:
    """Load Falcon logo PNG into a compressed RGB PDF XObject payload (cached in memory)."""
    global _LOGO_CACHE
    if _LOGO_CACHE is not None:
        return _LOGO_CACHE
    if not LOGO_PATH.is_file():
        return None
    try:
        with Image.open(LOGO_PATH) as img:
            rgba = img.convert("RGBA")
            # Composite onto white background so transparent edges render crisply
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[3])
            max_w = 180
            if bg.width > max_w:
                ratio = max_w / float(bg.width)
                bg = bg.resize((max_w, max(1, int(round(bg.height * ratio)))), Image.Resampling.LANCZOS)
            raw_rgb = bg.tobytes("raw", "RGB")
            compressed = zlib.compress(raw_rgb, level=6)
            _LOGO_CACHE = (bg.width, bg.height, compressed)
            return _LOGO_CACHE
    except Exception:
        return None


def format_inr(amount: float | int | None) -> str:
    """Format a numeric amount using Indian grouping (e.g., 1,23,456.00) with Rs. prefix."""
    if amount is None:
        return "Rs. 0.00"
    try:
        num = float(amount)
    except (TypeError, ValueError):
        return "Rs. 0.00"
    neg = num < 0
    num = abs(num)
    whole_str, frac_str = f"{num:.2f}".split(".")
    if len(whole_str) <= 3:
        grouped = whole_str
    else:
        last3 = whole_str[-3:]
        rest = whole_str[:-3]
        parts: list[str] = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        grouped = ",".join(reversed(parts)) + "," + last3
    return f"{'-' if neg else ''}Rs. {grouped}.{frac_str}"


def format_clean_num(val: float | int | None) -> str:
    """Format numbers without trailing .0 when whole."""
    if val is None or val == "":
        return "0"
    try:
        f = float(val)
    except (TypeError, ValueError):
        return str(val)
    if f.is_integer():
        return str(int(f))
    return f"{f:.2f}".rstrip("0").rstrip(".")


def sanitize_invoice_filename(invoice_number: str, fallback_index: int = 1) -> str:
    """Return a clean download filename such as Falcon_Invoice_1223.pdf."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", clean_str(invoice_number)).strip("._-")
    if not cleaned:
        cleaned = f"Item_{fallback_index}"
    return f"Falcon_Invoice_{cleaned[:64]}.pdf"


def sanitize_zip_filename(awb: str | None) -> str:
    """Return a clean ZIP download filename for multi-invoice packages."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", clean_str(awb)).strip("._-")
    if not cleaned:
        return "Falcon_Invoices.zip"
    return f"Falcon_Invoices_{cleaned[:48]}.zip"


def _pdf_escape(text: str) -> str:
    """Encode text safely for PDF Type1 WinAnsi/Latin-1 literal strings."""
    normalized = (
        str(text or "")
        .replace("\u20b9", "Rs. ")
        .replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace("\u2022", "*")
        .replace("\u2192", "->")
        .replace("\u00d7", "x")
    )
    latin = normalized.encode("latin-1", "replace").decode("latin-1")
    return latin.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_text(text: str, max_chars: int) -> list[str]:
    """Word-wrap text cleanly to fit table cells."""
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if not s:
        return [""]
    words = s.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        while len(word) > max_chars:
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:max_chars])
            word = word[max_chars:]
        cand = f"{current} {word}".strip() if current else word
        if len(cand) <= max_chars:
            current = cand
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


class _PdfCanvas:
    """Minimal self-contained PDF 1.4 vector & text builder."""

    def __init__(self) -> None:
        self.cmds: list[str] = []

    def set_fill(self, r: float, g: float, b: float) -> None:
        self.cmds.append(f"{r:.3f} {g:.3f} {b:.3f} rg")

    def set_stroke(self, r: float, g: float, b: float, width: float = 1.0) -> None:
        self.cmds.append(f"{width:.2f} w {r:.3f} {g:.3f} {b:.3f} RG")

    def rect(self, x: float, y_top: float, w: float, h: float, *, fill: bool = False, stroke: bool = True) -> None:
        y_pdf = PAGE_H - y_top - h
        op = "B" if (fill and stroke) else ("f" if fill else "S")
        self.cmds.append(f"{x:.2f} {y_pdf:.2f} {w:.2f} {h:.2f} re {op}")

    def line(self, x1: float, y1_top: float, x2: float, y2_top: float) -> None:
        self.cmds.append(f"{x1:.2f} {PAGE_H - y1_top:.2f} m {x2:.2f} {PAGE_H - y2_top:.2f} l S")

    def text(
        self,
        x: float,
        y_top: float,
        txt: str,
        *,
        size: float = 10.0,
        bold: bool = False,
        mono: bool = False,
        color: tuple[float, float, float] = (0.09, 0.09, 0.17),
        align: str = "left",
    ) -> None:
        font = "/F3" if mono else ("/F2" if bold else "/F1")
        safe = _pdf_escape(txt)
        est_w = len(txt) * size * (0.58 if bold else 0.52)
        tx = x
        if align == "right":
            tx = x - est_w
        elif align == "center":
            tx = x - est_w / 2.0
        y_pdf = PAGE_H - y_top
        self.set_fill(*color)
        self.cmds.append(f"BT {font} {size:.1f} Tf {tx:.2f} {y_pdf:.2f} Td ({safe}) Tj ET")

    def draw_logo(self, x: float, y_top: float, target_h: float, logo_info: tuple[int, int, bytes]) -> None:
        w_px, h_px, _ = logo_info
        draw_h = target_h
        draw_w = target_h * (w_px / float(max(1, h_px)))
        y_pdf = PAGE_H - y_top - draw_h
        self.cmds.append(f"q {draw_w:.2f} 0 0 {draw_h:.2f} {x:.2f} {y_pdf:.2f} cm /Im1 Do Q")


def generate_invoice_pdf_bytes(
    invoice: dict[str, Any],
    shipment: dict[str, Any] | None = None,
    settings: dict[str, Any] | None = None,
    *,
    invoice_index: int = 1,
) -> bytes:
    """Render a single Falcon Logistics shipment invoice as a standalone PDF binary."""
    s = shipment or {}
    cfg = settings or {}
    inv_no = clean_str(invoice.get("invoice_number")) or f"INV-{invoice_index}"
    inv_amt = invoice.get("invoice_amount", 0.0)
    raw_ewbs = invoice.get("eway_bills")
    if isinstance(raw_ewbs, list):
        ewb_list = [clean_str(x) for x in raw_ewbs if clean_str(x)]
    elif isinstance(raw_ewbs, str):
        ewb_list = [clean_str(x) for x in raw_ewbs.split(",") if clean_str(x)]
    else:
        ewb_list = []

    company = clean_str(cfg.get("workspace_name")) or "Falcon Logistics"
    phone = clean_str(cfg.get("support_phone")) or "+91 9028 63 7494"
    email = clean_str(cfg.get("support_email")) or "contact@falconlogistic.in"
    address = clean_str(cfg.get("support_address")) or "Shop No 8, Wadhvani Plaza, Pimpri, Pune - 411018"
    godown_address = "SEC-NO-12, ESW-A-20, SHOP NO-08, PMRDA, BHOSARI, PUNE CITY, PUNE (M Corp.)"

    awb = clean_str(s.get("awb")) or "Pending Allocation"
    tracking_no = clean_str(s.get("tracking_number"))
    customer_ref = clean_str(s.get("customer_reference")) or clean_str(s.get("booking_type")) or "Standard"
    booking_date = clean_str(s.get("booking_date")) or "Draft"
    courier = clean_str(s.get("courier_company")) or "Falcon"
    mode = clean_str(s.get("shipment_mode")) or "Air"
    service = clean_str(s.get("service_type")) or "Fasttrack"
    content_type = clean_str(s.get("content_type")) or "NDOX"
    product_name = clean_str(s.get("product_name")) or "Shipment Consignment"
    total_boxes = s.get("total_boxes") or s.get("pieces") or 1
    total_weight = s.get("total_weight") or s.get("actual_weight") or 0

    origin = clean_str(s.get("consignor_city")) or clean_str(s.get("branch")) or "Pune"
    dest = clean_str(s.get("receiver_city")) or clean_str(s.get("receiver_pincode")) or "-"

    c = _PdfCanvas()
    margin = 36.0
    content_w = PAGE_W - 2 * margin  # ~523.28

    purple = (0.220, 0.188, 0.502)   # #383080
    coral = (0.984, 0.588, 0.384)    # #FB9662
    teal_green = (0.082, 0.502, 0.239)  # #15803d
    ink = (0.094, 0.086, 0.169)
    muted = (0.37, 0.36, 0.45)
    soft_bg = (0.969, 0.965, 0.992)
    border = (0.84, 0.83, 0.90)

    # Top Header Banner
    c.set_fill(*purple)
    c.rect(0, 0, PAGE_W, 92, fill=True, stroke=False)
    c.set_fill(*coral)
    c.rect(0, 92, PAGE_W, 4, fill=True, stroke=False)

    logo_info = _get_logo_rgb_stream()
    header_x = margin
    if logo_info:
        c.set_fill(1.0, 1.0, 1.0)
        c.rect(margin, 16, 108, 60, fill=True, stroke=False)
        c.draw_logo(margin + 6, 20, 52, logo_info)
        header_x = margin + 122

    c.text(header_x, 30, company.upper(), size=15.0, bold=True, color=(1.0, 1.0, 1.0))
    c.text(header_x, 44, f"Office: {address}"[:76], size=7.9, color=(0.90, 0.89, 0.98))
    c.text(header_x, 56, f"Godown: {godown_address}"[:78], size=7.6, color=(0.90, 0.89, 0.98))
    c.text(header_x, 68, f"Mob: {phone}  |  Email: {email}  |  GSTIN: 27AEAPV4146C2ZM", size=7.9, color=(0.90, 0.89, 0.98))
    c.text(header_x, 81, "https://falconlogistic.in", size=8.0, bold=True, color=coral)

    # Right header document label
    c.text(PAGE_W - margin, 36, "SHIPMENT INVOICE", size=12.5, bold=True, color=(1.0, 1.0, 1.0), align="right")
    c.text(PAGE_W - margin, 54, f"Invoice #{invoice_index}: {inv_no}", size=10.5, bold=True, color=coral, align="right")
    c.text(PAGE_W - margin, 71, f"Date: {booking_date}", size=9.0, color=(0.92, 0.91, 0.98), align="right")

    y = 114.0

    # Metadata summary grid (2x3)
    c.set_fill(*soft_bg)
    c.set_stroke(*border, width=0.8)
    c.rect(margin, y, content_w, 72, fill=True, stroke=True)

    meta_items = [
        ("INVOICE NUMBER", inv_no),
        ("SHIPMENT REF / AWB", f"{awb}" + (f" (Track: {tracking_no})" if tracking_no and tracking_no != awb else "")),
        ("CUSTOMER REFERENCE", customer_ref),
        ("INVOICE DATE", booking_date),
        ("ROUTE", f"{origin} -> {dest}"),
        ("SERVICE / COURIER", f"{courier} ({mode} / {service})"),
    ]
    col_w = content_w / 3.0
    for idx, (lbl, val) in enumerate(meta_items):
        col = idx % 3
        row = idx // 3
        mx = margin + 12 + col * col_w
        my = y + 18 + row * 34
        c.text(mx, my, lbl, size=7.4, bold=True, color=muted)
        c.text(mx, my + 13, val[:32], size=9.6, bold=True, color=ink)

    y += 88.0

    # Consignor / Consignee Cards
    half_w = (content_w - 14) / 2.0
    card_h = 104.0
    c.set_fill(1.0, 1.0, 1.0)
    c.set_stroke(*border, width=0.8)
    c.rect(margin, y, half_w, card_h, fill=True, stroke=True)
    c.rect(margin + half_w + 14, y, half_w, card_h, fill=True, stroke=True)

    c.set_fill(*purple)
    c.rect(margin, y, half_w, 22, fill=True, stroke=False)
    c.rect(margin + half_w + 14, y, half_w, 22, fill=True, stroke=False)
    c.text(margin + 10, y + 14.5, "SENDER / CONSIGNOR", size=8.5, bold=True, color=(1.0, 1.0, 1.0))
    c.text(margin + half_w + 24, y + 14.5, "RECIPIENT / CONSIGNEE", size=8.5, bold=True, color=(1.0, 1.0, 1.0))

    consignor_addr = ", ".join(
        x for x in (
            clean_str(s.get("consignor_address")),
            clean_str(s.get("consignor_city")),
            clean_str(s.get("consignor_state")),
            clean_str(s.get("consignor_pincode")),
        ) if x
    ) or "-"
    receiver_addr = ", ".join(
        x for x in (
            clean_str(s.get("receiver_address")),
            clean_str(s.get("receiver_city")),
            clean_str(s.get("receiver_state")),
            clean_str(s.get("receiver_pincode")),
        ) if x
    ) or "-"

    c.text(margin + 10, y + 38, (clean_str(s.get("consignor_name")) or "Sender not specified")[:42], size=10.0, bold=True, color=ink)
    cy = y + 52
    for ln in _wrap_text(consignor_addr, 44)[:2]:
        c.text(margin + 10, cy, ln, size=8.5, color=muted)
        cy += 12
    c_contact = " | ".join(x for x in (clean_str(s.get("consignor_phone")), clean_str(s.get("consignor_email"))) if x)
    if c_contact:
        c.text(margin + 10, y + 92, c_contact[:44], size=8.2, color=ink)

    rx = margin + half_w + 24
    c.text(rx, y + 38, (clean_str(s.get("receiver_name")) or "Recipient not specified")[:42], size=10.0, bold=True, color=ink)
    ry = y + 52
    for ln in _wrap_text(receiver_addr, 44)[:2]:
        c.text(rx, ry, ln, size=8.5, color=muted)
        ry += 12
    r_contact = " | ".join(x for x in (clean_str(s.get("receiver_phone")), clean_str(s.get("receiver_email"))) if x)
    if r_contact:
        c.text(rx, y + 92, r_contact[:44], size=8.2, color=ink)

    y += card_h + 18.0

    # Invoice Particulars Table
    c.set_fill(*purple)
    c.rect(margin, y, content_w, 24, fill=True, stroke=False)
    c.text(margin + 10, y + 16, "INVOICE PARTICULARS", size=8.6, bold=True, color=(1.0, 1.0, 1.0))
    c.text(margin + 235, y + 16, "INVOICE NO.", size=8.6, bold=True, color=(1.0, 1.0, 1.0))
    c.text(margin + 350, y + 16, "BOXES / WEIGHT", size=8.6, bold=True, color=(1.0, 1.0, 1.0))
    c.text(PAGE_W - margin - 10, y + 16, "AMOUNT (INR)", size=8.6, bold=True, color=(1.0, 1.0, 1.0), align="right")

    y += 24.0
    row_h = 54.0
    c.set_fill(1.0, 1.0, 1.0)
    c.set_stroke(*border, width=0.8)
    c.rect(margin, y, content_w, row_h, fill=True, stroke=True)

    c.text(margin + 10, y + 20, product_name[:34], size=9.8, bold=True, color=ink)
    c.text(margin + 10, y + 35, f"Content: {content_type} | Mode: {mode}", size=8.3, color=muted)
    c.text(margin + 235, y + 25, inv_no[:20], size=9.5, bold=True, mono=True, color=ink)
    c.text(margin + 350, y + 25, f"{format_clean_num(total_boxes)} Boxes / {format_clean_num(total_weight)} KG", size=9.2, color=ink)
    c.text(PAGE_W - margin - 10, y + 25, format_inr(inv_amt), size=10.5, bold=True, color=teal_green, align="right")

    y += row_h + 16.0

    # E-Way Bill Numbers Section
    ewb_lines = ewb_list if ewb_list else ["No E-Way Bill number entered for this invoice."]
    ewb_box_h = max(62.0, 34.0 + len(ewb_lines) * 16.0)
    c.set_fill(*soft_bg)
    c.set_stroke(*border, width=0.8)
    c.rect(margin, y, content_w, ewb_box_h, fill=True, stroke=True)
    c.text(margin + 12, y + 18, f"E-WAY BILL NUMBER(S) ({len(ewb_list)})", size=8.8, bold=True, color=purple)

    ey = y + 36.0
    if ewb_list:
        for idx, ewb in enumerate(ewb_list, start=1):
            c.text(margin + 12, ey, f"E-Way Bill #{idx}:  {ewb}", size=9.4, bold=True, mono=True, color=ink)
            ey += 16.0
    else:
        c.text(margin + 12, ey, ewb_lines[0], size=9.0, color=muted)

    y += ewb_box_h + 18.0

    # Total Invoice Amount Callout
    c.set_fill(0.933, 0.969, 0.945)
    c.set_stroke(*teal_green, width=1.1)
    c.rect(margin, y, content_w, 46, fill=True, stroke=True)
    c.text(margin + 14, y + 27, f"TOTAL INVOICE #{invoice_index} AMOUNT (INR)", size=10.0, bold=True, color=purple)
    c.text(PAGE_W - margin - 14, y + 28, format_inr(inv_amt), size=14.0, bold=True, color=teal_green, align="right")

    # Footer
    c.set_stroke(*border, width=0.6)
    c.line(margin, PAGE_H - 58, PAGE_W - margin, PAGE_H - 58)
    c.text(
        margin,
        PAGE_H - 42,
        f"Generated by {company} Operations Portal  |  Shipment Ref: {awb}  |  Invoice: {inv_no}",
        size=8.0,
        color=muted,
    )
    c.text(
        margin,
        PAGE_H - 28,
        "Track consignments anytime at https://falconlogistic.in/track",
        size=8.0,
        color=muted,
    )

    stream_bytes = ("\n".join(c.cmds) + "\n").encode("latin-1", "replace")
    compressed_stream = zlib.compress(stream_bytes, level=6)

    # Assemble PDF objects
    objects: list[bytes] = []

    # 1: Catalog
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    # 2: Pages
    objects.append(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n")
    # 3: Page
    xobj_ref = "/XObject << /Im1 8 0 R >>" if logo_info else ""
    page_dict = (
        f"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W:.2f} {PAGE_H:.2f}] "
        f"/Resources << /Font << /F1 4 0 R /F2 5 0 R /F3 6 0 R >> {xobj_ref} >> "
        f"/Contents 7 0 R >>\nendobj\n"
    ).encode("ascii")
    objects.append(page_dict)
    # 4,5,6: Standard Type1 Fonts
    objects.append(b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>\nendobj\n")
    objects.append(b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>\nendobj\n")
    objects.append(b"6 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold /Encoding /WinAnsiEncoding >>\nendobj\n")
    # 7: Content Stream
    content_obj = (
        f"7 0 obj\n<< /Length {len(compressed_stream)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
        + compressed_stream
        + b"\nendstream\nendobj\n"
    )
    objects.append(content_obj)
    # 8: Optional Logo Image XObject
    if logo_info:
        lw, lh, ldata = logo_info
        img_obj = (
            f"8 0 obj\n<< /Type /XObject /Subtype /Image /Width {lw} /Height {lh} "
            f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode "
            f"/Length {len(ldata)} >>\nstream\n".encode("ascii")
            + ldata
            + b"\nendstream\nendobj\n"
        )
        objects.append(img_obj)

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(out.tell())
        out.write(obj)

    xref_pos = out.tell()
    total_objs = len(objects) + 1
    out.write(f"xref\n0 {total_objs}\n".encode("ascii"))
    out.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.write(f"{off:010d} 00000 n \n".encode("ascii"))
    out.write(
        f"trailer\n<< /Size {total_objs} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return out.getvalue()


def generate_invoices_zip_bytes(
    invoices: list[dict[str, Any]],
    shipment: dict[str, Any] | None = None,
    settings: dict[str, Any] | None = None,
) -> bytes:
    """Package one separate PDF per invoice into a single ZIP archive."""
    buf = io.BytesIO()
    used_names: set[str] = set()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, inv in enumerate(invoices, start=1):
            pdf_bytes = generate_invoice_pdf_bytes(inv, shipment, settings, invoice_index=idx)
            fname = sanitize_invoice_filename(clean_str(inv.get("invoice_number")), fallback_index=idx)
            if fname in used_names:
                stem = fname[:-4]
                fname = f"{stem}_{idx}.pdf"
            used_names.add(fname)
            zf.writestr(fname, pdf_bytes)
    return buf.getvalue()
