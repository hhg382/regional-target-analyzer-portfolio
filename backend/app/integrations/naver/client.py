from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx

from ...config import get_settings
from ...core.enums import MappingStatus, SourceName
from ...schemas import BusinessRecord
from ...services.credentials import SecretStore
from ...utils.security import strip_html
from ...utils.text import compact_text

NAVER_LOCAL_URL = "https://openapi.naver.com/v1/search/local.json"


def naver_coord_to_float(value: int | str | None) -> float | None:
    if value in (None, ""):
        return None
    number = float(value)
    if abs(number) > 1000:
        return number / 10_000_000
    return number


def parse_naver_item(item: dict, query: str, dong: str | None = None) -> BusinessRecord:
    title = strip_html(item.get("title"))
    address = strip_html(item.get("address"))
    road_address = strip_html(item.get("roadAddress"))
    link = strip_html(item.get("link"))
    address_text = compact_text(" ".join(filter(None, [road_address, address])))
    confirmed_dong = dong if dong and compact_text(dong) in address_text else None
    search_url = f"https://search.naver.com/search.naver?query={quote((title + ' ' + (road_address or address)).strip())}"
    return BusinessRecord(
        id=f"NAVER:{title}:{road_address or address}",
        name=title,
        lot_address=address or None,
        road_address=road_address or None,
        category_small=strip_html(item.get("category")) or None,
        latitude=naver_coord_to_float(item.get("mapy")),
        longitude=naver_coord_to_float(item.get("mapx")),
        phone=None,
        link_url=link or search_url,
        link_type="네이버 API 링크" if link else "네이버 검색 링크",
        naver_link_url=link or search_url,
        naver_category=strip_html(item.get("category")) or None,
        sources=[SourceName.NAVER.value],
        primary_source=SourceName.NAVER.value,
        source_record_ids=[item.get("link") or title],
        collected_at=datetime.now(UTC),
        searched_keyword=query,
        matched_keyword=query.split()[-1] if query.split() else query,
        matched_field="naver_query",
        match_evidence=query,
        admin_dong_name=confirmed_dong,
        mapping_status=MappingStatus.CONFIRMED_BY_SOURCE if confirmed_dong else MappingStatus.UNRESOLVED,
        raw={
            "source": SourceName.NAVER.value,
            "requested_dong": dong,
            "naver_item": item,
            "naver_link_url": link or search_url,
            "naver_category": strip_html(item.get("category")) or None,
            "limit_reason": "Naver Local Search display<=5, start=1; no official pagination",
        },
    )


class NaverLocalClient:
    def __init__(self, client_id: str | None = None, client_secret: str | None = None):
        settings = get_settings()
        store = SecretStore()
        self.client_id = client_id or store.get("NAVER_CLIENT_ID")
        self.client_secret = client_secret or store.get("NAVER_CLIENT_SECRET")
        self.timeout = settings.request_timeout_seconds
        self.max_retries = settings.max_retries
        self.display_size = min(settings.naver_display_size, 5)
        self._cache: dict[str, list[BusinessRecord]] = {}

    async def search(
        self,
        query: str,
        dong: str | None = None,
        *,
        cancellation: Any = None,
    ) -> list[BusinessRecord]:
        _check_cancelled(cancellation)
        if not self.client_id or not self.client_secret:
            return []
        cache_key = f"{query}|dong={dong or ''}"
        if cache_key in self._cache:
            return self._cache[cache_key]
        headers = {
            "X-Naver-Client-Id": self.client_id,
            "X-Naver-Client-Secret": self.client_secret,
        }
        params = {"query": query, "display": self.display_size, "start": 1, "sort": "random"}
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            _check_cancelled(cancellation)
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.get(NAVER_LOCAL_URL, headers=headers, params=params)
                    response.raise_for_status()
                    _check_cancelled(cancellation)
                    payload = response.json()
                records = [parse_naver_item(item, query, dong) for item in payload.get("items", [])]
                self._cache[cache_key] = records
                return records
            except Exception as exc:
                last_error = exc
                _check_cancelled(cancellation)
                await asyncio.sleep(0.25 * (2**attempt))
                _check_cancelled(cancellation)
        raise RuntimeError("Naver local search failed") from last_error


def _check_cancelled(cancellation: Any) -> None:
    if cancellation is not None:
        cancellation.raise_if_cancelled()
