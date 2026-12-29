"""
file_process.py — Download & process user-uploaded Discord attachments & stickers (INBOUND).

Flow per attachment:
  1. attachment.save(path) → saved flat in system temp dir with prefix
     "dcbot_incoming_" (kept for 24h for debugging, auto-swept hourly).
  2. If MIME is natively supported by Gemini (image/audio/video/PDF) → base64
     inlineData part sent directly to Gemini. GIF images are converted to
     frame-0 PNG via Pillow so Gemini can inspect them visually.
  3. .docx / .xlsx / .pptx → extracted text via python-docx / openpyxl / python-pptx.
  4. Plain text / source code → read as UTF-8 text (truncated to MAX_TEXT_CHARS).
  5. PNG/APNG/GIF Discord stickers → downloaded & converted to inlineData PNG.
  6. Unsupported or oversized → fallback to metadata only.
"""
from __future__ import annotations

import asyncio
import base64
import io
import logging
import mimetypes
import os
import tempfile
import time
import uuid
from dataclasses import dataclass
from typing import Optional

import aiohttp
import discord

from config import MAX_MEDIA_MB
from i18n import DEFAULT_LANG, t

logger = logging.getLogger(__name__)

TMP_DIR = tempfile.gettempdir()
FILENAME_PREFIX = "dcbot_incoming_"
VOICE_TEMP_PREFIX = "dcbot_voice_"
_CLEANUP_PREFIXES = (FILENAME_PREFIX, VOICE_TEMP_PREFIX)
MAX_MEDIA_BYTES = MAX_MEDIA_MB * 1024 * 1024

FILE_RETENTION_SECONDS = 24 * 60 * 60          # 24h
CLEANUP_SWEEP_INTERVAL_SECONDS = 60 * 60       # 1h

# MIMEs Gemini reads natively via inlineData
GEMINI_INLINE_MIMES = {
    "image/jpeg", "image/png", "image/webp", "image/heic", "image/heif",
    "audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "audio/aac",
    "audio/ogg", "audio/flac", "audio/mp4", "audio/m4a",
    "video/mp4", "video/mpeg", "video/mov", "video/quicktime", "video/avi",
    "video/x-flv", "video/mpg", "video/webm", "video/wmv", "video/3gpp",
    "application/pdf",
}

TEXT_EXTS = {
    ".txt", ".md", ".csv", ".json", ".log", ".py", ".js", ".ts", ".tsx",
    ".jsx", ".html", ".htm", ".css", ".xml", ".yaml", ".yml", ".sql", ".sh",
    ".ini", ".cfg", ".toml", ".java", ".c", ".cpp", ".h", ".go", ".rs", ".php",
}

MAX_TEXT_CHARS = 12000


@dataclass
class FileResult:
    media_part: Optional[dict] = None  # inlineData part for Gemini
    extra_text: Optional[str] = None   # extracted text (docx/xlsx/pptx/text)


def _guess_mime(filename: str, dc_mime: Optional[str]) -> str:
    if dc_mime:
        cleaned = dc_mime.split(";")[0].strip().lower()
        if cleaned:
            return cleaned
    guessed, _ = mimetypes.guess_type(filename)
    return (guessed or "application/octet-stream").lower()


def _gif_to_png_bytes(data: bytes) -> Optional[bytes]:
    """Convert GIF/APNG bytes (frame 0) into static PNG bytes for Gemini Vision."""
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as img:
            img.seek(0)
            frame = img.convert("RGBA")
            out = io.BytesIO()
            frame.save(out, format="PNG", optimize=True)
            return out.getvalue()
    except Exception as e:
        logger.debug("[file_process] _gif_to_png_bytes failed: %s", e)
        return None


async def _download_attachment(attachment: discord.Attachment) -> Optional[str]:
    real_size = attachment.size or 0
    if real_size > MAX_MEDIA_BYTES:
        logger.info(
            "[file_process] '%s' too large (%.1f MB > %d MB) — skipping content download.",
            attachment.filename, real_size / 1024 / 1024, MAX_MEDIA_MB,
        )
        return None

    ext = os.path.splitext(attachment.filename or "")[1] or ""
    path = os.path.join(TMP_DIR, f"{FILENAME_PREFIX}{uuid.uuid4().hex}{ext}")
    try:
        await attachment.save(path)
    except Exception as e:
        logger.warning("[file_process] attachment.save failed (%s): %s", attachment.filename, e)
        return None
    return path


def _sweep_expired_once(now: Optional[float] = None) -> int:
    """Sweep TMP_DIR once and delete only bot-owned temp files older than 24h."""
    now = now if now is not None else time.time()
    removed = 0
    try:
        entries = os.scandir(TMP_DIR)
    except OSError as e:
        logger.warning("[file_process] Cannot read TMP_DIR: %s", e)
        return 0

    with entries:
        for entry in entries:
            try:
                if not entry.name.startswith(_CLEANUP_PREFIXES):
                    continue
                if not entry.is_file():
                    continue
                age = now - entry.stat().st_mtime
                if age < FILE_RETENTION_SECONDS:
                    continue
                os.remove(entry.path)
                removed += 1
            except OSError as e:
                logger.warning("[file_process] Error cleaning '%s': %s", entry.path, e)

    if removed:
        logger.info("[file_process] Cleanup sweep: deleted %d expired files (>24h).", removed)
    return removed


async def start_cleanup_loop(interval_seconds: int = CLEANUP_SWEEP_INTERVAL_SECONDS) -> None:
    """Background task: periodically delete expired inbound & voice temp files."""
    logger.info(
        "[file_process] Cleanup loop started — interval=%ds, retention=%ds (~%.0fh).",
        interval_seconds, FILE_RETENTION_SECONDS, FILE_RETENTION_SECONDS / 3600,
    )
    while True:
        try:
            _sweep_expired_once()
        except Exception as e:
            logger.error("[file_process] Cleanup sweep unexpected error: %s", e)
        await asyncio.sleep(interval_seconds)


def _truncate(text: str, lang: str = DEFAULT_LANG) -> str:
    if len(text) > MAX_TEXT_CHARS:
        return text[:MAX_TEXT_CHARS] + t("file.truncated", lang)
    return text


def _extract_docx(path: str, lang: str = DEFAULT_LANG) -> Optional[str]:
    try:
        import docx
    except ImportError:
        logger.info("[file_process] python-docx not installed — skipping .docx extraction")
        return None
    try:
        doc = docx.Document(path)
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        text = "\n".join(parts).strip()
    except Exception as e:
        logger.warning("[file_process] Error reading .docx: %s", e)
        return None
    return _truncate(text, lang) if text else None


def _extract_xlsx(path: str, lang: str = DEFAULT_LANG) -> Optional[str]:
    try:
        import openpyxl
    except ImportError:
        logger.info("[file_process] openpyxl not installed — skipping .xlsx extraction")
        return None
    try:
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        blocks: list[str] = []
        for ws in wb.worksheets:
            rows_text: list[str] = []
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if i >= 200:
                    rows_text.append(t("file.xlsx_rows_truncated", lang))
                    break
                cells = ["" if c is None else str(c) for c in row]
                if any(cells):
                    rows_text.append(" | ".join(cells))
            if rows_text:
                blocks.append(f"[Sheet: {ws.title}]\n" + "\n".join(rows_text))
        wb.close()
        text = "\n\n".join(blocks).strip()
    except Exception as e:
        logger.warning("[file_process] Error reading .xlsx: %s", e)
        return None
    return _truncate(text, lang) if text else None


def _extract_pptx(path: str, lang: str = DEFAULT_LANG) -> Optional[str]:
    try:
        from pptx import Presentation
    except ImportError:
        logger.info("[file_process] python-pptx not installed — skipping .pptx extraction")
        return None
    try:
        prs = Presentation(path)
        blocks: list[str] = []
        for i, slide in enumerate(prs.slides, start=1):
            lines: list[str] = []
            for shape in slide.shapes:
                if shape.has_text_frame and shape.text_frame.text.strip():
                    lines.append(shape.text_frame.text.strip())
                elif shape.has_table:
                    for row in shape.table.rows:
                        lines.append(" | ".join(c.text.strip() for c in row.cells))
            if lines:
                blocks.append(f"[Slide {i}]\n" + "\n".join(lines))
        text = "\n\n".join(blocks).strip()
    except Exception as e:
        logger.warning("[file_process] Error reading .pptx: %s", e)
        return None
    return _truncate(text, lang) if text else None


def _read_text(path: str, lang: str = DEFAULT_LANG) -> Optional[str]:
    try:
        with open(path, "rb") as f:
            raw = f.read()
        text = raw.decode("utf-8", errors="replace").strip()
    except Exception as e:
        logger.warning("[file_process] Error reading text file: %s", e)
        return None
    return _truncate(text, lang) if text else None


async def process_incoming_attachment(
    attachment: discord.Attachment,
    lang:       str = DEFAULT_LANG,
) -> FileResult:
    """Download a Discord attachment and return Gemini-usable content (if supported)."""
    path = await _download_attachment(attachment)
    if not path:
        return FileResult()

    filename = attachment.filename or "file"
    mime = _guess_mime(filename, attachment.content_type)
    ext  = os.path.splitext(filename)[1].lower()

    if mime in GEMINI_INLINE_MIMES:
        with open(path, "rb") as f:
            data = f.read()
        b64 = base64.b64encode(data).decode("ascii")
        return FileResult(media_part={"inlineData": {"mimeType": mime, "data": b64}})

    if mime == "image/gif" or ext == ".gif":
        with open(path, "rb") as f:
            raw = f.read()
        png_bytes = _gif_to_png_bytes(raw)
        if png_bytes:
            b64 = base64.b64encode(png_bytes).decode("ascii")
            return FileResult(media_part={"inlineData": {"mimeType": "image/png", "data": b64}})
        return FileResult()

    if ext == ".docx":
        text = _extract_docx(path, lang)
        return FileResult(extra_text=text) if text else FileResult()

    if ext == ".xlsx":
        text = _extract_xlsx(path, lang)
        return FileResult(extra_text=text) if text else FileResult()

    if ext == ".pptx":
        text = _extract_pptx(path, lang)
        return FileResult(extra_text=text) if text else FileResult()

    if ext in TEXT_EXTS or mime.startswith("text/"):
        text = _read_text(path, lang)
        return FileResult(extra_text=text) if text else FileResult()

    return FileResult()


async def process_incoming_sticker(sticker: discord.StickerItem) -> FileResult:
    """Fetch a Discord PNG/APNG/GIF sticker image so Gemini can inspect it visually."""
    fmt_name = str(getattr(sticker, "format", "")).lower()
    if "lottie" in fmt_name:
        return FileResult()
    url = getattr(sticker, "url", "") or ""
    if not url:
        return FileResult()

    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as sess:
            async with sess.get(url) as resp:
                if resp.status != 200:
                    return FileResult()
                cl = resp.headers.get("Content-Length")
                if cl and cl.isdigit() and int(cl) > 5 * 1024 * 1024:
                    return FileResult()
                data = await resp.read()
                if len(data) > 5 * 1024 * 1024:
                    return FileResult()
                ct = (resp.content_type or "").split(";")[0].strip().lower()
    except Exception as e:
        logger.debug("[file_process] sticker fetch failed (%s): %s", getattr(sticker, "name", "?"), e)
        return FileResult()

    if ct == "image/gif" or "gif" in fmt_name or url.lower().endswith(".gif"):
        png_bytes = _gif_to_png_bytes(data)
        if not png_bytes:
            return FileResult()
        data = png_bytes
        mime = "image/png"
    elif ct in ("image/png", "image/webp", "image/jpeg"):
        mime = ct
    else:
        png_bytes = _gif_to_png_bytes(data)
        if not png_bytes:
            return FileResult()
        data = png_bytes
        mime = "image/png"

    b64 = base64.b64encode(data).decode("ascii")
    return FileResult(media_part={"inlineData": {"mimeType": mime, "data": b64}})
