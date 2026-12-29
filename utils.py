"""Text, Discord link, embed, and color utilities."""
from __future__ import annotations

import re
from typing import Optional

MAX_LEN = 1950  # Discord hard limit is 2000; keep margin for code fence closure

DISCORD_MSG_LINK_RE = re.compile(
    r"https?://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/channels/(@me|\d+)/(\d+)/(\d+)",
    re.IGNORECASE,
)

_NAMED_COLORS: dict[str, int] = {
    "blurple": 0x5865F2,
    "blue":    0x3498DB,
    "green":   0x2ECC71,
    "red":     0xE74C3C,
    "gold":    0xF1C40F,
    "yellow":  0xF1C40F,
    "orange":  0xE67E22,
    "purple":  0x9B59B6,
    "teal":    0x1ABC9C,
    "pink":    0xE91E63,
    "dark":    0x2B2D31,
}


# ─────────────────────────────────────────────────────────────
# Message splitting (Markdown-safe, preserves fenced code blocks)
# ─────────────────────────────────────────────────────────────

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
# Discord Message Links, Embeds & Colors
# ─────────────────────────────────────────────────────────────

def parse_message_link(s: str) -> Optional[tuple[Optional[int], int, int]]:
    """Parse a Discord message URL → (guild_id_or_None, channel_id, message_id)."""
    if not s:
        return None
    m = DISCORD_MSG_LINK_RE.search(s.strip())
    if not m:
        return None
    g_raw, c_raw, m_raw = m.group(1), m.group(2), m.group(3)
    guild_id = int(g_raw) if g_raw.isdigit() else None
    return guild_id, int(c_raw), int(m_raw)


def extract_message_links(text: str) -> list[tuple[Optional[int], int, int]]:
    """Extract all unique Discord message links from `text`, preserving order."""
    if not text:
        return []
    seen: set[tuple[int, int]] = set()
    out: list[tuple[Optional[int], int, int]] = []
    for m in DISCORD_MSG_LINK_RE.finditer(text):
        g_raw, c_raw, m_raw = m.group(1), m.group(2), m.group(3)
        cid, mid = int(c_raw), int(m_raw)
        if (cid, mid) in seen:
            continue
        seen.add((cid, mid))
        guild_id = int(g_raw) if g_raw.isdigit() else None
        out.append((guild_id, cid, mid))
    return out


def parse_message_ref(s: str, default_channel_id: int) -> Optional[tuple[int, int]]:
    """Accept either a Discord message link or a raw message ID → (channel_id, message_id)."""
    if not s:
        return None
    parsed = parse_message_link(s)
    if parsed:
        return parsed[1], parsed[2]
    raw = s.strip()
    if raw.isdigit():
        return default_channel_id, int(raw)
    return None


def format_embed_text(emb) -> str:
    """Format a discord.Embed (author, title, url, description, fields, footer, image) into readable text."""
    if emb is None:
        return ""
    lines: list[str] = []
    author = getattr(emb, "author", None)
    if author and getattr(author, "name", None):
        lines.append(f"Author: {author.name}")
    title = getattr(emb, "title", None)
    url = getattr(emb, "url", None)
    if title and url:
        lines.append(f"{title} ({url})")
    elif title:
        lines.append(str(title))
    elif url:
        lines.append(str(url))
    desc = getattr(emb, "description", None)
    if desc:
        lines.append(str(desc))
    for f in (getattr(emb, "fields", None) or []):
        fname = getattr(f, "name", "") or ""
        fval = getattr(f, "value", "") or ""
        if fname or fval:
            lines.append(f"• {fname}: {fval}".strip())
    img = getattr(emb, "image", None)
    if img and getattr(img, "url", None):
        lines.append(f"[Embed image: {img.url}]")
    footer = getattr(emb, "footer", None)
    if footer and getattr(footer, "text", None):
        lines.append(f"— {footer.text}")
    return "\n".join(lines).strip()


def parse_color(color_str: Optional[str], default: int = 0x5865F2) -> int:
    """Parse hex ('#5865F2', '0x5865F2', '5865F2'), int, or named color → 24-bit int."""
    if color_str is None:
        return default
    if isinstance(color_str, int):
        return max(0, min(0xFFFFFF, color_str))
    raw = str(color_str).strip().lower()
    if not raw:
        return default
    if raw in _NAMED_COLORS:
        return _NAMED_COLORS[raw]
    cleaned = raw.lstrip("#")
    if cleaned.startswith("0x"):
        cleaned = cleaned[2:]
    try:
        if len(cleaned) == 6 and all(c in "0123456789abcdef" for c in cleaned):
            return int(cleaned, 16)
        val = int(raw, 0)
        return max(0, min(0xFFFFFF, val))
    except ValueError:
        return default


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
