from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from math import ceil
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from ...config import get_settings
from ...core.enums import CompletenessStatus, SourceName
from ...database import SessionLocal, init_db
from ...models.tables import (
    AdministrativeRegion,
    PopulationAgeGroup,
    PopulationExactAgeRow,
    PopulationSourceSnapshot,
)
from ...schemas import PopulationSourceProvenance
from ...services.credentials import SecretStore
from .models import (
    MOIS_EXACT_AGE_DEFAULT_PAGE_SIZE,
    MOIS_EXACT_AGE_ENV_VAR,
    MOIS_EXACT_AGE_OPERATION,
    MOIS_EXACT_AGE_PARAMETER_MAPPING,
    MOIS_EXACT_AGE_POPULATION_API_NAME,
    MOIS_EXACT_AGE_POPULATION_DATASET_ID,
    MOIS_EXACT_AGE_POPULATION_URL,
    MOIS_LATEST_EXACT_AGE_YEAR_MONTH,
    ExactAgeSnapshot,
    ExactAgeSnapshotMetadata,
)
from .parser import normalize_rows


class ExactAgePopulationClient:
    def __init__(self, service_key: str | None = None, store: SecretStore | None = None):
        settings = get_settings()
        lookup = (store or SecretStore()).lookup(MOIS_EXACT_AGE_ENV_VAR)
        self.service_key = service_key or lookup.value
        self.timeout = settings.request_timeout_seconds
        self.max_retries = settings.max_retries

    def validate_credentials(self) -> bool:
        return bool(self.service_key)

    def get_source_metadata(self) -> dict[str, str]:
        return {
            "source": SourceName.POPULATION.value,
            "credential": MOIS_EXACT_AGE_ENV_VAR,
            "api_name": MOIS_EXACT_AGE_POPULATION_API_NAME,
            "dataset_id": MOIS_EXACT_AGE_POPULATION_DATASET_ID,
            "operation": MOIS_EXACT_AGE_OPERATION,
        }

    def build_request_params(self, *, page: int, per_page: int) -> dict[str, str | int]:
        if page < 1:
            raise ValueError("exact-age page는 1 이상이어야 합니다.")
        if per_page < 1 or per_page > 1000:
            raise ValueError("exact-age perPage는 1~1000이어야 합니다.")
        return {
            MOIS_EXACT_AGE_PARAMETER_MAPPING["page"]: page,
            MOIS_EXACT_AGE_PARAMETER_MAPPING["per_page"]: per_page,
            MOIS_EXACT_AGE_PARAMETER_MAPPING["response_type"]: "JSON",
        }

    async def fetch_page(
        self,
        *,
        page: int,
        per_page: int = MOIS_EXACT_AGE_DEFAULT_PAGE_SIZE,
        cancellation: Any = None,
    ) -> dict[str, Any]:
        _check_cancelled(cancellation)
        if not self.service_key:
            raise RuntimeError(f"{MOIS_EXACT_AGE_ENV_VAR}가 설정되지 않았습니다.")
        params = {
            MOIS_EXACT_AGE_PARAMETER_MAPPING["service_key"]: unquote(self.service_key),
            **self.build_request_params(page=page, per_page=per_page),
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            return await self._request_json_with_retry(client, params=params, cancellation=cancellation)

    async def fetch_all_pages(
        self,
        *,
        per_page: int = MOIS_EXACT_AGE_DEFAULT_PAGE_SIZE,
        max_pages: int = 100,
        save_raw_cache: bool = True,
        cancellation: Any = None,
    ) -> ExactAgeSnapshot:
        _check_cancelled(cancellation)
        started_at = datetime.now(UTC)
        first = await self.fetch_page(page=1, per_page=per_page, cancellation=cancellation)
        raw_rows = list(self.parse_response(first)["rows"])
        total_count = self.parse_response(first)["total_count"]
        page_count = ceil(total_count / per_page) if total_count else 1
        if page_count > max_pages:
            raise RuntimeError(f"exact-age page_count safety limit exceeded: {page_count}>{max_pages}")

        page_signatures = {_page_signature(raw_rows)}
        for page in range(2, page_count + 1):
            _check_cancelled(cancellation)
            payload = await self.fetch_page(page=page, per_page=per_page, cancellation=cancellation)
            rows = list(self.parse_response(payload)["rows"])
            signature = _page_signature(rows)
            if signature in page_signatures:
                raise RuntimeError(f"exact-age repeated page detected: page={page}")
            page_signatures.add(signature)
            raw_rows.extend(rows)

        _check_cancelled(cancellation)
        normalization = normalize_rows(raw_rows)
        base_months = {row.base_month for row in normalization.rows}
        base_month = sorted(base_months)[-1] if base_months else MOIS_LATEST_EXACT_AGE_YEAR_MONTH
        completed_at = datetime.now(UTC)
        raw_cache_path = self._write_raw_cache(raw_rows, base_month) if save_raw_cache else None
        completeness = self.get_completeness(
            total_count=total_count,
            received_count=len(raw_rows),
            failure_count=len(normalization.errors),
            page_count=page_count,
        )
        metadata = ExactAgeSnapshotMetadata(
            dataset_id=MOIS_EXACT_AGE_POPULATION_DATASET_ID,
            source_type="auto_converted_api",
            base_month=base_month,
            total_count=total_count,
            received_count=len(raw_rows),
            page_count=page_count,
            normalized_success_count=len(normalization.rows),
            normalized_failure_count=len(normalization.errors),
            duplicate_administrative_code_count=normalization.duplicate_administrative_code_count,
            missing_administrative_code_count=normalization.missing_administrative_code_count,
            collection_started_at=started_at,
            collection_completed_at=completed_at,
            raw_cache_path=str(raw_cache_path) if raw_cache_path else None,
            completeness=completeness,
        )
        return ExactAgeSnapshot(metadata=metadata, rows=normalization.rows, raw_rows=raw_rows)

    def parse_response(self, payload: dict[str, Any]) -> dict[str, Any]:
        rows = payload.get("data")
        if not isinstance(rows, list):
            raise RuntimeError("exact-age response schema mismatch: data list missing")
        total_count = payload.get("totalCount")
        if total_count is None:
            raise RuntimeError("exact-age response schema mismatch: totalCount missing")
        return {
            "rows": [row for row in rows if isinstance(row, dict)],
            "total_count": int(total_count),
            "current_count": int(payload.get("currentCount") or len(rows)),
            "page": int(payload.get("page") or 1),
            "per_page": int(payload.get("perPage") or len(rows) or 1),
        }

    def get_completeness(
        self,
        *,
        total_count: int,
        received_count: int,
        failure_count: int,
        page_count: int,
    ) -> CompletenessStatus:
        if total_count == 0 and received_count == 0:
            return CompletenessStatus.FAILED
        if page_count < 1 or failure_count:
            return CompletenessStatus.PARTIAL
        if total_count == received_count:
            return CompletenessStatus.COMPLETE
        return CompletenessStatus.PARTIAL

    async def _request_json_with_retry(
        self,
        client: httpx.AsyncClient,
        *,
        params: dict[str, str | int],
        cancellation: Any = None,
    ) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            _check_cancelled(cancellation)
            try:
                response = await client.get(MOIS_EXACT_AGE_POPULATION_URL, params=params)
                if response.status_code >= 500 and attempt < self.max_retries:
                    _check_cancelled(cancellation)
                    await asyncio.sleep(0.3 * (2**attempt))
                    _check_cancelled(cancellation)
                    continue
                response.raise_for_status()
                _check_cancelled(cancellation)
                payload = response.json()
                if not isinstance(payload, dict):
                    raise RuntimeError("exact-age response schema mismatch: root object missing")
                return payload
            except (httpx.HTTPError, ValueError, RuntimeError) as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    break
                _check_cancelled(cancellation)
                await asyncio.sleep(0.3 * (2**attempt))
                _check_cancelled(cancellation)
        raise RuntimeError(f"exact-age API request failed: {last_error}")

    def _write_raw_cache(self, rows: list[dict[str, Any]], base_month: str) -> Path:
        settings = get_settings()
        path = (
            settings.resolved_data_dir
            / "cache"
            / "population_exact_age"
            / f"{MOIS_EXACT_AGE_POPULATION_DATASET_ID}_{base_month}.json"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"data": rows}, ensure_ascii=False), encoding="utf-8")
        return path


class ExactAgeSnapshotStore:
    def __init__(self, session_factory: sessionmaker[Session] = SessionLocal):
        self.session_factory = session_factory

    def load_latest_complete(self, *, base_month: str | None = None) -> ExactAgeSnapshot | None:
        init_db()
        with self.session_factory() as session:
            query = (
                select(PopulationSourceSnapshot)
                .where(
                    PopulationSourceSnapshot.dataset_id == MOIS_EXACT_AGE_POPULATION_DATASET_ID,
                    PopulationSourceSnapshot.source_type == "auto_converted_api",
                    PopulationSourceSnapshot.completeness == CompletenessStatus.COMPLETE.value,
                )
                .order_by(PopulationSourceSnapshot.base_month.desc(), PopulationSourceSnapshot.collected_at.desc())
            )
            if base_month:
                query = query.where(PopulationSourceSnapshot.base_month == base_month)
            snapshot = session.scalars(query).first()
            if snapshot is None:
                return None
            rows = [
                _db_row_to_exact_age(row)
                for row in session.scalars(
                    select(PopulationExactAgeRow)
                    .where(PopulationExactAgeRow.snapshot_id == snapshot.id)
                    .order_by(PopulationExactAgeRow.sido_name, PopulationExactAgeRow.sigungu_name, PopulationExactAgeRow.dong_name)
                )
            ]
            metadata = ExactAgeSnapshotMetadata(
                dataset_id=snapshot.dataset_id,
                source_type=snapshot.source_type,
                base_month=snapshot.base_month,
                total_count=snapshot.total_count,
                received_count=snapshot.received_count,
                page_count=snapshot.page_count,
                normalized_success_count=snapshot.normalized_success_count,
                normalized_failure_count=snapshot.normalized_failure_count,
                duplicate_administrative_code_count=snapshot.duplicate_administrative_code_count,
                missing_administrative_code_count=snapshot.missing_administrative_code_count,
                collection_started_at=snapshot.collection_started_at or snapshot.collected_at,
                collection_completed_at=snapshot.collection_completed_at or snapshot.collected_at,
                raw_cache_path=snapshot.raw_cache_path,
                completeness=CompletenessStatus(snapshot.completeness),
            )
            return ExactAgeSnapshot(metadata=metadata, rows=rows)

    def save(self, snapshot: ExactAgeSnapshot) -> int:
        init_db()
        with self.session_factory() as session:
            session.execute(
                delete(AdministrativeRegion).where(
                    AdministrativeRegion.source_dataset_id == snapshot.metadata.dataset_id,
                    AdministrativeRegion.base_month == snapshot.metadata.base_month,
                )
            )
            existing = session.scalars(
                select(PopulationSourceSnapshot).where(
                    PopulationSourceSnapshot.dataset_id == snapshot.metadata.dataset_id,
                    PopulationSourceSnapshot.source_type == snapshot.metadata.source_type,
                    PopulationSourceSnapshot.base_month == snapshot.metadata.base_month,
                )
            ).first()
            if existing is not None:
                self._delete_snapshot_children(session, existing.id)
                session.delete(existing)
                session.flush()
            db_snapshot = PopulationSourceSnapshot(
                dataset_id=snapshot.metadata.dataset_id,
                source_type=snapshot.metadata.source_type,
                base_month=snapshot.metadata.base_month,
                total_count=snapshot.metadata.total_count,
                received_count=snapshot.metadata.received_count,
                page_count=snapshot.metadata.page_count,
                normalized_success_count=snapshot.metadata.normalized_success_count,
                normalized_failure_count=snapshot.metadata.normalized_failure_count,
                duplicate_administrative_code_count=snapshot.metadata.duplicate_administrative_code_count,
                missing_administrative_code_count=snapshot.metadata.missing_administrative_code_count,
                completeness=snapshot.metadata.completeness.value,
                collected_at=snapshot.metadata.collected_at,
                collection_started_at=snapshot.metadata.collection_started_at,
                collection_completed_at=snapshot.metadata.collection_completed_at,
                raw_cache_path=snapshot.metadata.raw_cache_path,
            )
            session.add(db_snapshot)
            session.flush()
            for row in snapshot.rows:
                session.add(
                    PopulationExactAgeRow(
                        snapshot_id=db_snapshot.id,
                        administrative_code=row.administrative_code,
                        sido_name=row.sido_name,
                        sigungu_name=row.sigungu_name,
                        dong_name=row.dong_name,
                        base_month=row.base_month,
                        reported_total=row.reported_total,
                        reported_male=row.reported_male,
                        reported_female=row.reported_female,
                        male_20_64=row.male_20_64,
                        female_20_64=row.female_20_64,
                        male_65_plus=row.male_65_plus,
                        female_65_plus=row.female_65_plus,
                        under_20_total=row.under_20_total,
                        male_under_20=row.male_under_20,
                        female_under_20=row.female_under_20,
                        calculated_total=row.calculated_total,
                        difference=row.difference,
                        difference_ratio=row.difference_ratio,
                        validation_status=row.validation_status,
                        raw_age_json=json.dumps(row.age_json(), ensure_ascii=False),
                    )
                )
                session.add(
                    AdministrativeRegion(
                        administrative_code=row.administrative_code,
                        sido_name=row.sido_name,
                        sigungu_name=row.sigungu_name,
                        dong_name=row.dong_name,
                        base_month=row.base_month,
                        is_active="true",
                        source_dataset_id=snapshot.metadata.dataset_id,
                    )
                )
                for group in row.five_year_groups():
                    session.add(
                        PopulationAgeGroup(
                            snapshot_id=db_snapshot.id,
                            administrative_code=group.administrative_code,
                            sex=group.sex,
                            age_group=group.age_group,
                            start_age=group.start_age,
                            end_age=group.end_age,
                            population=group.population,
                        )
                    )
            session.commit()
            return db_snapshot.id

    def _delete_snapshot_children(self, session: Session, snapshot_id: int) -> None:
        session.execute(delete(PopulationAgeGroup).where(PopulationAgeGroup.snapshot_id == snapshot_id))
        session.execute(delete(PopulationExactAgeRow).where(PopulationExactAgeRow.snapshot_id == snapshot_id))


def build_exact_age_source(
    *,
    base_date: str = MOIS_LATEST_EXACT_AGE_YEAR_MONTH,
    collected_at: datetime | None = None,
    data_mode: str = "live",
    resident_category: str = "1",
    region_code: str | None = None,
) -> PopulationSourceProvenance:
    return PopulationSourceProvenance(
        source_id=f"data.go.kr:{MOIS_EXACT_AGE_POPULATION_DATASET_ID}:20260531:auto-converted-api",
        source_name=MOIS_EXACT_AGE_POPULATION_API_NAME,
        source_type="auto_converted_api",
        dataset_id=MOIS_EXACT_AGE_POPULATION_DATASET_ID,
        base_date=base_date,
        collected_at=collected_at or datetime.now(UTC),
        data_mode=data_mode,
        exact_age_split_available=True,
        resident_category=resident_category,
        region_code=region_code,
    )


def _db_row_to_exact_age(row: PopulationExactAgeRow):
    from .models import ExactAgeRow

    age_data = json.loads(row.raw_age_json or "{}")
    male_by_age = {int(age): int(value) for age, value in age_data.get("male_by_age", {}).items()}
    female_by_age = {int(age): int(value) for age, value in age_data.get("female_by_age", {}).items()}
    return ExactAgeRow(
        administrative_code=row.administrative_code,
        base_month=row.base_month,
        sido_name=row.sido_name,
        sigungu_name=row.sigungu_name,
        dong_name=row.dong_name,
        reported_total=row.reported_total,
        reported_male=row.reported_male,
        reported_female=row.reported_female,
        male_by_age=male_by_age,
        female_by_age=female_by_age,
        male_110_plus=int(age_data.get("male_110_plus") or 0),
        female_110_plus=int(age_data.get("female_110_plus") or 0),
        raw={},
    )


def _page_signature(rows: list[dict[str, Any]]) -> tuple[str, str, int]:
    if not rows:
        return "", "", 0
    first = str(rows[0].get("행정기관코드") or rows[0].get("administrative_code") or "")
    last = str(rows[-1].get("행정기관코드") or rows[-1].get("administrative_code") or "")
    return first, last, len(rows)


def snapshot_catalog_counts(snapshot: ExactAgeSnapshot) -> dict[str, int]:
    return {
        "sido_count": len({row.sido_name for row in snapshot.rows}),
        "sigungu_count": len({(row.sido_name, row.sigungu_name) for row in snapshot.rows}),
        "dong_count": len({row.administrative_code for row in snapshot.rows}),
        "duplicate_administrative_code_count": snapshot.metadata.duplicate_administrative_code_count,
        "missing_administrative_code_count": snapshot.metadata.missing_administrative_code_count,
    }


def snapshot_region_summary(snapshot: ExactAgeSnapshot, *, sido: str, sigungu: str) -> dict[str, int | str]:
    rows = [row for row in snapshot.rows if row.sido_name == sido and row.sigungu_name == sigungu]
    male_20_64 = sum(row.male_20_64 for row in rows)
    female_20_64 = sum(row.female_20_64 for row in rows)
    male_65_plus = sum(row.male_65_plus for row in rows)
    female_65_plus = sum(row.female_65_plus for row in rows)
    under_20 = sum(row.under_20_total for row in rows)
    total = sum(row.reported_total for row in rows)
    return {
        "sido": sido,
        "sigungu": sigungu,
        "dong_count": len(rows),
        "total_population": total,
        "male_total": sum(row.reported_male for row in rows),
        "female_total": sum(row.reported_female for row in rows),
        "male_20_64": male_20_64,
        "female_20_64": female_20_64,
        "total_20_64": male_20_64 + female_20_64,
        "male_65_plus": male_65_plus,
        "female_65_plus": female_65_plus,
        "total_65_plus": male_65_plus + female_65_plus,
        "under_20_total": under_20,
        "invariant_difference": under_20 + male_20_64 + female_20_64 + male_65_plus + female_65_plus - total,
    }


def _check_cancelled(cancellation: Any) -> None:
    if cancellation is not None:
        cancellation.raise_if_cancelled()
