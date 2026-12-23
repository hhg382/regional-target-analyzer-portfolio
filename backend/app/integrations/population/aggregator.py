from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from ...core.enums import CompletenessStatus
from ...schemas import PopulationDong
from ...utils.text import parse_int

MALE_ALIASES = ("남자", "남성", "male", "m")
FEMALE_ALIASES = ("여자", "여성", "female", "f")


@dataclass
class PopulationValidation:
    provided_total: int | None
    summed_total: int
    difference: int
    difference_ratio: float
    status: str


@dataclass
class ExactAgeTotalsValidation:
    male_under_20: int
    female_under_20: int
    male_20_64: int
    female_20_64: int
    male_65_plus: int
    female_65_plus: int
    male_total: int
    female_total: int
    total_population: int
    male_difference: int
    female_difference: int
    total_difference: int
    status: str


class ExactAgeSourceError(ValueError):
    pass


DECADE_AGE_COLUMN_PATTERN = re.compile(r"^(male|feml)\d{1,3}AgeNmprCnt$")


def is_summary_row(row: dict[str, Any]) -> bool:
    dong = str(
        row.get("읍면동")
        or row.get("읍면동명")
        or row.get("행정동명")
        or row.get("dong")
        or row.get("dong_name")
        or ""
    ).strip()
    tong = str(row.get("통") or row.get("tong") or "").strip()
    ban = str(row.get("반") or row.get("ban") or "").strip()
    if not dong or dong in {"전국", "합계", "소계", "계"}:
        return True
    if tong in {"계", "합계"} or ban in {"계", "합계"}:
        return True
    return False


def row_key(row: dict[str, Any]) -> tuple[str, str, str, str | None]:
    sido = str(row.get("시도") or row.get("시도명") or row.get("sido") or "").strip()
    sigungu = str(row.get("시군구") or row.get("시군구명") or row.get("sigungu") or "").strip()
    dong = str(
        row.get("읍면동")
        or row.get("읍면동명")
        or row.get("행정동명")
        or row.get("dong")
        or row.get("dong_name")
        or ""
    ).strip()
    code = row.get("행정기관코드") or row.get("행정동코드") or row.get("admin_code")
    return sido, sigungu, dong, str(code).strip() if code else None


def age_keys(sex_aliases: tuple[str, ...], age: int) -> list[str]:
    keys: list[str] = []
    for alias in sex_aliases:
        keys.extend(
            [
                f"{alias}{age}세",
                f"{age}세{alias}",
                f"만{age}세{alias}",
                f"만{age}세 {alias}",
                f"{age}-year-old, {alias}",
                f"{alias}_{age}",
                f"{alias}{age}",
            ]
        )
    return keys


def age_plus_keys(sex_aliases: tuple[str, ...], age: int) -> list[str]:
    keys: list[str] = []
    for alias in sex_aliases:
        keys.extend(
            [
                f"{age}세이상 {alias}",
                f"{age}세 이상 {alias}",
                f"만{age}세이상{alias}",
                f"만{age}세 이상 {alias}",
                f"{alias}{age}세이상",
                f"{alias}_{age}_plus",
                f"{alias}{age}_plus",
            ]
        )
    return keys


def get_age_value(row: dict[str, Any], sex: str, age: int) -> int:
    aliases = MALE_ALIASES if sex == "male" else FEMALE_ALIASES
    for key in age_keys(aliases, age):
        if key in row:
            return parse_int(row[key])
    return 0


def has_age_value_key(row: dict[str, Any], sex: str, age: int) -> bool:
    aliases = MALE_ALIASES if sex == "male" else FEMALE_ALIASES
    return any(key in row for key in age_keys(aliases, age))


def get_age_plus_value(row: dict[str, Any], sex: str, age: int = 100) -> int:
    aliases = MALE_ALIASES if sex == "male" else FEMALE_ALIASES
    for key in age_plus_keys(aliases, age):
        if key in row:
            return parse_int(row[key])
    return 0


def has_age_plus_key(row: dict[str, Any], sex: str, age: int = 100) -> bool:
    aliases = MALE_ALIASES if sex == "male" else FEMALE_ALIASES
    return any(key in row for key in age_plus_keys(aliases, age))


def discover_max_age(row: dict[str, Any]) -> int:
    max_age = 100
    for key in row:
        match = re.search(r"(\d{1,3})세", str(key))
        if match:
            max_age = max(max_age, int(match.group(1)))
    return max_age


def is_decade_age_bucket_row(row: dict[str, Any]) -> bool:
    return any(DECADE_AGE_COLUMN_PATTERN.match(str(key)) for key in row)


def exact_age_reference_months(rows: list[dict[str, Any]]) -> set[str]:
    return {
        normalized
        for row in rows
        if (normalized := normalize_reference_month(row.get("기준연월") or row.get("통계년월") or row.get("reference_month")))
    }


def normalize_reference_month(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    digits = re.sub(r"\D", "", text)
    if len(digits) >= 6:
        return digits[:6]
    return text


def assert_exact_age_source_rows(
    rows: list[dict[str, Any]],
    *,
    expected_reference_month: str | None = None,
) -> None:
    if not rows:
        raise ExactAgeSourceError("exact-age 원본 row가 없습니다.")
    if any(is_decade_age_bucket_row(row) for row in rows):
        raise ExactAgeSourceError("MOIS 10세 구간 OpenAPI row는 exact-age source로 사용할 수 없습니다.")

    required_checks = [
        ("male", 20),
        ("female", 20),
        ("male", 64),
        ("female", 64),
        ("male", 65),
        ("female", 65),
        ("male", 109),
        ("female", 109),
    ]
    missing: list[str] = []
    sample = rows[0]
    for sex, age in required_checks:
        if not has_age_value_key(sample, sex, age):
            missing.append(f"{sex}:{age}")
    for sex in ("male", "female"):
        if not has_age_plus_key(sample, sex, 110):
            missing.append(f"{sex}:110_plus")
    if missing:
        raise ExactAgeSourceError(f"exact-age 필수 단일 연령 컬럼이 없습니다: {', '.join(missing)}")

    months = exact_age_reference_months(rows)
    if expected_reference_month and months != {expected_reference_month}:
        raise ExactAgeSourceError(
            f"exact-age 기준연월 불일치: expected={expected_reference_month}, actual={sorted(months)}"
        )


def validate_exact_age_totals(rows: list[dict[str, Any]]) -> ExactAgeTotalsValidation:
    male_under_20 = female_under_20 = male_20_64 = female_20_64 = 0
    male_65_plus = female_65_plus = male_total = female_total = total_population = 0
    for row in rows:
        max_age = discover_max_age(row)
        male_total += parse_int(
            row.get("남자인구수") or row.get("남자") or row.get("남성전체") or row.get("male_total")
        )
        female_total += parse_int(
            row.get("여자인구수") or row.get("여자") or row.get("여성전체") or row.get("female_total")
        )
        total_population += parse_int(row.get("총인구수") or row.get("계") or row.get("전체인구") or 0)
        for age in range(0, 20):
            male_under_20 += get_age_value(row, "male", age)
            female_under_20 += get_age_value(row, "female", age)
        for age in range(20, 65):
            male_20_64 += get_age_value(row, "male", age)
            female_20_64 += get_age_value(row, "female", age)
        for age in range(65, max_age + 1):
            male_65_plus += get_age_value(row, "male", age)
            female_65_plus += get_age_value(row, "female", age)
        male_65_plus += get_age_plus_value(row, "male", max_age if max_age >= 100 else 100)
        female_65_plus += get_age_plus_value(row, "female", max_age if max_age >= 100 else 100)
    male_partition = male_under_20 + male_20_64 + male_65_plus
    female_partition = female_under_20 + female_20_64 + female_65_plus
    total_partition = male_partition + female_partition
    male_difference = male_partition - male_total
    female_difference = female_partition - female_total
    total_difference = total_partition - total_population
    return ExactAgeTotalsValidation(
        male_under_20=male_under_20,
        female_under_20=female_under_20,
        male_20_64=male_20_64,
        female_20_64=female_20_64,
        male_65_plus=male_65_plus,
        female_65_plus=female_65_plus,
        male_total=male_total,
        female_total=female_total,
        total_population=total_population,
        male_difference=male_difference,
        female_difference=female_difference,
        total_difference=total_difference,
        status="match" if male_difference == 0 and female_difference == 0 and total_difference == 0 else "mismatch",
    )


def aggregate_population_rows(rows: list[dict[str, Any]]) -> list[PopulationDong]:
    grouped: dict[tuple[str, str, str, str | None], dict[str, Any]] = defaultdict(dict)
    for row in rows:
        if is_summary_row(row):
            continue
        key = row_key(row)
        if not key[2]:
            continue
        bucket = grouped[key]
        bucket.setdefault("_rows", []).append(row)

    result: list[PopulationDong] = []
    for (sido, sigungu, dong, code), bucket in grouped.items():
        male_20_64 = female_20_64 = male_65_plus = female_65_plus = 0
        male_total = female_total = 0
        reference_month: str | None = None
        for row in bucket["_rows"]:
            reference_month = reference_month or normalize_reference_month(
                row.get("기준연월") or row.get("통계년월") or row.get("reference_month")
            )
            max_age = discover_max_age(row)
            male_total += parse_int(
                row.get("남자인구수") or row.get("남자") or row.get("남성전체") or row.get("male_total")
            )
            female_total += parse_int(
                row.get("여자인구수") or row.get("여자") or row.get("여성전체") or row.get("female_total")
            )
            for age in range(20, 65):
                male_20_64 += get_age_value(row, "male", age)
                female_20_64 += get_age_value(row, "female", age)
            for age in range(65, max_age + 1):
                male_65_plus += get_age_value(row, "male", age)
                female_65_plus += get_age_value(row, "female", age)
            male_65_plus += get_age_plus_value(row, "male", max_age if max_age >= 100 else 100)
            female_65_plus += get_age_plus_value(row, "female", max_age if max_age >= 100 else 100)
        total = parse_int(
            sum(parse_int(row.get("총인구수") or row.get("계") or row.get("전체인구") or 0) for row in bucket["_rows"])
        )
        if total == 0:
            total = male_total + female_total
        result.append(
            PopulationDong(
                sido=sido,
                sigungu=sigungu,
                dong=dong,
                admin_code=code,
                reference_month=reference_month,
                male_20_64=male_20_64,
                female_20_64=female_20_64,
                male_65_plus=male_65_plus,
                female_65_plus=female_65_plus,
                male_total=male_total,
                female_total=female_total,
                total_population=total,
                completeness_status=CompletenessStatus.COMPLETE,
            )
        )
    return sorted(result, key=lambda item: item.dong)


def validate_sigungu_total(population: list[PopulationDong], provided_total: int | None) -> PopulationValidation:
    summed = sum(row.total_population for row in population)
    if provided_total is None:
        return PopulationValidation(None, summed, 0, 0.0, "not_provided")
    difference = summed - provided_total
    ratio = abs(difference) / provided_total if provided_total else 0.0
    return PopulationValidation(
        provided_total=provided_total,
        summed_total=summed,
        difference=difference,
        difference_ratio=ratio,
        status="match" if difference == 0 else "mismatch",
    )
