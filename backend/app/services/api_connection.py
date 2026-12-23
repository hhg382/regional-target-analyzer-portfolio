from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any
from urllib.parse import unquote

import httpx

from ..config import get_settings
from ..integrations.population.client import GYEONGSAN_ADMINISTRATIVE_CODE, MOIS_POPULATION_URL
from ..integrations.population_exact_age import MOIS_EXACT_AGE_POPULATION_URL
from ..integrations.semas.client import SEMAS_STORE_LIST_IN_DONG_URL
from ..schemas import ApiConnectionStatus


def _truncate(text: str, limit: int = 180) -> str:
    collapsed = " ".join(text.split())
    return collapsed[:limit]


def _redact_values(text: str, values: list[str | None]) -> str:
    redacted = text
    for value in values:
        if value:
            redacted = redacted.replace(value, "[REDACTED]")
    return redacted


def _extract_public_data_error(payload: Any, fallback_text: str) -> tuple[str | None, str | None]:
    if isinstance(payload, dict):
        candidates = [
            payload,
            payload.get("response") if isinstance(payload.get("response"), dict) else None,
            payload.get("Response") if isinstance(payload.get("Response"), dict) else None,
            payload.get("header") if isinstance(payload.get("header"), dict) else None,
            payload.get("OpenAPI_ServiceResponse")
            if isinstance(payload.get("OpenAPI_ServiceResponse"), dict)
            else None,
        ]
        for candidate in candidates:
            if not candidate:
                continue
            header = candidate.get("header") if isinstance(candidate.get("header"), dict) else candidate
            if isinstance(candidate.get("head"), dict):
                header = candidate["head"]
            code = header.get("resultCode") or header.get("returnReasonCode") or header.get("errMsg")
            message = header.get("resultMsg") or header.get("returnAuthMsg") or header.get("message")
            if code or message:
                code_text = str(code or "")
                if code_text in {"00", "0", "NORMAL_SERVICE"}:
                    return None, None
                return code_text or "PUBLIC_DATA_ERROR", str(message or code_text)
    text = fallback_text.strip()
    if not text:
        return None, None
    if "Unauthorized" in text:
        return "UNAUTHORIZED", "Unauthorized"
    if "Forbidden" in text:
        return "FORBIDDEN", "Forbidden"
    for marker in (
        "SERVICE_KEY_IS_NOT_REGISTERED_ERROR",
        "SERVICE_KEY_IS_NOT_REGISTERED",
        "INVALID_REQUEST_PARAMETER_ERROR",
        "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR",
    ):
        if marker in text:
            return marker, marker
    return None, None


def classify_public_data_failure(
    *,
    status_code: int | None,
    error_code: str | None,
    error_message: str | None,
    schema_valid: bool = False,
) -> str:
    code = (error_code or "").upper()
    message = (error_message or "").upper()
    if status_code is None:
        return "network_error"
    if code == "11" or "NO_MANDATORY_REQUEST_PARAMETERS_ERROR" in message:
        return "missing_required_parameters"
    if code in {"INVALID_REQUEST_PARAMETER_ERROR", "INVALID_PARAMETER"}:
        return "invalid_endpoint"
    if "SERVICE_KEY_IS_NOT_REGISTERED" in code or "SERVICE KEY IS NOT REGISTERED" in message:
        return "service_key_not_registered"
    if code in {"UNAUTHORIZED", "FORBIDDEN"} or status_code in {401, 403}:
        if schema_valid:
            return "schema_mismatch"
        return "portal_permission_unknown"
    if status_code >= 400:
        return "portal_permission_unknown"
    if not schema_valid:
        return "schema_mismatch"
    return "live_verified"


def _has_body_or_items(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    body = payload.get("body")
    if isinstance(body, dict):
        return True
    response = payload.get("response")
    if isinstance(response, dict) and isinstance(response.get("body"), dict):
        return True
    data_go_response = payload.get("Response")
    if isinstance(data_go_response, dict) and isinstance(data_go_response.get("items"), dict):
        return True
    if isinstance(payload.get("data"), list) and "totalCount" in payload:
        return True
    return "items" in payload or "item" in payload


class PublicDataApiConnectionTester:
    def __init__(
        self,
        timeout: float | None = None,
        client_factory: Callable[[], httpx.Client] | None = None,
    ):
        settings = get_settings()
        self.timeout = timeout or settings.request_timeout_seconds
        self.client_factory = client_factory

    def test_population(
        self,
        service_key: str | None,
        checked_at: datetime,
        *,
        used_legacy_fallback: bool = False,
    ) -> ApiConnectionStatus:
        return self._test_public_data_api(
            endpoint=MOIS_POPULATION_URL,
            params={
                "admmCd": GYEONGSAN_ADMINISTRATIVE_CODE,
                "srchFrYm": "202605",
                "srchToYm": "202605",
                "lv": "6",
                "regSeCd": "1",
                "type": "json",
                "pageNo": 1,
                "numOfRows": 10,
            },
            service_key=service_key,
            checked_at=checked_at,
            missing_message="통·반 인구 API 인증키가 설정되지 않았습니다.",
            used_legacy_fallback=used_legacy_fallback,
        )

    def test_exact_age(
        self,
        service_key: str | None,
        checked_at: datetime,
        *,
        used_legacy_fallback: bool = False,
    ) -> ApiConnectionStatus:
        return self._test_public_data_api(
            endpoint=MOIS_EXACT_AGE_POPULATION_URL,
            params={"page": 1, "perPage": 10, "returnType": "JSON"},
            service_key=service_key,
            checked_at=checked_at,
            missing_message="행정동별 단일 연령 인구 API 인증키가 설정되지 않았습니다.",
            used_legacy_fallback=used_legacy_fallback,
        )

    def test_semas(
        self,
        service_key: str | None,
        checked_at: datetime,
        *,
        used_legacy_fallback: bool = False,
    ) -> ApiConnectionStatus:
        return self._test_public_data_api(
            endpoint=SEMAS_STORE_LIST_IN_DONG_URL,
            params={"divId": "signguCd", "key": "47290", "pageNo": 1, "numOfRows": 10, "type": "json"},
            service_key=service_key,
            checked_at=checked_at,
            missing_message="소상공인시장진흥공단 상가정보 API 인증키가 설정되지 않았습니다.",
            used_legacy_fallback=used_legacy_fallback,
        )

    def _test_public_data_api(
        self,
        *,
        endpoint: str,
        params: dict[str, str | int],
        service_key: str | None,
        checked_at: datetime,
        missing_message: str,
        used_legacy_fallback: bool,
    ) -> ApiConnectionStatus:
        if not service_key:
            return ApiConnectionStatus(
                configured=False,
                credential_valid=None,
                live_verified=False,
                connection_status="missing",
                last_checked_at=checked_at,
                error_code="MISSING_KEY",
                error_message=missing_message,
                diagnosis="portal_permission_unknown",
                used_legacy_fallback=used_legacy_fallback,
            )

        params_with_key = {"serviceKey": unquote(service_key), **params}
        try:
            response = self._get(endpoint, params=params_with_key)
        except httpx.HTTPError as exc:
            return ApiConnectionStatus(
                configured=True,
                credential_valid=False,
                live_verified=False,
                connection_status="failed",
                last_checked_at=checked_at,
                error_code=exc.__class__.__name__,
                error_message=_redact_values(str(exc), [service_key, unquote(service_key)]),
                diagnosis="network_error",
                used_legacy_fallback=used_legacy_fallback,
            )

        safe_text = _redact_values(response.text, [service_key, unquote(service_key)])
        payload: Any | None = None
        if "json" in response.headers.get("content-type", "").lower():
            try:
                payload = response.json()
            except ValueError:
                payload = None

        api_error_code, api_error_message = _extract_public_data_error(payload, safe_text)
        if response.status_code >= 400 or api_error_code:
            error_code = api_error_code or f"HTTP_{response.status_code}"
            message = api_error_message or safe_text or response.reason_phrase
            return ApiConnectionStatus(
                configured=True,
                credential_valid=False,
                live_verified=False,
                connection_status="failed",
                last_checked_at=checked_at,
                error_code=error_code,
                error_message=_truncate(message),
                diagnosis=classify_public_data_failure(
                    status_code=response.status_code,
                    error_code=error_code,
                    error_message=message,
                ),
                used_legacy_fallback=used_legacy_fallback,
            )

        schema_valid = _has_body_or_items(payload)
        return ApiConnectionStatus(
            configured=True,
            credential_valid=schema_valid,
            live_verified=schema_valid,
            connection_status="ok" if schema_valid else "failed",
            last_checked_at=checked_at,
            error_code=None if schema_valid else "SCHEMA_INVALID",
            error_message=None if schema_valid else "응답 JSON에서 body/items 구조를 확인하지 못했습니다.",
            diagnosis=classify_public_data_failure(
                status_code=response.status_code,
                error_code=None if schema_valid else "SCHEMA_INVALID",
                error_message=None,
                schema_valid=schema_valid,
            ),
            used_legacy_fallback=used_legacy_fallback,
        )

    def _get(self, url: str, *, params: dict[str, str | int]) -> httpx.Response:
        if self.client_factory:
            with self.client_factory() as client:
                return client.get(url, params=params)
        with httpx.Client(timeout=self.timeout) as client:
            return client.get(url, params=params)
