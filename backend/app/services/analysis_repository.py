from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from ..core.enums import CompletenessStatus, MappingStatus
from ..database import SessionLocal
from ..models.tables import (
    Business,
    BusinessKeyword,
    BusinessKeywordMatch,
    BusinessRegionMapping,
    BusinessSource,
    CollectionRun,
    CollectionRunBusiness,
    CollectionRunStep,
    ManualBusinessEdit,
    PopulationByDong,
    PopulationSnapshot,
)
from ..schemas import (
    AnalysisRequest,
    AnalysisResult,
    AnalysisSummary,
    BusinessRecord,
    CollectionStepResult,
    PopulationDong,
    PopulationSourceProvenance,
)
from ..utils.text import compact_text

CANCELLED_RUN_STATUSES = {"cancelled", "interrupted", "running"}


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    return json.loads(value)


def _source_dump(source: PopulationSourceProvenance | None) -> str | None:
    return source.model_dump_json() if source else None


def _source_loads(value: str | None) -> PopulationSourceProvenance | None:
    payload = _json_loads(value, None)
    return PopulationSourceProvenance.model_validate(payload) if payload else None


def _exact_age_split_available(source: PopulationSourceProvenance | None) -> bool:
    return bool(source and source.exact_age_split_available)


def _business_raw(record: BusinessRecord) -> dict[str, Any]:
    raw = dict(record.raw or {})
    raw.update(
        {
            "primary_source": record.primary_source,
            "sources": record.sources,
            "source_record_ids": record.source_record_ids,
            "merged_source_count": record.merged_source_count,
            "merge_confidence": record.merge_confidence,
            "merge_reason": record.merge_reason,
            "overwritten_fields": record.overwritten_fields,
            "field_sources": record.field_sources,
            "kakao_place_url": record.kakao_place_url,
            "naver_link_url": record.naver_link_url,
            "kakao_category": record.kakao_category,
            "naver_category": record.naver_category,
        }
    )
    return raw


def _merge_fields_from_raw(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "primary_source": raw.get("primary_source"),
        "merged_source_count": raw.get("merged_source_count"),
        "merge_confidence": raw.get("merge_confidence"),
        "merge_reason": raw.get("merge_reason"),
        "overwritten_fields": raw.get("overwritten_fields") or [],
        "field_sources": raw.get("field_sources") or {},
        "kakao_place_url": raw.get("kakao_place_url"),
        "naver_link_url": raw.get("naver_link_url"),
        "kakao_category": raw.get("kakao_category"),
        "naver_category": raw.get("naver_category"),
    }


class AnalysisRepository:
    def __init__(self, session_factory: sessionmaker[Session] = SessionLocal):
        self.session_factory = session_factory

    def create_run(self, request: AnalysisRequest, *, status: str = "running") -> int:
        with self.session_factory() as session:
            run = CollectionRun(
                sido=request.sido,
                sigungu=request.sigungu,
                mode=request.mode,
                region_code=None,
                region_name=f"{request.sido} {request.sigungu}".strip(),
                requested_keywords_json=_json_dumps(request.keywords),
                request_json=request.model_dump_json(),
                status=status,
                started_at=datetime.now(UTC),
                finished_at=None,
                data_reference_date=None,
                summary_json=None,
                error_summary=None,
            )
            session.add(run)
            session.commit()
            session.refresh(run)
            return run.id

    def save_result(self, run_id: int, result: AnalysisResult, *, run_status: str) -> None:
        with self.session_factory() as session:
            run = session.get(CollectionRun, run_id)
            if run is None:
                raise KeyError(f"collection run not found: {run_id}")
            self._clear_result_rows(session, run_id)
            run.status = run_status
            run.finished_at = datetime.now(UTC)
            run.data_reference_date = result.summary.data_reference_date
            run.summary_json = result.summary.model_dump_json()
            run.request_json = result.request.model_dump_json()
            run.requested_keywords_json = _json_dumps(result.request.keywords)
            run.mode = result.request.mode
            run.error_summary = "; ".join(
                step.error_message or step.message or step.error_code or ""
                for step in result.steps
                if step.status == CompletenessStatus.FAILED
            ) or None

            for step in result.steps:
                session.add(
                    CollectionRunStep(
                        run_id=run_id,
                        name=step.name,
                        source=step.source,
                        status=step.status.value,
                        requested_count=step.requested_count,
                        collected_count=step.collected_count,
                        saved_count=step.saved_count,
                        failed_count=step.failed_count,
                        page_count=step.page_count,
                        retry_count=step.retry_count,
                        data_reference_date=step.data_reference_date,
                        started_at=result.created_at,
                        finished_at=run.finished_at,
                        error_code=step.error_code,
                        error_message=step.error_message,
                        completeness=(step.completeness or step.status).value,
                        message=step.message,
                    )
                )

            snapshot_ids: list[int] = []
            for row in result.population:
                snapshot = PopulationSnapshot(
                    run_id=run_id,
                    sido=row.sido,
                    sigungu=row.sigungu,
                    dong=row.dong,
                    admin_code=row.admin_code,
                    reference_month=row.reference_month,
                    male_20_64=row.male_20_64,
                    female_20_64=row.female_20_64,
                    male_65_plus=row.male_65_plus,
                    female_65_plus=row.female_65_plus,
                    male_total=row.male_total,
                    female_total=row.female_total,
                    total_population=row.total_population,
                    source=row.source,
                    completeness_status=row.completeness_status.value,
                    population_structure_source_json=_source_dump(row.population_structure_source),
                    exact_age_source_json=_source_dump(row.exact_age_source),
                )
                session.add(snapshot)
                session.flush()
                snapshot_ids.append(snapshot.id)
                session.add(
                    PopulationByDong(
                        run_id=run_id,
                        snapshot_id=snapshot.id,
                        sido=row.sido,
                        sigungu=row.sigungu,
                        dong=row.dong,
                        admin_code=row.admin_code,
                        reference_month=row.reference_month,
                        male_20_64=row.male_20_64,
                        female_20_64=row.female_20_64,
                        male_65_plus=row.male_65_plus,
                        female_65_plus=row.female_65_plus,
                        male_total=row.male_total,
                        female_total=row.female_total,
                        total_population=row.total_population,
                        source=row.source,
                        completeness_status=row.completeness_status.value,
                        population_structure_source_json=_source_dump(row.population_structure_source),
                        exact_age_source_json=_source_dump(row.exact_age_source),
                    )
                )

            for record in result.businesses:
                business = Business(
                    run_id=run_id,
                    canonical_name=record.name,
                    branch_name=record.branch_name,
                    lot_address=record.lot_address,
                    road_address=record.road_address,
                    postal_code=record.postal_code,
                    sido=record.sido,
                    sigungu=record.sigungu,
                    admin_dong_code=record.admin_dong_code,
                    admin_dong_name=record.admin_dong_name,
                    legal_dong_code=record.legal_dong_code,
                    legal_dong_name=record.legal_dong_name,
                    category_large=record.category_large,
                    category_medium=record.category_medium,
                    category_small=record.category_small,
                    industry_code=record.industry_code,
                    latitude=record.latitude,
                    longitude=record.longitude,
                    phone=record.phone,
                    homepage_url=record.homepage_url,
                    link_url=record.link_url,
                    link_type=record.link_type,
                    mapping_status=record.mapping_status.value,
                    duplicate_group_key=compact_text(record.name),
                    created_at=record.collected_at or result.created_at,
                    updated_at=run.finished_at,
                )
                session.add(business)
                session.flush()
                primary_source_id = record.source_record_ids[0] if record.source_record_ids else None
                session.add(
                    CollectionRunBusiness(
                        collection_run_id=run_id,
                        business_id=business.id,
                        source_role="analysis_result",
                        source_record_id=primary_source_id,
                        matched_in_run="true",
                        deduplication_status="normalized",
                        created_at=record.collected_at or result.created_at,
                    )
                )
                raw_json = _json_dumps(_business_raw(record))
                source_ids = record.source_record_ids or [None] * max(1, len(record.sources))
                for index, source in enumerate(record.sources or ["UNKNOWN"]):
                    source_record_id = source_ids[index] if index < len(source_ids) else None
                    session.add(
                        BusinessSource(
                            collection_run_id=run_id,
                            business_id=business.id,
                            source=source,
                            source_record_id=source_record_id,
                            source_reference_date=record.data_reference_date,
                            raw_json=raw_json,
                            collected_at=record.collected_at or result.created_at,
                        )
                    )
                if record.matched_keyword or record.searched_keyword:
                    session.add(
                        BusinessKeywordMatch(
                            collection_run_id=run_id,
                            business_id=business.id,
                            search_keyword=record.searched_keyword,
                            matched_keyword=record.matched_keyword,
                            matched_field=record.matched_field,
                            evidence=record.match_evidence,
                        )
                    )
                session.add(
                    BusinessRegionMapping(
                        collection_run_id=run_id,
                        business_id=business.id,
                        source="normalized",
                        admin_dong_code=record.admin_dong_code,
                        admin_dong_name=record.admin_dong_name,
                        legal_dong_code=record.legal_dong_code,
                        legal_dong_name=record.legal_dong_name,
                        mapping_status=record.mapping_status.value,
                        raw_json=_json_dumps(
                            {
                                "sido": record.sido,
                                "sigungu": record.sigungu,
                                "admin_dong_name": record.admin_dong_name,
                                "legal_dong_name": record.legal_dong_name,
                            }
                        ),
                        collected_at=record.collected_at or result.created_at,
                    )
                )
            session.commit()

    def mark_failed(self, run_id: int, request: AnalysisRequest, message: str) -> AnalysisResult:
        now = datetime.now(UTC)
        summary = AnalysisSummary(
            total_population=0,
            total_20_64=0,
            total_65_plus=0,
            senior_ratio=0,
            business_count=0,
            unresolved_business_count=0,
            api_call_count=0,
            data_reference_date=None,
            completeness_status=CompletenessStatus.FAILED,
        )
        result = AnalysisResult(
            run_id=str(run_id),
            request=request,
            summary=summary,
            population=[],
            businesses=[],
            steps=[
                CollectionStepResult(
                    name="분석 실행",
                    source="SYSTEM",
                    status=CompletenessStatus.FAILED,
                    error_code="ANALYSIS_FAILED",
                    error_message=message,
                    message=message,
                )
            ],
            created_at=now,
        )
        self.save_result(run_id, result, run_status="failed")
        return result

    def mark_cancelled(self, run_id: str | int, request: AnalysisRequest | None = None) -> None:
        self._mark_not_completed(
            run_id,
            request=request,
            status="cancelled",
            error_code="USER_CANCELLED",
            message="사용자가 분석을 취소했어요.",
        )

    def mark_stale_running_interrupted(self) -> int:
        with self.session_factory() as session:
            run_ids = [
                run_id
                for (run_id,) in session.execute(
                    select(CollectionRun.id).where(CollectionRun.status == "running")
                ).all()
            ]
        for run_id in run_ids:
            self._mark_not_completed(
                run_id,
                request=None,
                status="interrupted",
                error_code="APP_INTERRUPTED",
                message="앱이 종료되어 실행 중이던 분석을 중단했어요.",
            )
        return len(run_ids)

    def get_run_status(self, run_id: str | int) -> str | None:
        numeric_id = self._numeric_run_id(run_id)
        if numeric_id is None:
            return None
        with self.session_factory() as session:
            return session.scalar(select(CollectionRun.status).where(CollectionRun.id == numeric_id))

    def get_result(self, run_id: str | int) -> AnalysisResult | None:
        numeric_id = self._numeric_run_id(run_id)
        if numeric_id is None:
            return None
        with self.session_factory() as session:
            run = session.get(CollectionRun, numeric_id)
            if run is None:
                return None
            if run.status in CANCELLED_RUN_STATUSES:
                return None
            request_data = _json_loads(
                run.request_json,
                {
                    "sido": run.sido,
                    "sigungu": run.sigungu,
                    "keywords": _json_loads(run.requested_keywords_json, []),
                    "mode": run.mode or "fixture",
                },
            )
            request = AnalysisRequest.model_validate(request_data)
            steps = [
                CollectionStepResult(
                    name=row.name,
                    source=row.source,
                    status=CompletenessStatus(row.status),
                    requested_count=row.requested_count,
                    collected_count=row.collected_count,
                    saved_count=row.saved_count,
                    failed_count=row.failed_count,
                    page_count=row.page_count,
                    retry_count=row.retry_count,
                    data_reference_date=row.data_reference_date,
                    error_code=row.error_code,
                    error_message=row.error_message,
                    completeness=CompletenessStatus(row.completeness)
                    if row.completeness
                    else CompletenessStatus(row.status),
                    message=row.message,
                )
                for row in session.scalars(
                    select(CollectionRunStep)
                    .where(CollectionRunStep.run_id == numeric_id)
                    .order_by(CollectionRunStep.id)
                )
            ]
            population: list[PopulationDong] = []
            for row in session.scalars(
                select(PopulationByDong)
                .where(PopulationByDong.run_id == numeric_id)
                .order_by(PopulationByDong.dong)
            ):
                structure_source = _source_loads(row.population_structure_source_json)
                exact_age_source = _source_loads(row.exact_age_source_json)
                population.append(
                    PopulationDong(
                        sido=row.sido,
                        sigungu=row.sigungu,
                        dong=row.dong,
                        admin_code=row.admin_code,
                        reference_month=row.reference_month,
                        male_20_64=row.male_20_64,
                        female_20_64=row.female_20_64,
                        male_65_plus=row.male_65_plus,
                        female_65_plus=row.female_65_plus,
                        male_total=row.male_total,
                        female_total=row.female_total,
                        total_population=row.total_population,
                        source=row.source,
                        completeness_status=CompletenessStatus(row.completeness_status),
                        population_structure_source=structure_source,
                        exact_age_source=exact_age_source,
                        exact_age_split_available=_exact_age_split_available(exact_age_source),
                        exact_age_dataset_id=exact_age_source.dataset_id if exact_age_source else None,
                        population_structure_dataset_id=structure_source.dataset_id
                        if structure_source
                        else None,
                    )
                )
            businesses = self._load_businesses(session, numeric_id)
            summary_data = _json_loads(run.summary_json, None)
            summary = (
                AnalysisSummary.model_validate(summary_data)
                if summary_data
                else self._build_summary(population, businesses, steps)
            )
            return AnalysisResult(
                run_id=str(run.id),
                request=request,
                summary=summary,
                population=population,
                businesses=businesses,
                steps=steps,
                created_at=run.started_at,
            )

    def list_runs(self) -> list[dict[str, Any]]:
        with self.session_factory() as session:
            runs = session.scalars(select(CollectionRun).order_by(CollectionRun.started_at.desc())).all()
            rows: list[dict[str, Any]] = []
            for run in runs:
                steps = session.scalars(
                    select(CollectionRunStep).where(CollectionRunStep.run_id == run.id)
                ).all()
                step_by_source = {step.source: step.status for step in steps}
                business_count = session.scalar(
                    select(func.count())
                    .select_from(CollectionRunBusiness)
                    .where(CollectionRunBusiness.collection_run_id == run.id)
                )
                population_total = session.scalar(
                    select(func.coalesce(func.sum(PopulationByDong.total_population), 0)).where(
                        PopulationByDong.run_id == run.id
                    )
                )
                summary = _json_loads(run.summary_json, {})
                rows.append(
                    {
                        "run_id": str(run.id),
                        "region": run.region_name or f"{run.sido} {run.sigungu}".strip(),
                        "mode": run.mode or "fixture",
                        "status": run.status,
                        "population_status": step_by_source.get("POPULATION"),
                        "semas_status": step_by_source.get("SEMAS"),
                        "kakao_status": step_by_source.get("KAKAO"),
                        "naver_status": step_by_source.get("NAVER"),
                        "business_count": business_count or 0,
                        "population_total": population_total or 0,
                        "completeness": summary.get("completeness_status", run.status),
                        "started_at": run.started_at,
                        "completed_at": run.finished_at,
                    }
                )
            return rows

    def delete_run(self, run_id: str | int) -> bool:
        numeric_id = self._numeric_run_id(run_id)
        if numeric_id is None:
            return False
        with self.session_factory() as session:
            business_ids = [
                row[0]
                for row in session.execute(
                    select(CollectionRunBusiness.business_id).where(
                        CollectionRunBusiness.collection_run_id == numeric_id
                    )
                ).all()
            ]
            session.execute(delete(BusinessKeywordMatch).where(BusinessKeywordMatch.collection_run_id == numeric_id))
            session.execute(delete(BusinessRegionMapping).where(BusinessRegionMapping.collection_run_id == numeric_id))
            session.execute(delete(BusinessSource).where(BusinessSource.collection_run_id == numeric_id))
            session.execute(delete(CollectionRunBusiness).where(CollectionRunBusiness.collection_run_id == numeric_id))
            self._delete_orphan_businesses(session, business_ids)
            session.execute(delete(PopulationByDong).where(PopulationByDong.run_id == numeric_id))
            session.execute(delete(PopulationSnapshot).where(PopulationSnapshot.run_id == numeric_id))
            session.execute(delete(CollectionRunStep).where(CollectionRunStep.run_id == numeric_id))
            deleted = session.execute(delete(CollectionRun).where(CollectionRun.id == numeric_id)).rowcount
            session.commit()
            return bool(deleted)

    def _clear_result_rows(self, session: Session, run_id: int) -> None:
        business_ids = [
            row[0]
            for row in session.execute(
                select(CollectionRunBusiness.business_id).where(
                    CollectionRunBusiness.collection_run_id == run_id
                )
            ).all()
        ]
        session.execute(delete(BusinessKeywordMatch).where(BusinessKeywordMatch.collection_run_id == run_id))
        session.execute(delete(BusinessRegionMapping).where(BusinessRegionMapping.collection_run_id == run_id))
        session.execute(delete(BusinessSource).where(BusinessSource.collection_run_id == run_id))
        session.execute(delete(CollectionRunBusiness).where(CollectionRunBusiness.collection_run_id == run_id))
        self._delete_orphan_businesses(session, business_ids)
        session.execute(delete(PopulationByDong).where(PopulationByDong.run_id == run_id))
        session.execute(delete(PopulationSnapshot).where(PopulationSnapshot.run_id == run_id))
        session.execute(delete(CollectionRunStep).where(CollectionRunStep.run_id == run_id))

    def _mark_not_completed(
        self,
        run_id: str | int,
        *,
        request: AnalysisRequest | None,
        status: str,
        error_code: str,
        message: str,
    ) -> None:
        numeric_id = self._numeric_run_id(run_id)
        if numeric_id is None:
            return
        now = datetime.now(UTC)
        with self.session_factory() as session:
            run = session.get(CollectionRun, numeric_id)
            if run is None:
                return
            self._clear_result_rows(session, numeric_id)
            run.status = status
            run.finished_at = now
            run.data_reference_date = None
            run.summary_json = None
            run.error_summary = f"{error_code}: {message}"
            if request is not None:
                run.request_json = request.model_dump_json()
                run.requested_keywords_json = _json_dumps(request.keywords)
                run.mode = request.mode
            session.add(
                CollectionRunStep(
                    run_id=numeric_id,
                    name="분석 실행",
                    source="SYSTEM",
                    status=CompletenessStatus.CANCELLED.value,
                    requested_count=0,
                    collected_count=0,
                    saved_count=0,
                    failed_count=0,
                    page_count=0,
                    retry_count=0,
                    started_at=run.started_at,
                    finished_at=now,
                    error_code=error_code,
                    error_message=message,
                    completeness=CompletenessStatus.CANCELLED.value,
                    message=message,
                )
            )
            session.commit()

    def _load_businesses(self, session: Session, run_id: int) -> list[BusinessRecord]:
        businesses: list[BusinessRecord] = []
        query = (
            select(Business)
            .join(CollectionRunBusiness, CollectionRunBusiness.business_id == Business.id)
            .where(CollectionRunBusiness.collection_run_id == run_id)
            .order_by(Business.id)
        )
        rows = session.scalars(query).all()
        for row in rows:
            sources = session.scalars(
                select(BusinessSource)
                .where(
                    BusinessSource.business_id == row.id,
                    BusinessSource.collection_run_id == run_id,
                )
                .order_by(BusinessSource.id)
            ).all()
            keyword = session.scalars(
                select(BusinessKeywordMatch)
                .where(
                    BusinessKeywordMatch.business_id == row.id,
                    BusinessKeywordMatch.collection_run_id == run_id,
                )
                .order_by(BusinessKeywordMatch.id)
            ).first()
            raw = _json_loads(sources[0].raw_json, {}) if sources else {}
            merge_fields = _merge_fields_from_raw(raw)
            businesses.append(
                BusinessRecord(
                    id=str(row.id),
                    name=row.canonical_name,
                    branch_name=row.branch_name,
                    lot_address=row.lot_address,
                    road_address=row.road_address,
                    postal_code=row.postal_code,
                    sido=row.sido,
                    sigungu=row.sigungu,
                    admin_dong_code=row.admin_dong_code,
                    admin_dong_name=row.admin_dong_name,
                    legal_dong_code=row.legal_dong_code,
                    legal_dong_name=row.legal_dong_name,
                    category_large=row.category_large,
                    category_medium=row.category_medium,
                    category_small=row.category_small,
                    industry_code=row.industry_code,
                    latitude=row.latitude,
                    longitude=row.longitude,
                    phone=row.phone,
                    homepage_url=row.homepage_url,
                    link_url=row.link_url,
                    link_type=row.link_type,
                    kakao_place_url=merge_fields.get("kakao_place_url"),
                    naver_link_url=merge_fields.get("naver_link_url"),
                    kakao_category=merge_fields.get("kakao_category"),
                    naver_category=merge_fields.get("naver_category"),
                    sources=[source.source for source in sources],
                    source_record_ids=[
                        source.source_record_id for source in sources if source.source_record_id
                    ],
                    primary_source=merge_fields.get("primary_source"),
                    merged_source_count=int(merge_fields.get("merged_source_count") or max(1, len(sources))),
                    merge_confidence=merge_fields.get("merge_confidence"),
                    merge_reason=merge_fields.get("merge_reason"),
                    overwritten_fields=list(merge_fields.get("overwritten_fields") or []),
                    field_sources=dict(merge_fields.get("field_sources") or {}),
                    data_reference_date=sources[0].source_reference_date if sources else None,
                    collected_at=sources[0].collected_at if sources else row.created_at,
                    searched_keyword=keyword.search_keyword if keyword else None,
                    matched_keyword=keyword.matched_keyword if keyword else None,
                    matched_field=keyword.matched_field if keyword else None,
                    match_evidence=keyword.evidence if keyword else None,
                    mapping_status=MappingStatus(row.mapping_status),
                    raw=raw,
                )
            )
        return businesses

    @staticmethod
    def _delete_orphan_businesses(session: Session, business_ids: list[int]) -> None:
        for business_id in business_ids:
            relation_count = session.scalar(
                select(func.count())
                .select_from(CollectionRunBusiness)
                .where(CollectionRunBusiness.business_id == business_id)
            )
            if relation_count:
                continue
            session.execute(delete(ManualBusinessEdit).where(ManualBusinessEdit.business_id == business_id))
            session.execute(delete(BusinessKeyword).where(BusinessKeyword.business_id == business_id))
            session.execute(delete(BusinessKeywordMatch).where(BusinessKeywordMatch.business_id == business_id))
            session.execute(delete(BusinessRegionMapping).where(BusinessRegionMapping.business_id == business_id))
            session.execute(delete(BusinessSource).where(BusinessSource.business_id == business_id))
            session.execute(delete(Business).where(Business.id == business_id))

    @staticmethod
    def _build_summary(
        population: list[PopulationDong],
        businesses: list[BusinessRecord],
        steps: list[CollectionStepResult],
    ) -> AnalysisSummary:
        total_population = sum(item.total_population for item in population)
        total_20_64 = sum(item.total_20_64 for item in population)
        total_65_plus = sum(item.total_65_plus for item in population)
        status = CompletenessStatus.FAILED
        positive = {
            CompletenessStatus.COMPLETE,
            CompletenessStatus.COMPLETE_WITHIN_EXPOSED_RESULTS,
            CompletenessStatus.LIMITED,
            CompletenessStatus.CACHED,
            CompletenessStatus.FIXTURE,
        }
        if any(step.status in positive for step in steps):
            status = CompletenessStatus.PARTIAL
        if steps and all(step.status in positive for step in steps):
            status = CompletenessStatus.FIXTURE if any(step.status == CompletenessStatus.FIXTURE for step in steps) else CompletenessStatus.COMPLETE
        return AnalysisSummary(
            total_population=total_population,
            total_20_64=total_20_64,
            total_65_plus=total_65_plus,
            senior_ratio=total_65_plus / total_population if total_population else 0,
            business_count=len(businesses),
            unresolved_business_count=sum(
                1 for item in businesses if item.mapping_status == MappingStatus.UNRESOLVED
            ),
            api_call_count=sum(step.page_count for step in steps),
            data_reference_date=population[0].reference_month if population else None,
            completeness_status=status,
        )

    @staticmethod
    def _numeric_run_id(run_id: str | int) -> int | None:
        try:
            return int(run_id)
        except (TypeError, ValueError):
            return None
