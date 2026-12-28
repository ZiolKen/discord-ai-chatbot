"""Text processing utilities for Discord."""
from __future__ import annotations

import re
from typing import Optional

MAX_LEN = 1950  # Discord hard limit is 2000; keep margin for code fence closure


# ─────────────────────────────────────────────────────────────
# Message splitting (Markdown-safe, preserves fenced code blocks)
# ─────────────────────────────────────────────────────────────
_FENCE_RE = re.compile(r"^```(\w*)", re.MULTILINE)


def _open_fence_lang(chunk: str) -> Optional[str]:
    """Return the language tag of an unclosed ``` code fence in `chunk`, or None."""
    open_lang: Optional[str] = None
    for line in chunk.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```"):
            if open_lang is None:
                open_lang = stripped[3:].strip().split()[0] if stripped[3:].strip() else ""
            else:
                open_lang = None
    return open_lang


def split_message(text: str, max_len: int = MAX_LEN) -> list[str]:
    """
    Split text into Discord-safe chunks (<= 2000 chars), preferring natural
    break points: paragraph → newline → sentence → word.
    Automatically closes and reopens fenced code blocks across split boundaries.
    """
    if not text:
        return []
    if len(text) <= max_len:
        return [text]

    # Reserve room for closing "\n```" + reopening "```lang\n"
    safe_len = max(200, max_len - 20)
    chunks: list[str] = []
    remaining = text
    carry_lang: Optional[str] = None

    while remaining:
        prefix = f"```{carry_lang}\n" if carry_lang is not None else ""
        limit = safe_len - len(prefix)

        if len(remaining) <= limit:
            chunks.append(prefix + remaining)
            break

        cut = -1
        pos = remaining.rfind("\n\n", 0, limit)
        if pos > limit // 3:
            cut = pos
        if cut == -1:
            pos = remaining.rfind("\n", 0, limit)
            if pos > limit // 3:
                cut = pos
        if cut == -1:
            for sep in (". ", "! ", "? ", "。", "！", "？"):
                pos = remaining.rfind(sep, 0, limit)
                if pos > limit // 3:
                    cut = pos + len(sep)
                    break
        if cut == -1:
            pos = remaining.rfind(" ", 0, limit)
            if pos > limit // 3:
                cut = pos
        if cut == -1:
            cut = limit

        piece = prefix + remaining[:cut].rstrip()
        remaining = remaining[cut:].lstrip("\n")

        open_lang = _open_fence_lang(piece)
        if open_lang is not None:
            piece += "\n```"
            carry_lang = open_lang
        else:
            carry_lang = None

        chunks.append(piece)

    return chunks


# ─────────────────────────────────────────────────────────────
# Misc helpers
# ─────────────────────────────────────────────────────────────
def merge(parts: list[str]) -> str:
    """Merge rapidly-sent message fragments into one prompt."""
    return "\n".join(p.strip() for p in parts if p.strip())


def strip_bot_mention(text: str, bot_id: int) -> str:
    """Remove only the bot's own <@bot_id> / <@!bot_id> mention(s) from text."""
    if not text or not bot_id:
        return (text or "").strip()
    return re.sub(rf"<@!?{bot_id}>", "", text).strip()


def extract_urls(text: str) -> list[str]:
    return re.findall(r"https?://[^\s<>\"'{}|\\^`\[\]]+", text)


def parse_uid(s: str) -> Optional[int]:
    """Parse '<@123>', '<@!123>', '@123', or numeric user ID."""
    raw = s.strip()
    m = re.fullmatch(r"<@!?(\d+)>", raw)
    if m:
        return int(m.group(1))
    raw = raw.lstrip("@")
    return int(raw) if raw.isdigit() else None


def parse_channel_id(s: str) -> Optional[int]:
    """Parse '<#123>' or numeric channel ID."""
    raw = s.strip()
    m = re.fullmatch(r"<#(\d+)>", raw)
    if m:
        return int(m.group(1))
    return int(raw) if raw.isdigit() else None


def fmt_ids(ids: list[int]) -> str:
    return ", ".join(f"`{i}`" for i in ids) if ids else "*(empty)*"
