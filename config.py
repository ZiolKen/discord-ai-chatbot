"""Central configuration — loaded from .env (if present) and environment variables."""
import os
from pathlib import Path


def load_env() -> None:
    """
    Load variables from .env (checking project dir first, then CWD) without
    overriding variables already set in the OS / Render environment.
    Uses python-dotenv when available, with a zero-dependency fallback parser.
    """
    candidates = [
        Path(__file__).resolve().parent / ".env",
        Path.cwd() / ".env",
    ]
    seen: set[Path] = set()
    for path in candidates:
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if resolved in seen or not resolved.is_file():
            continue
        seen.add(resolved)

        try:
            from dotenv import load_dotenv
            load_dotenv(dotenv_path=resolved, override=False, encoding="utf-8-sig")
            continue
        except ImportError:
            pass

        try:
            text = resolved.read_text(encoding="utf-8-sig")
        except OSError:
            continue
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            if "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if not key:
                continue
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            else:
                if " #" in val:
                    val = val.split(" #", 1)[0].rstrip()
                elif "\t#" in val:
                    val = val.split("\t#", 1)[0].rstrip()
            os.environ.setdefault(key, val)


load_env()


def _env_str(name: str, default: str = "") -> str:
    v = os.getenv(name)
    return v.strip() if v is not None and v.strip() != "" else default


def _env_int(name: str, default: int) -> int:
    v = os.getenv(name)
    return int(v.strip()) if v is not None and v.strip() != "" else default


def _env_float(name: str, default: float) -> float:
    v = os.getenv(name)
    return float(v.strip()) if v is not None and v.strip() != "" else default


def _env_bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None or v.strip() == "":
        return default
    return v.strip().lower() in ("true", "1", "yes", "on")


# ── Bot ───────────────────────────────────────────────────────────────────
# Supports DISCORD_TOKEN (primary) or BOT_TOKEN (fallback for easy migration)
DISCORD_TOKEN: str        = _env_str("DISCORD_TOKEN") or _env_str("BOT_TOKEN", "")
OWNER_ID: int             = _env_int("OWNER_ID", 0)
PORT: int                 = _env_int("PORT", 8080)
COMMAND_PREFIX: str       = _env_str("COMMAND_PREFIX", "!")
SYNC_SLASH_COMMANDS: bool = _env_bool("SYNC_SLASH_COMMANDS", True)

# ── PostgreSQL ────────────────────────────────────────────────────────────
DATABASE_URL: str  = _env_str("DATABASE_URL", "")
MAX_CONV_ROWS: int = _env_int("MAX_CONV_ROWS", 10000)

# Read-only DSN exposed to the run_python sandbox so the AI can query the DB
# directly (e.g. via asyncpg) without ever seeing/using the writable DATABASE_URL.
# Point this at a Postgres role that only has SELECT grants.
DB_READONLY_URL: str = _env_str("DB_READONLY_URL", "")

# ── Gemini ────────────────────────────────────────────────────────────────
GEMINI_KEYS: list[str] = [
    k.strip() for k in _env_str("GEMINI_KEYS", "").split(",") if k.strip()
]
DEFAULT_MODEL: str = _env_str("DEFAULT_MODEL", "gemini-4-helium")
MODELS: list[str] = [
    "gemini-4-helium",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
]
DEFAULT_THINKING_LEVEL: str = _env_str("DEFAULT_THINKING_LEVEL", "medium").lower()  # low | medium | high
ENABLE_GROUNDING: bool      = _env_bool("ENABLE_GROUNDING", False)
GEMINI_TIMEOUT_SECONDS: int = _env_int("GEMINI_TIMEOUT_SECONDS", 90)

# ── Search (optional) ─────────────────────────────────────────────────────
# Tavily (https://tavily.com) — primary search engine for web_search().
# Falls back to DuckDuckGo if unset or Tavily fails.
TAVILY_API_KEY: str = _env_str("TAVILY_API_KEY", "")

# ── Features ──────────────────────────────────────────────────────────────
ENABLE_PLUGINS: bool  = _env_bool("ENABLE_PLUGINS", True)
ENABLE_FOLLOWUP: bool = _env_bool("ENABLE_FOLLOWUP", True)
FOLLOWUP_COUNT: int   = _env_int("FOLLOWUP_COUNT", 3)

# ── Conversation ──────────────────────────────────────────────────────────
MAX_HISTORY: int           = _env_int("MAX_HISTORY", 40)
MESSAGE_MERGE_DELAY: float = _env_float("MESSAGE_MERGE_DELAY", 1.5)

# ── Channel / Group Context Mode ──────────────────────────────────────────
# When enabled: bot reads AND stores ALL messages in guild channels into shared
# context (not just owner messages), giving the AI full visibility.
GROUP_CONTEXT_ENABLED: bool = _env_bool("GROUP_CONTEXT_ENABLED", True)
TZ_OFFSET_HOURS: float      = _env_float("TZ_OFFSET_HOURS", 7.0)   # display timezone (VN = UTC+7)
AI_CTX_MSGS: int            = _env_int("AI_CTX_MSGS", 30)
AI_CTX_CHARS: int           = _env_int("AI_CTX_CHARS", 6000)

# ── Voice & Neural TTS (edge-tts) ─────────────────────────────────────────
TTS_VOICE_VI: str = _env_str("TTS_VOICE_VI", "vi-VN-HoaiMyNeural")
TTS_VOICE_EN: str = _env_str("TTS_VOICE_EN", "en-US-AriaNeural")

# ── Cryptography (Fernet) ─────────────────────────────────────────────────
ENCRYPTION_KEY: str = _env_str("ENCRYPTION_KEY", "")

# ── File Cache (RAM only, NO disk/DB) ─────────────────────────────────────
# Total RAM limit for outbound file cache. Evicted LRU when full.
FILE_CACHE_MAX_MB: int = _env_int("FILE_CACHE_MAX_MB", 256)

# ── Inbound file processing (reading user attachments) ────────────────────
# Max size (MB) of a Discord attachment the bot downloads to inspect its
# contents (images/PDF/audio/video/docx/xlsx/pptx/text). Files above this
# limit are still noted as metadata (filename/size/URL).
# Note: Gemini inlineData REST requests are capped around ~20MB total payload.
MAX_MEDIA_MB: int = _env_int("MAX_MEDIA_MB", 25)

# ── Language ──────────────────────────────────────────────────────────────
# Default UI + AI prompt language for new conversations ("en" | "vi").
DEFAULT_LANG: str = _env_str("DEFAULT_LANG", "en")

# ── Data dir ──────────────────────────────────────────────────────────────
DATA_DIR: str = "data"
