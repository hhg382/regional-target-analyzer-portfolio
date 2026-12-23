from __future__ import annotations

import warnings

import pytest
from app.integrations.population.client import (
    MOIS_PARAMETER_MAPPING,
    MOIS_REQUIRED_QUERY_ERROR,
    MOIS_UNCONFIRMED_PARAMETER_ERROR,
    PopulationClient,
    PopulationQuery,
)
from app.integrations.population_exact_age import ExactAgePopulationClient
from app.integrations.semas.client import SemasClient
from app.services import credentials as credentials_module
from app.services.credentials import SecretStore
from app.services.settings_service import SettingsService

PUBLIC_DATA_ENV_NAMES = [
    "MOIS_EXACT_AGE_SERVICE_KEY",
    "MOIS_POPULATION_SERVICE_KEY",
    "SEMAS_BUSINESS_SERVICE_KEY",
    "DATA_GO_KR_SERVICE_KEY",
]


def clear_public_data_env(monkeypatch):
    for name in PUBLIC_DATA_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(SecretStore, "_lookup_settings_value", lambda self, key: None)
    monkeypatch.setattr(credentials_module.keyring, "get_password", lambda *_args, **_kwargs: None)


def test_population_key_only_activates_population(monkeypatch, tmp_path):
    clear_public_data_env(monkeypatch)
    monkeypatch.setenv("MOIS_POPULATION_SERVICE_KEY", "population-key")
    service = SettingsService(SecretStore(tmp_path / "secrets.json"))
    status = service.status()
    assert status.exact_age_api.configured is False
    assert status.population_api.configured is True
    assert status.semas_api.configured is False


def test_exact_age_key_only_activates_exact_age(monkeypatch, tmp_path):
    clear_public_data_env(monkeypatch)
    monkeypatch.setenv("MOIS_EXACT_AGE_SERVICE_KEY", "exact-age-key")
    service = SettingsService(SecretStore(tmp_path / "secrets.json"))
    status = service.status()
    assert status.exact_age_api.configured is True
    assert status.population_api.configured is False
    assert status.semas_api.configured is False


def test_semas_key_only_activates_semas(monkeypatch, tmp_path):
    clear_public_data_env(monkeypatch)
    monkeypatch.setenv("SEMAS_BUSINESS_SERVICE_KEY", "semas-key")
    service = SettingsService(SecretStore(tmp_path / "secrets.json"))
    status = service.status()
    assert status.population_api.configured is False
    assert status.semas_api.configured is True


def test_each_adapter_uses_its_own_key(monkeypatch):
    clear_public_data_env(monkeypatch)
    monkeypatch.setenv("MOIS_EXACT_AGE_SERVICE_KEY", "exact-age-key")
    monkeypatch.setenv("MOIS_POPULATION_SERVICE_KEY", "population-key")
    monkeypatch.setenv("SEMAS_BUSINESS_SERVICE_KEY", "semas-key")
    assert ExactAgePopulationClient().service_key == "exact-age-key"
    assert PopulationClient().service_key == "population-key"
    assert SemasClient().service_key == "semas-key"


def test_same_key_in_both_fields_is_valid(monkeypatch):
    clear_public_data_env(monkeypatch)
    monkeypatch.setenv("MOIS_EXACT_AGE_SERVICE_KEY", "same-key")
    monkeypatch.setenv("MOIS_POPULATION_SERVICE_KEY", "same-key")
    monkeypatch.setenv("SEMAS_BUSINESS_SERVICE_KEY", "same-key")
    assert ExactAgePopulationClient().validate_credentials()
    assert PopulationClient().validate_credentials()
    assert SemasClient().validate_credentials()


def test_one_api_missing_or_failed_does_not_change_other(monkeypatch, tmp_path):
    clear_public_data_env(monkeypatch)
    monkeypatch.setenv("MOIS_POPULATION_SERVICE_KEY", "population-key")
    service = SettingsService(SecretStore(tmp_path / "secrets.json"))
    status = service.test_api("semas_api")
    assert status.exact_age_api.configured is False
    assert status.population_api.configured is True
    assert status.population_api.connection_status == "unchecked"
    assert status.semas_api.configured is False
    assert status.semas_api.connection_status == "missing"
    assert status.semas_api.error_code == "MISSING_KEY"


def test_legacy_data_go_key_fallback_works(monkeypatch, tmp_path):
    clear_public_data_env(monkeypatch)
    monkeypatch.setenv("DATA_GO_KR_SERVICE_KEY", "legacy-key")
    service = SettingsService(SecretStore(tmp_path / "secrets.json"))
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        status = service.status()
    assert status.population_api.configured is True
    assert status.semas_api.configured is True
    assert status.exact_age_api.configured is True
    assert status.population_api.used_legacy_fallback is True
    assert status.semas_api.used_legacy_fallback is True
    assert status.exact_age_api.used_legacy_fallback is True
    assert any("DATA_GO_KR_SERVICE_KEY is deprecated" in str(item.message) for item in captured)


def test_explicit_key_beats_legacy_fallback(monkeypatch):
    clear_public_data_env(monkeypatch)
    monkeypatch.setenv("MOIS_EXACT_AGE_SERVICE_KEY", "exact-age-key")
    monkeypatch.setenv("MOIS_POPULATION_SERVICE_KEY", "population-key")
    monkeypatch.setenv("DATA_GO_KR_SERVICE_KEY", "legacy-key")
    assert ExactAgePopulationClient().service_key == "exact-age-key"
    assert PopulationClient().service_key == "population-key"
    assert SemasClient().service_key == "legacy-key"


def test_secret_values_are_not_exposed_in_settings_response(monkeypatch, tmp_path, capsys):
    clear_public_data_env(monkeypatch)
    monkeypatch.setenv("MOIS_POPULATION_SERVICE_KEY", "super-secret-population-key")
    service = SettingsService(SecretStore(tmp_path / "secrets.json"))
    payload = service.status().model_dump(mode="json")
    assert "super-secret-population-key" not in str(payload)
    captured = capsys.readouterr()
    assert "super-secret-population-key" not in captured.out
    assert "super-secret-population-key" not in captured.err


def test_keyring_failure_does_not_write_plaintext_fallback(monkeypatch, tmp_path):
    clear_public_data_env(monkeypatch)
    monkeypatch.delenv("RTA_ALLOW_PLAINTEXT_SECRET_FALLBACK", raising=False)

    def fail_set_password(*_args, **_kwargs):
        raise RuntimeError("keyring unavailable")

    monkeypatch.setattr(credentials_module.keyring, "set_password", fail_set_password)
    store = SecretStore(tmp_path / "secrets.json")

    with pytest.raises(RuntimeError, match="System credential storage failed"):
        store.set("KAKAO_REST_API_KEY", "dummy-secret")

    assert not (tmp_path / "secrets.json").exists()


def test_population_query_requires_reference_month_and_admin_code():
    query = PopulationQuery(
        administrative_code="4729000000",
        statistics_from_year_month="",
        page_no=1,
        num_of_rows=10,
    )
    with pytest.raises(ValueError, match=MOIS_REQUIRED_QUERY_ERROR):
        query.validate()


def test_population_query_blocks_unconfirmed_mois_parameter_mapping(monkeypatch):
    monkeypatch.setitem(MOIS_PARAMETER_MAPPING, "statistics_from_year_month", None)
    query = PopulationQuery(
        administrative_code="4729000000",
        statistics_from_year_month="202405",
        page_no=1,
        num_of_rows=10,
    )
    with pytest.raises(RuntimeError, match=MOIS_UNCONFIRMED_PARAMETER_ERROR):
        PopulationClient(service_key="population-key").build_request_params(query)


def test_population_query_uses_confirmed_mois_swagger_names():
    params = PopulationClient(service_key="population-key").build_request_params(
        PopulationQuery(
            administrative_code="4729000000",
            statistics_from_year_month="202405",
            page_no=2,
            num_of_rows=100,
        )
    )

    assert params == {
        "admmCd": "4729000000",
        "srchFrYm": "202405",
        "srchToYm": "202405",
        "lv": "3",
        "regSeCd": "1",
        "type": "json",
        "numOfRows": 100,
        "pageNo": 2,
    }
