from __future__ import annotations

import socket
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from app import desktop
from app.api.routes import health


def _reserve_loopback_port() -> tuple[socket.socket, int]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    return sock, sock.getsockname()[1]


def test_strict_port_mode_uses_configured_port() -> None:
    sock, port = _reserve_loopback_port()
    sock.close()

    assert desktop._select_desktop_port(port, strict_port=True) == port


def test_normal_port_mode_falls_back_when_preferred_port_is_busy() -> None:
    sock, port = _reserve_loopback_port()
    try:
        selected = desktop._select_desktop_port(port, strict_port=False)
    finally:
        sock.close()

    assert selected != port
    assert port < selected <= port + 19
    assert desktop._port_can_bind(selected)


def test_strict_port_mode_fails_when_configured_port_is_busy() -> None:
    sock, port = _reserve_loopback_port()
    try:
        with pytest.raises(RuntimeError, match=f"127.0.0.1:{port}"):
            desktop._select_desktop_port(port, strict_port=True)
    finally:
        sock.close()


def test_desktop_log_path_uses_explicit_data_dir(tmp_path: Path) -> None:
    settings = SimpleNamespace(
        data_dir=tmp_path,
        resolved_data_dir=tmp_path,
        log_dir=tmp_path / "external-logs",
    )

    assert desktop._desktop_log_dir(settings) == tmp_path / "logs"


def test_health_response_is_ok() -> None:
    assert health()["status"] == "ok"


def test_windows_smoke_script_uses_selected_port_and_cleans_environment() -> None:
    script = Path(__file__).resolve().parents[2] / "scripts" / "smoke_test_windows.ps1"
    text = script.read_text(encoding="utf-8")

    assert "function Get-FreeTcpPort" in text
    assert '$env:RTA_PORT = "$smokePort"' in text
    assert '$env:RTA_STRICT_PORT = "1"' in text
    assert '$env:RTA_SMOKE_HEADLESS = "1"' in text
    assert "$env:RTA_SMOKE_STOP_FILE = $stopFile" in text
    assert '"$baseUrl/health"' in text
    assert '"$baseUrl/api/analysis"' in text
    assert '"https://*.kakaocdn.net"' in text
    assert "-UseBasicParsing" in text
    assert "CloseMainWindow" not in text
    assert "Application did not exit normally after smoke stop signal." in text
    assert "http://127.0.0.1:8765" not in text
    assert "Port 8765" not in text
    assert "Remove-Item Env:\\RTA_HOST" in text
    assert "Remove-Item Env:\\RTA_PORT" in text
    assert "Remove-Item Env:\\RTA_STRICT_PORT" in text
    assert "Remove-Item Env:\\RTA_DATA_DIR" in text
    assert "Remove-Item Env:\\RTA_SMOKE_HEADLESS" in text
    assert "Remove-Item Env:\\RTA_SMOKE_STOP_FILE" in text


def test_default_webview_path_is_used_when_smoke_headless_is_not_set(monkeypatch) -> None:
    calls: list[tuple[str, tuple, dict]] = []

    fake_webview = SimpleNamespace(
        create_window=lambda *args, **kwargs: calls.append(("create_window", args, kwargs)) or "window",
        start=lambda: calls.append(("start", (), {})),
    )
    monkeypatch.setitem(sys.modules, "webview", fake_webview)

    desktop._run_webview(SimpleNamespace(app_name_ko="App"), 8123)

    assert calls[0][0] == "create_window"
    assert calls[0][1] == ("App", "http://127.0.0.1:8123")
    assert calls[0][2]["width"] == 1440
    assert calls[0][2]["height"] == 900
    assert calls[0][2]["js_api"]._window == "window"
    assert calls[1] == ("start", (), {})


def test_smoke_headless_requires_stop_file(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv(desktop.SMOKE_STOP_FILE_ENV, raising=False)
    settings = SimpleNamespace(resolved_data_dir=tmp_path)

    with pytest.raises(RuntimeError, match="RTA_SMOKE_STOP_FILE is required"):
        desktop._get_smoke_stop_file(settings)


def test_smoke_stop_file_must_be_under_data_dir(monkeypatch, tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside-stop.signal"
    monkeypatch.setenv(desktop.SMOKE_STOP_FILE_ENV, str(outside))
    settings = SimpleNamespace(resolved_data_dir=tmp_path)

    with pytest.raises(RuntimeError, match="under the configured smoke data directory"):
        desktop._get_smoke_stop_file(settings)


def test_wait_for_smoke_stop_waits_until_file_is_created(tmp_path: Path) -> None:
    stop_file = tmp_path / "smoke-stop.signal"
    keep_alive = threading.Event()
    server_thread = threading.Thread(target=keep_alive.wait, args=(2,))
    server_thread.start()
    error: list[BaseException] = []

    def wait_for_stop() -> None:
        try:
            desktop.wait_for_smoke_stop(
                stop_file,
                server_thread=server_thread,
                timeout_seconds=1,
                poll_interval_seconds=0.01,
            )
        except Exception as exc:  # pragma: no cover - surfaced by assertion below
            error.append(exc)

    waiter = threading.Thread(target=wait_for_stop)
    waiter.start()
    time.sleep(0.05)
    assert waiter.is_alive()

    stop_file.write_text("stop", encoding="ascii")
    waiter.join(timeout=1)
    keep_alive.set()
    server_thread.join(timeout=1)

    assert not waiter.is_alive()
    assert error == []


def test_wait_for_smoke_stop_detects_server_thread_exit(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="exited before smoke stop signal"):
        desktop.wait_for_smoke_stop(
            tmp_path / "missing.signal",
            server_thread=threading.Thread(),
            timeout_seconds=1,
            poll_interval_seconds=0.01,
        )


def test_wait_for_smoke_stop_times_out(tmp_path: Path) -> None:
    keep_alive = threading.Event()
    server_thread = threading.Thread(target=keep_alive.wait, args=(1,))
    server_thread.start()
    try:
        with pytest.raises(TimeoutError, match="Smoke stop signal was not received"):
            desktop.wait_for_smoke_stop(
                tmp_path / "missing.signal",
                server_thread=server_thread,
                timeout_seconds=0.03,
                poll_interval_seconds=0.01,
            )
    finally:
        keep_alive.set()
        server_thread.join(timeout=1)


def test_shutdown_server_sets_should_exit() -> None:
    server = SimpleNamespace(should_exit=False)

    class JoinedThread:
        def __init__(self) -> None:
            self.timeout = None
            self.alive = True

        def join(self, timeout=None) -> None:
            self.timeout = timeout
            self.alive = False

        def is_alive(self) -> bool:
            return self.alive

    thread = JoinedThread()

    desktop._shutdown_server(server, thread, 8123, timeout_seconds=0.5)

    assert server.should_exit is True
    assert thread.timeout == 0.5


def test_shutdown_server_fails_when_thread_stays_alive() -> None:
    server = SimpleNamespace(should_exit=False)
    thread = SimpleNamespace(join=lambda timeout=None: None, is_alive=lambda: True)

    with pytest.raises(RuntimeError, match="did not stop"):
        desktop._shutdown_server(server, thread, 8123, timeout_seconds=0.01)

    assert server.should_exit is True
