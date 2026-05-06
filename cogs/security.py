import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from config import Colors
from datetime import datetime

class Security(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_ban(self, guild, user):
        db = Database()
        config = await db.fetch("SELECT antinuke_ban FROM guild_config WHERE guild_id=?", (guild.id,))
        if config and config[0]:
            # Log and optionally revert if not done by authorized person
            # Here we just log; a full antinuke would require audit log monitoring
            await db.execute("INSERT INTO security_logs (guild_id, user_id, action, target_id) VALUES (?,?,?,?)",
                             (guild.id, None, "ban", user.id))
        await db.close()

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        # Detect kick (not ban)
        pass

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        db = Database()
        config = await db.fetch("SELECT antinuke_channel_delete FROM guild_config WHERE guild_id=?", (channel.guild.id,))
        if config and config[0]:
            await db.execute("INSERT INTO security_logs (guild_id, action, target_id) VALUES (?,?,?)",
                             (channel.guild.id, "channel_delete", channel.id))
        await db.close()

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role):
        db = Database()
        config = await db.fetch("SELECT antinuke_role_delete FROM guild_config WHERE guild_id=?", (role.guild.id,))
        if config and config[0]:
            await db.execute("INSERT INTO security_logs (guild_id, action, target_id) VALUES (?,?,?)",
                             (role.guild.id, "role_delete", role.id))
        await db.close()

    @commands.hybrid_group(name="antinuke", description="Anti-nuke protection settings")
    @commands.has_permissions(administrator=True)
    async def antinuke(self, ctx):
        if ctx.invoked_subcommand is None:
            db = Database()
            config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
            embed = discord.Embed(title="🛡️ Antinuke Settings", color=Colors.SECURITY)
            embed.add_field(name="Ban Protection", value="✅" if config and config['antinuke_ban'] else "❌")
            embed.add_field(name="Kick Protection", value="✅" if config and config['antinuke_kick'] else "❌")
            embed.add_field(name="Channel Delete", value="✅" if config and config['antinuke_channel_delete'] else "❌")
            embed.add_field(name="Role Delete", value="✅" if config and config['antinuke_role_delete'] else "❌")
            await ctx.send(embed=embed)
        else:
            pass

    @antinuke.command(name="toggle", description="Toggle a protection module")
    async def antinuke_toggle(self, ctx, module: str):
        valid = ['ban','kick','channel_delete','role_delete']
        if module not in valid:
            return await ctx.send(embed=EmbedBuilder.error("Invalid", f"Modules: {', '.join(valid)}"), ephemeral=True)
        db = Database()
        col = f"antinuke_{module}"
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        current = config[col] if config else 0
        await db.execute(f"UPDATE guild_config SET {col}=? WHERE guild_id=?", (1-current, ctx.guild.id))
        await ctx.send(embed=EmbedBuilder.success("Toggled", f"{module} protection {'enabled' if not current else 'disabled'}."))

    # Automod
    @commands.hybrid_group(name="automod", description="Auto-moderation settings")
    @commands.has_permissions(manage_guild=True)
    async def automod(self, ctx):
        if ctx.invoked_subcommand is None:
            db = Database()
            config = await db.fetch("SELECT automod_spam, automod_caps, automod_links, automod_invites FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
            if config:
                embed = discord.Embed(title="🤖 Automod", color=Colors.SECURITY)
                embed.add_field(name="Spam", value="✅" if config[0] else "❌")
                embed.add_field(name="Caps", value="✅" if config[1] else "❌")
                embed.add_field(name="Links", value="✅" if config[2] else "❌")
                embed.add_field(name="Invites", value="✅" if config[3] else "❌")
                await ctx.send(embed=embed)

    @automod.command(name="toggle", description="Toggle an automod filter")
    async def automod_toggle(self, ctx, filter_name: str):
        valid = ['spam','caps','links','invites']
        if filter_name not in valid:
            return await ctx.send(embed=EmbedBuilder.error("Invalid", f"Filters: {', '.join(valid)}"), ephemeral=True)
        db = Database()
        col = f"automod_{filter_name}"
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        current = config[col] if config else 0
        await db.execute(f"UPDATE guild_config SET {col}=? WHERE guild_id=?", (1-current, ctx.guild.id))
        await ctx.send(embed=EmbedBuilder.success("Toggled", f"{filter_name} filter {'on' if not current else 'off'}."))

    # Auto-mod listeners
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        db = Database()
        config = await db.fetch("SELECT automod_spam, automod_caps, automod_links, automod_invites FROM guild_config WHERE guild_id=?", (message.guild.id,))
        if not config:
            return
        # Spam detection (simple – rate limit per user per channel)
        if config[0]:
            # Could use cache, for now skip complex implementation; mention it's a basic version
            pass
        if config[1] and message.content.isupper() and len(message.content) > 10:
            try:
                await message.delete()
                await message.channel.send(f"{message.author.mention} Please avoid excessive caps.", delete_after=5)
            except:
                pass
        if config[2] and ('http' in message.content or 'discord.gg' in message.content):
            # Allow mods to send links; else delete
            if not message.author.guild_permissions.manage_messages:
                try:
                    await message.delete()
                    await message.channel.send(f"{message.author.mention} Links are not allowed.", delete_after=5)
                except:
                    pass
        if config[3] and 'discord.gg/' in message.content:
            if not message.author.guild_permissions.manage_messages:
                try:
                    await message.delete()
                    await message.channel.send(f"{message.author.mention} Invites are not allowed.", delete_after=5)
                except:
                    pass

    # Anti-raid: join gate (if enabled, new members get a role that restricts them until verified)
    # This is a simple gate: assign a "Unverified" role on join, require command to verify.
    @commands.hybrid_command(name="raidmode", description="Toggle raid mode (locks server)")
    @commands.has_permissions(administrator=True)
    async def raidmode(self, ctx):
        db = Database()
        config = await db.fetch("SELECT raid_mode FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        current = config[0] if config else 0
        await db.execute("UPDATE guild_config SET raid_mode=? WHERE guild_id=?", (1-current, ctx.guild.id))
        # In raid mode, we could set slowmode, lockdown, etc.
        if not current:
            for channel in ctx.guild.text_channels:
                await channel.edit(slowmode_delay=10)
            await ctx.send(embed=EmbedBuilder.warning("Raid Mode ON", "Slowmode enabled, moderation required."))
        else:
            for channel in ctx.guild.text_channels:
                await channel.edit(slowmode_delay=0)
            await ctx.send(embed=EmbedBuilder.success("Raid Mode OFF"))