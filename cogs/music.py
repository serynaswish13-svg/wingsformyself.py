import discord
from discord.ext import commands
from discord.ui import View, Button
from systems.database import Database
from config import Colors
from datetime import datetime, timedelta
import asyncio
import random
import re
import yt_dlp as youtube_dl
import os
import aiohttp
import tempfile
import subprocess

# ========== FFMPEG AUTO-DETECTION ==========
def find_ffmpeg():
    """Find FFmpeg binary in common locations"""
    # Check common paths
    possible_paths = [
        "ffmpeg",  # System PATH
        "/usr/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ffmpeg-*-amd64-static", "ffmpeg"),
    ]
    
    # Look for extracted FFmpeg folder in project root
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for item in os.listdir(base_dir):
        if item.startswith("ffmpeg-") and item.endswith("-amd64-static"):
            ffmpeg_path = os.path.join(base_dir, item, "ffmpeg")
            if os.path.exists(ffmpeg_path):
                return ffmpeg_path
            ffprobe_path = os.path.join(base_dir, item, "ffprobe")
    
    # Try which command
    try:
        result = subprocess.run(['which', 'ffmpeg'], capture_output=True, text=True)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except:
        pass
    
    return "ffmpeg"  # Fallback

FFMPEG_PATH = find_ffmpeg()
print(f"🎵 Using FFmpeg: {FFMPEG_PATH}")

# FFmpeg options for music playback
FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
    'options': '-vn',
    'executable': FFMPEG_PATH
}

# YouTube DL options with format selection
YDL_OPTIONS = {
    'format': 'bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'extract_flat': False,
    'default_search': 'ytsearch',
    'source_address': '0.0.0.0',
    'ignoreerrors': True,
    'no_check_certificate': True
}

# Supported URL patterns
URL_PATTERNS = {
    'youtube': r'(https?://)?(www\.)?(youtube\.com|youtu\.be)/',
    'soundcloud': r'(https?://)?(www\.)?soundcloud\.com/',
    'spotify': r'(https?://)?(www\.)?open\.spotify\.com/',
    'audiomack': r'(https?://)?(www\.)?audiomack\.com/',
    'bandcamp': r'(https?://)?(www\.)?bandcamp\.com/',
    'twitch': r'(https?://)?(www\.)?twitch\.tv/',
    'vimeo': r'(https?://)?(www\.)?vimeo\.com/',
    'facebook': r'(https?://)?(www\.)?facebook\.com/',
    'mixcloud': r'(https?://)?(www\.)?mixcloud\.com/',
    'tiktok': r'(https?://)?(www\.)?tiktok\.com/'
}


def is_url(text):
    """Check if text is a URL"""
    url_pattern = re.compile(
        r'^https?://'
        r'(?:(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,6}\.?|'
        r'localhost|'
        r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})'
        r'(?::\d+)?'
        r'(?:/?|[/?]\S+)$', re.IGNORECASE)
    return re.match(url_pattern, text) is not None


def get_platform_name(url):
    """Detect platform from URL"""
    for platform, pattern in URL_PATTERNS.items():
        if re.search(pattern, url, re.IGNORECASE):
            return platform
    return "unknown"


class MusicControls(View):
    def __init__(self, ctx, bot, player):
        super().__init__(timeout=300)
        self.ctx = ctx
        self.bot = bot
        self.player = player

    @discord.ui.button(label="⏸️", style=discord.ButtonStyle.secondary)
    async def pause_btn(self, interaction, button):
        if not self.ctx.author.voice or self.ctx.author.voice.channel != self.player.voice_client.channel:
            return await interaction.response.send_message("Not in voice channel.", ephemeral=True)
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.pause()
            await interaction.response.send_message("⏸️ Paused.", ephemeral=True)
        else:
            await interaction.response.send_message("Nothing playing.", ephemeral=True)

    @discord.ui.button(label="▶️", style=discord.ButtonStyle.success)
    async def resume_btn(self, interaction, button):
        if not self.ctx.author.voice or self.ctx.author.voice.channel != self.player.voice_client.channel:
            return await interaction.response.send_message("Not in voice channel.", ephemeral=True)
        if self.player.voice_client and self.player.voice_client.is_paused():
            self.player.voice_client.resume()
            await interaction.response.send_message("▶️ Resumed.", ephemeral=True)
        else:
            await interaction.response.send_message("Not paused.", ephemeral=True)

    @discord.ui.button(label="⏹️", style=discord.ButtonStyle.danger)
    async def stop_btn(self, interaction, button):
        if not self.ctx.author.voice or self.ctx.author.voice.channel != self.player.voice_client.channel:
            return await interaction.response.send_message("Not in voice channel.", ephemeral=True)
        if self.player.voice_client:
            self.player.queue.clear()
            await self.player.voice_client.disconnect()
            self.player.is_playing = False
            await interaction.response.send_message("⏹️ Stopped and left voice.", ephemeral=True)

    @discord.ui.button(label="⏭️", style=discord.ButtonStyle.secondary)
    async def skip_btn(self, interaction, button):
        if not self.ctx.author.voice or self.ctx.author.voice.channel != self.player.voice_client.channel:
            return await interaction.response.send_message("Not in voice channel.", ephemeral=True)
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.stop()
            await interaction.response.send_message("⏭️ Skipped.", ephemeral=True)

    @discord.ui.button(label="📋 Queue", style=discord.ButtonStyle.secondary)
    async def queue_btn(self, interaction, button):
        if not self.player.queue:
            return await interaction.response.send_message("Queue is empty.", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Queue", color=0x2d8a4e)
        queue_list = []
        for i, (title, url, requester, platform) in enumerate(self.player.queue[:10], 1):
            platform_icon = {"youtube": "📺", "soundcloud": "🎵", "spotify": "🟢", "audiomack": "🎧", "file": "📁"}.get(platform, "🎶")
            queue_list.append(f"{i}. {platform_icon} {title[:50]} - {requester}")
        embed.description = "```\n" + "\n".join(queue_list) + "\n```"
        if len(self.player.queue) > 10:
            embed.set_footer(text=f"+ {len(self.player.queue) - 10} more")
        await interaction.response.send_message(embed=embed, ephemeral=True)


class MusicPlayer:
    def __init__(self, ctx, voice_client):
        self.ctx = ctx
        self.voice_client = voice_client
        self.queue = []
        self.current = None
        self.is_playing = False
        self.loop = False

    async def play_next(self):
        if self.loop and self.current:
            title, url, requester, platform = self.current
            await self.play_song(url, title, platform)
            return
        
        if self.queue:
            title, url, requester, platform = self.queue.pop(0)
            self.current = (title, url, requester, platform)
            self.is_playing = True
            await self.play_song(url, title, platform)
        else:
            self.current = None
            self.is_playing = False
            await asyncio.sleep(60)
            if not self.queue and self.voice_client and not self.voice_client.is_playing():
                await self.voice_client.disconnect()

    async def play_song(self, url, title, platform):
        def after_playing(error):
            if error:
                print(f"Error playing: {error}")
            self.is_playing = False
            asyncio.run_coroutine_threadsafe(self.play_next(), self.ctx.bot.loop)

        try:
            source = await discord.FFmpegOpusAudio.from_probe(url, **FFMPEG_OPTIONS)
            self.voice_client.play(source, after=after_playing)
            
            platform_icon = {"youtube": "📺", "soundcloud": "🎵", "spotify": "🟢", "audiomack": "🎧", "file": "📁"}.get(platform, "🎶")
            
            embed = discord.Embed(
                title="🍃 Now Playing",
                description=f"{platform_icon} **{title}**",
                color=0x2d8a4e
            )
            embed.set_footer(text=f"Requested by {self.current[2]}")
            await self.ctx.send(embed=embed)
            
        except Exception as e:
            await self.ctx.send(f"```\nError: {e}\n```")
            await self.play_next()


class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players = {}
        
    def get_player(self, ctx):
        if ctx.guild.id not in self.players:
            self.players[ctx.guild.id] = None
        return self.players[ctx.guild.id]

    async def extract_audio_url(self, query):
        """Extract audio URL from various sources or search query"""
        with youtube_dl.YoutubeDL(YDL_OPTIONS) as ydl:
            try:
                info = ydl.extract_info(query, download=False)
                if 'entries' in info:
                    info = info['entries'][0]
                
                title = info.get('title', 'Unknown')
                url = info.get('url', info.get('webpage_url', query))
                platform = get_platform_name(url)
                
                return title, url, platform
            except Exception as e:
                print(f"Extract error: {e}")
                return None, None, None

    async def handle_attachment(self, attachment):
        """Download attachment and convert to audio stream"""
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix='.mp4') as temp_file:
                temp_path = temp_file.name
            
            async with aiohttp.ClientSession() as session:
                async with session.get(attachment.url) as resp:
                    with open(temp_path, 'wb') as f:
                        while True:
                            chunk = await resp.content.read(8192)
                            if not chunk:
                                break
                            f.write(chunk)
            
            with youtube_dl.YoutubeDL(YDL_OPTIONS) as ydl:
                info = ydl.extract_info(temp_path, download=False)
                title = info.get('title', attachment.filename)
                url = info.get('url', temp_path)
            
            return title, url, "file"
            
        except Exception as e:
            print(f"Attachment error: {e}")
            return None, None, None
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.unlink(temp_path)
                except:
                    pass

    # ========== MUSIC PLAYBACK COMMANDS ==========
    
    @commands.hybrid_command(name="play", aliases=["p"])
    async def play(self, ctx, *, query: str = None):
        """Play a song - supports links, search, or attached video files"""
        
        # Check for attachment
        if ctx.message.attachments:
            attachment = ctx.message.attachments[0]
            if attachment.content_type and attachment.content_type.startswith('video/'):
                await ctx.defer()
                
                if not ctx.author.voice:
                    return await ctx.send("```\nJoin a voice channel first.\n```", ephemeral=True)
                
                voice_channel = ctx.author.voice.channel
                voice_client = ctx.voice_client
                
                if not voice_client:
                    voice_client = await voice_channel.connect()
                
                if ctx.author.voice.channel != voice_client.channel:
                    return await ctx.send("```\nNot in same voice channel.\n```", ephemeral=True)
                
                await ctx.send("🍃 Processing video...")
                
                title, url, platform = await self.handle_attachment(attachment)
                
                if not title:
                    return await ctx.send("```\nFailed to process video.\n```", ephemeral=True)
                
                player = self.players.get(ctx.guild.id)
                if not player:
                    player = MusicPlayer(ctx, voice_client)
                    self.players[ctx.guild.id] = player
                
                player.queue.append((title, url, ctx.author.display_name, platform))
                
                if not voice_client.is_playing() and not player.is_playing:
                    await player.play_next()
                    await ctx.send(f"🍃 Added: **{title}**")
                else:
                    await ctx.send(f"🍃 Added to queue: **{title}** (Position: {len(player.queue)})")
                return
        
        # Handle text query
        if not query:
            return await ctx.send("```\nUsage: ,,play song name or URL\n```", ephemeral=True)
        
        if not ctx.author.voice:
            return await ctx.send("```\nJoin a voice channel first.\n```", ephemeral=True)
        
        voice_channel = ctx.author.voice.channel
        voice_client = ctx.voice_client
        
        if not voice_client:
            voice_client = await voice_channel.connect()
        
        if ctx.author.voice.channel != voice_client.channel:
            return await ctx.send("```\nNot in same voice channel.\n```", ephemeral=True)
        
        await ctx.defer()
        
        title, url, platform = await self.extract_audio_url(query)
        
        if not title:
            return await ctx.send(f"```\nNo results for: {query}\n```", ephemeral=True)
        
        player = self.players.get(ctx.guild.id)
        if not player:
            player = MusicPlayer(ctx, voice_client)
            self.players[ctx.guild.id] = player
        
        player.queue.append((title, url, ctx.author.display_name, platform))
        
        if not voice_client.is_playing() and not player.is_playing:
            await player.play_next()
            platform_icon = {"youtube": "📺", "soundcloud": "🎵", "spotify": "🟢", "audiomack": "🎧"}.get(platform, "🎶")
            await ctx.send(f"{platform_icon} Playing: **{title}**")
        else:
            await ctx.send(f"🍃 Added to queue: **{title}** (Position: {len(player.queue)})")

    @commands.hybrid_command(name="pause")
    async def pause(self, ctx):
        """Pause current song"""
        if not ctx.voice_client:
            return await ctx.send("```\nBot not in voice channel.\n```", ephemeral=True)
        
        if ctx.voice_client.is_playing():
            ctx.voice_client.pause()
            await ctx.send("⏸️ Paused.")
        else:
            await ctx.send("```\nNothing playing.\n```", ephemeral=True)

    @commands.hybrid_command(name="resume")
    async def resume(self, ctx):
        """Resume paused song"""
        if not ctx.voice_client:
            return await ctx.send("```\nBot not in voice channel.\n```", ephemeral=True)
        
        if ctx.voice_client.is_paused():
            ctx.voice_client.resume()
            await ctx.send("▶️ Resumed.")
        else:
            await ctx.send("```\nNothing paused.\n```", ephemeral=True)

    @commands.hybrid_command(name="stop", aliases=["leave"])
    async def stop(self, ctx):
        """Stop music and leave voice channel"""
        if not ctx.voice_client:
            return await ctx.send("```\nBot not in voice channel.\n```", ephemeral=True)
        
        if ctx.guild.id in self.players:
            self.players[ctx.guild.id].queue.clear()
            self.players[ctx.guild.id].is_playing = False
            del self.players[ctx.guild.id]
        
        await ctx.voice_client.disconnect()
        await ctx.send("⏹️ Stopped and left.")

    @commands.hybrid_command(name="skip", aliases=["next"])
    async def skip(self, ctx):
        """Skip current song"""
        if not ctx.voice_client or not ctx.voice_client.is_playing():
            return await ctx.send("```\nNothing playing.\n```", ephemeral=True)
        
        ctx.voice_client.stop()
        await ctx.send("⏭️ Skipped.")

    @commands.hybrid_command(name="queue", aliases=["q"])
    async def queue(self, ctx):
        """Show music queue"""
        player = self.players.get(ctx.guild.id)
        if not player or not player.queue:
            return await ctx.send("```\nQueue empty.\n```", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Queue", color=0x2d8a4e)
        queue_list = []
        platform_icons = {"youtube": "📺", "soundcloud": "🎵", "spotify": "🟢", "audiomack": "🎧", "file": "📁"}
        
        for i, (title, url, requester, platform) in enumerate(player.queue[:10], 1):
            icon = platform_icons.get(platform, "🎶")
            queue_list.append(f"{i}. {icon} {title[:50]} - {requester}")
        
        if len(player.queue) > 10:
            queue_list.append(f"... and {len(player.queue) - 10} more")
        
        embed.description = "```\n" + "\n".join(queue_list) + "\n```"
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="nowplaying", aliases=["np"])
    async def nowplaying(self, ctx):
        """Show current playing song with controls"""
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            return await ctx.send("```\nNothing playing.\n```", ephemeral=True)
        
        title, url, requester, platform = player.current
        platform_icon = {"youtube": "📺", "soundcloud": "🎵", "spotify": "🟢", "audiomack": "🎧", "file": "📁"}.get(platform, "🎶")
        
        embed = discord.Embed(
            title="🍃 Now Playing",
            description=f"{platform_icon} **{title}**",
            color=0x2d8a4e
        )
        embed.set_footer(text=f"Requested by {requester}")
        
        view = MusicControls(ctx, self.bot, player)
        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(name="join")
    async def join(self, ctx):
        """Bot joins your voice channel"""
        if not ctx.author.voice:
            return await ctx.send("```\nJoin a voice channel first.\n```", ephemeral=True)
        
        if ctx.voice_client:
            await ctx.voice_client.move_to(ctx.author.voice.channel)
        else:
            await ctx.author.voice.channel.connect()
        
        await ctx.send(f"🍃 Joined {ctx.author.voice.channel.mention}")

    @commands.hybrid_command(name="volume", aliases=["vol"])
    async def volume(self, ctx, level: int = None):
        """Set volume (0-100)"""
        if not ctx.voice_client:
            return await ctx.send("```\nBot not in voice channel.\n```", ephemeral=True)
        
        if level is None:
            current_vol = ctx.voice_client.source.volume * 100 if ctx.voice_client.source else 50
            return await ctx.send(f"```\nCurrent volume: {current_vol}%\n```", ephemeral=True)
        
        if level < 0 or level > 100:
            return await ctx.send("```\nVolume must be 0-100.\n```", ephemeral=True)
        
        if ctx.voice_client.source:
            ctx.voice_client.source.volume = level / 100
            await ctx.send(f"🔊 Volume: {level}%")

    @commands.hybrid_command(name="clearqueue", aliases=["cq"])
    async def clearqueue(self, ctx):
        """Clear the music queue"""
        player = self.players.get(ctx.guild.id)
        if not player:
            return await ctx.send("```\nQueue already empty.\n```", ephemeral=True)
        
        player.queue.clear()
        await ctx.send("🍃 Queue cleared.")

    @commands.hybrid_command(name="loop", aliases=["repeat"])
    async def loop(self, ctx):
        """Toggle loop current song"""
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            return await ctx.send("```\nNothing playing.\n```", ephemeral=True)
        
        player.loop = not player.loop
        
        if player.loop:
            await ctx.send("🔁 Loop on - current song will repeat.")
        else:
            await ctx.send("🔁 Loop off.")

    # ========== SCROBBLE SYSTEM ==========
    
    @commands.hybrid_command(name="scrobble", aliases=["sc", "scr"])
    async def scrobble(self, ctx, platform: str = None, *, song: str = None):
        """Scrobble a song - ,,scrobble am Song by Artist"""
        
        # Check for attachment
        if ctx.message.attachments:
            attachment = ctx.message.attachments[0]
            if attachment.content_type and attachment.content_type.startswith('video/'):
                title = attachment.filename.rsplit('.', 1)[0]
                song_name = title
                artist = "Unknown"
                platform = "file"
            else:
                title = attachment.filename
                song_name = title
                artist = "Unknown"
                platform = "file"
        else:
            if not song and platform:
                song = platform
                platform = "am"

            if not song:
                return await ctx.send(
                    "```\nUsage: ,,scrobble am Song by Artist\nOr attach a video file to scrobble.\n```",
                    ephemeral=True
                )

            platform = platform.lower() if platform else "am"
            if platform not in ("am", "sc", "sp", "file"):
                platform = "am"

            artist = None
            song_name = song
            for sep in [" by ", " - ", " – "]:
                if sep in song:
                    parts = song.split(sep, 1)
                    song_name = parts[0].strip()
                    artist = parts[1].strip() if len(parts) > 1 else None
                    break

        platform_names = {"am": "Audiomack", "sc": "SoundCloud", "sp": "Spotify", "file": "Local File"}
        platform_colors = {"am": 0x19c463, "sc": 0xff5500, "sp": 0x1db954, "file": 0x2d8a4e}
        platform_links = {
            "am": f"https://audiomack.com/search?q={song_name.replace(' ', '+')}",
            "sc": f"https://soundcloud.com/search?q={song_name.replace(' ', '+')}",
            "sp": f"https://open.spotify.com/search/{song_name.replace(' ', '%20')}",
            "file": "#"
        }

        db = Database()
        await db.execute(
            "INSERT INTO scrobbles (user_id, guild_id, song_name, artist, platform, scrobbled_at) VALUES (?,?,?,?,?,?)",
            (ctx.author.id, ctx.guild.id, song_name, artist, platform, datetime.utcnow().isoformat())
        )
        await db.close()

        embed = discord.Embed(
            description=f"🍃 **{ctx.author.display_name}** scrobbled on {platform_names.get(platform, 'Unknown')}",
            color=platform_colors.get(platform, 0x2d8a4e)
        )
        embed.add_field(name="Song", value=f"[{song_name}]({platform_links.get(platform, '#')})", inline=True)
        if artist:
            embed.add_field(name="Artist", value=artist, inline=True)
        embed.set_footer(text=f"{platform_names.get(platform, 'Unknown')} • {datetime.utcnow().strftime('%H:%M')}")
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(Music(bot))