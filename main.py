import os
import re
import json
import logging
import asyncio
import aiohttp
from aiohttp import web
from datetime import timedelta, datetime, timezone
import discord
from discord.ext import commands

# ==========================================
# CẤU HÌNH BIẾN MÔI TRƯỜNG
# ==========================================
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
GEMINI_KEYS = [k.strip() for k in os.getenv("GEMINI_KEYS", "").split(",") if k.strip()]
PORT = int(os.getenv("PORT", 8080))

# ==========================================
# DANH SÁCH MODEL HỢP LỆ
# ==========================================
MODELS = [
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemini-3.5-flash",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite-preview-06-17",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-1.5-flash",
    "gemini-1.5-flash-8b",
    "gemini-1.5-pro",
]

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ==========================================
# DISCORD BOT SETUP
# ==========================================
# NOTE: Bật intents MESSAGE CONTENT và SERVER MEMBERS
# trong Discord Developer Portal > Bot > Privileged Gateway Intents
intents = discord.Intents.default()
intents.message_content = True  # Đọc nội dung tin nhắn
intents.members = True          # Lấy thông tin thành viên (để ban/mute)

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)


# ==========================================
# HỆ THỐNG GEMINI VỚI MULTI-KEY & RETRY
# ==========================================
async def get_gemini_response(prompt: str, system_prompt: str) -> str:
    headers = {"Content-Type": "application/json"}
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.7},
    }

    timeout = aiohttp.ClientTimeout(total=30)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        for key in GEMINI_KEYS:
            for model in MODELS:
                url = (
                    f"https://generativelanguage.googleapis.com/v1beta"
                    f"/models/{model}:generateContent?key={key}"
                )
                try:
                    async with session.post(url, headers=headers, json=payload) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            return data["candidates"][0]["content"]["parts"][0]["text"]
                        elif resp.status == 429:
                            logger.warning(f"Key {key[:5]}... Model {model}: hết quota (429). Thử tiếp...")
                            continue
                        elif resp.status == 404:
                            logger.warning(f"Model {model} không tồn tại (404). Bỏ qua...")
                            break  # Model lỗi → thử key tiếp theo, skip toàn bộ model list
                        else:
                            logger.error(f"Lỗi {resp.status} từ {model}: {await resp.text()}")
                            continue
                except asyncio.TimeoutError:
                    logger.warning(f"Timeout khi gọi {model}. Thử tiếp...")
                    continue
                except Exception as e:
                    logger.error(f"Lỗi mạng: {e}")
                    continue

    return "❌ Xin lỗi sếp, tất cả API Key và Model đều hết hạn mức hoặc gặp sự cố."


# ==========================================
# THỰC THI LỆNH ADMIN
# ==========================================
async def execute_admin_actions(action_json: dict, message: discord.Message):
    action = action_json.get("action")
    target_id = action_json.get("user_id")
    msg_id = action_json.get("message_id")
    guild = message.guild

    # Lệnh admin không hoạt động trong DM
    if not guild and action in ("ban", "kick", "mute"):
        logger.warning(f"Hành động {action} không khả dụng trong DM.")
        return

    try:
        # --- BAN ---
        if action == "ban" and target_id:
            member = guild.get_member(int(target_id))
            if member:
                await member.ban(reason="Lệnh từ chủ nhân bot", delete_message_days=0)
                logger.info(f"Đã ban: {member.display_name} ({target_id})")

        # --- KICK ---
        elif action == "kick" and target_id:
            member = guild.get_member(int(target_id))
            if member:
                await member.kick(reason="Lệnh từ chủ nhân bot")
                logger.info(f"Đã kick: {member.display_name} ({target_id})")

        # --- MUTE (Discord Timeout) ---
        elif action == "mute" and target_id:
            member = guild.get_member(int(target_id))
            if member:
                until = datetime.now(timezone.utc) + timedelta(minutes=10)
                await member.timeout(until, reason="Lệnh từ chủ nhân bot")
                logger.info(f"Đã mute (timeout 10 phút): {member.display_name} ({target_id})")

        # --- UNMUTE ---
        elif action == "unmute" and target_id:
            member = guild.get_member(int(target_id))
            if member:
                await member.timeout(None, reason="Lệnh từ chủ nhân bot")
                logger.info(f"Đã unmute: {member.display_name} ({target_id})")

        # --- DELETE ---
        elif action == "delete" and msg_id:
            try:
                target_msg = await message.channel.fetch_message(int(msg_id))
                await target_msg.delete()
                logger.info(f"Đã xóa tin nhắn: {msg_id}")
            except discord.NotFound:
                logger.warning(f"Tin nhắn {msg_id} không tìm thấy để xóa.")

        # --- PIN ---
        elif action == "pin" and msg_id:
            try:
                target_msg = await message.channel.fetch_message(int(msg_id))
                await target_msg.pin()
                logger.info(f"Đã ghim tin nhắn: {msg_id}")
            except discord.NotFound:
                logger.warning(f"Tin nhắn {msg_id} không tìm thấy để ghim.")

    except discord.Forbidden:
        logger.error(f"Bot thiếu quyền để thực thi: {action}. Hãy kiểm tra phân quyền bot.")
    except discord.HTTPException as e:
        logger.error(f"Discord API lỗi khi thực thi {action}: {e}")
    except Exception as e:
        logger.error(f"Lỗi không xác định khi thực thi {action}: {e}")


# ==========================================
# SỰ KIỆN: BOT SẴN SÀNG
# ==========================================
@bot.event
async def on_ready():
    logger.info(f"✅ Bot đã đăng nhập: {bot.user} (ID: {bot.user.id})")
    logger.info(f"   Đang hoạt động trong {len(bot.guilds)} server(s).")
    await bot.change_presence(
        activity=discord.Activity(
            type=discord.ActivityType.watching,
            name="Waiting commands!"
        )
    )


# ==========================================
# SỰ KIỆN: NHẬN TIN NHẮN
# ==========================================
@bot.event
async def on_message(message: discord.Message):
    # Bỏ qua tin nhắn từ bot (kể cả chính mình)
    if message.author.bot:
        return

    # Bảo mật: Chỉ nghe lời chủ nhân
    if message.author.id != OWNER_ID:
        return

    is_dm = isinstance(message.channel, discord.DMChannel)
    is_reply_to_bot = False
    is_pinged = bot.user in message.mentions

    # Kiểm tra reply có phải trả lời bot không
    if message.reference and message.reference.resolved:
        ref = message.reference.resolved
        if isinstance(ref, discord.Message) and ref.author.id == bot.user.id:
            is_reply_to_bot = True

    # Kích hoạt khi: DM, reply bot, hoặc @mention bot
    if not (is_dm or is_reply_to_bot or is_pinged):
        return

    # --- Thu thập context từ tin nhắn được reply ---
    reply_user_id = "None"
    reply_msg_id = "None"
    reply_content = "None"

    if message.reference and message.reference.resolved:
        ref = message.reference.resolved
        if isinstance(ref, discord.Message):
            reply_user_id = ref.author.id
            reply_msg_id = ref.id
            # Giới hạn nội dung để tránh prompt quá dài
            reply_content = (ref.content[:300] + "...") if len(ref.content) > 300 else ref.content or "None"

    guild_id = message.guild.id if message.guild else "DM"
    channel_id = message.channel.id

    # --- System prompt ---
    system_prompt = f"""
Bạn là một AI cá nhân mạnh mẽ trên Discord, chỉ phục vụ một người chủ duy nhất.
Thái độ: ngầu, trung thành tuyệt đối, ngắn gọn, không rào đón thừa.

Bạn có quyền admin. Khi sếp yêu cầu hành động kiểm duyệt, xuất JSON sau Ở CUỐI CÂU TRẢ LỜI:
<ACTION>{{"action": "tên_lệnh", "user_id": id_người_dùng, "message_id": id_tin_nhắn}}</ACTION>

Lệnh hợp lệ:
- ban      → Cấm vĩnh viễn
- kick     → Đá ra khỏi server
- mute     → Timeout 10 phút
- unmute   → Gỡ timeout
- delete   → Xóa tin nhắn
- pin      → Ghim tin nhắn

Thông tin hiện tại:
- Server ID : {guild_id}
- Channel ID: {channel_id}
- ID người sếp đang reply  : {reply_user_id}
- ID tin nhắn sếp đang reply: {reply_msg_id}
- Nội dung tin nhắn đó     : {reply_content}

Ví dụ: Sếp reply một người và nói "Ban nó đi":
"Đã rõ thưa sếp! <ACTION>{{"action": "ban", "user_id": {reply_user_id}}}</ACTION>"
"""

    # Xóa mention bot khỏi prompt của user
    user_prompt = re.sub(r"<@!?[0-9]+>", "", message.content).strip()

    if not user_prompt:
        await message.reply("Sếp cần gì ạ? 👂")
        return

    # Hiển thị typing indicator trong khi gọi API
    async with message.channel.typing():
        ai_response = await get_gemini_response(user_prompt, system_prompt)

    # Tách và thực thi action (nếu có)
    action_match = re.search(r"<ACTION>(.*?)</ACTION>", ai_response, re.DOTALL)
    if action_match:
        try:
            action_json = json.loads(action_match.group(1))
            await execute_admin_actions(action_json, message)
        except json.JSONDecodeError as e:
            logger.error(f"Lỗi parse JSON Action: {e} | Chuỗi lỗi: {action_match.group(1)}")
        # Luôn xóa thẻ ACTION khỏi response dù parse thành công hay không
        ai_response = ai_response.replace(action_match.group(0), "").strip()

    # Gửi kết quả — Discord giới hạn 2000 ký tự/tin nhắn
    if ai_response:
        chunks = [ai_response[i:i + 1990] for i in range(0, len(ai_response), 1990)]
        for i, chunk in enumerate(chunks):
            if i == 0:
                await message.reply(chunk)
            else:
                await message.channel.send(chunk)

    # Đảm bảo commands prefix vẫn hoạt động nếu cần
    await bot.process_commands(message)


# ==========================================
# HEALTH CHECK SERVER (BẮT BUỘC CHO RENDER)
# ==========================================
# Discord bot dùng WebSocket (không cần webhook như Telegram).
# Nhưng Render web service vẫn yêu cầu HTTP server để health check.
# Nếu không có → Render coi service bị crash → restart liên tục.
async def run_health_server() -> web.AppRunner:
    async def health(request: web.Request) -> web.Response:
        status = {
            "status": "ok",
            "bot_user": str(bot.user) if bot.user else "connecting...",
            "guilds": len(bot.guilds) if bot.is_ready() else 0,
            "latency_ms": round(bot.latency * 1000, 1) if bot.is_ready() else None,
        }
        return web.Response(
            text=json.dumps(status, ensure_ascii=False),
            content_type="application/json"
        )

    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host="0.0.0.0", port=PORT)
    await site.start()
    logger.info(f"Health check server đang chạy tại port {PORT}")
    return runner


# ==========================================
# ENTRY POINT
# ==========================================
async def main():
    if not DISCORD_TOKEN:
        logger.error("❌ Thiếu DISCORD_TOKEN. Dừng lại.")
        return
    if not OWNER_ID:
        logger.error("❌ Thiếu OWNER_ID. Dừng lại.")
        return
    if not GEMINI_KEYS:
        logger.error("❌ Thiếu GEMINI_KEYS. Dừng lại.")
        return

    # Khởi động health check server trước (Render cần cổng mở trong 30s đầu)
    runner = await run_health_server()

    try:
        # Kết nối Discord qua WebSocket
        await bot.start(DISCORD_TOKEN)
    except discord.LoginFailure:
        logger.error("❌ DISCORD_TOKEN không hợp lệ.")
    except KeyboardInterrupt:
        logger.info("Bot đã dừng bởi người dùng.")
    finally:
        await runner.cleanup()
        await bot.close()


if __name__ == "__main__":
    asyncio.run(main())
