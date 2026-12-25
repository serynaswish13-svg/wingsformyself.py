import re
from datetime import timedelta
from typing import Optional

import discord
from discord.ext import commands

from config import Colors
from utils.checks import has_fake_permission
from utils.formatters import parse_duration

ACTIONS = ("delete", "mute", "kick", "ban")
FILTERS = {"nsfw": "NSFW words", "spam": "Spam", "caps": "Caps", "links": "Links",
           "invites": "Invites", "blacklist": "Blacklisted words"}
# Whole words only, so "class" or "document" never match. Add your own with ,,am word add
NSFW_WORDS = ("porn", "porno", "pornhub", "xxx", "nsfw", "nudes", "blowjob", "handjob",
              "creampie", "cumshot", "hentai", "bestiality")
INVITE = re.compile(r"(discord\.gg|discord(app)?\.com/invite)/\S+", re.I)
LINK = re.compile(r"https?://([^/\s>]+)\S*", re.I)
GIF_SITES = ("tenor.com", "giphy.com")
INVISIBLE = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
SPAM_WINDOW = 5      # seconds, for too many messages
REPEAT_WINDOW = 30   # seconds, for the same message in several channels
REPEAT_CHANNELS = 3


def number(value, default: int) -> int:
    return int(value) if str(value or "").isdecimal() else default


def word_found(words, text: str) -> Optional[str]:
    """Whole-word match. A trailing * also matches longer words (bad* finds badly)."""
    for word in words:
        stem = word.rstrip("*")
        if stem:
            end = "" if word.endswith("*") else r"(?!\w)"
            if re.search(rf"(?<!\w){re.escape(stem)}{end}", text):
                return word
    return None


def detect(content: str, filenames, config: dict, settings: dict, age_restricted: bool):
    """Return (filter, detail) for the first content filter that matches, else None."""
    text = INVISIBLE.sub("", content).lower()
    if config.get("automod_blacklist"):
        words = [w.strip() for w in (settings.get("blacklist_words") or "").lower().split(",")]
        if word := word_found(words, text):
            return "blacklist", word
    if config.get("automod_nsfw") and not age_restricted:
        names = " ".join(filenames).lower().replace("_", " ")
        if word := word_found(NSFW_WORDS, f"{text} {names}"):
            return "nsfw", word
    if config.get("automod_invites") and INVITE.search(text):
        return "invites", "invite link"
    if config.get("automod_links"):
        for match in LINK.finditer(text):
            host = match.group(1)
            if not any(host == site or host.endswith("." + site) for site in GIF_SITES):
                return "links", host
    if config.get("automod_caps"):
        letters = [c for c in content if c.isalpha()]
        if len(content) >= number(settings.get("caps_threshold"), 10) and len(letters) >= 5:
            percent = 100 * sum(c.isupper() for c in letters) / len(letters)
            if percent >= number(settings.get("caps_percent"), 70):
                return "caps", f"{percent:.0f}% caps"
    return None


class AutoMod(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.recent = {}  # (guild_id, user_id) -> [(time, channel_id, text, message)]

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        if not ctx.author.guild_permissions.administrator:
            raise commands.MissingPermissions(["administrator"])
        return True

    # ========== DATA ==========
    async def config(self, guild_id: int) -> dict:
        return await self.bot.db.fetchone("SELECT * FROM guild_config WHERE guild_id = ?", (guild_id,)) or {}

    async def settings(self, guild_id: int) -> dict:
        rows = await self.bot.db.fetchall("SELECT setting, value FROM guild_settings WHERE guild_id = ?", (guild_id,))
        return {r["setting"]: r["value"] for r in rows}

    async def save(self, guild_id: int, setting: str, value: str):
        await self.bot.db.execute(
            "INSERT INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, setting) DO UPDATE SET value = excluded.value", (guild_id, setting, value))

    async def listed(self, table: str, guild_id: int) -> set:
        rows = await self.bot.db.fetchall(
            f"SELECT target_type, target_id FROM {table} WHERE guild_id = ?", (guild_id,))
        return {(r["target_type"], r["target_id"]) for r in rows}

    async def skips(self, message) -> bool:
        """Watched targets are always scanned. Otherwise staff and exempt targets are skipped."""
        channel = message.channel
        ids = {("user", message.author.id), ("channel", channel.id),
               ("channel", getattr(channel, "parent_id", None))}
        ids |= {("role", role.id) for role in message.author.roles}
        if ids & await self.listed("automod_whitelist", message.guild.id):
            return False
        return (message.author.guild_permissions.manage_messages
                or bool(ids & await self.listed("automod_blacklist", message.guild.id)))

    # ========== SCANNING ==========
    def flood(self, message, limit: int):
        """Return (messages, why) when someone is flooding or pasting across channels."""
        now = message.created_at.timestamp()
        if len(self.recent) > 2000:  # forget people who have gone quiet
            self.recent = {k: v for k, v in self.recent.items() if now - v[-1][0] < REPEAT_WINDOW}
        key = (message.guild.id, message.author.id)
        history = [h for h in self.recent.get(key, []) if now - h[0] < REPEAT_WINDOW]
        text = message.content.strip().lower()
        history.append((now, message.channel.id, text, message))
        self.recent[key] = history

        burst = [h for h in history if now - h[0] < SPAM_WINDOW]
        same = [h for h in history if h[2] == text] if len(text) >= 15 else []
        if len({h[1] for h in same}) >= REPEAT_CHANNELS:
            found, why = same, f"same message in {REPEAT_CHANNELS}+ channels"
        elif len(burst) >= limit:
            found, why = burst, f"{len(burst)} messages in {SPAM_WINDOW} seconds"
        else:
            return None
        self.recent[key] = []
        return [h[3] for h in found], why

    @commands.Cog.listener()
    async def on_message(self, message):
        await self.scan(message, count_spam=True)

    @commands.Cog.listener()
    async def on_message_edit(self, before, after):
        if before.content != after.content:  # stops "post clean, then edit" tricks
            await self.scan(after, count_spam=False)

    async def scan(self, message, count_spam: bool):
        if message.guild is None or message.author.bot or not isinstance(message.author, discord.Member):
            return
        config = await self.config(message.guild.id)
        if not any(config.get(f"automod_{name}") for name in FILTERS) or await self.skips(message):
            return
        settings = await self.settings(message.guild.id)

        if count_spam and config.get("automod_spam"):
            limit = max(2, number(settings.get("spam_threshold"), 5))
            if found := self.flood(message, limit):
                messages, why = found
                for old in messages:
                    await self.remove(old)
                await self.punish(message, "spam", why, settings.get("spam_action"),
                                  settings.get("spam_duration"), settings.get("spam_warning"))
                return

        hit = detect(message.content, [a.filename for a in message.attachments], config, settings,
                     getattr(message.channel, "is_nsfw", lambda: False)())
        if not hit:
            return
        name, detail = hit
        await self.remove(message)
        nsfw = name == "nsfw"
        await self.punish(message, name, detail, settings.get("nsfw_punish") if nsfw else None,
                          settings.get("nsfw_mute_duration") if nsfw else None,
                          settings.get(f"{name}_warning"))

    async def remove(self, message):
        try:
            await message.delete()
        except discord.HTTPException:
            pass  # already gone, or no permission

    async def punish(self, message, name, detail, action, duration, warning):
        member, guild = message.author, message.guild
        action = action if action in ACTIONS else "delete"
        if action != "delete" and await has_fake_permission(
                self.bot, member, guild, f"immune_{'mute' if action == 'mute' else action}"):
            action = "delete"
        reason = f"Automod: {FILTERS[name]} ({detail})"[:500]
        seconds = None
        try:
            if action == "mute":
                seconds = min(int(parse_duration(duration or "10m") or 600), 28 * 86400)
                await member.timeout(timedelta(seconds=seconds), reason=reason)
            elif action == "kick":
                await member.kick(reason=reason)
            elif action == "ban":
                await member.ban(reason=reason, delete_message_seconds=86400)
        except discord.HTTPException:
            action = "delete"  # the bot's role is too low
        if action != "delete":
            await self.bot.logging.log_mod_action(
                guild, "timeout" if action == "mute" else action, member, guild.me, reason,
                f"{seconds // 60}m" if seconds else None)
        try:
            await message.channel.send(
                f"{member.mention} {warning or f'Message removed: {FILTERS[name].lower()}.'}"[:2000],
                delete_after=5, allowed_mentions=discord.AllowedMentions(everyone=False, roles=False))
        except discord.HTTPException:
            pass

    # ========== COMMANDS ==========
    @commands.hybrid_group(name="automod", aliases=["am"], fallback="status")
    async def automod(self, ctx):
        """Show what automod is doing."""
        config, settings = await self.config(ctx.guild.id), await self.settings(ctx.guild.id)
        lines = [f"{'🟢' if config.get(f'automod_{k}') else '⚫'} {label} (`{k}`)" for k, label in FILTERS.items()]
        embed = discord.Embed(title="Automod", description="\n".join(lines), color=Colors.PRIMARY)
        embed.add_field(name="Spam", inline=False, value=(
            f"{number(settings.get('spam_threshold'), 5)} messages in {SPAM_WINDOW}s → "
            f"{settings.get('spam_action') or 'delete'}"))
        embed.add_field(name="NSFW words", value=f"→ {settings.get('nsfw_punish') or 'delete'}", inline=False)
        embed.set_footer(text=f"{ctx.clean_prefix}am nsfw on • am word add • am exempt • am test")
        await ctx.send(embed=embed, ephemeral=True)

    async def toggle(self, ctx, name: str, state: str):
        if state.lower() not in ("on", "off"):
            return await ctx.send(f"❌ Use `on` or `off`.", ephemeral=True)
        column = f"automod_{name}"  # name is always one of FILTERS
        await ctx.bot.db.execute(
            f"INSERT INTO guild_config (guild_id, {column}) VALUES (?, ?) "
            f"ON CONFLICT(guild_id) DO UPDATE SET {column} = excluded.{column}",
            (ctx.guild.id, int(state.lower() == "on")))
        await ctx.send(f"✅ {FILTERS[name]} filter is now **{state.lower()}**.", ephemeral=True)

    @automod.command(name="nsfw")
    async def nsfw(self, ctx, state: str):
        """Turn the NSFW word filter on or off."""
        await self.toggle(ctx, "nsfw", state)

    @automod.command(name="spam")
    async def spam(self, ctx, state: str):
        """Turn the spam filter on or off."""
        await self.toggle(ctx, "spam", state)

    @automod.command(name="caps")
    async def caps(self, ctx, state: str):
        """Turn the caps filter on or off."""
        await self.toggle(ctx, "caps", state)

    @automod.command(name="links")
    async def links(self, ctx, state: str):
        """Turn the link filter on or off (GIFs stay allowed)."""
        await self.toggle(ctx, "links", state)

    @automod.command(name="invites")
    async def invites(self, ctx, state: str):
        """Turn the invite filter on or off."""
        await self.toggle(ctx, "invites", state)

    @automod.command(name="blacklist")
    async def blacklist(self, ctx, state: str):
        """Turn the blacklisted word filter on or off."""
        await self.toggle(ctx, "blacklist", state)

    @automod.command(name="word")
    async def word(self, ctx, action: str = "list", *, word: str = ""):
        """Manage blacklisted words: add, remove or list. End with * to match longer words."""
        current = [w for w in ((await self.settings(ctx.guild.id)).get("blacklist_words") or "").split(",") if w]
        word = word.strip().lower()[:100]
        action = action.lower()
        if action == "list":
            return await ctx.send(("||" + ", ".join(current) + "||")[:2000] if current else "No blacklisted words.",
                                  ephemeral=True)
        if action not in ("add", "remove") or not word.rstrip("*") or "," in word:
            return await ctx.send("❌ Use `am word add <word>`, `am word remove <word>` or `am word list`.",
                                  ephemeral=True)
        updated = [w for w in current if w != word] + ([word] if action == "add" else [])
        await self.save(ctx.guild.id, "blacklist_words", ",".join(updated))
        if ctx.interaction is None:
            await self.remove(ctx.message)  # don't leave the word on screen
        if action == "add":
            await ctx.send("✅ Word added. Turn the filter on with `am blacklist on`.", ephemeral=True)
        else:
            await ctx.send("✅ Word removed.", ephemeral=True)

    @automod.command(name="nsfwpunish")
    async def nsfwpunish(self, ctx, action: str, duration: str = "1h"):
        """What happens for NSFW words: delete, mute, kick or ban."""
        await self.set_action(ctx, "nsfw_punish", "nsfw_mute_duration", action.lower(), duration)

    @automod.command(name="spamaction")
    async def spamaction(self, ctx, action: str, duration: str = "10m"):
        """What happens for spam: delete, mute, kick or ban."""
        await self.set_action(ctx, "spam_action", "spam_duration", action.lower(), duration)

    async def set_action(self, ctx, key, duration_key, action, duration):
        if action not in ACTIONS:
            return await ctx.send("❌ Choose delete, mute, kick or ban.", ephemeral=True)
        if action == "mute" and not parse_duration(duration):
            return await ctx.send("❌ Use a duration like 10m, 2h or 1d.", ephemeral=True)
        await self.save(ctx.guild.id, key, action)
        await self.save(ctx.guild.id, duration_key, duration)
        extra = f" for {duration}" if action == "mute" else ""
        await ctx.send(f"✅ Set to **{action}**{extra}.", ephemeral=True)

    @automod.command(name="spamthreshold")
    async def spamthreshold(self, ctx, amount: commands.Range[int, 2, 20]):
        """How many messages in 5 seconds counts as spam."""
        await self.save(ctx.guild.id, "spam_threshold", str(amount))
        await ctx.send(f"✅ Spam is now {amount} messages in {SPAM_WINDOW} seconds.", ephemeral=True)

    async def flip(self, ctx, table, other, targets):
        """Add each target to the list, or take it off if it is already there."""
        lines = []
        for kind, target in zip(("user", "role", "channel"), targets):
            if target is None:
                continue
            key = (ctx.guild.id, target.id, kind)
            where = "WHERE guild_id = ? AND target_id = ? AND target_type = ?"
            removed = await self.bot.db.execute(f"DELETE FROM {table} {where}", key)
            if removed.rowcount:
                lines.append(f"➖ {target.mention} removed")
                continue
            await self.bot.db.execute(f"DELETE FROM {other} {where}", key)
            await self.bot.db.execute(
                f"INSERT INTO {table} (guild_id, target_id, target_type, added_by) VALUES (?, ?, ?, ?)",
                (*key, ctx.author.id))
            lines.append(f"➕ {target.mention} added")
        await ctx.send("\n".join(lines) or "❌ Mention a member, role or channel.", ephemeral=True,
                       allowed_mentions=discord.AllowedMentions.none())

    @automod.command(name="exempt")
    async def exempt(self, ctx, member: Optional[discord.Member] = None, role: Optional[discord.Role] = None,
                     channel: Optional[discord.TextChannel] = None):
        """Toggle whether automod ignores a member, role or channel."""
        await self.flip(ctx, "automod_blacklist", "automod_whitelist", (member, role, channel))

    @automod.command(name="watch")
    async def watch(self, ctx, member: Optional[discord.Member] = None, role: Optional[discord.Role] = None,
                    channel: Optional[discord.TextChannel] = None):
        """Toggle always scanning a member, role or channel, even for staff."""
        await self.flip(ctx, "automod_whitelist", "automod_blacklist", (member, role, channel))

    @automod.command(name="list")
    async def list_targets(self, ctx):
        """Show exempt and watched members, roles and channels."""
        mentions = {"user": "<@{}>", "role": "<@&{}>", "channel": "<#{}>"}
        embed = discord.Embed(title="Automod lists", color=Colors.PRIMARY)
        for title, table in (("Ignored", "automod_blacklist"), ("Always scanned", "automod_whitelist")):
            items = [mentions[k].format(i) for k, i in await self.listed(table, ctx.guild.id) if k in mentions]
            embed.add_field(name=title, value=" ".join(items[:40]) or "Nothing", inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @automod.command(name="test")
    async def test(self, ctx, *, text: str):
        """Check which filter would catch some text, without punishing anyone."""
        hit = detect(text, [], await self.config(ctx.guild.id), await self.settings(ctx.guild.id), False)
        result = f"🚫 Caught by **{FILTERS[hit[0]]}** (||{hit[1]}||)." if hit else "✅ No filter would catch that."
        if ctx.interaction is None:
            await self.remove(ctx.message)
        await ctx.send(result, ephemeral=True)


async def setup(bot):
    await bot.add_cog(AutoMod(bot))
