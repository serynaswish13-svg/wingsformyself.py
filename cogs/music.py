import discord
from discord.ext import commands
from discord.ui import View, Button
from datetime import datetime
import asyncio
import re
import yt_dlp as youtube_dl
import os

# ========== COOKIE SETUP ==========
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COOKIES_PATH = os.path.join(BASE_DIR, 'cookies.txt')

if os.path.exists(COOKIES_PATH):
    print(f"[ MUSIC ] ✅ Cookies loaded from {COOKIES_PATH}")
    COOKIES_AVAILABLE = True
else:
    print(f"[ MUSIC ] ⚠️ No cookies file found at {COOKIES_PATH}")
    COOKIES_AVAILABLE = False

# ========== FFMPEG OPTIONS ==========
FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -loglevel quiet',
    'options': '-vn -bufsize 64k -loglevel quiet'
}

# ========== YT-DLP OPTIONS ==========
YDL_OPTIONS = {
    'format': 'bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'ignoreerrors': True,
    'source_address': '0.0.0.0',
    'geo_bypass': True,
    'cookiefile': COOKIES_PATH if COOKIES_AVAILABLE else None,
    'extractor_args': {
        'youtube': {
            'player_client': ['android', 'ios'],
            'skip': ['hls', 'dash'],
        }
    },
    'user_agent': 'Mozilla/5.0 (Linux; Android 13; SM-G981B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Mobile Safari/537.36'
}


# ========== FALLBACK VIEW FOR SEARCH FAILURE ==========
class SearchFallbackView(View):
    def __init__(self, query):
        super().__init__(timeout=60)
        self.query = query.replace(" ", "+")
    
    @discord.ui.button(label="🔍 Search on YouTube", style=discord.ButtonStyle.danger)
    async def youtube_search(self, interaction, button):
        await interaction.response.send_message(f"🔍 Try searching manually: https://youtube.com/results?search_query={self.query}", ephemeral=True)
    
    @discord.ui.button(label="🎵 Search on SoundCloud", style=discord.ButtonStyle.primary)
    async def soundcloud_search(self, interaction, button):
        await interaction.response.send_message(f"🎵 Try searching on SoundCloud: https://soundcloud.com/search?q={self.query}", ephemeral=True)
    
    @discord.ui.button(label="🎧 Search on Audiomack", style=discord.ButtonStyle.success)
    async def audiomack_search(self, interaction, button):
        await interaction.response.send_message(f"🎧 Try searching on Audiomack: https://audiomack.com/search?q={self.query}", ephemeral=True)
    
    @discord.ui.button(label="❌ Close", style=discord.ButtonStyle.secondary)
    async def close(self, interaction, button):
        await interaction.message.delete()


class MusicControls(View):
    def __init__(self, ctx, player):
        super().__init__(timeout=None)
        self.ctx = ctx
        self.player = player
        self.message = None

    async def interaction_check(self, interaction):
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("Only the song requester can control playback.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="⏸️", style=discord.ButtonStyle.secondary)
    async def pause_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.pause()
            await interaction.response.send_message("Paused.", ephemeral=True, delete_after=2)

    @discord.ui.button(label="▶️", style=discord.ButtonStyle.success)
    async def resume_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_paused():
            self.player.voice_client.resume()
            await interaction.response.send_message("Resumed.", ephemeral=True, delete_after=2)

    @discord.ui.button(label="⏭️", style=discord.ButtonStyle.secondary)
    async def skip_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.stop()
            await interaction.response.send_message("Skipped.", ephemeral=True, delete_after=2)

    @discord.ui.button(label="⏹️", style=discord.ButtonStyle.danger)
    async def stop_btn(self, interaction, button):
        if self.player.voice_client:
            self.player.queue.clear()
            self.player.voice_client.stop()
            await self.player.voice_client.disconnect()
            await interaction.response.send_message("Stopped.", ephemeral=True, delete_after=2)

    @discord.ui.button(label="📋", style=discord.ButtonStyle.secondary)
    async def queue_btn(self, interaction, button):
        if not self.player.queue:
            await interaction.response.send_message("Queue is empty.", ephemeral=True, delete_after=3)
            return
        
        queue_list = []
        for i, (title, url, requester) in enumerate(self.player.queue[:10], 1):
            queue_list.append(f"{i}. {title[:50]} - {requester}")
        
        if len(self.player.queue) > 10:
            queue_list.append(f"... + {len(self.player.queue) - 10} more")
        
        embed = discord.Embed(
            title="Music Queue",
            description="\n".join(queue_list),
            color=0x2d8a4e
        )
        await interaction.response.send_message(embed=embed, ephemeral=True, delete_after=15)

    @discord.ui.button(label="🔊", style=discord.ButtonStyle.secondary)
    async def volume_up_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.source:
            current = self.player.voice_client.source.volume
            new_vol = min(1.0, current + 0.1)
            self.player.voice_client.source.volume = new_vol
            await interaction.response.send_message(f"Volume: {int(new_vol * 100)}%", ephemeral=True, delete_after=2)

    @discord.ui.button(label="🔉", style=discord.ButtonStyle.secondary)
    async def volume_down_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.source:
            current = self.player.voice_client.source.volume
            new_vol = max(0.0, current - 0.1)
            self.player.voice_client.source.volume = new_vol
            await interaction.response.send_message(f"Volume: {int(new_vol * 100)}%", ephemeral=True, delete_after=2)


class MusicPlayer:
    def __init__(self, ctx, voice_client):
        self.ctx = ctx
        self.voice_client = voice_client
        self.queue = []
        self.current = None
        self.is_playing = False
        self.loop = False
        self.now_playing_message = None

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
            source = discord.FFmpegPCMAudio(
                url,
                before_options=FFMPEG_OPTIONS['before_options'],
                options=FFMPEG_OPTIONS['options']
            )
            source.volume = 0.5
            
            self.voice_client.play(source, after=after_playing)
            
            embed = discord.Embed(
                title="Now Playing",
                description=f"**{title}**",
                color=0x2d8a4e,
                timestamp=datetime.utcnow()
            )
            embed.set_footer(text=f"Requested by {requester}")
            if self.ctx.guild.icon:
                embed.set_thumbnail(url=self.ctx.guild.icon.url)
            
            view = MusicControls(self.ctx, self)
            
            if self.now_playing_message:
                await self.now_playing_message.edit(embed=embed, view=view)
            else:
                self.now_playing_message = await self.ctx.send(embed=embed, view=view)
            
        except Exception as e:
            print(f"Playback error: {e}")
            await self.ctx.send(f"Error: {str(e)[:100]}")
            await self.play_next()


class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players = {}

    async def search_soundcloud(self, query):
        """Search SoundCloud for a track"""
        with youtube_dl.YoutubeDL(YDL_OPTIONS) as ydl:
            try:
                # Search SoundCloud
                search_query = f"scsearch1:{query}"
                info = ydl.extract_info(search_query, download=False)
                if info and 'entries' in info and info['entries']:
                    info = info['entries'][0]
                    title = info.get('title', 'Unknown')
                    url = info.get('url')
                    if url:
                        return title, url, 'soundcloud'
                return None, None, None
            except Exception as e:
                print(f"SoundCloud search error: {e}")
                return None, None, None

    async def get_audio(self, query, search_platform='youtube'):
        """Extract audio from YouTube or SoundCloud"""
        
        # Check if it's a direct URL
        if re.match(r'^https?://', query):
            with youtube_dl.YoutubeDL(YDL_OPTIONS) as ydl:
                try:
                    info = ydl.extract_info(query, download=False)
                    title = info.get('title', 'Unknown')
                    url = info.get('url')
                    
                    if not url and 'formats' in info:
                        for f in info['formats']:
                            if f.get('acodec') != 'none':
                                url = f['url']
                                break
                    
                    if url:
                        platform = 'soundcloud' if 'soundcloud' in query.lower() else 'youtube'
                        return title, url, platform
                except Exception as e:
                    print(f"Direct URL error: {e}")
                    return None, None, None
        
        # Search on YouTube first
        if search_platform == 'youtube':
            with youtube_dl.YoutubeDL(YDL_OPTIONS) as ydl:
                try:
                    search_query = f"ytsearch1:{query}"
                    info = ydl.extract_info(search_query, download=False)
                    if info and 'entries' in info and info['entries']:
                        info = info['entries'][0]
                        title = info.get('title', 'Unknown')
                        url = info.get('url')
                        
                        if not url and 'formats' in info:
                            for f in info['formats']:
                                if f.get('acodec') != 'none':
                                    url = f['url']
                                    break
                        
                        if url:
                            return title, url, 'youtube'
                except Exception as e:
                    print(f"YouTube search error: {e}")
            
            # If YouTube fails, try SoundCloud
            return await self.search_soundcloud(query)
        
        return None, None, None

    @commands.command(name="play", aliases=["p"])
    async def play(self, ctx, *, query: str = None):
        """Play music from YouTube or SoundCloud"""
        
        if not query:
            embed = discord.Embed(
                title="Play Music",
                description="```\n,,play <song name> - Search and play\n,,play <URL> - Play from link\n\nSupported Platforms:\n✓ YouTube\n✓ SoundCloud\n```",
                color=0x2d8a4e
            )
            return await ctx.send(embed=embed, ephemeral=True, delete_after=15)
        
        if not ctx.author.voice:
            await ctx.send("Join a voice channel first.", ephemeral=True, delete_after=5)
            return
        
        voice_client = ctx.voice_client
        if not voice_client:
            voice_client = await ctx.author.voice.channel.connect()
        
        if ctx.author.voice.channel != voice_client.channel:
            await ctx.send("You're not in the bot's voice channel.", ephemeral=True, delete_after=5)
            return
        
        searching = await ctx.send("🔍 Searching...")
        
        # Try YouTube first, then SoundCloud
        title, url, platform = await self.get_audio(query, 'youtube')
        
        # If not found, show fallback options
        if not title or not url:
            embed = discord.Embed(
                title="❌ Could Not Find Song",
                description=f"No results found for **{query}**\n\nTry using a direct URL or search on these platforms:",
                color=0xe74c3c
            )
            view = SearchFallbackView(query)
            await searching.edit(content=None, embed=embed, view=view)
            return
        
        player = self.players.get(ctx.guild.id)
        if not player:
            player = MusicPlayer(ctx, voice_client)
            self.players[ctx.guild.id] = player
        
        player.queue.append((title, url, ctx.author.display_name))
        
        platform_emoji = "🎵" if platform == 'soundcloud' else "▶️"
        
        if not voice_client.is_playing():
            await player.play_next()
            await searching.edit(content=f"{platform_emoji} Now playing: **{title}**")
        else:
            await searching.edit(content=f"📋 Added to queue: **{title}** (Position: {len(player.queue)})")

    @commands.command(name="playyt", aliases=["pyt"])
    async def play_youtube(self, ctx, *, query: str = None):
        """Force search on YouTube only"""
        if not query:
            return await ctx.send("Usage: `,,playyt <song name or URL>`", ephemeral=True)
        
        if not ctx.author.voice:
            await ctx.send("Join a voice channel first.", ephemeral=True, delete_after=5)
            return
        
        voice_client = ctx.voice_client
        if not voice_client:
            voice_client = await ctx.author.voice.channel.connect()
        
        searching = await ctx.send("🔍 Searching YouTube...")
        
        title, url, platform = await self.get_audio(query, 'youtube')
        
        if not title or not url:
            embed = discord.Embed(
                title="❌ Could Not Find Song on YouTube",
                description=f"No results found for **{query}**\n\nTry using `,,play` for SoundCloud fallback.",
                color=0xe74c3c
            )
            await searching.edit(content=None, embed=embed)
            return
        
        player = self.players.get(ctx.guild.id)
        if not player:
            player = MusicPlayer(ctx, voice_client)
            self.players[ctx.guild.id] = player
        
        player.queue.append((title, url, ctx.author.display_name))
        
        if not voice_client.is_playing():
            await player.play_next()
            await searching.edit(content=f"▶️ Now playing on YouTube: **{title}**")
        else:
            await searching.edit(content=f"📋 Added to queue: **{title}** (Position: {len(player.queue)})")

    @commands.command(name="playsc", aliases=["psc"])
    async def play_soundcloud(self, ctx, *, query: str = None):
        """Force search on SoundCloud only"""
        if not query:
            return await ctx.send("Usage: `,,playsc <song name or URL>`", ephemeral=True)
        
        if not ctx.author.voice:
            await ctx.send("Join a voice channel first.", ephemeral=True, delete_after=5)
            return
        
        voice_client = ctx.voice_client
        if not voice_client:
            voice_client = await ctx.author.voice.channel.connect()
        
        searching = await ctx.send("🎵 Searching SoundCloud...")
        
        title, url, platform = await self.search_soundcloud(query)
        
        if not title or not url:
            embed = discord.Embed(
                title="❌ Could Not Find Song on SoundCloud",
                description=f"No results found for **{query}**\n\nTry using `,,play` for YouTube search.",
                color=0xe74c3c
            )
            await searching.edit(content=None, embed=embed)
            return
        
        player = self.players.get(ctx.guild.id)
        if not player:
            player = MusicPlayer(ctx, voice_client)
            self.players[ctx.guild.id] = player
        
        player.queue.append((title, url, ctx.author.display_name))
        
        if not voice_client.is_playing():
            await player.play_next()
            await searching.edit(content=f"🎵 Now playing on SoundCloud: **{title}**")
        else:
            await searching.edit(content=f"📋 Added to queue: **{title}** (Position: {len(player.queue)})")

    @commands.command(name="stop")
    async def stop(self, ctx):
        if ctx.voice_client:
            if ctx.guild.id in self.players:
                self.players[ctx.guild.id].queue.clear()
                del self.players[ctx.guild.id]
            await ctx.voice_client.disconnect()
            await ctx.send("Stopped.", delete_after=3)

    @commands.command(name="pause")
    async def pause(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.pause()
            await ctx.send("Paused.", delete_after=3)

    @commands.command(name="resume")
    async def resume(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_paused():
            ctx.voice_client.resume()
            await ctx.send("Resumed.", delete_after=3)

    @commands.command(name="skip")
    async def skip(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.stop()
            await ctx.send("Skipped.", delete_after=3)

    @commands.command(name="queue", aliases=["q"])
    async def queue(self, ctx):
        player = self.players.get(ctx.guild.id)
        if not player or not player.queue:
            await ctx.send("Queue is empty.", ephemeral=True, delete_after=3)
            return
        
        queue_list = [f"{i+1}. {title[:50]}" for i, (title, _, _) in enumerate(player.queue[:10])]
        if len(player.queue) > 10:
            queue_list.append(f"... + {len(player.queue) - 10} more")
        
        embed = discord.Embed(
            title="Music Queue",
            description="\n".join(queue_list),
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True, delete_after=15)

    @commands.command(name="np", aliases=["nowplaying"])
    async def now_playing(self, ctx):
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            await ctx.send("Nothing playing.", ephemeral=True, delete_after=3)
            return
        
        title, _, requester = player.current
        embed = discord.Embed(
            title="Now Playing",
            description=f"**{title}**\nRequested by: {requester}",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        await ctx.send(embed=embed, ephemeral=True, delete_after=15)

    @commands.command(name="loop")
    async def loop(self, ctx):
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            await ctx.send("Nothing playing.", ephemeral=True, delete_after=3)
            return
        
        player.loop = not player.loop
        status = "ON" if player.loop else "OFF"
        await ctx.send(f"Loop {status}", delete_after=3)

    @commands.command(name="volume", aliases=["vol"])
    async def volume(self, ctx, level: int = None):
        if not ctx.voice_client or not ctx.voice_client.source:
            await ctx.send("Nothing playing.", ephemeral=True, delete_after=3)
            return
        
        if level is None:
            current = int(ctx.voice_client.source.volume * 100)
            await ctx.send(f"Volume: {current}%", ephemeral=True, delete_after=3)
            return
        
        if level < 0 or level > 100:
            await ctx.send("Volume must be 0-100.", ephemeral=True, delete_after=3)
            return
        
        ctx.voice_client.source.volume = level / 100
        await ctx.send(f"Volume: {level}%", delete_after=3)


async def setup(bot):
    await bot.add_cog(Music(bot))