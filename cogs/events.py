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
        """Bot joined a new guild"""
        db = Database()
        await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)", (guild.id,))
        await db.close()
        
        # Find a channel to send welcome message
        for ch in guild.text_channels:
            if ch.permissions_for(guild.me).send_messages:
                embed = discord.Embed(
                    title="🍃 WingsForMyself",
                    description="```\nThanks for inviting me!\nUse ,,help to get started.\n```",
                    color=0x2d8a4e
                )
                embed.add_field(
                    name="Quick Setup",
                    value="```\n,,modsetup\n,,vcsetup\n,,welcome channel #welcome\n```",
                    inline=False
                )
                embed.set_footer(text="Dashboard: wingsformyself-py.onrender.com")
                await ch.send(embed=embed)
                break

    @commands.Cog.listener()
    async def on_guild_remove(self, guild):
        """Bot was removed from a guild"""
        db = Database()
        await db.execute("DELETE FROM guild_config WHERE guild_id=?", (guild.id,))
        await db.execute("DELETE FROM guild_settings WHERE guild_id=?", (guild.id,))
        await db.execute("DELETE FROM level_config WHERE guild_id=?", (guild.id,))
        await db.execute("DELETE FROM vc_config WHERE guild_id=?", (guild.id,))
        await db.execute("DELETE FROM welcome_config WHERE guild_id=?", (guild.id,))
        await db.execute("DELETE FROM booster_config WHERE guild_id=?", (guild.id,))
        await db.close()
        print(f"🍃 Removed from guild: {guild.name} ({guild.id})")

    @commands.Cog.listener()
    async def on_member_join(self, member):
        """Member joined - check hardban"""
        if member.bot:
            return
        
        db = Database()
        hardban = await db.fetch(
            "SELECT reason FROM hardbans WHERE user_id=? AND guild_id=?",
            (member.id, member.guild.id)
        )
        if hardban:
            try:
                await member.ban(reason=f"Hardbanned: {hardban[0]}")
                print(f"🍃 Hardbanned {member.name} from {member.guild.name}")
            except:
                pass
        await db.close()

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        """Role and nickname change logging"""
        if before.roles != after.roles:
            added = [r for r in after.roles if r not in before.roles]
            removed = [r for r in before.roles if r not in after.roles]
            
            for r in added:
                if r.name != "@everyone":
                    await self.bot.logging.log_event(after.guild, "Role +", f"{r.mention} → {after.mention}")
            for r in removed:
                if r.name != "@everyone":
                    await self.bot.logging.log_event(after.guild, "Role -", f"{r.mention} ← {after.mention}")
        
        if before.nick != after.nick:
            old_name = before.nick or before.name
            new_name = after.nick or after.name
            await self.bot.logging.log_event(after.guild, "Nickname", f"{after.mention}: `{old_name}` → `{new_name}`")

    @commands.Cog.listener()
    async def on_member_ban(self, guild, user):
        """Member banned logging"""
        await self.bot.logging.log_event(guild, "Ban", f"{user} banned")

    @commands.Cog.listener()
    async def on_member_unban(self, guild, user):
        """Member unbanned logging"""
        await self.bot.logging.log_event(guild, "Unban", f"{user} unbanned")

    @commands.Cog.listener()
    async def on_message_edit(self, before, after):
        """Message edit logging"""
        if before.author.bot or not before.guild or before.content == after.content:
            return
        await self.bot.logging.log_message_event(before.guild, "edit", after, before)

    @commands.Cog.listener()
    async def on_message_delete(self, message):
        """Message delete logging"""
        if message.author.bot or not message.guild:
            return
        await self.bot.logging.log_message_event(message.guild, "delete", message)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        """Voice activity tracking for stats"""
        guild = member.guild
        db = Database()
        now = datetime.utcnow()
        
        # User left a voice channel
        if before.channel and not after.channel:
            row = await db.fetch(
                "SELECT id, join_time FROM vc_activity WHERE guild_id=? AND user_id=? AND channel_id=? AND leave_time IS NULL ORDER BY id DESC LIMIT 1",
                (guild.id, member.id, before.channel.id)
            )
            if row:
                join_time = datetime.fromisoformat(row[1]) if isinstance(row[1], str) else row[1]
                duration = int((now - join_time).total_seconds())
                await db.execute(
                    "UPDATE vc_activity SET leave_time=?, duration=? WHERE id=?",
                    (now.isoformat(), duration, row[0])
                )
        
        # User joined a voice channel
        elif not before.channel and after.channel:
            await db.execute(
                "INSERT INTO vc_activity (guild_id, user_id, channel_id, join_time) VALUES (?,?,?,?)",
                (guild.id, member.id, after.channel.id, now.isoformat())
            )
        
        # User switched voice channels
        elif before.channel and after.channel and before.channel.id != after.channel.id:
            # End previous session
            row = await db.fetch(
                "SELECT id, join_time FROM vc_activity WHERE guild_id=? AND user_id=? AND channel_id=? AND leave_time IS NULL ORDER BY id DESC LIMIT 1",
                (guild.id, member.id, before.channel.id)
            )
            if row:
                join_time = datetime.fromisoformat(row[1]) if isinstance(row[1], str) else row[1]
                duration = int((now - join_time).total_seconds())
                await db.execute(
                    "UPDATE vc_activity SET leave_time=?, duration=? WHERE id=?",
                    (now.isoformat(), duration, row[0])
                )
            
            # Start new session
            await db.execute(
                "INSERT INTO vc_activity (guild_id, user_id, channel_id, join_time) VALUES (?,?,?,?)",
                (guild.id, member.id, after.channel.id, now.isoformat())
            )
        
        await db.close()

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        """Channel create logging"""
        if channel.guild:
            await self.bot.logging.log_event(channel.guild, "Channel +", f"#{channel.name} created")

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        """Channel delete logging"""
        if channel.guild:
            await self.bot.logging.log_event(channel.guild, "Channel -", f"#{channel.name} deleted")

    @commands.Cog.listener()
    async def on_guild_role_create(self, role):
        """Role create logging"""
        await self.bot.logging.log_event(role.guild, "Role +", f"{role.name} created")

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role):
        """Role delete logging"""
        await self.bot.logging.log_event(role.guild, "Role -", f"{role.name} deleted")

    @commands.hybrid_command(name="events")
    @commands.has_permissions(administrator=True)
    async def events(self, ctx, action: str, channel: discord.TextChannel = None, *, message: str = None):
        """Configure welcome/goodbye/boost events"""
        db = Database()
        a = action.lower()
        
        if a == "welcome" and channel:
            msg = message or "Welcome {user.mention} to {server}!"
            await db.execute(
                "INSERT OR REPLACE INTO guild_config (guild_id, welcome_channel, welcome_message) VALUES (?,?,?)",
                (ctx.guild.id, channel.id, msg)
            )
            await ctx.send(f"Welcome channel → {channel.mention}", ephemeral=True)
        
        elif a == "goodbye" and channel:
            msg = message or "{user.name} left {server}."
            await db.execute(
                "INSERT OR REPLACE INTO guild_config (guild_id, goodbye_channel, goodbye_message) VALUES (?,?,?)",
                (ctx.guild.id, channel.id, msg)
            )
            await ctx.send(f"Goodbye channel → {channel.mention}", ephemeral=True)
        
        elif a == "boost" and channel:
            msg = message or "{user.mention} boosted {server}!"
            await db.execute(
                "INSERT OR REPLACE INTO guild_config (guild_id, boost_channel, boost_message) VALUES (?,?,?)",
                (ctx.guild.id, channel.id, msg)
            )
            await ctx.send(f"Boost channel → {channel.mention}", ephemeral=True)
        
        elif a == "test_welcome":
            cfg = await db.fetch("SELECT welcome_message FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
            msg = (cfg[0] if cfg else "Welcome {user.mention} to {server}!")
            msg = msg.replace("{user.mention}", ctx.author.mention)
            msg = msg.replace("{user.name}", ctx.author.name)
            msg = msg.replace("{server}", ctx.guild.name)
            msg = msg.replace("{membercount}", str(ctx.guild.member_count))
            await ctx.send(msg, ephemeral=True)
        
        elif a == "test_goodbye":
            cfg = await db.fetch("SELECT goodbye_message FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
            msg = (cfg[0] if cfg else "{user.name} left {server}.")
            msg = msg.replace("{user.mention}", ctx.author.mention)
            msg = msg.replace("{user.name}", ctx.author.name)
            msg = msg.replace("{server}", ctx.guild.name)
            await ctx.send(msg, ephemeral=True)
        
        elif a == "test_boost":
            cfg = await db.fetch("SELECT boost_message FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
            msg = (cfg[0] if cfg else "{user.mention} boosted {server}!")
            msg = msg.replace("{user.mention}", ctx.author.mention)
            msg = msg.replace("{user.name}", ctx.author.name)
            msg = msg.replace("{server}", ctx.guild.name)
            msg = msg.replace("{boostcount}", str(ctx.guild.premium_subscription_count or 0))
            await ctx.send(msg, ephemeral=True)
        
        elif a in ("disable_welcome", "disable_goodbye", "disable_boost"):
            col = a.replace("disable_", "")
            await db.execute(
                f"UPDATE guild_config SET {col}_channel=NULL, {col}_message=NULL WHERE guild_id=?",
                (ctx.guild.id,)
            )
            await ctx.send(f"{col.title()} disabled.", ephemeral=True)
        
        elif a == "show":
            config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
            if not config:
                await ctx.send("No events configured.", ephemeral=True)
            else:
                embed = discord.Embed(
                    title="🍃 Event Configuration",
                    description=f"```\nServer: {ctx.guild.name}\n```",
                    color=0x2d8a4e
                )
                
                welcome_ch = ctx.guild.get_channel(config['welcome_channel']) if config.get('welcome_channel') else None
                goodbye_ch = ctx.guild.get_channel(config['goodbye_channel']) if config.get('goodbye_channel') else None
                boost_ch = ctx.guild.get_channel(config['boost_channel']) if config.get('boost_channel') else None
                
                embed.add_field(
                    name="Welcome",
                    value=f"Channel: {welcome_ch.mention if welcome_ch else 'Not set'}\nMessage: {config.get('welcome_message', 'Default')[:50]}",
                    inline=False
                )
                embed.add_field(
                    name="Goodbye",
                    value=f"Channel: {goodbye_ch.mention if goodbye_ch else 'Not set'}\nMessage: {config.get('goodbye_message', 'Default')[:50]}",
                    inline=False
                )
                embed.add_field(
                    name="Boost",
                    value=f"Channel: {boost_ch.mention if boost_ch else 'Not set'}\nMessage: {config.get('boost_message', 'Default')[:50]}",
                    inline=False
                )
                await ctx.send(embed=embed, ephemeral=True)
        
        else:
            await ctx.send(
                "```\nActions: welcome, goodbye, boost, test_welcome, test_goodbye, test_boost, disable_welcome, disable_goodbye, disable_boost, show\n```",
                ephemeral=True
            )
        
        await db.close()


async def setup(bot):
    await bot.add_cog(Events(bot))