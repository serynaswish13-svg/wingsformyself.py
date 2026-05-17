import discord
from discord.ext import commands
from discord.ui import View, Button, Modal, TextInput
from datetime import datetime, timedelta
import asyncio
import re
import yt_dlp as youtube_dl
import os
import json
from collections import deque
import random

# ========== CONFIGURATION ==========
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COOKIES_PATH = os.path.join(BASE_DIR, 'cookies.txt')

# ========== FFMPEG OPTIONS ==========
FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -loglevel quiet',
    'options': '-vn -bufsize 64k -loglevel quiet'
}

# ========== MULTIPLE YT-DLP CONFIGS FOR FALLBACK ==========
# Config 1: Android client (most reliable for YouTube)
YDL_ANDROID = {
    'format': 'bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'ignoreerrors': True,
    'cookiefile': COOKIES_PATH if COOKIES_AVAILABLE else None,
    'extractor_args': {
        'youtube': {
            'player_client': ['android'],
            'skip': ['webpage'],
        }
    },
    'user_agent': 'Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36'
}

# Config 2: iOS client (good fallback)
YDL_IOS = {
    'format': 'bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'ignoreerrors': True,
    'cookiefile': COOKIES_PATH if COOKIES_AVAILABLE else None,
    'extractor_args': {
        'youtube': {
            'player_client': ['ios'],
            'skip': ['webpage'],
        }
    }
}

# Config 3: SoundCloud specific
YDL_SOUNDCLOUD = {
    'format': 'bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'ignoreerrors': True,
    'cookiefile': SOUNDCLOUD_COOKIES_PATH if SC_COOKIES_AVAILABLE else None,
    'extractor_args': {
        'soundcloud': {
            'formats': 'aac,mp3,opus'
        }
    }
}

# Config 4: Generic fallback
YDL_GENERIC = {
    'format': 'bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'ignoreerrors': True,
    'cookiefile': COOKIES_PATH if COOKIES_AVAILABLE else None,
}

ALL_YDL_CONFIGS = [YDL_ANDROID, YDL_IOS, YDL_GENERIC]

# ========== EMBED COLORS ==========
COLORS = {
    'success': 0x2d8a4e,
    'error': 0xe74c3c,
    'warning': 0xf39c12,
    'info': 0x3498db,
    'music': 0x9b59b6
}

# ========== VIEWS & UI ==========
class SearchResultsView(View):
    def __init__(self, tracks, query, ctx, timeout=30):
        super().__init__(timeout=timeout)
        self.tracks = tracks[:5]
        self.query = query
        self.ctx = ctx
        self.selected = None
        
        options = []
        for i, track in enumerate(self.tracks):
            title = track['title'][:50]
            options.append(discord.SelectOption(label=f"{i+1}. {title}", value=str(i)))
        
        self.select = discord.ui.Select(placeholder="Select a song", options=options)
        self.select.callback = self.select_callback
        self.add_item(self.select)
    
    async def select_callback(self, interaction):
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("Only the command user can select.", ephemeral=True)
            return
        self.selected = self.tracks[int(self.select.values[0])]
        self.stop()
        await interaction.response.defer()
    
    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.danger)
    async def cancel(self, interaction, button):
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("Only the command user can cancel.", ephemeral=True)
            return
        self.selected = None
        self.stop()
        await interaction.response.send_message("Search cancelled.", ephemeral=True, delete_after=5)

class MusicControls(View):
    def __init__(self, ctx, player):
        super().__init__(timeout=None)
        self.ctx = ctx
        self.player = player

    async def interaction_check(self, interaction):
        if interaction.user != self.player.current_requester:
            await interaction.response.send_message("Only the song requester can control playback.", ephemeral=True, delete_after=3)
            return False
        return True

    @discord.ui.button(label="⏸️", style=discord.ButtonStyle.secondary)
    async def pause_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.pause()
            await interaction.response.send_message("⏸️ Paused", ephemeral=True, delete_after=2)

    @discord.ui.button(label="▶️", style=discord.ButtonStyle.success)
    async def resume_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_paused():
            self.player.voice_client.resume()
            await interaction.response.send_message("▶️ Resumed", ephemeral=True, delete_after=2)

    @discord.ui.button(label="⏭️", style=discord.ButtonStyle.secondary)
    async def skip_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.stop()
            await interaction.response.send_message("⏭️ Skipped", ephemeral=True, delete_after=2)

    @discord.ui.button(label="⏹️", style=discord.ButtonStyle.danger)
    async def stop_btn(self, interaction, button):
        if self.player.voice_client:
            self.player.queue.clear()
            self.player.voice_client.stop()
            await self.player.voice_client.disconnect()
            await interaction.response.send_message("⏹️ Stopped and disconnected", ephemeral=True, delete_after=3)

    @discord.ui.button(label="🔄", style=discord.ButtonStyle.secondary)
    async def loop_btn(self, interaction, button):
        self.player.loop = not self.player.loop
        status = "ON" if self.player.loop else "OFF"
        await interaction.response.send_message(f"🔄 Loop {status}", ephemeral=True, delete_after=2)

    @discord.ui.button(label="📋", style=discord.ButtonStyle.secondary)
    async def queue_btn(self, interaction, button):
        if not self.player.queue:
            await interaction.response.send_message("Queue is empty", ephemeral=True, delete_after=3)
            return
        
        queue_list = []
        for i, (title, url, requester) in enumerate(self.player.queue[:10], 1):
            queue_list.append(f"`{i}.` {title[:50]} - {requester}")
        
        if len(self.player.queue) > 10:
            queue_list.append(f"`...` + {len(self.player.queue) - 10} more")
        
        embed = discord.Embed(
            title=f"📋 Queue | {len(self.player.queue)} songs",
            description="\n".join(queue_list) if queue_list else "Empty",
            color=COLORS['info']
        )
        await interaction.response.send_message(embed=embed, ephemeral=True, delete_after=20)

    @discord.ui.button(label="🔊", style=discord.ButtonStyle.secondary)
    async def volume_up_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.source:
            current = self.player.voice_client.source.volume
            new_vol = min(1.0, current + 0.1)
            self.player.voice_client.source.volume = new_vol
            await interaction.response.send_message(f"🔊 Volume: {int(new_vol * 100)}%", ephemeral=True, delete_after=2)

    @discord.ui.button(label="🔉", style=discord.ButtonStyle.secondary)
    async def volume_down_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.source:
            current = self.player.voice_client.source.volume
            new_vol = max(0.0, current - 0.1)
            self.player.voice_client.source.volume = new_vol
            await interaction.response.send_message(f"🔉 Volume: {int(new_vol * 100)}%", ephemeral=True, delete_after=2)

class NowPlayingEmbed:
    @staticmethod
    def create(title, duration, requester, position=0, queue_size=0, platform='youtube'):
        color = COLORS['success'] if platform == 'youtube' else COLORS['music']
        platform_icon = "▶️" if platform == 'youtube' else "🎵"
        
        embed = discord.Embed(
            title=f"{platform_icon} Now Playing",
            description=f"**{title}**",
            color=color,
            timestamp=datetime.utcnow()
        )
        
        if duration:
            embed.add_field(name="Duration", value=duration, inline=True)
        embed.add_field(name="Requested by", value=requester, inline=True)
        
        if position > 0 and queue_size > 0:
            embed.set_footer(text=f"Position {position} of {queue_size} in queue")
        
        return embed

class SearchModal(Modal):
    def __init__(self, platform='youtube'):
        super().__init__(title=f"Search on {platform.title()}")
        self.platform = platform
        self.query_input = TextInput(
            label="Song name or URL",
            placeholder="Enter song name or paste URL...",
            style=discord.TextStyle.short,
            required=True
        )
        self.add_item(self.query_input)
        self.result = None
    
    async def on_submit(self, interaction):
        self.result = self.query_input.value
        await interaction.response.defer()
        self.stop()

# ========== MUSIC PLAYER CLASS ==========
class MusicPlayer:
    def __init__(self, ctx, voice_client):
        self.ctx = ctx
        self.voice_client = voice_client
        self.queue = deque()
        self.current = None
        self.current_requester = None
        self.is_playing = False
        self.loop = False
        self.now_playing_message = None

    async def play_next(self):
        if self.loop and self.current:
            title, url, requester, platform, duration = self.current
            await self.play_song(url, title, requester, platform, duration)
            return
        
        if self.queue:
            title, url, requester, platform, duration = self.queue.popleft()
            self.current = (title, url, requester, platform, duration)
            self.current_requester = requester
            self.is_playing = True
            await self.play_song(url, title, requester, platform, duration)
        else:
            self.current = None
            self.current_requester = None
            self.is_playing = False

    async def play_song(self, url, title, requester, platform, duration=None):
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
            
            embed = NowPlayingEmbed.create(title, duration, requester, 0, 0, platform)
            view = MusicControls(self.ctx, self)
            
            if self.now_playing_message:
                await self.now_playing_message.edit(embed=embed, view=view)
            else:
                self.now_playing_message = await self.ctx.send(embed=embed, view=view)
            
        except Exception as e:
            print(f"Playback error: {e}")
            await self.ctx.send(f"❌ Error playing: {str(e)[:100]}")
            await self.play_next()

    def add_to_queue(self, title, url, requester, platform, duration=None):
        self.queue.append((title, url, requester, platform, duration))
        return len(self.queue)

    def get_queue_info(self):
        return list(self.queue)[:10]

    def clear_queue(self):
        self.queue.clear()

    def remove_from_queue(self, index):
        if 0 <= index < len(self.queue):
            removed = list(self.queue)[index]
            self.queue = deque(list(self.queue)[:index] + list(self.queue)[index+1:])
            return removed
        return None

    def shuffle_queue(self):
        queue_list = list(self.queue)
        random.shuffle(queue_list)
        self.queue = deque(queue_list)

# ========== MAIN MUSIC COG ==========
class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players = {}
        self._setup_logging()

    def _setup_logging(self):
        print(f"[ MUSIC ] Cookies (YouTube): {'✅' if COOKIES_AVAILABLE else '❌'}")
        print(f"[ MUSIC ] Cookies (SoundCloud): {'✅' if SC_COOKIES_AVAILABLE else '❌'}")
        print(f"[ MUSIC ] yt-dlp version: {youtube_dl.version.__version__}")

    async def extract_with_fallback(self, query, platform='youtube'):
        """Try multiple configurations to extract audio"""
        if platform == 'soundcloud':
            try:
                with youtube_dl.YoutubeDL(YDL_SOUNDCLOUD) as ydl:
                    info = ydl.extract_info(query, download=False)
                    if info:
                        title = info.get('title', 'Unknown')
                        url = info.get('url')
                        duration = self._format_duration(info.get('duration'))
                        if not url and 'formats' in info:
                            for f in info['formats']:
                                if f.get('acodec') != 'none':
                                    url = f['url']
                                    break
                        if url:
                            return title, url, 'soundcloud', duration
            except Exception as e:
                print(f"SoundCloud extract error: {e}")
            return None, None, None, None

        # YouTube extraction with multiple configs
        for config in ALL_YDL_CONFIGS:
            try:
                with youtube_dl.YoutubeDL(config) as ydl:
                    # Handle direct URL
                    if re.match(r'^https?://', query) and ('youtube.com' in query or 'youtu.be' in query):
                        info = ydl.extract_info(query, download=False)
                        if info:
                            title = info.get('title', 'Unknown')
                            duration = self._format_duration(info.get('duration'))
                            url = self._get_best_audio_url(info)
                            if url:
                                return title, url, 'youtube', duration
                    
                    # Search for song
                    search_query = f"ytsearch1:{query}"
                    info = ydl.extract_info(search_query, download=False)
                    if info and 'entries' in info and info['entries']:
                        entry = info['entries'][0]
                        video_url = f"https://youtube.com/watch?v={entry['id']}"
                        full_info = ydl.extract_info(video_url, download=False)
                        if full_info:
                            title = full_info.get('title', 'Unknown')
                            duration = self._format_duration(full_info.get('duration'))
                            url = self._get_best_audio_url(full_info)
                            if url:
                                return title, url, 'youtube', duration
            except Exception as e:
                print(f"Config failed: {e}")
                continue
        
        return None, None, None, None

    def _get_best_audio_url(self, info):
        """Extract best audio URL from info dict"""
        if 'url' in info:
            return info['url']
        
        if 'formats' in info:
            # Prefer opus, then m4a, then any audio
            for priority in ['opus', 'm4a', 'webm']:
                for f in info['formats']:
                    if f.get('acodec') != 'none' and f.get('vcodec') == 'none':
                        ext = f.get('ext', '')
                        if priority in ext:
                            return f['url']
            
            # Fallback to any audio format
            for f in info['formats']:
                if f.get('acodec') != 'none':
                    return f['url']
        
        return None

    def _format_duration(self, seconds):
        if not seconds:
            return "Live"
        minutes, secs = divmod(int(seconds), 60)
        hours, minutes = divmod(minutes, 60)
        if hours > 0:
            return f"{hours}:{minutes:02d}:{secs:02d}"
        return f"{minutes}:{secs:02d}"

    async def search_tracks(self, query, platform='youtube'):
        """Search and return multiple tracks for selection"""
        results = []
        config = YDL_ANDROID if platform == 'youtube' else YDL_SOUNDCLOUD
        
        try:
            with youtube_dl.YoutubeDL(config) as ydl:
                search_query = f"ytsearch5:{query}" if platform == 'youtube' else f"scsearch5:{query}"
                info = ydl.extract_info(search_query, download=False)
                if info and 'entries' in info:
                    for entry in info['entries']:
                        if entry:
                            results.append({
                                'title': entry.get('title', 'Unknown')[:60],
                                'url': f"https://youtube.com/watch?v={entry['id']}" if platform == 'youtube' else entry.get('url', ''),
                                'duration': self._format_duration(entry.get('duration')),
                                'platform': platform
                            })
        except Exception as e:
            print(f"Search error: {e}")
        
        return results

    async def search_with_interaction(self, ctx, query, platform='youtube'):
        """Interactive search with dropdown selection"""
        results = await self.search_tracks(query, platform)
        
        if not results:
            return None
        
        view = SearchResultsView(results, query, ctx, timeout=30)
        embed = discord.Embed(
            title="🔍 Search Results",
            description="Select a song from the dropdown below",
            color=COLORS['info']
        )
        
        await ctx.send(embed=embed, view=view)
        await view.wait()
        
        return view.selected

    def get_player(self, ctx):
        """Get or create player for guild"""
        if ctx.guild.id not in self.players:
            return None
        return self.players[ctx.guild.id]

    # ========== COMMANDS ==========

    @commands.hybrid_command(name="play", aliases=["p"])
    async def play(self, ctx, *, query: str = None):
        """Play music from YouTube or SoundCloud"""
        
        if not query:
            embed = discord.Embed(
                title="🎵 Play Music",
                description="```\n,,play <song name> - Search and play\n,,play <URL> - Play from link\n\nExamples:\n,,play Deftones Sextape\n,,play https://youtu.be/f0pdwd0miqs\n,,play https://soundcloud.com/artist/track\n\nAdditional Commands:\n,,playyt - Force YouTube\n,,playsc - Force SoundCloud\n```",
                color=COLORS['info']
            )
            return await ctx.send(embed=embed)
        
        if not ctx.author.voice:
            await ctx.send("❌ Join a voice channel first.", ephemeral=True, delete_after=5)
            return
        
        voice_client = ctx.voice_client
        if not voice_client:
            voice_client = await ctx.author.voice.channel.connect()
        
        if ctx.author.voice.channel != voice_client.channel:
            await ctx.send("❌ You're not in the bot's voice channel.", ephemeral=True, delete_after=5)
            return
        
        searching = await ctx.send("🔍 Searching...")
        
        # Determine platform from URL
        platform = 'soundcloud' if 'soundcloud.com' in query.lower() else 'youtube'
        
        title, url, actual_platform, duration = await self.extract_with_fallback(query, platform)
        
        if not title or not url:
            # Try interactive search
            selected = await self.search_with_interaction(ctx, query, platform)
            if selected:
                title, url, actual_platform, duration = selected['title'], selected['url'], selected['platform'], selected.get('duration')
            else:
                embed = discord.Embed(
                    title="❌ Could Not Find Song",
                    description=f"No results found for **{query}**\n\nTry:\n• Using a direct YouTube/SoundCloud URL\n• Checking the spelling\n• Using `,,playyt` or `,,playsc`",
                    color=COLORS['error']
                )
                await searching.edit(content=None, embed=embed)
                return
        
        player = self.players.get(ctx.guild.id)
        if not player:
            player = MusicPlayer(ctx, voice_client)
            self.players[ctx.guild.id] = player
        
        position = player.add_to_queue(title, url, ctx.author.display_name, actual_platform, duration)
        
        platform_emoji = "🎵" if actual_platform == 'soundcloud' else "▶️"
        
        if not voice_client.is_playing():
            await player.play_next()
            await searching.edit(content=f"{platform_emoji} Now playing: **{title}**")
        else:
            await searching.edit(content=f"📋 Added to queue: **{title}** (Position: {position})")

    @commands.hybrid_command(name="playyt", aliases=["pyt", "youtube"])
    async def play_youtube(self, ctx, *, query: str = None):
        """Force search on YouTube only"""
        if not query:
            return await ctx.send("Usage: `,,playyt <song name or URL>`", ephemeral=True)
        await self.play(ctx, query=query)

    @commands.hybrid_command(name="playsc", aliases=["psc", "soundcloud"])
    async def play_soundcloud(self, ctx, *, query: str = None):
        """Force search on SoundCloud only"""
        if not query:
            return await ctx.send("Usage: `,,playsc <song name or URL>`\nNote: SoundCloud search may be limited. Direct URLs work best.", ephemeral=True)
        
        # Reject search URLs
        if 'soundcloud.com/search' in query.lower():
            search_term = query.replace('https://soundcloud.com/search?q=', '')
            return await ctx.send(f"❌ That's a search URL. Try: `,,playsc {search_term}`", ephemeral=True)
        
        await self.play(ctx, query=query)

    @commands.hybrid_command(name="stop")
    async def stop(self, ctx):
        """Stop music and clear queue"""
        if ctx.voice_client:
            if ctx.guild.id in self.players:
                self.players[ctx.guild.id].clear_queue()
                del self.players[ctx.guild.id]
            await ctx.voice_client.disconnect()
            await ctx.send("⏹️ Stopped and disconnected")

    @commands.hybrid_command(name="pause")
    async def pause(self, ctx):
        """Pause current song"""
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.pause()
            await ctx.send("⏸️ Paused")

    @commands.hybrid_command(name="resume")
    async def resume(self, ctx):
        """Resume paused song"""
        if ctx.voice_client and ctx.voice_client.is_paused():
            ctx.voice_client.resume()
            await ctx.send("▶️ Resumed")

    @commands.hybrid_command(name="skip")
    async def skip(self, ctx):
        """Skip current song"""
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.stop()
            await ctx.send("⏭️ Skipped")

    @commands.hybrid_command(name="queue", aliases=["q"])
    async def queue(self, ctx):
        """Show current music queue"""
        player = self.get_player(ctx)
        if not player or not player.queue:
            await ctx.send("📋 Queue is empty", ephemeral=True)
            return
        
        queue_list = []
        for i, (title, _, requester, platform, duration) in enumerate(player.queue[:10], 1):
            emoji = "🎵" if platform == 'soundcloud' else "▶️"
            duration_str = f" [{duration}]" if duration else ""
            queue_list.append(f"`{i}.` {emoji} {title[:45]}{duration_str} - {requester}")
        
        if len(player.queue) > 10:
            queue_list.append(f"`...` + {len(player.queue) - 10} more songs")
        
        embed = discord.Embed(
            title=f"📋 Music Queue | {len(player.queue)} songs",
            description="\n".join(queue_list),
            color=COLORS['info']
        )
        
        if player.current:
            current_title, _, current_req, current_platform, current_dur = player.current
            current_emoji = "🎵" if current_platform == 'soundcloud' else "▶️"
            dur_str = f" [{current_dur}]" if current_dur else ""
            embed.add_field(
                name="Currently Playing",
                value=f"{current_emoji} **{current_title[:60]}**{dur_str}\nRequested by: {current_req}",
                inline=False
            )
        
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="np", aliases=["nowplaying"])
    async def now_playing(self, ctx):
        """Show currently playing song"""
        player = self.get_player(ctx)
        if not player or not player.current:
            await ctx.send("Nothing playing", ephemeral=True)
            return
        
        title, _, requester, platform, duration = player.current
        embed = NowPlayingEmbed.create(title, duration, requester, 0, 0, platform)
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="loop")
    async def loop(self, ctx):
        """Toggle loop mode for current song"""
        player = self.get_player(ctx)
        if not player:
            await ctx.send("Nothing playing", ephemeral=True)
            return
        
        player.loop = not player.loop
        status = "ON" if player.loop else "OFF"
        await ctx.send(f"🔄 Loop {status}")

    @commands.hybrid_command(name="volume", aliases=["vol"])
    async def volume(self, ctx, level: int = None):
        """Set volume (0-100)"""
        if not ctx.voice_client or not ctx.voice_client.source:
            await ctx.send("Nothing playing", ephemeral=True)
            return
        
        if level is None:
            current = int(ctx.voice_client.source.volume * 100)
            await ctx.send(f"🔊 Volume: {current}%", ephemeral=True)
            return
        
        if level < 0 or level > 100:
            await ctx.send("Volume must be 0-100", ephemeral=True)
            return
        
        ctx.voice_client.source.volume = level / 100
        await ctx.send(f"🔊 Volume set to {level}%")

    @commands.hybrid_command(name="seek")
    async def seek(self, ctx, seconds: int):
        """Seek to position in current song (seconds)"""
        # Note: Seeking requires specific FFmpeg options
        await ctx.send("⚠️ Seeking is not supported with current stream configuration", ephemeral=True)

    @commands.hybrid_command(name="shuffle")
    async def shuffle(self, ctx):
        """Shuffle the current queue"""
        player = self.get_player(ctx)
        if not player or len(player.queue) < 2:
            await ctx.send("Need at least 2 songs in queue to shuffle", ephemeral=True)
            return
        
        player.shuffle_queue()
        await ctx.send("🔀 Queue shuffled")

    @commands.hybrid_command(name="remove", aliases=["rm"])
    async def remove(self, ctx, position: int):
        """Remove a song from queue by position"""
        player = self.get_player(ctx)
        if not player:
            await ctx.send("Queue is empty", ephemeral=True)
            return
        
        removed = player.remove_from_queue(position - 1)
        if removed:
            title = removed[0][:50]
            await ctx.send(f"🗑️ Removed: **{title}**")
        else:
            await ctx.send(f"Invalid position. Use `,,queue` to see positions", ephemeral=True)

    @commands.hybrid_command(name="clear")
    async def clear(self, ctx):
        """Clear the entire queue"""
        player = self.get_player(ctx)
        if not player:
            await ctx.send("Queue is already empty", ephemeral=True)
            return
        
        count = len(player.queue)
        player.clear_queue()
        await ctx.send(f"🗑️ Cleared {count} songs from queue")

    @commands.hybrid_command(name="move")
    async def move(self, ctx, from_pos: int, to_pos: int):
        """Move a song from one position to another"""
        player = self.get_player(ctx)
        if not player:
            await ctx.send("Queue is empty", ephemeral=True)
            return
        
        queue_list = list(player.queue)
        if 1 <= from_pos <= len(queue_list) and 1 <= to_pos <= len(queue_list):
            song = queue_list.pop(from_pos - 1)
            queue_list.insert(to_pos - 1, song)
            player.queue = deque(queue_list)
            await ctx.send(f"📦 Moved song from position {from_pos} to {to_pos}")
        else:
            await ctx.send(f"Invalid positions. Queue has {len(queue_list)} songs", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Music(bot))