import os
import sys
import time
import traceback
import threading
from dotenv import load_dotenv

# ========== IMPORTS ==========
import discord
from discord.ext import commands

load_dotenv()

# ========== BOT CLASS ==========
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
        self.snipe_cache = {}
        self.esnipe_cache = {}
        self.start_time = time.time()
        self.processed_messages = set()

    async def get_prefix(self, message):
        """Return guild-specific prefix"""
        if not message.guild:
            return ",,"

        try:
            from systems.database import Database
            db = Database()
            config = await db.fetch(
                "SELECT prefix FROM guild_config WHERE guild_id=?",
                (message.guild.id,)
            )
            await db.close()
            return config['prefix'] if config and config['prefix'] else ",,"
        except:
            return ",,"

    async def setup_health_server(self):
        """Silent health server to keep bot awake on Render"""
        try:
            from aiohttp import web
            
            async def health_check(request):
                return web.Response(text="OK", status=200)
            
            app = web.Application()
            app.router.add_get('/health', health_check)
            app.router.add_get('/ping', health_check)
            
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, '0.0.0.0', 8080)
            await site.start()
        except Exception as e:
            pass  # Silent fail - not critical

    async def setup_hook(self):
        """Load all cogs and setup the bot"""
        from systems.database import Database
        from systems.logging import LoggingSystem

        print("\n" + "="*50)
        print("🔧 Loading cogs...")
        print("="*50)

        # Setup database
        db = Database()
        await db.setup()
        await db.close()

        # Setup logging
        self.logging = LoggingSystem(self)

        # List of cogs to load
        cogs = [
            "cogs.help",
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
            "cogs.music",
            "cogs.welcome",
            "cogs.booster",
            "cogs.auto",
            "cogs.amd",
        ]

        # Load cogs
        loaded_count = 0
        for cog in cogs:
            try:
                if cog in self.extensions:
                    continue
                await self.load_extension(cog)
                loaded_count += 1
                print(f"✅ {cog}")
            except Exception as e:
                print(f"❌ {cog}: {e}")

        print(f"\n✅ Loaded {loaded_count}/{len(cogs)} cogs")
        print(f"✅ Total commands: {len(self.commands)}")
        print("="*50 + "\n")

        # Sync slash commands
        await self.tree.sync()
        print("✅ Slash commands synced\n")

        # Start health server for Render
        await self.setup_health_server()

        # Start dashboard
        try:
            from dashboard import run_dashboard
            threading.Thread(target=run_dashboard, args=(self,), daemon=True).start()
            print("🌐 Dashboard started\n")
        except Exception as e:
            print(f"⚠️ Dashboard failed: {e}\n")

    async def on_ready(self):
        print("="*50)
        print(f"🟢 {self.user} is online!")
        print(f"🟢 Guilds: {len(self.guilds)}")
        print(f"🟢 Members: {sum(g.member_count or 0 for g in self.guilds)}")
        print("="*50 + "\n")
        
        await self.change_presence(activity=discord.Activity(
            type=discord.ActivityType.watching, name=",,help"
        ))

    async def on_message(self, message):
        if message.author.bot:
            return
        
        if message.id in self.processed_messages:
            return
        
        self.processed_messages.add(message.id)
        
        if len(self.processed_messages) > 1000:
            self.processed_messages.clear()
        
        await self.process_commands(message)


# ========== RUN BOT ==========
if __name__ == "__main__":
    print("\n" + "="*50)
    print("🚀 Starting WingsForMyself")
    print("="*50 + "\n")
    
    bot = WingsForMyself()
    
    try:
        bot.run(os.getenv("BOT_TOKEN"))
    except KeyboardInterrupt:
        print("\n⚠️ Bot stopped")
    except Exception as e:
        print(f"\n❌ Error: {e}")
        traceback.print_exc()