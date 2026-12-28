"""
tools_discord.py — Full Discord action tools for the Gemini AI Agent.
Everything a human Discord admin can do, mirroring all capabilities of the
Telegram agent plus Discord-native tools (kick, channels, roles).
"""
from __future__ import annotations

import io
import json
import logging
import random
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import discord

import file_cache as _fc
import group_context
import purge as _purge
import state
from config import OWNER_ID
from i18n import DEFAULT_LANG, t

logger = logging.getLogger(__name__)

_DISCORD_MAX_TIMEOUT_MINUTES = 28 * 24 * 60   # 40,320 min (28 days)
_MENTION_RE = re.compile(r"<@!?(\d+)>")
_CHAN_MENTION_RE = re.compile(r"<#(\d+)>")


# ─────────────────────────────────────────────────────────────
# Context object (passed into every tool execution)
# ─────────────────────────────────────────────────────────────
@dataclass
class DiscordContext:
    bot:          discord.Client
    channel_id:   int
    user_id:      int
    message_id:   int
    guild_id:     Optional[int] = None
    thread_id:    Optional[int] = None
    channel_name: str           = ""
    guild_name:   str           = ""
    user_name:    str           = ""
    lang:         str           = DEFAULT_LANG


# ─────────────────────────────────────────────────────────────
# Resolution helpers (channels, guilds, users, members)
# ─────────────────────────────────────────────────────────────

async def _resolve_channel(ctx: DiscordContext, channel_id_arg: Any = None):
    """Resolve channel ID, <#id>, #channel-name, or default to current channel."""
    target_id: Optional[int] = None
    if channel_id_arg:
        raw = str(channel_id_arg).strip()
        m = _CHAN_MENTION_RE.fullmatch(raw)
        if m:
            target_id = int(m.group(1))
        elif raw.isdigit():
            target_id = int(raw)
        else:
            # Look up by channel name inside current guild
            name_q = raw.lstrip("#").lower()
            guild = ctx.bot.get_guild(ctx.guild_id) if ctx.guild_id else None
            if guild:
                for ch in list(guild.text_channels) + list(guild.threads):
                    if ch.name.lower() == name_q:
                        return ch
                for ch in list(guild.text_channels) + list(guild.threads):
                    if name_q in ch.name.lower():
                        return ch
            return None
    else:
        target_id = ctx.channel_id

    if not target_id:
        return None
    ch = ctx.bot.get_channel(target_id)
    if ch is not None:
        return ch
    try:
        return await ctx.bot.fetch_channel(target_id)
    except Exception as e:
        logger.debug("[dc] fetch_channel(%s) failed: %s", target_id, e)
        return None


async def _resolve_guild(ctx: DiscordContext, channel_id_arg: Any = None) -> Optional[discord.Guild]:
    if channel_id_arg:
        ch = await _resolve_channel(ctx, channel_id_arg)
        if ch is not None and getattr(ch, "guild", None):
            return ch.guild
        raw = str(channel_id_arg).strip()
        if raw.isdigit():
            g = ctx.bot.get_guild(int(raw))
            if g:
                return g
    if ctx.guild_id:
        g = ctx.bot.get_guild(ctx.guild_id)
        if g:
            return g
    ch = await _resolve_channel(ctx, None)
    return getattr(ch, "guild", None) if ch else None


async def _resolve_user(ctx: DiscordContext, user_id_or_username: Any) -> Optional[int]:
    """
    Resolve a tool-provided user argument to a numeric Discord user ID:
      1. Numeric ID or <@123> / <@!123> mention
      2. Current guild members cache (exact username / global_name / display_name)
      3. Locally learned user directory (state.lookup_user_id)
      4. Guild member query fallback (guild.query_members)
    """
    if user_id_or_username is None:
        return None
    raw = str(user_id_or_username).strip()
    if not raw:
        return None

    m = _MENTION_RE.search(raw)
    if m:
        return int(m.group(1))
    if raw.isdigit():
        return int(raw)

    handle = raw.lstrip("@").strip()
    if not handle:
        return None
    handle_lc = handle.lower()

    guild = await _resolve_guild(ctx)
    if guild is not None:
        # Exact username first, then display_name / global_name
        for mem in guild.members:
            if mem.name.lower() == handle_lc:
                state.remember_user(mem.id, mem.name, mem.display_name)
                return mem.id
        for mem in guild.members:
            gn = (mem.global_name or "").lower()
            if mem.display_name.lower() == handle_lc or (gn and gn == handle_lc):
                state.remember_user(mem.id, mem.name, mem.display_name)
                return mem.id

    known_id = state.lookup_user_id(handle)
    if known_id:
        return known_id

    if guild is not None:
        try:
            queried = await guild.query_members(query=handle, limit=5)
            for mem in queried:
                state.remember_user(mem.id, mem.name, mem.display_name)
                if (
                    mem.name.lower() == handle_lc
                    or mem.display_name.lower() == handle_lc
                    or (mem.global_name or "").lower() == handle_lc
                ):
                    return mem.id
            if len(queried) == 1:
                return queried[0].id
        except Exception as e:
            logger.debug("[dc] query_members failed for %s: %s", handle, e)

    return None


async def _get_member(guild: discord.Guild, uid: int) -> Optional[discord.Member]:
    mem = guild.get_member(uid)
    if mem is not None:
        return mem
    try:
        return await guild.fetch_member(uid)
    except Exception:
        return None


def _user_not_found_msg(raw: Any, lang: str = DEFAULT_LANG) -> str:
    handle = str(raw).strip().lstrip("@")
    suggestions = state.search_similar_usernames(handle)
    hint = (
        t("tools.user_not_found_hint", lang,
          suggestions=", ".join("@" + s for s in suggestions))
        if suggestions else ""
    )
    return t("tools.user_not_found", lang, raw=raw, hint=hint)


# ─────────────────────────────────────────────────────────────
# Tool declarations (Gemini function-calling schema)
# ─────────────────────────────────────────────────────────────
DC_TOOL_DECLS: list[dict] = [
    {
        "name": "dc_send_message",
        "description": (
            "Send a text message to a Discord channel, thread, or DM. "
            "Discord natively renders Markdown (**bold**, *italic*, `code`, [link](URL))."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "text":        {"type": "STRING", "description": "Message text (Markdown supported)"},
                "channel_id":  {"type": "STRING", "description": "Target channel ID, <#id>, or #channel-name (blank = current channel)"},
                "reply_to_id": {"type": "STRING", "description": "Message ID to reply to (optional)"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "dc_react",
        "description": "Add an emoji reaction to a Discord message (Unicode emoji like 👍 ❤️ 🔥 😂 or custom emoji <:name:id>).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "emoji":      {"type": "STRING", "description": "Emoji to react with"},
                "message_id": {"type": "STRING", "description": "Message ID (default: current message)"},
                "channel_id": {"type": "STRING", "description": "Channel ID (default: current channel)"},
            },
            "required": ["emoji"],
        },
    },
    {
        "name": "dc_delete_message",
        "description": "Delete a message in a Discord channel. Requires Manage Messages permission.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "message_id": {"type": "STRING", "description": "ID of message to delete"},
                "channel_id": {"type": "STRING", "description": "Channel ID (default: current)"},
            },
            "required": ["message_id"],
        },
    },
    {
        "name": "dc_pin_message",
        "description": "Pin a message in a Discord channel.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "message_id": {"type": "STRING", "description": "Message ID to pin"},
                "channel_id": {"type": "STRING", "description": "Channel ID (default: current)"},
            },
            "required": ["message_id"],
        },
    },
    {
        "name": "dc_unpin_message",
        "description": "Unpin a specific message (or all pinned messages if message_id omitted).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "message_id": {"type": "STRING", "description": "Message ID to unpin (omit for all)"},
                "channel_id": {"type": "STRING", "description": "Channel ID (default: current)"},
            },
        },
    },
    {
        "name": "dc_ban_user",
        "description": "Permanently ban a user from the Discord server. Requires Ban Members permission.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "user_id":             {"type": "STRING", "description": "Discord user ID, <@id>, or exact @username."},
                "channel_id":          {"type": "STRING", "description": "Channel/Server context (default: current)"},
                "reason":              {"type": "STRING", "description": "Ban reason (optional, shown in audit log)"},
                "delete_message_days": {"type": "NUMBER", "description": "Days of messages to delete (0–7, default 0)"},
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "dc_unban_user",
        "description": "Unban a previously banned user from the Discord server.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "user_id":    {"type": "STRING", "description": "Discord user ID or @username"},
                "channel_id": {"type": "STRING", "description": "Channel/Server context (default: current)"},
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "dc_kick_user",
        "description": "Kick a member from the Discord server. Requires Kick Members permission.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "user_id":    {"type": "STRING", "description": "Discord user ID, <@id>, or @username"},
                "channel_id": {"type": "STRING", "description": "Channel/Server context (default: current)"},
                "reason":     {"type": "STRING", "description": "Kick reason (optional)"},
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "dc_mute_user",
        "description": "Timeout (mute) a server member for a duration in minutes (Discord max: 40320 min = 28 days; 0 uses max 28 days).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "user_id":          {"type": "STRING", "description": "User ID, <@id>, or @username to timeout"},
                "duration_minutes": {"type": "NUMBER", "description": "Timeout duration in minutes (default 10; max 40320 = 28 days)"},
                "channel_id":       {"type": "STRING", "description": "Channel/Server context (default: current)"},
                "reason":           {"type": "STRING", "description": "Optional timeout reason"},
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "dc_unmute_user",
        "description": "Remove timeout (unmute) from a Discord server member.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "user_id":    {"type": "STRING", "description": "User ID, <@id>, or @username"},
                "channel_id": {"type": "STRING", "description": "Channel/Server context (default: current)"},
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "dc_forward_message",
        "description": "Forward a message from one Discord channel to another.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "message_id":      {"type": "STRING", "description": "Message ID to forward"},
                "to_channel_id":   {"type": "STRING", "description": "Destination channel ID or #channel-name"},
                "from_channel_id": {"type": "STRING", "description": "Source channel ID (default: current)"},
            },
            "required": ["message_id", "to_channel_id"],
        },
    },
    {
        "name": "dc_copy_message",
        "description": "Copy a message's text and attachments to another channel without the 'Forwarded' header.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "message_id":      {"type": "STRING", "description": "Message ID to copy"},
                "to_channel_id":   {"type": "STRING", "description": "Destination channel ID or #channel-name"},
                "from_channel_id": {"type": "STRING", "description": "Source channel ID (default: current)"},
                "caption":         {"type": "STRING", "description": "Override message text (optional)"},
            },
            "required": ["message_id", "to_channel_id"],
        },
    },
    {
        "name": "dc_send_poll",
        "description": "Create a native interactive Discord Poll in a channel.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "question":                {"type": "STRING",  "description": "Poll question (max 300 chars)"},
                "options": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                    "description": "2–10 answer options (max 55 chars each)",
                },
                "channel_id":              {"type": "STRING",  "description": "Target channel ID (default: current)"},
                "allows_multiple_answers": {"type": "BOOLEAN", "description": "Allow multiple selections (default false)"},
                "duration_hours":          {"type": "NUMBER",  "description": "Poll duration in hours (1–768, default 24)"},
            },
            "required": ["question", "options"],
        },
    },
    {
        "name": "dc_get_channel_info",
        "description": "Get details about a Discord channel (name, ID, type, server, topic/description).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "channel_id": {"type": "STRING", "description": "Channel ID or #name (default: current)"},
            },
        },
    },
    {
        "name": "dc_get_members_count",
        "description": "Get the number of members in the Discord server.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "channel_id": {"type": "STRING", "description": "Channel or Server ID (default: current)"},
            },
        },
    },
    {
        "name": "dc_send_dice",
        "description": "Roll a dice or game emoji (🎲 🎯 🏀 ⚽ 🎳 🎰) and send the result to the channel.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "emoji":      {"type": "STRING", "description": "One of: 🎲 🎯 🏀 ⚽ 🎳 🎰"},
                "channel_id": {"type": "STRING", "description": "Channel ID (default: current)"},
            },
            "required": ["emoji"],
        },
    },
    {
        "name": "dc_promote_admin",
        "description": "Grant moderator/admin permissions to a server member by creating/assigning a role.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "user_id":               {"type": "STRING",  "description": "User ID, <@id>, or @username"},
                "channel_id":            {"type": "STRING",  "description": "Channel/Server context"},
                "can_delete_messages":   {"type": "BOOLEAN", "description": "Manage Messages (delete/pin)"},
                "can_manage_topics":     {"type": "BOOLEAN", "description": "Manage Threads"},
                "can_invite_users":      {"type": "BOOLEAN", "description": "Create Invite"},
                "can_restrict_members":  {"type": "BOOLEAN", "description": "Kick/Ban/Timeout members"},
                "administrator":         {"type": "BOOLEAN", "description": "Full Administrator permission"},
                "role_name":             {"type": "STRING",  "description": "Role name (default: 'Admin' or 'Moderator')"},
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "dc_demote_admin",
        "description": "Remove admin/moderator roles from a server member.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "user_id":    {"type": "STRING", "description": "User ID, <@id>, or @username"},
                "channel_id": {"type": "STRING", "description": "Channel/Server context"},
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "dc_set_channel_name",
        "description": "Rename a Discord channel or thread.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name":       {"type": "STRING", "description": "New channel name"},
                "channel_id": {"type": "STRING", "description": "Channel ID (default: current)"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "dc_set_channel_topic",
        "description": "Set or update the topic/description of a Discord text channel.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "topic":      {"type": "STRING", "description": "New channel topic/description"},
                "channel_id": {"type": "STRING", "description": "Channel ID (default: current)"},
            },
            "required": ["topic"],
        },
    },
    {
        "name": "dc_send_photo",
        "description": "Send a photo to a Discord channel from a public URL with an optional caption.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "photo":      {"type": "STRING", "description": "Public image URL (https://…)"},
                "caption":    {"type": "STRING", "description": "Optional caption text (Markdown OK)"},
                "channel_id": {"type": "STRING", "description": "Target channel ID (default: current)"},
            },
            "required": ["photo"],
        },
    },
    {
        "name": "dc_edit_message",
        "description": "Edit a message previously sent by this bot.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "message_id": {"type": "STRING", "description": "ID of message to edit"},
                "text":       {"type": "STRING", "description": "New message text"},
                "channel_id": {"type": "STRING", "description": "Channel ID (default: current)"},
            },
            "required": ["message_id", "text"],
        },
    },
    {
        "name": "dc_send_sticker",
        "description": "Send a Discord server sticker (by name or ID) or sticker image URL.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "sticker":     {"type": "STRING", "description": "Guild sticker name/ID or public image URL"},
                "channel_id":  {"type": "STRING", "description": "Target channel ID (default: current)"},
                "reply_to_id": {"type": "STRING", "description": "Message ID to reply to (optional)"},
            },
            "required": ["sticker"],
        },
    },
    {
        "name": "dc_send_animation",
        "description": "Send a GIF or animation URL to a Discord channel with an optional caption.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "animation":   {"type": "STRING", "description": "Public GIF/MP4 URL"},
                "caption":     {"type": "STRING", "description": "Optional caption text"},
                "channel_id":  {"type": "STRING", "description": "Target channel ID (default: current)"},
                "reply_to_id": {"type": "STRING", "description": "Message ID to reply to (optional)"},
            },
            "required": ["animation"],
        },
    },
    {
        "name": "dc_send_document",
        "description": (
            "Download a file from a public URL (cached in RAM) and upload it to Discord. "
            "Supports any format (PDF, audio, video, image, zip, docs). Respects Discord upload limits."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "file_ref":   {"type": "STRING", "description": "Public URL (https://...)"},
                "caption":    {"type": "STRING", "description": "Optional caption text"},
                "channel_id": {"type": "STRING", "description": "Target channel ID (default: current)"},
                "filename":   {"type": "STRING", "description": "Override filename (optional)"},
            },
            "required": ["file_ref"],
        },
    },
    {
        "name": "dc_send_media_group",
        "description": "Send up to 10 media files/URLs together in a single Discord message.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "media": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "type":    {"type": "STRING", "description": "photo, video, or file"},
                            "media":   {"type": "STRING", "description": "Public URL"},
                            "caption": {"type": "STRING", "description": "Caption (first item)"},
                        },
                    },
                    "description": "List of media objects [{type, media, caption?}] (max 10)",
                },
                "channel_id": {"type": "STRING", "description": "Target channel ID (default: current)"},
            },
            "required": ["media"],
        },
    },
    {
        "name": "dc_leave_server",
        "description": "Make the bot leave a Discord server.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "server_id": {"type": "STRING", "description": "Server (guild) ID (default: current server)"},
            },
        },
    },
    {
        "name": "dc_create_invite_link",
        "description": "Create an invite link for a Discord channel/server with optional expiry and max uses.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "channel_id":   {"type": "STRING", "description": "Channel ID (default: current)"},
                "expire_hours": {"type": "NUMBER", "description": "Expire after N hours (0 = never expires)"},
                "member_limit": {"type": "NUMBER", "description": "Max uses (0 = unlimited)"},
            },
        },
    },
    {
        "name": "dc_get_user_info",
        "description": "Get detailed info about a Discord user/member (display name, username, ID, roles, status, bot flag).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "user_id":    {"type": "STRING", "description": "Discord user ID, <@id>, or @username"},
                "channel_id": {"type": "STRING", "description": "Channel/Server context (default: current)"},
            },
            "required": ["user_id"],
        },
    },
    {
        "name": "dc_set_user_nickname",
        "description": "Set or clear a member's server nickname (max 32 chars; empty string clears nickname).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "user_id":    {"type": "STRING", "description": "User ID, <@id>, or @username"},
                "nickname":   {"type": "STRING", "description": "New server nickname (empty to reset)"},
                "channel_id": {"type": "STRING", "description": "Channel/Server context"},
            },
            "required": ["user_id", "nickname"],
        },
    },
    {
        "name": "dc_resolve_user",
        "description": (
            "Look up a user's exact numeric Discord ID from an exact @username. "
            "You do not need to call this before normal ban/mute/kick calls if you already have an exact @username or ID."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "username": {"type": "STRING", "description": "@username or username"},
            },
            "required": ["username"],
        },
    },
    {
        "name": "dc_search_user",
        "description": (
            "Fuzzy-search for a Discord user by partial display name, server nickname, or username. "
            "Use when Owner refers to someone by name/nickname rather than exact @username or ID."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Partial name or username to search for"},
                "limit": {"type": "NUMBER", "description": "Max matches to return (default 8)"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "dc_list_channels",
        "description": "List text channels and active threads in the current server (or all servers the bot is in).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "all_servers": {"type": "BOOLEAN", "description": "List channels across all servers (default false)"},
            },
        },
    },
    {
        "name": "dc_manage_role",
        "description": "List server roles, or add/remove a specific role on a member.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":    {"type": "STRING", "description": "One of: list | add | remove"},
                "user_id":   {"type": "STRING", "description": "Target user ID/@username (required for add/remove)"},
                "role_name": {"type": "STRING", "description": "Role name or role ID (required for add/remove)"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "search_group_history",
        "description": (
            "Search recorded channel message history by keyword, sender, or time window. "
            "Use when Owner asks about older messages or who said what earlier."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query":      {"type": "STRING",  "description": "Keyword to search in message content (optional)"},
                "sender":     {"type": "STRING",  "description": "Sender display name or @username filter (optional)"},
                "hours_back": {"type": "NUMBER",  "description": "Only messages from the last N hours (optional)"},
                "since":      {"type": "STRING",  "description": "Start time (VN tz) 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM'"},
                "until":      {"type": "STRING",  "description": "End time (VN tz) 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM'"},
                "limit":      {"type": "INTEGER", "description": "Max results (default 15, max 50)"},
                "channel_id": {"type": "STRING",  "description": "Current channel or configured target channel only"},
            },
        },
    },
    {
        "name": "dc_purge_messages",
        "description": (
            "Bulk delete messages between from_message_id and to_message_id (max 200) in the current channel. "
            "Only use when explicitly requested by the Owner."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "from_message_id": {"type": "STRING", "description": "First message ID"},
                "to_message_id":   {"type": "STRING", "description": "Last message ID"},
            },
            "required": ["from_message_id", "to_message_id"],
        },
    },
    {
        "name": "dc_delete_last_n_messages",
        "description": "Delete the last N messages in the current channel (1–200).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "count": {"type": "NUMBER", "description": "Number of recent messages to delete (1–200)"},
            },
            "required": ["count"],
        },
    },
    {
        "name": "dc_purge_user_messages",
        "description": "Delete recent/recorded messages sent by a specific member in the current channel.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "user_id": {"type": "STRING", "description": "User ID, <@id>, or @username"},
            },
            "required": ["user_id"],
        },
    },
]


# ─────────────────────────────────────────────────────────────
# Tool implementations
# ─────────────────────────────────────────────────────────────

async def dc_send_message(ctx: DiscordContext, text: str, channel_id=None,
                          reply_to_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    try:
        ref = ch.get_partial_message(int(str(reply_to_id).strip())) if reply_to_id else None
        msg = await ch.send(content=text[:2000], reference=ref)
        group_context.record_sent(msg, ctx.bot.user.name if ctx.bot.user else "")
        return t("tools.sent_message", ctx.lang, mid=msg.id, target=f"#{getattr(ch, 'name', ch.id)}")
    except Exception as e:
        logger.error("dc_send_message: %s", e)
        return t("tools.send_failed", ctx.lang, err=e)


async def dc_react(ctx: DiscordContext, emoji: str, message_id=None,
                   channel_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    mid = int(str(message_id).strip()) if message_id else ctx.message_id
    try:
        msg = await ch.fetch_message(mid)
        await msg.add_reaction(emoji.strip())
        return t("tools.reacted", ctx.lang, emoji=emoji, mid=mid)
    except Exception as e:
        logger.error("dc_react: %s", e)
        return t("tools.react_failed", ctx.lang, err=e)


async def dc_delete_message(ctx: DiscordContext, message_id: str,
                            channel_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    try:
        mid = int(str(message_id).strip())
        await ch.get_partial_message(mid).delete()
        return t("tools.deleted_message", ctx.lang, mid=mid)
    except Exception as e:
        logger.error("dc_delete_message: %s", e)
        return t("tools.delete_failed", ctx.lang, err=e)


async def dc_pin_message(ctx: DiscordContext, message_id: str,
                         channel_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    try:
        mid = int(str(message_id).strip())
        msg = await ch.fetch_message(mid)
        await msg.pin(reason="AI Agent command from owner")
        return t("tools.pinned_message", ctx.lang, mid=mid)
    except Exception as e:
        logger.error("dc_pin_message: %s", e)
        return t("tools.pin_failed", ctx.lang, err=e)


async def dc_unpin_message(ctx: DiscordContext, message_id=None,
                           channel_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    try:
        if message_id:
            mid = int(str(message_id).strip())
            msg = await ch.fetch_message(mid)
            await msg.unpin(reason="AI Agent command from owner")
            return t("tools.unpinned_message", ctx.lang, mid=mid)
        pins = await ch.pins()
        for m in pins:
            await m.unpin(reason="AI Agent unpin all")
        return t("tools.unpinned_all", ctx.lang, n=len(pins))
    except Exception as e:
        logger.error("dc_unpin_message: %s", e)
        return t("tools.unpin_failed", ctx.lang, err=e)


async def dc_ban_user(ctx: DiscordContext, user_id: str, channel_id=None,
                      reason: str = "", delete_message_days: int = 0) -> str:
    guild = await _resolve_guild(ctx, channel_id)
    if guild is None:
        return t("tools.no_guild", ctx.lang)
    uid = await _resolve_user(ctx, user_id)
    if uid is None:
        return _user_not_found_msg(user_id, ctx.lang)
    try:
        days = max(0, min(7, int(delete_message_days or 0)))
        await guild.ban(
            discord.Object(id=uid),
            reason=reason or "Owner command",
            delete_message_seconds=days * 86400,
        )
        if reason:
            return t("tools.banned_user_reason", ctx.lang, uid=uid, reason=reason)
        return t("tools.banned_user", ctx.lang, uid=uid)
    except Exception as e:
        logger.error("dc_ban_user: %s", e)
        return t("tools.ban_failed", ctx.lang, err=e)


async def dc_unban_user(ctx: DiscordContext, user_id: str, channel_id=None) -> str:
    guild = await _resolve_guild(ctx, channel_id)
    if guild is None:
        return t("tools.no_guild", ctx.lang)
    uid = await _resolve_user(ctx, user_id)
    if uid is None:
        return _user_not_found_msg(user_id, ctx.lang)
    try:
        await guild.unban(discord.Object(id=uid), reason="Owner command")
        return t("tools.unbanned_user", ctx.lang, uid=uid)
    except Exception as e:
        logger.error("dc_unban_user: %s", e)
        return t("tools.unban_failed", ctx.lang, err=e)


async def dc_kick_user(ctx: DiscordContext, user_id: str, channel_id=None,
                       reason: str = "") -> str:
    guild = await _resolve_guild(ctx, channel_id)
    if guild is None:
        return t("tools.no_guild", ctx.lang)
    uid = await _resolve_user(ctx, user_id)
    if uid is None:
        return _user_not_found_msg(user_id, ctx.lang)
    member = await _get_member(guild, uid)
    if member is None:
        return t("tools.user_info_not_found", ctx.lang, uid=uid)
    try:
        await member.kick(reason=reason or "Owner command")
        if reason:
            return t("tools.kicked_user_reason", ctx.lang, uid=uid, reason=reason)
        return t("tools.kicked_user", ctx.lang, uid=uid)
    except Exception as e:
        logger.error("dc_kick_user: %s", e)
        return t("tools.kick_failed", ctx.lang, err=e)


async def dc_mute_user(ctx: DiscordContext, user_id: str,
                       duration_minutes: float = 10, channel_id=None,
                       reason: str = "") -> str:
    guild = await _resolve_guild(ctx, channel_id)
    if guild is None:
        return t("tools.no_guild", ctx.lang)
    uid = await _resolve_user(ctx, user_id)
    if uid is None:
        return _user_not_found_msg(user_id, ctx.lang)
    member = await _get_member(guild, uid)
    if member is None:
        return t("tools.user_info_not_found", ctx.lang, uid=uid)

    mins = float(duration_minutes or 0)
    capped = False
    if mins <= 0 or mins > _DISCORD_MAX_TIMEOUT_MINUTES:
        mins = _DISCORD_MAX_TIMEOUT_MINUTES
        capped = True
    until = datetime.now(timezone.utc) + timedelta(minutes=mins)
    try:
        await member.timeout(until, reason=reason or "Owner command")
        dur = (
            t("tools.mute_max28d", ctx.lang)
            if capped else t("tools.mute_minutes", ctx.lang, n=int(mins) if mins.is_integer() else mins)
        )
        return t("tools.muted_user", ctx.lang, uid=uid, dur=dur)
    except Exception as e:
        logger.error("dc_mute_user: %s", e)
        return t("tools.mute_failed", ctx.lang, err=e)


async def dc_unmute_user(ctx: DiscordContext, user_id: str, channel_id=None) -> str:
    guild = await _resolve_guild(ctx, channel_id)
    if guild is None:
        return t("tools.no_guild", ctx.lang)
    uid = await _resolve_user(ctx, user_id)
    if uid is None:
        return _user_not_found_msg(user_id, ctx.lang)
    member = await _get_member(guild, uid)
    if member is None:
        return t("tools.user_info_not_found", ctx.lang, uid=uid)
    try:
        await member.timeout(None, reason="Owner command")
        return t("tools.unmuted_user", ctx.lang, uid=uid)
    except Exception as e:
        logger.error("dc_unmute_user: %s", e)
        return t("tools.unmute_failed", ctx.lang, err=e)


async def dc_forward_message(ctx: DiscordContext, message_id: str,
                             to_channel_id: str, from_channel_id=None) -> str:
    src  = await _resolve_channel(ctx, from_channel_id)
    dest = await _resolve_channel(ctx, to_channel_id)
    if src is None:
        return t("tools.channel_not_found", ctx.lang, target=from_channel_id or ctx.channel_id)
    if dest is None:
        return t("tools.channel_not_found", ctx.lang, target=to_channel_id)
    try:
        mid = int(str(message_id).strip())
        msg = await src.fetch_message(mid)
        if hasattr(msg, "forward"):
            await msg.forward(dest)
        else:
            files = [await a.to_file() for a in msg.attachments[:10]]
            header = f"↪️ *Forwarded from {msg.author.display_name} ({msg.jump_url}):*\n"
            await dest.send(content=(header + (msg.content or ""))[:2000], files=files)
        return t("tools.forwarded_message", ctx.lang, mid=mid, dest=f"#{getattr(dest, 'name', dest.id)}")
    except Exception as e:
        logger.error("dc_forward_message: %s", e)
        return t("tools.forward_failed", ctx.lang, err=e)


async def dc_copy_message(ctx: DiscordContext, message_id: str,
                          to_channel_id: str, from_channel_id=None,
                          caption: Optional[str] = None) -> str:
    src  = await _resolve_channel(ctx, from_channel_id)
    dest = await _resolve_channel(ctx, to_channel_id)
    if src is None:
        return t("tools.channel_not_found", ctx.lang, target=from_channel_id or ctx.channel_id)
    if dest is None:
        return t("tools.channel_not_found", ctx.lang, target=to_channel_id)
    try:
        mid = int(str(message_id).strip())
        msg = await src.fetch_message(mid)
        files = [await a.to_file() for a in msg.attachments[:10]]
        text = caption if caption is not None else msg.content
        await dest.send(content=text[:2000] if text else None, files=files)
        return t("tools.copied_message", ctx.lang, mid=mid, dest=f"#{getattr(dest, 'name', dest.id)}")
    except Exception as e:
        logger.error("dc_copy_message: %s", e)
        return t("tools.copy_failed", ctx.lang, err=e)


async def dc_send_poll(ctx: DiscordContext, question: str, options: list[str],
                       channel_id=None, allows_multiple_answers: bool = False,
                       duration_hours: float = 24) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    opts = [str(o).strip()[:55] for o in options[:10] if str(o).strip()]
    if len(opts) < 2:
        return t("tools.poll_needs_options", ctx.lang)
    hours = max(1, min(768, int(duration_hours or 24)))
    try:
        poll = discord.Poll(
            question=question[:300],
            duration=timedelta(hours=hours),
            multiple=bool(allows_multiple_answers),
        )
        for opt in opts:
            poll.add_answer(text=opt)
        msg = await ch.send(poll=poll)
        return t("tools.poll_created", ctx.lang, mid=msg.id, n=len(opts))
    except Exception as e:
        logger.error("dc_send_poll: %s", e)
        return t("tools.poll_failed", ctx.lang, err=e)


async def dc_get_channel_info(ctx: DiscordContext, channel_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    try:
        lines = [
            t("tools.chat_info_name", ctx.lang, name=getattr(ch, "name", "DM")),
            t("tools.chat_info_id", ctx.lang, id=ch.id),
            t("tools.chat_info_type", ctx.lang, type=str(getattr(ch, "type", type(ch).__name__))),
        ]
        if getattr(ch, "guild", None):
            lines.append(t("tools.chat_info_server", ctx.lang, server=ch.guild.name, gid=ch.guild.id))
        topic = getattr(ch, "topic", None)
        if topic:
            lines.append(t("tools.chat_info_description", ctx.lang, desc=topic[:300]))
        return "\n".join(lines)
    except Exception as e:
        logger.error("dc_get_channel_info: %s", e)
        return t("tools.get_chat_info_failed", ctx.lang, err=e)


async def dc_get_members_count(ctx: DiscordContext, channel_id=None) -> str:
    guild = await _resolve_guild(ctx, channel_id)
    if guild is None:
        return t("tools.no_guild", ctx.lang)
    try:
        count = guild.member_count or len(guild.members)
        return t("tools.members_count", ctx.lang, target=guild.name, count=count)
    except Exception as e:
        return t("tools.members_count_failed", ctx.lang, err=e)


async def dc_send_dice(ctx: DiscordContext, emoji: str, channel_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    ranges = {
        "🎲": (1, 6),
        "🎯": (1, 6),
        "🏀": (1, 5),
        "⚽": (1, 5),
        "🎳": (1, 6),
        "🎰": (1, 64),
    }
    if emoji not in ranges:
        emoji = "🎲"
    lo, hi = ranges[emoji]
    val = random.randint(lo, hi)
    try:
        await ch.send(f"{emoji} **{val}** / {hi}")
        return t("tools.dice_sent", ctx.lang, emoji=emoji, value=val)
    except Exception as e:
        return t("tools.dice_failed", ctx.lang, err=e)


async def dc_promote_admin(
    ctx: DiscordContext,
    user_id: str,
    channel_id=None,
    can_delete_messages: bool = True,
    can_manage_topics:   bool = True,
    can_invite_users:    bool = True,
    can_restrict_members: bool = False,
    administrator:       bool = False,
    role_name:           str = "",
) -> str:
    guild = await _resolve_guild(ctx, channel_id)
    if guild is None:
        return t("tools.no_guild", ctx.lang)
    uid = await _resolve_user(ctx, user_id)
    if uid is None:
        return _user_not_found_msg(user_id, ctx.lang)
    member = await _get_member(guild, uid)
    if member is None:
        return t("tools.user_info_not_found", ctx.lang, uid=uid)

    rname = (role_name or ("Admin" if administrator else "Moderator"))[:32]
    perms = discord.Permissions(
        administrator         = bool(administrator),
        manage_messages       = bool(can_delete_messages),
        manage_threads        = bool(can_manage_topics),
        create_instant_invite = bool(can_invite_users),
        kick_members          = bool(can_restrict_members),
        ban_members           = bool(can_restrict_members),
        moderate_members      = bool(can_restrict_members),
    )
    try:
        role = discord.utils.get(guild.roles, name=rname)
        if role is None:
            role = await guild.create_role(name=rname, permissions=perms, reason="Promoted via AI Agent")
        await member.add_roles(role, reason="Promoted via AI Agent")
        return t("tools.promoted_admin", ctx.lang, uid=uid, role=role.name)
    except Exception as e:
        return t("tools.promote_failed", ctx.lang, err=e)


async def dc_demote_admin(ctx: DiscordContext, user_id: str, channel_id=None) -> str:
    guild = await _resolve_guild(ctx, channel_id)
    if guild is None:
        return t("tools.no_guild", ctx.lang)
    uid = await _resolve_user(ctx, user_id)
    if uid is None:
        return _user_not_found_msg(user_id, ctx.lang)
    member = await _get_member(guild, uid)
    if member is None:
        return t("tools.user_info_not_found", ctx.lang, uid=uid)

    to_remove = [
        r for r in member.roles
        if not r.is_default() and not r.managed and (
            r.permissions.administrator
            or r.permissions.manage_guild
            or r.permissions.manage_messages
            or r.permissions.ban_members
            or r.permissions.kick_members
            or r.permissions.moderate_members
        )
    ]
    if not to_remove:
        return t("rmadmin.none", ctx.lang, uid=uid)
    try:
        await member.remove_roles(*to_remove, reason="Demoted via AI Agent")
        names = ", ".join(r.name for r in to_remove)
        return t("tools.demoted_admin", ctx.lang, uid=uid, roles=names)
    except Exception as e:
        return t("tools.demote_failed", ctx.lang, err=e)


async def dc_set_channel_name(ctx: DiscordContext, name: str, channel_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    try:
        await ch.edit(name=name[:100], reason="AI Agent command")
        return t("tools.title_changed", ctx.lang, title=name[:100])
    except Exception as e:
        return t("tools.title_failed", ctx.lang, err=e)


async def dc_set_channel_topic(ctx: DiscordContext, topic: str, channel_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    try:
        await ch.edit(topic=topic[:1024], reason="AI Agent command")
        return t("tools.description_updated", ctx.lang)
    except Exception as e:
        return t("tools.description_failed", ctx.lang, err=e)


async def dc_send_photo(ctx: DiscordContext, photo: str, caption: str = "",
                        channel_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    try:
        entry = await _fc.download(photo)
        if entry:
            file = discord.File(_fc.to_bytesio(entry), filename=entry.filename)
            msg = await ch.send(content=caption[:2000] if caption else None, file=file)
        else:
            embed = discord.Embed(description=caption[:4096] if caption else None)
            embed.set_image(url=photo)
            msg = await ch.send(embed=embed)
        return t("tools.photo_sent", ctx.lang, mid=msg.id, target=f"#{getattr(ch, 'name', ch.id)}")
    except Exception as e:
        logger.error("dc_send_photo: %s", e)
        return t("tools.photo_failed", ctx.lang, err=e)


async def dc_edit_message(ctx: DiscordContext, message_id: str, text: str,
                          channel_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    try:
        mid = int(str(message_id).strip())
        msg = await ch.fetch_message(mid)
        await msg.edit(content=text[:2000])
        return t("tools.message_edited", ctx.lang, mid=mid)
    except Exception as e:
        logger.error("dc_edit_message: %s", e)
        return t("tools.edit_failed", ctx.lang, err=e)


async def dc_send_sticker(ctx: DiscordContext, sticker: str, channel_id=None,
                          reply_to_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    ref = ch.get_partial_message(int(str(reply_to_id).strip())) if reply_to_id else None
    try:
        if sticker.startswith(("http://", "https://")):
            entry = await _fc.download(sticker)
            if not entry:
                return t("tools.file_url_fetch_failed", ctx.lang, ref=sticker)
            msg = await ch.send(file=discord.File(_fc.to_bytesio(entry), filename=entry.filename), reference=ref)
            return t("tools.sticker_sent", ctx.lang, mid=msg.id, target=f"#{getattr(ch, 'name', ch.id)}")

        guild = getattr(ch, "guild", None)
        found_sticker = None
        if guild:
            for s in guild.stickers:
                if str(s.id) == sticker.strip() or s.name.lower() == sticker.strip().lower():
                    found_sticker = s
                    break
        if found_sticker is None and sticker.strip().isdigit():
            found_sticker = await ctx.bot.fetch_sticker(int(sticker.strip()))
        if found_sticker is None:
            return t("tools.sticker_failed", ctx.lang, err=f"Sticker '{sticker}' not found")
        msg = await ch.send(stickers=[found_sticker], reference=ref)
        return t("tools.sticker_sent", ctx.lang, mid=msg.id, target=f"#{getattr(ch, 'name', ch.id)}")
    except Exception as e:
        logger.error("dc_send_sticker: %s", e)
        return t("tools.sticker_failed", ctx.lang, err=e)


async def dc_send_animation(ctx: DiscordContext, animation: str, caption: str = "",
                            channel_id=None, reply_to_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    ref = ch.get_partial_message(int(str(reply_to_id).strip())) if reply_to_id else None
    try:
        entry = await _fc.download(animation)
        if entry and entry.size <= 25 * 1024 * 1024:
            msg = await ch.send(
                content=caption[:2000] if caption else None,
                file=discord.File(_fc.to_bytesio(entry), filename=entry.filename),
                reference=ref,
            )
        else:
            content = f"{caption}\n{animation}".strip() if caption else animation
            msg = await ch.send(content=content[:2000], reference=ref)
        return t("tools.animation_sent", ctx.lang, mid=msg.id, target=f"#{getattr(ch, 'name', ch.id)}")
    except Exception as e:
        logger.error("dc_send_animation: %s", e)
        return t("tools.animation_failed", ctx.lang, err=e)


async def dc_send_document(ctx: DiscordContext, file_ref: str, caption: str = "",
                           channel_id=None, filename: str = "") -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    if not file_ref.startswith(("http://", "https://")):
        return t("tools.file_url_fetch_failed", ctx.lang, ref=file_ref)

    entry = await _fc.download(file_ref)
    if not entry:
        return t("tools.file_url_fetch_failed", ctx.lang, ref=file_ref)

    fname = filename or entry.filename
    try:
        buf = io.BytesIO(entry.data)
        buf.name = fname
        msg = await ch.send(
            content=caption[:2000] if caption else None,
            file=discord.File(buf, filename=fname),
        )
        size_info = f"{len(entry.data) // 1024} KB"
        return t("tools.file_sent", ctx.lang, fname=fname, size=size_info,
                 target=f"#{getattr(ch, 'name', ch.id)}", mid=msg.id)
    except Exception as e:
        logger.error("dc_send_document: %s", e)
        return t("tools.file_send_failed", ctx.lang, err=e)


async def dc_send_media_group(ctx: DiscordContext, media: list,
                              channel_id=None) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    if not media:
        return t("tools.media_group_empty", ctx.lang)

    files: list[discord.File] = []
    caption = ""
    for i, m in enumerate(media[:10]):
        src = str(m.get("media", "")).strip()
        if i == 0 and m.get("caption"):
            caption = str(m["caption"])
        if not src.startswith(("http://", "https://")):
            continue
        entry = await _fc.download(src)
        if entry:
            files.append(discord.File(_fc.to_bytesio(entry), filename=entry.filename))

    if not files:
        return t("tools.media_group_invalid", ctx.lang)
    try:
        msg = await ch.send(content=caption[:2000] if caption else None, files=files)
        return t("tools.media_group_sent", ctx.lang, n=len(files),
                 target=f"#{getattr(ch, 'name', ch.id)}", mid=msg.id)
    except Exception as e:
        logger.error("dc_send_media_group: %s", e)
        return t("tools.media_group_failed", ctx.lang, err=e)


async def dc_leave_server(ctx: DiscordContext, server_id=None) -> str:
    guild = ctx.bot.get_guild(int(str(server_id).strip())) if server_id and str(server_id).strip().isdigit() else await _resolve_guild(ctx)
    if guild is None:
        return t("tools.no_guild", ctx.lang)
    name = f"{guild.name} ({guild.id})"
    try:
        await guild.leave()
        return t("tools.left_chat", ctx.lang, target=name)
    except Exception as e:
        logger.error("dc_leave_server: %s", e)
        return t("tools.leave_chat_failed", ctx.lang, err=e)


async def dc_create_invite_link(ctx: DiscordContext, channel_id=None,
                                expire_hours: float = 0,
                                member_limit: int = 0) -> str:
    ch = await _resolve_channel(ctx, channel_id)
    if ch is None:
        return t("tools.channel_not_found", ctx.lang, target=channel_id or ctx.channel_id)
    if not hasattr(ch, "create_invite"):
        return t("tools.no_guild", ctx.lang)
    try:
        max_age = int(float(expire_hours) * 3600) if expire_hours and expire_hours > 0 else 0
        max_uses = int(member_limit) if member_limit and member_limit > 0 else 0
        inv = await ch.create_invite(max_age=max_age, max_uses=max_uses, reason="AI Agent command")
        parts = [
            t("tools.invite_link_created", ctx.lang, target=f"#{getattr(ch, 'name', ch.id)}"),
            t("tools.invite_link_line", ctx.lang, link=inv.url),
        ]
        if expire_hours:
            parts.append(t("tools.invite_link_expiry", ctx.lang, hours=expire_hours))
        if member_limit:
            parts.append(t("tools.invite_link_limit", ctx.lang, limit=member_limit))
        return "\n".join(parts)
    except Exception as e:
        logger.error("dc_create_invite_link: %s", e)
        return t("tools.invite_link_failed", ctx.lang, err=e)


async def dc_get_user_info(ctx: DiscordContext, user_id: str, channel_id=None) -> str:
    uid = await _resolve_user(ctx, user_id)
    if uid is None:
        return _user_not_found_msg(user_id, ctx.lang)
    guild = await _resolve_guild(ctx, channel_id)
    lines: list[str] = []

    member = await _get_member(guild, uid) if guild else None
    if member is not None:
        lines.append(t("tools.user_info_name", ctx.lang, name=member.display_name))
        lines.append(t("tools.user_info_id", ctx.lang, id=member.id))
        lines.append(t("tools.user_info_username", ctx.lang, username=member.name))
        lines.append(t("tools.user_info_status", ctx.lang, status=str(member.status)))
        roles = [r.name for r in member.roles if not r.is_default()]
        if roles:
            lines.append(t("tools.user_info_roles", ctx.lang, roles=", ".join(roles[:15])))
        if member.timed_out_until:
            lines.append(f"🔇 Timed out until: {member.timed_out_until.isoformat()}")
        if member.bot:
            lines.append(t("tools.user_info_is_bot", ctx.lang))
        return "\n".join(lines)

    try:
        u = ctx.bot.get_user(uid) or await ctx.bot.fetch_user(uid)
        lines.append(t("tools.user_info_name", ctx.lang, name=u.display_name))
        lines.append(t("tools.user_info_id", ctx.lang, id=u.id))
        lines.append(t("tools.user_info_username", ctx.lang, username=u.name))
        if u.bot:
            lines.append(t("tools.user_info_is_bot", ctx.lang))
        return "\n".join(lines)
    except Exception:
        known = state.get_known_user(uid)
        lines.append(t("tools.user_info_fetch_failed", ctx.lang, uid=uid))
        if known:
            if known.get("name"):
                lines.append(t("tools.user_info_name", ctx.lang, name=known["name"]))
            if known.get("username"):
                lines.append(t("tools.user_info_username", ctx.lang, username=known["username"]))
        return "\n".join(lines) if lines else t("tools.user_info_not_found", ctx.lang, uid=uid)


async def dc_set_user_nickname(ctx: DiscordContext, user_id: str, nickname: str,
                               channel_id=None) -> str:
    guild = await _resolve_guild(ctx, channel_id)
    if guild is None:
        return t("tools.no_guild", ctx.lang)
    uid = await _resolve_user(ctx, user_id)
    if uid is None:
        return _user_not_found_msg(user_id, ctx.lang)
    member = await _get_member(guild, uid)
    if member is None:
        return t("tools.user_info_not_found", ctx.lang, uid=uid)
    try:
        nick = nickname.strip()[:32] or None
        await member.edit(nick=nick, reason="AI Agent command")
        return t("tools.user_nick_set", ctx.lang, nick=nick or "(reset)", uid=uid)
    except Exception as e:
        return t("tools.user_nick_failed", ctx.lang, err=e)


async def dc_resolve_user(ctx: DiscordContext, username: str) -> str:
    handle = str(username).strip().lstrip("@")
    if not handle:
        return t("tools.resolve_missing_username", ctx.lang)
    uid = await _resolve_user(ctx, f"@{handle}")
    if uid is None:
        return _user_not_found_msg(f"@{handle}", ctx.lang)
    known = state.get_known_user(uid)
    extra = f" ({known['name']})" if known and known.get("name") else ""
    return t("tools.resolved_user", ctx.lang, handle=handle, uid=uid, extra=extra)


async def dc_search_user(ctx: DiscordContext, query: str, limit: int = 8) -> str:
    q = str(query).strip()
    if not q:
        return t("tools.search_user_missing_query", ctx.lang)
    try:
        lim = max(1, min(int(limit or 8), 20))
    except (TypeError, ValueError):
        lim = 8

    # First search live guild members so we catch lurkers too
    guild = await _resolve_guild(ctx)
    seen: set[int] = set()
    results: list[dict] = []
    q_lc = q.lstrip("@").lower()

    if guild is not None:
        for mem in guild.members:
            if (
                q_lc in mem.name.lower()
                or q_lc in mem.display_name.lower()
                or q_lc in (mem.global_name or "").lower()
            ):
                state.remember_user(mem.id, mem.name, mem.display_name)
                seen.add(mem.id)
                results.append({"user_id": mem.id, "username": mem.name, "name": mem.display_name})
                if len(results) >= lim:
                    break

    if len(results) < lim:
        for r in state.search_users(q, limit=lim):
            if r["user_id"] not in seen:
                seen.add(r["user_id"])
                results.append(r)
                if len(results) >= lim:
                    break

    if not results:
        return t("tools.search_user_no_match", ctx.lang, query=q)

    lines = [t("tools.search_user_header", ctx.lang, query=q, n=len(results))]
    for r in results:
        uname = f"@{r['username']}" if r["username"] else "—"
        name = r["name"] or "—"
        lines.append(f"• ID {r['user_id']} — {uname} — {name}")
    return "\n".join(lines)


async def dc_list_channels(ctx: DiscordContext, all_servers: bool = False) -> str:
    guilds = list(ctx.bot.guilds) if all_servers else ([g] if (g := await _resolve_guild(ctx)) else list(ctx.bot.guilds))
    if not guilds:
        return "❌ Bot is not in any Discord servers."
    lines: list[str] = []
    for g in guilds[:5]:
        lines.append(f"🏠 **{g.name}** (ID: `{g.id}`)")
        for ch in g.text_channels[:30]:
            lines.append(f"  • #{ch.name} (`{ch.id}`)")
        for th in g.threads[:15]:
            lines.append(f"  • 🧵 {th.name} (`{th.id}`)")
    return "\n".join(lines)


async def dc_manage_role(ctx: DiscordContext, action: str, user_id: str = "",
                         role_name: str = "") -> str:
    guild = await _resolve_guild(ctx)
    if guild is None:
        return t("tools.no_guild", ctx.lang)
    act = (action or "").strip().lower()
    if act == "list":
        roles = [f"• {r.name} (`{r.id}`)" for r in reversed(guild.roles) if not r.is_default()]
        return "\n".join(roles[:40]) if roles else "No custom roles."

    if act not in ("add", "remove"):
        return "❌ action must be one of: list, add, remove."
    uid = await _resolve_user(ctx, user_id)
    if uid is None:
        return _user_not_found_msg(user_id, ctx.lang)
    member = await _get_member(guild, uid)
    if member is None:
        return t("tools.user_info_not_found", ctx.lang, uid=uid)

    rq = (role_name or "").strip()
    role = None
    if rq.isdigit():
        role = guild.get_role(int(rq))
    if role is None:
        role = discord.utils.find(lambda r: r.name.lower() == rq.lower(), guild.roles)
    if role is None:
        return f"❌ Role '{role_name}' not found."

    try:
        if act == "add":
            await member.add_roles(role, reason="AI Agent command")
            return f"✅ Added role **{role.name}** to user `{uid}`."
        await member.remove_roles(role, reason="AI Agent command")
        return f"✅ Removed role **{role.name}** from user `{uid}`."
    except Exception as e:
        return f"❌ Role update failed: {e}"


async def search_group_history(ctx: DiscordContext, query: str = "",
                               sender: str = "", hours_back=None,
                               since: str = "", until: str = "",
                               limit: int = 15, channel_id=None) -> str:
    import monitor_proxy
    target = ctx.channel_id
    if channel_id:
        ch = await _resolve_channel(ctx, channel_id)
        want = ch.id if ch else (int(str(channel_id).strip()) if str(channel_id).strip().isdigit() else 0)
        allowed = {ctx.channel_id, monitor_proxy.get_target_group_id()}
        if want not in allowed or want == 0:
            return "Không được phép tra cứu lịch sử của kênh khác kênh hiện tại."
        target = want
    try:
        return await group_context.search_history(
            chat_id    = target,
            query      = query or None,
            sender     = sender or None,
            since      = since or "",
            until      = until or "",
            hours_back = hours_back,
            limit      = limit or 15,
        )
    except Exception as e:
        logger.error("search_group_history failed: %s", e)
        return f"Lỗi tra cứu lịch sử: {e}"


def _purge_summary(res: dict) -> str:
    return json.dumps(res, ensure_ascii=False)


async def dc_purge_messages(ctx: DiscordContext, from_message_id, to_message_id) -> str:
    ch = await _resolve_channel(ctx)
    if ch is None or getattr(ch, "guild", None) is None:
        return _purge_summary({"ok": False, "error": "Purge chỉ hoạt động trong kênh server."})
    try:
        a, b = int(str(from_message_id).strip()), int(str(to_message_id).strip())
    except (TypeError, ValueError):
        return _purge_summary({"ok": False, "error": "from_message_id / to_message_id phải là số."})
    return _purge_summary(await _purge.purge_range(ch, a, b, force=False))


async def dc_delete_last_n_messages(ctx: DiscordContext, count) -> str:
    ch = await _resolve_channel(ctx)
    if ch is None or getattr(ch, "guild", None) is None:
        return _purge_summary({"ok": False, "error": "Purge chỉ hoạt động trong kênh server."})
    try:
        n = max(1, min(int(float(count)), _purge.PURGE_CAP))
    except (TypeError, ValueError):
        return _purge_summary({"ok": False, "error": "count phải là số (1–200)."})
    return _purge_summary(await _purge.delete_last_n(ch, n, ctx.message_id))


async def dc_purge_user_messages(ctx: DiscordContext, user_id) -> str:
    ch = await _resolve_channel(ctx)
    if ch is None or getattr(ch, "guild", None) is None:
        return _purge_summary({"ok": False, "error": "Purge chỉ hoạt động trong kênh server."})
    uid = await _resolve_user(ctx, user_id)
    if uid is None:
        return _user_not_found_msg(user_id, ctx.lang)
    if uid == OWNER_ID:
        return _purge_summary({"ok": False, "error": "Không xóa hàng loạt tin của chính chủ nhân."})
    return _purge_summary(await _purge.purge_user(ch, uid))


# ─────────────────────────────────────────────────────────────
# Dispatcher map  name → coroutine
# ─────────────────────────────────────────────────────────────
DC_HANDLERS: dict[str, Any] = {
    "dc_send_message":           dc_send_message,
    "dc_react":                  dc_react,
    "dc_delete_message":         dc_delete_message,
    "dc_pin_message":            dc_pin_message,
    "dc_unpin_message":          dc_unpin_message,
    "dc_ban_user":               dc_ban_user,
    "dc_unban_user":             dc_unban_user,
    "dc_kick_user":              dc_kick_user,
    "dc_mute_user":              dc_mute_user,
    "dc_unmute_user":            dc_unmute_user,
    "dc_forward_message":        dc_forward_message,
    "dc_copy_message":           dc_copy_message,
    "dc_send_poll":              dc_send_poll,
    "dc_get_channel_info":       dc_get_channel_info,
    "dc_get_members_count":      dc_get_members_count,
    "dc_send_dice":              dc_send_dice,
    "dc_promote_admin":          dc_promote_admin,
    "dc_demote_admin":           dc_demote_admin,
    "dc_set_channel_name":       dc_set_channel_name,
    "dc_set_channel_topic":      dc_set_channel_topic,
    "dc_send_photo":             dc_send_photo,
    "dc_edit_message":           dc_edit_message,
    "dc_send_sticker":           dc_send_sticker,
    "dc_send_animation":         dc_send_animation,
    "dc_send_document":          dc_send_document,
    "dc_send_media_group":       dc_send_media_group,
    "dc_leave_server":           dc_leave_server,
    "dc_create_invite_link":     dc_create_invite_link,
    "dc_get_user_info":          dc_get_user_info,
    "dc_set_user_nickname":      dc_set_user_nickname,
    "dc_resolve_user":           dc_resolve_user,
    "dc_search_user":            dc_search_user,
    "dc_list_channels":          dc_list_channels,
    "dc_manage_role":            dc_manage_role,
    "search_group_history":      search_group_history,
    "dc_purge_messages":         dc_purge_messages,
    "dc_delete_last_n_messages": dc_delete_last_n_messages,
    "dc_purge_user_messages":    dc_purge_user_messages,
}

TOOL_STATUS: dict[str, str] = {
    "web_search":                "tool_status.web_search",
    "fetch_url":                 "tool_status.fetch_url",
    "arxiv_search":              "tool_status.arxiv_search",
    "run_python":                "tool_status.run_python",
    **{name: f"tool_status.{name}" for name in DC_HANDLERS},
}


def tool_status_text(tool_name: str, lang: str = DEFAULT_LANG) -> str:
    """Localized 'tool is running…' label, with a generic fallback."""
    key = TOOL_STATUS.get(tool_name)
    return t(key, lang) if key else f"⚙️ {tool_name}…"
