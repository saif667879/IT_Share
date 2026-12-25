"""Thread-safe application state and WebSocket/UI event hub for IT Share."""

from __future__ import annotations

import asyncio
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from fastapi import WebSocket

from it_share.config import get_default_download_dir
from it_share.server.storage import classify_file_kind, format_size, guess_mime_type


@dataclass
class SharedFile:
    id: str
    path: Path
    name: str
    size: int
    kind: str
    mime_type: str
    added_at: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "size": self.size,
            "size_label": format_size(self.size),
            "kind": self.kind,
            "mime_type": self.mime_type,
            "added_at": self.added_at,
            "has_thumb": self.kind == "image" and self.path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"},
        }


@dataclass
class ReceivedFile:
    id: str
    path: Path
    name: str
    size: int
    kind: str
    received_at: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "path": str(self.path),
            "size": self.size,
            "size_label": format_size(self.size),
            "kind": self.kind,
            "received_at": self.received_at,
        }


def generate_pin() -> str:
    return f"{secrets.randbelow(10000):04d}"


class AppState:
    """Central thread-safe state shared between the FastAPI server and PySide6 UI."""

    def __init__(self, download_dir: Path | None = None) -> None:
        self._lock = threading.RLock()
        self._download_dir: Path = (download_dir or get_default_download_dir()).resolve()
        self._download_dir.mkdir(parents=True, exist_ok=True)

        self._shared_files: dict[str, SharedFile] = {}
        self._received_files: list[ReceivedFile] = []

        self._clipboard_text: str = ""
        self._clipboard_updated_at: float = 0.0
        self._clipboard_source: str = "pc"

        self._pin_enabled: bool = False
        self._pin_code: str = generate_pin()

        # Async WebSocket connection tracking (managed on the server event loop)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._websockets: set[WebSocket] = set()

        # UI callbacks: fn(event_name: str, payload: dict)
        self._ui_listeners: list[Callable[[str, dict[str, Any]], None]] = []

    # ── Event loop binding ──────────────────────────────────────────────
    def bind_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            self._loop = loop

    def add_ui_listener(self, callback: Callable[[str, dict[str, Any]], None]) -> None:
        with self._lock:
            self._ui_listeners.append(callback)

    def _notify_ui(self, event: str, payload: dict[str, Any]) -> None:
        with self._lock:
            listeners = list(self._ui_listeners)
        for cb in listeners:
            try:
                cb(event, payload)
            except Exception:
                pass

    # ── Destination folder ──────────────────────────────────────────────
    @property
    def download_dir(self) -> Path:
        with self._lock:
            return self._download_dir

    def set_download_dir(self, new_dir: Path) -> Path:
        resolved = Path(new_dir).expanduser().resolve()
        resolved.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self._download_dir = resolved
        self._notify_ui("download_dir_changed", {"path": str(resolved)})
        return resolved

    # ── PIN security ────────────────────────────────────────────────────
    @property
    def pin_enabled(self) -> bool:
        with self._lock:
            return self._pin_enabled

    @property
    def pin_code(self) -> str:
        with self._lock:
            return self._pin_code

    def set_pin_enabled(self, enabled: bool, pin_code: str | None = None) -> tuple[bool, str]:
        with self._lock:
            self._pin_enabled = bool(enabled)
            if pin_code is not None:
                self._pin_code = pin_code
            elif self._pin_enabled and not self._pin_code:
                self._pin_code = generate_pin()
            state_pair = (self._pin_enabled, self._pin_code)
        self.schedule_broadcast("pin_changed", {"pin_required": state_pair[0]})
        self._notify_ui("pin_changed", {"enabled": state_pair[0], "pin": state_pair[1]})
        return state_pair

    def regenerate_pin(self) -> str:
        with self._lock:
            self._pin_code = generate_pin()
            pin = self._pin_code
            enabled = self._pin_enabled
        self.schedule_broadcast("pin_changed", {"pin_required": enabled})
        self._notify_ui("pin_changed", {"enabled": enabled, "pin": pin})
        return pin

    def verify_pin(self, candidate: str | None) -> bool:
        with self._lock:
            if not self._pin_enabled:
                return True
            if not candidate:
                return False
            return secrets.compare_digest(str(candidate).strip(), self._pin_code)

    # ── PC → Phone shared files ─────────────────────────────────────────
    def add_shared_files(self, paths: list[Path | str]) -> list[SharedFile]:
        added: list[SharedFile] = []
        with self._lock:
            existing_paths = {sf.path.resolve() for sf in self._shared_files.values()}
            for raw_p in paths:
                p = Path(raw_p).expanduser().resolve()
                if not p.is_file():
                    continue
                if p in existing_paths:
                    continue
                sf = SharedFile(
                    id=uuid.uuid4().hex[:12],
                    path=p,
                    name=p.name,
                    size=p.stat().st_size,
                    kind=classify_file_kind(p.name),
                    mime_type=guess_mime_type(p.name),
                    added_at=time.time(),
                )
                self._shared_files[sf.id] = sf
                existing_paths.add(p)
                added.append(sf)

        if added:
            payload = {"files": self.list_shared_files_dicts()}
            self.schedule_broadcast("shared_updated", payload)
            self._notify_ui("shared_updated", payload)
        return added

    def remove_shared_file(self, file_id: str) -> bool:
        with self._lock:
            removed = self._shared_files.pop(file_id, None) is not None
        if removed:
            payload = {"files": self.list_shared_files_dicts()}
            self.schedule_broadcast("shared_updated", payload)
            self._notify_ui("shared_updated", payload)
        return removed

    def clear_shared_files(self) -> None:
        with self._lock:
            had_any = bool(self._shared_files)
            self._shared_files.clear()
        if had_any:
            payload = {"files": []}
            self.schedule_broadcast("shared_updated", payload)
            self._notify_ui("shared_updated", payload)

    def get_shared_file(self, file_id: str) -> SharedFile | None:
        with self._lock:
            sf = self._shared_files.get(file_id)
            if sf and not sf.path.is_file():
                self._shared_files.pop(file_id, None)
                return None
            return sf

    def list_shared_files(self) -> list[SharedFile]:
        with self._lock:
            valid: list[SharedFile] = []
            stale_ids: list[str] = []
            for fid, sf in self._shared_files.items():
                if sf.path.is_file():
                    valid.append(sf)
                else:
                    stale_ids.append(fid)
            for fid in stale_ids:
                self._shared_files.pop(fid, None)
            return valid

    def list_shared_files_dicts(self) -> list[dict[str, Any]]:
        return [sf.to_dict() for sf in self.list_shared_files()]

    # ── Phone → PC received files ───────────────────────────────────────
    def record_received_file(self, path: Path, size: int) -> ReceivedFile:
        rf = ReceivedFile(
            id=uuid.uuid4().hex[:12],
            path=path.resolve(),
            name=path.name,
            size=size,
            kind=classify_file_kind(path.name),
            received_at=time.time(),
        )
        with self._lock:
            self._received_files.insert(0, rf)
            # Keep history bounded
            if len(self._received_files) > 500:
                self._received_files = self._received_files[:500]
        item_dict = rf.to_dict()
        self.schedule_broadcast("received_file", {"file": item_dict})
        self._notify_ui("received_file", {"file": item_dict})
        return rf

    def list_received_files_dicts(self) -> list[dict[str, Any]]:
        with self._lock:
            return [rf.to_dict() for rf in self._received_files]

    def clear_received_history(self) -> None:
        with self._lock:
            self._received_files.clear()
        self._notify_ui("received_cleared", {})

    # ── Clipboard / Text & Link Sync ────────────────────────────────────
    def get_clipboard(self) -> dict[str, Any]:
        with self._lock:
            return {
                "text": self._clipboard_text,
                "updated_at": self._clipboard_updated_at,
                "source": self._clipboard_source,
            }

    def set_clipboard(self, text: str, source: str = "pc") -> dict[str, Any]:
        with self._lock:
            self._clipboard_text = text
            self._clipboard_updated_at = time.time()
            self._clipboard_source = source
            payload = {
                "text": self._clipboard_text,
                "updated_at": self._clipboard_updated_at,
                "source": self._clipboard_source,
            }
        self.schedule_broadcast("clipboard_updated", payload)
        self._notify_ui("clipboard_updated", payload)
        return payload

    # ── WebSocket connections & broadcast ───────────────────────────────
    @property
    def connected_clients(self) -> int:
        with self._lock:
            return len(self._websockets)

    async def register_ws(self, ws: WebSocket) -> None:
        with self._lock:
            self._websockets.add(ws)
            count = len(self._websockets)
        self._notify_ui("clients_changed", {"count": count})
        await self.broadcast("clients_changed", {"count": count}, exclude=ws)

    async def unregister_ws(self, ws: WebSocket) -> None:
        with self._lock:
            self._websockets.discard(ws)
            count = len(self._websockets)
        self._notify_ui("clients_changed", {"count": count})
        await self.broadcast("clients_changed", {"count": count})

    async def broadcast(
        self,
        event: str,
        data: dict[str, Any],
        exclude: WebSocket | None = None,
    ) -> None:
        message = {"event": event, "data": data}
        with self._lock:
            sockets = [s for s in self._websockets if s is not exclude]
        dead: list[WebSocket] = []
        for ws in sockets:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        if dead:
            with self._lock:
                for ws in dead:
                    self._websockets.discard(ws)
                count = len(self._websockets)
            self._notify_ui("clients_changed", {"count": count})

    def schedule_broadcast(self, event: str, data: dict[str, Any]) -> None:
        """Thread-safely schedule a WebSocket broadcast from any thread."""
        with self._lock:
            loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            running = asyncio.get_running_loop()
            if running is loop:
                loop.create_task(self.broadcast(event, data))
                return
        except RuntimeError:
            pass
        try:
            asyncio.run_coroutine_threadsafe(self.broadcast(event, data), loop)
        except Exception:
            pass
