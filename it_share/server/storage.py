"""Safe Unicode/Arabic filename handling, path-traversal protection, and file classification."""

from __future__ import annotations

import mimetypes
import re
import unicodedata
from pathlib import Path

# Windows-forbidden filename characters and ASCII control chars
_FORBIDDEN_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

_WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".heif", ".tif", ".tiff", ".svg"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".3gp", ".wmv"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus"}
PDF_EXTS = {".pdf"}
ARCHIVE_EXTS = {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"}
DOC_EXTS = {".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv", ".md", ".rtf"}


def sanitize_filename(raw_name: str, fallback: str = "file") -> str:
    """Sanitize an untrusted filename while preserving Arabic and Unicode characters.

    Blocks path traversal (both Unix `/` and Windows `\\`), strips control characters,
    neutralizes Windows reserved device names, and enforces safe length limits.
    """
    if not raw_name:
        return fallback

    # Normalize Unicode to NFC so Arabic/accented characters remain consistent
    name = unicodedata.normalize("NFC", str(raw_name))

    # Strip any directory components across both slash styles
    name = name.replace("\\", "/").split("/")[-1]

    # Replace forbidden characters with underscores
    name = _FORBIDDEN_CHARS_RE.sub("_", name)

    # Strip leading/trailing whitespace and trailing dots/spaces (Windows disallows trailing dots)
    name = name.strip().rstrip(". ")

    # Prevent dot-only names like "." or ".."
    if not name or name in {".", ".."} or set(name) <= {"."}:
        return fallback

    # Split stem and suffix safely
    p = Path(name)
    stem = p.stem
    suffix = p.suffix

    if stem.upper() in _WINDOWS_RESERVED_NAMES:
        stem = f"_{stem}"

    # Truncate overly long stems while keeping extension intact
    max_stem_len = 180
    if len(stem) > max_stem_len:
        stem = stem[:max_stem_len].rstrip(". ")
    if len(suffix) > 20:
        suffix = suffix[:20]

    cleaned = f"{stem}{suffix}".strip()
    return cleaned or fallback


def resolve_unique_path(dest_dir: Path, raw_filename: str) -> Path:
    """Resolve a unique, traversal-proof file path inside dest_dir.

    Duplicates are renamed automatically as `name (1).ext`, `name (2).ext`, etc.
    """
    dest_root = dest_dir.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)

    safe_name = sanitize_filename(raw_filename)
    candidate = (dest_root / safe_name).resolve()

    # Defense-in-depth: ensure target stays strictly inside dest_root
    if dest_root not in candidate.parents:
        raise ValueError(f"Unsafe destination path rejected: {raw_filename!r}")

    if not candidate.exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    counter = 1
    while True:
        numbered = (dest_root / f"{stem} ({counter}){suffix}").resolve()
        if dest_root not in numbered.parents:
            raise ValueError(f"Unsafe destination path rejected: {raw_filename!r}")
        if not numbered.exists():
            return numbered
        counter += 1


def classify_file_kind(filename: str) -> str:
    """Return a semantic category for UI icons and thumbnail eligibility."""
    ext = Path(filename).suffix.lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in PDF_EXTS:
        return "pdf"
    if ext in ARCHIVE_EXTS:
        return "archive"
    if ext in DOC_EXTS:
        return "document"
    return "other"


def guess_mime_type(filename: str) -> str:
    mime, _ = mimetypes.guess_type(filename)
    return mime or "application/octet-stream"


def format_size(num_bytes: int) -> str:
    """Format byte size into a clean human-readable label."""
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TB"
