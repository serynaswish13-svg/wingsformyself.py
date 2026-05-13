import discord
from discord.ext import commands
from discord.ui import View, Button
from config import Colors
from datetime import datetime
import asyncio
import re
import yt_dlp as youtube_dl

# Updated FFmpeg options
FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
    'options': '-vn -bufsize 64k'
}

# Updated yt-dlp options with better extraction
YDL_OPTIONS = {
    'format': 'bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'default_search': 'ytsearch',
    'ignoreerrors': True,
    'extract_flat': False,
    'source_address': '0.0.0.0',
    'geo_bypass': True,
    'no_check_certificate': True,
}


class MusicControls(View):
    def __init__(self, ctx, player):
        super().__init__(timeout=60)
        self.ctx = ctx
        self.player = player

    async def interaction_check(self, interaction):
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("Only the song requester can control playback.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="⏸️", style=discord.ButtonStyle.secondary)
    async def pause_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.pause()
            await interaction.response.send_message("⏸️ Paused.", ephemeral=True)

    @discord.ui.button(label="▶️", style=discord.ButtonStyle.success)
    async def resume_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_paused():
            self.player.voice_client.resume()
            await interaction.response.send_message("▶️ Resumed.", ephemeral=True)

    @discord.ui.button(label="⏭️", style=discord.ButtonStyle.secondary)
    async def skip_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.stop()
            await interaction.response.send_message("⏭️ Skipped.", ephemeral=True)

    @discord.ui.button(label="⏹️", style=discord.ButtonStyle.danger)
    async def stop_btn(self, interaction, button):
        if self.player.voice_client:
            self.player.queue.clear()
            self.player.voice_client.stop()
            await self.player.voice_client.disconnect()
            await interaction.response.send_message("⏹️ Stopped.", ephemeral=True)


class MusicPlayer:
    def __init__(self, ctx, voice_client):
        self.ctx = ctx
        self.voice_client = voice_client
        self.queue = []
        self.current = None
        self.is_playing = False

    async def play_next(self):
        if hasattr(self, 'loop') and self.loop and self.current:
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
            self.is_playing = False
            asyncio.run_coroutine_threadsafe(self.play_next(), self.ctx.bot.loop)

        try:
            # Use FFmpegPCMAudio directly (more reliable)
            source = discord.FFmpegPCMAudio(
                url,
                before_options=FFMPEG_OPTIONS['before_options'],
                options=FFMPEG_OPTIONS['options']
            )
            
            # Apply volume if available
            if hasattr(source, 'volume'):
                source.volume = 0.5
            
            self.voice_client.play(source, after=after_playing)
            
            embed = discord.Embed(
                title="🎵 Now Playing",
                description=f"**{title}**",
                color=0x2d8a4e,
                timestamp=datetime.utcnow()
            )
            embed.set_footer(text=f"Requested by {requester}")
            
            view = MusicControls(self.ctx, self)
            await self.ctx.send(embed=embed, view=view)
            
        except Exception as e:
            print(f"Playback error: {e}")
            await self.ctx.send(f"❌ Error playing: {str(e)[:200]}")
            await self.play_next()


class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players = {}

    async def get_audio(self, query):
        """Extract audio URL from YouTube search or URL"""
        with youtube_dl.YoutubeDL(YDL_OPTIONS) as ydl:
            try:
                # Handle URLs directly
                if re.match(r'^https?://(www\.)?(youtube\.com|youtu\.be|soundcloud\.com)', query):
                    info = ydl.extract_info(query, download=False)
                    if not info:
                        return None, None
                else:
                    # Search YouTube
                    search_query = f"ytsearch:{query}"
                    info = ydl.extract_info(search_query, download=False)
                    if info and 'entries' in info and info['entries']:
                        info = info['entries'][0]
                    else:
                        return None, None
                
                title = info.get('title', 'Unknown')
                
                # Get the best audio URL
                url = None
                
                # Try to get direct URL first
                if 'url' in info:
                    url = info['url']
                # Then try formats
                elif 'formats' in info:
                    # Priority: best audio-only format
                    for f in info['formats']:
                        if f.get('acodec') != 'none' and f.get('vcodec') == 'none':
                            url = f['url']
                            break
                    # Fallback: best audio quality
                    if not url:
                        for f in info['formats']:
                            if f.get('acodec') != 'none':
                                if not url or f.get('abr', 0) > best_abr:
                                    url = f['url']
                                    best_abr = f.get('abr', 0)
                
                # Last resort: try web page URL
                if not url and 'webpage_url' in info:
                    url = info['webpage_url']
                
                if not url:
                    print(f"No URL found for: {title}")
                    return None, None
                
                print(f"Found: {title} - {url[:100]}...")
                return title, url
                
            except Exception as e:
                print(f"Extract error: {e}")
                return None, None

    @commands.command(name="play", aliases=["p"])
    async def play(self, ctx, *, query: str = None):
        """Play a song - ,,play Never Gonna Give You Up"""
        
        # Show help if no query
        if not query:
            embed = discord.Embed(
                title="🎵 How to play music",
                description="```\n,,play <song name> - Play from YouTube\n,,play <URL>        - Play from link\n\nExamples:\n,,play Never Gonna Give You Up\n,,play https://youtube.com/watch?v=dQw4w9WgXcQ\n```",
                color=0x2d8a4e
            )
            return await ctx.send(embed=embed, ephemeral=True)
        
        # Check voice channel
        if not ctx.author.voice:
            return await ctx.send("❌ You need to be in a voice channel first!", ephemeral=True)
        
        voice_channel = ctx.author.voice.channel
        voice_client = ctx.voice_client
        
        # Connect to voice channel
        if not voice_client:
            try:
                voice_client = await voice_channel.connect()
                await ctx.send(f"✅ Joined {voice_channel.mention}")
            except Exception as e:
                return await ctx.send(f"❌ Failed to join voice channel: {str(e)[:100]}")
        
        # Check same channel
        if ctx.author.voice.channel != voice_client.channel:
            return await ctx.send("❌ You're not in the same voice channel as the bot!", ephemeral=True)
        
        # Send searching message
        searching = await ctx.send("🔍 Searching for audio...")
        
        # Get audio
        title, url = await self.get_audio(query)
        
        if not title or not url:
            await searching.edit(content=f"❌ No results found for: **{query}**\nTry using a YouTube URL instead.")
            return
        
        # Get or create player
        player = self.players.get(ctx.guild.id)
        if not player:
            player = MusicPlayer(ctx, voice_client)
            self.players[ctx.guild.id] = player
        
        # Add to queue
        player.queue.append((title, url, ctx.author.display_name))
        
        # Start playing if not already
        if not voice_client.is_playing():
            await player.play_next()
            await searching.edit(content=f"🎵 Now playing: **{title}**")
        else:
            await searching.edit(content=f"📋 Added to queue: **{title}** (Position: {len(player.queue)})")

    @commands.command(name="stop")
    async def stop(self, ctx):
        """Stop music and leave voice channel"""
        if not ctx.voice_client:
            return await ctx.send("❌ Not in a voice channel.", ephemeral=True)
        
        if ctx.guild.id in self.players:
            self.players[ctx.guild.id].queue.clear()
            del self.players[ctx.guild.id]
        
        await ctx.voice_client.disconnect()
        await ctx.send("⏹️ Stopped and left voice channel.")

    @commands.command(name="pause")
    async def pause(self, ctx):
        """Pause the current song"""
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.pause()
            await ctx.send("⏸️ Paused.")

    @commands.command(name="resume")
    async def resume(self, ctx):
        """Resume the paused song"""
        if ctx.voice_client and ctx.voice_client.is_paused():
            ctx.voice_client.resume()
            await ctx.send("▶️ Resumed.")

    @commands.command(name="skip")
    async def skip(self, ctx):
        """Skip the current song"""
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.stop()
            await ctx.send("⏭️ Skipped.")

    @commands.command(name="queue", aliases=["q"])
    async def queue(self, ctx):
        """Show the music queue"""
        player = self.players.get(ctx.guild.id)
        if not player or not player.queue:
            return await ctx.send("📋 Queue is empty.", ephemeral=True)
        
        queue_list = [f"{i+1}. {title[:50]}" for i, (title, _, _) in enumerate(player.queue[:10])]
        if len(player.queue) > 10:
            queue_list.append(f"... and {len(player.queue) - 10} more")
        
        embed = discord.Embed(
            title="📋 Music Queue",
            description="\n".join(queue_list),
            color=0x2d8a4e
        )
        await ctx.send(embed=embed)

    @commands.command(name="np", aliases=["nowplaying"])
    async def np(self, ctx):
        """Show the currently playing song"""
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            return await ctx.send("❌ Nothing playing.", ephemeral=True)
        
        title, _, requester = player.current
        embed = discord.Embed(
            title="🎵 Now Playing",
            description=f"**{title}**\nRequested by: {requester}",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        view = MusicControls(ctx, player)
        await ctx.send(embed=embed, view=view)

    @commands.command(name="loop")
    async def loop(self, ctx):
        """Toggle loop for the current song"""
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            return await ctx.send("❌ Nothing playing.", ephemeral=True)
        
        player.loop = not getattr(player, 'loop', False)
        await ctx.send(f"🔁 Loop {'enabled' if player.loop else 'disabled'}")

    @commands.command(name="volume", aliases=["vol"])
    async def volume(self, ctx, level: int = None):
        """Set volume (0-100)"""
        if not ctx.voice_client or not ctx.voice_client.source:
            return await ctx.send("❌ Nothing playing.", ephemeral=True)
        
        if level is None:
            current = int(ctx.voice_client.source.volume * 100)
            return await ctx.send(f"🔊 Current volume: **{current}%**")
        
        if level < 0 or level > 100:
            return await ctx.send("❌ Volume must be between 0 and 100.", ephemeral=True)
        
        ctx.voice_client.source.volume = level / 100
        await ctx.send(f"🔊 Volume set to **{level}%**")


async def setup(bot):
    await bot.add_cog(Music(bot))