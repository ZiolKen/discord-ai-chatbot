"""
purge.py — Bulk message deletion for Discord (!purge, !purgeuser, and AI tools).

Discord rules:
  • Bulk delete (delete_messages) supports 2–100 messages younger than 14 days.
  • Messages >= 14 days old (or single messages) are deleted individually.
  • Requires Manage Messages permission in the target channel.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Iterable

import discord

import db
import group_context

logger = logging.getLogger(__name__)

PURGE_CAP = 200    # default safe cap per invocation (overridable with `force`)
HARD_CAP  = 1000   # absolute hard cap even with `force`


async def delete_ids(channel, ids: Iterable[int]) -> tuple[int, int]:
    """Delete a collection of message IDs, using bulk delete for messages < 14 days old."""
    unique_ids = sorted({int(i) for i in ids if i}, reverse=True)
    if not unique_ids:
        return 0, 0

    cutoff = datetime.now(timezone.utc) - timedelta(days=13, hours=23)
    bulkable: list[int] = []
    older: list[int] = []

    for mid in unique_ids:
        try:
            if discord.utils.snowflake_time(mid) > cutoff:
                bulkable.append(mid)
            else:
                older.append(mid)
        except Exception:
            older.append(mid)

    deleted = failed = 0

    # Bulk delete (< 14 days) in chunks of 100
    can_bulk = hasattr(channel, "delete_messages")
    for k in range(0, len(bulkable), 100):
        batch = bulkable[k:k + 100]
        if can_bulk and len(batch) >= 2:
            try:
                await channel.delete_messages([discord.Object(id=m) for m in batch])
                deleted += len(batch)
                await asyncio.sleep(0.3)
                continue
            except Exception as e:
                logger.info("[purge] bulk delete failed (%s) — falling back to single delete", e)

        for mid in batch:
            try:
                await channel.get_partial_message(mid).delete()
                deleted += 1
            except discord.NotFound:
                pass
            except Exception:
                failed += 1
            await asyncio.sleep(0.25)

    # Individual delete (>= 14 days)
    for mid in older:
        try:
            await channel.get_partial_message(mid).delete()
            deleted += 1
        except discord.NotFound:
            pass
        except Exception:
            failed += 1
        await asyncio.sleep(0.35)

    return deleted, failed


async def _forget(chat_id: int, ids: Iterable[int]) -> None:
    """Remove deleted messages from RAM buffer and PostgreSQL chat_history."""
    idset = {int(i) for i in ids}
    if not idset:
        return
    dq = group_context.GROUP_HISTORY.get(chat_id)
    if dq:
        keep = [e for e in dq if e["msg_id"] not in idset]
        dq.clear()
        dq.extend(keep)
    await db.chat_history_delete_ids(chat_id, list(idset))


async def purge_range(channel, from_id: int, to_id: int,
                      force: bool = False) -> dict:
    """Delete all messages in [from_id, to_id] inclusive."""
    if from_id > to_id:
        from_id, to_id = to_id, from_id

    cap = HARD_CAP if force else PURGE_CAP
    ids: list[int] = []
    try:
        async for m in channel.history(
            after=discord.Object(id=max(0, from_id - 1)),
            before=discord.Object(id=to_id + 1),
            limit=HARD_CAP + 1,
            oldest_first=True,
        ):
            ids.append(m.id)
    except Exception as e:
        return {"ok": False, "error": f"Không thể đọc lịch sử kênh: {e}"}

    total = len(ids)
    if total == 0:
        return {"ok": True, "deleted": 0, "failed": 0, "range": f"#{from_id} → #{to_id}"}
    if total > HARD_CAP:
        return {"ok": False, "error": f"Phạm vi vượt trần tuyệt đối {HARD_CAP} tin."}
    if total > cap:
        return {
            "ok": False,
            "needs_force": True,
            "total": total,
            "error": f"Phạm vi {total} tin vượt giới hạn an toàn {PURGE_CAP}/lần.",
        }

    deleted, failed = await delete_ids(channel, ids)
    await _forget(channel.id, ids)
    return {
        "ok": True,
        "deleted": deleted,
        "failed": failed,
        "range": f"#{from_id} → #{to_id}",
    }


async def delete_last_n(channel, n: int, before_id: int | None = None) -> dict:
    """Delete the last `n` messages (strictly before `before_id` if given)."""
    n = max(1, min(int(n), HARD_CAP))
    ids: list[int] = []
    try:
        hist_kwargs: dict = {"limit": n}
        if before_id:
            hist_kwargs["before"] = discord.Object(id=before_id)
        async for m in channel.history(**hist_kwargs):
            ids.append(m.id)
    except Exception as e:
        # Fallback to recorded IDs if history fetch fails
        logger.warning("[purge] history fetch failed (%s), using cached IDs", e)
        pool = [
            e["msg_id"] for e in group_context.GROUP_HISTORY.get(channel.id, [])
            if (not before_id or e["msg_id"] < before_id)
        ]
        if len(pool) >= n:
            ids = sorted(pool)[-n:]
        elif before_id:
            ids = await db.chat_history_recent_ids(channel.id, before_id, n)
        else:
            ids = sorted(pool)

    deleted, failed = await delete_ids(channel, ids)
    await _forget(channel.id, ids)
    return {"ok": True, "requested": n, "deleted": deleted, "failed": failed}


async def user_message_ids(channel, user_id: int, limit: int = 500) -> list[int]:
    """Collect message IDs from a user via live channel history + RAM + DB."""
    found: set[int] = set()
    for e in group_context.GROUP_HISTORY.get(channel.id, []):
        if e.get("user_id") == user_id:
            found.add(e["msg_id"])

    dbids = await db.chat_history_ids_for_user(channel.id, user_id, limit)
    found.update(dbids)

    try:
        async for m in channel.history(limit=min(limit, 500)):
            if m.author.id == user_id:
                found.add(m.id)
    except Exception as e:
        logger.debug("[purge] live channel history scan failed: %s", e)

    return sorted(found, reverse=True)[:limit]


async def purge_user(channel, user_id: int, limit: int = 500) -> dict:
    """Delete recent/recorded messages by `user_id` in `channel`."""
    ids = await user_message_ids(channel, user_id, limit)
    if not ids:
        return {
            "ok": True,
            "deleted": 0,
            "failed": 0,
            "note": "Không tìm thấy tin nhắn nào của người này trong kênh.",
        }
    deleted, failed = await delete_ids(channel, ids)
    await _forget(channel.id, ids)
    return {"ok": True, "deleted": deleted, "failed": failed, "found": len(ids)}
