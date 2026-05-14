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

    # ========== GLOBAL PERMISSION CHECK ==========
    async def can_run(self, ctx):
        """
        Global permission check for ALL commands.
        Runs automatically before every command.
        Checks fake permissions first, then native Discord permissions.
        """
        from utils.checks import is_owner, has_fake_permission
        
        # Bot owner always has permission
        if await is_owner(ctx):
            return True
        
        cmd_name = ctx.command.name if ctx.command else ""
        
        # Map command names to (fake_permission, native_permission)
        perm_map = {
            # Moderation
            'ban': ('ban', 'ban_members'),
            'kick': ('kick', 'kick_members'),
            'timeout': ('timeout', 'moderate_members'),
            'warn': ('warn', 'manage_messages'),
            'purge': ('purge', 'manage_messages'),
            'lock': ('lock', 'manage_channels'),
            'unlock': ('unlock', 'manage_channels'),
            'slowmode': ('slowmode', 'manage_channels'),
            
            # Jail
            'jail': ('jail', 'manage_roles'),
            'unjail': ('unjail', 'manage_roles'),
            'jailtoggle': ('jailtoggle', 'administrator'),
            
            # Mutes
            'rmute': ('rmute', 'manage_roles'),
            'unrmute': ('unrmute', 'manage_roles'),
            'imute': ('imute', 'manage_roles'),
            'unimute': ('unimute', 'manage_roles'),
            
            # Channel Mutes
            'cmute': ('cmute', 'manage_channels'),
            'cunmute': ('cunmute', 'manage_channels'),
            'cmuteinfo': ('cmuteinfo', 'manage_channels'),
            'cmutelist': ('cmutelist', 'manage_channels'),
            
            # Voice Commands
            'vcsetup': ('vc_admin', 'administrator'),
            'vclock': ('vc_lock', 'manage_channels'),
            'vcunlock': ('vc_lock', 'manage_channels'),
            'vcname': ('vc_naming', 'manage_channels'),
            'vclimit': ('vc_limit', 'manage_channels'),
            'vckick': ('vc_kick', 'move_members'),
            'vcmute': ('vc_mute', 'mute_members'),
            'vcunmute': ('vc_mute', 'mute_members'),
            'vcdeafen': ('vc_deafen', 'deafen_members'),
            'vcundeafen': ('vc_deafen', 'deafen_members'),
            'vcmove': ('vc_move', 'move_members'),
            'vctransfer': ('vc_transfer', 'move_members'),
            'vccreate': ('vc_create', 'manage_channels'),
            'vcadmin': ('vc_admin', 'administrator'),
            
            # Giveaway Commands
            'giveaway': ('create_giveaway', 'administrator'),
            'endgiveaway': ('end_giveaway', 'administrator'),
            'reroll': ('reroll_giveaway', 'administrator'),
            
            # Utility (limited permissions)
            'purge': ('purge_access', 'manage_messages'),
            'clearsnipe': ('purge_access', 'manage_messages'),
            
            # Form Management
            'form': ('manage_forms', 'administrator'),
            
            # Auto Responders
            'autoresponder': ('manage_autoresponders', 'manage_messages'),
            
            # Sticky Messages
            'sticky': ('manage_stickies', 'manage_messages'),
            
            # Webhooks
            'webhook': ('admin_webhooks', 'manage_webhooks'),
            'whcreate': ('admin_webhooks', 'manage_webhooks'),
            'whsend': ('admin_webhooks', 'manage_webhooks'),
            'whlist': ('admin_webhooks', 'manage_webhooks'),
            
            # Vanity
            'vanity': ('manage_vanity', 'administrator'),
            
            # Scheduled Messages
            'schedule': ('manage_scheduled', 'administrator'),
            
            # Logging
            'log': ('manage_logs', 'administrator'),
            
            # Settings
            'settings': ('manage_settings', 'administrator'),
            
            # Leveling
            'lc': ('manage_leveling', 'administrator'),
            
            # Economy
            'economy': ('manage_economy', 'administrator'),
        }
        
        if cmd_name in perm_map:
            fake_perm, native_perm = perm_map[cmd_name]
            
            # Check fake permission first
            if await has_fake_permission(self, ctx.author, ctx.guild, fake_perm):
                return True
            
            # Fall back to native Discord permission
            if native_perm and getattr(ctx.author.guild_permissions, native_perm, False):
                return True
            
            # No permission - deny
            await ctx.send(f"[ ! ] You don't have permission to use `{cmd_name}`.", ephemeral=True, delete_after=5)
            return False
        
        # Commands not in map are allowed (like help, ping, etc.)
        return True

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