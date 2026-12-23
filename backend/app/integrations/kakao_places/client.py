from __future__ import annotations

import asyncio
from typing import Any

import httpx

from ...config import get_settings
from ...services.credentials import SecretStore
from .models import (
    KAKAO_PLACE_EXPOSED_LIMIT,
    KAKAO_PLACE_PAGE_SIZE,
    KAKAO_PLACE_SEARCH_URL,
    KakaoPlacePage,
    KakaoPlaceSearchResult,
)


class KakaoPlaceClient:
    def __init__(self, rest_api_key: str | None = None):
        settings = get_settings()
        self.rest_api_key = rest_api_key or SecretStore().get("KAKAO_REST_API_KEY")
        self.timeout = settings.request_timeout_seconds
        self.max_retries = settings.max_retries
        self._cache: dict[str, KakaoPlaceSearchResult] = {}

    def validate_credentials(self) -> bool:
        return bool(self.rest_api_key)

    async def search_keyword(
        self,
        query: str,
        *,
        rect: str | None = None,
        cancellation: Any = None,
    ) -> KakaoPlaceSearchResult:
        _check_cancelled(cancellation)
        cache_key = f"{query}|rect={rect or ''}"
        if cache_key in self._cache:
            return self._cache[cache_key]
        if not self.rest_api_key:
            result = KakaoPlaceSearchResult(query=query, documents=[], total_count=0, pageable_count=0, page_count=0, retry_count=0)
            self._cache[cache_key] = result
            return result

        documents: list[dict[str, Any]] = []
        total_count = 0
        pageable_count = 0
        page_count = 0
        retry_count = 0
        page = 1
        error: str | None = None
        failed = False
        while len(documents) < KAKAO_PLACE_EXPOSED_LIMIT:
            _check_cancelled(cancellation)
            try:
                page_result, retries = await self._fetch_page(
                    query,
                    page=page,
                    rect=rect,
                    cancellation=cancellation,
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                failed = True
                error = exc.__class__.__name__
                break
            retry_count += retries
            page_count += 1
            total_count = page_result.total_count
            pageable_count = page_result.pageable_count
            documents.extend(page_result.documents)
            _check_cancelled(cancellation)
            if page_result.is_end or len(documents) >= min(pageable_count, KAKAO_PLACE_EXPOSED_LIMIT):
                break
            page += 1

        result = KakaoPlaceSearchResult(
            query=query,
            documents=documents[:KAKAO_PLACE_EXPOSED_LIMIT],
            total_count=total_count,
            pageable_count=pageable_count,
            page_count=page_count,
            retry_count=retry_count,
            failed=failed,
            error=error,
        )
        self._cache[cache_key] = result
        return result

    async def _fetch_page(
        self,
        query: str,
        *,
        page: int,
        rect: str | None = None,
        cancellation: Any = None,
    ) -> tuple[KakaoPlacePage, int]:
        _check_cancelled(cancellation)
        if not self.rest_api_key:
            return KakaoPlacePage(query=query, page=page, documents=[], total_count=0, pageable_count=0, is_end=True), 0
        headers = {"Authorization": f"KakaoAK {self.rest_api_key}"}
        params: dict[str, Any] = {
            "query": query,
            "size": KAKAO_PLACE_PAGE_SIZE,
            "page": page,
        }
        if rect:
            params["rect"] = rect
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            _check_cancelled(cancellation)
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.get(KAKAO_PLACE_SEARCH_URL, headers=headers, params=params)
                    response.raise_for_status()
                    _check_cancelled(cancellation)
                    payload = response.json()
                meta = payload.get("meta") or {}
                return (
                    KakaoPlacePage(
                        query=query,
                        page=page,
                        documents=list(payload.get("documents") or []),
                        total_count=int(meta.get("total_count") or 0),
                        pageable_count=int(meta.get("pageable_count") or 0),
                        is_end=bool(meta.get("is_end")),
                    ),
                    attempt,
                )
            except Exception as exc:  # pragma: no cover - tested with fake clients
                last_error = exc
                _check_cancelled(cancellation)
                await asyncio.sleep(0.25 * (2**attempt))
                _check_cancelled(cancellation)
        raise RuntimeError(f"Kakao place search page {page} failed") from last_error


def _check_cancelled(cancellation: Any) -> None:
    if cancellation is not None:
        cancellation.raise_if_cancelled()
