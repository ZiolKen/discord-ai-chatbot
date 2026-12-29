"""
i18n.py — Bilingual UI string tables for EN_US and VI_VN (Discord Markdown format).

Tailored for a Discord-native Personal AI Assistant (Voice, Embeds, Emojis,
Stickers, Message Links, Long-Term Memory, Reminders, Channel Summaries).
"""

from __future__ import annotations

SUPPORTED: dict[str, str] = {
    "en": "🇺🇸 English",
    "vi": "🇻🇳 Tiếng Việt",
}
DEFAULT_LANG = "en"

_T: dict[str, dict[str, str]] = {

    # ═══════════════════════════════════════════════════════════════════════
    # EN_US
    # ═══════════════════════════════════════════════════════════════════════
    "en": {

        # !start
        "start.title": "🤖 Personal Discord AI Assistant",
        "start.desc": (
            "Your personal Gemini-powered assistant on Discord — with **Voice & Neural TTS**, "
            "**Rich Embeds**, **Custom Emojis & Stickers**, **Message Link Reader**, "
            "**Long-Term Memory**, **Reminders**, **Web Search**, and **Python execution**.\n\n"
            "Use `!help` or `/help` to view all commands, or just chat naturally!"
        ),

        # !help
        "help.title":          "📖 Personal Assistant Commands (`!cmd` or `/cmd`)",
        "help.sec.assistant":  "🧠 Personal Assistant",
        "help.sec.voice":      "🔊 Discord Voice & Audio",
        "help.sec.utils":      "🧹 Message Utilities",
        "help.sec.ai":         "⚙️ AI & Settings",
        "help.models.title":   "📋 Available Models",

        # !reset
        "reset.done":    "🗑️ Conversation history cleared for this channel *(long-term memories kept)*.",
        "sysreset.done": "🗑️ **All** conversation histories cleared *(long-term memories kept)*.",

        # !model
        "model.current":       "🤖 Current model: `{model}`\n\nSelect model:",
        "model.switched":      "✅ Switched to **{label}**",
        "model.fallback_note": "⚠️ Configured as **{configured}**, but the last reply came from **{actual}** (auto fallback — quota/rate-limit).",

        # !plugins
        "plugins.status":   "🔌 Plugins: {state}\nUse `!plugins on` or `!plugins off`.",
        "plugins.on":       "🔌 Plugins: ✅ Enabled",
        "plugins.off":      "🔌 Plugins: ❌ Disabled",
        "plugins.usage":    "Use `!plugins on` or `!plugins off`.",
        "plugins.enabled":  "✅ Enabled",
        "plugins.disabled": "❌ Disabled",

        # !lang
        "lang.current": "🌐 Language: {name}\n\nAvailable:\n{list}\n\nUse `!lang en` or `!lang vi`.",
        "lang.set":     "✅ Language set to **{name}**.",
        "lang.invalid": "❌ Unknown language. Available: {list}",

        # !status
        "status.title":          "📊 Personal Assistant Status",
        "status.conv":           "🆔 Channel Conv",
        "status.history":        "📝 History",
        "status.msgs":           "{n} messages",
        "status.model":          "🤖 Model",
        "status.model_fallback": "**{actual}** *(configured: {configured} — auto fallback)*",
        "status.plugins":        "🔌 Plugins",
        "status.followup":       "💬 Follow-up",
        "status.db.ok":          "{rows:,} / {max_rows:,} ({pct}%)\n`[{bar}]`",
        "status.db.err":         "❌ `{err}`",
        "status.db.off":         "⚠️ In-memory only",

        # !memory & !remind
        "memory.title":   "🧠 Long-Term Memories ({n})",
        "memory.empty":   "📭 No saved memories yet.\nUse `!memory add <note>` or just tell me in chat to remember something!",
        "memory.added":   "✅ Saved memory **#{id}** (`{cat}`): {content}",
        "memory.deleted": "🗑️ Deleted memory **#{id}**.",
        "memory.not_found": "❌ Memory #{id} not found.",
        "memory.cleared": "🧹 Cleared **{n}** saved memories.",
        "memory.usage":   "Usage: `!memory [add <text> | del <id> | clear]`",

        "remind.title":     "⏰ Pending Reminders ({n})",
        "remind.empty":     "📭 No pending reminders.\nExample: `!remind 20m Check deployment` or ask me naturally in chat!",
        "remind.set":       "⏰ Scheduled reminder **#{id}** for <t:{ts}:F> (<t:{ts}:R>): {msg}",
        "remind.cancelled": "✅ Cancelled reminder **#{id}**.",
        "remind.not_found": "❌ Reminder #{id} not found.",
        "remind.usage":     "Usage: `!remind <30s|15m|2h|1d> <message>` · `!remind list` · `!remind del <id>`",

        # Message utilities
        "need.guild":       "❌ This command only works in a server channel.",
        "need.reply":       "❌ Reply to a message, or provide a message ID / Discord message link.",
        "need.reply.pin":   "❌ Reply to a message, or provide a message ID / Discord message link to pin.",
        "del.fail":         "❌ Delete failed: `{err}`",
        "pin.fail":         "❌ Pin failed: `{err}`",
        "toast.deleted":    "🗑️ Deleted.",
        "toast.pinned":     "📌 Pinned.",
        "toast.invalid_data": "❌ Invalid data.",
        "toast.owner_only": "❌ Owner only.",

        # handlers.py
        "processing":      "⏳",
        "error.agent":     "❌ Processing failed. Please try again.",
        "followup.header": "💡 **You might also ask:**",

        # ─── tools_discord.py — AI tool results ───────────────────────────
        "tools.user_not_found":            "❌ Could not resolve user_id for '{raw}'.{hint} Try mentioning them (`<@id>`), replying to their message, or providing a numeric Discord user ID.",
        "tools.user_not_found_hint":       " Did you mean: {suggestions}?",
        "tools.resolve_missing_username":  "❌ Missing username to look up.",
        "tools.resolved_user":             "✅ @{handle} → user_id: {uid}{extra}",
        "tools.search_user_missing_query": "❌ Missing name/username to search for.",
        "tools.search_user_no_match":      "❌ No user matching '{query}' found in server members or known-user directory.",
        "tools.search_user_header":        "🔎 {n} match(es) for '{query}':",
        "tools.sent_message":              "✅ Message sent (ID {mid}) to {target} — {url}",
        "tools.send_failed":               "❌ Failed to send: {err}",
        "tools.embed_sent":                "✅ Embed sent (ID {mid}) to {target} — {url}",
        "tools.embed_failed":              "❌ Failed to send embed: {err}",
        "tools.emoji_created":             "✅ Created custom emoji {tag} (`{name}`, ID `{id}`).",
        "tools.emoji_deleted":             "🗑️ Deleted custom emoji `{name}`.",
        "tools.emoji_failed":              "❌ Emoji action failed: {err}",
        "tools.reacted":                   "✅ Reacted {emoji} to message {mid}.",
        "tools.unreacted":                 "✅ Removed reaction {emoji} from message {mid}.",
        "tools.react_failed":              "❌ React failed: {err}",
        "tools.deleted_message":           "✅ Deleted message {mid}.",
        "tools.delete_failed":             "❌ Delete failed: {err}",
        "tools.pinned_message":            "✅ Pinned message {mid} — {url}",
        "tools.pin_failed":                "❌ Pin failed: {err}",
        "tools.unpinned_message":          "✅ Unpinned message {mid}.",
        "tools.unpinned_all":              "✅ Unpinned all messages ({n}).",
        "tools.unpin_failed":              "❌ Unpin failed: {err}",
        "tools.banned_user":               "✅ Banned user {uid}.",
        "tools.banned_user_reason":        "✅ Banned user {uid} (reason: {reason}).",
        "tools.ban_failed":                "❌ Ban failed: {err}",
        "tools.unbanned_user":             "✅ Unbanned user {uid}.",
        "tools.unban_failed":              "❌ Unban failed: {err}",
        "tools.kicked_user":               "✅ Kicked user {uid}.",
        "tools.kicked_user_reason":        "✅ Kicked user {uid} (reason: {reason}).",
        "tools.kick_failed":               "❌ Kick failed: {err}",
        "tools.muted_user":                "✅ Timed out user {uid} ({dur}).",
        "tools.mute_minutes":              "{n} min",
        "tools.mute_max28d":               "28 days (Discord max timeout)",
        "tools.mute_failed":               "❌ Mute/timeout failed: {err}",
        "tools.unmuted_user":              "✅ Removed timeout for user {uid}.",
        "tools.unmute_failed":             "❌ Unmute failed: {err}",
        "tools.forwarded_message":         "✅ Forwarded message {mid} → {dest} — {url}",
        "tools.forward_failed":            "❌ Forward failed: {err}",
        "tools.copied_message":            "✅ Copied message {mid} → {dest} — {url}",
        "tools.copy_failed":               "❌ Copy failed: {err}",
        "tools.poll_needs_options":        "❌ Poll needs at least 2 options.",
        "tools.poll_created":              "✅ Created poll (ID {mid}) with {n} options — {url}",
        "tools.poll_failed":               "❌ Failed to create poll: {err}",
        "tools.chat_info_name":            "📛 Name: {name}",
        "tools.chat_info_id":              "🆔 ID: {id}",
        "tools.chat_info_type":            "📂 Type: {type}",
        "tools.chat_info_server":          "🏠 Server: {server} (ID: {gid})",
        "tools.chat_info_description":     "📄 Topic: {desc}",
        "tools.get_chat_info_failed":      "❌ Failed to get channel info: {err}",
        "tools.members_count":             "👥 Server {target} has {count:,} members.",
        "tools.members_count_failed":      "❌ Failed to get member count: {err}",
        "tools.title_changed":             "✅ Channel name changed to '{title}'.",
        "tools.title_failed":              "❌ Failed to change name: {err}",
        "tools.description_updated":       "✅ Channel topic updated.",
        "tools.description_failed":        "❌ Failed to update topic: {err}",
        "tools.photo_sent":                "✅ Sent photo (ID {mid}) to {target} — {url}",
        "tools.photo_failed":              "❌ Failed to send photo: {err}",
        "tools.message_edited":            "✅ Edited message {mid} — {url}",
        "tools.edit_failed":               "❌ Edit failed: {err}",
        "tools.sticker_sent":              "✅ Sent sticker (ID {mid}) to {target} — {url}",
        "tools.sticker_created":           "✅ Created sticker **{name}** (ID `{id}`).",
        "tools.sticker_failed":            "❌ Sticker action failed: {err}",
        "tools.animation_sent":            "✅ Sent animation/GIF (ID {mid}) to {target} — {url}",
        "tools.animation_failed":          "❌ Failed to send animation: {err}",
        "tools.file_url_fetch_failed":     "❌ Could not download file from URL: {ref}",
        "tools.file_sent":                 "✅ Sent file '{fname}' ({size}) to {target} (msg_id={mid}) — {url}",
        "tools.file_send_failed":          "❌ Failed to send file: {err}",
        "tools.left_chat":                 "✅ Bot left server {target}.",
        "tools.leave_chat_failed":         "❌ Failed to leave server: {err}",
        "tools.invite_link_created":       "✅ Created invite link for {target}:",
        "tools.invite_link_line":          "🔗 {link}",
        "tools.invite_link_expiry":        "⏰ Expires in {hours}h",
        "tools.invite_link_limit":         "👥 Limit: {limit} uses",
        "tools.invite_link_failed":        "❌ Failed to create invite link: {err}",
        "tools.media_group_empty":         "❌ Media list is empty.",
        "tools.media_group_invalid":       "❌ No valid media.",
        "tools.media_group_sent":          "✅ Sent album of {n} files to {target} (msg_id={mid}) — {url}",
        "tools.media_group_failed":        "❌ Failed to send media group: {err}",
        "tools.user_info_name":            "👤 {name}",
        "tools.user_info_id":              "🆔 ID: {id}",
        "tools.user_info_username":        "🔗 @{username}",
        "tools.user_info_status":          "📋 Status: {status}",
        "tools.user_info_roles":           "🏷️ Roles: {roles}",
        "tools.user_info_is_bot":          "🤖 Bot: Yes",
        "tools.user_info_fetch_failed":    "🆔 ID: {uid} (could not fetch member info from this server)",
        "tools.user_info_not_found":       "Not found user {uid}.",
        "tools.user_nick_set":             "✅ Set nickname '{nick}' for user {uid}.",
        "tools.user_nick_failed":          "❌ Failed to set nickname: {err}",
        "tools.no_guild":                  "❌ This action requires a Discord server (not available in DM).",
        "tools.channel_not_found":         "❌ Channel not found: {target}.",

        # ─── Tool status labels ───────────────────────────────────────────
        "tool_status.web_search":               "🌐 Searching the web…",
        "tool_status.fetch_url":                "🔗 Reading web page…",
        "tool_status.arxiv_search":             "📚 Searching ArXiv…",
        "tool_status.run_python":               "💻 Running Python code…",
        "tool_status.memory_save":              "🧠 Saving memory…",
        "tool_status.memory_list":              "🧠 Reading memories…",
        "tool_status.memory_delete":            "🧠 Deleting memory…",
        "tool_status.reminder_create":          "⏰ Scheduling reminder…",
        "tool_status.reminder_list":            "⏰ Checking reminders…",
        "tool_status.reminder_cancel":          "⏰ Cancelling reminder…",
        "tool_status.dc_voice_join":            "🔊 Joining voice channel…",
        "tool_status.dc_voice_leave":           "👋 Leaving voice channel…",
        "tool_status.dc_voice_speak":           "🗣️ Speaking in voice…",
        "tool_status.dc_voice_play":            "🎵 Loading audio for voice…",
        "tool_status.dc_voice_control":         "🎛️ Controlling voice…",
        "tool_status.dc_send_embed":            "✨ Sending rich embed…",
        "tool_status.dc_edit_embed":            "✏️ Editing embed…",
        "tool_status.dc_fetch_message":         "🔗 Fetching Discord message…",
        "tool_status.dc_read_channel_messages": "📖 Reading channel messages…",
        "tool_status.dc_list_emojis":           "😀 Listing server emojis…",
        "tool_status.dc_create_emoji":          "✨ Creating custom emoji…",
        "tool_status.dc_delete_emoji":          "🗑️ Deleting custom emoji…",
        "tool_status.dc_list_stickers":         "🎭 Listing server stickers…",
        "tool_status.dc_create_sticker":        "✨ Creating server sticker…",
        "tool_status.dc_send_message":          "📤 Sending message…",
        "tool_status.dc_react":                 "😊 Adding reaction…",
        "tool_status.dc_remove_reaction":       "😊 Removing reaction…",
        "tool_status.dc_delete_message":        "🗑️ Deleting message…",
        "tool_status.dc_pin_message":           "📌 Pinning message…",
        "tool_status.dc_unpin_message":         "📌 Unpinning…",
        "tool_status.dc_ban_user":              "🚫 Banning user…",
        "tool_status.dc_unban_user":            "✅ Unbanning user…",
        "tool_status.dc_kick_user":             "👢 Kicking user…",
        "tool_status.dc_mute_user":             "🔇 Timing out user…",
        "tool_status.dc_unmute_user":           "🔊 Removing timeout…",
        "tool_status.dc_forward_message":       "↪️ Forwarding message…",
        "tool_status.dc_copy_message":          "📋 Copying message…",
        "tool_status.dc_send_poll":             "📊 Creating poll…",
        "tool_status.dc_get_channel_info":      "ℹ️ Getting channel info…",
        "tool_status.dc_get_members_count":     "👥 Counting members…",
        "tool_status.dc_set_channel_name":      "✏️ Renaming channel…",
        "tool_status.dc_set_channel_topic":     "📝 Updating topic…",
        "tool_status.dc_send_photo":            "🖼️ Sending photo…",
        "tool_status.dc_edit_message":          "✏️ Editing message…",
        "tool_status.dc_send_sticker":          "🎭 Sending sticker…",
        "tool_status.dc_send_animation":        "🎬 Sending animation/GIF…",
        "tool_status.dc_send_document":         "📤 Sending file…",
        "tool_status.dc_leave_server":          "🚪 Leaving server…",
        "tool_status.dc_create_invite_link":    "🔗 Creating invite link…",
        "tool_status.dc_send_media_group":      "🖼️ Sending album…",
        "tool_status.dc_get_user_info":         "👤 Getting user info…",
        "tool_status.dc_set_user_nickname":     "🏷️ Setting nickname…",
        "tool_status.dc_resolve_user":          "🔎 Resolving user…",
        "tool_status.dc_search_user":           "🔎 Searching users…",
        "tool_status.dc_list_channels":         "📑 Listing channels…",
        "tool_status.dc_manage_role":           "🎭 Managing roles…",
        "tool_status.dc_search_history":        "🔎 Searching channel history…",
        "tool_status.dc_purge_messages":        "🧹 Purging messages…",
        "tool_status.dc_delete_last_n_messages":"🧹 Deleting recent messages…",
        "tool_status.dc_purge_user_messages":   "🧹 Deleting member's messages…",

        # Inbound file content
        "file.content_header":      "--- Content of file '{filename}' ---",
        "file.truncated":           "\n…[content truncated — too long]",
        "file.xlsx_rows_truncated": "…[more rows, truncated]",
    },

    # ═══════════════════════════════════════════════════════════════════════
    # VI_VN
    # ═══════════════════════════════════════════════════════════════════════
    "vi": {

        # !start
        "start.title": "🤖 Trợ Lý AI Cá Nhân trên Discord",
        "start.desc": (
            "Trợ lý AI cá nhân chạy Gemini dành riêng cho bạn trên Discord — hỗ trợ **Voice & Đọc văn bản (Neural TTS)**, "
            "**Rich Embed**, **Custom Emoji & Sticker**, **Đọc link tin nhắn Discord**, "
            "**Bộ nhớ dài hạn**, **Hẹn giờ nhắc việc**, **Tìm kiếm web** và **Chạy Python**.\n\n"
            "Dùng `!help` hoặc `/help` để xem toàn bộ lệnh, hoặc nhắn tự nhiên như trò chuyện!"
        ),

        # !help
        "help.title":          "📖 Lệnh Trợ Lý Cá Nhân (`!cmd` hoặc `/cmd`)",
        "help.sec.assistant":  "🧠 Trợ Lý Cá Nhân",
        "help.sec.voice":      "🔊 Voice & Âm Thanh Discord",
        "help.sec.utils":      "🧹 Tiện Ích Tin Nhắn",
        "help.sec.ai":         "⚙️ AI & Cài Đặt",
        "help.models.title":   "📋 Danh sách Model",

        # !reset
        "reset.done":    "🗑️ Đã xóa lịch sử hội thoại của kênh này *(vẫn giữ nguyên bộ nhớ dài hạn)*.",
        "sysreset.done": "🗑️ Đã xóa **toàn bộ** lịch sử hội thoại *(vẫn giữ nguyên bộ nhớ dài hạn)*.",

        # !model
        "model.current":       "🤖 Model hiện tại: `{model}`\n\nChọn model:",
        "model.switched":      "✅ Đã đổi sang **{label}**",
        "model.fallback_note": "⚠️ Đang chọn **{configured}**, nhưng câu trả lời gần nhất thực ra đến từ **{actual}** (tự fallback — do hết quota/rate-limit).",

        # !plugins
        "plugins.status":   "🔌 Plugins: {state}\nDùng `!plugins on` hoặc `!plugins off`.",
        "plugins.on":       "🔌 Plugins: ✅ Đã bật",
        "plugins.off":      "🔌 Plugins: ❌ Đã tắt",
        "plugins.usage":    "Dùng `!plugins on` hoặc `!plugins off`.",
        "plugins.enabled":  "✅ Bật",
        "plugins.disabled": "❌ Tắt",

        # !lang
        "lang.current": "🌐 Ngôn ngữ: {name}\n\nHỗ trợ:\n{list}\n\nDùng `!lang en` hoặc `!lang vi`.",
        "lang.set":     "✅ Đã đổi sang **{name}**.",
        "lang.invalid": "❌ Ngôn ngữ không hợp lệ. Hỗ trợ: {list}",

        # !status
        "status.title":          "📊 Trạng Thái Trợ Lý Cá Nhân",
        "status.conv":           "🆔 Kênh Conv",
        "status.history":        "📝 Lịch sử",
        "status.msgs":           "{n} tin",
        "status.model":          "🤖 Model",
        "status.model_fallback": "**{actual}** *(đã chọn: {configured} — đang tự fallback)*",
        "status.plugins":        "🔌 Plugins",
        "status.followup":       "💬 Follow-up",
        "status.db.ok":          "{rows:,} / {max_rows:,} ({pct}%)\n`[{bar}]`",
        "status.db.err":         "❌ `{err}`",
        "status.db.off":         "⚠️ Chỉ chạy trên RAM",

        # !memory & !remind
        "memory.title":     "🧠 Bộ Nhớ Dài Hạn ({n})",
        "memory.empty":     "📭 Chưa có ghi nhớ dài hạn nào.\nDùng `!memory add <ghi chú>` hoặc cứ nhắn trực tiếp cho bot nhớ giúp bạn!",
        "memory.added":     "✅ Đã lưu ghi nhớ **#{id}** (`{cat}`): {content}",
        "memory.deleted":   "🗑️ Đã xóa ghi nhớ **#{id}**.",
        "memory.not_found": "❌ Không tìm thấy ghi nhớ #{id}.",
        "memory.cleared":   "🧹 Đã xóa **{n}** ghi nhớ.",
        "memory.usage":     "Cú pháp: `!memory [add <nội dung> | del <id> | clear]`",

        "remind.title":     "⏰ Lịch Nhắc Đang Chờ ({n})",
        "remind.empty":     "📭 Không có lịch nhắc nào đang chờ.\nVí dụ: `!remind 20m Kiểm tra deploy` hoặc nhờ bot nhắc tự nhiên trong chat!",
        "remind.set":       "⏰ Đã đặt nhắc hẹn **#{id}** vào <t:{ts}:F> (<t:{ts}:R>): {msg}",
        "remind.cancelled": "✅ Đã hủy nhắc hẹn **#{id}**.",
        "remind.not_found": "❌ Không tìm thấy nhắc hẹn #{id}.",
        "remind.usage":     "Cú pháp: `!remind <30s|15m|2h|1d> <nội dung>` · `!remind list` · `!remind del <id>`",

        # Message utilities
        "need.guild":       "❌ Lệnh này chỉ hoạt động trong kênh server.",
        "need.reply":       "❌ Reply vào tin nhắn, hoặc truyền message ID / link tin nhắn Discord.",
        "need.reply.pin":   "❌ Reply vào tin nhắn cần ghim, hoặc truyền message ID / link tin nhắn Discord.",
        "del.fail":         "❌ Xóa thất bại: `{err}`",
        "pin.fail":         "❌ Ghim thất bại: `{err}`",
        "toast.deleted":    "🗑️ Đã xóa.",
        "toast.pinned":     "📌 Đã ghim.",
        "toast.invalid_data": "❌ Dữ liệu không hợp lệ.",
        "toast.owner_only": "❌ Chỉ chủ nhân mới được dùng nút này.",

        # handlers.py
        "processing":      "⏳",
        "error.agent":     "❌ Xử lý thất bại. Vui lòng thử lại.",
        "followup.header": "💡 **Bạn có thể hỏi tiếp:**",

        # ─── tools_discord.py — kết quả tool AI ───────────────────────────
        "tools.user_not_found":            "❌ Không tìm được user_id cho '{raw}'.{hint} Hãy tag họ (`<@id>`), reply tin nhắn của họ, hoặc cung cấp Discord user ID dạng số.",
        "tools.user_not_found_hint":       " Ý bạn có phải: {suggestions}?",
        "tools.resolve_missing_username":  "❌ Thiếu username cần tra.",
        "tools.resolved_user":             "✅ @{handle} → user_id: {uid}{extra}",
        "tools.search_user_missing_query": "❌ Thiếu tên/username cần tìm.",
        "tools.search_user_no_match":      "❌ Không tìm thấy user nào khớp với '{query}' trong server hoặc danh bạ.",
        "tools.search_user_header":        "🔎 {n} kết quả khớp với '{query}':",
        "tools.sent_message":              "✅ Đã gửi tin nhắn (ID {mid}) tới {target} — {url}",
        "tools.send_failed":               "❌ Gửi thất bại: {err}",
        "tools.embed_sent":                "✅ Đã gửi Embed (ID {mid}) tới {target} — {url}",
        "tools.embed_failed":              "❌ Gửi Embed thất bại: {err}",
        "tools.emoji_created":             "✅ Đã tạo custom emoji {tag} (`{name}`, ID `{id}`).",
        "tools.emoji_deleted":             "🗑️ Đã xóa custom emoji `{name}`.",
        "tools.emoji_failed":              "❌ Thao tác emoji thất bại: {err}",
        "tools.reacted":                   "✅ Đã react {emoji} vào tin nhắn {mid}.",
        "tools.unreacted":                 "✅ Đã gỡ reaction {emoji} khỏi tin nhắn {mid}.",
        "tools.react_failed":              "❌ React thất bại: {err}",
        "tools.deleted_message":           "✅ Đã xóa tin nhắn {mid}.",
        "tools.delete_failed":             "❌ Xóa thất bại: {err}",
        "tools.pinned_message":            "✅ Đã ghim tin nhắn {mid} — {url}",
        "tools.pin_failed":                "❌ Ghim thất bại: {err}",
        "tools.unpinned_message":          "✅ Đã bỏ ghim tin nhắn {mid}.",
        "tools.unpinned_all":              "✅ Đã bỏ ghim tất cả tin nhắn ({n}).",
        "tools.unpin_failed":              "❌ Bỏ ghim thất bại: {err}",
        "tools.banned_user":               "✅ Đã ban user {uid}.",
        "tools.banned_user_reason":        "✅ Đã ban user {uid} (lý do: {reason}).",
        "tools.ban_failed":                "❌ Ban thất bại: {err}",
        "tools.unbanned_user":             "✅ Đã unban user {uid}.",
        "tools.unban_failed":              "❌ Unban thất bại: {err}",
        "tools.kicked_user":               "✅ Đã kick user {uid}.",
        "tools.kicked_user_reason":        "✅ Đã kick user {uid} (lý do: {reason}).",
        "tools.kick_failed":               "❌ Kick thất bại: {err}",
        "tools.muted_user":                "✅ Đã timeout user {uid} ({dur}).",
        "tools.mute_minutes":              "{n} phút",
        "tools.mute_max28d":               "28 ngày (giới hạn timeout tối đa của Discord)",
        "tools.mute_failed":               "❌ Mute/timeout thất bại: {err}",
        "tools.unmuted_user":              "✅ Đã gỡ timeout cho user {uid}.",
        "tools.unmute_failed":             "❌ Unmute thất bại: {err}",
        "tools.forwarded_message":         "✅ Đã forward tin nhắn {mid} → {dest} — {url}",
        "tools.forward_failed":            "❌ Forward thất bại: {err}",
        "tools.copied_message":            "✅ Đã copy tin nhắn {mid} → {dest} — {url}",
        "tools.copy_failed":               "❌ Copy thất bại: {err}",
        "tools.poll_needs_options":        "❌ Poll cần ít nhất 2 lựa chọn.",
        "tools.poll_created":              "✅ Đã tạo poll (ID {mid}) với {n} lựa chọn — {url}",
        "tools.poll_failed":               "❌ Tạo poll thất bại: {err}",
        "tools.chat_info_name":            "📛 Tên: {name}",
        "tools.chat_info_id":              "🆔 ID: {id}",
        "tools.chat_info_type":            "📂 Loại: {type}",
        "tools.chat_info_server":          "🏠 Server: {server} (ID: {gid})",
        "tools.chat_info_description":     "📄 Chủ đề/Mô tả: {desc}",
        "tools.get_chat_info_failed":      "❌ Lấy thông tin thất bại: {err}",
        "tools.members_count":             "👥 Server {target} có {count:,} thành viên.",
        "tools.members_count_failed":      "❌ Lấy số thành viên thất bại: {err}",
        "tools.title_changed":             "✅ Đã đổi tên kênh thành '{title}'.",
        "tools.title_failed":              "❌ Đổi tên thất bại: {err}",
        "tools.description_updated":       "✅ Đã cập nhật mô tả kênh.",
        "tools.description_failed":        "❌ Cập nhật mô tả thất bại: {err}",
        "tools.photo_sent":                "✅ Đã gửi ảnh (ID {mid}) tới {target} — {url}",
        "tools.photo_failed":              "❌ Gửi ảnh thất bại: {err}",
        "tools.message_edited":            "✅ Đã sửa tin nhắn {mid} — {url}",
        "tools.edit_failed":               "❌ Sửa thất bại: {err}",
        "tools.sticker_sent":              "✅ Đã gửi sticker (ID {mid}) tới {target} — {url}",
        "tools.sticker_created":           "✅ Đã tạo sticker **{name}** (ID `{id}`).",
        "tools.sticker_failed":            "❌ Thao tác sticker thất bại: {err}",
        "tools.animation_sent":            "✅ Đã gửi animation/GIF (ID {mid}) tới {target} — {url}",
        "tools.animation_failed":          "❌ Gửi animation thất bại: {err}",
        "tools.file_url_fetch_failed":     "❌ Không thể tải file từ URL: {ref}",
        "tools.file_sent":                 "✅ Đã gửi file '{fname}' ({size}) tới {target} (msg_id={mid}) — {url}",
        "tools.file_send_failed":          "❌ Gửi file thất bại: {err}",
        "tools.left_chat":                 "✅ Bot đã rời server {target}.",
        "tools.leave_chat_failed":         "❌ Rời server thất bại: {err}",
        "tools.invite_link_created":       "✅ Đã tạo link mời cho {target}:",
        "tools.invite_link_line":          "🔗 {link}",
        "tools.invite_link_expiry":        "⏰ Hết hạn sau {hours}h",
        "tools.invite_link_limit":         "👥 Giới hạn: {limit} lượt dùng",
        "tools.invite_link_failed":        "❌ Tạo link mời thất bại: {err}",
        "tools.media_group_empty":         "❌ Danh sách media trống.",
        "tools.media_group_invalid":       "❌ Không có media hợp lệ.",
        "tools.media_group_sent":          "✅ Đã gửi album {n} file tới {target} (msg_id={mid}) — {url}",
        "tools.media_group_failed":        "❌ Gửi media group thất bại: {err}",
        "tools.user_info_name":            "👤 {name}",
        "tools.user_info_id":              "🆔 ID: {id}",
        "tools.user_info_username":        "🔗 @{username}",
        "tools.user_info_status":          "📋 Trạng thái: {status}",
        "tools.user_info_roles":           "🏷️ Roles: {roles}",
        "tools.user_info_is_bot":          "🤖 Bot: Có",
        "tools.user_info_fetch_failed":    "🆔 ID: {uid} (không lấy được thông tin từ server này)",
        "tools.user_info_not_found":       "Không tìm thấy user {uid}.",
        "tools.user_nick_set":             "✅ Đã đổi biệt danh thành '{nick}' cho user {uid}.",
        "tools.user_nick_failed":          "❌ Đổi biệt danh thất bại: {err}",
        "tools.no_guild":                  "❌ Hành động này chỉ dùng được trong server Discord (không dùng được trong DM).",
        "tools.channel_not_found":         "❌ Không tìm thấy kênh: {target}.",

        # ─── Nhãn trạng thái khi tool đang chạy ───────────────────────────
        "tool_status.web_search":               "🌐 Đang tìm kiếm web…",
        "tool_status.fetch_url":                "🔗 Đang đọc trang web…",
        "tool_status.arxiv_search":             "📚 Đang tìm kiếm ArXiv…",
        "tool_status.run_python":               "💻 Đang chạy code Python…",
        "tool_status.memory_save":              "🧠 Đang lưu ghi nhớ…",
        "tool_status.memory_list":              "🧠 Đang đọc bộ nhớ…",
        "tool_status.memory_delete":            "🧠 Đang xóa ghi nhớ…",
        "tool_status.reminder_create":          "⏰ Đang đặt nhắc hẹn…",
        "tool_status.reminder_list":            "⏰ Đang xem lịch nhắc…",
        "tool_status.reminder_cancel":          "⏰ Đang hủy nhắc hẹn…",
        "tool_status.dc_voice_join":            "🔊 Đang vào kênh Voice…",
        "tool_status.dc_voice_leave":           "👋 Đang rời kênh Voice…",
        "tool_status.dc_voice_speak":           "🗣️ Đang đọc trong Voice…",
        "tool_status.dc_voice_play":            "🎵 Đang tải audio cho Voice…",
        "tool_status.dc_voice_control":         "🎛️ Đang điều khiển Voice…",
        "tool_status.dc_send_embed":            "✨ Đang gửi Embed…",
        "tool_status.dc_edit_embed":            "✏️ Đang sửa Embed…",
        "tool_status.dc_fetch_message":         "🔗 Đang đọc tin nhắn Discord…",
        "tool_status.dc_read_channel_messages": "📖 Đang đọc tin nhắn kênh…",
        "tool_status.dc_list_emojis":           "😀 Đang liệt kê emoji server…",
        "tool_status.dc_create_emoji":          "✨ Đang tạo custom emoji…",
        "tool_status.dc_delete_emoji":          "🗑️ Đang xóa custom emoji…",
        "tool_status.dc_list_stickers":         "🎭 Đang liệt kê sticker server…",
        "tool_status.dc_create_sticker":        "✨ Đang tạo sticker server…",
        "tool_status.dc_send_message":          "📤 Đang gửi tin nhắn…",
        "tool_status.dc_react":                 "😊 Đang thả reaction…",
        "tool_status.dc_remove_reaction":       "😊 Đang gỡ reaction…",
        "tool_status.dc_delete_message":        "🗑️ Đang xóa tin nhắn…",
        "tool_status.dc_pin_message":           "📌 Đang ghim tin nhắn…",
        "tool_status.dc_unpin_message":         "📌 Đang bỏ ghim…",
        "tool_status.dc_ban_user":              "🚫 Đang ban user…",
        "tool_status.dc_unban_user":            "✅ Đang unban user…",
        "tool_status.dc_kick_user":             "👢 Đang kick user…",
        "tool_status.dc_mute_user":             "🔇 Đang timeout user…",
        "tool_status.dc_unmute_user":           "🔊 Đang gỡ timeout…",
        "tool_status.dc_forward_message":       "↪️ Đang forward tin nhắn…",
        "tool_status.dc_copy_message":          "📋 Đang copy tin nhắn…",
        "tool_status.dc_send_poll":             "📊 Đang tạo poll…",
        "tool_status.dc_get_channel_info":      "ℹ️ Đang lấy thông tin kênh…",
        "tool_status.dc_get_members_count":     "👥 Đang đếm thành viên…",
        "tool_status.dc_set_channel_name":      "✏️ Đang đổi tên kênh…",
        "tool_status.dc_set_channel_topic":     "📝 Đang cập nhật mô tả kênh…",
        "tool_status.dc_send_photo":            "🖼️ Đang gửi ảnh…",
        "tool_status.dc_edit_message":          "✏️ Đang sửa tin nhắn…",
        "tool_status.dc_send_sticker":          "🎭 Đang gửi sticker…",
        "tool_status.dc_send_animation":        "🎬 Đang gửi animation/GIF…",
        "tool_status.dc_send_document":         "📤 Đang gửi file…",
        "tool_status.dc_leave_server":          "🚪 Đang rời server…",
        "tool_status.dc_create_invite_link":    "🔗 Đang tạo link mời…",
        "tool_status.dc_send_media_group":      "🖼️ Đang gửi album…",
        "tool_status.dc_get_user_info":         "👤 Đang lấy thông tin user…",
        "tool_status.dc_set_user_nickname":     "🏷️ Đang đổi biệt danh…",
        "tool_status.dc_resolve_user":          "🔎 Đang tra user…",
        "tool_status.dc_search_user":           "🔎 Đang tìm user…",
        "tool_status.dc_list_channels":         "📑 Đang liệt kê kênh…",
        "tool_status.dc_manage_role":           "🎭 Đang quản lý role…",
        "tool_status.dc_search_history":        "🔎 Đang tra cứu lịch sử kênh…",
        "tool_status.dc_purge_messages":        "🧹 Đang dọn tin nhắn…",
        "tool_status.dc_delete_last_n_messages":"🧹 Đang xóa các tin gần nhất…",
        "tool_status.dc_purge_user_messages":   "🧹 Đang xóa tin của thành viên…",

        # Inbound file content
        "file.content_header":      "--- Nội dung file '{filename}' ---",
        "file.truncated":           "\n…[nội dung bị cắt bớt vì quá dài]",
        "file.xlsx_rows_truncated": "…[còn nhiều dòng hơn, đã cắt bớt]",
    },
}


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def t(key: str, lang: str = DEFAULT_LANG, **kwargs) -> str:
    """
    Look up a translation key.
    Falls back to EN if the key is missing in the target language.
    Format kwargs are applied with str.format() — silently ignored if unused.
    """
    lang = lang if lang in _T else DEFAULT_LANG
    text = _T[lang].get(key) or _T[DEFAULT_LANG].get(key, key)
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, ValueError):
            pass
    return text


def lang_name(lang: str) -> str:
    return SUPPORTED.get(lang, lang)


def lang_list_str() -> str:
    return "\n".join(f"• `{code}` — {name}" for code, name in SUPPORTED.items())
