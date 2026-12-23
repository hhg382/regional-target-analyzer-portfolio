from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil
from typing import Any
from urllib.parse import unquote

import httpx

from ...config import get_settings
from ...core.enums import SourceName
from ...schemas import PopulationSourceProvenance
from ...services.credentials import SecretStore
from ..population_exact_age import (
    MOIS_EXACT_AGE_PARAMETER_MAPPING,
    MOIS_EXACT_AGE_POPULATION_API_NAME,
    MOIS_EXACT_AGE_POPULATION_DATASET_ID,
    MOIS_EXACT_AGE_POPULATION_URL,
    MOIS_LATEST_EXACT_AGE_YEAR_MONTH,
    ExactAgePopulationClient,
    build_exact_age_source,
)

MOIS_POPULATION_DATASET_ID = "15108072"
MOIS_POPULATION_API_NAME = "행정안전부_행정동별(통반단위) 성/연령별 주민등록 인구수"
MOIS_POPULATION_URL = "https://apis.data.go.kr/1741000/admmSexdAgePpltn/selectAdmmSexdAgePpltn"
GYEONGSAN_ADMINISTRATIVE_CODE = "4729000000"
GYEONGSAN_ADMINISTRATIVE_CODE_PREFIX = "47290"
MOIS_NORMAL_RESULT_CODE = "0"
MOIS_NORMAL_RESULT_MESSAGE = "NORMAL_SERVICE"
MOIS_REQUIRED_QUERY_ERROR = "MOIS 필수 통계년월 또는 행정기관 코드가 없습니다."
MOIS_UNCONFIRMED_PARAMETER_ERROR = "MOIS Swagger 필수 파라미터 이름이 확인되지 않아 HTTP 요청을 만들 수 없습니다."
MOIS_PARAMETER_MAPPING: dict[str, str | None] = {
    "administrative_code": "admmCd",
    "statistics_from_year_month": "srchFrYm",
    "statistics_to_year_month": "srchToYm",
    "level": "lv",
    "resident_category": "regSeCd",
    "response_type": "type",
    "num_of_rows": "numOfRows",
    "page_no": "pageNo",
}
MOIS_RESIDENT_CATEGORY_LABELS = {
    "1": "전체",
    "2": "거주자",
    "3": "거주불명자",
    "4": "재외국민",
}
MOIS_LEVEL_LABELS = {
    "1": "광역시도 단위",
    "2": "시군구 단위",
    "3": "읍면동 단위",
    "4": "읍면동 통반 단위",
    "5": "단일 시도",
    "6": "단일 시군구",
    "7": "단일 읍면동",
}

__all__ = [
    "GYEONGSAN_ADMINISTRATIVE_CODE",
    "GYEONGSAN_ADMINISTRATIVE_CODE_PREFIX",
    "MOIS_EXACT_AGE_PARAMETER_MAPPING",
    "MOIS_EXACT_AGE_POPULATION_API_NAME",
    "MOIS_EXACT_AGE_POPULATION_DATASET_ID",
    "MOIS_EXACT_AGE_POPULATION_URL",
    "MOIS_LATEST_EXACT_AGE_YEAR_MONTH",
    "MOIS_LEVEL_LABELS",
    "MOIS_NORMAL_RESULT_CODE",
    "MOIS_NORMAL_RESULT_MESSAGE",
    "MOIS_PARAMETER_MAPPING",
    "MOIS_POPULATION_API_NAME",
    "MOIS_POPULATION_DATASET_ID",
    "MOIS_POPULATION_URL",
    "MOIS_REQUIRED_QUERY_ERROR",
    "MOIS_RESIDENT_CATEGORY_LABELS",
    "MOIS_UNCONFIRMED_PARAMETER_ERROR",
    "PopulationClient",
    "PopulationQuery",
    "PopulationSourceMetadata",
    "build_exact_age_source",
    "build_population_structure_source",
]
@dataclass(frozen=True)
class PopulationSourceMetadata:
    source: str
    credential: str
    api_name: str


@dataclass(frozen=True)
class PopulationQuery:
    administrative_code: str
    statistics_from_year_month: str
    page_no: int
    num_of_rows: int
    statistics_to_year_month: str | None = None
    level: str = "3"
    resident_category: str = "1"
    response_type: str = "json"

    @property
    def to_year_month(self) -> str:
        return self.statistics_to_year_month or self.statistics_from_year_month

    def validate(self) -> None:
        if not self.statistics_from_year_month.strip() or not self.administrative_code.strip():
            raise ValueError(MOIS_REQUIRED_QUERY_ERROR)
        if not self.administrative_code.isdigit() or len(self.administrative_code) != 10:
            raise ValueError("MOIS 행정기관 코드는 10자리 숫자여야 합니다.")
        _validate_year_month(self.statistics_from_year_month)
        _validate_year_month(self.to_year_month)
        if _month_index(self.to_year_month) - _month_index(self.statistics_from_year_month) not in {0, 1, 2}:
            raise ValueError("MOIS 조회 기간은 최대 3개월이며 종료년월은 시작년월보다 빠를 수 없습니다.")
        if self.page_no < 1:
            raise ValueError("MOIS page_no는 1 이상이어야 합니다.")
        if self.num_of_rows < 1 or self.num_of_rows > 100:
            raise ValueError("MOIS num_of_rows는 1~100이어야 합니다.")
        if self.level not in MOIS_LEVEL_LABELS:
            raise ValueError("MOIS lv는 1~7이어야 합니다.")
        if self.resident_category not in MOIS_RESIDENT_CATEGORY_LABELS:
            raise ValueError("MOIS regSeCd는 1~4이어야 합니다.")
        if self.response_type.lower() not in {"json", "xml"}:
            raise ValueError("MOIS type은 json 또는 xml이어야 합니다.")


class PopulationClient:
    def __init__(self, service_key: str | None = None):
        settings = get_settings()
        self.service_key = service_key or SecretStore().get("MOIS_POPULATION_SERVICE_KEY")
        self.timeout = settings.request_timeout_seconds
        self.max_retries = settings.max_retries

    def validate_credentials(self) -> bool:
        return bool(self.service_key)

    def get_source_metadata(self) -> PopulationSourceMetadata:
        return PopulationSourceMetadata(
            source=SourceName.POPULATION.value,
            credential="MOIS_POPULATION_SERVICE_KEY",
            api_name=MOIS_POPULATION_API_NAME,
        )

    def build_request_params(self, query: PopulationQuery) -> dict[str, str | int]:
        query.validate()
        missing = [field for field, parameter in MOIS_PARAMETER_MAPPING.items() if not parameter]
        if missing:
            fields = ", ".join(missing)
            raise RuntimeError(f"{MOIS_UNCONFIRMED_PARAMETER_ERROR}: {fields}")
        return {
            MOIS_PARAMETER_MAPPING["administrative_code"]: query.administrative_code,
            MOIS_PARAMETER_MAPPING["statistics_from_year_month"]: query.statistics_from_year_month,
            MOIS_PARAMETER_MAPPING["statistics_to_year_month"]: query.to_year_month,
            MOIS_PARAMETER_MAPPING["level"]: query.level,
            MOIS_PARAMETER_MAPPING["resident_category"]: query.resident_category,
            MOIS_PARAMETER_MAPPING["response_type"]: query.response_type,
            MOIS_PARAMETER_MAPPING["num_of_rows"]: query.num_of_rows,
            MOIS_PARAMETER_MAPPING["page_no"]: query.page_no,
        }

    async def fetch_decade_age_page(
        self,
        query: PopulationQuery,
        *,
        cancellation: Any = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        _check_cancelled(cancellation)
        if not self.service_key:
            raise RuntimeError("MOIS_POPULATION_SERVICE_KEY가 설정되지 않았습니다.")
        params = {"serviceKey": unquote(self.service_key), **self.build_request_params(query)}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(MOIS_POPULATION_URL, params=params)
            response.raise_for_status()
            _check_cancelled(cancellation)
            payload = response.json()
        head, items = _extract_mois_response(payload)
        result_code = str(head.get("resultCode") or "")
        if result_code != MOIS_NORMAL_RESULT_CODE:
            message = head.get("resultMsg") or result_code or "MOIS_ERROR"
            raise RuntimeError(f"MOIS request failed: {result_code} {message}")
        result_message = str(head.get("resultMsg") or "")
        if result_message and result_message != MOIS_NORMAL_RESULT_MESSAGE:
            raise RuntimeError(f"MOIS response message mismatch: {result_message}")
        if not items:
            raise RuntimeError("MOIS response schema mismatch: Response.items.item missing")
        return head, items

    async def fetch_decade_age_all_pages(
        self,
        query: PopulationQuery,
        *,
        cancellation: Any = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, int]]:
        _check_cancelled(cancellation)
        first_query = PopulationQuery(
            administrative_code=query.administrative_code,
            statistics_from_year_month=query.statistics_from_year_month,
            statistics_to_year_month=query.statistics_to_year_month,
            page_no=1,
            num_of_rows=query.num_of_rows,
            level=query.level,
            resident_category=query.resident_category,
            response_type=query.response_type,
        )
        first_head, rows = await self.fetch_decade_age_page(first_query, cancellation=cancellation)
        total_count = int(first_head.get("totalCount") or len(rows))
        page_count = ceil(total_count / query.num_of_rows) if total_count else 1
        for page_no in range(2, page_count + 1):
            _check_cancelled(cancellation)
            _, page_rows = await self.fetch_decade_age_page(
                PopulationQuery(
                    administrative_code=query.administrative_code,
                    statistics_from_year_month=query.statistics_from_year_month,
                    statistics_to_year_month=query.statistics_to_year_month,
                    page_no=page_no,
                    num_of_rows=query.num_of_rows,
                    level=query.level,
                    resident_category=query.resident_category,
                    response_type=query.response_type,
                ),
                cancellation=cancellation,
            )
            rows.extend(page_rows)
        return first_head, rows, {
            "total_count": total_count,
            "collected_count": len(rows),
            "page_count": page_count,
        }

    async def fetch_gyeongsan_exact_age_rows(
        self,
        *,
        page_size: int = 1000,
        cancellation: Any = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        snapshot = await ExactAgePopulationClient().fetch_all_pages(
            per_page=page_size,
            cancellation=cancellation,
        )

        filtered = [
            row.raw
            for row in snapshot.rows
            if row.administrative_code.startswith(GYEONGSAN_ADMINISTRATIVE_CODE_PREFIX)
        ]
        return filtered, {
            "api_name": MOIS_EXACT_AGE_POPULATION_API_NAME,
            "endpoint": MOIS_EXACT_AGE_POPULATION_URL,
            "statistics_year_month": snapshot.metadata.base_month,
            "raw_total_count": snapshot.metadata.total_count,
            "raw_row_count": snapshot.metadata.received_count,
            "gyeongsan_row_count": len(filtered),
            "page_count": snapshot.metadata.page_count,
            "parameter_names": list(MOIS_EXACT_AGE_PARAMETER_MAPPING.values()),
        }


def build_population_structure_source(
    *,
    base_date: str = MOIS_LATEST_EXACT_AGE_YEAR_MONTH,
    collected_at: datetime | None = None,
    data_mode: str = "live",
    resident_category: str = "1",
    region_code: str = GYEONGSAN_ADMINISTRATIVE_CODE,
) -> PopulationSourceProvenance:
    return PopulationSourceProvenance(
        source_id=f"data.go.kr:{MOIS_POPULATION_DATASET_ID}:admmSexdAgePpltn",
        source_name=MOIS_POPULATION_API_NAME,
        source_type="open_api",
        dataset_id=MOIS_POPULATION_DATASET_ID,
        base_date=base_date,
        collected_at=collected_at or datetime.now(UTC),
        data_mode=data_mode,
        exact_age_split_available=False,
        resident_category=resident_category,
        region_code=region_code,
    )


def _validate_year_month(value: str) -> None:
    if len(value) != 6 or not value.isdigit():
        raise ValueError("MOIS 통계년월은 YYYYMM 형식이어야 합니다.")
    month = int(value[4:6])
    if month < 1 or month > 12:
        raise ValueError("MOIS 통계년월의 월은 01~12여야 합니다.")


def _month_index(value: str) -> int:
    _validate_year_month(value)
    return int(value[:4]) * 12 + int(value[4:6])


def _extract_mois_response(payload: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    response = payload.get("Response") if isinstance(payload.get("Response"), dict) else payload
    head = response.get("head") if isinstance(response.get("head"), dict) else {}
    items = response.get("items")
    if isinstance(items, dict):
        item = items.get("item")
    else:
        item = items
    if isinstance(item, list):
        rows = [row for row in item if isinstance(row, dict)]
    elif isinstance(item, dict):
        rows = [item]
    else:
        rows = []
    return head, rows


def _check_cancelled(cancellation: Any) -> None:
    if cancellation is not None:
        cancellation.raise_if_cancelled()
