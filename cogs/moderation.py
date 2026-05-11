import discord
from discord.ext import commands
from systems.database import Database
from systems.hierarchy import HierarchyCheck
from utils.formatters import parse_duration, format_duration, format_date, paginate_list
from utils.checks import has_fake_permission
from config import Colors
from datetime import datetime, timedelta
import asyncio, re, time, aiohttp
from collections import deque

NSFW_KEYWORDS = [
    'porn', 'xxx', 'nsfw', 'nude', 'naked', 'sex', 'fuck', 'dick', 'cock',
    'pussy', 'vagina', 'penis', 'boobs', 'tits', 'ass', 'anal', 'blowjob',
    'handjob', 'cum', 'orgasm', 'rape', 'bestiality', 'incest', 'gore', 'blood',
    'kill', 'murder', 'violent', 'corpse', 'decap', 'mutilat', 'dismember',
    'dead body', 'execution', 'torture', 'self harm', 'suicide', 'death',
    '18+', 'not safe for work', 'gore warning', 'blood warning'
]

class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.jail_check = bot.loop.create_task(self.check_jail_releases())
        self.spam_cache = {}
        self.nsfw_api_url = "https://nsfwcheckers.com/api/check"

    async def cog_unload(self):
        self.jail_check.cancel()

    # ========== NSFW SCANNING ==========
    async def scan_image_for_nsfw(self, image_url):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.nsfw_api_url,
                    json={"url": image_url},
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return data.get("nsfw", False), data.get("confidence", 0)
        except:
            pass
        return False, 0

    async def check_message_for_nsfw(self, message):
        content_lower = message.content.lower()
        for keyword in NSFW_KEYWORDS:
            if keyword in content_lower:
                return True, f"Keyword: {keyword}"
        
        if message.attachments:
            for attachment in message.attachments:
                url_lower = attachment.url.lower()
                for keyword in NSFW_KEYWORDS:
                    if keyword in url_lower:
                        return True, f"URL: {keyword}"
                
                if attachment.content_type and attachment.content_type.startswith('image/'):
                    is_nsfw, confidence = await self.scan_image_for_nsfw(attachment.url)
                    if is_nsfw and confidence > 0.6:
                        return True, f"Image ({confidence:.0%})"
        return False, None

    # ========== JAIL RELEASE CHECKER ==========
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

    # ========== SNIPE CACHES ==========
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

    # ========== MAIN ON_MESSAGE ==========
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        if message.author.guild_permissions.manage_messages:
            return
        
        db = Database()
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (message.guild.id,))
        if not config:
            await db.close()
            return
        
        # Jail check - jailed users can only speak in jail channel
        jail_role_id = config.get('jail_role_id')
        if jail_role_id:
            jail_role = message.guild.get_role(jail_role_id)
            if jail_role and jail_role in message.author.roles:
                jail_channel_id = config.get('jail_channel_id')
                if not jail_channel_id or message.channel.id != jail_channel_id:
                    try:
                        await message.delete()
                    except:
                        pass
                    await db.close()
                    return
        
        # NSFW filter
        if config.get('automod_nsfw', 0):
            is_violation, reason = await self.check_message_for_nsfw(message)
            if is_violation:
                try:
                    await message.delete()
                    await message.channel.send(f"{message.author.mention} ```\nNSFW content blocked.\n```", delete_after=5)
                except:
                    pass
                await db.close()
                return
        
        # Blacklist filter
        if config.get('automod_blacklist', 0):
            words = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (message.guild.id,))
            if words and words['value']:
                for word in words['value'].lower().split(','):
                    word = word.strip()
                    if word and word in message.content.lower():
                        try:
                            await message.delete()
                        except:
                            pass
                        await message.channel.send(f"{message.author.mention} ```\nBlacklisted word detected.\n```", delete_after=5)
                        await db.close()
                        return
        
        # Other automod checks
        if config.get('automod_spam', 0):
            await self._check_spam(message)
        if config.get('automod_caps', 0):
            await self._check_caps(message)
        if config.get('automod_links', 0):
            await self._check_links(message)
        if config.get('automod_invites', 0):
            await self._check_invites(message)
        
        await db.close()

    async def _check_spam(self, message):
        key = f"{message.guild.id}-{message.author.id}"
        now = datetime.utcnow()
        db = Database()
        threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_threshold'", (message.guild.id,))
        if not threshold:
            return
        limit = int(threshold['value'])
        if key not in self.spam_cache:
            self.spam_cache[key] = []
        self.spam_cache[key] = [t for t in self.spam_cache[key] if (now - t).total_seconds() < 5]
        self.spam_cache[key].append(now)
        if len(self.spam_cache[key]) >= limit:
            self.spam_cache[key] = []
            action_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_action'", (message.guild.id,))
            action = action_data['value'] if action_data else "delete"
            if action == "delete":
                try:
                    await message.delete()
                except:
                    pass
            elif action == "mute":
                dur_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_duration'", (message.guild.id,))
                secs = parse_duration(dur_data['value']) if dur_data else 600
                if secs:
                    await message.author.timeout(discord.utils.utcnow() + timedelta(seconds=secs), reason="Spam")
            elif action == "kick":
                await message.author.kick(reason="Spam")
            elif action == "ban":
                await message.author.ban(reason="Spam", delete_message_days=1)
            warn_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_warning'", (message.guild.id,))
            await message.channel.send(f"{message.author.mention} {warn_data['value'] if warn_data else 'Stop spamming.'}", delete_after=5)
        await db.close()

    async def _check_caps(self, message):
        db = Database()
        caps_threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_threshold'", (message.guild.id,))
        if not caps_threshold:
            return
        if len(message.content) >= int(caps_threshold['value']):
            percent_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_percent'", (message.guild.id,))
            required = int(percent_data['value']) if percent_data else 70
            caps = sum(1 for c in message.content if c.isupper())
            if len(message.content) > 0 and (caps / len(message.content)) * 100 >= required:
                try:
                    await message.delete()
                except:
                    pass
                warn_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_warning'", (message.guild.id,))
                await message.channel.send(f"{message.author.mention} {warn_data['value'] if warn_data else 'Too many caps.'}", delete_after=5)
        await db.close()

    async def _check_links(self, message):
        if "http" in message.content or "discord.gg" in message.content:
            try:
                await message.delete()
            except:
                pass
            await message.channel.send(f"{message.author.mention} ```\nLinks are not allowed.\n```", delete_after=5)

    async def _check_invites(self, message):
        if "discord.gg/" in message.content:
            try:
                await message.delete()
            except:
                pass
            await message.channel.send(f"{message.author.mention} ```\nInvites are not allowed.\n```", delete_after=5)

    async def _check(self, ctx, user, action, immune=None):
        if user.id == ctx.author.id:
            await ctx.send(f"```\nYou cannot {action} yourself.\n```", ephemeral=True)
            return False
        if immune and await has_fake_permission(self.bot, user, ctx.guild, immune):
            await ctx.send(f"{user.mention} ```\nImmune to {action}.\n```", ephemeral=True)
            return False
        return True

    def _dm(self, user, msg):
        try:
            asyncio.ensure_future(user.send(msg))
        except:
            pass

    # ========== MODSETUP ==========
    @commands.hybrid_command(name="modsetup")
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(administrator=True)
    async def modsetup(self, ctx):
        loading = await ctx.send("```\n🍃 Setting up moderation system...\n```")
        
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
                results.append("+ Reaction Muted role created")
            except Exception as e:
                errors.append(f"- Reaction Muted: {e}")
        else:
            results.append("+ Reaction Muted role exists")
        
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
                results.append("+ Image Muted role created")
            except Exception as e:
                errors.append(f"- Image Muted: {e}")
        else:
            results.append("+ Image Muted role exists")
        
        # Create Jail role
        jail_role = discord.utils.get(ctx.guild.roles, name="Jailed")
        if not jail_role:
            try:
                jail_role = await ctx.guild.create_role(name="Jailed", color=discord.Color.dark_red(), reason="Mod setup")
                results.append("+ Jail role created")
            except Exception as e:
                errors.append(f"- Jail role: {e}")
        else:
            results.append("+ Jail role exists")
        
        # Create Jail channel
        jail_ch = discord.utils.get(ctx.guild.text_channels, name="jail")
        if not jail_ch:
            try:
                overwrites = {
                    ctx.guild.default_role: discord.PermissionOverwrite(read_messages=False, send_messages=False, view_channel=False),
                    jail_role: discord.PermissionOverwrite(read_messages=True, send_messages=True, view_channel=True)
                }
                jail_ch = await ctx.guild.create_text_channel("jail", overwrites=overwrites, reason="Mod setup", topic="Jail channel - only jailed users can speak here")
                results.append("+ Jail channel created")
            except Exception as e:
                errors.append(f"- Jail channel: {e}")
        else:
            results.append("+ Jail channel exists")
        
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
            results.append(f"  → Restricted jail role in {count} channels")
        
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
        
        embed = discord.Embed(
            title="🍃 Moderation Setup Complete",
            description=f"```\nSetup completed in {elapsed:.1f} seconds\n```",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Success", value="```\n" + "\n".join(results[:10]) + "```", inline=False)
        if errors:
            embed.add_field(name="Errors", value="```\n" + "\n".join(errors) + "```", inline=False)
        embed.add_field(
            name="Commands",
            value="```\n,,jail @user 1h\n,,rmute @user\n,,imute @user\n,,jailtoggle\n```",
            inline=False
        )
        
        await loading.edit(content=None, embed=embed)

    # ========== JAIL COMMANDS ==========
    @commands.hybrid_command(name="jail")
    @commands.has_permissions(manage_roles=True)
    async def jail(self, ctx, user: discord.Member, duration: str = None, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "jail"):
            return
        
        db = Database()
        config = await db.fetch("SELECT jail_role_id, jail_channel_id, strip_roles_on_jail FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        
        if not config or not config['jail_role_id']:
            await db.close()
            return await ctx.send("```\nJail not set up. Run ,,modsetup first.\n```", ephemeral=True)
        
        jail_role = ctx.guild.get_role(config['jail_role_id'])
        jail_channel = ctx.guild.get_channel(config['jail_channel_id']) if config['jail_channel_id'] else None
        
        if not jail_role:
            await db.close()
            return await ctx.send("```\nJail role missing. Run ,,modsetup.\n```", ephemeral=True)
        
        if jail_role in user.roles:
            await db.close()
            return await ctx.send(f"```\n{user.name} is already jailed.\n```", ephemeral=True)
        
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
        
        await db.execute("INSERT INTO jailed_users (guild_id, user_id, moderator_id, reason, release_at, jail_role_id, jail_channel_id) VALUES (?,?,?,?,?,?,?)", 
                        (ctx.guild.id, user.id, ctx.author.id, reason, release, jail_role.id, jail_channel.id if jail_channel else None))
        await db.close()
        
        if user.voice and user.voice.channel:
            try:
                await user.move_to(None)
            except:
                pass
        
        try:
            await user.send(f"Jailed in {ctx.guild.name}. Duration: {dur_str}. Reason: {reason}")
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
            return await ctx.send("```\nJail not set up.\n```", ephemeral=True)
        
        jail_role = ctx.guild.get_role(config['jail_role_id'])
        if not jail_role:
            await db.close()
            return await ctx.send("```\nJail role not found.\n```", ephemeral=True)
        
        if jail_role not in user.roles:
            await db.close()
            return await ctx.send(f"```\n{user.name} is not jailed.\n```", ephemeral=True)
        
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
            return await ctx.send("```\nRun ,,modsetup first.\n```", ephemeral=True)
        
        role = ctx.guild.get_role(config['muted_role_id'])
        if not role:
            return await ctx.send("```\nMute role missing. Run ,,modsetup.\n```", ephemeral=True)
        
        if role in user.roles:
            return await ctx.send(f"```\n{user.name} is already muted.\n```", ephemeral=True)
        
        await user.add_roles(role, reason=f"Reaction muted by {ctx.author}: {reason}")
        await ctx.send(f"🍃 Reaction muted {user.mention}.")

    @commands.hybrid_command(name="unrmute")
    @commands.has_permissions(manage_roles=True)
    async def unrmute(self, ctx, user: discord.Member):
        db = Database()
        config = await db.fetch("SELECT muted_role_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not config or not config['muted_role_id']:
            return await ctx.send("```\nRun ,,modsetup first.\n```", ephemeral=True)
        
        role = ctx.guild.get_role(config['muted_role_id'])
        if not role:
            return await ctx.send("```\nMute role missing.\n```", ephemeral=True)
        
        if role not in user.roles:
            return await ctx.send(f"```\n{user.name} is not muted.\n```", ephemeral=True)
        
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
            return await ctx.send("```\nRun ,,modsetup first.\n```", ephemeral=True)
        
        role = ctx.guild.get_role(config['image_muted_role_id'])
        if not role:
            return await ctx.send("```\nImage mute role missing. Run ,,modsetup.\n```", ephemeral=True)
        
        if role in user.roles:
            return await ctx.send(f"```\n{user.name} is already image muted.\n```", ephemeral=True)
        
        await user.add_roles(role, reason=f"Image muted by {ctx.author}: {reason}")
        await ctx.send(f"🍃 Image muted {user.mention}.")

    @commands.hybrid_command(name="unimute")
    @commands.has_permissions(manage_roles=True)
    async def unimute(self, ctx, user: discord.Member):
        db = Database()
        config = await db.fetch("SELECT image_muted_role_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not config or not config['image_muted_role_id']:
            return await ctx.send("```\nRun ,,modsetup first.\n```", ephemeral=True)
        
        role = ctx.guild.get_role(config['image_muted_role_id'])
        if not role:
            return await ctx.send("```\nImage mute role missing.\n```", ephemeral=True)
        
        if role not in user.roles:
            return await ctx.send(f"```\n{user.name} is not image muted.\n```", ephemeral=True)
        
        await user.remove_roles(role, reason=f"Unmuted by {ctx.author}")
        await ctx.send(f"🍃 Image unmuted {user.mention}.")

    # ========== BASIC MODERATION ==========
    @commands.hybrid_command(name="ban")
    @commands.has_permissions(ban_members=True)
    async def ban(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "ban"):
            return
        await ctx.guild.ban(user, reason=f"{ctx.author}: {reason}")
        await ctx.send(f"🍃 Banned {user.mention}.")

    @commands.hybrid_command(name="kick")
    @commands.has_permissions(kick_members=True)
    async def kick(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "kick"):
            return
        await ctx.guild.kick(user, reason=f"{ctx.author}: {reason}")
        await ctx.send(f"🍃 Kicked {user.mention}.")

    @commands.hybrid_command(name="timeout")
    @commands.has_permissions(moderate_members=True)
    async def timeout(self, ctx, user: discord.Member, duration: str = "1h", *, reason: str = "No reason"):
        if not await self._check(ctx, user, "timeout"):
            return
        secs = parse_duration(duration)
        if not secs:
            return await ctx.send("```\nInvalid duration. Use: 30m, 1h, 2d\n```", ephemeral=True)
        await user.timeout(discord.utils.utcnow() + timedelta(seconds=secs), reason=f"{ctx.author}: {reason}")
        await ctx.send(f"🍃 Timed out {user.mention} for {format_duration(secs)}.")

    @commands.hybrid_command(name="warn")
    @commands.has_permissions(manage_messages=True)
    async def warn(self, ctx, user: discord.Member, *, reason: str = "No reason"):
        if not await self._check(ctx, user, "warn"):
            return
        db = Database()
        await db.execute("INSERT INTO warnings (guild_id, user_id, moderator_id, reason) VALUES (?,?,?,?)", (ctx.guild.id, user.id, ctx.author.id, reason))
        count = await db.fetch("SELECT COUNT(*) FROM warnings WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        await db.close()
        await ctx.send(f"🍃 Warned {user.mention}. Total: {count[0]}")

    @commands.hybrid_command(name="clearwarns")
    @commands.has_permissions(manage_messages=True)
    async def clearwarns(self, ctx, user: discord.Member):
        db = Database()
        await db.execute("DELETE FROM warnings WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        await db.close()
        await ctx.send(f"🍃 Warnings cleared for {user.mention}.")

    # ========== CHANNEL TOOLS ==========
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
            return await ctx.send("```\nAmount must be 1-500.\n```", ephemeral=True)
        deleted = await ctx.channel.purge(limit=amount)
        await ctx.send(f"🍃 Purged {len(deleted)} messages.", delete_after=5)

    @commands.hybrid_command(name="slowmode")
    @commands.has_permissions(manage_channels=True)
    async def slowmode(self, ctx, seconds: int):
        if seconds < 0 or seconds > 21600:
            return await ctx.send("```\nSlowmode must be 0-21600 seconds.\n```", ephemeral=True)
        await ctx.channel.edit(slowmode_delay=seconds)
        await ctx.send(f"🍃 Slowmode set to {seconds} seconds.")


async def setup(bot):
    await bot.add_cog(Moderation(bot))