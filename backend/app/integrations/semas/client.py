from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil
from typing import Any
from urllib.parse import unquote

import httpx

from ...config import get_settings
from ...core.enums import CompletenessStatus, MappingStatus, SourceName
from ...schemas import BusinessRecord, CollectionStepResult
from ...services.credentials import SecretStore
from ...services.keywords import match_keywords

SEMAS_STORE_LIST_IN_DONG_URL = "https://apis.data.go.kr/B553077/api/open/sdsc2/storeListInDong"


@dataclass
class PageResult:
    items: list[dict[str, Any]]
    total_count: int
    page_no: int
    num_of_rows: int


def _normalize_semas_items(items: Any) -> list[dict[str, Any]]:
    if not items:
        return []
    if isinstance(items, dict):
        item = items.get("item")
        if item is None:
            return [items]
        return _normalize_semas_items(item)
    if isinstance(items, list):
        return [item for item in items if isinstance(item, dict)]
    return []


def semas_item_to_business(item: dict[str, Any], keywords: list[str]) -> BusinessRecord | None:
    fields = {
        "상호명": item.get("bizesNm"),
        "지점명": item.get("brchNm"),
        "상권업종대분류명": item.get("indsLclsNm"),
        "상권업종중분류명": item.get("indsMclsNm"),
        "상권업종소분류명": item.get("indsSclsNm"),
        "표준산업분류명": item.get("ksicNm"),
    }
    matches = match_keywords(fields, keywords)
    if keywords and not matches:
        return None
    first_match = matches[0] if matches else None
    name = str(item.get("bizesNm") or "").strip()
    return BusinessRecord(
        id=f"SEMAS:{item.get('bizesId') or name}",
        name=name,
        branch_name=item.get("brchNm") or None,
        lot_address=item.get("lnoAdr") or None,
        road_address=item.get("rdnmAdr") or None,
        postal_code=item.get("newZipcd") or item.get("oldZipcd") or None,
        sido=item.get("ctprvnNm") or None,
        sigungu=item.get("signguNm") or None,
        admin_dong_code=item.get("adongCd") or None,
        admin_dong_name=item.get("adongNm") or None,
        legal_dong_code=item.get("ldongCd") or None,
        legal_dong_name=item.get("ldongNm") or None,
        category_large=item.get("indsLclsNm") or None,
        category_medium=item.get("indsMclsNm") or None,
        category_small=item.get("indsSclsNm") or None,
        industry_code=item.get("ksicCd") or item.get("indsSclsCd") or None,
        latitude=float(item["lat"]) if item.get("lat") not in (None, "") else None,
        longitude=float(item["lon"]) if item.get("lon") not in (None, "") else None,
        phone=item.get("telno") or None,
        sources=[SourceName.SEMAS.value],
        primary_source=SourceName.SEMAS.value,
        source_record_ids=[str(item.get("bizesId") or "")],
        collected_at=datetime.now(UTC),
        searched_keyword=first_match.search_keyword if first_match else None,
        matched_keyword=first_match.matched_keyword if first_match else None,
        matched_field=first_match.matched_field if first_match else None,
        match_evidence=first_match.evidence if first_match else None,
        mapping_status=MappingStatus.CONFIRMED_BY_SOURCE if item.get("adongCd") else MappingStatus.UNRESOLVED,
        raw=item,
    )


class SemasClient:
    def __init__(self, service_key: str | None = None):
        settings = get_settings()
        self.service_key = service_key or SecretStore().get("SEMAS_BUSINESS_SERVICE_KEY")
        self.page_size = settings.semas_page_size
        self.timeout = settings.request_timeout_seconds
        self.max_retries = settings.max_retries

    def validate_credentials(self) -> bool:
        return bool(self.service_key)

    def get_source_metadata(self) -> dict[str, str]:
        return {
            "source": SourceName.SEMAS.value,
            "credential": "SEMAS_BUSINESS_SERVICE_KEY",
            "endpoint": SEMAS_STORE_LIST_IN_DONG_URL,
        }

    async def fetch_page(
        self,
        div_id: str,
        key: str,
        page_no: int,
        *,
        cancellation: Any = None,
    ) -> PageResult:
        _check_cancelled(cancellation)
        if not self.service_key:
            return PageResult([], 0, page_no, self.page_size)
        params = {
            "serviceKey": unquote(self.service_key),
            "divId": div_id,
            "key": key,
            "pageNo": page_no,
            "numOfRows": self.page_size,
            "type": "json",
        }
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            _check_cancelled(cancellation)
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.get(SEMAS_STORE_LIST_IN_DONG_URL, params=params)
                    response.raise_for_status()
                _check_cancelled(cancellation)
                payload = response.json()
                body = payload.get("body") or payload.get("response", {}).get("body") or {}
                items = body.get("items") or []
                return PageResult(
                    items=_normalize_semas_items(items),
                    total_count=int(body.get("totalCount") or 0),
                    page_no=page_no,
                    num_of_rows=int(body.get("numOfRows") or self.page_size),
                )
            except Exception as exc:  # pragma: no cover - exercised via tests with fake subclass
                last_error = exc
                _check_cancelled(cancellation)
                await asyncio.sleep(0.25 * (2**attempt))
                _check_cancelled(cancellation)
        raise RuntimeError(f"SEMAS page {page_no} failed") from last_error

    async def fetch_all(
        self,
        div_id: str,
        key: str,
        keywords: list[str],
        *,
        cancellation: Any = None,
    ) -> tuple[list[BusinessRecord], CollectionStepResult]:
        _check_cancelled(cancellation)
        if not self.service_key:
            return [], CollectionStepResult(
                name="소상공인 상가정보",
                source=SourceName.SEMAS.value,
                status=CompletenessStatus.FAILED,
                error_code="MISSING_KEY",
                error_message="SEMAS_BUSINESS_SERVICE_KEY가 설정되지 않았습니다.",
                message="live SEMAS 수집에는 SEMAS_BUSINESS_SERVICE_KEY가 필요합니다.",
            )
        collected: list[dict[str, Any]] = []
        failed_count = 0
        retry_count = 0
        first_page = await self.fetch_page(div_id, key, 1, cancellation=cancellation)
        _check_cancelled(cancellation)
        collected.extend(first_page.items)
        total_count = first_page.total_count
        expected_pages = ceil(total_count / self.page_size) if total_count else 1
        for page_no in range(2, expected_pages + 1):
            _check_cancelled(cancellation)
            try:
                page = await self.fetch_page(div_id, key, page_no, cancellation=cancellation)
                _check_cancelled(cancellation)
                collected.extend(page.items)
            except Exception:
                failed_count += 1
                retry_count += self.max_retries
        _check_cancelled(cancellation)
        businesses = [
            business
            for item in collected
            if (business := semas_item_to_business(item, keywords)) is not None
        ]
        status = CompletenessStatus.COMPLETE
        if failed_count or len(collected) < total_count:
            status = CompletenessStatus.PARTIAL if collected else CompletenessStatus.FAILED
        return businesses, CollectionStepResult(
            name="소상공인 상가정보",
            source=SourceName.SEMAS.value,
            status=status,
            requested_count=total_count,
            collected_count=len(collected),
            failed_count=failed_count,
            page_count=expected_pages,
            retry_count=retry_count,
        )


def _check_cancelled(cancellation: Any) -> None:
    if cancellation is not None:
        cancellation.raise_if_cancelled()
