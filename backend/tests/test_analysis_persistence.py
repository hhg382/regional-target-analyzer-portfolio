from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

from app.core.enums import CompletenessStatus, MappingStatus
from app.database import Base
from app.exports.writers import write_csvs, write_excel
from app.models import tables  # noqa: F401
from app.models.tables import (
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
from app.schemas import (
    AnalysisRequest,
    AnalysisResult,
    AnalysisSummary,
    BusinessRecord,
    CollectionStepResult,
    MapAreaSearchRequest,
    MapBounds,
    PopulationDong,
)
from app.services import analysis_service as analysis_service_module
from app.services.analysis_repository import AnalysisRepository
from app.services.analysis_service import AnalysisService
from openpyxl import load_workbook
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.orm import sessionmaker


def _service(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'analysis.sqlite3'}", future=True)

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    return AnalysisService(repository=AnalysisRepository(session_factory)), session_factory


def _count(session_factory, model) -> int:
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def test_analysis_request_defaults_disable_naver():
    request = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"])

    assert request.include_naver is False
    assert request.include_semas is True
    assert request.include_kakao is True


def test_default_policy_does_not_call_naver_even_if_request_asks_for_it(monkeypatch, tmp_path):
    monkeypatch.setattr(
        analysis_service_module,
        "get_settings",
        lambda: SimpleNamespace(enable_naver_search=False),
    )
    service, _session_factory = _service(tmp_path)
    policy_service = _PolicyProbeService(repository=service.repository)
    request = AnalysisRequest(
        sido="경상북도",
        sigungu="경산시",
        keywords=["오토바이"],
        mode="live",
        include_naver=True,
        include_semas=True,
        include_kakao=True,
    )

    result = asyncio.run(policy_service.run(request))

    assert policy_service.naver_calls == 0
    assert result.request.include_naver is False
    assert {step.source for step in result.steps} == {"POPULATION", "SEMAS", "KAKAO"}
    assert all("NAVER" not in business.sources for business in result.businesses)
    assert result.summary.completeness_status != CompletenessStatus.FAILED


def test_naver_policy_requires_flag_and_request_opt_in(monkeypatch, tmp_path):
    monkeypatch.setattr(
        analysis_service_module,
        "get_settings",
        lambda: SimpleNamespace(enable_naver_search=True),
    )
    service, _session_factory = _service(tmp_path)
    policy_service = _PolicyProbeService(repository=service.repository)
    request = AnalysisRequest(
        sido="경상북도",
        sigungu="경산시",
        keywords=["오토바이"],
        mode="live",
        include_naver=True,
        include_semas=True,
        include_kakao=True,
    )

    result = asyncio.run(policy_service.run(request))

    assert policy_service.naver_calls == 1
    assert result.request.include_naver is True
    assert any(step.source == "NAVER" for step in result.steps)
    assert any("NAVER" in business.sources for business in result.businesses)

    second_service = _PolicyProbeService(repository=service.repository)
    no_opt_in = request.model_copy(update={"include_naver": False})
    second = asyncio.run(second_service.run(no_opt_in))

    assert second_service.naver_calls == 0
    assert second.request.include_naver is False
    assert not any(step.source == "NAVER" for step in second.steps)


def test_fixture_analysis_persists_and_survives_service_restart(tmp_path):
    service, session_factory = _service(tmp_path)
    request = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="fixture")

    result = asyncio.run(service.run(request))
    restarted = AnalysisService(repository=AnalysisRepository(session_factory))
    loaded = restarted.get(result.run_id)

    assert loaded is not None
    assert loaded.run_id == result.run_id
    assert len(loaded.population) == len(result.population)
    assert len(loaded.businesses) == len(result.businesses)
    assert [step.status for step in loaded.steps] == [step.status for step in result.steps]
    assert _count(session_factory, CollectionRun) > 0
    assert _count(session_factory, PopulationSnapshot) > 0
    assert _count(session_factory, PopulationByDong) > 0
    assert _count(session_factory, Business) > 0
    assert _count(session_factory, CollectionRunBusiness) == len(result.businesses)
    assert _count(session_factory, BusinessSource) > 0
    assert _count(session_factory, BusinessKeywordMatch) > 0


def test_failed_live_run_and_delete_are_persisted(tmp_path):
    service, session_factory = _service(tmp_path)
    request = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="live")

    run_id = service.repository.create_run(request)
    failed = service.repository.mark_failed(run_id, request, "forced failure")

    loaded = service.get(failed.run_id)
    assert loaded is not None
    assert loaded.summary.completeness_status == "failed"
    assert service.delete(failed.run_id) is True
    assert service.get(failed.run_id) is None
    assert _count(session_factory, CollectionRun) == 0


def test_cancelled_run_is_not_loaded_and_clears_partial_rows(tmp_path):
    service, session_factory = _service(tmp_path)
    request = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="fixture")
    result = asyncio.run(service.run(request))

    service.repository.mark_cancelled(result.run_id, result.request)

    assert service.repository.get_run_status(result.run_id) == "cancelled"
    assert service.get(result.run_id) is None
    assert _count(session_factory, PopulationByDong) == 0
    assert _count(session_factory, CollectionRunBusiness) == 0
    assert _count(session_factory, Business) == 0
    with session_factory() as session:
        step = session.scalar(select(CollectionRunStep).where(CollectionRunStep.run_id == int(result.run_id)))
        assert step is not None
        assert step.status == CompletenessStatus.CANCELLED.value
        assert step.error_code == "USER_CANCELLED"
        assert not session.execute(text("PRAGMA foreign_key_check")).fetchall()
        assert session.execute(text("PRAGMA integrity_check")).scalar() == "ok"


def test_default_export_omits_empty_naver_source_rows(tmp_path):
    service, _session_factory = _service(tmp_path)
    request = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="fixture")
    result = asyncio.run(service.run(request))

    xlsx = write_excel(result, tmp_path / "exports" / "default.xlsx")
    workbook = load_workbook(xlsx, read_only=True)
    source_rows = list(workbook["7_데이터출처"].iter_rows(values_only=True))
    assert not any(row and row[1] == "NAVER" for row in source_rows)

    csv_paths = write_csvs(result, tmp_path / "exports" / result.run_id)
    summary_csv = next(path for path in csv_paths if path.name == "source_summary.csv").read_text(encoding="utf-8-sig")
    assert "Naver 전용" not in summary_csv


def test_failed_live_run_redacts_service_key_before_persistence(tmp_path):
    class FailingPopulationService(AnalysisService):
        async def _collect_population_live(self, request, operation=None):
            raise RuntimeError("boom https://example.invalid/api?serviceKey=DUMMY_SECRET_VALUE&x=1")

    base_service, session_factory = _service(tmp_path)
    service = FailingPopulationService(repository=base_service.repository)
    request = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="live")

    result = asyncio.run(service.run(request))
    loaded = AnalysisService(repository=AnalysisRepository(session_factory)).get(result.run_id)

    assert loaded is not None
    dumped = loaded.model_dump_json()
    assert loaded.summary.completeness_status == "failed"
    assert "DUMMY_SECRET_VALUE" not in dumped
    assert "serviceKey=[REDACTED]" in dumped


def test_semas_live_first_page_failure_returns_source_step(monkeypatch, tmp_path):
    class FailingSemasClient:
        async def fetch_all(self, div_id, key, keywords, *, cancellation=None):
            raise RuntimeError("first page failed https://example.invalid/api?serviceKey=DUMMY_SECRET_VALUE")

    monkeypatch.setattr(analysis_service_module, "SemasClient", lambda: FailingSemasClient())
    monkeypatch.setattr(
        analysis_service_module,
        "resolve_region_code_mapping",
        lambda sido, sigungu: SimpleNamespace(semas_signgu_code="47290"),
    )
    service, _session_factory = _service(tmp_path)
    request = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="live")

    businesses, step = asyncio.run(service._collect_semas_live(request))

    assert businesses == []
    assert step.status == CompletenessStatus.FAILED
    assert step.error_code == "SEMAS_COLLECTION_FAILED"
    assert "DUMMY_SECRET_VALUE" not in (step.error_message or "")
    assert "serviceKey=[REDACTED]" in (step.error_message or "")


def test_run_business_relationships_are_isolated_and_exports_do_not_mix(tmp_path):
    service, session_factory = _service(tmp_path)
    request = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="fixture")

    run_a = asyncio.run(service.run(request))
    run_b = asyncio.run(service.run(request))
    loaded_a = service.get(run_a.run_id)
    loaded_b = service.get(run_b.run_id)

    assert loaded_a is not None
    assert loaded_b is not None
    assert len(loaded_a.businesses) == len(run_a.businesses)
    assert len(loaded_b.businesses) == len(run_b.businesses)
    with session_factory() as session:
        assert session.scalar(
            select(func.count()).select_from(CollectionRunBusiness).where(
                CollectionRunBusiness.collection_run_id == int(run_a.run_id)
            )
        ) == len(run_a.businesses)
        assert session.scalar(
            select(func.count()).select_from(CollectionRunBusiness).where(
                CollectionRunBusiness.collection_run_id == int(run_b.run_id)
            )
        ) == len(run_b.businesses)
        assert session.scalar(
            select(func.count()).select_from(BusinessKeywordMatch).where(
                BusinessKeywordMatch.collection_run_id == int(run_a.run_id)
            )
        ) == len(run_a.businesses)
        assert session.scalar(
            select(func.count()).select_from(BusinessRegionMapping).where(
                BusinessRegionMapping.collection_run_id == int(run_a.run_id)
            )
        ) == len(run_a.businesses)

    export_paths = write_csvs(loaded_a, tmp_path / "exports" / run_a.run_id)
    businesses_csv = next(path for path in export_paths if path.name == "businesses.csv")
    assert "예시A모터스" in businesses_csv.read_text(encoding="utf-8-sig")
    assert service.delete(run_a.run_id) is True
    assert service.get(run_a.run_id) is None
    assert service.get(run_b.run_id) is not None
    with session_factory() as session:
        assert session.scalar(
            select(func.count()).select_from(CollectionRunBusiness).where(
                CollectionRunBusiness.collection_run_id == int(run_b.run_id)
            )
        ) == len(run_b.businesses)
        orphan_count = session.execute(
            text(
                """
                SELECT COUNT(*)
                FROM businesses AS business
                LEFT JOIN collection_run_businesses AS relation
                  ON relation.business_id = business.id
                WHERE relation.id IS NULL
                """
            )
        ).scalar_one()
        assert orphan_count == 0
        assert not session.execute(text("PRAGMA foreign_key_check")).fetchall()


def test_delete_run_cleans_legacy_business_children_before_orphan_business(tmp_path):
    service, session_factory = _service(tmp_path)
    request = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="fixture")
    run = asyncio.run(service.run(request))

    with session_factory() as session:
        business_id = session.scalar(
            select(CollectionRunBusiness.business_id).where(
                CollectionRunBusiness.collection_run_id == int(run.run_id)
            )
        )
        assert business_id is not None
        session.add(
            BusinessKeyword(
                business_id=business_id,
                search_keyword="오토바이",
                matched_keyword="오토바이",
                matched_field="상호명",
                evidence="legacy keyword evidence",
            )
        )
        session.add(
            ManualBusinessEdit(
                business_id=business_id,
                operation="note",
                edit_json='{"note":"legacy manual edit"}',
            )
        )
        session.commit()

    assert service.delete(run.run_id) is True

    with session_factory() as session:
        assert _count(session_factory, BusinessKeyword) == 0
        assert _count(session_factory, ManualBusinessEdit) == 0
        assert not session.execute(text("PRAGMA foreign_key_check")).fetchall()


def test_legacy_business_run_id_without_relation_is_not_loaded_or_exported(tmp_path):
    service, session_factory = _service(tmp_path)
    request = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="fixture")
    run_id = service.repository.create_run(request, status="completed")

    with session_factory() as session:
        session.add(
            Business(
                run_id=run_id,
                canonical_name="Legacy Only Motors",
                road_address="경산시 레거시로 1",
                mapping_status=MappingStatus.CONFIRMED_BY_SOURCE.value,
            )
        )
        session.commit()

    loaded = service.get(str(run_id))

    assert loaded is not None
    assert loaded.businesses == []
    assert loaded.summary.business_count == 0
    assert service.repository.list_runs()[0]["business_count"] == 0

    export_paths = write_csvs(loaded, tmp_path / "exports" / str(run_id))
    businesses_csv = next(path for path in export_paths if path.name == "businesses.csv")
    assert "Legacy Only Motors" not in businesses_csv.read_text(encoding="utf-8-sig")


def test_same_name_different_region_stays_run_scoped_and_foreign_keys_are_on(tmp_path):
    service, session_factory = _service(tmp_path)
    repository = service.repository
    request_a = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="fixture")
    request_b = AnalysisRequest(sido="경상북도", sigungu="영천시", keywords=["오토바이"], mode="fixture")

    run_a = repository.create_run(request_a)
    run_b = repository.create_run(request_b)
    repository.save_result(run_a, _manual_result(run_a, request_a, "예시A모터스", "경산시"), run_status="completed")
    repository.save_result(run_b, _manual_result(run_b, request_b, "예시A모터스", "영천시"), run_status="completed")

    loaded_a = service.get(str(run_a))
    loaded_b = service.get(str(run_b))

    assert loaded_a is not None
    assert loaded_b is not None
    assert loaded_a.businesses[0].sigungu == "경산시"
    assert loaded_b.businesses[0].sigungu == "영천시"
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Business)) == 2
        assert session.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert not session.execute(text("PRAGMA foreign_key_check")).fetchall()
        assert session.execute(text("PRAGMA integrity_check")).scalar() == "ok"


def test_map_area_search_creates_persisted_run_with_bounds(tmp_path):
    class FakeMapSearchService(AnalysisService):
        seen_rect: str | None = None

        async def _collect_kakao_live(self, request, *, rect=None, step_name="카카오 장소 검색", operation=None):
            self.seen_rect = rect
            return [
                BusinessRecord(
                    id="KAKAO:area-1",
                    name="지도영역모터스",
                    road_address="경북 경산시 서부2동 지도길 1",
                    sido=request.sido,
                    sigungu=request.sigungu,
                    admin_dong_name="서부2동",
                    latitude=35.825,
                    longitude=128.741,
                    sources=["KAKAO"],
                    source_record_ids=["area-1"],
                    searched_keyword="경상북도 경산시 서부2동 오토바이",
                    matched_keyword="오토바이",
                    mapping_status=MappingStatus.CONFIRMED_BY_SOURCE,
                    raw={"source": "KAKAO", "query_keyword": "오토바이"},
                )
            ], CollectionStepResult(
                name=step_name,
                source="KAKAO",
                status=CompletenessStatus.COMPLETE_WITHIN_EXPOSED_RESULTS,
                requested_count=1,
                collected_count=1,
                saved_count=1,
                page_count=1,
            )

    base_service, session_factory = _service(tmp_path)
    service = FakeMapSearchService(repository=base_service.repository)
    base = asyncio.run(service.run(AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="fixture")))
    payload = MapAreaSearchRequest(
        base_run_id=base.run_id,
        request=base.request.model_copy(update={"mode": "live", "dongs": ["서부2동"], "include_kakao": True}),
        bounds=MapBounds(sw_lat=35.0, sw_lng=128.0, ne_lat=36.0, ne_lng=129.0),
    )

    result = asyncio.run(service.search_map_area(payload))
    loaded = service.get(result.run_id)

    assert result.run_id != base.run_id
    assert service.seen_rect == "128.0,35.0,129.0,36.0"
    assert loaded is not None
    assert any(business.name == "지도영역모터스" for business in loaded.businesses)
    assert any(step.name == "현재 지도 영역 카카오 장소 검색" for step in loaded.steps)
    assert service.repository.list_runs()[0]["kakao_status"] in {
        CompletenessStatus.COMPLETE_WITHIN_EXPOSED_RESULTS.value,
        CompletenessStatus.FIXTURE.value,
    }
    with session_factory() as session:
        assert session.scalar(
            select(func.count()).select_from(CollectionRunBusiness).where(
                CollectionRunBusiness.collection_run_id == int(result.run_id)
            )
        ) == len(result.businesses)


def test_optional_place_search_keys_are_skipped_without_failing(monkeypatch, tmp_path):
    class MissingKakaoClient:
        def validate_credentials(self):
            return False

    class MissingNaverClient:
        client_id = None
        client_secret = None

    monkeypatch.setattr(analysis_service_module, "KakaoPlaceClient", MissingKakaoClient)
    monkeypatch.setattr(analysis_service_module, "NaverLocalClient", MissingNaverClient)
    service, _session_factory = _service(tmp_path)
    request = AnalysisRequest(
        sido="경상북도",
        sigungu="경산시",
        keywords=["오토바이"],
        mode="live",
        include_kakao=True,
        include_naver=True,
    )

    kakao_businesses, kakao_step = asyncio.run(service._collect_kakao_live(request))
    naver_businesses, naver_step = asyncio.run(service._collect_naver_live(request))

    assert kakao_businesses == []
    assert naver_businesses == []
    assert kakao_step.status == CompletenessStatus.LIMITED
    assert naver_step.status == CompletenessStatus.LIMITED
    assert "카카오 장소 검색은 건너뛰었어요" in (kakao_step.message or "")
    assert "네이버 검색은 건너뛰었어요" in (naver_step.message or "")


def test_merge_metadata_survives_restart_and_export(tmp_path):
    service, session_factory = _service(tmp_path)
    request = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="fixture")
    run_id = service.repository.create_run(request)
    result = _manual_result(run_id, request, "예시A모터스", "경산시")
    business = result.businesses[0]
    business.sources = ["SEMAS", "KAKAO", "NAVER"]
    business.source_record_ids = ["semas-1", "kakao-1", "naver-1"]
    business.primary_source = "SEMAS"
    business.merged_source_count = 3
    business.merge_confidence = "very_high"
    business.merge_reason = "normalized_name_and_road_address_match"
    business.overwritten_fields = ["phone", "latitude", "longitude"]
    business.field_sources = {"phone": "KAKAO", "category_small": "SEMAS", "kakao_place_url": "KAKAO"}
    business.kakao_place_url = "https://place.map.kakao.com/1"
    business.naver_link_url = "https://search.naver.com/search.naver?query=예시A모터스"
    business.kakao_category = "교통 > 오토바이"
    business.naver_category = "교통>오토바이"
    service.repository.save_result(run_id, result, run_status="completed")

    loaded = AnalysisService(repository=AnalysisRepository(session_factory)).get(str(run_id))
    assert loaded is not None
    loaded_business = loaded.businesses[0]
    assert loaded_business.primary_source == "SEMAS"
    assert loaded_business.merge_confidence == "very_high"
    assert loaded_business.kakao_place_url == "https://place.map.kakao.com/1"
    assert loaded_business.field_sources["phone"] == "KAKAO"

    export_paths = write_csvs(loaded, tmp_path / "exports" / str(run_id))
    businesses_csv = next(path for path in export_paths if path.name == "businesses.csv").read_text(encoding="utf-8-sig")
    assert "병합 신뢰도" not in businesses_csv
    assert "normalized_name_and_road_address_match" not in businesses_csv
    assert "very_high" not in businesses_csv
    assert "https://place.map.kakao.com/1" in businesses_csv
    audit_csv = next(path for path in export_paths if path.name == "business_source_audit.csv").read_text(encoding="utf-8-sig")
    assert "병합 신뢰도" in audit_csv
    assert "very_high" in audit_csv
    assert "normalized_name_and_road_address_match" in audit_csv

    xlsx = write_excel(loaded, tmp_path / "exports" / f"{run_id}.xlsx")
    workbook = load_workbook(xlsx, read_only=True)
    business_headers = list(next(workbook["4_업체목록"].iter_rows(values_only=True)))
    assert "병합 신뢰도" not in business_headers
    assert "병합 근거" not in business_headers
    audit_rows = list(workbook["9_업체출처감사"].iter_rows(values_only=True))
    assert "병합 신뢰도" in audit_rows[0]
    assert any(row and "very_high" in row for row in audit_rows)


class _PolicyProbeService(AnalysisService):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.naver_calls = 0

    async def _collect_population_live(self, request, operation=None):
        return [
            PopulationDong(
                sido=request.sido,
                sigungu=request.sigungu,
                dong="하양읍",
                admin_code="47290250",
                reference_month="202605",
                male_20_64=100,
                female_20_64=120,
                male_65_plus=40,
                female_65_plus=60,
                male_total=180,
                female_total=220,
                total_population=400,
                completeness_status=CompletenessStatus.COMPLETE,
                exact_age_split_available=True,
            )
        ], CollectionStepResult(
            name="행정동 성별 연령별 주민등록 인구",
            source="POPULATION",
            status=CompletenessStatus.COMPLETE,
            requested_count=1,
            collected_count=1,
            saved_count=1,
            page_count=1,
        )

    async def _collect_semas_live(self, request, operation=None):
        return [
            BusinessRecord(
                id="SEMAS:policy",
                name="정책 상가정보",
                road_address="경북 경산시 하양읍 정책로 1",
                sido=request.sido,
                sigungu=request.sigungu,
                admin_dong_name="하양읍",
                sources=["SEMAS"],
                source_record_ids=["policy-semas"],
                matched_keyword="오토바이",
                mapping_status=MappingStatus.CONFIRMED_BY_SOURCE,
            )
        ], CollectionStepResult(
            name="소상공인 상가정보",
            source="SEMAS",
            status=CompletenessStatus.COMPLETE,
            requested_count=1,
            collected_count=1,
            saved_count=1,
            page_count=1,
        )

    async def _collect_kakao_live(
        self,
        request,
        *,
        rect=None,
        step_name="카카오 장소 검색",
        operation=None,
    ):
        return [
            BusinessRecord(
                id="KAKAO:policy",
                name="정책 카카오",
                road_address="경북 경산시 하양읍 카카오로 1",
                sido=request.sido,
                sigungu=request.sigungu,
                admin_dong_name="하양읍",
                sources=["KAKAO"],
                source_record_ids=["policy-kakao"],
                matched_keyword="오토바이",
                phone="000-000-0000",
                mapping_status=MappingStatus.CONFIRMED_BY_SOURCE,
            )
        ], CollectionStepResult(
            name=step_name,
            source="KAKAO",
            status=CompletenessStatus.COMPLETE_WITHIN_EXPOSED_RESULTS,
            requested_count=1,
            collected_count=1,
            saved_count=1,
            page_count=1,
        )

    async def _collect_naver_live(self, request, operation=None):
        self.naver_calls += 1
        return [
            BusinessRecord(
                id="NAVER:policy",
                name="정책 네이버",
                road_address="경북 경산시 하양읍 네이버로 1",
                sido=request.sido,
                sigungu=request.sigungu,
                admin_dong_name="하양읍",
                sources=["NAVER"],
                source_record_ids=["policy-naver"],
                matched_keyword="오토바이",
                naver_link_url="https://search.naver.com/search.naver?query=policy",
                mapping_status=MappingStatus.CONFIRMED_BY_SOURCE,
            )
        ], CollectionStepResult(
            name="네이버 지역검색",
            source="NAVER",
            status=CompletenessStatus.LIMITED,
            requested_count=1,
            collected_count=1,
            saved_count=1,
            page_count=1,
        )


def _manual_result(
    run_id: int,
    request: AnalysisRequest,
    name: str,
    sigungu: str,
) -> AnalysisResult:
    now = datetime.now(UTC)
    business = BusinessRecord(
        id=f"manual:{run_id}",
        name=name,
        road_address=f"{sigungu} 테스트로 {run_id}",
        sido=request.sido,
        sigungu=sigungu,
        admin_dong_code=f"code-{run_id}",
        admin_dong_name=f"{sigungu}동",
        latitude=35.0,
        longitude=128.0,
        sources=["SEMAS"],
        source_record_ids=[f"source-{run_id}"],
        searched_keyword="오토바이",
        matched_keyword="오토바이",
        matched_field="상호명",
        match_evidence=name,
        mapping_status=MappingStatus.CONFIRMED_BY_SOURCE,
        raw={"fixture": True, "run_id": run_id},
    )
    step = CollectionStepResult(
        name="소상공인 상가정보",
        source="SEMAS",
        status=CompletenessStatus.FIXTURE,
        requested_count=1,
        collected_count=1,
        saved_count=1,
        page_count=1,
        completeness=CompletenessStatus.FIXTURE,
    )
    summary = AnalysisSummary(
        total_population=0,
        total_20_64=0,
        total_65_plus=0,
        senior_ratio=0,
        business_count=1,
        unresolved_business_count=0,
        api_call_count=1,
        data_reference_date=None,
        completeness_status=CompletenessStatus.FIXTURE,
    )
    return AnalysisResult(
        run_id=str(run_id),
        request=request,
        summary=summary,
        population=[],
        businesses=[business],
        steps=[step],
        created_at=now,
    )
