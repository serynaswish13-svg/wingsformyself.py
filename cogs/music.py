import asyncio
import difflib
import os
import random
import re
import shlex
import shutil
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional
from urllib.parse import parse_qs, urlparse

import discord
import yt_dlp
from discord.ext import commands

from systems.database import Database

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COOKIES_PATH = os.path.join(BASE_DIR, "cookies.txt")

# render-build.sh installs FFmpeg to ~/bin, which may not be on PATH at runtime
FFMPEG = shutil.which("ffmpeg") or os.path.expanduser("~/bin/ffmpeg")
RECONNECT = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"

YDL_BASE = {
    "quiet": True,
    "no_warnings": True,
    "ignoreerrors": True,
    "format": "bestaudio/best",
}

# Only these sites are fetched, so a link can't make the bot request arbitrary addresses
ALLOWED_HOSTS = ("youtube.com", "youtu.be", "soundcloud.com")

# name -> (ffmpeg audio filter, playback speed)
FILTERS = {
    "off": (None, 1.0),
    "bassboost": ("bass=g=10", 1.0),
    "nightcore": ("asetrate=48000*1.2,aresample=48000", 1.2),
    "slowed": ("asetrate=48000*0.85,aresample=48000", 0.85),
    "8d": ("apulsator=hz=0.09", 1.0),
}

MAX_QUEUE = 500
MAX_PLAYLIST = 100
IDLE_TIMEOUT = 300  # seconds of nothing to play before leaving
ALONE_TIMEOUT = 120  # seconds with no listeners before leaving

COLORS = {"success": 0x2d8a4e, "error": 0xe74c3c, "info": 0x3498db}
NOISE = {"official", "music", "video", "lyrics", "audio", "hd", "4k"}


class MusicError(commands.CommandError):
    pass


@dataclass
class Track:
    title: str
    url: str  # page address; the audio stream is looked up right before playing
    duration: Optional[int]
    requester_id: int
    requester: str


def fmt_time(seconds: Optional[float]) -> str:
    if seconds is None:
        return "Live"
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def parse_time(text: str) -> int:
    """Accepts 90, 1:30 or 1:02:03."""
    parts = text.strip().split(":")
    if len(parts) > 3 or not all(p.isdecimal() for p in parts):
        raise MusicError("Use a time like `90`, `1:30` or `1:02:03`.")
    total = 0
    for part in parts:
        total = total * 60 + int(part)
    return total


def clean_title(title: str) -> str:
    return discord.utils.escape_markdown(title)[:90]


# ========== LOOKUPS ==========
def extract(query: str, **options) -> Optional[dict]:
    """Blocking yt-dlp call. Always run it in a thread."""
    opts = {**YDL_BASE, **options}
    if os.path.exists(COOKIES_PATH) and "soundcloud" not in query and not query.startswith("scsearch"):
        opts["cookiefile"] = COOKIES_PATH
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(query, download=False)


def link_host(text: str) -> Optional[str]:
    if not re.match(r"^https?://", text, re.IGNORECASE):
        return None
    return (urlparse(text).hostname or "").lower()


def allowed(host: str) -> bool:
    return any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS)


def relevance(title: str, query: str) -> float:
    title, query = title.lower(), query.lower()
    wanted = [w for w in re.findall(r"\w+", query) if w not in NOISE] or query.split()
    found = sum(w in title for w in wanted) / max(len(wanted), 1)
    score = found * 0.7 + difflib.SequenceMatcher(None, query, title).ratio() * 0.3
    # Don't hand someone a remix or cover they didn't ask for
    for variant in ("remix", "cover", "karaoke", "nightcore", "slowed", "sped up", "live"):
        if variant in title and variant not in query:
            score -= 0.15
    return score


def to_track(entry: dict, member: discord.abc.User) -> Optional[Track]:
    url = entry.get("webpage_url") or entry.get("url")
    if not url and entry.get("id"):
        url = f"https://www.youtube.com/watch?v={entry['id']}"
    if not url:
        return None
    duration = entry.get("duration")
    return Track(entry.get("title") or "Unknown", url, int(duration) if duration else None,
                 member.id, member.display_name)


async def search(query: str, member, source: str = "ytsearch", count: int = 5) -> List[Track]:
    info = await asyncio.to_thread(extract, f"{source}{count}:{query}", extract_flat="in_playlist")
    tracks = [to_track(e, member) for e in (info or {}).get("entries") or [] if e]
    return [t for t in tracks if t]


async def find_tracks(query: str, member) -> List[Track]:
    """A link gives that song (or a whole playlist); words give the best search match."""
    query = query.strip().strip("<>")
    host = link_host(query)
    if host is None:
        results = await search(query, member) or await search(query, member, "scsearch")
        return [max(results, key=lambda t: relevance(t.title, query))] if results else []
    if not allowed(host):
        raise MusicError("Only YouTube and SoundCloud links work. For other sites, type the song name.")

    # A video link that happens to carry a playlist plays just that video
    single = "v" in parse_qs(urlparse(query).query) or host == "youtu.be"
    info = await asyncio.to_thread(extract, query, extract_flat="in_playlist",
                                   noplaylist=single, playlistend=MAX_PLAYLIST)
    if not info:
        return []
    if info.get("entries") is not None:
        tracks = [to_track(e, member) for e in info["entries"] if e]
        return [t for t in tracks if t][:MAX_PLAYLIST]
    info.setdefault("webpage_url", query)
    track = to_track(info, member)
    return [track] if track else []


def pick_stream(info: dict) -> Optional[str]:
    if info.get("url"):
        return info["url"]
    for f in info.get("requested_formats") or info.get("formats") or []:
        if f.get("acodec") != "none" and f.get("url"):
            return f["url"]
    return None


class Source(discord.PCMVolumeTransformer):
    """Volume control, plus a count of how much audio has actually been played."""

    def __init__(self, original, volume: float, start: float, speed: float):
        super().__init__(original, volume)
        self.position = float(start)
        self._step = 0.02 * speed

    def read(self) -> bytes:
        data = super().read()
        if data:
            self.position += self._step
        return data


# ========== PLAYER ==========
class Player:
    """One per server. A single task plays the queue, so two songs can never start at once."""

    def __init__(self, cog: "Music", guild: discord.Guild, channel, volume: int, stay: bool):
        self.cog, self.guild, self.channel = cog, guild, channel
        self.queue: deque = deque()
        self.history: deque = deque(maxlen=20)
        self.current: Optional[Track] = None
        self.volume = volume / 100
        self.stay = stay
        self.loop_mode = "off"  # off / track / queue
        self.filter = "off"
        self.start_at = 0
        self.action = None  # why the current song is ending: skip / restart / drop
        self.message = None
        self.announced = None
        self.wake = asyncio.Event()
        self.done = asyncio.Event()
        self.task = asyncio.create_task(self.run())

    @property
    def voice(self) -> Optional[discord.VoiceClient]:
        return self.guild.voice_client

    @property
    def position(self) -> float:
        source = self.voice.source if self.voice else None
        return source.position if isinstance(source, Source) else 0.0

    def add(self, tracks: List[Track], front: bool = False) -> int:
        room = max(MAX_QUEUE - len(self.queue), 0)
        tracks = tracks[:room]
        if front:
            self.queue.extendleft(reversed(tracks))
        else:
            self.queue.extend(tracks)
        self.wake.set()
        return len(tracks)

    def interrupt(self, action: str, start_at: int = 0):
        """End the current song for a reason."""
        self.action, self.start_at = action, start_at
        if self.voice and (self.voice.is_playing() or self.voice.is_paused()):
            self.voice.stop()

    def finish(self):
        action, self.action = self.action, None
        if action == "restart" or (action is None and self.loop_mode == "track"):
            return
        if action != "drop" and self.current:
            self.history.append(self.current)
            if self.loop_mode == "queue":
                self.queue.append(self.current)
        self.current = None

    async def say(self, **kwargs):
        try:
            return await self.channel.send(**kwargs)
        except discord.HTTPException:
            return None

    async def announce(self):
        embed = discord.Embed(title="▶️ Now Playing", color=COLORS["success"],
                              description=f"**{clean_title(self.current.title)}** [{fmt_time(self.current.duration)}]")
        embed.set_footer(text=f"Requested by {self.current.requester}")
        if self.message:
            try:
                await self.message.delete()
            except discord.HTTPException:
                pass
        self.message = await self.say(embed=embed, view=MusicControls(self.cog, self))

    async def run(self):
        try:
            while True:
                if self.current is None:
                    if not self.queue:
                        self.wake.clear()
                        try:
                            await asyncio.wait_for(self.wake.wait(), None if self.stay else IDLE_TIMEOUT)
                        except asyncio.TimeoutError:
                            if not self.stay:
                                break
                        continue
                    self.current = self.queue.popleft()
                    self.start_at, self.action = 0, None

                if not self.voice or not self.voice.is_connected():
                    await asyncio.sleep(5)  # give a voice reconnect a chance
                    if not self.voice or not self.voice.is_connected():
                        break

                await self.play_current()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[ MUSIC ] Player error in {self.guild.id}: {type(e).__name__}: {e}")
            await self.say(content="❌ The player stopped because of an error.")
        await self.destroy()

    async def play_current(self):
        track = self.current
        try:
            info = await asyncio.to_thread(extract, track.url, noplaylist=True)
            stream = pick_stream(info) if info else None
            if not stream:
                raise MusicError("no playable audio")

            if self.action:  # skipped or changed while we were looking it up
                return self.finish()

            audio_filter, speed = FILTERS[self.filter]
            start, self.start_at = self.start_at, 0
            before = RECONNECT
            agent = (info.get("http_headers") or {}).get("User-Agent")
            if agent:
                before += f" -user_agent {shlex.quote(agent)}"
            if start:
                before += f" -ss {int(start)}"
            options = "-vn" + (f" -af {shlex.quote(audio_filter)}" if audio_filter else "")

            source = Source(discord.FFmpegPCMAudio(stream, executable=FFMPEG, before_options=before,
                                                   options=options), self.volume, start, speed)
            loop = asyncio.get_running_loop()
            self.done.clear()

            def after(error):
                if error:
                    print(f"[ MUSIC ] Playback error: {error}")
                loop.call_soon_threadsafe(self.done.set)

            self.voice.play(source, after=after)
        except Exception as e:
            print(f"[ MUSIC ] Could not play {track.url}: {type(e).__name__}: {e}")
            await self.say(content=f"❌ Couldn't play **{clean_title(track.title)}**, skipping it.")
            self.current, self.action = None, None
            return

        if self.announced is not track:
            self.announced = track
            await self.announce()
        began = loop.time()
        await self.done.wait()

        # A stream that dies at once would otherwise repeat forever on loop
        if self.action is None and loop.time() - began < 2 and (track.duration or 99) > 5:
            await self.say(content=f"❌ **{clean_title(track.title)}** stopped right away, skipping it.")
            self.action = "drop"
        self.finish()

    async def destroy(self):
        if self.cog.players.get(self.guild.id) is not self:
            return
        del self.cog.players[self.guild.id]
        self.queue.clear()
        if self.task is not asyncio.current_task():
            self.task.cancel()
        if self.message:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass
        if self.voice:
            await self.voice.disconnect(force=True)


# ========== BUTTONS AND MENUS ==========
class MusicControls(discord.ui.View):
    def __init__(self, cog: "Music", player: Player):
        super().__init__(timeout=None)
        self.cog, self.player = cog, player

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if self.cog.players.get(interaction.guild_id) is not self.player:
            problem = "That player has ended."
        else:
            problem = await self.cog.control_problem(interaction.user, self.player)
        if problem:
            await interaction.response.send_message(f"❌ {problem}", ephemeral=True)
            return False
        return True

    async def tell(self, interaction, text: str):
        await interaction.response.send_message(text, ephemeral=True, delete_after=4)

    @discord.ui.button(label="⏯️")
    async def toggle_btn(self, interaction, button):
        voice = self.player.voice
        if voice and voice.is_paused():
            voice.resume()
            return await self.tell(interaction, "▶️ Resumed")
        if voice and voice.is_playing():
            voice.pause()
            return await self.tell(interaction, "⏸️ Paused")
        await self.tell(interaction, "Nothing playing")

    @discord.ui.button(label="⏮️")
    async def back_btn(self, interaction, button):
        await self.tell(interaction, "⏮️ Going back" if self.cog.go_back(self.player) else "Nothing before this")

    @discord.ui.button(label="⏭️")
    async def skip_btn(self, interaction, button):
        self.player.interrupt("skip")
        await self.tell(interaction, "⏭️ Skipped")

    @discord.ui.button(label="🔁")
    async def loop_btn(self, interaction, button):
        order = ("off", "track", "queue")
        self.player.loop_mode = order[(order.index(self.player.loop_mode) + 1) % 3]
        await self.tell(interaction, f"🔁 Loop: {self.player.loop_mode}")

    @discord.ui.button(label="⏹️", style=discord.ButtonStyle.danger)
    async def stop_btn(self, interaction, button):
        await self.tell(interaction, "⏹️ Stopped")
        await self.player.destroy()


class SearchMenu(discord.ui.View):
    def __init__(self, author_id: int, tracks: List[Track]):
        super().__init__(timeout=30)
        self.author_id, self.tracks, self.choice = author_id, tracks, None
        self.pick.options = [
            discord.SelectOption(label=t.title[:90], description=fmt_time(t.duration), value=str(i))
            for i, t in enumerate(tracks)]

    async def interaction_check(self, interaction) -> bool:
        if interaction.user.id == self.author_id:
            return True
        await interaction.response.send_message("❌ Run your own search.", ephemeral=True)
        return False

    @discord.ui.select(placeholder="Pick a song")
    async def pick(self, interaction, select):
        self.choice = self.tracks[int(select.values[0])]
        await interaction.response.defer()
        self.stop()


# ========== COMMANDS ==========
class Music(commands.Cog):
    """Play music from YouTube and SoundCloud."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.players: Dict[int, Player] = {}
        self._alone: Dict[int, asyncio.Task] = {}
        print(f"[ MUSIC ] yt-dlp {yt_dlp.version.__version__} | ffmpeg {FFMPEG}")

    async def cog_unload(self):
        for task in self._alone.values():
            task.cancel()
        for player in list(self.players.values()):
            await player.destroy()

    async def cog_check(self, ctx) -> bool:
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        return True

    async def cog_command_error(self, ctx, error):
        error = getattr(error, "original", error)
        if isinstance(error, MusicError):
            await ctx.send(f"❌ {error}", ephemeral=True)
            ctx.error_handled = True  # tells cogs/errors.py we already replied

    # ---------- settings ----------
    async def setting(self, guild_id: int, name: str) -> Optional[str]:
        row = await Database().fetchone(
            "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = ?", (guild_id, f"music_{name}"))
        return row["value"] if row else None

    async def save_setting(self, guild_id: int, name: str, value):
        await Database().execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?)",
            (guild_id, f"music_{name}", str(value)))

    # ---------- rules ----------
    async def control_problem(self, member: discord.Member, player: Player) -> Optional[str]:
        """Why this person may not control playback, or None if they may."""
        voice = player.voice
        if not voice or not member.voice or member.voice.channel != voice.channel:
            return "Join my voice channel first."
        dj = int(await self.setting(member.guild.id, "dj") or 0)
        if not dj or not member.guild.get_role(dj):
            return None
        if member.guild_permissions.manage_guild or member.get_role(dj):
            return None
        if player.current and player.current.requester_id == member.id:
            return None
        if sum(not m.bot for m in voice.channel.members) <= 1:
            return None
        return "You need the DJ role for that."

    async def controlled(self, ctx) -> Player:
        player = self.players.get(ctx.guild.id)
        if not player:
            raise MusicError("Nothing is playing.")
        problem = await self.control_problem(ctx.author, player)
        if problem:
            raise MusicError(problem)
        return player

    async def playing(self, ctx) -> Player:
        player = await self.controlled(ctx)
        if not player.current:
            raise MusicError("Nothing is playing.")
        return player

    async def connect(self, ctx) -> Player:
        if not ctx.author.voice or not ctx.author.voice.channel:
            raise MusicError("Join a voice channel first.")
        channel = ctx.author.voice.channel
        voice = ctx.guild.voice_client
        player = self.players.get(ctx.guild.id)
        if voice and voice.channel != channel:
            if player or any(not m.bot for m in voice.channel.members):
                raise MusicError("I'm busy in another voice channel.")
            await voice.move_to(channel)
        if not voice:
            perms = channel.permissions_for(ctx.guild.me)
            if not perms.connect or not perms.speak:
                raise MusicError("I need permission to connect and speak in that channel.")
            try:
                await channel.connect(self_deaf=True)
            except (discord.ClientException, asyncio.TimeoutError) as e:
                raise MusicError(f"I couldn't join the channel ({type(e).__name__}).")
        player = self.players.get(ctx.guild.id)  # someone else may have made it meanwhile
        if not player:
            volume = int(await self.setting(ctx.guild.id, "volume") or 50)
            stay = await self.setting(ctx.guild.id, "247") == "1"
            player = self.players.get(ctx.guild.id)
            if not player:
                player = self.players[ctx.guild.id] = Player(self, ctx.guild, ctx.channel, volume, stay)
        player.channel = ctx.channel
        return player

    async def enqueue(self, ctx, tracks: List[Track], front: bool = False) -> str:
        player = await self.connect(ctx)
        idle = player.current is None and not player.queue
        added = player.add(tracks, front)
        if not added:
            raise MusicError(f"The queue is full ({MAX_QUEUE} songs).")
        if len(tracks) > 1:
            return f"📋 Added **{added}** songs to the queue."
        title = f"**{clean_title(tracks[0].title)}** [{fmt_time(tracks[0].duration)}]"
        if idle:
            return f"🎵 Starting {title}"
        return f"📋 Added {title} at position {1 if front else len(player.queue)}"

    async def request(self, ctx, query: str, front: bool = False):
        if not ctx.author.voice:
            raise MusicError("Join a voice channel first.")
        if front and ctx.guild.id in self.players:
            await self.controlled(ctx)  # jumping the queue is a control action
        await ctx.defer()
        async with ctx.typing():
            tracks = await find_tracks(query, ctx.author)
        if not tracks:
            raise MusicError("I couldn't find that. Try a different name or a YouTube link.")
        await ctx.send(await self.enqueue(ctx, tracks, front))

    def go_back(self, player: Player) -> bool:
        if not player.history:
            return False
        previous = player.history.pop()
        if player.current:
            player.queue.appendleft(player.current)
            player.queue.appendleft(previous)
            player.interrupt("drop")
        else:
            player.add([previous], front=True)
        return True

    # ---------- playing ----------
    @commands.hybrid_command(name="play", aliases=["p"])
    async def play(self, ctx, *, query: str = None):
        """Play a song, link or playlist"""
        if not query:
            p = ctx.clean_prefix
            embed = discord.Embed(title="🎵 Music", color=COLORS["info"], description="\n".join(
                f"`{p}{usage}` {text}" for usage, text in (
                    ("play <name or link>", "play a song or playlist"), ("search <name>", "choose from results"),
                    ("playnext <name>", "put a song at the front"), ("pause / resume / skip", ""),
                    ("previous / replay", ""), ("seek 1:30 / forward 10 / rewind 10", ""),
                    ("queue / np", "see what's on"), ("loop off|track|queue", ""),
                    ("skipto 4 / move 5 1 / remove 2", ""), ("shuffle / clr", ""),
                    ("volume 0-100", ""), ("filter bassboost|nightcore|slowed|8d|off", ""),
                    ("join / leave", ""), ("dj @role / 247", "server settings"))))
            return await ctx.send(embed=embed)
        await self.request(ctx, query)

    @commands.hybrid_command(name="playyt", aliases=["pyt"])
    async def play_youtube(self, ctx, *, query: str):
        """Play from YouTube"""
        await self.request(ctx, query)

    @commands.hybrid_command(name="playsc", aliases=["psc"])
    async def play_soundcloud(self, ctx, *, query: str):
        """Play from SoundCloud (name or link)"""
        if link_host(query):
            return await self.request(ctx, query)
        if not ctx.author.voice:
            raise MusicError("Join a voice channel first.")
        await ctx.defer()
        results = await search(query, ctx.author, "scsearch")
        if not results:
            raise MusicError("Nothing found on SoundCloud.")
        await ctx.send(await self.enqueue(ctx, [max(results, key=lambda t: relevance(t.title, query))]))

    @commands.command(name="playnext", aliases=["pn"])
    async def play_next_cmd(self, ctx, *, query: str):
        """Put a song at the front of the queue"""
        await self.request(ctx, query, front=True)

    @commands.command(name="search")
    async def search_cmd(self, ctx, *, query: str):
        """Search and choose from 5 results"""
        if not ctx.author.voice:
            raise MusicError("Join a voice channel first.")
        async with ctx.typing():
            results = await search(query, ctx.author)
        if not results:
            raise MusicError("Nothing found.")
        menu = SearchMenu(ctx.author.id, results)
        message = await ctx.send("🔍 Pick a song:", view=menu)
        await menu.wait()
        text = await self.enqueue(ctx, [menu.choice]) if menu.choice else "Search closed."
        await message.edit(content=text, view=None)

    @commands.command(name="join")
    async def join(self, ctx):
        """Join your voice channel"""
        await self.connect(ctx)
        await ctx.send(f"👋 Joined {ctx.author.voice.channel.mention}")

    @commands.command(name="leave", aliases=["dc"])
    async def leave(self, ctx):
        """Stop and leave the voice channel"""
        await self.stop(ctx)

    @commands.hybrid_command(name="stop")
    async def stop(self, ctx):
        """Stop the music and leave"""
        if ctx.guild.id in self.players:
            await (await self.controlled(ctx)).destroy()
        elif ctx.voice_client:
            if not ctx.author.voice or ctx.author.voice.channel != ctx.voice_client.channel:
                raise MusicError("Join my voice channel first.")
            await ctx.voice_client.disconnect(force=True)
        else:
            raise MusicError("I'm not in a voice channel.")
        await ctx.send("⏹️ Stopped and left")

    # ---------- controls ----------
    @commands.hybrid_command(name="pause")
    async def pause(self, ctx):
        """Pause the music"""
        player = await self.playing(ctx)
        if not player.voice.is_playing():
            raise MusicError("Already paused.")
        player.voice.pause()
        await ctx.send("⏸️ Paused")

    @commands.hybrid_command(name="resume")
    async def resume(self, ctx):
        """Resume the music"""
        player = await self.playing(ctx)
        if not player.voice.is_paused():
            raise MusicError("Not paused.")
        player.voice.resume()
        await ctx.send("▶️ Resumed")

    @commands.hybrid_command(name="skip")
    async def skip(self, ctx):
        """Skip this song"""
        (await self.playing(ctx)).interrupt("skip")
        await ctx.send("⏭️ Skipped")

    @commands.command(name="skipto")
    async def skip_to(self, ctx, position: int):
        """Jump to a song in the queue"""
        player = await self.playing(ctx)
        if not 1 <= position <= len(player.queue):
            raise MusicError(f"The queue has {len(player.queue)} songs.")
        for _ in range(position - 1):
            skipped = player.queue.popleft()
            if player.loop_mode == "queue":
                player.queue.append(skipped)
        player.interrupt("skip")
        await ctx.send(f"⏭️ Skipped to song {position}")

    @commands.command(name="previous", aliases=["prev"])
    async def previous(self, ctx):
        """Play the song before this one"""
        player = await self.controlled(ctx)
        if not self.go_back(player):
            raise MusicError("Nothing before this.")
        await ctx.send("⏮️ Going back")

    async def jump(self, ctx, player: Player, seconds: float):
        duration = player.current.duration
        if duration is None:
            raise MusicError("You can't seek in a live stream.")
        seconds = max(0, min(int(seconds), duration - 1))
        player.interrupt("restart", seconds)
        await ctx.send(f"⏩ Now at {fmt_time(seconds)}")

    @commands.command(name="seek")
    async def seek(self, ctx, time: str):
        """Jump to a time, like 1:30"""
        await self.jump(ctx, await self.playing(ctx), parse_time(time))

    @commands.command(name="forward", aliases=["ff"])
    async def forward(self, ctx, seconds: int = 10):
        """Skip ahead some seconds"""
        player = await self.playing(ctx)
        await self.jump(ctx, player, player.position + seconds)

    @commands.command(name="rewind", aliases=["rw"])
    async def rewind(self, ctx, seconds: int = 10):
        """Go back some seconds"""
        player = await self.playing(ctx)
        await self.jump(ctx, player, player.position - seconds)

    @commands.command(name="replay")
    async def replay(self, ctx):
        """Start this song again"""
        (await self.playing(ctx)).interrupt("restart")
        await ctx.send("🔂 Starting again")

    @commands.command(name="filter", aliases=["fx"])
    async def audio_filter(self, ctx, name: str = None):
        """Sound effects: bassboost, nightcore, slowed, 8d, off"""
        name = (name or "").lower()
        if name not in FILTERS:
            raise MusicError(f"Choose one of: {', '.join(FILTERS)}")
        player = await self.controlled(ctx)
        position = player.position
        player.filter = name
        if player.current and player.voice.source:
            player.interrupt("restart", int(position) if player.current.duration else 0)
        await ctx.send(f"🎛️ Filter: {name}")

    @commands.hybrid_command(name="loop")
    async def loop(self, ctx, mode: str = None):
        """Loop off, track or queue"""
        player = await self.controlled(ctx)
        mode = (mode or ("off" if player.loop_mode != "off" else "track")).lower()
        if mode not in ("off", "track", "queue"):
            raise MusicError("Choose off, track or queue.")
        player.loop_mode = mode
        await ctx.send(f"🔁 Loop: {mode}")

    @commands.hybrid_command(name="volume", aliases=["vol"])
    async def volume(self, ctx, level: int = None):
        """Show or set the volume (0-100)"""
        player = self.players.get(ctx.guild.id)
        if level is None:
            current = player.volume * 100 if player else int(await self.setting(ctx.guild.id, "volume") or 50)
            return await ctx.send(f"🔊 Volume: {round(current)}%")
        if not 0 <= level <= 100:
            raise MusicError("Volume must be 0 to 100.")
        player = await self.controlled(ctx)
        player.volume = level / 100
        if player.voice.source:
            player.voice.source.volume = player.volume
        await self.save_setting(ctx.guild.id, "volume", level)
        await ctx.send(f"🔊 Volume set to {level}%")

    # ---------- queue ----------
    @commands.hybrid_command(name="queue", aliases=["q"])
    async def queue(self, ctx, page: int = 1):
        """Show the queue"""
        player = self.players.get(ctx.guild.id)
        if not player or not (player.current or player.queue):
            raise MusicError("The queue is empty.")
        pages = max(1, (len(player.queue) + 9) // 10)
        page = max(1, min(page, pages))
        start = (page - 1) * 10
        lines = [f"`{i}.` {clean_title(t.title)} [{fmt_time(t.duration)}] - {t.requester}"
                 for i, t in enumerate(list(player.queue)[start:start + 10], start + 1)]
        embed = discord.Embed(title=f"📋 Queue | {len(player.queue)} waiting", color=COLORS["info"],
                              description="\n".join(lines) or "Nothing waiting.")
        if player.current:
            embed.add_field(name="▶️ Playing", value=clean_title(player.current.title), inline=False)
        total = sum(t.duration or 0 for t in player.queue)
        embed.set_footer(text=f"Page {page}/{pages} · {fmt_time(total)} queued · loop {player.loop_mode}")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="np")
    async def now_playing(self, ctx):
        """Show the current song and progress"""
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            raise MusicError("Nothing is playing.")
        track, position = player.current, player.position
        if track.duration:
            filled = min(19, int(position / track.duration * 20))
            bar = "▬" * filled + "🔘" + "▬" * (19 - filled)
            progress = f"{bar}\n{fmt_time(position)} / {fmt_time(track.duration)}"
        else:
            progress = f"Live · {fmt_time(position)}"
        embed = discord.Embed(title="▶️ Now Playing", color=COLORS["success"],
                              description=f"**{clean_title(track.title)}**\n{progress}")
        embed.set_footer(text=f"Requested by {track.requester} · volume {round(player.volume * 100)}% "
                              f"· loop {player.loop_mode} · filter {player.filter}")
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="shuffle")
    async def shuffle(self, ctx):
        """Shuffle the queue"""
        player = await self.controlled(ctx)
        if len(player.queue) < 2:
            raise MusicError("Need at least 2 songs waiting.")
        random.shuffle(player.queue)
        await ctx.send("🔀 Queue shuffled")

    @commands.hybrid_command(name="clr")
    async def clear_queue(self, ctx):
        """Clear the queue"""
        player = await self.controlled(ctx)
        count = len(player.queue)
        player.queue.clear()
        await ctx.send(f"🗑️ Cleared {count} songs")

    @commands.hybrid_command(name="remove", aliases=["rm"])
    async def remove(self, ctx, position: int):
        """Remove a song from the queue"""
        player = await self.controlled(ctx)
        if not 1 <= position <= len(player.queue):
            raise MusicError(f"The queue has {len(player.queue)} songs.")
        track = player.queue[position - 1]
        del player.queue[position - 1]
        await ctx.send(f"🗑️ Removed **{clean_title(track.title)}**")

    @commands.command(name="move")
    async def move(self, ctx, start: int, end: int):
        """Move a song: move 5 1"""
        player = await self.controlled(ctx)
        size = len(player.queue)
        if not (1 <= start <= size and 1 <= end <= size):
            raise MusicError(f"The queue has {size} songs.")
        track = player.queue[start - 1]
        del player.queue[start - 1]
        player.queue.insert(end - 1, track)
        await ctx.send(f"↕️ Moved **{clean_title(track.title)}** to {end}")

    # ---------- server settings ----------
    @commands.command(name="dj")
    @commands.has_permissions(manage_guild=True)
    async def dj(self, ctx, *, role: discord.Role = None):
        """Limit music controls to a role (no role = everyone)"""
        await self.save_setting(ctx.guild.id, "dj", role.id if role else 0)
        await ctx.send(f"🎧 DJ role: {role.mention}" if role else "🎧 Everyone in the channel can control music.")

    @commands.command(name="247", aliases=["stay"])
    @commands.has_permissions(manage_guild=True)
    async def stay_connected(self, ctx):
        """Toggle staying in voice when idle"""
        stay = await self.setting(ctx.guild.id, "247") != "1"
        await self.save_setting(ctx.guild.id, "247", int(stay))
        player = self.players.get(ctx.guild.id)
        if player:
            player.stay = stay
            player.wake.set()
        await ctx.send(f"🕒 Stay in voice: {'ON' if stay else 'OFF'}")

    # ---------- leaving ----------
    async def leave_if_alone(self, guild: discord.Guild):
        await asyncio.sleep(ALONE_TIMEOUT)
        player = self.players.get(guild.id)
        if player and not player.stay and player.voice and not any(not m.bot for m in player.voice.channel.members):
            await player.say(content="👋 Everyone left, so I did too.")
            await player.destroy()

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        guild = member.guild
        player = self.players.get(guild.id)
        if not player:
            return
        if member.id == self.bot.user.id and after.channel is None:
            await asyncio.sleep(5)  # could be a brief reconnect
            if self.players.get(guild.id) is player and not guild.me.voice:
                await player.destroy()
            return
        if not player.voice:
            return
        task = self._alone.pop(guild.id, None)
        if task:
            task.cancel()
        if not any(not m.bot for m in player.voice.channel.members):
            self._alone[guild.id] = asyncio.create_task(self.leave_if_alone(guild))


async def setup(bot: commands.Bot):
    await bot.add_cog(Music(bot))
    print("✅ Music cog loaded")
