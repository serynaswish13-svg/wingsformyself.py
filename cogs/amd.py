import discord
from discord.ext import commands
from systems.database import Database
from datetime import datetime, timedelta
import asyncio
import aiohttp
import re

NSFW_KEYWORDS = [
    'porn', 'xxx', 'nsfw', 'nude', 'naked', 'sex', 'fuck', 'dick', 'cock',
    'pussy', 'vagina', 'penis', 'boobs', 'tits', 'ass', 'anal', 'blowjob',
    'handjob', 'cum', 'orgasm', 'rape', 'bestiality', 'incest', 'gore', 'blood',
    'kill', 'murder', 'violent', 'corpse', 'decap', 'mutilat', 'dismember',
    'dead body', 'execution', 'torture', 'self harm', 'suicide', 'death',
    '18+', 'not safe for work', 'gore warning', 'blood warning'
]

class AutoMod(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.spam_cache = {}
        self.nsfw_api_url = "https://nsfwcheckers.com/api/check"

    # ========== CHANNEL MUTE HELPERS ==========
    
    async def is_user_channel_muted(self, channel, user):
        """Check if a user is muted in a specific channel"""
        db = Database()
        row = await db.fetch(
            "SELECT release_at FROM channel_mutes WHERE channel_id=? AND user_id=?",
            (channel.id, user.id)
        )
        await db.close()
        
        if not row:
            return False
        
        # Check if expired
        release_at = row['release_at'] if hasattr(row, 'keys') else row[0]
        if release_at and datetime.fromisoformat(release_at) < datetime.utcnow():
            return False
        
        return True

    # ========== WHITELIST/BLACKLIST HELPERS ==========
    
    async def is_whitelisted(self, guild_id, target_id, target_type):
        """Check if a user/role/channel is whitelisted"""
        db = Database()
        result = await db.fetch(
            "SELECT * FROM automod_whitelist WHERE guild_id=? AND target_id=? AND target_type=?",
            (guild_id, target_id, target_type)
        )
        await db.close()
        return result is not None

    async def is_blacklisted(self, guild_id, target_id, target_type):
        """Check if a user/role/channel is blacklisted"""
        db = Database()
        result = await db.fetch(
            "SELECT * FROM automod_blacklist WHERE guild_id=? AND target_id=? AND target_type=?",
            (guild_id, target_id, target_type)
        )
        await db.close()
        return result is not None

    async def should_scan_message(self, message):
        """Check if message should be scanned based on whitelist/blacklist"""
        # Check user blacklist
        if await self.is_blacklisted(message.guild.id, message.author.id, 'user'):
            return False
        
        # Check channel blacklist
        if await self.is_blacklisted(message.guild.id, message.channel.id, 'channel'):
            return False
        
        # Check role blacklist for user
        for role in message.author.roles:
            if await self.is_blacklisted(message.guild.id, role.id, 'role'):
                return False
        
        # Check user whitelist (overrides)
        if await self.is_whitelisted(message.guild.id, message.author.id, 'user'):
            return True
        
        # Check channel whitelist
        if await self.is_whitelisted(message.guild.id, message.channel.id, 'channel'):
            return True
        
        # Check role whitelist for user
        for role in message.author.roles:
            if await self.is_whitelisted(message.guild.id, role.id, 'role'):
                return True
        
        # Default: scan if no whitelist/blacklist rules
        return True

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

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        
        # ========== CHANNEL MUTE CHECK (HIGHEST PRIORITY) ==========
        if await self.is_user_channel_muted(message.channel, message.author):
            try:
                await message.delete()
                await message.channel.send(f"{message.author.mention} [ YOU ARE MUTED IN THIS CHANNEL ]", delete_after=5)
            except:
                pass
            return
        # ===========================================================
        
        if message.author.guild_permissions.manage_messages:
            return
        
        # Check whitelist/blacklist first
        if not await self.should_scan_message(message):
            return
        
        db = Database()
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (message.guild.id,))
        if not config:
            await db.close()
            return
        
        config_dict = dict(config) if config else {}
        
        # Jail check
        jail_role_id = config_dict.get('jail_role_id')
        if jail_role_id:
            jail_role = message.guild.get_role(jail_role_id)
            if jail_role and jail_role in message.author.roles:
                jail_channel_id = config_dict.get('jail_channel_id')
                if not jail_channel_id or message.channel.id != jail_channel_id:
                    try:
                        await message.delete()
                    except:
                        pass
                    await db.close()
                    return
        
        # NSFW filter
        if config_dict.get('automod_nsfw', 0):
            is_violation, reason = await self.check_message_for_nsfw(message)
            if is_violation:
                try:
                    await message.delete()
                    await message.channel.send(f"{message.author.mention} [ NSFW BLOCKED ]", delete_after=5)
                except:
                    pass
                await db.close()
                return
        
        # Blacklist word filter
        if config_dict.get('automod_blacklist', 0):
            words = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (message.guild.id,))
            if words:
                words_dict = dict(words) if words else {}
                blacklist_words = words_dict.get('value', '')
                for word in blacklist_words.lower().split(','):
                    word = word.strip()
                    if word and word in message.content.lower():
                        try:
                            await message.delete()
                        except:
                            pass
                        await message.channel.send(f"{message.author.mention} [ BLACKLISTED WORD ]", delete_after=5)
                        await db.close()
                        return
        
        # Spam filter
        if config_dict.get('automod_spam', 0):
            await self._check_spam(message)
        
        # Caps filter
        if config_dict.get('automod_caps', 0):
            await self._check_caps(message)
        
        # Links filter
        if config_dict.get('automod_links', 0):
            await self._check_links(message)
        
        # Invites filter
        if config_dict.get('automod_invites', 0):
            await self._check_invites(message)
        
        await db.close()

    async def _check_spam(self, message):
        key = f"{message.guild.id}-{message.author.id}"
        now = datetime.utcnow()
        db = Database()
        threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_threshold'", (message.guild.id,))
        if not threshold:
            await db.close()
            return
        
        threshold_dict = dict(threshold) if threshold else {}
        limit = int(threshold_dict.get('value', 5))
        
        if key not in self.spam_cache:
            self.spam_cache[key] = []
        
        self.spam_cache[key] = [t for t in self.spam_cache[key] if (now - t).total_seconds() < 5]
        self.spam_cache[key].append(now)
        
        if len(self.spam_cache[key]) >= limit:
            self.spam_cache[key] = []
            action_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_action'", (message.guild.id,))
            action_dict = dict(action_data) if action_data else {}
            action = action_dict.get('value', 'delete')
            
            if action == "delete":
                try:
                    await message.delete()
                except:
                    pass
            elif action == "mute":
                dur_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_duration'", (message.guild.id,))
                from utils.formatters import parse_duration
                dur_dict = dict(dur_data) if dur_data else {}
                secs = parse_duration(dur_dict.get('value', '10m')) if dur_data else 600
                if secs:
                    await message.author.timeout(discord.utils.utcnow() + timedelta(seconds=secs), reason="Spam")
            elif action == "kick":
                await message.author.kick(reason="Spam")
            elif action == "ban":
                await message.author.ban(reason="Spam", delete_message_days=1)
            
            warn_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_warning'", (message.guild.id,))
            warn_dict = dict(warn_data) if warn_data else {}
            warning = warn_dict.get('value', 'Stop spamming.')
            await message.channel.send(f"{message.author.mention} {warning}", delete_after=5)
        
        await db.close()

    async def _check_caps(self, message):
        db = Database()
        caps_threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_threshold'", (message.guild.id,))
        if not caps_threshold:
            await db.close()
            return
        
        caps_dict = dict(caps_threshold) if caps_threshold else {}
        threshold = int(caps_dict.get('value', 30))
        
        if len(message.content) >= threshold:
            percent_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_percent'", (message.guild.id,))
            percent_dict = dict(percent_data) if percent_data else {}
            required = int(percent_dict.get('value', 70))
            caps = sum(1 for c in message.content if c.isupper())
            if len(message.content) > 0 and (caps / len(message.content)) * 100 >= required:
                try:
                    await message.delete()
                except:
                    pass
                warn_data = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_warning'", (message.guild.id,))
                warn_dict = dict(warn_data) if warn_data else {}
                warning = warn_dict.get('value', 'Too many caps.')
                await message.channel.send(f"{message.author.mention} {warning}", delete_after=5)
        
        await db.close()

    async def _check_links(self, message):
        if "http" in message.content or "discord.gg" in message.content:
            try:
                await message.delete()
            except:
                pass
            await message.channel.send(f"{message.author.mention} [ LINKS NOT ALLOWED ]", delete_after=5)

    async def _check_invites(self, message):
        if "discord.gg/" in message.content:
            try:
                await message.delete()
            except:
                pass
            await message.channel.send(f"{message.author.mention} [ INVITES NOT ALLOWED ]", delete_after=5)

    # ========== REST OF YOUR COMMANDS (automod, wl, bl, etc.) ==========
    # ... (keep all your existing commands here) ...


async def setup(bot):
    await bot.add_cog(AutoMod(bot))