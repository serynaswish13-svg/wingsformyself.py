import discord
from discord.ext import commands
from discord.ui import View, Button, Modal, TextInput
from systems.database import Database
from config import Colors
from datetime import datetime
import asyncio
import aiohttp

class WelcomeConfig:
    def __init__(self, bot):
        self.bot = bot

class WelcomeView(View):
    def __init__(self, bot, config_data):
        super().__init__(timeout=None)
        self.bot = bot
        self.config = config_data

class Welcome(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.welcome_messages = {}
        self.leave_messages = {}

    # ========== HELPER FUNCTIONS ==========
    def parse_message(self, text, member, guild):
        replacements = {
            '{user}': member.name,
            '{user.mention}': member.mention,
            '{user.id}': str(member.id),
            '{user.tag}': str(member),
            '{server}': guild.name,
            '{server.id}': str(guild.id),
            '{membercount}': str(guild.member_count),
            '{membercount.ordinal}': self._ordinal(guild.member_count)
        }
        for key, value in replacements.items():
            text = text.replace(key, value)
        return text

    def _ordinal(self, n):
        if 11 <= (n % 100) <= 13:
            suffix = "th"
        else:
            suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
        return f"{n}{suffix}"

    async def send_webhook(self, channel, content, avatar_url=None, username=None):
        webhooks = await channel.webhooks()
        webhook = discord.utils.get(webhooks, name="wings-welcome")
        if not webhook:
            webhook = await channel.create_webhook(name="wings-welcome")
        await webhook.send(
            content=content,
            username=username or "WingsForMyself",
            avatar_url=avatar_url or self.bot.user.display_avatar.url
        )

    # ========== LISTENERS ==========
    @commands.Cog.listener()
    async def on_member_join(self, member):
        if member.bot:
            return
        
        db = Database()
        config = await db.fetch("SELECT * FROM welcome_config WHERE guild_id=?", (member.guild.id,))
        
        if not config or not config.get('enabled'):
            await db.close()
            return
        
        # Get welcome channel
        welcome_channel = member.guild.get_channel(config.get('welcome_channel'))
        if not welcome_channel:
            await db.close()
            return
        
        # Get message
        message = config.get('welcome_message')
        if not message:
            message = "Welcome {user.mention} to {server}!"
        
        message = self.parse_message(message, member, member.guild)
        
        # Send with webhook or normal
        use_webhook = config.get('use_webhook', 0)
        webhook_name = config.get('webhook_name')
        webhook_avatar = config.get('webhook_avatar')
        
        try:
            if use_webhook:
                await self.send_webhook(welcome_channel, message, webhook_avatar, webhook_name)
            else:
                msg = await welcome_channel.send(message)
                
                # Self-destruct
                selfdestruct = config.get('selfdestruct', 0)
                if selfdestruct > 0:
                    await asyncio.sleep(selfdestruct)
                    try:
                        await msg.delete()
                    except:
                        pass
        except:
            pass
        
        # Auto-role
        auto_role = config.get('auto_role_id')
        if auto_role:
            role = member.guild.get_role(auto_role)
            if role:
                try:
                    await member.add_roles(role, reason="Auto-role on join")
                except:
                    pass
        
        # Multiple greets
        greets = await db.fetchall("SELECT * FROM welcome_greets WHERE guild_id=?", (member.guild.id,))
        for greet in greets:
            greet_channel = member.guild.get_channel(greet['channel_id'])
            if greet_channel:
                greet_msg = self.parse_message(greet['message'], member, member.guild)
                if greet.get('use_webhook', 0):
                    await self.send_webhook(greet_channel, greet_msg, greet.get('webhook_avatar'), greet.get('webhook_name'))
                else:
                    await greet_channel.send(greet_msg)
        
        await db.close()

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        if member.bot:
            return
        
        db = Database()
        config = await db.fetch("SELECT * FROM welcome_config WHERE guild_id=?", (member.guild.id,))
        
        if not config or not config.get('enabled'):
            await db.close()
            return
        
        # Get leave channel
        leave_channel = member.guild.get_channel(config.get('leave_channel'))
        if not leave_channel:
            await db.close()
            return
        
        # Get message
        message = config.get('leave_message')
        if not message:
            message = "{user.tag} has left {server}."
        
        message = self.parse_message(message, member, member.guild)
        
        # Send
        use_webhook = config.get('use_webhook', 0)
        webhook_name = config.get('webhook_name')
        webhook_avatar = config.get('webhook_avatar')
        
        try:
            if use_webhook:
                await self.send_webhook(leave_channel, message, webhook_avatar, webhook_name)
            else:
                await leave_channel.send(message)
        except:
            pass
        
        await db.close()

    # ========== COMMANDS ==========
    @commands.hybrid_group(name="welcomesys", aliases=["wlc"])
    @commands.has_permissions(administrator=True)
    async def welcome(self, ctx):
        """Welcome system commands"""
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(
                title="🍃 Welcome System",
                description="```\n,,welcome enable|disable\n,,welcome channel #channel\n,,welcome message <text>\n,,welcome leave #channel\n,,welcome leavemsg <text>\n,,welcome webhook <name> [avatar_url]\n,,welcome selfdestruct <seconds>\n,,welcome autorole @role\n,,welcome test\n,,welcome greet add #channel <message>\n,,welcome greet remove <id>\n,,welcome greet list\n```",
                color=0x2d8a4e
            )
            await ctx.send(embed=embed, ephemeral=True)

    @welcome.command(name="enable")
    async def wl_enable(self, ctx):
        """Enable welcome/leave messages"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, enabled) VALUES (?, 1)", (ctx.guild.id,))
        await db.close()
        await ctx.send("🍃 Welcome system enabled.", ephemeral=True)

    @welcome.command(name="disable")
    async def wl_disable(self, ctx):
        """Disable welcome/leave messages"""
        db = Database()
        await db.execute("UPDATE welcome_config SET enabled=0 WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("🍃 Welcome system disabled.", ephemeral=True)

    @welcome.command(name="channel")
    async def wl_channel(self, ctx, channel: discord.TextChannel):
        """Set welcome channel"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, welcome_channel) VALUES (?, ?)", (ctx.guild.id, channel.id))
        await db.close()
        await ctx.send(f"🍃 Welcome channel set to {channel.mention}", ephemeral=True)

    @welcome.command(name="message")
    async def wl_message(self, ctx, *, message: str):
        """Set welcome message"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, welcome_message) VALUES (?, ?)", (ctx.guild.id, message))
        await db.close()
        await ctx.send("🍃 Welcome message set.\nPlaceholders: `{user}` `{user.mention}` `{server}` `{membercount}`", ephemeral=True)

    @welcome.command(name="leave")
    async def wl_leave(self, ctx, channel: discord.TextChannel):
        """Set leave channel"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, leave_channel) VALUES (?, ?)", (ctx.guild.id, channel.id))
        await db.close()
        await ctx.send(f"🍃 Leave channel set to {channel.mention}", ephemeral=True)

    @welcome.command(name="leavemsg")
    async def wl_leavemsg(self, ctx, *, message: str):
        """Set leave message"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, leave_message) VALUES (?, ?)", (ctx.guild.id, message))
        await db.close()
        await ctx.send("🍃 Leave message set.", ephemeral=True)

    @welcome.command(name="webhook")
    async def wl_webhook(self, ctx, name: str, avatar_url: str = None):
        """Use webhook for messages"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, use_webhook, webhook_name, webhook_avatar) VALUES (?, 1, ?, ?)", 
                        (ctx.guild.id, name, avatar_url))
        await db.close()
        await ctx.send(f"🍃 Webhook set. Name: {name}", ephemeral=True)

    @welcome.command(name="selfdestruct")
    async def wl_selfdestruct(self, ctx, seconds: int):
        """Auto-delete welcome message after seconds (0 = off)"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, selfdestruct) VALUES (?, ?)", (ctx.guild.id, seconds))
        await db.close()
        await ctx.send(f"🍃 Welcome message will self-destruct after {seconds} seconds.", ephemeral=True)

    @welcome.command(name="autorole")
    async def wl_autorole(self, ctx, role: discord.Role):
        """Auto-assign role to new members"""
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, auto_role_id) VALUES (?, ?)", (ctx.guild.id, role.id))
        await db.close()
        await ctx.send(f"🍃 Auto-role set to {role.mention}", ephemeral=True)

    @welcome.command(name="test")
    async def wl_test(self, ctx):
        """Test welcome message"""
        db = Database()
        config = await db.fetch("SELECT * FROM welcome_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not config or not config.get('welcome_channel'):
            return await ctx.send("❌ Welcome channel not set.", ephemeral=True)
        
        channel = ctx.guild.get_channel(config['welcome_channel'])
        if not channel:
            return await ctx.send("❌ Welcome channel not found.", ephemeral=True)
        
        message = config.get('welcome_message') or "Welcome {user.mention} to {server}!"
        message = self.parse_message(message, ctx.author, ctx.guild)
        
        use_webhook = config.get('use_webhook', 0)
        webhook_name = config.get('webhook_name')
        webhook_avatar = config.get('webhook_avatar')
        
        if use_webhook:
            await self.send_webhook(channel, message, webhook_avatar, webhook_name)
        else:
            await channel.send(message)
        
        await ctx.send("🍃 Test welcome sent!", ephemeral=True)

    @welcome.group(name="greet")
    async def wl_greet(self, ctx):
        """Multiple greet channels"""
        if ctx.invoked_subcommand is None:
            await ctx.send("```\n,,welcome greet add #channel <message>\n,,welcome greet remove <id>\n,,welcome greet list\n```", ephemeral=True)

    @wl_greet.command(name="add")
    async def greet_add(self, ctx, channel: discord.TextChannel, *, message: str):
        """Add a greet channel"""
        db = Database()
        await db.execute("""
            INSERT INTO welcome_greets (guild_id, channel_id, message)
            VALUES (?, ?, ?)
        """, (ctx.guild.id, channel.id, message))
        greet_id = await db.fetch("SELECT last_insert_rowid()")
        await db.close()
        await ctx.send(f"🍃 Greet added! ID: {greet_id[0]} | Channel: {channel.mention}", ephemeral=True)

    @wl_greet.command(name="remove")
    async def greet_remove(self, ctx, greet_id: int):
        """Remove a greet"""
        db = Database()
        await db.execute("DELETE FROM welcome_greets WHERE id=? AND guild_id=?", (greet_id, ctx.guild.id))
        await db.close()
        await ctx.send(f"🍃 Greet {greet_id} removed.", ephemeral=True)

    @wl_greet.command(name="list")
    async def greet_list(self, ctx):
        """List all greets"""
        db = Database()
        greets = await db.fetchall("SELECT * FROM welcome_greets WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not greets:
            return await ctx.send("No greets configured.", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Greet Channels", color=0x2d8a4e)
        for g in greets:
            channel = ctx.guild.get_channel(g['channel_id'])
            embed.add_field(
                name=f"ID: {g['id']}",
                value=f"Channel: {channel.mention if channel else 'Deleted'}\nMessage: {g['message'][:50]}...",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Welcome(bot))