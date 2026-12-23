from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from ...config import get_settings
from ...services.credentials import SecretStore

KAKAO_COORD2REGION_URL = "https://dapi.kakao.com/v2/local/geo/coord2regioncode.json"


@dataclass(frozen=True)
class KakaoAdminRegion:
    code: str
    sido: str
    sigungu: str
    dong: str
    address_name: str


def select_admin_region(documents: list[dict[str, Any]]) -> KakaoAdminRegion | None:
    for doc in documents:
        if doc.get("region_type") == "H":
            return KakaoAdminRegion(
                code=str(doc.get("code") or ""),
                sido=str(doc.get("region_1depth_name") or ""),
                sigungu=str(doc.get("region_2depth_name") or ""),
                dong=str(doc.get("region_3depth_name") or ""),
                address_name=str(doc.get("address_name") or ""),
            )
    return None


class KakaoClient:
    def __init__(self, rest_api_key: str | None = None):
        settings = get_settings()
        self.rest_api_key = rest_api_key or SecretStore().get("KAKAO_REST_API_KEY")
        self.timeout = settings.request_timeout_seconds

    async def coord_to_admin_region(
        self,
        longitude: float,
        latitude: float,
        *,
        cancellation: Any = None,
    ) -> KakaoAdminRegion | None:
        _check_cancelled(cancellation)
        if not self.rest_api_key:
            return None
        headers = {"Authorization": f"KakaoAK {self.rest_api_key}"}
        params = {"x": str(longitude), "y": str(latitude), "input_coord": "WGS84"}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(KAKAO_COORD2REGION_URL, headers=headers, params=params)
            response.raise_for_status()
            _check_cancelled(cancellation)
            payload = response.json()
        return select_admin_region(payload.get("documents") or [])


def _check_cancelled(cancellation: Any) -> None:
    if cancellation is not None:
        cancellation.raise_if_cancelled()
