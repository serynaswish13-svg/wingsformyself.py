import discord
from discord.ext import commands
import asyncio
import os
from aiohttp import web
from dotenv import load_dotenv

load_dotenv()

class WingsForMyself(commands.Bot):
    def __init__(self):
        intents = discord.Intents.all()
        super().__init__(
            command_prefix=self.get_prefix,
            intents=intents,
            help_command=None,
            case_insensitive=True,
        )
        self.logging = None
        self.web_app = None

    async def get_prefix(self, message):
        if not message.guild:
            return commands.when_mentioned_or(",,")(self, message)
        try:
            from systems.database import Database
            db = Database()
            config = await db.fetch("SELECT prefix FROM guild_config WHERE guild_id = ?", (message.guild.id,))
            await db.close()
            prefix = config[0] if config else ",,"
        except:
            prefix = ",,"
        return commands.when_mentioned_or(prefix)(self, message)

    async def setup_hook(self):
        from systems.logging import LoggingSystem
        self.logging = LoggingSystem(self)
        
        from systems.database import Database
        db = Database()
        await db.setup()
        await db.close()
        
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
        ]
        
        for cog in cogs:
            try:
                await self.load_extension(cog)
                print(f"✅ Loaded {cog}")
            except Exception as e:
                print(f"❌ Failed to load {cog}: {e}")
        
        await self.tree.sync()
        print(f"✅ Slash commands synced")

    async def on_ready(self):
        print(f"🟢 {self.user} is online!")
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name=f",,help | {len(self.guilds)} servers"
            )
        )
        # Start web server after bot is ready
        self.loop.create_task(self.start_web_server())

    async def start_web_server(self):
        """Start aiohttp web server on the main event loop."""
        async def handle(request):
            return web.Response(text="WingsForMyself is alive!")

        app = web.Application()
        app.router.add_get('/', handle)
        
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, '0.0.0.0', 10000)
        await site.start()
        print("🌐 Web server started on port 10000")

bot = WingsForMyself()
bot.run(os.getenv("BOT_TOKEN"))