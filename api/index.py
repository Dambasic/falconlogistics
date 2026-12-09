"""Vercel Serverless Function entrypoint for Falcon Logistics."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import app as flask_app  # noqa: E402


class _VercelPathRestoreMiddleware:
    """Restore original request PATH_INFO when Vercel rewrites traffic to /api/index."""

    def __init__(self, wsgi_app: Any) -> None:
        self.wsgi_app = wsgi_app

    def __call__(self, environ: dict[str, Any], start_response: Any) -> Any:
        raw_qs = environ.get("QUERY_STRING", "")
        path_info = environ.get("PATH_INFO", "/")

        if "__path=" in raw_qs or path_info in ("/api/index", "/api/index.py"):
            pairs = parse_qsl(raw_qs, keep_blank_values=True)
            forwarded_path: str | None = None
            kept_pairs: list[tuple[str, str]] = []
            for key, val in pairs:
                if key == "__path" and forwarded_path is None:
                    forwarded_path = val
                else:
                    kept_pairs.append((key, val))

            if forwarded_path is not None:
                cleaned = "/" + forwarded_path.lstrip("/")
                environ["PATH_INFO"] = cleaned
                environ["QUERY_STRING"] = urlencode(kept_pairs)
            elif path_info in ("/api/index", "/api/index.py"):
                orig = environ.get("HTTP_X_VERCEL_ORIGINAL_PATH") or "/"
                environ["PATH_INFO"] = orig if orig.startswith("/") else f"/{orig}"

        return self.wsgi_app(environ, start_response)


flask_app.wsgi_app = _VercelPathRestoreMiddleware(flask_app.wsgi_app)
app = flask_app
