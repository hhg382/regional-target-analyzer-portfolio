from __future__ import annotations

import html
import re
from collections.abc import Iterable
from urllib.parse import quote, unquote

SECRET_NAMES = {
    "serviceKey",
    "service_key",
    "DATA_GO_KR_SERVICE_KEY",
    "MOIS_EXACT_AGE_SERVICE_KEY",
    "MOIS_POPULATION_SERVICE_KEY",
    "SEMAS_BUSINESS_SERVICE_KEY",
    "NAVER_CLIENT_SECRET",
    "KAKAO_REST_API_KEY",
    "KAKAO_JAVASCRIPT_KEY",
}


def mask_secret(value: str | None) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}{'*' * max(8, len(value) - 8)}{value[-4:]}"


def redact_mapping(data: dict[str, object]) -> dict[str, object]:
    redacted: dict[str, object] = {}
    for key, value in data.items():
        if key in SECRET_NAMES or "secret" in key.lower() or "key" in key.lower():
            redacted[key] = mask_secret(str(value)) if value else ""
        else:
            redacted[key] = value
    return redacted


SECRET_QUERY_VALUE_RE = re.compile(
    r"(?i)([?&](?:serviceKey|service_key|client_secret|clientSecret|api_secret|rest_api_key|javascript_key)=)([^&\s]+)"
)


def redact_secret_text(text: str, secret_values: Iterable[str | None] = ()) -> str:
    """Remove credentials from exception strings before they reach logs or persistence."""

    redacted = text
    values: set[str] = set()
    for value in secret_values:
        if not value:
            continue
        values.add(value)
        values.add(unquote(value))
        values.add(normalize_data_go_service_key_for_url(value))

    for value in sorted(values, key=len, reverse=True):
        if value:
            redacted = redacted.replace(value, "[REDACTED]")

    return SECRET_QUERY_VALUE_RE.sub(lambda match: f"{match.group(1)}[REDACTED]", redacted)


def normalize_data_go_service_key_for_url(raw_key: str) -> str:
    """Return one URL-encoded service key value without double encoding.

    Public Data Portal gives both encoded and decoded keys. This helper keeps
    an already-encoded key stable and encodes a decoded key once.
    """

    if not raw_key:
        return ""
    decoded = unquote(raw_key)
    if quote(decoded, safe="") == raw_key:
        return raw_key
    return quote(raw_key, safe="")


def sanitize_for_excel(value: object) -> object:
    if not isinstance(value, str):
        return value
    if value and value[0] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def escape_html_text(value: str | None) -> str:
    return html.escape(value or "", quote=True)


TAG_RE = re.compile(r"<[^>]+>")


def strip_html(value: str | None) -> str:
    return html.unescape(TAG_RE.sub("", value or "")).strip()
