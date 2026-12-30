"""Google Drive OAuth 2.0 storage & permanent backup helper for Falcon Logistics receipts."""

from __future__ import annotations

import io
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

DRIVE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
DRIVE_TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
DRIVE_UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
DRIVE_ABOUT_URL = "https://www.googleapis.com/drive/v3/about"
DRIVE_SCOPES = "https://www.googleapis.com/auth/drive.file https://www.googleapis.com/auth/userinfo.email"
DEFAULT_BACKUP_FOLDER_NAME = "Falcon Logistics Receipts Backup"

_TOKEN_LOCK = threading.Lock()
_TOKEN_CACHE: dict[tuple[str, str], tuple[str, float]] = {}
_FOLDER_CACHE: dict[tuple[str, str], str] = {}


def clear_gdrive_caches() -> None:
    with _TOKEN_LOCK:
        _TOKEN_CACHE.clear()
        _FOLDER_CACHE.clear()


def oauth_client_credentials() -> tuple[str, str]:
    cid = (os.environ.get("GOOGLE_DRIVE_CLIENT_ID") or "").strip()
    csec = (os.environ.get("GOOGLE_DRIVE_CLIENT_SECRET") or "").strip()
    return cid, csec


def has_oauth_client_config() -> bool:
    cid, csec = oauth_client_credentials()
    return bool(cid and csec)


def get_active_gdrive_config(conn: Any | None = None) -> dict[str, Any]:
    """
    Resolve effective Google Drive configuration from env vars or persisted settings row.
    """
    client_id, client_secret = oauth_client_credentials()
    env_refresh = (os.environ.get("GOOGLE_DRIVE_REFRESH_TOKEN") or "").strip()
    env_folder = (os.environ.get("GOOGLE_DRIVE_FOLDER_ID") or "").strip()

    db_refresh = ""
    db_folder = ""
    db_folder_name = DEFAULT_BACKUP_FOLDER_NAME
    db_email = ""
    if conn is not None:
        try:
            row = conn.execute(
                """
                SELECT gdrive_refresh_token, gdrive_folder_id, gdrive_folder_name, gdrive_account_email
                FROM settings WHERE id = 1
                """
            ).fetchone()
            if row is not None:
                keys = row.keys()
                db_refresh = (row["gdrive_refresh_token"] or "").strip() if "gdrive_refresh_token" in keys else ""
                db_folder = (row["gdrive_folder_id"] or "").strip() if "gdrive_folder_id" in keys else ""
                if "gdrive_folder_name" in keys and (row["gdrive_folder_name"] or "").strip():
                    db_folder_name = (row["gdrive_folder_name"] or "").strip()
                db_email = (row["gdrive_account_email"] or "").strip() if "gdrive_account_email" in keys else ""
        except Exception:
            pass

    refresh_token = env_refresh or db_refresh
    folder_id = env_folder or db_folder
    source = "env" if env_refresh else ("settings" if db_refresh else "none")
    connected = bool(client_id and client_secret and refresh_token)
    return {
        "oauth_ready": bool(client_id and client_secret),
        "connected": connected,
        "source": source,
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "folder_id": folder_id,
        "folder_name": db_folder_name or DEFAULT_BACKUP_FOLDER_NAME,
        "account_email": db_email,
    }


def build_oauth_authorize_url(*, redirect_uri: str, state: str) -> str:
    client_id, _ = oauth_client_credentials()
    if not client_id:
        raise RuntimeError("GOOGLE_DRIVE_CLIENT_ID is not configured on the server.")
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": DRIVE_SCOPES,
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent",
        "state": state,
    }
    return f"{DRIVE_AUTH_URL}?{urllib.parse.urlencode(params)}"


def _http_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    timeout: int = 25,
) -> tuple[bytes, dict[str, str]]:
    req = urllib.request.Request(url, data=data, method=method.upper())
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.read(), resp_headers
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        detail = err_body
        try:
            parsed = json.loads(err_body)
            if isinstance(parsed.get("error"), dict):
                detail = parsed["error"].get("message") or err_body
            elif isinstance(parsed.get("error_description"), str):
                detail = parsed["error_description"]
            elif isinstance(parsed.get("error"), str):
                detail = parsed["error"]
        except Exception:
            pass
        raise RuntimeError(f"Google Drive API error ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Google Drive network error: {exc.reason}") from exc


def _http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
) -> dict[str, Any]:
    raw, _ = _http_request(url, method=method, headers=headers, data=data)
    if not raw:
        return {}
    return json.loads(raw.decode("utf-8"))


def exchange_code_for_tokens(*, code: str, redirect_uri: str) -> dict[str, Any]:
    client_id, client_secret = oauth_client_credentials()
    if not client_id or not client_secret:
        raise RuntimeError("GOOGLE_DRIVE_CLIENT_ID and GOOGLE_DRIVE_CLIENT_SECRET are required.")
    form = urllib.parse.urlencode(
        {
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")
    return _http_json(
        DRIVE_TOKEN_URL,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data=form,
    )


def refresh_access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    key = (client_id, refresh_token)
    now = time.monotonic()
    with _TOKEN_LOCK:
        cached = _TOKEN_CACHE.get(key)
        if cached and cached[1] > now + 60:
            return cached[0]

    form = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
    ).encode("utf-8")
    tok = _http_json(
        DRIVE_TOKEN_URL,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data=form,
    )
    access_token = (tok.get("access_token") or "").strip()
    if not access_token:
        raise RuntimeError("Google OAuth did not return an access_token.")
    expires_in = max(300, int(tok.get("expires_in") or 3600))
    with _TOKEN_LOCK:
        _TOKEN_CACHE[key] = (access_token, time.monotonic() + expires_in)
    return access_token


def get_drive_about(access_token: str) -> dict[str, Any]:
    url = f"{DRIVE_ABOUT_URL}?{urllib.parse.urlencode({'fields': 'user(emailAddress,displayName),storageQuota(limit,usage,usageInDrive)'})}"
    data = _http_json(url, headers={"Authorization": f"Bearer {access_token}"})
    user = data.get("user") or {}
    quota = data.get("storageQuota") or {}
    return {
        "email": (user.get("emailAddress") or "").strip(),
        "display_name": (user.get("displayName") or "").strip(),
        "limit_bytes": int(quota["limit"]) if str(quota.get("limit") or "").isdigit() else None,
        "usage_bytes": int(quota["usage"]) if str(quota.get("usage") or "").isdigit() else None,
    }


def _find_folder(access_token: str, *, name: str, parent_id: str | None = None) -> dict[str, Any] | None:
    safe_name = name.replace("'", "\\'")
    q_parts = [
        f"name = '{safe_name}'",
        "mimeType = 'application/vnd.google-apps.folder'",
        "trashed = false",
    ]
    if parent_id:
        q_parts.append(f"'{parent_id}' in parents")
    params = {
        "q": " and ".join(q_parts),
        "fields": "files(id,name)",
        "pageSize": "5",
    }
    res = _http_json(
        f"{DRIVE_FILES_URL}?{urllib.parse.urlencode(params)}",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    files = res.get("files") or []
    return files[0] if files else None


def _create_folder(access_token: str, *, name: str, parent_id: str | None = None) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "name": name,
        "mimeType": "application/vnd.google-apps.folder",
    }
    if parent_id:
        meta["parents"] = [parent_id]
    return _http_json(
        f"{DRIVE_FILES_URL}?fields=id,name",
        method="POST",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=utf-8",
        },
        data=json.dumps(meta).encode("utf-8"),
    )


def ensure_backup_folder(
    access_token: str,
    *,
    folder_id: str = "",
    folder_name: str = DEFAULT_BACKUP_FOLDER_NAME,
) -> tuple[str, str]:
    clean_id = (folder_id or "").strip()
    if clean_id:
        try:
            meta = _http_json(
                f"{DRIVE_FILES_URL}/{urllib.parse.quote(clean_id)}?fields=id,name,trashed",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if meta.get("id") and not meta.get("trashed"):
                return meta["id"], meta.get("name") or folder_name
        except Exception:
            pass

    existing = _find_folder(access_token, name=folder_name)
    if existing and existing.get("id"):
        return existing["id"], existing.get("name") or folder_name
    created = _create_folder(access_token, name=folder_name)
    return created["id"], created.get("name") or folder_name


def ensure_month_subfolder(access_token: str, parent_folder_id: str, month_label: str) -> str:
    cache_key = (parent_folder_id, month_label)
    with _TOKEN_LOCK:
        if cache_key in _FOLDER_CACHE:
            return _FOLDER_CACHE[cache_key]
    existing = _find_folder(access_token, name=month_label, parent_id=parent_folder_id)
    folder_id = existing["id"] if existing and existing.get("id") else _create_folder(access_token, name=month_label, parent_id=parent_folder_id)["id"]
    with _TOKEN_LOCK:
        _FOLDER_CACHE[cache_key] = folder_id
    return folder_id


def optimize_receipt_bytes(raw_bytes: bytes, mime_type: str, filename: str) -> tuple[bytes, str, str]:
    """
    Shrink oversized camera receipt photos (max 1800px, quality 84) without hurting text/barcode clarity.
    PDFs and compact images under 240 KB are returned untouched.
    """
    if mime_type not in ("image/jpeg", "image/png", "image/webp"):
        return raw_bytes, mime_type, filename
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            oriented = ImageOps.exif_transpose(img)
            w, h = oriented.size
            if len(raw_bytes) <= 240_000 and max(w, h) <= 1800:
                return raw_bytes, mime_type, filename
            if max(w, h) > 1800:
                oriented.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
            if oriented.mode in ("RGBA", "LA", "P"):
                bg = Image.new("RGB", oriented.size, (255, 255, 255))
                if oriented.mode == "P":
                    oriented = oriented.convert("RGBA")
                bg.paste(oriented, mask=oriented.split()[-1] if "A" in oriented.mode else None)
                oriented = bg
            elif oriented.mode != "RGB":
                oriented = oriented.convert("RGB")
            buf = io.BytesIO()
            oriented.save(buf, format="JPEG", quality=84, optimize=True)
            compressed = buf.getvalue()
            if len(compressed) < len(raw_bytes):
                stem = Path(filename).stem or "receipt"
                return compressed, "image/jpeg", f"{stem}.jpg"
    except Exception:
        pass
    return raw_bytes, mime_type, filename


def upload_receipt_to_drive(
    conn: Any,
    *,
    awb: str,
    raw_bytes: bytes,
    mime_type: str,
    original_name: str,
) -> dict[str, Any]:
    """Upload a receipt file into the configured Google Drive backup folder (monthly subfolder)."""
    cfg = get_active_gdrive_config(conn)
    if not cfg["connected"]:
        raise RuntimeError("Google Drive storage is not connected.")

    access_token = refresh_access_token(cfg["client_id"], cfg["client_secret"], cfg["refresh_token"])
    root_id, _ = ensure_backup_folder(
        access_token,
        folder_id=cfg["folder_id"],
        folder_name=cfg["folder_name"],
    )
    month_label = datetime.now(timezone.utc).strftime("%Y-%m")
    target_parent_id = ensure_month_subfolder(access_token, root_id, month_label)

    safe_awb = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in (awb or "SHIPMENT").upper())[:40]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    base_name = Path(original_name or "receipt.jpg").name
    drive_filename = f"{safe_awb}_{stamp}_{base_name}"[:140]

    boundary = f"falcon_drive_{uuid.uuid4().hex}"
    meta_json = json.dumps(
        {
            "name": drive_filename,
            "parents": [target_parent_id],
            "description": f"Falcon Logistics receipt backup for AWB {safe_awb}",
        }
    ).encode("utf-8")

    body = (
        f"--{boundary}\r\n"
        f"Content-Type: application/json; charset=UTF-8\r\n\r\n"
    ).encode("utf-8") + meta_json + (
        f"\r\n--{boundary}\r\n"
        f"Content-Type: {mime_type}\r\n\r\n"
    ).encode("utf-8") + raw_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    url = f"{DRIVE_UPLOAD_URL}?uploadType=multipart&fields=id,name,webViewLink,size"
    created = _http_json(
        url,
        method="POST",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": f"multipart/related; boundary={boundary}",
        },
        data=body,
    )
    file_id = (created.get("id") or "").strip()
    if not file_id:
        raise RuntimeError("Google Drive upload succeeded without returning a file ID.")

    return {
        "file_id": file_id,
        "stored_name": f"gdrive:{file_id}",
        "file_name": created.get("name") or drive_filename,
        "web_view_link": created.get("webViewLink") or f"https://drive.google.com/file/d/{file_id}/view",
        "mime_type": mime_type,
        "size_bytes": len(raw_bytes),
        "folder_id": root_id,
    }


def download_file_from_drive(conn: Any, file_id: str) -> tuple[bytes, str]:
    """Download receipt bytes from Google Drive for authenticated or AWB-scoped viewing."""
    cfg = get_active_gdrive_config(conn)
    if not cfg["connected"]:
        raise RuntimeError("Google Drive storage is not connected.")
    access_token = refresh_access_token(cfg["client_id"], cfg["client_secret"], cfg["refresh_token"])
    url = f"{DRIVE_FILES_URL}/{urllib.parse.quote(file_id)}?alt=media"
    raw, hdrs = _http_request(url, headers={"Authorization": f"Bearer {access_token}"})
    mime = hdrs.get("content-type", "application/octet-stream").split(";")[0].strip()
    return raw, mime
