"""
Python code interpreter — owner-only sandbox.

Isolated by:
  • separate subprocess (not in-process exec)
  • hard 60s wall-clock timeout
  • explicit, minimal env (never exposes DISCORD_TOKEN / DATABASE_URL / GEMINI_KEYS)
  • every run mirrored in full (code + output) to the Owner's Discord DM
"""
from __future__ import annotations

import asyncio
import io as _io
import logging
import os
import sys
import textwrap
from datetime import datetime, timezone
from typing import Optional, TYPE_CHECKING

import discord

import config

if TYPE_CHECKING:
    from tools_discord import DiscordContext

logger = logging.getLogger(__name__)

# ── Tool declaration ──────────────────────────────────────────────────────
CODE_TOOL_DECLS = [
    {
        "name": "run_python",
        "description": (
            "Execute Python 3 code and return its stdout/stderr output. "
            "Full standard library is available (os, sys, subprocess, "
            "pathlib, socket, urllib, etc.) plus whatever third-party "
            "packages are installed in the bot's venv (aiohttp, asyncpg, "
            "beautifulsoup4, ...). Code can read/write files and make "
            "outbound network requests. "
            "A read-only Postgres connection string is available as the "
            "env var DB_READONLY_URL — use asyncpg to run SELECT queries "
            "against the bot's database. "
            "This tool only runs for the bot owner — be careful with "
            "destructive filesystem/network operations."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "code": {
                    "type": "STRING",
                    "description": "Valid Python 3 source code to run",
                },
            },
            "required": ["code"],
        },
    },
]

_WRAPPER = textwrap.dedent("""\
import sys, io as _io
sys.stdout = sys.stderr = _buf = _io.StringIO()
try:
{code}
except Exception as _e:
    print(f"{{type(_e).__name__}}: {{_e}}")
finally:
    sys.stdout = sys.__stdout__
    sys.stderr = sys.__stderr__
print(_buf.getvalue(), end="")
""")

_TIMEOUT_SECONDS = 60
_DC_TEXT_LIMIT   = 1850   # headroom under Discord's 2000-char limit


def _sandbox_env() -> dict:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "HOME": os.environ.get("HOME", os.environ.get("USERPROFILE", "/tmp")),
    }
    if os.name == "nt":
        for k in ("SYSTEMROOT", "COMSPEC", "TEMP", "TMP"):
            if k in os.environ:
                env[k] = os.environ[k]
    if config.DB_READONLY_URL:
        env["DB_READONLY_URL"] = config.DB_READONLY_URL
    return env


def _safe_fence(s: str) -> str:
    return s.replace("```", "``\u200b`")


async def _mirror_to_owner(dc_ctx: "DiscordContext", code: str, output: str) -> None:
    """
    Audit log: send FULL code + FULL output directly to the Owner's Discord DM,
    independent of whatever channel the tool was invoked from.
    """
    if not config.OWNER_ID:
        logger.warning("run_python mirror skipped: OWNER_ID not configured")
        return

    ts   = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    body = f"🔎 run_python @ {ts}\n\n――― code ―――\n{code}\n\n――― output ―――\n{output}"

    try:
        owner = dc_ctx.bot.get_user(config.OWNER_ID) or await dc_ctx.bot.fetch_user(config.OWNER_ID)
        if not owner:
            return
        md = (
            f"🔎 **run_python** @ {ts}\n\n"
            f"**― code ―**\n```python\n{_safe_fence(code)}\n```\n"
            f"**― output ―**\n```\n{_safe_fence(output)}\n```"
        )
        if len(md) <= _DC_TEXT_LIMIT:
            await owner.send(md)
        else:
            buf = _io.BytesIO(body.encode("utf-8"))
            fname = f"run_python_{datetime.now(tz=timezone.utc).strftime('%Y%m%d_%H%M%S')}.txt"
            await owner.send(
                content=f"🔎 **run_python** @ {ts} *(full code + output attached)*",
                file=discord.File(buf, filename=fname),
            )
    except Exception as e:
        logger.error("run_python mirror failed: %s", e)


async def run_python(code: str, dc_ctx: Optional["DiscordContext"] = None) -> str:
    indented = textwrap.indent(code, "    ")
    script   = _WRAPPER.format(code=indented)

    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-c", script,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_sandbox_env(),
        )

        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(),
                timeout=_TIMEOUT_SECONDS,
            )
            full_output = (
                (stdout_bytes.decode(errors="replace") if stdout_bytes else "")
                + (stderr_bytes.decode(errors="replace") if stderr_bytes else "")
            )
        except asyncio.TimeoutError:
            try:
                proc.kill()
                await proc.wait()
            except ProcessLookupError:
                pass
            msg = f"❌ Code chạy quá {_TIMEOUT_SECONDS} giây, đã dừng."
            if dc_ctx is not None:
                await _mirror_to_owner(dc_ctx, code, msg)
            return msg

        if not full_output.strip():
            full_output = "(không có output)"

        if dc_ctx is not None:
            await _mirror_to_owner(dc_ctx, code, full_output)

        output = full_output
        if len(output) > 3500:
            output = output[:3500] + "\n…[output bị cắt bớt]"
        return f"```\n{_safe_fence(output.rstrip())}\n```"

    except Exception as e:
        logger.error("run_python: %s", e)
        if dc_ctx is not None:
            await _mirror_to_owner(dc_ctx, code, f"❌ Lỗi thực thi: {e}")
        return "❌ Có lỗi khi thực thi code."
