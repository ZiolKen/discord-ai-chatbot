"""
monitor_proxy.py — Real-Time Channel Monitoring, Two-Way DM Proxy Relay,
and AI Summarizer (!tomtat) for Discord.
"""
from __future__ import annotations

import logging
from typing import Optional

import discord

import bot_identity
import config
import db
import group_context
import state
from config import MONITOR_MODE, OWNER_ID, PROXY_MODE, TARGET_CHANNEL_ID

logger = logging.getLogger(__name__)

# In-memory settings, initialized from config / DB
_settings: dict = {
    "target_group_id": TARGET_CHANNEL_ID,
    "monitor_mode":    MONITOR_MODE,
    "proxy_mode":      PROXY_MODE,
    "monitor_dm":      True,
}


async def init_settings() -> None:
    """Load monitor & proxy settings from database if available."""
    all_cfg = await db.config_get_all()
    if "target_group_id" in all_cfg:
        _settings["target_group_id"] = int(all_cfg["target_group_id"])
    if "monitor_mode" in all_cfg:
        _settings["monitor_mode"] = bool(all_cfg["monitor_mode"])
    if "proxy_mode" in all_cfg:
        _settings["proxy_mode"] = bool(all_cfg["proxy_mode"])
    if "monitor_dm" in all_cfg:
        _settings["monitor_dm"] = bool(all_cfg["monitor_dm"])
    if "ai_ctx_chars" in all_cfg:
        config.AI_CTX_CHARS = max(500, min(int(all_cfg["ai_ctx_chars"]), 20000))
    if "ai_log_groups" in all_cfg:
        config.GROUP_CONTEXT_ENABLED = bool(all_cfg["ai_log_groups"])
    if "ai_ctx_msgs" in all_cfg:
        config.AI_CTX_MSGS = max(0, min(int(all_cfg["ai_ctx_msgs"]), 100))


def get_target_group_id() -> int:
    return _settings.get("target_group_id", 0)


def set_target_group_id(chat_id: int) -> None:
    _settings["target_group_id"] = chat_id
    state._fire(db.config_set("target_group_id", chat_id))


def is_monitor_on() -> bool:
    return bool(_settings.get("monitor_mode", False))


def set_monitor(enabled: bool) -> None:
    _settings["monitor_mode"] = enabled
    state._fire(db.config_set("monitor_mode", enabled))


def is_monitor_dm_on() -> bool:
    return bool(_settings.get("monitor_dm", True))


def set_monitor_dm(enabled: bool) -> None:
    _settings["monitor_dm"] = enabled
    state._fire(db.config_set("monitor_dm", enabled))


def is_proxy_on() -> bool:
    return bool(_settings.get("proxy_mode", False))


def set_proxy(enabled: bool) -> None:
    _settings["proxy_mode"] = enabled
    state._fire(db.config_set("proxy_mode", enabled))


async def _get_owner(bot: discord.Client) -> Optional[discord.User]:
    if not OWNER_ID:
        return None
    owner = bot.get_user(OWNER_ID)
    if owner is None:
        try:
            owner = await bot.fetch_user(OWNER_ID)
        except Exception as e:
            logger.warning("[monitor_proxy] fetch owner failed: %s", e)
            return None
    return owner


async def _get_channel(bot: discord.Client, channel_id: int):
    ch = bot.get_channel(channel_id)
    if ch is None:
        try:
            ch = await bot.fetch_channel(channel_id)
        except Exception as e:
            logger.warning("[monitor_proxy] fetch channel %s failed: %s", channel_id, e)
            return None
    return ch


# ─────────────────────────────────────────────────────────────
# Real-time Monitor: push channel events to Owner DM
# ─────────────────────────────────────────────────────────────

def build_monitor_view(channel_id: int, msg_id: int, user_id: int) -> discord.ui.View:
    """Stateless action buttons handled globally in handlers.handle_component_interaction."""
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(
        label="Trả lời", emoji="↩️",
        style=discord.ButtonStyle.primary,
        custom_id=f"mon:rep:{channel_id}:{msg_id}",
        row=0,
    ))
    view.add_item(discord.ui.Button(
        label="Xóa", emoji="🗑️",
        style=discord.ButtonStyle.secondary,
        custom_id=f"mon:del:{channel_id}:{msg_id}",
        row=0,
    ))
    view.add_item(discord.ui.Button(
        label="Cảnh cáo", emoji="⚠️",
        style=discord.ButtonStyle.secondary,
        custom_id=f"mon:warn:{channel_id}:{user_id}",
        row=1,
    ))
    view.add_item(discord.ui.Button(
        label="Mute 1h", emoji="🔇",
        style=discord.ButtonStyle.danger,
        custom_id=f"mon:mute:{channel_id}:{user_id}",
        row=1,
    ))
    return view


async def push_group_monitor(bot: discord.Client, msg: discord.Message, edited: bool = False) -> None:
    """Send real-time alert of a target channel message to Owner's DM."""
    if not is_monitor_on() or not OWNER_ID:
        return
    if msg.guild is None:
        return

    target = get_target_group_id()
    if target == 0 or msg.channel.id != target:
        return

    author = msg.author
    if author.id == OWNER_ID or bot_identity.is_self_user(author):
        return

    owner = await _get_owner(bot)
    if not owner:
        return

    user_name = getattr(author, "display_name", author.name)
    uname = f" (@{author.name})" if author.name else ""
    bot_tag = " 🤖" if author.bot else ""
    ts = group_context.now_vn().strftime("%H:%M:%S %d/%m")
    tag = "✏️ [ĐÃ SỬA]" if edited else "👁️ [MONITOR]"
    ch_name = getattr(msg.channel, "name", str(msg.channel.id))

    desc_parts: list[str] = []
    if msg.content:
        desc_parts.append(msg.content[:3500])
    if msg.stickers:
        desc_parts.append("🎭 Sticker: " + ", ".join(s.name for s in msg.stickers))
    if msg.attachments:
        att_lines = [f"📎 [{a.filename}]({a.url})" for a in msg.attachments]
        desc_parts.append("\n".join(att_lines))

    embed = discord.Embed(
        title=f"{tag} {user_name}{uname}{bot_tag}",
        description="\n\n".join(desc_parts) or "*(không có văn bản)*",
        url=msg.jump_url,
        color=discord.Color.gold() if edited else discord.Color.blurple(),
    )
    embed.set_footer(text=f"📍 #{ch_name} ({msg.guild.name}) · 🕐 {ts} · 📩 #{msg.id}")
    if author.display_avatar:
        embed.set_author(name=f"{user_name} ({author.id})", icon_url=author.display_avatar.url)

    # Preview first image attachment inside embed
    for a in msg.attachments:
        if a.content_type and a.content_type.startswith("image/"):
            embed.set_image(url=a.url)
            break

    view = build_monitor_view(msg.channel.id, msg.id, author.id)
    try:
        await owner.send(embed=embed, view=view)
    except Exception as e:
        logger.warning("[monitor_proxy] push_group_monitor failed: %s", e)
    finally:
        view.stop()


# ── DM monitor: non-owner DMs the bot → forward to Owner DM ────
async def push_dm_monitor(bot: discord.Client, msg: discord.Message, edited: bool = False) -> None:
    try:
        if not OWNER_ID or msg.guild is not None:
            return
        if not is_monitor_on() or not is_monitor_dm_on():
            return
        sender = msg.author
        if sender.id == OWNER_ID or bot_identity.is_self_user(sender):
            return

        owner = await _get_owner(bot)
        if not owner:
            return

        name = getattr(sender, "display_name", sender.name)
        uname = f" @{sender.name}" if sender.name else ""
        if bot_identity.is_other_bot(sender):
            uname += " 🤖 [BOT]"
        tag = "✏️ [DM · ĐÃ SỬA]" if edited else "📥 [DM]"
        ts = group_context.now_vn().strftime("%H:%M %d/%m")

        embed = discord.Embed(
            title=tag,
            description=(msg.content or "")[:3500] or "*(không có văn bản)*",
            color=discord.Color.orange() if edited else discord.Color.teal(),
        )
        embed.set_footer(text=f"👤 {name}{uname} · id {sender.id} · 🕐 {ts} · #{msg.id}")

        files = []
        for a in msg.attachments[:5]:
            if a.size <= 8 * 1024 * 1024:
                try:
                    files.append(await a.to_file())
                except Exception:
                    pass
        if msg.attachments and not files:
            embed.add_field(
                name="Attachments",
                value="\n".join(f"[{a.filename}]({a.url})" for a in msg.attachments[:5]),
                inline=False,
            )

        await owner.send(embed=embed, files=files)
    except Exception as e:
        logger.warning("[monitor_proxy] dm monitor failed: %s", e)


# ─────────────────────────────────────────────────────────────
# Two-Way Proxy Relay: Owner DM → Target Channel
# ─────────────────────────────────────────────────────────────

async def handle_proxy_relay(bot: discord.Client, msg: discord.Message) -> bool:
    """
    If Proxy is active, relay owner's DM message to the target channel.
    Returns True if handled, False otherwise.
    """
    if not is_proxy_on():
        return False
    if msg.guild is not None:
        return False
    if not msg.author or msg.author.id != OWNER_ID:
        return False

    target_id = get_target_group_id()
    if not target_id:
        await msg.reply(
            "⚠️ **Proxy bật nhưng chưa đặt kênh đích!**\n"
            "Dùng `!setgroup <channel_id>` hoặc `!setgroup here` trong kênh để cấu hình."
        )
        return True

    target_ch = await _get_channel(bot, target_id)
    if target_ch is None:
        await msg.reply(f"❌ Không tìm thấy kênh đích `{target_id}`.")
        return True

    text = (msg.content or "").strip()

    # 1. reply <msg_id> <content>
    if text.lower().startswith("reply "):
        parts = text.split(None, 2)
        if len(parts) >= 3 and parts[1].isdigit():
            rep_id = int(parts[1])
            content = parts[2]
            try:
                ref = target_ch.get_partial_message(rep_id)
                sent = await target_ch.send(content[:2000], reference=ref)
                await msg.reply(f"✅ Đã trả lời tin `#{rep_id}` trong kênh (msg_id: `{sent.id}`).")
                return True
            except Exception as e:
                await msg.reply(f"❌ Lỗi gửi reply vào kênh: {e}")
                return True

    # 2. del <msg_id>
    if text.lower().startswith("del ") and len(text.split()) == 2 and text.split()[1].isdigit():
        del_id = int(text.split()[1])
        try:
            await target_ch.get_partial_message(del_id).delete()
            await msg.reply(f"🗑️ Đã xóa tin `#{del_id}` trong kênh.")
            return True
        except Exception as e:
            await msg.reply(f"❌ Lỗi xóa tin: {e}")
            return True

    # 3. edit <msg_id> <content>
    if text.lower().startswith("edit "):
        parts = text.split(None, 2)
        if len(parts) >= 3 and parts[1].isdigit():
            edit_id = int(parts[1])
            new_text = parts[2]
            try:
                target_msg = await target_ch.fetch_message(edit_id)
                await target_msg.edit(content=new_text[:2000])
                await msg.reply(f"✏️ Đã sửa tin `#{edit_id}` trong kênh.")
                return True
            except Exception as e:
                await msg.reply(f"❌ Lỗi sửa tin: {e}")
                return True

    # 4. Normal relay (text + attachments)
    try:
        files = []
        for a in msg.attachments[:10]:
            try:
                files.append(await a.to_file())
            except Exception as e:
                logger.warning("[monitor_proxy] failed to re-upload attachment %s: %s", a.filename, e)

        if text or files:
            sent = await target_ch.send(content=text[:2000] if text else None, files=files)
            group_context.record_sent(sent, bot.user.name if bot.user else "")
            await msg.reply("✅ *Đã chuyển tiếp vào kênh.*")
        else:
            await msg.reply("⚠️ Loại tin nhắn này chưa hỗ trợ relay.")
        return True
    except Exception as e:
        await msg.reply(f"❌ Lỗi relay vào kênh: {e}")
        return True


# ─────────────────────────────────────────────────────────────
# AI Channel Chat Summarizer (!tomtat)
# ─────────────────────────────────────────────────────────────

async def summarize_chat(bot: discord.Client, chat_id: int,
                         count: int = 50, lang: str = "vi") -> str:
    """Fetch recent messages and generate a structured executive summary via Gemini."""
    import agent

    lim = max(10, min(count, 150))
    rows = await db.chat_history_load(chat_id, limit=lim)

    if not rows:
        dq = list(group_context.GROUP_HISTORY.get(chat_id, []))
        rows = dq[-lim:]

    # Live Discord history fallback if neither DB nor RAM has enough entries
    if not rows and bot is not None:
        ch = await _get_channel(bot, chat_id)
        if ch is not None and hasattr(ch, "history"):
            try:
                fetched = []
                async for m in ch.history(limit=lim):
                    entry = group_context.entry_from_message(m)
                    if entry:
                        fetched.append(entry)
                fetched.reverse()
                rows = fetched
            except Exception as e:
                logger.warning("[monitor_proxy] live history fetch for summary failed: %s", e)

    if not rows:
        return (
            "Chưa có đủ lịch sử tin nhắn để tóm tắt cho kênh này."
            if lang == "vi" else
            "Not enough message history to summarize for this channel."
        )

    transcript_lines = []
    for r in rows:
        ts = group_context._fmt_time(r.get("ts", ""), True)
        uname = f" (@{r['username']})" if r.get("username") else ""
        transcript_lines.append(f"[{ts}] {r['name']}{uname}: {r['text']}")

    transcript = "\n".join(transcript_lines)

    is_vi = (lang == "vi")
    system_prompt = (
        "Bạn là trợ lý AI chuyên nghiệp phân tích và tóm tắt thảo luận kênh Discord.\n"
        "Hãy đọc biên bản trò chuyện bên dưới và tạo một bản tóm tắt súc tích, rõ ràng theo cấu trúc:\n"
        "1. 📌 **TỔNG QUAN**: (Tóm tắt trong 2-3 câu về chủ đề chính mà kênh đang bàn luận)\n"
        "2. ⏱️ **DIỄN BIẾN CHÍNH**: (Các ý kiến, cuộc trò chuyện hoặc sự kiện nổi bật theo trình tự thời gian)\n"
        "3. 💡 **KẾT LUẬN / ĐÁNG CHÚ Ý**: (Các quyết định đã thống nhất, câu hỏi còn bỏ ngỏ hoặc việc cần làm)\n"
        "Dùng định dạng Markdown rõ ràng cho Discord."
        if is_vi else
        "You are an executive AI assistant summarizing Discord channel chat logs.\n"
        "Analyze the transcript and provide a structured summary:\n"
        "1. 📌 **OVERVIEW**: (2-3 sentences on the main discussion)\n"
        "2. ⏱️ **KEY DEVELOPMENTS**: (Timeline of significant points and events)\n"
        "3. 💡 **ACTION ITEMS / HIGHLIGHTS**: (Decisions made, open questions, or important notes)\n"
        "Use clean Discord Markdown."
    )

    prompt = (
        f"Dưới đây là {len(rows)} tin nhắn gần nhất trong kênh:\n\n{transcript}\n\nHãy tóm tắt nội dung trên."
        if is_vi else
        f"Below are the {len(rows)} most recent messages in the channel:\n\n{transcript}\n\nPlease summarize them."
    )

    summary, _ = await agent.run_agent(
        dc_ctx           = None,
        user_text        = prompt,
        history          = [],
        system_prompt    = system_prompt,
        use_plugins      = False,
        enable_grounding = False,
    )
    return summary or ("Không thể tạo tóm tắt." if is_vi else "Unable to generate summary.")
