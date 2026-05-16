import discord
from discord.ext import commands
import time
import os

class TestCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="tsts")
    async def test_command(self, ctx):
        """Simptle test command to check for double execution"""
        embed = discord.Embed(
            title="🧪 Test Command",
            description=f"**Execution Time:** {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
                        f"**Bot PID:** {os.getpid()}\n"
                        f"**Message ID:** {ctx.message.id}\n"
                        f"**Channel:** {ctx.channel.name}\n"
                        f"**Author:** {ctx.author}",
            color=discord.Color.green()
        )
        
        print(f"[{time.strftime('%H:%M:%S')}] ✅ TST COMMAND EXECUTED by {ctx.author}")
        await ctx.send(embed=embed)

async def setup(bot):
    await bot.add_cog(TestCog(bot))