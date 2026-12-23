from __future__ import annotations

import re
from typing import Any

from ...core.enums import CompletenessStatus
from ...schemas import PopulationDong, PopulationSourceProvenance
from .models import (
    ExactAgeNormalizationError,
    ExactAgeNormalizationResult,
    ExactAgeRow,
)


class ExactAgeParserError(ValueError):
    pass


BASE_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "administrative_code": (
        "행정기관코드",
        "행정동코드",
        "Administrative District_CD",
        "administrative_code",
        "admin_code",
    ),
    "base_month": ("기준연월", "통계년월", "CRTR_YM", "base_month", "reference_month"),
    "sido_name": ("시도명", "시도", "Cities And Provinces", "sido_name", "sido"),
    "sigungu_name": ("시군구명", "시군구", "Si/Gun/Gu", "sigungu_name", "sigungu"),
    "dong_name": (
        "읍면동명",
        "읍면동",
        "행정동명",
        "Eup, Myeon, Dong(Administrative District)",
        "dong_name",
        "dong",
        "eup_myeon_dong_name",
    ),
    "reported_total": ("계", "총인구수", "전체인구", "Registered Resident(Total)", "total", "total_population"),
    "reported_male": ("남자", "남자인구수", "Registered Resident(Male)", "male", "male_total"),
    "reported_female": ("여자", "여자인구수", "Registered Resident(Female)", "female", "female_total"),
}


def male_age_aliases(age: int) -> tuple[str, ...]:
    return (
        f"{age}세남자",
        f"{age}세 남자",
        f"남자{age}세",
        f"{age}-year-old, Male",
        f"{age}_male",
        f"male_{age}",
        f"male{age}",
    )


def female_age_aliases(age: int) -> tuple[str, ...]:
    return (
        f"{age}세여자",
        f"{age}세 여자",
        f"여자{age}세",
        f"{age}-year-old, Female",
        f"{age}_female",
        f"female_{age}",
        f"female{age}",
    )


MALE_110_PLUS_ALIASES = (
    "110세이상 남자",
    "110세 이상 남자",
    "남자110세이상",
    "110 years and over, Male",
    "male_110_plus",
    "male110_plus",
)
FEMALE_110_PLUS_ALIASES = (
    "110세이상 여자",
    "110세 이상 여자",
    "여자110세이상",
    "110 years and over, Female",
    "female_110_plus",
    "female110_plus",
)


def normalize_reference_month(value: Any) -> str:
    text = str(value or "").strip()
    digits = re.sub(r"\D", "", text)
    if len(digits) >= 6:
        return digits[:6]
    return text


def parse_population_number(value: Any, *, field_name: str) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        raise ExactAgeParserError(f"{field_name}: boolean value is not valid population")
    if isinstance(value, int):
        number = value
    elif isinstance(value, float):
        number = int(value)
    else:
        text = str(value).replace(",", "").strip()
        if text in {"", "-", "null", "None"}:
            return 0
        number = int(float(text))
    if number < 0:
        raise ExactAgeParserError(f"{field_name}: negative population is invalid")
    return number


def _first_value(row: dict[str, Any], aliases: tuple[str, ...], *, required: bool = True) -> Any:
    for alias in aliases:
        if alias in row:
            return row[alias]
    if required:
        raise ExactAgeParserError(f"required field missing: {aliases[0]}")
    return None


def _first_text(row: dict[str, Any], field: str) -> str:
    value = _first_value(row, BASE_FIELD_ALIASES[field])
    text = str(value or "").strip()
    if not text:
        raise ExactAgeParserError(f"required field empty: {BASE_FIELD_ALIASES[field][0]}")
    return text


def _first_optional_text(row: dict[str, Any], field: str) -> str:
    for alias in BASE_FIELD_ALIASES[field]:
        if alias in row:
            return str(row[alias] or "").strip()
    return ""


def _first_number(row: dict[str, Any], field: str) -> int:
    return parse_population_number(
        _first_value(row, BASE_FIELD_ALIASES[field]),
        field_name=BASE_FIELD_ALIASES[field][0],
    )


def normalize_row(row: dict[str, Any]) -> ExactAgeRow:
    administrative_code = _first_text(row, "administrative_code")
    administrative_code = re.sub(r"\D", "", administrative_code)
    if len(administrative_code) != 10:
        raise ExactAgeParserError("행정기관코드는 10자리 숫자여야 합니다.")

    base_month = normalize_reference_month(_first_text(row, "base_month"))
    if len(base_month) != 6 or not base_month.isdigit():
        raise ExactAgeParserError("기준연월은 YYYYMM 형식이어야 합니다.")

    male_by_age: dict[int, int] = {}
    female_by_age: dict[int, int] = {}
    for age in range(0, 110):
        male_by_age[age] = parse_population_number(
            _first_value(row, male_age_aliases(age)),
            field_name=f"{age}세남자",
        )
        female_by_age[age] = parse_population_number(
            _first_value(row, female_age_aliases(age)),
            field_name=f"{age}세여자",
        )

    sido_name = _first_text(row, "sido_name")
    sigungu_name = _first_optional_text(row, "sigungu_name")
    if not sigungu_name and sido_name == "세종특별자치시":
        sigungu_name = sido_name
    if not sigungu_name:
        raise ExactAgeParserError("required field empty: 시군구명")

    return ExactAgeRow(
        administrative_code=administrative_code,
        base_month=base_month,
        sido_name=sido_name,
        sigungu_name=sigungu_name,
        dong_name=_first_text(row, "dong_name"),
        reported_total=_first_number(row, "reported_total"),
        reported_male=_first_number(row, "reported_male"),
        reported_female=_first_number(row, "reported_female"),
        male_by_age=male_by_age,
        female_by_age=female_by_age,
        male_110_plus=parse_population_number(
            _first_value(row, MALE_110_PLUS_ALIASES),
            field_name="110세이상 남자",
        ),
        female_110_plus=parse_population_number(
            _first_value(row, FEMALE_110_PLUS_ALIASES),
            field_name="110세이상 여자",
        ),
        raw=row,
    )


def normalize_rows(rows: list[dict[str, Any]]) -> ExactAgeNormalizationResult:
    normalized: list[ExactAgeRow] = []
    errors: list[ExactAgeNormalizationError] = []
    seen_codes: set[str] = set()
    duplicate_count = 0
    missing_code_count = 0
    for index, row in enumerate(rows):
        raw_code = row.get("행정기관코드") or row.get("administrative_code") or row.get("admin_code")
        try:
            item = normalize_row(row)
        except ExactAgeParserError as exc:
            code = str(raw_code).strip() if raw_code else None
            if not code:
                missing_code_count += 1
            errors.append(
                ExactAgeNormalizationError(
                    row_index=index,
                    administrative_code=code,
                    message=str(exc),
                )
            )
            continue
        if item.administrative_code in seen_codes:
            duplicate_count += 1
        seen_codes.add(item.administrative_code)
        normalized.append(item)
    return ExactAgeNormalizationResult(
        rows=normalized,
        errors=errors,
        duplicate_administrative_code_count=duplicate_count,
        missing_administrative_code_count=missing_code_count,
    )


def filter_rows_by_region(
    rows: list[ExactAgeRow],
    *,
    sido: str,
    sigungu: str,
    dongs: list[str] | None = None,
) -> list[ExactAgeRow]:
    dong_filter = {dong for dong in dongs or [] if dong}
    filtered = [
        row
        for row in rows
        if row.sido_name == sido
        and row.sigungu_name == sigungu
        and (not dong_filter or row.dong_name in dong_filter)
    ]
    return sorted(filtered, key=lambda row: row.dong_name)


def rows_to_population_dongs(
    rows: list[ExactAgeRow],
    *,
    structure_source: PopulationSourceProvenance | None,
    exact_age_source: PopulationSourceProvenance | None,
    completeness_status: CompletenessStatus,
) -> list[PopulationDong]:
    population: list[PopulationDong] = []
    for row in sorted(rows, key=lambda item: item.dong_name):
        population.append(
            PopulationDong(
                sido=row.sido_name,
                sigungu=row.sigungu_name,
                dong=row.dong_name,
                admin_code=row.administrative_code,
                reference_month=row.base_month,
                male_20_64=row.male_20_64,
                female_20_64=row.female_20_64,
                male_65_plus=row.male_65_plus,
                female_65_plus=row.female_65_plus,
                male_total=row.reported_male,
                female_total=row.reported_female,
                total_population=row.reported_total,
                completeness_status=completeness_status,
                population_structure_source=structure_source,
                exact_age_source=exact_age_source,
                population_structure_dataset_id=structure_source.dataset_id
                if structure_source
                else None,
                exact_age_dataset_id=exact_age_source.dataset_id if exact_age_source else None,
                exact_age_split_available=bool(
                    exact_age_source and exact_age_source.exact_age_split_available
                ),
            )
        )
    return population
