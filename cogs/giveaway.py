"""Giveaways with buttons that survive restarts, entry requirements and pity luck."""
import random
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord.ext import commands, tasks

from cogs.moderation import Duration
from config import Colors

MAX_PITY = 5  # most bonus tickets a losing streak can build up


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def unix(iso: str) -> int:
    return int(datetime.fromisoformat(str(iso)).replace(tzinfo=timezone.utc).timestamp())


def ids(text: Optional[str]) -> list:
    return [int(i) for i in (text or "").split(",") if i]


def mentions(user_ids: list) -> str:
    return ", ".join(f"<@{i}>" for i in user_ids)


class EnterButton(discord.ui.DynamicItem[discord.ui.Button], template=r"giveaway:(?P<id>\d+)"):
    """The giveaway id lives in the button, so old messages keep working after a restart."""

    def __init__(self, giveaway_id: int):
        super().__init__(discord.ui.Button(label="Enter / Leave", emoji="✨", style=discord.ButtonStyle.green,
                                           custom_id=f"giveaway:{giveaway_id}"))
        self.giveaway_id = giveaway_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["id"]))

    async def callback(self, interaction: discord.Interaction):
        cog = interaction.client.get_cog("Giveaway")
        if cog:
            await cog.toggle_entry(interaction, self.giveaway_id)


class Giveaway(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_dynamic_items(EnterButton)
        self.expire.start()

    async def cog_unload(self):
        self.bot.remove_dynamic_items(EnterButton)
        self.expire.cancel()

    # ========== HELPERS ==========
    async def get(self, giveaway_id: int) -> Optional[dict]:
        return await self.bot.db.fetchone("SELECT * FROM giveaways WHERE id = ?", (giveaway_id,))

    async def entries(self, giveaway_id: int) -> list:
        rows = await self.bot.db.fetchall(
            "SELECT user_id FROM giveaway_entries WHERE giveaway_id = ?", (giveaway_id,))
        return [r["user_id"] for r in rows]

    async def requirements(self, giveaway: dict) -> tuple:
        """(role id or None, minimum level or 0)"""
        level = await self.bot.db.fetchval(
            "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = ?",
            (giveaway["guild_id"], f"giveaway_level_{giveaway['id']}"))
        return giveaway["required_role_id"], int(level or 0)

    async def missing(self, giveaway: dict, member: discord.Member) -> Optional[str]:
        role_id, level = await self.requirements(giveaway)
        if role_id and not any(r.id == role_id for r in member.roles):
            return f"You need the <@&{role_id}> role."
        if level:
            have = await self.bot.db.fetchval(
                "SELECT level FROM levels WHERE guild_id = ? AND user_id = ?", (member.guild.id, member.id))
            if (have or 1) < level:
                return f"You need level {level}."
        return None

    async def tickets(self, guild_id: int, user_id: int) -> int:
        """1, plus 1 for every giveaway lost here since their last win."""
        rows = await self.bot.db.fetchall(
            "SELECT g.winners FROM giveaways g JOIN giveaway_entries e ON e.giveaway_id = g.id "
            "WHERE g.guild_id = ? AND e.user_id = ? AND g.active = 0 AND g.winners IS NOT NULL "
            "ORDER BY g.ended_at DESC, g.id DESC LIMIT ?", (guild_id, user_id, MAX_PITY))
        losses = 0
        for row in rows:
            if user_id in ids(row["winners"]):
                break
            losses += 1
        return 1 + losses

    async def embed(self, giveaway: dict) -> discord.Embed:
        role_id, level = await self.requirements(giveaway)
        count = len(await self.entries(giveaway["id"]))
        lines = [f"**Ends** <t:{unix(giveaway['ends_at'])}:R>", f"**Winners** {giveaway['winners_count']}",
                 f"**Hosted by** <@{giveaway['created_by']}>", f"**Entries** {count}"]
        if role_id:
            lines.append(f"**Role needed** <@&{role_id}>")
        if level:
            lines.append(f"**Level needed** {level}")
        embed = discord.Embed(title=f"🎁 {giveaway['prize']}", description="\n".join(lines), color=Colors.PRIMARY)
        embed.set_footer(text=f"Pity luck: every loss adds a ticket (up to +{MAX_PITY}) until you win.")
        return embed

    async def message_of(self, giveaway: dict) -> Optional[discord.Message]:
        channel = self.bot.get_channel(giveaway["channel_id"])
        if not channel or not giveaway["message_id"]:
            return None
        try:
            return await channel.fetch_message(giveaway["message_id"])
        except discord.HTTPException:
            return None

    async def refresh(self, giveaway: dict):
        message = await self.message_of(giveaway)
        if message:
            try:
                await message.edit(embed=await self.embed(giveaway))
            except discord.HTTPException:
                pass

    # ========== ENTERING ==========
    async def toggle_entry(self, interaction: discord.Interaction, giveaway_id: int):
        giveaway = await self.get(giveaway_id)
        if not giveaway or not giveaway["active"]:
            return await interaction.response.send_message("❌ This giveaway has ended.", ephemeral=True)
        key = (giveaway_id, interaction.user.id)
        removed = await self.bot.db.execute(
            "DELETE FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?", key)
        if removed.rowcount:
            text = "👋 You left the giveaway."
        else:
            problem = await self.missing(giveaway, interaction.user)
            if problem:
                return await interaction.response.send_message(f"❌ {problem}", ephemeral=True)
            await self.bot.db.execute(
                "INSERT OR IGNORE INTO giveaway_entries (giveaway_id, user_id) VALUES (?, ?)", key)
            tickets = await self.tickets(giveaway["guild_id"], interaction.user.id)
            text = f"🎉 You're in with **{tickets}** ticket{'s' if tickets > 1 else ''}. Press again to leave."
        await interaction.response.send_message(text, ephemeral=True)
        await self.refresh(giveaway)

    # ========== DRAWING ==========
    async def draw(self, giveaway: dict, guild: discord.Guild, exclude: list = ()) -> list:
        """Weighted pick from people who are still here and still qualify."""
        pool, weights = [], []
        for user_id in await self.entries(giveaway["id"]):
            member = guild.get_member(user_id)
            if member and user_id not in exclude and not await self.missing(giveaway, member):
                pool.append(user_id)
                weights.append(await self.tickets(guild.id, user_id))
        winners = []
        while pool and len(winners) < giveaway["winners_count"]:
            index = random.choices(range(len(pool)), weights)[0]
            winners.append(pool.pop(index))
            weights.pop(index)
        return winners

    async def finish(self, giveaway: dict, guild: discord.Guild) -> Optional[list]:
        """None if it had already been ended."""
        claimed = await self.bot.db.execute(
            "UPDATE giveaways SET active = 0 WHERE id = ? AND active = 1", (giveaway["id"],))
        if not claimed.rowcount:
            return None
        winners = await self.draw(giveaway, guild)
        await self.bot.db.execute(
            "UPDATE giveaways SET winners = ?, ended_at = ? WHERE id = ?",
            (",".join(map(str, winners)), utc_now().isoformat(), giveaway["id"]))

        result = mentions(winners) or "nobody (no eligible entries)"
        message = await self.message_of(giveaway)
        if message:
            embed = discord.Embed(title=f"🏆 {giveaway['prize']}", color=discord.Color.gold(),
                                  description=f"**Ended** <t:{unix(utc_now().isoformat())}:R>\n**Winners** {result}")
            try:
                await message.edit(embed=embed, view=None)
                await message.reply(f"🎉 Congratulations {result}! You won **{giveaway['prize']}**."
                                    if winners else f"📭 No winner for **{giveaway['prize']}**.")
            except discord.HTTPException as e:
                print(f"Giveaway {giveaway['id']} announcement failed: {e}")
        return winners

    @tasks.loop(seconds=20)
    async def expire(self):
        due = await self.bot.db.fetchall(
            "SELECT * FROM giveaways WHERE active = 1 AND ends_at <= ?", (utc_now().isoformat(),))
        for giveaway in due:
            guild = self.bot.get_guild(giveaway["guild_id"])
            if not guild:  # Discord outage or the bot left: don't draw against an empty server
                continue
            try:
                await self.finish(giveaway, guild)
            except Exception as e:
                print(f"Giveaway {giveaway['id']} failed: {e}")

    @expire.before_loop
    async def before_expire(self):
        await self.bot.wait_until_ready()

    # ========== COMMANDS ==========
    async def find(self, ctx, message: Optional[str], active: int) -> Optional[dict]:
        """By message ID or link, otherwise the latest one in this channel."""
        if message:
            match = re.search(r"(\d{15,21})/?$", message.strip())
            row = match and await self.bot.db.fetchone(
                "SELECT * FROM giveaways WHERE message_id = ? AND guild_id = ? AND active = ?",
                (int(match[1]), ctx.guild.id, active))
        else:
            row = await self.bot.db.fetchone(
                "SELECT * FROM giveaways WHERE channel_id = ? AND guild_id = ? AND active = ? "
                "ORDER BY id DESC LIMIT 1", (ctx.channel.id, ctx.guild.id, active))
        if not row:
            kind = "running" if active else "ended"
            await ctx.send(f"❌ I couldn't find that {kind} giveaway.", ephemeral=True)
        return row or None

    @commands.hybrid_command(name="gcreate", aliases=["gc", "gstart"])
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    async def create(self, ctx, duration: Duration, winners: commands.Range[int, 1, 25], *, prize: str):
        """Start a giveaway here, e.g. gcreate 2d 1 Nitro."""
        ends = utc_now() + timedelta(seconds=duration)
        cursor = await self.bot.db.execute(
            "INSERT INTO giveaways (guild_id, channel_id, prize, winners_count, ends_at, active, created_by) "
            "VALUES (?, ?, ?, ?, ?, 1, ?)",
            (ctx.guild.id, ctx.channel.id, prize[:200], winners, ends.isoformat(), ctx.author.id))
        giveaway = await self.get(cursor.lastrowid)
        view = discord.ui.View(timeout=None)
        view.add_item(EnterButton(giveaway["id"]))
        try:
            message = await ctx.channel.send(embed=await self.embed(giveaway), view=view)
        except discord.HTTPException:
            await self.bot.db.execute("DELETE FROM giveaways WHERE id = ?", (giveaway["id"],))
            return await ctx.send("❌ I can't post embeds in this channel.", ephemeral=True)
        await self.bot.db.execute("UPDATE giveaways SET message_id = ? WHERE id = ?", (message.id, giveaway["id"]))
        await ctx.send(f"✅ Started. Add entry rules with `{ctx.clean_prefix}grequire {message.id} @role 5`.",
                       ephemeral=True)

    @commands.hybrid_command(name="grequire")
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    async def require(self, ctx, message: str, role: Optional[discord.Role] = None,
                      level: commands.Range[int, 0, 1000] = 0):
        """Require a role and/or level to enter. Leave both empty to clear."""
        giveaway = await self.find(ctx, message, 1)
        if not giveaway:
            return
        await self.bot.db.execute("UPDATE giveaways SET required_role_id = ? WHERE id = ?",
                                  (role.id if role else None, giveaway["id"]))
        await self.bot.db.execute(
            "INSERT INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, setting) DO UPDATE SET value = excluded.value",
            (ctx.guild.id, f"giveaway_level_{giveaway['id']}", str(level)))
        await self.refresh(await self.get(giveaway["id"]))
        await ctx.send("✅ Entry rules updated. Anyone who doesn't qualify can't win.", ephemeral=True)

    @commands.hybrid_command(name="gend")
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    async def end(self, ctx, message: str = None):
        """End a giveaway now."""
        giveaway = await self.find(ctx, message, 1)
        if giveaway:
            winners = await self.finish(giveaway, ctx.guild)
            await ctx.send(f"✅ Ended. Winners: {mentions(winners or []) or 'none'}", ephemeral=True)

    @commands.hybrid_command(name="greroll")
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    async def reroll(self, ctx, message: str = None):
        """Pick new winners, skipping everyone who already won."""
        giveaway = await self.find(ctx, message, 0)
        if not giveaway:
            return
        previous = ids(giveaway["winners"])
        winners = await self.draw(giveaway, ctx.guild, exclude=previous)
        if not winners:
            return await ctx.send("📭 Nobody else is eligible.", ephemeral=True)
        await self.bot.db.execute("UPDATE giveaways SET winners = ? WHERE id = ?",
                                  (",".join(map(str, previous + winners)), giveaway["id"]))
        await ctx.send(f"🔄 New winners for **{giveaway['prize']}**: {mentions(winners)}")

    @commands.hybrid_command(name="gcancel")
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    async def cancel(self, ctx, message: str = None):
        """Cancel a giveaway with no winner."""
        giveaway = await self.find(ctx, message, 1)
        if not giveaway:
            return
        await self.bot.db.execute("UPDATE giveaways SET active = 0 WHERE id = ?", (giveaway["id"],))
        post = await self.message_of(giveaway)
        if post:
            try:
                await post.edit(embed=discord.Embed(title=f"🚫 {giveaway['prize']}", description="Cancelled."),
                                view=None)
            except discord.HTTPException:
                pass
        await ctx.send("✅ Cancelled.", ephemeral=True)

    @commands.hybrid_command(name="glist")
    @commands.guild_only()
    @commands.has_permissions(administrator=True)
    async def list_giveaways(self, ctx):
        """Running giveaways."""
        rows = await self.bot.db.fetchall(
            "SELECT * FROM giveaways WHERE guild_id = ? AND active = 1 ORDER BY ends_at LIMIT 15", (ctx.guild.id,))
        lines = [f"**{g['prize']}** · <t:{unix(g['ends_at'])}:R> · "
                 f"https://discord.com/channels/{ctx.guild.id}/{g['channel_id']}/{g['message_id']}" for g in rows]
        await ctx.send("\n".join(lines)[:2000] or "📭 No running giveaways.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Giveaway(bot))
