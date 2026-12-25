"""On-the-fly streaming ZIP generator (zero temporary archive, constant low RAM)."""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Iterable, Iterator

from zipstream import ZipStream

from it_share.config import CHUNK_SIZE


def _dedupe_arcname(name: str, used: set[str]) -> str:
    if name not in used:
        used.add(name)
        return name
    p = Path(name)
    counter = 1
    while True:
        candidate = f"{p.stem} ({counter}){p.suffix}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        counter += 1


def iter_streaming_zip(files: Iterable[tuple[Path, str]]) -> Iterator[bytes]:
    """Yield chunks of a lossless (ZIP_STORED) ZIP archive streamed directly from disk.

    Using ZIP_STORED avoids CPU bottlenecks on already-compressed media (JPEG/HEIC/MP4/PDF)
    so downloads run at full local Wi-Fi speed without buffering the archive in RAM.
    """
    zs = ZipStream(compress_type=zipfile.ZIP_STORED, sized=False)
    used_names: set[str] = set()

    for file_path, display_name in files:
        if not file_path.is_file():
            continue
        arcname = _dedupe_arcname(display_name, used_names)
        zs.add_path(str(file_path), arcname=arcname)

    # Stream in chunks (re-chunking small yields into larger buffers up to CHUNK_SIZE)
    buffer = bytearray()
    for chunk in zs:
        buffer.extend(chunk)
        if len(buffer) >= CHUNK_SIZE:
            yield bytes(buffer)
            buffer.clear()
    if buffer:
        yield bytes(buffer)
