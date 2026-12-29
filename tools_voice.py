"""
tools_voice.py — Discord Voice engine for Personal AI Assistant:
  • Join / move / leave Voice & Stage channels (auto-detects Owner's active VC even from DM!)
  • Natural Neural TTS via edge-tts (auto Vietnamese/English voice selection + aliases)
  • Audio / YouTube / radio stream playback via yt-dlp + FFmpeg (system ffmpeg or imageio-ffmpeg)
  • Per-guild playback queue, volume control, pause/resume/skip/stop/status
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import tempfile
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Optional, TYPE_CHECKING
from urllib.parse import urlparse

import discord

import config
import utils

if TYPE_CHECKING:
    from tools_discord import DiscordContext

logger = logging.getLogger(__name__)

_VOICE_TEMP_PREFIX = "dcbot_voice_"
_FFMPEG_BEFORE_REMOTE = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
_FFMPEG_OPTS = "-vn"
_DIRECT_AUDIO_EXTS = (".mp3", ".wav", ".ogg", ".opus", ".flac", ".m4a", ".aac", ".webm")

_VI_CHARS_RE = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
    re.IGNORECASE,
)

_VOICE_ALIASES: dict[str, str] = {
    "vi":        "vi-VN-HoaiMyNeural",
    "vi-female": "vi-VN-HoaiMyNeural",
    "nu":        "vi-VN-HoaiMyNeural",
    "nữ":        "vi-VN-HoaiMyNeural",
    "vi-male":   "vi-VN-NamMinhNeural",
    "nam":       "vi-VN-NamMinhNeural",
    "en":        "en-US-AriaNeural",
    "en-female": "en-US-AriaNeural",
    "en-male":   "en-US-GuyNeural",
}


def get_ffmpeg_executable() -> str:
    """Resolve system ffmpeg first, falling back to imageio-ffmpeg static wheel binary."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _pick_tts_voice(text: str, voice: str = "", lang: str = "en") -> str:
    v = (voice or "").strip()
    if v:
        return _VOICE_ALIASES.get(v.lower(), v)
    if _VI_CHARS_RE.search(text or ""):
        return config.TTS_VOICE_VI
    if lang == "vi":
        return config.TTS_VOICE_VI
    return config.TTS_VOICE_EN


@dataclass
class AudioTrack:
    title:              str
    source_path_or_url: str
    is_local_temp:      bool = False
    webpage_url:        str  = ""


@dataclass
class GuildVoiceSession:
    queue:   deque[AudioTrack] = field(default_factory=deque)
    current: Optional[AudioTrack] = None
    volume:  float = 1.0
    lock:    asyncio.Lock = field(default_factory=asyncio.Lock)


_sessions: dict[int, GuildVoiceSession] = {}


def _get_session(guild_id: int) -> GuildVoiceSession:
    sess = _sessions.get(guild_id)
    if sess is None:
        sess = GuildVoiceSession()
        _sessions[guild_id] = sess
    return sess


def _unlink_silent(path: str) -> None:
    if not path:
        return
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass


def _find_voice_channel_in_guild(guild: discord.Guild, channel_arg: str):
    raw = (channel_arg or "").strip()
    if not raw:
        return None
    cid = utils.parse_channel_id(raw)
    candidates = list(guild.voice_channels) + list(getattr(guild, "stage_channels", []))
    if cid:
        for ch in candidates:
            if ch.id == cid:
                return ch
    q = raw.lstrip("#").lower()
    for ch in candidates:
        if ch.name.lower() == q:
            return ch
    for ch in candidates:
        if q in ch.name.lower():
            return ch
    return None


async def _resolve_voice_target(
    bot:         discord.Client,
    guild_id:    Optional[int],
    user_id:     int,
    channel_arg: str = "",
) -> tuple[Optional[discord.Guild], Optional[Any], Optional[str]]:
    """
    Find target (guild, voice_or_stage_channel, error_msg).
    Works even when invoked from DM by scanning bot.guilds for the Owner's active voice channel!
    """
    guild = bot.get_guild(guild_id) if guild_id else None

    # 1. Explicit channel argument
    if channel_arg:
        if guild is not None:
            vc_ch = _find_voice_channel_in_guild(guild, channel_arg)
            if vc_ch is not None:
                return guild, vc_ch, None
        # Search across all bot guilds (useful from DM)
        for g in bot.guilds:
            vc_ch = _find_voice_channel_in_guild(g, channel_arg)
            if vc_ch is not None:
                return g, vc_ch, None
        return None, None, f"Voice channel '{channel_arg}' not found."

    # 2. Owner's current voice channel in current guild
    if guild is not None:
        member = guild.get_member(user_id)
        if member is None:
            try:
                member = await guild.fetch_member(user_id)
            except Exception:
                member = None
        if member and member.voice and member.voice.channel:
            return guild, member.voice.channel, None

    # 3. Scan all guilds for Owner's active voice state (enables DM voice control!)
    for g in bot.guilds:
        m = g.get_member(user_id)
        if m and m.voice and m.voice.channel:
            return g, m.voice.channel, None

    # 4. If bot is already connected in current guild (or only 1 guild), reuse that
    if guild is not None and guild.voice_client and guild.voice_client.is_connected():
        return guild, guild.voice_client.channel, None
    if len(bot.voice_clients) == 1 and bot.voice_clients[0].is_connected():
        vc = bot.voice_clients[0]
        return vc.guild, vc.channel, None

    return None, None, "no_voice_channel"


async def _ensure_connected(
    bot:         discord.Client,
    guild_id:    Optional[int],
    user_id:     int,
    channel_arg: str = "",
    lang:        str = "en",
) -> tuple[Optional[discord.VoiceClient], Optional[str]]:
    guild, target_ch, err = await _resolve_voice_target(bot, guild_id, user_id, channel_arg)
    if err or guild is None or target_ch is None:
        if err == "no_voice_channel":
            msg = (
                "❌ Bạn chưa ở trong kênh Voice nào. Hãy vào 1 kênh Voice hoặc truyền tên/ID kênh Voice."
                if lang == "vi" else
                "❌ You are not in a voice channel. Join a voice channel or specify a voice channel name/ID."
            )
            return None, msg
        return None, f"❌ {err}"

    try:
        vc = guild.voice_client
        if vc and vc.is_connected():
            if vc.channel.id != target_ch.id:
                await vc.move_to(target_ch)
        else:
            vc = await target_ch.connect(self_deaf=True, timeout=20.0)

        # Auto-unsuppress in Stage Channels if bot has permission
        if isinstance(target_ch, discord.StageChannel):
            try:
                me = guild.me
                if me and me.voice and me.voice.suppress:
                    await me.edit(suppress=False)
            except Exception:
                pass
        return vc, None
    except Exception as e:
        logger.error("[voice] connect failed: %s", e)
        return None, (
            f"❌ Không thể kết nối kênh Voice: {e}"
            if lang == "vi" else
            f"❌ Failed to connect to voice channel: {e}"
        )


async def _play_next(bot: discord.Client, guild_id: int) -> None:
    sess = _get_session(guild_id)
    async with sess.lock:
        guild = bot.get_guild(guild_id)
        vc = guild.voice_client if guild else None
        if vc is None or not vc.is_connected():
            sess.current = None
            while sess.queue:
                tr = sess.queue.popleft()
                if tr.is_local_temp:
                    _unlink_silent(tr.source_path_or_url)
            return

        if vc.is_playing() or vc.is_paused():
            return

        if not sess.queue:
            sess.current = None
            return

        track = sess.queue.popleft()
        sess.current = track
        ffmpeg_exe = get_ffmpeg_executable()

        try:
            if track.is_local_temp:
                # NEVER pass -reconnect on local files (FFmpeg rejects it!)
                audio = discord.FFmpegPCMAudio(
                    track.source_path_or_url,
                    executable=ffmpeg_exe,
                    options=_FFMPEG_OPTS,
                )
            else:
                audio = discord.FFmpegPCMAudio(
                    track.source_path_or_url,
                    executable=ffmpeg_exe,
                    before_options=_FFMPEG_BEFORE_REMOTE,
                    options=_FFMPEG_OPTS,
                )
            source = discord.PCMVolumeTransformer(audio, volume=sess.volume)
        except Exception as e:
            logger.error("[voice] FFmpeg source error for '%s': %s", track.title, e)
            if track.is_local_temp:
                _unlink_silent(track.source_path_or_url)
            sess.current = None
            asyncio.create_task(_play_next(bot, guild_id))
            return

        def _after_play(error: Optional[Exception]) -> None:
            if error:
                logger.warning("[voice] Playback error for '%s': %s", track.title, error)
            if track.is_local_temp:
                _unlink_silent(track.source_path_or_url)
            # Runs on Discord's audio thread — schedule safely on the asyncio event loop!
            try:
                bot.loop.call_soon_threadsafe(lambda: asyncio.create_task(_play_next(bot, guild_id)))
            except Exception:
                pass

        vc.play(source, after=_after_play)


# ─────────────────────────────────────────────────────────────
# Public Voice Actions (shared by commands.py and AI tools)
# ─────────────────────────────────────────────────────────────

async def voice_join(
    bot:         discord.Client,
    guild_id:    Optional[int],
    user_id:     int,
    channel_arg: str = "",
    lang:        str = "en",
) -> str:
    vc, err = await _ensure_connected(bot, guild_id, user_id, channel_arg, lang)
    if err or vc is None:
        return err or "❌ Failed to join voice."
    ch_name = getattr(vc.channel, "name", str(vc.channel.id))
    if lang == "vi":
        return f"🔊 Đã kết nối kênh Voice **#{ch_name}** (`{vc.guild.name}`)."
    return f"🔊 Connected to voice channel **#{ch_name}** (`{vc.guild.name}`)."


async def voice_leave(
    bot:      discord.Client,
    guild_id: Optional[int],
    user_id:  int,
    lang:     str = "en",
) -> str:
    vc = None
    if guild_id:
        g = bot.get_guild(guild_id)
        vc = g.voice_client if g else None
    if vc is None:
        # Check if bot is connected in a guild where Owner is, or any single VC
        for candidate in list(bot.voice_clients):
            if candidate.is_connected():
                vc = candidate
                break

    if vc is None or not vc.is_connected():
        return "ℹ️ Bot hiện không ở trong kênh Voice nào." if lang == "vi" else "ℹ️ Bot is not connected to any voice channel."

    gid = vc.guild.id
    ch_name = getattr(vc.channel, "name", str(vc.channel.id))
    sess = _get_session(gid)
    while sess.queue:
        tr = sess.queue.popleft()
        if tr.is_local_temp:
            _unlink_silent(tr.source_path_or_url)
    sess.current = None

    try:
        if vc.is_playing() or vc.is_paused():
            vc.stop()
        await vc.disconnect(force=False)
    except Exception as e:
        logger.warning("[voice] disconnect error: %s", e)

    return (
        f"👋 Đã rời kênh Voice **#{ch_name}**."
        if lang == "vi" else
        f"👋 Disconnected from voice channel **#{ch_name}**."
    )


async def voice_speak(
    bot:         discord.Client,
    guild_id:    Optional[int],
    user_id:     int,
    text:        str,
    voice:       str = "",
    rate:        str = "+0%",
    channel_arg: str = "",
    lang:        str = "en",
) -> str:
    clean = (text or "").strip()
    if not clean:
        return "❌ Thiếu nội dung cần đọc." if lang == "vi" else "❌ Missing text to speak."
    clean = clean[:1500]

    vc, err = await _ensure_connected(bot, guild_id, user_id, channel_arg, lang)
    if err or vc is None:
        return err or "❌ Not connected to voice."

    try:
        import edge_tts
    except ImportError:
        return "❌ Gói `edge-tts` chưa được cài đặt." if lang == "vi" else "❌ `edge-tts` package is not installed."

    chosen_voice = _pick_tts_voice(clean, voice, lang)
    safe_rate = rate.strip() if (rate and re.fullmatch(r"[+-]\d{1,3}%", rate.strip())) else "+0%"
    tmp_path = os.path.join(tempfile.gettempdir(), f"{_VOICE_TEMP_PREFIX}{uuid.uuid4().hex}.mp3")

    try:
        communicate = edge_tts.Communicate(clean, chosen_voice, rate=safe_rate)
        await communicate.save(tmp_path)
    except Exception as e:
        _unlink_silent(tmp_path)
        logger.error("[voice] edge-tts synthesis failed: %s", e)
        return f"❌ Lỗi tổng hợp giọng nói (TTS): {e}" if lang == "vi" else f"❌ TTS synthesis failed: {e}"

    sess = _get_session(vc.guild.id)
    title = f"TTS: {clean[:45]}{'…' if len(clean) > 45 else ''}"
    sess.queue.append(AudioTrack(title=title, source_path_or_url=tmp_path, is_local_temp=True))
    queued = vc.is_playing() or vc.is_paused()
    await _play_next(bot, vc.guild.id)

    ch_name = getattr(vc.channel, "name", str(vc.channel.id))
    if queued:
        return (
            f"🗣️ Đã thêm vào hàng đợi đọc tại **#{ch_name}** (`{chosen_voice}`)."
            if lang == "vi" else
            f"🗣️ Queued TTS in **#{ch_name}** (`{chosen_voice}`)."
        )
    return (
        f"🗣️ Đang đọc tại **#{ch_name}** (`{chosen_voice}`)."
        if lang == "vi" else
        f"🗣️ Speaking in **#{ch_name}** (`{chosen_voice}`)."
    )


def _is_direct_audio_url(s: str) -> bool:
    if not s.startswith(("http://", "https://")):
        return False
    path = urlparse(s).path.lower()
    return any(path.endswith(ext) for ext in _DIRECT_AUDIO_EXTS)


async def _extract_audio_with_ytdlp(query_or_url: str) -> tuple[Optional[AudioTrack], Optional[str]]:
    try:
        import yt_dlp
    except ImportError:
        return None, "Gói `yt-dlp` chưa được cài đặt."

    ydl_opts = {
        "format":         "bestaudio/best",
        "noplaylist":     True,
        "quiet":          True,
        "no_warnings":    True,
        "default_search": "ytsearch",
        "extract_flat":   False,
    }

    def _run():
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(query_or_url, download=False)
            if not info:
                return None
            if "entries" in info:
                entries = [e for e in (info.get("entries") or []) if e]
                if not entries:
                    return None
                info = entries[0]
            stream_url = info.get("url")
            if not stream_url:
                return None
            return AudioTrack(
                title=info.get("title") or query_or_url[:60],
                source_path_or_url=stream_url,
                is_local_temp=False,
                webpage_url=info.get("webpage_url") or "",
            )

    loop = asyncio.get_running_loop()
    try:
        track = await loop.run_in_executor(None, _run)
        if track is None:
            return None, "Không tìm thấy nguồn audio phù hợp."
        return track, None
    except Exception as e:
        logger.error("[voice] yt-dlp failed (%s): %s", query_or_url[:80], e)
        return None, str(e)


async def voice_play(
    bot:          discord.Client,
    guild_id:     Optional[int],
    user_id:      int,
    query_or_url: str,
    channel_arg:  str = "",
    lang:         str = "en",
) -> str:
    q = (query_or_url or "").strip()
    if not q:
        return "❌ Thiếu URL hoặc tên bài/audio cần phát." if lang == "vi" else "❌ Missing audio URL or search query."

    vc, err = await _ensure_connected(bot, guild_id, user_id, channel_arg, lang)
    if err or vc is None:
        return err or "❌ Not connected to voice."

    if _is_direct_audio_url(q):
        from tools_web import _is_safe_url
        safe, reason = _is_safe_url(q)
        if not safe:
            return f"❌ URL bị chặn: {reason}"
        title = os.path.basename(urlparse(q).path) or "Audio Stream"
        track = AudioTrack(title=title, source_path_or_url=q, is_local_temp=False, webpage_url=q)
    else:
        track, y_err = await _extract_audio_with_ytdlp(q)
        if track is None:
            return (
                f"❌ Không phát được audio: {y_err}"
                if lang == "vi" else
                f"❌ Could not load audio: {y_err}"
            )

    sess = _get_session(vc.guild.id)
    queued = vc.is_playing() or vc.is_paused()
    sess.queue.append(track)
    await _play_next(bot, vc.guild.id)

    ch_name = getattr(vc.channel, "name", str(vc.channel.id))
    link = f" (<{track.webpage_url}>)" if track.webpage_url else ""
    if queued:
        return (
            f"🎵 Đã thêm vào hàng đợi tại **#{ch_name}**: **{track.title}**{link} (vị trí #{len(sess.queue)})"
            if lang == "vi" else
            f"🎵 Queued in **#{ch_name}**: **{track.title}**{link} (position #{len(sess.queue)})"
        )
    return (
        f"▶️ Đang phát tại **#{ch_name}**: **{track.title}**{link}"
        if lang == "vi" else
        f"▶️ Now playing in **#{ch_name}**: **{track.title}**{link}"
    )


async def voice_control(
    bot:      discord.Client,
    guild_id: Optional[int],
    user_id:  int,
    action:   str = "status",
    volume:   Optional[float] = None,
    lang:     str = "en",
) -> str:
    act = (action or "status").strip().lower()

    guild = bot.get_guild(guild_id) if guild_id else None
    vc = guild.voice_client if guild else None
    if vc is None:
        for candidate in list(bot.voice_clients):
            if candidate.is_connected():
                vc = candidate
                guild = candidate.guild
                break

    if act == "status":
        lines: list[str] = []
        if vc and vc.is_connected():
            sess = _get_session(vc.guild.id)
            state_lbl = "⏸️ Paused" if vc.is_paused() else ("▶️ Playing" if vc.is_playing() else "💤 Idle")
            cur = sess.current.title if sess.current else "—"
            lines.append(
                f"🔊 Voice: **#{vc.channel.name}** (`{vc.guild.name}`) · {state_lbl} · Vol `{int(sess.volume * 100)}%`"
            )
            lines.append(f"🎵 Current: **{cur}** · Queue: `{len(sess.queue)}`")
        else:
            lines.append("🔇 Bot chưa kết nối kênh Voice." if lang == "vi" else "🔇 Bot is not connected to any voice channel.")

        target_guilds = [guild] if guild else list(bot.guilds)[:3]
        for g in target_guilds:
            if not g:
                continue
            active_vcs = [
                f"• #{ch.name}: " + ", ".join(m.display_name for m in ch.members)
                for ch in list(g.voice_channels) + list(getattr(g, "stage_channels", []))
                if ch.members
            ]
            if active_vcs:
                lines.append(f"👥 **{g.name}** active voice:\n" + "\n".join(active_vcs))
        return "\n".join(lines)

    if vc is None or not vc.is_connected():
        return "ℹ️ Bot hiện không ở trong kênh Voice nào." if lang == "vi" else "ℹ️ Bot is not in a voice channel."

    sess = _get_session(vc.guild.id)

    if act == "pause":
        if vc.is_playing():
            vc.pause()
            return "⏸️ Đã tạm dừng phát." if lang == "vi" else "⏸️ Playback paused."
        return "ℹ️ Hiện không có gì đang phát." if lang == "vi" else "ℹ️ Nothing is currently playing."

    if act == "resume":
        if vc.is_paused():
            vc.resume()
            return "▶️ Đã tiếp tục phát." if lang == "vi" else "▶️ Playback resumed."
        return "ℹ️ Audio không ở trạng thái tạm dừng." if lang == "vi" else "ℹ️ Playback is not paused."

    if act == "skip":
        if vc.is_playing() or vc.is_paused():
            vc.stop()
            return "⏭️ Đã bỏ qua bài hiện tại." if lang == "vi" else "⏭️ Skipped current track."
        return "ℹ️ Không có gì để bỏ qua." if lang == "vi" else "ℹ️ Nothing to skip."

    if act == "stop":
        while sess.queue:
            tr = sess.queue.popleft()
            if tr.is_local_temp:
                _unlink_silent(tr.source_path_or_url)
        sess.current = None
        if vc.is_playing() or vc.is_paused():
            vc.stop()
        return "⏹️ Đã dừng phát và xóa hàng đợi." if lang == "vi" else "⏹️ Stopped playback and cleared queue."

    if act == "queue":
        lines = []
        if sess.current:
            lines.append(f"▶️ **Now:** {sess.current.title}")
        if sess.queue:
            for i, tr in enumerate(list(sess.queue)[:15], 1):
                lines.append(f"{i}. {tr.title}")
        return "\n".join(lines) if lines else ("📭 Hàng đợi trống." if lang == "vi" else "📭 Queue is empty.")

    if act in ("volume", "vol"):
        if volume is None:
            return f"🔊 Volume: `{int(sess.volume * 100)}%`"
        try:
            pct = max(0, min(200, int(float(volume))))
        except (TypeError, ValueError):
            return "❌ Volume phải từ 0 đến 200." if lang == "vi" else "❌ Volume must be between 0 and 200."
        sess.volume = pct / 100.0
        if vc.source and isinstance(vc.source, discord.PCMVolumeTransformer):
            vc.source.volume = sess.volume
        return f"🔊 Đã chỉnh âm lượng: **{pct}%**" if lang == "vi" else f"🔊 Volume set to **{pct}%**."

    return "❌ Action hợp lệ: `status`, `pause`, `resume`, `skip`, `stop`, `queue`, `volume`."


async def cleanup_all(bot: discord.Client) -> None:
    """Cleanly disconnect all active voice clients on bot shutdown."""
    for vc in list(bot.voice_clients):
        try:
            sess = _sessions.pop(vc.guild.id, None)
            if sess:
                while sess.queue:
                    tr = sess.queue.popleft()
                    if tr.is_local_temp:
                        _unlink_silent(tr.source_path_or_url)
            if vc.is_playing() or vc.is_paused():
                vc.stop()
            await vc.disconnect(force=True)
        except Exception:
            pass


def active_voice_summary(bot: discord.Client) -> str:
    """Short one-line summary for !status embed."""
    active = [vc for vc in bot.voice_clients if vc.is_connected()]
    if not active:
        return "Idle"
    parts = []
    for vc in active[:3]:
        sess = _get_session(vc.guild.id)
        cur = f" — {sess.current.title[:28]}" if sess.current else ""
        parts.append(f"#{vc.channel.name}{cur}")
    return ", ".join(parts)


# ─────────────────────────────────────────────────────────────
# Gemini Tool Declarations & Handlers
# ─────────────────────────────────────────────────────────────

VOICE_TOOL_DECLS: list[dict] = [
    {
        "name": "dc_voice_join",
        "description": (
            "Join a Discord Voice or Stage channel. If channel_id is omitted, automatically "
            "finds and joins the voice channel the Owner is currently in (even when invoked from DM)."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "channel_id": {"type": "STRING", "description": "Voice channel ID, <#id>, or name (optional; blank = Owner's current VC)"},
            },
        },
    },
    {
        "name": "dc_voice_leave",
        "description": "Stop playback, clear the queue, and disconnect the bot from the Discord voice channel.",
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        },
    },
    {
        "name": "dc_voice_speak",
        "description": (
            "Speak text aloud in a Discord voice channel using natural Neural TTS (edge-tts). "
            "Automatically detects Vietnamese vs English and joins the Owner's voice channel if not connected yet."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "text":       {"type": "STRING", "description": "Text to speak aloud"},
                "voice":      {"type": "STRING", "description": "Optional voice alias ('vi', 'vi-male', 'en', 'en-male') or edge-tts voice ID"},
                "rate":       {"type": "STRING", "description": "Speech rate adjustment like '+10%' or '-10%' (default '+0%')"},
                "channel_id": {"type": "STRING", "description": "Optional voice channel ID/name (blank = Owner's current VC)"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "dc_voice_play",
        "description": (
            "Play or queue audio in a Discord voice channel from a direct audio URL (.mp3/.wav/.ogg) "
            "OR a YouTube/SoundCloud URL or search query (via yt-dlp). Auto-joins Owner's voice channel."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "source":     {"type": "STRING", "description": "Audio URL, YouTube/SoundCloud URL, or search query"},
                "channel_id": {"type": "STRING", "description": "Optional voice channel ID/name (blank = Owner's current VC)"},
            },
            "required": ["source"],
        },
    },
    {
        "name": "dc_voice_control",
        "description": (
            "Control Discord voice playback or inspect active voice channels: "
            "action = status | pause | resume | skip | stop | queue | volume."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "One of: status, pause, resume, skip, stop, queue, volume"},
                "volume": {"type": "NUMBER", "description": "Volume percentage 0–200 (used when action='volume')"},
            },
            "required": ["action"],
        },
    },
]


async def dc_voice_join(ctx: "DiscordContext", channel_id: str = "") -> str:
    return await voice_join(ctx.bot, ctx.guild_id, ctx.user_id, channel_id, ctx.lang)


async def dc_voice_leave(ctx: "DiscordContext") -> str:
    return await voice_leave(ctx.bot, ctx.guild_id, ctx.user_id, ctx.lang)


async def dc_voice_speak(ctx: "DiscordContext", text: str, voice: str = "",
                         rate: str = "+0%", channel_id: str = "") -> str:
    return await voice_speak(ctx.bot, ctx.guild_id, ctx.user_id, text, voice, rate, channel_id, ctx.lang)


async def dc_voice_play(ctx: "DiscordContext", source: str, channel_id: str = "") -> str:
    return await voice_play(ctx.bot, ctx.guild_id, ctx.user_id, source, channel_id, ctx.lang)


async def dc_voice_control(ctx: "DiscordContext", action: str = "status",
                           volume: Optional[float] = None) -> str:
    return await voice_control(ctx.bot, ctx.guild_id, ctx.user_id, action, volume, ctx.lang)


VOICE_HANDLERS: dict[str, Any] = {
    "dc_voice_join":    dc_voice_join,
    "dc_voice_leave":   dc_voice_leave,
    "dc_voice_speak":   dc_voice_speak,
    "dc_voice_play":    dc_voice_play,
    "dc_voice_control": dc_voice_control,
}
