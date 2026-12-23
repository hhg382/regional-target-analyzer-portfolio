from __future__ import annotations

import asyncio
import uuid
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

from ..config import get_settings
from ..exports.writers import write_csv_zip, write_csvs, write_excel, write_geojson
from ..paths import is_frozen, resource_path
from ..schemas import AnalysisRequest, MapAreaSearchRequest, SaveSettingsRequest
from ..services.analysis_service import analysis_service
from ..services.credentials import SecretStore
from ..services.keywords import DEFAULT_KEYWORDS, EXTENDED_KEYWORDS
from ..services.operation_registry import (
    DuplicateOperationError,
    InvalidOperationIdError,
    operation_registry,
    validate_operation_id,
)
from ..services.regions import list_dongs, list_sidos, list_sigungu
from ..services.settings_service import SettingsService

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok", "bind": "127.0.0.1-only"}


@router.get("/health/resources")
def health_resources():
    settings = get_settings()
    static_dir = settings.static_dir
    assets_dir = static_dir / "assets"
    return {
        "status": "ok",
        "frozen": is_frozen(),
        "static_index": (static_dir / "index.html").is_file(),
        "static_assets": assets_dir.is_dir() and any(path.is_file() for path in assets_dir.iterdir()),
        "population_fixture": resource_path("backend", "fixtures", "population", "gyeongsan.json").is_file(),
        "semas_fixture": resource_path("backend", "fixtures", "semas", "gyeongsan.json").is_file(),
        "naver_fixture": resource_path("backend", "fixtures", "naver", "gyeongsan.json").is_file(),
    }


@router.get("/runtime-config.js", response_class=PlainTextResponse)
def runtime_config():
    settings = SettingsService().status()
    kakao_status = next((item for item in settings.keys if item.name == "KAKAO_JAVASCRIPT_KEY"), None)
    key = "" if not kakao_status or not kakao_status.configured else "__CONFIGURED_ON_BACKEND__"
    return f"window.__RTA_RUNTIME__ = {{ kakaoJavaScriptKeyStatus: {key!r}, apiBase: '/api' }};"


@router.get("/api/map/kakao-key")
def kakao_javascript_key():
    key = SecretStore().get("KAKAO_JAVASCRIPT_KEY") or ""
    return {"configured": bool(key), "javascriptKey": key}


@router.get("/api/settings")
def get_settings_status():
    return SettingsService().status()


@router.put("/api/settings")
def save_settings(request: SaveSettingsRequest):
    return SettingsService().save(request)


@router.delete("/api/settings/{key}")
def delete_setting(key: str):
    return SettingsService().delete(key)


@router.post("/api/settings/test")
def test_settings():
    return SettingsService().test_all()


@router.post("/api/settings/test/{api_name}")
def test_single_api_setting(api_name: str):
    if api_name not in {"exact_age_api", "population_api", "semas_api"}:
        raise HTTPException(status_code=404, detail="지원하지 않는 API 연결 테스트입니다.")
    return SettingsService().test_api(api_name)


@router.get("/api/keywords")
def keywords():
    return {"default": DEFAULT_KEYWORDS, "extended": EXTENDED_KEYWORDS}


@router.get("/api/regions/sidos")
def sidos():
    return list_sidos()


@router.get("/api/regions/sigungu")
def sigungu(sido: str):
    return list_sigungu(sido)


@router.get("/api/regions/dongs")
def dongs(sido: str, sigungu: str):
    return list_dongs(sido, sigungu)


@router.post("/api/analysis")
async def start_analysis(
    request: AnalysisRequest,
    operation_id: Annotated[str | None, Header(alias="X-RTA-Operation-ID")] = None,
):
    operation_id = _operation_id_or_new(operation_id)
    try:
        operation = await operation_registry.register_current(operation_id, kind="analysis")
    except DuplicateOperationError as exc:
        raise HTTPException(status_code=409, detail="이미 실행 중인 작업 ID입니다.") from exc
    try:
        result = await analysis_service.run(request, operation=operation)
    except asyncio.CancelledError:
        await operation_registry.finish(operation_id, status="cancelled")
        return JSONResponse({"status": "cancelled"}, status_code=499)
    except Exception:
        await operation_registry.finish(operation_id, status="failed")
        raise
    await operation_registry.finish(operation_id, status="completed")
    return result


@router.post("/api/analysis/map-area-search")
async def search_map_area(
    request: MapAreaSearchRequest,
    operation_id: Annotated[str | None, Header(alias="X-RTA-Operation-ID")] = None,
):
    operation_id = _operation_id_or_new(operation_id)
    try:
        operation = await operation_registry.register_current(operation_id, kind="map_search")
    except DuplicateOperationError as exc:
        raise HTTPException(status_code=409, detail="이미 실행 중인 작업 ID입니다.") from exc
    try:
        result = await analysis_service.search_map_area(request, operation=operation)
    except asyncio.CancelledError:
        await operation_registry.finish(operation_id, status="cancelled")
        return JSONResponse({"status": "cancelled"}, status_code=499)
    except Exception:
        await operation_registry.finish(operation_id, status="failed")
        raise
    await operation_registry.finish(operation_id, status="completed")
    return result


@router.post("/api/analysis/operations/{operation_id}/cancel")
async def cancel_analysis_operation(operation_id: str):
    try:
        return await operation_registry.cancel(operation_id)
    except InvalidOperationIdError as exc:
        raise HTTPException(status_code=422, detail="operation_id는 UUID 형식이어야 합니다.") from exc


@router.get("/api/analysis")
def list_analysis():
    return analysis_service.list_results()


@router.get("/api/analysis-runs")
def list_analysis_runs():
    return analysis_service.list_run_summaries()


@router.get("/api/analysis/{run_id}")
def get_analysis(run_id: str):
    status = analysis_service.repository.get_run_status(run_id)
    if status in {"cancelled", "interrupted", "running"}:
        raise HTTPException(status_code=409, detail=f"분석 결과가 {status} 상태입니다.")
    result = analysis_service.get(run_id)
    if result is None:
        raise HTTPException(status_code=404, detail="분석 결과를 찾을 수 없습니다.")
    return result


@router.get("/api/analysis-runs/{run_id}")
def get_analysis_run(run_id: str):
    return get_analysis(run_id)


@router.get("/api/analysis-runs/{run_id}/population")
def get_analysis_run_population(run_id: str):
    result = analysis_service.get(run_id)
    if result is None:
        raise HTTPException(status_code=404, detail="분석 결과를 찾을 수 없습니다.")
    return result.population


@router.get("/api/analysis-runs/{run_id}/businesses")
def get_analysis_run_businesses(run_id: str):
    result = analysis_service.get(run_id)
    if result is None:
        raise HTTPException(status_code=404, detail="분석 결과를 찾을 수 없습니다.")
    return result.businesses


@router.delete("/api/analysis-runs/{run_id}")
def delete_analysis_run(run_id: str):
    if not analysis_service.delete(run_id):
        raise HTTPException(status_code=404, detail="분석 결과를 찾을 수 없습니다.")
    return {"deleted": True, "run_id": run_id}


@router.get("/api/analysis/{run_id}/export/excel")
def export_excel(run_id: str):
    result = _exportable_result(run_id)
    settings = get_settings()
    path = settings.resolved_data_dir / "exports" / f"{run_id}.xlsx"
    write_excel(result, path)
    return FileResponse(path, filename="RegionalTargetAnalyzer-result.xlsx")


@router.get("/api/analysis-runs/{run_id}/exports/excel")
def export_run_excel(run_id: str):
    return export_excel(run_id)


@router.get("/api/analysis/{run_id}/export/csv")
def export_csv(run_id: str):
    result = _exportable_result(run_id)
    settings = get_settings()
    directory = settings.resolved_data_dir / "exports" / run_id
    paths = write_csvs(result, directory)
    return JSONResponse({"files": [str(path) for path in paths]})


@router.get("/api/analysis-runs/{run_id}/exports/csv")
def export_run_csv(run_id: str):
    return export_csv(run_id)


@router.get("/api/analysis/{run_id}/export/csv.zip")
def export_csv_zip(run_id: str):
    result = _exportable_result(run_id)
    settings = get_settings()
    path = settings.resolved_data_dir / "exports" / f"{run_id}.zip"
    write_csv_zip(result, path)
    return FileResponse(path, filename="RegionalTargetAnalyzer-csv.zip", media_type="application/zip")


@router.get("/api/analysis-runs/{run_id}/exports/csv.zip")
def export_run_csv_zip(run_id: str):
    return export_csv_zip(run_id)


@router.get("/api/analysis/{run_id}/export/geojson")
def export_geojson(run_id: str):
    result = _exportable_result(run_id)
    settings = get_settings()
    path = settings.resolved_data_dir / "exports" / f"{run_id}.geojson"
    _, excluded = write_geojson(result, path)
    return FileResponse(path, filename="businesses.geojson", headers={"X-Excluded-Without-Coordinates": str(excluded)})


@router.get("/api/analysis-runs/{run_id}/exports/geojson")
def export_run_geojson(run_id: str):
    return export_geojson(run_id)


@router.get("/{full_path:path}")
def spa_fallback(full_path: str):
    if full_path == "api" or full_path.startswith("api/"):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    settings = get_settings()
    static_dir = settings.static_dir
    requested = (static_dir / full_path).resolve()
    if full_path and requested.exists() and requested.is_file() and static_dir.resolve() in requested.parents:
        return FileResponse(requested)
    index = static_dir / "index.html"
    if index.exists():
        return FileResponse(index)
    return PlainTextResponse("Frontend build not found. Run scripts/build_frontend.sh.", status_code=200)


def _operation_id_or_new(operation_id: str | None) -> str:
    if operation_id is None:
        return str(uuid.uuid4())
    try:
        validate_operation_id(operation_id)
    except InvalidOperationIdError as exc:
        raise HTTPException(status_code=422, detail="X-RTA-Operation-ID는 UUID 형식이어야 합니다.") from exc
    return operation_id


def _exportable_result(run_id: str):
    status = analysis_service.repository.get_run_status(run_id)
    if status in {"cancelled", "interrupted", "running"}:
        raise HTTPException(status_code=409, detail=f"{status} 상태의 분석 결과는 내보낼 수 없습니다.")
    result = analysis_service.get(run_id)
    if result is None:
        raise HTTPException(status_code=404, detail="분석 결과를 찾을 수 없습니다.")
    return result
