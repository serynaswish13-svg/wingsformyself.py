import random
import re
import time
from datetime import datetime, timezone
from typing import Optional

import discord
from discord.ext import commands

from config import Colors
from utils.checks import has_fake_permission

MATCH_TYPES = ("exact", "contains", "word", "startswith", "endswith", "wildcard")
MAX_EACH = 50
TABLES = {"responder": "autoresponders", "react": "autoreacts"}


def matches(content: str, trigger: str, kind: str) -> bool:
    text, wanted = content.lower().strip(), trigger.lower()
    if not text or not wanted:
        return False
    if kind == "exact":
        return text == wanted
    if kind == "contains":
        return wanted in text
    if kind == "word":
        return re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", text) is not None
    if kind == "startswith":
        return text.startswith(wanted)
    if kind == "endswith":
        return text.endswith(wanted)
    if kind == "wildcard":  # * stands for anything; checked piece by piece so it can't stall the bot
        first, *rest = wanted.split("*")
        if not rest:
            return text == first
        last = rest.pop()
        if not text.startswith(first) or not text.endswith(last) or len(text) < len(first) + len(last):
            return False
        position, end = len(first), len(text) - len(last)
        for piece in rest:
            position = text.find(piece, position, end)
            if position < 0:
                return False
            position += len(piece)
        return True
    return False  # old "regex" entries are switched off


def fill(response: str, message: discord.Message) -> str:
    now = datetime.now(timezone.utc)
    values = {
        "{user}": message.author.mention, "{user.id}": str(message.author.id),
        "{username}": message.author.name, "{user.name}": message.author.name,
        "{user.display_name}": message.author.display_name, "{server}": message.guild.name,
        "{guild}": message.guild.name, "{channel}": message.channel.mention,
        "{channel.name}": getattr(message.channel, "name", ""),
        "{time}": f"<t:{int(now.timestamp())}:t>", "{date}": f"<t:{int(now.timestamp())}:D>",
    }
    # ";;" separates alternatives, one is picked at random
    text = random.choice([part.strip() for part in response.split(";;") if part.strip()] or [response])
    for key, value in values.items():
        text = text.replace(key, value)
    return text[:2000]


class AutoResponders(commands.Cog):
    """Automatic replies and reactions."""

    def __init__(self, bot):
        self.bot = bot
        self.cache = {}      # guild_id -> (loaded_at, responders, reacts)
        self.cooldowns = {}  # (responder_id, user_id) -> time

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        if ctx.author.guild_permissions.manage_messages or await has_fake_permission(
                self.bot, ctx.author, ctx.guild, "manage_autoresponders"):
            return True
        raise commands.MissingPermissions(["manage_messages"])

    async def entries(self, guild_id: int):
        cached = self.cache.get(guild_id)
        if not cached or time.monotonic() - cached[0] > 60:
            rows = [await self.bot.db.fetchall(
                f"SELECT * FROM {table} WHERE guild_id = ? AND enabled = 1 ORDER BY id", (guild_id,))
                for table in TABLES.values()]
            cached = self.cache[guild_id] = (time.monotonic(), *rows)
        return cached[1], cached[2]

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        responders, reacts = await self.entries(message.guild.id)
        here = (None, 0, message.channel.id)

        for item in responders:
            if item["channel_id"] in here and matches(message.content, item["trigger_text"], item["match_type"]):
                key, now = (item["id"], message.author.id), time.monotonic()
                if now - self.cooldowns.get(key, -1e9) < (item["cooldown"] or 0):
                    continue
                if len(self.cooldowns) > 5000:
                    self.cooldowns.clear()
                self.cooldowns[key] = now
                text = fill(item["response_text"], message)
                mentions = discord.AllowedMentions(everyone=False, roles=False, users=True)
                try:
                    if item["is_embed"]:
                        await message.channel.send(embed=discord.Embed(description=text, color=Colors.PRIMARY))
                    else:
                        await message.channel.send(text, allowed_mentions=mentions)
                except discord.HTTPException as e:
                    print(f"Auto responder {item['id']} failed: {e}")
                break  # only the first reply

        emojis = [r["emoji"] for r in reacts if r["channel_id"] in here
                  and matches(message.content, r["trigger_text"], r["match_type"])]
        for emoji in list(dict.fromkeys(emojis))[:3]:
            try:
                await message.add_reaction(emoji)
            except discord.HTTPException:
                pass

    # ========== SHARED COMMAND HELPERS ==========
    async def reply(self, ctx, text: str):
        await ctx.send(text, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    async def change(self, ctx, kind: str, item_id: int, column: str, value, done: str):
        """Update one column. Table and column names only ever come from this file."""
        result = await self.bot.db.execute(
            f"UPDATE {TABLES[kind]} SET {column} = ? WHERE id = ? AND guild_id = ?", (value, item_id, ctx.guild.id))
        self.cache.pop(ctx.guild.id, None)
        await self.reply(ctx, done if result.rowcount else "❌ Nothing with that ID.")

    async def toggle(self, ctx, kind: str, item_id: int):
        row = await self.bot.db.fetchone(
            f"SELECT enabled FROM {TABLES[kind]} WHERE id = ? AND guild_id = ?", (item_id, ctx.guild.id))
        if not row:
            return await self.reply(ctx, "❌ Nothing with that ID.")
        new = 0 if row["enabled"] else 1
        await self.change(ctx, kind, item_id, "enabled", new, f"✅ #{item_id} is now {'on' if new else 'off'}.")

    async def delete(self, ctx, kind: str, item_id: int):
        result = await self.bot.db.execute(
            f"DELETE FROM {TABLES[kind]} WHERE id = ? AND guild_id = ?", (item_id, ctx.guild.id))
        self.cache.pop(ctx.guild.id, None)
        await self.reply(ctx, "✅ Removed." if result.rowcount else "❌ Nothing with that ID.")

    async def full(self, ctx, table: str) -> bool:
        if await self.bot.db.fetchval(f"SELECT COUNT(*) FROM {table} WHERE guild_id = ?", (ctx.guild.id,)) < MAX_EACH:
            return False
        await self.reply(ctx, f"❌ Limit of {MAX_EACH} reached.")
        return True

    async def show(self, ctx, kind: str, title: str, describe):
        rows = await self.bot.db.fetchall(
            f"SELECT * FROM {TABLES[kind]} WHERE guild_id = ? ORDER BY id", (ctx.guild.id,))
        lines = []
        for r in rows:
            where = f" in <#{r['channel_id']}>" if r["channel_id"] else ""
            old = " ⚠️ regex no longer supported" if r["match_type"] == "regex" else ""
            lines.append(f"{'🟢' if r['enabled'] else '⚫'} **#{r['id']}** {r['match_type']}{where}: "
                         f"`{r['trigger_text'][:40]}` → {describe(r)}{old}")
        pages, page = [], ""
        for line in lines:
            if len(page) + len(line) > 3900:
                pages.append(page)
                page = ""
            page += line + "\n"
        for number, text in enumerate((pages + [page])[:3], 1):
            await ctx.send(embed=discord.Embed(title=title if number == 1 else None, color=Colors.PRIMARY,
                                               description=text or "Nothing set up yet."), ephemeral=True)

    # ========== AUTO RESPONDERS ==========
    @commands.hybrid_group(name="autoresponder", aliases=["ar", "ars"], fallback="list")
    async def autoresponder(self, ctx):
        """List automatic replies."""
        await self.show(ctx, "responder", "🤖 Auto responders", lambda r: r["response_text"][:50])

    @autoresponder.command(name="add")
    async def ar_add(self, ctx, trigger: str, *, response: str):
        """Add a reply. Put ;; between answers to pick one at random."""
        if len(trigger) > 200 or len(response) > 2000:
            return await self.reply(ctx, "❌ Trigger max 200 characters, response max 2000.")
        if await self.full(ctx, "autoresponders"):
            return
        cursor = await self.bot.db.execute(
            "INSERT INTO autoresponders (guild_id, trigger_text, response_text) VALUES (?, ?, ?)",
            (ctx.guild.id, trigger, response))
        self.cache.pop(ctx.guild.id, None)
        await self.reply(ctx, f"✅ Added #{cursor.lastrowid}. It matches the exact message; "
                              f"change that with `autoresponder type {cursor.lastrowid} contains`.")

    @autoresponder.command(name="edit")
    async def ar_edit(self, ctx, item_id: int, *, response: str):
        """Change a reply's text."""
        await self.change(ctx, "responder", item_id, "response_text", response[:2000], "✅ Updated.")

    @autoresponder.command(name="type")
    async def ar_type(self, ctx, item_id: int, match_type: str):
        """exact, contains, word, startswith, endswith or wildcard."""
        if match_type.lower() not in MATCH_TYPES:
            return await self.reply(ctx, "❌ Choose: " + ", ".join(MATCH_TYPES))
        await self.change(ctx, "responder", item_id, "match_type", match_type.lower(), "✅ Updated.")

    @autoresponder.command(name="channel")
    async def ar_channel(self, ctx, item_id: int, channel: Optional[discord.TextChannel] = None):
        """Limit a reply to one channel (leave empty for all)."""
        await self.change(ctx, "responder", item_id, "channel_id", channel.id if channel else None, "✅ Updated.")

    @autoresponder.command(name="cooldown")
    async def ar_cooldown(self, ctx, item_id: int, seconds: commands.Range[int, 0, 3600]):
        """Seconds before the same person can trigger it again."""
        await self.change(ctx, "responder", item_id, "cooldown", seconds, "✅ Updated.")

    @autoresponder.command(name="embed")
    async def ar_embed(self, ctx, item_id: int, on: bool):
        """Send the reply as an embed (yes or no)."""
        await self.change(ctx, "responder", item_id, "is_embed", int(on), "✅ Updated.")

    @autoresponder.command(name="toggle")
    async def ar_toggle(self, ctx, item_id: int):
        """Turn a reply on or off."""
        await self.toggle(ctx, "responder", item_id)

    @autoresponder.command(name="remove")
    async def ar_remove(self, ctx, item_id: int):
        """Delete a reply."""
        await self.delete(ctx, "responder", item_id)

    # ========== AUTO REACTS ==========
    @commands.hybrid_group(name="autoreact", aliases=["areact"], fallback="list")
    async def autoreact(self, ctx):
        """List automatic reactions."""
        await self.show(ctx, "react", "😊 Auto reactions", lambda r: r["emoji"])

    @autoreact.command(name="add")
    async def react_add(self, ctx, emoji: str, *, trigger: str):
        """React with an emoji when a message matches."""
        if len(trigger) > 200:
            return await self.reply(ctx, "❌ Trigger max 200 characters.")
        if await self.full(ctx, "autoreacts"):
            return
        test = await ctx.send(f"Testing {emoji[:100]}", allowed_mentions=discord.AllowedMentions.none())
        try:
            await test.add_reaction(emoji)
        except discord.HTTPException:
            return await test.edit(content="❌ I can't react with that emoji.")
        cursor = await self.bot.db.execute(
            "INSERT INTO autoreacts (guild_id, trigger_text, emoji) VALUES (?, ?, ?)", (ctx.guild.id, trigger, emoji))
        self.cache.pop(ctx.guild.id, None)
        await test.edit(content=f"✅ Added #{cursor.lastrowid}.")

    @autoreact.command(name="type")
    async def react_type(self, ctx, item_id: int, match_type: str):
        """exact, contains, word, startswith, endswith or wildcard."""
        if match_type.lower() not in MATCH_TYPES:
            return await self.reply(ctx, "❌ Choose: " + ", ".join(MATCH_TYPES))
        await self.change(ctx, "react", item_id, "match_type", match_type.lower(), "✅ Updated.")

    @autoreact.command(name="channel")
    async def react_channel(self, ctx, item_id: int, channel: Optional[discord.TextChannel] = None):
        """Limit a reaction to one channel (leave empty for all)."""
        await self.change(ctx, "react", item_id, "channel_id", channel.id if channel else None, "✅ Updated.")

    @autoreact.command(name="toggle")
    async def react_toggle(self, ctx, item_id: int):
        """Turn a reaction on or off."""
        await self.toggle(ctx, "react", item_id)

    @autoreact.command(name="remove")
    async def react_remove(self, ctx, item_id: int):
        """Delete a reaction."""
        await self.delete(ctx, "react", item_id)


async def setup(bot):
    await bot.add_cog(AutoResponders(bot))
