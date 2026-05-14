import discord
from discord.ext import commands
from discord.ui import View, Button
from datetime import datetime
import asyncio
import re
import yt_dlp as youtube_dl
import os

# FFmpeg options - silent
FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -loglevel quiet',
    'options': '-vn -bufsize 64k -loglevel quiet'
}

# Updated yt-dlp options with multiple fallbacks
YDL_OPTIONS = {
    'format': 'bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'default_search': 'ytsearch',
    'ignoreerrors': True,
    'source_address': '0.0.0.0',
    'geo_bypass': True,
    'extractor_args': {
        'youtube': {
            'player_client': ['android', 'ios', 'web_safari', 'tv'],
            'skip': ['hls', 'dash'],
        }
    },
    'user_agent': 'Mozilla/5.0 (Linux; Android 13; SM-G981B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Mobile Safari/537.36'
}


class MusicControls(View):
    """Persistent music controls - symbols only, no emojis"""
    def __init__(self, ctx, player):
        super().__init__(timeout=None)
        self.ctx = ctx
        self.player = player
        self.message = None

    async def interaction_check(self, interaction):
        if interaction.user != self.ctx.author:
            await interaction.response.send_message("[!] Only the song requester can control playback.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="[ II ]", style=discord.ButtonStyle.secondary)
    async def pause_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.pause()
            await interaction.response.defer()
            await interaction.followup.send("[ PAUSED ]", ephemeral=True, delete_after=2)

    @discord.ui.button(label="[ > ]", style=discord.ButtonStyle.success)
    async def resume_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_paused():
            self.player.voice_client.resume()
            await interaction.response.defer()
            await interaction.followup.send("[ RESUME ]", ephemeral=True, delete_after=2)

    @discord.ui.button(label="[ >> ]", style=discord.ButtonStyle.secondary)
    async def skip_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.is_playing():
            self.player.voice_client.stop()
            await interaction.response.defer()
            await interaction.followup.send("[ SKIPPED ]", ephemeral=True, delete_after=2)

    @discord.ui.button(label="[ X ]", style=discord.ButtonStyle.danger)
    async def stop_btn(self, interaction, button):
        if self.player.voice_client:
            self.player.queue.clear()
            self.player.voice_client.stop()
            await self.player.voice_client.disconnect()
            await interaction.response.defer()
            await interaction.followup.send("[ STOPPED ]", ephemeral=True, delete_after=2)

    @discord.ui.button(label="[ Q ]", style=discord.ButtonStyle.secondary)
    async def queue_btn(self, interaction, button):
        if not self.player.queue:
            await interaction.response.send_message("[ QUEUE EMPTY ]", ephemeral=True, delete_after=3)
            return
        
        queue_list = []
        for i, (title, url, requester) in enumerate(self.player.queue[:10], 1):
            queue_list.append(f"{i}. {title[:50]} - {requester}")
        
        if len(self.player.queue) > 10:
            queue_list.append(f"... + {len(self.player.queue) - 10} more")
        
        embed = discord.Embed(
            title="[ MUSIC QUEUE ]",
            description="```\n" + "\n".join(queue_list) + "\n```",
            color=0x2d8a4e
        )
        await interaction.response.send_message(embed=embed, ephemeral=True, delete_after=15)

    @discord.ui.button(label="[ + ]", style=discord.ButtonStyle.secondary)
    async def volume_up_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.source:
            current = self.player.voice_client.source.volume
            new_vol = min(1.0, current + 0.1)
            self.player.voice_client.source.volume = new_vol
            await interaction.response.defer()
            await interaction.followup.send(f"[ VOLUME: {int(new_vol * 100)}% ]", ephemeral=True, delete_after=2)

    @discord.ui.button(label="[ - ]", style=discord.ButtonStyle.secondary)
    async def volume_down_btn(self, interaction, button):
        if self.player.voice_client and self.player.voice_client.source:
            current = self.player.voice_client.source.volume
            new_vol = max(0.0, current - 0.1)
            self.player.voice_client.source.volume = new_vol
            await interaction.response.defer()
            await interaction.followup.send(f"[ VOLUME: {int(new_vol * 100)}% ]", ephemeral=True, delete_after=2)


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
                title="[ NOW PLAYING ]",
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
            await self.ctx.send(f"[ ERROR ] {str(e)[:100]}")
            await self.play_next()


class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players = {}

    async def get_audio(self, query):
        """Extract audio from YouTube with multiple fallback methods"""
        
        # Try direct URL first if it's a YouTube link
        if 'youtube.com/watch' in query or 'youtu.be/' in query:
            # Extract video ID for direct formats
            video_id = None
            if 'v=' in query:
                video_id = query.split('v=')[1].split('&')[0]
            elif 'youtu.be/' in query:
                video_id = query.split('youtu.be/')[1].split('?')[0]
            
            if video_id:
                # Try different format URLs
                formats_to_try = [
                    f"https://youtu.be/{video_id}",
                    f"https://www.youtube.com/watch?v={video_id}",
                    query
                ]
                
                for url in formats_to_try:
                    with youtube_dl.YoutubeDL(YDL_OPTIONS) as ydl:
                        try:
                            info = ydl.extract_info(url, download=False)
                            if info:
                                title = info.get('title', 'Unknown')
                                audio_url = info.get('url')
                                
                                if not audio_url and 'formats' in info:
                                    for f in info['formats']:
                                        if f.get('acodec') != 'none' and f.get('vcodec') == 'none':
                                            audio_url = f['url']
                                            break
                                
                                if audio_url:
                                    print(f"Found audio: {title}")
                                    return title, audio_url
                        except Exception as e:
                            print(f"Format {url} failed: {e}")
                            continue
        
        # Regular search/URL extraction
        with youtube_dl.YoutubeDL(YDL_OPTIONS) as ydl:
            try:
                if re.match(r'^https?://', query):
                    info = ydl.extract_info(query, download=False)
                else:
                    # Add "song" to search query for better results
                    search_query = f"ytsearch:{query} song"
                    info = ydl.extract_info(search_query, download=False)
                    if info and 'entries' in info and info['entries']:
                        info = info['entries'][0]
                    else:
                        return None, None
                
                title = info.get('title', 'Unknown')
                url = info.get('url')
                
                if not url and 'formats' in info:
                    # Find best audio-only format
                    for f in info['formats']:
                        if f.get('acodec') != 'none' and f.get('vcodec') == 'none':
                            url = f['url']
                            break
                    # Fallback to any audio format
                    if not url:
                        for f in info['formats']:
                            if f.get('acodec') != 'none':
                                url = f['url']
                                break
                
                if url:
                    print(f"Found audio: {title}")
                    return title, url
                
                return None, None
                
            except Exception as e:
                print(f"Extract error: {e}")
                return None, None

    @commands.command(name="play", aliases=["p"])
    async def play(self, ctx, *, query: str = None):
        """Play music from YouTube"""
        
        if not query:
            embed = discord.Embed(
                title="[ PLAY MUSIC ]",
                description="```\n,,play <song name> - Play from YouTube\n,,play <URL>        - Play from link\n\nExamples:\n,,play Deftones Sextape\n,,play https://youtube.com/watch?v=...\n```",
                color=0x2d8a4e
            )
            return await ctx.send(embed=embed, ephemeral=True, delete_after=15)
        
        if not ctx.author.voice:
            await ctx.send("[ ! ] Join a voice channel first.", ephemeral=True, delete_after=5)
            return
        
        voice_client = ctx.voice_client
        if not voice_client:
            voice_client = await ctx.author.voice.channel.connect()
        
        if ctx.author.voice.channel != voice_client.channel:
            await ctx.send("[ ! ] You're not in the bot's voice channel.", ephemeral=True, delete_after=5)
            return
        
        searching = await ctx.send("[ SEARCHING ]")
        
        title, url = await self.get_audio(query)
        
        if not title or not url:
            await searching.edit(content=f"[ NOT FOUND ] Could not find: {query}\nTry using a direct YouTube link or different search terms.")
            return
        
        player = self.players.get(ctx.guild.id)
        if not player:
            player = MusicPlayer(ctx, voice_client)
            self.players[ctx.guild.id] = player
        
        player.queue.append((title, url, ctx.author.display_name))
        
        if not voice_client.is_playing():
            await player.play_next()
            await searching.edit(content=f"[ PLAYING ] {title}")
        else:
            await searching.edit(content=f"[ QUEUED ] {title} (Position: {len(player.queue)})")

    @commands.command(name="stop")
    async def stop(self, ctx):
        if ctx.voice_client:
            if ctx.guild.id in self.players:
                self.players[ctx.guild.id].queue.clear()
                del self.players[ctx.guild.id]
            await ctx.voice_client.disconnect()
            await ctx.send("[ STOPPED ]", delete_after=3)

    @commands.command(name="pause")
    async def pause(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.pause()
            await ctx.send("[ PAUSED ]", delete_after=3)

    @commands.command(name="resume")
    async def resume(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_paused():
            ctx.voice_client.resume()
            await ctx.send("[ RESUME ]", delete_after=3)

    @commands.command(name="skip")
    async def skip(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.stop()
            await ctx.send("[ SKIPPED ]", delete_after=3)

    @commands.command(name="queue", aliases=["q"])
    async def queue(self, ctx):
        player = self.players.get(ctx.guild.id)
        if not player or not player.queue:
            await ctx.send("[ QUEUE EMPTY ]", ephemeral=True, delete_after=3)
            return
        
        queue_list = [f"{i+1}. {title[:50]}" for i, (title, _, _) in enumerate(player.queue[:10])]
        if len(player.queue) > 10:
            queue_list.append(f"... + {len(player.queue) - 10} more")
        
        embed = discord.Embed(
            title="[ MUSIC QUEUE ]",
            description="```\n" + "\n".join(queue_list) + "\n```",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True, delete_after=15)

    @commands.command(name="np", aliases=["nowplaying"])
    async def now_playing(self, ctx):
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            await ctx.send("[ NOTHING PLAYING ]", ephemeral=True, delete_after=3)
            return
        
        title, _, requester = player.current
        embed = discord.Embed(
            title="[ NOW PLAYING ]",
            description=f"**{title}**\nRequested by: {requester}",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        await ctx.send(embed=embed, ephemeral=True, delete_after=15)

    @commands.command(name="loop")
    async def loop(self, ctx):
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            await ctx.send("[ NOTHING PLAYING ]", ephemeral=True, delete_after=3)
            return
        
        player.loop = not player.loop
        status = "ON" if player.loop else "OFF"
        await ctx.send(f"[ LOOP {status} ]", delete_after=3)

    @commands.command(name="volume", aliases=["vol"])
    async def volume(self, ctx, level: int = None):
        if not ctx.voice_client or not ctx.voice_client.source:
            await ctx.send("[ NOTHING PLAYING ]", ephemeral=True, delete_after=3)
            return
        
        if level is None:
            current = int(ctx.voice_client.source.volume * 100)
            await ctx.send(f"[ VOLUME: {current}% ]", ephemeral=True, delete_after=3)
            return
        
        if level < 0 or level > 100:
            await ctx.send("[ VOLUME MUST BE 0-100 ]", ephemeral=True, delete_after=3)
            return
        
        ctx.voice_client.source.volume = level / 100
        await ctx.send(f"[ VOLUME: {level}% ]", delete_after=3)


async def setup(bot):
    await bot.add_cog(Music(bot))