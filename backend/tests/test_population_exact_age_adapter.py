from __future__ import annotations

import asyncio

import pytest
from app.core.enums import CompletenessStatus
from app.integrations.population_exact_age import (
    ExactAgeParserError,
    ExactAgePopulationClient,
    filter_rows_by_region,
    normalize_row,
    normalize_rows,
)


def _row(
    *,
    code: str = "4729025000",
    sido: str = "경상북도",
    sigungu: str = "경산시",
    dong: str = "하양읍",
    base_month: str = "202605",
) -> dict[str, int | str]:
    row: dict[str, int | str] = {
        "행정기관코드": code,
        "기준연월": base_month,
        "시도명": sido,
        "시군구명": sigungu,
        "읍면동명": dong,
        "계": 0,
        "남자": 0,
        "여자": 0,
    }
    for age in range(0, 110):
        row[f"{age}세남자"] = 0
        row[f"{age}세여자"] = 0
    row["110세이상 남자"] = 0
    row["110세이상 여자"] = 0
    values = {
        "19세남자": 19,
        "19세여자": 20,
        "20세남자": 20,
        "20세여자": 21,
        "64세남자": 64,
        "64세여자": 65,
        "65세남자": 66,
        "65세여자": 67,
        "109세남자": 109,
        "109세여자": 110,
        "110세이상 남자": 111,
        "110세이상 여자": 112,
    }
    row.update(values)
    row["남자"] = 19 + 20 + 64 + 66 + 109 + 111
    row["여자"] = 20 + 21 + 65 + 67 + 110 + 112
    row["계"] = row["남자"] + row["여자"]
    return row


def test_exact_age_parser_boundaries_and_totals():
    row = normalize_row(_row())

    assert row.male_under_20 == 19
    assert row.female_under_20 == 20
    assert row.male_20_64 == 84
    assert row.female_20_64 == 86
    assert row.male_65_plus == 286
    assert row.female_65_plus == 289
    assert row.calculated_total == row.reported_total
    assert row.validation_status == "match"


def test_exact_age_parser_accepts_commas_empty_and_110_plus():
    payload = _row()
    payload["20세남자"] = "1,234"
    payload["21세남자"] = ""
    payload["110세이상 남자"] = "2"
    payload["남자"] = 19 + 1234 + 64 + 66 + 109 + 2
    payload["계"] = payload["남자"] + payload["여자"]

    row = normalize_row(payload)

    assert row.male_20_64 == 1234 + 64
    assert row.male_65_plus == 66 + 109 + 2
    assert row.validation_status == "match"


def test_exact_age_parser_rejects_missing_required_age_column():
    payload = _row()
    payload.pop("64세남자")

    with pytest.raises(ExactAgeParserError, match="64세남자"):
        normalize_row(payload)


def test_exact_age_parser_rejects_negative_population():
    payload = _row()
    payload["65세여자"] = -1

    with pytest.raises(ExactAgeParserError, match="negative"):
        normalize_row(payload)


def test_exact_age_normalize_rows_counts_duplicates_and_errors():
    bad = _row(code="")
    result = normalize_rows([_row(), _row(), bad])

    assert len(result.rows) == 2
    assert result.duplicate_administrative_code_count == 1
    assert result.errors


def test_exact_age_five_year_groups_are_derived_from_single_ages():
    row = normalize_row(_row())
    groups = {(item.sex, item.age_group): item.population for item in row.five_year_groups()}

    assert groups[("male", "20~24")] == 20
    assert groups[("male", "60~64")] == 64
    assert groups[("female", "65~69")] == 67
    assert groups[("male", "105~109")] == 109
    assert groups[("female", "110세 이상")] == 112


def test_exact_age_region_filter_uses_exact_region_fields():
    rows = [
        normalize_row(_row(code="4729025000", sigungu="경산시", dong="하양읍")),
        normalize_row(_row(code="4713025000", sigungu="경주시", dong="감포읍")),
    ]

    filtered = filter_rows_by_region(rows, sido="경상북도", sigungu="경산시")

    assert [row.administrative_code for row in filtered] == ["4729025000"]


def test_exact_age_parser_normalizes_empty_sejong_sigungu():
    payload = _row(
        code="3611051800",
        sido="세종특별자치시",
        sigungu="",
        dong="나성동",
    )

    row = normalize_row(payload)

    assert row.sido_name == "세종특별자치시"
    assert row.sigungu_name == "세종특별자치시"


def test_exact_age_client_completeness_requires_total_count_match():
    client = ExactAgePopulationClient(service_key="dummy")

    assert (
        client.get_completeness(total_count=2, received_count=2, failure_count=0, page_count=1)
        == CompletenessStatus.COMPLETE
    )
    assert (
        client.get_completeness(total_count=2, received_count=1, failure_count=0, page_count=1)
        == CompletenessStatus.PARTIAL
    )
    assert (
        client.get_completeness(total_count=2, received_count=2, failure_count=1, page_count=1)
        == CompletenessStatus.PARTIAL
    )


def test_exact_age_client_parse_response_requires_total_count_and_data():
    client = ExactAgePopulationClient(service_key="dummy")

    assert client.parse_response({"totalCount": 1, "data": [_row()]})["total_count"] == 1
    with pytest.raises(RuntimeError, match="totalCount"):
        client.parse_response({"data": []})
    with pytest.raises(RuntimeError, match="data list"):
        client.parse_response({"totalCount": 0})


def test_exact_age_client_fetch_all_pages_collects_until_total_count():
    class FakeClient(ExactAgePopulationClient):
        async def fetch_page(self, *, page: int, per_page: int = 1000, cancellation=None):
            rows = [
                _row(code="4729025000", dong="하양읍"),
                _row(code="4729025600", dong="진량읍"),
                _row(code="4729051000", dong="중방동"),
            ]
            start = (page - 1) * per_page
            return {
                "totalCount": len(rows),
                "currentCount": len(rows[start : start + per_page]),
                "page": page,
                "perPage": per_page,
                "data": rows[start : start + per_page],
            }

    snapshot = asyncio.run(FakeClient(service_key="dummy").fetch_all_pages(per_page=2, save_raw_cache=False))

    assert snapshot.metadata.total_count == 3
    assert snapshot.metadata.received_count == 3
    assert snapshot.metadata.page_count == 2
    assert snapshot.metadata.completeness == CompletenessStatus.COMPLETE
    assert len(snapshot.rows) == 3
