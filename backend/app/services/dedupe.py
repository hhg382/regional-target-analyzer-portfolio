from __future__ import annotations

import math
from difflib import SequenceMatcher

from ..core.enums import DuplicateDecision, MappingStatus
from ..schemas import BusinessRecord
from ..utils.text import compact_text, normalize_text

SOURCE_PRIORITY = {"SEMAS": 0, "KAKAO": 1, "NAVER": 2, "MANUAL": 3}
FIELD_SOURCE_DEFAULTS = [
    "name",
    "road_address",
    "lot_address",
    "phone",
    "latitude",
    "longitude",
    "category_large",
    "category_medium",
    "category_small",
    "industry_code",
    "admin_dong_code",
    "admin_dong_name",
]


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6_371_000
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    return radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def classify_duplicate(left: BusinessRecord, right: BusinessRecord) -> DuplicateDecision:
    return _duplicate_evidence(left, right)[0]


def _duplicate_evidence(left: BusinessRecord, right: BusinessRecord) -> tuple[DuplicateDecision, str | None, str | None]:
    left_name = normalize_text(left.name)
    right_name = normalize_text(right.name)
    if not left_name or not right_name:
        return DuplicateDecision.SEPARATE, None, None
    exact_name = left_name == right_name
    similar_name = SequenceMatcher(None, left_name, right_name).ratio() >= 0.86

    left_road = compact_text(left.road_address)
    right_road = compact_text(right.road_address)
    left_lot = compact_text(left.lot_address)
    right_lot = compact_text(right.lot_address)
    same_address = bool((left_road and left_road == right_road) or (left_lot and left_lot == right_lot))
    same_phone = bool(_phone_key(left.phone) and _phone_key(left.phone) == _phone_key(right.phone))
    same_dong = bool(left.admin_dong_code and right.admin_dong_code and left.admin_dong_code == right.admin_dong_code)
    close = False
    if left.latitude and left.longitude and right.latitude and right.longitude:
        close = haversine_meters(left.latitude, left.longitude, right.latitude, right.longitude) <= 50

    if exact_name and same_address:
        return DuplicateDecision.EXACT, "very_high", "normalized_name_and_road_address_match"
    if exact_name and same_phone:
        return DuplicateDecision.EXACT, "very_high", "normalized_name_and_phone_match"
    if similar_name and same_address and close:
        return DuplicateDecision.HIGH_CONFIDENCE, "high", "similar_name_address_and_coordinate_match"
    if exact_name and close and same_dong:
        return DuplicateDecision.POSSIBLE_DUPLICATE, "possible", "normalized_name_same_dong_and_close_coordinate"
    if not exact_name:
        return DuplicateDecision.SEPARATE, None, None
    return DuplicateDecision.POSSIBLE_DUPLICATE, "possible", "normalized_name_only"


def merge_high_confidence(records: list[BusinessRecord]) -> list[BusinessRecord]:
    merged: list[BusinessRecord] = []
    for record in sorted(records, key=_record_priority):
        _ensure_merge_metadata(record)
        for existing in merged:
            decision, confidence, reason = _duplicate_evidence(existing, record)
            if decision in {DuplicateDecision.EXACT, DuplicateDecision.HIGH_CONFIDENCE}:
                _merge_sources(existing, record)
                _merge_record_fields(existing, record, confidence or "high", reason or decision.value)
                existing.raw.setdefault("merged_records", []).append(record.model_dump(mode="json"))
                break
            if decision == DuplicateDecision.POSSIBLE_DUPLICATE:
                existing.raw.setdefault("possible_duplicates", []).append(
                    {
                        "id": record.id,
                        "name": record.name,
                        "sources": record.sources,
                        "reason": reason or "possible_duplicate",
                    }
                )
        else:
            merged.append(record)
    return merged


def _merge_sources(existing: BusinessRecord, record: BusinessRecord) -> None:
    source_ids: dict[str, str] = {}
    for source, source_record_id in _source_pairs(existing):
        if source_record_id:
            source_ids.setdefault(source, source_record_id)
    for source, source_record_id in _source_pairs(record):
        if source_record_id:
            source_ids.setdefault(source, source_record_id)
    sources = sorted(set(existing.sources + record.sources), key=lambda source: (SOURCE_PRIORITY.get(source, 99), source))
    existing.sources = sources
    existing.source_record_ids = [source_ids[source] for source in sources if source in source_ids]
    existing.primary_source = sources[0] if sources else existing.primary_source
    existing.merged_source_count = len(sources)


def _source_pairs(record: BusinessRecord) -> list[tuple[str, str | None]]:
    ids = record.source_record_ids
    return [(source, ids[index] if index < len(ids) else None) for index, source in enumerate(record.sources)]


def _record_priority(record: BusinessRecord) -> tuple[int, str]:
    priority = min((SOURCE_PRIORITY.get(source, 99) for source in record.sources), default=99)
    return priority, record.name


def _ensure_merge_metadata(record: BusinessRecord) -> None:
    source = _primary_source(record)
    record.primary_source = record.primary_source or source
    record.merged_source_count = max(record.merged_source_count or 1, len(set(record.sources)) or 1)
    record.field_sources = dict(record.field_sources or {})
    for field in FIELD_SOURCE_DEFAULTS:
        if getattr(record, field, None) not in (None, "", []):
            record.field_sources.setdefault(field, source)
    if record.kakao_place_url:
        record.field_sources.setdefault("kakao_place_url", "KAKAO")
    if record.naver_link_url:
        record.field_sources.setdefault("naver_link_url", "NAVER")
    if record.kakao_category:
        record.field_sources.setdefault("kakao_category", "KAKAO")
    if record.naver_category:
        record.field_sources.setdefault("naver_category", "NAVER")
    _sync_raw_metadata(record)


def _primary_source(record: BusinessRecord) -> str:
    sources = sorted(record.sources or ["MANUAL"], key=lambda source: (SOURCE_PRIORITY.get(source, 99), source))
    return sources[0]


def _merge_record_fields(existing: BusinessRecord, record: BusinessRecord, confidence: str, reason: str) -> None:
    incoming_source = _primary_source(record)
    existing.merge_confidence = _best_confidence(existing.merge_confidence, confidence)
    existing.merge_reason = reason if not existing.merge_reason else f"{existing.merge_reason}; {reason}"
    _merge_auxiliary_fields(existing, record, incoming_source)
    _merge_name(existing, record, incoming_source)
    _merge_phone(existing, record, incoming_source)
    _merge_addresses(existing, record, incoming_source)
    _merge_coordinates(existing, record, incoming_source)
    _merge_categories(existing, record, incoming_source)
    _merge_region(existing, record, incoming_source)
    _sync_raw_metadata(existing)


def _merge_auxiliary_fields(existing: BusinessRecord, record: BusinessRecord, incoming_source: str) -> None:
    if incoming_source == "KAKAO":
        _set_field(existing, "kakao_place_url", record.kakao_place_url or record.link_url, "KAKAO", overwrite=True)
        _set_field(existing, "kakao_category", record.kakao_category or record.category_small or record.category_medium, "KAKAO", overwrite=True)
    if incoming_source == "NAVER":
        _set_field(existing, "naver_link_url", record.naver_link_url or record.link_url, "NAVER", overwrite=True)
        _set_field(existing, "naver_category", record.naver_category or record.category_small or record.category_medium, "NAVER", overwrite=True)
    if record.homepage_url and not existing.homepage_url:
        _set_field(existing, "homepage_url", record.homepage_url, incoming_source)


def _merge_name(existing: BusinessRecord, record: BusinessRecord, incoming_source: str) -> None:
    if not record.name:
        return
    if _is_more_specific_name(record.name, existing.name):
        _set_field(existing, "name", record.name, incoming_source, overwrite=True)


def _merge_phone(existing: BusinessRecord, record: BusinessRecord, incoming_source: str) -> None:
    if not _valid_phone(record.phone):
        return
    current_source = existing.field_sources.get("phone", _primary_source(existing))
    if not existing.phone or _source_preferred(incoming_source, current_source, ["KAKAO", "NAVER", "SEMAS"]):
        _set_field(existing, "phone", record.phone, incoming_source, overwrite=True)


def _merge_addresses(existing: BusinessRecord, record: BusinessRecord, incoming_source: str) -> None:
    if incoming_source == "KAKAO":
        _set_field(existing, "road_address", record.road_address, "KAKAO", overwrite=True)
        _set_field(existing, "lot_address", record.lot_address, "KAKAO", overwrite=True)
    elif incoming_source == "SEMAS":
        if not existing.road_address:
            _set_field(existing, "road_address", record.road_address, "SEMAS")
        if not existing.lot_address:
            _set_field(existing, "lot_address", record.lot_address, "SEMAS")
    elif incoming_source == "NAVER":
        if not existing.road_address:
            _set_field(existing, "road_address", record.road_address, "NAVER")
        if not existing.lot_address:
            _set_field(existing, "lot_address", record.lot_address, "NAVER")


def _merge_coordinates(existing: BusinessRecord, record: BusinessRecord, incoming_source: str) -> None:
    if record.latitude is None or record.longitude is None:
        return
    current_source = existing.field_sources.get("latitude", _primary_source(existing))
    if existing.latitude is None or _source_preferred(incoming_source, current_source, ["KAKAO", "SEMAS", "NAVER"]):
        _set_field(existing, "latitude", record.latitude, incoming_source, overwrite=True)
        _set_field(existing, "longitude", record.longitude, incoming_source, overwrite=True)


def _merge_categories(existing: BusinessRecord, record: BusinessRecord, incoming_source: str) -> None:
    if incoming_source != "SEMAS":
        return
    for field in ("category_large", "category_medium", "category_small", "industry_code"):
        if not getattr(existing, field, None):
            _set_field(existing, field, getattr(record, field, None), "SEMAS")


def _merge_region(existing: BusinessRecord, record: BusinessRecord, incoming_source: str) -> None:
    if existing.admin_dong_code and record.admin_dong_code and existing.admin_dong_code != record.admin_dong_code:
        existing.mapping_status = MappingStatus.CONFLICT
        existing.raw.setdefault("mapping_conflicts", []).append(
            {
                "field": "admin_dong_code",
                "kept": existing.admin_dong_code,
                "incoming": record.admin_dong_code,
                "incoming_source": incoming_source,
            }
        )
        return
    if not existing.admin_dong_code and record.admin_dong_code:
        _set_field(existing, "admin_dong_code", record.admin_dong_code, incoming_source)
        _set_field(existing, "admin_dong_name", record.admin_dong_name, incoming_source)
        existing.mapping_status = record.mapping_status


def _set_field(
    existing: BusinessRecord,
    field: str,
    value,
    source: str,
    *,
    overwrite: bool = False,
) -> None:
    if value in (None, "", []):
        return
    current = getattr(existing, field, None)
    if current in (None, "", []) or (overwrite and current != value):
        if current not in (None, "", []) and current != value:
            _append_unique(existing.overwritten_fields, field)
        setattr(existing, field, value)
        existing.field_sources[field] = source


def _sync_raw_metadata(record: BusinessRecord) -> None:
    record.raw["primary_source"] = record.primary_source or _primary_source(record)
    record.raw["sources"] = record.sources
    record.raw["source_record_ids"] = record.source_record_ids
    record.raw["merged_source_count"] = record.merged_source_count
    record.raw["merge_confidence"] = record.merge_confidence
    record.raw["merge_reason"] = record.merge_reason
    record.raw["overwritten_fields"] = record.overwritten_fields
    record.raw["field_sources"] = record.field_sources
    record.raw["kakao_place_url"] = record.kakao_place_url
    record.raw["naver_link_url"] = record.naver_link_url
    record.raw["kakao_category"] = record.kakao_category
    record.raw["naver_category"] = record.naver_category


def _best_confidence(current: str | None, incoming: str) -> str:
    rank = {"very_high": 3, "high": 2, "possible": 1}
    if not current or rank.get(incoming, 0) > rank.get(current, 0):
        return incoming
    return current


def _source_preferred(source: str, current: str, order: list[str]) -> bool:
    return order.index(source) < order.index(current) if source in order and current in order else False


def _is_more_specific_name(candidate: str, current: str) -> bool:
    candidate_key = normalize_text(candidate)
    current_key = normalize_text(current)
    if not candidate_key or candidate_key == current_key:
        return False
    if current_key and current_key not in candidate_key and len(candidate_key) < len(current_key):
        return False
    return len(candidate_key) > len(current_key)


def _valid_phone(value: str | None) -> bool:
    return len(_phone_key(value)) >= 7


def _phone_key(value: str | None) -> str:
    return "".join(char for char in str(value or "") if char.isdigit())


def _append_unique(values: list[str], value: str) -> None:
    if value not in values:
        values.append(value)
