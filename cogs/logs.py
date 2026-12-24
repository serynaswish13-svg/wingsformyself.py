import discord
from discord.ext import commands

from systems.logging import Colors

LOG_TYPES = {
    "mod": "Moderation actions", "message": "Deletes, edits and purges", "voice": "Voice activity",
    "join": "Joins and leaves", "channel": "Channel changes", "role": "Role changes", "error": "Bot errors",
}


class Logs(commands.Cog):
    """Set up and control the modlog."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        if not ctx.author.guild_permissions.administrator:
            raise commands.MissingPermissions(["administrator"])
        return True

    async def _set_channel(self, guild_id: int, channel_id):
        await self.bot.db.execute(
            "INSERT INTO guild_config (guild_id, modlog_channel) VALUES (?, ?) "
            "ON CONFLICT(guild_id) DO UPDATE SET modlog_channel = excluded.modlog_channel",
            (guild_id, channel_id))

    @commands.group(name="log", invoke_without_command=True)
    async def log(self, ctx):
        """Show logging status."""
        row = await self.bot.db.fetchone(
            "SELECT modlog_channel FROM guild_config WHERE guild_id = ?", (ctx.guild.id,))
        channel = ctx.guild.get_channel(row["modlog_channel"] or 0) if row else None
        rows = await self.bot.db.fetchall(
            "SELECT setting FROM guild_settings WHERE guild_id = ? AND setting LIKE 'log!_%' ESCAPE '!' "
            "AND value = '0'", (ctx.guild.id,))
        off = {r["setting"].removeprefix("log_") for r in rows}
        p = ctx.clean_prefix
        lines = "\n".join(f"{'❌' if key in off else '✅'} `{key}` {text}" for key, text in LOG_TYPES.items())
        embed = discord.Embed(
            title="🍃 Logging", color=Colors.PRIMARY,
            description=f"**Channel:** {channel.mention if channel else 'Not set'}\n\n{lines}")
        embed.add_field(name="Commands", value=(
            f"`{p}log setup [#channel]`\n`{p}log toggle <type>`\n"
            f"`{p}log history @user`\n`{p}log off`"), inline=False)
        await ctx.send(embed=embed)

    @log.command(name="setup", aliases=["channel"])
    async def log_setup(self, ctx, channel: discord.TextChannel = None):
        """Choose the log channel, or create a private one."""
        if channel is None:
            try:
                channel = await ctx.guild.create_text_channel(
                    "mod-logs", topic="🍃 Moderation logs", reason=f"Log setup by {ctx.author}",
                    overwrites={
                        ctx.guild.default_role: discord.PermissionOverwrite(view_channel=False),
                        ctx.guild.me: discord.PermissionOverwrite(
                            view_channel=True, send_messages=True, embed_links=True, attach_files=True),
                    })
            except discord.HTTPException:
                return await ctx.send("❌ I couldn't create a channel. Give me Manage Channels, or name one.")

        allowed = channel.permissions_for(ctx.guild.me)
        if not (allowed.view_channel and allowed.send_messages and allowed.embed_links and allowed.attach_files):
            return await ctx.send(
                f"❌ In {channel.mention} I need View Channel, Send Messages, Embed Links and Attach Files.")

        await self._set_channel(ctx.guild.id, channel.id)
        await channel.send(embed=discord.Embed(description="✅ Logs will appear here.", color=Colors.SUCCESS))
        await ctx.send(f"✅ Logging to {channel.mention}")

    @log.command(name="off")
    async def log_off(self, ctx):
        """Stop sending logs. Mod history is still saved."""
        await self._set_channel(ctx.guild.id, None)
        await ctx.send("✅ Logging turned off. Moderation history is still saved.")

    @log.command(name="toggle")
    async def log_toggle(self, ctx, kind: str.lower = ""):
        """Turn one type of log on or off."""
        if kind not in LOG_TYPES:
            return await ctx.send(f"Choose one of: {', '.join(LOG_TYPES)}")
        setting = f"log_{kind}"
        removed = await self.bot.db.execute(
            "DELETE FROM guild_settings WHERE guild_id = ? AND setting = ? AND value = '0'",
            (ctx.guild.id, setting))
        if removed.rowcount:
            return await ctx.send(f"✅ {LOG_TYPES[kind]}: on")
        await self.bot.db.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, ?, '0')",
            (ctx.guild.id, setting))
        await ctx.send(f"✅ {LOG_TYPES[kind]}: off")

    @log.command(name="history")
    async def log_history(self, ctx, user: discord.User):
        """A member's last 10 moderation actions."""
        rows = await self.bot.db.fetchall(
            "SELECT action, moderator_id, reason, timestamp FROM modlogs "
            "WHERE guild_id = ? AND user_id = ? ORDER BY id DESC LIMIT 10", (ctx.guild.id, user.id))
        if not rows:
            return await ctx.send(f"{user} has a clean record.")
        lines = [f"**{r['action'].upper()}** · {r['timestamp'][:10]} · <@{r['moderator_id']}>\n"
                 f"{(r['reason'] or 'No reason')[:200]}" for r in rows]
        await ctx.send(embed=discord.Embed(
            title=f"History: {user}", description="\n\n".join(lines)[:4096], color=Colors.PRIMARY))


async def setup(bot):
    await bot.add_cog(Logs(bot))
