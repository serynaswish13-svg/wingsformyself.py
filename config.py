import discord

class Colors:
    PRIMARY = 0x7289DA       # Discord blurple
    SUCCESS = 0x57F287       # Green
    ERROR = 0xED4245         # Red
    WARNING = 0xFEE75C       # Yellow
    INFO = 0x5865F2          # Blue
    MODERATION = 0xE74C3C    # Deep red
    JAIL = 0x95A5A6          # Gray
    FORMS = 0x9B59B6         # Purple
    STICKY = 0xE91E63        # Pink
    VC = 0x1ABC9C            # Teal
    WEBHOOK = 0x3498DB       # Light blue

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

class Defaults:
    PREFIX = "w!"
    MUTE_DURATION = "1h"
    JAIL_ROLE_NAME = "Jailed"
    JAIL_CHANNEL_NAME = "jail"
    WARN_THRESHOLDS = {3: "mute", 5: "kick", 7: "ban"}
    STICKY_INTERVAL = 0  # Every message
    AUTO_RESPONDER_COOLDOWN = 5
    AFK_NICK_PREFIX = "[AFK]"
    TEMP_VC_CATEGORY = "Voice Channels"
    TEMP_VC_NAME = "{user}'s VC"
    VC_INACTIVE_TIMEOUT = 300  # 5 minutes empty before deletion