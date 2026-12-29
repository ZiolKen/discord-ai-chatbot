"""
db.py — Async PostgreSQL persistence layer (asyncpg).

Supports Aiven, Render, Supabase, Neon, and any standard Postgres provider.

Two ways to run:
  1. Imported by main.py       → init(), close(), CRUD functions
  2. Standalone: python db.py  → connect, create schema, print status, exit 0/1
     Use in Render Start Command:
       python db.py && python main.py
"""

from __future__ import annotations

import asyncio
import json
import logging
import ssl
import sys
from typing import Any, Optional
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

import asyncpg

logger = logging.getLogger(__name__)

_pool:          asyncpg.Pool | None = None
_last_error:    str | None          = None   # surfaced by health/status
_MAX_CONV_ROWS: int  = 10_000
_PRUNE_BATCH:   int  = 300
_PRUNE_EMERG: float  = 0.20

# Hostnames that REQUIRE SSL even when ?sslmode= is absent from the URL
_SSL_REQUIRED_PATTERNS = (
    "aivencloud.com",
    "aiven.io",
    "neon.tech",
    "supabase.co",
    ".cockroachlabs.cloud",
)


# ─────────────────────────────────────────────────────────────────────────────
# URL + SSL parsing
# ─────────────────────────────────────────────────────────────────────────────

def _parse_dsn(raw_url: str) -> tuple[str, dict]:
    """Split a DATABASE_URL into (clean_dsn, asyncpg_kwargs) with proper SSL."""
    raw_url = raw_url.replace("postgres://", "postgresql://", 1)

    parsed = urlparse(raw_url)
    params = {k: v[0] for k, v in parse_qs(parsed.query).items()}

    sslmode = params.pop("sslmode", "disable").lower()
    for key in ("sslcert", "sslkey", "sslrootcert", "sslpassword"):
        params.pop(key, None)

    host = (parsed.hostname or "").lower()
    if sslmode == "disable" and any(p in host for p in _SSL_REQUIRED_PATTERNS):
        logger.warning(
            "[db] Host '%s' requires SSL — auto-upgrading sslmode to 'require'", host
        )
        sslmode = "require"

    new_query = urlencode(params)
    clean_dsn = urlunparse(parsed._replace(query=new_query))

    kwargs: dict = {}

    if sslmode == "disable":
        pass
    elif sslmode in ("allow", "prefer", "require"):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode    = ssl.CERT_NONE
        kwargs["ssl"] = ctx
        logger.info("[db] SSL mode=%s → CERT_NONE context (host=%s)", sslmode, host)
    elif sslmode in ("verify-ca", "verify-full"):
        ctx = ssl.create_default_context()
        if sslmode == "verify-ca":
            ctx.check_hostname = False
        kwargs["ssl"] = ctx
        logger.info("[db] SSL mode=%s → strict context (host=%s)", sslmode, host)

    return clean_dsn, kwargs


# ─────────────────────────────────────────────────────────────────────────────
# Initialisation
# ─────────────────────────────────────────────────────────────────────────────

async def init(database_url: str, max_conv_rows: int = 10_000) -> None:
    """Create connection pool and ensure schema exists (3 retries, 5s backoff)."""
    global _pool, _last_error, _MAX_CONV_ROWS

    _MAX_CONV_ROWS = max_conv_rows

    if not database_url:
        _last_error = "DATABASE_URL env var is not set"
        logger.warning(
            "[db] DATABASE_URL is not set — running in-memory only.\n"
            "     Set DATABASE_URL to your Postgres connection string for persistence."
        )
        return

    try:
        _p = urlparse(database_url)
        safe_url = f"{_p.scheme}://***@{_p.hostname}:{_p.port}{_p.path}"
    except Exception:
        safe_url = "(unparseable URL)"

    logger.info("[db] Connecting to: %s", safe_url)

    try:
        clean_dsn, ssl_kwargs = _parse_dsn(database_url)
    except Exception as exc:
        _last_error = f"URL parse error: {exc}"
        logger.error("[db] Cannot parse DATABASE_URL: %s", exc)
        return

    max_attempts = 3
    for attempt in range(1, max_attempts + 1):
        try:
            pool = await asyncio.wait_for(
                asyncpg.create_pool(
                    clean_dsn,
                    min_size        = 1,
                    max_size        = 5,
                    command_timeout = 10,
                    **ssl_kwargs,
                ),
                timeout = 20,
            )
            _pool       = pool
            _last_error = None
            await _create_schema()
            logger.info(
                "[db] PostgreSQL connected ✓  (attempt %d/%d, max_conv_rows=%d)",
                attempt, max_attempts, _MAX_CONV_ROWS,
            )
            return

        except asyncio.TimeoutError:
            _last_error = f"Connection timed out after 20 s (attempt {attempt}/{max_attempts})"
            logger.warning("[db] %s", _last_error)

        except ssl.SSLError as exc:
            _last_error = f"SSL handshake failed: {exc}"
            logger.error(
                "[db] SSL error (attempt %d/%d): %s\n"
                "     Make sure DATABASE_URL contains ?sslmode=require for Aiven.",
                attempt, max_attempts, exc,
            )

        except Exception as exc:
            _last_error = str(exc)
            logger.error("[db] Connection failed (attempt %d/%d): %s", attempt, max_attempts, exc)

        if attempt < max_attempts:
            logger.info("[db] Retrying in 5 s…")
            await asyncio.sleep(5)

    logger.error(
        "[db] All %d connection attempts failed — running in-memory only.\n"
        "     Last error: %s",
        max_attempts, _last_error,
    )
    _pool = None


async def close() -> None:
    global _pool
    if _pool:
        await _pool.close()
        _pool = None
        logger.info("[db] Pool closed.")


def is_ready() -> bool:
    return _pool is not None


def last_error() -> Optional[str]:
    return _last_error


# ─────────────────────────────────────────────────────────────────────────────
# Schema bootstrap
# ─────────────────────────────────────────────────────────────────────────────

async def _create_schema() -> None:
    async with _pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS bot_config (
                key        TEXT PRIMARY KEY,
                value      JSONB       NOT NULL,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id         BIGSERIAL   PRIMARY KEY,
                conv_id    TEXT        NOT NULL,
                role       TEXT        NOT NULL,
                content    TEXT        NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_conv_conv_id
            ON conversations (conv_id)
        """)
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_conv_id_asc
            ON conversations (id ASC)
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS chat_history (
                id         BIGSERIAL   PRIMARY KEY,
                chat_id    BIGINT      NOT NULL,
                msg_id     BIGINT      NOT NULL,
                user_id    BIGINT      NOT NULL,
                name       TEXT        NOT NULL,
                username   TEXT        NOT NULL DEFAULT '',
                text       TEXT        NOT NULL DEFAULT '',
                type       TEXT        NOT NULL DEFAULT 'text',
                is_bot     BOOLEAN     NOT NULL DEFAULT FALSE,
                reply_to   BIGINT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                CONSTRAINT uq_chat_history_chat_msg UNIQUE (chat_id, msg_id)
            )
        """)
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_chat_history_lookup
            ON chat_history (chat_id, msg_id DESC)
        """)
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_chat_history_search
            ON chat_history (chat_id, created_at DESC)
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS assistant_memories (
                id         BIGSERIAL   PRIMARY KEY,
                category   TEXT        NOT NULL DEFAULT 'note',
                content    TEXT        NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS assistant_reminders (
                id         BIGSERIAL   PRIMARY KEY,
                channel_id BIGINT      NOT NULL DEFAULT 0,
                via_dm     BOOLEAN     NOT NULL DEFAULT FALSE,
                message    TEXT        NOT NULL,
                due_at     TIMESTAMPTZ NOT NULL,
                done       BOOLEAN     NOT NULL DEFAULT FALSE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_reminders_pending
            ON assistant_reminders (done, due_at ASC)
        """)

        # ── Initialize Fernet Encryption key if crypto is available ──
        try:
            import crypto
            enc_row = await conn.fetchrow("SELECT value FROM bot_config WHERE key = '_enc_key'")
            enc_key_db = json.loads(enc_row["value"]) if enc_row else None
            saved_key = crypto.init_crypto(enc_key_db)
            if saved_key and saved_key != enc_key_db:
                await conn.execute("""
                    INSERT INTO bot_config (key, value, updated_at)
                    VALUES ('_enc_key', $1::jsonb, NOW())
                    ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
                """, json.dumps(saved_key))
        except Exception as e:
            logger.warning("[db] Fernet key setup failed: %s", e)


# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────

def _is_storage_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(kw in msg for kw in (
        "no space left", "disk full", "out of disk", "storage quota",
        "could not extend", "file too large", "no space", "disk quota exceeded",
    ))


async def _prune_oldest(conn: asyncpg.Connection, n: int) -> int:
    result = await conn.execute("""
        DELETE FROM conversations
        WHERE id IN (
            SELECT id FROM conversations ORDER BY id ASC LIMIT $1
        )
    """, n)
    try:
        return int(result.split()[-1])
    except (IndexError, ValueError):
        return 0


async def _maybe_prune(conn: asyncpg.Connection) -> None:
    total: int = await conn.fetchval("SELECT COUNT(*) FROM conversations")
    if total >= _MAX_CONV_ROWS:
        deleted = await _prune_oldest(conn, _PRUNE_BATCH)
        logger.info("[db] Pruned %d rows (table had %d / %d).",
                    deleted, total, _MAX_CONV_ROWS)


async def _emergency_prune(conn: asyncpg.Connection) -> None:
    total: int = await conn.fetchval("SELECT COUNT(*) FROM conversations")
    n = max(_PRUNE_BATCH, int(total * _PRUNE_EMERG))
    deleted = await _prune_oldest(conn, n)
    logger.warning("[db] Emergency pruned %d rows (table had %d).", deleted, total)


# ─────────────────────────────────────────────────────────────────────────────
# bot_config CRUD
# ─────────────────────────────────────────────────────────────────────────────

async def config_get_all() -> dict[str, Any]:
    if not _pool:
        return {}
    try:
        async with _pool.acquire() as conn:
            rows = await conn.fetch("SELECT key, value FROM bot_config")
        return {r["key"]: json.loads(r["value"]) for r in rows}
    except Exception as exc:
        logger.error("[db] config_get_all: %s", exc)
        return {}


async def config_set(key: str, value: Any) -> None:
    if not _pool:
        return
    try:
        async with _pool.acquire() as conn:
            await conn.execute("""
                INSERT INTO bot_config (key, value, updated_at)
                VALUES ($1, $2::jsonb, NOW())
                ON CONFLICT (key) DO UPDATE
                    SET value = EXCLUDED.value, updated_at = NOW()
            """, key, json.dumps(value, ensure_ascii=False))
    except Exception as exc:
        logger.error("[db] config_set(%s): %s", key, exc)


async def config_delete(key: str) -> None:
    if not _pool:
        return
    try:
        async with _pool.acquire() as conn:
            await conn.execute("DELETE FROM bot_config WHERE key = $1", key)
    except Exception as exc:
        logger.error("[db] config_delete(%s): %s", key, exc)


# ─────────────────────────────────────────────────────────────────────────────
# conversations CRUD
# ─────────────────────────────────────────────────────────────────────────────

def _enc(s: str) -> str:
    try:
        import crypto
        return crypto.encrypt(s)
    except Exception:
        return s


def _dec(s: str) -> str:
    try:
        import crypto
        return crypto.decrypt(s)
    except Exception:
        return s


async def conv_load_all(max_per_conv: int) -> dict[str, list[dict]]:
    """Load up to max_per_conv recent messages per conversation via window query."""
    if not _pool:
        return {}
    try:
        async with _pool.acquire() as conn:
            query = """
                WITH ranked_messages AS (
                    SELECT
                        conv_id,
                        role,
                        content,
                        id,
                        ROW_NUMBER() OVER (
                            PARTITION BY conv_id
                            ORDER BY id DESC
                        ) AS rk
                    FROM conversations
                )
                SELECT conv_id, role, content
                FROM ranked_messages
                WHERE rk <= $1
                ORDER BY conv_id, id ASC;
            """
            rows = await conn.fetch(query, max_per_conv)
            result: dict[str, list[dict]] = {}
            for r in rows:
                cid = r["conv_id"]
                if cid not in result:
                    result[cid] = []
                result[cid].append({
                    "role": r["role"],
                    "parts": [{"text": _dec(r["content"])}],
                })
        logger.info("[db] conv_load_all: loaded %d conversations via single window-query.", len(result))
        return result
    except Exception as exc:
        logger.error("[db] conv_load_all: %s", exc)
        return {}


async def conv_load_one(conv_id: str, max_per_conv: int) -> list[dict]:
    """Reload a single conversation (used after LRU eviction from RAM)."""
    if not _pool:
        return []
    try:
        async with _pool.acquire() as conn:
            rows = await conn.fetch("""
                SELECT role, content FROM (
                    SELECT id, role, content FROM conversations
                    WHERE conv_id = $1 ORDER BY id DESC LIMIT $2
                ) sub ORDER BY id ASC
            """, conv_id, max_per_conv)
        return [{"role": r["role"], "parts": [{"text": _dec(r["content"])}]} for r in rows]
    except Exception as exc:
        logger.error("[db] conv_load_one(%s): %s", conv_id, exc)
        return []


async def conv_push(conv_id: str, role: str, content: str) -> None:
    if not _pool:
        return
    content = _enc(content)
    try:
        async with _pool.acquire() as conn:
            await _maybe_prune(conn)
            await conn.execute(
                "INSERT INTO conversations (conv_id, role, content) VALUES ($1, $2, $3)",
                conv_id, role, content,
            )
    except asyncpg.PostgresError as exc:
        if _is_storage_error(exc):
            logger.warning("[db] Storage pressure — emergency prune + retry.")
            try:
                async with _pool.acquire() as conn:
                    await _emergency_prune(conn)
                    await conn.execute(
                        "INSERT INTO conversations (conv_id, role, content) VALUES ($1, $2, $3)",
                        conv_id, role, content,
                    )
            except Exception as exc2:
                logger.error("[db] conv_push retry failed: %s", exc2)
        else:
            logger.error("[db] conv_push(%s): %s", conv_id, exc)
    except Exception as exc:
        logger.error("[db] conv_push(%s): %s", conv_id, exc)


async def conv_delete(conv_id: str) -> None:
    if not _pool:
        return
    try:
        async with _pool.acquire() as conn:
            await conn.execute("DELETE FROM conversations WHERE conv_id = $1", conv_id)
    except Exception as exc:
        logger.error("[db] conv_delete(%s): %s", conv_id, exc)


async def conv_delete_all() -> None:
    if not _pool:
        return
    try:
        async with _pool.acquire() as conn:
            await conn.execute("TRUNCATE conversations")
        logger.info("[db] conversations table truncated.")
    except Exception as exc:
        logger.error("[db] conv_delete_all: %s", exc)


# ─────────────────────────────────────────────────────────────────────────────
# chat_history CRUD  (Channel Context & Search)
# ─────────────────────────────────────────────────────────────────────────────

_push_counter: dict[int, int] = {}


def _like_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def chat_history_push(chat_id: int, msg_id: int, user_id: int,
                            name: str, username: str, text: str,
                            mtype: str = "text", is_bot: bool = False,
                            reply_to: Optional[int] = None, limit: int = 5000,
                            created_at: Optional[str] = None) -> None:
    if not _pool:
        return
    from datetime import datetime, timezone
    try:
        ts = datetime.fromisoformat(created_at) if created_at else None
    except ValueError:
        ts = None
    if ts is not None and ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    try:
        async with _pool.acquire() as conn:
            await conn.execute("""
                INSERT INTO chat_history (chat_id, msg_id, user_id, name, username, text, type, is_bot, reply_to, created_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, COALESCE($10, NOW()))
                ON CONFLICT (chat_id, msg_id) DO UPDATE
                    SET text = EXCLUDED.text,
                        type = EXCLUDED.type,
                        name = EXCLUDED.name,
                        username = EXCLUDED.username;
            """, chat_id, msg_id, user_id, name, username, text, mtype, is_bot, reply_to, ts)

            _push_counter[chat_id] = _push_counter.get(chat_id, 0) + 1
            cnt = None
            if _push_counter[chat_id] % 50 == 1:
                cnt = await conn.fetchval("SELECT COUNT(*) FROM chat_history WHERE chat_id = $1", chat_id)
            if cnt and cnt > limit:
                await conn.execute("""
                    DELETE FROM chat_history
                    WHERE id IN (
                        SELECT id FROM chat_history
                        WHERE chat_id = $1
                        ORDER BY id ASC
                        LIMIT $2
                    )
                """, chat_id, cnt - limit)
    except Exception as exc:
        logger.error("[db] chat_history_push(%d, %d): %s", chat_id, msg_id, exc)


async def chat_history_load(chat_id: int, limit: int = 300) -> list[dict]:
    if not _pool:
        return []
    try:
        async with _pool.acquire() as conn:
            rows = await conn.fetch("""
                SELECT chat_id, msg_id, user_id, name, username, text, type, is_bot, reply_to, created_at
                FROM (
                    SELECT * FROM chat_history
                    WHERE chat_id = $1
                    ORDER BY id DESC
                    LIMIT $2
                ) sub
                ORDER BY id ASC
            """, chat_id, limit)
            return [
                {
                    "chat_id":  r["chat_id"],
                    "msg_id":   r["msg_id"],
                    "user_id":  r["user_id"],
                    "name":     r["name"],
                    "username": r["username"],
                    "text":     r["text"],
                    "type":     r["type"],
                    "is_bot":   r["is_bot"],
                    "reply_to": r["reply_to"],
                    "ts":       r["created_at"].isoformat() if r["created_at"] else "",
                }
                for r in rows
            ]
    except Exception as exc:
        logger.error("[db] chat_history_load(%d): %s", chat_id, exc)
        return []


async def chat_history_search(chat_id: int, query: Optional[str] = None,
                              sender: Optional[str] = None,
                              hours_back: Optional[float] = None,
                              limit: int = 20,
                              since=None, until=None) -> list[dict]:
    if not _pool:
        return []
    from datetime import datetime, timedelta, timezone
    try:
        async with _pool.acquire() as conn:
            conditions = ["chat_id = $1"]
            params: list = [chat_id]
            idx = 2
            if query:
                conditions.append(f"text ILIKE ${idx} ESCAPE '\\'")
                params.append(f"%{_like_escape(query.strip())}%")
                idx += 1
            if sender:
                clean_sender = sender.strip().lstrip("@")
                conditions.append(f"(name ILIKE ${idx} ESCAPE '\\' OR username ILIKE ${idx} ESCAPE '\\')")
                params.append(f"%{_like_escape(clean_sender)}%")
                idx += 1
            if since is None and hours_back and hours_back > 0:
                since = datetime.now(timezone.utc) - timedelta(hours=float(hours_back))
            if since is not None:
                conditions.append(f"created_at >= ${idx}")
                params.append(since)
                idx += 1
            if until is not None:
                conditions.append(f"created_at < ${idx}")
                params.append(until)
                idx += 1

            where_clause = " AND ".join(conditions)
            sql = f"""
                SELECT chat_id, msg_id, user_id, name, username, text, type, is_bot, reply_to, created_at
                FROM chat_history
                WHERE {where_clause}
                ORDER BY id DESC
                LIMIT ${idx}
            """
            params.append(max(1, min(limit, 100)))
            rows = await conn.fetch(sql, *params)
            return [
                {
                    "chat_id":  r["chat_id"], "msg_id": r["msg_id"], "user_id": r["user_id"],
                    "name":     r["name"],    "username": r["username"], "text": r["text"],
                    "type":     r["type"],    "is_bot": r["is_bot"], "reply_to": r["reply_to"],
                    "ts":       r["created_at"].isoformat() if r["created_at"] else "",
                }
                for r in reversed(rows)
            ]
    except Exception as exc:
        logger.error("[db] chat_history_search(%d): %s", chat_id, exc)
        return []


async def chat_history_ids_for_user(chat_id: int, user_id: int, limit: int = 1000) -> list[int]:
    if not _pool:
        return []
    try:
        async with _pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT msg_id FROM chat_history WHERE chat_id=$1 AND user_id=$2 "
                "ORDER BY msg_id DESC LIMIT $3", chat_id, user_id, limit)
            return [r["msg_id"] for r in rows]
    except Exception as exc:
        logger.error("[db] chat_history_ids_for_user: %s", exc)
        return []


async def chat_history_recent_ids(chat_id: int, before_id: int, limit: int = 100) -> list[int]:
    if not _pool:
        return []
    try:
        async with _pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT msg_id FROM chat_history WHERE chat_id=$1 AND msg_id < $2 "
                "ORDER BY msg_id DESC LIMIT $3", chat_id, before_id, limit)
            return [r["msg_id"] for r in rows]
    except Exception as exc:
        logger.error("[db] chat_history_recent_ids: %s", exc)
        return []


async def chat_history_delete_ids(chat_id: int, msg_ids: list[int]) -> int:
    if not _pool or not msg_ids:
        return 0
    try:
        async with _pool.acquire() as conn:
            res = await conn.execute(
                "DELETE FROM chat_history WHERE chat_id=$1 AND msg_id = ANY($2::bigint[])",
                chat_id, list(msg_ids))
            return int(res.split()[-1])
    except Exception as exc:
        logger.error("[db] chat_history_delete_ids: %s", exc)
        return 0


async def chat_history_clear(chat_id: int) -> int:
    if not _pool:
        return 0
    try:
        async with _pool.acquire() as conn:
            res = await conn.execute("DELETE FROM chat_history WHERE chat_id = $1", chat_id)
            try:
                return int(res.split()[-1])
            except Exception:
                return 0
    except Exception as exc:
        logger.error("[db] chat_history_clear(%d): %s", chat_id, exc)
        return 0


# ─────────────────────────────────────────────────────────────────────────────
# Personal Assistant CRUD (Memories & Reminders — Fernet encrypted)
# ─────────────────────────────────────────────────────────────────────────────

async def memory_add(content: str, category: str = "note") -> Optional[int]:
    if not _pool:
        return None
    try:
        async with _pool.acquire() as conn:
            row = await conn.fetchrow(
                "INSERT INTO assistant_memories (category, content) VALUES ($1, $2) RETURNING id",
                (category or "note")[:40], _enc(content),
            )
            return int(row["id"]) if row else None
    except Exception as exc:
        logger.error("[db] memory_add: %s", exc)
        return None


async def memory_load_all() -> list[dict]:
    if not _pool:
        return []
    try:
        async with _pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, category, content, created_at FROM assistant_memories ORDER BY id ASC"
            )
        return [
            {
                "id":         int(r["id"]),
                "category":   r["category"],
                "content":    _dec(r["content"]),
                "created_at": r["created_at"].isoformat() if r["created_at"] else "",
            }
            for r in rows
        ]
    except Exception as exc:
        logger.error("[db] memory_load_all: %s", exc)
        return []


async def memory_delete(mem_id: int) -> bool:
    if not _pool:
        return False
    try:
        async with _pool.acquire() as conn:
            res = await conn.execute("DELETE FROM assistant_memories WHERE id = $1", int(mem_id))
            return int(res.split()[-1]) > 0
    except Exception as exc:
        logger.error("[db] memory_delete(%d): %s", mem_id, exc)
        return False


async def memory_clear_all() -> int:
    if not _pool:
        return 0
    try:
        async with _pool.acquire() as conn:
            res = await conn.execute("DELETE FROM assistant_memories")
            return int(res.split()[-1])
    except Exception as exc:
        logger.error("[db] memory_clear_all: %s", exc)
        return 0


async def reminder_add(message: str, due_at, channel_id: int = 0,
                       via_dm: bool = False) -> Optional[int]:
    if not _pool:
        return None
    try:
        async with _pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO assistant_reminders (channel_id, via_dm, message, due_at)
                VALUES ($1, $2, $3, $4)
                RETURNING id
                """,
                int(channel_id or 0), bool(via_dm), _enc(message), due_at,
            )
            return int(row["id"]) if row else None
    except Exception as exc:
        logger.error("[db] reminder_add: %s", exc)
        return None


async def reminder_load_pending() -> list[dict]:
    if not _pool:
        return []
    try:
        async with _pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, channel_id, via_dm, message, due_at
                FROM assistant_reminders
                WHERE done = FALSE
                ORDER BY due_at ASC
                """
            )
        return [
            {
                "id":         int(r["id"]),
                "channel_id": int(r["channel_id"]),
                "via_dm":     bool(r["via_dm"]),
                "message":    _dec(r["message"]),
                "due_at":     r["due_at"],
            }
            for r in rows
        ]
    except Exception as exc:
        logger.error("[db] reminder_load_pending: %s", exc)
        return []


async def reminder_mark_done(rem_id: int) -> None:
    if not _pool:
        return
    try:
        async with _pool.acquire() as conn:
            await conn.execute(
                "UPDATE assistant_reminders SET done = TRUE WHERE id = $1",
                int(rem_id),
            )
    except Exception as exc:
        logger.error("[db] reminder_mark_done(%d): %s", rem_id, exc)


async def reminder_delete(rem_id: int) -> bool:
    if not _pool:
        return False
    try:
        async with _pool.acquire() as conn:
            res = await conn.execute(
                "DELETE FROM assistant_reminders WHERE id = $1",
                int(rem_id),
            )
            return int(res.split()[-1]) > 0
    except Exception as exc:
        logger.error("[db] reminder_delete(%d): %s", rem_id, exc)
        return False


# ─────────────────────────────────────────────────────────────────────────────
# Stats  (used by !status and health endpoint)
# ─────────────────────────────────────────────────────────────────────────────

async def stats() -> dict:
    if not _pool:
        result = {"ready": False}
        if _last_error:
            result["error"] = _last_error
        return result
    try:
        async with _pool.acquire() as conn:
            conv_rows         = await conn.fetchval("SELECT COUNT(*) FROM conversations")
            config_rows       = await conn.fetchval("SELECT COUNT(*) FROM bot_config")
            chat_rows         = await conn.fetchval("SELECT COUNT(*) FROM chat_history")
            memory_rows       = await conn.fetchval("SELECT COUNT(*) FROM assistant_memories")
            pending_reminders = await conn.fetchval("SELECT COUNT(*) FROM assistant_reminders WHERE done = FALSE")
        return {
            "ready":             True,
            "conv_rows":         conv_rows,
            "config_rows":       config_rows,
            "chat_history_rows": chat_rows,
            "memory_rows":       memory_rows,
            "pending_reminders": pending_reminders,
            "max_conv_rows":     _MAX_CONV_ROWS,
        }
    except Exception as exc:
        logger.error("[db] stats: %s", exc)
        return {"ready": False, "error": str(exc)}


# ─────────────────────────────────────────────────────────────────────────────
# Standalone script — python db.py
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import os
    from config import load_env

    load_env()

    logging.basicConfig(
        format  = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        level   = logging.INFO,
        stream  = sys.stdout,
    )

    _db_url   = os.getenv("DATABASE_URL", "").strip()
    _raw_max  = os.getenv("MAX_CONV_ROWS", "").strip()
    _max_rows = int(_raw_max) if _raw_max else 10000

    async def _run_migration() -> None:
        print("=" * 55, flush=True)
        print("  db.py — Database setup & connection check", flush=True)
        print("=" * 55, flush=True)

        if not _db_url:
            print("\n❌  DATABASE_URL không được thiết lập.", flush=True)
            print("   Thêm biến môi trường DATABASE_URL vào Render.", flush=True)
            sys.exit(1)

        try:
            _p = urlparse(_db_url)
            safe = f"{_p.scheme}://***@{_p.hostname}:{_p.port}{_p.path}"
        except Exception:
            safe = "(unparseable URL)"

        print(f"\n🔌  Kết nối: {safe}", flush=True)
        print(f"    MAX_CONV_ROWS = {_max_rows}", flush=True)

        await init(_db_url, max_conv_rows=_max_rows)

        if not is_ready():
            err = last_error() or "không rõ nguyên nhân"
            print(f"\n❌  Kết nối thất bại: {err}", flush=True)
            print("\n   Kiểm tra lại DATABASE_URL và đảm bảo DB đang chạy.", flush=True)
            sys.exit(1)

        s = await stats()
        print("\n✅  Kết nối thành công!", flush=True)
        print(f"    conversations : {s.get('conv_rows', 0):,} rows", flush=True)
        print(f"    bot_config    : {s.get('config_rows', 0):,} rows", flush=True)
        print("    Schema        : OK (tables & indexes ready)", flush=True)
        print("\n   → Tiếp tục khởi động main.py...\n", flush=True)

        await close()
        sys.exit(0)

    asyncio.run(_run_migration())
