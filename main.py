"""
Entry point for the Personal Discord AI Assistant.

Startup sequence (Render Web Service or local):
  Start Command:  python db.py && python main.py
  (or `python main.py` alone to run in-memory without PostgreSQL)

  1. Start aiohttp HTTP health check server on 0.0.0.0:PORT (required by Render)
  2. Connect PostgreSQL (if DATABASE_URL set), restore state, memories & reminders
  3. Start reminder delivery loop & 24h /tmp inbound/voice temp file cleanup loop
  4. Connect Discord Gateway over WebSocket, register prefix + slash commands
"""
from __future__ import annotations

import asyncio
import json
import logging

import discord
from aiohttp import web
from discord.ext import commands

import agent
import assistant
import bot_identity
import commands as bot_commands
import db
import file_cache
import file_process
import handlers
import state
import tools_voice
from config import (
    COMMAND_PREFIX,
    DATABASE_URL,
    DISCORD_TOKEN,
    FILE_CACHE_MAX_MB,
    GEMINI_KEYS,
    MAX_CONV_ROWS,
    OWNER_ID,
    PORT,
    SYNC_SLASH_COMMANDS,
)

logging.basicConfig(
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Discord Bot setup
# ─────────────────────────────────────────────────────────────────────────────
# NOTE: Enable MESSAGE CONTENT INTENT and SERVER MEMBERS INTENT in:
# Discord Developer Portal -> Application -> Bot -> Privileged Gateway Intents
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.voice_states = True
intents.emojis_and_stickers = True

bot = commands.Bot(
    command_prefix=COMMAND_PREFIX,
    intents=intents,
    help_command=None,
)

bot_commands.register_commands(bot)

_tree_synced = False


@bot.event
async def on_ready() -> None:
    global _tree_synced
    if bot.user:
        bot_identity.set_self(bot.user.id, bot.user.name)
        logger.info("✅ Logged in as %s (ID: %s) | %d server(s)", bot.user, bot.user.id, len(bot.guilds))

    # Warm user directory from cached guild members
    warmed = 0
    for guild in bot.guilds:
        for mem in guild.members:
            state.remember_user(mem.id, mem.name, mem.display_name)
            warmed += 1
    if warmed:
        logger.info("[startup] User directory warmed with %d cached server member(s).", warmed)

    await bot.change_presence(
        activity=discord.Activity(
            type=discord.ActivityType.listening,
            name=f"{COMMAND_PREFIX}help | Personal AI",
        )
    )

    if SYNC_SLASH_COMMANDS and not _tree_synced:
        try:
            synced = await bot.tree.sync()
            _tree_synced = True
            logger.info("[startup] Synced %d slash command(s) ✓", len(synced))
        except Exception as e:
            logger.warning("[startup] Slash command sync failed: %s", e)


@bot.event
async def on_message(message: discord.Message) -> None:
    await handlers.handle_message(bot, message)


@bot.event
async def on_message_edit(before: discord.Message, after: discord.Message) -> None:
    await handlers.handle_message_edit(bot, before, after)


@bot.event
async def on_member_join(member: discord.Member) -> None:
    await handlers.handle_member_event(member)


@bot.event
async def on_member_update(before: discord.Member, after: discord.Member) -> None:
    await handlers.handle_member_event(after)


@bot.event
async def on_member_remove(member: discord.Member) -> None:
    await handlers.handle_member_event(member)


@bot.listen("on_interaction")
async def _on_component_interaction(interaction: discord.Interaction) -> None:
    await handlers.handle_component_interaction(bot, interaction)


# ─────────────────────────────────────────────────────────────────────────────
# Health check server (required by Render Web Service)
# ─────────────────────────────────────────────────────────────────────────────

async def run_health_server() -> web.AppRunner:
    async def health(request: web.Request) -> web.Response:
        db_ready = db.is_ready()
        err      = db.last_error()
        if db_ready:
            db_status = "connected"
        elif err:
            db_status = f"offline — {err}"
        else:
            db_status = "disabled (no DATABASE_URL)"

        status = {
            "status":     "ok",
            "bot_user":   str(bot.user) if bot.user else "connecting...",
            "guilds":     len(bot.guilds) if bot.is_ready() else 0,
            "latency_ms": round(bot.latency * 1000, 1) if bot.is_ready() else None,
            "voice":      tools_voice.active_voice_summary(bot),
            "memories":   len(assistant.list_memories()),
            "reminders":  len(assistant.list_reminders()),
            "db":         db_status,
            "db_env":     "SET" if DATABASE_URL else "NOT SET",
        }
        return web.Response(
            text=json.dumps(status, ensure_ascii=False),
            content_type="application/json",
        )

    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)

    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, host="0.0.0.0", port=PORT).start()
    logger.info("[startup] Health check server up on port %d ✓", PORT)
    return runner


# ─────────────────────────────────────────────────────────────────────────────
# Main async lifecycle
# ─────────────────────────────────────────────────────────────────────────────

async def run_bot() -> None:
    missing = [k for k, v in {
        "DISCORD_TOKEN": DISCORD_TOKEN,
        "OWNER_ID":      OWNER_ID,
        "GEMINI_KEYS":   GEMINI_KEYS,
    }.items() if not v]
    if missing:
        for k in missing:
            logger.error("❌ REQUIRED env var not set: %s", k)
        return

    # 1. Start HTTP health check server first (Render expects open port quickly)
    runner = await run_health_server()

    # 2. Connect PostgreSQL & restore state, long-term memories & pending reminders
    if DATABASE_URL:
        logger.info("[startup] Connecting to database…")
        await db.init(DATABASE_URL, max_conv_rows=MAX_CONV_ROWS)
        if db.is_ready():
            logger.info("[startup] DB connected ✓")
            await state.load_all_async()
            logger.info("[startup] State loaded from DB ✓")
        else:
            logger.error(
                "[startup] DB connection failed: %s\n"
                "          Running in-memory (history will not persist across restarts).",
                db.last_error(),
            )
    else:
        logger.warning("[startup] DATABASE_URL not set — in-memory only.")

    await assistant.init()

    # 3. Configure file cache & start background loops (reminders + temp cleanup)
    file_cache.configure(FILE_CACHE_MAX_MB)
    logger.info("[startup] File cache: %d MB limit", FILE_CACHE_MAX_MB)
    reminder_task = asyncio.create_task(assistant.start_reminder_loop(bot))
    cleanup_task  = asyncio.create_task(file_process.start_cleanup_loop())

    # 4. Connect Discord over WebSocket
    try:
        await bot.start(DISCORD_TOKEN)
    except discord.LoginFailure:
        if DISCORD_TOKEN.count(".") != 2:
            logger.error(
                "❌ DISCORD_TOKEN không hợp lệ (độ dài %d, có %d dấu chấm — "
                "có thể bạn đang dán nhầm OAuth2 Client Secret thay vì Bot Token). "
                "Hãy vào Discord Developer Portal → Application → Bot → Reset Token "
                "(Bot Token dài ~70 ký tự và có 2 dấu chấm, dạng xxx.yyy.zzz).",
                len(DISCORD_TOKEN), DISCORD_TOKEN.count("."),
            )
        else:
            logger.error("❌ DISCORD_TOKEN không hợp lệ hoặc đã bị thu hồi.")
    except KeyboardInterrupt:
        logger.info("Bot stopped by user.")
    finally:
        reminder_task.cancel()
        cleanup_task.cancel()
        await tools_voice.cleanup_all(bot)
        await agent.close_session()
        await db.close()
        await runner.cleanup()
        if not bot.is_closed():
            await bot.close()


def main() -> None:
    asyncio.run(run_bot())


if __name__ == "__main__":
    main()
