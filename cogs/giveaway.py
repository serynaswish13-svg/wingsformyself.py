import discord
from discord.ext import commands
from discord.ui import View, Button
from systems.database import Database
from datetime import datetime, timedelta
import asyncio
import random
import re

# ========== GIVEAWAY BUTTON ==========
class GiveawayEnterButton(View):
    def __init__(self, giveaway_id):
        super().__init__(timeout=None)
        self.giveaway_id = giveaway_id

    @discord.ui.button(label="✨ Enter Giveaway", style=discord.ButtonStyle.green)
    async def enter_button(self, interaction: discord.Interaction, button: Button):
        db = Database()
        
        giveaway = await db.fetch("SELECT * FROM giveaways WHERE id=? AND active=1", (self.giveaway_id,))
        if not giveaway:
            await db.close()
            return await interaction.response.send_message("❌ This giveaway has ended.", ephemeral=True)

        existing = await db.fetch("SELECT 1 FROM giveaway_entries WHERE giveaway_id=? AND user_id=?", (self.giveaway_id, interaction.user.id))
        if existing:
            await db.close()
            return await interaction.response.send_message("⚠️ You already entered this giveaway!", ephemeral=True)

        await db.execute("INSERT INTO giveaway_entries (giveaway_id, user_id) VALUES (?,?)", (self.giveaway_id, interaction.user.id))
        
        count = await db.fetch("SELECT COUNT(*) FROM giveaway_entries WHERE giveaway_id=?", (self.giveaway_id,))
        await db.close()

        await interaction.response.send_message("🎉 You entered the giveaway! Good luck!", ephemeral=True)

        # Update entry count
        if interaction.message and interaction.message.embeds:
            embed = interaction.message.embeds[0]
            new_embed = discord.Embed(
                title=embed.title,
                description=embed.description,
                color=embed.color,
                timestamp=embed.timestamp
            )
            for field in embed.fields:
                if field.name == "Entries":
                    new_embed.add_field(name="Entries", value=str(count[0]), inline=True)
                else:
                    new_embed.add_field(name=field.name, value=field.value, inline=field.inline)
            await interaction.message.edit(embed=new_embed)


# ========== GIVEAWAY COG ==========
class Giveaway(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.bot.loop.create_task(self.check_expired_giveaways())
        print("✨ Giveaway cog loaded!")

    async def check_expired_giveaways(self):
        await self.bot.wait_until_ready()
        while not self.bot.is_closed():
            try:
                db = Database()
                now = datetime.utcnow().isoformat()
                expired = await db.fetchall("SELECT * FROM giveaways WHERE active=1 AND ends_at <= ?", (now,))

                for gw in expired:
                    entries = await db.fetchall("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (gw[0],))

                    if entries:
                        winners = random.sample([e[0] for e in entries], min(gw[5], len(entries)))
                        winner_mentions = [f"<@{w}>" for w in winners]

                        guild = self.bot.get_guild(gw[1])
                        if guild:
                            channel = guild.get_channel(gw[2])
                            if channel and gw[3]:
                                try:
                                    msg = await channel.fetch_message(gw[3])
                                    end_embed = discord.Embed(
                                        title="🏆 Giveaway Ended",
                                        description=f"**Prize:** {gw[4]}\n**Winners:** {', '.join(winner_mentions)}",
                                        color=discord.Color.gold(),
                                        timestamp=datetime.utcnow()
                                    )
                                    await msg.edit(embed=end_embed, view=None)
                                    await channel.send(f"🎉 **WINNERS:** {' '.join(winner_mentions)} • Prize: {gw[4]}")
                                except:
                                    pass

                    await db.execute("UPDATE giveaways SET active=0, ended_at=? WHERE id=?", (datetime.utcnow().isoformat(), gw[0]))

                await db.close()
            except Exception as e:
                print(f"Giveaway error: {e}")
            await asyncio.sleep(60)

    # ========== CREATE GIVEAWAY ==========
    @commands.command(name="gcreate", aliases=["gc"])
    @commands.has_permissions(administrator=True)
    async def giveaway_create(self, ctx, duration: str, winners: int, *, prize: str):
        """Create a giveaway"""
        
        duration_seconds = self.parse_duration(duration)
        if not duration_seconds:
            return await ctx.send("❌ Invalid duration. Use: 30m, 1h, 2d", ephemeral=True)

        if not (1 <= winners <= 25):
            return await ctx.send("❌ Winners must be between 1 and 25.", ephemeral=True)

        end_time = datetime.utcnow() + timedelta(seconds=duration_seconds)

        db = Database()
        cursor = await db.execute("""
            INSERT INTO giveaways (guild_id, channel_id, prize, winners_count, ends_at, active, created_by)
            VALUES (?, ?, ?, ?, ?, 1, ?)
        """, (ctx.guild.id, ctx.channel.id, prize, winners, end_time.isoformat(), ctx.author.id))

        giveaway_id = cursor.lastrowid
        await db.close()

        # Beautiful embed design
        embed = discord.Embed(
            title=f"🎁 {prize}",
            description=f"Click the button below to enter!\n\n**Ends** <t:{int(end_time.timestamp())}:R>\n**Winners** {winners}",
            color=0x2b2d31,
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Entries", value="0", inline=True)
        embed.add_field(name="Hosted by", value=ctx.author.display_name, inline=True)
        embed.set_footer(text="Good luck to everyone who enters!")

        view = GiveawayEnterButton(giveaway_id)
        message = await ctx.send(embed=embed, view=view)

        db = Database()
        await db.execute("UPDATE giveaways SET message_id=? WHERE id=?", (message.id, giveaway_id))
        await db.close()

        await ctx.send(f"✅ Giveaway created for **{prize}** | Ends in {duration}", ephemeral=True)

    # ========== LIST GIVEAWAYS ==========
    @commands.command(name="glist")
    @commands.has_permissions(administrator=True)
    async def giveaway_list(self, ctx):
        """List active giveaways"""
        db = Database()
        giveaways = await db.fetchall("SELECT * FROM giveaways WHERE guild_id=? AND active=1", (ctx.guild.id,))
        await db.close()

        if not giveaways:
            return await ctx.send("📭 No active giveaways.", ephemeral=True)

        embed = discord.Embed(title="Active Giveaways", color=0x2b2d31)
        for gw in giveaways:
            ends = datetime.fromisoformat(gw[7]) if isinstance(gw[7], str) else gw[7]
            embed.add_field(
                name=f"🎁 {gw[4]}",
                value=f"Ends <t:{int(ends.timestamp())}:R>\n<#{gw[2]}>",
                inline=False
            )
        await ctx.send(embed=embed, ephemeral=True)

    # ========== END GIVEAWAY ==========
    @commands.command(name="gend")
    @commands.has_permissions(administrator=True)
    async def giveaway_end(self, ctx, message_id: int):
        """End a giveaway early"""
        db = Database()
        giveaway = await db.fetch("SELECT * FROM giveaways WHERE message_id=? AND guild_id=? AND active=1", (message_id, ctx.guild.id))

        if not giveaway:
            await db.close()
            return await ctx.send("❌ Giveaway not found or already ended.", ephemeral=True)

        entries = await db.fetchall("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (giveaway[0],))

        if not entries:
            await db.execute("UPDATE giveaways SET active=0 WHERE id=?", (giveaway[0],))
            await db.close()
            return await ctx.send("📭 No one entered this giveaway.", ephemeral=True)

        winners = random.sample([e[0] for e in entries], min(giveaway[5], len(entries)))
        winner_mentions = [f"<@{w}>" for w in winners]

        channel = ctx.guild.get_channel(giveaway[2])
        if channel:
            try:
                msg = await channel.fetch_message(message_id)
                end_embed = discord.Embed(
                    title=f"🏆 Giveaway Ended",
                    description=f"**Prize:** {giveaway[4]}\n**Winners:** {', '.join(winner_mentions)}",
                    color=discord.Color.gold(),
                    timestamp=datetime.utcnow()
                )
                await msg.edit(embed=end_embed, view=None)
                await channel.send(f"🎉 **WINNERS:** {' '.join(winner_mentions)} • Prize: {giveaway[4]}")
            except:
                pass

        await db.execute("UPDATE giveaways SET active=0, ended_at=? WHERE id=?", (datetime.utcnow().isoformat(), giveaway[0]))
        await db.close()

        await ctx.send(f"✅ Giveaway ended! Winners: {', '.join(winner_mentions)}", ephemeral=True)

    # ========== REROLL GIVEAWAY ==========
    @commands.command(name="greroll")
    @commands.has_permissions(administrator=True)
    async def giveaway_reroll(self, ctx, message_id: int):
        """Reroll giveaway winners"""
        db = Database()
        giveaway = await db.fetch("SELECT * FROM giveaways WHERE message_id=? AND guild_id=?", (message_id, ctx.guild.id))

        if not giveaway:
            await db.close()
            return await ctx.send("❌ Giveaway not found.", ephemeral=True)

        entries = await db.fetchall("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (giveaway[0],))

        if not entries:
            await db.close()
            return await ctx.send("📭 No entries to reroll.", ephemeral=True)

        winners = random.sample([e[0] for e in entries], min(giveaway[5], len(entries)))
        winner_mentions = [f"<@{w}>" for w in winners]

        channel = ctx.guild.get_channel(giveaway[2])
        if channel:
            embed = discord.Embed(
                title="🔄 Giveaway Rerolled",
                description=f"**Prize:** {giveaway[4]}\n**New Winners:** {', '.join(winner_mentions)}",
                color=0xe67e22,
                timestamp=datetime.utcnow()
            )
            await channel.send(content="🎉 **NEW WINNERS:** " + " ".join(winner_mentions), embed=embed)

        await db.close()
        await ctx.send(f"✅ Rerolled! New winners: {', '.join(winner_mentions)}", ephemeral=True)

    # ========== PANEL ==========
    @commands.command(name="gpanel")
    @commands.has_permissions(administrator=True)
    async def giveaway_panel(self, ctx):
        """Send a giveaway control panel"""
        embed = discord.Embed(
            title="🎁 Giveaway Control Panel",
            description="**Commands**\n"
                       "`/gcreate 1h 5 Prize` - Create a giveaway\n"
                       "`/glist` - List active giveaways\n"
                       "`/gend <message_id>` - End a giveaway\n"
                       "`/greroll <message_id>` - Reroll winners\n"
                       "`/gpanel` - Show this panel",
            color=0x2b2d31
        )
        embed.set_footer(text="Example: ,,gcreate 2d 3 Discord Nitro")
        await ctx.send(embed=embed)

    # ========== HELP ==========
    @commands.command(name="ghelp")
    @commands.has_permissions(administrator=True)
    async def giveaway_help(self, ctx):
        """Show giveaway help"""
        embed = discord.Embed(
            title="🎁 Giveaway Help",
            description="**Creating a Giveaway**\n"
                       "`,,gcreate <duration> <winners> <prize>`\n"
                       "Example: `,,gcreate 2d 3 Discord Nitro`\n\n"
                       "**Duration options**\n"
                       "`30m` - 30 minutes\n"
                       "`1h` - 1 hour\n"
                       "`2d` - 2 days\n\n"
                       "**Commands**\n"
                       "`,,glist` - List active giveaways\n"
                       "`,,gend <message_id>` - End a giveaway early\n"
                       "`,,greroll <message_id>` - Reroll winners\n"
                       "`,,gpanel` - Show control panel",
            color=0x2b2d31
        )
        await ctx.send(embed=embed, ephemeral=True)

    def parse_duration(self, duration_str):
        match = re.match(r"(\d+)([smhd])", duration_str.lower())
        if not match:
            return None
        amount, unit = int(match[1]), match[2]
        if unit == 's': return amount
        if unit == 'm': return amount * 60
        if unit == 'h': return amount * 3600
        if unit == 'd': return amount * 86400
        return None


async def setup(bot):
    await bot.add_cog(Giveaway(bot))