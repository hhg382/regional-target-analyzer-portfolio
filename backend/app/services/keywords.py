from __future__ import annotations

from dataclasses import dataclass

from ..utils.text import normalize_text

DEFAULT_KEYWORDS = [
    "오토바이",
    "모터스",
    "전기오토바이",
    "전기모빌리티",
    "전기스쿠터",
    "전기자전거",
    "노인스쿠터",
    "노인오토바이",
    "장애인차",
    "농기계",
]

EXTENDED_KEYWORDS = [
    "이륜차",
    "스쿠터",
    "전동스쿠터",
    "전동휠체어",
    "전동차",
    "전기이륜차",
    "모빌리티",
    "농업기계",
]


@dataclass(frozen=True)
class KeywordMatch:
    search_keyword: str
    matched_keyword: str
    matched_field: str
    evidence: str


def effective_keywords(selected: list[str] | None, use_extended: bool) -> list[str]:
    base = selected or DEFAULT_KEYWORDS
    values = [keyword.strip() for keyword in base if keyword and keyword.strip()]
    if use_extended:
        values.extend(EXTENDED_KEYWORDS)
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        normalized = normalize_text(value)
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(value)
    return result


def match_keywords(fields: dict[str, str | None], keywords: list[str]) -> list[KeywordMatch]:
    matches: list[KeywordMatch] = []
    for field_name, field_value in fields.items():
        normalized_value = normalize_text(field_value)
        if not normalized_value:
            continue
        for keyword in keywords:
            normalized_keyword = normalize_text(keyword)
            if normalized_keyword and normalized_keyword in normalized_value:
                matches.append(
                    KeywordMatch(
                        search_keyword=keyword,
                        matched_keyword=keyword,
                        matched_field=field_name,
                        evidence=field_value or "",
                    )
                )
    return matches

