"""
state.py — In-memory state with async PostgreSQL persistence.

Uses Discord's native unique channel.id (every TextChannel, Voice text chat,
Forum post, and Thread has its own Snowflake ID — no Telegram-style Topic Mode).
"""
from __future__ import annotations

import asyncio
import difflib
import logging
from collections import defaultdict, OrderedDict
from typing import Optional

import config
import db
from config import MAX_HISTORY, OWNER_ID

_log = logging.getLogger(__name__)

# ── Bounded in-memory conversation limit ──────────────────────────────────────
MAX_CACHED_CONVERSATIONS = 1000


# ── Fire-and-forget helper ────────────────────────────────────────────────────
def _fire(coro) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        coro.close()
        return
    task = loop.create_task(coro)

    def _on_done(t: asyncio.Task) -> None:
        if not t.cancelled():
            exc = t.exception()
            if exc:
                _log.warning("[state] background DB write failed: %s", exc)

    task.add_done_callback(_on_done)


# ── Auth ──────────────────────────────────────────────────────────────────────
def is_owner(uid: int) -> bool:
    return uid == OWNER_ID


# ── In-memory stores ──────────────────────────────────────────────────────────
_conversations: OrderedDict[str, list[dict]] = OrderedDict()
_conv_cfg:      dict[str, dict]              = {}

pending_texts: dict[str, list[str]]    = defaultdict(list)
pending_media: dict[str, list[dict]]   = defaultdict(list)  # inlineData parts (image/pdf/audio/video)
pending_tasks: dict[str, asyncio.Task] = {}


# ── User directory (username → user_id resolution) ───────────────────────────
_user_directory: dict[int, dict] = {}   # user_id -> {"username": str|None, "name": str}
_username_to_id: dict[str, int]  = {}   # lowercase username (no @) -> user_id


def remember_user(user_id: Optional[int], username: Optional[str] = None,
                  name: str = "") -> None:
    """Passively record a user's id/username/display_name for later resolution."""
    if not user_id:
        return
    uname = (username or "").lstrip("@").lower() or None
    prev  = _user_directory.get(user_id)
    if prev and prev.get("username") == uname and (not name or prev.get("name") == name):
        return
    if prev and prev.get("username") and prev.get("username") != uname:
        _username_to_id.pop(prev["username"], None)
    entry = {"username": uname, "name": name or (prev or {}).get("name", "")}
    _user_directory[user_id] = entry
    if uname:
        _username_to_id[uname] = user_id
    _fire(db.config_set(f"user:{user_id}", entry))


def lookup_user_id(handle: str) -> Optional[int]:
    """Resolve '@username' or 'username' (case-insensitive) → user_id."""
    h = handle.strip().lstrip("@").lower()
    if not h:
        return None
    return _username_to_id.get(h)


def get_known_user(user_id: int) -> Optional[dict]:
    return _user_directory.get(user_id)


def search_similar_usernames(handle: str, limit: int = 5) -> list[str]:
    """Fuzzy-suggest known usernames close to `handle` (typo tolerance)."""
    h = handle.strip().lstrip("@").lower()
    if not h or not _username_to_id:
        return []
    known = list(_username_to_id.keys())
    prefix = [u for u in known if u.startswith(h)]
    rest = [u for u in known if u not in prefix]
    fuzzy = difflib.get_close_matches(h, rest, n=limit, cutoff=0.6)
    return (prefix + fuzzy)[:limit]


def search_users(query: str, limit: int = 8) -> list[dict]:
    """Search the locally-learned user directory by partial username or display name."""
    q = query.strip().lstrip("@").lower()
    if not q or not _user_directory:
        return []

    exact: list[dict] = []
    uname_prefix: list[dict] = []
    name_prefix: list[dict] = []
    contains: list[dict] = []

    for uid, info in _user_directory.items():
        uname    = info.get("username") or ""
        name     = info.get("name") or ""
        uname_lc = uname.lower()
        name_lc  = name.lower()
        if not uname_lc and not name_lc:
            continue
        entry = {"user_id": uid, "username": uname, "name": name}
        if uname_lc == q:
            exact.append(entry)
        elif uname_lc.startswith(q):
            uname_prefix.append(entry)
        elif name_lc.startswith(q):
            name_prefix.append(entry)
        elif q in uname_lc or q in name_lc:
            contains.append(entry)

    return (exact + uname_prefix + name_prefix + contains)[:max(1, limit)]


def known_user_count() -> int:
    return len(_user_directory)


# ── Startup loader ────────────────────────────────────────────────────────────
async def load_all_async() -> None:
    if not db.is_ready():
        _log.info("[state] DB not ready — empty in-memory state.")
        return

    all_cfg = await db.config_get_all()

    for key, value in all_cfg.items():
        if key.startswith("conv_cfg:"):
            cid = key[len("conv_cfg:"):]
            if isinstance(value, dict):
                _conv_cfg[cid] = value
        elif key.startswith("user:"):
            try:
                uid = int(key.split(":", 1)[1])
            except (ValueError, IndexError):
                continue
            if isinstance(value, dict):
                _user_directory[uid] = value
                uname = value.get("username")
                if uname:
                    _username_to_id[uname] = uid

    # Restore persisted AI channel context settings
    if "ai_ctx_msgs" in all_cfg:
        try:
            config.AI_CTX_MSGS = max(0, min(int(all_cfg["ai_ctx_msgs"]), 100))
        except (TypeError, ValueError):
            pass
    if "ai_ctx_chars" in all_cfg:
        try:
            config.AI_CTX_CHARS = max(500, min(int(all_cfg["ai_ctx_chars"]), 20000))
        except (TypeError, ValueError):
            pass
    if "ai_log_groups" in all_cfg:
        config.GROUP_CONTEXT_ENABLED = bool(all_cfg["ai_log_groups"])

    convs = await db.conv_load_all(MAX_HISTORY)
    _conversations.update(convs)

    _log.info(
        "[state] Loaded: %d conv_cfg, %d conversations, %d known users.",
        len(_conv_cfg),
        len(_conversations),
        len(_user_directory),
    )


# ── Conversation key builder ──────────────────────────────────────────────────
def conv_id(chat_id: int, user_id: int, is_private: bool) -> str:
    """
    Build conversation key directly from Discord's native channel.id.
      • DM                   → u:{user_id}
      • Channel / Thread     → g:{channel_id}  (or g:{channel_id}:u:{user_id})
    """
    if is_private:
        return f"u:{user_id}"
    if config.GROUP_CONTEXT_ENABLED:
        return f"g:{chat_id}"
    return f"g:{chat_id}:u:{user_id}"


# ── Conversation history ──────────────────────────────────────────────────────
async def ensure_history(cid: str) -> None:
    """Reload a conversation from DB if it was evicted from the RAM LRU."""
    if cid in _conversations:
        return
    rows = await db.conv_load_one(cid, MAX_HISTORY)
    if rows and cid not in _conversations:
        _conversations[cid] = rows
        _conversations.move_to_end(cid)


def get_history(cid: str) -> list[dict]:
    if cid in _conversations:
        _conversations.move_to_end(cid)
    return list(_conversations.get(cid, []))


def _append(cid: str, role: str, text: str) -> None:
    conv = _conversations.setdefault(cid, [])
    conv.append({"role": role, "parts": [{"text": text}]})
    if len(conv) > MAX_HISTORY:
        _conversations[cid] = conv[-MAX_HISTORY:]
    _conversations.move_to_end(cid)

    while len(_conversations) > MAX_CACHED_CONVERSATIONS:
        _conversations.popitem(last=False)

    _fire(db.conv_push(cid, role, text))


def push(cid: str, role: str, text: str) -> None:
    _append(cid, role, text)


def push_context(cid: str, username: str, text: str) -> None:
    _append(cid, "user", f"[{username}]: {text}")


def clear(cid: str) -> None:
    _conversations.pop(cid, None)
    _fire(db.conv_delete(cid))


def clear_all() -> None:
    _conversations.clear()
    _fire(db.conv_delete_all())


# ── Per-conversation config ───────────────────────────────────────────────────
def get_cfg(cid: str) -> dict:
    return dict(_conv_cfg.get(cid, {}))


def get_lang(cid: str) -> str:
    from config import DEFAULT_LANG as _DL
    return _conv_cfg.get(cid, {}).get("lang", _DL)


def set_cfg(cid: str, **kwargs) -> None:
    _conv_cfg.setdefault(cid, {}).update(kwargs)
    _fire(db.config_set(f"conv_cfg:{cid}", _conv_cfg[cid]))
