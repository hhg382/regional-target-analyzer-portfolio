from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ...core.enums import CompletenessStatus

MOIS_EXACT_AGE_POPULATION_DATASET_ID = "15097972"
MOIS_EXACT_AGE_POPULATION_API_NAME = "행정안전부_지역별(행정동) 성별 연령별 주민등록 인구수_20260531"
MOIS_EXACT_AGE_BASE_URL = "https://api.odcloud.kr/api/15097972/v1"
MOIS_EXACT_AGE_OPERATION_PATH = "/uddi:59bf4bd0-a476-4acf-a416-d007b32860a1"
MOIS_EXACT_AGE_POPULATION_URL = f"{MOIS_EXACT_AGE_BASE_URL}{MOIS_EXACT_AGE_OPERATION_PATH}"
MOIS_EXACT_AGE_OPERATION = "GET /15097972/v1/uddi:59bf4bd0-a476-4acf-a416-d007b32860a1"
MOIS_EXACT_AGE_ENV_VAR = "MOIS_EXACT_AGE_SERVICE_KEY"
MOIS_LATEST_EXACT_AGE_YEAR_MONTH = "202605"
MOIS_EXACT_AGE_DEFAULT_PAGE_SIZE = 1000
MOIS_EXACT_AGE_PARAMETER_MAPPING: dict[str, str] = {
    "service_key": "serviceKey",
    "page": "page",
    "per_page": "perPage",
    "response_type": "returnType",
}


@dataclass(frozen=True)
class ExactAgeFiveYearGroup:
    administrative_code: str
    sex: str
    age_group: str
    start_age: int
    end_age: int | None
    population: int


@dataclass(frozen=True)
class ExactAgeRow:
    administrative_code: str
    base_month: str
    sido_name: str
    sigungu_name: str
    dong_name: str
    reported_total: int
    reported_male: int
    reported_female: int
    male_by_age: dict[int, int]
    female_by_age: dict[int, int]
    male_110_plus: int
    female_110_plus: int
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def male_under_20(self) -> int:
        return sum(self.male_by_age.get(age, 0) for age in range(0, 20))

    @property
    def female_under_20(self) -> int:
        return sum(self.female_by_age.get(age, 0) for age in range(0, 20))

    @property
    def under_20_total(self) -> int:
        return self.male_under_20 + self.female_under_20

    @property
    def male_20_64(self) -> int:
        return sum(self.male_by_age.get(age, 0) for age in range(20, 65))

    @property
    def female_20_64(self) -> int:
        return sum(self.female_by_age.get(age, 0) for age in range(20, 65))

    @property
    def total_20_64(self) -> int:
        return self.male_20_64 + self.female_20_64

    @property
    def male_65_plus(self) -> int:
        return sum(self.male_by_age.get(age, 0) for age in range(65, 110)) + self.male_110_plus

    @property
    def female_65_plus(self) -> int:
        return sum(self.female_by_age.get(age, 0) for age in range(65, 110)) + self.female_110_plus

    @property
    def total_65_plus(self) -> int:
        return self.male_65_plus + self.female_65_plus

    @property
    def calculated_male(self) -> int:
        return sum(self.male_by_age.values()) + self.male_110_plus

    @property
    def calculated_female(self) -> int:
        return sum(self.female_by_age.values()) + self.female_110_plus

    @property
    def calculated_total(self) -> int:
        return self.calculated_male + self.calculated_female

    @property
    def difference(self) -> int:
        return self.calculated_total - self.reported_total

    @property
    def difference_ratio(self) -> float:
        return self.difference / self.reported_total if self.reported_total else 0.0

    @property
    def validation_status(self) -> str:
        male_match = self.calculated_male == self.reported_male
        female_match = self.calculated_female == self.reported_female
        total_match = self.calculated_total == self.reported_total
        return "match" if male_match and female_match and total_match else "mismatch"

    def age_json(self) -> dict[str, Any]:
        return {
            "male_by_age": {str(age): value for age, value in sorted(self.male_by_age.items())},
            "female_by_age": {str(age): value for age, value in sorted(self.female_by_age.items())},
            "male_110_plus": self.male_110_plus,
            "female_110_plus": self.female_110_plus,
        }

    def five_year_groups(self) -> list[ExactAgeFiveYearGroup]:
        groups: list[ExactAgeFiveYearGroup] = []
        for sex, values, plus in (
            ("male", self.male_by_age, self.male_110_plus),
            ("female", self.female_by_age, self.female_110_plus),
        ):
            for start in range(0, 110, 5):
                end = min(start + 4, 109)
                groups.append(
                    ExactAgeFiveYearGroup(
                        administrative_code=self.administrative_code,
                        sex=sex,
                        age_group=f"{start}~{end}",
                        start_age=start,
                        end_age=end,
                        population=sum(values.get(age, 0) for age in range(start, end + 1)),
                    )
                )
            groups.append(
                ExactAgeFiveYearGroup(
                    administrative_code=self.administrative_code,
                    sex=sex,
                    age_group="110세 이상",
                    start_age=110,
                    end_age=None,
                    population=plus,
                )
            )
        return groups


@dataclass(frozen=True)
class ExactAgeNormalizationError:
    row_index: int
    administrative_code: str | None
    message: str


@dataclass(frozen=True)
class ExactAgeNormalizationResult:
    rows: list[ExactAgeRow]
    errors: list[ExactAgeNormalizationError]
    duplicate_administrative_code_count: int
    missing_administrative_code_count: int


@dataclass(frozen=True)
class ExactAgeSnapshotMetadata:
    dataset_id: str
    source_type: str
    base_month: str
    total_count: int
    received_count: int
    page_count: int
    normalized_success_count: int
    normalized_failure_count: int
    duplicate_administrative_code_count: int
    missing_administrative_code_count: int
    collection_started_at: datetime
    collection_completed_at: datetime
    raw_cache_path: str | None
    completeness: CompletenessStatus

    @property
    def collected_at(self) -> datetime:
        return self.collection_completed_at


@dataclass(frozen=True)
class ExactAgeSnapshot:
    metadata: ExactAgeSnapshotMetadata
    rows: list[ExactAgeRow]
    raw_rows: list[dict[str, Any]] = field(default_factory=list)

    @property
    def is_complete(self) -> bool:
        return self.metadata.completeness == CompletenessStatus.COMPLETE


def utcnow() -> datetime:
    return datetime.now(UTC)
