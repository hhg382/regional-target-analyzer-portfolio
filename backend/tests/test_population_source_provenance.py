from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

import pytest
from app import database
from app.config import get_settings
from app.core.enums import CompletenessStatus
from app.exports.writers import write_csvs, write_excel
from app.integrations.population.aggregator import (
    ExactAgeSourceError,
    assert_exact_age_source_rows,
    exact_age_reference_months,
    validate_exact_age_totals,
)
from app.integrations.population.client import (
    MOIS_EXACT_AGE_POPULATION_DATASET_ID,
    MOIS_LATEST_EXACT_AGE_YEAR_MONTH,
    MOIS_POPULATION_DATASET_ID,
    build_exact_age_source,
    build_population_structure_source,
)
from app.schemas import (
    AnalysisRequest,
    AnalysisResult,
    AnalysisSummary,
    CollectionStepResult,
    PopulationDong,
)
from app.services.analysis_repository import AnalysisRepository
from app.services.analysis_service import AnalysisService
from openpyxl import load_workbook
from sqlalchemy.orm import sessionmaker


def _exact_age_row(reference_month: str = MOIS_LATEST_EXACT_AGE_YEAR_MONTH) -> dict[str, int | str]:
    row: dict[str, int | str] = {
        "시도명": "경상북도",
        "시군구명": "경산시",
        "읍면동명": "하양읍",
        "행정기관코드": "4729025000",
        "기준연월": reference_month,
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


def test_mois_decade_buckets_are_not_exact_age_source():
    rows = [
        {
            "statsYm": "202605",
            "admmCd": "4729000000",
            "male60AgeNmprCnt": "20957",
            "feml60AgeNmprCnt": "21418",
        }
    ]

    with pytest.raises(ExactAgeSourceError, match="10세 구간"):
        assert_exact_age_source_rows(rows, expected_reference_month="202605")


def test_exact_age_boundaries_and_partition_totals_match():
    rows = [_exact_age_row()]

    assert_exact_age_source_rows(rows, expected_reference_month="202605")
    validation = validate_exact_age_totals(rows)

    assert validation.male_under_20 == 19
    assert validation.female_under_20 == 20
    assert validation.male_20_64 == 84
    assert validation.female_20_64 == 86
    assert validation.male_65_plus == 286
    assert validation.female_65_plus == 289
    assert validation.status == "match"


def test_exact_age_reference_month_mismatch_is_detected():
    with pytest.raises(ExactAgeSourceError, match="기준연월 불일치"):
        assert_exact_age_source_rows([_exact_age_row("202604")], expected_reference_month="202605")


def test_exact_age_reference_month_normalizes_date_values():
    assert exact_age_reference_months([_exact_age_row("2026-05-31")]) == {"202605"}
    assert_exact_age_source_rows([_exact_age_row("2026-05-31")], expected_reference_month="202605")


def test_population_source_metadata_roundtrips_through_export(tmp_path):
    collected_at = datetime.now(UTC)
    structure_source = build_population_structure_source(collected_at=collected_at)
    exact_age_source = build_exact_age_source(collected_at=collected_at)
    request = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="live")
    population = [
        PopulationDong(
            sido="경상북도",
            sigungu="경산시",
            dong="하양읍",
            admin_code="4729025000",
            reference_month="202605",
            male_20_64=84,
            female_20_64=86,
            male_65_plus=286,
            female_65_plus=289,
            male_total=389,
            female_total=395,
            total_population=784,
            completeness_status=CompletenessStatus.COMPLETE,
            population_structure_source=structure_source,
            exact_age_source=exact_age_source,
            population_structure_dataset_id=structure_source.dataset_id,
            exact_age_dataset_id=exact_age_source.dataset_id,
            exact_age_split_available=True,
        )
    ]
    result = AnalysisResult(
        run_id="source-test",
        request=request,
        summary=AnalysisSummary(
            total_population=784,
            total_20_64=170,
            total_65_plus=575,
            senior_ratio=575 / 784,
            business_count=0,
            unresolved_business_count=0,
            api_call_count=0,
            data_reference_date="202605",
            completeness_status=CompletenessStatus.COMPLETE,
        ),
        population=population,
        businesses=[],
        steps=[
            CollectionStepResult(
                name="행정동 성별 연령별 주민등록 인구",
                source="POPULATION",
                status=CompletenessStatus.COMPLETE,
            )
        ],
        created_at=collected_at,
    )

    xlsx = write_excel(result, tmp_path / "analysis.xlsx")
    csvs = write_csvs(result, tmp_path / "csv")
    population_csv = next(path for path in csvs if path.name == "population_by_dong.csv")

    workbook = load_workbook(xlsx, read_only=True)
    source_rows = list(workbook["7_데이터출처"].iter_rows(values_only=True))
    population_text = population_csv.read_text(encoding="utf-8-sig")

    assert any(row and row[0] == "행정구역·총인구 출처" and row[4] == MOIS_POPULATION_DATASET_ID for row in source_rows)
    assert any(row and row[0] == "정확 연령 집계 출처" and row[4] == MOIS_EXACT_AGE_POPULATION_DATASET_ID for row in source_rows)
    assert "exact_age_split_available" in population_text
    assert "exact_age_dataset_id" in population_text
    assert MOIS_EXACT_AGE_POPULATION_DATASET_ID in population_text


def test_exact_age_source_is_connected_after_repository_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("RTA_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    engine = database.make_engine()
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", session_factory)
    database.init_db()

    collected_at = datetime.now(UTC)
    structure_source = build_population_structure_source(collected_at=collected_at)
    exact_age_source = build_exact_age_source(collected_at=collected_at)
    request = AnalysisRequest(sido="경상북도", sigungu="경산시", keywords=["오토바이"], mode="live")
    repository = AnalysisRepository(session_factory)
    run_id = repository.create_run(request)
    result = AnalysisResult(
        run_id=str(run_id),
        request=request,
        summary=AnalysisSummary(
            total_population=784,
            total_20_64=170,
            total_65_plus=575,
            senior_ratio=575 / 784,
            business_count=0,
            unresolved_business_count=0,
            api_call_count=1,
            data_reference_date="202605",
            completeness_status=CompletenessStatus.COMPLETE,
        ),
        population=[
            PopulationDong(
                sido="경상북도",
                sigungu="경산시",
                dong="하양읍",
                admin_code="4729025000",
                reference_month="202605",
                male_20_64=84,
                female_20_64=86,
                male_65_plus=286,
                female_65_plus=289,
                male_total=389,
                female_total=395,
                total_population=784,
                completeness_status=CompletenessStatus.COMPLETE,
                population_structure_source=structure_source,
                exact_age_source=exact_age_source,
                population_structure_dataset_id=structure_source.dataset_id,
                exact_age_dataset_id=exact_age_source.dataset_id,
                exact_age_split_available=True,
            )
        ],
        businesses=[],
        steps=[
            CollectionStepResult(
                name="행정동 성별 연령별 주민등록 인구",
                source="POPULATION",
                status=CompletenessStatus.COMPLETE,
                requested_count=1,
                collected_count=1,
                saved_count=1,
                page_count=1,
                data_reference_date="202605",
            )
        ],
        created_at=collected_at,
    )
    repository.save_result(run_id, result, run_status="completed")

    try:
        restarted_repository = AnalysisRepository(session_factory)
        restarted_service = AnalysisService(repository=restarted_repository)
        loaded = restarted_service.get(str(run_id))

        assert loaded is not None
        assert loaded.run_id == str(run_id)
        assert {row.exact_age_dataset_id for row in loaded.population} == {
            MOIS_EXACT_AGE_POPULATION_DATASET_ID
        }
        assert {row.population_structure_dataset_id for row in loaded.population} == {
            MOIS_POPULATION_DATASET_ID
        }
        assert all(row.exact_age_split_available for row in loaded.population)
        assert all(
            row.exact_age_source and row.exact_age_source.exact_age_split_available
            for row in loaded.population
        )
    finally:
        engine.dispose()
        get_settings.cache_clear()


@pytest.mark.local_state
def test_run_9_exact_age_source_is_connected_when_local_run_exists():
    db_path = get_settings().db_path
    if not db_path.exists():
        pytest.skip(f"local database is not present: {db_path}")
    with sqlite3.connect(db_path) as connection:
        has_collection_runs = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='collection_runs'"
        ).fetchone()
        if not has_collection_runs:
            pytest.skip("local database has no collection_runs table")
        has_run = connection.execute("SELECT 1 FROM collection_runs WHERE id = 9").fetchone()
        if not has_run:
            pytest.skip("local run 9 is not present")

    result = AnalysisService().get("9")
    if result is None:
        pytest.skip("local run 9 is not present")
    if not result.population:
        pytest.skip("local run 9 has no population rows")

    assert {row.exact_age_dataset_id for row in result.population} == {MOIS_EXACT_AGE_POPULATION_DATASET_ID}
    assert {row.population_structure_dataset_id for row in result.population} == {MOIS_POPULATION_DATASET_ID}
    assert all(row.exact_age_split_available for row in result.population)
    assert all(row.exact_age_source and row.exact_age_source.exact_age_split_available for row in result.population)


@pytest.mark.local_state
def test_run_9_export_source_metadata_when_local_export_exists():
    export_path = get_settings().resolved_data_dir / "exports" / "final-live" / "9" / "csv" / "population_by_dong.csv"
    if not export_path.exists():
        pytest.skip("local run 9 export is not present")

    text = export_path.read_text(encoding="utf-8-sig")

    assert "exact_age_split_available" in text
    assert "exact_age_dataset_id" in text
    assert MOIS_EXACT_AGE_POPULATION_DATASET_ID in text
