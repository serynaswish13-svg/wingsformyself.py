import discord
from discord.ext import commands
from discord.ui import View, Button
from datetime import datetime
import asyncio
import re
import yt_dlp as youtube_dl
import os

FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -loglevel quiet',
    'options': '-vn -bufsize 64k -loglevel quiet'
}

# Try different methods to avoid YouTube blocking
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
            'player_client': ['android', 'ios', 'web'],
            'skip': ['hls', 'dash'],
        }
    },
    'retries': 10,
    'fragment_retries': 10,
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
            await self.ctx.send(embed=embed, view=view)
            
        except Exception as e:
            print(f"Playback error: {e}")
            await self.ctx.send(f"❌ Error playing: {str(e)[:100]}")
            await self.play_next()


class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players = {}
        print("🎵 Music cog loaded!")

    async def get_audio(self, query):
        """Extract audio from YouTube using yt-dlp"""
        print(f"🔍 Searching for: {query}")
        with youtube_dl.YoutubeDL(YDL_OPTIONS) as ydl:
            try:
                if re.match(r'^https?://', query):
                    print(f"📎 Processing URL: {query}")
                    info = ydl.extract_info(query, download=False)
                else:
                    print(f"🔎 Searching YouTube for: {query}")
                    info = ydl.extract_info(f"ytsearch:{query}", download=False)
                    if info and 'entries' in info and info['entries']:
                        info = info['entries'][0]
                    else:
                        print("❌ No results found")
                        return None, None
                
                title = info.get('title', 'Unknown')
                print(f"✅ Found title: {title}")
                
                url = info.get('url')
                if not url and 'formats' in info:
                    for f in info['formats']:
                        if f.get('acodec') != 'none':
                            url = f['url']
                            break
                
                if not url:
                    print("❌ No audio URL found")
                    return None, None
                
                print(f"✅ Got audio URL")
                return title, url
                
            except Exception as e:
                print(f"❌ Extract error: {e}")
                return None, None

    @commands.command(name="play", aliases=["p"])
    async def play(self, ctx, *, query: str = None):
        """Play a song from YouTube"""
        
        print(f"🎵 Play command triggered by {ctx.author}")
        
        if not query:
            return await ctx.send("❌ Please provide a song name or URL.\nExample: `,,play Never Gonna Give You Up`", ephemeral=True)
        
        if not ctx.author.voice:
            return await ctx.send("❌ Join a voice channel first!", ephemeral=True)
        
        voice_client = ctx.voice_client
        if not voice_client:
            voice_client = await ctx.author.voice.channel.connect()
        
        if ctx.author.voice.channel != voice_client.channel:
            return await ctx.send("❌ You're not in the bot's voice channel!", ephemeral=True)
        
        searching = await ctx.send("🔍 Searching for audio...")
        
        title, url = await self.get_audio(query)
        
        if not title or not url:
            await searching.edit(content=f"❌ No results found for: **{query}**\nTry using a YouTube URL instead.")
            return
        
        player = self.players.get(ctx.guild.id)
        if not player:
            player = MusicPlayer(ctx, voice_client)
            self.players[ctx.guild.id] = player
        
        player.queue.append((title, url, ctx.author.display_name))
        
        if not voice_client.is_playing():
            await player.play_next()
            await searching.edit(content=f"🎵 Now playing: **{title}**")
        else:
            await searching.edit(content=f"📋 Added to queue: **{title}** (Position: {len(player.queue)})")

    @commands.command(name="stop")
    async def stop(self, ctx):
        if ctx.voice_client:
            if ctx.guild.id in self.players:
                self.players[ctx.guild.id].queue.clear()
                del self.players[ctx.guild.id]
            await ctx.voice_client.disconnect()
            await ctx.send("⏹️ Stopped.")

    @commands.command(name="pause")
    async def pause(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.pause()
            await ctx.send("⏸️ Paused.")

    @commands.command(name="resume")
    async def resume(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_paused():
            ctx.voice_client.resume()
            await ctx.send("▶️ Resumed.")

    @commands.command(name="skip")
    async def skip(self, ctx):
        if ctx.voice_client and ctx.voice_client.is_playing():
            ctx.voice_client.stop()
            await ctx.send("⏭️ Skipped.")

    @commands.command(name="queue", aliases=["q"])
    async def queue(self, ctx):
        player = self.players.get(ctx.guild.id)
        if not player or not player.queue:
            return await ctx.send("📋 Queue is empty.", ephemeral=True)
        
        queue_list = [f"{i+1}. {title[:50]}" for i, (title, _, _) in enumerate(player.queue[:10])]
        await ctx.send("📋 **Queue:**\n" + "\n".join(queue_list))

    @commands.command(name="np")
    async def np(self, ctx):
        player = self.players.get(ctx.guild.id)
        if not player or not player.current:
            return await ctx.send("❌ Nothing playing.", ephemeral=True)
        
        title, _, requester = player.current
        embed = discord.Embed(
            title="🎵 Now Playing",
            description=f"**{title}**\nRequested by: {requester}",
            color=0x2d8a4e
        )
        await ctx.send(embed=embed, ephemeral=True, delete_after=10)

    @commands.command(name="loop")
    async def loop(self, ctx):
        player = self.players.get(ctx.guild.id)
        if not player:
            return await ctx.send("❌ Nothing playing.", ephemeral=True)
        
        player.loop = not player.loop
        await ctx.send(f"🔁 Loop {'enabled' if player.loop else 'disabled'}")

    @commands.command(name="volume", aliases=["vol"])
    async def volume(self, ctx, level: int = None):
        if not ctx.voice_client or not ctx.voice_client.source:
            return await ctx.send("❌ Nothing playing.", ephemeral=True)
        
        if level is None:
            current = int(ctx.voice_client.source.volume * 100)
            return await ctx.send(f"🔊 Volume: **{current}%**", ephemeral=True, delete_after=3)
        
        if level < 0 or level > 100:
            return await ctx.send("❌ Volume must be 0-100.", ephemeral=True)
        
        ctx.voice_client.source.volume = level / 100
        await ctx.send(f"🔊 Volume set to **{level}%**", ephemeral=True, delete_after=3)


async def setup(bot):
    await bot.add_cog(Music(bot))
    print("🎵 Music cog setup complete!")