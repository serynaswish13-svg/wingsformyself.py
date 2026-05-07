import discord
from discord.ext import commands
import asyncio, os, traceback, time, threading
from aiohttp import web
from dotenv import load_dotenv
from dashboard import run_dashboard

load_dotenv()

class WingsForMyself(commands.Bot):
    def __init__(self):
        intents = discord.Intents.all()
        super().__init__(
            command_prefix=commands.when_mentioned_or(",,"),
            intents=intents,
            help_command=None,
            case_insensitive=True,
        )
        self.logging = None
        self.snipe_cache = {}
        self.esnipe_cache = {}
        self.start_time = time.time()

    async def setup_hook(self):
        from systems.database import Database
        from systems.logging import LoggingSystem

        db = Database()
        await db.setup()
        await db.close()

        self.logging = LoggingSystem(self)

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
            "cogs.leveling",
            "cogs.roles",
            "cogs.activity",
            "cogs.reactions",
        ]
        for cog in cogs:
            try:
                await self.load_extension(cog)
                print(f"✅ {cog}")
            except Exception as e:
                print(f"❌ {cog}: {e}")
                traceback.print_exc()

        self.tree.clear_commands(guild=None)
        await self.tree.sync()
        print("✅ Slash commands synced")

        # Start dashboard
        threading.Thread(target=run_dashboard, args=(self,), daemon=True).start()
        print("🌐 Dashboard on port 5000")

    async def on_ready(self):
        print(f"🟢 {self.user} online in {len(self.guilds)} guilds")
        await self.change_presence(activity=discord.Activity(
            type=discord.ActivityType.watching, name=",,help"
        ))
        self.loop.create_task(self.start_web())

    async def start_web(self):
        async def handle(request):
            return web.Response(text="WingsForMyself is alive!")
        app = web.Application()
        app.router.add_get('/', handle)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, '0.0.0.0', 10000)
        await site.start()
        print("🌐 Web server on port 10000")

    async def on_message(self, message):
        if message.author.bot:
            return
        await self.process_commands(message)

bot = WingsForMyself()
bot.run(os.getenv("BOT_TOKEN"))