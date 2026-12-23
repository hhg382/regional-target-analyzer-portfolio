from __future__ import annotations

from datetime import UTC, datetime

from ..config import get_settings
from ..schemas import ApiConnectionStatus, ApiKeyStatus, SaveSettingsRequest, SettingsStatus
from ..utils.security import mask_secret
from .api_connection import PublicDataApiConnectionTester
from .credentials import SECRET_KEYS, SecretStore

KEY_LABELS = {
    "MOIS_EXACT_AGE_SERVICE_KEY": "행정동별 단일 연령 인구 API 인증키",
    "MOIS_POPULATION_SERVICE_KEY": "통·반 인구 API 인증키",
    "SEMAS_BUSINESS_SERVICE_KEY": "소상공인시장진흥공단 상가정보 API 인증키",
    "NAVER_CLIENT_ID": "네이버 Client ID",
    "NAVER_CLIENT_SECRET": "네이버 Client Secret",
    "KAKAO_JAVASCRIPT_KEY": "카카오 JavaScript 키",
    "KAKAO_REST_API_KEY": "카카오 REST API 키",
}


class SettingsService:
    def __init__(
        self,
        store: SecretStore | None = None,
        connection_tester: PublicDataApiConnectionTester | None = None,
    ):
        self.store = store or SecretStore()
        self.connection_tester = connection_tester or PublicDataApiConnectionTester()

    def status(self) -> SettingsStatus:
        settings = get_settings()
        keys = []
        lookups = {}
        for key in SECRET_KEYS:
            lookup = self.store.lookup(key)
            lookups[key] = lookup
            keys.append(
                ApiKeyStatus(
                    name=key,
                    configured=bool(lookup.value),
                    masked_value=mask_secret(lookup.value),
                    status="ok" if lookup.value else "missing",
                    message=KEY_LABELS[key],
                )
            )
        return SettingsStatus(
            data_dir=str(settings.resolved_data_dir),
            log_dir=str(settings.log_dir),
            local_server=f"http://{settings.host}:{settings.port}",
            kakao_allowed_origin=f"http://localhost:{settings.port}",
            enable_naver_search=settings.enable_naver_search,
            keys=keys,
            exact_age_api=self._api_status(lookups["MOIS_EXACT_AGE_SERVICE_KEY"]),
            population_api=self._api_status(lookups["MOIS_POPULATION_SERVICE_KEY"]),
            semas_api=self._api_status(lookups["SEMAS_BUSINESS_SERVICE_KEY"]),
        )

    def save(self, request: SaveSettingsRequest) -> SettingsStatus:
        values = {
            "MOIS_EXACT_AGE_SERVICE_KEY": request.mois_exact_age_service_key,
            "MOIS_POPULATION_SERVICE_KEY": request.mois_population_service_key,
            "SEMAS_BUSINESS_SERVICE_KEY": request.semas_business_service_key,
            "NAVER_CLIENT_ID": request.naver_client_id,
            "NAVER_CLIENT_SECRET": request.naver_client_secret,
            "KAKAO_JAVASCRIPT_KEY": request.kakao_javascript_key,
            "KAKAO_REST_API_KEY": request.kakao_rest_api_key,
        }
        for key, value in values.items():
            if value is not None:
                self.store.set(key, value.get_secret_value().strip())
        return self.status()

    def delete(self, key: str) -> SettingsStatus:
        if key in SECRET_KEYS:
            self.store.delete(key)
        return self.status()

    def test_api(self, api_name: str) -> SettingsStatus:
        status = self.status()
        checked_at = datetime.now(UTC)
        if api_name == "exact_age_api":
            status.exact_age_api = self._checked_api_status("MOIS_EXACT_AGE_SERVICE_KEY", checked_at)
        elif api_name == "population_api":
            status.population_api = self._checked_api_status("MOIS_POPULATION_SERVICE_KEY", checked_at)
        elif api_name == "semas_api":
            status.semas_api = self._checked_api_status("SEMAS_BUSINESS_SERVICE_KEY", checked_at)
        return status

    def test_all(self) -> SettingsStatus:
        checked_at = datetime.now(UTC)
        status = self.status()
        status.exact_age_api = self._checked_api_status("MOIS_EXACT_AGE_SERVICE_KEY", checked_at)
        status.population_api = self._checked_api_status("MOIS_POPULATION_SERVICE_KEY", checked_at)
        status.semas_api = self._checked_api_status("SEMAS_BUSINESS_SERVICE_KEY", checked_at)
        for key in status.keys:
            key.status = "ok" if key.configured else "missing"
        return status

    @staticmethod
    def _api_status(lookup) -> ApiConnectionStatus:
        return ApiConnectionStatus(
            configured=bool(lookup.value),
            credential_valid=None,
            connection_status="unchecked" if lookup.value else "missing",
            used_legacy_fallback=lookup.used_legacy_fallback,
        )

    def _checked_api_status(self, key: str, checked_at: datetime) -> ApiConnectionStatus:
        lookup = self.store.lookup(key)
        if key == "MOIS_EXACT_AGE_SERVICE_KEY":
            return self.connection_tester.test_exact_age(
                lookup.value,
                checked_at,
                used_legacy_fallback=lookup.used_legacy_fallback,
            )
        if key == "MOIS_POPULATION_SERVICE_KEY":
            return self.connection_tester.test_population(
                lookup.value,
                checked_at,
                used_legacy_fallback=lookup.used_legacy_fallback,
            )
        if key == "SEMAS_BUSINESS_SERVICE_KEY":
            return self.connection_tester.test_semas(
                lookup.value,
                checked_at,
                used_legacy_fallback=lookup.used_legacy_fallback,
            )
        raise ValueError(f"Unsupported API connection test key: {key}")
