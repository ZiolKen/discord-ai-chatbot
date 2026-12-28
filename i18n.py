"""
i18n.py — UI string tables for EN_US and VI_VN (Discord Markdown format).

Usage:
    from i18n import t
    await ctx.reply(t("reset.done", lang))
    await ctx.reply(t("warn.added", lang, uid=uid, count=2, max=3))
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

        # !start / /start
        "start": (
            "🤖 **AI Agent Discord**\n\n"
            "Use `!help` or `/help` to see all commands.\n"
            "*(Tip: prefix commands `!cmd` also support Discord Reply for moderation & purge!)*"
        ),

        # !help
        "help.title":          "📖 **Available Commands** (`!cmd` or `/cmd`)",
        "help.mod":            "🛡️ Moderation",
        "help.del":            "`!del [id]` — Delete a message (reply or ID)",
        "help.pin":            "`!pin [id]` — Pin the replied message (or ID)",
        "help.ban":            "`!ban [@u] [reason]` — Ban user",
        "help.unban":          "`!unban @u|id` — Unban user",
        "help.kick":           "`!kick [@u] [reason]` — Kick user",
        "help.mute":           "`!mute [@u] <time>` — Timeout (5m 2h 1d 1w, max 28d)",
        "help.unmute":         "`!unmute @u` — Remove timeout",
        "help.addadmin":       "`!addadmin [@u] [flags]` — Grant admin/mod role",
        "help.addadmin.flags": "   Flags: `del pin inv restrict topics promote info video title:RoleName full` (**full**=Administrator)",
        "help.rmadmin":        "`!rmadmin @u` — Remove admin/mod roles",
        "help.warn":           "`!warn [@u] [reason]` — Warn user (auto-ban at max)",
        "help.warns":          "`!warns [@u]` — View warn count",
        "help.resetwarns":     "`!resetwarns @u` — Reset warns",
        "help.feed":           "`!feed [channel_id] [n]` — Last n messages (default 5); pass channel_id in DM",
        "help.ai":             "💬 AI Conversation",
        "help.reset":          "`!reset` — Clear chat history",
        "help.sysreset":       "`!sysreset` — Clear ALL history",
        "help.model":          "`!model` — Select AI model",
        "help.plugins":        "`!plugins [on|off]` — Toggle plugins",
        "help.topic":          "`!topic [on|off]` — Thread isolation mode",
        "help.status":         "`!status` — Bot status",
        "help.lang":           "`!lang [en|vi]` — Switch language",
        "help.models.title":   "📋 Models",

        # !reset
        "reset.done":    "🗑️ Conversation history cleared.",
        "sysreset.done": "🗑️ **All** conversation history cleared.",

        # !model
        "model.current":       "🤖 Current model: `{model}`\n\nSelect model:",
        "model.switched":      "✅ Switched to **{label}**",
        "model.fallback_note": "⚠️ Configured as **{configured}**, but the last reply actually came from **{actual}** (auto fallback — quota/rate-limit).",

        # !plugins
        "plugins.status":   "🔌 Plugins: {state}\nUse `!plugins on` or `!plugins off`.",
        "plugins.on":       "🔌 Plugins: ✅ Enabled",
        "plugins.off":      "🔌 Plugins: ❌ Disabled",
        "plugins.usage":    "Use `!plugins on` or `!plugins off`.",
        "plugins.enabled":  "✅ Enabled",
        "plugins.disabled": "❌ Disabled",

        # !topic
        "topic.group_only": "❌ Thread/Topic Mode only works in server channels.",
        "topic.status":     "🏷️ Thread Isolation Mode: {state}\nUse `!topic on` or `!topic off`.",
        "topic.on":         "🏷️ Thread Isolation Mode: ✅ Enabled",
        "topic.off":        "🏷️ Thread Isolation Mode: ❌ Disabled",
        "topic.usage":      "Use `!topic on` or `!topic off`.",

        # !lang
        "lang.current": "🌐 Language: {name}\n\nAvailable:\n{list}\n\nUse `!lang en` or `!lang vi`.",
        "lang.set":     "✅ Language set to **{name}**.",
        "lang.invalid": "❌ Unknown language. Available: {list}",

        # !status
        "status.title":          "📊 **Status**",
        "status.conv":           "🆔 Conv",
        "status.history":        "📝 History",
        "status.msgs":           "{n} messages",
        "status.model":          "🤖 Model",
        "status.model_fallback": "🤖 Model     : **{actual}** *(configured: {configured} — auto fallback active)*",
        "status.plugins":        "🔌 Plugins",
        "status.followup":       "💬 Follow-up",
        "status.topic":          "🏷️ Thread Mode",
        "status.feed":           "📋 Feed buffer",
        "status.msgs_unit":      "messages",
        "status.db.ok":          "\n\n🗄️ **PostgreSQL**\n   {rows:,} / {max_rows:,}  ({pct}%)\n   `[{bar}]`",
        "status.db.err":         "\n\n🗄️ PostgreSQL: ❌ `{err}`",
        "status.db.off":         "\n\n🗄️ PostgreSQL: ⚠️ In-memory only",

        # Moderation
        "need.guild":     "❌ This command only works in a server channel.",
        "need.target":    "❌ Reply to a message, mention `@user`, provide a numeric user ID, or username.",
        "need.reply":     "❌ Reply to the message to delete or provide a message ID.",
        "need.reply.pin": "❌ Reply to the message to pin or provide a message ID.",
        "del.fail":       "❌ Delete failed: `{err}`",
        "pin.fail":       "❌ Pin failed: `{err}`",

        "ban.done":    "🚫 Banned user <@{uid}> (`{uid}`)",
        "ban.reason":  "\n📋 Reason: {reason}",
        "ban.fail":    "❌ Ban failed: `{err}`",
        "unban.done":  "✅ Unbanned user `{uid}`.",
        "unban.fail":  "❌ Unban failed: `{err}`",
        "kick.done":   "👢 Kicked user <@{uid}> (`{uid}`)",
        "kick.reason": "\n📋 Reason: {reason}",
        "kick.fail":   "❌ Kick failed: `{err}`",

        "mute.usage": (
            "❌ Syntax: `!mute @user <duration>`\n"
            "Units: `s`=sec  `m`=min  `h`=hour  `d`=day  `w`=week\n"
            "Example: `30s`  `5m`  `2h`  `1d`  `1w` *(Discord timeout max: 28 days)*"
        ),
        "mute.done":   "🔇 Timed out <@{uid}> (`{uid}`) — {dur}",
        "mute.max28d": "28d (Discord max)",
        "mute.fail":   "❌ Mute/timeout failed: `{err}`",
        "unmute.done": "🔊 Removed timeout for <@{uid}> (`{uid}`).",
        "unmute.fail": "❌ Unmute failed: `{err}`",

        # !cancel
        "cancel.done": "✅ Pending feed reply cancelled.",
        "cancel.none": "ℹ️ No pending feed reply to cancel.",

        # Feed → Reply
        "feed.reply.sent":        "✅ Reply sent to message `#{msg_id}`.",
        "feed.reply.fail":        "❌ Send failed: {err}",
        "feed.reply.empty":       "❌ Empty message — reply cancelled.",
        "feed.reply.modal_title": "Reply to message #{msg_id}",
        "feed.reply.modal_label": "Your reply message",
        "feed.reply.prompt_text": (
            "✏️ Reply to this message with the text you want to send to "
            "`#{msg_id}` (channel `{chat_id}`):\n\n"
            "*To cancel: `!cancel`*"
        ),
        "feed.reply.placeholder": "Type your reply…",

        # Feed / Monitor button feedback
        "toast.deleted":        "🗑️ Deleted.",
        "toast.pinned":         "📌 Pinned.",
        "toast.invalid_data":   "❌ Invalid data.",
        "toast.invalid_id":     "❌ Invalid ID.",
        "toast.unknown_action": "❌ Unknown action.",
        "toast.owner_only":     "❌ Owner only.",

        # Feed warn/mute/ban channel confirmations
        "feed.warn.msg":      "⚠️ User <@{uid}> (`{uid}`): {count}/{max} warnings.",
        "feed.warn.banned":   "\n🚫 Reached max → auto-banned.",
        "feed.warn.ban_fail": "\n❌ Auto-ban failed: {err}",
        "feed.mute.msg":      "🔇 Timed out <@{uid}> (`{uid}`) for 1h.",
        "feed.ban.msg":       "🚫 Banned <@{uid}> (`{uid}`).",

        "addadmin.usage": (
            "❌ Syntax: `!addadmin @user [flags]`\n"
            "Flags: `del pin inv restrict topics promote info video title:RoleName`\n"
            "**full** → Administrator permission\n"
            "No flags → default mod role (`del`, `pin`, `inv`, `video`, `topics`)"
        ),
        "addadmin.done":  "👑 Promoted <@{uid}> (`{uid}`) with role **{role}**",
        "addadmin.title": " (role: **{title}**)",
        "addadmin.perms": "\n📋 Permissions: {perms}",
        "addadmin.fail":  "❌ Promote failed: `{err}`",
        "rmadmin.done":   "🔽 Demoted <@{uid}> (`{uid}`) — removed roles: {roles}.",
        "rmadmin.none":   "ℹ️ User <@{uid}> has no removable admin/mod roles.",
        "rmadmin.fail":   "❌ Demote failed: `{err}`",

        "warn.added":      "⚠️ Warned <@{uid}> (`{uid}`) (**{count}/{max}**)",
        "warn.reason":     "\n📋 Reason: {reason}",
        "warn.banned":     "\n\n🚫 Reached {max} warns → Auto-banned.",
        "warn.ban_fail":   "\n\n❌ Auto-ban failed: `{err}`",
        "warns.single":    "⚠️ User <@{uid}> (`{uid}`): **{count}/{max}** warns.",
        "warns.none":      "✅ No one has been warned in this server.",
        "warns.title":     "⚠️ **Warn list** (max {max}):",
        "resetwarns.done": "✅ Warns reset for <@{uid}> (`{uid}`).",

        "feed.empty":        (
            "📋 Buffer empty — the bot needs to read channel messages first.\n"
            "Make sure `GROUP_CONTEXT_ENABLED=true` in config."
        ),
        "feed.header":       "📋 **{n} recent messages** (buffer: {buf}):",
        "feed.header.group": "📋 **{n} recent messages** from <#{chat_id}> (`{chat_id}`, buffer: {buf}):",
        "feed.empty.group":  "📋 Buffer for `{chat_id}` is empty.\nMake sure `GROUP_CONTEXT_ENABLED=true` is set.",
        "feed.no_data":      "📋 No feed data yet.\nMake sure `GROUP_CONTEXT_ENABLED=true`, then use `!feed <channel_id> [n]`.",
        "feed.multi_group":  "📋 Multiple channels in buffer. Specify one:\n`!feed <channel_id> [n]`\n\nAvailable:\n{ids}",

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
        "tools.sent_message":              "✅ Message sent (ID {mid}) to {target}.",
        "tools.send_failed":               "❌ Failed to send: {err}",
        "tools.reacted":                   "✅ Reacted {emoji} to message {mid}.",
        "tools.react_failed":              "❌ React failed: {err}",
        "tools.deleted_message":           "✅ Deleted message {mid}.",
        "tools.delete_failed":             "❌ Delete failed: {err}",
        "tools.pinned_message":            "✅ Pinned message {mid}.",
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
        "tools.forwarded_message":         "✅ Forwarded message {mid} → {dest}.",
        "tools.forward_failed":            "❌ Forward failed: {err}",
        "tools.copied_message":            "✅ Copied message {mid} → {dest}.",
        "tools.copy_failed":               "❌ Copy failed: {err}",
        "tools.poll_needs_options":        "❌ Poll needs at least 2 options.",
        "tools.poll_created":              "✅ Created poll (ID {mid}) with {n} options.",
        "tools.poll_failed":               "❌ Failed to create poll: {err}",
        "tools.chat_info_name":            "📛 Name: {name}",
        "tools.chat_info_id":              "🆔 ID: {id}",
        "tools.chat_info_type":            "📂 Type: {type}",
        "tools.chat_info_server":          "🏠 Server: {server} (ID: {gid})",
        "tools.chat_info_description":     "📄 Topic: {desc}",
        "tools.get_chat_info_failed":      "❌ Failed to get channel info: {err}",
        "tools.members_count":             "👥 Server {target} has {count:,} members.",
        "tools.members_count_failed":      "❌ Failed to get member count: {err}",
        "tools.dice_sent":                 "✅ Sent {emoji} (result: {value}).",
        "tools.dice_failed":               "❌ Failed to send dice: {err}",
        "tools.promoted_admin":            "✅ Promoted user {uid} with role '{role}'.",
        "tools.promote_failed":            "❌ Promote failed: {err}",
        "tools.demoted_admin":             "✅ Demoted user {uid} (removed: {roles}).",
        "tools.demote_failed":             "❌ Demote failed: {err}",
        "tools.title_changed":             "✅ Channel name changed to '{title}'.",
        "tools.title_failed":              "❌ Failed to change name: {err}",
        "tools.description_updated":       "✅ Channel topic updated.",
        "tools.description_failed":        "❌ Failed to update topic: {err}",
        "tools.photo_sent":                "✅ Sent photo (ID {mid}) to {target}.",
        "tools.photo_failed":              "❌ Failed to send photo: {err}",
        "tools.message_edited":            "✅ Edited message {mid}.",
        "tools.edit_failed":               "❌ Edit failed: {err}",
        "tools.sticker_sent":              "✅ Sent sticker (ID {mid}) to {target}.",
        "tools.sticker_failed":            "❌ Failed to send sticker: {err}",
        "tools.animation_sent":            "✅ Sent animation/GIF (ID {mid}) to {target}.",
        "tools.animation_failed":          "❌ Failed to send animation: {err}",
        "tools.file_url_fetch_failed":     "❌ Could not download file from URL: {ref}",
        "tools.file_sent":                 "✅ Sent file '{fname}' ({size}) to {target} (msg_id={mid}).",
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
        "tools.media_group_sent":          "✅ Sent album of {n} files to {target} (msg_id={mid}).",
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
        "tool_status.dc_send_message":          "📤 Sending message…",
        "tool_status.dc_react":                 "😊 Adding reaction…",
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
        "tool_status.dc_send_dice":             "🎲 Rolling dice…",
        "tool_status.dc_promote_admin":         "👑 Promoting admin…",
        "tool_status.dc_demote_admin":          "🔽 Demoting admin…",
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
        "tool_status.search_group_history":     "🔎 Searching channel history…",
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
        "start": (
            "🤖 **AI Agent Discord**\n\n"
            "Gõ `!help` hoặc `/help` để xem toàn bộ lệnh.\n"
            "*(Mẹo: lệnh tiền tố `!cmd` hỗ trợ Reply trực tiếp tin nhắn để xóa/ghim/ban/mute/purge!)*"
        ),

        # !help
        "help.title":          "📖 **Lệnh có sẵn** (`!cmd` hoặc `/cmd`)",
        "help.mod":            "🛡️ Quản lý server & kênh",
        "help.del":            "`!del [id]` — Xóa tin nhắn (reply hoặc ID)",
        "help.pin":            "`!pin [id]` — Ghim tin nhắn đang reply (hoặc ID)",
        "help.ban":            "`!ban [@u] [lý do]` — Ban user",
        "help.unban":          "`!unban @u|id` — Unban user",
        "help.kick":           "`!kick [@u] [lý do]` — Kick user",
        "help.mute":           "`!mute [@u] <tg>` — Timeout (5m 2h 1d 1w, tối đa 28d)",
        "help.unmute":         "`!unmute @u` — Gỡ timeout",
        "help.addadmin":       "`!addadmin [@u] [flags]` — Cấp role admin/mod",
        "help.addadmin.flags": "   Flags: `del pin inv restrict topics promote info video title:TênRole full` (**full**=Administrator)",
        "help.rmadmin":        "`!rmadmin @u` — Gỡ role admin/mod",
        "help.warn":           "`!warn [@u] [lý do]` — Cảnh cáo (auto-ban lúc max)",
        "help.warns":          "`!warns [@u]` — Xem số lần cảnh cáo",
        "help.resetwarns":     "`!resetwarns @u` — Reset cảnh cáo",
        "help.feed":           "`!feed [channel_id] [n]` — n tin gần nhất; truyền channel_id khi nhắn từ DM",
        "help.ai":             "💬 Hội thoại AI",
        "help.reset":          "`!reset` — Xóa lịch sử chat",
        "help.sysreset":       "`!sysreset` — Xóa tất cả lịch sử",
        "help.model":          "`!model` — Chọn model AI",
        "help.plugins":        "`!plugins [on|off]` — Bật/tắt plugins",
        "help.topic":          "`!topic [on|off]` — Tách ngữ cảnh theo Thread",
        "help.status":         "`!status` — Trạng thái bot",
        "help.lang":           "`!lang [en|vi]` — Đổi ngôn ngữ",
        "help.models.title":   "📋 Models",

        # !reset
        "reset.done":    "🗑️ Đã xóa lịch sử hội thoại.",
        "sysreset.done": "🗑️ Đã xóa **toàn bộ** lịch sử.",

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

        # !topic
        "topic.group_only": "❌ Chế độ tách Thread chỉ áp dụng trong kênh server.",
        "topic.status":     "🏷️ Thread Isolation Mode: {state}\nDùng `!topic on` hoặc `!topic off`.",
        "topic.on":         "🏷️ Thread Isolation Mode: ✅ Đã bật",
        "topic.off":        "🏷️ Thread Isolation Mode: ❌ Đã tắt",
        "topic.usage":      "Dùng `!topic on` hoặc `!topic off`.",

        # !lang
        "lang.current": "🌐 Ngôn ngữ: {name}\n\nHỗ trợ:\n{list}\n\nDùng `!lang en` hoặc `!lang vi`.",
        "lang.set":     "✅ Đã đổi sang **{name}**.",
        "lang.invalid": "❌ Ngôn ngữ không hợp lệ. Hỗ trợ: {list}",

        # !status
        "status.title":          "📊 **Trạng thái**",
        "status.conv":           "🆔 Conv",
        "status.history":        "📝 Lịch sử",
        "status.msgs":           "{n} tin",
        "status.model":          "🤖 Model",
        "status.model_fallback": "🤖 Model     : **{actual}** *(đã chọn: {configured} — đang tự fallback)*",
        "status.plugins":        "🔌 Plugins",
        "status.followup":       "💬 Followup",
        "status.topic":          "🏷️ Thread Mode",
        "status.feed":           "📋 Feed buffer",
        "status.msgs_unit":      "tin",
        "status.db.ok":          "\n\n🗄️ **PostgreSQL**\n   {rows:,} / {max_rows:,}  ({pct}%)\n   `[{bar}]`",
        "status.db.err":         "\n\n🗄️ PostgreSQL: ❌ `{err}`",
        "status.db.off":         "\n\n🗄️ PostgreSQL: ⚠️ In-memory only",

        # Moderation
        "need.guild":     "❌ Lệnh này chỉ hoạt động trong kênh server.",
        "need.target":    "❌ Reply vào tin nhắn của họ, tag `@user`, cung cấp user ID (số), hoặc username.",
        "need.reply":     "❌ Reply vào tin nhắn cần xóa hoặc cung cấp message ID.",
        "need.reply.pin": "❌ Reply vào tin nhắn cần ghim hoặc cung cấp message ID.",
        "del.fail":       "❌ Xóa thất bại: `{err}`",
        "pin.fail":       "❌ Ghim thất bại: `{err}`",

        "ban.done":    "🚫 Đã ban user <@{uid}> (`{uid}`)",
        "ban.reason":  "\n📋 Lý do: {reason}",
        "ban.fail":    "❌ Ban thất bại: `{err}`",
        "unban.done":  "✅ Đã unban user `{uid}`.",
        "unban.fail":  "❌ Unban thất bại: `{err}`",
        "kick.done":   "👢 Đã kick user <@{uid}> (`{uid}`)",
        "kick.reason": "\n📋 Lý do: {reason}",
        "kick.fail":   "❌ Kick thất bại: `{err}`",

        "mute.usage": (
            "❌ Cú pháp: `!mute @user <thời gian>`\n"
            "Đơn vị: `s`=giây  `m`=phút  `h`=giờ  `d`=ngày  `w`=tuần\n"
            "Ví dụ: `30s`  `5m`  `2h`  `1d`  `1w` *(Discord timeout tối đa 28 ngày)*"
        ),
        "mute.done":   "🔇 Đã timeout <@{uid}> (`{uid}`) — {dur}",
        "mute.max28d": "28 ngày (tối đa của Discord)",
        "mute.fail":   "❌ Mute/timeout thất bại: `{err}`",
        "unmute.done": "🔊 Đã gỡ timeout cho <@{uid}> (`{uid}`).",
        "unmute.fail": "❌ Unmute thất bại: `{err}`",

        # !cancel
        "cancel.done": "✅ Đã hủy feed reply đang chờ.",
        "cancel.none": "ℹ️ Không có feed reply nào đang chờ.",

        # Feed → Reply
        "feed.reply.sent":        "✅ Đã gửi reply vào tin `#{msg_id}`.",
        "feed.reply.fail":        "❌ Gửi thất bại: {err}",
        "feed.reply.empty":       "❌ Tin nhắn trống — hủy reply.",
        "feed.reply.modal_title": "Trả lời tin nhắn #{msg_id}",
        "feed.reply.modal_label": "Nội dung trả lời",
        "feed.reply.prompt_text": (
            "✏️ Reply tin nhắn này với nội dung bạn muốn gửi vào tin "
            "`#{msg_id}` (kênh `{chat_id}`):\n\n"
            "*Để hủy: `!cancel`*"
        ),
        "feed.reply.placeholder": "Nhập nội dung reply…",

        # Feed / Monitor button feedback
        "toast.deleted":        "🗑️ Đã xóa.",
        "toast.pinned":         "📌 Đã ghim.",
        "toast.invalid_data":   "❌ Dữ liệu không hợp lệ.",
        "toast.invalid_id":     "❌ ID không hợp lệ.",
        "toast.unknown_action": "❌ Action không xác định.",
        "toast.owner_only":     "❌ Chỉ chủ nhân mới được dùng nút này.",

        # Feed warn/mute/ban confirmations
        "feed.warn.msg":      "⚠️ User <@{uid}> (`{uid}`): {count}/{max} cảnh cáo.",
        "feed.warn.banned":   "\n🚫 Đạt max → đã BAN.",
        "feed.warn.ban_fail": "\n❌ Auto-ban thất bại: {err}",
        "feed.mute.msg":      "🔇 Đã timeout <@{uid}> (`{uid}`) 1h.",
        "feed.ban.msg":       "🚫 Đã ban <@{uid}> (`{uid}`).",

        "addadmin.usage": (
            "❌ Cú pháp: `!addadmin @user [flags]`\n"
            "Flags: `del pin inv restrict topics promote info video title:TênRole`\n"
            "**full** → Quyền Administrator\n"
            "Không truyền flag → role mod mặc định (`del`, `pin`, `inv`, `video`, `topics`)"
        ),
        "addadmin.done":  "👑 Đã cấp quyền admin/mod cho <@{uid}> (`{uid}`) — role **{role}**",
        "addadmin.title": " (role: **{title}**)",
        "addadmin.perms": "\n📋 Quyền: {perms}",
        "addadmin.fail":  "❌ Promote thất bại: `{err}`",
        "rmadmin.done":   "🔽 Đã gỡ quyền admin/mod của <@{uid}> (`{uid}`) — đã gỡ: {roles}.",
        "rmadmin.none":   "ℹ️ User <@{uid}> không có role admin/mod nào có thể gỡ.",
        "rmadmin.fail":   "❌ Demote thất bại: `{err}`",

        "warn.added":      "⚠️ Đã cảnh cáo <@{uid}> (`{uid}`) (**{count}/{max}**)",
        "warn.reason":     "\n📋 Lý do: {reason}",
        "warn.banned":     "\n\n🚫 Đạt {max} cảnh cáo → Đã BAN tự động.",
        "warn.ban_fail":   "\n\n❌ Auto-ban thất bại: `{err}`",
        "warns.single":    "⚠️ User <@{uid}> (`{uid}`): **{count}/{max}** cảnh cáo.",
        "warns.none":      "✅ Không có ai bị cảnh cáo trong server này.",
        "warns.title":     "⚠️ **Danh sách cảnh cáo** (max {max}):",
        "resetwarns.done": "✅ Đã reset cảnh cáo của <@{uid}> (`{uid}`).",

        "feed.empty":        (
            "📋 Buffer trống — bot cần đọc tin nhắn trong kênh trước.\n"
            "Đảm bảo `GROUP_CONTEXT_ENABLED=true` trong config."
        ),
        "feed.header":       "📋 **{n} tin gần nhất** (buffer: {buf}):",
        "feed.header.group": "📋 **{n} tin gần nhất** từ <#{chat_id}> (`{chat_id}`, buffer: {buf}):",
        "feed.empty.group":  "📋 Buffer của `{chat_id}` trống.\nĐảm bảo `GROUP_CONTEXT_ENABLED=true` trong config.",
        "feed.no_data":      "📋 Chưa có dữ liệu feed.\nĐảm bảo `GROUP_CONTEXT_ENABLED=true`, sau đó dùng `!feed <channel_id> [n]`.",
        "feed.multi_group":  "📋 Có nhiều kênh trong buffer. Chỉ định cụ thể:\n`!feed <channel_id> [n]`\n\nCó sẵn:\n{ids}",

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
        "tools.sent_message":              "✅ Đã gửi tin nhắn (ID {mid}) tới {target}.",
        "tools.send_failed":               "❌ Gửi thất bại: {err}",
        "tools.reacted":                   "✅ Đã react {emoji} vào tin nhắn {mid}.",
        "tools.react_failed":              "❌ React thất bại: {err}",
        "tools.deleted_message":           "✅ Đã xóa tin nhắn {mid}.",
        "tools.delete_failed":             "❌ Xóa thất bại: {err}",
        "tools.pinned_message":            "✅ Đã ghim tin nhắn {mid}.",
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
        "tools.forwarded_message":         "✅ Đã forward tin nhắn {mid} → {dest}.",
        "tools.forward_failed":            "❌ Forward thất bại: {err}",
        "tools.copied_message":            "✅ Đã copy tin nhắn {mid} → {dest}.",
        "tools.copy_failed":               "❌ Copy thất bại: {err}",
        "tools.poll_needs_options":        "❌ Poll cần ít nhất 2 lựa chọn.",
        "tools.poll_created":              "✅ Đã tạo poll (ID {mid}) với {n} lựa chọn.",
        "tools.poll_failed":               "❌ Tạo poll thất bại: {err}",
        "tools.chat_info_name":            "📛 Tên: {name}",
        "tools.chat_info_id":              "🆔 ID: {id}",
        "tools.chat_info_type":            "📂 Loại: {type}",
        "tools.chat_info_server":          "🏠 Server: {server} (ID: {gid})",
        "tools.chat_info_description":     "📄 Chủ đề/Mô tả: {desc}",
        "tools.get_chat_info_failed":      "❌ Lấy thông tin thất bại: {err}",
        "tools.members_count":             "👥 Server {target} có {count:,} thành viên.",
        "tools.members_count_failed":      "❌ Lấy số thành viên thất bại: {err}",
        "tools.dice_sent":                 "✅ Đã gửi {emoji} (kết quả: {value}).",
        "tools.dice_failed":               "❌ Gửi dice thất bại: {err}",
        "tools.promoted_admin":            "✅ Đã cấp quyền admin/mod cho user {uid} (role '{role}').",
        "tools.promote_failed":            "❌ Promote thất bại: {err}",
        "tools.demoted_admin":             "✅ Đã gỡ quyền admin/mod của user {uid} ({roles}).",
        "tools.demote_failed":             "❌ Demote thất bại: {err}",
        "tools.title_changed":             "✅ Đã đổi tên kênh thành '{title}'.",
        "tools.title_failed":              "❌ Đổi tên thất bại: {err}",
        "tools.description_updated":       "✅ Đã cập nhật mô tả kênh.",
        "tools.description_failed":        "❌ Cập nhật mô tả thất bại: {err}",
        "tools.photo_sent":                "✅ Đã gửi ảnh (ID {mid}) tới {target}.",
        "tools.photo_failed":              "❌ Gửi ảnh thất bại: {err}",
        "tools.message_edited":            "✅ Đã sửa tin nhắn {mid}.",
        "tools.edit_failed":               "❌ Sửa thất bại: {err}",
        "tools.sticker_sent":              "✅ Đã gửi sticker (ID {mid}) tới {target}.",
        "tools.sticker_failed":            "❌ Gửi sticker thất bại: {err}",
        "tools.animation_sent":            "✅ Đã gửi animation/GIF (ID {mid}) tới {target}.",
        "tools.animation_failed":          "❌ Gửi animation thất bại: {err}",
        "tools.file_url_fetch_failed":     "❌ Không thể tải file từ URL: {ref}",
        "tools.file_sent":                 "✅ Đã gửi file '{fname}' ({size}) tới {target} (msg_id={mid}).",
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
        "tools.media_group_sent":          "✅ Đã gửi album {n} file tới {target} (msg_id={mid}).",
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
        "tool_status.dc_send_message":          "📤 Đang gửi tin nhắn…",
        "tool_status.dc_react":                 "😊 Đang thả reaction…",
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
        "tool_status.dc_send_dice":             "🎲 Đang tung xúc xắc…",
        "tool_status.dc_promote_admin":         "👑 Đang cấp quyền admin…",
        "tool_status.dc_demote_admin":          "🔽 Đang gỡ quyền admin…",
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
        "tool_status.search_group_history":     "🔎 Đang tra cứu lịch sử kênh…",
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
    """Human-readable name for a language code."""
    return SUPPORTED.get(lang, lang)


def lang_list_str() -> str:
    """Formatted list of supported languages for display."""
    return "\n".join(f"• `{code}` — {name}" for code, name in SUPPORTED.items())
