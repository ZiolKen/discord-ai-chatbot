"""
Discord event & UI interaction handlers for the Personal AI Assistant:
  - handle_message               : text, voice messages, embeds, attachments, stickers, replied media, Discord message links
  - handle_message_edit          : update channel history cache on edits
  - handle_member_event          : passive user directory learning (join/update/remove)
  - handle_component_interaction : stateless button clicks (model, thinking, follow-up)
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import time as _time
from typing import Optional

import discord
from discord.ext import commands

import bot_identity
import config
import file_process
import group_context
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
# Channel conversation key helper (every Discord channel & thread has a unique ID)
# ─────────────────────────────────────────────────────────────

def channel_conv_info(channel, user_id: int) -> tuple[str, int, bool]:
    """
    Compute (conv_id, channel_id, is_private) consistently across handlers.py and commands.py.
    Discord gives every text channel and thread its own unique snowflake channel.id.
    """
    is_private = isinstance(channel, discord.DMChannel)
    cid = state.conv_id(channel.id, user_id, is_private)
    return cid, channel.id, is_private


def channel_conv_id(channel, user_id: int) -> str:
    return channel_conv_info(channel, user_id)[0]


# ─────────────────────────────────────────────────────────────
# Text, Embed, Voice-Message, Sticker & Media extraction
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
    """Extract text, voice-message hint, embeds, attachments, stickers & forwards."""
    parts: list[str] = []
    content = utils.strip_bot_mention(msg.content or "", bot_id)
    if content:
        parts.append(content)

    # Native Discord Voice Message detection (IS_VOICE_MESSAGE flag)
    if getattr(getattr(msg, "flags", None), "voice", False):
        parts.append("[🎤 Discord Voice Message from Owner — listen to the attached audio and respond directly]")

    # Forwarded snapshots (discord.py 2.5+)
    for sn in (getattr(msg, "message_snapshots", None) or []):
        sc = (getattr(sn, "content", "") or "").strip()
        if sc:
            parts.append(f"[↪️ forwarded]: {sc}")
        for emb in (getattr(sn, "embeds", None) or []):
            et = utils.format_embed_text(emb)
            if et:
                parts.append(f"[↪️ forwarded embed]\n{et}")

    # Rich embeds on this message
    for emb in (msg.embeds or []):
        et = utils.format_embed_text(emb)
        if et:
            parts.append(f"[📦 Embed]\n{et}")

    # Attachments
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

    # Stickers (include format + URL so AI knows full metadata)
    for st in (msg.stickers or []):
        fmt = getattr(st.format, "name", str(st.format))
        parts.append(f"[🎭 sticker: {st.name} (id={st.id}, format={fmt}, url={st.url})]")

    merged = "\n".join(parts).strip()
    return merged or None


async def _extract_media(
    msg:       discord.Message,
    lang:      str = "en",
    max_items: int = 10,
) -> tuple[list[dict], Optional[str]]:
    """Download & inspect Discord attachments and visual stickers on `msg` for Gemini."""
    media_parts: list[dict] = []
    extra_texts: list[str]  = []
    count = 0

    for att in (msg.attachments or []):
        if count >= max_items:
            break
        try:
            result = await file_process.process_incoming_attachment(att, lang)
        except Exception as e:
            logger.warning("[_extract_media] process_incoming_attachment failed (%s): %s", att.filename, e)
            continue
        if result.media_part:
            media_parts.append(result.media_part)
            count += 1
        if result.extra_text:
            header = t("file.content_header", lang, filename=att.filename)
            extra_texts.append(f"{header}\n{result.extra_text}")
            count += 1

    for st in (msg.stickers or []):
        if count >= max_items:
            break
        try:
            result = await file_process.process_incoming_sticker(st)
        except Exception as e:
            logger.warning("[_extract_media] process_incoming_sticker failed (%s): %s", st.name, e)
            continue
        if result.media_part:
            media_parts.append(result.media_part)
            count += 1

    extra_text = "\n\n".join(extra_texts) if extra_texts else None
    return media_parts, extra_text


async def _resolve_linked_messages(
    bot:  discord.Client,
    text: str,
    lang: str,
) -> tuple[str, list[dict]]:
    """
    Auto-resolve up to 3 Discord message links pasted in Owner's prompt,
    including content, embeds, and up to 2 media/sticker parts per linked message.
    """
    links = utils.extract_message_links(text or "")[:3]
    if not links:
        return "", []

    blocks: list[str] = []
    media_parts: list[dict] = []

    for _gid, cid, mid in links:
        try:
            ch = bot.get_channel(cid) or await bot.fetch_channel(cid)
            if ch is None or not hasattr(ch, "fetch_message"):
                continue
            linked = await ch.fetch_message(mid)
            author = linked.author
            aname = getattr(author, "display_name", None) or getattr(author, "name", "User")
            ch_name = getattr(ch, "name", None) or f"DM-{cid}"

            body_bits: list[str] = []
            if linked.content:
                body_bits.append(linked.content[:1500])
            for emb in (linked.embeds or []):
                et = utils.format_embed_text(emb)
                if et:
                    body_bits.append(f"[Embed]\n{et[:800]}")
            for att in (linked.attachments or []):
                body_bits.append(f"[Attachment: {att.filename} ({att.url})]")
            for st in (linked.stickers or []):
                body_bits.append(f"[Sticker: {st.name}]")

            body = "\n".join(body_bits).strip() or "(empty message)"
            blocks.append(
                f"[Referenced Discord Message Link: {linked.jump_url} | #{ch_name} | "
                f"{aname} (user_id={author.id})]\n{body}"
            )

            lm, lextra = await _extract_media(linked, lang, max_items=2)
            if lm:
                media_parts.extend(lm)
            if lextra:
                blocks.append(lextra)
        except Exception as e:
            logger.debug("[_resolve_linked_messages] failed %s/%s: %s", cid, mid, e)

    return ("\n\n".join(blocks) if blocks else ""), media_parts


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
    cid, _chan_id, is_private = channel_conv_info(channel, user_id)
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
        is_thread    = isinstance(channel, discord.Thread),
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

    # ── Ignore DMs from non-owners ────────────────────────────
    if is_private and not is_owner:
        return

    # ── [CHANNEL CONTEXT] Record every guild channel message ──
    if not is_private:
        await group_context.record_incoming(msg)

    # ── Prefix commands (Owner-only) ──────────────────────────
    raw_content = (msg.content or "").strip()
    if COMMAND_PREFIX and raw_content.startswith(COMMAND_PREFIX):
        if is_owner:
            await bot.process_commands(msg)
            return

    # Ignore other bots for AI triggers (still recorded in group_context above)
    if author.bot and not is_owner:
        return

    bot_id = bot.user.id if bot.user else 0

    # ── Non-owner: store context only, NEVER reply ────────────
    if not is_owner:
        text = _extract_text(msg, bot_id)
        if text is not None and not is_private and config.GROUP_CONTEXT_ENABLED:
            cid = channel_conv_id(channel, author.id)
            user_name = getattr(author, "display_name", author.name)
            state.push_context(cid, user_name, text)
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
            lang = state.get_lang(channel_conv_id(channel, author.id))
            await msg.reply("Mình nghe đây, bạn cần giúp gì nào? 👂" if lang == "vi" else "I'm here! How can I help? 👂")
        return

    user_name = getattr(author, "display_name", author.name)

    # Record owner's non-triggering guild messages into shared context
    if not is_private and config.GROUP_CONTEXT_ENABLED and not should_respond:
        cid = channel_conv_id(channel, author.id)
        state.push_context(cid, user_name, text)
        return

    if not should_respond:
        return

    lang_for_media = state.get_lang(channel_conv_id(channel, author.id))
    media_parts: list[dict] = []

    # ── Replied-to message metadata + embeds + media ──────────
    if replied_msg is not None:
        ru = replied_msg.author
        who = (
            f"{getattr(ru, 'display_name', ru.name)} "
            f"(user_id={ru.id}" + (f", @{ru.name}" if ru.name else "") + ")"
        )
        rep_bits: list[str] = []
        if replied_msg.content:
            rep_bits.append(replied_msg.content[:800])
        for emb in (replied_msg.embeds or []):
            et = utils.format_embed_text(emb)
            if et:
                rep_bits.append(f"[Embed]\n{et[:600]}")
        rep_summary = "\n".join(rep_bits).strip() or "(non-text message)"
        text = (
            f"[Reply to {who} | msg_id={replied_msg.id} | {replied_msg.jump_url}]\n"
            f"{rep_summary}\n"
            f"---\n{text}"
        )

        # Also extract attachments/stickers from the replied message so "dịch ảnh này" works!
        rep_media, rep_extra = await _extract_media(replied_msg, lang_for_media, max_items=3)
        if rep_media:
            media_parts.extend(rep_media)
        if rep_extra:
            text = f"{text}\n\n{rep_extra}"

    # ── Auto-resolve pasted Discord message links ─────────────
    link_block, link_media = await _resolve_linked_messages(bot, msg.content or "", lang_for_media)
    if link_block:
        text = f"{text}\n\n{link_block}"
    if link_media:
        media_parts.extend(link_media)

    # ── Download & process inbound attachments + stickers ─────
    own_media, own_extra = await _extract_media(msg, lang_for_media, max_items=10)
    if own_media:
        media_parts.extend(own_media)
    if own_extra:
        text = f"{text}\n\n{own_extra}"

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
    if before.content == after.content and len(before.attachments) == len(after.attachments):
        return
    if isinstance(after.channel, discord.DMChannel):
        return
    await group_context.record_incoming(after)


async def handle_member_event(member: discord.Member) -> None:
    """Passively learn member id/username/display_name on join/update/remove."""
    if member:
        state.remember_user(member.id, member.name, member.display_name)


# ─────────────────────────────────────────────────────────────
# Stateless button interaction router (works across restarts!)
# ─────────────────────────────────────────────────────────────

async def handle_component_interaction(bot: discord.Client,
                                       interaction: discord.Interaction) -> None:
    if interaction.type != discord.InteractionType.component:
        return
    data = (interaction.data or {}).get("custom_id", "")
    if not data or not data.startswith(("setmodel:", "thinking:", "fu:")):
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
