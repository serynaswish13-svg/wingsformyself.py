import os
import sys
import time
import traceback
import asyncio
import multiprocessing
from typing import Dict, Set, Optional, Any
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
            strip_after_prefix=True,
        )
        self.logging: Optional[Any] = None
        self.snipe_cache: Dict[int, Dict[str, Any]] = {}
        self.esnipe_cache: Dict[int, Dict[str, Any]] = {}
        self.start_time: float = time.time()
        self.processed_messages: Set[int] = set()
        self._prefix_cache: Dict[int, str] = {}
        self._db_pool = None

    async def get_prefix(self, message: discord.Message) -> str:
        if not message.guild:
            return ",,"

        if message.guild.id in self._prefix_cache:
            return self._prefix_cache[message.guild.id]

        try:
            from systems.database import Database
            db = Database()
            config = await db.fetchone(
                "SELECT prefix FROM guild_config WHERE guild_id = ?",
                (message.guild.id,)
            )
            prefix = config['prefix'] if config and config.get('prefix') else ",,"
            self._prefix_cache[message.guild.id] = prefix
            if len(self._prefix_cache) > 500:
                self._prefix_cache.clear()
            await db.close()
            return prefix
        except Exception as e:
            if self.logging:
                await self.logging.log_error("get_prefix", e, message.guild.id)
            return ",,"

    async def setup_hook(self):
        print("\n" + "="*50)
        print("🔧 Loading cogs...")
        print("="*50)

        # ========== DIAGNOSTIC STEPS ==========
        print("[1] Importing Database...")
        try:
            from systems.database import Database
            print("[2] Database imported successfully")
        except Exception as e:
            print(f"[ERROR] Failed to import Database: {e}")
            traceback.print_exc()
            return

        print("[3] Creating Database instance...")
        try:
            self.db = Database()
            print("[4] Database instance created")
        except Exception as e:
            print(f"[ERROR] Failed to create Database instance: {e}")
            traceback.print_exc()
            return

        print("[5] Running db.setup()...")
        try:
            await self.db.setup()
            print("[6] db.setup() completed")
        except Exception as e:
            print(f"[ERROR] db.setup() failed: {e}")
            traceback.print_exc()
            return

        print("[7] Importing LoggingSystem...")
        try:
            from systems.logging import LoggingSystem
            print("[8] LoggingSystem imported")
        except Exception as e:
            print(f"[ERROR] Failed to import LoggingSystem: {e}")
            traceback.print_exc()
            return

        print("[9] Creating LoggingSystem instance...")
        try:
            self.logging = LoggingSystem(self)
            print("[10] LoggingSystem instance created")
        except Exception as e:
            print(f"[ERROR] Failed to create LoggingSystem: {e}")
            traceback.print_exc()
            return

        print("[11] Running logging.setup()...")
        try:
            await self.logging.setup()
            print("[12] logging.setup() completed")
        except Exception as e:
            print(f"[ERROR] logging.setup() failed: {e}")
            traceback.print_exc()
            # Continue even if logging fails
            print("[WARN] Continuing without logging...")

        # ========== COG LIST ==========
        cogs = [
            "cogs.errors",
            "cogs.events",
            "cogs.help",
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
            "cogs.giveaway",
        ]

        loaded_count = 0
        failed_cogs = []

        print("[13] Starting to load cogs...")
        for cog in cogs:
            try:
                if cog in self.extensions:
                    continue
                print(f"⏳ Loading {cog}...")
                await self.load_extension(cog)
                loaded_count += 1
                print(f"✅ {cog}")
            except commands.errors.ExtensionAlreadyLoaded:
                print(f"⚠️ {cog} already loaded")
            except commands.errors.ExtensionNotFound:
                print(f"❌ {cog}: File not found")
                failed_cogs.append(cog)
            except Exception as e:
                print(f"❌ {cog}: {type(e).__name__}: {e}")
                traceback.print_exc()
                failed_cogs.append(cog)
                if self.logging:
                    await self.logging.log_error("cog_load", e, cog)

        print(f"\n✅ Loaded {loaded_count}/{len(cogs)} cogs")
        if failed_cogs:
            print(f"⚠️ Failed: {', '.join(failed_cogs)}")
        print(f"✅ Total commands: {len(self.commands)}")
        print("="*50 + "\n")

        # Sync slash commands
        try:
            await asyncio.wait_for(self.tree.sync(), timeout=30.0)
            print("✅ Slash commands synced\n")
        except asyncio.TimeoutError:
            print("⚠️ Slash command sync timed out (try again later)\n")
        except Exception as e:
            print(f"⚠️ Slash command sync failed: {e}\n")

        # Start dashboard in separate process
        try:
            from dashboard import run_dashboard
            dashboard_process = multiprocessing.Process(
                target=run_dashboard,
                args=(self,),
                name="DashboardProcess"
            )
            dashboard_process.daemon = True
            dashboard_process.start()
            await asyncio.sleep(2)
            print("🌐 Dashboard process started\n")
        except ImportError:
            print("⚠️ Dashboard module not found\n")
        except Exception as e:
            print(f"⚠️ Dashboard failed: {e}\n")

    async def on_ready(self):
        print("="*50)
        print(f"🟢 {self.user} is online!")
        print(f"🟢 Bot ID: {self.user.id}")
        print(f"🟢 Guilds: {len(self.guilds)}")

        total_members = 0
        for guild in self.guilds:
            try:
                total_members += guild.member_count or 0
            except:
                pass
        print(f"🟢 Members: {total_members}")
        print(f"🟢 Uptime: {time.time() - self.start_time:.2f}s")
        print("="*50 + "\n")

        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.Watching,
                name=",,help | /help"
            ),
            status=discord.Status.online
        )

        if self.logging:
            await self.logging.log_event("bot_ready", {
                "guilds": len(self.guilds),
                "members": total_members
            })

    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        if message.id in self.processed_messages:
            return

        self.processed_messages.add(message.id)

        if len(self.processed_messages) > 2000:
            to_remove = list(self.processed_messages)[:1000]
            for msg_id in to_remove:
                self.processed_messages.discard(msg_id)

        try:
            await self.process_commands(message)
        except Exception as e:
            if self.logging:
                await self.logging.log_error("on_message", e, message.guild.id if message.guild else None)

    async def close(self):
        print("\n🟡 Shutting down...")
        if hasattr(self, 'db') and self.db:
            try:
                await self.db.close()
            except:
                pass
        if self.logging:
            try:
                await self.logging.close()
            except:
                pass
        self._prefix_cache.clear()
        self.processed_messages.clear()
        self.snipe_cache.clear()
        self.esnipe_cache.clear()
        await super().close()
        print("🟢 Shutdown complete")

    async def on_command_error(self, ctx, error):
        if "cogs.errors" in self.extensions:
            return
        if isinstance(error, commands.CommandNotFound):
            return
        error_msg = f"Command error in {ctx.command}: {error}"
        print(f"❌ {error_msg}")
        if self.logging:
            await self.logging.log_error("command_error", error, ctx)


# ========== RUN BOT ==========
if __name__ == "__main__":
    print("\n" + "="*50)
    print("🚀 Starting WingsForMyself")
    print("="*50 + "\n")

    # Required for multiprocessing on some platforms
    multiprocessing.freeze_support()

    token = os.getenv("BOT_TOKEN")
    if not token:
        print("❌ CRITICAL: BOT_TOKEN not found in .env file!")
        print("Please add BOT_TOKEN=your_token_here to .env")
        sys.exit(1)

    bot = WingsForMyself()

    try:
        bot.run(token, log_handler=None)
    except discord.LoginFailure:
        print("\n❌ Invalid bot token! Please check your .env file")
    except KeyboardInterrupt:
        print("\n⚠️ Bot stopped by user")
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        traceback.print_exc()
    finally:
        try:
            asyncio.run(bot.close())
        except:
            pass