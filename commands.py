"""
commands.py — Static prefix (!cmd) + Discord Slash (/cmd) hybrid command handlers.
Auth: OWNER_ID only.

All commands from telegram-ai-chatbot (plus !kick):
  !start, !help, !reset, !sysreset, !model (!setmodel), !plugins, !status,
  !topic, !lang, !thinking, !grounding,
  !del, !pin, !ban, !unban, !kick, !mute, !unmute,
  !addadmin, !rmadmin, !warn, !warns, !resetwarns,
  !feed, !cancel,
  !setgroup (!setchannel), !monitor, !proxy, !tomtat, !aictx, !encstatus,
  !purge, !purgeuser
"""

import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord.ext import commands

import config
import crypto
import db
import group_context
import monitor_proxy
import purge as _purge
import state
import utils
from config import (
    DEFAULT_LANG, DEFAULT_MODEL, DEFAULT_THINKING_LEVEL, ENABLE_FOLLOWUP,
    ENABLE_GROUNDING, ENABLE_PLUGINS, GEMINI_KEYS, MODELS, OWNER_ID,
)
from handlers import _MODEL_LABELS, channel_conv_id
from i18n import SUPPORTED, lang_list_str, lang_name, t
from tools_web import get_search_engine_status

logger = logging.getLogger(__name__)

_DISCORD_MAX_TIMEOUT_SECS = 28 * 86400   # 28 days hard cap on Discord


# ─────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────

def _get_conv_id(ctx: commands.Context) -> str:
    return channel_conv_id(ctx.channel, ctx.author.id)


def _lang(ctx: commands.Context) -> str:
    return state.get_cfg(_get_conv_id(ctx)).get("lang", DEFAULT_LANG)


async def _check_owner(ctx: commands.Context) -> bool:
    if ctx.author.id == OWNER_ID:
        return True
    if ctx.interaction is not None:
        try:
            await ctx.reply(t("toast.owner_only", _lang(ctx)), ephemeral=True)
        except Exception:
            pass
    return False


async def _reply(ctx: commands.Context, text: str, **kwargs):
    chunks = utils.split_message(text)
    if not chunks:
        return
    if len(chunks) == 1:
        return await ctx.reply(chunks[0], mention_author=False, **kwargs)
    first = await ctx.reply(chunks[0], mention_author=False)
    for i, ch in enumerate(chunks[1:], 1):
        kw = kwargs if i == len(chunks) - 1 else {}
        await ctx.channel.send(ch, **kw)
    return first


async def _delete_invoking(ctx: commands.Context) -> None:
    if ctx.interaction is None and ctx.message:
        try:
            await ctx.message.delete()
        except Exception:
            pass


def _split_args(args: Optional[str]) -> list[str]:
    return (args or "").strip().split()


def _parse_duration(s: str) -> Optional[int]:
    """
    Parse duration string → seconds.
    Units: s=sec  m=min  h=hour  d=day  w=week  mo=month  y=year
    """
    UNITS = {
        "s":  1,
        "m":  60,
        "h":  3600,
        "d":  86400,
        "w":  604800,
        "mo": 2592000,
        "y":  31536000,
    }
    total = 0
    for num, unit in re.findall(r"(\d+)\s*(mo|[smhdwy])", s.lower()):
        total += int(num) * UNITS.get(unit, 0)
    return total if total > 0 else None


def _fmt_duration(secs: int) -> str:
    if secs <= 0:       return "∞"
    if secs < 60:       return f"{secs}s"
    if secs < 3600:     return f"{secs // 60}m"
    if secs < 86400:    return f"{secs // 3600}h"
    if secs < 604800:   return f"{secs // 86400}d"
    if secs < 2592000:  return f"{secs // 604800}w"
    if secs < 31536000: return f"{secs // 2592000}mo"
    return f"{secs // 31536000}y"


async def _get_replied_message(ctx: commands.Context) -> Optional[discord.Message]:
    msg = ctx.message
    if not msg or not msg.reference:
        return None
    if isinstance(msg.reference.resolved, discord.Message):
        return msg.reference.resolved
    if msg.reference.cached_message is not None:
        return msg.reference.cached_message
    if msg.reference.message_id:
        try:
            return await ctx.channel.fetch_message(msg.reference.message_id)
        except Exception:
            return None
    return None


async def _resolve_target(ctx: commands.Context,
                          args: list[str]) -> tuple[Optional[int], list[str]]:
    """
    Extract user_id from:
      1. Replied-to message's author (prefix command with reply)
      2. First arg as <@id>, numeric ID, @username, or guild member name
    Returns (user_id, remaining_args).
    """
    rep = await _get_replied_message(ctx)
    if rep is not None and rep.author:
        return rep.author.id, args

    if args:
        uid = utils.parse_uid(args[0])
        if uid:
            return uid, args[1:]

        handle = args[0].strip().lstrip("@")
        handle_lc = handle.lower()
        if ctx.guild:
            for mem in ctx.guild.members:
                if mem.name.lower() == handle_lc or mem.display_name.lower() == handle_lc:
                    state.remember_user(mem.id, mem.name, mem.display_name)
                    return mem.id, args[1:]

        known_id = state.lookup_user_id(handle)
        if known_id:
            return known_id, args[1:]

        if ctx.guild:
            try:
                queried = await ctx.guild.query_members(query=handle, limit=5)
                for mem in queried:
                    state.remember_user(mem.id, mem.name, mem.display_name)
                    if mem.name.lower() == handle_lc or mem.display_name.lower() == handle_lc:
                        return mem.id, args[1:]
                if len(queried) == 1:
                    return queried[0].id, args[1:]
            except Exception:
                pass

    return None, args


async def _get_member(guild: discord.Guild, uid: int) -> Optional[discord.Member]:
    mem = guild.get_member(uid)
    if mem is not None:
        return mem
    try:
        return await guild.fetch_member(uid)
    except Exception:
        return None


async def _flash(channel, text: str, secs: int = 4) -> None:
    try:
        m = await channel.send(text)
        await asyncio.sleep(secs)
        await m.delete()
    except Exception:
        pass


def _feed_view(entry: state.FeedEntry) -> discord.ui.View:
    cid = entry.chat_id
    mid = entry.msg_id
    uid = entry.user_id
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label="Reply", emoji="↩️", style=discord.ButtonStyle.primary,   custom_id=f"fd:rep:{cid}:{mid}",  row=0))
    view.add_item(discord.ui.Button(label="Del",   emoji="🗑️", style=discord.ButtonStyle.secondary, custom_id=f"fd:del:{cid}:{mid}",  row=0))
    view.add_item(discord.ui.Button(label="Pin",   emoji="📌", style=discord.ButtonStyle.secondary, custom_id=f"fd:pin:{cid}:{mid}",  row=0))
    view.add_item(discord.ui.Button(label="Warn",  emoji="⚠️", style=discord.ButtonStyle.secondary, custom_id=f"fd:warn:{cid}:{uid}", row=1))
    view.add_item(discord.ui.Button(label="Mute",  emoji="🔇", style=discord.ButtonStyle.secondary, custom_id=f"fd:mute:{cid}:{uid}", row=1))
    view.add_item(discord.ui.Button(label="Ban",   emoji="🚫", style=discord.ButtonStyle.danger,    custom_id=f"fd:ban:{cid}:{uid}",  row=1))
    return view


# Permission flags for !addadmin
_PERM_FLAGS = {
    "del":      "manage_messages",
    "delete":   "manage_messages",
    "pin":      "manage_messages",
    "inv":      "create_instant_invite",
    "invite":   "create_instant_invite",
    "restrict": "ban_members",
    "topics":   "manage_threads",
    "promote":  "manage_roles",
    "info":     "manage_channels",
    "video":    "mute_members",
}

_DEFAULT_MOD_PERMS = {
    "manage_messages":       True,
    "create_instant_invite": True,
    "manage_threads":        True,
    "mute_members":          True,
}


# ─────────────────────────────────────────────────────────────
# Command registration
# ─────────────────────────────────────────────────────────────

def register_commands(bot: commands.Bot) -> None:
    """Register all owner-only hybrid commands (!cmd & /cmd) on the Discord bot."""

    @bot.hybrid_command(name="start", description="Bot introduction")
    async def cmd_start(ctx: commands.Context):
        if not await _check_owner(ctx):
            return
        await _reply(ctx, t("start", _lang(ctx)))

    @bot.hybrid_command(name="help", description="Show all available commands")
    async def cmd_help(ctx: commands.Context):
        if not await _check_owner(ctx):
            return
        lang = _lang(ctx)
        model_lines = "\n".join(
            f"• `{m}`" + ("  ✅" if m == DEFAULT_MODEL else "")
            for m in MODELS
        )
        lines = [
            t("help.title", lang), "",
            f"**{t('help.mod', lang)}**",
            t("help.del",            lang),
            t("help.pin",            lang),
            t("help.ban",            lang),
            t("help.unban",          lang),
            t("help.kick",           lang),
            t("help.mute",           lang),
            t("help.unmute",         lang),
            t("help.addadmin",       lang),
            t("help.addadmin.flags", lang),
            t("help.rmadmin",        lang),
            t("help.warn",           lang),
            t("help.warns",          lang),
            t("help.resetwarns",     lang),
            t("help.feed",           lang),
            "",
            f"**{t('help.ai', lang)}**",
            t("help.reset",          lang),
            t("help.sysreset",       lang),
            t("help.model",          lang),
            t("help.plugins",        lang),
            t("help.topic",          lang),
            t("help.status",         lang),
            t("help.lang",           lang),
            "",
            "**📡 Monitor, Proxy & Ngữ cảnh**" if lang == "vi" else "**📡 Monitor, Proxy & Context**",
            ("• `!setgroup <id|here>` — Đặt kênh đích quan sát / relay" if lang == "vi" else "• `!setgroup <id|here>` — Set target channel for monitor / relay"),
            ("• `!monitor [on|off|dm on|off]` — Giám sát tin kênh thời gian thực về DM" if lang == "vi" else "• `!monitor [on|off|dm on|off]` — Real-time channel monitor pushed to DM"),
            ("• `!proxy [on|off]` — Bật/tắt relay 2 chiều DM ⇄ kênh" if lang == "vi" else "• `!proxy [on|off]` — 2-way DM ⇄ channel relay mode"),
            ("• `!purge` (reply) · `!purge <n>` · `!purgeuser` — Xóa tin hàng loạt" if lang == "vi" else "• `!purge` (reply) · `!purge <n>` · `!purgeuser` — Bulk delete messages"),
            ("• `!tomtat [n]` — Tóm tắt diễn biến kênh bằng AI Gemini" if lang == "vi" else "• `!tomtat [n]` — Summarize channel discussion with Gemini"),
            ("• `!aictx [n|chars n|log on|off|clear]` — Cấu hình bối cảnh kênh gửi AI" if lang == "vi" else "• `!aictx [n|chars n|log on|off|clear]` — Configure channel context size / clear"),
            ("• `!encstatus` — Kiểm tra trạng thái mã hóa Fernet" if lang == "vi" else "• `!encstatus` — Check Fernet cryptography encryption status"),
            ("• `!thinking [low|medium|high]` — Mức độ suy luận Gemini" if lang == "vi" else "• `!thinking [low|medium|high]` — Gemini thinking level"),
            ("• `!grounding [on|off|src on|off]` — Bật/tắt Google Search Grounding" if lang == "vi" else "• `!grounding [on|off|src on|off]` — Toggle Google Search Grounding"),
            "",
            f"**{t('help.models.title', lang)}**\n{model_lines}",
        ]
        await _reply(ctx, "\n".join(lines))

    # ── !del ──────────────────────────────────────────────────
    @bot.hybrid_command(name="del", description="Delete a message (reply or ID)")
    async def cmd_del(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        parts = _split_args(args)
        rep = await _get_replied_message(ctx)

        if rep is not None:
            target_id = rep.id
        elif parts and parts[0].isdigit():
            target_id = int(parts[0])
        else:
            await _reply(ctx, t("need.reply", _lang(ctx)))
            return

        try:
            await ctx.channel.get_partial_message(target_id).delete()
            if ctx.interaction is not None:
                await ctx.reply(t("toast.deleted", _lang(ctx)), ephemeral=True)
            else:
                await _delete_invoking(ctx)
        except Exception as e:
            await _reply(ctx, t("del.fail", _lang(ctx), err=e))

    # ── !pin ──────────────────────────────────────────────────
    @bot.hybrid_command(name="pin", description="Pin the replied message or message ID")
    async def cmd_pin(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        parts = _split_args(args)
        rep = await _get_replied_message(ctx)

        target_msg = rep
        if target_msg is None and parts and parts[0].isdigit():
            try:
                target_msg = await ctx.channel.fetch_message(int(parts[0]))
            except Exception as e:
                await _reply(ctx, t("pin.fail", _lang(ctx), err=e))
                return

        if target_msg is None:
            await _reply(ctx, t("need.reply.pin", _lang(ctx)))
            return

        try:
            await target_msg.pin(reason="Owner command")
            if ctx.interaction is not None:
                await ctx.reply(t("toast.pinned", _lang(ctx)), ephemeral=True)
            else:
                await _delete_invoking(ctx)
        except Exception as e:
            await _reply(ctx, t("pin.fail", _lang(ctx), err=e))

    # ── !ban / !unban / !kick ─────────────────────────────────
    @bot.hybrid_command(name="ban", description="Ban a user from the server")
    async def cmd_ban(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.guild is None:
            await _reply(ctx, t("need.guild", _lang(ctx)))
            return
        uid, rest = await _resolve_target(ctx, _split_args(args))
        if not uid:
            await _reply(ctx, t("need.target", _lang(ctx)))
            return
        reason = " ".join(rest) if rest else ""
        try:
            await ctx.guild.ban(discord.Object(id=uid), reason=reason or "Owner command")
            lang = _lang(ctx)
            text = t("ban.done", lang, uid=uid)
            if reason:
                text += t("ban.reason", lang, reason=reason)
            await _reply(ctx, text)
        except Exception as e:
            await _reply(ctx, t("ban.fail", _lang(ctx), err=e))

    @bot.hybrid_command(name="unban", description="Unban a user from the server")
    async def cmd_unban(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.guild is None:
            await _reply(ctx, t("need.guild", _lang(ctx)))
            return
        uid, _ = await _resolve_target(ctx, _split_args(args))
        if not uid:
            await _reply(ctx, t("need.target", _lang(ctx)))
            return
        try:
            await ctx.guild.unban(discord.Object(id=uid), reason="Owner command")
            await _reply(ctx, t("unban.done", _lang(ctx), uid=uid))
        except Exception as e:
            await _reply(ctx, t("unban.fail", _lang(ctx), err=e))

    @bot.hybrid_command(name="kick", description="Kick a user from the server")
    async def cmd_kick(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.guild is None:
            await _reply(ctx, t("need.guild", _lang(ctx)))
            return
        uid, rest = await _resolve_target(ctx, _split_args(args))
        if not uid:
            await _reply(ctx, t("need.target", _lang(ctx)))
            return
        member = await _get_member(ctx.guild, uid)
        if member is None:
            await _reply(ctx, t("tools.user_info_not_found", _lang(ctx), uid=uid))
            return
        reason = " ".join(rest) if rest else ""
        try:
            await member.kick(reason=reason or "Owner command")
            lang = _lang(ctx)
            text = t("kick.done", lang, uid=uid)
            if reason:
                text += t("kick.reason", lang, reason=reason)
            await _reply(ctx, text)
        except Exception as e:
            await _reply(ctx, t("kick.fail", _lang(ctx), err=e))

    # ── !mute / !unmute ───────────────────────────────────────
    @bot.hybrid_command(name="mute", description="Timeout a user (e.g. @user 10m, 2h, 1d)")
    async def cmd_mute(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.guild is None:
            await _reply(ctx, t("need.guild", _lang(ctx)))
            return
        uid, rest = await _resolve_target(ctx, _split_args(args))
        if not uid:
            await _reply(ctx, t("mute.usage", _lang(ctx)))
            return
        member = await _get_member(ctx.guild, uid)
        if member is None:
            await _reply(ctx, t("tools.user_info_not_found", _lang(ctx), uid=uid))
            return

        dur_str = " ".join(rest)
        secs = _parse_duration(dur_str) if dur_str else 0
        capped = False
        if not secs or secs > _DISCORD_MAX_TIMEOUT_SECS:
            secs = _DISCORD_MAX_TIMEOUT_SECS
            capped = True

        until = datetime.now(tz=timezone.utc) + timedelta(seconds=secs)
        try:
            await member.timeout(until, reason="Owner command")
            lang = _lang(ctx)
            dur_label = t("mute.max28d", lang) if capped else _fmt_duration(secs)
            await _reply(ctx, t("mute.done", lang, uid=uid, dur=dur_label))
        except Exception as e:
            await _reply(ctx, t("mute.fail", _lang(ctx), err=e))

    @bot.hybrid_command(name="unmute", description="Remove timeout from a user")
    async def cmd_unmute(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.guild is None:
            await _reply(ctx, t("need.guild", _lang(ctx)))
            return
        uid, _ = await _resolve_target(ctx, _split_args(args))
        if not uid:
            await _reply(ctx, t("need.target", _lang(ctx)))
            return
        member = await _get_member(ctx.guild, uid)
        if member is None:
            await _reply(ctx, t("tools.user_info_not_found", _lang(ctx), uid=uid))
            return
        try:
            await member.timeout(None, reason="Owner command")
            await _reply(ctx, t("unmute.done", _lang(ctx), uid=uid))
        except Exception as e:
            await _reply(ctx, t("unmute.fail", _lang(ctx), err=e))

    # ── !addadmin / !rmadmin ──────────────────────────────────
    @bot.hybrid_command(name="addadmin", description="Grant admin/moderator role to a user")
    async def cmd_addadmin(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.guild is None:
            await _reply(ctx, t("need.guild", _lang(ctx)))
            return
        uid, rest = await _resolve_target(ctx, _split_args(args))
        if not uid:
            await _reply(ctx, t("addadmin.usage", _lang(ctx)))
            return
        member = await _get_member(ctx.guild, uid)
        if member is None:
            await _reply(ctx, t("tools.user_info_not_found", _lang(ctx), uid=uid))
            return

        title = ""
        has_flags = False
        use_full = False
        explicit: set[str] = set()

        for token in rest:
            tok = token.lower()
            if tok.startswith("title:"):
                title = token[6:][:32]
            elif tok == "full":
                has_flags = True
                use_full = True
            elif tok in _PERM_FLAGS:
                has_flags = True
                explicit.add(_PERM_FLAGS[tok])
                if tok == "restrict":
                    explicit.update(("kick_members", "moderate_members"))

        if use_full:
            perm_dict = {"administrator": True}
        elif has_flags:
            perm_dict = {f: True for f in explicit}
        else:
            perm_dict = dict(_DEFAULT_MOD_PERMS)

        role_name = title or ("Admin" if use_full else "Moderator")
        try:
            role = discord.utils.get(ctx.guild.roles, name=role_name)
            if role is None:
                role = await ctx.guild.create_role(
                    name=role_name,
                    permissions=discord.Permissions(**perm_dict),
                    reason="Owner !addadmin command",
                )
            await member.add_roles(role, reason="Owner !addadmin command")
            lang = _lang(ctx)
            perms_str = ", ".join(f"`{k}`" for k in perm_dict)
            text = t("addadmin.done", lang, uid=uid, role=role.name)
            if perms_str:
                text += t("addadmin.perms", lang, perms=perms_str)
            await _reply(ctx, text)
        except Exception as e:
            await _reply(ctx, t("addadmin.fail", _lang(ctx), err=e))

    @bot.hybrid_command(name="rmadmin", description="Remove admin/moderator roles from a user")
    async def cmd_rmadmin(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.guild is None:
            await _reply(ctx, t("need.guild", _lang(ctx)))
            return
        uid, _ = await _resolve_target(ctx, _split_args(args))
        if not uid:
            await _reply(ctx, t("need.target", _lang(ctx)))
            return
        member = await _get_member(ctx.guild, uid)
        if member is None:
            await _reply(ctx, t("tools.user_info_not_found", _lang(ctx), uid=uid))
            return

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
            await _reply(ctx, t("rmadmin.none", _lang(ctx), uid=uid))
            return
        try:
            await member.remove_roles(*to_remove, reason="Owner !rmadmin command")
            names = ", ".join(f"**{r.name}**" for r in to_remove)
            await _reply(ctx, t("rmadmin.done", _lang(ctx), uid=uid, roles=names))
        except Exception as e:
            await _reply(ctx, t("rmadmin.fail", _lang(ctx), err=e))

    # ── !warn / !warns / !resetwarns ──────────────────────────
    @bot.hybrid_command(name="warn", description="Warn a user (auto-ban at max warns)")
    async def cmd_warn(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.guild is None:
            await _reply(ctx, t("need.guild", _lang(ctx)))
            return
        uid, rest = await _resolve_target(ctx, _split_args(args))
        if not uid:
            await _reply(ctx, t("need.target", _lang(ctx)))
            return

        reason = " ".join(rest) if rest else ""
        scope_id = ctx.guild.id
        count = state.warn_add(scope_id, uid)
        max_w = state.get_max_warns()

        lang = _lang(ctx)
        text = t("warn.added", lang, uid=uid, count=count, max=max_w)
        if reason:
            text += t("warn.reason", lang, reason=reason)

        if count >= max_w:
            try:
                await ctx.guild.ban(discord.Object(id=uid), reason=f"Auto-ban ({max_w} warnings)")
                state.warn_reset(scope_id, uid)
                text += t("warn.banned", lang, max=max_w)
            except Exception as e:
                text += t("warn.ban_fail", lang, err=e)

        await _reply(ctx, text)

    @bot.hybrid_command(name="warns", description="View warn count for a user or the whole server")
    async def cmd_warns(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.guild is None:
            await _reply(ctx, t("need.guild", _lang(ctx)))
            return
        parts = _split_args(args)
        scope_id = ctx.guild.id
        rep = await _get_replied_message(ctx)

        if parts or rep is not None:
            uid, _ = await _resolve_target(ctx, parts)
            if uid:
                count = state.warn_get(scope_id, uid)
                max_w = state.get_max_warns()
                await _reply(ctx, t("warns.single", _lang(ctx), uid=uid, count=count, max=max_w))
                return

        all_warns = state.warn_get_all(scope_id)
        if not all_warns:
            await _reply(ctx, t("warns.none", _lang(ctx)))
            return
        max_w = state.get_max_warns()
        lang = _lang(ctx)
        lines = [t("warns.title", lang, max=max_w)]
        for uid, cnt in sorted(all_warns.items(), key=lambda x: -x[1]):
            lines.append(f"• <@{uid}> (`{uid}`): **{cnt}/{max_w}**")
        await _reply(ctx, "\n".join(lines))

    @bot.hybrid_command(name="resetwarns", description="Reset all warnings for a user")
    async def cmd_resetwarns(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.guild is None:
            await _reply(ctx, t("need.guild", _lang(ctx)))
            return
        uid, _ = await _resolve_target(ctx, _split_args(args))
        if not uid:
            await _reply(ctx, t("need.target", _lang(ctx)))
            return
        state.warn_reset(ctx.guild.id, uid)
        await _reply(ctx, t("resetwarns.done", _lang(ctx), uid=uid))

    # ── !cancel / !feed ───────────────────────────────────────
    @bot.hybrid_command(name="cancel", description="Cancel a pending feed reply prompt")
    async def cmd_cancel(ctx: commands.Context):
        if not await _check_owner(ctx):
            return
        removed = [
            k for k in list(state.pending_feed_replies.keys())
            if k[0] == ctx.channel.id
        ]
        for k in removed:
            state.pending_feed_replies.pop(k, None)
        await _reply(ctx, t("cancel.done" if removed else "cancel.none", _lang(ctx)))

    @bot.hybrid_command(name="feed", description="Show recent channel messages with moderation buttons")
    async def cmd_feed(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.interaction is not None:
            await ctx.defer()

        lang = _lang(ctx)
        parts = _split_args(args)
        is_private = isinstance(ctx.channel, discord.DMChannel)

        target_chat_id: Optional[int] = None
        if not is_private:
            target_chat_id = ctx.channel.id
        else:
            if parts:
                cand = utils.parse_channel_id(parts[0])
                # Discord snowflake IDs are >= 10^15; small numbers are message counts!
                if cand and cand > 1_000_000:
                    target_chat_id = cand
                    parts = parts[1:]
            if target_chat_id is None:
                available = state.feed_list_chats()
                if len(available) == 1:
                    target_chat_id = available[0]
                elif len(available) > 1:
                    ids_fmt = "\n".join(f"• <#{cid}> (`{cid}`)" for cid in available)
                    await _reply(ctx, t("feed.multi_group", lang, ids=ids_fmt))
                    return
                else:
                    await _reply(ctx, t("feed.no_data", lang))
                    return

        n = int(parts[0]) if (parts and parts[0].isdigit()) else 5
        entries = state.feed_get(target_chat_id, n)
        buf_sz  = state.feed_size(target_chat_id)

        if not entries:
            await _reply(ctx, t("feed.empty.group", lang, chat_id=target_chat_id))
            return

        await _reply(ctx, t("feed.header.group", lang, n=len(entries), chat_id=target_chat_id, buf=buf_sz))

        for e in entries:
            date_str     = e.date.astimezone(group_context.VN_TZ).strftime("%Y-%m-%d %H:%M")
            uhandle      = f" (@{e.username.lstrip('@')})" if e.username else ""
            text_preview = e.text[:300] + ("…" if len(e.text) > 300 else "")
            embed = discord.Embed(
                title=f"📨 #{e.msg_id} | {date_str}",
                description=text_preview,
                color=discord.Color.blurple(),
            )
            embed.set_footer(text=f"👤 {e.user_name}{uhandle} · ID {e.user_id}")
            view = _feed_view(e)
            try:
                await ctx.channel.send(embed=embed, view=view)
            except Exception as exc:
                logger.error("feed send entry: %s", exc)
            finally:
                view.stop()

    # ── !reset / !sysreset ────────────────────────────────────
    @bot.hybrid_command(name="reset", description="Clear conversation history for this channel/DM")
    async def cmd_reset(ctx: commands.Context):
        if not await _check_owner(ctx):
            return
        state.clear(_get_conv_id(ctx))
        await _reply(ctx, t("reset.done", _lang(ctx)))

    @bot.hybrid_command(name="sysreset", description="Clear ALL conversation history across all channels")
    async def cmd_sysreset(ctx: commands.Context):
        if not await _check_owner(ctx):
            return
        state.clear_all()
        await _reply(ctx, t("sysreset.done", _lang(ctx)))

    # ── !model (!setmodel) ────────────────────────────────────
    @bot.hybrid_command(name="model", aliases=["setmodel"], description="View or switch Gemini AI model")
    async def cmd_model(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        cid       = _get_conv_id(ctx)
        cfg       = state.get_cfg(cid)
        current   = cfg.get("model", DEFAULT_MODEL)
        last_used = cfg.get("last_used_model")
        parts     = _split_args(args)

        if parts and parts[0] in MODELS:
            state.set_cfg(cid, model=parts[0], last_used_model=None)
            await _reply(ctx, t("model.switched", _lang(ctx), label=_MODEL_LABELS.get(parts[0], parts[0])))
            return

        lang = _lang(ctx)
        view = discord.ui.View(timeout=None)
        per_row = 3 if len(MODELS) <= 15 else 5
        for idx, m in enumerate(MODELS[:25]):
            prefix = "✅ " if m == current else ("⚡ " if m == last_used else "")
            style = discord.ButtonStyle.success if m == current else (
                discord.ButtonStyle.primary if m == last_used else discord.ButtonStyle.secondary
            )
            view.add_item(discord.ui.Button(
                label=(prefix + _MODEL_LABELS.get(m, m))[:80],
                style=style,
                custom_id=f"setmodel:{m}",
                row=idx // per_row,
            ))

        header = t("model.current", lang, model=current)
        if last_used and last_used != current:
            header += "\n\n" + t(
                "model.fallback_note", lang,
                configured=_MODEL_LABELS.get(current, current),
                actual=_MODEL_LABELS.get(last_used, last_used),
            )
        try:
            await ctx.reply(header, view=view, mention_author=False)
        finally:
            view.stop()

    # ── !plugins ──────────────────────────────────────────────
    @bot.hybrid_command(name="plugins", description="Enable or disable AI tools/plugins")
    async def cmd_plugins(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        cid   = _get_conv_id(ctx)
        cfg   = state.get_cfg(cid)
        cur   = cfg.get("plugins", ENABLE_PLUGINS)
        parts = _split_args(args)
        if not parts:
            lang = _lang(ctx)
            state_str = t("plugins.enabled" if cur else "plugins.disabled", lang)
            await _reply(ctx, t("plugins.status", lang, state=state_str))
            return
        val = parts[0].lower()
        if val in ("on", "1", "true", "bật"):
            state.set_cfg(cid, plugins=True)
            await _reply(ctx, t("plugins.on", _lang(ctx)))
        elif val in ("off", "0", "false", "tắt"):
            state.set_cfg(cid, plugins=False)
            await _reply(ctx, t("plugins.off", _lang(ctx)))
        else:
            await _reply(ctx, t("plugins.usage", _lang(ctx)))

    # ── !status ───────────────────────────────────────────────
    @bot.hybrid_command(name="status", description="Show full bot, AI, search, and DB status")
    async def cmd_status(ctx: commands.Context):
        if not await _check_owner(ctx):
            return
        if ctx.interaction is not None:
            await ctx.defer()

        cid       = _get_conv_id(ctx)
        cfg       = state.get_cfg(cid)
        hist      = state.get_history(cid)
        parent_id = ctx.channel.parent_id if isinstance(ctx.channel, discord.Thread) and ctx.channel.parent_id else ctx.channel.id
        tm        = state.topic_mode(parent_id)
        model     = cfg.get("model", DEFAULT_MODEL)
        label     = _MODEL_LABELS.get(model, model)
        lang      = _lang(ctx)
        last_used = cfg.get("last_used_model")

        if last_used and last_used != model:
            model_line = t(
                "status.model_fallback", lang,
                actual=_MODEL_LABELS.get(last_used, last_used), configured=label,
            )
        else:
            model_line = f"{t('status.model', lang)}  : **{label}**"

        db_info = await db.stats()
        if db_info.get("ready"):
            cr, mr = db_info["conv_rows"], db_info["max_conv_rows"]
            pct    = int(cr / mr * 100) if mr else 0
            bar    = "█" * (pct // 10) + "░" * (10 - pct // 10)
            db_line = t("status.db.ok", lang, rows=cr, max_rows=mr, pct=pct, bar=bar)
        elif "error" in db_info:
            db_line = t("status.db.err", lang, err=db_info["error"][:60])
        else:
            db_line = t("status.db.off", lang)

        if not isinstance(ctx.channel, discord.DMChannel):
            feed_count = state.feed_size(ctx.channel.id)
        else:
            feed_count = sum(state.feed_size(c) for c in state.feed_list_chats())

        plug_icon   = "✅" if cfg.get("plugins", ENABLE_PLUGINS) else "❌"
        follow_icon = "✅" if ENABLE_FOLLOWUP else "❌"
        topic_icon  = "✅" if tm else "❌"
        msgs_str    = t("status.msgs", lang, n=len(hist))

        key_count  = len(GEMINI_KEYS)
        key_line   = f"🔑 API Key  : **{key_count}** key{'s' if key_count != 1 else ''}"
        latency_ms = round(bot.latency * 1000, 1)
        ws_line    = f"🌐 Gateway  : ✅ `{latency_ms} ms` · **{len(bot.guilds)}** server(s)"

        se = get_search_engine_status()
        if se["tavily_configured"]:
            if se["ok"] is True:
                se_line = f"🔍 Search   : ✅ Tavily (last: `{se['detail'][:60]}`)"
            elif se["ok"] is False:
                se_line = f"🔍 Search   : ⚠️ Tavily lỗi, fallback DDG (last: `{se['detail'][:80]}`)"
            else:
                se_line = "🔍 Search   : ✅ Tavily configured (no calls yet)"
        else:
            se_line = "🔍 Search   : ⚠️ DuckDuckGo only — missing env: `TAVILY_API_KEY`"

        kn = state.known_user_count()
        persist_icon = "✅ DB" if db_info.get("ready") else "⚠️ RAM only"
        uid_line = f"🗂 Users    : **{kn}** known ({persist_icon})"

        thinking_val  = cfg.get("thinking", DEFAULT_THINKING_LEVEL).upper()
        grounding_val = "✅" if cfg.get("grounding", ENABLE_GROUNDING) else "❌"

        tgt = monitor_proxy.get_target_group_id()
        tgt_str = f"<#{tgt}> (`{tgt}`)" if tgt else ("Chưa đặt" if lang == "vi" else "Not set")
        mon_icon   = "✅ ON" if monitor_proxy.is_monitor_on() else "❌ OFF"
        proxy_icon = "✅ ON" if monitor_proxy.is_proxy_on() else "❌ OFF"
        enc_icon   = "🛡️ Fernet" if crypto.is_crypto_active() else "⚠️ Plain"

        await _reply(
            ctx,
            f"{t('status.title', lang)}\n\n"
            f"{t('status.conv', lang)}   : `{cid}`\n"
            f"{t('status.history', lang)}: {msgs_str}\n"
            f"{model_line}\n"
            f"🧠 Thinking  : **{thinking_val}**\n"
            f"🌐 Grounding : {grounding_val}\n"
            f"🎯 Target CH : {tgt_str}\n"
            f"👁️ Monitor   : {mon_icon}\n"
            f"📡 Proxy     : {proxy_icon}\n"
            f"🔐 Security  : {enc_icon}\n"
            f"{key_line}\n"
            f"{ws_line}\n"
            f"{se_line}\n"
            f"{uid_line}\n"
            f"{t('status.plugins', lang)}: {plug_icon}\n"
            f"{t('status.followup', lang)}: {follow_icon}\n"
            f"{t('status.topic', lang)}: {topic_icon}\n"
            f"{t('status.feed', lang)}: {feed_count} {t('status.msgs_unit', lang)}"
            f"{db_line}",
        )

    # ── !thinking ─────────────────────────────────────────────
    @bot.hybrid_command(name="thinking", description="Set Gemini reasoning/thinking level (low|medium|high)")
    async def cmd_thinking(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        cid   = _get_conv_id(ctx)
        cfg   = state.get_cfg(cid)
        cur   = cfg.get("thinking", DEFAULT_THINKING_LEVEL)
        parts = _split_args(args)
        lang  = _lang(ctx)

        if not parts:
            view = discord.ui.View(timeout=None)
            for lvl, label in (("low", "Low"), ("medium", "Medium"), ("high", "High")):
                view.add_item(discord.ui.Button(
                    label=("✅ " if cur == lvl else "") + label,
                    style=discord.ButtonStyle.success if cur == lvl else discord.ButtonStyle.secondary,
                    custom_id=f"thinking:{lvl}",
                    row=0,
                ))
            msg_text = (
                f"🧠 **Gemini Thinking Level**\n\n"
                f"Hiện tại: **{cur.upper()}**\n"
                f"• **Low**: Nhanh nhất, tiết kiệm token (budget=0 cho Gemini 2.5)\n"
                f"• **Medium**: Cân bằng, suy luận vừa phải (mặc định)\n"
                f"• **High**: Suy luận sâu tối đa cho bài toán phức tạp\n\n"
                f"Chọn mức suy luận bên dưới:"
                if lang == "vi" else
                f"🧠 **Gemini Thinking Level**\n\n"
                f"Current: **{cur.upper()}**\n"
                f"• **Low**: Fastest, lowest token usage (budget=0 on 2.5)\n"
                f"• **Medium**: Balanced reasoning depth (default)\n"
                f"• **High**: Deep reasoning for complex math / code\n\n"
                f"Select reasoning level below:"
            )
            try:
                await ctx.reply(msg_text, view=view, mention_author=False)
            finally:
                view.stop()
            return

        choice = parts[0].lower()
        if choice in ("low", "thấp"):
            state.set_cfg(cid, thinking="low")
            await _reply(ctx, "🧠 Thinking level: **LOW**" if lang != "vi" else "🧠 Mức độ suy luận: **THẤP (LOW)**")
        elif choice in ("medium", "med", "vừa", "trung"):
            state.set_cfg(cid, thinking="medium")
            await _reply(ctx, "🧠 Thinking level: **MEDIUM**" if lang != "vi" else "🧠 Mức độ suy luận: **TRUNG BÌNH (MEDIUM)**")
        elif choice in ("high", "cao"):
            state.set_cfg(cid, thinking="high")
            await _reply(ctx, "🧠 Thinking level: **HIGH**" if lang != "vi" else "🧠 Mức độ suy luận: **CAO (HIGH)**")
        else:
            await _reply(ctx, "Usage: `!thinking low|medium|high`")

    # ── !grounding ────────────────────────────────────────────
    @bot.hybrid_command(name="grounding", description="Toggle Google Search Grounding (on|off|src on|off)")
    async def cmd_grounding(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        cid   = _get_conv_id(ctx)
        cfg   = state.get_cfg(cid)
        cur   = cfg.get("grounding", ENABLE_GROUNDING)
        parts = _split_args(args)
        lang  = _lang(ctx)

        if not parts:
            state_str = ("BẬT" if cur else "TẮT") if lang == "vi" else ("ON" if cur else "OFF")
            src_str   = ("BẬT" if cfg.get("grounding_sources") else "TẮT") if lang == "vi" else ("ON" if cfg.get("grounding_sources") else "OFF")
            await _reply(
                ctx,
                f"🌐 Google Search Grounding: **{state_str}**\nNguồn trích dẫn: **{src_str}**\nDùng: `!grounding on|off` · `!grounding src on|off`"
                if lang == "vi" else
                f"🌐 Google Search Grounding: **{state_str}**\nShow sources: **{src_str}**\nUsage: `!grounding on|off` · `!grounding src on|off`",
            )
            return

        sub = parts[0].lower()
        if sub in ("src", "sources", "nguon", "nguồn"):
            val = parts[1].lower() if len(parts) > 1 else ""
            if val in ("on", "1", "true", "bật"):
                state.set_cfg(cid, grounding_sources=True)
                await _reply(ctx, "📎 Đã BẬT hiển thị nguồn." if lang == "vi" else "📎 Sources display: **ON**.")
            elif val in ("off", "0", "false", "tắt"):
                state.set_cfg(cid, grounding_sources=False)
                await _reply(ctx, "📎 Đã TẮT hiển thị nguồn." if lang == "vi" else "📎 Sources display: **OFF**.")
            else:
                await _reply(ctx, "Usage: `!grounding src on|off`")
        elif sub in ("on", "1", "true", "bật"):
            state.set_cfg(cid, grounding=True)
            await _reply(ctx, "🌐 Google Search Grounding: **ON**" if lang != "vi" else "🌐 Đã **BẬT** Google Search Grounding.")
        elif sub in ("off", "0", "false", "tắt"):
            state.set_cfg(cid, grounding=False)
            await _reply(ctx, "🌐 Google Search Grounding: **OFF**" if lang != "vi" else "🌐 Đã **TẮT** Google Search Grounding.")
        else:
            await _reply(ctx, "Usage: `!grounding on|off` · `!grounding src on|off`")

    # ── !topic ────────────────────────────────────────────────
    @bot.hybrid_command(name="topic", description="Toggle thread isolation mode for this channel")
    async def cmd_topic(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if isinstance(ctx.channel, discord.DMChannel):
            await _reply(ctx, t("topic.group_only", _lang(ctx)))
            return
        parent_id = ctx.channel.parent_id if isinstance(ctx.channel, discord.Thread) and ctx.channel.parent_id else ctx.channel.id
        cur   = state.topic_mode(parent_id)
        parts = _split_args(args)
        if not parts:
            lang = _lang(ctx)
            state_str = t("topic.on" if cur else "topic.off", lang).split(": ", 1)[1]
            await _reply(ctx, t("topic.status", lang, state=state_str))
            return
        val = parts[0].lower()
        if val in ("on", "bật", "1", "true"):
            state.set_topic_mode(parent_id, True)
            await _reply(ctx, t("topic.on", _lang(ctx)))
        elif val in ("off", "tắt", "0", "false"):
            state.set_topic_mode(parent_id, False)
            await _reply(ctx, t("topic.off", _lang(ctx)))
        else:
            await _reply(ctx, t("topic.usage", _lang(ctx)))

    # ── !lang ─────────────────────────────────────────────────
    @bot.hybrid_command(name="lang", description="Switch bot UI & AI language (en|vi)")
    async def cmd_lang(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        cid   = _get_conv_id(ctx)
        cfg   = state.get_cfg(cid)
        cur   = cfg.get("lang", DEFAULT_LANG)
        parts = _split_args(args)

        if not parts:
            await _reply(ctx, t("lang.current", cur, name=lang_name(cur), list=lang_list_str()))
            return
        code = parts[0].lower().strip()
        if code not in SUPPORTED:
            await _reply(ctx, t("lang.invalid", cur, list=", ".join(SUPPORTED)))
            return
        state.set_cfg(cid, lang=code)
        await _reply(ctx, t("lang.set", code, name=lang_name(code)))

    # ── !setgroup (!setchannel) ───────────────────────────────
    @bot.hybrid_command(name="setgroup", aliases=["setchannel"], description="Set target channel for monitor / proxy / summary")
    async def cmd_setgroup(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        parts = _split_args(args)
        lang  = _lang(ctx)

        if not parts:
            cur = monitor_proxy.get_target_group_id()
            if cur:
                await _reply(
                    ctx,
                    f"🎯 Kênh đích hiện tại: <#{cur}> (`{cur}`)\nĐổi kênh: `!setgroup <channel_id|here>`"
                    if lang == "vi" else
                    f"🎯 Current target channel: <#{cur}> (`{cur}`)\nChange: `!setgroup <channel_id|here>`",
                )
            else:
                await _reply(
                    ctx,
                    "🎯 Chưa đặt kênh đích.\nVào kênh gõ `!setgroup here` hoặc gõ `!setgroup <channel_id>`."
                    if lang == "vi" else
                    "🎯 No target channel configured.\nRun `!setgroup here` in the channel or `!setgroup <channel_id>`.",
                )
            return

        arg = parts[0].lower().strip()
        if arg == "here":
            if isinstance(ctx.channel, discord.DMChannel):
                await _reply(
                    ctx,
                    "❌ Lệnh `!setgroup here` chỉ dùng được trong kênh server."
                    if lang == "vi" else
                    "❌ `!setgroup here` can only be used in a server channel.",
                )
                return
            target_id = ctx.channel.id
        else:
            parsed = utils.parse_channel_id(parts[0])
            if not parsed:
                await _reply(
                    ctx,
                    "❌ ID kênh phải là số nguyên hoặc `#channel`."
                    if lang == "vi" else
                    "❌ Channel ID must be an integer or `#channel` mention.",
                )
                return
            target_id = parsed

        monitor_proxy.set_target_group_id(target_id)
        await _reply(
            ctx,
            f"✅ Đã đặt kênh đích: <#{target_id}> (`{target_id}`)\nGiờ bạn có thể dùng `!monitor` và `!proxy`."
            if lang == "vi" else
            f"✅ Target channel set to: <#{target_id}> (`{target_id}`)\nYou can now use `!monitor` and `!proxy`.",
        )

    # ── !monitor ──────────────────────────────────────────────
    @bot.hybrid_command(name="monitor", description="Toggle real-time channel/DM monitor pushed to Owner DM")
    async def cmd_monitor(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        parts  = _split_args(args)
        cur    = monitor_proxy.is_monitor_on()
        lang   = _lang(ctx)
        target = monitor_proxy.get_target_group_id()

        if not parts:
            state_str  = "BẬT" if cur else "TẮT"
            target_str = f"<#{target}> (`{target}`)" if target else ("Chưa đặt — dùng `!setgroup`" if lang == "vi" else "Not set — use `!setgroup`")
            await _reply(
                ctx,
                f"👁️ **Giám sát kênh (Monitor)**: **{state_str}**\n"
                f"🎯 Kênh quan sát: {target_str}\n\n"
                f"• `!monitor on`: Bật đẩy tin nhắn kênh về DM\n"
                f"• `!monitor off`: Tắt giám sát\n"
                f"• `!monitor dm on|off`: Báo DM của người lạ gửi bot (hiện: **{'BẬT' if monitor_proxy.is_monitor_dm_on() else 'TẮT'}**)\n"
                f"• `!setgroup`: Chọn kênh cần quan sát"
                if lang == "vi" else
                f"👁️ **Channel Monitor**: **{'ON' if cur else 'OFF'}**\n"
                f"🎯 Target channel: {target_str}\n\n"
                f"• `!monitor on`: Enable forwarding to DM\n"
                f"• `!monitor off`: Disable monitor\n"
                f"• `!monitor dm on|off`: Report DMs from strangers (now: **{'ON' if monitor_proxy.is_monitor_dm_on() else 'OFF'}**)\n"
                f"• `!setgroup`: Set target channel",
            )
            return

        choice = parts[0].lower()
        if choice == "dm" and len(parts) > 1 and parts[1].lower() in ("on", "off", "1", "0", "bật", "tắt"):
            on = parts[1].lower() in ("on", "1", "bật")
            monitor_proxy.set_monitor_dm(on)
            await _reply(
                ctx,
                f"📥 Giám sát DM: **{'BẬT' if on else 'TẮT'}** (cần `!monitor on`)."
                if lang == "vi" else
                f"📥 DM monitor: **{'ON' if on else 'OFF'}** (requires `!monitor on`).",
            )
            return
        if choice in ("on", "1", "true", "bật"):
            monitor_proxy.set_monitor(True)
            await _reply(ctx, "👁️ Đã **BẬT** chế độ giám sát kênh (Monitor)." if lang == "vi" else "👁️ Channel Monitor is now **ON**.")
        elif choice in ("off", "0", "false", "tắt"):
            monitor_proxy.set_monitor(False)
            await _reply(ctx, "👁️ Đã **TẮT** chế độ giám sát kênh (Monitor)." if lang == "vi" else "👁️ Channel Monitor is now **OFF**.")
        else:
            await _reply(ctx, "Usage: `!monitor on|off` · `!monitor dm on|off`")

    # ── !proxy ────────────────────────────────────────────────
    @bot.hybrid_command(name="proxy", description="Toggle 2-way DM ⇄ channel relay mode (DM only)")
    async def cmd_proxy(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        lang = _lang(ctx)
        if not isinstance(ctx.channel, discord.DMChannel):
            await _reply(ctx, "📡 Lệnh `!proxy` chỉ dùng trong DM riêng với bot!" if lang == "vi" else "📡 `!proxy` can only be used in private DM!")
            return

        parts  = _split_args(args)
        cur    = monitor_proxy.is_proxy_on()
        target = monitor_proxy.get_target_group_id()

        if not parts:
            state_str  = "BẬT" if cur else "TẮT"
            target_str = f"<#{target}> (`{target}`)" if target else "⚠️ Chưa đặt (dùng `!setgroup`)"
            await _reply(
                ctx,
                f"📡 **Chế độ Relay 2 chiều (Proxy)**: **{state_str}**\n"
                f"🎯 Kênh đích: {target_str}\n\n"
                f"📖 **Cách dùng khi Proxy BẬT:**\n"
                f"• Gõ tin nhắn thường (hoặc gửi ảnh/file) → bot gửi vào kênh\n"
                f"• `reply <msg_id> <nội dung>` → reply vào tin cụ thể trong kênh\n"
                f"• `del <msg_id>` → xóa tin trong kênh\n"
                f"• `edit <msg_id> <nội dung>` → sửa tin bot đã gửi trong kênh\n"
                f"• `!proxy off` → tắt relay, trở lại chat AI bình thường"
                if lang == "vi" else
                f"📡 **2-Way Proxy Relay**: **{'ON' if cur else 'OFF'}**\n"
                f"🎯 Target channel: {target_str}\n\n"
                f"📖 **Usage while Proxy is ON:**\n"
                f"• Type normal message (or send files) → relayed to channel\n"
                f"• `reply <msg_id> <content>` → reply to channel message\n"
                f"• `del <msg_id>` → delete channel message\n"
                f"• `edit <msg_id> <content>` → edit bot's message\n"
                f"• `!proxy off` → return to normal AI chat",
            )
            return

        choice = parts[0].lower()
        if choice in ("on", "1", "true", "bật"):
            if not target:
                await _reply(ctx, "⚠️ Hãy đặt kênh đích trước: `!setgroup <channel_id>`" if lang == "vi" else "⚠️ Set target channel first: `!setgroup <channel_id>`")
                return
            monitor_proxy.set_proxy(True)
            await _reply(ctx, f"📡 Đã **BẬT** Proxy Relay tới kênh <#{target}> (`{target}`)." if lang == "vi" else f"📡 Proxy Relay is now **ON** for channel <#{target}> (`{target}`).")
        elif choice in ("off", "0", "false", "tắt"):
            monitor_proxy.set_proxy(False)
            await _reply(ctx, "📡 Đã **TẮT** Proxy Relay. Trở lại chế độ chat AI." if lang == "vi" else "📡 Proxy Relay is now **OFF**. Back to AI chat.")
        else:
            await _reply(ctx, "Usage: `!proxy on|off`")

    # ── !tomtat ───────────────────────────────────────────────
    @bot.hybrid_command(name="tomtat", description="Summarize recent channel discussion with Gemini")
    async def cmd_tomtat(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.interaction is not None:
            await ctx.defer()

        lang  = _lang(ctx)
        parts = _split_args(args)

        if not isinstance(ctx.channel, discord.DMChannel):
            target_chat_id = ctx.channel.id
        else:
            target_chat_id = monitor_proxy.get_target_group_id()
            if not target_chat_id:
                await _reply(ctx, "⚠️ Bạn đang ở DM. Hãy cấu hình kênh đích trước: `!setgroup <channel_id>`" if lang == "vi" else "⚠️ You are in DM. Configure target channel first: `!setgroup <channel_id>`")
                return

        count = int(parts[0]) if (parts and parts[0].isdigit()) else 50
        status_msg = await ctx.reply(
            "⏳ *Đang đọc lịch sử kênh và tạo tóm tắt bằng Gemini...*"
            if lang == "vi" else
            "⏳ *Reading channel logs and generating summary with Gemini...*",
            mention_author=False,
        )

        try:
            summary = await monitor_proxy.summarize_chat(bot, target_chat_id, count=count, lang=lang)
            chunks = utils.split_message(summary)
            for i, ch in enumerate(chunks):
                if i == 0:
                    await status_msg.edit(content=ch)
                else:
                    await ctx.channel.send(ch)
        except Exception as e:
            logger.error("cmd_tomtat error: %s", e)
            try:
                await status_msg.edit(content=f"❌ Lỗi tạo tóm tắt: {e}")
            except Exception:
                pass

    # ── !aictx ────────────────────────────────────────────────
    @bot.hybrid_command(name="aictx", description="Configure AI channel context window (n|chars n|log on|off|clear)")
    async def cmd_aictx(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        lang  = _lang(ctx)
        parts = _split_args(args)
        target_id = ctx.channel.id if not isinstance(ctx.channel, discord.DMChannel) else monitor_proxy.get_target_group_id()

        if not parts:
            ram_count = len(group_context.GROUP_HISTORY.get(target_id, [])) if target_id else 0
            await _reply(
                ctx,
                f"🧠 **Cấu hình Bối Cảnh Kênh (AI Channel Context)**\n\n"
                f"• Kênh hiện tại: `{target_id or 'Chưa chọn'}`\n"
                f"• Số tin đính kèm mỗi lượt AI: **{config.AI_CTX_MSGS}** tin\n"
                f"• Giới hạn ký tự tối đa: **{config.AI_CTX_CHARS}** ký tự\n"
                f"• Tin đang đệm trong RAM: **{ram_count}** tin\n\n"
                f"Lệnh:\n"
                f"• `!aictx <số tin>`: Thay đổi số tin gửi AI (vd: `!aictx 40`)\n"
                f"• `!aictx chars <n>`: Đổi trần ký tự (500–20000)\n"
                f"• `!aictx log on|off`: Bật/tắt GHI lịch sử kênh (hiện: **{'BẬT' if config.GROUP_CONTEXT_ENABLED else 'TẮT'}**)\n"
                f"• `!aictx clear`: Xóa sạch bộ nhớ ngữ cảnh kênh này"
                if lang == "vi" else
                f"🧠 **AI Channel Context Configuration**\n\n"
                f"• Current channel: `{target_id or 'None'}`\n"
                f"• Context messages per turn: **{config.AI_CTX_MSGS}**\n"
                f"• Character limit: **{config.AI_CTX_CHARS}** chars\n"
                f"• Buffered in RAM: **{ram_count}** msgs\n\n"
                f"Commands:\n"
                f"• `!aictx <count>`: Set message count (e.g. `!aictx 40`)\n"
                f"• `!aictx chars <n>`: Set char limit (500–20000)\n"
                f"• `!aictx log on|off`: Enable/disable channel history LOGGING (now: **{'ON' if config.GROUP_CONTEXT_ENABLED else 'OFF'}**)\n"
                f"• `!aictx clear`: Clear context for this channel",
            )
            return

        sub = parts[0].lower()
        if sub == "clear":
            if not target_id:
                await _reply(ctx, "❌ Chưa xác định kênh cần xóa ngữ cảnh.")
                return
            group_context.clear_group_context(target_id)
            await _reply(ctx, f"🧹 Đã xóa sạch ngữ cảnh kênh `{target_id}`." if lang == "vi" else f"🧹 Cleared context for channel `{target_id}`.")
        elif sub.isdigit():
            config.AI_CTX_MSGS = max(0, min(int(sub), 100))
            await db.config_set("ai_ctx_msgs", config.AI_CTX_MSGS)
            await _reply(ctx, f"✅ Đã đặt số tin bối cảnh kênh: **{config.AI_CTX_MSGS}** tin." if lang == "vi" else f"✅ Channel context messages set to: **{config.AI_CTX_MSGS}**.")
        elif sub == "chars" and len(parts) > 1 and parts[1].isdigit():
            config.AI_CTX_CHARS = max(500, min(int(parts[1]), 20000))
            await db.config_set("ai_ctx_chars", config.AI_CTX_CHARS)
            await _reply(ctx, f"✅ Trần ký tự bối cảnh: **{config.AI_CTX_CHARS}**." if lang == "vi" else f"✅ Context char limit: **{config.AI_CTX_CHARS}**.")
        elif sub == "log" and len(parts) > 1 and parts[1].lower() in ("on", "off", "1", "0", "bật", "tắt"):
            on = parts[1].lower() in ("on", "1", "bật")
            config.GROUP_CONTEXT_ENABLED = on
            await db.config_set("ai_log_groups", on)
            await _reply(
                ctx,
                ("✅ Đã BẬT ghi lịch sử kênh." if on else "✅ Đã TẮT ghi lịch sử kênh (tin mới sẽ không được lưu; dữ liệu cũ vẫn còn — dùng `!aictx clear` để xóa).")
                if lang == "vi" else
                ("✅ Channel history logging **ON**." if on else "✅ Channel history logging **OFF** (new messages are not stored; old data remains — use `!aictx clear`)."),
            )
        else:
            await _reply(ctx, "Usage: `!aictx [<count> | chars <n> | log on|off | clear]`")

    # ── !encstatus ────────────────────────────────────────────
    @bot.hybrid_command(name="encstatus", description="Check Fernet encryption status")
    async def cmd_encstatus(ctx: commands.Context):
        if not await _check_owner(ctx):
            return
        stat = crypto.get_crypto_status()
        lang = _lang(ctx)
        avail_icon = "✅ Có sẵn" if stat["available"] else "❌ Chưa cài"
        act_icon   = "🛡️ ĐANG BẬT" if stat["active"] else "⚠️ TẮT"
        warn_vi = "\n⚠️ Khóa đang lưu cùng DB — hãy đặt biến ENCRYPTION_KEY." if stat["source"] != "env" and stat["active"] else ""
        warn_en = "\n⚠️ Key is stored in the same DB — set ENCRYPTION_KEY env var." if stat["source"] != "env" and stat["active"] else ""

        await _reply(
            ctx,
            f"🔐 **Trạng Thái Mã Hóa Fernet (Cryptography)**\n\n"
            f"• Thư viện cryptography  : {avail_icon}\n"
            f"• Trạng thái bảo vệ      : {act_icon}\n"
            f"• Nguồn khóa (Key source): `{stat['source']}`\n\n"
            f"*Fernet mã hóa nội dung hội thoại AI (bảng conversations). Lịch sử kênh (chat_history) lưu plaintext để tìm kiếm được.{warn_vi}*"
            if lang == "vi" else
            f"🔐 **Fernet Encryption Status**\n\n"
            f"• Library installed : {avail_icon}\n"
            f"• Protection status : {act_icon}\n"
            f"• Key source        : `{stat['source']}`\n\n"
            f"*Fernet encrypts AI conversation content (conversations table). Channel history (chat_history) is plaintext so it stays searchable.{warn_en}*",
        )

    # ── !purge / !purgeuser ───────────────────────────────────
    @bot.hybrid_command(name="purge", description="Bulk delete messages (reply to start msg, or pass count)")
    async def cmd_purge(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        lang = _lang(ctx)
        if ctx.guild is None:
            await _reply(ctx, "🧹 `!purge` chỉ dùng trong kênh server." if lang == "vi" else "🧹 `!purge` works in server channels only.")
            return
        if ctx.interaction is not None:
            await ctx.defer(ephemeral=True)

        parts = [a.lower() for a in _split_args(args)]
        force = "force" in parts
        nums  = [a for a in parts if a.isdigit()]
        rep   = await _get_replied_message(ctx)

        if rep is not None:
            res = await _purge.purge_range(ctx.channel, rep.id, ctx.message.id, force=force)
        elif nums:
            before_id = ctx.message.id if (ctx.interaction is None and ctx.message) else None
            res = await _purge.delete_last_n(ctx.channel, int(nums[0]), before_id)
            await _delete_invoking(ctx)
        else:
            await _reply(
                ctx,
                "🧹 Reply vào tin **đầu tiên** muốn xóa, hoặc dùng `!purge <n>` (n tin gần nhất)."
                if lang == "vi" else
                "🧹 Reply to the **first** message to delete, or use `!purge <n>` (last n messages).",
            )
            return

        if not res.get("ok"):
            extra = (
                "\nGõ `!purge force` (reply như cũ) nếu chắc chắn." if res.get("needs_force") and lang == "vi"
                else "\nUse `!purge force` (reply as before) if you are sure." if res.get("needs_force") else ""
            )
            await _reply(ctx, f"⚠️ {res.get('error')}{extra}")
            return

        note = f" (không xóa được {res['failed']})" if res.get("failed") else ""
        done_txt = (
            f"✅ Đã xóa **{res['deleted']}** tin{note}."
            if lang == "vi" else
            f"✅ Deleted **{res['deleted']}** messages{note}."
        )
        if ctx.interaction is not None:
            await ctx.reply(done_txt, ephemeral=True)
        else:
            await _flash(ctx.channel, done_txt)

    @bot.hybrid_command(name="purgeuser", description="Bulk delete messages from a specific user")
    async def cmd_purgeuser(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        lang = _lang(ctx)
        if ctx.guild is None:
            await _reply(ctx, "🧹 `!purgeuser` chỉ dùng trong kênh server." if lang == "vi" else "🧹 `!purgeuser` works in server channels only.")
            return
        if ctx.interaction is not None:
            await ctx.defer(ephemeral=True)

        uid, _ = await _resolve_target(ctx, _split_args(args))
        if not uid:
            await _reply(
                ctx,
                "Dùng: reply vào tin của người đó hoặc `!purgeuser @user|id`."
                if lang == "vi" else
                "Usage: reply to their message or `!purgeuser @user|id`.",
            )
            return
        if uid == OWNER_ID:
            await _reply(ctx, "❌ Không xóa hàng loạt tin của chính chủ nhân." if lang == "vi" else "❌ Refusing to purge the owner's own messages.")
            return

        res = await _purge.purge_user(ctx.channel, uid)
        await _delete_invoking(ctx)

        if res.get("note"):
            if ctx.interaction is not None:
                await ctx.reply(f"ℹ️ {res['note']}", ephemeral=True)
            else:
                await _flash(ctx.channel, f"ℹ️ {res['note']}", 6)
            return

        note = f" (không xóa được {res['failed']})" if res.get("failed") else ""
        done_txt = (
            f"✅ Đã xóa **{res['deleted']}** tin của <@{uid}> (`{uid}`){note}."
            if lang == "vi" else
            f"✅ Deleted **{res['deleted']}** messages from <@{uid}> (`{uid}`){note}."
        )
        if ctx.interaction is not None:
            await ctx.reply(done_txt, ephemeral=True)
        else:
            await _flash(ctx.channel, done_txt)
