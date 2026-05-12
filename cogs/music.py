import discord
from discord.ext import commands
from discord.ui import View, Button
from systems.database import Database
from config import Colors
from datetime import datetime
import asyncio
import re
import yt_dlp as youtube_dl
import os
import subprocess
import sys

# ========== FFMPEG AUTO-DETECTION FOR RENDER ==========
def find_ffmpeg():
    """Find FFmpeg executable - works on Windows, Linux, and Render"""
    
    # Check common Linux paths (where Render installs FFmpeg)
    linux_paths = [
        '/usr/bin/ffmpeg',
        '/usr/local/bin/ffmpeg',
        '/bin/ffmpeg'
    ]
    
    for path in linux_paths:
        if os.path.exists(path):
            return path
    
    # Check if ffmpeg is in PATH (Linux/Mac)
    try:
        result = subprocess.run(['which', 'ffmpeg'], capture_output=True, text=True)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except:
        pass
    
    # Check Windows paths (for local development)
    try:
        result = subprocess.run(['where', 'ffmpeg'], capture_output=True, text=True, shell=True)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip().split('\n')[0]
    except:
        pass
    
    # Check common Windows locations
    windows_paths = [
        r'C:\ffmpeg\bin\ffmpeg.exe',
        r'C:\Program Files\ffmpeg\bin\ffmpeg.exe'
    ]
    
    for path in windows_paths:
        if os.path.exists(path):
            return path
    
    # Last resort - let discord.py find it in PATH
    return 'ffmpeg'

# Try to find FFmpeg
FFMPEG_PATH = find_ffmpeg()
print(f"🎵 FFmpeg path: {FFMPEG_PATH}")

# Test FFmpeg
try:
    result = subprocess.run([FFMPEG_PATH, '-version'], capture_output=True, text=True, timeout=5)
    if result.returncode == 0:
        version_line = result.stdout.split('\n')[0][:60]
        print(f"✅ FFmpeg: {version_line}")
    else:
        print(f"⚠️ FFmpeg test returned code {result.returncode}")
except FileNotFoundError:
    print(f"❌ FFmpeg not found at: {FFMPEG_PATH}")
    print(f"   On Render, make sure render-build.sh is installing FFmpeg")
except Exception as e:
    print(f"⚠️ FFmpeg check error: {e}")

# FFmpeg options - NO 'executable' parameter, let discord.py handle it
FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
    'options': '-vn'
}

YDL_OPTIONS = {
    'format': 'bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'extract_flat': False,
    'default_search': 'ytsearch',
    'source_address': '0.0.0.0',
    'ignoreerrors': True,
    'no_check_certificate': True,
    'geo_bypass': True,
}

# Platform URLs for suggestions
PLATFORM_URLS = {
    "youtube": "https://youtube.com/results?search_query=",
    "soundcloud": "https://soundcloud.com/search?q=",
    "spotify": "https://open.spotify.com/search/",
    "audiomack": "https://audiomack.com/search?q="
}


class NotFoundView(View):
    """View shown when no results found - suggests searching on other platforms"""
    def __init__(self, query):
        super().__init__(timeout=60)
        self.query = query.replace(" ", "+")

    @discord.ui.button(label="YouTube", style=discord.ButtonStyle.danger, emoji="📺", url=f"{PLATFORM_URLS['youtube']}{self.query}")
    async def youtube_btn(self, interaction, button):
        pass

    @discord.ui.button(label="SoundCloud", style=discord.ButtonStyle.primary, emoji="🎵", url=f"{PLATFORM_URLS['soundcloud']}{self.query}")
    async def soundcloud_btn(self, interaction, button):
        pass

    @discord.ui.button(label="Spotify", style=discord.ButtonStyle.success, emoji="🟢", url=f"{PLATFORM_URLS['spotify']}{self.query}")
    async def spotify_btn(self, interaction, button):
        pass

    @discord.ui.button(label="Audiomack", style=discord.ButtonStyle.blurple, emoji="🎧", url=f"{PLATFORM_URLS['audiomack']}{self.query}")
    async def audiomack_btn(self, interaction, button):
        pass


class MusicControls(View):
    def __init__(self, ctx, bot, player):
        super().__init__(timeout=60)
        self.ctx = ctx
        self.bot = bot
        self.player = player

    async def interaction_check(self, interaction):
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("Only the person who requested the song can control playback.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="⏸️", style=discord.ButtonStyle.secondary)
    async def pause_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.pause()
            await interaction.response.send_message("⏸️ Paused.", ephemeral=True)
        else:
            await interaction.response.send_message("Nothing is playing.", ephemeral=True)

    @discord.ui.button(label="▶️", style=discord.ButtonStyle.success)
    async def resume_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_paused():
            self.player.voice_client.resume()
            await interaction.response.send_message("▶️ Resumed.", ephemeral=True)
        else:
            await interaction.response.send_message("Nothing is paused.", ephemeral=True)

    @discord.ui.button(label="⏭️", style=discord.ButtonStyle.secondary)
    async def skip_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.stop()
            await interaction.response.send_message("⏭️ Skipped.", ephemeral=True)
        else:
            await interaction.response.send_message("Nothing is playing.", ephemeral=True)

    @discord.ui.button(label="⏹️", style=discord.ButtonStyle.danger)
    async def stop_btn(self, interaction, button):
        if self.player.voice_client:
            self.player.queue.clear()
            self.player.voice_client.stop()
            await self.player.voice_client.disconnect()
            await interaction.response.send_message("⏹️ Stopped and left voice channel.", ephemeral=True)
        else:
            await interaction.response.send_message("Not in a voice channel.", ephemeral=True)

    @discord.ui.button(label="📋", style=discord.ButtonStyle.secondary)
    async def queue_btn(self, interaction, button):
        if not self.player.queue:
            await interaction.response.send_message("Queue is empty.", ephemeral=True)
            return
        
        queue_list = []
        for i, (title, url, requester) in enumerate(self.player.queue[:10], 1):
            queue_list.append(f"{i}. {title[:50]} - {requester}")
        
        if len(self.player.queue) > 10:
            queue_list.append(f"... and {len(self.player.queue) - 10} more")
        
        embed = discord.Embed(
            title="📋 Music Queue",
            description="```\n" + "\n".join(queue_list) + "\n```",
            color=0x2d8a4e
        )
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
            title, url, requester = self.current
            await self.play_song(url, title, requester)
            return
        
        if self.queue:
            title, url, requester = self.queue.pop(0)
            self.current = (title, url, requester)
            self.is_playing = True
            await self.play_song(url, title, requester)
        else:
            self.current = None
            self.is_playing = False

    async def play_song(self, url, title, requester):
        def after_playing(error):
            if error:
                print(f"Playback error: {error}")
            self.is_playing = False
            asyncio.run_coroutine_threadsafe(self.play_next(), self.ctx.bot.loop)

        try:
            # Don't pass executable parameter - let discord.py find it
            source = await discord.FFmpegOpusAudio.from_probe(
                url, 
                before_options=FFMPEG_OPTIONS['before_options'],
                options=FFMPEG_OPTIONS['options']
            )
            self.voice_client.play(source, after=after_playing)
            
            embed = discord.Embed(
                title="🎵 Now Playing",
                description=f"**{title}**",
                color=0x2d8a4e,
                timestamp=datetime.utcnow()
            )
            embed.set_footer(text=f"Requested by {requester}")
            if self.ctx.guild.icon:
                embed.set_thumbnail(url=self.ctx.guild.icon.url)
            
            view = MusicControls(self.ctx, self.ctx.bot, self)
            await self.ctx.send(embed=embed, view=view)
            
        except Exception as e:
            print(f"Playback error: {e}")
            await self.ctx.send(f"❌ Error playing: {str(e)[:100]}")
            await self.play_next()


class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players = {}

    async def get_audio(self, query):
        """Extract audio URL from query (supports YouTube, SoundCloud, URLs, search)"""
        with youtube_dl.YoutubeDL(YDL_OPTIONS) as ydl:
            try:
                if re.match(r'^https?://', query):
                    info = ydl.extract_info(query, download=False)
                else:
                    info = ydl.extract_info(f"ytsearch:{query}", download=False)
                    if 'entries' in info and info['entries']:
                        info = info['entries'][0]
                    else:
                        return None, None
                
                if 'entries' in info and len(info['entries']) > 1:
                    info = info['entries'][0]
                
                title = info.get('title', 'Unknown')
                url = info.get('url', info.get('webpage_url'))
                
                if 'url' not in info and 'formats' in info:
                    for f in info['formats']:
                        if f.get('acodec') != 'none' and f.get('vcodec') == 'none':
                            url = f['url']
                            break
                    if not url:
                        url = info['formats'][0]['url']
                
                return title, url
            except Exception as e:
                print(f"Extract error: {e}")
                return None, None

    # ========== MUSIC COMMANDS ==========
    
    @commands.group(name="music", aliases=["m"], invoke_without_command=True)
    async def music(self, ctx):
        """Music commands - ,,music play, ,,music stop, etc."""
        embed = discord.Embed(
            title="🍃 Music Commands",
            description="```\n,,music play <song/url>    - Play a song\n,,music stop               - Stop and leave\n,,music pause              - Pause playback\n,,music resume             - Resume playback\n,,music skip               - Skip current song\n,,music queue              - Show queue\n,,music np                 - Now playing\n,,music volume <0-100>     - Set volume\n,,music loop               - Toggle loop\n,,music join               - Bot joins your VC\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True)

    @music.command(name="play", aliases=["p"])
    async def music_play(self, ctx, *, query: str):
        """Play a song - ,,music play Never Gonna Give You Up"""
        
        if not ctx.author.voice:
            embed = discord.Embed(
                description="❌ You need to be in a voice channel to play music.",
                color=Colors.ERROR
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        voice_channel = ctx.author.voice.channel
        voice_client = ctx.voice_client
        
        if not voice_client:
            voice_client = await voice_channel.connect()
            embed = discord.Embed(
                description=f"✅ Joined {voice_channel.mention}",
                color=Colors.SUCCESS
            )
            await ctx.send(embed=embed, ephemeral=True)
        
        if ctx.author.voice.channel != voice_client.channel:
            embed = discord.Embed(
                description="❌ You are not in the same voice channel as the bot.",
                color=Colors.ERROR
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        await ctx.defer()
        
        searching = await ctx.send("🔍 Searching for audio...")
        
        title, url = await self.get_audio(query)
        
        if not title:
            embed = discord.Embed(
                title="❌ No Results Found",
                description=f"No results found for **{query}**\n\nTry searching on these platforms:",
                color=Colors.ERROR
            )
            await searching.edit(content=None, embed=embed, view=NotFoundView(query))
            return
        
        player = self.players.get(ctx.guild.id)
        if not player:
            player = MusicPlayer(ctx, voice_client)
            self.players[ctx.guild.id] = player
        
        player.queue.append((title, url, ctx.author.display_name))
        
        if not voice_client.is_playing() and not player.is_playing:
            await player.play_next()
            embed = discord.Embed(
                title="🎵 Now Playing",
                description=f"**{title}**",
                color=0x2d8a4e
            )
            await searching.edit(content=None, embed=embed)
        else:
            embed = discord.Embed(
                title="📋 Added to Queue",
                description=f"**{title}**\nPosition: {len(player.queue)}",
                color=0x2d8a4e
            )
            await searching.edit(content=None, embed=embed)

    @music.command(name="stop", aliases=["dc", "disconnect"])
    async def music_stop(self, ctx):
        """Stop music and leave voice channel"""
        if not ctx.voice_client:
            embed = discord.Embed(
                description="❌ I'm not in a voice channel.",
                color=Colors.ERROR
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        if ctx.guild.id in self.players:
            self.players[ctx.guild.id].queue.clear()
            self.players[ctx.guild.id].is_playing = False
            del self.players[ctx.guild.id]
        
        await ctx.voice_client.disconnect()
        embed = discord.Embed(
            description="⏹️ Stopped and left voice channel.",
            color=Colors.SUCCESS
        )
        await ctx.send(embed=embed)

    @music.command(name="pause")
    async def music_pause(self, ctx):
        """Pause the current song"""
        if not ctx.voice_client:
            embed = discord.Embed(
                description="❌ I'm not in a voice channel.",
                color=Colors.ERROR
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        if ctx.voice_client.is_playing():
            ctx.voice_client.pause()
            embed = discord.Embed(
                description="⏸️ Paused.",
                color=Colors.INFO
            )
            await ctx.send(embed=embed)
        else:
            embed = discord.Embed(
                description="❌ Nothing is playing.",
                color=Colors.ERROR
            )
            await ctx.send(embed=embed, ephemeral=True)

    @music.command(name="resume")
    async def music_resume(self, ctx):
        """Resume the paused song"""
        if not ctx.voice_client:
            embed = discord.Embed(
                description="❌ I'm not in a voice channel.",
                color=Colors.ERROR
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        if ctx.voice_client.is_paused():
            ctx.voice_client.resume()
            embed = discord.Embed(
                description="▶️ Resumed.",
                color=Colors.SUCCESS
            )
            await ctx.send(embed=embed)
        else:
            embed = discord.Embed(
                description="❌ Nothing is paused.",
                color=Colors.ERROR
            )
            await ctx.send(embed=embed, ephemeral=True)

    @music.command(name="skip", aliases=["next"])
    async def music_skip(self, ctx):
        """Skip the current song"""
        if not ctx.voice_client or not ctx.voice_client.is_playing():
            embed = discord.Embed(
                description="❌ Nothing is playing.",
                color=Colors.ERROR
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        ctx.voice_client.stop()
        embed = discord.Embed(
            description="⏭️ Skipped.",
            color=Colors.INFO
        )
        await ctx.send(embed=embed)

    @music.command(name="queue", aliases=["q"])
    async def music_queue(self, ctx):
        """Show the music queue"""
        player = self.players.get(ctx.guild.id)
        if not player or not player.queue:
            embed = discord.Embed(
                description="📋 Queue is empty.",
                color=Colors.INFO
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        queue_list = []
        for i, (title, url, requester) in enumerate(player.queue[:10], 1):
            queue_list.append(f"{i}. {title[:60]} - {requester}")
        
        if len(player.queue) > 10:
            queue_list.append(f"... and {len(player.queue) - 10} more")
        
        embed = discord.Embed(
            title="📋 Music Queue",
            description="```\n" + "\n".join(queue_list) + "\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed)

    @music.command(name="np", aliases=["nowplaying"])
    async def music_np(self, ctx):
        """Show the current playing song"""
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            embed = discord.Embed(
                description="❌ Nothing is playing.",
                color=Colors.ERROR
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        title, url, requester = player.current
        
        embed = discord.Embed(
            title="🎵 Now Playing",
            description=f"**{title}**",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.set_footer(text=f"Requested by {requester}")
        if ctx.guild.icon:
            embed.set_thumbnail(url=ctx.guild.icon.url)
        
        view = MusicControls(ctx, self.bot, player)
        await ctx.send(embed=embed, view=view)

    @music.command(name="volume", aliases=["vol"])
    async def music_volume(self, ctx, level: int = None):
        """Set volume (0-100) - ,,music volume 50"""
        if not ctx.voice_client or not ctx.voice_client.source:
            embed = discord.Embed(
                description="❌ Nothing is playing.",
                color=Colors.ERROR
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        if level is None:
            current = int(ctx.voice_client.source.volume * 100)
            embed = discord.Embed(
                description=f"🔊 Current volume: **{current}%**",
                color=Colors.INFO
            )
            return await ctx.send(embed=embed)
        
        if level < 0 or level > 100:
            embed = discord.Embed(
                description="❌ Volume must be between 0 and 100.",
                color=Colors.ERROR
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        ctx.voice_client.source.volume = level / 100
        embed = discord.Embed(
            description=f"🔊 Volume set to **{level}%**",
            color=Colors.SUCCESS
        )
        await ctx.send(embed=embed)

    @music.command(name="loop", aliases=["repeat"])
    async def music_loop(self, ctx):
        """Toggle looping the current song"""
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            embed = discord.Embed(
                description="❌ Nothing is playing.",
                color=Colors.ERROR
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        player.loop = not player.loop
        
        if player.loop:
            embed = discord.Embed(
                description="🔁 Loop enabled - current song will repeat.",
                color=Colors.SUCCESS
            )
        else:
            embed = discord.Embed(
                description="🔁 Loop disabled.",
                color=Colors.INFO
            )
        await ctx.send(embed=embed)

    @music.command(name="join")
    async def music_join(self, ctx):
        """Make the bot join your voice channel"""
        if not ctx.author.voice:
            embed = discord.Embed(
                description="❌ You need to be in a voice channel.",
                color=Colors.ERROR
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        if ctx.voice_client:
            await ctx.voice_client.move_to(ctx.author.voice.channel)
        else:
            await ctx.author.voice.channel.connect()
        
        embed = discord.Embed(
            description=f"✅ Joined {ctx.author.voice.channel.mention}",
            color=Colors.SUCCESS
        )
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(Music(bot))