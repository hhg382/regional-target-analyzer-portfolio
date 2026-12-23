from __future__ import annotations

import re
import unicodedata

from .security import strip_html

CORP_PATTERNS = [
    r"\(주\)",
    r"㈜",
    r"주식회사",
    r"\(유\)",
    r"유한회사",
]


def normalize_text(value: str | None) -> str:
    value = strip_html(value)
    value = unicodedata.normalize("NFKC", value).casefold()
    for pattern in CORP_PATTERNS:
        value = re.sub(pattern, " ", value)
    value = re.sub(r"[\[\]{}()<>·ㆍ,./\\|:;\"'`~!@#$%^&*_+=?-]", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def compact_text(value: str | None) -> str:
    return re.sub(r"\s+", "", normalize_text(value))


def parse_int(value: object) -> int:
    if value is None:
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    text = str(value).replace(",", "").strip()
    if text in {"", "-", "null", "None"}:
        return 0
    return int(float(text))

