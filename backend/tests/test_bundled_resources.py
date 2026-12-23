from __future__ import annotations

import asyncio
import importlib
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

from app import config, paths
from app.api import routes
from app.core.enums import CompletenessStatus, SourceName
from app.database import Base
from app.models import tables  # noqa: F401
from app.schemas import AnalysisRequest
from app.services.analysis_repository import AnalysisRepository
from app.services.analysis_service import AnalysisService
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

SOURCE_FIXTURES = Path(__file__).resolve().parents[2] / "backend" / "fixtures"


def _repository(tmp_path: Path) -> AnalysisRepository:
    engine = create_engine(f"sqlite:///{tmp_path / 'analysis.sqlite3'}", future=True)

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    return AnalysisRepository(session_factory)


def _copy_packaged_fixtures(resource_root: Path) -> Path:
    target = resource_root / "backend" / "fixtures"
    for fixture_type in ("population", "semas", "naver"):
        shutil.copytree(SOURCE_FIXTURES / fixture_type, target / fixture_type)
    return target


def _fixture_request() -> AnalysisRequest:
    return AnalysisRequest(
        sido="경상북도",
        sigungu="경산시",
        dongs=["하양읍"],
        keywords=["오토바이"],
        mode="fixture",
        include_naver=True,
        include_semas=True,
        include_kakao=True,
    )


def _windows_smoke_fixture_request() -> AnalysisRequest:
    return AnalysisRequest(
        sido="경상북도",
        sigungu="경산시",
        dongs=["하양읍"],
        keywords=["오토바이"],
        mode="fixture",
        include_naver=False,
        include_semas=True,
        include_kakao=True,
    )


def test_resource_root_is_source_root_in_development() -> None:
    assert paths.get_resource_root() == paths.get_source_root()


def test_resource_root_uses_meipass_when_frozen(monkeypatch, tmp_path: Path) -> None:
    with monkeypatch.context() as frozen:
        frozen.setattr(sys, "frozen", True, raising=False)
        frozen.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
        reloaded = importlib.reload(paths)
        assert reloaded.RESOURCE_ROOT == tmp_path.resolve()
        assert reloaded.get_resource_root() == tmp_path.resolve()
    importlib.reload(paths)


def test_default_fixture_path_uses_resource_root(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)

    service = AnalysisService(repository=_repository(tmp_path))

    assert service.fixtures_dir == tmp_path.resolve() / "backend" / "fixtures"


def test_static_path_uses_resource_root(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    static_dir = tmp_path / "backend" / "app" / "static"
    static_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text("<div id=\"root\"></div>", encoding="utf-8")

    settings = config.Settings()

    assert settings.static_dir == static_dir.resolve()


def test_user_data_and_db_paths_do_not_use_resource_root(monkeypatch, tmp_path: Path) -> None:
    resource_root = tmp_path / "resources"
    data_root = tmp_path / "data"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(resource_root), raising=False)
    monkeypatch.setenv("RTA_DATA_DIR", str(data_root))

    settings = config.Settings()

    assert settings.resolved_data_dir == data_root
    assert settings.db_path == data_root / "regional_target_analyzer.sqlite3"
    assert resource_root not in settings.db_path.parents


def test_frozen_default_db_path_is_not_meipass(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.delenv("RTA_DATA_DIR", raising=False)

    settings = config.Settings()

    assert settings.db_path != tmp_path / "regional_target_analyzer.sqlite3"
    assert tmp_path not in settings.db_path.parents


def test_packaged_style_fixtures_load_population_semas_and_naver(tmp_path: Path) -> None:
    fixtures_dir = _copy_packaged_fixtures(tmp_path / "resources")
    service = AnalysisService(fixtures_dir=fixtures_dir, repository=_repository(tmp_path))
    request = _fixture_request()

    population, population_step = asyncio.run(service._collect_population(request))
    semas_businesses, semas_step = asyncio.run(service._collect_semas(request))
    naver_businesses, naver_step = asyncio.run(service._collect_naver(request))

    assert population
    assert population_step.source == SourceName.POPULATION.value
    assert semas_businesses
    assert semas_step.source == SourceName.SEMAS.value
    assert naver_businesses
    assert naver_step.source == SourceName.NAVER.value


def test_missing_fixture_reports_explicit_error(tmp_path: Path) -> None:
    service = AnalysisService(fixtures_dir=tmp_path / "missing", repository=_repository(tmp_path))

    businesses, step = asyncio.run(service._collect_semas(_fixture_request()))

    assert businesses == []
    assert step.error_code == "FIXTURE_NOT_AVAILABLE"
    assert "fixture_type=semas" in (step.error_message or "")
    assert "exists=False" in (step.error_message or "")


def test_fixture_analysis_summary_has_businesses_and_population(tmp_path: Path) -> None:
    fixtures_dir = _copy_packaged_fixtures(tmp_path / "resources")
    service = AnalysisService(fixtures_dir=fixtures_dir, repository=_repository(tmp_path))

    result = asyncio.run(service.run(_fixture_request()))

    assert result.summary.business_count > 0
    assert result.population
    assert any(step.source == SourceName.SEMAS.value for step in result.steps)
    assert not any(step.source == SourceName.NAVER.value for step in result.steps)
    assert result.request.include_naver is False


def test_windows_smoke_fixture_contract_uses_semas_without_naver(tmp_path: Path) -> None:
    fixtures_dir = _copy_packaged_fixtures(tmp_path / "resources")
    service = AnalysisService(fixtures_dir=fixtures_dir, repository=_repository(tmp_path))

    result = asyncio.run(service.run(_windows_smoke_fixture_request()))

    assert result.run_id
    assert result.summary.completeness_status == CompletenessStatus.FIXTURE
    assert [row.dong for row in result.population] == ["하양읍"]
    assert result.summary.total_population == 10100
    assert result.summary.total_population == result.population[0].total_population
    assert result.summary.business_count >= 1
    expected = next(
        (
            business
            for business in result.businesses
            if business.admin_dong_name == "하양읍" and business.name == "예시A모터스"
        ),
        None,
    )
    assert expected is not None
    assert SourceName.SEMAS.value in expected.sources
    assert all(SourceName.NAVER.value not in business.sources for business in result.businesses)
    semas_step = next(step for step in result.steps if step.source == SourceName.SEMAS.value)
    assert semas_step.collected_count >= 1


def test_resource_health_endpoint_reports_packaged_resources(monkeypatch, tmp_path: Path) -> None:
    resource_root = tmp_path / "resources"
    _copy_packaged_fixtures(resource_root)
    static_dir = resource_root / "backend" / "app" / "static"
    assets_dir = static_dir / "assets"
    assets_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text("<div id=\"root\"></div>", encoding="utf-8")
    (assets_dir / "index.js").write_text("console.log('ok')", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(resource_root), raising=False)

    response = routes.health_resources()

    assert response["frozen"] is True
    assert response["static_index"] is True
    assert response["static_assets"] is True
    assert response["population_fixture"] is True
    assert response["semas_fixture"] is True
    assert response["naver_fixture"] is True


def test_spa_static_files_and_api_routes_are_separate(monkeypatch, tmp_path: Path) -> None:
    static_dir = tmp_path / "static"
    assets_dir = static_dir / "assets"
    assets_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text(
        '<html><body><div id="root"></div><script src="/assets/index.js"></script></body></html>',
        encoding="utf-8",
    )
    (assets_dir / "index.js").write_text("window.loaded = true;", encoding="utf-8")
    monkeypatch.setattr(routes, "get_settings", lambda: SimpleNamespace(static_dir=static_dir))

    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)

    assert '<div id="root">' in client.get("/").text
    assert "window.loaded" in client.get("/assets/index.js").text
    assert client.get("/missing/spa/path").text == client.get("/").text
    assert client.get("/api/keywords").status_code == 200
    missing_api = client.get("/api/not-found")
    assert missing_api.status_code == 404
    assert '<div id="root">' not in missing_api.text
