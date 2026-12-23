from __future__ import annotations

import csv
import json
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select

from ..database import SessionLocal
from ..models.tables import PopulationAgeGroup, PopulationSourceSnapshot
from ..schemas import AnalysisResult, BusinessRecord
from ..utils.security import sanitize_for_excel


def _safe_row(values: list[Any]) -> list[Any]:
    return [sanitize_for_excel(value) for value in values]


def write_excel(result: AnalysisResult, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    summary = workbook.active
    summary.title = "1_시군구요약"
    summary.append(["항목", "값"])
    for key, value in result.summary.model_dump().items():
        summary.append(_safe_row([key, value]))
    summary.append(_safe_row(["resident_category", _resident_category_label(result.request.resident_category)]))

    pop_sheet = workbook.create_sheet("2_읍면동인구")
    pop_headers = [
        "읍면동",
        "기준연월",
        "남성 20~64세",
        "여성 20~64세",
        "20~64세 합계",
        "남성 65세 이상",
        "여성 65세 이상",
        "65세 이상 합계",
        "전체 인구",
        "65세 이상 비율",
        "관련 업체 수",
        "인구 1만 명당 관련 업체 수",
        "정확 연령 데이터 여부",
        "등록 구분",
        "출처 dataset ID",
        "수집 방식",
    ]
    pop_sheet.append(pop_headers)
    business_count_by_dong = _business_count_by_dong(result.businesses)
    for row in result.population:
        business_count = business_count_by_dong.get(row.dong, 0)
        per_10k = business_count / row.total_population * 10000 if row.total_population else 0
        senior_ratio = row.total_65_plus / row.total_population if row.total_population else 0
        pop_sheet.append(
            _safe_row(
                [
                    row.dong,
                    row.reference_month,
                    row.male_20_64,
                    row.female_20_64,
                    row.total_20_64,
                    row.male_65_plus,
                    row.female_65_plus,
                    row.total_65_plus,
                    row.total_population,
                    senior_ratio,
                    business_count,
                    per_10k,
                    row.exact_age_split_available,
                    _resident_category_label(result.request.resident_category),
                    row.exact_age_dataset_id,
                    row.exact_age_source.source_type if row.exact_age_source else "",
                ]
            )
        )

    age_group_sheet = workbook.create_sheet("3_5세연령구간")
    age_group_sheet.append(["읍면동", "행정기관코드", "성별", "연령구간", "인구"])
    for row in _age_group_rows(result):
        age_group_sheet.append(_safe_row(row))

    biz_sheet = workbook.create_sheet("4_업체목록")
    biz_headers = [
        "최종 업체명",
        "읍면동",
        "최종 도로명 주소",
        "최종 지번 주소",
        "검색 키워드",
        "매칭 키워드",
        "SEMAS 업종",
        "SEMAS 업종 코드",
        "Kakao 카테고리",
        "Naver 카테고리",
        "최종 전화번호",
        "홈페이지",
        "Kakao 링크",
        "Naver 링크",
        "최종 위도",
        "최종 경도",
        "출처 목록",
        "병합 여부",
        "requested dong",
        "confirmed dong",
        "행정동 매핑 상태",
        "query keyword",
        "수집시각",
    ]
    biz_sheet.append(biz_headers)
    for business in result.businesses:
        biz_sheet.append(
            _safe_row(
                [
                    business.name,
                    business.admin_dong_name,
                    business.road_address,
                    business.lot_address,
                    business.searched_keyword,
                    business.matched_keyword,
                    business.category_small or business.category_medium,
                    business.industry_code,
                    business.kakao_category,
                    business.naver_category,
                    business.phone,
                    business.homepage_url,
                    business.kakao_place_url,
                    business.naver_link_url,
                    business.latitude,
                    business.longitude,
                    ", ".join(business.sources),
                    business.merged_source_count > 1,
                    business.raw.get("requested_dong"),
                    business.admin_dong_name,
                    business.mapping_status.value,
                    business.searched_keyword,
                    business.collected_at.isoformat() if business.collected_at else "",
                ]
            )
        )

    status_sheet = workbook.create_sheet("5_수집상태")
    metric_keys = _query_metric_keys()
    status_sheet.append(["단계", "출처", "상태", "요청", "수집", "실패", "페이지", "재시도", "기준일", "등록 구분", *metric_keys, "메시지"])
    for step in result.steps:
        metrics = _message_metrics(step.message)
        status_sheet.append(
            _safe_row(
                [
                    step.name,
                    step.source,
                    step.status.value,
                    step.requested_count,
                    step.collected_count,
                    step.failed_count,
                    step.page_count,
                    step.retry_count,
                    step.data_reference_date,
                    _resident_category_label(result.request.resident_category),
                    *(metrics.get(key, "") for key in metric_keys),
                    step.message,
                ]
            )
        )

    keyword_sheet = workbook.create_sheet("6_검색키워드")
    keyword_sheet.append(["키워드"])
    for keyword in result.request.keywords:
        keyword_sheet.append(_safe_row([keyword]))

    source_sheet = workbook.create_sheet("7_데이터출처")
    source_sheet.append(["구분", "source_id", "source_name", "source_type", "dataset_id", "base_date", "exact_age_split_available", "등록 구분", "region_code"])
    structure_source = next((row.population_structure_source for row in result.population if row.population_structure_source), None)
    exact_age_source = next((row.exact_age_source for row in result.population if row.exact_age_source), None)
    if structure_source:
        source_sheet.append(_safe_row(["행정구역·총인구 출처", *_source_values(structure_source)]))
    if exact_age_source:
        source_sheet.append(_safe_row(["정확 연령 집계 출처", *_source_values(exact_age_source)]))
    business_sources = {source for business in result.businesses for source in business.sources}
    if "SEMAS" in business_sources:
        source_sheet.append(["사업체 출처", "SEMAS", "소상공인시장진흥공단 상가(상권)정보 API", "open_api", "", "", "", "", "47290"])
    if "KAKAO" in business_sources:
        source_sheet.append(["사업체 출처", "KAKAO", "카카오 장소 검색 API 보조 결과", "open_api", "", "", "", "", ""])
    if "NAVER" in business_sources:
        source_sheet.append(["사업체 출처", "NAVER", "네이버 지역검색 API 보조 결과, 쿼리당 최대 5개", "open_api", "", "", "", "", ""])
    source_sheet.append(["지도·행정동 매핑 출처", "KAKAO", "카카오 좌표→행정구역 변환 API", "open_api", "", "", "", "", ""])
    source_sheet.append(["개발/테스트 출처", "FIXTURE", "개발/테스트용 fixture 데이터", "fixture", "", "", "", "", ""])

    source_summary = workbook.create_sheet("8_업체출처요약")
    source_summary.append(["항목", "값"])
    for label, value in _source_summary(result.businesses).items():
        source_summary.append(_safe_row([label, value]))

    audit_sheet = workbook.create_sheet("9_업체출처감사")
    audit_sheet.append(_business_audit_headers())
    for business in result.businesses:
        audit_sheet.append(_safe_row(_business_audit_row(business)))

    for sheet in workbook.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color="334155", end_color="334155", fill_type="solid")
        for column_cells in sheet.columns:
            width = min(max(len(str(cell.value or "")) for cell in column_cells) + 2, 60)
            sheet.column_dimensions[get_column_letter(column_cells[0].column)].width = width

    workbook.save(path)
    return path


def write_csvs(result: AnalysisResult, directory: Path) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    pop_path = directory / "population_by_dong.csv"
    with pop_path.open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.writer(fp)
        writer.writerow(
            [
                "읍면동",
                "기준연월",
                "남성 20~64세",
                "여성 20~64세",
                "65세 이상",
                "전체 인구",
                "exact_age_split_available",
                "exact_age_dataset_id",
                "등록 구분",
                "수집 방식",
            ]
        )
        for row in result.population:
            writer.writerow(
                _safe_row(
                    [
                        row.dong,
                        row.reference_month,
                        row.male_20_64,
                        row.female_20_64,
                        row.total_65_plus,
                        row.total_population,
                        row.exact_age_split_available,
                        row.exact_age_dataset_id,
                        _resident_category_label(result.request.resident_category),
                        row.exact_age_source.source_type if row.exact_age_source else "",
                    ]
                )
            )
    paths.append(pop_path)

    age_group_path = directory / "population_5year_groups.csv"
    with age_group_path.open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.writer(fp)
        writer.writerow(["읍면동", "행정기관코드", "성별", "연령구간", "인구"])
        for row in _age_group_rows(result):
            writer.writerow(_safe_row(row))
    paths.append(age_group_path)

    biz_path = directory / "businesses.csv"
    with biz_path.open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.writer(fp)
        writer.writerow(
            [
                "최종 업체명",
                "읍면동",
                "최종 도로명 주소",
                "최종 지번 주소",
                "최종 전화번호",
                "최종 위도",
                "최종 경도",
                "SEMAS 업종",
                "SEMAS 업종 코드",
                "Kakao 카테고리",
                "Naver 카테고리",
                "홈페이지",
                "Kakao 링크",
                "Naver 링크",
                "출처 목록",
                "병합 여부",
                "requested dong",
                "confirmed dong",
                "region mapping status",
                "query keyword",
            ]
        )
        for business in result.businesses:
            writer.writerow(
                _safe_row(
                    [
                        business.name,
                        business.admin_dong_name,
                        business.road_address,
                        business.lot_address,
                        business.phone,
                        business.latitude,
                        business.longitude,
                        business.category_small or business.category_medium,
                        business.industry_code,
                        business.kakao_category,
                        business.naver_category,
                        business.homepage_url,
                        business.kakao_place_url,
                        business.naver_link_url,
                        ", ".join(business.sources),
                        business.merged_source_count > 1,
                        business.raw.get("requested_dong"),
                        business.admin_dong_name,
                        business.mapping_status.value,
                        business.searched_keyword,
                    ]
                )
            )
    paths.append(biz_path)

    audit_path = directory / "business_source_audit.csv"
    with audit_path.open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.writer(fp)
        writer.writerow(_business_audit_headers())
        for business in result.businesses:
            writer.writerow(_safe_row(_business_audit_row(business)))
    paths.append(audit_path)

    source_summary_path = directory / "source_summary.csv"
    with source_summary_path.open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.writer(fp)
        writer.writerow(["항목", "값"])
        for label, value in _source_summary(result.businesses).items():
            writer.writerow(_safe_row([label, value]))
    paths.append(source_summary_path)

    status_path = directory / "collection_status.csv"
    with status_path.open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.writer(fp)
        metric_keys = _query_metric_keys()
        writer.writerow(["단계", "출처", "상태", "수집", "실패", "등록 구분", *metric_keys, "메시지"])
        for step in result.steps:
            metrics = _message_metrics(step.message)
            writer.writerow(
                _safe_row(
                    [
                        step.name,
                        step.source,
                        step.status.value,
                        step.collected_count,
                        step.failed_count,
                        _resident_category_label(result.request.resident_category),
                        *(metrics.get(key, "") for key in metric_keys),
                        step.message,
                    ]
                )
            )
    paths.append(status_path)
    return paths


CSV_ZIP_FILENAMES = (
    "population_by_dong.csv",
    "businesses.csv",
    "collection_status.csv",
    "business_source_audit.csv",
)


def write_csv_zip(result: AnalysisResult, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="rta-csv-", dir=path.parent) as temp_dir:
        csv_paths = write_csvs(result, Path(temp_dir))
        by_name = {csv_path.name: csv_path for csv_path in csv_paths}
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for filename in CSV_ZIP_FILENAMES:
                csv_path = by_name[filename]
                archive.write(csv_path, arcname=filename)
    return path


def write_geojson(result: AnalysisResult, path: Path) -> tuple[Path, int]:
    features = []
    excluded = 0
    for business in result.businesses:
        if business.latitude is None or business.longitude is None:
            excluded += 1
            continue
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [business.longitude, business.latitude]},
                "properties": {
                    "name": sanitize_for_excel(business.name),
                    "address": sanitize_for_excel(business.road_address or business.lot_address),
                    "admin_dong": business.admin_dong_name,
                    "keyword": business.matched_keyword,
                    "category": business.category_small or business.category_medium,
                    "sources": business.sources,
                    "mapping_status": business.mapping_status.value,
                },
            }
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False, indent=2), encoding="utf-8")
    return path, excluded


def _business_count_by_dong(businesses: list[BusinessRecord]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for business in businesses:
        if business.admin_dong_name:
            counts[business.admin_dong_name] = counts.get(business.admin_dong_name, 0) + 1
    return counts


def _resident_category_label(value: str) -> str:
    if value == "2":
        return "regSeCd=2 거주자만"
    return "regSeCd=1 전체"


def _source_values(source) -> list[Any]:
    return [
        source.source_id,
        source.source_name,
        source.source_type,
        source.dataset_id,
        source.base_date,
        source.exact_age_split_available,
        _resident_category_label(source.resident_category or "1"),
        source.region_code,
    ]


def _source_record_id(business: BusinessRecord, source_name: str) -> str:
    for source, source_id in zip(business.sources, business.source_record_ids, strict=False):
        if source == source_name:
            return source_id
    return ""


def _business_audit_headers() -> list[str]:
    return [
        "최종 업체명",
        "출처 목록",
        "출처 record IDs",
        "주 출처",
        "병합 출처 수",
        "병합 신뢰도",
        "병합 근거",
        "덮어쓴 필드",
        "필드 출처",
        "Kakao place id",
        "Kakao 링크",
        "Naver 링크",
        "행정동 매핑 상태",
        "query keyword",
    ]


def _business_audit_row(business: BusinessRecord) -> list[Any]:
    return [
        business.name,
        ", ".join(business.sources),
        ", ".join(business.source_record_ids),
        business.primary_source,
        business.merged_source_count,
        business.merge_confidence,
        business.merge_reason,
        ", ".join(business.overwritten_fields),
        json.dumps(business.field_sources, ensure_ascii=False),
        _source_record_id(business, "KAKAO"),
        business.kakao_place_url,
        business.naver_link_url,
        business.mapping_status.value,
        business.searched_keyword,
    ]


def _source_summary(businesses: list[BusinessRecord]) -> dict[str, int]:
    summary = {
        "최종 업체": len(businesses),
        "SEMAS": sum(1 for business in businesses if "SEMAS" in business.sources),
        "Kakao 전용": sum(1 for business in businesses if "KAKAO" in business.sources and "SEMAS" not in business.sources),
        "중복 병합": sum(1 for business in businesses if len(set(business.sources)) > 1),
    }
    naver_only = sum(
        1
        for business in businesses
        if "NAVER" in business.sources and "SEMAS" not in business.sources and "KAKAO" not in business.sources
    )
    if naver_only:
        summary["Naver 전용"] = naver_only
    return summary


def _query_metric_keys() -> list[str]:
    return [
        "query_count",
        "display",
        "start",
        "total_count",
        "pageable_count",
        "received_count",
        "raw_count",
        "unique_count",
        "outside_region_count",
        "limit_reason",
    ]


def _message_metrics(message: str | None) -> dict[str, str]:
    if not message:
        return {}
    return {match.group(1): match.group(2).strip() for match in re.finditer(r"([a-z_]+)=([^,]+)", message)}


def _age_group_rows(result: AnalysisResult) -> list[list[Any]]:
    admin_codes = {row.admin_code for row in result.population if row.admin_code}
    months = {row.reference_month for row in result.population if row.reference_month}
    dong_by_code = {row.admin_code: row.dong for row in result.population if row.admin_code}
    if not admin_codes or not months:
        return []
    try:
        with SessionLocal() as session:
            snapshot_ids = [
                row[0]
                for row in session.execute(
                    select(PopulationSourceSnapshot.id).where(
                        PopulationSourceSnapshot.dataset_id == "15097972",
                        PopulationSourceSnapshot.base_month.in_(months),
                    )
                )
            ]
            if not snapshot_ids:
                return []
            groups = session.scalars(
                select(PopulationAgeGroup)
                .where(
                    PopulationAgeGroup.snapshot_id.in_(snapshot_ids),
                    PopulationAgeGroup.administrative_code.in_(admin_codes),
                )
                .order_by(
                    PopulationAgeGroup.administrative_code,
                    PopulationAgeGroup.sex,
                    PopulationAgeGroup.start_age,
                )
            ).all()
            return [
                [
                    dong_by_code.get(group.administrative_code, ""),
                    group.administrative_code,
                    group.sex,
                    group.age_group,
                    group.population,
                ]
                for group in groups
            ]
    except Exception:
        return []
