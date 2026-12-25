"""Integration tests for bidirectional clipboard sync, WebSocket events, PIN enforcement, and ServerRunner."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from it_share.server.app import create_app
from it_share.server.runner import ServerRunner
from it_share.server.state import AppState


def test_bidirectional_clipboard_sync_and_websocket(tmp_path: Path) -> None:
    state = AppState(download_dir=tmp_path)
    app = create_app(state)

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            init_msg = ws.receive_json()
            assert init_msg["event"] == "init"
            assert init_msg["data"]["clipboard"]["text"] == ""

            # Phone sends clipboard text via REST
            post_resp = client.post(
                "/api/clipboard",
                json={"text": "https://example.com/رابط-مهم", "source": "phone"},
            )
            assert post_resp.status_code == 200
            assert state.get_clipboard()["text"] == "https://example.com/رابط-مهم"

            ws_event = ws.receive_json()
            assert ws_event["event"] == "clipboard_updated"
            assert ws_event["data"]["text"] == "https://example.com/رابط-مهم"

            # PC updates clipboard -> pushed to WebSocket immediately
            state.set_clipboard("ملاحظة من الكمبيوتر إلى الهاتف", source="pc")
            ws_event_pc = ws.receive_json()
            assert ws_event_pc["event"] == "clipboard_updated"
            assert ws_event_pc["data"]["text"] == "ملاحظة من الكمبيوتر إلى الهاتف"
            assert ws_event_pc["data"]["source"] == "pc"

            # GET /api/clipboard reflects latest value
            get_resp = client.get("/api/clipboard")
            assert get_resp.status_code == 200
            assert get_resp.json()["text"] == "ملاحظة من الكمبيوتر إلى الهاتف"


def test_optional_pin_enforcement(tmp_path: Path) -> None:
    state = AppState(download_dir=tmp_path)
    sample = tmp_path / "doc.txt"
    sample.write_text("hello", encoding="utf-8")
    state.add_shared_files([sample])
    app = create_app(state)

    with TestClient(app) as client:
        # PIN is off by default
        assert client.get("/api/info").json()["pin_required"] is False
        assert client.get("/api/shared").status_code == 200

        # Enable 4-digit PIN
        state.set_pin_enabled(True, pin_code="4829")
        info = client.get("/api/info").json()
        assert info["pin_required"] is True
        assert info["authenticated"] is False

        # All protected endpoints must reject unauthenticated requests
        assert client.get("/api/shared").status_code == 401
        assert client.get("/api/clipboard").status_code == 401
        assert client.post("/api/clipboard", json={"text": "x"}).status_code == 401
        assert client.post("/api/upload/stream", content=b"abc", headers={"X-File-Name": "a.bin"}).status_code == 401
        assert client.get("/api/shared/download-zip").status_code == 401

        # WebSocket rejects without valid PIN
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws"):
                pass
        assert exc_info.value.code == 4401

        # Wrong PIN rejected
        bad = client.post("/api/auth/verify", json={"pin": "0000"})
        assert bad.status_code == 401

        # Valid PIN via header works immediately
        hdr_ok = client.get("/api/shared", headers={"X-ITShare-PIN": "4829"})
        assert hdr_ok.status_code == 200

        # Valid PIN via /api/auth/verify sets cookie and unlocks everything
        ok = client.post("/api/auth/verify", json={"pin": "4829"})
        assert ok.status_code == 200
        assert client.get("/api/info").json()["authenticated"] is True
        assert client.get("/api/shared").status_code == 200
        assert client.post("/api/clipboard", json={"text": "مفتوح"}).status_code == 200

        with client.websocket_connect("/ws?pin=4829") as ws:
            msg = ws.receive_json()
            assert msg["event"] == "init"


def test_background_server_runner_starts_and_stops_cleanly(tmp_path: Path) -> None:
    state = AppState(download_dir=tmp_path)
    runner = ServerRunner(state=state, host="127.0.0.1")
    runner.start()
    try:
        assert runner.is_running is True
        assert runner.verify_listening() is True
        resp = httpx.get(f"http://127.0.0.1:{runner.port}/api/info", timeout=3.0)
        assert resp.status_code == 200
        assert resp.json()["app_name"] == "IT Share"
    finally:
        runner.stop()


def test_server_runner_succeeds_in_windowed_mode_with_none_stdio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Simulate PyInstaller console=False where sys.stdout and sys.stderr are None."""
    import sys

    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)

    state = AppState(download_dir=tmp_path)
    runner = ServerRunner(state=state, host="127.0.0.1")
    runner.start()
    try:
        assert runner.is_running is True
        assert runner.last_error is None
        assert runner.verify_listening() is True
        resp = httpx.get(f"http://127.0.0.1:{runner.port}/api/info", timeout=3.0)
        assert resp.status_code == 200
        assert resp.json()["app_name"] == "IT Share"
    finally:
        runner.stop()
