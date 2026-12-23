from __future__ import annotations

import pytest
from app.integrations.population_exact_age import ExactAgeRow
from app.schemas import BusinessRecord
from app.services.region_codes import (
    RegionCodeError,
    business_matches_region,
    mois_sigungu_code_from_semas_code,
    resolve_region_code_mapping,
    semas_signgu_code_from_administrative_code,
    split_businesses_by_region,
)


class FakeStore:
    def __init__(self, rows: list[ExactAgeRow] | None):
        self._rows = rows

    def load_latest_complete(self):
        if self._rows is None:
            return None
        return type("Snapshot", (), {"rows": self._rows})()


def _exact_row(
    code: str,
    *,
    sido: str,
    sigungu: str,
    dong: str,
) -> ExactAgeRow:
    return ExactAgeRow(
        administrative_code=code,
        base_month="202605",
        sido_name=sido,
        sigungu_name=sigungu,
        dong_name=dong,
        reported_total=0,
        reported_male=0,
        reported_female=0,
        male_by_age={age: 0 for age in range(110)},
        female_by_age={age: 0 for age in range(110)},
        male_110_plus=0,
        female_110_plus=0,
    )


@pytest.mark.parametrize(
    ("sido", "sigungu", "admin_code", "expected_semas"),
    [
        ("경상북도", "경산시", "4729025000", "47290"),
        ("경상북도", "경주시", "4713025000", "47130"),
        ("대구광역시", "달서구", "2729051500", "27290"),
        ("전라남도", "순천시", "4615025000", "46150"),
        ("강원특별자치도", "홍천군", "5172025000", "51720"),
        ("제주특별자치도", "제주시", "5011025300", "50110"),
        ("세종특별자치시", "세종특별자치시", "3611051800", "36110"),
        ("경기도", "수원시 영통구", "4111751000", "41117"),
    ],
)
def test_region_mapping_resolves_representative_semas_codes(
    sido: str,
    sigungu: str,
    admin_code: str,
    expected_semas: str,
):
    store = FakeStore([_exact_row(admin_code, sido=sido, sigungu=sigungu, dong="대표동")])

    mapping = resolve_region_code_mapping(sido, sigungu, store=store)

    assert mapping.semas_signgu_code == expected_semas
    assert mapping.mois_sigungu_administrative_code == f"{expected_semas}00000"
    assert mapping.exact_age_administrative_codes == (admin_code,)


def test_region_mapping_rejects_missing_snapshot_and_mixed_sigungu_codes():
    with pytest.raises(RegionCodeError, match="complete exact-age snapshot"):
        resolve_region_code_mapping("경상북도", "경산시", store=FakeStore(None))

    store = FakeStore(
        [
            _exact_row("4729025000", sido="경상북도", sigungu="경산시", dong="하양읍"),
            _exact_row("4713025000", sido="경상북도", sigungu="경산시", dong="오염행"),
        ]
    )
    with pytest.raises(RegionCodeError, match="여러 SEMAS signguCd"):
        resolve_region_code_mapping("경상북도", "경산시", store=store)


def test_region_code_conversion_validates_shapes():
    assert semas_signgu_code_from_administrative_code("4729025000") == "47290"
    assert mois_sigungu_code_from_semas_code("47290") == "4729000000"

    with pytest.raises(RegionCodeError, match="10자리"):
        semas_signgu_code_from_administrative_code("47290")
    with pytest.raises(RegionCodeError, match="5자리"):
        mois_sigungu_code_from_semas_code("4729000000")


def test_business_region_split_uses_raw_semas_code_and_admin_code():
    mapping = resolve_region_code_mapping(
        "경상북도",
        "경산시",
        store=FakeStore([_exact_row("4729025000", sido="경상북도", sigungu="경산시", dong="하양읍")]),
    )
    matched_by_source = BusinessRecord(
        id="a",
        name="경산상사",
        sido="경상북도",
        sigungu="경산시",
        admin_dong_code="4729051000",
        raw={"signguCd": "47290"},
    )
    mixed_by_raw_code = BusinessRecord(
        id="b",
        name="경주상사",
        sido="경상북도",
        sigungu="경산시",
        admin_dong_code="4729051000",
        raw={"signguCd": "47130"},
    )
    matched_by_names = BusinessRecord(id="c", name="경산무코드", sido="경상북도", sigungu="경산시")
    mixed_by_names = BusinessRecord(id="d", name="경주무코드", sido="경상북도", sigungu="경주시")

    assert business_matches_region(matched_by_source, mapping)
    assert not business_matches_region(mixed_by_raw_code, mapping)

    matched, mixed = split_businesses_by_region(
        [matched_by_source, mixed_by_raw_code, matched_by_names, mixed_by_names],
        mapping,
    )

    assert [item.id for item in matched] == ["a", "c"]
    assert [item.id for item in mixed] == ["b", "d"]
