from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from platformdirs import user_data_dir, user_log_dir
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from .paths import SOURCE_ROOT, resource_path

PROJECT_ROOT = SOURCE_ROOT


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=SOURCE_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Regional Target Analyzer"
    app_name_ko: str = "지역별 영업 타깃 분석 도구"
    host: str = Field(default="127.0.0.1", alias="RTA_HOST")
    port: int = Field(default=8765, alias="RTA_PORT")
    data_dir: Path | None = Field(default=None, alias="RTA_DATA_DIR")
    enable_naver_search: bool = Field(default=False, alias="RTA_ENABLE_NAVER_SEARCH")

    mois_population_service_key: SecretStr | None = Field(
        default=None, alias="MOIS_POPULATION_SERVICE_KEY"
    )
    mois_exact_age_service_key: SecretStr | None = Field(
        default=None, alias="MOIS_EXACT_AGE_SERVICE_KEY"
    )
    semas_business_service_key: SecretStr | None = Field(
        default=None, alias="SEMAS_BUSINESS_SERVICE_KEY"
    )
    naver_client_id: SecretStr | None = Field(default=None, alias="NAVER_CLIENT_ID")
    naver_client_secret: SecretStr | None = Field(default=None, alias="NAVER_CLIENT_SECRET")
    kakao_javascript_key: SecretStr | None = Field(default=None, alias="KAKAO_JAVASCRIPT_KEY")
    kakao_rest_api_key: SecretStr | None = Field(default=None, alias="KAKAO_REST_API_KEY")

    # TODO(v0.2): remove this deprecated fallback after users migrate existing dev envs.
    legacy_data_go_kr_service_key: SecretStr | None = Field(
        default=None, alias="DATA_GO_KR_SERVICE_KEY"
    )

    request_timeout_seconds: float = 15.0
    max_retries: int = 3
    semas_page_size: int = 1000
    naver_display_size: int = 5

    @property
    def resolved_data_dir(self) -> Path:
        if self.data_dir:
            return (SOURCE_ROOT / self.data_dir).resolve() if not self.data_dir.is_absolute() else self.data_dir
        if os.name == "nt":
            return Path(user_data_dir("RegionalTargetAnalyzer", "RegionalTargetAnalyzer"))
        return SOURCE_ROOT / ".local"

    @property
    def log_dir(self) -> Path:
        if self.data_dir:
            return self.resolved_data_dir / "logs"
        if os.name == "nt":
            return Path(user_log_dir("RegionalTargetAnalyzer", "RegionalTargetAnalyzer"))
        return self.resolved_data_dir / "logs"

    @property
    def db_path(self) -> Path:
        return self.resolved_data_dir / "regional_target_analyzer.sqlite3"

    @property
    def static_dir(self) -> Path:
        built = resource_path("backend", "app", "static")
        if built.exists():
            return built
        return SOURCE_ROOT / "frontend" / "dist"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.resolved_data_dir.mkdir(parents=True, exist_ok=True)
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    return settings
