"""
Discord event & UI interaction handlers:
  - handle_message               : text + attachments (photo/file/audio/video) + stickers
  - handle_message_edit          : update group context + monitor alerts on edits
  - handle_member_event          : passive user directory learning (join/update/remove)
  - handle_component_interaction : stateless button clicks (model, thinking, feed, monitor, follow-up)
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import time as _time
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord.ext import commands

import bot_identity
import config
import file_process
import group_context
import monitor_proxy
import state
import utils
from agent import build_system_prompt, generate_followup, run_agent
from config import (
    COMMAND_PREFIX,
    DEFAULT_LANG,
    ENABLE_FOLLOWUP,
    ENABLE_PLUGINS,
    FOLLOWUP_COUNT,
    MESSAGE_MERGE_DELAY,
    MODELS,
    OWNER_ID,
)
from i18n import t
from state import FeedEntry
from tools_discord import DiscordContext, tool_status_text

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────
# Follow-up question cache
# ─────────────────────────────────────────────────────────────
_fq_cache:  dict[str, list[str]] = {}
_fq_expiry: dict[str, float]     = {}
_FQ_TTL = 7200


def _fq_store(questions: list[str]) -> str:
    key = hashlib.md5(f"{_time.monotonic()}:{len(_fq_cache)}".encode()).hexdigest()[:10]
    _fq_cache[key]  = questions
    _fq_expiry[key] = _time.monotonic() + _FQ_TTL
    now = _time.monotonic()
    for k in [k for k, exp in _fq_expiry.items() if now > exp]:
        _fq_cache.pop(k, None)
        _fq_expiry.pop(k, None)
    return key


def _fq_get(key: str, idx: int) -> Optional[str]:
    qs = _fq_cache.get(key)
    if qs is None or idx < 0 or idx >= len(qs):
        return None
    return qs[idx]


# ─────────────────────────────────────────────────────────────
# Model label map
# ─────────────────────────────────────────────────────────────
_MODEL_LABELS: dict[str, str] = {
    "gemini-4-helium":        "4 Helium 💨",
    "gemini-4-hydrogen":      "4 Hydrogen 💧",
    "gemini-3.8-flash":       "3.8 Flash 🌐",
    "gemini-3.7-flash":       "3.7 Flash ⚜️",
    "gemini-3.6-flash":       "3.6 Flash 🔰",
    "gemini-3.5-flash-lite":  "3.5 Flash Lite 💠",
    "gemini-3.1-flash-lite":  "3.1 Flash Lite ⚡",
    "gemini-3.5-flash":       "3.5 Flash 🌟",
    "gemini-3-flash-preview": "3 Flash Preview 💥",
    "gemini-2.5-flash":       "2.5 Flash 🚀",
}


# ─────────────────────────────────────────────────────────────
# Channel / Thread conversation key helper
# ─────────────────────────────────────────────────────────────

def channel_conv_info(channel, user_id: int) -> tuple[str, int, Optional[int], bool]:
    """
    Compute (conv_id, scope_chat_id, thread_id, is_private) consistently across
    handlers.py and commands.py.
    """
    is_private = isinstance(channel, discord.DMChannel)
    if is_private:
        cid = state.conv_id(channel.id, user_id, None, True, False)
        return cid, channel.id, None, True

    if isinstance(channel, discord.Thread):
        parent_id = channel.parent_id or channel.id
        thread_id = channel.id
        cid = state.conv_id(parent_id, user_id, thread_id, False, state.topic_mode(parent_id))
        return cid, parent_id, thread_id, False

    cid = state.conv_id(channel.id, user_id, None, False, False)
    return cid, channel.id, None, False


def channel_conv_id(channel, user_id: int) -> str:
    return channel_conv_info(channel, user_id)[0]


# ─────────────────────────────────────────────────────────────
# Text & media extraction
# ─────────────────────────────────────────────────────────────

def _fmt_size(size_bytes: Optional[int]) -> str:
    if not size_bytes:
        return "?"
    if size_bytes < 1024:
        return f"{size_bytes}B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes // 1024}KB"
    return f"{size_bytes // 1024 // 1024}MB"


def _extract_text(msg: discord.Message, bot_id: int) -> Optional[str]:
    """Extract text + attachment/sticker/forward metadata from any Discord message."""
    parts: list[str] = []
    content = utils.strip_bot_mention(msg.content or "", bot_id)
    if content:
        parts.append(content)

    # Forwarded snapshots (discord.py 2.5+)
    for sn in (getattr(msg, "message_snapshots", None) or []):
        sc = (getattr(sn, "content", "") or "").strip()
        if sc:
            parts.append(f"[↪️ forwarded]: {sc}")

    for att in (msg.attachments or []):
        ct = (att.content_type or "").lower()
        sz = _fmt_size(att.size)
        if ct.startswith("image/"):
            parts.append(f"[📸 ảnh: {att.filename} ({sz}) — url: {att.url}]")
        elif ct.startswith("audio/"):
            parts.append(f"[🎵 audio: {att.filename} ({sz}) — url: {att.url}]")
        elif ct.startswith("video/"):
            parts.append(f"[🎬 video: {att.filename} ({sz}) — url: {att.url}]")
        else:
            parts.append(f"[📎 file: {att.filename} ({sz}) — url: {att.url}]")

    for st in (msg.stickers or []):
        parts.append(f"[🎭 sticker: {st.name} — id: {st.id}]")

    merged = "\n".join(parts).strip()
    return merged or None


async def _extract_media(msg: discord.Message, lang: str = "en") -> tuple[list[dict], Optional[str]]:
    """Download & inspect all Discord attachments on `msg` for Gemini."""
    media_parts: list[dict] = []
    extra_texts: list[str]  = []

    for att in (msg.attachments or []):
        try:
            result = await file_process.process_incoming_attachment(att, lang)
        except Exception as e:
            logger.warning("[_extract_media] process_incoming_attachment failed (%s): %s", att.filename, e)
            continue
        if result.media_part:
            media_parts.append(result.media_part)
        if result.extra_text:
            header = t("file.content_header", lang, filename=att.filename)
            extra_texts.append(f"{header}\n{result.extra_text}")

    extra_text = "\n\n".join(extra_texts) if extra_texts else None
    return media_parts, extra_text


# ─────────────────────────────────────────────────────────────
# Send chunks (Markdown-safe <= 1950 chars) + Follow-up view
# ─────────────────────────────────────────────────────────────

async def _send_chunks(
    channel,
    text:        str,
    reply_to_id: Optional[int] = None,
    view:        Optional[discord.ui.View] = None,
) -> list[discord.Message]:
    chunks = utils.split_message(text)
    sent: list[discord.Message] = []
    for i, chunk in enumerate(chunks):
        v = view if (i == len(chunks) - 1) else None
        ref = channel.get_partial_message(reply_to_id) if (i == 0 and reply_to_id) else None
        try:
            kwargs: dict = {"content": chunk}
            if v is not None:
                kwargs["view"] = v
            if ref is not None:
                kwargs["reference"] = ref
                kwargs["mention_author"] = False
            msg = await channel.send(**kwargs)
            sent.append(msg)
        except discord.HTTPException as e:
            # Retry without reference (e.g. referenced message was deleted)
            logger.warning("send_chunks retry without ref (%s)", e)
            try:
                kwargs = {"content": chunk}
                if v is not None:
                    kwargs["view"] = v
                msg = await channel.send(**kwargs)
                sent.append(msg)
            except Exception as e2:
                logger.error("send_chunks fatal error: %s", e2)
        except Exception as e:
            logger.error("send_chunks error: %s", e)
    return sent


async def _attach_followup(last_msg: discord.Message, history: list,
                           response: str, lang: str = DEFAULT_LANG) -> None:
    try:
        follow_ups = await generate_followup(history, response, FOLLOWUP_COUNT, lang=lang)
        if not follow_ups:
            return
        cache_key = _fq_store(follow_ups)
        view = discord.ui.View(timeout=None)
        for i, q in enumerate(follow_ups[:5]):
            label = q[:77] + ("…" if len(q) > 77 else "")
            view.add_item(discord.ui.Button(
                label=label,
                style=discord.ButtonStyle.secondary,
                custom_id=f"fu:{cache_key}:{i}",
                row=i,
            ))
        try:
            await last_msg.edit(view=view)
        finally:
            view.stop()
    except Exception as e:
        logger.debug("_attach_followup: %s", e)


# ─────────────────────────────────────────────────────────────
# Core conversation processor
# ─────────────────────────────────────────────────────────────

async def _process(
    bot:         discord.Client,
    channel,
    user_id:     int,
    message_id:  int,
    user_name:   str,
    text:        str,
    reply_to_id: Optional[int] = None,
    media_parts: Optional[list[dict]] = None,
    orig_msg:    Optional[discord.Message] = None,
) -> None:
    cid, _scope_id, thread_id, is_private = channel_conv_info(channel, user_id)
    cfg         = state.get_cfg(cid)
    lang        = cfg.get("lang", DEFAULT_LANG)
    model_pref  = cfg.get("model")
    use_plugins = cfg.get("plugins", ENABLE_PLUGINS)
    custom_sys  = cfg.get("system_prompt")

    guild = getattr(channel, "guild", None)
    dc_ctx = DiscordContext(
        bot          = bot,
        channel_id   = channel.id,
        guild_id     = guild.id if guild else None,
        user_id      = user_id,
        message_id   = message_id,
        thread_id    = thread_id,
        channel_name = getattr(channel, "name", "") or "",
        guild_name   = guild.name if guild else "",
        user_name    = user_name,
        lang         = lang,
    )
    system_prompt = custom_sys or build_system_prompt(dc_ctx, lang=lang)

    # ── Channel Context injection ─────────────────────────────
    if not is_private and orig_msg is not None:
        await group_context.ensure_loaded(channel.id)
        bot_uname = bot.user.name if bot.user else ""
        system_prompt += group_context.build_group_ai_context(orig_msg, channel.id, bot_uname, lang=lang)

    # ── [TAG FIX] System-computed target user ─────────────────
    target = None
    if not is_private and orig_msg is not None:
        target = group_context.resolve_ai_target(orig_msg)
        if target:
            system_prompt += group_context.target_prompt_block(target, lang)

    await state.ensure_history(cid)
    history = state.get_history(cid)

    status_msg: Optional[discord.Message] = None
    try:
        status_msg = await channel.send(t("processing", lang))
    except Exception:
        pass

    async def status_cb(tool_name: str):
        label = tool_status_text(tool_name, lang)
        if status_msg:
            try:
                await status_msg.edit(content=label)
            except Exception:
                pass

    used_model: Optional[str] = None
    sources: list = []
    try:
        async with channel.typing():
            response, used_model = await run_agent(
                dc_ctx           = dc_ctx,
                user_text        = text,
                history          = history,
                system_prompt    = system_prompt,
                model            = model_pref,
                use_plugins      = use_plugins,
                status_cb        = status_cb,
                media_parts      = media_parts,
                thinking_level   = cfg.get("thinking"),
                enable_grounding = cfg.get("grounding"),
                sources_out      = sources,
            )
    except Exception as e:
        logger.error("run_agent error: %s", e, exc_info=True)
        response = t("error.agent", lang)
    finally:
        if status_msg:
            try:
                await status_msg.delete()
            except Exception:
                pass

    if used_model:
        state.set_cfg(cid, last_used_model=used_model)

    # [TAG FIX] Ensure exact Discord mention + reply to target message
    if target:
        tag = f"<@{target['user_id']}>"
        if tag not in response:
            response = f"{tag} {response}"
        if target.get("target_msg_id"):
            reply_to_id = target["target_msg_id"]

    # Grounding sources (optional via !grounding src on)
    if sources and cfg.get("grounding_sources"):
        head = "📎 **Nguồn**" if lang == "vi" else "📎 **Sources**"
        lines = [
            f"{i}. [{(x['title'] or x['url'])[:80]}](<{x['url']}>)"
            for i, x in enumerate(sources[:5], 1)
        ]
        response = response + f"\n\n{head}:\n" + "\n".join(lines)

    user_entry = f"[{user_name}]: {text}" if not is_private else text
    state.push(cid, "user",  user_entry)
    state.push(cid, "model", response)

    sent = await _send_chunks(channel, response, reply_to_id=reply_to_id)
    if not is_private and sent:
        bot_uname = bot.user.name if bot.user else ""
        for s in sent:
            group_context.record_sent(s, bot_uname)

    if ENABLE_FOLLOWUP and sent:
        asyncio.create_task(
            _attach_followup(sent[-1], state.get_history(cid), response, lang=lang)
        )


# ─────────────────────────────────────────────────────────────
# Message accumulation + delayed dispatch
# ─────────────────────────────────────────────────────────────

async def _delayed_dispatch(
    bot:         discord.Client,
    accu_key:    str,
    channel,
    user_id:     int,
    message_id:  int,
    user_name:   str,
    reply_to_id: Optional[int],
    orig_msg:    Optional[discord.Message] = None,
) -> None:
    try:
        await asyncio.sleep(MESSAGE_MERGE_DELAY)
        msgs  = state.pending_texts.pop(accu_key, [])
        media = state.pending_media.pop(accu_key, [])
        if not msgs:
            return
        merged = utils.merge(msgs)
        await _process(
            bot, channel, user_id, message_id, user_name, merged,
            reply_to_id=reply_to_id, media_parts=media, orig_msg=orig_msg,
        )
    finally:
        if state.pending_tasks.get(accu_key) is asyncio.current_task():
            state.pending_tasks.pop(accu_key, None)


def _build_accu_key(channel_id: int, user_id: int) -> str:
    return f"{channel_id}:{user_id}"


async def _resolve_replied_message(msg: discord.Message) -> Optional[discord.Message]:
    if not msg.reference:
        return None
    if isinstance(msg.reference.resolved, discord.Message):
        return msg.reference.resolved
    if msg.reference.cached_message is not None:
        return msg.reference.cached_message
    if msg.reference.message_id:
        try:
            return await msg.channel.fetch_message(msg.reference.message_id)
        except Exception:
            return None
    return None


# ─────────────────────────────────────────────────────────────
# Main message handler
# ─────────────────────────────────────────────────────────────

async def handle_message(bot: commands.Bot, msg: discord.Message) -> None:
    if not msg or not msg.author:
        return
    if bot_identity.is_self_user(msg.author):
        return

    author     = msg.author
    channel    = msg.channel
    is_private = isinstance(channel, discord.DMChannel)
    is_owner   = (author.id == OWNER_ID)

    # ── [DIRECTORY] Passively learn users ─────────────────────
    state.remember_user(author.id, author.name, getattr(author, "display_name", author.name))
    if msg.reference and isinstance(msg.reference.resolved, discord.Message):
        ru = msg.reference.resolved.author
        state.remember_user(ru.id, ru.name, getattr(ru, "display_name", ru.name))
    for u in (msg.mentions or []):
        state.remember_user(u.id, u.name, getattr(u, "display_name", u.name))

    # ── [DM MONITOR] Non-owner DMs bot → push to Owner DM ─────
    if is_private and not is_owner:
        state._fire(monitor_proxy.push_dm_monitor(bot, msg, edited=False))
        return

    # ── [GROUP CONTEXT] Record every guild channel message ────
    if not is_private:
        await group_context.record_incoming(msg)

    # ── [MONITOR] Push target channel messages to Owner DM ────
    if not is_private and not is_owner:
        state._fire(monitor_proxy.push_group_monitor(bot, msg, edited=False))

    # ── Prefix commands (processed BEFORE proxy/AI!) ──────────
    raw_content = (msg.content or "").strip()
    if COMMAND_PREFIX and raw_content.startswith(COMMAND_PREFIX):
        if is_owner:
            await bot.process_commands(msg)
            return
        # Non-owner messages starting with prefix are not commands for them;
        # fall through so guild context & feed buffer still record them.

    # Ignore other bots for AI triggers (still recorded in group_context above)
    if author.bot and not is_owner:
        return

    bot_id = bot.user.id if bot.user else 0

    # ── Non-owner: store context + feed buffer, NEVER reply ───
    if not is_owner:
        text = _extract_text(msg, bot_id)
        if text is not None and not is_private and config.GROUP_CONTEXT_ENABLED:
            cid = channel_conv_id(channel, author.id)
            user_name = getattr(author, "display_name", author.name)
            state.push_context(cid, user_name, text)
            username = f"@{author.name}" if author.name else ""
            dt = msg.created_at.astimezone(timezone.utc) if msg.created_at else datetime.now(timezone.utc)
            state.feed_push(FeedEntry(
                chat_id   = channel.id,
                guild_id  = msg.guild.id if msg.guild else 0,
                msg_id    = msg.id,
                date      = dt,
                user_id   = author.id,
                user_name = user_name,
                username  = username,
                text      = text,
            ))
        return

    # ── Owner: check pending feed reply fallback (DM) ─────────
    if msg.reference and msg.reference.message_id:
        pending = state.feed_reply_pop(channel.id, msg.reference.message_id)
        if pending is not None:
            _cid  = channel_conv_id(channel, author.id)
            _lang = state.get_lang(_cid)
            reply_text = (msg.content or "").strip()
            if reply_text:
                try:
                    target_ch = bot.get_channel(pending["group_chat_id"]) or await bot.fetch_channel(pending["group_chat_id"])
                    ref = target_ch.get_partial_message(pending["target_msg_id"])
                    await target_ch.send(reply_text[:2000], reference=ref)
                    await msg.reply(t("feed.reply.sent", _lang, msg_id=pending["target_msg_id"]))
                except Exception as e:
                    await msg.reply(t("feed.reply.fail", _lang, err=e))
            else:
                await msg.reply(t("feed.reply.empty", _lang))
            return

    # ── Owner DM Proxy Relay ──────────────────────────────────
    if is_private:
        if await monitor_proxy.handle_proxy_relay(bot, msg):
            return

    # ── Owner trigger detection ───────────────────────────────
    replied_msg = await _resolve_replied_message(msg) if msg.reference else None
    is_reply_to_bot = (
        replied_msg is not None
        and bot.user is not None
        and replied_msg.author.id == bot.user.id
    )
    is_mentioned = bot.user is not None and any(u.id == bot.user.id for u in (msg.mentions or []))
    should_respond = is_private or is_reply_to_bot or is_mentioned

    text = _extract_text(msg, bot_id)
    if text is None:
        if should_respond and is_mentioned:
            await msg.reply("Sếp cần gì ạ? 👂" if state.get_lang(channel_conv_id(channel, author.id)) == "vi" else "How can I help? 👂")
        return

    user_name = getattr(author, "display_name", author.name)

    # Record owner's non-triggering guild messages into shared context
    if not is_private and config.GROUP_CONTEXT_ENABLED and not should_respond:
        cid = channel_conv_id(channel, author.id)
        state.push_context(cid, user_name, text)
        return

    if not should_respond:
        return

    # ── Prefix with replied-to message metadata ───────────────
    if replied_msg is not None:
        ru = replied_msg.author
        rtext = (replied_msg.content or "")[:500]
        who = f"{getattr(ru, 'display_name', ru.name)} (user_id={ru.id}" + (f", @{ru.name}" if ru.name else "") + ")"
        snippet = f': "{rtext}"' if rtext else " (non-text message)"
        text = f"[Reply to {who}{snippet}]\n{text}"

    # ── Download & process inbound attachments for Gemini ─────
    lang_for_media = state.get_lang(channel_conv_id(channel, author.id))
    media_parts, extra_text = await _extract_media(msg, lang_for_media)
    if extra_text:
        text = f"{text}\n\n{extra_text}"

    accu_key = _build_accu_key(channel.id, author.id)
    state.pending_texts[accu_key].append(text)
    if media_parts:
        state.pending_media[accu_key].extend(media_parts)

    if accu_key in state.pending_tasks:
        state.pending_tasks[accu_key].cancel()

    task = asyncio.create_task(
        _delayed_dispatch(
            bot, accu_key, channel, author.id, msg.id, user_name,
            reply_to_id=msg.id, orig_msg=msg,
        )
    )
    state.pending_tasks[accu_key] = task


# ─────────────────────────────────────────────────────────────
# Edited message & member events
# ─────────────────────────────────────────────────────────────

async def handle_message_edit(bot: discord.Client, before: discord.Message,
                              after: discord.Message) -> None:
    if not after or not after.author:
        return
    if bot_identity.is_self_user(after.author):
        return
    # Ignore Discord auto-embed unfurl edits where content didn't change
    if before.content == after.content and len(before.attachments) == len(after.attachments):
        return

    if isinstance(after.channel, discord.DMChannel):
        if after.author.id != OWNER_ID:
            state._fire(monitor_proxy.push_dm_monitor(bot, after, edited=True))
        return

    await group_context.record_incoming(after)
    if after.author.id != OWNER_ID:
        state._fire(monitor_proxy.push_group_monitor(bot, after, edited=True))


async def handle_member_event(member: discord.Member) -> None:
    """Passively learn member id/username/display_name on join/update/remove."""
    if member:
        state.remember_user(member.id, member.name, member.display_name)


# ─────────────────────────────────────────────────────────────
# Discord Modal for Feed / Monitor Reply button
# ─────────────────────────────────────────────────────────────

class FeedReplyModal(discord.ui.Modal):
    def __init__(self, bot: discord.Client, target_channel_id: int,
                 target_msg_id: int, lang: str = DEFAULT_LANG):
        title = t("feed.reply.modal_title", lang, msg_id=target_msg_id)[:45]
        super().__init__(title=title)
        self.bot = bot
        self.target_channel_id = target_channel_id
        self.target_msg_id = target_msg_id
        self.lang = lang
        self.reply_input = discord.ui.TextInput(
            label=t("feed.reply.modal_label", lang)[:45],
            style=discord.TextStyle.paragraph,
            placeholder=t("feed.reply.placeholder", lang)[:100],
            required=True,
            max_length=2000,
        )
        self.add_item(self.reply_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        text = (self.reply_input.value or "").strip()
        if not text:
            await interaction.response.send_message(t("feed.reply.empty", self.lang), ephemeral=True)
            return
        try:
            ch = self.bot.get_channel(self.target_channel_id) or await self.bot.fetch_channel(self.target_channel_id)
            ref = ch.get_partial_message(self.target_msg_id)
            sent = await ch.send(text[:2000], reference=ref)
            group_context.record_sent(sent, self.bot.user.name if self.bot.user else "")
            await interaction.response.send_message(
                t("feed.reply.sent", self.lang, msg_id=self.target_msg_id),
                ephemeral=True,
            )
        except Exception as e:
            await interaction.response.send_message(
                t("feed.reply.fail", self.lang, err=e),
                ephemeral=True,
            )


# ─────────────────────────────────────────────────────────────
# Stateless button interaction router (works across restarts!)
# ─────────────────────────────────────────────────────────────

async def handle_component_interaction(bot: discord.Client,
                                       interaction: discord.Interaction) -> None:
    if interaction.type != discord.InteractionType.component:
        return
    data = (interaction.data or {}).get("custom_id", "")
    if not data or not data.startswith(("setmodel:", "thinking:", "fd:", "mon:", "fu:")):
        return

    channel = interaction.channel
    cid = channel_conv_id(channel, OWNER_ID) if channel else f"u:{OWNER_ID}"
    lang = state.get_lang(cid)

    if interaction.user.id != OWNER_ID:
        try:
            await interaction.response.send_message(t("toast.owner_only", lang), ephemeral=True)
        except Exception:
            pass
        return

    # ── Model selection ───────────────────────────────────────
    if data.startswith("setmodel:"):
        model_name = data[9:]
        if model_name not in MODELS:
            await interaction.response.send_message(t("toast.invalid_data", lang), ephemeral=True)
            return
        state.set_cfg(cid, model=model_name, last_used_model=None)
        label = _MODEL_LABELS.get(model_name, model_name)
        try:
            await interaction.response.edit_message(
                content=t("model.switched", lang, label=label),
                view=None,
            )
        except Exception:
            pass
        return

    # ── Thinking level selection ──────────────────────────────
    if data.startswith("thinking:"):
        choice = data[9:]
        if choice in ("low", "medium", "high"):
            state.set_cfg(cid, thinking=choice)
            text = (
                f"🧠 Mức suy luận đã chuyển sang **{choice.upper()}**."
                if lang == "vi" else
                f"🧠 Thinking level switched to **{choice.upper()}**."
            )
            try:
                await interaction.response.edit_message(content=text, view=None)
            except Exception:
                pass
        return

    # ── Feed & Monitor actions ────────────────────────────────
    if data.startswith(("fd:", "mon:")):
        await _handle_feed_action(bot, interaction, data, lang)
        return

    # ── Follow-up questions ───────────────────────────────────
    if data.startswith("fu:"):
        parts = data.split(":", 2)
        if len(parts) != 3:
            return
        _, cache_key, idx_str = parts
        try:
            question = _fq_get(cache_key, int(idx_str))
        except (ValueError, TypeError):
            question = None
        if not question:
            await interaction.response.send_message(
                "❌ Question expired." if lang == "en" else "❌ Câu hỏi đã hết hạn.",
                ephemeral=True,
            )
            return

        try:
            await interaction.response.edit_message(view=None)
        except Exception:
            try:
                await interaction.response.defer()
            except Exception:
                pass

        user = interaction.user
        user_name = getattr(user, "display_name", user.name)
        q_msg_id = interaction.message.id if interaction.message else 0
        try:
            sent_q = await channel.send(f"❓ **{user_name}**: {question}")
            q_msg_id = sent_q.id
        except Exception:
            pass

        asyncio.create_task(
            _process(bot, channel, user.id, q_msg_id, user_name, question)
        )


# ─────────────────────────────────────────────────────────────
# Feed / Monitor button action dispatcher
# custom_id format: "(fd|mon):{action}:{channel_id}:{msg_id_or_user_id}"
# ─────────────────────────────────────────────────────────────

async def _handle_feed_action(
    bot:         discord.Client,
    interaction: discord.Interaction,
    data:        str,
    lang:        str = DEFAULT_LANG,
) -> None:
    parts = data.split(":")
    if len(parts) != 4:
        await interaction.response.send_message(t("toast.invalid_data", lang), ephemeral=True)
        return

    _, action, raw_cid, raw_id = parts
    try:
        channel_id = int(raw_cid)
        tgt_id     = int(raw_id)
    except ValueError:
        await interaction.response.send_message(t("toast.invalid_id", lang), ephemeral=True)
        return

    # Reply opens a native Discord Modal immediately!
    if action == "rep":
        await interaction.response.send_modal(FeedReplyModal(bot, channel_id, tgt_id, lang))
        return

    try:
        ch = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
    except Exception as e:
        await interaction.response.send_message(f"❌ {e}", ephemeral=True)
        return

    guild = getattr(ch, "guild", None)

    if action == "del":
        try:
            await ch.get_partial_message(tgt_id).delete()
            await interaction.response.send_message(t("toast.deleted", lang), ephemeral=True)
            if interaction.message:
                try:
                    await interaction.message.edit(view=None)
                except Exception:
                    pass
        except Exception as e:
            await interaction.response.send_message(f"❌ {e}", ephemeral=True)

    elif action == "pin":
        try:
            msg = await ch.fetch_message(tgt_id)
            await msg.pin(reason="Feed/Monitor action by owner")
            await interaction.response.send_message(t("toast.pinned", lang), ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ {e}", ephemeral=True)

    elif action == "warn":
        scope_id = guild.id if guild else channel_id
        count = state.warn_add(scope_id, tgt_id)
        max_w = state.get_max_warns()
        msg_text = t("feed.warn.msg", lang, uid=tgt_id, count=count, max=max_w)
        if count >= max_w and guild is not None:
            try:
                await guild.ban(discord.Object(id=tgt_id), reason=f"Auto-ban ({max_w} warnings)")
                state.warn_reset(scope_id, tgt_id)
                msg_text += t("feed.warn.banned", lang)
            except Exception as e:
                msg_text += t("feed.warn.ban_fail", lang, err=e)
        await interaction.response.send_message(f"⚠️ {count}/{max_w}", ephemeral=True)
        try:
            await ch.send(msg_text)
        except Exception:
            pass

    elif action == "mute":
        if guild is None:
            await interaction.response.send_message(t("tools.no_guild", lang), ephemeral=True)
            return
        try:
            member = guild.get_member(tgt_id) or await guild.fetch_member(tgt_id)
            until = datetime.now(timezone.utc) + timedelta(hours=1)
            await member.timeout(until, reason="Feed/Monitor 1h timeout by owner")
            await interaction.response.send_message("🔇 Timed out 1h.", ephemeral=True)
            await ch.send(t("feed.mute.msg", lang, uid=tgt_id))
        except Exception as e:
            await interaction.response.send_message(f"❌ {e}", ephemeral=True)

    elif action == "ban":
        if guild is None:
            await interaction.response.send_message(t("tools.no_guild", lang), ephemeral=True)
            return
        try:
            await guild.ban(discord.Object(id=tgt_id), reason="Feed/Monitor ban by owner")
            await interaction.response.send_message("🚫 Banned.", ephemeral=True)
            await ch.send(t("feed.ban.msg", lang, uid=tgt_id))
            if interaction.message:
                try:
                    await interaction.message.edit(view=None)
                except Exception:
                    pass
        except Exception as e:
            await interaction.response.send_message(f"❌ {e}", ephemeral=True)

    else:
        await interaction.response.send_message(t("toast.unknown_action", lang), ephemeral=True)
