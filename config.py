import discord

class Colors:
    PRIMARY = 0x7289DA
    SUCCESS = 0x57F287
    ERROR = 0xED4245
    WARNING = 0xFEE75C
    INFO = 0x5865F2
    MODERATION = 0xE74C3C
    JAIL = 0x95A5A6
    FORMS = 0x9B59B6
    STICKY = 0xE91E63
    VC = 0x1ABC9C
    WEBHOOK = 0x3498DB

class Emojis:
    CHECK = "✅"
    CROSS = "❌"
    WARN = "⚠️"
    BAN = "🔨"
    KICK = "👢"
    MUTE = "🔇"
    JAIL = "🔒"
    UNJAIL = "🔓"
    STICKY = "📌"
    FORM = "📝"
    VC = "🎤"
    WEBHOOK = "🔗"
    AFK = "💤"
    REMINDER = "⏰"
    LOADING = "⏳"
    SUCCESS = "✅"
    ARROW = "➡️"
    BULLET = "•"
    CHANNEL = "#️⃣"
    ROLE = "🎭"
    USER = "👤"
    PING = "🏓"
    UPTIME = "⏱️"
    INFO = "ℹ️"

class Defaults:
    PREFIX = ",,"
    MUTE_DURATION = "1h"
    JAIL_ROLE_NAME = "Jailed"
    JAIL_CHANNEL_NAME = "jail"
    STICKY_INTERVAL = 0
    AUTO_RESPONDER_COOLDOWN = 5
    AFK_NICK_PREFIX = "[AFK]"
    TEMP_VC_CATEGORY = "Voice Channels"
    TEMP_VC_NAME = "{user}'s VC"
    VC_INACTIVE_TIMEOUT = 300