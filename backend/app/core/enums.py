from __future__ import annotations

from enum import StrEnum


class CompletenessStatus(StrEnum):
    COMPLETE = "complete"
    COMPLETE_WITHIN_EXPOSED_RESULTS = "complete_within_exposed_results"
    PARTIAL = "partial"
    LIMITED = "limited"
    FAILED = "failed"
    CANCELLED = "cancelled"
    CACHED = "cached"
    FIXTURE = "fixture"


class SourceName(StrEnum):
    POPULATION = "POPULATION"
    SEMAS = "SEMAS"
    NAVER = "NAVER"
    KAKAO = "KAKAO"
    MANUAL = "MANUAL"
    FIXTURE = "FIXTURE"


class MappingStatus(StrEnum):
    CONFIRMED_BY_SOURCE = "confirmed_by_source"
    CONFIRMED_BY_KAKAO = "confirmed_by_kakao"
    INFERRED_BY_NAME = "inferred_by_name"
    UNRESOLVED = "unresolved"
    CONFLICT = "conflict"
    OUTSIDE_REQUESTED_REGION = "outside_requested_region"


class DuplicateDecision(StrEnum):
    EXACT = "exact"
    HIGH_CONFIDENCE = "high_confidence"
    POSSIBLE_DUPLICATE = "possible_duplicate"
    SEPARATE = "separate"
