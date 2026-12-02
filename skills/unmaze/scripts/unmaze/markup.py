"""Shared escaping and URL handling for review data."""

from __future__ import annotations

import html
import json
from typing import Any
from urllib.parse import urlparse


def esc(value: Any) -> str:
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def safe_http_url(url: Any) -> str | None:
    if not url or not isinstance(url, str):
        return None
    parsed = urlparse(url.strip())
    if parsed.scheme in {"https", "http"} and parsed.netloc:
        return url.strip()
    return None


def https_url(value: Any) -> str | None:
    text = str(value or "").strip()
    return text if text.startswith("https://") else None


def json_script(element_id: str, data: Any) -> str:
    """Embed JSON in a script element without letting its content close the tag."""
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return f'<script type="application/json" id="{esc(element_id)}">{payload}</script>'
