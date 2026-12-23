from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .config import get_settings
from .exports.writers import write_csv_zip, write_excel, write_geojson
from .schemas import AnalysisResult
from .services.analysis_service import analysis_service
from .services.credentials import LEGACY_DATA_GO_KR_SERVICE_KEY, SECRET_KEYS, SecretStore
from .utils.security import normalize_data_go_service_key_for_url, redact_secret_text

LOGGER = logging.getLogger(__name__)

RUN_ID_PATTERN = re.compile(r"^[0-9]+$")
WINDOWS_FORBIDDEN_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
MAX_FILENAME_STEM_LENGTH = 150

Writer = Callable[[AnalysisResult, Path], Any]


class DesktopBridgeError(Exception):
    pass


class DesktopBridge:
    def __init__(
        self,
        *,
        result_loader: Callable[[str], AnalysisResult | None] | None = None,
        excel_writer: Writer = write_excel,
        geojson_writer: Writer = write_geojson,
        csv_zip_writer: Writer = write_csv_zip,
        settings_path: Path | None = None,
        opener: Callable[[Path], None] | None = None,
    ) -> None:
        settings = get_settings()
        self._window: Any | None = None
        self._result_loader = result_loader or analysis_service.get
        self._excel_writer = excel_writer
        self._geojson_writer = geojson_writer
        self._csv_zip_writer = csv_zip_writer
        self._settings_path = settings_path or settings.resolved_data_dir / "desktop_settings.json"
        self._opener = opener
        self._last_export_path: Path | None = None

    def attach_window(self, window: Any) -> None:
        self._window = window

    def save_excel_as(self, run_id: str) -> dict[str, Any]:
        return self._save_as(
            run_id,
            kind="excel",
            extension=".xlsx",
            file_type="Excel 통합 문서 (*.xlsx)",
            writer=self._excel_writer,
        )

    def save_geojson_as(self, run_id: str) -> dict[str, Any]:
        return self._save_as(
            run_id,
            kind="geojson",
            extension=".geojson",
            file_type="GeoJSON (*.geojson)",
            writer=self._geojson_writer,
        )

    def save_csv_zip_as(self, run_id: str) -> dict[str, Any]:
        return self._save_as(
            run_id,
            kind="csv_zip",
            extension=".zip",
            file_type="ZIP 압축 파일 (*.zip)",
            writer=self._csv_zip_writer,
        )

    def open_last_export_file(self) -> dict[str, Any]:
        return self._open_last_export(kind="file")

    def open_last_export_directory(self) -> dict[str, Any]:
        return self._open_last_export(kind="directory")

    def _save_as(
        self,
        run_id: str,
        *,
        kind: str,
        extension: str,
        file_type: str,
        writer: Writer,
    ) -> dict[str, Any]:
        try:
            result = self._load_result(run_id)
            initial_directory = self._initial_directory()
            default_filename = self._default_filename(result, run_id, kind, extension)
            selected = self._show_save_dialog(
                initial_directory=initial_directory,
                default_filename=default_filename,
                file_type=file_type,
            )
            if selected is None:
                return {"status": "cancelled"}

            destination = self._destination_with_extension(selected, extension)
            self._atomic_write(result, destination, writer)
            self._remember_export(destination)
            return {
                "status": "saved",
                "filename": destination.name,
                "path": str(destination),
                "directory": str(destination.parent),
            }
        except Exception as exc:
            LOGGER.exception(
                "Desktop export failed kind=%s run_id=%s error=%s",
                kind,
                self._log_safe_run_id(run_id),
                self._redact_message(str(exc)),
            )
            return {
                "status": "error",
                "message": "Excel 파일을 저장하지 못했어요."
                if kind == "excel"
                else "파일을 저장하지 못했어요.",
            }

    def _load_result(self, run_id: str) -> AnalysisResult:
        if not RUN_ID_PATTERN.fullmatch(str(run_id)):
            raise DesktopBridgeError("Invalid run id.")
        result = self._result_loader(str(run_id))
        if result is None:
            raise DesktopBridgeError("Analysis run was not found.")
        return result

    def _show_save_dialog(
        self,
        *,
        initial_directory: Path,
        default_filename: str,
        file_type: str,
    ) -> Path | None:
        if self._window is None:
            raise DesktopBridgeError("Desktop window is not attached.")
        dialog_type = self._save_dialog_type()
        selection = self._window.create_file_dialog(
            dialog_type,
            directory=str(initial_directory),
            save_filename=default_filename,
            file_types=(file_type,),
        )
        return normalize_dialog_selection(selection)

    @staticmethod
    def _save_dialog_type() -> Any:
        import webview

        file_dialog = getattr(webview, "FileDialog", None)
        if file_dialog is not None and hasattr(file_dialog, "SAVE"):
            return file_dialog.SAVE
        return getattr(webview, "SAVE_DIALOG", "save")

    def _initial_directory(self) -> Path:
        settings = self._load_desktop_settings()
        raw_directory = settings.get("last_export_directory")
        if isinstance(raw_directory, str):
            directory = Path(raw_directory)
            if directory.exists() and directory.is_dir():
                return directory
        return default_downloads_directory()

    def _load_desktop_settings(self) -> dict[str, Any]:
        try:
            return json.loads(self._settings_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except Exception as exc:
            LOGGER.warning("Ignoring invalid desktop settings: %s", self._redact_message(str(exc)))
            return {}

    def _save_desktop_settings(self, payload: dict[str, Any]) -> None:
        self._settings_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self._settings_path.with_suffix(f"{self._settings_path.suffix}.tmp")
        temp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temp_path, self._settings_path)

    def _remember_export(self, destination: Path) -> None:
        settings = self._load_desktop_settings()
        settings["last_export_directory"] = str(destination.parent)
        self._save_desktop_settings(settings)
        self._last_export_path = destination

    @staticmethod
    def _default_filename(
        result: AnalysisResult,
        run_id: str,
        kind: str,
        extension: str,
    ) -> str:
        if kind == "geojson":
            label = "업체지도"
        elif kind == "csv_zip":
            label = "영업타깃분석_CSV"
        else:
            label = "영업타깃분석"
        stem = safe_windows_filename(
            f"{result.request.sido}_{result.request.sigungu}_{label}_{run_id}"
        )
        return f"{stem}{extension}"

    @staticmethod
    def _destination_with_extension(selected_path: Path, extension: str) -> Path:
        destination = selected_path.expanduser()
        if destination.exists() and destination.is_dir():
            raise DesktopBridgeError("Selected path is a directory.")
        if destination.suffix.lower() != extension:
            destination = destination.with_suffix(extension)
        return destination

    @staticmethod
    def _atomic_write(result: AnalysisResult, destination: Path, writer: Writer) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temp_path: Path | None = None
        with tempfile.NamedTemporaryFile(
            suffix=destination.suffix,
            dir=destination.parent,
            delete=False,
        ) as temp:
            temp_path = Path(temp.name)
        try:
            writer(result, temp_path)
            if not temp_path.exists() or temp_path.stat().st_size <= 0:
                raise DesktopBridgeError("Generated export file is empty.")
            os.replace(temp_path, destination)
        finally:
            if temp_path is not None and temp_path.exists():
                temp_path.unlink(missing_ok=True)

    def _open_last_export(self, *, kind: str) -> dict[str, Any]:
        path = self._last_export_path
        if path is None:
            return {"status": "error", "message": "아직 저장한 파일이 없어요."}
        target = path if kind == "file" else path.parent
        if not target.exists():
            return {"status": "error", "message": "저장한 파일을 찾을 수 없어요."}
        if self._opener is not None:
            self._opener(target)
            return {"status": "opened"}
        if os.name != "nt" or not hasattr(os, "startfile"):
            return {"status": "error", "message": "현재 운영체제에서는 자동으로 열 수 없어요."}
        os.startfile(str(target))  # type: ignore[attr-defined]
        return {"status": "opened"}

    @staticmethod
    def _log_safe_run_id(run_id: str) -> str:
        return run_id if RUN_ID_PATTERN.fullmatch(str(run_id)) else "<invalid>"

    @staticmethod
    def _redact_message(message: str) -> str:
        values: list[str] = []
        store = SecretStore()
        for key in [*SECRET_KEYS, LEGACY_DATA_GO_KR_SERVICE_KEY]:
            try:
                lookup = store.lookup(key)
            except Exception:
                continue
            if lookup.value:
                values.append(lookup.value)
                values.append(normalize_data_go_service_key_for_url(lookup.value))
        return redact_secret_text(message, values)


def normalize_dialog_selection(selection: Any) -> Path | None:
    if selection is None:
        return None
    value = selection
    if isinstance(selection, list | tuple):
        if not selection:
            return None
        value = selection[0]
    if isinstance(value, Path):
        return value
    if isinstance(value, str) and value.strip():
        return Path(value)
    return None


def safe_windows_filename(value: str) -> str:
    normalized = WINDOWS_FORBIDDEN_FILENAME_CHARS.sub("", value)
    normalized = re.sub(r"\s+", "_", normalized).strip(" ._")
    if not normalized:
        normalized = "export"
    return normalized[:MAX_FILENAME_STEM_LENGTH].rstrip(" ._") or "export"


def default_downloads_directory() -> Path:
    downloads = Path.home() / "Downloads"
    if downloads.exists() and downloads.is_dir():
        return downloads
    return Path.home()
