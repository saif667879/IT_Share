"""Integration tests for 100% lossless chunked streaming uploads, downloads, and streaming ZIP."""

from __future__ import annotations

import hashlib
import io
import os
import zipfile
from pathlib import Path
from urllib.parse import quote

from fastapi.testclient import TestClient
from PIL import Image

from it_share.server.app import create_app
from it_share.server.state import AppState


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_single_chunked_streaming_upload_lossless_sha256(tmp_path: Path) -> None:
    state = AppState(download_dir=tmp_path)
    app = create_app(state)

    # 2.5 MiB random payload spanning multiple 1 MiB chunks
    payload = os.urandom(2 * 1024 * 1024 + 512 * 1024)
    expected_hash = _sha256(payload)
    arabic_name = "فيديو_رحلة_بغداد_4K.mp4"

    with TestClient(app) as client:
        resp = client.post(
            "/api/upload/stream",
            content=payload,
            headers={
                "X-File-Name": quote(arabic_name),
                "Content-Type": "application/octet-stream",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["file"]["name"] == arabic_name
        assert body["file"]["size"] == len(payload)

    saved_path = tmp_path / arabic_name
    assert saved_path.is_file()
    assert _sha256(saved_path.read_bytes()) == expected_hash


def test_batch_multipart_upload_and_duplicate_handling(tmp_path: Path) -> None:
    state = AppState(download_dir=tmp_path)
    app = create_app(state)

    data_a = os.urandom(128 * 1024)
    data_b = os.urandom(256 * 1024)
    data_dup = os.urandom(64 * 1024)

    with TestClient(app) as client:
        resp = client.post(
            "/api/upload",
            files=[
                ("files", ("مستند_أول.pdf", data_a, "application/pdf")),
                ("files", ("صورة_عالية_الدقة.jpg", data_b, "image/jpeg")),
                ("files", ("مستند_أول.pdf", data_dup, "application/pdf")),
            ],
        )
        assert resp.status_code == 200
        result = resp.json()
        assert result["count"] == 3
        names = [f["name"] for f in result["files"]]
        assert names == ["مستند_أول.pdf", "صورة_عالية_الدقة.jpg", "مستند_أول (1).pdf"]

    assert _sha256((tmp_path / "مستند_أول.pdf").read_bytes()) == _sha256(data_a)
    assert _sha256((tmp_path / "صورة_عالية_الدقة.jpg").read_bytes()) == _sha256(data_b)
    assert _sha256((tmp_path / "مستند_أول (1).pdf").read_bytes()) == _sha256(data_dup)


def test_single_download_range_and_batch_streaming_zip(tmp_path: Path) -> None:
    download_dir = tmp_path / "recv"
    share_dir = tmp_path / "share"
    share_dir.mkdir()

    file1 = share_dir / "تقرير_مشروع.pdf"
    file2 = share_dir / "photo_sample.png"
    bytes1 = os.urandom(1500 * 1024)  # 1.5 MiB
    file1.write_bytes(bytes1)

    # Create a real PNG image to also verify thumbnail generation
    img_buf = io.BytesIO()
    Image.new("RGB", (320, 240), color=(0, 191, 165)).save(img_buf, format="PNG")
    bytes2 = img_buf.getvalue()
    file2.write_bytes(bytes2)

    state = AppState(download_dir=download_dir)
    added = state.add_shared_files([file1, file2])
    assert len(added) == 2

    app = create_app(state)
    with TestClient(app) as client:
        # List shared files
        list_resp = client.get("/api/shared")
        assert list_resp.status_code == 200
        shared_items = list_resp.json()["files"]
        assert len(shared_items) == 2

        id1 = added[0].id
        id2 = added[1].id

        # Single lossless download + RFC 5987 Arabic header
        dl1 = client.get(f"/api/shared/{id1}/download")
        assert dl1.status_code == 200
        assert _sha256(dl1.content) == _sha256(bytes1)
        assert "filename*=UTF-8''" in dl1.headers["content-disposition"]

        # HTTP Range partial download
        partial = client.get(f"/api/shared/{id1}/download", headers={"Range": "bytes=0-1023"})
        assert partial.status_code == 206
        assert partial.content == bytes1[:1024]

        # Thumbnail for PNG image
        thumb = client.get(f"/api/shared/{id2}/thumb")
        assert thumb.status_code == 200
        assert thumb.headers["content-type"] == "image/jpeg"
        assert len(thumb.content) > 100

        # Batch on-the-fly streaming ZIP download
        zip_resp = client.get("/api/shared/download-zip")
        assert zip_resp.status_code == 200
        assert zip_resp.headers["content-type"] == "application/zip"

        with zipfile.ZipFile(io.BytesIO(zip_resp.content), "r") as zf:
            names = set(zf.namelist())
            assert names == {"تقرير_مشروع.pdf", "photo_sample.png"}
            assert _sha256(zf.read("تقرير_مشروع.pdf")) == _sha256(bytes1)
            assert _sha256(zf.read("photo_sample.png")) == _sha256(bytes2)


def test_web_ui_and_brand_icons_served(tmp_path: Path) -> None:
    state = AppState(download_dir=tmp_path)
    app = create_app(state)
    with TestClient(app) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert 'dir="rtl"' in home.text
        assert "IT Share" in home.text
        assert "© 2026 Shahrazad. All rights reserved." in home.text

        assert client.get("/favicon.ico").status_code == 200
        assert client.get("/apple-touch-icon.png").status_code == 200
        assert client.get("/icon.svg").status_code == 200
