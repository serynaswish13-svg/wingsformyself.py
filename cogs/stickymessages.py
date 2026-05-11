import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
import asyncio, json, time
from datetime import datetime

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
            self.cache[cid] = [{
                "id": r[0], "content": r[3], "interval": r[4],
                "last_message_id": r[6], "is_embed": r[7], "embed_json": r[8]
            } for r in rows]
        
        now = time.time()
        if cid in self.cooldowns and now - self.cooldowns[cid] < 1:
            return
        self.cooldowns[cid] = now
        
        for sticky in self.cache.get(cid, []):
            if sticky["interval"] > 0:
                continue
            
            if sticky["last_message_id"]:
                try:
                    old_msg = await message.channel.fetch_message(sticky["last_message_id"])
                    await old_msg.delete()
                except:
                    pass
            
            try:
                if sticky["is_embed"] and sticky["embed_json"]:
                    embed_data = json.loads(sticky["embed_json"])
                    new_msg = await message.channel.send(embed=discord.Embed.from_dict(embed_data))
                else:
                    text = sticky["content"]
                    text = text.replace("{user}", message.author.mention)
                    text = text.replace("{server}", message.guild.name)
                    text = text.replace("{membercount}", str(message.guild.member_count))
                    text = text.replace("{time}", datetime.utcnow().strftime("%H:%M"))
                    new_msg = await message.channel.send(text)
                
                db = Database()
                await db.execute("UPDATE sticky_messages SET last_message_id=? WHERE id=?", (new_msg.id, sticky["id"]))
                await db.close()
                sticky["last_message_id"] = new_msg.id
            except:
                pass

    # ========== COMMANDS ==========
    @commands.group(name="sticky", aliases=["st"], invoke_without_command=True)
    @commands.has_permissions(manage_messages=True)
    async def sticky(self, ctx):
        """Sticky message management"""
        embed = discord.Embed(
            title="🍃 Sticky Messages",
            description="```\n,,sticky add #channel <message>     - Add sticky\n,,sticky remove <id>                - Remove sticky\n,,sticky list [channel]             - List stickies\n,,sticky edit <id> <new>            - Edit content\n,,sticky interval <id> <seconds>    - Set repost interval\n,,sticky toggle <id>                - Enable/disable\n,,sticky embed <id> [json]          - Convert to embed\n,,sticky clear [channel]            - Remove all\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @sticky.command(name="add")
    async def st_add(self, ctx, channel: discord.TextChannel, *, message: str):
        if len(message) > 2000:
            return await ctx.send("```\nMessage too long. Max 2000 characters.\n```", ephemeral=True)
        
        db = Database()
        cursor = await db.execute("INSERT INTO sticky_messages (guild_id, channel_id, content) VALUES (?,?,?)", (ctx.guild.id, channel.id, message))
        sticky_id = cursor.lastrowid
        await db.close()
        
        if channel.id not in self.cache:
            self.cache[channel.id] = []
        self.cache[channel.id].append({
            "id": sticky_id, "content": message, "interval": 0,
            "last_message_id": None, "is_embed": 0, "embed_json": None
        })
        
        try:
            new_msg = await channel.send(message)
            db = Database()
            await db.execute("UPDATE sticky_messages SET last_message_id=? WHERE id=?", (new_msg.id, sticky_id))
            await db.close()
            self.cache[channel.id][-1]["last_message_id"] = new_msg.id
        except:
            pass
        
        await ctx.send(f"🍃 Sticky #{sticky_id} added to {channel.mention}", ephemeral=True)

    @sticky.command(name="remove")
    async def st_remove(self, ctx, sticky_id: int):
        db = Database()
        row = await db.fetch("SELECT * FROM sticky_messages WHERE id=? AND guild_id=?", (sticky_id, ctx.guild.id))
        if not row:
            await db.close()
            return await ctx.send(f"```\nSticky #{sticky_id} not found.\n```", ephemeral=True)
        
        if row[6]:
            channel = ctx.guild.get_channel(row[2])
            if channel:
                try:
                    msg = await channel.fetch_message(row[6])
                    await msg.delete()
                except:
                    pass
        
        await db.execute("DELETE FROM sticky_messages WHERE id=?", (sticky_id,))
        await db.close()
        
        if row[2] in self.cache:
            self.cache[row[2]] = [s for s in self.cache[row[2]] if s["id"] != sticky_id]
        
        await ctx.send(f"Sticky #{sticky_id} removed.", ephemeral=True)

    @sticky.command(name="list")
    async def st_list(self, ctx, channel: discord.TextChannel = None):
        db = Database()
        if channel:
            rows = await db.fetchall("SELECT * FROM sticky_messages WHERE guild_id=? AND channel_id=?", (ctx.guild.id, channel.id))
        else:
            rows = await db.fetchall("SELECT * FROM sticky_messages WHERE guild_id=?", (ctx.guild.id,))
        await db.close()
        
        if not rows:
            return await ctx.send("```\nNo sticky messages.\n```", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Sticky Messages", description=f"Total: {len(rows)}", color=0x2d8a4e)
        for r in rows:
            status = "ON" if r[5] else "OFF"
            interval = f" (every {r[4]}s)" if r[4] > 0 else ""
            embed.add_field(
                name=f"#{r[0]} [{status}] <#{r[2]}>",
                value=f"```\n{r[3][:100]}{'...' if len(r[3]) > 100 else ''}{interval}\n```",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    @sticky.command(name="edit")
    async def st_edit(self, ctx, sticky_id: int, *, new_message: str):
        if len(new_message) > 2000:
            return await ctx.send("```\nMessage too long.\n```", ephemeral=True)
        
        db = Database()
        row = await db.fetch("SELECT * FROM sticky_messages WHERE id=? AND guild_id=?", (sticky_id, ctx.guild.id))
        if not row:
            await db.close()
            return await ctx.send(f"```\nSticky #{sticky_id} not found.\n```", ephemeral=True)
        
        await db.execute("UPDATE sticky_messages SET content=? WHERE id=?", (new_message, sticky_id))
        await db.close()
        
        channel_id = row[2]
        if channel_id in self.cache:
            for sticky in self.cache[channel_id]:
                if sticky["id"] == sticky_id:
                    sticky["content"] = new_message
                    break
        
        if row[6]:
            channel = ctx.guild.get_channel(channel_id)
            if channel:
                try:
                    old_msg = await channel.fetch_message(row[6])
                    await old_msg.delete()
                except:
                    pass
                try:
                    new_msg = await channel.send(new_message)
                    db = Database()
                    await db.execute("UPDATE sticky_messages SET last_message_id=? WHERE id=?", (new_msg.id, sticky_id))
                    await db.close()
                    for sticky in self.cache.get(channel_id, []):
                        if sticky["id"] == sticky_id:
                            sticky["last_message_id"] = new_msg.id
                except:
                    pass
        
        await ctx.send(f"Sticky #{sticky_id} updated.", ephemeral=True)

    @sticky.command(name="interval")
    async def st_interval(self, ctx, sticky_id: int, seconds: int):
        if seconds < 0 or seconds > 86400:
            return await ctx.send("```\nInterval must be 0-86400 seconds.\n```", ephemeral=True)
        
        db = Database()
        await db.execute("UPDATE sticky_messages SET interval=? WHERE id=? AND guild_id=?", (seconds, sticky_id, ctx.guild.id))
        await db.close()
        
        for channel_id, stickies in self.cache.items():
            for sticky in stickies:
                if sticky["id"] == sticky_id:
                    sticky["interval"] = seconds
                    break
        
        await ctx.send(f"Sticky #{sticky_id} interval: `{seconds}` seconds", ephemeral=True)

    @sticky.command(name="toggle")
    async def st_toggle(self, ctx, sticky_id: int):
        db = Database()
        row = await db.fetch("SELECT * FROM sticky_messages WHERE id=? AND guild_id=?", (sticky_id, ctx.guild.id))
        if not row:
            await db.close()
            return await ctx.send(f"```\nSticky #{sticky_id} not found.\n```", ephemeral=True)
        
        new_state = 0 if row[5] else 1
        await db.execute("UPDATE sticky_messages SET enabled=? WHERE id=?", (new_state, sticky_id))
        await db.close()
        
        channel_id = row[2]
        
        if new_state == 0:
            if channel_id in self.cache:
                self.cache[channel_id] = [s for s in self.cache[channel_id] if s["id"] != sticky_id]
            if row[6]:
                channel = ctx.guild.get_channel(channel_id)
                if channel:
                    try:
                        msg = await channel.fetch_message(row[6])
                        await msg.delete()
                    except:
                        pass
        else:
            if channel_id not in self.cache:
                self.cache[channel_id] = []
            self.cache[channel_id].append({
                "id": row[0], "content": row[3], "interval": row[4],
                "last_message_id": row[6], "is_embed": row[7], "embed_json": row[8]
            })
            if row[6]:
                channel = ctx.guild.get_channel(channel_id)
                if channel:
                    try:
                        old_msg = await channel.fetch_message(row[6])
                        await old_msg.delete()
                    except:
                        pass
                    try:
                        new_msg = await channel.send(row[3])
                        db = Database()
                        await db.execute("UPDATE sticky_messages SET last_message_id=? WHERE id=?", (new_msg.id, sticky_id))
                        await db.close()
                        for sticky in self.cache.get(channel_id, []):
                            if sticky["id"] == sticky_id:
                                sticky["last_message_id"] = new_msg.id
                    except:
                        pass
        
        await ctx.send(f"Sticky #{sticky_id} turned {'ON' if new_state else 'OFF'}.", ephemeral=True)

    @sticky.command(name="embed")
    async def st_embed(self, ctx, sticky_id: int, *, embed_json: str = None):
        db = Database()
        row = await db.fetch("SELECT * FROM sticky_messages WHERE id=? AND guild_id=?", (sticky_id, ctx.guild.id))
        if not row:
            await db.close()
            return await ctx.send(f"```\nSticky #{sticky_id} not found.\n```", ephemeral=True)
        
        if embed_json:
            try:
                json.loads(embed_json)
            except:
                await db.close()
                return await ctx.send("```\nInvalid JSON.\n```", ephemeral=True)
            
            await db.execute("UPDATE sticky_messages SET is_embed=1, embed_json=? WHERE id=?", (embed_json, sticky_id))
            await db.close()
            
            channel_id = row[2]
            if channel_id in self.cache:
                for sticky in self.cache[channel_id]:
                    if sticky["id"] == sticky_id:
                        sticky["is_embed"] = 1
                        sticky["embed_json"] = embed_json
                        break
        else:
            await db.execute("UPDATE sticky_messages SET is_embed=0, embed_json=NULL WHERE id=?", (sticky_id,))
            await db.close()
            
            channel_id = row[2]
            if channel_id in self.cache:
                for sticky in self.cache[channel_id]:
                    if sticky["id"] == sticky_id:
                        sticky["is_embed"] = 0
                        sticky["embed_json"] = None
                        break
        
        await ctx.send(f"Sticky #{sticky_id} embed mode: {'ON' if embed_json else 'OFF'}", ephemeral=True)

    @sticky.command(name="clear")
    @commands.has_permissions(administrator=True)
    async def st_clear(self, ctx, channel: discord.TextChannel = None):
        db = Database()
        if channel:
            rows = await db.fetchall("SELECT * FROM sticky_messages WHERE guild_id=? AND channel_id=?", (ctx.guild.id, channel.id))
        else:
            rows = await db.fetchall("SELECT * FROM sticky_messages WHERE guild_id=?", (ctx.guild.id,))
        
        if not rows:
            await db.close()
            return await ctx.send("```\nNo stickies to clear.\n```", ephemeral=True)
        
        count = 0
        for row in rows:
            if row[6]:
                ch = ctx.guild.get_channel(row[2])
                if ch:
                    try:
                        msg = await ch.fetch_message(row[6])
                        await msg.delete()
                    except:
                        pass
            await db.execute("DELETE FROM sticky_messages WHERE id=?", (row[0],))
            if row[2] in self.cache:
                self.cache[row[2]] = [s for s in self.cache[row[2]] if s["id"] != row[0]]
            count += 1
        
        await db.close()
        await ctx.send(f"Cleared {count} sticky messages.", ephemeral=True)


async def setup(bot):
    cog = StickyMessages(bot)
    await bot.add_cog(cog)
    await cog.load_cache()