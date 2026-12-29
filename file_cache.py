"""
file_cache.py — In-RAM file cache for outbound files (NO disk, NO DB).

Eviction: LRU — removes least-recently accessed entries when exceeding limit.
"""
from __future__ import annotations

import io
import logging
import mimetypes
import os
import time
from dataclasses import dataclass, field
from typing import Optional

import aiohttp

from tools_web import _is_safe_url

logger = logging.getLogger(__name__)

_DOWNLOAD_TIMEOUT = aiohttp.ClientTimeout(total=120, connect=15)


@dataclass
class CacheEntry:
    data:     bytes
    mime:     str
    filename: str
    accessed: float = field(default_factory=time.monotonic)

    @property
    def size(self) -> int:
        return len(self.data)


_cache:      dict[str, CacheEntry] = {}
_cache_size: int = 0
_max_bytes:  int = 256 * 1024 * 1024   # 256 MB default


def configure(max_mb: int) -> None:
    global _max_bytes
    _max_bytes = max(1, int(max_mb)) * 1024 * 1024
    logger.info("[file_cache] Limit set to %d MB", max_mb)


def _evict_for(needed: int) -> None:
    global _cache_size
    if _cache_size + needed <= _max_bytes:
        return
    for key in sorted(_cache, key=lambda k: _cache[k].accessed):
        if _cache_size + needed <= _max_bytes:
            break
        entry = _cache.pop(key)
        _cache_size -= entry.size
        logger.debug("[file_cache] Evicted '%s' (%.1f KB)", entry.filename, entry.size / 1024)


def _put(key: str, entry: CacheEntry) -> None:
    global _cache_size
    if entry.size > _max_bytes:
        logger.warning(
            "[file_cache] '%s' (%.1f MB) exceeds cache limit %d MB — skipping cache.",
            entry.filename, entry.size / 1024 / 1024, _max_bytes // 1024 // 1024,
        )
        return
    if key in _cache:
        _cache_size -= _cache[key].size
    _evict_for(entry.size)
    _cache[key] = entry
    _cache_size += entry.size
    logger.info(
        "[file_cache] Cached '%s' (%.1f KB) | total %.1f / %d MB",
        entry.filename, entry.size / 1024,
        _cache_size / 1024 / 1024, _max_bytes // 1024 // 1024,
    )


def get(key: str) -> Optional[CacheEntry]:
    entry = _cache.get(key)
    if entry:
        entry.accessed = time.monotonic()
    return entry


def store_bytes(key: str, data: bytes, mime: str, filename: str) -> CacheEntry:
    entry = CacheEntry(data=data, mime=mime, filename=filename)
    _put(key, entry)
    return entry


async def download(url: str) -> Optional[CacheEntry]:
    """Download a public URL into RAM (with SSRF check and LRU cache)."""
    cached = get(url)
    if cached:
        logger.debug("[file_cache] Cache hit: %s", url)
        return cached

    safe, reason = _is_safe_url(url)
    if not safe:
        logger.warning("[file_cache] Blocked unsafe URL %s: %s", url, reason)
        return None

    try:
        async with aiohttp.ClientSession(timeout=_DOWNLOAD_TIMEOUT) as sess:
            async with sess.get(url, allow_redirects=True) as resp:
                if resp.status != 200:
                    logger.error("[file_cache] HTTP %d for %s", resp.status, url)
                    return None

                cl = resp.headers.get("Content-Length")
                if cl and cl.isdigit() and int(cl) > _max_bytes:
                    logger.warning(
                        "[file_cache] File at %s too large (%s bytes > %d MB)",
                        url, cl, _max_bytes // 1024 // 1024,
                    )
                    return None

                data = await resp.read()
                if len(data) > _max_bytes:
                    logger.warning(
                        "[file_cache] Downloaded file too large (%.1f MB), skipping.",
                        len(data) / 1024 / 1024,
                    )
                    return None

                mime = (resp.content_type or "application/octet-stream").split(";")[0].strip()
    except aiohttp.ClientError as e:
        logger.error("[file_cache] Download failed %s: %s", url, e)
        return None
    except Exception as e:
        logger.error("[file_cache] Unexpected error downloading %s: %s", url, e)
        return None

    filename = os.path.basename(url.split("?")[0].rstrip("/")) or "file"
    if "." not in filename:
        ext = mimetypes.guess_extension(mime) or ""
        filename += ext

    entry = CacheEntry(data=data, mime=mime, filename=filename)
    _put(url, entry)
    return entry


def to_bytesio(entry: CacheEntry) -> io.BytesIO:
    buf = io.BytesIO(entry.data)
    buf.name = entry.filename
    return buf


def stats() -> dict:
    return {
        "files":    len(_cache),
        "size_mb":  round(_cache_size / 1024 / 1024, 2),
        "limit_mb": _max_bytes // 1024 // 1024,
    }


def clear() -> None:
    global _cache_size
    _cache.clear()
    _cache_size = 0
    logger.info("[file_cache] Cache cleared.")
