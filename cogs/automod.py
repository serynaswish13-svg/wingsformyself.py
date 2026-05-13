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
        if message.author.guild_permissions.manage_messages:
            return
        
        db = Database()
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (message.guild.id,))
        if not config:
            await db.close()
            return
        
        # Jail check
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
                    await message.channel.send(f"{message.author.mention} 🚫 NSFW/gore blocked.", delete_after=5)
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
                        await message.channel.send(f"{message.author.mention} That word is blacklisted.", delete_after=5)
                        await db.close()
                        return
        
        # Spam filter
        if config.get('automod_spam', 0):
            await self._check_spam(message)
        
        # Caps filter
        if config.get('automod_caps', 0):
            await self._check_caps(message)
        
        # Links filter
        if config.get('automod_links', 0):
            await self._check_links(message)
        
        # Invites filter
        if config.get('automod_invites', 0):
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
                from utils.formatters import parse_duration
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
            await db.close()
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
            await message.channel.send(f"{message.author.mention} Links are not allowed.", delete_after=5)

    async def _check_invites(self, message):
        if "discord.gg/" in message.content:
            try:
                await message.delete()
            except:
                pass
            await message.channel.send(f"{message.author.mention} Invites are not allowed.", delete_after=5)


async def setup(bot):
    await bot.add_cog(AutoMod(bot))