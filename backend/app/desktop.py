from __future__ import annotations

import logging
import os
import socket
import threading
import time
from pathlib import Path

import uvicorn

from .config import get_settings

LOGGER = logging.getLogger(__name__)
STRICT_PORT_ENV = "RTA_STRICT_PORT"
SMOKE_HEADLESS_ENV = "RTA_SMOKE_HEADLESS"
SMOKE_STOP_FILE_ENV = "RTA_SMOKE_STOP_FILE"


def _port_can_bind(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
        return True


def _find_available_port(preferred: int) -> int:
    for port in [preferred, *range(preferred + 1, preferred + 20)]:
        if _port_can_bind(port):
            return port
    raise RuntimeError("사용 가능한 로컬 포트를 찾지 못했습니다.")


def _select_desktop_port(preferred: int, strict_port: bool) -> int:
    if not strict_port:
        return _find_available_port(preferred)
    if not _port_can_bind(preferred):
        raise RuntimeError(f"Strict desktop port is unavailable: 127.0.0.1:{preferred}")
    return preferred


def _desktop_log_dir(settings) -> Path:
    if settings.data_dir is not None:
        return settings.resolved_data_dir / "logs"
    return settings.log_dir


def _configure_desktop_logging(settings) -> Path:
    log_dir = _desktop_log_dir(settings)
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "desktop.log"
    existing = [
        handler
        for handler in logging.getLogger().handlers
        if isinstance(handler, logging.FileHandler)
        and Path(handler.baseFilename) == log_path
    ]
    if not existing:
        handler = logging.FileHandler(log_path, encoding="utf-8")
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
        )
        logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.INFO)
    return log_path


def _wait_for_server_start(server: uvicorn.Server, thread: threading.Thread) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if server.started:
            return
        if not thread.is_alive():
            raise RuntimeError("Desktop server thread exited before startup.")
        time.sleep(0.1)
    raise RuntimeError("Desktop server did not report startup within 10 seconds.")


def _get_smoke_stop_file(settings) -> Path:
    stop_file_value = os.getenv(SMOKE_STOP_FILE_ENV)
    if not stop_file_value:
        raise RuntimeError("RTA_SMOKE_STOP_FILE is required when RTA_SMOKE_HEADLESS=1")
    stop_file = Path(stop_file_value)
    if not stop_file.is_absolute():
        raise RuntimeError("RTA_SMOKE_STOP_FILE must be an absolute path")
    data_dir = settings.resolved_data_dir.resolve()
    resolved = stop_file.resolve()
    if data_dir not in resolved.parents:
        raise RuntimeError("RTA_SMOKE_STOP_FILE must be under the configured smoke data directory")
    return resolved


def wait_for_smoke_stop(
    stop_file: Path,
    *,
    server_thread: threading.Thread,
    timeout_seconds: float = 300.0,
    poll_interval_seconds: float = 0.2,
) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if stop_file.exists():
            LOGGER.info("Smoke stop signal received: %s", stop_file)
            return
        if not server_thread.is_alive():
            raise RuntimeError("Desktop server thread exited before smoke stop signal.")
        time.sleep(poll_interval_seconds)
    raise TimeoutError(f"Smoke stop signal was not received within {timeout_seconds} seconds.")


def _run_webview(settings, port: int) -> None:
    import webview

    from .desktop_bridge import DesktopBridge

    bridge = DesktopBridge()
    window = webview.create_window(
        settings.app_name_ko,
        f"http://127.0.0.1:{port}",
        width=1440,
        height=900,
        js_api=bridge,
    )
    bridge.attach_window(window)
    webview.start()


def _run_smoke_headless(settings, server_thread: threading.Thread) -> None:
    stop_file = _get_smoke_stop_file(settings)
    LOGGER.info("Running smoke headless lifecycle. stop_file=%s", stop_file)
    wait_for_smoke_stop(stop_file, server_thread=server_thread)


def _shutdown_server(server: uvicorn.Server, thread: threading.Thread, port: int, timeout_seconds: float = 5.0) -> None:
    LOGGER.info("Stopping desktop server on 127.0.0.1:%s", port)
    server.should_exit = True
    thread.join(timeout=timeout_seconds)
    if thread.is_alive():
        LOGGER.error("Desktop server thread did not stop within %.1f seconds.", timeout_seconds)
        raise RuntimeError("Desktop server thread did not stop after shutdown request.")


def run_desktop() -> None:
    settings = get_settings()
    log_path = _configure_desktop_logging(settings)
    strict_port = os.getenv(STRICT_PORT_ENV) == "1"
    try:
        port = _select_desktop_port(settings.port, strict_port)
    except Exception:
        LOGGER.exception("Desktop port selection failed.")
        raise
    LOGGER.info(
        "Starting desktop server on 127.0.0.1:%s strict_port=%s data_dir=%s log_file=%s",
        port,
        strict_port,
        settings.resolved_data_dir,
        log_path,
    )
    from .main import app

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="info",
        log_config=None,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        _wait_for_server_start(server, thread)
        if os.getenv(SMOKE_HEADLESS_ENV) == "1":
            _run_smoke_headless(settings, thread)
        else:
            _run_webview(settings, port)
    except Exception:
        LOGGER.exception("Desktop runtime failed.")
        raise
    finally:
        _shutdown_server(server, thread, port)


if __name__ == "__main__":
    run_desktop()
