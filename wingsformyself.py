import discord
from discord.ext import commands
import asyncio, os, traceback, time, threading
from dotenv import load_dotenv

load_dotenv()

class WingsForMyself(commands.Bot):
    def __init__(self):
        intents = discord.Intents.all()
        super().__init__(
            command_prefix=",,",  # placeholder, will be overridden
            intents=intents,
            help_command=None,
            case_insensitive=True,
        )
        self.logging = None
        self.snipe_cache = {}
        self.esnipe_cache = {}
        self.start_time = time.time()

    async def get_prefix(self, message):
        """Return the guild‑specific prefix, fall back to ',,'."""
        if not message.guild:
            return commands.when_mentioned_or(",,")(self, message)

        try:
            from systems.database import Database
            db = Database()
            config = await db.fetch(
                "SELECT prefix FROM guild_config WHERE guild_id=?",
                (message.guild.id,)
            )
            await db.close()
            prefix = config['prefix'] if config and config['prefix'] else ",,"
        except:
            prefix = ",,"

        return commands.when_mentioned_or(prefix)(self, message)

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
            "cogs.vanity",
            "cogs.music",  # Changed from audiomack to music
            "cogs.welcome",  # Added welcome cog
            "cogs.booster",  # Added booster cog
            "cogs.auto",  # Added auto cog (giveaways + scheduled messages)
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

        from dashboard import run_dashboard
        threading.Thread(target=run_dashboard, args=(self,), daemon=True).start()
        print("🌐 Dashboard on port 10000")

    async def on_ready(self):
        print(f"🟢 {self.user} online in {len(self.guilds)} guilds")
        await self.change_presence(activity=discord.Activity(
            type=discord.ActivityType.watching, name=",,help"
        ))

    async def on_message(self, message):
        if message.author.bot:
            return
        await self.process_commands(message)

bot = WingsForMyself()
bot.run(os.getenv("BOT_TOKEN"))