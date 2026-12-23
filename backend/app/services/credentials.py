from __future__ import annotations

import json
import os
import stat
import warnings
from dataclasses import dataclass
from pathlib import Path

import keyring
from pydantic import SecretStr

from ..config import get_settings

SERVICE_NAME = "RegionalTargetAnalyzer"
LEGACY_DATA_GO_KR_SERVICE_KEY = "DATA_GO_KR_SERVICE_KEY"
PUBLIC_DATA_SERVICE_KEYS = {
    "MOIS_EXACT_AGE_SERVICE_KEY",
    "MOIS_POPULATION_SERVICE_KEY",
    "SEMAS_BUSINESS_SERVICE_KEY",
}
SECRET_KEYS = [
    "MOIS_EXACT_AGE_SERVICE_KEY",
    "MOIS_POPULATION_SERVICE_KEY",
    "SEMAS_BUSINESS_SERVICE_KEY",
    "NAVER_CLIENT_ID",
    "NAVER_CLIENT_SECRET",
    "KAKAO_JAVASCRIPT_KEY",
    "KAKAO_REST_API_KEY",
]


@dataclass(frozen=True)
class SecretLookupResult:
    value: str | None
    source_key: str | None = None
    used_legacy_fallback: bool = False


class SecretStore:
    def __init__(self, fallback_path: Path | None = None):
        settings = get_settings()
        self.settings = settings
        self.fallback_path = fallback_path or settings.resolved_data_dir / "secrets.json"

    def get(self, key: str) -> str | None:
        return self.lookup(key).value

    def lookup(self, key: str) -> SecretLookupResult:
        value = self._lookup_exact(key)
        if value:
            return SecretLookupResult(value=value, source_key=key)
        if key in PUBLIC_DATA_SERVICE_KEYS:
            legacy_value = self._lookup_exact(LEGACY_DATA_GO_KR_SERVICE_KEY)
            if legacy_value:
                warnings.warn(
                    (
                        "DATA_GO_KR_SERVICE_KEY is deprecated; set "
                        f"{key} separately. The key value was not logged."
                    ),
                    DeprecationWarning,
                    stacklevel=2,
                )
                return SecretLookupResult(
                    value=legacy_value,
                    source_key=LEGACY_DATA_GO_KR_SERVICE_KEY,
                    used_legacy_fallback=True,
                )
        return SecretLookupResult(value=None)

    def _lookup_exact(self, key: str) -> str | None:
        if os.environ.get(key):
            return os.environ[key]
        settings_value = self._lookup_settings_value(key)
        if settings_value:
            return settings_value
        try:
            value = keyring.get_password(SERVICE_NAME, key)
            if value:
                return value
        except Exception:
            pass
        return self._read_fallback().get(key)

    def _lookup_settings_value(self, key: str) -> str | None:
        attr_by_key = {
            "MOIS_EXACT_AGE_SERVICE_KEY": "mois_exact_age_service_key",
            "MOIS_POPULATION_SERVICE_KEY": "mois_population_service_key",
            "SEMAS_BUSINESS_SERVICE_KEY": "semas_business_service_key",
            "NAVER_CLIENT_ID": "naver_client_id",
            "NAVER_CLIENT_SECRET": "naver_client_secret",
            "KAKAO_JAVASCRIPT_KEY": "kakao_javascript_key",
            "KAKAO_REST_API_KEY": "kakao_rest_api_key",
            "DATA_GO_KR_SERVICE_KEY": "legacy_data_go_kr_service_key",
        }
        attr = attr_by_key.get(key)
        if not attr:
            return None
        value = getattr(self.settings, attr, None)
        if isinstance(value, SecretStr):
            return value.get_secret_value()
        return value

    def set(self, key: str, value: str | None) -> None:
        if value is None:
            return
        if value == "":
            self.delete(key)
            return
        try:
            keyring.set_password(SERVICE_NAME, key, value)
            self._delete_fallback_key(key)
            return
        except Exception as exc:
            if not self._allow_plaintext_fallback():
                raise RuntimeError(
                    "System credential storage failed; the secret was not saved to plaintext fallback storage."
                ) from exc
            data = self._read_fallback()
            data[key] = value
            self._write_fallback(data)

    def delete(self, key: str) -> None:
        try:
            keyring.delete_password(SERVICE_NAME, key)
        except Exception:
            pass
        self._delete_fallback_key(key)

    def _read_fallback(self) -> dict[str, str]:
        if not self.fallback_path.exists():
            return {}
        return json.loads(self.fallback_path.read_text(encoding="utf-8"))

    def _write_fallback(self, data: dict[str, str]) -> None:
        self.fallback_path.parent.mkdir(parents=True, exist_ok=True)
        self.fallback_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            self.fallback_path.chmod(stat.S_IRUSR | stat.S_IWUSR)
        except Exception:
            pass

    def _delete_fallback_key(self, key: str) -> None:
        data = self._read_fallback()
        if key in data:
            data.pop(key)
            self._write_fallback(data)

    @staticmethod
    def _allow_plaintext_fallback() -> bool:
        if os.environ.get("RTA_ALLOW_PLAINTEXT_SECRET_FALLBACK") == "1":
            return True
        return False
