import discord
from discord.ext import commands
from systems.database import Database
from utils.formatters import parse_duration, format_duration
from utils.checks import has_fake_permission
from config import Colors
from datetime import datetime, timedelta
import asyncio

class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.jail_check = bot.loop.create_task(self.check_jail_releases())

    async def cog_unload(self):
        self.jail_check.cancel()

    async def check_jail_releases(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                rows = await db.fetchall("SELECT * FROM jailed_users WHERE release_at IS NOT NULL AND release_at <= ?", (datetime.utcnow().isoformat(),))
                for r in rows:
                    guild = self.bot.get_guild(r[1])
                    if guild:
                        member = guild.get_member(r[2])
                        jail_role = guild.get_role(r[6])
                        if member and jail_role:
                            try:
                                await member.remove_roles(jail_role, reason="Jail sentence expired")
                                saved_roles = await db.fetchall("SELECT role_id FROM jailed_roles WHERE user_id=? AND guild_id=?", (member.id, guild.id))
                                for role_data in saved_roles:
                                    role = guild.get_role(role_data['role_id'])
                                    if role and role not in member.roles:
                                        try:
                                            await member.add_roles(role)
                                        except:
                                            pass
                                await db.execute("DELETE FROM jailed_roles WHERE user_id=? AND guild_id=?", (member.id, guild.id))
                            except:
                                pass
                    await db.execute("DELETE FROM jailed_users WHERE id=?", (r[0],))
                await db.close()
            except:
                pass
            await asyncio.sleep(30)

    @commands.Cog.listener()
    async def on_message_delete(self, message):
        if message.author.bot or not message.guild: 
            return
        cache = self.bot.snipe_cache
        if message.channel.id not in cache:
            cache[message.channel.id] = []
        cache[message.channel.id].insert(0, {
            "author": message.author, 
            "content": message.content, 
            "attachments": [att.url for att in message.attachments], 
            "timestamp": datetime.utcnow()
        })
        if len(cache[message.channel.id]) > 20:
            cache[message.channel.id].pop()

    @commands.Cog.listener()
    async def on_message_edit(self, before, after):
        if before.author.bot or not before.guild or before.content == after.content:
            return
        cache = self.bot.esnipe_cache
        if after.channel.id not in cache:
            cache[after.channel.id] = []
        cache[after.channel.id].insert(0, {
            "author": before.author, 
            "before": before.content, 
            "after": after.content, 
            "timestamp": datetime.utcnow()
        })
        if len(cache[after.channel.id]) > 20:
            cache[after.channel.id].pop()

    async def _check(self, ctx, user, action, immune=None):
        if user.id == ctx.author.id:
            await ctx.send(f"You cannot {action} yourself.", ephemeral=True)
            return False
        if immune and await has_fake_permission(self.bot, user, ctx.guild, immune):
            await ctx.send(f"{user.mention} is immune to {action}.", ephemeral=True)
            return False
        return True

    # ========== JAIL SYSTEM ==========
    
    @commands.hybrid_command(name="modsetup")
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(administrator=True)
    async def modsetup(self, ctx):
        loading = await ctx.send("🍃 **Setting up moderation system...**\n\n⏳ This may take 10-30 seconds...")
        
        results = []
        errors = []
        start = datetime.utcnow()
        
        db = Database()
        await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)", (ctx.guild.id,))
        
        # Create Reaction Muted role
        rmute = discord.utils.get(ctx.guild.roles, name="Reaction Muted")
        if not rmute:
            try:
                rmute = await ctx.guild.create_role(name="Reaction Muted", reason="Mod setup")
                for ch in ctx.guild.channels:
                    try:
                        await ch.set_permissions(rmute, send_messages=False, add_reactions=False)
                    except:
                        pass
                results.append("✅ Reaction Muted role created")
            except Exception as e:
                errors.append(f"❌ Reaction Muted: {e}")
        else:
            results.append("✅ Reaction Muted role exists")
        
        # Create Image Muted role
        imute = discord.utils.get(ctx.guild.roles, name="Image Muted")
        if not imute:
            try:
                imute = await ctx.guild.create_role(name="Image Muted", reason="Mod setup")
                for ch in ctx.guild.channels:
                    try:
                        await ch.set_permissions(imute, attach_files=False, embed_links=False)
                    except:
                        pass
                results.append("✅ Image Muted role created")
            except Exception as e:
                errors.append(f"❌ Image Muted: {e}")
        else:
            results.append("✅ Image Muted role exists")
        
        # Create Jail role
        jail_role = discord.utils.get(ctx.guild.roles, name="Jailed")
        if not jail_role:
            try:
                jail_role = await ctx.guild.create_role(name="Jailed", color=discord.Color.dark_red(), reason="Mod setup")
                results.append("✅ Jail role created")
            except Exception as e:
                errors.append(f"❌ Jail role: {e}")
        else:
            results.append("✅ Jail role exists")
        
        # Create Jail channel
        jail_ch = discord.utils.get(ctx.guild.text_channels, name="jail")
        if not jail_ch:
            try:
                overwrites = {
                    ctx.guild.default_role: discord.PermissionOverwrite(read_messages=False, send_messages=False, view_channel=False),
                    jail_role: discord.PermissionOverwrite(read_messages=True, send_messages=True, view_channel=True)
                }
                jail_ch = await ctx.guild.create_text_channel("jail", overwrites=overwrites, reason="Mod setup", topic="🍃 Jail channel - only jailed users can speak here")
                results.append("✅ Jail channel created")
            except Exception as e:
                errors.append(f"❌ Jail channel: {e}")
        else:
            results.append("✅ Jail channel exists")
        
        # Apply jail role restrictions
        if jail_role and jail_ch:
            count = 0
            for ch in ctx.guild.channels:
                if ch.id != jail_ch.id:
                    try:
                        await ch.set_permissions(jail_role, send_messages=False, read_messages=False, view_channel=False)
                        count += 1
                    except:
                        pass
            results.append(f"   → Restricted jail role in {count} channels")
        
        # Save to database
        await db.execute("""
            UPDATE guild_config SET 
                muted_role_id = ?,
                image_muted_role_id = ?,
                jail_role_id = ?,
                jail_channel_id = ?
            WHERE guild_id = ?
        """, (rmute.id if rmute else None, imute.id if imute else None, jail_role.id if jail_role else None, jail_ch.id if jail_ch else None, ctx.guild.id))
        
        await db.close()
        
        elapsed = (datetime.utcnow() - start).total_seconds()
        
        embed = discord.Embed(title="🍃 Moderation Setup Complete", color=Colors.SUCCESS, timestamp=datetime.utcnow())
        embed.description = f"Setup completed in **{elapsed:.1f} seconds**"
        embed.add_field(name="✅ Success", value="\n".join(results[:10]), inline=False)
        if errors:
            embed.add_field(name="⚠️ Errors", value="\n".join(errors), inline=False)
        
        await loading.edit(content=None, embed=embed)

    @commands.hybrid_command(name="jail")
    @commands.has_permissions(manage_roles=True)
    async def jail(self, ctx, user: discord.Member, duration: str = None, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "jail"):
            return
        
        db = Database()
        config = await db.fetch("SELECT jail_role_id, jail_channel_id, strip_roles_on_jail FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        
        if not config or not config['jail_role_id']:
            await db.close()
            return await ctx.send("Jail not set up. Run `,,modsetup` first.", ephemeral=True)
        
        jail_role = ctx.guild.get_role(config['jail_role_id'])
        jail_channel = ctx.guild.get_channel(config['jail_channel_id']) if config['jail_channel_id'] else None
        
        if not jail_role:
            await db.close()
            return await ctx.send("Jail role missing. Run `,,modsetup`.", ephemeral=True)
        
        if jail_role in user.roles:
            await db.close()
            return await ctx.send(f"{user.mention} is already jailed.", ephemeral=True)
        
        # Strip roles if enabled
        if config.get('strip_roles_on_jail'):
            for role in user.roles.copy():
                if role.name != "@everyone" and not role.managed and role.id != jail_role.id:
                    await db.execute("INSERT OR IGNORE INTO jailed_roles (user_id, guild_id, role_id) VALUES (?,?,?)", (user.id, ctx.guild.id, role.id))
                    try:
                        await user.remove_roles(role, reason="Jailed - stripping roles")
                    except:
                        pass
        
        await user.add_roles(jail_role, reason=f"Jailed by {ctx.author}: {reason}")
        
        release = None
        dur_str = "Permanent"
        if duration:
            secs = parse_duration(duration)
            if secs:
                release = (datetime.utcnow() + timedelta(seconds=secs)).isoformat()
                dur_str = format_duration(secs)
        
        await db.execute("""
            INSERT INTO jailed_users (guild_id, user_id, moderator_id, reason, release_at, jail_role_id, jail_channel_id) 
            VALUES (?,?,?,?,?,?,?)
        """, (ctx.guild.id, user.id, ctx.author.id, reason, release, jail_role.id, jail_channel.id if jail_channel else None))
        await db.close()
        
        if user.voice and user.voice.channel:
            try:
                await user.move_to(None)
            except:
                pass
        
        try:
            await user.send(f"You have been jailed in {ctx.guild.name}. Duration: {dur_str}. Reason: {reason}")
        except:
            pass
        
        await ctx.send(f"🍃 Jailed {user.mention}. Duration: {dur_str}.")

    @commands.hybrid_command(name="unjail")
    @commands.has_permissions(manage_roles=True)
    async def unjail(self, ctx, user: discord.Member):
        db = Database()
        config = await db.fetch("SELECT jail_role_id, strip_roles_on_jail FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        
        if not config or not config['jail_role_id']:
            await db.close()
            return await ctx.send("Jail not set up.", ephemeral=True)
        
        jail_role = ctx.guild.get_role(config['jail_role_id'])
        if not jail_role:
            await db.close()
            return await ctx.send("Jail role not found.", ephemeral=True)
        
        if jail_role not in user.roles:
            await db.close()
            return await ctx.send(f"{user.mention} is not jailed.", ephemeral=True)
        
        await user.remove_roles(jail_role, reason=f"Unjailed by {ctx.author}")
        
        if config.get('strip_roles_on_jail'):
            saved = await db.fetchall("SELECT role_id FROM jailed_roles WHERE user_id=? AND guild_id=?", (user.id, ctx.guild.id))
            for role_data in saved:
                role = ctx.guild.get_role(role_data['role_id'])
                if role and role not in user.roles:
                    try:
                        await user.add_roles(role, reason="Restored after jail")
                    except:
                        pass
            await db.execute("DELETE FROM jailed_roles WHERE user_id=? AND guild_id=?", (user.id, ctx.guild.id))
        
        await db.execute("DELETE FROM jailed_users WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        await db.close()
        
        await ctx.send(f"🍃 Unjailed {user.mention}.")

    @commands.hybrid_command(name="jailtoggle")
    @commands.has_permissions(administrator=True)
    async def jailtoggle(self, ctx):
        db = Database()
        config = await db.fetch("SELECT strip_roles_on_jail FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        current = config['strip_roles_on_jail'] if config else False
        new = not current
        await db.execute("UPDATE guild_config SET strip_roles_on_jail=? WHERE guild_id=?", (1 if new else 0, ctx.guild.id))
        await db.close()
        await ctx.send(f"🍃 Jail role stripping: {'ON' if new else 'OFF'}. When ON, jailed users lose all roles.", ephemeral=True)

    # ========== MUTE COMMANDS ==========
    
    @commands.hybrid_command(name="rmute")
    @commands.has_permissions(manage_roles=True)
    async def rmute(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "reaction mute"):
            return
        db = Database()
        config = await db.fetch("SELECT muted_role_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not config or not config['muted_role_id']:
            return await ctx.send("Run `,,modsetup` first.", ephemeral=True)
        
        role = ctx.guild.get_role(config['muted_role_id'])
        if not role:
            return await ctx.send("Mute role missing. Run `,,modsetup`.", ephemeral=True)
        
        if role in user.roles:
            return await ctx.send(f"{user.mention} is already muted.", ephemeral=True)
        
        await user.add_roles(role, reason=f"Reaction muted by {ctx.author}: {reason}")
        await ctx.send(f"🍃 Reaction muted {user.mention}.")

    @commands.hybrid_command(name="unrmute")
    @commands.has_permissions(manage_roles=True)
    async def unrmute(self, ctx, user: discord.Member):
        db = Database()
        config = await db.fetch("SELECT muted_role_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not config or not config['muted_role_id']:
            return await ctx.send("Run `,,modsetup` first.", ephemeral=True)
        
        role = ctx.guild.get_role(config['muted_role_id'])
        if not role:
            return await ctx.send("Mute role missing.", ephemeral=True)
        
        if role not in user.roles:
            return await ctx.send(f"{user.mention} is not muted.", ephemeral=True)
        
        await user.remove_roles(role, reason=f"Unmuted by {ctx.author}")
        await ctx.send(f"🍃 Unmuted {user.mention}.")

    @commands.hybrid_command(name="imute")
    @commands.has_permissions(manage_roles=True)
    async def imute(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "image mute"):
            return
        db = Database()
        config = await db.fetch("SELECT image_muted_role_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not config or not config['image_muted_role_id']:
            return await ctx.send("Run `,,modsetup` first.", ephemeral=True)
        
        role = ctx.guild.get_role(config['image_muted_role_id'])
        if not role:
            return await ctx.send("Image mute role missing. Run `,,modsetup`.", ephemeral=True)
        
        if role in user.roles:
            return await ctx.send(f"{user.mention} is already image muted.", ephemeral=True)
        
        await user.add_roles(role, reason=f"Image muted by {ctx.author}: {reason}")
        await ctx.send(f"🍃 Image muted {user.mention}.")

    @commands.hybrid_command(name="unimute")
    @commands.has_permissions(manage_roles=True)
    async def unimute(self, ctx, user: discord.Member):
        db = Database()
        config = await db.fetch("SELECT image_muted_role_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not config or not config['image_muted_role_id']:
            return await ctx.send("Run `,,modsetup` first.", ephemeral=True)
        
        role = ctx.guild.get_role(config['image_muted_role_id'])
        if not role:
            return await ctx.send("Image mute role missing.", ephemeral=True)
        
        if role not in user.roles:
            return await ctx.send(f"{user.mention} is not image muted.", ephemeral=True)
        
        await user.remove_roles(role, reason=f"Unmuted by {ctx.author}")
        await ctx.send(f"🍃 Image unmuted {user.mention}.")

    # ========== BAN/KICK COMMANDS ==========
    
    @commands.hybrid_command(name="ban")
    @commands.has_permissions(ban_members=True)
    async def ban(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "ban"):
            return
        await ctx.guild.ban(user, reason=f"{ctx.author}: {reason}")
        await ctx.send(f"🍃 Banned {user.mention}.")

    @commands.hybrid_command(name="softban")
    @commands.has_permissions(ban_members=True)
    async def softban(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        """Bans and immediately unbans a user, clearing their messages"""
        if not await self._check(ctx, user, "softban"):
            return
        await ctx.guild.ban(user, reason=f"{ctx.author}: {reason}", delete_message_days=7)
        await ctx.guild.unban(user, reason=f"Softban completed by {ctx.author}")
        await ctx.send(f"🍃 Softbanned {user.mention} (banned then unbanned - messages cleared).")

    @commands.hybrid_command(name="hardban")
    @commands.has_permissions(administrator=True)
    async def hardban(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        """Permanently bans a user and stores their ID to prevent rejoining"""
        if not await self._check(ctx, user, "hardban"):
            return
        
        db = Database()
        await db.execute("INSERT OR REPLACE INTO hardbans (user_id, guild_id, reason, moderator_id) VALUES (?,?,?,?)", 
                        (user.id, ctx.guild.id, reason, ctx.author.id))
        await db.close()
        
        await ctx.guild.ban(user, reason=f"Hardbanned by {ctx.author}: {reason}", delete_message_days=7)
        await ctx.send(f"🍃 Hardbanned {user.mention}. They cannot rejoin.")

    @commands.hybrid_command(name="unhardban")
    @commands.has_permissions(administrator=True)
    async def unhardban(self, ctx, user_id: int):
        """Remove a hardban, allowing the user to rejoin"""
        db = Database()
        hardban = await db.fetch("SELECT * FROM hardbans WHERE user_id=? AND guild_id=?", (user_id, ctx.guild.id))
        
        if not hardban:
            await db.close()
            return await ctx.send(f"User ID {user_id} is not hardbanned.", ephemeral=True)
        
        await db.execute("DELETE FROM hardbans WHERE user_id=? AND guild_id=?", (user_id, ctx.guild.id))
        await db.close()
        
        await ctx.send(f"🍃 Hardban removed for user ID {user_id}. They may now rejoin if unbanned from Discord.")

    @commands.hybrid_command(name="kick")
    @commands.has_permissions(kick_members=True)
    async def kick(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "kick"):
            return
        await ctx.guild.kick(user, reason=f"{ctx.author}: {reason}")
        await ctx.send(f"🍃 Kicked {user.mention}.")

    # ========== TIMEOUT COMMANDS ==========
    
    @commands.hybrid_command(name="timeout")
    @commands.has_permissions(moderate_members=True)
    async def timeout(self, ctx, user: discord.Member, duration: str = "1h", *, reason: str = "No reason"):
        if not await self._check(ctx, user, "timeout"):
            return
        secs = parse_duration(duration)
        if not secs:
            return await ctx.send("Invalid duration. Use: 30m, 1h, 2d", ephemeral=True)
        await user.timeout(discord.utils.utcnow() + timedelta(seconds=secs), reason=f"{ctx.author}: {reason}")
        await ctx.send(f"🍃 Timed out {user.mention} for {format_duration(secs)}.")

    @commands.hybrid_command(name="unmute")
    @commands.has_permissions(moderate_members=True)
    async def unmute(self, ctx, user: discord.Member):
        """Remove timeout from a user"""
        if user.timed_out_until:
            await user.timeout(None, reason=f"Unmuted by {ctx.author}")
            await ctx.send(f"🍃 Unmuted {user.mention}.")
        else:
            await ctx.send(f"{user.mention} is not timed out.", ephemeral=True)

    # ========== WARN COMMANDS ==========
    
    @commands.hybrid_command(name="warn")
    @commands.has_permissions(manage_messages=True)
    async def warn(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "warn"):
            return
        db = Database()
        await db.execute("INSERT INTO warnings (guild_id, user_id, moderator_id, reason) VALUES (?,?,?,?)", (ctx.guild.id, user.id, ctx.author.id, reason))
        count = await db.fetch("SELECT COUNT(*) FROM warnings WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        await db.close()
        await ctx.send(f"🍃 Warned {user.mention}. Total warns: {count[0]}")

    @commands.hybrid_command(name="warnings")
    @commands.has_permissions(manage_messages=True)
    async def warnings(self, ctx, user: discord.Member):
        """Show warnings for a user"""
        db = Database()
        rows = await db.fetchall("SELECT reason, moderator_id, timestamp FROM warnings WHERE guild_id=? AND user_id=? ORDER BY timestamp DESC", (ctx.guild.id, user.id))
        await db.close()
        
        if not rows:
            return await ctx.send(f"{user.mention} has no warnings.", ephemeral=True)
        
        warn_list = [f"{i+1}. {row['reason']} - <@{row['moderator_id']}> ({row['timestamp'][:10]})" for i, row in enumerate(rows[:10])]
        embed = discord.Embed(title=f"Warnings for {user.display_name}", description="\n".join(warn_list), color=Colors.WARNING)
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="clearwarns")
    @commands.has_permissions(manage_messages=True)
    async def clearwarns(self, ctx, user: discord.Member):
        db = Database()
        await db.execute("DELETE FROM warnings WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        await db.close()
        await ctx.send(f"🍃 Warnings cleared for {user.mention}.")

    # ========== CHANNEL MANAGEMENT ==========
    
    @commands.hybrid_command(name="lock")
    @commands.has_permissions(manage_channels=True)
    async def lock(self, ctx, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, send_messages=False)
        await ctx.send(f"🍃 Locked {target.mention}.")

    @commands.hybrid_command(name="unlock")
    @commands.has_permissions(manage_channels=True)
    async def unlock(self, ctx, channel: discord.TextChannel = None):
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, send_messages=None)
        await ctx.send(f"🍃 Unlocked {target.mention}.")

    @commands.hybrid_command(name="purge")
    @commands.has_permissions(manage_messages=True)
    async def purge(self, ctx, amount: int):
        if amount < 1 or amount > 500:
            return await ctx.send("1-500.", ephemeral=True)
        deleted = await ctx.channel.purge(limit=amount)
        await ctx.send(f"🍃 Purged {len(deleted)} messages.", delete_after=5)

    @commands.hybrid_command(name="slowmode")
    @commands.has_permissions(manage_channels=True)
    async def slowmode(self, ctx, seconds: int):
        if seconds < 0 or seconds > 21600:
            return await ctx.send("0-21600 seconds.", ephemeral=True)
        await ctx.channel.edit(slowmode_delay=seconds)
        await ctx.send(f"🍃 Slowmode set to {seconds} seconds.")


async def setup(bot):
    await bot.add_cog(Moderation(bot))