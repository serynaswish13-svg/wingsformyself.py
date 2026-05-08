import discord
from discord.ext import commands
from systems.database import Database
from config import Colors
from datetime import datetime, timedelta
import asyncio

class Audiomack(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ═════════════════════════════════════════════════════════════
    #  SCROBBLE
    # ═════════════════════════════════════════════════════════════
    @commands.hybrid_command(name="scrobble", aliases=["sc"])
    async def scrobble(self, ctx, *, song: str):
        """Scrobble a song you're listening to on Audiomack."""
        # Parse song and artist (format: "Song Name by Artist" or "Song Name - Artist")
        artist = None
        song_name = song

        for sep in [" by ", " - ", " – "]:
            if sep in song:
                parts = song.split(sep, 1)
                song_name = parts[0].strip()
                artist = parts[1].strip() if len(parts) > 1 else None
                break

        db = Database()
        await db.execute(
            "INSERT INTO scrobbles (user_id, guild_id, song_name, artist, scrobbled_at) VALUES (?,?,?,?,?)",
            (ctx.author.id, ctx.guild.id, song_name, artist, datetime.utcnow().isoformat())
        )
        await db.close()

        # Generate Audiomack search link
        search_query = song.replace(" ", "+")
        link = f"https://audiomack.com/search?q={search_query}"

        embed = discord.Embed(
            description=f"🍃 **{ctx.author.display_name}** scrobbled",
            color=Colors.PRIMARY
        )
        embed.add_field(name="Song", value=f"[{song_name}]({link})", inline=True)
        if artist:
            embed.add_field(name="Artist", value=artist, inline=True)
        embed.set_footer(text="Audiomack Scrobbler")

        await ctx.send(embed=embed)

    # ═════════════════════════════════════════════════════════════
    #  RECENT SCROBBLES
    # ═════════════════════════════════════════════════════════════
    @commands.hybrid_command(name="recent", aliases=["rt", "recenttracks"])
    async def recent(self, ctx, user: discord.Member = None):
        """View your recent scrobbles."""
        target = user or ctx.author
        db = Database()
        rows = await db.fetchall(
            "SELECT song_name, artist, scrobbled_at FROM scrobbles WHERE user_id=? AND guild_id=? ORDER BY scrobbled_at DESC LIMIT 10",
            (target.id, ctx.guild.id)
        )
        await db.close()

        if not rows:
            return await ctx.send(f"No scrobbles yet for {target.display_name}.", ephemeral=True)

        embed = discord.Embed(
            title=f"🍃 {target.display_name}'s Recent Scrobbles",
            color=Colors.PRIMARY
        )

        for i, row in enumerate(rows, 1):
            ts = datetime.fromisoformat(row[2]) if isinstance(row[2], str) else row[2]
            time_str = ts.strftime("%b %d, %H:%M")
            song_text = row[0]
            if row[1]:
                song_text += f" — {row[1]}"
            embed.add_field(
                name=f"{i}. {time_str}",
                value=song_text,
                inline=False
            )

        await ctx.send(embed=embed)

    # ═════════════════════════════════════════════════════════════
    #  TOP SONGS
    # ═════════════════════════════════════════════════════════════
    @commands.hybrid_command(name="topsongs", aliases=["ts"])
    async def topsongs(self, ctx, user: discord.Member = None, period: str = "all"):
        """View your top scrobbled songs. Period: all, week, month"""
        target = user or ctx.author
        db = Database()

        if period == "week":
            since = (datetime.utcnow() - timedelta(days=7)).isoformat()
            rows = await db.fetchall(
                "SELECT song_name, artist, COUNT(*) as plays FROM scrobbles WHERE user_id=? AND guild_id=? AND scrobbled_at >= ? GROUP BY song_name, artist ORDER BY plays DESC LIMIT 10",
                (target.id, ctx.guild.id, since)
            )
        elif period == "month":
            since = (datetime.utcnow() - timedelta(days=30)).isoformat()
            rows = await db.fetchall(
                "SELECT song_name, artist, COUNT(*) as plays FROM scrobbles WHERE user_id=? AND guild_id=? AND scrobbled_at >= ? GROUP BY song_name, artist ORDER BY plays DESC LIMIT 10",
                (target.id, ctx.guild.id, since)
            )
        else:
            rows = await db.fetchall(
                "SELECT song_name, artist, COUNT(*) as plays FROM scrobbles WHERE user_id=? AND guild_id=? GROUP BY song_name, artist ORDER BY plays DESC LIMIT 10",
                (target.id, ctx.guild.id)
            )

        await db.close()

        if not rows:
            return await ctx.send(f"No scrobbles for {target.display_name}.", ephemeral=True)

        embed = discord.Embed(
            title=f"🍃 {target.display_name}'s Top Songs ({period})",
            color=Colors.PRIMARY
        )

        for i, row in enumerate(rows, 1):
            song = row[0]
            if row[1]:
                song += f" — {row[1]}"
            embed.add_field(
                name=f"{i}. {row[2]} plays",
                value=song,
                inline=False
            )

        await ctx.send(embed=embed)

    # ═════════════════════════════════════════════════════════════
    #  STATS
    # ═════════════════════════════════════════════════════════════
    @commands.hybrid_command(name="amstats", aliases=["ams"])
    async def amstats(self, ctx, user: discord.Member = None):
        """View your Audiomack scrobbling stats."""
        target = user or ctx.author
        db = Database()

        total = await db.fetch(
            "SELECT COUNT(*) as count FROM scrobbles WHERE user_id=? AND guild_id=?",
            (target.id, ctx.guild.id)
        )
        unique_songs = await db.fetch(
            "SELECT COUNT(DISTINCT song_name) as count FROM scrobbles WHERE user_id=? AND guild_id=?",
            (target.id, ctx.guild.id)
        )
        unique_artists = await db.fetch(
            "SELECT COUNT(DISTINCT artist) as count FROM scrobbles WHERE user_id=? AND guild_id=? AND artist IS NOT NULL",
            (target.id, ctx.guild.id)
        )
        first = await db.fetch(
            "SELECT scrobbled_at FROM scrobbles WHERE user_id=? AND guild_id=? ORDER BY scrobbled_at ASC LIMIT 1",
            (target.id, ctx.guild.id)
        )
        last = await db.fetch(
            "SELECT song_name, artist, scrobbled_at FROM scrobbles WHERE user_id=? AND guild_id=? ORDER BY scrobbled_at DESC LIMIT 1",
            (target.id, ctx.guild.id)
        )
        await db.close()

        embed = discord.Embed(
            title=f"🍃 {target.display_name}'s Audiomack Stats",
            color=Colors.PRIMARY
        )

        embed.add_field(name="Total Scrobbles", value=str(total[0] if total else 0), inline=True)
        embed.add_field(name="Unique Songs", value=str(unique_songs[0] if unique_songs else 0), inline=True)
        embed.add_field(name="Unique Artists", value=str(unique_artists[0] if unique_artists else 0), inline=True)

        if first and first[0]:
            ts = datetime.fromisoformat(first[0]) if isinstance(first[0], str) else first[0]
            embed.add_field(name="First Scrobble", value=ts.strftime("%b %d, %Y"), inline=True)

        if last:
            last_song = last[0]
            if last[1]:
                last_song += f" — {last[1]}"
            ts = datetime.fromisoformat(last[2]) if isinstance(last[2], str) else last[2]
            embed.add_field(name="Last Scrobble", value=f"{last_song}\n{ts.strftime('%b %d, %H:%M')}", inline=False)

        await ctx.send(embed=embed)

    # ═════════════════════════════════════════════════════════════
    #  LEADERBOARD
    # ═════════════════════════════════════════════════════════════
    @commands.hybrid_command(name="topscrobblers", aliases=["tsl"])
    async def topscrobblers(self, ctx):
        """View the server's top scrobblers."""
        db = Database()
        rows = await db.fetchall(
            "SELECT user_id, COUNT(*) as plays FROM scrobbles WHERE guild_id=? GROUP BY user_id ORDER BY plays DESC LIMIT 10",
            (ctx.guild.id,)
        )
        await db.close()

        if not rows:
            return await ctx.send("No scrobbles yet.", ephemeral=True)

        embed = discord.Embed(
            title="🍃 Top Scrobblers",
            color=Colors.PRIMARY
        )

        for i, row in enumerate(rows, 1):
            user = ctx.guild.get_member(row[0])
            name = user.display_name if user else f"Unknown ({row[0]})"
            embed.add_field(
                name=f"{i}. {name}",
                value=f"{row[1]} scrobbles",
                inline=False
            )

        await ctx.send(embed=embed)

    # ═════════════════════════════════════════════════════════════
    #  SEARCH AUDIOMACK
    # ═════════════════════════════════════════════════════════════
    @commands.hybrid_command(name="amsearch", aliases=["ams"])
    async def amsearch(self, ctx, *, query: str):
        """Get an Audiomack search link."""
        search_query = query.replace(" ", "+")
        link = f"https://audiomack.com/search?q={search_query}"

        embed = discord.Embed(
            title="🍃 Audiomack Search",
            description=f"[Click here to search for **{query}** on Audiomack]({link})",
            color=Colors.PRIMARY
        )
        embed.set_footer(text="audiomack.com")

        await ctx.send(embed=embed)

    # ═════════════════════════════════════════════════════════════
    #  NOW PLAYING (manual)
    # ═════════════════════════════════════════════════════════════
    @commands.hybrid_command(name="nowplaying", aliases=["np"])
    async def nowplaying(self, ctx, user: discord.Member = None):
        """See what someone last scrobbled."""
        target = user or ctx.author
        db = Database()
        row = await db.fetch(
            "SELECT song_name, artist, scrobbled_at FROM scrobbles WHERE user_id=? AND guild_id=? ORDER BY scrobbled_at DESC LIMIT 1",
            (target.id, ctx.guild.id)
        )
        await db.close()

        if not row:
            return await ctx.send(f"No scrobbles for {target.display_name}.", ephemeral=True)

        song = row[0]
        if row[1]:
            song += f" — {row[1]}"
        ts = datetime.fromisoformat(row[2]) if isinstance(row[2], str) else row[2]

        embed = discord.Embed(
            title=f"🍃 {target.display_name} is listening to",
            description=song,
            color=Colors.PRIMARY
        )
        embed.set_footer(text=f"Scrobbled at {ts.strftime('%b %d, %H:%M')}")

        await ctx.send(embed=embed)

async def setup(bot):
    await bot.add_cog(Audiomack(bot))