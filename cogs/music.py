import discord
from discord.ext import commands
from discord.ui import View, Button
from datetime import datetime
import asyncio
import re
import yt_dlp as youtube_dl

# FFmpeg options - silent
FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -loglevel quiet',
    'options': '-vn -bufsize 64k -loglevel quiet'
}

# yt-dlp options - supports YouTube & SoundCloud
YDL_OPTIONS = {
    'format': 'bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'default_search': 'ytsearch',
    'ignoreerrors': True,
    'source_address': '0.0.0.0',
    'geo_bypass': True,
    'extract_flat': False,
    'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
}


class MusicControls(View):
    """Persistent music controls"""
    def __init__(self, ctx, player):
        super().__init__(timeout=None)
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
            await interaction.response.defer()

    @discord.ui.button(label="▶️", style=discord.ButtonStyle.success)
    async def resume_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_paused():
            self.player.voice_client.resume()
            await interaction.response.defer()

    @discord.ui.button(label="⏭️", style=discord.ButtonStyle.secondary)
    async def skip_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.stop()
            await interaction.response.defer()

    @discord.ui.button(label="⏹️", style=discord.ButtonStyle.danger)
    async def stop_btn(self, interaction, button):
        if self.player.voice_client:
            self.player.queue.clear()
            self.player.voice_client.stop()
            await self.player.voice_client.disconnect()
            await interaction.response.defer()

    @discord.ui.button(label="🔊", style=discord.ButtonStyle.secondary)
    async def volume_up_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.source:
            current = self.player.voice_client.source.volume
            new_vol = min(1.0, current + 0.1)
            self.player.voice_client.source.volume = new_vol
            await interaction.response.defer()

    @discord.ui.button(label="🔉", style=discord.ButtonStyle.secondary)
    async def volume_down_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.source:
            current = self.player.voice_client.source.volume
            new_vol = max(0.0, current - 0.1)
            self.player.voice_client.source.volume = new_vol
            await interaction.response.defer()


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
                title="🎵 Now Playing",
                description=f"**{title}**",
                color=0x2d8a4e
            )
            embed.set_footer(text=f"Requested by {requester}")
            
            view = MusicControls(self.ctx, self)
            
            if self.now_playing_message:
                await self.now_playing_message.edit(embed=embed, view=view)
            else:
                self.now_playing_message = await self.ctx.send(embed=embed, view=view)
            
        except Exception as e:
            print(f"Playback error: {e}")
            await self.play_next()


class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players = {}

    async def get_audio(self, query):
        """Extract audio from YouTube or SoundCloud"""
        with youtube_dl.YoutubeDL(YDL_OPTIONS) as ydl:
            try:
                # Check if it's a URL (YouTube, SoundCloud, or direct)
                if re.match(r'^https?://', query):
                    info = ydl.extract_info(query, download=False)
                else:
                    # Search YouTube
                    info = ydl.extract_info(f"ytsearch:{query}", download=False)
                    if info and 'entries' in info and info['entries']:
                        info = info['entries'][0]
                    else:
                        return None, None
                
                title = info.get('title', 'Unknown')
                url = info.get('url')
                
                if not url and 'formats' in info:
                    for f in info['formats']:
                        if f.get('acodec') != 'none':
                            url = f['url']
                            break
                
                return title, url
            except Exception as e:
                print(f"Extract error: {e}")
                return None, None

    @commands.command(name="play", aliases=["p"])
    async def play(self, ctx, *, query: str = None):
        """Play music from YouTube or SoundCloud"""
        
        if not query:
            return
        
        if not ctx.author.voice:
            return
        
        voice_client = ctx.voice_client
        if not voice_client:
            voice_client = await ctx.author.voice.channel.connect()
        
        if ctx.author.voice.channel != voice_client.channel:
            return
        
        title, url = await self.get_audio(query)
        
        if not title:
            return
        
        player = self.players.get(ctx.guild.id)
        if not player:
            player = MusicPlayer(ctx, voice_client)
            self.players[ctx.guild.id] = player
        
        player.queue.append((title, url, ctx.author.display_name))
        
        if not voice_client.is_playing():
            await player.play_next()

    @commands.command(name="stop")
    async def stop(self, ctx):
        if ctx.voice_client:
            if ctx.guild.id in self.players:
                self.players[ctx.guild.id].queue.clear()
                del self.players[ctx.guild.id]
            await ctx.voice_client.disconnect()

    @commands.command(name="pause")
    async def pause(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.pause()

    @commands.command(name="resume")
    async def resume(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_paused():
            ctx.voice_client.resume()

    @commands.command(name="skip")
    async def skip(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.stop()

    @commands.command(name="loop")
    async def loop(self, ctx):
        player = self.players.get(ctx.guild.id)
        if not player:
            return
        player.loop = not player.loop

    @commands.command(name="volume", aliases=["vol"])
    async def volume(self, ctx, level: int = None):
        if not ctx.voice_client or not ctx.voice_client.source:
            return
        
        if level is None:
            current = int(ctx.voice_client.source.volume * 100)
            await ctx.send(f"🔊 Volume: **{current}%**", ephemeral=True, delete_after=3)
            return
        
        if level < 0 or level > 100:
            return
        
        ctx.voice_client.source.volume = level / 100
        await ctx.send(f"🔊 Volume set to **{level}%**", ephemeral=True, delete_after=3)

    @commands.command(name="np", aliases=["nowplaying"])
    async def now_playing(self, ctx):
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            return
        
        title, _, requester = player.current
        embed = discord.Embed(
            title="🎵 Now Playing",
            description=f"**{title}**\nRequested by: {requester}",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True, delete_after=10)


async def setup(bot):
    await bot.add_cog(Music(bot))