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

# Comprehensive NSFW/Gore keywords for text filtering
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

    # ========== NSFW IMAGE SCANNING ==========
    async def scan_image_for_nsfw(self, image_url):
        """Scan image using NSFWCheckers API - completely free, no API key needed"""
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
        except Exception as e:
            print(f"NSFW scan error for {image_url}: {e}")
        return False, 0

    async def is_nsfw_url(self, url):
        """Check URL for NSFW patterns"""
        url_lower = url.lower()
        for keyword in NSFW_KEYWORDS:
            if keyword in url_lower:
                return True, keyword
        return False, None

    async def check_message_for_nsfw(self, message):
        """Comprehensive NSFW/gore check for message content, attachments, and embeds"""
        # Check text content
        content_lower = message.content.lower()
        for keyword in NSFW_KEYWORDS:
            if keyword in content_lower:
                return True, f"Keyword: {keyword}"
        
        # Check attachments (images, videos, files)
        if message.attachments:
            for attachment in message.attachments:
                # Check URL pattern first (fast)
                is_nsfw, keyword = await self.is_nsfw_url(attachment.url)
                if is_nsfw:
                    return True, f"Attachment URL: {keyword}"
                
                # Check image content if it's an image (slower but more accurate)
                if attachment.content_type and attachment.content_type.startswith('image/'):
                    is_nsfw, confidence = await self.scan_image_for_nsfw(attachment.url)
                    if is_nsfw and confidence > 0.6:  # 60% confidence threshold
                        return True, f"Image content ({confidence:.0%} confidence)"
        
        # Check embeds (links with previews)
        if message.embeds:
            for embed in message.embeds:
                if embed.url:
                    is_nsfw, keyword = await self.is_nsfw_url(embed.url)
                    if is_nsfw:
                        return True, f"Embed URL: {keyword}"
                if embed.description:
                    for keyword in NSFW_KEYWORDS:
                        if keyword in embed.description.lower():
                            return True, f"Embed description: {keyword}"
        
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
                        role = guild.get_role(r[6])
                        if member and role:
                            try: await member.remove_roles(role, reason="Jail sentence expired")
                            except: pass
                            jail_channel_id = r[7] if len(r) > 7 else None
                            if not jail_channel_id:
                                config = await db.fetch("SELECT jail_channel_id FROM guild_config WHERE guild_id=?", (guild.id,))
                                jail_channel_id = config[0] if config else None
                            if jail_channel_id:
                                jail_channel = guild.get_channel(jail_channel_id)
                                if jail_channel:
                                    embed = discord.Embed(title="Auto-Unjailed", description=f"{member.mention} was automatically released (sentence expired).", color=Colors.SUCCESS, timestamp=datetime.utcnow())
                                    await jail_channel.send(embed=embed)
                    await db.execute("DELETE FROM jailed_users WHERE id=?", (r[0],))
                await db.close()
            except Exception as e: print(f"Jail check error: {e}")
            await asyncio.sleep(30)

    # ========== SNIPE CACHES ==========
    @commands.Cog.listener()
    async def on_message_delete(self, message):
        if message.author.bot or not message.guild: return
        cache = self.bot.snipe_cache
        if message.channel.id not in cache: cache[message.channel.id] = deque(maxlen=20)
        cache[message.channel.id].appendleft({"author": message.author, "content": message.content, "attachments": [att.url for att in message.attachments], "timestamp": datetime.utcnow()})

    @commands.Cog.listener()
    async def on_message_edit(self, before, after):
        if before.author.bot or not before.guild or before.content == after.content: return
        cache = self.bot.esnipe_cache
        if after.channel.id not in cache: cache[after.channel.id] = deque(maxlen=20)
        cache[after.channel.id].appendleft({"author": before.author, "before": before.content, "after": after.content, "timestamp": datetime.utcnow()})

    # ========== MAIN ON_MESSAGE WITH NSFW SCANNING ==========
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild: return
        if message.author.guild_permissions.manage_messages: return
        
        db = Database()
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (message.guild.id,))
        if not config: await db.close(); return
        
        monitored = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='automod_channels'", (message.guild.id,))
        if monitored and monitored['value']:
            allowed = [int(c.strip()) for c in monitored['value'].split(',') if c.strip().isdigit()]
            if allowed and message.channel.id not in allowed: await db.close(); return
        
        # ===== NSFW/GORE DETECTION (with image scanning) =====
        if config.get('automod_nsfw', 0):
            is_violation, reason = await self.check_message_for_nsfw(message)
            
            if is_violation:
                try:
                    await message.delete()
                    await message.channel.send(
                        f"{message.author.mention} 🚫 NSFW/gore content is not allowed here.\nReason: {reason}",
                        delete_after=8
                    )
                    await self._log_automod(message.guild, message.author, f"NSFW/gore: {reason}")
                    
                    # Get and apply punishment
                    punish_action = await self._get_nsfw_punishment(message.guild.id)
                    
                    if punish_action == "mute":
                        duration = await self._get_nsfw_duration(message.guild.id)
                        secs = parse_duration(duration) if duration else 3600
                        await message.author.timeout(
                            discord.utils.utcnow() + timedelta(seconds=secs),
                            reason=f"NSFW/gore content: {reason}"
                        )
                        await message.channel.send(f"{message.author.mention} has been muted for {format_duration(secs)}.", delete_after=5)
                    elif punish_action == "kick":
                        await message.author.kick(reason=f"NSFW/gore content: {reason}")
                        await message.channel.send(f"{message.author.mention} has been kicked.", delete_after=5)
                    elif punish_action == "ban":
                        await message.author.ban(reason=f"NSFW/gore content: {reason}", delete_message_days=1)
                        await message.channel.send(f"{message.author.mention} has been banned.", delete_after=5)
                        
                except discord.Forbidden:
                    pass
                except Exception as e:
                    print(f"NSFW action error: {e}")
                
                await db.close()
                return
        
        # ===== BLACKLIST =====
        if config.get('automod_blacklist', 0):
            words = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (message.guild.id,))
            if words and words['value']:
                for word in words['value'].lower().split(','):
                    word = word.strip()
                    if word and word in message.content.lower():
                        try: await message.delete()
                        except: pass
                        warning = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_warning'", (message.guild.id,))
                        await message.channel.send(f"{message.author.mention} {warning['value'] if warning else 'That word is blacklisted.'}", delete_after=5)
                        await self._log_automod(message.guild, message.author, f"Blacklist: {word}")
                        await db.close(); return
        
        # ===== SPAM =====
        if config.get('automod_spam', 0): await self._check_spam(message)
        
        # ===== CAPS =====
        if config.get('automod_caps', 0): await self._check_caps(message)
        
        # ===== LINKS =====
        if config.get('automod_links', 0): await self._check_links(message)
        
        # ===== INVITES =====
        if config.get('automod_invites', 0): await self._check_invites(message)
        
        await db.close()

    async def _get_nsfw_punishment(self, guild_id):
        db = Database()
        row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='nsfw_punish'", (guild_id,))
        await db.close()
        return row['value'] if row else "delete"

    async def _get_nsfw_duration(self, guild_id):
        db = Database()
        row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='nsfw_mute_duration'", (guild_id,))
        await db.close()
        return row['value'] if row else "1h"

    async def _log_automod(self, guild, user, reason):
        db = Database()
        await db.execute("INSERT INTO security_logs (guild_id, user_id, action, target_id) VALUES (?,?,?,?)", (guild.id, user.id, reason, 0))
        await db.close()

    async def _check_spam(self, message):
        key = f"{message.guild.id}-{message.author.id}"
        now = datetime.utcnow()
        db = Database()
        threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_threshold'", (message.guild.id,))
        if not threshold: return
        limit = int(threshold['value'])
        if key not in self.spam_cache: self.spam_cache[key] = []
        self.spam_cache[key] = [t for t in self.spam_cache[key] if (now - t).total_seconds() < 5]
        self.spam_cache[key].append(now)
        if len(self.spam_cache[key]) >= limit:
            self.spam_cache[key] = []
            action = (await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_action'", (message.guild.id,)))
            action = action['value'] if action else "delete"
            delete = (await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_delete'", (message.guild.id,)))
            if action == "delete" and (not delete or delete['value'] == "1"):
                try: await message.delete()
                except: pass
            elif action == "mute":
                dur = (await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_duration'", (message.guild.id,)))
                secs = parse_duration(dur['value']) if dur else 600
                if secs: await message.author.timeout(discord.utils.utcnow()+timedelta(seconds=secs), reason="Spam")
            elif action == "kick": await message.author.kick(reason="Spam")
            elif action == "ban": await message.author.ban(reason="Spam", delete_message_days=1)
            warn = (await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_warning'", (message.guild.id,)))
            await message.channel.send(f"{message.author.mention} {warn['value'] if warn else 'Stop spamming.'}", delete_after=5)

    async def _check_caps(self, message):
        db = Database()
        caps_threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_threshold'", (message.guild.id,))
        if not caps_threshold: return
        if len(message.content) >= int(caps_threshold['value']):
            percent = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_percent'", (message.guild.id,))
            required = int(percent['value']) if percent else 70
            caps = sum(1 for c in message.content if c.isupper())
            if len(message.content) > 0 and (caps / len(message.content)) * 100 >= required:
                if await self._should_action(message.guild.id, "caps_delete"):
                    try: await message.delete()
                    except: pass
                row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_warning'", (message.guild.id,))
                await message.channel.send(f"{message.author.mention} {row['value'] if row else 'Too many caps.'}", delete_after=5)

    async def _check_links(self, message):
        if "http" in message.content or "discord.gg" in message.content:
            if not await self._is_whitelisted(message, "links_whitelist"):
                if await self._should_action(message.guild.id, "links_delete"):
                    try: await message.delete()
                    except: pass
                row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='links_warning'", (message.guild.id,))
                await message.channel.send(f"{message.author.mention} {row['value'] if row else 'Links not allowed.'}", delete_after=5)

    async def _check_invites(self, message):
        if "discord.gg/" in message.content:
            if not await self._is_whitelisted(message, "invites_whitelist"):
                if await self._should_action(message.guild.id, "invites_delete"):
                    try: await message.delete()
                    except: pass
                row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='invites_warning'", (message.guild.id,))
                await message.channel.send(f"{message.author.mention} {row['value'] if row else 'Invites not allowed.'}", delete_after=5)

    async def _should_action(self, guild_id, setting):
        db = Database()
        row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (guild_id, setting))
        return row and row['value'] == "1"

    async def _is_whitelisted(self, message, setting):
        db = Database()
        row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (message.guild.id, setting))
        if row and row['value']:
            allowed = [int(r.strip()) for r in row['value'].split(",") if r.strip().isdigit()]
            return any(role.id in allowed for role in message.author.roles)
        return False

    async def _check(self, ctx, user, action, immune=None):
        if user.id == ctx.author.id: await ctx.send(f"You cannot {action} yourself.", ephemeral=True); return False
        ok, err = await HierarchyCheck.can_moderate(self.bot, ctx.author, user, ctx.guild, action)
        if not ok: await ctx.send(err, ephemeral=True); return False
        if immune and await has_fake_permission(self.bot, user, ctx.guild, immune):
            await ctx.send(f"{user.mention} is immune to {action}.", ephemeral=True); return False
        return True

    def _dm(self, user, msg):
        try: asyncio.ensure_future(user.send(msg))
        except: pass

    # ========== MODERATION COMMANDS ==========
    @commands.hybrid_command(name="ban")
    @commands.has_permissions(ban_members=True)
    async def ban(self, ctx, user: discord.Member, *, reason: str="No reason"):
        if not await self._check(ctx, user, "ban", "immune_ban"): return
        await ctx.guild.ban(user, reason=f"Banned by {ctx.author}: {reason}", delete_message_days=0)
        self._dm(user, f"Banned from {ctx.guild.name}.")
        await self.bot.logging.log_mod_action(ctx.guild, "ban", user, ctx.author, reason)
        await ctx.send(f"🍃 Banned {user.mention}.")

    @commands.hybrid_command(name="unban")
    @commands.has_permissions(ban_members=True)
    async def unban(self, ctx, user_id: str, *, reason: str="No reason"):
        try: user = await self.bot.fetch_user(int(user_id))
        except: return await ctx.send("Invalid ID.", ephemeral=True)
        try: await ctx.guild.unban(user, reason=f"Unbanned by {ctx.author}: {reason}")
        except: return await ctx.send("Not banned.", ephemeral=True)
        await self.bot.logging.log_mod_action(ctx.guild, "unban", user, ctx.author, reason)
        await ctx.send(f"🍃 Unbanned {user}.")

    @commands.hybrid_command(name="hardban")
    @commands.has_permissions(ban_members=True)
    async def hardban(self, ctx, user: discord.Member, *, reason: str="No reason"):
        if not await self._check(ctx, user, "hardban", "immune_ban"): return
        db = Database()
        await db.execute("INSERT OR REPLACE INTO hardbans (user_id,guild_id,reason,moderator_id) VALUES (?,?,?,?)", (user.id, ctx.guild.id, reason, ctx.author.id))
        await db.close()
        await ctx.guild.ban(user, reason=f"Hardbanned by {ctx.author}: {reason}", delete_message_days=7)
        self._dm(user, f"Hardbanned from {ctx.guild.name}.")
        await self.bot.logging.log_mod_action(ctx.guild, "hardban", user, ctx.author, reason)
        await ctx.send(f"🍃 Hardbanned {user.mention}.")

    @commands.hybrid_command(name="softban")
    @commands.has_permissions(ban_members=True)
    async def softban(self, ctx, user: discord.Member, *, reason: str="No reason"):
        if not await self._check(ctx, user, "softban"): return
        await ctx.guild.ban(user, reason=f"Softbanned by {ctx.author}: {reason}", delete_message_days=7)
        await ctx.guild.unban(user, reason="Softban unban")
        self._dm(user, f"Softbanned from {ctx.guild.name}.")
        await self.bot.logging.log_mod_action(ctx.guild, "softban", user, ctx.author, reason)
        await ctx.send(f"🍃 Softbanned {user.mention}.")

    @commands.hybrid_command(name="kick")
    @commands.has_permissions(kick_members=True)
    async def kick(self, ctx, user: discord.Member, *, reason: str="No reason"):
        if not await self._check(ctx, user, "kick", "immune_kick"): return
        await ctx.guild.kick(user, reason=f"Kicked by {ctx.author}: {reason}")
        self._dm(user, f"Kicked from {ctx.guild.name}.")
        await self.bot.logging.log_mod_action(ctx.guild, "kick", user, ctx.author, reason)
        await ctx.send(f"🍃 Kicked {user.mention}.")

    @commands.hybrid_command(name="timeout")
    @commands.has_permissions(moderate_members=True)
    async def timeout(self, ctx, user: discord.Member, duration: str="1h", *, reason: str="No reason"):
        if not await self._check(ctx, user, "timeout", "immune_mute"): return
        secs = parse_duration(duration)
        if not secs: return await ctx.send("Invalid duration.", ephemeral=True)
        if secs > 2419200: return await ctx.send("Max 28 days.", ephemeral=True)
        await user.timeout(discord.utils.utcnow()+timedelta(seconds=secs), reason=f"Timed out by {ctx.author}: {reason}")
        self._dm(user, f"Timed out in {ctx.guild.name} for {format_duration(secs)}.")
        await self.bot.logging.log_mod_action(ctx.guild, "timeout", user, ctx.author, reason, format_duration(secs))
        await ctx.send(f"🍃 Timed out {user.mention}.")

    @commands.hybrid_command(name="mute")
    async def mute(self, ctx, user: discord.Member, duration: str="1h", *, reason: str="No reason"):
        await self.timeout(ctx, user, duration, reason=reason)

    @commands.hybrid_command(name="unmute")
    async def unmute(self, ctx, user: discord.Member):
        await user.timeout(None, reason=f"Unmuted by {ctx.author}")
        await self.bot.logging.log_mod_action(ctx.guild, "unmute", user, ctx.author, "Unmuted")
        await ctx.send(f"🍃 Unmuted {user.mention}.")

    @commands.hybrid_command(name="rmute")
    @commands.has_permissions(manage_roles=True)
    async def rmute(self, ctx, user: discord.Member, *, reason: str="No reason"):
        if not await self._check(ctx, user, "rmute"): return
        db = Database()
        config = await db.fetch("SELECT muted_role_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        role = ctx.guild.get_role(config[0]) if config and config[0] else None
        if not role:
            role = await ctx.guild.create_role(name="Reaction Muted", permissions=discord.Permissions.none())
            for ch in ctx.guild.channels:
                try: await ch.set_permissions(role, add_reactions=False)
                except: pass
            await db.execute("UPDATE guild_config SET muted_role_id=? WHERE guild_id=?", (role.id, ctx.guild.id))
        await user.add_roles(role, reason=f"Reaction muted by {ctx.author}: {reason}")
        await db.close()
        await self.bot.logging.log_mod_action(ctx.guild, "rmute", user, ctx.author, reason)
        await ctx.send(f"🍃 Reaction muted {user.mention}.")

    @commands.hybrid_command(name="unrmute")
    @commands.has_permissions(manage_roles=True)
    async def unrmute(self, ctx, user: discord.Member):
        db = Database()
        config = await db.fetch("SELECT muted_role_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        if config and config[0]:
            role = ctx.guild.get_role(config[0])
            if role and role in user.roles: await user.remove_roles(role, reason=f"Unmuted by {ctx.author}")
        await db.close()
        await ctx.send(f"🍃 Reaction unmuted {user.mention}.")

    @commands.hybrid_command(name="imute")
    @commands.has_permissions(manage_roles=True)
    async def imute(self, ctx, user: discord.Member, *, reason: str="No reason"):
        if not await self._check(ctx, user, "imute"): return
        role = discord.utils.get(ctx.guild.roles, name="Image Muted")
        if not role:
            role = await ctx.guild.create_role(name="Image Muted", permissions=discord.Permissions.none())
            for ch in ctx.guild.channels:
                try: await ch.set_permissions(role, attach_files=False, embed_links=False)
                except: pass
        await user.add_roles(role, reason=f"Image muted by {ctx.author}: {reason}")
        await self.bot.logging.log_mod_action(ctx.guild, "imute", user, ctx.author, reason)
        await ctx.send(f"🍃 Image muted {user.mention}.")

    @commands.hybrid_command(name="unimute")
    @commands.has_permissions(manage_roles=True)
    async def unimute(self, ctx, user: discord.Member):
        role = discord.utils.get(ctx.guild.roles, name="Image Muted")
        if role and role in user.roles: await user.remove_roles(role, reason=f"Unmuted by {ctx.author}")
        await ctx.send(f"🍃 Image unmuted {user.mention}.")

    @commands.hybrid_command(name="warn")
    @commands.has_permissions(manage_messages=True)
    async def warn(self, ctx, user: discord.Member, *, reason: str="No reason"):
        if not await self._check(ctx, user, "warn", "immune_warn"): return
        db = Database()
        await db.execute("INSERT INTO warnings (guild_id,user_id,moderator_id,reason) VALUES (?,?,?,?)", (ctx.guild.id, user.id, ctx.author.id, reason))
        count = await db.fetch("SELECT COUNT(*) FROM warnings WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        thresholds = await db.fetchall("SELECT * FROM warn_thresholds WHERE guild_id=? ORDER BY warn_count", (ctx.guild.id,))
        action = dur = None
        if not thresholds:
            for c, (a, d) in {3:("mute","1h"),5:("kick",None),7:("ban",None)}.items():
                if count[0] >= c: action, dur = a, d
        else:
            for t in thresholds:
                if count[0] >= t[1]: action, dur = t[2], t[3]
        await db.close()
        self._dm(user, f"Warning in {ctx.guild.name}: {reason}. Total: {count[0]}")
        await self.bot.logging.log_mod_action(ctx.guild, "warn", user, ctx.author, reason)
        msg = f"🍃 Warned {user.mention}. Total: {count[0]}"
        if action:
            try:
                if action=="mute":
                    secs = parse_duration(dur or "1h")
                    await user.timeout(discord.utils.utcnow()+timedelta(seconds=secs), reason=f"Auto: {count[0]} warns")
                    msg += " (auto-muted)"
                elif action=="kick": await ctx.guild.kick(user, reason=f"Auto: {count[0]} warns"); msg += " (auto-kicked)"
                elif action=="ban": await ctx.guild.ban(user, reason=f"Auto: {count[0]} warns", delete_message_days=1); msg += " (auto-banned)"
            except: pass
        await ctx.send(msg)

    @commands.hybrid_command(name="warnings")
    @commands.has_permissions(manage_messages=True)
    async def warnings(self, ctx, user: discord.Member):
        db = Database()
        rows = await db.fetchall("SELECT id,moderator_id,reason,timestamp FROM warnings WHERE guild_id=? AND user_id=? ORDER BY timestamp DESC", (ctx.guild.id, user.id))
        await db.close()
        if not rows: return await ctx.send(f"{user.mention} has no warnings.", ephemeral=True)
        pages = paginate_list(rows, 10)
        for i, page in enumerate(pages, 1):
            embed = discord.Embed(title=f"Warnings: {user.name}", color=Colors.WARNING)
            for w in page:
                mod = ctx.guild.get_member(w[1])
                ts = datetime.fromisoformat(w[3]) if isinstance(w[3], str) else w[3]
                embed.add_field(name=f"#{w[0]} by {mod.mention if mod else 'Unknown'}", value=f"{w[2]} | {format_date(ts)}", inline=False)
            embed.set_footer(text=f"Page {i}/{len(pages)}")
            await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="clearwarns")
    async def clearwarns(self, ctx, user: discord.Member):
        db = Database()
        await db.execute("DELETE FROM warnings WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        await db.close()
        await ctx.send(f"🍃 Warnings cleared for {user.mention}.")

    # ========== JAIL ==========
    @commands.hybrid_command(name="jail")
    @commands.has_permissions(manage_roles=True)
    async def jail(self, ctx, user: discord.Member, duration: str=None, *, reason: str="No reason"):
        if not await self._check(ctx, user, "jail", "bypass_jail"): return
        db = Database()
        await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)", (ctx.guild.id,))
        config = await db.fetch("SELECT jail_role_id, jail_channel_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        if not config or not config[0]: await db.close(); return await ctx.send("Jail not set up. Use `,,modsetup`.", ephemeral=True)
        role = ctx.guild.get_role(config[0])
        if not role: await db.close(); return await ctx.send("Jail role missing.", ephemeral=True)
        await user.add_roles(role, reason=f"Jailed by {ctx.author}: {reason}")
        release = None; dur_str = "Permanent"
        if duration:
            secs = parse_duration(duration)
            if secs: release = (datetime.utcnow()+timedelta(seconds=secs)).isoformat(); dur_str = format_duration(secs)
        await db.execute("INSERT INTO jailed_users (guild_id,user_id,moderator_id,reason,release_at,jail_role_id) VALUES (?,?,?,?,?,?)", (ctx.guild.id, user.id, ctx.author.id, reason, release, role.id))
        await db.close()
        try: await user.send(f"Jailed in {ctx.guild.name}. Duration: {dur_str}. Reason: {reason}")
        except: pass
        await self.bot.logging.log_mod_action(ctx.guild, "jail", user, ctx.author, reason, dur_str)
        jail_ch = config[1] if len(config)>1 and config[1] else None
        if jail_ch:
            jc = ctx.guild.get_channel(jail_ch)
            if jc:
                embed = discord.Embed(title="User Jailed", color=Colors.JAIL, timestamp=datetime.utcnow())
                embed.add_field(name="User", value=f"{user.mention} ({user.id})")
                embed.add_field(name="Moderator", value=ctx.author.mention)
                embed.add_field(name="Duration", value=dur_str)
                embed.add_field(name="Reason", value=reason, inline=False)
                embed.set_thumbnail(url=user.display_avatar.url)
                await jc.send(embed=embed)
        await ctx.send(f"🍃 Jailed {user.mention}. Duration: {dur_str}.")

    @commands.hybrid_command(name="unjail")
    @commands.has_permissions(manage_roles=True)
    async def unjail(self, ctx, user: discord.Member):
        db = Database()
        config = await db.fetch("SELECT jail_role_id, jail_channel_id FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        if config and config[0]:
            role = ctx.guild.get_role(config[0])
            if role and role in user.roles: await user.remove_roles(role, reason=f"Unjailed by {ctx.author}")
        await db.execute("DELETE FROM jailed_users WHERE guild_id=? AND user_id=?", (ctx.guild.id, user.id))
        await db.close()
        await self.bot.logging.log_mod_action(ctx.guild, "unjail", user, ctx.author, "Released")
        jail_ch = config[1] if config and len(config)>1 and config[1] else None
        if jail_ch:
            jc = ctx.guild.get_channel(jail_ch)
            if jc:
                embed = discord.Embed(title="User Unjailed", color=Colors.SUCCESS, timestamp=datetime.utcnow())
                embed.add_field(name="User", value=f"{user.mention} ({user.id})")
                embed.add_field(name="Moderator", value=ctx.author.mention)
                embed.set_thumbnail(url=user.display_avatar.url)
                await jc.send(embed=embed)
        await ctx.send(f"🍃 Unjailed {user.mention}.")

    # ========== CHANNEL TOOLS ==========
    @commands.hybrid_command(name="lock")
    @commands.has_permissions(manage_channels=True)
    async def lock(self, ctx, channel: discord.TextChannel=None):
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, send_messages=False)
        await ctx.send(f"🍃 Locked {target.mention}.")

    @commands.hybrid_command(name="unlock")
    @commands.has_permissions(manage_channels=True)
    async def unlock(self, ctx, channel: discord.TextChannel=None):
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, send_messages=None)
        await ctx.send(f"🍃 Unlocked {target.mention}.")

    @commands.hybrid_command(name="hide")
    @commands.has_permissions(manage_channels=True)
    async def hide(self, ctx, channel: discord.TextChannel=None):
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, view_channel=False)
        await ctx.send(f"🍃 Hidden {target.mention}.")

    @commands.hybrid_command(name="unhide")
    @commands.has_permissions(manage_channels=True)
    async def unhide(self, ctx, channel: discord.TextChannel=None):
        target = channel or ctx.channel
        await target.set_permissions(ctx.guild.default_role, view_channel=None)
        await ctx.send(f"🍃 Unhidden {target.mention}.")

    @commands.hybrid_command(name="lockall")
    @commands.has_permissions(manage_channels=True)
    async def lockall(self, ctx):
        count = 0
        for ch in ctx.guild.text_channels:
            try: await ch.set_permissions(ctx.guild.default_role, send_messages=False); count += 1
            except: pass
        await ctx.send(f"🍃 Locked {count} channels.")

    @commands.hybrid_command(name="unlockall")
    @commands.has_permissions(manage_channels=True)
    async def unlockall(self, ctx):
        count = 0
        for ch in ctx.guild.text_channels:
            try: await ch.set_permissions(ctx.guild.default_role, send_messages=None); count += 1
            except: pass
        await ctx.send(f"🍃 Unlocked {count} channels.")

    @commands.hybrid_command(name="hideall")
    @commands.has_permissions(manage_channels=True)
    async def hideall(self, ctx):
        count = 0
        for ch in ctx.guild.text_channels:
            try: await ch.set_permissions(ctx.guild.default_role, view_channel=False); count += 1
            except: pass
        await ctx.send(f"🍃 Hidden {count} channels.")

    @commands.hybrid_command(name="unhideall")
    @commands.has_permissions(manage_channels=True)
    async def unhideall(self, ctx):
        count = 0
        for ch in ctx.guild.text_channels:
            try: await ch.set_permissions(ctx.guild.default_role, view_channel=None); count += 1
            except: pass
        await ctx.send(f"🍃 Unhidden {count} channels.")

    @commands.hybrid_command(name="slowmode")
    @commands.has_permissions(manage_channels=True)
    async def slowmode(self, ctx, seconds: int, channel: discord.TextChannel=None):
        target = channel or ctx.channel
        await target.edit(slowmode_delay=seconds)
        await ctx.send(f"🍃 Slowmode {'on' if seconds else 'off'} in {target.mention}.")

    @commands.hybrid_command(name="nuke")
    @commands.has_permissions(manage_channels=True)
    async def nuke(self, ctx, channel: discord.TextChannel=None):
        target = channel or ctx.channel
        new = await target.clone(reason=f"Nuked by {ctx.author}")
        await new.edit(position=target.position)
        await target.delete()
        await new.send(f"🍃 Channel nuked by {ctx.author.mention}.")

    @commands.hybrid_command(name="purge")
    @commands.has_permissions(manage_messages=True)
    async def purge(self, ctx, amount: int, user: discord.Member=None, *, contains: str=None):
        if amount < 1 or amount > 500: return await ctx.send("1-500.", ephemeral=True)
        await ctx.defer(ephemeral=True)
        deleted = 0
        def check(m):
            if user and m.author.id != user.id: return False
            if contains and contains.lower() not in m.content.lower(): return False
            return True
        while amount > 0:
            chunk = min(amount, 100)
            msgs = await ctx.channel.purge(limit=chunk, check=check, bulk=True)
            deleted += len(msgs); amount -= chunk
            if len(msgs) < chunk: break
        await ctx.send(f"🍃 Purged {deleted} messages.", delete_after=5)

    # ========== SETUP & LOGS ==========
    @commands.hybrid_command(name="modsetup")
    @commands.has_permissions(administrator=True)
    @commands.bot_has_permissions(administrator=True)
    async def modsetup(self, ctx):
        await ctx.defer(ephemeral=True)
        results = []
        db = Database()
        await db.execute("INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)", (ctx.guild.id,))
        jail_role = discord.utils.get(ctx.guild.roles, name="Jailed")
        if not jail_role:
            try: jail_role = await ctx.guild.create_role(name="Jailed"); results.append("✓ Jailed role created.")
            except: results.append("✗ Failed Jailed role.")
        jail_ch = discord.utils.get(ctx.guild.text_channels, name="jail")
        if not jail_ch:
            try: jail_ch = await ctx.guild.create_text_channel("jail"); results.append("✓ Jail channel created.")
            except: results.append("✗ Failed jail channel.")
        if jail_role and jail_ch:
            for ch in ctx.guild.channels:
                if ch != jail_ch:
                    try: await ch.set_permissions(jail_role, send_messages=False, speak=False)
                    except: pass
        rmute = discord.utils.get(ctx.guild.roles, name="Reaction Muted")
        if not rmute:
            try: rmute = await ctx.guild.create_role(name="Reaction Muted", permissions=discord.Permissions.none()); results.append("✓ Reaction Muted created.")
            except: results.append("✗ Failed Reaction Muted.")
        imute = discord.utils.get(ctx.guild.roles, name="Image Muted")
        if not imute:
            try: imute = await ctx.guild.create_role(name="Image Muted", permissions=discord.Permissions.none()); results.append("✓ Image Muted created.")
            except: results.append("✗ Failed Image Muted.")
        await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,jail_role_id,jail_channel_id,muted_role_id) VALUES (?,?,?,?)", (ctx.guild.id, jail_role.id if jail_role else None, jail_ch.id if jail_ch else None, rmute.id if rmute else None))
        await db.close()
        await ctx.send(f"🍃 Mod setup complete.\n"+"\n".join(results), ephemeral=True)

    @commands.hybrid_command(name="modlogs")
    async def modlogs(self, ctx, user: discord.Member):
        db = Database()
        rows = await db.fetchall("SELECT action,moderator_id,reason,duration,timestamp FROM modlogs WHERE guild_id=? AND user_id=? ORDER BY timestamp DESC LIMIT 20", (ctx.guild.id, user.id))
        await db.close()
        if not rows: return await ctx.send("No history.", ephemeral=True)
        embed = discord.Embed(title=f"Modlogs: {user.name}", color=Colors.MODERATION)
        for r in rows:
            mod = ctx.guild.get_member(r[1])
            detail = f"{r[0].upper()} by {mod.mention if mod else 'Unknown'}\n{r[2] or 'No reason'}"
            if r[3]: detail += f" | {r[3]}"
            ts = datetime.fromisoformat(r[4]) if isinstance(r[4], str) else r[4]
            detail += f"\n{format_date(ts)}"
            embed.add_field(name="Action", value=detail, inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="modlogschannel")
    @commands.has_permissions(administrator=True)
    async def modlogschannel(self, ctx, channel: discord.TextChannel):
        db = Database()
        await db.execute("UPDATE guild_config SET modlog_channel=? WHERE guild_id=?", (channel.id, ctx.guild.id))
        await db.close()
        await ctx.send(f"🍃 Modlog channel set to {channel.mention}.")

    @commands.hybrid_command(name="warnconfig")
    @commands.has_permissions(administrator=True)
    async def warnconfig(self, ctx, warn_count: int, action: str, duration: str="1h"):
        if action.lower() not in ("mute","kick","ban","none"): return await ctx.send("mute/kick/ban/none.", ephemeral=True)
        db = Database()
        if action.lower()=="none": await db.execute("DELETE FROM warn_thresholds WHERE guild_id=? AND warn_count=?", (ctx.guild.id, warn_count))
        else: await db.execute("INSERT OR REPLACE INTO warn_thresholds (guild_id,warn_count,action,duration) VALUES (?,?,?,?)", (ctx.guild.id, warn_count, action.lower(), duration))
        await db.close()
        await ctx.send(f"🍃 Threshold: {warn_count} warns → {action}.")

    @commands.hybrid_command(name="hardbanlist")
    @commands.has_permissions(ban_members=True)
    async def hardbanlist(self, ctx):
        db = Database()
        rows = await db.fetchall("SELECT user_id,reason FROM hardbans WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if not rows: return await ctx.send("No hardbans.", ephemeral=True)
        embed = discord.Embed(title="Hardbanned Users", color=Colors.ERROR)
        for r in rows:
            user = await self.bot.fetch_user(r[0])
            embed.add_field(name=str(user), value=r[1] or "No reason", inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @commands.hybrid_command(name="hardbanremove")
    @commands.has_permissions(ban_members=True)
    async def hardbanremove(self, ctx, user_id: str):
        db = Database()
        await db.execute("DELETE FROM hardbans WHERE guild_id=? AND user_id=?", (ctx.guild.id, int(user_id)))
        await db.close()
        await ctx.send("🍃 Hardban removed.", ephemeral=True)

    @commands.hybrid_command(name="roleall")
    @commands.has_permissions(manage_roles=True)
    async def roleall(self, ctx, role: discord.Role):
        """Add a role to all members in the server"""
        if role.is_default() or role.managed:
            return await ctx.send("Cannot add that role to everyone.", ephemeral=True)
        await ctx.defer(ephemeral=True)
        added = 0
        for member in ctx.guild.members:
            if not member.bot and role not in member.roles:
                try:
                    await member.add_roles(role, reason=f"Mass role add by {ctx.author}")
                    added += 1
                    await asyncio.sleep(0.5)  # Rate limit protection
                except:
                    pass
        await ctx.send(f"🍃 Added {role.mention} to {added} members.", ephemeral=True)

    @commands.hybrid_command(name="roleallremove")
    @commands.has_permissions(manage_roles=True)
    async def roleallremove(self, ctx, role: discord.Role):
        """Remove a role from all members in the server"""
        await ctx.defer(ephemeral=True)
        removed = 0
        for member in ctx.guild.members:
            if role in member.roles:
                try:
                    await member.remove_roles(role, reason=f"Mass role remove by {ctx.author}")
                    removed += 1
                    await asyncio.sleep(0.5)
                except:
                    pass
        await ctx.send(f"🍃 Removed {role.mention} from {removed} members.", ephemeral=True)

    @commands.hybrid_command(name="voicemove")
    @commands.has_permissions(move_members=True)
    async def voicemove(self, ctx, channel: discord.VoiceChannel):
        """Move all members from current voice channel to another"""
        if not ctx.author.voice or not ctx.author.voice.channel:
            return await ctx.send("You need to be in a voice channel.", ephemeral=True)
        old = ctx.author.voice.channel
        moved = 0
        for member in old.members:
            try:
                await member.move_to(channel, reason=f"Moved by {ctx.author}")
                moved += 1
                await asyncio.sleep(0.5)
            except:
                pass
        await ctx.send(f"🍃 Moved {moved} members to {channel.mention}.", ephemeral=True)

    @commands.hybrid_command(name="voicekick")
    @commands.has_permissions(move_members=True)
    async def voicekick(self, ctx, member: discord.Member):
        """Kick a member from voice channel"""
        if not member.voice or not member.voice.channel:
            return await ctx.send("That user is not in a voice channel.", ephemeral=True)
        await member.move_to(None, reason=f"Voice kicked by {ctx.author}")
        await ctx.send(f"🍃 Kicked {member.mention} from voice.", ephemeral=True)

    @commands.command(name="botname")
    @commands.is_owner()
    async def botname(self, ctx, *, name: str):
        await self.bot.user.edit(username=name)
        await ctx.send(f"🍃 Bot name: {name}.")

    @commands.command(name="botavatar")
    @commands.is_owner()
    async def botavatar(self, ctx, url: str=None):
        if not url and ctx.message.attachments: url = ctx.message.attachments[0].url
        if not url: return await ctx.send("Provide URL or image.")
        async with aiohttp.ClientSession() as s:
            async with s.get(url) as r:
                if r.status == 200: await self.bot.user.edit(avatar=await r.read()); await ctx.send("🍃 Avatar updated.")

    @commands.command(name="botstatus")
    @commands.is_owner()
    async def botstatus(self, ctx, status_type: str, *, text: str):
        types = {"playing":0,"watching":1,"listening":2,"streaming":3,"competing":4}
        if status_type.lower() not in types: return await ctx.send("Types: playing, watching, listening, streaming, competing.")
        activity = discord.Activity(type=discord.ActivityType(types[status_type.lower()]), name=text)
        await self.bot.change_presence(activity=activity)
        await ctx.send(f"🍃 Status set to {status_type} {text}.")

    # ========== AUTOMOD COMMANDS ==========
    @commands.hybrid_group(name="automod")
    @commands.has_permissions(manage_guild=True)
    async def automod(self, ctx):
        if ctx.invoked_subcommand is None:
            embed = discord.Embed(title="🍃 Automod", color=Colors.SECURITY)
            embed.description = (
                "`,,automod nsfw on|off [punish] [duration] [warning]` - NSFW/gore filter with IMAGE SCANNING\n"
                "`,,automod spam on|off [threshold] [action] [delete]`\n"
                "`,,automod caps on|off [threshold] [percent] [delete]`\n"
                "`,,automod links on|off [delete] [whitelist]`\n"
                "`,,automod invites on|off [delete] [whitelist]`\n"
                "`,,automod blacklist add|remove|list`\n"
                "`,,automod channels <#channels...|all>`\n"
                "`,,automod show`"
            )
            await ctx.send(embed=embed, ephemeral=True)

    @automod.command(name="nsfw")
    async def am_nsfw(self, ctx, state: str=None, punish: str=None, duration: str=None, *, warning: str=None):
        db = Database()
        if state and state.lower() in ("on","off"): 
            await db.execute("UPDATE guild_config SET automod_nsfw=? WHERE guild_id=?", (1 if state=="on" else 0, ctx.guild.id))
            await ctx.send(f"🍃 NSFW filter: {state.upper()} (scans text, images, and embeds)", ephemeral=True)
        if punish and punish.lower() in ("delete","mute","kick","ban"): 
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"nsfw_punish",punish.lower()))
        if duration: 
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"nsfw_mute_duration",duration))
        if warning: 
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"nsfw_warning",warning))
        await db.close()

    @automod.command(name="spam")
    async def am_spam(self, ctx, state: str=None, threshold: int=None, action: str=None, duration: str=None, delete: str=None):
        db = Database()
        if state and state.lower() in ("on","off"): await db.execute("UPDATE guild_config SET automod_spam=? WHERE guild_id=?", (1 if state=="on" else 0, ctx.guild.id))
        if threshold: await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"spam_threshold",str(threshold)))
        if action: await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"spam_action",action))
        if duration: await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"spam_duration",duration))
        if delete: await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"spam_delete","1" if delete.lower()=="yes" else "0"))
        await db.close()
        await ctx.send("🍃 Spam settings updated.", ephemeral=True)

    @automod.command(name="caps")
    async def am_caps(self, ctx, state: str=None, threshold: int=None, percent: int=None, delete: str=None):
        db = Database()
        if state and state.lower() in ("on","off"): await db.execute("UPDATE guild_config SET automod_caps=? WHERE guild_id=?", (1 if state=="on" else 0, ctx.guild.id))
        if threshold: await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"caps_threshold",str(threshold)))
        if percent: await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"caps_percent",str(percent)))
        if delete: await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"caps_delete","1" if delete.lower()=="yes" else "0"))
        await db.close()
        await ctx.send("🍃 Caps settings updated.", ephemeral=True)

    @automod.command(name="links")
    async def am_links(self, ctx, state: str=None, delete: str=None, whitelist: str=None):
        db = Database()
        if state and state.lower() in ("on","off"): await db.execute("UPDATE guild_config SET automod_links=? WHERE guild_id=?", (1 if state=="on" else 0, ctx.guild.id))
        if delete: await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"links_delete","1" if delete.lower()=="yes" else "0"))
        if whitelist: await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"links_whitelist",whitelist))
        await db.close()
        await ctx.send("🍃 Links settings updated.", ephemeral=True)

    @automod.command(name="invites")
    async def am_invites(self, ctx, state: str=None, delete: str=None, whitelist: str=None):
        db = Database()
        if state and state.lower() in ("on","off"): await db.execute("UPDATE guild_config SET automod_invites=? WHERE guild_id=?", (1 if state=="on" else 0, ctx.guild.id))
        if delete: await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"invites_delete","1" if delete.lower()=="yes" else "0"))
        if whitelist: await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"invites_whitelist",whitelist))
        await db.close()
        await ctx.send("🍃 Invites settings updated.", ephemeral=True)

    @automod.group(name="blacklist")
    async def am_blacklist(self, ctx):
        if ctx.invoked_subcommand is None: await ctx.send("`,,automod blacklist add|remove|list`", ephemeral=True)

    @am_blacklist.command(name="add")
    async def am_bl_add(self, ctx, *, word: str):
        db = Database()
        cur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (ctx.guild.id,))
        words = (cur['value']+"," if cur else "") + word.strip().lower()
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"blacklist_words",words))
        await db.execute("UPDATE guild_config SET automod_blacklist=1 WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send(f"🍃 `{word}` added to blacklist.", ephemeral=True)

    @am_blacklist.command(name="remove")
    async def am_bl_remove(self, ctx, *, word: str):
        db = Database()
        cur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (ctx.guild.id,))
        if cur:
            words = [w.strip() for w in cur['value'].split(',') if w.strip() != word.lower().strip()]
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"blacklist_words",",".join(words)))
            if not words: await db.execute("UPDATE guild_config SET automod_blacklist=0 WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        await ctx.send(f"🍃 `{word}` removed from blacklist.", ephemeral=True)

    @am_blacklist.command(name="list")
    async def am_bl_list(self, ctx):
        db = Database()
        cur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (ctx.guild.id,))
        await db.close()
        await ctx.send(f"🍃 Blacklist: {cur['value'] if cur else 'None'}", ephemeral=True)

    @automod.command(name="channels")
    async def am_channels(self, ctx, *, channels: str):
        db = Database()
        if channels.lower()=="all": await db.execute("DELETE FROM guild_settings WHERE guild_id=? AND setting='automod_channels'", (ctx.guild.id,))
        else:
            ids = [str(ch.id) for ch in ctx.message.channel_mentions]
            if ids: await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (ctx.guild.id,"automod_channels",",".join(ids)))
        await db.close()
        await ctx.send("🍃 Monitored channels updated.", ephemeral=True)

    @automod.command(name="show")
    async def am_show(self, ctx):
        db = Database()
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (ctx.guild.id,))
        nsfw_punish = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='nsfw_punish'", (ctx.guild.id,))
        spam_th = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_threshold'", (ctx.guild.id,))
        spam_act = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_action'", (ctx.guild.id,))
        caps_th = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_threshold'", (ctx.guild.id,))
        caps_pct = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_percent'", (ctx.guild.id,))
        ch = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='automod_channels'", (ctx.guild.id,))
        await db.close()
        embed = discord.Embed(title="🍃 Automod Settings", color=Colors.SECURITY)
        embed.add_field(name="NSFW (with image scan)", value=f"{'On' if config['automod_nsfw'] else 'Off'} | Punish: {nsfw_punish['value'] if nsfw_punish else 'delete'}")
        embed.add_field(name="Spam", value=f"{'On' if config['automod_spam'] else 'Off'} | Threshold: {spam_th['value'] if spam_th else '5'} | Action: {spam_act['value'] if spam_act else 'delete'}")
        embed.add_field(name="Caps", value=f"{'On' if config['automod_caps'] else 'Off'} | Threshold: {caps_th['value'] if caps_th else '10'} | %: {caps_pct['value'] if caps_pct else '70'}")
        embed.add_field(name="Links", value=f"{'On' if config['automod_links'] else 'Off'}")
        embed.add_field(name="Invites", value=f"{'On' if config['automod_invites'] else 'Off'}")
        embed.add_field(name="Blacklist", value=f"{'On' if config['automod_blacklist'] else 'Off'}")
        embed.add_field(name="Channels", value=ch['value'] if ch else "All")
        await ctx.send(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Moderation(bot))