import re
import time

import discord
from discord.ext import commands

from config import Colors
from systems.database import Database

BIO_LIMIT = 200
REP_EVERY = 24 * 60 * 60


class Profile(commands.Cog):
    """Member profile cards with a bio, colour, reputation, level and coins."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    async def row(self, guild_id: int, user_id: int) -> dict:
        row = await Database().fetchone(
            "SELECT * FROM profiles WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))
        return row or {"bio": None, "color": None, "reps": 0, "last_rep": 0}

    async def change(self, guild_id: int, user_id: int, column: str, value):
        """column always comes from this file, never from a user."""
        await Database().execute(
            f"INSERT INTO profiles (guild_id, user_id, {column}) VALUES (?, ?, ?) "
            f"ON CONFLICT(guild_id, user_id) DO UPDATE SET {column} = excluded.{column}",
            (guild_id, user_id, value))

    @commands.group(name="profile", aliases=["pf"], invoke_without_command=True)
    async def profile(self, ctx, *, member: discord.Member = None):
        """Show a profile: profile [@user]"""
        member = member or ctx.author
        db, ids = Database(), (ctx.guild.id, member.id)
        data = await self.row(*ids)
        level = await db.fetchone("SELECT level, xp FROM levels WHERE guild_id = ? AND user_id = ?", ids)
        money = await db.fetchone("SELECT wallet, bank FROM economy WHERE guild_id = ? AND user_id = ?", ids)

        color = data["color"] if data["color"] is not None else (member.color.value or Colors.PRIMARY)
        embed = discord.Embed(title=member.display_name, color=color,
                              description=discord.utils.escape_markdown(data["bio"] or "No bio yet."))
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="⭐ Rep", value=str(data["reps"]))
        embed.add_field(name="📈 Level", value=f"{level['level']} ({level['xp']:,} XP)" if level else "No XP yet")
        embed.add_field(name="💰 Coins", value=f"{money['wallet'] + money['bank']:,}" if money else "0")
        if member.joined_at:
            embed.add_field(name="📅 Joined", value=discord.utils.format_dt(member.joined_at, "D"))
        if member.top_role != ctx.guild.default_role:
            embed.add_field(name="🎭 Top role", value=member.top_role.mention)
        embed.set_footer(text=f"{ctx.clean_prefix}profile bio | color | rep")
        await ctx.send(embed=embed)

    @profile.command(name="bio")
    async def bio(self, ctx, *, text: str = ""):
        """Set your bio (empty clears it)"""
        if len(text) > BIO_LIMIT:
            return await ctx.send(f"❌ Keep it under {BIO_LIMIT} characters.")
        if re.search(r"https?://|discord\.gg/|discord\.com/invite", text, re.IGNORECASE):
            return await ctx.send("❌ Links aren't allowed in bios.")
        await self.change(ctx.guild.id, ctx.author.id, "bio", text.strip() or None)
        await ctx.send("✅ Bio updated." if text.strip() else "✅ Bio cleared.")

    @profile.command(name="color", aliases=["colour"])
    async def color(self, ctx, value: str = None):
        """Set your card colour, like #2d8a4e (empty resets)"""
        color = None
        if value:
            if not re.fullmatch(r"#?[0-9a-fA-F]{6}", value):
                return await ctx.send("❌ Use a hex code like `#2d8a4e`.")
            color = int(value.lstrip("#"), 16)
        await self.change(ctx.guild.id, ctx.author.id, "color", color)
        await ctx.send("✅ Colour updated." if value else "✅ Colour reset.")

    async def give_rep(self, ctx, member: discord.Member):
        if member.bot or member.id == ctx.author.id:
            return await ctx.send("❌ Pick another person.")
        async with Database().transaction():  # so two quick messages can't give two reps
            mine = await self.row(ctx.guild.id, ctx.author.id)
            ready = (mine["last_rep"] or 0) + REP_EVERY
            if time.time() >= ready:
                await self.change(ctx.guild.id, ctx.author.id, "last_rep", time.time())
                reps = (await self.row(ctx.guild.id, member.id))["reps"] + 1
                await self.change(ctx.guild.id, member.id, "reps", reps)
                ready = None
        if ready:
            return await ctx.send(f"⏳ You can give rep again <t:{int(ready)}:R>.")
        await ctx.send(f"⭐ You gave {member.mention} a rep. They now have **{reps}**.",
                       allowed_mentions=discord.AllowedMentions.none())

    @commands.command(name="rep")
    async def rep(self, ctx, *, member: discord.Member):
        """Give someone reputation, once a day"""
        await self.give_rep(ctx, member)

    @profile.command(name="rep")
    async def profile_rep(self, ctx, *, member: discord.Member):
        """Give someone reputation, once a day"""
        await self.give_rep(ctx, member)

    @profile.command(name="top")
    async def top(self, ctx):
        """Most reputation in this server"""
        rows = await Database().fetchall(
            "SELECT user_id, reps FROM profiles WHERE guild_id = ? AND reps > 0 ORDER BY reps DESC LIMIT 10",
            (ctx.guild.id,))
        text = "\n".join(f"`{i}.` <@{r['user_id']}> - {r['reps']}" for i, r in enumerate(rows, 1))
        await ctx.send(embed=discord.Embed(title="⭐ Top reputation", color=Colors.PRIMARY,
                                           description=text or "Nobody has rep yet."))

    @profile.command(name="clear")
    @commands.has_permissions(manage_messages=True)
    async def clear(self, ctx, *, member: discord.Member):
        """Moderators: remove someone's bio"""
        await self.change(ctx.guild.id, member.id, "bio", None)
        await ctx.send(f"✅ Cleared the bio for **{discord.utils.escape_markdown(member.display_name)}**.")


async def setup(bot: commands.Bot):
    await bot.add_cog(Profile(bot))
