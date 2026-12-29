"""
assistant.py — Personal AI Assistant core:
  1. Long-Term Memory (Fernet-encrypted PostgreSQL + RAM fallback, auto-injected into system prompt)
  2. Persistent Reminders (Fernet-encrypted PostgreSQL + RAM fallback, background 10s delivery loop)
  3. Gemini Tool Declarations & Handlers (memory_*, reminder_*)
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, TYPE_CHECKING

import discord

import config
import db
import utils
from config import OWNER_ID

if TYPE_CHECKING:
    from tools_discord import DiscordContext

logger = logging.getLogger(__name__)

_VN_TZ = timezone(timedelta(hours=config.TZ_OFFSET_HOURS))

# ── In-memory stores (dual-backed by PostgreSQL when DATABASE_URL is set) ─────
_memories: list[dict] = []          # [{"id", "category", "content", "created_at"}]
_reminders: dict[int, dict] = {}    # id -> {"id", "channel_id", "via_dm", "message", "due_at"}
_local_mem_seq: int = 0
_local_rem_seq: int = 0


async def init() -> None:
    """Restore persisted memories & pending reminders from PostgreSQL into RAM."""
    global _local_mem_seq, _local_rem_seq
    _memories.clear()
    _reminders.clear()

    if not db.is_ready():
        logger.info("[assistant] DB not ready — running memories & reminders in-memory.")
        return

    mems = await db.memory_load_all()
    _memories.extend(mems)
    if _memories:
        _local_mem_seq = max(m["id"] for m in _memories)

    rems = await db.reminder_load_pending()
    for r in rems:
        due = r["due_at"]
        if isinstance(due, str):
            due = datetime.fromisoformat(due)
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        r["due_at"] = due.astimezone(timezone.utc)
        _reminders[r["id"]] = r
    if _reminders:
        _local_rem_seq = max(_reminders.keys())

    logger.info(
        "[assistant] Loaded %d memories and %d pending reminders.",
        len(_memories), len(_reminders),
    )


# ─────────────────────────────────────────────────────────────
# Long-Term Memory API
# ─────────────────────────────────────────────────────────────

async def add_memory(content: str, category: str = "note") -> dict:
    global _local_mem_seq
    clean_content = (content or "").strip()[:1000]
    clean_cat = (category or "note").strip().lower()[:40] or "note"
    created_at = datetime.now(timezone.utc).isoformat()

    mem_id = await db.memory_add(clean_content, clean_cat) if db.is_ready() else None
    if mem_id is None:
        _local_mem_seq += 1
        mem_id = _local_mem_seq
    else:
        _local_mem_seq = max(_local_mem_seq, mem_id)

    entry = {
        "id":         mem_id,
        "category":   clean_cat,
        "content":    clean_content,
        "created_at": created_at,
    }
    _memories.append(entry)
    return entry


def list_memories() -> list[dict]:
    return list(_memories)


async def delete_memory(mem_id: int) -> bool:
    removed = False
    for i, m in enumerate(_memories):
        if m["id"] == mem_id:
            _memories.pop(i)
            removed = True
            break
    if db.is_ready():
        db_removed = await db.memory_delete(mem_id)
        removed = removed or db_removed
    return removed


async def clear_memories() -> int:
    count = len(_memories)
    _memories.clear()
    if db.is_ready():
        db_cnt = await db.memory_clear_all()
        count = max(count, db_cnt)
    return count


def build_memory_prompt_block(lang: str = "en") -> str:
    """Build concise long-term Owner memory block injected into Gemini's system prompt."""
    if not _memories:
        return ""
    recent = _memories[-40:]
    lines = [f"- [#{m['id']} | {m['category']}] {m['content']}" for m in recent]
    if lang == "vi":
        header = "[GHI NHỚ DÀI HẠN VỀ CHỦ NHÂN — hãy dùng tự nhiên khi phù hợp]"
    else:
        header = "[LONG-TERM OWNER MEMORIES — use naturally when relevant]"
    return f"\n\n{header}\n" + "\n".join(lines)


# ─────────────────────────────────────────────────────────────
# Persistent Reminders API & Background Delivery Loop
# ─────────────────────────────────────────────────────────────

async def add_reminder(
    message:    str,
    due_at:     datetime,
    channel_id: int = 0,
    via_dm:     bool = False,
) -> dict:
    global _local_rem_seq
    if due_at.tzinfo is None:
        due_at = due_at.replace(tzinfo=_VN_TZ)
    due_utc = due_at.astimezone(timezone.utc)
    clean_msg = (message or "").strip()[:1500]

    rem_id = await db.reminder_add(clean_msg, due_utc, channel_id, via_dm) if db.is_ready() else None
    if rem_id is None:
        _local_rem_seq += 1
        rem_id = _local_rem_seq
    else:
        _local_rem_seq = max(_local_rem_seq, rem_id)

    entry = {
        "id":         rem_id,
        "channel_id": int(channel_id or 0),
        "via_dm":     bool(via_dm),
        "message":    clean_msg,
        "due_at":     due_utc,
    }
    _reminders[rem_id] = entry
    return entry


def list_reminders() -> list[dict]:
    return sorted(_reminders.values(), key=lambda r: r["due_at"])


async def cancel_reminder(rem_id: int) -> bool:
    existed = _reminders.pop(rem_id, None) is not None
    if db.is_ready():
        db_del = await db.reminder_delete(rem_id)
        existed = existed or db_del
    return existed


async def _deliver_reminder(bot: discord.Client, rem: dict) -> None:
    unix_ts = int(rem["due_at"].timestamp())
    embed = discord.Embed(
        title="⏰ Reminder / Nhắc hẹn",
        description=rem["message"],
        color=discord.Color.gold(),
        timestamp=datetime.now(timezone.utc),
    )
    embed.add_field(name="Scheduled", value=f"<t:{unix_ts}:F> (<t:{unix_ts}:R>)", inline=False)
    embed.set_footer(text=f"Reminder #{rem['id']}")
    ping = f"<@{OWNER_ID}>" if OWNER_ID else ""

    target_ch = None
    if not rem["via_dm"] and rem["channel_id"]:
        target_ch = bot.get_channel(rem["channel_id"])
        if target_ch is None:
            try:
                target_ch = await bot.fetch_channel(rem["channel_id"])
            except Exception:
                target_ch = None

    if target_ch is not None:
        try:
            await target_ch.send(content=ping, embed=embed)
            return
        except Exception as e:
            logger.warning("[assistant] channel reminder send failed (%s), falling back to DM", e)

    if OWNER_ID:
        try:
            owner = bot.get_user(OWNER_ID) or await bot.fetch_user(OWNER_ID)
            if owner:
                await owner.send(content=ping, embed=embed)
        except Exception as e:
            logger.error("[assistant] DM reminder send failed for #%d: %s", rem["id"], e)


async def start_reminder_loop(bot: discord.Client, poll_seconds: int = 10) -> None:
    """Background loop checking due reminders every 10 seconds."""
    logger.info("[assistant] Reminder loop started (poll=%ds).", poll_seconds)
    while True:
        try:
            now = datetime.now(timezone.utc)
            due_ids = [rid for rid, r in list(_reminders.items()) if r["due_at"] <= now]
            for rid in due_ids:
                rem = _reminders.pop(rid, None)
                if rem is None:
                    continue
                if db.is_ready():
                    await db.reminder_mark_done(rid)
                await _deliver_reminder(bot, rem)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("[assistant] Reminder loop error: %s", e)
        await asyncio.sleep(poll_seconds)


# ─────────────────────────────────────────────────────────────
# Time parsing helper
# ─────────────────────────────────────────────────────────────

def _parse_trigger_time(trigger_at: str) -> Optional[datetime]:
    raw = (trigger_at or "").strip()
    if not raw:
        return None
    normalized = raw.replace("/", "-")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_VN_TZ)
    return dt.astimezone(timezone.utc)


# ─────────────────────────────────────────────────────────────
# Gemini Tool Declarations & Handlers
# ─────────────────────────────────────────────────────────────

ASSISTANT_TOOL_DECLS: list[dict] = [
    {
        "name": "memory_save",
        "description": (
            "Save a durable fact, personal preference, ongoing project, or note about the Owner "
            "into long-term memory (persisted across channels and restarts). Proactively call this "
            "when the Owner asks you to remember something or shares an important personal preference."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "content":  {"type": "STRING", "description": "Concise fact, preference, or note to remember"},
                "category": {"type": "STRING", "description": "Category: preference | project | fact | note | contact (default: note)"},
            },
            "required": ["content"],
        },
    },
    {
        "name": "memory_list",
        "description": "List all saved long-term memories/notes about the Owner with their numeric IDs.",
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        },
    },
    {
        "name": "memory_delete",
        "description": "Delete a saved long-term memory by its numeric ID.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "memory_id": {"type": "NUMBER", "description": "Numeric ID of the memory to delete"},
            },
            "required": ["memory_id"],
        },
    },
    {
        "name": "reminder_create",
        "description": (
            "Schedule a persistent reminder for the Owner. Specify EITHER delay_minutes (e.g. 20) "
            "OR trigger_at ('YYYY-MM-DD HH:MM' in local timezone or ISO-8601). "
            "Sends a rich Discord Embed ping when due (survives restarts)."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "message":       {"type": "STRING",  "description": "What to remind the Owner about"},
                "delay_minutes": {"type": "NUMBER",  "description": "Minutes from now (e.g. 15, 60, 0.5)"},
                "trigger_at":    {"type": "STRING",  "description": "Specific time 'YYYY-MM-DD HH:MM' (local tz) or ISO-8601"},
                "channel_id":    {"type": "STRING",  "description": "Target channel ID (blank = current channel)"},
                "via_dm":        {"type": "BOOLEAN", "description": "Send reminder to Owner DM instead of channel (default false)"},
            },
            "required": ["message"],
        },
    },
    {
        "name": "reminder_list",
        "description": "List all pending reminders scheduled for the Owner.",
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        },
    },
    {
        "name": "reminder_cancel",
        "description": "Cancel a pending reminder by its numeric ID.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "reminder_id": {"type": "NUMBER", "description": "Numeric ID of the reminder to cancel"},
            },
            "required": ["reminder_id"],
        },
    },
]


async def memory_save(ctx: "DiscordContext", content: str, category: str = "note") -> str:
    if not (content or "").strip():
        return "❌ Nội dung ghi nhớ trống." if ctx.lang == "vi" else "❌ Memory content is empty."
    entry = await add_memory(content, category)
    if ctx.lang == "vi":
        return f"✅ Đã lưu ghi nhớ **#{entry['id']}** (`{entry['category']}`): {entry['content']}"
    return f"✅ Saved memory **#{entry['id']}** (`{entry['category']}`): {entry['content']}"


async def memory_list(ctx: "DiscordContext") -> str:
    items = list_memories()
    if not items:
        return "📭 Chưa có ghi nhớ dài hạn nào." if ctx.lang == "vi" else "📭 No saved memories yet."
    lines = [f"• **#{m['id']}** `[{m['category']}]` {m['content']}" for m in items]
    return "\n".join(lines)


async def memory_delete(ctx: "DiscordContext", memory_id) -> str:
    try:
        mid = int(float(memory_id))
    except (TypeError, ValueError):
        return "❌ memory_id phải là số." if ctx.lang == "vi" else "❌ memory_id must be a number."
    ok = await delete_memory(mid)
    if ok:
        return f"🗑️ Đã xóa ghi nhớ **#{mid}**." if ctx.lang == "vi" else f"🗑️ Deleted memory **#{mid}**."
    return f"❌ Không tìm thấy ghi nhớ #{mid}." if ctx.lang == "vi" else f"❌ Memory #{mid} not found."


async def reminder_create(
    ctx:           "DiscordContext",
    message:       str,
    delay_minutes: Optional[float] = None,
    trigger_at:    str = "",
    channel_id:    str = "",
    via_dm:        bool = False,
) -> str:
    if not (message or "").strip():
        return "❌ Thiếu nội dung nhắc hẹn." if ctx.lang == "vi" else "❌ Missing reminder message."

    due_dt: Optional[datetime] = None
    if delay_minutes is not None:
        try:
            mins = float(delay_minutes)
            if mins <= 0:
                return "❌ delay_minutes phải > 0." if ctx.lang == "vi" else "❌ delay_minutes must be > 0."
            due_dt = datetime.now(timezone.utc) + timedelta(minutes=mins)
        except (TypeError, ValueError):
            return "❌ delay_minutes không hợp lệ." if ctx.lang == "vi" else "❌ Invalid delay_minutes."
    elif trigger_at:
        due_dt = _parse_trigger_time(trigger_at)
        if due_dt is None:
            return (
                "❌ Định dạng trigger_at phải là `YYYY-MM-DD HH:MM` (giờ địa phương) hoặc ISO-8601."
                if ctx.lang == "vi" else
                "❌ trigger_at must be `YYYY-MM-DD HH:MM` (local tz) or ISO-8601."
            )
    else:
        return (
            "❌ Cần truyền `delay_minutes` hoặc `trigger_at`."
            if ctx.lang == "vi" else
            "❌ Provide either `delay_minutes` or `trigger_at`."
        )

    target_cid = ctx.channel_id
    if channel_id:
        parsed = utils.parse_channel_id(str(channel_id))
        if parsed:
            target_cid = parsed
    is_dm = bool(via_dm) or (ctx.guild_id is None and not channel_id)

    rem = await add_reminder(message, due_dt, channel_id=0 if is_dm else target_cid, via_dm=is_dm)
    unix_ts = int(rem["due_at"].timestamp())
    where = "DM" if is_dm else f"<#{target_cid}>"
    if ctx.lang == "vi":
        return f"⏰ Đã đặt nhắc hẹn **#{rem['id']}** vào <t:{unix_ts}:F> (<t:{unix_ts}:R>) tại {where}: {rem['message']}"
    return f"⏰ Scheduled reminder **#{rem['id']}** for <t:{unix_ts}:F> (<t:{unix_ts}:R>) in {where}: {rem['message']}"


async def reminder_list(ctx: "DiscordContext") -> str:
    items = list_reminders()
    if not items:
        return "📭 Không có lịch nhắc nào đang chờ." if ctx.lang == "vi" else "📭 No pending reminders."
    lines = []
    for r in items:
        unix_ts = int(r["due_at"].timestamp())
        where = "DM" if r["via_dm"] or not r["channel_id"] else f"<#{r['channel_id']}>"
        lines.append(f"• **#{r['id']}** — <t:{unix_ts}:F> (<t:{unix_ts}:R>) [{where}]: {r['message']}")
    return "\n".join(lines)


async def reminder_cancel(ctx: "DiscordContext", reminder_id) -> str:
    try:
        rid = int(float(reminder_id))
    except (TypeError, ValueError):
        return "❌ reminder_id phải là số." if ctx.lang == "vi" else "❌ reminder_id must be a number."
    ok = await cancel_reminder(rid)
    if ok:
        return f"✅ Đã hủy nhắc hẹn **#{rid}**." if ctx.lang == "vi" else f"✅ Cancelled reminder **#{rid}**."
    return f"❌ Không tìm thấy nhắc hẹn #{rid}." if ctx.lang == "vi" else f"❌ Reminder #{rid} not found."


ASSISTANT_HANDLERS: dict[str, Any] = {
    "memory_save":     memory_save,
    "memory_list":     memory_list,
    "memory_delete":   memory_delete,
    "reminder_create": reminder_create,
    "reminder_list":   reminder_list,
    "reminder_cancel": reminder_cancel,
}
