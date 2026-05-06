import discord
from discord.ext import commands
from systems.database import Database
from systems.hierarchy import HierarchyCheck
from utils.embeds import EmbedBuilder
from utils.formatters import parse_duration, format_duration, format_date, paginate_list
from utils.checks import has_fake_permission
from config import Colors, Emojis
from datetime import datetime, timedelta
import asyncio
import re

# Snipe cache - stores last deleted message per channel
snipe_cache = {}

class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.jail_check_task = bot.loop.create_task(self.check_jail_releases())
        self.temp_mute_task = bot.loop.create_task(self.check_temp_mutes())

    async def cog_unload(self):
        self.jail_check_task.cancel()
        self.temp_mute_task.cancel()

    async def check_jail_releases(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                expired = await db.fetchall(
                    "SELECT * FROM jailed_users WHERE release_at IS NOT NULL AND release_at <= ?",
                    (datetime.utcnow().isoformat(),)
                )
                for record in expired:
                    guild = self.bot.get_guild(record[1])
                    if guild:
                        member = guild.get_member(record[2])
                        role = guild.get_role(record[6])
                        if member and role:
                            try:
                                await member.remove_roles(role, reason="Jail sentence expired")
                                await self.bot.logging.log_mod_action(guild, "unjail_auto", member, guild.me, "Sentence expired")
                            except:
                                pass
                    await db.execute("DELETE FROM jailed_users WHERE id = ?", (record[0],))
                await db.close()
            except Exception as e:
                print(f"Jail check error: {e}")
            await asyncio.sleep(30)

    async def check_temp_mutes(self):
        """Check for temporary role-based mutes"""
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                # This is a placeholder - temp mutes are handled by Discord's timeout now
                pass
            except:
                pass
            await asyncio.sleep(30)

    # ==================== SNIPE LISTENER ====================
    @commands.Cog.listener()
    async def on_message_delete(self, message):
        if message.author.bot or not message.guild:
            return
        
        snipe_cache[message.channel.id] = {
            "author": message.author,
            "content": message.content,
            "attachments": [att.url for att in message.attachments],
            "timestamp": datetime.utcnow()
        }

    # ==================== BAN ====================
    @commands.hybrid_command(name="ban", description="Ban a member from the server")
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def ban(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason provided"):
        can_moderate, error_msg = await HierarchyCheck.can_moderate(
            self.bot, ctx.author, user, ctx.guild, "ban"
        )
        if not can_moderate:
            await ctx.send(embed=EmbedBuilder.error("Hierarchy Error", error_msg), ephemeral=True)
            return

        # Check immune_ban fake perm
        if await has_fake_permission(self.bot, user, ctx.guild, "immune_ban"):
            await ctx.send(embed=EmbedBuilder.error("Immune", f"{user.mention} is immune to bans."), ephemeral=True)
            return

        try:
            await user.send(f"You have been **banned** from **{ctx.guild.name}**\nReason: {reason}")
        except:
            pass

        await ctx.guild.ban(user, reason=f"Banned by {ctx.author}: {reason}", delete_message_days=0)
        await self.bot.logging.log_mod_action(ctx.guild, "ban", user, ctx.author, reason)
        await ctx.send(embed=EmbedBuilder.moderation("ban", user, ctx.author, reason))

    # ==================== UNBAN ====================
    @commands.hybrid_command(name="unban", description="Unban a user by ID")
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def unban(self, ctx: commands.Context, user_id: str, *, reason: str = "No reason provided"):
        try:
            user = await self.bot.fetch_user(int(user_id))
        except:
            await ctx.send(embed=EmbedBuilder.error("Invalid ID", "Couldn't find a user with that ID."), ephemeral=True)
            return

        try:
            await ctx.guild.unban(user, reason=f"Unbanned by {ctx.author}: {reason}")
        except discord.NotFound:
            await ctx.send(embed=EmbedBuilder.error("Not Banned", "That user isn't banned."), ephemeral=True)
            return

        await self.bot.logging.log_mod_action(ctx.guild, "unban", user, ctx.author, reason)
        embed = EmbedBuilder.success("Unbanned", f"{user.mention} ({user.id}) has been unbanned.")
        embed.add_field(name="Reason", value=reason)
        await ctx.send(embed=embed)

    # ==================== HARDBAN ====================
    @commands.hybrid_command(name="hardban", description="Ban user and auto-ban if they rejoin")
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def hardban(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason provided"):
        can_moderate, error_msg = await HierarchyCheck.can_moderate(
            self.bot, ctx.author, user, ctx.guild, "hardban"
        )
        if not can_moderate:
            await ctx.send(embed=EmbedBuilder.error("Hierarchy Error", error_msg), ephemeral=True)
            return

        if await has_fake_permission(self.bot, user, ctx.guild, "immune_ban"):
            await ctx.send(embed=EmbedBuilder.error("Immune", f"{user.mention} is immune to bans."), ephemeral=True)
            return

        db = Database()
        await db.execute(
            "INSERT OR REPLACE INTO hardbans (user_id, guild_id, reason, moderator_id) VALUES (?, ?, ?, ?)",
            (user.id, ctx.guild.id, reason, ctx.author.id)
        )
        await db.close()

        try:
            await user.send(f"You have been **hardbanned** from **{ctx.guild.name}**\nReason: {reason}\nYou will be automatically banned if you rejoin.")
        except:
            pass

        await ctx.guild.ban(user, reason=f"Hardbanned by {ctx.author}: {reason}", delete_message_days=7)
        await self.bot.logging.log_mod_action(ctx.guild, "hardban", user, ctx.author, reason)
        
        embed = EmbedBuilder.moderation("hardban", user, ctx.author, reason)
        embed.set_footer(text="⚠️ User will be auto-banned if they rejoin")
        await ctx.send(embed=embed)

    # ==================== SOFTBAN ====================
    @commands.hybrid_command(name="softban", description="Ban and immediately unban to purge messages")
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    async def softban(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason provided"):
        can_moderate, error_msg = await HierarchyCheck.can_moderate(
            self.bot, ctx.author, user, ctx.guild, "softban"
        )
        if not can_moderate:
            await ctx.send(embed=EmbedBuilder.error("Hierarchy Error", error_msg), ephemeral=True)
            return

        try:
            await user.send(f"You have been **softbanned** from **{ctx.guild.name}**\nReason: {reason}\nYou can rejoin immediately but your messages were purged.")
        except:
            pass

        await ctx.guild.ban(user, reason=f"Softbanned by {ctx.author}: {reason}", delete_message_days=7)
        await ctx.guild.unban(user, reason="Softban unban")
        await self.bot.logging.log_mod_action(ctx.guild, "softban", user, ctx.author, reason)
        await ctx.send(embed=EmbedBuilder.moderation("softban", user, ctx.author, reason))

    # ==================== KICK ====================
    @commands.hybrid_command(name="kick", description="Kick a member from the server")
    @commands.has_permissions(kick_members=True)
    @commands.bot_has_permissions(kick_members=True)
    async def kick(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason provided"):
        can_moderate, error_msg = await HierarchyCheck.can_moderate(
            self.bot, ctx.author, user, ctx.guild, "kick"
        )
        if not can_moderate:
            await ctx.send(embed=EmbedBuilder.error("Hierarchy Error", error_msg), ephemeral=True)
            return

        if await has_fake_permission(self.bot, user, ctx.guild, "immune_kick"):
            await ctx.send(embed=EmbedBuilder.error("Immune", f"{user.mention} is immune to kicks."), ephemeral=True)
            return

        try:
            await user.send(f"You have been **kicked** from **{ctx.guild.name}**\nReason: {reason}")
        except:
            pass

        await ctx.guild.kick(user, reason=f"Kicked by {ctx.author}: {reason}")
        await self.bot.logging.log_mod_action(ctx.guild, "kick", user, ctx.author, reason)
        await ctx.send(embed=EmbedBuilder.moderation("kick", user, ctx.author, reason))

    # ==================== TIMEOUT (Native) ====================
    @commands.hybrid_command(name="timeout", description="Timeout a member using Discord's native timeout")
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def timeout(self, ctx: commands.Context, user: discord.Member, duration: str = "1h", *, reason: str = "No reason provided"):
        can_moderate, error_msg = await HierarchyCheck.can_moderate(
            self.bot, ctx.author, user, ctx.guild, "mute"
        )
        if not can_moderate:
            await ctx.send(embed=EmbedBuilder.error("Hierarchy Error", error_msg), ephemeral=True)
            return

        if await has_fake_permission(self.bot, user, ctx.guild, "immune_mute"):
            await ctx.send(embed=EmbedBuilder.error("Immune", f"{user.mention} is immune to mutes."), ephemeral=True)
            return

        seconds = parse_duration(duration)
        if not seconds:
            await ctx.send(embed=EmbedBuilder.error("Invalid Duration", "Use format like: 10m, 2h, 1d"), ephemeral=True)
            return

        if seconds > 2419200:
            await ctx.send(embed=EmbedBuilder.error("Duration Too Long", "Maximum timeout is 28 days."), ephemeral=True)
            return

        until = discord.utils.utcnow() + timedelta(seconds=seconds)
        await user.timeout(until, reason=f"Timed out by {ctx.author}: {reason}")
        
        try:
            await user.send(f"You have been **timed out** in **{ctx.guild.name}** for {format_duration(seconds)}\nReason: {reason}")
        except:
            pass

        await self.bot.logging.log_mod_action(ctx.guild, "timeout", user, ctx.author, reason, format_duration(seconds))
        embed = EmbedBuilder.moderation("timeout", user, ctx.author, reason, format_duration(seconds))
        await ctx.send(embed=embed)

    # ==================== MUTE (Timeout alias) ====================
    @commands.hybrid_command(name="mute", description="Timeout a member (alias for timeout)")
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def mute(self, ctx: commands.Context, user: discord.Member, duration: str = "1h", *, reason: str = "No reason provided"):
        await self.timeout(ctx, user, duration, reason=reason)

    # ==================== UNMUTE / REMOVE TIMEOUT ====================
    @commands.hybrid_command(name="unmute", description="Remove a user's timeout")
    @commands.has_permissions(moderate_members=True)
    @commands.bot_has_permissions(moderate_members=True)
    async def unmute(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason provided"):
        await user.timeout(None, reason=f"Unmuted by {ctx.author}: {reason}")
        await self.bot.logging.log_mod_action(ctx.guild, "unmute", user, ctx.author, reason)
        await ctx.send(embed=EmbedBuilder.success("Unmuted", f"{user.mention} has been unmuted."))

    # ==================== RMUTE (Reaction Mute) ====================
    @commands.hybrid_command(name="rmute", description="Mute a user from reacting (adds a role that removes add_reactions perm)")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def rmute(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason provided"):
        can_moderate, error_msg = await HierarchyCheck.can_moderate(
            self.bot, ctx.author, user, ctx.guild, "reaction mute"
        )
        if not can_moderate:
            await ctx.send(embed=EmbedBuilder.error("Hierarchy Error", error_msg), ephemeral=True)
            return

        db = Database()
        config = await db.fetch("SELECT muted_role_id FROM guild_config WHERE guild_id = ?", (ctx.guild.id,))
        
        # Get or create reaction mute role
        mute_role = None
        if config and config[0]:
            mute_role = ctx.guild.get_role(config[0])
        
        if not mute_role:
            # Create the role
            mute_role = await ctx.guild.create_role(
                name="Reaction Muted",
                reason="Created for rmute",
                permissions=discord.Permissions.none()
            )
            # Set up channel restrictions
            for channel in ctx.guild.channels:
                try:
                    await channel.set_permissions(mute_role, add_reactions=False)
                except:
                    pass
            await db.execute(
                "UPDATE guild_config SET muted_role_id = ? WHERE guild_id = ?",
                (mute_role.id, ctx.guild.id)
            )
        
        await user.add_roles(mute_role, reason=f"Reaction muted by {ctx.author}: {reason}")
        await db.close()

        try:
            await user.send(f"You have been **reaction muted** in **{ctx.guild.name}**\nReason: {reason}")
        except:
            pass

        await self.bot.logging.log_mod_action(ctx.guild, "rmute", user, ctx.author, reason)
        await ctx.send(embed=EmbedBuilder.moderation("rmute", user, ctx.author, reason))

    # ==================== RUNRMUTE (Remove Reaction Mute) ====================
    @commands.hybrid_command(name="unrmute", description="Remove reaction mute from a user")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def unrmute(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason provided"):
        db = Database()
        config = await db.fetch("SELECT muted_role_id FROM guild_config WHERE guild_id = ?", (ctx.guild.id,))
        await db.close()
        
        if config and config[0]:
            mute_role = ctx.guild.get_role(config[0])
            if mute_role and mute_role in user.roles:
                await user.remove_roles(mute_role, reason=f"Unmuted by {ctx.author}: {reason}")
        
        await ctx.send(embed=EmbedBuilder.success("Reaction Unmuted", f"{user.mention} can react again."))

    # ==================== IMUTE (Image Mute) ====================
    @commands.hybrid_command(name="imute", description="Mute a user from sending images/attachments")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def imute(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason provided"):
        can_moderate, error_msg = await HierarchyCheck.can_moderate(
            self.bot, ctx.author, user, ctx.guild, "image mute"
        )
        if not can_moderate:
            await ctx.send(embed=EmbedBuilder.error("Hierarchy Error", error_msg), ephemeral=True)
            return

        # Create image mute role
        img_mute_role = discord.utils.get(ctx.guild.roles, name="Image Muted")
        if not img_mute_role:
            img_mute_role = await ctx.guild.create_role(
                name="Image Muted",
                reason="Created for imute",
                permissions=discord.Permissions.none()
            )
            for channel in ctx.guild.channels:
                try:
                    await channel.set_permissions(img_mute_role, attach_files=False, embed_links=False)
                except:
                    pass
        
        await user.add_roles(img_mute_role, reason=f"Image muted by {ctx.author}: {reason}")

        try:
            await user.send(f"You have been **image muted** in **{ctx.guild.name}**\nReason: {reason}")
        except:
            pass

        await self.bot.logging.log_mod_action(ctx.guild, "imute", user, ctx.author, reason)
        await ctx.send(embed=EmbedBuilder.moderation("imute", user, ctx.author, reason))

    # ==================== UNIMUTE ====================
    @commands.hybrid_command(name="unimute", description="Remove image mute from a user")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def unimute(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason provided"):
        img_mute_role = discord.utils.get(ctx.guild.roles, name="Image Muted")
        if img_mute_role and img_mute_role in user.roles:
            await user.remove_roles(img_mute_role, reason=f"Unmuted by {ctx.author}: {reason}")
        
        await ctx.send(embed=EmbedBuilder.success("Image Unmuted", f"{user.mention} can send images again."))

    # ==================== WARN ====================
    @commands.hybrid_command(name="warn", description="Warn a member")
    @commands.has_permissions(manage_messages=True)
    async def warn(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason provided"):
        can_moderate, error_msg = await HierarchyCheck.can_moderate(
            self.bot, ctx.author, user, ctx.guild, "warn"
        )
        if not can_moderate:
            await ctx.send(embed=EmbedBuilder.error("Hierarchy Error", error_msg), ephemeral=True)
            return

        if await has_fake_permission(self.bot, user, ctx.guild, "immune_warn"):
            await ctx.send(embed=EmbedBuilder.error("Immune", f"{user.mention} is immune to warnings."), ephemeral=True)
            return

        db = Database()
        await db.execute(
            "INSERT INTO warnings (guild_id, user_id, moderator_id, reason) VALUES (?, ?, ?, ?)",
            (ctx.guild.id, user.id, ctx.author.id, reason)
        )
        
        warn_count = await db.fetch(
            "SELECT COUNT(*) FROM warnings WHERE guild_id = ? AND user_id = ?",
            (ctx.guild.id, user.id)
        )
        
        thresholds = await db.fetchall(
            "SELECT * FROM warn_thresholds WHERE guild_id = ? ORDER BY warn_count ASC",
            (ctx.guild.id,)
        )
        
        threshold_action = None
        threshold_duration = None
        
        if not thresholds:
            defaults = {3: ("mute", "1h"), 5: ("kick", None), 7: ("ban", None)}
            for count, (action, dur) in defaults.items():
                if warn_count[0] >= count:
                    threshold_action = action
                    threshold_duration = dur
        else:
            for t in thresholds:
                if warn_count[0] >= t[1]:
                    threshold_action = t[2]
                    threshold_duration = t[3]
        
        warn_count_val = warn_count[0]
        await db.close()
        
        try:
            await user.send(f"You received a **warning** in **{ctx.guild.name}**\nReason: {reason}\nTotal warnings: {warn_count_val}")
        except:
            pass

        await self.bot.logging.log_mod_action(ctx.guild, "warn", user, ctx.author, reason)
        
        embed = EmbedBuilder.warning("Warning Issued", f"{user.mention} has been warned.")
        embed.add_field(name="Reason", value=reason)
        embed.add_field(name="Total Warnings", value=str(warn_count_val))
        embed.set_thumbnail(url=user.display_avatar.url)

        if threshold_action:
            try:
                if threshold_action == "mute":
                    seconds = parse_duration(threshold_duration or "1h")
                    until = discord.utils.utcnow() + timedelta(seconds=seconds)
                    await user.timeout(until, reason=f"Auto-mute: {warn_count_val} warnings")
                    embed.add_field(name="Auto-Action", value=f"🔇 Muted for {threshold_duration or '1h'}", inline=False)
                elif threshold_action == "kick":
                    await ctx.guild.kick(user, reason=f"Auto-kick: {warn_count_val} warnings")
                    embed.add_field(name="Auto-Action", value="👢 Kicked", inline=False)
                elif threshold_action == "ban":
                    await ctx.guild.ban(user, reason=f"Auto-ban: {warn_count_val} warnings", delete_message_days=1)
                    embed.add_field(name="Auto-Action", value="🔨 Banned", inline=False)
            except:
                pass

        await ctx.send(embed=embed)

    # ==================== WARNINGS ====================
    @commands.hybrid_command(name="warnings", description="View warnings for a user")
    @commands.has_permissions(manage_messages=True)
    async def warnings(self, ctx: commands.Context, user: discord.Member):
        db = Database()
        warns = await db.fetchall(
            "SELECT id, moderator_id, reason, timestamp FROM warnings WHERE guild_id = ? AND user_id = ? ORDER BY timestamp DESC",
            (ctx.guild.id, user.id)
        )
        await db.close()

        if not warns:
            await ctx.send(embed=EmbedBuilder.info("No Warnings", f"{user.mention} has no warnings."), ephemeral=True)
            return

        pages = paginate_list(warns, 10)
        for page_num, page in enumerate(pages, 1):
            embed = discord.Embed(title=f"⚠️ Warnings for {user.name}", color=Colors.WARNING)
            embed.set_thumbnail(url=user.display_avatar.url)
            
            for warn in page:
                moderator = ctx.guild.get_member(warn[1])
                mod_name = moderator.mention if moderator else f"<@{warn[1]}>"
                ts = datetime.fromisoformat(warn[3]) if isinstance(warn[3], str) else warn[3]
                value = f"**Moderator:** {mod_name}\n**Reason:** {warn[2]}\n**Date:** {format_date(ts)}"
                embed.add_field(name=f"Warning #{warn[0]}", value=value, inline=False)
            
            embed.set_footer(text=f"Page {page_num}/{len(pages)} | Total: {len(warns)}")
            await ctx.send(embed=embed, ephemeral=True)

    # ==================== CLEARWARNS ====================
    @commands.hybrid_command(name="clearwarns", description="Clear all warnings for a user")
    @commands.has_permissions(manage_messages=True)
    async def clearwarns(self, ctx: commands.Context, user: discord.Member):
        db = Database()
        await db.execute("DELETE FROM warnings WHERE guild_id = ? AND user_id = ?", (ctx.guild.id, user.id))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Warnings Cleared", f"All warnings for {user.mention} cleared."))

    # ==================== JAIL ====================
    @commands.hybrid_command(name="jail", description="Jail a member")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def jail(self, ctx: commands.Context, user: discord.Member, duration: str = None, *, reason: str = "No reason provided"):
        can_moderate, error_msg = await HierarchyCheck.can_moderate(
            self.bot, ctx.author, user, ctx.guild, "jail"
        )
        if not can_moderate:
            await ctx.send(embed=EmbedBuilder.error("Hierarchy Error", error_msg), ephemeral=True)
            return

        if await has_fake_permission(self.bot, user, ctx.guild, "bypass_jail"):
            await ctx.send(embed=EmbedBuilder.error("Immune", f"{user.mention} cannot be jailed."), ephemeral=True)
            return

        db = Database()
        # Ensure guild_config row exists
        await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)", (ctx.guild.id,))
        config = await db.fetch("SELECT jail_role_id, jail_channel_id FROM guild_config WHERE guild_id = ?", (ctx.guild.id,))
        
        if not config or not config[0]:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Jail Not Set Up", "Use `,,modsetup` to set up all moderation systems automatically!"), ephemeral=True)
            return

        jail_role = ctx.guild.get_role(config[0])
        if not jail_role:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Role Missing", "Use `,,modsetup` to recreate the jail system."), ephemeral=True)
            return

        await user.add_roles(jail_role, reason=f"Jailed by {ctx.author}: {reason}")
        
        release_at = None
        dur_formatted = "Permanent"
        if duration:
            seconds = parse_duration(duration)
            if seconds:
                release_at = (datetime.utcnow() + timedelta(seconds=seconds)).isoformat()
                dur_formatted = format_duration(seconds)

        await db.execute(
            "INSERT INTO jailed_users (guild_id, user_id, moderator_id, reason, release_at, jail_role_id) VALUES (?, ?, ?, ?, ?, ?)",
            (ctx.guild.id, user.id, ctx.author.id, reason, release_at, jail_role.id)
        )
        await db.close()

        try:
            await user.send(f"You have been **jailed** in **{ctx.guild.name}**\nDuration: {dur_formatted}\nReason: {reason}")
        except:
            pass

        await self.bot.logging.log_mod_action(ctx.guild, "jail", user, ctx.author, reason, dur_formatted)
        await ctx.send(embed=EmbedBuilder.moderation("jail", user, ctx.author, reason, dur_formatted))

    # ==================== UNJAIL ====================
    @commands.hybrid_command(name="unjail", description="Release a jailed member")
    @commands.has_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def unjail(self, ctx: commands.Context, user: discord.Member, *, reason: str = "No reason provided"):
        db = Database()
        config = await db.fetch("SELECT jail_role_id FROM guild_config WHERE guild_id = ?", (ctx.guild.id,))
        
        if config and config[0]:
            jail_role = ctx.guild.get_role(config[0])
            if jail_role and jail_role in user.roles:
                await user.remove_roles(jail_role, reason=f"Unjailed by {ctx.author}: {reason}")

        await db.execute("DELETE FROM jailed_users WHERE guild_id = ? AND user_id = ?", (ctx.guild.id, user.id))
        await db.close()

        await self.bot.logging.log_mod_action(ctx.guild, "unjail", user, ctx.author, reason)
        await ctx.send(embed=EmbedBuilder.success("Unjailed", f"{user.mention} released from jail."))

    # ==================== MODSETUP (NOW WORKS 100%) ====================
    @commands.hybrid_command(name="modsetup", description="Automatically set up all moderation systems")
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(administrator=True)
    async def modsetup(self, ctx: commands.Context):
        """Creates jail/rmute/imute roles & channels if they don't exist and ensures database row."""
        await ctx.defer(ephemeral=True)

        embed = discord.Embed(title="🛡️ Mod Setup in Progress...", color=Colors.MODERATION)
        msg = await ctx.send(embed=embed)
        results = []
        db = Database()

        # Ensure guild_config row exists
        await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)", (ctx.guild.id,))

        # 1. Jail system
        jail_role = discord.utils.get(ctx.guild.roles, name="Jailed")
        if not jail_role:
            try:
                jail_role = await ctx.guild.create_role(name="Jailed", reason="Mod setup")
                results.append("✅ Created Jailed role")
            except:
                results.append("❌ Failed to create Jailed role")
        else:
            results.append("ℹ️ Jailed role already exists")

        jail_channel = discord.utils.get(ctx.guild.text_channels, name="jail")
        if not jail_channel:
            try:
                overwrites = {
                    ctx.guild.default_role: discord.PermissionOverwrite(read_messages=False),
                    jail_role: discord.PermissionOverwrite(read_messages=True, send_messages=True) if jail_role else None,
                    ctx.guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
                }
                jail_channel = await ctx.guild.create_text_channel("jail", overwrites=overwrites, reason="Mod setup")
                results.append("✅ Created #jail channel")
            except:
                results.append("❌ Failed to create jail channel")
        else:
            results.append("ℹ️ #jail channel already exists")

        if jail_role:
            count = 0
            for channel in ctx.guild.channels:
                if channel != jail_channel:
                    try:
                        await channel.set_permissions(jail_role, send_messages=False, speak=False)
                        count += 1
                    except:
                        pass
            results.append(f"✅ Jail permissions set on {count} channels")

        # 2. Reaction Mute role
        rmute_role = discord.utils.get(ctx.guild.roles, name="Reaction Muted")
        if not rmute_role:
            try:
                rmute_role = await ctx.guild.create_role(name="Reaction Muted", reason="Mod setup")
                for channel in ctx.guild.channels:
                    try:
                        await channel.set_permissions(rmute_role, add_reactions=False)
                    except:
                        pass
                results.append("✅ Created Reaction Muted role")
            except:
                results.append("❌ Failed to create Reaction Muted role")
        else:
            results.append("ℹ️ Reaction Muted role already exists")

        # 3. Image Mute role
        imute_role = discord.utils.get(ctx.guild.roles, name="Image Muted")
        if not imute_role:
            try:
                imute_role = await ctx.guild.create_role(name="Image Muted", reason="Mod setup")
                for channel in ctx.guild.channels:
                    try:
                        await channel.set_permissions(imute_role, attach_files=False, embed_links=False)
                    except:
                        pass
                results.append("✅ Created Image Muted role")
            except:
                results.append("❌ Failed to create Image Muted role")
        else:
            results.append("ℹ️ Image Muted role already exists")

        # Save everything into guild_config
        await db.execute(
            """INSERT OR REPLACE INTO guild_config 
               (guild_id, jail_role_id, jail_channel_id, muted_role_id) 
               VALUES (?, ?, ?, ?)""",
            (ctx.guild.id,
             jail_role.id if jail_role else None,
             jail_channel.id if jail_channel else None,
             rmute_role.id if rmute_role else None)
        )
        await db.close()

        final_embed = EmbedBuilder.success("🛡️ Mod Setup Complete!",
            "\n".join(results) + "\n\n"
            "**Commands ready:**\n"
            "• `,,jail @user` / `,,unjail @user`\n"
            "• `,,rmute @user` / `,,unrmute @user`\n"
            "• `,,imute @user` / `,,unimute @user`\n"
            "• `,,timeout @user 1h` / `,,mute @user`\n"
            "• `,,ban`, `,,kick`, `,,warn` + more!"
        )
        await msg.edit(embed=final_embed)

    # ==================== MODLOGS ====================
    @commands.hybrid_command(name="modlogs", description="View moderation history")
    @commands.has_permissions(manage_messages=True)
    async def modlogs(self, ctx: commands.Context, user: discord.Member):
        db = Database()
        logs = await db.fetchall(
            "SELECT action, moderator_id, reason, duration, timestamp FROM modlogs WHERE guild_id = ? AND user_id = ? ORDER BY timestamp DESC LIMIT 20",
            (ctx.guild.id, user.id)
        )
        await db.close()

        if not logs:
            await ctx.send(embed=EmbedBuilder.info("No Modlogs", f"No history for {user.mention}."), ephemeral=True)
            return

        embed = discord.Embed(title=f"📋 Modlogs: {user.name}", color=Colors.MODERATION)
        embed.set_thumbnail(url=user.display_avatar.url)

        for log in logs:
            mod = ctx.guild.get_member(log[1])
            mod_name = mod.mention if mod else f"<@{log[1]}>"
            emoji = {"ban": "🔨", "kick": "👢", "mute": "🔇", "timeout": "🔇", "warn": "⚠️", "jail": "🔒", "hardban": "☠️", "rmute": "🔇", "imute": "🖼️"}.get(log[0], "📋")
            value = f"{emoji} **{log[0].upper()}**\nBy: {mod_name}\nReason: {log[2] or 'N/A'}"
            if log[3]:
                value += f"\nDuration: {log[3]}"
            ts = datetime.fromisoformat(log[4]) if isinstance(log[4], str) else log[4]
            value += f"\n{format_date(ts)}"
            embed.add_field(name="Action", value=value, inline=True)

        await ctx.send(embed=embed, ephemeral=True)

    # ==================== MODLOG CHANNEL ====================
    @commands.hybrid_command(name="modlogschannel", description="Set the modlog channel")
    @commands.has_permissions(administrator=True)
    async def modlogschannel(self, ctx: commands.Context, channel: discord.TextChannel):
        db = Database()
        await db.execute("UPDATE guild_config SET modlog_channel = ? WHERE guild_id = ?", (channel.id, ctx.guild.id))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Modlog Set", f"Logs → {channel.mention}"))

    # ==================== PURGE ====================
    @commands.hybrid_command(name="purge", description="Purge messages with filters")
    @commands.has_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True)
    async def purge(self, ctx: commands.Context, amount: int, user: discord.Member = None, *, contains: str = None):
        if amount < 1 or amount > 500:
            await ctx.send(embed=EmbedBuilder.error("Invalid", "Amount: 1-500."), ephemeral=True)
            return

        await ctx.defer(ephemeral=True)
        deleted_count = 0
        
        def check(msg):
            if user and msg.author.id != user.id:
                return False
            if contains and contains.lower() not in msg.content.lower():
                return False
            return True

        try:
            while amount > 0:
                chunk = min(amount, 100)
                deleted = await ctx.channel.purge(limit=chunk, check=check, bulk=True)
                deleted_count += len(deleted)
                amount -= chunk
                if len(deleted) < chunk:
                    break
            
            await ctx.send(embed=EmbedBuilder.success("Purged", f"Deleted **{deleted_count}** messages."), delete_after=5)
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Failed", str(e)[:1000]), ephemeral=True)

    # ==================== SLOWMODE ====================
    @commands.hybrid_command(name="slowmode", description="Set channel slowmode")
    @commands.has_permissions(manage_channels=True)
    async def slowmode(self, ctx: commands.Context, seconds: int, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        await target.edit(slowmode_delay=seconds)
        msg = f"Slowmode **{seconds}s** in {target.mention}" if seconds else f"Slowmode **off** in {target.mention}"
        await ctx.send(embed=EmbedBuilder.success("Slowmode", msg))

    # ==================== LOCK / UNLOCK ====================
    @commands.hybrid_command(name="lock", description="Lock a channel")
    @commands.has_permissions(manage_channels=True)
    async def lock(self, ctx: commands.Context, channel: discord.TextChannel = None, *, reason: str = "No reason"):
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, send_messages=False, reason=f"Locked by {ctx.author}: {reason}")
        await ctx.send(embed=EmbedBuilder.warning("Locked", f"{target.mention} locked.\nReason: {reason}"))

    @commands.hybrid_command(name="unlock", description="Unlock a channel")
    @commands.has_permissions(manage_channels=True)
    async def unlock(self, ctx: commands.Context, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, send_messages=None, reason=f"Unlocked by {ctx.author}")
        await ctx.send(embed=EmbedBuilder.success("Unlocked", f"{target.mention} unlocked."))

    # ==================== NUKE ====================
    @commands.hybrid_command(name="nuke", description="Clone and delete a channel")
    @commands.has_permissions(manage_channels=True)
    @commands.bot_has_permissions(manage_channels=True)
    async def nuke(self, ctx: commands.Context, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        await ctx.send(embed=EmbedBuilder.warning("Nuke", f"Nuking {target.mention}..."), delete_after=3)
        
        new_channel = await target.clone(reason=f"Nuked by {ctx.author}")
        await new_channel.edit(position=target.position)
        await target.delete(reason=f"Nuked by {ctx.author}")
        
        await new_channel.send(embed=EmbedBuilder.success("💥 Nuked!", f"Channel nuked by {ctx.author.mention}"))

    # ==================== SNIPE ====================
    @commands.hybrid_command(name="snipe", description="Snipe the last deleted message in this channel")
    async def snipe(self, ctx: commands.Context, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        
        if target.id not in snipe_cache:
            await ctx.send(embed=EmbedBuilder.error("Nothing to Snipe", "No recently deleted messages in this channel."), ephemeral=True)
            return
        
        sniped = snipe_cache[target.id]
        
        embed = discord.Embed(
            description=sniped["content"] or "*No text content*",
            color=Colors.INFO,
            timestamp=sniped["timestamp"]
        )
        embed.set_author(name=f"💬 {sniped['author'].display_name}", icon_url=sniped['author'].display_avatar.url)
        embed.set_footer(text=f"Sniped by {ctx.author.display_name}")
        
        if sniped["attachments"]:
            embed.add_field(name="Attachments", value="\n".join(sniped["attachments"][:5]), inline=False)
            if sniped["attachments"]:
                embed.set_image(url=sniped["attachments"][0])
        
        await ctx.send(embed=embed)

    # ==================== CLEARSNIPE ====================
    @commands.hybrid_command(name="clearsnipe", description="Clear the snipe cache for a channel")
    @commands.has_permissions(manage_messages=True)
    async def clearsnipe(self, ctx: commands.Context, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        
        if target.id in snipe_cache:
            del snipe_cache[target.id]
            await ctx.send(embed=EmbedBuilder.success("Snipes Cleared", f"Snipe cache cleared for {target.mention}"), ephemeral=True)
        else:
            await ctx.send(embed=EmbedBuilder.info("Already Clear", "No snipes to clear."), ephemeral=True)

    # ==================== WARNCONFIG ====================
    @commands.hybrid_command(name="warnconfig", description="Configure warning thresholds")
    @commands.has_permissions(administrator=True)
    async def warnconfig(self, ctx: commands.Context, warn_count: int, action: str, duration: str = "1h"):
        valid = ["mute", "kick", "ban", "none"]
        if action.lower() not in valid:
            await ctx.send(embed=EmbedBuilder.error("Invalid", "Action: mute, kick, ban, none"), ephemeral=True)
            return

        db = Database()
        if action.lower() == "none":
            await db.execute("DELETE FROM warn_thresholds WHERE guild_id = ? AND warn_count = ?", (ctx.guild.id, warn_count))
        else:
            await db.execute(
                "INSERT OR REPLACE INTO warn_thresholds (guild_id, warn_count, action, duration) VALUES (?, ?, ?, ?)",
                (ctx.guild.id, warn_count, action.lower(), duration)
            )
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Threshold Set", f"**{warn_count}** warns → **{action}**"))

    # ==================== HARDBAN LIST ====================
    @commands.hybrid_command(name="hardbanlist", description="List all hardbanned users")
    @commands.has_permissions(ban_members=True)
    async def hardbanlist(self, ctx: commands.Context):
        db = Database()
        bans = await db.fetchall("SELECT user_id, reason, moderator_id, timestamp FROM hardbans WHERE guild_id = ?", (ctx.guild.id,))
        await db.close()

        if not bans:
            await ctx.send(embed=EmbedBuilder.info("Empty", "No hardbanned users."), ephemeral=True)
            return

        embed = discord.Embed(title="☠️ Hardbanned Users", color=Colors.ERROR)
        for ban in bans[:25]:
            user = await self.bot.fetch_user(ban[0]) if ban[0] else None
            name = str(user) if user else f"Unknown ({ban[0]})"
            embed.add_field(name=name, value=f"Reason: {ban[1]}\nBy: <@{ban[2]}>", inline=True)
        embed.set_footer(text=f"Total: {len(bans)}")
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="hardbanremove", description="Remove a hardban")
    @commands.has_permissions(ban_members=True)
    async def hardbanremove(self, ctx: commands.Context, user_id: str):
        db = Database()
        await db.execute("DELETE FROM hardbans WHERE guild_id = ? AND user_id = ?", (ctx.guild.id, int(user_id)))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Removed", f"Hardban removed for ID `{user_id}`."), ephemeral=True)

    # ==================== BOT CUSTOMIZATION ====================
    @commands.hybrid_command(name="botname", description="Change the bot's username", with_app_command=False)
    @commands.is_owner()
    async def botname(self, ctx: commands.Context, *, name: str):
        try:
            await self.bot.user.edit(username=name)
            await ctx.send(embed=EmbedBuilder.success("Username Changed", f"Bot is now **{name}**"))
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Failed", str(e)[:1000]), ephemeral=True)

    @commands.hybrid_command(name="botavatar", description="Change the bot's avatar", with_app_command=False)
    @commands.is_owner()
    async def botavatar(self, ctx: commands.Context, url: str = None):
        if not url and ctx.message.attachments:
            url = ctx.message.attachments[0].url
        if not url:
            await ctx.send(embed=EmbedBuilder.error("No Image", "Provide a URL or attach an image."), ephemeral=True)
            return
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.get(url) as resp:
                    if resp.status == 200:
                        avatar_bytes = await resp.read()
                        await self.bot.user.edit(avatar=avatar_bytes)
                        await ctx.send(embed=EmbedBuilder.success("Avatar Changed", "Bot avatar updated!"))
                    else:
                        await ctx.send(embed=EmbedBuilder.error("Failed", "Couldn't download image."), ephemeral=True)
        except Exception as e:
            await ctx.send(embed=EmbedBuilder.error("Failed", str(e)[:1000]), ephemeral=True)

    @commands.hybrid_command(name="botstatus", description="Change the bot's status", with_app_command=False)
    @commands.is_owner()
    async def botstatus(self, ctx: commands.Context, status_type: str, *, text: str):
        types = {
            "playing": discord.ActivityType.playing,
            "watching": discord.ActivityType.watching,
            "listening": discord.ActivityType.listening,
            "streaming": discord.ActivityType.streaming,
            "competing": discord.ActivityType.competing,
        }
        if status_type.lower() not in types:
            await ctx.send(embed=EmbedBuilder.error("Invalid Type", "Types: playing, watching, listening, streaming, competing"), ephemeral=True)
            return
        activity = discord.Activity(type=types[status_type.lower()], name=text)
        await self.bot.change_presence(activity=activity)
        await ctx.send(embed=EmbedBuilder.success("Status Updated", f"**{status_type}** {text}"))

async def setup(bot):
    await bot.add_cog(Moderation(bot))