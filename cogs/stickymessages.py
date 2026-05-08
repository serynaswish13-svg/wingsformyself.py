import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
import asyncio, json, time

class StickyMessages(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cooldowns = {}
        self.cache = {}

    async def load_cache(self, guild_id=None):
        db = Database()
        rows = await db.fetchall("SELECT * FROM sticky_messages WHERE enabled=1" if not guild_id else "SELECT * FROM sticky_messages WHERE guild_id=? AND enabled=1", (guild_id,) if guild_id else ())
        await db.close()
        for r in rows:
            cid = r[2]
            if cid not in self.cache: self.cache[cid] = []
            self.cache[cid].append({"id":r[0],"content":r[3],"interval":r[4],"last_message_id":r[6],"is_embed":r[7],"embed_json":r[8]})

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild: return
        cid = message.channel.id
        if cid not in self.cache:
            db = Database()
            rows = await db.fetchall("SELECT * FROM sticky_messages WHERE channel_id=? AND enabled=1", (cid,))
            await db.close()
            if not rows: return
            self.cache[cid] = [{"id":r[0],"content":r[3],"interval":r[4],"last_message_id":r[6],"is_embed":r[7],"embed_json":r[8]} for r in rows]
        now = time.time()
        if cid in self.cooldowns and now - self.cooldowns[cid] < 1: return
        self.cooldowns[cid] = now
        for s in self.cache.get(cid, []):
            if s["interval"] > 0: continue
            if s["last_message_id"]:
                try: await (await message.channel.fetch_message(s["last_message_id"])).delete()
                except: pass
            try:
                if s["is_embed"] and s["embed_json"]:
                    new = await message.channel.send(embed=discord.Embed.from_dict(json.loads(s["embed_json"])))
                else:
                    txt = s["content"].replace("{user}",message.author.mention).replace("{server}",message.guild.name).replace("{membercount}",str(message.guild.member_count))
                    new = await message.channel.send(txt)
                db = Database(); await db.execute("UPDATE sticky_messages SET last_message_id=? WHERE id=?", (new.id, s["id"])); await db.close()
                s["last_message_id"] = new.id
            except: pass

    @commands.hybrid_group(name="st", aliases=["sticky"])
    @commands.has_permissions(manage_messages=True)
    async def st(self, ctx):
        if ctx.invoked_subcommand is None: await ctx.send("🍃 `,,st add|remove|list|edit|interval|toggle`", ephemeral=True)

    @st.command(name="add")
    async def st_add(self, ctx, channel: discord.TextChannel, *, msg: str):
        db = Database(); cur = await db.execute("INSERT INTO sticky_messages (guild_id,channel_id,content) VALUES (?,?,?)", (ctx.guild.id, channel.id, msg)); sid = cur.lastrowid; await db.close()
        if channel.id not in self.cache: self.cache[channel.id] = []
        self.cache[channel.id].append({"id":sid,"content":msg,"interval":0,"last_message_id":None,"is_embed":0,"embed_json":None})
        try:
            m = await channel.send(msg)
            db = Database(); await db.execute("UPDATE sticky_messages SET last_message_id=? WHERE id=?", (m.id, sid)); await db.close()
            self.cache[channel.id][-1]["last_message_id"] = m.id
        except: pass
        await ctx.send(f"🍃 Sticky #{sid} → {channel.mention}", ephemeral=True)

    @st.command(name="remove")
    async def st_remove(self, ctx, sid: int):
        db = Database(); row = await db.fetch("SELECT * FROM sticky_messages WHERE id=? AND guild_id=?", (sid, ctx.guild.id))
        if not row: await db.close(); return await ctx.send(f"#{sid} not found.", ephemeral=True)
        if row[6]:
            ch = ctx.guild.get_channel(row[2])
            if ch:
                try: await (await ch.fetch_message(row[6])).delete()
                except: pass
        await db.execute("DELETE FROM sticky_messages WHERE id=?", (sid,)); await db.close()
        if row[2] in self.cache: self.cache[row[2]] = [s for s in self.cache[row[2]] if s["id"]!=sid]
        await ctx.send(f"Sticky #{sid} removed.", ephemeral=True)

    @st.command(name="list")
    async def st_list(self, ctx, channel: discord.TextChannel=None):
        db = Database()
        rows = await db.fetchall("SELECT * FROM sticky_messages WHERE guild_id=?" if not channel else "SELECT * FROM sticky_messages WHERE guild_id=? AND channel_id=?", (ctx.guild.id,) if not channel else (ctx.guild.id, channel.id))
        await db.close()
        if not rows: return await ctx.send("No stickies.", ephemeral=True)
        embed = discord.Embed(title="🍃 Sticky Messages", color=Colors.STICKY)
        for r in rows: embed.add_field(name=f"#{r[0]} [{'On' if r[5] else 'Off'}] <#{r[2]}>", value=r[3][:100], inline=False)
        await ctx.send(embed=embed, ephemeral=True)

    @st.command(name="edit")
    async def st_edit(self, ctx, sid: int, *, new_text: str):
        db = Database(); row = await db.fetch("SELECT * FROM sticky_messages WHERE id=? AND guild_id=?", (sid, ctx.guild.id))
        if not row: await db.close(); return await ctx.send(f"#{sid} not found.", ephemeral=True)
        await db.execute("UPDATE sticky_messages SET content=? WHERE id=?", (new_text, sid)); await db.close()
        cid = row[2]
        if cid in self.cache:
            for s in self.cache[cid]:
                if s["id"]==sid: s["content"]=new_text
        if row[6]:
            ch = ctx.guild.get_channel(cid)
            if ch:
                try: await (await ch.fetch_message(row[6])).delete()
                except: pass
                try:
                    m = await ch.send(new_text)
                    db = Database(); await db.execute("UPDATE sticky_messages SET last_message_id=? WHERE id=?", (m.id, sid)); await db.close()
                    for s in self.cache.get(cid,[]):
                        if s["id"]==sid: s["last_message_id"]=m.id
                except: pass
        await ctx.send(f"Sticky #{sid} updated.", ephemeral=True)

    @st.command(name="interval")
    async def st_interval(self, ctx, sid: int, sec: int):
        if sec<0: return await ctx.send("0 or more.", ephemeral=True)
        db = Database(); await db.execute("UPDATE sticky_messages SET interval=? WHERE id=? AND guild_id=?", (sec, sid, ctx.guild.id)); await db.close()
        for cid, items in self.cache.items():
            for s in items:
                if s["id"]==sid: s["interval"]=sec
        await ctx.send(f"#{sid} interval: {sec}s", ephemeral=True)

    @st.command(name="toggle")
    async def st_toggle(self, ctx, sid: int):
        db = Database(); row = await db.fetch("SELECT * FROM sticky_messages WHERE id=? AND guild_id=?", (sid, ctx.guild.id))
        if not row: await db.close(); return await ctx.send(f"#{sid} not found.", ephemeral=True)
        new = 0 if row[5] else 1; await db.execute("UPDATE sticky_messages SET enabled=? WHERE id=?", (new, sid)); await db.close()
        cid = row[2]
        if new==0:
            if cid in self.cache: self.cache[cid] = [s for s in self.cache[cid] if s["id"]!=sid]
            if row[6]:
                ch = ctx.guild.get_channel(cid)
                if ch:
                    try: await (await ch.fetch_message(row[6])).delete()
                    except: pass
        else:
            if cid not in self.cache: self.cache[cid] = []
            self.cache[cid].append({"id":row[0],"content":row[3],"interval":row[4],"last_message_id":row[6],"is_embed":row[7],"embed_json":row[8]})
        await ctx.send(f"#{sid} {'on' if new else 'off'}.", ephemeral=True)

async def setup(bot):
    cog = StickyMessages(bot)
    await bot.add_cog(cog)
    await cog.load_cache()