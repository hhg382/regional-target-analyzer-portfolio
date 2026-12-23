from __future__ import annotations

from dataclasses import dataclass

from ..integrations.population_exact_age import ExactAgeSnapshotStore, filter_rows_by_region
from ..schemas import BusinessRecord


class RegionCodeError(ValueError):
    pass


@dataclass(frozen=True)
class RegionCodeMapping:
    sido: str
    sigungu: str
    semas_signgu_code: str
    mois_sigungu_administrative_code: str
    exact_age_administrative_codes: tuple[str, ...]
    source_dataset_id: str = "15097972"

    @property
    def ui_region_key(self) -> str:
        return f"{self.sido} {self.sigungu}".strip()


def semas_signgu_code_from_administrative_code(administrative_code: str) -> str:
    digits = "".join(ch for ch in str(administrative_code or "") if ch.isdigit())
    if len(digits) != 10:
        raise RegionCodeError("행정기관코드는 10자리 숫자여야 합니다.")
    return digits[:5]


def mois_sigungu_code_from_semas_code(semas_signgu_code: str) -> str:
    code = str(semas_signgu_code or "").strip()
    if len(code) != 5 or not code.isdigit():
        raise RegionCodeError("SEMAS signguCd는 5자리 숫자여야 합니다.")
    return f"{code}00000"


def resolve_region_code_mapping(
    sido: str,
    sigungu: str,
    *,
    store: ExactAgeSnapshotStore | None = None,
) -> RegionCodeMapping:
    snapshot = (store or ExactAgeSnapshotStore()).load_latest_complete()
    if snapshot is None:
        raise RegionCodeError("complete exact-age snapshot이 없어 지역 코드를 확인할 수 없습니다.")
    rows = filter_rows_by_region(snapshot.rows, sido=sido, sigungu=sigungu)
    if not rows:
        raise RegionCodeError(f"exact-age catalog에서 지역을 찾지 못했습니다: {sido} {sigungu}")
    codes = tuple(sorted({row.administrative_code for row in rows}))
    signgu_codes = {semas_signgu_code_from_administrative_code(code) for code in codes}
    if len(signgu_codes) != 1:
        raise RegionCodeError(
            f"하나의 시군구가 여러 SEMAS signguCd로 분리됩니다: {sido} {sigungu} {sorted(signgu_codes)}"
        )
    semas_code = next(iter(signgu_codes))
    return RegionCodeMapping(
        sido=sido,
        sigungu=sigungu,
        semas_signgu_code=semas_code,
        mois_sigungu_administrative_code=mois_sigungu_code_from_semas_code(semas_code),
        exact_age_administrative_codes=codes,
    )


def business_matches_region(business: BusinessRecord, mapping: RegionCodeMapping) -> bool:
    if business.raw.get("signguCd") and str(business.raw.get("signguCd")) != mapping.semas_signgu_code:
        return False
    if business.admin_dong_code:
        try:
            if semas_signgu_code_from_administrative_code(business.admin_dong_code) == mapping.semas_signgu_code:
                return True
        except RegionCodeError:
            pass
    return business.sido == mapping.sido and business.sigungu == mapping.sigungu


def split_businesses_by_region(
    businesses: list[BusinessRecord],
    mapping: RegionCodeMapping,
) -> tuple[list[BusinessRecord], list[BusinessRecord]]:
    matched: list[BusinessRecord] = []
    mixed: list[BusinessRecord] = []
    for business in businesses:
        if business_matches_region(business, mapping):
            matched.append(business)
        else:
            mixed.append(business)
    return matched, mixed
