"""FastAPI + WebSocket server for lossless streaming Wi-Fi file transfers."""

from __future__ import annotations

import asyncio
import io
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

import aiofiles
from fastapi import FastAPI, File, HTTPException, Query, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel
from starlette.requests import ClientDisconnect

from it_share.config import APP_NAME, APP_VERSION, CHUNK_SIZE, COPYRIGHT_TEXT, get_assets_dir, get_web_dir
from it_share.server.state import AppState
from it_share.server.storage import resolve_unique_path, sanitize_filename
from it_share.server.streaming_zip import iter_streaming_zip

PIN_COOKIE_NAME = "it_share_pin"
PIN_HEADER_NAME = "X-ITShare-PIN"


class PinVerifyRequest(BaseModel):
    pin: str


class ClipboardUpdateRequest(BaseModel):
    text: str
    source: str = "phone"


def _build_content_disposition(filename: str, disposition: str = "attachment") -> str:
    """Build RFC 5987 Content-Disposition header supporting Arabic & Unicode filenames."""
    ascii_fallback = "".join(ch if 32 <= ord(ch) < 127 and ch not in {'"', "\\"} else "_" for ch in filename)
    if not ascii_fallback.strip("_ "):
        ext = Path(filename).suffix
        ascii_fallback = f"download{ext}"
    encoded = quote(filename, safe="")
    return f"{disposition}; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded}"


def _extract_pin_from_request(request: Request) -> str | None:
    return (
        request.headers.get(PIN_HEADER_NAME)
        or request.query_params.get("pin")
        or request.cookies.get(PIN_COOKIE_NAME)
    )


def _require_pin(state: AppState, request: Request) -> None:
    if not state.pin_enabled:
        return
    candidate = _extract_pin_from_request(request)
    if not state.verify_pin(candidate):
        raise HTTPException(
            status_code=401,
            detail={"message": "رمز PIN مطلوب أو غير صحيح", "pin_required": True},
        )


def _stream_file_chunks(path: Path, start: int = 0, end: int | None = None):
    """Generator yielding 1 MiB lossless chunks directly from disk."""
    with open(path, "rb") as f:
        if start > 0:
            f.seek(start)
        remaining = None if end is None else (end - start + 1)
        while True:
            to_read = CHUNK_SIZE if remaining is None else min(CHUNK_SIZE, remaining)
            if to_read <= 0:
                break
            chunk = f.read(to_read)
            if not chunk:
                break
            if remaining is not None:
                remaining -= len(chunk)
            yield chunk


def create_app(state: AppState) -> FastAPI:
    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        state.bind_event_loop(asyncio.get_running_loop())
        yield

    app = FastAPI(title=APP_NAME, version=APP_VERSION, docs_url=None, redoc_url=None, lifespan=_lifespan)
    app.state.it_share = state

    web_dir = get_web_dir()
    assets_dir = get_assets_dir()

    if web_dir.is_dir():
        app.mount("/static", StaticFiles(directory=str(web_dir)), name="static")

    # ── Web UI & Icons ──────────────────────────────────────────────────
    @app.get("/", response_class=HTMLResponse)
    async def index() -> Response:
        index_path = web_dir / "index.html"
        if not index_path.is_file():
            return HTMLResponse("<h1>IT Share</h1>", status_code=200)
        return FileResponse(index_path, media_type="text/html; charset=utf-8")

    @app.get("/favicon.ico")
    async def favicon_ico() -> Response:
        ico_path = assets_dir / "icon.ico"
        if ico_path.is_file():
            return FileResponse(ico_path, media_type="image/x-icon")
        return Response(status_code=404)

    @app.get("/favicon-32.png")
    async def favicon_png() -> Response:
        p = assets_dir / "favicon-32.png"
        if p.is_file():
            return FileResponse(p, media_type="image/png")
        return Response(status_code=404)

    @app.get("/apple-touch-icon.png")
    async def apple_touch_icon() -> Response:
        p = assets_dir / "apple-touch-icon.png"
        if p.is_file():
            return FileResponse(p, media_type="image/png")
        return Response(status_code=404)

    @app.get("/icon.svg")
    async def icon_svg() -> Response:
        p = assets_dir / "icon.svg"
        if p.is_file():
            return FileResponse(p, media_type="image/svg+xml")
        return Response(status_code=404)

    # ── Server Info & PIN Auth ──────────────────────────────────────────
    @app.get("/api/info")
    async def get_info(request: Request) -> dict[str, Any]:
        pin_req = state.pin_enabled
        authed = (not pin_req) or state.verify_pin(_extract_pin_from_request(request))
        return {
            "app_name": APP_NAME,
            "version": APP_VERSION,
            "copyright": COPYRIGHT_TEXT,
            "pin_required": pin_req,
            "authenticated": authed,
            "connected_clients": state.connected_clients,
            "shared_count": len(state.list_shared_files()),
        }

    @app.post("/api/auth/verify")
    async def verify_pin(body: PinVerifyRequest) -> JSONResponse:
        if not state.verify_pin(body.pin):
            raise HTTPException(status_code=401, detail={"message": "رمز PIN غير صحيح", "pin_required": True})
        resp = JSONResponse({"ok": True})
        resp.set_cookie(
            key=PIN_COOKIE_NAME,
            value=body.pin.strip(),
            httponly=True,
            samesite="lax",
            max_age=86400,
        )
        return resp

    # ── PC → Phone Shared Files ─────────────────────────────────────────
    @app.get("/api/shared")
    async def list_shared(request: Request) -> dict[str, Any]:
        _require_pin(state, request)
        return {"files": state.list_shared_files_dicts()}

    @app.get("/api/shared/download-zip")
    async def download_all_zip(
        request: Request,
        ids: str | None = Query(default=None, description="Optional comma-separated file IDs"),
    ) -> StreamingResponse:
        _require_pin(state, request)
        all_files = state.list_shared_files()
        if ids:
            wanted = {item.strip() for item in ids.split(",") if item.strip()}
            selected = [sf for sf in all_files if sf.id in wanted]
        else:
            selected = all_files

        if not selected:
            raise HTTPException(status_code=404, detail="لا توجد ملفات متاحة للتحميل")

        pairs = [(sf.path, sf.name) for sf in selected]
        headers = {
            "Content-Disposition": _build_content_disposition("IT_Share_Files.zip"),
            "Cache-Control": "no-store",
        }
        return StreamingResponse(
            iter_streaming_zip(pairs),
            media_type="application/zip",
            headers=headers,
        )

    @app.get("/api/shared/{file_id}/download")
    async def download_single_file(file_id: str, request: Request) -> StreamingResponse:
        _require_pin(state, request)
        sf = state.get_shared_file(file_id)
        if sf is None or not sf.path.is_file():
            raise HTTPException(status_code=404, detail="الملف غير موجود")

        file_size = sf.path.stat().st_size
        range_header = request.headers.get("range")
        headers = {
            "Content-Disposition": _build_content_disposition(sf.name),
            "Accept-Ranges": "bytes",
            "Cache-Control": "no-store",
        }

        if range_header and range_header.startswith("bytes="):
            try:
                spec = range_header.replace("bytes=", "", 1).split(",")[0].strip()
                start_s, end_s = spec.split("-", 1)
                start = int(start_s) if start_s else 0
                end = int(end_s) if end_s else file_size - 1
                start = max(0, start)
                end = min(file_size - 1, end)
                if start <= end < file_size:
                    headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"
                    headers["Content-Length"] = str(end - start + 1)
                    return StreamingResponse(
                        _stream_file_chunks(sf.path, start=start, end=end),
                        status_code=206,
                        media_type=sf.mime_type,
                        headers=headers,
                    )
            except ValueError:
                pass

        headers["Content-Length"] = str(file_size)
        return StreamingResponse(
            _stream_file_chunks(sf.path),
            status_code=200,
            media_type=sf.mime_type,
            headers=headers,
        )

    @app.get("/api/shared/{file_id}/thumb")
    async def get_thumbnail(file_id: str, request: Request) -> Response:
        _require_pin(state, request)
        sf = state.get_shared_file(file_id)
        if sf is None or not sf.path.is_file():
            raise HTTPException(status_code=404, detail="الملف غير موجود")

        def _make_thumb() -> bytes:
            with Image.open(sf.path) as img:
                img = ImageOps.exif_transpose(img)
                img.thumbnail((160, 160), Image.Resampling.LANCZOS)
                if img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=82)
                return buf.getvalue()

        try:
            thumb_bytes = await asyncio.to_thread(_make_thumb)
        except Exception:
            raise HTTPException(status_code=415, detail="لا يمكن إنشاء مصغرة لهذا الملف")

        return Response(
            content=thumb_bytes,
            media_type="image/jpeg",
            headers={"Cache-Control": "private, max-age=300"},
        )

    # ── Phone → PC Streaming Upload (Raw Binary Stream) ─────────────────
    @app.post("/api/upload/stream")
    async def upload_stream(request: Request) -> dict[str, Any]:
        """Stream a single file directly from request body to disk in chunks (zero RAM spike)."""
        _require_pin(state, request)
        raw_header_name = request.headers.get("X-File-Name") or request.query_params.get("filename") or "file"
        decoded_name = unquote(raw_header_name)
        safe_name = sanitize_filename(decoded_name)

        dest_dir = state.download_dir
        dest_dir.mkdir(parents=True, exist_ok=True)
        part_path = dest_dir / f".itshare_{uuid.uuid4().hex}.part"

        total_written = 0
        try:
            async with aiofiles.open(part_path, "wb") as f:
                async for chunk in request.stream():
                    if not chunk:
                        continue
                    await f.write(chunk)
                    total_written += len(chunk)

            final_path = resolve_unique_path(dest_dir, safe_name)
            os.replace(part_path, final_path)
        except (ClientDisconnect, asyncio.CancelledError):
            if part_path.exists():
                part_path.unlink(missing_ok=True)
            raise HTTPException(status_code=499, detail="تم إلغاء الرفع")
        except Exception as exc:
            if part_path.exists():
                part_path.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail=f"فشل حفظ الملف: {exc}") from exc

        rf = state.record_received_file(final_path, total_written)
        return {"ok": True, "file": rf.to_dict()}

    # ── Phone → PC Multipart Batch Upload (Chunked 1 MiB Writes) ────────
    @app.post("/api/upload")
    async def upload_multipart(
        request: Request,
        files: list[UploadFile] = File(...),
    ) -> dict[str, Any]:
        """Accept single or batch multipart/form-data uploads, streaming in 1 MiB chunks."""
        _require_pin(state, request)
        if not files:
            raise HTTPException(status_code=400, detail="لم يتم اختيار أي ملفات")

        dest_dir = state.download_dir
        dest_dir.mkdir(parents=True, exist_ok=True)
        saved: list[dict[str, Any]] = []

        for upload in files:
            safe_name = sanitize_filename(upload.filename or "file")
            part_path = dest_dir / f".itshare_{uuid.uuid4().hex}.part"
            total_written = 0
            try:
                async with aiofiles.open(part_path, "wb") as out:
                    while True:
                        chunk = await upload.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        await out.write(chunk)
                        total_written += len(chunk)

                final_path = resolve_unique_path(dest_dir, safe_name)
                os.replace(part_path, final_path)
            except Exception as exc:
                if part_path.exists():
                    part_path.unlink(missing_ok=True)
                raise HTTPException(status_code=500, detail=f"فشل حفظ الملف {safe_name}: {exc}") from exc
            finally:
                await upload.close()

            rf = state.record_received_file(final_path, total_written)
            saved.append(rf.to_dict())

        return {"ok": True, "count": len(saved), "files": saved}

    # ── Received Files List ─────────────────────────────────────────────
    @app.get("/api/received")
    async def list_received(request: Request) -> dict[str, Any]:
        _require_pin(state, request)
        return {"files": state.list_received_files_dicts()}

    # ── Bidirectional Clipboard / Text & Link Sync ──────────────────────
    @app.get("/api/clipboard")
    async def get_clipboard(request: Request) -> dict[str, Any]:
        _require_pin(state, request)
        return state.get_clipboard()

    @app.post("/api/clipboard")
    async def update_clipboard(request: Request, body: ClipboardUpdateRequest) -> dict[str, Any]:
        _require_pin(state, request)
        return state.set_clipboard(body.text, source=body.source or "phone")

    # ── Real-Time WebSocket ─────────────────────────────────────────────
    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        pin_candidate = ws.query_params.get("pin") or ws.cookies.get(PIN_COOKIE_NAME)
        if state.pin_enabled and not state.verify_pin(pin_candidate):
            await ws.close(code=4401, reason="PIN required")
            return

        await ws.accept()
        try:
            # Send initial state snapshot as the very first frame
            await ws.send_json(
                {
                    "event": "init",
                    "data": {
                        "shared_files": state.list_shared_files_dicts(),
                        "clipboard": state.get_clipboard(),
                        "pin_required": state.pin_enabled,
                        "connected_clients": state.connected_clients + 1,
                    },
                }
            )
            await state.register_ws(ws)
            while True:
                msg = await ws.receive_json()
                event = msg.get("event")
                data = msg.get("data") or {}
                if event == "clipboard_set":
                    text = str(data.get("text", ""))
                    state.set_clipboard(text, source="phone")
                elif event == "ping":
                    await ws.send_json({"event": "pong", "data": {}})
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            await state.unregister_ws(ws)

    return app
