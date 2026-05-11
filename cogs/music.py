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
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    
    # Look for extracted FFmpeg folder in project root
    for item in os.listdir(base_dir):
        if item.startswith("ffmpeg-") and item.endswith("-amd64-static"):
            ffmpeg_path = os.path.join(base_dir, item, "ffmpeg")
            if os.path.exists(ffmpeg_path):
                return ffmpeg_path
    
    # Check system PATH
    try:
        result = subprocess.run(['which', 'ffmpeg'], capture_output=True, text=True)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except:
        pass
    
    return "ffmpeg"

FFMPEG_PATH = find_ffmpeg()
print(f"🎵 Using FFmpeg: {FFMPEG_PATH}")

# Test FFmpeg
try:
    result = subprocess.run([FFMPEG_PATH, '-version'], capture_output=True, text=True)
    print(f"✅ FFmpeg version: {result.stdout[:50]}...")
except Exception as e:
    print(f"❌ FFmpeg error: {e}")

# FFmpeg options
FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
    'options': '-vn',
    'executable': FFMPEG_PATH
}

# YouTube DL options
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

    async def play_song(self, url, title, platform):
        def after_playing(error):
            if error:
                print(f"Error playing: {error}")
            self.is_playing = False
            asyncio.run_coroutine_threadsafe(self.play_next(), self.ctx.bot.loop)

        try:
            # Use FFmpegOpusAudio with explicit executable
            source = await discord.FFmpegOpusAudio.from_probe(
                url, 
                before_options=FFMPEG_OPTIONS['before_options'],
                options=FFMPEG_OPTIONS['options'],
                executable=FFMPEG_PATH
            )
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
            print(f"Playback error: {e}")
            await self.ctx.send(f"```\nError playing: {str(e)[:100]}\n```")
            await self.play_next()


class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players = {}

    async def extract_audio_url(self, query):
        """Extract audio URL from various sources or search query"""
        with youtube_dl.YoutubeDL(YDL_OPTIONS) as ydl:
            try:
                info = ydl.extract_info(query, download=False)
                if 'entries' in info:
                    info = info['entries'][0]
                
                title = info.get('title', 'Unknown')
                url = info.get('url', info.get('webpage_url', query))
                
                # Detect platform
                if 'youtube' in url or 'youtu.be' in url:
                    platform = "youtube"
                elif 'soundcloud' in url:
                    platform = "soundcloud"
                elif 'spotify' in url:
                    platform = "spotify"
                else:
                    platform = "unknown"
                
                return title, url, platform
            except Exception as e:
                print(f"Extract error: {e}")
                return None, None, None

    # ========== MUSIC COMMANDS ==========
    
    @commands.hybrid_command(name="play", aliases=["p"])
    async def play(self, ctx, *, query: str = None):
        """Play a song - ,,play song name or URL"""
        
        if not query:
            return await ctx.send("```\nUsage: ,,play song name or URL\n```", ephemeral=True)
        
        # Check voice channel
        if not ctx.author.voice:
            return await ctx.send("```\nJoin a voice channel first.\n```", ephemeral=True)
        
        voice_channel = ctx.author.voice.channel
        voice_client = ctx.voice_client
        
        # Join voice channel if not connected
        if not voice_client:
            voice_client = await voice_channel.connect()
            await ctx.send(f"🔊 Joined {voice_channel.mention}", ephemeral=True)
        
        # Check same voice channel
        if ctx.author.voice.channel != voice_client.channel:
            return await ctx.send("```\nYou are not in the same voice channel.\n```", ephemeral=True)
        
        await ctx.defer()
        
        # Extract audio URL
        title, url, platform = await self.extract_audio_url(query)
        
        if not title:
            return await ctx.send(f"```\nNo results found for: {query}\n```", ephemeral=True)
        
        # Get or create player
        player = self.players.get(ctx.guild.id)
        if not player:
            player = MusicPlayer(ctx, voice_client)
            self.players[ctx.guild.id] = player
        
        # Add to queue
        player.queue.append((title, url, ctx.author.display_name, platform))
        
        # Start playing if not already
        if not voice_client.is_playing() and not player.is_playing:
            await player.play_next()
            await ctx.send(f"▶️ Playing: **{title}**")
        else:
            await ctx.send(f"📋 Added to queue: **{title}** (Position: {len(player.queue)})")

    @commands.hybrid_command(name="join")
    async def join(self, ctx):
        """Bot joins your voice channel"""
        if not ctx.author.voice:
            return await ctx.send("```\nJoin a voice channel first.\n```", ephemeral=True)
        
        if ctx.voice_client:
            await ctx.voice_client.move_to(ctx.author.voice.channel)
        else:
            await ctx.author.voice.channel.connect()
        
        await ctx.send(f"🔊 Joined {ctx.author.voice.channel.mention}", ephemeral=True)

    @commands.hybrid_command(name="leave", aliases=["dc"])
    async def leave(self, ctx):
        """Bot leaves voice channel"""
        if not ctx.voice_client:
            return await ctx.send("```\nBot is not in a voice channel.\n```", ephemeral=True)
        
        if ctx.guild.id in self.players:
            self.players[ctx.guild.id].queue.clear()
            self.players[ctx.guild.id].is_playing = False
            del self.players[ctx.guild.id]
        
        await ctx.voice_client.disconnect()
        await ctx.send("🔇 Left voice channel.")

    @commands.hybrid_command(name="pause")
    async def pause(self, ctx):
        """Pause current song"""
        if not ctx.voice_client:
            return await ctx.send("```\nBot is not in a voice channel.\n```", ephemeral=True)
        
        if ctx.voice_client.is_playing():
            ctx.voice_client.pause()
            await ctx.send("⏸️ Paused.")
        else:
            await ctx.send("```\nNothing is playing.\n```", ephemeral=True)

    @commands.hybrid_command(name="resume")
    async def resume(self, ctx):
        """Resume paused song"""
        if not ctx.voice_client:
            return await ctx.send("```\nBot is not in a voice channel.\n```", ephemeral=True)
        
        if ctx.voice_client.is_paused():
            ctx.voice_client.resume()
            await ctx.send("▶️ Resumed.")
        else:
            await ctx.send("```\nNothing is paused.\n```", ephemeral=True)

    @commands.hybrid_command(name="skip", aliases=["next"])
    async def skip(self, ctx):
        """Skip current song"""
        if not ctx.voice_client or not ctx.voice_client.is_playing():
            return await ctx.send("```\nNothing is playing.\n```", ephemeral=True)
        
        ctx.voice_client.stop()
        await ctx.send("⏭️ Skipped.")

    @commands.hybrid_command(name="stop")
    async def stop(self, ctx):
        """Stop music and leave voice channel"""
        await self.leave(ctx)

    @commands.hybrid_command(name="queue", aliases=["q"])
    async def queue(self, ctx):
        """Show music queue"""
        player = self.players.get(ctx.guild.id)
        if not player or not player.queue:
            return await ctx.send("```\nQueue is empty.\n```", ephemeral=True)
        
        embed = discord.Embed(title="🍃 Queue", color=0x2d8a4e)
        queue_list = []
        platform_icons = {"youtube": "📺", "soundcloud": "🎵", "spotify": "🟢", "file": "📁"}
        
        for i, (title, url, requester, platform) in enumerate(player.queue[:10], 1):
            icon = platform_icons.get(platform, "🎶")
            queue_list.append(f"{i}. {icon} {title[:50]} - {requester}")
        
        if len(player.queue) > 10:
            queue_list.append(f"... and {len(player.queue) - 10} more")
        
        embed.description = "```\n" + "\n".join(queue_list) + "\n```"
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="nowplaying", aliases=["np"])
    async def nowplaying(self, ctx):
        """Show current playing song"""
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            return await ctx.send("```\nNothing is playing.\n```", ephemeral=True)
        
        title, url, requester, platform = player.current
        platform_icon = {"youtube": "📺", "soundcloud": "🎵", "spotify": "🟢", "file": "📁"}.get(platform, "🎶")
        
        embed = discord.Embed(
            title="🍃 Now Playing",
            description=f"{platform_icon} **{title}**",
            color=0x2d8a4e
        )
        embed.set_footer(text=f"Requested by {requester}")
        
        view = MusicControls(ctx, self.bot, player)
        await ctx.send(embed=embed, view=view)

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


async def setup(bot):
    await bot.add_cog(Music(bot))