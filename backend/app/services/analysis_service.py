from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from ..config import get_settings
from ..core.enums import CompletenessStatus, MappingStatus, SourceName
from ..integrations.kakao.client import KakaoClient
from ..integrations.kakao_places import KakaoPlaceClient, kakao_document_to_business
from ..integrations.naver.client import NaverLocalClient, parse_naver_item
from ..integrations.population.aggregator import (
    aggregate_population_rows,
    is_summary_row,
    row_key,
    validate_sigungu_total,
)
from ..integrations.population.client import (
    GYEONGSAN_ADMINISTRATIVE_CODE,
    PopulationClient,
    PopulationQuery,
    build_population_structure_source,
)
from ..integrations.population_exact_age import (
    ExactAgePopulationClient,
    ExactAgeSnapshotStore,
    build_exact_age_source,
    filter_rows_by_region,
    rows_to_population_dongs,
)
from ..integrations.semas.client import SemasClient, semas_item_to_business
from ..paths import resource_path
from ..schemas import (
    AnalysisRequest,
    AnalysisResult,
    AnalysisSummary,
    BusinessRecord,
    CollectionStepResult,
    MapAreaSearchRequest,
    PopulationDong,
)
from ..utils.security import normalize_data_go_service_key_for_url, redact_secret_text
from .analysis_repository import CANCELLED_RUN_STATUSES, AnalysisRepository
from .completeness import rollup_status
from .credentials import LEGACY_DATA_GO_KR_SERVICE_KEY, SECRET_KEYS, SecretStore
from .dedupe import merge_high_confidence
from .keywords import DEFAULT_KEYWORDS, effective_keywords
from .mapping import apply_kakao_region
from .operation_registry import ActiveOperation
from .place_search import filter_requested_region, place_queries
from .region_codes import (
    RegionCodeError,
    resolve_region_code_mapping,
    split_businesses_by_region,
)


class AnalysisService:
    def __init__(self, fixtures_dir: Path | None = None, repository: AnalysisRepository | None = None):
        self.fixtures_dir = fixtures_dir or resource_path("backend", "fixtures")
        self.results: dict[str, AnalysisResult] = {}
        self.secret_store = SecretStore()
        self.repository = repository or AnalysisRepository()
        self.exact_age_store = ExactAgeSnapshotStore()

    async def run(
        self,
        request: AnalysisRequest,
        operation: ActiveOperation | None = None,
    ) -> AnalysisResult:
        keywords = effective_keywords(request.keywords or DEFAULT_KEYWORDS, request.use_extended_keywords)
        normalized_request = request.model_copy(
            update={
                "keywords": keywords,
                "include_naver": self._naver_enabled(request),
            }
        )
        _check_cancelled(operation)
        run_id = self.repository.create_run(normalized_request, status="running")
        if operation is not None:
            operation.run_id = str(run_id)
        try:
            _check_cancelled(operation)
            if normalized_request.mode == "live":
                population, population_step = await self._collect_population_live(normalized_request, operation)
                _check_cancelled(operation)
                semas_businesses, semas_step = await self._collect_semas_live(normalized_request, operation)
                _check_cancelled(operation)
                kakao_businesses, kakao_step = await self._collect_kakao_live(normalized_request, operation=operation)
                _check_cancelled(operation)
                naver_businesses, naver_step = await self._collect_optional_naver_live(
                    normalized_request,
                    operation,
                )
            else:
                population, population_step = await self._collect_population(normalized_request)
                _check_cancelled(operation)
                semas_businesses, semas_step = await self._collect_semas(normalized_request)
                _check_cancelled(operation)
                kakao_businesses, kakao_step = await self._collect_kakao(normalized_request)
                _check_cancelled(operation)
                naver_businesses, naver_step = await self._collect_optional_naver(normalized_request)
            _check_cancelled(operation)
        except asyncio.CancelledError:
            self.repository.mark_cancelled(run_id, normalized_request)
            self.results.pop(str(run_id), None)
            raise
        except Exception as exc:
            return self.repository.mark_failed(run_id, normalized_request, self._safe_error_message(exc))

        _check_cancelled(operation)
        businesses = merge_high_confidence(semas_businesses + kakao_businesses + naver_businesses)
        _check_cancelled(operation)
        self._mark_unresolved(businesses)

        steps = [population_step, semas_step, kakao_step, *([naver_step] if naver_step else [])]
        _check_cancelled(operation)
        summary = self._summarize(population, businesses, steps)
        result = AnalysisResult(
            run_id=str(run_id),
            request=normalized_request,
            summary=summary,
            population=population,
            businesses=businesses,
            steps=steps,
            created_at=datetime.now(UTC),
        )
        self._set_saved_counts(result)
        _check_cancelled(operation)
        self.repository.save_result(run_id, result, run_status=self._run_status(steps))
        self.results[result.run_id] = result
        return result

    async def search_map_area(
        self,
        request: MapAreaSearchRequest,
        operation: ActiveOperation | None = None,
    ) -> AnalysisResult:
        keywords = effective_keywords(request.request.keywords or DEFAULT_KEYWORDS, request.request.use_extended_keywords)
        normalized_request = request.request.model_copy(
            update={
                "keywords": keywords,
                "include_kakao": True,
                "include_naver": self._naver_enabled(request.request),
            }
        )
        base = self.get(request.base_run_id) if request.base_run_id else None
        _check_cancelled(operation)
        run_id = self.repository.create_run(normalized_request, status="running")
        if operation is not None:
            operation.run_id = str(run_id)
        try:
            _check_cancelled(operation)
            if normalized_request.mode == "live":
                area_businesses, area_step = await self._collect_kakao_live(
                    normalized_request,
                    rect=request.bounds.to_kakao_rect(),
                    step_name="현재 지도 영역 카카오 장소 검색",
                    operation=operation,
                )
            else:
                area_businesses, area_step = await self._collect_kakao(normalized_request)
                area_step.name = "현재 지도 영역 카카오 장소 검색"
                area_step.message = "fixture 모드에서는 지도 영역 장소 검색을 호출하지 않습니다."
            _check_cancelled(operation)
        except asyncio.CancelledError:
            self.repository.mark_cancelled(run_id, normalized_request)
            self.results.pop(str(run_id), None)
            raise
        except Exception as exc:
            return self.repository.mark_failed(run_id, normalized_request, self._safe_error_message(exc))

        population = base.population if base else []
        prior_businesses = base.businesses if base else []
        _check_cancelled(operation)
        businesses = merge_high_confidence(prior_businesses + area_businesses)
        self._mark_unresolved(businesses)
        steps = [*(base.steps if base else []), area_step]
        _check_cancelled(operation)
        summary = self._summarize(population, businesses, steps)
        result = AnalysisResult(
            run_id=str(run_id),
            request=normalized_request,
            summary=summary,
            population=population,
            businesses=businesses,
            steps=steps,
            created_at=datetime.now(UTC),
        )
        self._set_saved_counts(result)
        _check_cancelled(operation)
        self.repository.save_result(run_id, result, run_status=self._run_status(steps))
        self.results[result.run_id] = result
        return result

    def list_results(self) -> list[AnalysisResult]:
        return [result for row in self.repository.list_runs() if (result := self.get(row["run_id"]))]

    def list_run_summaries(self) -> list[dict]:
        return self.repository.list_runs()

    def get(self, run_id: str) -> AnalysisResult | None:
        if self.repository.get_run_status(run_id) in CANCELLED_RUN_STATUSES:
            self.results.pop(run_id, None)
            return None
        return self.repository.get_result(run_id) or self.results.get(run_id)

    def delete(self, run_id: str) -> bool:
        self.results.pop(run_id, None)
        return self.repository.delete_run(run_id)

    def _safe_error_message(self, exc: Exception) -> str:
        values: list[str | None] = []
        for key in [*SECRET_KEYS, LEGACY_DATA_GO_KR_SERVICE_KEY]:
            try:
                lookup = self.secret_store.lookup(key)
            except Exception:
                continue
            if lookup.value:
                values.extend(
                    [
                        lookup.value,
                        normalize_data_go_service_key_for_url(lookup.value),
                    ]
                )
        return redact_secret_text(str(exc), values)

    def _fixture_unavailable_step(
        self,
        *,
        name: str,
        source: str,
        fixture_type: str,
        fixture_path: Path,
        request: AnalysisRequest,
    ) -> CollectionStepResult:
        relative_path = fixture_path
        try:
            relative_path = fixture_path.relative_to(self.fixtures_dir.parent.parent)
        except ValueError:
            try:
                relative_path = fixture_path.relative_to(self.fixtures_dir)
            except ValueError:
                relative_path = Path(fixture_path.name)
        region_supported = request.sido == "경상북도" and request.sigungu == "경산시"
        details = (
            f"fixture_type={fixture_type}, path={relative_path.as_posix()}, "
            f"exists={fixture_path.exists()}, region_supported={region_supported}"
        )
        return CollectionStepResult(
            name=name,
            source=source,
            status=CompletenessStatus.FAILED,
            error_code="FIXTURE_NOT_AVAILABLE",
            error_message=details,
            message=f"Bundled fixture is unavailable. {details}",
        )

    async def _collect_population(self, request: AnalysisRequest) -> tuple[list[PopulationDong], CollectionStepResult]:
        fixture_path = self.fixtures_dir / "population" / "gyeongsan.json"
        if request.sido == "경상북도" and request.sigungu == "경산시" and fixture_path.exists():
            rows = [
                row
                for row in json.loads(fixture_path.read_text(encoding="utf-8"))
                if not is_summary_row(row)
            ]
            if request.dongs:
                selected = set(request.dongs)
                rows = [row for row in rows if row_key(row)[2] in selected]
            population = aggregate_population_rows(rows)
            for item in population:
                item.completeness_status = CompletenessStatus.FIXTURE
            return population, CollectionStepResult(
                name="행정동 성별 연령별 주민등록 인구",
                source=SourceName.POPULATION.value,
                status=CompletenessStatus.FIXTURE,
                requested_count=len(rows),
                collected_count=len(population),
                saved_count=len(population),
                data_reference_date=population[0].reference_month if population else None,
                message="API 키 또는 실제 연동 검증 없이 bundled fixture를 사용했습니다.",
            )
        return [], self._fixture_unavailable_step(
            name="행정동 성별 연령별 주민등록 인구",
            source=SourceName.POPULATION.value,
            fixture_type="population",
            fixture_path=fixture_path,
            request=request,
        )

    async def _collect_semas(self, request: AnalysisRequest) -> tuple[list[BusinessRecord], CollectionStepResult]:
        if not request.include_semas:
            return [], CollectionStepResult(name="소상공인 상가정보", source=SourceName.SEMAS.value, status=CompletenessStatus.FAILED, error_code="DISABLED_BY_USER", error_message="사용자 설정으로 비활성화", message="사용자 설정으로 비활성화")
        fixture_path = self.fixtures_dir / "semas" / "gyeongsan.json"
        if request.sido == "경상북도" and request.sigungu == "경산시" and fixture_path.exists():
            rows = json.loads(fixture_path.read_text(encoding="utf-8"))
            businesses = [business for row in rows if (business := semas_item_to_business(row, request.keywords))]
            for business in businesses:
                business.raw["fixture"] = True
                business.data_reference_date = "2026-03-31"
            if request.dongs:
                businesses = [business for business in businesses if business.admin_dong_name in set(request.dongs)]
            return businesses, CollectionStepResult(
                name="소상공인 상가정보",
                source=SourceName.SEMAS.value,
                status=CompletenessStatus.FIXTURE,
                requested_count=len(rows),
                collected_count=len(businesses),
                saved_count=len(businesses),
                page_count=1,
                data_reference_date="2026-03-31",
                message="소상공인 API 키/지역코드 실조회 없이 fixture를 사용했습니다.",
            )
        return [], self._fixture_unavailable_step(
            name="소상공인 상가정보",
            source=SourceName.SEMAS.value,
            fixture_type="semas",
            fixture_path=fixture_path,
            request=request,
        )

    async def _collect_naver(self, request: AnalysisRequest) -> tuple[list[BusinessRecord], CollectionStepResult]:
        if not request.include_naver:
            return [], self._optional_skip_step(
                name="네이버 지역검색",
                source=SourceName.NAVER.value,
                error_code="DISABLED_BY_USER",
                message="네이버 검색은 건너뛰었어요. Naver 키를 연결하면 등록 업체 정보를 더 확인할 수 있어요.",
            )
        fixture_path = self.fixtures_dir / "naver" / "gyeongsan.json"
        if request.sido == "경상북도" and request.sigungu == "경산시" and fixture_path.exists():
            payload = json.loads(fixture_path.read_text(encoding="utf-8"))
            businesses = [parse_naver_item(item, f"{request.sigungu} {request.keywords[0] if request.keywords else ''}".strip()) for item in payload.get("items", [])]
            for business in businesses:
                business.sido = request.sido
                business.sigungu = request.sigungu
                business.raw["fixture"] = True
            return businesses, CollectionStepResult(
                name="네이버 지역검색",
                source=SourceName.NAVER.value,
                status=CompletenessStatus.LIMITED,
                requested_count=1,
                collected_count=len(businesses),
                saved_count=len(businesses),
                page_count=1,
                message="네이버 검색에서 확인된 보조 결과예요. 공식 API 제한으로 검색 결과 전체를 제공하지는 않아요.",
            )
        return [], self._fixture_unavailable_step(
            name="네이버 지역검색",
            source=SourceName.NAVER.value,
            fixture_type="naver",
            fixture_path=fixture_path,
            request=request,
        )

    async def _collect_kakao(self, request: AnalysisRequest) -> tuple[list[BusinessRecord], CollectionStepResult]:
        if not request.include_kakao:
            return [], self._optional_skip_step(
                name="카카오 장소 검색",
                source=SourceName.KAKAO.value,
                error_code="DISABLED_BY_USER",
                message="카카오 장소 검색은 건너뛰었어요. REST 키를 연결하면 전화번호와 장소 링크를 더 보완할 수 있어요.",
            )
        return [], CollectionStepResult(
            name="카카오 장소 검색",
            source=SourceName.KAKAO.value,
            status=CompletenessStatus.FIXTURE,
            requested_count=0,
            collected_count=0,
            saved_count=0,
            message="fixture 모드에서는 카카오 장소 검색을 호출하지 않습니다.",
        )

    async def _collect_optional_naver(
        self,
        request: AnalysisRequest,
    ) -> tuple[list[BusinessRecord], CollectionStepResult | None]:
        if not self._naver_enabled(request):
            return [], None
        return await self._collect_naver(request)

    async def _collect_optional_naver_live(
        self,
        request: AnalysisRequest,
        operation: ActiveOperation | None = None,
    ) -> tuple[list[BusinessRecord], CollectionStepResult | None]:
        if not self._naver_enabled(request):
            return [], None
        return await self._collect_naver_live(request, operation)

    async def _collect_population_live(
        self,
        request: AnalysisRequest,
        operation: ActiveOperation | None = None,
    ) -> tuple[list[PopulationDong], CollectionStepResult]:
        _check_cancelled(operation)
        cached_snapshot = self.exact_age_store.load_latest_complete()
        snapshot = cached_snapshot if request.use_cache and not request.force_refresh else None
        cache_status = "cached" if snapshot else "live"
        api_error: Exception | None = None

        if snapshot is None:
            exact_client = ExactAgePopulationClient()
            if not exact_client.validate_credentials():
                if cached_snapshot is not None and request.use_cache:
                    snapshot = cached_snapshot
                    cache_status = "cached"
                else:
                    return [], CollectionStepResult(
                        name="행정동 성별 연령별 주민등록 인구",
                        source=SourceName.POPULATION.value,
                        status=CompletenessStatus.FAILED,
                        error_code="MISSING_KEY",
                        error_message="행정동별 단일 연령 인구 API 인증키가 설정되지 않았습니다.",
                        message="live 모드에서 exact-age API 키가 없어 fixture로 자동 대체하지 않았습니다.",
                    )
            if snapshot is None:
                try:
                    snapshot = await exact_client.fetch_all_pages(cancellation=operation)
                    _check_cancelled(operation)
                    self.exact_age_store.save(snapshot)
                except Exception as exc:
                    api_error = exc
                    if cached_snapshot is not None and request.use_cache:
                        snapshot = cached_snapshot
                        cache_status = "cached"
                    else:
                        raise

        region_rows = filter_rows_by_region(
            snapshot.rows,
            sido=request.sido,
            sigungu=request.sigungu,
            dongs=request.dongs,
        )
        if not region_rows:
            return [], CollectionStepResult(
                name="행정동 성별 연령별 주민등록 인구",
                source=SourceName.POPULATION.value,
                status=CompletenessStatus.FAILED,
                requested_count=snapshot.metadata.total_count,
                collected_count=0,
                failed_count=1,
                page_count=snapshot.metadata.page_count,
                data_reference_date=snapshot.metadata.base_month,
                error_code="REGION_NOT_FOUND",
                error_message=f"{request.sido} {request.sigungu} exact-age snapshot row가 없습니다.",
                message="선택 시군구가 exact-age 전국 snapshot에서 행정기관코드 기준으로 조회되지 않았습니다.",
            )

        mismatches = [row for row in region_rows if row.validation_status != "match"]
        if mismatches:
            first = mismatches[0]
            return [], CollectionStepResult(
                name="행정동 성별 연령별 주민등록 인구",
                source=SourceName.POPULATION.value,
                status=CompletenessStatus.FAILED,
                requested_count=snapshot.metadata.total_count,
                collected_count=len(region_rows),
                failed_count=len(mismatches),
                page_count=snapshot.metadata.page_count,
                data_reference_date=snapshot.metadata.base_month,
                error_code="EXACT_AGE_TOTAL_MISMATCH",
                error_message=(
                    f"administrative_code={first.administrative_code}, "
                    f"reported={first.reported_total}, calculated={first.calculated_total}, "
                    f"difference={first.difference}"
                ),
                message="exact-age 원본의 성별/전체 partition 합계가 전체 인구와 일치하지 않습니다.",
            )

        collected_at = datetime.now(UTC)
        region_code = _sigungu_code_from_region_rows(region_rows)
        structure_source = build_population_structure_source(
            base_date=snapshot.metadata.base_month,
            collected_at=collected_at,
            data_mode=cache_status,
            resident_category=request.resident_category,
            region_code=region_code,
        )
        exact_age_source = build_exact_age_source(
            base_date=snapshot.metadata.base_month,
            collected_at=collected_at,
            data_mode=cache_status,
            resident_category=request.resident_category,
            region_code=region_code,
        )
        status = CompletenessStatus.CACHED if cache_status == "cached" else CompletenessStatus.COMPLETE
        population = rows_to_population_dongs(
            region_rows,
            structure_source=structure_source,
            exact_age_source=exact_age_source,
            completeness_status=status,
        )

        reported_total: int | None = None
        decade_probe_result = "not_run"
        validation = validate_sigungu_total(population, None)
        extra_page_count = 0
        if request.sido == "경상북도" and request.sigungu == "경산시" and request.resident_category == "1":
            client = PopulationClient()
            if client.validate_credentials():
                sigungu_head, sigungu_rows = await client.fetch_decade_age_page(
                    PopulationQuery(
                        administrative_code=GYEONGSAN_ADMINISTRATIVE_CODE,
                        statistics_from_year_month=snapshot.metadata.base_month,
                        page_no=1,
                        num_of_rows=10,
                        level="6",
                        resident_category=request.resident_category,
                    ),
                    cancellation=operation,
                )
                extra_page_count = 1
                decade_probe_result = str(sigungu_head.get("resultCode") or "unknown")
                reported_total = int(sigungu_rows[0]["totNmprCnt"]) if sigungu_rows else None
                validation = validate_sigungu_total(population, reported_total)
                if validation.status != "match":
                    status = CompletenessStatus.PARTIAL
        for item in population:
            item.completeness_status = status

        error_from_cache = f", api_error={api_error.__class__.__name__}" if api_error else ""
        return population, CollectionStepResult(
            name="행정동 성별 연령별 주민등록 인구",
            source=SourceName.POPULATION.value,
            status=status,
            requested_count=snapshot.metadata.total_count,
            collected_count=len(region_rows),
            saved_count=len(population),
            failed_count=0 if status in {CompletenessStatus.COMPLETE, CompletenessStatus.CACHED} else 1,
            page_count=snapshot.metadata.page_count + extra_page_count,
            data_reference_date=snapshot.metadata.base_month,
            error_code=None if status in {CompletenessStatus.COMPLETE, CompletenessStatus.CACHED} else "SIGUNGU_TOTAL_MISMATCH",
            error_message=None
            if status in {CompletenessStatus.COMPLETE, CompletenessStatus.CACHED}
            else f"reported={validation.provided_total}, calculated={validation.summed_total}",
            message=(
                "exact-age 인구 snapshot 수집/필터 완료. "
                f"cache_status={cache_status}{error_from_cache}, decade_probe_result={decade_probe_result}, "
                f"region_code={region_code}, raw_row_count={snapshot.metadata.received_count}, "
                f"normalized_dong_count={len(population)}, totalCount={snapshot.metadata.total_count}, "
                f"reported_sigungu_total={validation.provided_total}, "
                f"calculated_dong_total={validation.summed_total}, difference={validation.difference}, "
                f"statistics_year_month={snapshot.metadata.base_month}, "
                f"regSeCd={request.resident_category}, exact_age_split_available=true, "
                "exact_age_source=행정안전부_지역별(행정동) 성별 연령별 주민등록 인구수_20260531"
            ),
        )

    async def _collect_semas_live(
        self,
        request: AnalysisRequest,
        operation: ActiveOperation | None = None,
    ) -> tuple[list[BusinessRecord], CollectionStepResult]:
        _check_cancelled(operation)
        if not request.include_semas:
            return [], CollectionStepResult(name="소상공인 상가정보", source=SourceName.SEMAS.value, status=CompletenessStatus.FAILED, error_code="DISABLED_BY_USER", error_message="사용자 설정으로 비활성화", message="사용자 설정으로 비활성화")
        try:
            region_mapping = resolve_region_code_mapping(request.sido, request.sigungu)
        except RegionCodeError as exc:
            return [], CollectionStepResult(
                name="소상공인 상가정보",
                source=SourceName.SEMAS.value,
                status=CompletenessStatus.FAILED,
                error_code="REGION_CODE_NOT_MAPPED",
                error_message=str(exc),
                message="SEMAS 수집에 필요한 signguCd를 exact-age catalog에서 확인하지 못했습니다.",
            )
        try:
            businesses, step = await SemasClient().fetch_all(
                "signguCd",
                region_mapping.semas_signgu_code,
                request.keywords,
                cancellation=operation,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            return [], CollectionStepResult(
                name="소상공인 상가정보",
                source=SourceName.SEMAS.value,
                status=CompletenessStatus.FAILED,
                error_code="SEMAS_COLLECTION_FAILED",
                error_message=self._safe_error_message(exc),
                message="SEMAS 수집에 실패했어요. 다른 수집 결과는 유지됩니다.",
            )
        businesses, mixed = split_businesses_by_region(businesses, region_mapping)
        if request.dongs:
            selected = set(request.dongs)
            businesses = [business for business in businesses if business.admin_dong_name in selected]
        if mixed:
            step.status = CompletenessStatus.PARTIAL
            step.failed_count += len(mixed)
            step.error_code = "REGION_MIXED_BUSINESS_ROWS"
            step.error_message = f"{len(mixed)}개 업체가 선택 시군구 코드와 일치하지 않아 제외되었습니다."
        step.message = (
            f"SEMAS signguCd={region_mapping.semas_signgu_code}, "
            f"requested={step.requested_count}, matched_businesses={len(businesses)}, "
            f"excluded_mixed_region={len(mixed)}"
        )
        step.saved_count = len(businesses)
        return businesses, step

    async def _collect_naver_live(
        self,
        request: AnalysisRequest,
        operation: ActiveOperation | None = None,
    ) -> tuple[list[BusinessRecord], CollectionStepResult]:
        _check_cancelled(operation)
        if not request.include_naver:
            return [], self._optional_skip_step(
                name="네이버 지역검색",
                source=SourceName.NAVER.value,
                error_code="DISABLED_BY_USER",
                message="네이버 검색은 건너뛰었어요. Naver 키를 연결하면 등록 업체 정보를 더 확인할 수 있어요.",
            )
        client = NaverLocalClient()
        if not client.client_id or not client.client_secret:
            return [], self._optional_skip_step(
                name="네이버 지역검색",
                source=SourceName.NAVER.value,
                error_code="MISSING_KEY",
                error_message="NAVER_CLIENT_ID 또는 NAVER_CLIENT_SECRET이 설정되지 않았습니다.",
                message="네이버 검색은 건너뛰었어요. Naver 키를 연결하면 등록 업체 정보를 더 확인할 수 있어요.",
            )
        queries = place_queries(request, request.keywords or DEFAULT_KEYWORDS)
        if not queries:
            queries = [(f"{request.sido} {request.sigungu} {request.keywords[0] if request.keywords else '오토바이'}".strip(), "", request.keywords[0] if request.keywords else "오토바이")]
        seen_queries = list(dict.fromkeys(queries))
        failed_count = 0
        collected: list[BusinessRecord] = []
        outside_count = 0

        for query, dong, _keyword in seen_queries:
            _check_cancelled(operation)
            try:
                records = await client.search(query, dong or None, cancellation=operation)
            except asyncio.CancelledError:
                raise
            except Exception:
                failed_count += 1
                continue
            for record in records:
                record.sido = request.sido
                record.sigungu = request.sigungu
                record.raw["requested_sido"] = request.sido
                record.raw["requested_sigungu"] = request.sigungu
                record.raw["requested_dong"] = dong
            mapped = await self._apply_kakao_mapping_to_unresolved(records, operation=operation)
            inside, outside = filter_requested_region(mapped, sido=request.sido, sigungu=request.sigungu, dong=dong)
            collected.extend(inside)
            outside_count += len(outside)
        unique_ids = {record.id for record in collected}
        status = CompletenessStatus.LIMITED if failed_count == 0 else (CompletenessStatus.PARTIAL if collected else CompletenessStatus.FAILED)
        message = (
            "네이버 검색에서 확인된 보조 결과예요. 공식 API 제한으로 검색 결과 전체를 제공하지는 않아요. "
            f"query_count={len(seen_queries)}, display={client.display_size}, start=1, "
            f"raw_count={len(collected) + outside_count}, unique_count={len(unique_ids)}, "
            f"outside_region_count={outside_count}, limit_reason=display<=5_no_pagination"
        )
        return collected, CollectionStepResult(
            name="네이버 지역검색",
            source=SourceName.NAVER.value,
            status=status,
            requested_count=len(seen_queries),
            collected_count=len(collected),
            saved_count=len(collected),
            failed_count=failed_count,
            page_count=len(seen_queries),
            message=message,
        )

    async def _collect_kakao_live(
        self,
        request: AnalysisRequest,
        *,
        rect: str | None = None,
        step_name: str = "카카오 장소 검색",
        operation: ActiveOperation | None = None,
    ) -> tuple[list[BusinessRecord], CollectionStepResult]:
        _check_cancelled(operation)
        if not request.include_kakao:
            return [], self._optional_skip_step(
                name=step_name,
                source=SourceName.KAKAO.value,
                error_code="DISABLED_BY_USER",
                message="카카오 장소 검색은 건너뛰었어요. REST 키를 연결하면 전화번호와 장소 링크를 더 보완할 수 있어요.",
            )
        client = KakaoPlaceClient()
        if not client.validate_credentials():
            return [], self._optional_skip_step(
                name=step_name,
                source=SourceName.KAKAO.value,
                error_code="MISSING_KEY",
                error_message="KAKAO_REST_API_KEY가 설정되지 않았습니다.",
                message="카카오 장소 검색은 건너뛰었어요. REST 키를 연결하면 전화번호와 장소 링크를 더 보완할 수 있어요.",
            )
        queries = place_queries(request, request.keywords or DEFAULT_KEYWORDS)
        if not queries:
            queries = [(f"{request.sido} {request.sigungu} {request.keywords[0] if request.keywords else '오토바이'}".strip(), "", request.keywords[0] if request.keywords else "오토바이")]
        seen_queries = list(dict.fromkeys(queries))
        collected: list[BusinessRecord] = []
        failed_count = 0
        retry_count = 0
        page_count = 0
        total_count = 0
        pageable_count = 0
        outside_count = 0
        for query, dong, keyword in seen_queries:
            _check_cancelled(operation)
            result = await client.search_keyword(query, rect=rect, cancellation=operation)
            page_count += result.page_count
            retry_count += result.retry_count
            total_count += result.total_count
            pageable_count += result.pageable_count
            failed_count += 1 if result.failed else 0
            records = [
                kakao_document_to_business(
                    document,
                    query=query,
                    sido=request.sido,
                    sigungu=request.sigungu,
                    dong=dong,
                    keyword=keyword,
                )
                for document in result.documents
            ]
            inside, outside = filter_requested_region(records, sido=request.sido, sigungu=request.sigungu, dong=dong)
            collected.extend(inside)
            outside_count += len(outside)
            _check_cancelled(operation)
        unique_ids = {record.id for record in collected}
        status = CompletenessStatus.COMPLETE_WITHIN_EXPOSED_RESULTS
        if failed_count:
            status = CompletenessStatus.PARTIAL if collected else CompletenessStatus.FAILED
        return collected, CollectionStepResult(
            name=step_name,
            source=SourceName.KAKAO.value,
            status=status,
            requested_count=total_count,
            collected_count=len(collected),
            saved_count=len(collected),
            failed_count=failed_count,
            page_count=page_count,
            retry_count=retry_count,
            message=(
                "카카오에서 검색 가능한 장소를 함께 확인했어요. "
                f"query_count={len(seen_queries)}, total_count={total_count}, pageable_count={pageable_count}, "
                f"received_count={len(collected) + outside_count}, unique_count={len(unique_ids)}, "
                f"outside_region_count={outside_count}, rect={'set' if rect else 'none'}, "
                "limit_reason=max_exposed_results_45"
            ),
        )

    async def _apply_kakao_mapping_to_unresolved(
        self,
        businesses: list[BusinessRecord],
        operation: ActiveOperation | None = None,
    ) -> list[BusinessRecord]:
        client = KakaoClient()
        if not client.rest_api_key:
            return businesses
        mapped: list[BusinessRecord] = []
        for business in businesses:
            _check_cancelled(operation)
            if business.admin_dong_code or business.latitude is None or business.longitude is None:
                mapped.append(business)
                continue
            try:
                region = await client.coord_to_admin_region(
                    business.longitude,
                    business.latitude,
                    cancellation=operation,
                )
            except asyncio.CancelledError:
                raise
            except Exception:
                region = None
            mapped.append(apply_kakao_region(business, region))
        return mapped

    def _mark_unresolved(self, businesses: list[BusinessRecord]) -> None:
        for business in businesses:
            if not business.admin_dong_name:
                business.admin_dong_name = "행정동 미확정"
                business.mapping_status = MappingStatus.UNRESOLVED
            if not business.sources:
                business.sources = [SourceName.MANUAL.value]

    @staticmethod
    def _optional_skip_step(
        *,
        name: str,
        source: str,
        error_code: str,
        message: str,
        error_message: str | None = None,
    ) -> CollectionStepResult:
        return CollectionStepResult(
            name=name,
            source=source,
            status=CompletenessStatus.LIMITED,
            error_code=error_code,
            error_message=error_message,
            message=message,
        )

    def _summarize(
        self,
        population: list[PopulationDong],
        businesses: list[BusinessRecord],
        steps: list[CollectionStepResult],
    ) -> AnalysisSummary:
        total_population = sum(item.total_population for item in population)
        total_20_64 = sum(item.total_20_64 for item in population)
        total_65_plus = sum(item.total_65_plus for item in population)
        return AnalysisSummary(
            total_population=total_population,
            total_20_64=total_20_64,
            total_65_plus=total_65_plus,
            senior_ratio=total_65_plus / total_population if total_population else 0,
            business_count=len(businesses),
            unresolved_business_count=sum(1 for item in businesses if item.mapping_status == MappingStatus.UNRESOLVED),
            api_call_count=sum(step.page_count for step in steps),
            data_reference_date=population[0].reference_month if population else None,
            completeness_status=rollup_status([step.status for step in steps]),
        )

    def _set_saved_counts(self, result: AnalysisResult) -> None:
        for step in result.steps:
            if step.source == SourceName.POPULATION.value:
                step.saved_count = len(result.population)
            elif step.source in {SourceName.SEMAS.value, SourceName.KAKAO.value, SourceName.NAVER.value}:
                step.saved_count = sum(1 for item in result.businesses if step.source in item.sources)
            step.completeness = step.status

    def _run_status(self, steps: list[CollectionStepResult]) -> str:
        if not steps or all(step.status == CompletenessStatus.FAILED for step in steps):
            return "failed"
        if any(step.status == CompletenessStatus.FAILED for step in steps):
            return "partial"
        return "completed"

    @staticmethod
    def _naver_enabled(request: AnalysisRequest) -> bool:
        return bool(get_settings().enable_naver_search and request.include_naver)


def _sigungu_code_from_region_rows(rows) -> str | None:
    if not rows:
        return None
    code = rows[0].administrative_code
    if len(code) >= 5:
        return f"{code[:5]}00000"
    return code or None


def _check_cancelled(operation: ActiveOperation | None) -> None:
    if operation is not None:
        operation.raise_if_cancelled()


analysis_service = AnalysisService()
