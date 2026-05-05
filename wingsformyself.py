import discord
from discord.ext import commands
import asyncio
import os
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
        self.logging = None  # Set after cog loads
    
    async def get_prefix(self, message):
        """Dynamic prefix - checks DB for guild prefix, defaults to ',,' """
        if not message.guild:
            return commands.when_mentioned_or(",,")(self, message)
        
        try:
            from systems.database import Database
            db = Database()
            config = await db.fetch(
                "SELECT prefix FROM guild_config WHERE guild_id = ?",
                (message.guild.id,)
            )
            await db.close()
            prefix = config[0] if config else ",,"
        except:
            prefix = ",,"
        
        return commands.when_mentioned_or(prefix)(self, message)
    
    async def setup_hook(self):
        # Import logging system
        from systems.logging import LoggingSystem
        self.logging = LoggingSystem(self)
        
        # Initialize database
        from systems.database import Database
        db = Database()
        await db.setup()
        await db.close()
        
        # Load all cogs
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
        
        # Sync hybrid commands
        await self.tree.sync()
        print(f"✅ Slash commands synced for {len(self.guilds)} guilds")
    
    async def on_ready(self):
        print(f"🟢 {self.user} is online!")
        print(f"📊 Servers: {len(self.guilds)}")
        print(f"👥 Users: {sum(g.member_count for g in self.guilds)}")
        
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name=f",,help | {len(self.guilds)} servers"
            )
        )

bot = WingsForMyself()
bot.run(os.getenv("BOT_TOKEN"))