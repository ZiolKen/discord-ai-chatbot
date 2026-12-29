# Personal Discord AI Assistant

A **Discord-native Personal AI Assistant** powered by Gemini AI with multi-turn function calling — built around **Voice & Neural TTS**, **Rich Embeds**, **Custom Emojis & Stickers**, **Discord Message Links**, **Long-Term Memory**, and **Persistent Reminders**.

---

## Features

| Category | Details |
|---|---|
| **AI Core** | Gemini 4.x / 3.x / 2.5 models (`gemini-4-helium` default), multi-key rotation, 60s per-key quota cooldown, multi-model fallback, multi-turn tool use (up to 12 rounds/message), configurable thinking level & Google Search Grounding |
| **Personal Memory** | Long-term Owner facts, preferences, projects & notes (`!memory` + `memory_save/list/delete`), Fernet-encrypted in PostgreSQL and automatically injected into the assistant's system prompt |
| **Persistent Reminders** | Schedule reminders via `!remind 20m Check deploy` or natural chat (`reminder_create/list/cancel`), delivered as rich Discord Embeds with dynamic `<t:UNIX:R>` timestamps (survives restarts) |
| **Discord Voice & TTS** | Join/move/leave Voice & Stage channels (auto-detects Owner's active VC even from DM!), Neural TTS via `edge-tts` (auto Vietnamese/English voices), audio & YouTube playback via `yt-dlp` + FFmpeg (`imageio-ffmpeg` fallback), playback queue & volume control |
| **Rich Embeds** | AI creates & edits structured Discord Embed cards (`dc_send_embed`, `dc_edit_embed`) with colors, fields, thumbnails, images, and footers |
| **Custom Emojis & Stickers** | Inspect server custom emojis (`<:name:id>` / `<a:name:id>`), create/delete custom emojis, react with Unicode or `:name:`, inspect/send/upload server stickers, and visually inspect incoming PNG/APNG/GIF stickers & animated GIFs |
| **Message Links & Live Reading** | Paste any `https://discord.com/channels/...` link to auto-read its text, embeds, attachments & stickers; AI can fetch any message link (`dc_fetch_message`) or live-read any server channel/thread (`dc_read_channel_messages`, `dc_list_channels`) directly by unique Discord channel ID |
| **Voice Messages & Media** | Native Discord Voice Messages, replied message media/embeds, images, animated GIFs (frame 0 PNG), audio, video, PDF, `.docx`, `.xlsx`, `.pptx`, and plain text files |
| **Web & Code** | Tavily (primary) & DuckDuckGo (fallback) search, SSRF-safe `fetch_url`, ArXiv search, and isolated owner-only `run_python` (60s timeout, supports `DB_READONLY_URL`, full DM audit mirror) |
| **Dual Commands** | 23 streamlined owner-only commands working as BOTH prefix (`!cmd`, Reply-capable) AND Discord Slash Commands (`/cmd`) |
| **Language & Persistence** | Bilingual `en` / `vi` (`!lang`), clickable follow-up buttons, Fernet symmetric encryption for conversations, memories & reminders in PostgreSQL (`asyncpg`) |

---

## Prerequisites

- Python 3.12+
- A Discord Bot Token from the [Discord Developer Portal](https://discord.com/developers/applications)
  - Enable **MESSAGE CONTENT INTENT** and **SERVER MEMBERS INTENT** under **Bot → Privileged Gateway Intents**
  - Grant Voice permissions (**Connect**, **Speak**) for Voice/TTS features
- One or more [Gemini API keys](https://aistudio.google.com/app/apikey)
- Optional (recommended): PostgreSQL database (Aiven, Neon, Supabase, Render Postgres, etc.)

---

## Environment Variables

### Required

| Variable | Description |
|---|---|
| `DISCORD_TOKEN` | Discord **Bot Token** (`xxx.yyy.zzz` from Developer Portal → Bot → Reset Token; also falls back to `BOT_TOKEN`) |
| `OWNER_ID` | Your numeric Discord User ID — the **only** user who can trigger AI/commands |
| `GEMINI_KEYS` | Comma-separated Gemini API keys: `key1,key2,key3` |

### Optional

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `""` | PostgreSQL DSN for persistent history, config, memories, reminders & channel logs |
| `DB_READONLY_URL` | `""` | Optional read-only PostgreSQL DSN exposed only to `run_python` |
| `PORT` | `8080` | HTTP health-check server port (for Render) |
| `COMMAND_PREFIX` | `!` | Prefix for text commands (Reply-capable) |
| `SYNC_SLASH_COMMANDS` | `true` | Automatically sync Discord `/` slash commands on startup |
| `DEFAULT_MODEL` | `gemini-4-helium` | Default Gemini model for new conversations |
| `DEFAULT_THINKING_LEVEL` | `medium` | Gemini thinking level: `low` / `medium` / `high` |
| `ENABLE_GROUNDING` | `false` | Google Search grounding (per-channel override via `!grounding`) |
| `GEMINI_TIMEOUT_SECONDS` | `90` | Per-request Gemini timeout |
| `TAVILY_API_KEY` | `""` | Primary web search engine (falls back to DuckDuckGo if unset) |
| `TTS_VOICE_VI` | `vi-VN-HoaiMyNeural` | Default Vietnamese `edge-tts` neural voice |
| `TTS_VOICE_EN` | `en-US-AriaNeural` | Default English `edge-tts` neural voice |
| `ENABLE_PLUGINS` | `true` | Enable all AI tools globally |
| `ENABLE_FOLLOWUP` | `true` | Attach clickable follow-up question buttons after responses |
| `FOLLOWUP_COUNT` | `3` | Number of follow-up buttons to generate |
| `MAX_HISTORY` | `40` | Max conversation turns kept in memory per channel/DM |
| `MAX_CONV_ROWS` | `10000` | Max rows in PostgreSQL `conversations` table before LRU pruning |
| `MESSAGE_MERGE_DELAY` | `1.5` | Seconds to wait before processing to merge rapid consecutive messages |
| `GROUP_CONTEXT_ENABLED` | `true` | Record server channel messages for contextual replies & summaries |
| `AI_CTX_MSGS` / `AI_CTX_CHARS` | `30` / `6000` | Channel context window injected into AI prompt |
| `TZ_OFFSET_HOURS` | `7` | Display & reminder local timezone offset (VN = UTC+7) |
| `ENCRYPTION_KEY` | _(auto)_ | Fernet key for encrypting conversations, memories & reminders in PostgreSQL |
| `FILE_CACHE_MAX_MB` | `256` | RAM limit for outbound URL file cache (MB) |
| `MAX_MEDIA_MB` | `25` | Max size (MB) of inbound Discord attachments inspected by AI |
| `DEFAULT_LANG` | `en` | Default language (`en` or `vi`) |

---

## Running Locally

Create a `.env` file in the project root (auto-loaded by `config.py`, `db.py`, and `setup_readonly_role.py` without overriding OS environment variables):

```bash
pip install -r requirements.txt

# Put variables in .env:
# DISCORD_TOKEN=your_bot_token
# OWNER_ID=123456789012345678
# GEMINI_KEYS=key1,key2
# DATABASE_URL=postgresql://...

python db.py && python main.py
# Or without PostgreSQL:
python main.py
```

---

## Deploying to Render

1. Create a **Web Service** on [render.com](https://render.com)
2. **Build command:** `pip install -r requirements.txt`
3. **Start command:** `python db.py && python main.py` (or `python main.py` in-memory)
4. Add required environment variables (`DISCORD_TOKEN`, `OWNER_ID`, `GEMINI_KEYS`, `DATABASE_URL`)
5. The built-in `aiohttp` server exposes `/` and `/health` on `PORT` for Render health checks.

---

## Commands (23 Owner-only hybrid commands — `!cmd` & `/cmd`)

### 🧠 Personal Assistant
| Command | Description |
|---|---|
| `!memory [add <note> \| del <id> \| clear]` (`!mem`, `!note`) | View, add, delete, or clear long-term memories |
| `!remind <15m\|2h\|1d> <msg>` · `!remind list \| del <id>` | Schedule, list, or cancel persistent reminders |
| `!summary [#channel\|id] [count]` (`!tomtat`) | AI executive briefing of a server channel |

### 🔊 Discord Voice & Audio
| Command | Description |
|---|---|
| `!join [channel]` | Join Owner's current Voice channel (works even from DM!) or specified VC |
| `!leave` (`!dc`) | Stop playback, clear queue, and leave Voice |
| `!speak <text>` (`!say`, `!tts`) | Speak text (or replied message) aloud via Neural TTS |
| `!play <url\|query>` | Play/queue direct audio URL or YouTube/search query |
| `!voice [status\|pause\|resume\|skip\|stop\|queue\|vol <0-200>]` | Voice dashboard & playback controls (aliases: `!vc`, `!stop`, `!skip`, `!pause`, `!resume`) |

### 🧹 Message Utilities
| Command | Description |
|---|---|
| `!del [id\|link]` | Delete replied message, message ID, or Discord message link |
| `!pin [id\|link]` | Pin replied message, message ID, or Discord message link |
| `!purge` (reply \| `<n>` \| `force`) | Bulk delete messages (native batch delete for <14d messages) |

### ⚙️ Core & AI Settings
| Command | Description |
|---|---|
| `!start` / `!help` | Assistant welcome card & full command guide |
| `!status` | Embed dashboard (model, voice, memories, reminders, gateway latency, search, DB) |
| `!model` (`!setmodel`) | Switch Gemini model via interactive buttons |
| `!thinking [low\|medium\|high]` | Set Gemini reasoning depth via buttons or argument |
| `!grounding [on\|off\|src on\|off]` | Toggle Google Search Grounding & source citations |
| `!plugins [on\|off]` | Toggle AI tools/plugins for this channel/DM |
| `!aictx [n\|chars n\|log on\|off\|clear]` | Configure channel context window or clear channel log |
| `!reset` / `!sysreset` | Clear current or ALL chat histories *(keeps long-term memories)* |
| `!lang [en\|vi]` | Switch UI and AI language |
| `!encstatus` | Check Fernet encryption status |

---

## Architecture

```
main.py                Entry point — aiohttp health server, reminder loop & discord.py bot
db.py                  Standalone DB setup script + asyncpg pool (conversations, memories, reminders, history)
setup_readonly_role.py Idempotent read-only Postgres role creator for run_python
config.py              Auto .env loader & environment variable configuration
bot_identity.py        Self bot ID/username tracking
crypto.py              Fernet symmetric encryption for conversations, memories & reminders
state.py               In-memory LRU state + PostgreSQL persistence (unique per channel/thread ID)
i18n.py                Bilingual (en/vi) Discord Markdown string tables
assistant.py           Long-term memory, persistent reminders, delivery loop & memory/reminder AI tools
tools_voice.py         Discord Voice engine (edge-tts Neural TTS, yt-dlp, FFmpeg, per-guild queue)
tools_discord.py       Discord-native AI tools (Rich Embeds, Emojis, Stickers, Message Links, Live Read, Polls, etc.)
tools_web.py           web_search (Tavily/DDG), fetch_url (SSRF-safe + Discord link guard), arxiv_search
tools_code.py          run_python (owner-only subprocess, 60s timeout, full DM audit mirror)
agent.py               Personal Assistant system prompt, Gemini REST multi-turn tool loop & fallback
handlers.py            Voice messages, embeds, stickers, replied media, Discord link auto-resolver & UI router
commands.py            23 streamlined hybrid (!cmd & /cmd) owner-only commands
group_context.py       Channel history buffer, anti-prompt-injection context builder & channel summarizer
purge.py               Smart Discord bulk message deletion (<14d batch / >=14d individual)
file_cache.py          In-RAM LRU outbound file cache
file_process.py        Inbound attachments, animated GIF→PNG & sticker visual processor + 24h sweep
utils.py               Code-fence-safe 2000-char splitter, message link/embed/color/ID parsers
```

---

## Credits

Original architecture by **[ZiolKen](https://github.com/ZiolKen)**.
