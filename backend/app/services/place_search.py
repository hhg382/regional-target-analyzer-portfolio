from __future__ import annotations

from collections.abc import Iterable

from ..core.enums import MappingStatus
from ..schemas import AnalysisRequest, BusinessRecord
from ..utils.text import compact_text


def selected_dongs(request: AnalysisRequest) -> list[str]:
    return [dong for dong in request.dongs if dong]


def place_queries(request: AnalysisRequest, keywords: Iterable[str]) -> list[tuple[str, str, str]]:
    queries: list[tuple[str, str, str]] = []
    for dong in selected_dongs(request):
        for keyword in keywords:
            cleaned = keyword.strip()
            if not cleaned:
                continue
            queries.append((f"{request.sido} {request.sigungu} {dong} {cleaned}".strip(), dong, cleaned))
    return queries


def is_inside_requested_region(business: BusinessRecord, *, sido: str, sigungu: str, dong: str) -> bool:
    address = compact_text(" ".join(filter(None, [business.road_address, business.lot_address])))
    requested_sido = compact_text(sido)
    requested_sigungu = compact_text(sigungu)
    requested_dong = compact_text(dong)
    admin_dong = compact_text(business.admin_dong_name)
    if requested_sigungu and address and requested_sigungu not in address:
        return False
    if requested_sido and address and requested_sido not in address and requested_sigungu not in address:
        return False
    if requested_dong and admin_dong and requested_dong == admin_dong:
        return True
    if requested_dong and address and requested_dong not in address:
        return False
    if requested_dong and not address:
        return False
    if requested_sigungu and address and requested_sigungu not in address:
        return False
    return True


def filter_requested_region(
    businesses: list[BusinessRecord],
    *,
    sido: str,
    sigungu: str,
    dong: str,
) -> tuple[list[BusinessRecord], list[BusinessRecord]]:
    inside: list[BusinessRecord] = []
    outside: list[BusinessRecord] = []
    for business in businesses:
        if is_inside_requested_region(business, sido=sido, sigungu=sigungu, dong=dong):
            inside.append(business)
        else:
            business.mapping_status = MappingStatus.OUTSIDE_REQUESTED_REGION
            business.raw["outside_requested_region"] = True
            outside.append(business)
    return inside, outside
