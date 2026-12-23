from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, SecretStr

from ..core.enums import CompletenessStatus, MappingStatus


class ApiKeyStatus(BaseModel):
    name: str
    configured: bool
    enabled: bool = True
    masked_value: str = ""
    status: Literal["unchecked", "ok", "failed", "missing"] = "unchecked"
    message: str | None = None


class ApiConnectionStatus(BaseModel):
    configured: bool
    credential_valid: bool | None = None
    live_verified: bool = False
    connection_status: Literal["unchecked", "ok", "failed", "missing"] = "unchecked"
    last_checked_at: datetime | None = None
    error_code: str | None = None
    error_message: str | None = None
    diagnosis: str | None = None
    portal_application_status: Literal["unknown", "applied", "approved", "rejected"] = "unknown"
    portal_swagger_test: Literal["not_checked", "succeeded", "failed"] = "not_checked"
    used_legacy_fallback: bool = False


class SettingsStatus(BaseModel):
    data_dir: str
    log_dir: str
    local_server: str
    kakao_allowed_origin: str
    enable_naver_search: bool = False
    keys: list[ApiKeyStatus]
    exact_age_api: ApiConnectionStatus
    population_api: ApiConnectionStatus
    semas_api: ApiConnectionStatus


class SaveSettingsRequest(BaseModel):
    mois_exact_age_service_key: SecretStr | None = None
    mois_population_service_key: SecretStr | None = None
    semas_business_service_key: SecretStr | None = None
    naver_client_id: SecretStr | None = None
    naver_client_secret: SecretStr | None = None
    kakao_javascript_key: SecretStr | None = None
    kakao_rest_api_key: SecretStr | None = None
    enabled: dict[str, bool] = Field(default_factory=dict)


class RegionItem(BaseModel):
    sido: str
    sigungu: str | None = None
    dong: str | None = None
    admin_code: str | None = None
    latitude: float | None = None
    longitude: float | None = None


class PopulationSourceProvenance(BaseModel):
    source_id: str
    source_name: str
    source_type: str
    dataset_id: str
    base_date: str | None = None
    collected_at: datetime | None = None
    data_mode: str
    exact_age_split_available: bool
    resident_category: str | None = None
    region_code: str | None = None


class PopulationDong(BaseModel):
    sido: str
    sigungu: str
    dong: str
    admin_code: str | None = None
    reference_month: str | None = None
    male_20_64: int
    female_20_64: int
    male_65_plus: int
    female_65_plus: int
    male_total: int
    female_total: int
    total_population: int
    source: str = "POPULATION"
    completeness_status: CompletenessStatus = CompletenessStatus.FIXTURE
    population_structure_source: PopulationSourceProvenance | None = None
    exact_age_source: PopulationSourceProvenance | None = None
    exact_age_split_available: bool = False
    exact_age_dataset_id: str | None = None
    population_structure_dataset_id: str | None = None

    @property
    def total_20_64(self) -> int:
        return self.male_20_64 + self.female_20_64

    @property
    def total_65_plus(self) -> int:
        return self.male_65_plus + self.female_65_plus


class BusinessRecord(BaseModel):
    id: str
    name: str
    branch_name: str | None = None
    lot_address: str | None = None
    road_address: str | None = None
    postal_code: str | None = None
    sido: str | None = None
    sigungu: str | None = None
    admin_dong_code: str | None = None
    admin_dong_name: str | None = None
    legal_dong_code: str | None = None
    legal_dong_name: str | None = None
    category_large: str | None = None
    category_medium: str | None = None
    category_small: str | None = None
    industry_code: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    phone: str | None = None
    homepage_url: str | None = None
    link_url: str | None = None
    link_type: str | None = None
    kakao_place_url: str | None = None
    naver_link_url: str | None = None
    kakao_category: str | None = None
    naver_category: str | None = None
    sources: list[str] = Field(default_factory=list)
    source_record_ids: list[str] = Field(default_factory=list)
    primary_source: str | None = None
    merged_source_count: int = 1
    merge_confidence: str | None = None
    merge_reason: str | None = None
    overwritten_fields: list[str] = Field(default_factory=list)
    field_sources: dict[str, str] = Field(default_factory=dict)
    data_reference_date: str | None = None
    collected_at: datetime | None = None
    searched_keyword: str | None = None
    matched_keyword: str | None = None
    matched_field: str | None = None
    match_evidence: str | None = None
    mapping_status: MappingStatus = MappingStatus.UNRESOLVED
    raw: dict[str, Any] = Field(default_factory=dict)


class AnalysisRequest(BaseModel):
    sido: str
    sigungu: str
    dongs: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    mode: Literal["fixture", "live"] = "fixture"
    resident_category: Literal["1", "2"] = "1"
    use_extended_keywords: bool = False
    use_cache: bool = True
    force_refresh: bool = False
    include_naver: bool = False
    include_semas: bool = True
    include_kakao: bool = True


class MapBounds(BaseModel):
    sw_lat: float
    sw_lng: float
    ne_lat: float
    ne_lng: float

    def to_kakao_rect(self) -> str:
        return f"{self.sw_lng},{self.sw_lat},{self.ne_lng},{self.ne_lat}"


class MapAreaSearchRequest(BaseModel):
    base_run_id: str | None = None
    request: AnalysisRequest
    bounds: MapBounds


class CollectionStepResult(BaseModel):
    name: str
    source: str
    status: CompletenessStatus
    requested_count: int = 0
    collected_count: int = 0
    saved_count: int = 0
    failed_count: int = 0
    page_count: int = 0
    retry_count: int = 0
    data_reference_date: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    completeness: CompletenessStatus | None = None
    message: str | None = None


class AnalysisSummary(BaseModel):
    total_population: int
    total_20_64: int
    total_65_plus: int
    senior_ratio: float
    business_count: int
    unresolved_business_count: int
    api_call_count: int
    data_reference_date: str | None
    completeness_status: CompletenessStatus


class AnalysisResult(BaseModel):
    run_id: str
    request: AnalysisRequest
    summary: AnalysisSummary
    population: list[PopulationDong]
    businesses: list[BusinessRecord]
    steps: list[CollectionStepResult]
    created_at: datetime
