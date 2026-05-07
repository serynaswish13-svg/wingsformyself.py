import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
from datetime import datetime

class Events(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_guild_join(self, guild):
        db = Database()
        await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)", (guild.id,))
        await db.close()
        for channel in guild.text_channels:
            if channel.permissions_for(guild.me).send_messages:
                embed = discord.Embed(
                    title="WingsForMyself",
                    description="Thanks for inviting me. Use `,,help` to see all commands.",
                    color=Colors.PRIMARY
                )
                embed.add_field(name="Quick Setup", value="`,,modsetup` | `,,vcsetup` | `,,welcome channel`")
                await channel.send(embed=embed)
                break

    @commands.Cog.listener()
    async def on_member_join(self, member):
        if member.bot:
            return
        db = Database()
        hardban = await db.fetch("SELECT reason FROM hardbans WHERE user_id=? AND guild_id=?", (member.id, member.guild.id))
        if hardban:
            try:
                await member.ban(reason=f"Hardbanned: {hardban[0]}")
            except discord.Forbidden:
                pass
        await db.close()

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        pass

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        if before.roles != after.roles:
            added = [r for r in after.roles if r not in before.roles]
            removed = [r for r in before.roles if r not in after.roles]
            for role in added:
                if role.name != "@everyone":
                    await self.bot.logging.log_event(after.guild, "Role Added", f"+ {role.mention} -> {after.mention}")
            for role in removed:
                if role.name != "@everyone":
                    await self.bot.logging.log_event(after.guild, "Role Removed", f"- {role.mention} <- {after.mention}")
        if before.nick != after.nick:
            old = before.nick or before.name
            new = after.nick or after.name
            await self.bot.logging.log_event(after.guild, "Nickname", f"{after.mention}: {old} -> {new}")

    @commands.Cog.listener()
    async def on_member_ban(self, guild, user):
        await self.bot.logging.log_event(guild, "Ban", f"{user} ({user.id}) banned.")

    @commands.Cog.listener()
    async def on_member_unban(self, guild, user):
        await self.bot.logging.log_event(guild, "Unban", f"{user} ({user.id}) unbanned.")

    @commands.Cog.listener()
    async def on_message_edit(self, before, after):
        if before.author.bot or not before.guild or before.content == after.content:
            return
        await self.bot.logging.log_message_event(before.guild, "edit", after, before)

    @commands.Cog.listener()
    async def on_message_delete(self, message):
        if message.author.bot or not message.guild:
            return
        await self.bot.logging.log_message_event(message.guild, "delete", message)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        guild = member.guild
        db = Database()
        now = datetime.utcnow()
        if before.channel and not after.channel:
            row = await db.fetch(
                "SELECT id, join_time FROM vc_activity WHERE guild_id=? AND user_id=? AND channel_id=? AND leave_time IS NULL ORDER BY id DESC LIMIT 1",
                (guild.id, member.id, before.channel.id)
            )
            if row:
                dur = int((now - datetime.fromisoformat(row[1])).total_seconds())
                await db.execute("UPDATE vc_activity SET leave_time=?, duration=? WHERE id=?", (now.isoformat(), dur, row[0]))
        elif not before.channel and after.channel:
            await db.execute("INSERT INTO vc_activity (guild_id,user_id,channel_id,join_time) VALUES (?,?,?,?)", (guild.id, member.id, after.channel.id, now.isoformat()))
        elif before.channel and after.channel and before.channel.id != after.channel.id:
            row = await db.fetch(
                "SELECT id, join_time FROM vc_activity WHERE guild_id=? AND user_id=? AND channel_id=? AND leave_time IS NULL ORDER BY id DESC LIMIT 1",
                (guild.id, member.id, before.channel.id)
            )
            if row:
                dur = int((now - datetime.fromisoformat(row[1])).total_seconds())
                await db.execute("UPDATE vc_activity SET leave_time=?, duration=? WHERE id=?", (now.isoformat(), dur, row[0]))
            await db.execute("INSERT INTO vc_activity (guild_id,user_id,channel_id,join_time) VALUES (?,?,?,?)", (guild.id, member.id, after.channel.id, now.isoformat()))
        await db.close()

    @commands.hybrid_command(name="events")
    @commands.has_permissions(administrator=True)
    async def events(self, ctx, action: str, channel: discord.TextChannel = None, *, message: str = None):
        """Configure server events. Actions: welcome, goodbye, boost, test_welcome, test_goodbye, disable_welcome, disable_goodbye."""
        db = Database()
        action = action.lower()
        if action == "welcome" and channel:
            await db.execute("INSERT OR REPLACE INTO guild_config (guild_id, welcome_channel, welcome_message) VALUES (?,?,?)", (ctx.guild.id, channel.id, message or "Welcome {user.mention} to {server}!"))
            await ctx.send(f"Welcome channel set to {channel.mention}.", ephemeral=True)
        elif action == "goodbye" and channel:
            await db.execute("INSERT OR REPLACE INTO guild_config (guild_id, goodbye_channel, goodbye_message) VALUES (?,?,?)", (ctx.guild.id, channel.id, message or "{user.name} has left {server}."))
            await ctx.send(f"Goodbye channel set to {channel.mention}.", ephemeral=True)
        elif action == "boost" and channel:
            await db.execute("INSERT OR REPLACE INTO guild_config (guild_id, boost_channel, boost_message) VALUES (?,?,?)", (ctx.guild.id, channel.id, message or "{user.mention} just boosted {server}!"))
            await ctx.send(f"Boost channel set to {channel.mention}.", ephemeral=True)
        elif action == "test_welcome":
            config = await db.fetch("SELECT welcome_message FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
            msg = (config[0] if config else "Welcome {user.mention} to {server}!").replace("{user.mention}", ctx.author.mention).replace("{user.name}", ctx.author.name).replace("{server}", ctx.guild.name).replace("{membercount}", str(ctx.guild.member_count))
            await ctx.send(msg)
        elif action == "test_goodbye":
            config = await db.fetch("SELECT goodbye_message FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
            msg = (config[0] if config else "{user.name} has left {server}.").replace("{user.mention}", ctx.author.mention).replace("{user.name}", ctx.author.name).replace("{server}", ctx.guild.name).replace("{membercount}", str(ctx.guild.member_count))
            await ctx.send(msg)
        elif action == "disable_welcome":
            await db.execute("UPDATE guild_config SET welcome_channel=NULL, welcome_message=NULL WHERE guild_id=?", (ctx.guild.id,))
            await ctx.send("Welcome messages disabled.", ephemeral=True)
        elif action == "disable_goodbye":
            await db.execute("UPDATE guild_config SET goodbye_channel=NULL, goodbye_message=NULL WHERE guild_id=?", (ctx.guild.id,))
            await ctx.send("Goodbye messages disabled.", ephemeral=True)
        else:
            await ctx.send("Valid actions: welcome, goodbye, boost, test_welcome, test_goodbye, disable_welcome, disable_goodbye", ephemeral=True)
        await db.close()

async def setup(bot):
    await bot.add_cog(Events(bot))