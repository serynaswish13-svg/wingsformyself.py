import discord
from discord.ext import commands
from discord.ui import View, Button
from systems.database import Database
from config import Colors
from datetime import datetime, timedelta
import random

class BattleView(View):
    def __init__(self, challenger, opponent):
        super().__init__(timeout=120)
        self.challenger = challenger
        self.opponent = opponent
        self.votes = {challenger.id: set(), opponent.id: set()}
        self.message = None

    @discord.ui.button(label="Vote 🍃", style=discord.ButtonStyle.green)
    async def vote_challenger(self, interaction: discord.Interaction, button: Button):
        if interaction.user.id in self.votes[self.opponent.id]:
            return await interaction.response.send_message("You already voted!", ephemeral=True)
        if interaction.user.id in self.votes[self.challenger.id]:
            self.votes[self.challenger.id].remove(interaction.user.id)
        else:
            self.votes[self.challenger.id].add(interaction.user.id)
        await self.update_embed()
        await interaction.response.send_message(f"Voted for {self.challenger.display_name}!", ephemeral=True)

    @discord.ui.button(label="Vote 🔥", style=discord.ButtonStyle.red)
    async def vote_opponent(self, interaction: discord.Interaction, button: Button):
        if interaction.user.id in self.votes[self.challenger.id]:
            return await interaction.response.send_message("You already voted!", ephemeral=True)
        if interaction.user.id in self.votes[self.opponent.id]:
            self.votes[self.opponent.id].remove(interaction.user.id)
        else:
            self.votes[self.opponent.id].add(interaction.user.id)
        await self.update_embed()
        await interaction.response.send_message(f"Voted for {self.opponent.display_name}!", ephemeral=True)

    async def update_embed(self):
        embed = discord.Embed(
            title="🍃 Music Taste Battle",
            description=f"{self.challenger.mention} vs {self.opponent.mention}",
            color=Colors.PRIMARY
        )
        embed.add_field(name=self.challenger.display_name, value=f"Votes: {len(self.votes[self.challenger.id])}", inline=True)
        embed.add_field(name=self.opponent.display_name, value=f"Votes: {len(self.votes[self.opponent.id])}", inline=True)
        embed.set_footer(text="Vote for who has better music taste!")
        await self.message.edit(embed=embed)

class Audiomack(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ═════════════════════════════════════════════════════════════
    #  SCROBBLE
    # ═════════════════════════════════════════════════════════════
    @commands.command(name="scrobble", aliases=["sc"])
    async def scrobble(self, ctx, platform: str = None, *, song: str = None):
        if not song and platform:
            song = platform
            platform = "am"

        if not song:
            return await ctx.send("Usage: `,,scrobble <platform> <song>` — Platform: am, sc, sp")

        platform = platform.lower() if platform else "am"
        if platform not in ("am", "sc", "sp"):
            return await ctx.send("Platforms: `am` (Audiomack), `sc` (SoundCloud), `sp` (Spotify)")

        artist = None
        song_name = song
        for sep in [" by ", " - ", " – "]:
            if sep in song:
                parts = song.split(sep, 1)
                song_name = parts[0].strip()
                artist = parts[1].strip() if len(parts) > 1 else None
                break

        platform_names = {"am": "Audiomack", "sc": "SoundCloud", "sp": "Spotify"}
        platform_links = {
            "am": f"https://audiomack.com/search?q={song_name.replace(' ', '+')}",
            "sc": f"https://soundcloud.com/search?q={song_name.replace(' ', '+')}",
            "sp": f"https://open.spotify.com/search/{song_name.replace(' ', '%20')}"
        }

        db = Database()
        await db.execute(
            "INSERT INTO scrobbles (user_id, guild_id, song_name, artist, platform, scrobbled_at) VALUES (?,?,?,?,?,?)",
            (ctx.author.id, ctx.guild.id, song_name, artist, platform, datetime.utcnow().isoformat())
        )
        await db.close()

        embed = discord.Embed(
            description=f"🍃 **{ctx.author.display_name}** scrobbled on {platform_names.get(platform, 'Audiomack')}",
            color=Colors.PRIMARY
        )
        embed.add_field(name="Song", value=f"[{song_name}]({platform_links.get(platform, '')})", inline=True)
        if artist:
            embed.add_field(name="Artist", value=artist, inline=True)
        embed.set_footer(text=f"{platform_names.get(platform, 'Audiomack')} Scrobbler")
        await ctx.send(embed=embed)

    # ═════════════════════════════════════════════════════════════
    #  NOW PLAYING
    # ═════════════════════════════════════════════════════════════
    @commands.command(name="nowplaying", aliases=["np"])
    async def nowplaying(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        for activity in target.activities:
            if isinstance(activity, discord.Spotify):
                embed = discord.Embed(
                    title="🍃 Now Playing on Spotify",
                    description=f"**{activity.title}**\nby {activity.artist}",
                    color=0x1DB954
                )
                embed.set_thumbnail(url=activity.album_cover_url)
                embed.add_field(name="Album", value=activity.album)
                embed.add_field(name="Duration", value=str(activity.duration).split(".")[0])
                embed.set_footer(text="Spotify")
                return await ctx.send(embed=embed)

        db = Database()
        row = await db.fetch(
            "SELECT song_name, artist, platform, scrobbled_at FROM scrobbles WHERE user_id=? AND guild_id=? ORDER BY scrobbled_at DESC LIMIT 1",
            (target.id, ctx.guild.id)
        )
        await db.close()

        if row:
            platform_names = {"am": "Audiomack", "sc": "SoundCloud", "sp": "Spotify"}
            song = row[0]
            if row[1]: song += f" — {row[1]}"
            ts = datetime.fromisoformat(row[3]) if isinstance(row[3], str) else row[3]
            embed = discord.Embed(
                title=f"🍃 Last Scrobbled on {platform_names.get(row[2], '?')}",
                description=song,
                color=Colors.PRIMARY
            )
            embed.set_footer(text=f"Scrobbled at {ts.strftime('%b %d, %H:%M')}")
            return await ctx.send(embed=embed)

        await ctx.send(f"No Spotify activity or scrobbles for {target.display_name}.", ephemeral=True)

    # ═════════════════════════════════════════════════════════════
    #  RECENT
    # ═════════════════════════════════════════════════════════════
    @commands.command(name="recent", aliases=["rt"])
    async def recent(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        db = Database()
        rows = await db.fetchall(
            "SELECT song_name, artist, platform, scrobbled_at FROM scrobbles WHERE user_id=? AND guild_id=? ORDER BY scrobbled_at DESC LIMIT 10",
            (target.id, ctx.guild.id)
        )
        await db.close()

        if not rows:
            return await ctx.send(f"No scrobbles yet for {target.display_name}.", ephemeral=True)

        platform_names = {"am": "AM", "sc": "SC", "sp": "SP"}
        embed = discord.Embed(title=f"🍃 {target.display_name}'s Recent Scrobbles", color=Colors.PRIMARY)
        for i, row in enumerate(rows, 1):
            ts = datetime.fromisoformat(row[3]) if isinstance(row[3], str) else row[3]
            time_str = ts.strftime("%b %d, %H:%M")
            song_text = row[0]
            if row[1]: song_text += f" — {row[1]}"
            platform_tag = platform_names.get(row[2], "?")
            embed.add_field(name=f"{i}. [{platform_tag}] {time_str}", value=song_text, inline=False)
        await ctx.send(embed=embed)

    # ═════════════════════════════════════════════════════════════
    #  TOP SONGS
    # ═════════════════════════════════════════════════════════════
    @commands.command(name="topsongs", aliases=["ts"])
    async def topsongs(self, ctx, user: discord.Member = None, period: str = "all"):
        target = user or ctx.author
        db = Database()

        if period == "week":
            since = (datetime.utcnow() - timedelta(days=7)).isoformat()
            rows = await db.fetchall(
                "SELECT song_name, artist, platform, COUNT(*) as plays FROM scrobbles WHERE user_id=? AND guild_id=? AND scrobbled_at >= ? GROUP BY song_name ORDER BY plays DESC LIMIT 10",
                (target.id, ctx.guild.id, since)
            )
        elif period == "month":
            since = (datetime.utcnow() - timedelta(days=30)).isoformat()
            rows = await db.fetchall(
                "SELECT song_name, artist, platform, COUNT(*) as plays FROM scrobbles WHERE user_id=? AND guild_id=? AND scrobbled_at >= ? GROUP BY song_name ORDER BY plays DESC LIMIT 10",
                (target.id, ctx.guild.id, since)
            )
        else:
            rows = await db.fetchall(
                "SELECT song_name, artist, platform, COUNT(*) as plays FROM scrobbles WHERE user_id=? AND guild_id=? GROUP BY song_name ORDER BY plays DESC LIMIT 10",
                (target.id, ctx.guild.id)
            )

        await db.close()

        if not rows:
            return await ctx.send(f"No scrobbles for {target.display_name}.", ephemeral=True)

        platform_names = {"am": "AM", "sc": "SC", "sp": "SP"}
        embed = discord.Embed(title=f"🍃 {target.display_name}'s Top Songs ({period})", color=Colors.PRIMARY)
        for i, row in enumerate(rows, 1):
            song = row[0]
            if row[1]: song += f" — {row[1]}"
            platform_tag = platform_names.get(row[2], "?")
            embed.add_field(name=f"{i}. [{platform_tag}] {row[3]} plays", value=song, inline=False)
        await ctx.send(embed=embed)

    # ═════════════════════════════════════════════════════════════
    #  STATS
    # ═════════════════════════════════════════════════════════════
    @commands.command(name="scrobbles", aliases=["scrb"])
    async def scrobbles(self, ctx, user: discord.Member = None):
        target = user or ctx.author
        db = Database()

        total = await db.fetch("SELECT COUNT(*) FROM scrobbles WHERE user_id=? AND guild_id=?", (target.id, ctx.guild.id))
        am_count = await db.fetch("SELECT COUNT(*) FROM scrobbles WHERE user_id=? AND guild_id=? AND platform='am'", (target.id, ctx.guild.id))
        sc_count = await db.fetch("SELECT COUNT(*) FROM scrobbles WHERE user_id=? AND guild_id=? AND platform='sc'", (target.id, ctx.guild.id))
        sp_count = await db.fetch("SELECT COUNT(*) FROM scrobbles WHERE user_id=? AND guild_id=? AND platform='sp'", (target.id, ctx.guild.id))
        unique = await db.fetch("SELECT COUNT(DISTINCT song_name) FROM scrobbles WHERE user_id=? AND guild_id=?", (target.id, ctx.guild.id))
        await db.close()

        embed = discord.Embed(title=f"🍃 {target.display_name}'s Stats", color=Colors.PRIMARY)
        embed.add_field(name="Total Scrobbles", value=str(total[0] if total else 0), inline=True)
        embed.add_field(name="Unique Songs", value=str(unique[0] if unique else 0), inline=True)
        embed.add_field(name="Audiomack", value=str(am_count[0] if am_count else 0), inline=True)
        embed.add_field(name="SoundCloud", value=str(sc_count[0] if sc_count else 0), inline=True)
        embed.add_field(name="Spotify", value=str(sp_count[0] if sp_count else 0), inline=True)
        await ctx.send(embed=embed)

    # ═════════════════════════════════════════════════════════════
    #  LEADERBOARD
    # ═════════════════════════════════════════════════════════════
    @commands.command(name="topscrobblers", aliases=["tsl"])
    async def topscrobblers(self, ctx):
        db = Database()
        rows = await db.fetchall(
            "SELECT user_id, COUNT(*) as plays FROM scrobbles WHERE guild_id=? GROUP BY user_id ORDER BY plays DESC LIMIT 10",
            (ctx.guild.id,)
        )
        await db.close()

        if not rows:
            return await ctx.send("No scrobbles yet.", ephemeral=True)

        embed = discord.Embed(title="🍃 Top Scrobblers", color=Colors.PRIMARY)
        for i, row in enumerate(rows, 1):
            user = ctx.guild.get_member(row[0])
            name = user.display_name if user else f"Unknown ({row[0]})"
            embed.add_field(name=f"{i}. {name}", value=f"{row[1]} scrobbles", inline=False)
        await ctx.send(embed=embed)

    # ═════════════════════════════════════════════════════════════
    #  SEARCH
    # ═════════════════════════════════════════════════════════════
    @commands.command(name="search")
    async def search(self, ctx, platform: str = "am", *, query: str = ""):
        if platform not in ("am", "sc", "sp"):
            query = f"{platform} {query}"
            platform = "am"

        platform_names = {"am": "Audiomack", "sc": "SoundCloud", "sp": "Spotify"}
        links = {
            "am": f"https://audiomack.com/search?q={query.replace(' ', '+')}",
            "sc": f"https://soundcloud.com/search?q={query.replace(' ', '+')}",
            "sp": f"https://open.spotify.com/search/{query.replace(' ', '%20')}"
        }

        embed = discord.Embed(
            title=f"🍃 Search on {platform_names.get(platform, 'Audiomack')}",
            description=f"[Click here to search for **{query}**]({links.get(platform, '')})",
            color=Colors.PRIMARY
        )
        await ctx.send(embed=embed)

    # ═════════════════════════════════════════════════════════════
    #  MUSIC BATTLE
    # ═════════════════════════════════════════════════════════════
    @commands.command(name="battle", aliases=["btl"])
    async def battle(self, ctx, opponent: discord.Member):
        """Challenge someone to a music taste battle!"""
        if opponent.bot:
            return await ctx.send("You can't battle a bot!", ephemeral=True)
        if opponent == ctx.author:
            return await ctx.send("You can't battle yourself!", ephemeral=True)

        # Get stats for both users
        db = Database()
        challenger_stats = await db.fetch("SELECT COUNT(*), COUNT(DISTINCT song_name) FROM scrobbles WHERE user_id=? AND guild_id=?", (ctx.author.id, ctx.guild.id))
        opponent_stats = await db.fetch("SELECT COUNT(*), COUNT(DISTINCT song_name) FROM scrobbles WHERE user_id=? AND guild_id=?", (opponent.id, ctx.guild.id))

        # Get recent artists for taste diversity
        challenger_artists = await db.fetchall("SELECT DISTINCT artist FROM scrobbles WHERE user_id=? AND guild_id=? AND artist IS NOT NULL LIMIT 5", (ctx.author.id, ctx.guild.id))
        opponent_artists = await db.fetchall("SELECT DISTINCT artist FROM scrobbles WHERE user_id=? AND guild_id=? AND artist IS NOT NULL LIMIT 5", (opponent.id, ctx.guild.id))

        # Get random song for each
        challenger_random = await db.fetch("SELECT song_name, artist FROM scrobbles WHERE user_id=? AND guild_id=? ORDER BY RANDOM() LIMIT 1", (ctx.author.id, ctx.guild.id))
        opponent_random = await db.fetch("SELECT song_name, artist FROM scrobbles WHERE user_id=? AND guild_id=? ORDER BY RANDOM() LIMIT 1", (opponent.id, ctx.guild.id))
        await db.close()

        ch_total = challenger_stats[0] if challenger_stats else 0
        ch_unique = challenger_stats[1] if challenger_stats else 0
        op_total = opponent_stats[0] if opponent_stats else 0
        op_unique = opponent_stats[1] if opponent_stats else 0

        ch_artists = ", ".join([r[0] for r in challenger_artists if r[0]]) or "None"
        op_artists = ", ".join([r[0] for r in opponent_artists if r[0]]) or "None"

        embed = discord.Embed(
            title=f"🍃 Music Taste Battle",
            description=f"{ctx.author.mention} **vs** {opponent.mention}",
            color=Colors.PRIMARY
        )

        embed.add_field(
            name=f"🍃 {ctx.author.display_name}",
            value=f"Scrobbles: {ch_total}\nUnique Songs: {ch_unique}\nRecent Artists: {ch_artists}\n"
                  f"Random Track: {challenger_random[0] if challenger_random else 'N/A'}{' — ' + challenger_random[1] if challenger_random and challenger_random[1] else ''}",
            inline=False
        )
        embed.add_field(
            name=f"🔥 {opponent.display_name}",
            value=f"Scrobbles: {op_total}\nUnique Songs: {op_unique}\nRecent Artists: {op_artists}\n"
                  f"Random Track: {opponent_random[0] if opponent_random else 'N/A'}{' — ' + opponent_random[1] if opponent_random and opponent_random[1] else ''}",
            inline=False
        )

        embed.set_footer(text="Vote for who has better music taste!")

        view = BattleView(ctx.author, opponent)
        msg = await ctx.send(embed=embed, view=view)
        view.message = msg

        # Auto-end battle after 60 seconds
        await asyncio.sleep(60)
        await msg.edit(view=None)

        ch_votes = len(view.votes[ctx.author.id])
        op_votes = len(view.votes[opponent.id])

        if ch_votes > op_votes:
            winner = ctx.author
        elif op_votes > ch_votes:
            winner = opponent
        else:
            winner = None

        result_embed = discord.Embed(
            title="🍃 Battle Results",
            description=f"{ctx.author.mention} ({ch_votes}) vs {opponent.mention} ({op_votes})",
            color=Colors.SUCCESS if winner == ctx.author else Colors.ERROR if winner == opponent else Colors.PRIMARY
        )

        if winner:
            result_embed.add_field(name="Winner", value=f"🍃 {winner.mention} has better music taste!")
        else:
            result_embed.add_field(name="Draw!", value="Both have equally great taste!")

        await ctx.send(embed=result_embed)

async def setup(bot):
    await bot.add_cog(Audiomack(bot))