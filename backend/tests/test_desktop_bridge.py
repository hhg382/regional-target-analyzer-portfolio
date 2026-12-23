from __future__ import annotations

import inspect
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from app.desktop_bridge import DesktopBridge, normalize_dialog_selection, safe_windows_filename
from app.exports.writers import CSV_ZIP_FILENAMES, write_csv_zip
from app.schemas import (
    AnalysisRequest,
    AnalysisResult,
    AnalysisSummary,
    BusinessRecord,
    CollectionStepResult,
    PopulationDong,
)


class FakeWindow:
    def __init__(self, selection):
        self.selection = selection
        self.calls: list[tuple[tuple, dict]] = []

    def create_file_dialog(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.selection


def _result(run_id: str = "5") -> AnalysisResult:
    return AnalysisResult(
        run_id=run_id,
        request=AnalysisRequest(
            sido="경상<북>도",
            sigungu='경산:시',
            dongs=["하양읍"],
            keywords=["오토바이"],
        ),
        summary=AnalysisSummary(
            total_population=1000,
            total_20_64=650,
            total_65_plus=220,
            senior_ratio=0.22,
            business_count=1,
            unresolved_business_count=0,
            api_call_count=0,
            data_reference_date="2026-05",
            completeness_status="fixture",
        ),
        population=[
            PopulationDong(
                sido="경상북도",
                sigungu="경산시",
                dong="하양읍",
                admin_code="47290250",
                reference_month="2026-05",
                male_20_64=300,
                female_20_64=350,
                male_65_plus=100,
                female_65_plus=120,
                male_total=480,
                female_total=520,
                total_population=1000,
                exact_age_split_available=True,
            )
        ],
        businesses=[
            BusinessRecord(
                id="b1",
                name="하양 바이크",
                road_address="경북 경산시 하양읍",
                admin_dong_name="하양읍",
                category_small="오토바이판매",
                latitude=35.9,
                longitude=128.8,
                phone="000-000-0000",
                sources=["SEMAS"],
                searched_keyword="오토바이",
                matched_keyword="오토바이",
                mapping_status="confirmed_by_source",
            )
        ],
        steps=[
            CollectionStepResult(
                name="소상공인 상가정보",
                source="SEMAS",
                status="fixture",
                requested_count=1,
                collected_count=1,
                saved_count=1,
            )
        ],
        created_at=datetime.now(UTC),
    )


def _loader(run_id: str) -> AnalysisResult | None:
    return _result(run_id) if run_id == "5" else None


def _writer(_result: AnalysisResult, path: Path) -> Path:
    path.write_bytes(b"export bytes")
    return path


def _bridge(tmp_path: Path, selection, *, writer=_writer, opener=None) -> DesktopBridge:
    bridge = DesktopBridge(
        result_loader=_loader,
        excel_writer=writer,
        geojson_writer=writer,
        csv_zip_writer=writer,
        settings_path=tmp_path / "desktop_settings.json",
        opener=opener,
    )
    bridge.attach_window(FakeWindow(selection))
    return bridge


def test_save_existing_run_uses_native_dialog_and_atomic_replace(tmp_path: Path) -> None:
    destination = tmp_path / "chosen.xlsx"
    destination.write_bytes(b"old")
    bridge = _bridge(tmp_path, str(destination))

    response = bridge.save_excel_as("5")

    assert response["status"] == "saved"
    assert response["filename"] == "chosen.xlsx"
    assert response["path"] == str(destination)
    assert response["directory"] == str(tmp_path)
    assert destination.read_bytes() == b"export bytes"


def test_missing_run_returns_generic_error(tmp_path: Path) -> None:
    bridge = _bridge(tmp_path, tmp_path / "missing.xlsx")

    response = bridge.save_excel_as("999")

    assert response == {"status": "error", "message": "Excel 파일을 저장하지 못했어요."}


def test_invalid_run_id_is_rejected_before_dialog(tmp_path: Path) -> None:
    window = FakeWindow(tmp_path / "bad.xlsx")
    bridge = DesktopBridge(result_loader=_loader, settings_path=tmp_path / "settings.json")
    bridge.attach_window(window)

    response = bridge.save_excel_as("../5")

    assert response["status"] == "error"
    assert window.calls == []


def test_dialog_cancel_is_not_an_error(tmp_path: Path) -> None:
    bridge = _bridge(tmp_path, None)

    assert bridge.save_excel_as("5") == {"status": "cancelled"}


def test_dialog_tuple_and_list_results_are_normalized(tmp_path: Path) -> None:
    assert normalize_dialog_selection((str(tmp_path / "tuple.xlsx"),)) == tmp_path / "tuple.xlsx"
    assert normalize_dialog_selection([str(tmp_path / "list.xlsx")]) == tmp_path / "list.xlsx"
    assert normalize_dialog_selection([]) is None


def test_excel_extension_is_added_when_user_omits_it(tmp_path: Path) -> None:
    bridge = _bridge(tmp_path, tmp_path / "report")

    response = bridge.save_excel_as("5")

    assert response["status"] == "saved"
    assert response["filename"] == "report.xlsx"
    assert (tmp_path / "report.xlsx").read_bytes() == b"export bytes"


def test_selected_directory_is_rejected(tmp_path: Path) -> None:
    bridge = _bridge(tmp_path, tmp_path)

    response = bridge.save_excel_as("5")

    assert response["status"] == "error"
    assert not any(tmp_path.glob("*.xlsx"))


def test_default_filename_removes_windows_forbidden_characters(tmp_path: Path) -> None:
    window = FakeWindow(tmp_path / "saved.xlsx")
    bridge = _bridge(tmp_path, window.selection)
    bridge.attach_window(window)

    bridge.save_excel_as("5")

    save_filename = window.calls[0][1]["save_filename"]
    assert save_filename == "경상북도_경산시_영업타깃분석_5.xlsx"
    assert safe_windows_filename('<bad>:"/\\|?* name') == "bad_name"


def test_temp_file_is_removed_when_writer_fails(tmp_path: Path) -> None:
    temp_paths: list[Path] = []

    def failing_writer(_result: AnalysisResult, path: Path) -> None:
        temp_paths.append(path)
        path.write_bytes(b"partial")
        raise RuntimeError("secret failure")

    destination = tmp_path / "failed.xlsx"
    bridge = _bridge(tmp_path, destination, writer=failing_writer)

    response = bridge.save_excel_as("5")

    assert response["status"] == "error"
    assert not destination.exists()
    assert temp_paths and not temp_paths[0].exists()


def test_empty_writer_output_is_rejected_and_cleaned(tmp_path: Path) -> None:
    temp_paths: list[Path] = []

    def empty_writer(_result: AnalysisResult, path: Path) -> None:
        temp_paths.append(path)

    destination = tmp_path / "empty.xlsx"
    bridge = _bridge(tmp_path, destination, writer=empty_writer)

    response = bridge.save_excel_as("5")

    assert response["status"] == "error"
    assert not destination.exists()
    assert temp_paths and not temp_paths[0].exists()


def test_last_export_directory_is_remembered(tmp_path: Path) -> None:
    first_dir = tmp_path / "first"
    first_dir.mkdir()
    first_bridge = _bridge(tmp_path, first_dir / "one.xlsx")
    assert first_bridge.save_excel_as("5")["status"] == "saved"

    window = FakeWindow(tmp_path / "two.xlsx")
    second_bridge = _bridge(tmp_path, window.selection)
    second_bridge.attach_window(window)
    second_bridge.save_excel_as("5")

    assert window.calls[0][1]["directory"] == str(first_dir)


def test_open_last_export_file_and_directory_use_internal_path_only(tmp_path: Path) -> None:
    opened: list[Path] = []
    destination = tmp_path / "open.xlsx"
    bridge = _bridge(tmp_path, destination, opener=opened.append)

    assert bridge.save_excel_as("5")["status"] == "saved"
    assert bridge.open_last_export_file() == {"status": "opened"}
    assert bridge.open_last_export_directory() == {"status": "opened"}
    assert opened == [destination, tmp_path]


def test_open_last_export_is_unsupported_without_windows_or_injected_opener(tmp_path: Path) -> None:
    destination = tmp_path / "open.xlsx"
    bridge = _bridge(tmp_path, destination)

    assert bridge.save_excel_as("5")["status"] == "saved"
    response = bridge.open_last_export_file()

    if hasattr(__import__("os"), "startfile"):
        assert response["status"] in {"opened", "error"}
    else:
        assert response == {"status": "error", "message": "현재 운영체제에서는 자동으로 열 수 없어요."}


def test_javascript_cannot_supply_a_destination_path() -> None:
    signature = inspect.signature(DesktopBridge.save_excel_as)

    assert list(signature.parameters) == ["self", "run_id"]


def test_error_redaction_removes_known_secrets(monkeypatch) -> None:
    class FakeSecretStore:
        def lookup(self, key: str):
            value = "top-secret-key" if key == "SEMAS_BUSINESS_SERVICE_KEY" else None
            return SimpleNamespace(value=value)

    monkeypatch.setattr("app.desktop_bridge.SecretStore", FakeSecretStore)

    redacted = DesktopBridge._redact_message("failed with top-secret-key")

    assert "top-secret-key" not in redacted


def test_csv_zip_contains_employee_friendly_csv_bundle(tmp_path: Path) -> None:
    archive_path = write_csv_zip(_result(), tmp_path / "bundle.zip")

    with zipfile.ZipFile(archive_path) as archive:
        assert archive.namelist() == list(CSV_ZIP_FILENAMES)
