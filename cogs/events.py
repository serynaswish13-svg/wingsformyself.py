import time
from datetime import datetime, timezone

import discord
from discord.ext import commands, tasks

from config import Colors

KEEP_DATA_DAYS = 30  # how long a server's data survives after the bot is removed

DEFAULTS = {
    "welcome": "Welcome {user.mention} to {server}!",
    "goodbye": "{user.name} left {server}.",
    "boost": "{user.mention} boosted {server}!",
}

# Rows that belong to another row, so they have no guild_id of their own
CHILD_TABLES = (
    ("form_questions", "form_id", "forms", "id"),
    ("form_responses", "form_id", "forms", "id"),
    ("giveaway_entries", "giveaway_id", "giveaways", "id"),
    ("reaction_role_emojis", "message_id", "reaction_roles", "message_id"),
)


def fill(template: str, member: discord.Member) -> str:
    guild = member.guild
    values = {
        "{user.mention}": member.mention, "{user.name}": member.name,
        "{user.display_name}": member.display_name, "{user.id}": member.id,
        "{user.created_at}": member.created_at.strftime("%B %d, %Y"),
        "{server}": guild.name, "{guild}": guild.name, "{membercount}": guild.member_count,
        "{boostcount}": guild.premium_subscription_count or 0, "{boosttier}": guild.premium_tier,
    }
    for key, value in values.items():
        template = template.replace(key, str(value))
    return template[:2000]


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Events(commands.Cog):
    """Server events: logging, hardbans, boosts, voice time and data cleanup."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.purge_old_servers.start()

    async def cog_unload(self):
        self.purge_old_servers.cancel()

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        if not ctx.author.guild_permissions.administrator:
            raise commands.MissingPermissions(["administrator"])
        return True

    # ========== JOINING AND LEAVING SERVERS ==========
    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild):
        await self.bot.db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)", (guild.id,))
        await self.bot.db.execute(
            "DELETE FROM guild_settings WHERE guild_id = ? AND setting = 'left_at'", (guild.id,))

        for channel in guild.text_channels:
            allowed = channel.permissions_for(guild.me)
            if allowed.send_messages and allowed.embed_links:
                embed = discord.Embed(
                    title="🍃 WingsForMyself", color=Colors.PRIMARY,
                    description="Thanks for inviting me! Use `,,help` to get started.")
                embed.add_field(name="Quick setup", value=(
                    "`,,modsetup` moderation\n`,,vc setup` voice channels\n"
                    "`,,log setup` logging\n`,,event welcome #channel` welcome messages"))
                try:
                    await channel.send(embed=embed)
                except discord.HTTPException:
                    pass
                return

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild):
        """Don't delete yet: an accidental kick can be undone by inviting the bot again."""
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'left_at', ?)",
            (guild.id, str(int(time.time()))))

    @tasks.loop(hours=24)
    async def purge_old_servers(self):
        cutoff = time.time() - KEEP_DATA_DAYS * 86400
        rows = await self.bot.db.fetchall(
            "SELECT guild_id, value FROM guild_settings WHERE setting = 'left_at'")
        for row in rows:
            if float(row["value"]) < cutoff and self.bot.get_guild(row["guild_id"]) is None:
                await self.purge(row["guild_id"])

    @purge_old_servers.before_loop
    async def before_purge(self):
        await self.bot.wait_until_ready()

    async def purge(self, guild_id: int):
        db = self.bot.db
        async with db.transaction():
            for child, column, parent, key in CHILD_TABLES:
                await db.execute(
                    f"DELETE FROM {child} WHERE {column} IN (SELECT {key} FROM {parent} WHERE guild_id = ?)",
                    (guild_id,))
            tables = await db.fetchall(
                "SELECT m.name FROM sqlite_master m JOIN pragma_table_info(m.name) c "
                "WHERE m.type = 'table' AND c.name = 'guild_id'")
            for table in tables:
                await db.execute(f"DELETE FROM {table['name']} WHERE guild_id = ?", (guild_id,))
        print(f"🧹 Deleted data for server {guild_id}")

    # ========== MEMBERS ==========
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        # Auto roles are given by roles.py; the separate ,,wel system lives in welcome.py
        hardban = await self.bot.db.fetchone(
            "SELECT reason FROM hardbans WHERE user_id = ? AND guild_id = ?", (member.id, member.guild.id))
        if hardban:
            try:
                return await member.ban(reason=f"Hardbanned: {hardban['reason'] or 'No reason'}")
            except discord.HTTPException as e:
                print(f"Hardban failed for {member.id}: {e}")
        if not member.bot and self.bot.logging:
            await self.bot.logging.log_join_leave(member.guild, member, "join")
        await self.greet(member, "welcome")

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        if not member.bot and self.bot.logging:
            await self.bot.logging.log_join_leave(member.guild, member, "leave")
        await self.greet(member, "goodbye")

    async def greet(self, member: discord.Member, kind: str):
        """Send the welcome or goodbye message set with ,,event or the dashboard."""
        if member.bot:
            return
        row = await self.bot.db.fetchone(
            f"SELECT {kind}_channel AS channel, {kind}_message AS message FROM guild_config WHERE guild_id = ?",
            (member.guild.id,))
        channel = member.guild.get_channel((row and row["channel"]) or 0)
        if not channel:
            return
        timer = await self.bot.db.fetchone(
            "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = ?",
            (member.guild.id, f"{kind}_selfdestruct"))
        seconds = int(timer["value"]) if timer and str(timer["value"]).isdecimal() else 0
        try:
            await channel.send(fill(row["message"] or DEFAULTS[kind], member)[:2000], delete_after=seconds or None)
        except discord.HTTPException as e:
            print(f"{kind} message failed in {channel.id}: {e}")

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        if after.bot:
            return
        if before.premium_since is None and after.premium_since is not None:
            await self.announce_boost(after)
        if not self.bot.logging:
            return

        changes = []
        added = [r.mention for r in after.roles if r not in before.roles]
        removed = [r.mention for r in before.roles if r not in after.roles]
        if added:
            changes.append(f"➕ {' '.join(added)}")
        if removed:
            changes.append(f"➖ {' '.join(removed)}")
        if changes:
            await self.bot.logging.log_event(
                after.guild, "Roles changed", f"{after.mention}\n" + "\n".join(changes), kind="role")
        if before.nick != after.nick:
            old = discord.utils.escape_markdown(before.nick or before.name)
            new = discord.utils.escape_markdown(after.nick or after.name)
            await self.bot.logging.log_event(
                after.guild, "Nickname changed", f"{after.mention}: {old} → {new}")

    async def announce_boost(self, member: discord.Member):
        if self.bot.logging:
            await self.bot.logging.log_event(member.guild, "✨ Server boosted", member.mention)
        booster = await self.bot.db.fetchone(
            "SELECT enabled, announce_channel FROM booster_config WHERE guild_id = ?", (member.guild.id,))
        if booster and booster["enabled"] and booster["announce_channel"]:
            return  # booster.py announces it, so don't announce twice
        await self.send_configured(member, "boost")

    async def send_configured(self, member: discord.Member, kind: str) -> bool:
        row = await self.bot.db.fetchone(
            f"SELECT {kind}_channel AS channel, {kind}_message AS message FROM guild_config WHERE guild_id = ?",
            (member.guild.id,))
        channel = member.guild.get_channel(row["channel"] or 0) if row else None
        if channel is None:
            return False
        try:
            await channel.send(fill(row["message"] or DEFAULTS[kind], member))
        except discord.HTTPException as e:
            print(f"Could not send {kind} message: {e}")
            return False
        return True

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User):
        if self.bot.logging:
            await self.bot.logging.log_event(guild, "🔨 Member banned", f"{user} ({user.id})")

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User):
        if self.bot.logging:
            await self.bot.logging.log_event(guild, "🔓 Member unbanned", f"{user} ({user.id})")

    # ========== MESSAGES ==========
    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if before.guild and not before.author.bot and before.content != after.content and self.bot.logging:
            await self.bot.logging.log_message_event(before.guild, "edit", after, before)

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if message.guild and not message.author.bot and self.bot.logging:
            await self.bot.logging.log_message_event(message.guild, "delete", message)

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages: list):
        if messages and messages[0].guild and self.bot.logging:
            await self.bot.logging.log_bulk_delete(
                messages[0].guild, messages[0].channel, len(messages), list(messages))

    # ========== VOICE ==========
    async def open_session(self, member, channel):
        await self.bot.db.execute(
            "INSERT INTO vc_activity (guild_id, user_id, channel_id, join_time) VALUES (?, ?, ?, ?)",
            (member.guild.id, member.id, channel.id, utc_now().isoformat()))

    async def close_session(self, member):
        row = await self.bot.db.fetchone(
            "SELECT id, join_time FROM vc_activity WHERE guild_id = ? AND user_id = ? "
            "AND leave_time IS NULL ORDER BY id DESC LIMIT 1", (member.guild.id, member.id))
        if row:
            now = utc_now()
            seconds = int((now - datetime.fromisoformat(row["join_time"])).total_seconds())
            await self.bot.db.execute(
                "UPDATE vc_activity SET leave_time = ?, duration = ? WHERE id = ?",
                (now.isoformat(), seconds, row["id"]))

    @commands.Cog.listener()
    async def on_ready(self):
        """Fix voice sessions that were left open while the bot was offline."""
        await self.bot.db.execute(
            "UPDATE vc_activity SET leave_time = join_time, duration = 0 WHERE leave_time IS NULL")
        for guild in self.bot.guilds:
            for channel in guild.voice_channels:
                for member in channel.members:
                    if not member.bot:
                        await self.open_session(member, channel)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before: discord.VoiceState, after: discord.VoiceState):
        if member.bot or before.channel == after.channel:  # mute and deafen changes are ignored
            return
        if before.channel:
            await self.close_session(member)
        if after.channel:
            await self.open_session(member, after.channel)
        if not self.bot.logging:
            return
        if before.channel is None:
            channel, action = after.channel, "joined"
        elif after.channel is None:
            channel, action = before.channel, "left"
        else:
            channel, action = after.channel, f"moved from {before.channel.name} to"
        await self.bot.logging.log_voice(member.guild, member, channel, action)

    # ========== CHANNELS AND ROLES ==========
    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        if self.bot.logging:
            await self.bot.logging.log_channel_event(channel.guild, channel, "create")

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        if self.bot.logging:
            await self.bot.logging.log_channel_event(channel.guild, channel, "delete")

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role):
        if self.bot.logging:
            await self.bot.logging.log_role_event(role.guild, role, "create")

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        if self.bot.logging:
            await self.bot.logging.log_role_event(role.guild, role, "delete")

    # ========== COMMANDS ==========
    @commands.group(name="event", aliases=["events"], invoke_without_command=True)
    async def event_group(self, ctx):
        """Welcome, goodbye and boost messages."""
        p = ctx.clean_prefix
        await ctx.send(embed=discord.Embed(title="🍃 Event commands", color=Colors.PRIMARY, description=(
            f"`{p}event welcome|goodbye|boost #channel [message]`\n"
            f"`{p}event test_welcome|test_goodbye|test_boost`\n"
            f"`{p}event disable_welcome|disable_goodbye|disable_boost`\n`{p}event selfdestruct welcome|goodbye <seconds>`\n`{p}event show`")))

    async def configure(self, ctx, kind, channel, message):
        await self.bot.db.execute(
            f"INSERT INTO guild_config (guild_id, {kind}_channel, {kind}_message) VALUES (?, ?, ?) "
            f"ON CONFLICT(guild_id) DO UPDATE SET {kind}_channel = excluded.{kind}_channel, "
            f"{kind}_message = excluded.{kind}_message",
            (ctx.guild.id, channel.id, message or DEFAULTS[kind]))
        await ctx.send(f"✅ {kind.title()} messages will go to {channel.mention}")

    async def disable(self, ctx, kind):
        await self.bot.db.execute(
            f"UPDATE guild_config SET {kind}_channel = NULL, {kind}_message = NULL WHERE guild_id = ?",
            (ctx.guild.id,))
        await ctx.send(f"✅ {kind.title()} messages disabled.")

    async def test(self, ctx, kind):
        row = await self.bot.db.fetchone(
            f"SELECT {kind}_message AS message FROM guild_config WHERE guild_id = ?", (ctx.guild.id,))
        await ctx.send(fill((row and row["message"]) or DEFAULTS[kind], ctx.author))

    @event_group.command(name="welcome")
    async def ev_welcome(self, ctx, channel: discord.TextChannel, *, message: str = None):
        await self.configure(ctx, "welcome", channel, message)

    @event_group.command(name="goodbye")
    async def ev_goodbye(self, ctx, channel: discord.TextChannel, *, message: str = None):
        await self.configure(ctx, "goodbye", channel, message)

    @event_group.command(name="boost")
    async def ev_boost(self, ctx, channel: discord.TextChannel, *, message: str = None):
        await self.configure(ctx, "boost", channel, message)

    @event_group.command(name="test_welcome")
    async def ev_test_welcome(self, ctx):
        await self.test(ctx, "welcome")

    @event_group.command(name="test_goodbye")
    async def ev_test_goodbye(self, ctx):
        await self.test(ctx, "goodbye")

    @event_group.command(name="test_boost")
    async def ev_test_boost(self, ctx):
        await self.test(ctx, "boost")

    @event_group.command(name="disable_welcome")
    async def ev_disable_welcome(self, ctx):
        await self.disable(ctx, "welcome")

    @event_group.command(name="disable_goodbye")
    async def ev_disable_goodbye(self, ctx):
        await self.disable(ctx, "goodbye")

    @event_group.command(name="disable_boost")
    async def ev_disable_boost(self, ctx):
        await self.disable(ctx, "boost")

    @event_group.command(name="selfdestruct")
    async def ev_selfdestruct(self, ctx, kind: str, seconds: int):
        """Delete welcome or goodbye messages after a while (0 = keep)."""
        if kind.lower() not in ("welcome", "goodbye") or not 0 <= seconds <= 300:
            return await ctx.send("❌ Use `event selfdestruct welcome|goodbye <0-300>`.")
        await self.bot.db.execute(
            "INSERT INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, setting) DO UPDATE SET value = excluded.value",
            (ctx.guild.id, f"{kind.lower()}_selfdestruct", str(seconds)))
        await ctx.send("✅ Saved.")

    @event_group.command(name="show")
    async def ev_show(self, ctx):
        row = await self.bot.db.fetchone("SELECT * FROM guild_config WHERE guild_id = ?", (ctx.guild.id,)) or {}
        embed = discord.Embed(title="🍃 Event configuration", color=Colors.PRIMARY)
        for kind in DEFAULTS:
            channel = ctx.guild.get_channel(row.get(f"{kind}_channel") or 0)
            message = row.get(f"{kind}_message") or DEFAULTS[kind]
            embed.add_field(name=kind.title(), inline=False, value=(
                f"Channel: {channel.mention if channel else 'Not set'}\nMessage: {message[:200]}"))
        await ctx.send(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(Events(bot))
