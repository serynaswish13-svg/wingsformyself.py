import discord
from discord.ext import commands
from discord.ui import View, Button, Modal, TextInput
from systems.database import Database
from datetime import datetime
import asyncio
import aiohttp
from typing import Optional

# Try to import Colors, fallback if not available
try:
    from config import Colors
except ImportError:
    class Colors:
        PRIMARY = 0x2d8a4e
        SUCCESS = 0x57f287
        ERROR = 0xed4245
        WARNING = 0xfee75c


class Welcome(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ========== HELPER FUNCTIONS ==========
    def parse_message(self, text: str, member: discord.Member, guild: discord.Guild) -> str:
        """Replace placeholders in message text"""
        replacements = {
            '{user}': member.name,
            '{user.mention}': member.mention,
            '{user.name}': member.name,
            '{user.display_name}': member.display_name,
            '{user.id}': str(member.id),
            '{user.tag}': str(member),
            '{server}': guild.name,
            '{guild}': guild.name,
            '{server.id}': str(guild.id),
            '{membercount}': str(guild.member_count),
            '{member_count}': str(guild.member_count),
        }
        for key, value in replacements.items():
            text = text.replace(key, value)
        return text

    async def send_webhook(self, channel: discord.TextChannel, content: str, avatar_url: Optional[str] = None, username: Optional[str] = None):
        """Send a message via webhook (creates one if missing)"""
        try:
            webhooks = await channel.webhooks()
            webhook = discord.utils.get(webhooks, name="wings-welcome")
            if not webhook:
                webhook = await channel.create_webhook(name="wings-welcome")
            await webhook.send(
                content=content,
                username=username or "WingsForMyself",
                avatar_url=avatar_url or self.bot.user.display_avatar.url
            )
        except Exception as e:
            print(f"Webhook send error: {e}")

    # ========== LISTENERS ==========
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.bot:
            return
        
        db = Database()
        try:
            config = await db.fetchone("SELECT * FROM welcome_config WHERE guild_id = ?", (member.guild.id,))
            if not config or not config.get('enabled'):
                return

            welcome_channel = member.guild.get_channel(config.get('welcome_channel'))
            if not welcome_channel:
                return

            message = config.get('welcome_message') or "Welcome {user.mention} to {server}!"
            message = self.parse_message(message, member, member.guild)

            use_webhook = config.get('use_webhook', 0)
            webhook_name = config.get('webhook_name')
            webhook_avatar = config.get('webhook_avatar')
            selfdestruct = config.get('selfdestruct', 0)

            if use_webhook:
                await self.send_webhook(welcome_channel, message, webhook_avatar, webhook_name)
            else:
                msg = await welcome_channel.send(message)
                if selfdestruct > 0:
                    await asyncio.sleep(selfdestruct)
                    try:
                        await msg.delete()
                    except:
                        pass

            # Auto-role
            auto_role_id = config.get('auto_role_id')
            if auto_role_id:
                role = member.guild.get_role(auto_role_id)
                if role and role.position < member.guild.me.top_role.position:
                    try:
                        await member.add_roles(role, reason="Auto-role on join")
                    except Exception:
                        pass

            # Additional greet channels
            greets = await db.fetchall("SELECT * FROM welcome_greets WHERE guild_id = ?", (member.guild.id,))
            for greet in greets:
                greet_channel = member.guild.get_channel(greet['channel_id'])
                if greet_channel:
                    greet_msg = self.parse_message(greet['message'], member, member.guild)
                    if greet.get('use_webhook', 0):
                        await self.send_webhook(greet_channel, greet_msg, greet.get('webhook_avatar'), greet.get('webhook_name'))
                    else:
                        await greet_channel.send(greet_msg)
        finally:
            await db.close()

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        if member.bot:
            return
        
        db = Database()
        try:
            config = await db.fetchone("SELECT * FROM welcome_config WHERE guild_id = ?", (member.guild.id,))
            if not config or not config.get('enabled'):
                return

            leave_channel = member.guild.get_channel(config.get('leave_channel'))
            if not leave_channel:
                return

            message = config.get('leave_message') or "{user.tag} left {server}."
            message = self.parse_message(message, member, member.guild)

            use_webhook = config.get('use_webhook', 0)
            webhook_name = config.get('webhook_name')
            webhook_avatar = config.get('webhook_avatar')

            if use_webhook:
                await self.send_webhook(leave_channel, message, webhook_avatar, webhook_name)
            else:
                await leave_channel.send(message)
        finally:
            await db.close()

    # ========== COMMANDS ==========
    @commands.group(name="wel", aliases=["welcomesys"], invoke_without_command=True)
    @commands.has_permissions(administrator=True)
    async def wel(self, ctx: commands.Context):
        """Welcome system commands (aliases: ,,wel, ,,welcomesys)"""
        embed = discord.Embed(
            title="🍃 Welcome System",
            description="```\n,,wel enable|disable           - Turn system on/off\n,,wel channel #channel         - Set welcome channel\n,,wel message <text>            - Set welcome message\n,,wel leave #channel            - Set leave channel\n,,wel leavemsg <text>           - Set leave message\n,,wel webhook <name> [avatar]   - Use webhook\n,,wel selfdestruct <seconds>    - Auto-delete message\n,,wel autorole @role            - Auto-assign role\n,,wel test                      - Test welcome message\n\n,,wel greet add #channel <msg> - Add greet channel\n,,wel greet remove <id>         - Remove greet\n,,wel greet list                - List greets\n```",
            color=Colors.PRIMARY
        )
        await ctx.send(embed=embed, ephemeral=True)

    @wel.command(name="enable")
    async def wl_enable(self, ctx: commands.Context):
        db = Database()
        try:
            await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, enabled) VALUES (?, 1)", (ctx.guild.id,))
            await ctx.send("✅ Welcome system **enabled**.", ephemeral=True)
        finally:
            await db.close()

    @wel.command(name="disable")
    async def wl_disable(self, ctx: commands.Context):
        db = Database()
        try:
            await db.execute("UPDATE welcome_config SET enabled = 0 WHERE guild_id = ?", (ctx.guild.id,))
            await ctx.send("✅ Welcome system **disabled**.", ephemeral=True)
        finally:
            await db.close()

    @wel.command(name="channel")
    async def wl_channel(self, ctx: commands.Context, channel: discord.TextChannel):
        db = Database()
        try:
            await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, welcome_channel) VALUES (?, ?)", (ctx.guild.id, channel.id))
            await ctx.send(f"✅ Welcome channel set to {channel.mention}", ephemeral=True)
        finally:
            await db.close()

    @wel.command(name="message")
    async def wl_message(self, ctx: commands.Context, *, message: str):
        if len(message) > 500:
            return await ctx.send("❌ Message too long (max 500 characters).", ephemeral=True)
        db = Database()
        try:
            await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, welcome_message) VALUES (?, ?)", (ctx.guild.id, message))
            await ctx.send("✅ Welcome message set.\nPlaceholders: `{user}`, `{user.mention}`, `{server}`, `{membercount}`", ephemeral=True)
        finally:
            await db.close()

    @wel.command(name="leave")
    async def wl_leave(self, ctx: commands.Context, channel: discord.TextChannel):
        db = Database()
        try:
            await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, leave_channel) VALUES (?, ?)", (ctx.guild.id, channel.id))
            await ctx.send(f"✅ Leave channel set to {channel.mention}", ephemeral=True)
        finally:
            await db.close()

    @wel.command(name="leavemsg")
    async def wl_leavemsg(self, ctx: commands.Context, *, message: str):
        if len(message) > 500:
            return await ctx.send("❌ Message too long (max 500 characters).", ephemeral=True)
        db = Database()
        try:
            await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, leave_message) VALUES (?, ?)", (ctx.guild.id, message))
            await ctx.send("✅ Leave message set.", ephemeral=True)
        finally:
            await db.close()

    @wel.command(name="webhook")
    async def wl_webhook(self, ctx: commands.Context, name: str, avatar_url: str = None):
        if len(name) > 80:
            return await ctx.send("❌ Webhook name too long (max 80 characters).", ephemeral=True)
        db = Database()
        try:
            await db.execute(
                "INSERT OR REPLACE INTO welcome_config (guild_id, use_webhook, webhook_name, webhook_avatar) VALUES (?, 1, ?, ?)",
                (ctx.guild.id, name, avatar_url)
            )
            await ctx.send(f"✅ Webhook set: `{name}`", ephemeral=True)
        finally:
            await db.close()

    @wel.command(name="selfdestruct")
    async def wl_selfdestruct(self, ctx: commands.Context, seconds: int):
        if seconds < 0 or seconds > 300:
            return await ctx.send("❌ Self-destruct time must be between 0 and 300 seconds.", ephemeral=True)
        db = Database()
        try:
            await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, selfdestruct) VALUES (?, ?)", (ctx.guild.id, seconds))
            await ctx.send(f"✅ Welcome message self-destruct: **{seconds}** seconds", ephemeral=True)
        finally:
            await db.close()

    @wel.command(name="autorole")
    async def wl_autorole(self, ctx: commands.Context, role: discord.Role):
        if role.is_default() or role.managed:
            return await ctx.send("❌ Cannot use default or managed role.", ephemeral=True)
        if role.position >= ctx.guild.me.top_role.position:
            return await ctx.send(f"❌ My role is not high enough to assign {role.mention}.", ephemeral=True)
        db = Database()
        try:
            await db.execute("INSERT OR REPLACE INTO welcome_config (guild_id, auto_role_id) VALUES (?, ?)", (ctx.guild.id, role.id))
            await ctx.send(f"✅ Auto-role set to {role.mention}", ephemeral=True)
        finally:
            await db.close()

    @wel.command(name="test")
    async def wl_test(self, ctx: commands.Context):
        db = Database()
        try:
            config = await db.fetchone("SELECT * FROM welcome_config WHERE guild_id = ?", (ctx.guild.id,))
            if not config or not config.get('welcome_channel'):
                return await ctx.send("❌ Welcome channel not set.", ephemeral=True)

            channel = ctx.guild.get_channel(config['welcome_channel'])
            if not channel:
                return await ctx.send("❌ Channel not found.", ephemeral=True)

            message = config.get('welcome_message') or "Welcome {user.mention} to {server}!"
            message = self.parse_message(message, ctx.author, ctx.guild)

            use_webhook = config.get('use_webhook', 0)
            webhook_name = config.get('webhook_name')
            webhook_avatar = config.get('webhook_avatar')

            if use_webhook:
                await self.send_webhook(channel, message, webhook_avatar, webhook_name)
            else:
                await channel.send(message)

            await ctx.send("✅ Test welcome sent!", ephemeral=True)
        finally:
            await db.close()

    @wel.group(name="greet", invoke_without_command=True)
    async def wl_greet(self, ctx: commands.Context):
        embed = discord.Embed(
            title="🍃 Greet Channels",
            description="```\n,,wel greet add #channel <message>\n,,wel greet remove <id>\n,,wel greet list\n```",
            color=Colors.PRIMARY
        )
        await ctx.send(embed=embed, ephemeral=True)

    @wl_greet.command(name="add")
    async def greet_add(self, ctx: commands.Context, channel: discord.TextChannel, *, message: str):
        if len(message) > 500:
            return await ctx.send("❌ Message too long (max 500 characters).", ephemeral=True)
        db = Database()
        try:
            cursor = await db.execute(
                "INSERT INTO welcome_greets (guild_id, channel_id, message) VALUES (?, ?, ?)",
                (ctx.guild.id, channel.id, message)
            )
            greet_id = cursor.lastrowid
            await ctx.send(f"✅ Greet #{greet_id} added to {channel.mention}", ephemeral=True)
        finally:
            await db.close()

    @wl_greet.command(name="remove")
    async def greet_remove(self, ctx: commands.Context, greet_id: int):
        db = Database()
        try:
            await db.execute("DELETE FROM welcome_greets WHERE id = ? AND guild_id = ?", (greet_id, ctx.guild.id))
            await ctx.send(f"✅ Greet #{greet_id} removed.", ephemeral=True)
        finally:
            await db.close()

    @wl_greet.command(name="list")
    async def greet_list(self, ctx: commands.Context):
        db = Database()
        try:
            greets = await db.fetchall("SELECT * FROM welcome_greets WHERE guild_id = ?", (ctx.guild.id,))
            if not greets:
                return await ctx.send("📋 No greets configured.", ephemeral=True)

            embed = discord.Embed(title="🍃 Greet Channels", color=Colors.PRIMARY)
            for g in greets:
                channel = ctx.guild.get_channel(g['channel_id'])
                embed.add_field(
                    name=f"ID: {g['id']}",
                    value=f"Channel: {channel.mention if channel else 'Deleted'}\nMessage: {g['message'][:50]}{'...' if len(g['message']) > 50 else ''}",
                    inline=False
                )
            await ctx.send(embed=embed, ephemeral=True)
        finally:
            await db.close()


async def setup(bot: commands.Bot):
    await bot.add_cog(Welcome(bot))
    print("✅ Welcome cog loaded")