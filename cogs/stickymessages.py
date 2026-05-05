import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from utils.checks import has_fake_permission
from config import Colors, Emojis
import asyncio
import json

class StickyMessages(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.sticky_cooldowns = {}
        self.sticky_cache = {}  # channel_id -> [sticky_data]

    async def load_sticky_cache(self, guild_id=None):
        """Load stickies into memory."""
        db = Database()
        if guild_id:
            stickies = await db.fetchall(
                "SELECT * FROM sticky_messages WHERE guild_id = ? AND enabled = 1",
                (guild_id,)
            )
        else:
            stickies = await db.fetchall("SELECT * FROM sticky_messages WHERE enabled = 1")
        await db.close()
        
        for sticky in stickies:
            channel_id = sticky[2]
            if channel_id not in self.sticky_cache:
                self.sticky_cache[channel_id] = []
            
            self.sticky_cache[channel_id].append({
                "id": sticky[0],
                "content": sticky[3],
                "interval": sticky[4],
                "last_message_id": sticky[6],
                "is_embed": sticky[7],
                "embed_json": sticky[8],
            })

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot:
            return
        if not message.guild:
            return
        
        channel_id = message.channel.id
        
        if channel_id not in self.sticky_cache:
            # Check database
            db = Database()
            stickies = await db.fetchall(
                "SELECT * FROM sticky_messages WHERE channel_id = ? AND enabled = 1",
                (channel_id,)
            )
            await db.close()
            
            if not stickies:
                return
            
            self.sticky_cache[channel_id] = []
            for sticky in stickies:
                self.sticky_cache[channel_id].append({
                    "id": sticky[0],
                    "content": sticky[3],
                    "interval": sticky[4],
                    "last_message_id": sticky[6],
                    "is_embed": sticky[7],
                    "embed_json": sticky[8],
                })
        
        # Cooldown check per channel
        if channel_id in self.sticky_cooldowns:
            if asyncio.get_event_loop().time() - self.sticky_cooldowns[channel_id] < 1:
                return
        
        self.sticky_cooldowns[channel_id] = asyncio.get_event_loop().time()
        
        for sticky_data in self.sticky_cache.get(channel_id, []):
            # Check interval
            if sticky_data["interval"] > 0:
                # Only repost on interval
                continue
            
            # Delete old sticky message
            if sticky_data["last_message_id"]:
                try:
                    old_msg = await message.channel.fetch_message(sticky_data["last_message_id"])
                    await old_msg.delete()
                except:
                    pass
            
            # Send new sticky
            try:
                if sticky_data["is_embed"] and sticky_data["embed_json"]:
                    embed_dict = json.loads(sticky_data["embed_json"])
                    embed = discord.Embed.from_dict(embed_dict)
                    new_msg = await message.channel.send(embed=embed)
                else:
                    content = sticky_data["content"]
                    # Replace variables
                    content = content.replace("{user}", message.author.mention)
                    content = content.replace("{server}", message.guild.name)
                    content = content.replace("{membercount}", str(message.guild.member_count))
                    new_msg = await message.channel.send(content)
                
                # Update last message ID
                db = Database()
                await db.execute(
                    "UPDATE sticky_messages SET last_message_id = ? WHERE id = ?",
                    (new_msg.id, sticky_data["id"])
                )
                await db.close()
                sticky_data["last_message_id"] = new_msg.id
            except:
                pass

    @commands.hybrid_group(name="sticky", description="Manage sticky messages")
    @commands.has_permissions(manage_messages=True)
    async def sticky(self, ctx: commands.Context):
        if ctx.invoked_subcommand is None:
            await ctx.send(embed=EmbedBuilder.error("Usage", "Use `,,sticky add/remove/list/edit/interval/toggle`"), ephemeral=True)

    @sticky.command(name="add", description="Add a sticky message to a channel")
    async def sticky_add(self, ctx: commands.Context, channel: discord.TextChannel, *, message: str):
        db = Database()
        cursor = await db.execute(
            "INSERT INTO sticky_messages (guild_id, channel_id, content) VALUES (?, ?, ?)",
            (ctx.guild.id, channel.id, message)
        )
        sticky_id = cursor.lastrowid
        await db.close()
        
        # Add to cache
        if channel.id not in self.sticky_cache:
            self.sticky_cache[channel.id] = []
        
        self.sticky_cache[channel.id].append({
            "id": sticky_id,
            "content": message,
            "interval": 0,
            "last_message_id": None,
            "is_embed": 0,
            "embed_json": None,
        })
        
        # Send initial sticky
        try:
            new_msg = await channel.send(message)
            db = Database()
            await db.execute(
                "UPDATE sticky_messages SET last_message_id = ? WHERE id = ?",
                (new_msg.id, sticky_id)
            )
            await db.close()
            
            self.sticky_cache[channel.id][-1]["last_message_id"] = new_msg.id
        except:
            pass
        
        await ctx.send(embed=EmbedBuilder.success("Sticky Added", f"Sticky #{sticky_id} in {channel.mention}"), ephemeral=True)

    @sticky.command(name="remove", description="Remove a sticky message")
    async def sticky_remove(self, ctx: commands.Context, sticky_id: int):
        db = Database()
        sticky = await db.fetch("SELECT * FROM sticky_messages WHERE id = ? AND guild_id = ?", (sticky_id, ctx.guild.id))
        
        if not sticky:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No sticky with ID #{sticky_id}."), ephemeral=True)
            return
        
        # Delete the last posted message
        if sticky[6]:
            channel = ctx.guild.get_channel(sticky[2])
            if channel:
                try:
                    msg = await channel.fetch_message(sticky[6])
                    await msg.delete()
                except:
                    pass
        
        await db.execute("DELETE FROM sticky_messages WHERE id = ?", (sticky_id,))
        await db.close()
        
        # Remove from cache
        channel_id = sticky[2]
        if channel_id in self.sticky_cache:
            self.sticky_cache[channel_id] = [s for s in self.sticky_cache[channel_id] if s["id"] != sticky_id]
        
        await ctx.send(embed=EmbedBuilder.success("Removed", f"Sticky #{sticky_id} deleted."), ephemeral=True)

    @sticky.command(name="list", description="List all sticky messages")
    async def sticky_list(self, ctx: commands.Context, channel: discord.TextChannel = None):
        db = Database()
        if channel:
            stickies = await db.fetchall(
                "SELECT * FROM sticky_messages WHERE guild_id = ? AND channel_id = ?",
                (ctx.guild.id, channel.id)
            )
        else:
            stickies = await db.fetchall(
                "SELECT * FROM sticky_messages WHERE guild_id = ?",
                (ctx.guild.id,)
            )
        await db.close()
        
        if not stickies:
            await ctx.send(embed=EmbedBuilder.info("No Stickies", "No sticky messages found."), ephemeral=True)
            return
        
        embed = discord.Embed(title="📌 Sticky Messages", color=Colors.STICKY)
        
        for sticky in stickies[:25]:
            channel_mention = f"<#{sticky[2]}>"
            status = "✅" if sticky[5] else "❌"
            interval = f"Every message" if sticky[4] == 0 else f"Every {sticky[4]}s"
            preview = sticky[3][:100] + "..." if len(sticky[3]) > 100 else sticky[3]
            
            embed.add_field(
                name=f"#{sticky[0]} {status} — {channel_mention}",
                value=f"**Interval:** {interval}\n**Content:** {preview}",
                inline=False
            )
        
        await ctx.send(embed=embed, ephemeral=True)

    @sticky.command(name="edit", description="Edit a sticky message")
    async def sticky_edit(self, ctx: commands.Context, sticky_id: int, *, new_content: str):
        db = Database()
        sticky = await db.fetch("SELECT * FROM sticky_messages WHERE id = ? AND guild_id = ?", (sticky_id, ctx.guild.id))
        
        if not sticky:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No sticky #{sticky_id}."), ephemeral=True)
            return
        
        await db.execute("UPDATE sticky_messages SET content = ? WHERE id = ?", (new_content, sticky_id))
        await db.close()
        
        # Update cache
        channel_id = sticky[2]
        if channel_id in self.sticky_cache:
            for s in self.sticky_cache[channel_id]:
                if s["id"] == sticky_id:
                    s["content"] = new_content
        
        # Delete old and post new
        if sticky[6]:
            channel = ctx.guild.get_channel(sticky[2])
            if channel:
                try:
                    old_msg = await channel.fetch_message(sticky[6])
                    await old_msg.delete()
                except:
                    pass
                try:
                    new_msg = await channel.send(new_content)
                    db = Database()
                    await db.execute("UPDATE sticky_messages SET last_message_id = ? WHERE id = ?", (new_msg.id, sticky_id))
                    await db.close()
                    
                    for s in self.sticky_cache.get(channel_id, []):
                        if s["id"] == sticky_id:
                            s["last_message_id"] = new_msg.id
                except:
                    pass
        
        await ctx.send(embed=EmbedBuilder.success("Edited", f"Sticky #{sticky_id} updated."), ephemeral=True)

    @sticky.command(name="interval", description="Set repost interval")
    async def sticky_interval(self, ctx: commands.Context, sticky_id: int, seconds: int):
        if seconds < 0:
            await ctx.send(embed=EmbedBuilder.error("Invalid", "Seconds must be 0 or greater."), ephemeral=True)
            return
        
        db = Database()
        sticky = await db.fetch("SELECT * FROM sticky_messages WHERE id = ? AND guild_id = ?", (sticky_id, ctx.guild.id))
        
        if not sticky:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No sticky #{sticky_id}."), ephemeral=True)
            return
        
        await db.execute("UPDATE sticky_messages SET interval = ? WHERE id = ?", (seconds, sticky_id))
        await db.close()
        
        # Update cache
        channel_id = sticky[2]
        if channel_id in self.sticky_cache:
            for s in self.sticky_cache[channel_id]:
                if s["id"] == sticky_id:
                    s["interval"] = seconds
        
        msg = "Every message" if seconds == 0 else f"Every {seconds}s"
        await ctx.send(embed=EmbedBuilder.success("Interval Set", f"Sticky #{sticky_id}: {msg}"), ephemeral=True)

    @sticky.command(name="toggle", description="Enable/disable a sticky")
    async def sticky_toggle(self, ctx: commands.Context, sticky_id: int):
        db = Database()
        sticky = await db.fetch("SELECT * FROM sticky_messages WHERE id = ? AND guild_id = ?", (sticky_id, ctx.guild.id))
        
        if not sticky:
            await db.close()
            await ctx.send(embed=EmbedBuilder.error("Not Found", f"No sticky #{sticky_id}."), ephemeral=True)
            return
        
        new_state = 0 if sticky[5] else 1
        await db.execute("UPDATE sticky_messages SET enabled = ? WHERE id = ?", (new_state, sticky_id))
        await db.close()
        
        # Update/remove from cache
        channel_id = sticky[2]
        if new_state == 0:
            if channel_id in self.sticky_cache:
                self.sticky_cache[channel_id] = [s for s in self.sticky_cache[channel_id] if s["id"] != sticky_id]
                
                # Delete last message
                if sticky[6]:
                    channel = ctx.guild.get_channel(channel_id)
                    if channel:
                        try:
                            msg = await channel.fetch_message(sticky[6])
                            await msg.delete()
                        except:
                            pass
        else:
            if channel_id not in self.sticky_cache:
                self.sticky_cache[channel_id] = []
            self.sticky_cache[channel_id].append({
                "id": sticky[0],
                "content": sticky[3],
                "interval": sticky[4],
                "last_message_id": sticky[6],
                "is_embed": sticky[7],
                "embed_json": sticky[8],
            })
        
        state_msg = "enabled" if new_state else "disabled"
        await ctx.send(embed=EmbedBuilder.success("Toggled", f"Sticky #{sticky_id} {state_msg}."), ephemeral=True)

async def setup(bot):
    cog = StickyMessages(bot)
    await bot.add_cog(cog)
    await cog.load_sticky_cache()