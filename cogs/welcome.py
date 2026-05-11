import discord
from discord.ext import commands
from discord.ui import View, Button, Modal, TextInput
from systems.database import Database
from config import Colors
from datetime import datetime
import asyncio
import aiohttp

class Welcome(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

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
        }
        for key, value in replacements.items():
            text = text.replace(key, value)
        return text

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
        
        welcome_channel = member.guild.get_channel(config.get('welcome_channel'))
        if not welcome_channel:
            await db.close()
            return
        
        message = config.get('welcome_message') or "Welcome {user.mention} to {server}!"
        message = self.parse_message(message, member, member.guild)
        
        use_webhook = config.get('use_webhook', 0)
        webhook_name = config.get('webhook_name')
        webhook_avatar = config.get('webhook_avatar')
        
        try:
            if use_webhook:
                await self.send_webhook(welcome_channel, message, webhook_avatar, webhook_name)
            else:
                msg = await welcome_channel.send(message)
                selfdestruct = config.get('selfdestruct', 0)
                if selfdestruct > 0:
                    await asyncio.sleep(selfdestruct)
                    try:
                        await msg.delete()
                    except:
                        pass
        except:
            pass
        
        auto_role = config.get('auto_role_id')
        if auto_role:
            role = member.guild.get_role(auto_role)
            if role:
                try:
                    await member.add_roles(role, reason="Auto-role")
                except:
                    pass
        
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
        
        leave_channel = member.guild.get_channel(config.get('leave_channel'))
        if not leave_channel:
            await db.close()
            return
        
        message = config.get('leave_message') or "{user.tag} left {server}."
        message = self.parse_message(message, member, member.guild)
        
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
    @commands.group(name="welcome", aliases=["welcomesys", "wlc"], invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def welcome(self, ctx):
        """Welcome system commands"""
        embed = discord.Embed(
            title="🍃 Welcome System",
            description="```\n,,welcome enable|disable           - Turn system on/off\n,,welcome channel #channel         - Set welcome channel\n,,welcome message <text>            - Set welcome message\n,,welcome leave #channel            - Set leave channel\n,,welcome leavemsg <text>           - Set leave message\n,,welcome webhook <name> [avatar]   - Use webhook\n,,welcome selfdestruct <seconds>    - Auto-delete message\n,,welcome autorole @role            - Auto-assign role\n,,welcome test                      - Test welcome message\n\n,,welcome greet add #channel <msg> - Add greet channel\n,,welcome greet remove <id>         - Remove greet\n,,welcome greet list                - List greets\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @welcome.command(name="enable")
    async def wl_enable(self, ctx):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, enabled) VALUES (?, 1)", (ctx.guild.id,))
        await db.close()
        await ctx.send("🍃 Welcome system enabled.", ephemeral=True)

    @welcome.command(name="disable")
    async def wl_disable(self, ctx):
        db = Database()
        await db.execute("UPDATE welcome_config SET enabled=0 WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send("Welcome system disabled.", ephemeral=True)

    @welcome.command(name="channel")
    async def wl_channel(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, welcome_channel) VALUES (?, ?)", (ctx.guild.id, channel.id))
        await db.close()
        await ctx.send(f"Welcome channel → {channel.mention}", ephemeral=True)

    @welcome.command(name="message")
    async def wl_message(self, ctx, *, message: str):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, welcome_message) VALUES (?, ?)", (ctx.guild.id, message))
        await db.close()
        await ctx.send("Welcome message set.\nPlaceholders: `{user}` `{user.mention}` `{server}` `{membercount}`", ephemeral=True)

    @welcome.command(name="leave")
    async def wl_leave(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, leave_channel) VALUES (?, ?)", (ctx.guild.id, channel.id))
        await db.close()
        await ctx.send(f"Leave channel → {channel.mention}", ephemeral=True)

    @welcome.command(name="leavemsg")
    async def wl_leavemsg(self, ctx, *, message: str):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, leave_message) VALUES (?, ?)", (ctx.guild.id, message))
        await db.close()
        await ctx.send("Leave message set.", ephemeral=True)

    @welcome.command(name="webhook")
    async def wl_webhook(self, ctx, name: str, avatar_url: str = None):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, use_webhook, webhook_name, webhook_avatar) VALUES (?, 1, ?, ?)", 
                        (ctx.guild.id, name, avatar_url))
        await db.close()
        await ctx.send(f"Webhook set: `{name}`", ephemeral=True)

    @welcome.command(name="selfdestruct")
    async def wl_selfdestruct(self, ctx, seconds: int):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, selfdestruct) VALUES (?, ?)", (ctx.guild.id, seconds))
        await db.close()
        await ctx.send(f"Welcome message self-destruct: `{seconds}` seconds", ephemeral=True)

    @welcome.command(name="autorole")
    async def wl_autorole(self, ctx, role: discord.Role):
        db = Database()
        await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, auto_role_id) VALUES (?, ?)", (ctx.guild.id, role.id))
        await db.close()
        await ctx.send(f"Auto-role set to {role.mention}", ephemeral=True)

    @welcome.command(name="test")
    async def wl_test(self, ctx):
        db = Database()
        config = await db.fetch("SELECT * FROM welcome_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not config or not config.get('welcome_channel'):
            return await ctx.send("Welcome channel not set.", ephemeral=True)
        
        channel = ctx.guild.get_channel(config['welcome_channel'])
        if not channel:
            return await ctx.send("Channel not found.", ephemeral=True)
        
        message = config.get('welcome_message') or "Welcome {user.mention} to {server}!"
        message = self.parse_message(message, ctx.author, ctx.guild)
        
        use_webhook = config.get('use_webhook', 0)
        webhook_name = config.get('webhook_name')
        webhook_avatar = config.get('webhook_avatar')
        
        if use_webhook:
            await self.send_webhook(channel, message, webhook_avatar, webhook_name)
        else:
            await channel.send(message)
        
        await ctx.send("Test welcome sent!", ephemeral=True)

    @welcome.group(name="greet", invoke_without_command=True)
    async def wl_greet(self, ctx):
        embed = discord.Embed(
            title="🍃 Greet Channels",
            description="```\n,,welcome greet add #channel <message>\n,,welcome greet remove <id>\n,,welcome greet list\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @wl_greet.command(name="add")
    async def greet_add(self, ctx, channel: discord.TextChannel, *, message: str):
        db = Database()
        await db.execute("INSERT INTO welcome_greets (guild_id, channel_id, message) VALUES (?, ?, ?)", (ctx.guild.id, channel.id, message))
        greet_id = await db.fetch("SELECT last_insert_rowid()")
        await db.close()
        await ctx.send(f"🍃 Greet #{greet_id[0]} added to {channel.mention}", ephemeral=True)

    @wl_greet.command(name="remove")
    async def greet_remove(self, ctx, greet_id: int):
        db = Database()
        await db.execute("DELETE FROM welcome_greets WHERE id=? AND guild_id=?", (greet_id, ctx.guild.id))
        await db.close()
        await ctx.send(f"Greet #{greet_id} removed.", ephemeral=True)

    @wl_greet.command(name="list")
    async def greet_list(self, ctx):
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