from __future__ import annotations

from ..core.enums import MappingStatus
from ..integrations.kakao.client import KakaoAdminRegion
from ..schemas import BusinessRecord


def apply_kakao_region(business: BusinessRecord, region: KakaoAdminRegion | None) -> BusinessRecord:
    if region is None:
        if not business.admin_dong_name:
            business.admin_dong_name = "행정동 미확정"
            business.mapping_status = MappingStatus.UNRESOLVED
        return business
    if business.admin_dong_code and business.admin_dong_code != region.code:
        business.raw["source_admin_dong_code"] = business.admin_dong_code
        business.raw["kakao_admin_dong_code"] = region.code
        business.raw["kakao_admin_dong_name"] = region.dong
        business.mapping_status = MappingStatus.CONFLICT
        return business
    business.admin_dong_code = business.admin_dong_code or region.code
    business.admin_dong_name = business.admin_dong_name or region.dong
    business.sido = business.sido or region.sido
    business.sigungu = business.sigungu or region.sigungu
    business.mapping_status = (
        MappingStatus.CONFIRMED_BY_SOURCE
        if business.raw.get("source") == "SEMAS" and business.admin_dong_code
        else MappingStatus.CONFIRMED_BY_KAKAO
    )
    return business

