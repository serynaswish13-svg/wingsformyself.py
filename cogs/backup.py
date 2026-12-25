import io
import gzip
import time
import asyncio
import sqlite3
import tempfile
from pathlib import Path

import discord
from discord.ext import commands

from systems.database import DATABASE_PATH


def copy_into_live(source_path: Path):
    """Check the uploaded file, then copy it over the live database."""
    source = sqlite3.connect(source_path)
    try:
        if source.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("That file is damaged.")
        if not source.execute("SELECT 1 FROM sqlite_master WHERE name='guild_config'").fetchone():
            raise ValueError("That isn't a backup from this bot.")
        live = sqlite3.connect(DATABASE_PATH, timeout=10)
        try:
            source.backup(live)
        finally:
            live.close()
    finally:
        source.close()


class Backup(commands.Cog):
    """Owner only: save and restore the bot's data by hand."""

    def __init__(self, bot):
        self.bot = bot

    async def cog_check(self, ctx):
        return await self.bot.is_owner(ctx.author)

    @commands.command()
    async def backup(self, ctx):
        """DM yourself a copy of all bot data."""
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "copy.db"
            await self.bot.db.execute("VACUUM INTO ?", (str(copy),))
            data = await asyncio.to_thread(lambda: gzip.compress(copy.read_bytes()))
        name = f"backup-{time.strftime('%Y-%m-%d-%H%M')}.db.gz"
        try:
            await ctx.author.send("Keep this private.", file=discord.File(io.BytesIO(data), name))
        except discord.HTTPException:
            return await ctx.send("I couldn't DM you the file. Check your DMs are open (or the file is too big).")
        await ctx.send("✅ Backup sent to your DMs.")

    @commands.command()
    async def restorebackup(self, ctx, confirm: str = ""):
        """Attach a backup and type: restorebackup confirm"""
        if confirm != "confirm" or not ctx.message.attachments:
            return await ctx.send("Attach a backup file and type `restorebackup confirm`. This replaces ALL current data.")
        data = await ctx.message.attachments[0].read()
        try:
            with tempfile.TemporaryDirectory() as folder:
                upload = Path(folder) / "upload.db"
                upload.write_bytes(gzip.decompress(data))
                await self.bot.db.backup()  # today's safety copy, if there isn't one yet
                async with self.bot.db._locked():
                    await asyncio.to_thread(copy_into_live, upload)
            await self.bot.db.setup()  # add any columns an older backup is missing
        except (OSError, ValueError, sqlite3.Error) as e:
            return await ctx.send(f"❌ Restore failed: {e}")
        self.bot._prefix_cache.clear()
        await ctx.send("✅ Data restored.")


async def setup(bot):
    await bot.add_cog(Backup(bot))
