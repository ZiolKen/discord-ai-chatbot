# Discord AI Agent

A Discord chatbot powered by Gemini AI with multi-turn function calling.
The bot can do everything a human admin can do on Discord — and more.

---

## Features

| Category | Details |
|---|---|
| **AI** | Gemini 4.x / 3.x / 2.5 models (`gemini-4-helium` default), multi-key rotation, 60s per-key quota cooldown, multi-model fallback, multi-turn function calling (up to 12 rounds/message), configurable thinking level & Google Search Grounding |
| **Web** | Tavily (primary) & DuckDuckGo (fallback) search, full-page URL fetch (with SSRF protection), ArXiv paper search |
| **Code** | `run_python` — full Python 3 subprocess (60s timeout), owner-only, minimal env (never leaks bot secrets, supports `DB_READONLY_URL`), every run mirrored in full (code + output) to Owner's DM |
| **Messaging** | Send text (Markdown), photos, server stickers, GIFs, native interactive Discord Polls, dice games, media albums (up to 10 attachments) to any channel or thread |
| **Files (outbound)** | Download & upload any file via URL with 256 MB LRU in-RAM cache (`file_cache.py`) |
| **Files (inbound)** | Reads all Discord attachments — images/audio/video/PDF go straight to Gemini as `inlineData`, `.docx`/`.xlsx`/`.pptx`/plain text are text-extracted. Stored in `/tmp` (`dcbot_incoming_*`) for 24h and auto-swept hourly |
| **Moderation** | Ban, unban, kick, timeout (`!mute`), unmute, bulk `!purge` & `!purgeuser`, warn system with auto-ban at 3 warnings, `!feed` buffer (last 100 messages) with persistent buttons + Discord Modal Reply popup |
| **Monitor & Proxy** | Real-time channel & stranger-DM monitoring pushed to Owner DM (`!monitor`) with instant action buttons, 2-way DM ⇄ channel relay (`!proxy`), AI discussion summarizer (`!tomtat`) |
| **Admin & Roles** | Grant/revoke moderator/admin roles (`!addadmin` / `!rmadmin` + `dc_manage_role`), change member nicknames, pin/unpin/delete/forward/copy/edit messages, rename channels & topics, create invite links |
| **User Resolution** | Resolves `<@id>`, `@username`, server nicknames, and numeric IDs from live server members + persistent PostgreSQL user directory, with typo-tolerant suggestions & fuzzy search (`dc_search_user`) |
| **Channel Context** | Reads and stores **all** messages in server channels (`GROUP_CONTEXT_ENABLED=true`) with anti-prompt-injection rules and historical search (`search_group_history`) |
| **Thread Isolation** | Per-thread history & config via `!topic on` |
| **Dual Commands** | Every command works as BOTH prefix (`!cmd`, supports Discord Reply!) AND Discord Slash Command (`/cmd`) |
| **Language** | Full bilingual support: `en` (English) and `vi` (Vietnamese) via `!lang en\|vi` |
| **Follow-up** | Auto-generates clickable follow-up question buttons after each AI response |
| **Persistence & Encryption** | Full conversation history, config, warns, and channel logs in PostgreSQL (`asyncpg`), with Fernet symmetric encryption for `conversations` |

---

## Prerequisites

- Python 3.12+
- A Discord Bot Token from the [Discord Developer Portal](https://discord.com/developers/applications)
  - Enable **MESSAGE CONTENT INTENT** and **SERVER MEMBERS INTENT** under **Bot → Privileged Gateway Intents**
- One or more [Gemini API keys](https://aistudio.google.com/app/apikey)
- Optional (recommended): PostgreSQL database (Aiven, Neon, Supabase, Render Postgres, etc.)

---

## Environment Variables

### Required

| Variable | Description |
|---|---|
| `DISCORD_TOKEN` | Discord bot token (also falls back to `BOT_TOKEN`) |
| `OWNER_ID` | Your numeric Discord User ID — the **only** user who can trigger AI/commands |
| `GEMINI_KEYS` | Comma-separated Gemini API keys: `key1,key2,key3` |

### Optional

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `""` | PostgreSQL connection string for persistent history, config, warns, and channel logs |
| `DB_READONLY_URL` | `""` | Optional read-only PostgreSQL DSN exposed only to `run_python` |
| `PORT` | `8080` | HTTP health-check server port (for Render) |
| `COMMAND_PREFIX` | `!` | Prefix for text commands (Reply-capable) |
| `SYNC_SLASH_COMMANDS` | `true` | Automatically sync Discord `/` slash commands on startup |
| `DEFAULT_MODEL` | `gemini-4-helium` | Default Gemini model for new conversations |
| `DEFAULT_THINKING_LEVEL` | `medium` | Gemini thinking level: `low` / `medium` / `high` |
| `ENABLE_GROUNDING` | `false` | Google Search grounding (per-chat override via `!grounding`) |
| `GEMINI_TIMEOUT_SECONDS` | `90` | Per-request Gemini timeout |
| `TAVILY_API_KEY` | `""` | Primary web search engine (falls back to DuckDuckGo if unset) |
| `ENABLE_PLUGINS` | `true` | Enable all AI tools globally |
| `ENABLE_FOLLOWUP` | `true` | Attach clickable follow-up question buttons after responses |
| `FOLLOWUP_COUNT` | `3` | Number of follow-up buttons to generate |
| `MAX_HISTORY` | `40` | Max conversation turns kept in memory per conversation |
| `MAX_CONV_ROWS` | `10000` | Max rows in PostgreSQL `conversations` table before LRU pruning |
| `MESSAGE_MERGE_DELAY` | `1.5` | Seconds to wait before processing to merge rapid consecutive messages |
| `GROUP_CONTEXT_ENABLED` | `true` | Record all channel messages as shared context |
| `AI_CTX_MSGS` / `AI_CTX_CHARS` | `30` / `6000` | Channel context window injected into AI prompt |
| `TZ_OFFSET_HOURS` | `7` | Display timezone offset (VN = UTC+7) |
| `TARGET_CHANNEL_ID` | `0` | Target channel for `!monitor`, `!proxy`, `!tomtat` (also accepts `TARGET_GROUP_ID`) |
| `MONITOR_MODE` / `PROXY_MODE` | `false` | Initial state of channel monitor / DM ⇄ channel relay |
| `ENCRYPTION_KEY` | _(auto)_ | Fernet key for encrypting AI conversation history in PostgreSQL |
| `FILE_CACHE_MAX_MB` | `256` | RAM limit for outbound URL file cache (MB) |
| `MAX_MEDIA_MB` | `25` | Max size (MB) of inbound Discord attachments downloaded for AI content inspection |
| `DEFAULT_LANG` | `en` | Default language (`en` or `vi`) |

---

## Running Locally

Create a `.env` file in the project root (auto-loaded by `config.py`, `db.py`, and `setup_readonly_role.py` without overriding OS environment variables):

```bash
pip install -r requirements.txt

# Either put variables in .env or export them in your shell:
# DISCORD_TOKEN=your_discord_token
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
2. **Build command:** `pip install -r requirements.txt` (or `pip install -r requirements.txt && python setup_readonly_role.py` if setting up `DB_READONLY_URL`)
3. **Start command:** `python db.py && python main.py` (or `python main.py` if running in-memory without DB)
4. Add required environment variables (`DISCORD_TOKEN`, `OWNER_ID`, `GEMINI_KEYS`, `DATABASE_URL`)
5. The built-in `aiohttp` server exposes `/` and `/health` on `PORT` so Render health checks pass automatically.

---

## Commands (Owner-only — works as `!cmd` and `/cmd`)

| Command | Description |
|---|---|
| `!start` / `!help` | Introduction and full command list |
| `!lang [en\|vi]` | Switch bot UI and AI language |
| `!reset` / `!sysreset` | Clear current conversation or ALL conversations |
| `!model` / `!setmodel` | Switch Gemini model via interactive buttons |
| `!thinking [low\|medium\|high]` | Set Gemini reasoning level via buttons or argument |
| `!grounding [on\|off\|src on\|off]` | Toggle Google Search Grounding and source citations |
| `!plugins [on\|off]` | Toggle AI tools/plugins for this conversation |
| `!topic [on\|off]` | Toggle per-thread conversation isolation |
| `!status` | Show model, fallback state, gateway latency, search, DB, encryption, and context stats |
| `!del [id]` / `!pin [id]` | Delete or pin replied message (or by ID) |
| `!ban [@u] [reason]` / `!unban @u` | Ban / unban user |
| `!kick [@u] [reason]` | Kick user from server |
| `!mute [@u] <dur>` / `!unmute @u` | Timeout (`30s`, `5m`, `2h`, `1d`, `1w`, max `28d`) / remove timeout |
| `!addadmin [@u] [flags]` / `!rmadmin @u` | Grant / revoke moderator or admin role |
| `!warn [@u] [reason]` / `!warns` / `!resetwarns @u` | Server warn tracking with auto-ban at 3 warnings |
| `!feed [channel_id] [n]` / `!cancel` | Inspect last *n* channel messages with Reply (Modal), Del, Pin, Warn, Mute, Ban buttons |
| `!setgroup <id\|here>` (`!setchannel`) | Set target channel for monitor / proxy / summary |
| `!monitor [on\|off\|dm on\|off]` | Real-time push of target channel & stranger DMs to Owner DM |
| `!proxy [on\|off]` | 2-way DM ⇄ target channel relay (`reply <id> ...`, `del <id>`, `edit <id> ...`, or normal message/files) |
| `!tomtat [n]` | Executive AI summary of recent channel messages |
| `!aictx [n\|chars n\|log on\|off\|clear]` | Configure or clear channel context buffer |
| `!encstatus` | Check Fernet encryption status |
| `!purge` (reply \| `<n>` \| `force`) | Bulk delete messages (native bulk delete for <14d messages) |
| `!purgeuser` (reply \| `@u` \| `id`) | Bulk delete a specific user's messages |

---

## Architecture

```
main.py               Entry point — aiohttp health server + discord.py Gateway bot
db.py                 Standalone DB setup script + asyncpg pool
setup_readonly_role.py Idempotent read-only Postgres role creator for run_python
config.py             Environment variable configuration
bot_identity.py       Self bot ID/username tracking
crypto.py             Fernet symmetric encryption for conversation history
state.py              In-memory LRU state + fire-and-forget PostgreSQL persistence
i18n.py               Bilingual (en/vi) Discord Markdown string tables
agent.py              Gemini REST multi-turn function calling & fallback loop
handlers.py           Message accumulation, attachment extraction, stateless UI button router + Reply Modal
commands.py           33 hybrid (!cmd & /cmd) owner-only commands
tools_web.py          web_search (Tavily/DDG), fetch_url (SSRF-safe), arxiv_search
tools_code.py         run_python (owner-only subprocess, 60s timeout, full DM audit mirror)
tools_discord.py      36+ Discord admin, messaging, role, poll, purge, and history tools
group_context.py      Channel history buffer, anti-prompt-injection context builder, search
monitor_proxy.py      Real-time channel/DM monitor, 2-way DM proxy relay, AI summarizer
purge.py              Smart Discord bulk message deletion (<14d batch / >=14d individual)
file_cache.py         In-RAM LRU outbound file cache
file_process.py       Inbound attachment downloader + extractor + 24h cleanup sweep
utils.py              Code-fence-safe 2000-char Markdown splitter, mention/ID parsers
```

---

## Credits

Original architecture by **[ZiolKen](https://github.com/ZiolKen)**.
