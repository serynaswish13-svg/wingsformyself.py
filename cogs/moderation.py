import discord
from discord.ext import commands
from systems.database import Database
from utils.formatters import parse_duration, format_duration, format_date
from utils.checks import has_fake_permission
from config import Colors
from datetime import datetime, timedelta
import asyncio
import re

class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.jail_check = bot.loop.create_task(self.check_jail_releases())
        self.role_restore_task = bot.loop.create_task(self.check_role_restores())

    async def cog_unload(self):
        self.jail_check.cancel()
        self.role_restore_task.cancel()

    async def check_jail_releases(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                rows = await db.fetchall(
                    "SELECT * FROM jailed_users WHERE release_at IS NOT NULL AND release_at <= ?",
                    (datetime.utcnow().isoformat(),)
                )
                for r in rows:
                    guild = self.bot.get_guild(r[1])
                    if not guild:
                        continue
                    
                    member = guild.get_member(r[2])
                    jail_role = guild.get_role(r[6])
                    
                    if member and jail_role and jail_role in member.roles:
                        try:
                            await member.remove_roles(jail_role, reason="Jail sentence expired")
                            
                            saved_roles = await db.fetchall(
                                "SELECT role_id FROM jailed_roles WHERE user_id=? AND guild_id=?",
                                (member.id, guild.id)
                            )
                            for role_data in saved_roles:
                                role = guild.get_role(role_data['role_id'])
                                if role and role not in member.roles:
                                    try:
                                        await member.add_roles(role, reason="Restored after jail")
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

    async def check_role_restores(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                rows = await db.fetchall(
                    "SELECT * FROM stripped_roles WHERE restore_at IS NOT NULL AND restore_at <= ?",
                    (datetime.utcnow().isoformat(),)
                )
                for r in rows:
                    guild = self.bot.get_guild(r[1])
                    if not guild:
                        continue
                    
                    member = guild.get_member(r[2])
                    if not member:
                        await db.execute("DELETE FROM stripped_roles WHERE id=?", (r[0],))
                        continue
                    
                    role_ids = r[4].split(',') if r[4] else []
                    for role_id in role_ids:
                        role = guild.get_role(int(role_id))
                        if role and role not in member.roles:
                            try:
                                await member.add_roles(role, reason="Auto-restored after strip timeout")
                            except:
                                pass
                    
                    await db.execute("DELETE FROM stripped_roles WHERE id=?", (r[0],))
                
                await db.close()
            except Exception as e:
                print(f"Role restore error: {e}")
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

    # ========== PERMISSION CHECK HELPERS ==========
    
    async def check_permission(self, ctx, action, required_native_perm=None):
        if await has_fake_permission(self.bot, ctx.author, ctx.guild, action):
            return True
        if required_native_perm and getattr(ctx.author.guild_permissions, required_native_perm, False):
            return True
        return False

    async def check_target(self, ctx, user, action, immune_permission=None):
        if user.id == ctx.author.id:
            await ctx.send(f"You cannot {action} yourself.", ephemeral=True)
            return False
        if immune_permission and await has_fake_permission(self.bot, user, ctx.guild, immune_permission):
            await ctx.send(f"{user.mention} is immune to {action}.", ephemeral=True)
            return False
        return True

    # ========== ADVANCED PURGE COMMANDS ==========
    
    @commands.hybrid_command(name="purge", aliases=["clear"])
    async def purge(self, ctx, amount: int = None, *, filter_type: str = None):
        """Delete messages - ,,purge 50, ,,purge 20 @user, ,,purge 30 links"""
        if not await self.check_permission(ctx, 'purge', 'manage_messages'):
            return await ctx.send("You don't have permission to purge messages.", ephemeral=True)
        
        if not amount or amount < 1 or amount > 500:
            return await ctx.send("Amount must be between 1 and 500.", ephemeral=True)
        
        def is_link(msg):
            return any(word.startswith(('http://', 'https://', 'www.')) for word in msg.content.split())
        
        def has_image(msg):
            return any(att.content_type and att.content_type.startswith('image/') for att in msg.attachments)
        
        def has_mention(msg):
            return len(msg.mentions) > 0 or len(msg.role_mentions) > 0
        
        def from_user(msg, target_user):
            return msg.author.id == target_user.id
        
        if filter_type:
            filter_type_lower = filter_type.lower()
            if filter_type_lower.startswith('<@'):
                try:
                    user_id = int(re.search(r'\d+', filter_type).group())
                    target_user = ctx.guild.get_member(user_id)
                    if not target_user:
                        return await ctx.send("User not found.", ephemeral=True)
                    filter_func = lambda m: from_user(m, target_user)
                    filter_name = f"from {target_user.display_name}"
                except:
                    return await ctx.send("Invalid user mention.", ephemeral=True)
            elif filter_type_lower == 'links':
                filter_func = is_link
                filter_name = "with links"
            elif filter_type_lower == 'images':
                filter_func = has_image
                filter_name = "with images"
            elif filter_type_lower == 'mentions':
                filter_func = has_mention
                filter_name = "with mentions"
            else:
                return await ctx.send("Invalid filter. Use: links, images, mentions, or @user", ephemeral=True)
            
            deleted = 0
            async for msg in ctx.channel.history(limit=200):
                if deleted >= amount:
                    break
                if filter_func(msg):
                    await msg.delete()
                    deleted += 1
            await ctx.send(f"Purged {deleted} messages {filter_name}.", delete_after=3)
        else:
            deleted = await ctx.channel.purge(limit=amount)
            await ctx.send(f"Purged {len(deleted)} messages.", delete_after=3)

    @commands.hybrid_command(name="c")
    async def c(self, ctx, amount: int = None, *, filter_type: str = None):
        """Quick purge - ,,c 50, ,,c 20 @user, ,,c 30 links"""
        await self.purge(ctx, amount, filter_type=filter_type)

    # ========== ROLE STRIPPING COMMANDS ==========
    
    @commands.hybrid_command(name="strip")
    async def strip_roles(self, ctx, user: discord.Member, duration: str = None, *, reason: str = "No reason"):
        """Strip all roles from a user - ,,strip @user, ,,strip @user 10m"""
        if not await self.check_permission(ctx, 'strip_roles', 'manage_roles'):
            return await ctx.send("You don't have permission to strip roles.", ephemeral=True)
        
        if not await self.check_target(ctx, user, "strip roles", 'immunity'):
            return
        
        role_ids = [str(role.id) for role in user.roles if role.name != "@everyone" and not role.managed]
        
        if not role_ids:
            return await ctx.send(f"{user.mention} has no roles to strip.", ephemeral=True)
        
        for role in user.roles.copy():
            if role.name != "@everyone" and not role.managed:
                try:
                    await user.remove_roles(role, reason=f"Roles stripped by {ctx.author}: {reason}")
                except:
                    pass
        
        restore_at = None
        dur_str = "Permanent"
        if duration:
            secs = parse_duration(duration)
            if secs:
                restore_at = (datetime.utcnow() + timedelta(seconds=secs)).isoformat()
                dur_str = format_duration(secs)
        
        db = Database()
        await db.execute("""
            INSERT INTO stripped_roles (guild_id, user_id, moderator_id, reason, restore_at, role_ids)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (ctx.guild.id, user.id, ctx.author.id, reason, restore_at, ','.join(role_ids)))
        await db.close()
        
        await ctx.send(f"Stripped all roles from {user.mention}. Duration: {dur_str}. Reason: {reason}")

    @commands.hybrid_command(name="stripdangerous", aliases=["stripdanger"])
    async def strip_dangerous_roles(self, ctx, user: discord.Member, duration: str = None, *, reason: str = "No reason"):
        """Strip only dangerous staff roles - ,,stripdangerous @user"""
        if not await self.check_permission(ctx, 'strip_roles', 'manage_roles'):
            return await ctx.send("You don't have permission to strip roles.", ephemeral=True)
        
        if not await self.check_target(ctx, user, "strip roles", 'immunity'):
            return
        
        dangerous_perms = [
            'administrator', 'manage_guild', 'manage_roles', 'manage_channels',
            'kick_members', 'ban_members', 'manage_webhooks', 'manage_emojis',
            'manage_nicknames', 'manage_threads', 'moderate_members'
        ]
        
        dangerous_roles = []
        for role in user.roles:
            if role.name == "@everyone" or role.managed:
                continue
            for perm in dangerous_perms:
                if getattr(role.permissions, perm, False):
                    dangerous_roles.append(role)
                    break
        
        if not dangerous_roles:
            return await ctx.send(f"{user.mention} has no dangerous roles to strip.", ephemeral=True)
        
        role_ids = [str(role.id) for role in dangerous_roles]
        
        for role in dangerous_roles:
            try:
                await user.remove_roles(role, reason=f"Dangerous roles stripped by {ctx.author}: {reason}")
            except:
                pass
        
        restore_at = None
        dur_str = "Permanent"
        if duration:
            secs = parse_duration(duration)
            if secs:
                restore_at = (datetime.utcnow() + timedelta(seconds=secs)).isoformat()
                dur_str = format_duration(secs)
        
        db = Database()
        await db.execute("""
            INSERT INTO stripped_roles (guild_id, user_id, moderator_id, reason, restore_at, role_ids)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (ctx.guild.id, user.id, ctx.author.id, reason, restore_at, ','.join(role_ids)))
        await db.close()
        
        await ctx.send(f"Stripped {len(dangerous_roles)} dangerous roles from {user.mention}. Duration: {dur_str}. Reason: {reason}")

    @commands.hybrid_command(name="restoreroles", aliases=["restore"])
    async def restore_roles(self, ctx, user: discord.Member):
        """Manually restore stripped roles - ,,restore @user"""
        if not await self.check_permission(ctx, 'strip_roles', 'manage_roles'):
            return await ctx.send("You don't have permission to restore roles.", ephemeral=True)
        
        db = Database()
        row = await db.fetch(
            "SELECT role_ids FROM stripped_roles WHERE guild_id=? AND user_id=? ORDER BY stripped_at DESC LIMIT 1",
            (ctx.guild.id, user.id)
        )
        
        if not row:
            await db.close()
            return await ctx.send(f"{user.mention} has no stripped roles to restore.", ephemeral=True)
        
        role_ids = row['role_ids'].split(',') if row['role_ids'] else []
        restored = 0
        
        for role_id in role_ids:
            role = ctx.guild.get_role(int(role_id))
            if role and role not in user.roles:
                try:
                    await user.add_roles(role, reason=f"Roles restored by {ctx.author}")
                    restored += 1
                except:
                    pass
        
        await db.execute("DELETE FROM stripped_roles WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        await db.close()
        
        await ctx.send(f"Restored {restored} roles to {user.mention}.")

    # ========== CHANNEL MUTE SYSTEM ==========
    
    async def add_channel_mute(self, channel, user, duration_seconds=None):
        await channel.set_permissions(user, send_messages=False)
        
        db = Database()
        release_at = None
        if duration_seconds:
            release_at = (datetime.utcnow() + timedelta(seconds=duration_seconds)).isoformat()
        
        await db.execute("""
            INSERT OR REPLACE INTO channel_mutes (channel_id, user_id, release_at)
            VALUES (?, ?, ?)
        """, (channel.id, user.id, release_at))
        await db.close()
        
        if duration_seconds:
            asyncio.create_task(self.auto_unmute_channel(channel, user, duration_seconds))

    async def remove_channel_mute(self, channel, user):
        await channel.set_permissions(user, overwrite=None)
        
        db = Database()
        await db.execute("DELETE FROM channel_mutes WHERE channel_id=? AND user_id=?", (channel.id, user.id))
        await db.close()

    async def auto_unmute_channel(self, channel, user, duration_seconds):
        await asyncio.sleep(duration_seconds)
        await self.remove_channel_mute(channel, user)

    async def is_channel_muted(self, channel, user):
        db = Database()
        row = await db.fetch("SELECT release_at FROM channel_mutes WHERE channel_id=? AND user_id=?", (channel.id, user.id))
        await db.close()
        
        if not row:
            return False
        
        release_at = row['release_at'] if hasattr(row, 'keys') else row[0]
        if release_at and datetime.fromisoformat(release_at) < datetime.utcnow():
            await self.remove_channel_mute(channel, user)
            return False
        
        return True

    @commands.hybrid_command(name="cmute")
    async def channel_mute(self, ctx, user: discord.Member, duration: str = None, *, reason: str = "No reason"):
        if not await self.check_permission(ctx, 'cmute', 'manage_channels'):
            return await ctx.send("You don't have permission to mute users in this channel.", ephemeral=True)
        
        channel = ctx.channel
        
        if not await self.check_target(ctx, user, "mute", 'immunity'):
            return
        
        if await self.is_channel_muted(channel, user):
            return await ctx.send(f"{user.mention} is already muted in {channel.mention}.", ephemeral=True)
        
        secs = None
        dur_str = "Permanent"
        if duration:
            secs = parse_duration(duration)
            if secs:
                dur_str = format_duration(secs)
            else:
                return await ctx.send("Invalid duration. Use: 30m, 1h, 2d", ephemeral=True)
        
        await self.add_channel_mute(channel, user, secs)
        
        db = Database()
        await db.execute("""
            INSERT INTO modlogs (guild_id, user_id, moderator_id, action, reason, duration)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (ctx.guild.id, user.id, ctx.author.id, "channel_mute", reason, dur_str))
        await db.close()
        
        await ctx.send(f"Muted {user.mention} in {channel.mention}. Duration: {dur_str}. Reason: {reason}")

    @commands.hybrid_command(name="cunmute")
    async def channel_unmute(self, ctx, user: discord.Member):
        if not await self.check_permission(ctx, 'cunmute', 'manage_channels'):
            return await ctx.send("You don't have permission to unmute users.", ephemeral=True)
        
        channel = ctx.channel
        
        if not await self.is_channel_muted(channel, user):
            return await ctx.send(f"{user.mention} is not muted in {channel.mention}.", ephemeral=True)
        
        await self.remove_channel_mute(channel, user)
        
        db = Database()
        await db.execute("""
            INSERT INTO modlogs (guild_id, user_id, moderator_id, action, reason)
            VALUES (?, ?, ?, ?, ?)
        """, (ctx.guild.id, user.id, ctx.author.id, "channel_unmute", "No reason"))
        await db.close()
        
        await ctx.send(f"Unmuted {user.mention} in {channel.mention}.")

    @commands.hybrid_command(name="cmuteinfo")
    async def channel_mute_info(self, ctx, user: discord.Member = None):
        if not await self.check_permission(ctx, 'cmuteinfo', 'manage_channels'):
            return await ctx.send("You don't have permission to view mute info.", ephemeral=True)
        
        target = user or ctx.author
        channel = ctx.channel
        
        if await self.is_channel_muted(channel, target):
            db = Database()
            row = await db.fetch("SELECT release_at FROM channel_mutes WHERE channel_id=? AND user_id=?", (channel.id, target.id))
            await db.close()
            
            release_at = row['release_at'] if hasattr(row, 'keys') else row[0] if row else None
            if release_at:
                await ctx.send(f"{target.mention} is muted in {channel.mention} until {format_date(datetime.fromisoformat(release_at))}", ephemeral=True)
            else:
                await ctx.send(f"{target.mention} is permanently muted in {channel.mention}", ephemeral=True)
        else:
            await ctx.send(f"{target.mention} is not muted in {channel.mention}.", ephemeral=True)

    @commands.hybrid_command(name="cmutelist")
    async def channel_mute_list(self, ctx):
        if not await self.check_permission(ctx, 'cmutelist', 'manage_channels'):
            return await ctx.send("You don't have permission to view mute list.", ephemeral=True)
        
        channel = ctx.channel
        
        db = Database()
        rows = await db.fetchall("SELECT user_id, release_at FROM channel_mutes WHERE channel_id=?", (channel.id,))
        await db.close()
        
        if not rows:
            return await ctx.send(f"No users are muted in {channel.mention}.", ephemeral=True)
        
        muted_list = []
        for row in rows:
            user_id = row['user_id'] if hasattr(row, 'keys') else row[0]
            release_at = row['release_at'] if hasattr(row, 'keys') else row[1] if len(row) > 1 else None
            
            user = ctx.guild.get_member(user_id)
            if user:
                if release_at:
                    muted_list.append(f"• {user.mention} - until {format_date(datetime.fromisoformat(release_at))}")
                else:
                    muted_list.append(f"• {user.mention} - Permanent")
        
        await ctx.send(f"Muted users in #{channel.name}:\n" + "\n".join(muted_list), ephemeral=True)

    # ========== JAIL SYSTEM ==========
    
    @commands.hybrid_command(name="modsetup")
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(administrator=True)
    async def modsetup(self, ctx):
        loading = await ctx.send("Setting up moderation system...")
        
        results = []
        errors = []
        start = datetime.utcnow()
        
        db = Database()
        await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)", (ctx.guild.id,))
        
        rmute = discord.utils.get(ctx.guild.roles, name="Reaction Muted")
        if not rmute:
            try:
                rmute = await ctx.guild.create_role(name="Reaction Muted", reason="Mod setup")
                for ch in ctx.guild.channels:
                    try:
                        await ch.set_permissions(rmute, send_messages=False, add_reactions=False)
                    except:
                        pass
                results.append("Reaction Muted role created")
            except Exception as e:
                errors.append(f"Reaction Muted: {e}")
        else:
            results.append("Reaction Muted role exists")
        
        imute = discord.utils.get(ctx.guild.roles, name="Image Muted")
        if not imute:
            try:
                imute = await ctx.guild.create_role(name="Image Muted", reason="Mod setup")
                for ch in ctx.guild.channels:
                    try:
                        await ch.set_permissions(imute, attach_files=False, embed_links=False)
                    except:
                        pass
                results.append("Image Muted role created")
            except Exception as e:
                errors.append(f"Image Muted: {e}")
        else:
            results.append("Image Muted role exists")
        
        jail_role = discord.utils.get(ctx.guild.roles, name="Jailed")
        if not jail_role:
            try:
                jail_role = await ctx.guild.create_role(name="Jailed", color=discord.Color.dark_red(), reason="Mod setup")
                results.append("Jail role created")
            except Exception as e:
                errors.append(f"Jail role: {e}")
        else:
            results.append("Jail role exists")
        
        jail_ch = discord.utils.get(ctx.guild.text_channels, name="jail")
        if not jail_ch:
            try:
                overwrites = {
                    ctx.guild.default_role: discord.PermissionOverwrite(read_messages=False, send_messages=False, view_channel=False),
                    jail_role: discord.PermissionOverwrite(read_messages=True, send_messages=True, view_channel=True)
                }
                jail_ch = await ctx.guild.create_text_channel("jail", overwrites=overwrites, reason="Mod setup", topic="Jail channel - only jailed users can speak here")
                results.append("Jail channel created")
            except Exception as e:
                errors.append(f"Jail channel: {e}")
        else:
            results.append("Jail channel exists")
        
        if jail_role and jail_ch:
            count = 0
            for ch in ctx.guild.channels:
                if ch.id != jail_ch.id:
                    try:
                        await ch.set_permissions(jail_role, send_messages=False, read_messages=False, view_channel=False)
                        count += 1
                    except:
                        pass
            results.append(f"Restricted jail role in {count} channels")
        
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
        
        embed = discord.Embed(
            title="Moderation Setup Complete",
            description=f"Setup completed in {elapsed:.1f} seconds",
            color=Colors.SUCCESS,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Success", value="\n".join(results[:10]), inline=False)
        if errors:
            embed.add_field(name="Errors", value="\n".join(errors), inline=False)
        
        await loading.edit(content=None, embed=embed)

    @commands.hybrid_command(name="jail")
    async def jail(self, ctx, user: discord.Member, duration: str = None, *, reason: str = "No reason"):
        if not await self.check_permission(ctx, 'jail', 'manage_roles'):
            return await ctx.send("You don't have permission to jail users.", ephemeral=True)
        
        if not await self.check_target(ctx, user, "jail", 'immunity'):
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
        
        if config.get('strip_roles_on_jail'):
            for role in user.roles.copy():
                if role.name != "@everyone" and not role.managed and role.id != jail_role.id:
                    await db.execute("INSERT OR IGNORE INTO jailed_roles (user_id, guild_id, role_id) VALUES (?,?,?)", 
                                    (user.id, ctx.guild.id, role.id))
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
        
        await ctx.send(f"Jailed {user.mention}. Duration: {dur_str}. Reason: {reason}")

    @commands.hybrid_command(name="unjail")
    async def unjail(self, ctx, user: discord.Member):
        if not await self.check_permission(ctx, 'unjail', 'manage_roles'):
            return await ctx.send("You don't have permission to unjail users.", ephemeral=True)
        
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
        
        await ctx.send(f"Unjailed {user.mention}.")

    @commands.hybrid_command(name="jailtoggle")
    @commands.has_permissions(administrator=True)
    async def jailtoggle(self, ctx):
        db = Database()
        config = await db.fetch("SELECT strip_roles_on_jail FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        current = config['strip_roles_on_jail'] if config else False
        new = not current
        await db.execute("UPDATE guild_config SET strip_roles_on_jail=? WHERE guild_id=?", (1 if new else 0, ctx.guild.id))
        await db.close()
        await ctx.send(f"Jail role stripping: {'ON' if new else 'OFF'}. When ON, jailed users lose all roles.", ephemeral=True)

    # ========== MUTE COMMANDS ==========
    
    @commands.hybrid_command(name="rmute")
    async def rmute(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self.check_permission(ctx, 'rmute', 'manage_roles'):
            return await ctx.send("You don't have permission to mute users.", ephemeral=True)
        
        if not await self.check_target(ctx, user, "mute", 'immunity'):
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
        await ctx.send(f"Muted {user.mention} (reaction mute).")

    @commands.hybrid_command(name="unrmute")
    async def unrmute(self, ctx, user: discord.Member):
        if not await self.check_permission(ctx, 'unrmute', 'manage_roles'):
            return await ctx.send("You don't have permission to unmute users.", ephemeral=True)
        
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
        await ctx.send(f"Unmuted {user.mention}.")

    @commands.hybrid_command(name="imute")
    async def imute(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self.check_permission(ctx, 'imute', 'manage_roles'):
            return await ctx.send("You don't have permission to image mute users.", ephemeral=True)
        
        if not await self.check_target(ctx, user, "image mute", 'immunity'):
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
        await ctx.send(f"Image muted {user.mention}.")

    @commands.hybrid_command(name="unimute")
    async def unimute(self, ctx, user: discord.Member):
        if not await self.check_permission(ctx, 'unimute', 'manage_roles'):
            return await ctx.send("You don't have permission to unmute users.", ephemeral=True)
        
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
        await ctx.send(f"Image unmuted {user.mention}.")

    # ========== BAN/KICK COMMANDS ==========
    
    @commands.hybrid_command(name="ban")
    async def ban(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self.check_permission(ctx, 'ban', 'ban_members'):
            return await ctx.send("You don't have permission to ban members.", ephemeral=True)
        
        if not await self.check_target(ctx, user, "ban", 'immunity'):
            return
        
        await ctx.guild.ban(user, reason=f"{ctx.author}: {reason}")
        await ctx.send(f"Banned {user.mention}.")

    @commands.hybrid_command(name="softban")
    async def softban(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self.check_permission(ctx, 'softban', 'ban_members'):
            return await ctx.send("You don't have permission to ban members.", ephemeral=True)
        
        if not await self.check_target(ctx, user, "softban", 'immunity'):
            return
        
        await ctx.guild.ban(user, reason=f"{ctx.author}: {reason}", delete_message_days=7)
        await ctx.guild.unban(user, reason=f"Softban completed by {ctx.author}")
        await ctx.send(f"Softbanned {user.mention} (messages cleared).")

    @commands.hybrid_command(name="hardban")
    @commands.has_permissions(administrator=True)
    async def hardban(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self.check_permission(ctx, 'hardban', 'administrator'):
            return await ctx.send("You don't have permission to hardban members.", ephemeral=True)
        
        if not await self.check_target(ctx, user, "hardban", 'immunity'):
            return
        
        db = Database()
        await db.execute("INSERT OR REPLACE INTO hardbans (user_id, guild_id, reason, moderator_id) VALUES (?,?,?,?)", 
                        (user.id, ctx.guild.id, reason, ctx.author.id))
        await db.close()
        
        await ctx.guild.ban(user, reason=f"Hardbanned by {ctx.author}: {reason}", delete_message_days=7)
        await ctx.send(f"Hardbanned {user.mention}. They cannot rejoin.")

    @commands.hybrid_command(name="unhardban")
    @commands.has_permissions(administrator=True)
    async def unhardban(self, ctx, user_id: int):
        if not await self.check_permission(ctx, 'unhardban', 'administrator'):
            return await ctx.send("You don't have permission to remove hardbans.", ephemeral=True)
        
        db = Database()
        hardban = await db.fetch("SELECT * FROM hardbans WHERE user_id=? AND guild_id=?", (user_id, ctx.guild.id))
        
        if not hardban:
            await db.close()
            return await ctx.send(f"User ID {user_id} is not hardbanned.", ephemeral=True)
        
        await db.execute("DELETE FROM hardbans WHERE user_id=? AND guild_id=?", (user_id, ctx.guild.id))
        await db.close()
        
        await ctx.send(f"Hardban removed from user ID {user_id}. They may now rejoin.")

    @commands.hybrid_command(name="kick")
    async def kick(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self.check_permission(ctx, 'kick', 'kick_members'):
            return await ctx.send("You don't have permission to kick members.", ephemeral=True)
        
        if not await self.check_target(ctx, user, "kick", 'immunity'):
            return
        
        await ctx.guild.kick(user, reason=f"{ctx.author}: {reason}")
        await ctx.send(f"Kicked {user.mention}.")

    # ========== TIMEOUT COMMANDS ==========
    
    @commands.hybrid_command(name="timeout")
    async def timeout(self, ctx, user: discord.Member, duration: str = "1h", *, reason: str = "No reason"):
        if not await self.check_permission(ctx, 'timeout', 'moderate_members'):
            return await ctx.send("You don't have permission to timeout members.", ephemeral=True)
        
        if not await self.check_target(ctx, user, "timeout", 'immunity'):
            return
        
        secs = parse_duration(duration)
        if not secs:
            return await ctx.send("Invalid duration. Use: 30m, 1h, 2d", ephemeral=True)
        
        await user.timeout(discord.utils.utcnow() + timedelta(seconds=secs), reason=f"{ctx.author}: {reason}")
        await ctx.send(f"Timed out {user.mention} for {format_duration(secs)}.")

    @commands.hybrid_command(name="unmute")
    async def unmute(self, ctx, user: discord.Member):
        if not await self.check_permission(ctx, 'unmute', 'moderate_members'):
            return await ctx.send("You don't have permission to unmute members.", ephemeral=True)
        
        if user.timed_out_until:
            await user.timeout(None, reason=f"Unmuted by {ctx.author}")
            await ctx.send(f"Unmuted {user.mention}.")
        else:
            await ctx.send(f"{user.mention} is not timed out.", ephemeral=True)

    # ========== WARN COMMANDS ==========
    
    @commands.hybrid_command(name="warn")
    async def warn(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self.check_permission(ctx, 'warn', 'manage_messages'):
            return await ctx.send("You don't have permission to warn members.", ephemeral=True)
        
        if not await self.check_target(ctx, user, "warn", 'immunity'):
            return
        
        db = Database()
        await db.execute("INSERT INTO warnings (guild_id, user_id, moderator_id, reason) VALUES (?,?,?,?)", 
                        (ctx.guild.id, user.id, ctx.author.id, reason))
        count = await db.fetch("SELECT COUNT(*) FROM warnings WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        await db.close()
        
        await ctx.send(f"Warned {user.mention}. Total warns: {count[0]}")

    @commands.hybrid_command(name="warnings")
    async def warnings(self, ctx, user: discord.Member):
        if not await self.check_permission(ctx, 'warnings', 'manage_messages'):
            return await ctx.send("You don't have permission to view warnings.", ephemeral=True)
        
        db = Database()
        rows = await db.fetchall("SELECT reason, moderator_id, timestamp FROM warnings WHERE guild_id=? AND user_id=? ORDER BY timestamp DESC", (ctx.guild.id, user.id))
        await db.close()
        
        if not rows:
            return await ctx.send(f"{user.mention} has no warnings.", ephemeral=True)
        
        warn_list = [f"{i+1}. {row['reason']} - <@{row['moderator_id']}> ({row['timestamp'][:10]})" for i, row in enumerate(rows[:10])]
        embed = discord.Embed(title=f"Warnings for {user.display_name}", description="\n".join(warn_list), color=Colors.WARNING)
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="clearwarns")
    async def clearwarns(self, ctx, user: discord.Member):
        if not await self.check_permission(ctx, 'clearwarns', 'manage_messages'):
            return await ctx.send("You don't have permission to clear warnings.", ephemeral=True)
        
        db = Database()
        await db.execute("DELETE FROM warnings WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        await db.close()
        
        await ctx.send(f"Cleared warnings for {user.mention}.")

    # ========== CHANNEL MANAGEMENT ==========
    
    @commands.hybrid_command(name="lock")
    async def lock(self, ctx, channel: discord.TextChannel = None):
        if not await self.check_permission(ctx, 'lock', 'manage_channels'):
            return await ctx.send("You don't have permission to lock channels.", ephemeral=True)
        
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, send_messages=False)
        await ctx.send(f"Locked {target.mention}")

    @commands.hybrid_command(name="unlock")
    async def unlock(self, ctx, channel: discord.TextChannel = None):
        if not await self.check_permission(ctx, 'unlock', 'manage_channels'):
            return await ctx.send("You don't have permission to unlock channels.", ephemeral=True)
        
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, send_messages=None)
        await ctx.send(f"Unlocked {target.mention}")

    @commands.hybrid_command(name="slowmode")
    async def slowmode(self, ctx, seconds: int):
        if not await self.check_permission(ctx, 'slowmode', 'manage_channels'):
            return await ctx.send("You don't have permission to set slowmode.", ephemeral=True)
        
        if seconds < 0 or seconds > 21600:
            return await ctx.send("Slowmode must be between 0 and 21600 seconds.", ephemeral=True)
        
        await ctx.channel.edit(slowmode_delay=seconds)
        await ctx.send(f"Slowmode set to {seconds} seconds.")


async def setup(bot):
    await bot.add_cog(Moderation(bot))