from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Region(Base):
    __tablename__ = "regions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sido: Mapped[str] = mapped_column(String(80), index=True)
    sigungu: Mapped[str | None] = mapped_column(String(120), index=True)
    dong: Mapped[str | None] = mapped_column(String(120), index=True)
    admin_code: Mapped[str | None] = mapped_column(String(20), index=True)
    legal_code: Mapped[str | None] = mapped_column(String(20), index=True)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)


class CollectionRun(Base):
    __tablename__ = "collection_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sido: Mapped[str] = mapped_column(String(80))
    sigungu: Mapped[str] = mapped_column(String(120))
    mode: Mapped[str] = mapped_column(String(20), default="fixture", index=True)
    region_code: Mapped[str | None] = mapped_column(String(20), index=True)
    region_name: Mapped[str | None] = mapped_column(String(200))
    requested_keywords_json: Mapped[str] = mapped_column(Text)
    request_json: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="fixture", index=True)
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None]
    data_reference_date: Mapped[str | None] = mapped_column(String(20))
    summary_json: Mapped[str | None] = mapped_column(Text)
    error_summary: Mapped[str | None] = mapped_column(Text)

    steps: Mapped[list[CollectionRunStep]] = relationship(back_populates="run")


class CollectionRunStep(Base):
    __tablename__ = "collection_run_steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("collection_runs.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(40))
    requested_count: Mapped[int] = mapped_column(default=0)
    collected_count: Mapped[int] = mapped_column(default=0)
    saved_count: Mapped[int] = mapped_column(default=0)
    failed_count: Mapped[int] = mapped_column(default=0)
    page_count: Mapped[int] = mapped_column(default=0)
    retry_count: Mapped[int] = mapped_column(default=0)
    data_reference_date: Mapped[str | None] = mapped_column(String(20))
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None]
    error_code: Mapped[str | None] = mapped_column(String(120))
    error_message: Mapped[str | None] = mapped_column(Text)
    completeness: Mapped[str | None] = mapped_column(String(40))
    message: Mapped[str | None] = mapped_column(Text)

    run: Mapped[CollectionRun] = relationship(back_populates="steps")


class PopulationSnapshot(Base):
    __tablename__ = "population_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("collection_runs.id"), index=True)
    sido: Mapped[str] = mapped_column(String(80))
    sigungu: Mapped[str] = mapped_column(String(120))
    dong: Mapped[str] = mapped_column(String(120))
    admin_code: Mapped[str | None] = mapped_column(String(20), index=True)
    reference_month: Mapped[str | None] = mapped_column(String(20))
    male_20_64: Mapped[int] = mapped_column(Integer, default=0)
    female_20_64: Mapped[int] = mapped_column(Integer, default=0)
    male_65_plus: Mapped[int] = mapped_column(Integer, default=0)
    female_65_plus: Mapped[int] = mapped_column(Integer, default=0)
    male_total: Mapped[int] = mapped_column(Integer, default=0)
    female_total: Mapped[int] = mapped_column(Integer, default=0)
    total_population: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(40), default="POPULATION")
    completeness_status: Mapped[str] = mapped_column(String(20), default="fixture")
    population_structure_source_json: Mapped[str | None] = mapped_column(Text)
    exact_age_source_json: Mapped[str | None] = mapped_column(Text)


class PopulationByDong(Base):
    __tablename__ = "population_by_dong"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("collection_runs.id"), index=True)
    snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("population_snapshots.id"), index=True)
    sido: Mapped[str] = mapped_column(String(80))
    sigungu: Mapped[str] = mapped_column(String(120))
    dong: Mapped[str] = mapped_column(String(120), index=True)
    admin_code: Mapped[str | None] = mapped_column(String(20), index=True)
    reference_month: Mapped[str | None] = mapped_column(String(20))
    male_20_64: Mapped[int] = mapped_column(Integer, default=0)
    female_20_64: Mapped[int] = mapped_column(Integer, default=0)
    male_65_plus: Mapped[int] = mapped_column(Integer, default=0)
    female_65_plus: Mapped[int] = mapped_column(Integer, default=0)
    male_total: Mapped[int] = mapped_column(Integer, default=0)
    female_total: Mapped[int] = mapped_column(Integer, default=0)
    total_population: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(40), default="POPULATION")
    completeness_status: Mapped[str] = mapped_column(String(20), default="fixture")
    population_structure_source_json: Mapped[str | None] = mapped_column(Text)
    exact_age_source_json: Mapped[str | None] = mapped_column(Text)


class PopulationAgeDetail(Base):
    __tablename__ = "population_age_details"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("population_snapshots.id"), index=True)
    sex: Mapped[str] = mapped_column(String(10))
    age: Mapped[int] = mapped_column(Integer)
    population: Mapped[int] = mapped_column(Integer, default=0)


class PopulationSourceSnapshot(Base):
    __tablename__ = "population_source_snapshots"
    __table_args__ = (UniqueConstraint("dataset_id", "source_type", "base_month"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dataset_id: Mapped[str] = mapped_column(String(40), index=True)
    source_type: Mapped[str] = mapped_column(String(80), index=True)
    base_month: Mapped[str] = mapped_column(String(20), index=True)
    total_count: Mapped[int] = mapped_column(Integer, default=0)
    received_count: Mapped[int] = mapped_column(Integer, default=0)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    normalized_success_count: Mapped[int] = mapped_column(Integer, default=0)
    normalized_failure_count: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_administrative_code_count: Mapped[int] = mapped_column(Integer, default=0)
    missing_administrative_code_count: Mapped[int] = mapped_column(Integer, default=0)
    completeness: Mapped[str] = mapped_column(String(20), index=True)
    collected_at: Mapped[datetime] = mapped_column(default=utcnow)
    collection_started_at: Mapped[datetime | None]
    collection_completed_at: Mapped[datetime | None]
    raw_cache_path: Mapped[str | None] = mapped_column(Text)


class PopulationExactAgeRow(Base):
    __tablename__ = "population_exact_age_rows"
    __table_args__ = (UniqueConstraint("snapshot_id", "administrative_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("population_source_snapshots.id"), index=True)
    administrative_code: Mapped[str] = mapped_column(String(20), index=True)
    sido_name: Mapped[str] = mapped_column(String(80), index=True)
    sigungu_name: Mapped[str] = mapped_column(String(120), index=True)
    dong_name: Mapped[str] = mapped_column(String(120), index=True)
    base_month: Mapped[str] = mapped_column(String(20), index=True)
    reported_total: Mapped[int] = mapped_column(Integer, default=0)
    reported_male: Mapped[int] = mapped_column(Integer, default=0)
    reported_female: Mapped[int] = mapped_column(Integer, default=0)
    male_20_64: Mapped[int] = mapped_column(Integer, default=0)
    female_20_64: Mapped[int] = mapped_column(Integer, default=0)
    male_65_plus: Mapped[int] = mapped_column(Integer, default=0)
    female_65_plus: Mapped[int] = mapped_column(Integer, default=0)
    under_20_total: Mapped[int] = mapped_column(Integer, default=0)
    male_under_20: Mapped[int] = mapped_column(Integer, default=0)
    female_under_20: Mapped[int] = mapped_column(Integer, default=0)
    calculated_total: Mapped[int] = mapped_column(Integer, default=0)
    difference: Mapped[int] = mapped_column(Integer, default=0)
    difference_ratio: Mapped[float] = mapped_column(Float, default=0.0)
    validation_status: Mapped[str] = mapped_column(String(40), default="unchecked")
    raw_age_json: Mapped[str | None] = mapped_column(Text)


class PopulationAgeGroup(Base):
    __tablename__ = "population_age_groups"
    __table_args__ = (UniqueConstraint("snapshot_id", "administrative_code", "sex", "age_group"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("population_source_snapshots.id"), index=True)
    administrative_code: Mapped[str] = mapped_column(String(20), index=True)
    sex: Mapped[str] = mapped_column(String(10), index=True)
    age_group: Mapped[str] = mapped_column(String(20), index=True)
    start_age: Mapped[int] = mapped_column(Integer, default=0)
    end_age: Mapped[int | None] = mapped_column(Integer)
    population: Mapped[int] = mapped_column(Integer, default=0)


class AdministrativeRegion(Base):
    __tablename__ = "administrative_regions"
    __table_args__ = (UniqueConstraint("administrative_code", "base_month", "source_dataset_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    administrative_code: Mapped[str] = mapped_column(String(20), index=True)
    sido_name: Mapped[str] = mapped_column(String(80), index=True)
    sigungu_name: Mapped[str] = mapped_column(String(120), index=True)
    dong_name: Mapped[str] = mapped_column(String(120), index=True)
    base_month: Mapped[str] = mapped_column(String(20), index=True)
    is_active: Mapped[str] = mapped_column(String(10), default="true")
    source_dataset_id: Mapped[str] = mapped_column(String(40), index=True)


class Business(Base):
    __tablename__ = "businesses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("collection_runs.id"), index=True)
    canonical_name: Mapped[str] = mapped_column(String(240), index=True)
    branch_name: Mapped[str | None] = mapped_column(String(240))
    lot_address: Mapped[str | None] = mapped_column(String(500))
    road_address: Mapped[str | None] = mapped_column(String(500))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    sido: Mapped[str | None] = mapped_column(String(80), index=True)
    sigungu: Mapped[str | None] = mapped_column(String(120), index=True)
    admin_dong_code: Mapped[str | None] = mapped_column(String(20), index=True)
    admin_dong_name: Mapped[str | None] = mapped_column(String(120), index=True)
    legal_dong_code: Mapped[str | None] = mapped_column(String(20))
    legal_dong_name: Mapped[str | None] = mapped_column(String(120))
    category_large: Mapped[str | None] = mapped_column(String(160))
    category_medium: Mapped[str | None] = mapped_column(String(160))
    category_small: Mapped[str | None] = mapped_column(String(160))
    industry_code: Mapped[str | None] = mapped_column(String(80))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    phone: Mapped[str | None] = mapped_column(String(80))
    homepage_url: Mapped[str | None] = mapped_column(String(500))
    link_url: Mapped[str | None] = mapped_column(String(500))
    link_type: Mapped[str | None] = mapped_column(String(80))
    mapping_status: Mapped[str] = mapped_column(String(40), default="unresolved")
    duplicate_group_key: Mapped[str | None] = mapped_column(String(120), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class CollectionRunBusiness(Base):
    __tablename__ = "collection_run_businesses"
    __table_args__ = (UniqueConstraint("collection_run_id", "business_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_run_id: Mapped[int] = mapped_column(ForeignKey("collection_runs.id"), index=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    source_role: Mapped[str | None] = mapped_column(String(40))
    source_record_id: Mapped[str | None] = mapped_column(String(120), index=True)
    matched_in_run: Mapped[str] = mapped_column(String(10), default="true")
    deduplication_status: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class BusinessSource(Base):
    __tablename__ = "business_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_run_id: Mapped[int | None] = mapped_column(ForeignKey("collection_runs.id"), index=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    source: Mapped[str] = mapped_column(String(40), index=True)
    source_record_id: Mapped[str | None] = mapped_column(String(120), index=True)
    source_reference_date: Mapped[str | None] = mapped_column(String(20))
    raw_json: Mapped[str | None] = mapped_column(Text)
    collected_at: Mapped[datetime] = mapped_column(default=utcnow)


class BusinessKeyword(Base):
    __tablename__ = "business_keywords"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    search_keyword: Mapped[str] = mapped_column(String(120), index=True)
    matched_keyword: Mapped[str] = mapped_column(String(120), index=True)
    matched_field: Mapped[str] = mapped_column(String(120))
    evidence: Mapped[str | None] = mapped_column(Text)


class BusinessKeywordMatch(Base):
    __tablename__ = "business_keyword_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_run_id: Mapped[int | None] = mapped_column(ForeignKey("collection_runs.id"), index=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    search_keyword: Mapped[str | None] = mapped_column(String(120), index=True)
    matched_keyword: Mapped[str | None] = mapped_column(String(120), index=True)
    matched_field: Mapped[str | None] = mapped_column(String(120))
    evidence: Mapped[str | None] = mapped_column(Text)


class BusinessRegionMapping(Base):
    __tablename__ = "business_region_mappings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_run_id: Mapped[int | None] = mapped_column(ForeignKey("collection_runs.id"), index=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    source: Mapped[str] = mapped_column(String(40), index=True)
    admin_dong_code: Mapped[str | None] = mapped_column(String(20), index=True)
    admin_dong_name: Mapped[str | None] = mapped_column(String(120), index=True)
    legal_dong_code: Mapped[str | None] = mapped_column(String(20))
    legal_dong_name: Mapped[str | None] = mapped_column(String(120))
    mapping_status: Mapped[str] = mapped_column(String(40), default="unresolved")
    raw_json: Mapped[str | None] = mapped_column(Text)
    collected_at: Mapped[datetime] = mapped_column(default=utcnow)


class ApiCache(Base):
    __tablename__ = "api_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cache_key: Mapped[str] = mapped_column(String(300), unique=True, index=True)
    source: Mapped[str] = mapped_column(String(40), index=True)
    request_json_redacted: Mapped[str] = mapped_column(Text)
    response_json: Mapped[str] = mapped_column(Text)
    status_code: Mapped[int | None] = mapped_column(Integer)
    completeness_status: Mapped[str] = mapped_column(String(20))
    expires_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ManualBusinessEdit(Base):
    __tablename__ = "manual_business_edits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int | None] = mapped_column(ForeignKey("businesses.id"), index=True)
    operation: Mapped[str] = mapped_column(String(40))
    edit_json: Mapped[str] = mapped_column(Text)
    edited_at: Mapped[datetime] = mapped_column(default=utcnow)


class ApplicationSetting(Base):
    __tablename__ = "application_settings"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value_json: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
