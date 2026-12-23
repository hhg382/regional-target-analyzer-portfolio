from __future__ import annotations

from dataclasses import dataclass
from typing import Any

KAKAO_PLACE_SEARCH_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
KAKAO_PLACE_PAGE_SIZE = 15
KAKAO_PLACE_EXPOSED_LIMIT = 45


@dataclass(frozen=True)
class KakaoPlacePage:
    query: str
    page: int
    documents: list[dict[str, Any]]
    total_count: int
    pageable_count: int
    is_end: bool


@dataclass(frozen=True)
class KakaoPlaceSearchResult:
    query: str
    documents: list[dict[str, Any]]
    total_count: int
    pageable_count: int
    page_count: int
    retry_count: int
    failed: bool = False
    error: str | None = None

