"""
commands.py — Streamlined Personal Discord AI Assistant hybrid commands (!cmd & /cmd).
Auth: OWNER_ID only.

23 Discord-native hybrid commands:
  Core & AI (12)       : start, help, status, reset, sysreset, model (setmodel),
                         thinking, grounding, plugins, lang, encstatus, aictx
  Personal Assist (3)  : memory (mem/note), remind (reminder), summary (tomtat)
  Discord Voice (5)    : join, leave (dc), speak (say/tts), play, voice (vc/stop/skip/pause/resume)
  Message Utils (3)    : del, pin, purge
"""

import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord.ext import commands

import assistant
import config
import crypto
import db
import group_context
import purge as _purge
import state
import tools_voice
import utils
from config import (
    DEFAULT_LANG, DEFAULT_MODEL, DEFAULT_THINKING_LEVEL, ENABLE_FOLLOWUP,
    ENABLE_GROUNDING, ENABLE_PLUGINS, GEMINI_KEYS, MODELS, OWNER_ID,
)
from handlers import _MODEL_LABELS, channel_conv_id
from i18n import SUPPORTED, lang_list_str, lang_name, t
from tools_web import get_search_engine_status

logger = logging.getLogger(__name__)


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
    Parse duration token(s) → seconds.
    Examples: '30s', '15m', '2h', '1h30m', '2d', '1w'.
    """
    UNITS = {
        "s":  1,
        "m":  60,
        "h":  3600,
        "d":  86400,
        "w":  604800,
    }
    raw = (s or "").strip().lower()
    if not raw or not re.fullmatch(r"(\d+[smhdw])+", raw):
        return None
    total = 0
    for num, unit in re.findall(r"(\d+)([smhdw])", raw):
        total += int(num) * UNITS[unit]
    return total if total > 0 else None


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


async def _flash(channel, text: str, secs: int = 4) -> None:
    try:
        m = await channel.send(text)
        await asyncio.sleep(secs)
        await m.delete()
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────
# Command registration (23 hybrid commands)
# ─────────────────────────────────────────────────────────────

def register_commands(bot: commands.Bot) -> None:
    """Register all 23 owner-only hybrid commands (!cmd & /cmd) on the Discord bot."""

    # ── 1. !start ─────────────────────────────────────────────
    @bot.hybrid_command(name="start", description="Personal AI Assistant introduction")
    async def cmd_start(ctx: commands.Context):
        if not await _check_owner(ctx):
            return
        lang = _lang(ctx)
        embed = discord.Embed(
            title=t("start.title", lang),
            description=t("start.desc", lang),
            color=discord.Color.blurple(),
        )
        if lang == "vi":
            embed.add_field(
                name="✨ Tính năng Discord-native",
                value=(
                    "• **Voice & TTS**: `!join`, `!speak <text>`, `!play <nhạc/url>`, `!voice`\n"
                    "• **Rich Embeds, Custom Emoji & Sticker**: tự tạo Embed, đọc/gửi/tạo Emoji & Sticker\n"
                    "• **Message Links**: dán link tin nhắn Discord để bot đọc nội dung, Embed & ảnh đính kèm"
                ),
                inline=False,
            )
            embed.add_field(
                name="🧠 Trợ lý cá nhân",
                value=(
                    "• **Bộ nhớ dài hạn**: `!memory` hoặc bảo bot *\"nhớ giúp mình...\"*\n"
                    "• **Nhắc hẹn bền vững**: `!remind 20m Kiểm tra server` hoặc nhắc tự nhiên trong chat\n"
                    "• **Tóm tắt kênh**: `!summary [số_tin]` (`!tomtat`)"
                ),
                inline=False,
            )
            embed.set_footer(text="Gõ !help hoặc /help để xem toàn bộ 23 lệnh.")
        else:
            embed.add_field(
                name="✨ Discord-Native Superpowers",
                value=(
                    "• **Voice & Neural TTS**: `!join`, `!speak <text>`, `!play <audio/url>`, `!voice`\n"
                    "• **Rich Embeds, Emojis & Stickers**: build Embeds, use/create server Emojis & Stickers\n"
                    "• **Message Links**: paste any Discord message link to inspect text, embeds & attachments"
                ),
                inline=False,
            )
            embed.add_field(
                name="🧠 Personal Assistant",
                value=(
                    "• **Long-Term Memory**: `!memory` or just tell me *\"remember that...\"*\n"
                    "• **Persistent Reminders**: `!remind 20m Check deploy` or ask naturally in chat\n"
                    "• **Channel Briefings**: `!summary [count]`"
                ),
                inline=False,
            )
            embed.set_footer(text="Use !help or /help to view all 23 commands.")
        await ctx.reply(embed=embed, mention_author=False)

    # ── 2. !help ──────────────────────────────────────────────
    @bot.hybrid_command(name="help", description="Show all Personal Assistant commands")
    async def cmd_help(ctx: commands.Context):
        if not await _check_owner(ctx):
            return
        lang = _lang(ctx)
        embed = discord.Embed(
            title=t("help.title", lang),
            color=discord.Color.blurple(),
        )
        if lang == "vi":
            embed.add_field(
                name=t("help.sec.assistant", lang),
                value=(
                    "• `!memory [add <ghi chú> | del <id> | clear]` (`!mem`, `!note`) — Bộ nhớ dài hạn\n"
                    "• `!remind <15m|2h|1d> <nội dung>` · `!remind list|del <id>` — Hẹn giờ nhắc việc\n"
                    "• `!summary [#kênh|id] [số_tin]` (`!tomtat`) — Tóm tắt nhanh diễn biến kênh"
                ),
                inline=False,
            )
            embed.add_field(
                name=t("help.sec.voice", lang),
                value=(
                    "• `!join [kênh]` — Vào kênh Voice của bạn (chạy được cả từ DM)\n"
                    "• `!leave` (`!dc`) — Rời kênh Voice và xóa hàng đợi\n"
                    "• `!speak <văn bản>` (`!say`, `!tts`) — Đọc văn bản bằng Neural TTS (hoặc reply tin nhắn)\n"
                    "• `!play <url|tên bài>` — Phát nhạc / YouTube / link audio\n"
                    "• `!voice [status|pause|resume|skip|stop|queue|vol <0-200>]` (`!vc`, `!stop`, `!skip`, `!pause`, `!resume`)"
                ),
                inline=False,
            )
            embed.add_field(
                name=t("help.sec.utils", lang),
                value=(
                    "• `!del [id|link]` — Xóa tin đang reply, theo ID hoặc link tin nhắn Discord\n"
                    "• `!pin [id|link]` — Ghim tin đang reply, theo ID hoặc link tin nhắn Discord\n"
                    "• `!purge` (reply | `<n>` | `force`) — Dọn tin nhắn hàng loạt trong kênh"
                ),
                inline=False,
            )
            embed.add_field(
                name=t("help.sec.ai", lang),
                value=(
                    "• `!model` (`!setmodel`) — Đổi model Gemini · `!thinking [low|medium|high]` — Mức suy luận\n"
                    "• `!grounding [on|off|src on|off]` — Google Search Grounding · `!plugins [on|off]` — Bật/tắt tools\n"
                    "• `!aictx [n|chars n|log on|off|clear]` — Cấu hình ngữ cảnh kênh\n"
                    "• `!reset` / `!sysreset` — Xóa lịch sử hội thoại · `!lang [en|vi]` — Ngôn ngữ\n"
                    "• `!status` — Bảng điều khiển trạng thái · `!encstatus` — Mã hóa Fernet"
                ),
                inline=False,
            )
        else:
            embed.add_field(
                name=t("help.sec.assistant", lang),
                value=(
                    "• `!memory [add <note> | del <id> | clear]` (`!mem`, `!note`) — Long-term memory\n"
                    "• `!remind <15m|2h|1d> <msg>` · `!remind list|del <id>` — Persistent reminders\n"
                    "• `!summary [#channel|id] [count]` (`!tomtat`) — AI channel briefing"
                ),
                inline=False,
            )
            embed.add_field(
                name=t("help.sec.voice", lang),
                value=(
                    "• `!join [channel]` — Join your Voice channel (works even from DM)\n"
                    "• `!leave` (`!dc`) — Disconnect from Voice & clear queue\n"
                    "• `!speak <text>` (`!say`, `!tts`) — Neural TTS aloud (or reply to a message)\n"
                    "• `!play <url|query>` — Play YouTube / audio URL in Voice\n"
                    "• `!voice [status|pause|resume|skip|stop|queue|vol <0-200>]` (`!vc`, `!stop`, `!skip`, `!pause`, `!resume`)"
                ),
                inline=False,
            )
            embed.add_field(
                name=t("help.sec.utils", lang),
                value=(
                    "• `!del [id|link]` — Delete replied message, ID, or Discord message link\n"
                    "• `!pin [id|link]` — Pin replied message, ID, or Discord message link\n"
                    "• `!purge` (reply | `<n>` | `force`) — Bulk delete messages"
                ),
                inline=False,
            )
            embed.add_field(
                name=t("help.sec.ai", lang),
                value=(
                    "• `!model` (`!setmodel`) — Switch Gemini model · `!thinking [low|medium|high]` — Reasoning depth\n"
                    "• `!grounding [on|off|src on|off]` — Google Search Grounding · `!plugins [on|off]` — Toggle AI tools\n"
                    "• `!aictx [n|chars n|log on|off|clear]` — Channel context settings\n"
                    "• `!reset` / `!sysreset` — Clear chat history · `!lang [en|vi]` — Language\n"
                    "• `!status` — Assistant dashboard · `!encstatus` — Fernet encryption"
                ),
                inline=False,
            )

        models_str = " · ".join(
            f"**`{m}`**✅" if m == DEFAULT_MODEL else f"`{m}`"
            for m in MODELS
        )
        embed.add_field(name=t("help.models.title", lang), value=models_str[:1024], inline=False)
        await ctx.reply(embed=embed, mention_author=False)

    # ── 3. !status ────────────────────────────────────────────
    @bot.hybrid_command(name="status", description="Show Personal Assistant dashboard & stats")
    async def cmd_status(ctx: commands.Context):
        if not await _check_owner(ctx):
            return
        if ctx.interaction is not None:
            await ctx.defer()

        cid       = _get_conv_id(ctx)
        cfg       = state.get_cfg(cid)
        hist      = state.get_history(cid)
        model     = cfg.get("model", DEFAULT_MODEL)
        label     = _MODEL_LABELS.get(model, model)
        lang      = _lang(ctx)
        last_used = cfg.get("last_used_model")

        if last_used and last_used != model:
            model_val = t(
                "status.model_fallback", lang,
                actual=_MODEL_LABELS.get(last_used, last_used), configured=label,
            )
        else:
            model_val = f"**{label}**"

        db_info = await db.stats()
        if db_info.get("ready"):
            cr, mr = db_info["conv_rows"], db_info["max_conv_rows"]
            pct    = int(cr / mr * 100) if mr else 0
            bar    = "█" * (pct // 10) + "░" * (10 - pct // 10)
            db_val = t("status.db.ok", lang, rows=cr, max_rows=mr, pct=pct, bar=bar)
        elif "error" in db_info:
            db_val = t("status.db.err", lang, err=db_info["error"][:60])
        else:
            db_val = t("status.db.off", lang)

        plug_icon     = "✅" if cfg.get("plugins", ENABLE_PLUGINS) else "❌"
        follow_icon   = "✅" if ENABLE_FOLLOWUP else "❌"
        grounding_val = "✅" if cfg.get("grounding", ENABLE_GROUNDING) else "❌"
        thinking_val  = cfg.get("thinking", DEFAULT_THINKING_LEVEL).upper()
        enc_icon      = "🛡️ Fernet" if crypto.is_crypto_active() else "⚠️ Plain"
        latency_ms    = round(bot.latency * 1000, 1)

        se = get_search_engine_status()
        if se["tavily_configured"]:
            se_val = "✅ Tavily" if se["ok"] is not False else "⚠️ Tavily err → DDG"
        else:
            se_val = "🦆 DuckDuckGo"

        mem_cnt = len(assistant.list_memories())
        rem_cnt = len(assistant.list_reminders())
        voice_summary = tools_voice.active_voice_summary(bot)

        embed = discord.Embed(
            title=t("status.title", lang),
            color=discord.Color.blurple(),
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(
            name=t("status.model", lang),
            value=(
                f"{model_val}\n"
                f"🧠 Thinking: **{thinking_val}** · 🌐 Grounding: {grounding_val}\n"
                f"{t('status.plugins', lang)}: {plug_icon} · {t('status.followup', lang)}: {follow_icon}"
            ),
            inline=False,
        )
        embed.add_field(
            name="🧠 Personal Assistant" if lang != "vi" else "🧠 Trợ Lý Cá Nhân",
            value=(
                f"🔊 Voice: **{voice_summary}**\n"
                f"📝 Memories: **{mem_cnt}** · ⏰ Reminders: **{rem_cnt}**"
            ),
            inline=True,
        )
        embed.add_field(
            name="💬 Session",
            value=(
                f"`{cid}`\n"
                f"{t('status.history', lang)}: **{t('status.msgs', lang, n=len(hist))}**"
            ),
            inline=True,
        )
        embed.add_field(
            name="🌐 System",
            value=(
                f"⚡ `{latency_ms} ms` · **{len(bot.guilds)}** server(s)\n"
                f"🔑 **{len(GEMINI_KEYS)}** key(s) · 🔍 {se_val}\n"
                f"🔐 {enc_icon} · 🗂 **{state.known_user_count()}** users"
            ),
            inline=True,
        )
        embed.add_field(name="🗄️ PostgreSQL", value=db_val, inline=True)
        await ctx.reply(embed=embed, mention_author=False)

    # ── 4 & 5. !reset / !sysreset ─────────────────────────────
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

    # ── 6. !model (!setmodel) ─────────────────────────────────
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

    # ── 7. !thinking ──────────────────────────────────────────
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

    # ── 8. !grounding ─────────────────────────────────────────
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

    # ── 9. !plugins ───────────────────────────────────────────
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

    # ── 10. !lang ─────────────────────────────────────────────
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

    # ── 11. !encstatus ────────────────────────────────────────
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
            f"*Fernet mã hóa hội thoại AI (`conversations`), bộ nhớ dài hạn (`assistant_memories`) và lịch nhắc (`assistant_reminders`).{warn_vi}*"
            if lang == "vi" else
            f"🔐 **Fernet Encryption Status**\n\n"
            f"• Library installed : {avail_icon}\n"
            f"• Protection status : {act_icon}\n"
            f"• Key source        : `{stat['source']}`\n\n"
            f"*Fernet encrypts AI conversations, long-term memories, and reminders in PostgreSQL.{warn_en}*",
        )

    # ── 12. !aictx ────────────────────────────────────────────
    @bot.hybrid_command(name="aictx", description="Configure AI channel context window (n|chars n|log on|off|clear)")
    async def cmd_aictx(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        lang  = _lang(ctx)
        parts = _split_args(args)
        is_dm = isinstance(ctx.channel, discord.DMChannel)
        target_id = None if is_dm else ctx.channel.id

        if not parts:
            ram_count = len(group_context.GROUP_HISTORY.get(target_id, [])) if target_id else 0
            await _reply(
                ctx,
                f"🧠 **Cấu hình Bối Cảnh Kênh (AI Channel Context)**\n\n"
                f"• Kênh hiện tại: `{target_id or 'DM'}`\n"
                f"• Số tin đính kèm mỗi lượt AI: **{config.AI_CTX_MSGS}** tin\n"
                f"• Giới hạn ký tự tối đa: **{config.AI_CTX_CHARS}** ký tự\n"
                f"• Ghi lịch sử kênh: **{'BẬT' if config.GROUP_CONTEXT_ENABLED else 'TẮT'}**\n"
                f"• Tin đang đệm trong RAM: **{ram_count}** tin\n\n"
                f"Lệnh: `!aictx <n>` · `!aictx chars <n>` · `!aictx log on|off` · `!aictx clear [channel_id]`"
                if lang == "vi" else
                f"🧠 **AI Channel Context Configuration**\n\n"
                f"• Current channel: `{target_id or 'DM'}`\n"
                f"• Context messages per turn: **{config.AI_CTX_MSGS}**\n"
                f"• Character limit: **{config.AI_CTX_CHARS}** chars\n"
                f"• Channel history logging: **{'ON' if config.GROUP_CONTEXT_ENABLED else 'OFF'}**\n"
                f"• Buffered in RAM: **{ram_count}** msgs\n\n"
                f"Usage: `!aictx <n>` · `!aictx chars <n>` · `!aictx log on|off` · `!aictx clear [channel_id]`",
            )
            return

        sub = parts[0].lower()
        if sub == "clear":
            cid_to_clear = utils.parse_channel_id(parts[1]) if len(parts) > 1 else target_id
            if not cid_to_clear:
                await _reply(ctx, "❌ Truyền `channel_id` hoặc chạy lệnh trong kênh cần xóa ngữ cảnh." if lang == "vi" else "❌ Specify a `channel_id` or run inside a server channel.")
                return
            group_context.clear_group_context(cid_to_clear)
            await _reply(ctx, f"🧹 Đã xóa sạch ngữ cảnh kênh `{cid_to_clear}`." if lang == "vi" else f"🧹 Cleared context for channel `{cid_to_clear}`.")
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
                ("✅ Đã BẬT ghi lịch sử kênh." if on else "✅ Đã TẮT ghi lịch sử kênh (dùng `!aictx clear` để xóa lịch sử cũ).")
                if lang == "vi" else
                ("✅ Channel history logging **ON**." if on else "✅ Channel history logging **OFF** (use `!aictx clear` to purge old data)."),
            )
        else:
            await _reply(ctx, "Usage: `!aictx [<count> | chars <n> | log on|off | clear [channel_id]]`")

    # ── 13. !memory (!mem / !note) ────────────────────────────
    @bot.hybrid_command(name="memory", aliases=["mem", "note"], description="Manage personal long-term memories (list|add|del|clear)")
    async def cmd_memory(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        lang = _lang(ctx)
        raw = (args or "").strip()
        parts = raw.split(maxsplit=1)
        sub = parts[0].lower() if parts else "list"

        if not raw or sub == "list":
            items = assistant.list_memories()
            if not items:
                await _reply(ctx, t("memory.empty", lang))
                return
            lines = [f"• **#{m['id']}** `[{m['category']}]` {m['content']}" for m in items[-30:]]
            desc = "\n".join(lines)[:4000]
            embed = discord.Embed(
                title=t("memory.title", lang, n=len(items)),
                description=desc,
                color=discord.Color.teal(),
            )
            embed.set_footer(text=t("memory.usage", lang))
            await ctx.reply(embed=embed, mention_author=False)
            return

        if sub in ("add", "save"):
            body = parts[1].strip() if len(parts) > 1 else ""
            if not body:
                await _reply(ctx, t("memory.usage", lang))
                return
            cat = "note"
            if body.lower().startswith("cat:") and " " in body:
                cat_tok, body = body.split(maxsplit=1)
                cat = cat_tok[4:].strip() or "note"
            entry = await assistant.add_memory(body, category=cat)
            await _reply(ctx, t("memory.added", lang, id=entry["id"], cat=entry["category"], content=entry["content"]))
            return

        if sub in ("del", "delete", "rm"):
            id_str = parts[1].strip() if len(parts) > 1 else ""
            if not id_str.isdigit():
                await _reply(ctx, t("memory.usage", lang))
                return
            mid = int(id_str)
            ok = await assistant.delete_memory(mid)
            await _reply(ctx, t("memory.deleted" if ok else "memory.not_found", lang, id=mid))
            return

        if sub == "clear":
            n = await assistant.clear_memories()
            await _reply(ctx, t("memory.cleared", lang, n=n))
            return

        await _reply(ctx, t("memory.usage", lang))

    # ── 14. !remind (!reminder) ───────────────────────────────
    @bot.hybrid_command(name="remind", aliases=["reminder"], description="Set or manage reminders (e.g. 20m Check deploy | list | del id)")
    async def cmd_remind(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        lang = _lang(ctx)
        raw = (args or "").strip()
        parts = raw.split(maxsplit=1)
        sub = parts[0].lower() if parts else "list"

        if not raw or sub == "list":
            items = assistant.list_reminders()
            if not items:
                await _reply(ctx, t("remind.empty", lang))
                return
            lines = []
            for r in items[:25]:
                ts = int(r["due_at"].timestamp())
                where = "DM" if r["via_dm"] or not r["channel_id"] else f"<#{r['channel_id']}>"
                lines.append(f"• **#{r['id']}** — <t:{ts}:F> (<t:{ts}:R>) [{where}]\n  {r['message']}")
            embed = discord.Embed(
                title=t("remind.title", lang, n=len(items)),
                description="\n".join(lines)[:4000],
                color=discord.Color.gold(),
            )
            embed.set_footer(text=t("remind.usage", lang))
            await ctx.reply(embed=embed, mention_author=False)
            return

        if sub in ("del", "delete", "cancel", "rm"):
            id_str = parts[1].strip() if len(parts) > 1 else ""
            if not id_str.isdigit():
                await _reply(ctx, t("remind.usage", lang))
                return
            rid = int(id_str)
            ok = await assistant.cancel_reminder(rid)
            await _reply(ctx, t("remind.cancelled" if ok else "remind.not_found", lang, id=rid))
            return

        secs = _parse_duration(parts[0])
        msg_body = parts[1].strip() if len(parts) > 1 else ""
        if not secs or not msg_body:
            await _reply(ctx, t("remind.usage", lang))
            return

        due_at = datetime.now(timezone.utc) + timedelta(seconds=secs)
        is_dm = isinstance(ctx.channel, discord.DMChannel)
        rem = await assistant.add_reminder(
            msg_body, due_at,
            channel_id=0 if is_dm else ctx.channel.id,
            via_dm=is_dm,
        )
        ts = int(rem["due_at"].timestamp())
        await _reply(ctx, t("remind.set", lang, id=rem["id"], ts=ts, msg=rem["message"]))

    # ── 15. !summary (!tomtat) ────────────────────────────────
    @bot.hybrid_command(name="summary", aliases=["tomtat"], description="Summarize recent channel discussion with Gemini")
    async def cmd_summary(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.interaction is not None:
            await ctx.defer()

        lang  = _lang(ctx)
        parts = _split_args(args)
        is_dm = isinstance(ctx.channel, discord.DMChannel)

        target_chat_id: Optional[int] = None
        count = 50

        if parts:
            cand = utils.parse_channel_id(parts[0])
            # Discord channel snowflakes are >= 10^15; small integers are message counts!
            if cand and cand > 1_000_000:
                target_chat_id = cand
                if len(parts) > 1 and parts[1].isdigit():
                    count = int(parts[1])
            elif parts[0].isdigit():
                count = int(parts[0])
            elif ctx.guild:
                q = parts[0].lstrip("#").lower()
                for ch in list(ctx.guild.text_channels) + list(ctx.guild.threads):
                    if ch.name.lower() == q or q in ch.name.lower():
                        target_chat_id = ch.id
                        break
                if len(parts) > 1 and parts[1].isdigit():
                    count = int(parts[1])

        if target_chat_id is None:
            if not is_dm:
                target_chat_id = ctx.channel.id
            else:
                await _reply(
                    ctx,
                    "⚠️ Đang ở DM — hãy truyền ID kênh cần tóm tắt: `!summary <channel_id> [số_tin]`."
                    if lang == "vi" else
                    "⚠️ In DM — specify a channel ID: `!summary <channel_id> [count]`.",
                )
                return

        status_msg = await ctx.reply(
            "⏳ *Đang đọc lịch sử kênh và tạo tóm tắt bằng Gemini…*"
            if lang == "vi" else
            "⏳ *Reading channel history and generating briefing with Gemini…*",
            mention_author=False,
        )
        try:
            summary_txt = await group_context.summarize_chat(bot, target_chat_id, count=count, lang=lang)
            chunks = utils.split_message(summary_txt)
            for i, ch in enumerate(chunks):
                if i == 0:
                    await status_msg.edit(content=ch)
                else:
                    await ctx.channel.send(ch)
        except Exception as e:
            logger.error("cmd_summary error: %s", e)
            try:
                await status_msg.edit(content=f"❌ Lỗi tạo tóm tắt: {e}")
            except Exception:
                pass

    # ── 16. !join ─────────────────────────────────────────────
    @bot.hybrid_command(name="join", description="Join your Voice channel or a specified Voice channel")
    async def cmd_join(ctx: commands.Context, *, channel: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.interaction is not None:
            await ctx.defer()
        res = await tools_voice.voice_join(
            bot,
            ctx.guild.id if ctx.guild else None,
            ctx.author.id,
            channel or "",
            _lang(ctx),
        )
        await _reply(ctx, res)

    # ── 17. !leave (!dc) ──────────────────────────────────────
    @bot.hybrid_command(name="leave", aliases=["dc"], description="Disconnect from the current Voice channel")
    async def cmd_leave(ctx: commands.Context):
        if not await _check_owner(ctx):
            return
        res = await tools_voice.voice_leave(
            bot,
            ctx.guild.id if ctx.guild else None,
            ctx.author.id,
            _lang(ctx),
        )
        await _reply(ctx, res)

    # ── 18. !speak (!say / !tts) ──────────────────────────────
    @bot.hybrid_command(name="speak", aliases=["say", "tts"], description="Speak text aloud in Voice using Neural TTS")
    async def cmd_speak(ctx: commands.Context, *, text: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.interaction is not None:
            await ctx.defer()

        to_speak = (text or "").strip()
        if not to_speak:
            rep = await _get_replied_message(ctx)
            if rep is not None:
                bits = [rep.content.strip()] if rep.content else []
                for emb in (rep.embeds or []):
                    et = utils.format_embed_text(emb)
                    if et:
                        bits.append(et)
                to_speak = "\n".join(bits).strip()

        res = await tools_voice.voice_speak(
            bot,
            ctx.guild.id if ctx.guild else None,
            ctx.author.id,
            to_speak,
            lang=_lang(ctx),
        )
        await _reply(ctx, res)

    # ── 19. !play ─────────────────────────────────────────────
    @bot.hybrid_command(name="play", description="Play audio/YouTube URL or search query in Voice")
    async def cmd_play(ctx: commands.Context, *, query: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        if ctx.interaction is not None:
            await ctx.defer()
        res = await tools_voice.voice_play(
            bot,
            ctx.guild.id if ctx.guild else None,
            ctx.author.id,
            query or "",
            lang=_lang(ctx),
        )
        await _reply(ctx, res)

    # ── 20. !voice (!vc / !stop / !skip / !pause / !resume) ───
    @bot.hybrid_command(
        name="voice",
        aliases=["vc", "stop", "skip", "pause", "resume"],
        description="Voice status & playback control (status|pause|resume|skip|stop|queue|vol)",
    )
    async def cmd_voice(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        invoked = (ctx.invoked_with or "").lower()
        parts = _split_args(args)

        if invoked in ("stop", "skip", "pause", "resume"):
            action = invoked
            vol = None
        else:
            action = parts[0].lower() if parts else "status"
            vol = None
            if action in ("vol", "volume") and len(parts) > 1:
                try:
                    vol = float(parts[1].rstrip("%"))
                except ValueError:
                    vol = None

        res = await tools_voice.voice_control(
            bot,
            ctx.guild.id if ctx.guild else None,
            ctx.author.id,
            action=action,
            volume=vol,
            lang=_lang(ctx),
        )
        await _reply(ctx, res)

    # ── 21. !del ──────────────────────────────────────────────
    @bot.hybrid_command(name="del", description="Delete a message (reply, message ID, or Discord link)")
    async def cmd_del(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        parts = _split_args(args)
        rep = await _get_replied_message(ctx)

        target_ch = ctx.channel
        target_id: Optional[int] = None

        if rep is not None:
            target_id = rep.id
        elif parts:
            ref = utils.parse_message_ref(parts[0], ctx.channel.id)
            if ref:
                cid, mid = ref
                target_id = mid
                if cid != ctx.channel.id:
                    target_ch = bot.get_channel(cid) or await bot.fetch_channel(cid)

        if not target_id or target_ch is None:
            await _reply(ctx, t("need.reply", _lang(ctx)))
            return

        try:
            await target_ch.get_partial_message(target_id).delete()
            if ctx.interaction is not None:
                await ctx.reply(t("toast.deleted", _lang(ctx)), ephemeral=True)
            else:
                await _delete_invoking(ctx)
        except Exception as e:
            await _reply(ctx, t("del.fail", _lang(ctx), err=e))

    # ── 22. !pin ──────────────────────────────────────────────
    @bot.hybrid_command(name="pin", description="Pin a message (reply, message ID, or Discord link)")
    async def cmd_pin(ctx: commands.Context, *, args: Optional[str] = None):
        if not await _check_owner(ctx):
            return
        parts = _split_args(args)
        rep = await _get_replied_message(ctx)

        target_msg = rep
        if target_msg is None and parts:
            ref = utils.parse_message_ref(parts[0], ctx.channel.id)
            if ref:
                cid, mid = ref
                try:
                    target_ch = ctx.channel if cid == ctx.channel.id else (bot.get_channel(cid) or await bot.fetch_channel(cid))
                    target_msg = await target_ch.fetch_message(mid)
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

    # ── 23. !purge ────────────────────────────────────────────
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
