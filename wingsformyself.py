import discord
from discord.ext import commands
import asyncio
import os
import traceback
from aiohttp import web
from dotenv import load_dotenv

load_dotenv()

class WingsForMyself(commands.Bot):
    def __init__(self):
        intents = discord.Intents.all()
        super().__init__(
            command_prefix=commands.when_mentioned_or(",,"),
            intents=intents,
            help_command=None,          # No default help
            case_insensitive=True,
        )
        self.logging = None

    async def setup_hook(self):
        # Database & logging
        from systems.database import Database
        from systems.logging import LoggingSystem
        db = Database()
        await db.setup()
        await db.close()
        self.logging = LoggingSystem(self)

        # Load all cogs – errors will be printed clearly
        cogs = [
            "cogs.errors",
            "cogs.events",
            "cogs.moderation",
            "cogs.utility",
            "cogs.fakepermissions",
            "cogs.stickymessages",
            "cogs.autoresponders",
            "cogs.webhooks",
            "cogs.voice",
            "cogs.forms",
            "cogs.settings",
        ]
        for cog in cogs:
            try:
                await self.load_extension(cog)
                print(f"✅ {cog}")
            except Exception as e:
                print(f"❌ {cog}: {e}")
                traceback.print_exc()

        # Clear any leftover global commands and sync fresh
        self.tree.clear_commands(guild=None)
        await self.tree.sync()
        print("✅ Slash commands synced")

    async def on_ready(self):
        print(f"🟢 {self.user} online in {len(self.guilds)} servers")
        await self.change_presence(activity=discord.Activity(
            type=discord.ActivityType.watching, name=",,help"
        ))
        # Start the web server for Render health checks
        self.loop.create_task(self.start_web())

    async def start_web(self):
        async def handle(request):
            return web.Response(text="Alive")
        app = web.Application()
        app.router.add_get('/', handle)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, '0.0.0.0', 10000)
        await site.start()
        print("🌐 Web server on port 10000")

    # IMPORTANT: Make sure ALL on_message listeners actually process commands
    async def on_message(self, message):
        if message.author.bot:
            return
        # Allow other cogs' on_message to run, then process commands
        await self.process_commands(message)

# Create and run
bot = WingsForMyself()

@bot.event
async def on_error(event, *args, **kwargs):
    print(f"Error in {event}:", traceback.format_exc())

bot.run(os.getenv("BOT_TOKEN"))