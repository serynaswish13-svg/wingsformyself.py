import discord
from discord.ext import commands
from discord.ui import View, Button
from datetime import datetime
import asyncio
import re
import yt_dlp as youtube_dl
import os
import random
import difflib
from collections import deque
from typing import Optional, Tuple, Dict, Any, List

# ========== COOKIE SETUP ==========
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COOKIES_PATH = os.path.join(BASE_DIR, 'cookies.txt')

COOKIES_AVAILABLE = os.path.exists(COOKIES_PATH)

if COOKIES_AVAILABLE:
    print(f"[ MUSIC ] ✅ Cookies loaded from {COOKIES_PATH}")
else:
    print(f"[ MUSIC ] ⚠️ No cookies file found - YouTube may be unreliable")

# ========== FFMPEG OPTIONS ==========
FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -loglevel quiet',
    'options': '-vn -bufsize 64k -loglevel quiet'
}

# ========== YT-DLP CONFIGS ==========
YDL_YOUTUBE = {
    'format': 'bestaudio[ext=m4a]/bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'ignoreerrors': True,
    'cookiefile': COOKIES_PATH if COOKIES_AVAILABLE else None,
    'extract_flat': False,
    'extractor_args': {
        'youtube': {
            'player_client': ['android', 'ios', 'web'],
            'skip': ['webpage'],
        }
    }
}

YDL_SOUNDCLOUD = {
    'format': 'bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'ignoreerrors': True,
    'cookiefile': None,
}

YDL_FALLBACK = {
    'format': 'bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'ignoreerrors': True,
    'cookiefile': COOKIES_PATH if COOKIES_AVAILABLE else None,
}

# ========== COLORS ==========
COLORS = {
    'success': 0x2d8a4e,
    'error': 0xe74c3c,
    'info': 0x3498db,
    'music': 0x9b59b6,
    'warning': 0xf39c12
}


# ========== SMART SEARCH SYSTEM ==========
class SmartSearch:
    """Universal smart search that works for ANY song with typos/misspellings"""
    
    def __init__(self):
        self.search_cache = {}
        self.noise_words = {
            'official', 'music', 'video', 'lyrics', 'audio', 'hd', '4k', '8k',
            'explicit', 'clean', 'remastered', 'live', 'studio', 'version',
            'album', 'single', 'edit', 'mix', 'radio', 'acoustic', 'demo',
            'remix', 'cover', 'instrumental', 'karaoke', 'slowed', 'reverb',
            'sped up', 'nightcore', 'bass boosted', 'extended', 'club mix'
        }
        
        self.word_map = {
            'u': 'you', 'r': 'are', '2': 'to', '4': 'for', '8': 'ate',
            'b': 'be', 'c': 'see', 'y': 'why', '&': 'and', '@': 'at',
            '#': 'number', '+': 'plus', '%': 'percent'
        }
    
    def is_url(self, text: str) -> bool:
        """Check if input is a direct URL (skip smart search)"""
        url_patterns = [
            r'^https?://',
            r'^www\.',
            r'youtube\.com/watch',
            r'youtu\.be/',
            r'soundcloud\.com/',
            r'spotify\.com/',
            r'apple\.com/music',
        ]
        for pattern in url_patterns:
            if re.search(pattern, text.lower()):
                return True
        return False
    
    def normalize_query(self, query: str) -> str:
        """Normalize search query for better matching"""
        original = query.lower().strip()
        
        # Remove punctuation
        normalized = re.sub(r'[^\w\s]', ' ', original)
        
        # Handle word substitutions
        words = normalized.split()
        mapped_words = []
        for word in words:
            mapped_words.append(self.word_map.get(word, word))
        normalized = ' '.join(mapped_words)
        
        # Remove noise words
        filtered = [w for w in normalized.split() if w not in self.noise_words]
        normalized = ' '.join(filtered) if filtered else normalized
        
        return normalized.strip()
    
    def generate_variations(self, query: str) -> List[str]:
        """Generate multiple search variations for maximum match rate"""
        variations = set()
        variations.add(query)
        
        words = query.lower().split()
        
        # Variation 1: Remove common short words
        short_words = {'a', 'an', 'the', 'of', 'to', 'for', 'in', 'on', 'at', 'by', 'with', 'without'}
        filtered = [w for w in words if w not in short_words]
        if filtered and len(' '.join(filtered)) > 3:
            variations.add(' '.join(filtered))
        
        # Variation 2: Add "song" for very short queries
        if len(words) <= 2 and len(query) < 20:
            variations.add(f"{query} song")
            variations.add(f"{query} audio")
            variations.add(f"{query} official")
        
        # Variation 3: Handle artist/song separation
        if len(words) >= 2:
            variations.add(' '.join(words))
            variations.add(f"{words[-1]} by {' '.join(words[:-1])}")
        
        # Variation 4: Remove special characters completely
        no_special = re.sub(r'[^a-zA-Z0-9\s]', '', query)
        if no_special != query and len(no_special) > 3:
            variations.add(no_special)
        
        return list(variations)[:8]
    
    def calculate_relevance(self, result_title: str, search_query: str) -> float:
        """Calculate how relevant a search result is to the query"""
        result_lower = result_title.lower()
        query_lower = search_query.lower()
        
        query_words = set(query_lower.split())
        result_words = set(result_lower.split())
        
        meaningful_query = {w for w in query_words if len(w) > 2}
        meaningful_result = {w for w in result_words if len(w) > 2}
        
        if not meaningful_query:
            return 0.5
        
        common = meaningful_query.intersection(meaningful_result)
        word_score = len(common) / len(meaningful_query)
        
        # Sequence similarity
        seq_similarity = difflib.SequenceMatcher(None, query_lower, result_lower[:len(query_lower)*2]).ratio()
        
        # Boost score for exact title matches
        title_boost = 0.2 if query_lower in result_lower else 0
        
        final_score = (word_score * 0.5) + (seq_similarity * 0.3) + title_boost
        
        return min(final_score, 1.0)
    
    async def smart_search(self, query: str, ydl) -> Optional[Dict[str, Any]]:
        """Intelligent search that finds ANY song even with typos"""
        
        cache_key = query.lower().strip()
        if cache_key in self.search_cache:
            cached = self.search_cache[cache_key]
            if cached and datetime.now().timestamp() - cached.get('timestamp', 0) < 3600:
                return cached['result']
        
        normalized = self.normalize_query(query)
        variations = self.generate_variations(normalized)
        
        best_result = None
        best_score = 0.0
        
        for variation in variations:
            try:
                search_query = f"ytsearch5:{variation}"
                info = await asyncio.to_thread(ydl.extract_info, search_query, download=False)
                
                if info and 'entries' in info:
                    for entry in info['entries']:
                        if entry and entry.get('title'):
                            title = entry['title']
                            score = self.calculate_relevance(title, query)
                            
                            if query.lower() in title.lower():
                                score += 0.15
                            
                            if score > best_score:
                                best_score = score
                                best_result = {
                                    'title': title,
                                    'id': entry['id'],
                                    'url': f"https://youtube.com/watch?v={entry['id']}",
                                    'duration': entry.get('duration'),
                                    'score': score
                                }
                                
                                if score >= 0.85:
                                    break
                    
                    if best_score >= 0.85:
                        break
                        
            except Exception as e:
                print(f"Search variation '{variation}' failed: {e}")
                continue
        
        if best_result:
            self.search_cache[cache_key] = {
                'result': best_result,
                'timestamp': datetime.now().timestamp()
            }
        
        return best_result


# ========== SEARCH RESULTS VIEW ==========
class SearchResultsView(View):
    def __init__(self, tracks: List[Dict], query: str, ctx: commands.Context, timeout: int = 30):
        super().__init__(timeout=timeout)
        self.tracks = tracks[:5]
        self.ctx = ctx
        self.selected = None
        
        options = []
        for i, track in enumerate(self.tracks):
            title = track.get('title', 'Unknown')[:50]
            duration = track.get('duration')
            dur_str = f" [{self._format_duration(duration)}]" if duration else ""
            options.append(discord.SelectOption(label=f"{i+1}. {title}{dur_str}", value=str(i)))
        
        self.select = discord.ui.Select(placeholder="Select a song", options=options)
        self.select.callback = self.select_callback
        self.add_item(self.select)
    
    @staticmethod
    def _format_duration(seconds: Optional[int]) -> str:
        if not seconds:
            return "Live"
        minutes, secs = divmod(int(seconds), 60)
        hours, minutes = divmod(minutes, 60)
        if hours > 0:
            return f"{hours}:{minutes:02d}:{secs:02d}"
        return f"{minutes}:{secs:02d}"
    
    async def select_callback(self, interaction: discord.Interaction):
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("❌ Only the command user can select.", ephemeral=True)
            return
        self.selected = self.tracks[int(self.select.values[0])]
        self.stop()
        await interaction.response.defer()
    
    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.danger)
    async def cancel(self, interaction: discord.Interaction, button: Button):
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("❌ Only the command user can cancel.", ephemeral=True)
            return
        self.selected = None
        self.stop()
        await interaction.response.send_message("✅ Search cancelled.", ephemeral=True, delete_after=5)


# ========== MUSIC CONTROLS VIEW ==========
class MusicControls(View):
    def __init__(self, ctx: commands.Context, player: 'MusicPlayer'):
        super().__init__(timeout=None)
        self.ctx = ctx
        self.player = player

    async def interaction_check(self, interaction: discord.Interaction):
        if self.player.current_requester and interaction.user.id != self.player.current_requester:
            await interaction.response.send_message("❌ Only the song requester can control playback.", ephemeral=True, delete_after=3)
            return False
        return True

    @discord.ui.button(label="⏸️", style=discord.ButtonStyle.secondary)
    async def pause_btn(self, interaction: discord.Interaction, button: Button):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.pause()
            await interaction.response.send_message("⏸️ Paused", ephemeral=True, delete_after=2)

    @discord.ui.button(label="▶️", style=discord.ButtonStyle.success)
    async def resume_btn(self, interaction: discord.Interaction, button: Button):
        if self.player.voice_client and self.player.voice_client.is_paused():
            self.player.voice_client.resume()
            await interaction.response.send_message("▶️ Resumed", ephemeral=True, delete_after=2)

    @discord.ui.button(label="⏭️", style=discord.ButtonStyle.secondary)
    async def skip_btn(self, interaction: discord.Interaction, button: Button):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.stop()
            await interaction.response.send_message("⏭️ Skipped", ephemeral=True, delete_after=2)

    @discord.ui.button(label="⏹️", style=discord.ButtonStyle.danger)
    async def stop_btn(self, interaction: discord.Interaction, button: Button):
        if self.player.voice_client:
            self.player.queue.clear()
            self.player.voice_client.stop()
            await self.player.voice_client.disconnect()
            self.player.ctx.bot.loop.create_task(self.player.cleanup())
            await interaction.response.send_message("⏹️ Stopped and disconnected", ephemeral=True, delete_after=3)

    @discord.ui.button(label="🔄", style=discord.ButtonStyle.secondary)
    async def loop_btn(self, interaction: discord.Interaction, button: Button):
        self.player.loop = not self.player.loop
        status = "ON" if self.player.loop else "OFF"
        await interaction.response.send_message(f"🔄 Loop {status}", ephemeral=True, delete_after=2)

    @discord.ui.button(label="📋", style=discord.ButtonStyle.secondary)
    async def queue_btn(self, interaction: discord.Interaction, button: Button):
        if not self.player.queue:
            await interaction.response.send_message("📋 Queue is empty.", ephemeral=True, delete_after=3)
            return
        
        queue_list = []
        for i, (title, _, requester) in enumerate(self.player.queue[:10], 1):
            queue_list.append(f"`{i}.` {title[:50]} - {requester}")
        
        if len(self.player.queue) > 10:
            queue_list.append(f"`...` + {len(self.player.queue) - 10} more")
        
        embed = discord.Embed(
            title=f"📋 Queue | {len(self.player.queue)} songs",
            description="\n".join(queue_list),
            color=COLORS['info']
        )
        await interaction.response.send_message(embed=embed, ephemeral=True, delete_after=20)

    @discord.ui.button(label="🔊", style=discord.ButtonStyle.secondary)
    async def volume_up_btn(self, interaction: discord.Interaction, button: Button):
        if self.player.voice_client and self.player.voice_client.source:
            current = self.player.voice_client.source.volume
            new_vol = min(1.0, current + 0.1)
            self.player.voice_client.source.volume = new_vol
            await interaction.response.send_message(f"🔊 Volume: {int(new_vol * 100)}%", ephemeral=True, delete_after=2)

    @discord.ui.button(label="🔉", style=discord.ButtonStyle.secondary)
    async def volume_down_btn(self, interaction: discord.Interaction, button: Button):
        if self.player.voice_client and self.player.voice_client.source:
            current = self.player.voice_client.source.volume
            new_vol = max(0.0, current - 0.1)
            self.player.voice_client.source.volume = new_vol
            await interaction.response.send_message(f"🔉 Volume: {int(new_vol * 100)}%", ephemeral=True, delete_after=2)


# ========== MUSIC PLAYER ==========
class MusicPlayer:
    def __init__(self, ctx: commands.Context, voice_client: discord.VoiceClient):
        self.ctx = ctx
        self.voice_client = voice_client
        self.queue: deque = deque()
        self.current: Optional[Tuple[str, str, str]] = None
        self.current_requester: Optional[int] = None
        self.is_playing = False
        self.loop = False
        self.now_playing_message: Optional[discord.Message] = None

    async def cleanup(self):
        """Clean up player references"""
        if self.ctx.guild.id in self.ctx.bot.get_cog('Music').players:
            del self.ctx.bot.get_cog('Music').players[self.ctx.guild.id]

    async def play_next(self):
        """Play the next song in queue"""
        if self.loop and self.current:
            title, url, requester = self.current
            await self.play_song(url, title, requester)
            return
        
        if self.queue:
            title, url, requester = self.queue.popleft()
            self.current = (title, url, requester)
            self.current_requester = requester
            self.is_playing = True
            await self.play_song(url, title, requester)
        else:
            self.current = None
            self.current_requester = None
            self.is_playing = False
            
            # Clean up after 60 seconds of inactivity
            await asyncio.sleep(60)
            if not self.is_playing and not self.queue:
                await self.cleanup()

    async def play_song(self, url: str, title: str, requester: str):
        """Play a single song"""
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
                title="▶️ Now Playing",
                description=f"**{title}**",
                color=COLORS['success'],
                timestamp=datetime.utcnow()
            )
            embed.set_footer(text=f"Requested by {requester}")
            
            view = MusicControls(self.ctx, self)
            
            if self.now_playing_message:
                try:
                    await self.now_playing_message.edit(embed=embed, view=view)
                except:
                    self.now_playing_message = await self.ctx.send(embed=embed, view=view)
            else:
                self.now_playing_message = await self.ctx.send(embed=embed, view=view)
            
        except Exception as e:
            print(f"Playback error: {e}")
            await self.ctx.send(f"❌ Error playing: {str(e)[:100]}")
            await self.play_next()

    def add_to_queue(self, title: str, url: str, requester: str) -> int:
        """Add a song to queue and return position"""
        self.queue.append((title, url, requester))
        return len(self.queue)

    def clear_queue(self):
        """Clear all songs from queue"""
        self.queue.clear()

    def shuffle_queue(self):
        """Shuffle the queue"""
        queue_list = list(self.queue)
        random.shuffle(queue_list)
        self.queue = deque(queue_list)

    def remove_from_queue(self, index: int) -> Optional[Tuple[str, str, str]]:
        """Remove a song from queue by index"""
        if 0 <= index < len(self.queue):
            removed = list(self.queue)[index]
            self.queue = deque(list(self.queue)[:index] + list(self.queue)[index+1:])
            return removed
        return None


# ========== MAIN MUSIC COG ==========
class Music(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.players: Dict[int, MusicPlayer] = {}
        self.smart_search = SmartSearch()
        print(f"[ MUSIC ] ✅ Loaded with Smart Search")
        print(f"[ MUSIC ] 📦 yt-dlp version: {youtube_dl.version.__version__}")
        print(f"[ MUSIC ] 🍪 Cookies: {'✅' if COOKIES_AVAILABLE else '❌'}")

    def _get_best_audio_url(self, info: Dict) -> Optional[str]:
        """Extract best audio URL from info dict with fallbacks"""
        # Direct url if present
        if 'url' in info:
            return info['url']
        
        # Prefer formats with audio only and good codec
        if 'formats' in info:
            # Priority order: m4a (best), webm (good), any audio
            for f in info['formats']:
                if f.get('acodec') != 'none' and f.get('vcodec') == 'none':
                    if f.get('ext') == 'm4a':
                        return f['url']
            for f in info['formats']:
                if f.get('acodec') != 'none' and f.get('vcodec') == 'none':
                    return f['url']
            # Last resort: any format with audio
            for f in info['formats']:
                if f.get('acodec') != 'none':
                    return f['url']
        
        return None

    def _format_duration(self, seconds: Optional[int]) -> str:
        """Format duration in mm:ss or hh:mm:ss"""
        if not seconds:
            return "Live"
        minutes, secs = divmod(int(seconds), 60)
        hours, minutes = divmod(minutes, 60)
        if hours > 0:
            return f"{hours}:{minutes:02d}:{secs:02d}"
        return f"{minutes}:{secs:02d}"

    # ========== EXTRACTION METHODS ==========
    
    async def extract_direct_url(self, query: str) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
        """Extract audio from direct URL (YouTube or SoundCloud)"""
        
        if re.match(r'^https?://(www\.)?(youtube\.com|youtu\.be)', query):
            try:
                with youtube_dl.YoutubeDL(YDL_YOUTUBE) as ydl:
                    info = await asyncio.to_thread(ydl.extract_info, query, download=False)
                    if info:
                        title = info.get('title', 'Unknown')
                        url = self._get_best_audio_url(info)
                        duration = self._format_duration(info.get('duration'))
                        if url:
                            return title, url, 'youtube', duration
            except Exception as e:
                print(f"YouTube direct URL error: {e}")
        
        elif 'soundcloud.com' in query and '/search' not in query and '?q=' not in query:
            try:
                with youtube_dl.YoutubeDL(YDL_SOUNDCLOUD) as ydl:
                    info = await asyncio.to_thread(ydl.extract_info, query, download=False)
                    if info:
                        title = info.get('title', 'Unknown')
                        url = self._get_best_audio_url(info)
                        duration = self._format_duration(info.get('duration'))
                        if url:
                            return title, url, 'soundcloud', duration
            except Exception as e:
                print(f"SoundCloud direct URL error: {e}")
        
        return None, None, None, None

    async def search_youtube_smart(self, query: str) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
        """Smart search for ANY song - handles typos, misspellings, variations"""
        
        if self.smart_search.is_url(query):
            return None, None, None, None
        
        try:
            with youtube_dl.YoutubeDL(YDL_YOUTUBE) as ydl:
                result = await self.smart_search.smart_search(query, ydl)
                
                if result and result.get('url'):
                    info = await asyncio.to_thread(ydl.extract_info, result['url'], download=False)
                    if info:
                        title = info.get('title', result['title'])
                        url = self._get_best_audio_url(info)
                        duration = self._format_duration(info.get('duration'))
                        if url:
                            print(f"[ MUSIC ] Smart search found: {title} (score: {result.get('score', 0):.2f})")
                            return title, url, 'youtube', duration
        except Exception as e:
            print(f"Smart search error: {e}")
        
        return None, None, None, None

    async def search_youtube_fallback(self, query: str) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
        """Fallback search using multiple strategies"""
        
        strategies = [query, f"{query} song", f"{query} audio", f"{query} official"]
        
        for strategy in strategies[:3]:
            try:
                with youtube_dl.YoutubeDL(YDL_FALLBACK) as ydl:
                    search_query = f"ytsearch1:{strategy}"
                    info = await asyncio.to_thread(ydl.extract_info, search_query, download=False)
                    if info and 'entries' in info and info['entries']:
                        entry = info['entries'][0]
                        video_url = f"https://youtube.com/watch?v={entry['id']}"
                        full_info = await asyncio.to_thread(ydl.extract_info, video_url, download=False)
                        if full_info:
                            title = full_info.get('title', 'Unknown')
                            url = self._get_best_audio_url(full_info)
                            duration = self._format_duration(full_info.get('duration'))
                            if url:
                                return title, url, 'youtube', duration
            except Exception as e:
                print(f"Fallback strategy '{strategy}' failed: {e}")
                continue
        
        return None, None, None, None

    async def search_youtube_multiple(self, query: str) -> List[Dict]:
        """Search YouTube and return multiple results for selection"""
        results = []
        
        if self.smart_search.is_url(query):
            return results
        
        try:
            with youtube_dl.YoutubeDL(YDL_YOUTUBE) as ydl:
                search_query = f"ytsearch5:{query}"
                info = await asyncio.to_thread(ydl.extract_info, search_query, download=False)
                if info and 'entries' in info:
                    for entry in info['entries']:
                        if entry:
                            results.append({
                                'title': entry.get('title', 'Unknown')[:60],
                                'url': f"https://youtube.com/watch?v={entry['id']}",
                                'duration': entry.get('duration'),
                                'platform': 'youtube'
                            })
        except Exception as e:
            print(f"Multiple search error: {e}")
        
        return results

    async def get_audio(self, query: str) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
        """Universal audio getter - handles URLs AND search terms intelligently"""
        
        # STEP 1: Direct URL
        title, url, platform, duration = await self.extract_direct_url(query)
        if title and url:
            print(f"[ MUSIC ] Direct URL: {title}")
            return title, url, platform, duration
        
        # STEP 2: Smart search
        title, url, platform, duration = await self.search_youtube_smart(query)
        if title and url:
            return title, url, platform, duration
        
        # STEP 3: Fallback search
        title, url, platform, duration = await self.search_youtube_fallback(query)
        if title and url:
            print(f"[ MUSIC ] Fallback found: {title}")
            return title, url, platform, duration
        
        return None, None, None, None

    async def search_with_interaction(self, ctx: commands.Context, query: str) -> Optional[Dict]:
        """Interactive search with dropdown selection"""
        results = await self.search_youtube_multiple(query)
        
        if not results:
            return None
        
        view = SearchResultsView(results, query, ctx, timeout=30)
        embed = discord.Embed(
            title="🔍 Search Results",
            description=f"Select a song for: **{query[:50]}**",
            color=COLORS['info']
        )
        
        await ctx.send(embed=embed, view=view)
        await view.wait()
        
        return view.selected

    def get_player(self, guild_id: int) -> Optional[MusicPlayer]:
        """Get or create player for guild"""
        return self.players.get(guild_id)

    # ========== COMMANDS ==========

    @commands.hybrid_command(name="play", aliases=["p"])
    async def play(self, ctx: commands.Context, *, query: str = None):
        """Play music - smart search works for ANY song or URL"""
        
        if not query:
            embed = discord.Embed(
                title="🎵 Play Music",
                description="```\n,,play <song name> - Smart search plays any song\n,,play <URL> - Play from YouTube/SoundCloud link\n\nExamples:\n,,play deftones sextape\n,,play https://youtu.be/f0pdwd0miqs\n\nCommands:\n,,stop - Stop music\n,,skip - Skip song\n,,queue - Show queue\n,,pause - Pause\n,,resume - Resume\n,,loop - Toggle loop\n,,volume - Set volume 0-100\n,,shuffle - Shuffle queue\n,,clr - Clear queue\n,,remove <pos> - Remove song by position\n```",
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
        
        searching = await ctx.send("🔍 Smart searching...")
        
        title, url, platform, duration = await self.get_audio(query)
        
        if not title or not url:
            selected = await self.search_with_interaction(ctx, query)
            if selected:
                title = selected['title']
                url = selected['url']
                platform = selected.get('platform', 'youtube')
                duration = selected.get('duration')
        
        if not title or not url:
            embed = discord.Embed(
                title="❌ Could Not Find Song",
                description=f"No results found for **{query}**\n\nTry:\n• Using a direct YouTube URL\n• Checking the spelling\n• Using different keywords",
                color=COLORS['error']
            )
            await searching.edit(content=None, embed=embed)
            return
        
        player = self.players.get(ctx.guild.id)
        if not player:
            player = MusicPlayer(ctx, voice_client)
            self.players[ctx.guild.id] = player
        
        position = player.add_to_queue(title, url, ctx.author.display_name)
        
        platform_emoji = "🎵" if platform == 'soundcloud' else "▶️"
        duration_str = f" [{duration}]" if duration else ""
        
        if not voice_client.is_playing():
            await player.play_next()
            await searching.edit(content=f"{platform_emoji} Now playing: **{title}**{duration_str}")
        else:
            await searching.edit(content=f"📋 Added to queue: **{title}**{duration_str} (Position: {position})")

    @commands.hybrid_command(name="playyt", aliases=["pyt"])
    async def play_youtube(self, ctx: commands.Context, *, query: str = None):
        """Force search on YouTube - smart search works for ANY song"""
        await self.play(ctx, query=query)

    @commands.hybrid_command(name="playsc", aliases=["psc"])
    async def play_soundcloud(self, ctx: commands.Context, *, query: str = None):
        """Play SoundCloud (direct track URLs only)"""
        
        if not query:
            return await ctx.send("Usage: `,,playsc <direct SoundCloud track URL>`\nExample: `,,playsc https://soundcloud.com/artist/track-name`", ephemeral=True)
        
        if 'soundcloud.com/search' in query.lower() or '?q=' in query.lower() or not query.startswith('https://'):
            return await ctx.send("❌ SoundCloud search is broken. Use a direct track URL or try: `,,play " + query + "`", ephemeral=True)
        
        if not ctx.author.voice:
            await ctx.send("❌ Join a voice channel first.", ephemeral=True, delete_after=5)
            return
        
        voice_client = ctx.voice_client
        if not voice_client:
            voice_client = await ctx.author.voice.channel.connect()
        
        searching = await ctx.send("🎵 Processing SoundCloud URL...")
        
        title, url, platform, duration = await self.extract_direct_url(query)
        
        if not title or not url:
            await searching.edit(content=f"❌ Could not play SoundCloud track.\n\nTry using YouTube: `,,play {query}`")
            return
        
        player = self.players.get(ctx.guild.id)
        if not player:
            player = MusicPlayer(ctx, voice_client)
            self.players[ctx.guild.id] = player
        
        position = player.add_to_queue(title, url, ctx.author.display_name)
        duration_str = f" [{duration}]" if duration else ""
        
        if not voice_client.is_playing():
            await player.play_next()
            await searching.edit(content=f"🎵 Now playing: **{title}**{duration_str}")
        else:
            await searching.edit(content=f"📋 Added to queue: **{title}**{duration_str} (Position: {position})")

    @commands.hybrid_command(name="stop")
    async def stop(self, ctx: commands.Context):
        """Stop music and clear queue"""
        if ctx.voice_client:
            if ctx.guild.id in self.players:
                self.players[ctx.guild.id].clear_queue()
                del self.players[ctx.guild.id]
            await ctx.voice_client.disconnect()
            await ctx.send("⏹️ Stopped and disconnected")

    @commands.hybrid_command(name="pause")
    async def pause(self, ctx: commands.Context):
        """Pause current song"""
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.pause()
            await ctx.send("⏸️ Paused")

    @commands.hybrid_command(name="resume")
    async def resume(self, ctx: commands.Context):
        """Resume paused song"""
        if ctx.voice_client and ctx.voice_client.is_paused():
            ctx.voice_client.resume()
            await ctx.send("▶️ Resumed")

    @commands.hybrid_command(name="skip")
    async def skip(self, ctx: commands.Context):
        """Skip current song"""
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.stop()
            await ctx.send("⏭️ Skipped")

    @commands.hybrid_command(name="queue", aliases=["q"])
    async def queue(self, ctx: commands.Context):
        """Show current music queue"""
        player = self.get_player(ctx.guild.id)
        if not player or not player.queue:
            await ctx.send("📋 Queue is empty", ephemeral=True)
            return
        
        queue_list = []
        for i, (title, _, requester) in enumerate(player.queue[:10], 1):
            queue_list.append(f"`{i}.` {title[:50]} - {requester}")
        
        if len(player.queue) > 10:
            queue_list.append(f"`...` + {len(player.queue) - 10} more songs")
        
        embed = discord.Embed(
            title=f"📋 Music Queue | {len(player.queue)} songs",
            description="\n".join(queue_list),
            color=COLORS['info']
        )
        
        if player.current:
            current_title, _, current_req = player.current
            embed.add_field(
                name="▶️ Currently Playing",
                value=f"**{current_title[:60]}**\nRequested by: {current_req}",
                inline=False
            )
        
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="np")
    async def now_playing(self, ctx: commands.Context):
        """Show currently playing song"""
        player = self.get_player(ctx.guild.id)
        if not player or not player.current:
            await ctx.send("🎵 Nothing playing", ephemeral=True)
            return
        
        title, _, requester = player.current
        embed = discord.Embed(
            title="▶️ Now Playing",
            description=f"**{title}**\nRequested by: {requester}",
            color=COLORS['success'],
            timestamp=datetime.utcnow()
        )
        await ctx.send(embed=embed)

    @commands.hybrid_command(name="loop")
    async def loop(self, ctx: commands.Context):
        """Toggle loop mode for current song"""
        player = self.get_player(ctx.guild.id)
        if not player or not player.current:
            await ctx.send("🎵 Nothing playing", ephemeral=True)
            return
        
        player.loop = not player.loop
        status = "ON" if player.loop else "OFF"
        await ctx.send(f"🔄 Loop {status}")

    @commands.hybrid_command(name="volume", aliases=["vol"])
    async def volume(self, ctx: commands.Context, level: int = None):
        """Set volume (0-100)"""
        if not ctx.voice_client or not ctx.voice_client.source:
            await ctx.send("🎵 Nothing playing", ephemeral=True)
            return
        
        if level is None:
            current = int(ctx.voice_client.source.volume * 100)
            await ctx.send(f"🔊 Volume: {current}%", ephemeral=True)
            return
        
        if level < 0 or level > 100:
            await ctx.send("❌ Volume must be between 0 and 100", ephemeral=True)
            return
        
        ctx.voice_client.source.volume = level / 100
        await ctx.send(f"🔊 Volume set to {level}%")

    @commands.hybrid_command(name="shuffle")
    async def shuffle(self, ctx: commands.Context):
        """Shuffle the queue"""
        player = self.get_player(ctx.guild.id)
        if not player or len(player.queue) < 2:
            await ctx.send("❌ Need at least 2 songs in queue to shuffle", ephemeral=True)
            return
        
        player.shuffle_queue()
        await ctx.send("🔀 Queue shuffled")

    @commands.hybrid_command(name="clr")
    async def clear_queue(self, ctx: commands.Context):
        """Clear the entire queue"""
        player = self.get_player(ctx.guild.id)
        if not player or not player.queue:
            await ctx.send("📋 Queue is already empty", ephemeral=True)
            return
        
        count = len(player.queue)
        player.clear_queue()
        await ctx.send(f"🗑️ Cleared {count} songs from queue")

    @commands.hybrid_command(name="remove", aliases=["rm"])
    async def remove(self, ctx: commands.Context, position: int):
        """Remove a song from queue by position"""
        player = self.get_player(ctx.guild.id)
        if not player or not player.queue:
            await ctx.send("📋 Queue is empty", ephemeral=True)
            return
        
        if position < 1 or position > len(player.queue):
            await ctx.send(f"❌ Invalid position. Queue has {len(player.queue)} songs.", ephemeral=True)
            return
        
        removed = player.remove_from_queue(position - 1)
        if removed:
            title = removed[0][:50]
            await ctx.send(f"🗑️ Removed: **{title}**")


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    await bot.add_cog(Music(bot))
    print("✅ Music cog loaded")