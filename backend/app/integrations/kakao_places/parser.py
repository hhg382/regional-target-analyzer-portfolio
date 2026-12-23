from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from ...core.enums import MappingStatus, SourceName
from ...schemas import BusinessRecord
from ...utils.text import compact_text


def _float_or_none(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _confirmed_requested_dong(document: dict[str, Any], dong: str) -> str | None:
    if not dong:
        return None
    address = compact_text(
        " ".join(
            filter(
                None,
                [
                    str(document.get("road_address_name") or ""),
                    str(document.get("address_name") or ""),
                ],
            )
        )
    )
    return dong if compact_text(dong) in address else None


def kakao_document_to_business(
    document: dict[str, Any],
    *,
    query: str,
    sido: str,
    sigungu: str,
    dong: str,
    keyword: str,
) -> BusinessRecord:
    place_id = str(document.get("id") or "")
    category = str(document.get("category_name") or "").strip()
    category_parts = [part.strip() for part in category.split(">") if part.strip()]
    confirmed_dong = _confirmed_requested_dong(document, dong)
    return BusinessRecord(
        id=f"KAKAO:{place_id or document.get('place_name') or query}",
        name=str(document.get("place_name") or "").strip(),
        lot_address=str(document.get("address_name") or "").strip() or None,
        road_address=str(document.get("road_address_name") or "").strip() or None,
        sido=sido,
        sigungu=sigungu,
        admin_dong_name=confirmed_dong,
        category_large=category_parts[0] if len(category_parts) > 0 else None,
        category_medium=category_parts[1] if len(category_parts) > 1 else None,
        category_small=category_parts[-1] if category_parts else None,
        latitude=_float_or_none(document.get("y")),
        longitude=_float_or_none(document.get("x")),
        phone=str(document.get("phone") or "").strip() or None,
        link_url=str(document.get("place_url") or "").strip() or None,
        link_type="kakao",
        kakao_place_url=str(document.get("place_url") or "").strip() or None,
        kakao_category=category or None,
        sources=[SourceName.KAKAO.value],
        primary_source=SourceName.KAKAO.value,
        source_record_ids=[place_id] if place_id else [],
        collected_at=datetime.now(UTC),
        searched_keyword=query,
        matched_keyword=keyword,
        matched_field="kakao_keyword_query",
        match_evidence=query,
        mapping_status=MappingStatus.CONFIRMED_BY_SOURCE if confirmed_dong else MappingStatus.UNRESOLVED,
        raw={
            "source": SourceName.KAKAO.value,
            "requested_sido": sido,
            "requested_sigungu": sigungu,
            "requested_dong": dong,
            "query_keyword": keyword,
            "kakao_document": document,
            "category_group_code": document.get("category_group_code"),
            "category_group_name": document.get("category_group_name"),
            "distance": document.get("distance"),
            "kakao_place_url": str(document.get("place_url") or "").strip() or None,
            "kakao_category": category or None,
        },
    )
