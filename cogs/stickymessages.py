import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
import asyncio
import json
import time

class StickyMessages(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cooldowns = {}
        self.cache = {}

    async def load_cache(self, guild_id=None):
        db = Database()
        if guild_id:
            rows = await db.fetchall("SELECT * FROM sticky_messages WHERE guild_id=? AND enabled=1", (guild_id,))
        else:
            rows = await db.fetchall("SELECT * FROM sticky_messages WHERE enabled=1")
        await db.close()
        for r in rows:
            cid = r[2]
            if cid not in self.cache:
                self.cache[cid] = []
            self.cache[cid].append({
                "id": r[0], "content": r[3], "interval": r[4],
                "last_message_id": r[6], "is_embed": r[7], "embed_json": r[8]
            })

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        cid = message.channel.id
        if cid not in self.cache:
            db = Database()
            rows = await db.fetchall("SELECT * FROM sticky_messages WHERE channel_id=? AND enabled=1", (cid,))
            await db.close()
            if not rows:
                return
            self.cache[cid] = []
            for r in rows:
                self.cache[cid].append({
                    "id": r[0], "content": r[3], "interval": r[4],
                    "last_message_id": r[6], "is_embed": r[7], "embed_json": r[8]
                })
        now = time.time()
        if cid in self.cooldowns and now - self.cooldowns[cid] < 1:
            return
        self.cooldowns[cid] = now
        for s in self.cache.get(cid, []):
            if s["interval"] > 0:
                continue
            if s["last_message_id"]:
                try:
                    old = await message.channel.fetch_message(s["last_message_id"])
                    await old.delete()
                except:
                    pass
            try:
                if s["is_embed"] and s["embed_json"]:
                    embed = discord.Embed.from_dict(json.loads(s["embed_json"]))
                    new_msg = await message.channel.send(embed=embed)
                else:
                    content = s["content"].replace("{user}", message.author.mention).replace("{server}", message.guild.name).replace("{membercount}", str(message.guild.member_count))
                    new_msg = await message.channel.send(content)
                db = Database()
                await db.execute("UPDATE sticky_messages SET last_message_id=? WHERE id=?", (new_msg.id, s["id"]))
                await db.close()
                s["last_message_id"] = new_msg.id
            except:
                pass

    @commands.hybrid_group(name="sticky")
    @commands.has_permissions(manage_messages=True)
    async def sticky(self, ctx):
        if ctx.invoked_subcommand is None:
            await ctx.send("Usage: `,,sticky add|remove|list|edit|interval|toggle`", ephemeral=True)

    @sticky.command(name="add")
    async def sticky_add(self, ctx, channel: discord.TextChannel, *, message: str):
        db = Database()
        cur = await db.execute("INSERT INTO sticky_messages (guild_id,channel_id,content) VALUES (?,?,?)", (ctx.guild.id, channel.id, message))
        sid = cur.lastrowid
        await db.close()
        if channel.id not in self.cache:
            self.cache[channel.id] = []
        self.cache[channel.id].append({"id": sid, "content": message, "interval": 0, "last_message_id": None, "is_embed": 0, "embed_json": None})
        try:
            msg = await channel.send(message)
            db = Database()
            await db.execute("UPDATE sticky_messages SET last_message_id=? WHERE id=?", (msg.id, sid))
            await db.close()
            self.cache[channel.id][-1]["last_message_id"] = msg.id
        except:
            pass
        await ctx.send(f"Sticky #{sid} added to {channel.mention}.", ephemeral=True)

    @sticky.command(name="remove")
    async def sticky_remove(self, ctx, sticky_id: int):
        db = Database()
        row = await db.fetch("SELECT * FROM sticky_messages WHERE id=? AND guild_id=?", (sticky_id, ctx.guild.id))
        if not row:
            await db.close()
            return await ctx.send(f"Sticky #{sticky_id} not found.", ephemeral=True)
        if row[6]:
            ch = ctx.guild.get_channel(row[2])
            if ch:
                try:
                    msg = await ch.fetch_message(row[6])
                    await msg.delete()
                except:
                    pass
        await db.execute("DELETE FROM sticky_messages WHERE id=?", (sticky_id,))
        await db.close()
        if row[2] in self.cache:
            self.cache[row[2]] = [s for s in self.cache[row[2]] if s["id"] != sticky_id]
        await ctx.send(f"Sticky #{sticky_id} removed.", ephemeral=True)

    @sticky.command(name="list")
    async def sticky_list(self, ctx, channel: discord.TextChannel = None):
        db = Database()
        if channel:
            rows = await db.fetchall("SELECT * FROM sticky_messages WHERE guild_id=? AND channel_id=?", (ctx.guild.id, channel.id))
        else:
            rows = await db.fetchall("SELECT * FROM sticky_messages WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        if not rows:
            return await ctx.send("No sticky messages.", ephemeral=True)
        embed = discord.Embed(title="Sticky Messages", color=Colors.STICKY)
        for r in rows:
            status = "On" if r[5] else "Off"
            interval = "Every message" if r[4] == 0 else f"Every {r[4]}s"
            embed.add_field(name=f"#{r[0]} {status} <#{r[2]}>", value=f"{r[3][:100]}", inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @sticky.command(name="edit")
    async def sticky_edit(self, ctx, sticky_id: int, *, new_content: str):
        db = Database()
        row = await db.fetch("SELECT * FROM sticky_messages WHERE id=? AND guild_id=?", (sticky_id, ctx.guild.id))
        if not row:
            await db.close()
            return await ctx.send(f"Sticky #{sticky_id} not found.", ephemeral=True)
        await db.execute("UPDATE sticky_messages SET content=? WHERE id=?", (new_content, sticky_id))
        await db.close()
        cid = row[2]
        if cid in self.cache:
            for s in self.cache[cid]:
                if s["id"] == sticky_id:
                    s["content"] = new_content
        if row[6]:
            ch = ctx.guild.get_channel(cid)
            if ch:
                try:
                    old = await ch.fetch_message(row[6])
                    await old.delete()
                except:
                    pass
                try:
                    new_msg = await ch.send(new_content)
                    db = Database()
                    await db.execute("UPDATE sticky_messages SET last_message_id=? WHERE id=?", (new_msg.id, sticky_id))
                    await db.close()
                    for s in self.cache.get(cid, []):
                        if s["id"] == sticky_id:
                            s["last_message_id"] = new_msg.id
                except:
                    pass
        await ctx.send(f"Sticky #{sticky_id} updated.", ephemeral=True)

    @sticky.command(name="interval")
    async def sticky_interval(self, ctx, sticky_id: int, seconds: int):
        if seconds < 0:
            return await ctx.send("Seconds must be 0 or more.", ephemeral=True)
        db = Database()
        await db.execute("UPDATE sticky_messages SET interval=? WHERE id=? AND guild_id=?", (seconds, sticky_id, ctx.guild.id))
        await db.close()
        row = await db.fetch("SELECT channel_id FROM sticky_messages WHERE id=?", (sticky_id,))
        if row and row[0] in self.cache:
            for s in self.cache[row[0]]:
                if s["id"] == sticky_id:
                    s["interval"] = seconds
        await ctx.send(f"Interval for sticky #{sticky_id} set to {seconds}s.", ephemeral=True)

    @sticky.command(name="toggle")
    async def sticky_toggle(self, ctx, sticky_id: int):
        db = Database()
        row = await db.fetch("SELECT * FROM sticky_messages WHERE id=? AND guild_id=?", (sticky_id, ctx.guild.id))
        if not row:
            await db.close()
            return await ctx.send(f"Sticky #{sticky_id} not found.", ephemeral=True)
        new = 0 if row[5] else 1
        await db.execute("UPDATE sticky_messages SET enabled=? WHERE id=?", (new, sticky_id))
        await db.close()
        cid = row[2]
        if new == 0:
            if cid in self.cache:
                self.cache[cid] = [s for s in self.cache[cid] if s["id"] != sticky_id]
            if row[6]:
                ch = ctx.guild.get_channel(cid)
                if ch:
                    try:
                        msg = await ch.fetch_message(row[6])
                        await msg.delete()
                    except:
                        pass
        else:
            if cid not in self.cache:
                self.cache[cid] = []
            self.cache[cid].append({"id": row[0], "content": row[3], "interval": row[4], "last_message_id": row[6], "is_embed": row[7], "embed_json": row[8]})
        state = "enabled" if new else "disabled"
        await ctx.send(f"Sticky #{sticky_id} {state}.", ephemeral=True)

async def setup(bot):
    cog = StickyMessages(bot)
    await bot.add_cog(cog)
    await cog.load_cache()