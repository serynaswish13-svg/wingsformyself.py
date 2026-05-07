import discord
from discord.ext import commands
from discord.ui import Select, View, Modal, TextInput
from systems.database import Database
from config import Colors
from datetime import datetime, timedelta
from utils.formatters import parse_duration

spam_cache = {}

class SecuritySelect(Select):
    def __init__(self, ctx):
        self.ctx = ctx
        options = [
            discord.SelectOption(label="Anti-Spam", description="Configure spam detection & thresholds"),
            discord.SelectOption(label="Anti-Caps", description="Configure excessive caps filter"),
            discord.SelectOption(label="Anti-Links", description="Configure link blocking"),
            discord.SelectOption(label="Anti-Invites", description="Configure invite blocking"),
            discord.SelectOption(label="View Settings", description="Show current configuration"),
        ]
        super().__init__(placeholder="Choose a module to configure...", options=options)

    async def callback(self, interaction):
        if interaction.user != self.ctx.author:
            return await interaction.response.send_message("Not your menu.", ephemeral=True)
        selection = self.values[0]
        if selection == "View Settings":
            await self.ctx.invoke(self.ctx.bot.get_command("automod"))
        elif selection == "Anti-Spam":
            await interaction.response.send_modal(SpamConfigModal(self.ctx))
        elif selection == "Anti-Caps":
            await interaction.response.send_modal(CapsConfigModal(self.ctx))
        elif selection == "Anti-Links":
            await interaction.response.send_modal(LinksConfigModal(self.ctx))
        elif selection == "Anti-Invites":
            await interaction.response.send_modal(InvitesConfigModal(self.ctx))

class SpamConfigModal(Modal, title="Anti-Spam"):
    threshold = TextInput(label="Messages per 5 seconds", placeholder="5", required=True)
    action = TextInput(label="Punishment: delete/mute/kick/ban", placeholder="delete", default="delete")
    duration = TextInput(label="Mute duration (if action=mute)", placeholder="10m", default="10m")
    delete = TextInput(label="Delete triggers? yes/no", placeholder="yes", default="yes")
    warn = TextInput(label="Warning message", placeholder="Stop spamming.", default="Stop spamming.")

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx

    async def on_submit(self, interaction):
        db = Database()
        for k, v in [("spam_threshold", self.threshold.value), ("spam_action", self.action.value),
                     ("spam_duration", self.duration.value), ("spam_delete", "1" if self.delete.value.lower() == "yes" else "0"),
                     ("spam_warning", self.warn.value)]:
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (self.ctx.guild.id, k, v))
        await db.close()
        await interaction.response.send_message("Spam filter configured.", ephemeral=True)

class CapsConfigModal(Modal, title="Anti-Caps"):
    threshold = TextInput(label="Minimum message length", placeholder="10", required=True)
    percent = TextInput(label="Caps percentage (e.g. 70)", placeholder="70", default="70")
    delete = TextInput(label="Delete triggers? yes/no", placeholder="yes", default="yes")
    warn = TextInput(label="Warning message", placeholder="Too many caps.", default="Too many caps.")

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx

    async def on_submit(self, interaction):
        db = Database()
        for k, v in [("caps_threshold", self.threshold.value), ("caps_percent", self.percent.value),
                     ("caps_delete", "1" if self.delete.value.lower() == "yes" else "0"), ("caps_warning", self.warn.value)]:
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (self.ctx.guild.id, k, v))
        await db.close()
        await interaction.response.send_message("Caps filter configured.", ephemeral=True)

class LinksConfigModal(Modal, title="Anti-Links"):
    delete = TextInput(label="Delete triggers? yes/no", placeholder="yes", default="yes")
    warn = TextInput(label="Warning message", placeholder="No links allowed.", default="No links allowed.")
    whitelist = TextInput(label="Whitelisted role IDs (comma)", placeholder="", required=False)

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx

    async def on_submit(self, interaction):
        db = Database()
        for k, v in [("links_delete", "1" if self.delete.value.lower() == "yes" else "0"), ("links_warning", self.warn.value), ("links_whitelist", self.whitelist.value)]:
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (self.ctx.guild.id, k, v))
        await db.close()
        await interaction.response.send_message("Links filter configured.", ephemeral=True)

class InvitesConfigModal(Modal, title="Anti-Invites"):
    delete = TextInput(label="Delete triggers? yes/no", placeholder="yes", default="yes")
    warn = TextInput(label="Warning message", placeholder="No invites.", default="No invites.")
    whitelist = TextInput(label="Whitelisted role IDs (comma)", placeholder="", required=False)

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx

    async def on_submit(self, interaction):
        db = Database()
        for k, v in [("invites_delete", "1" if self.delete.value.lower() == "yes" else "0"), ("invites_warning", self.warn.value), ("invites_whitelist", self.whitelist.value)]:
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (self.ctx.guild.id, k, v))
        await db.close()
        await interaction.response.send_message("Invites filter configured.", ephemeral=True)

class Security(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(name="automod")
    @commands.has_permissions(manage_guild=True)
    async def automod(self, ctx):
        embed = discord.Embed(title="Automod Configuration", color=Colors.SECURITY)
        embed.description = "Select a module below to configure."
        view = View(timeout=120)
        view.add_item(SecuritySelect(ctx))
        await ctx.send(embed=embed, view=view, ephemeral=True)

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        db = Database()

        # Anti-Spam (always active if configured)
        await self.check_spam(message)

        # Caps
        caps_threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_threshold'", (message.guild.id,))
        if caps_threshold and len(message.content) >= int(caps_threshold['value']):
            percent = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_percent'", (message.guild.id,))
            required = int(percent['value']) if percent else 70
            caps = sum(1 for c in message.content if c.isupper())
            if len(message.content) > 0 and (caps / len(message.content)) * 100 >= required:
                if await self._should_delete(message.guild.id, "caps_delete"):
                    try:
                        await message.delete()
                    except:
                        pass
                await self._warn(message, "caps_warning", "Too many caps.")

        # Links
        if "http" in message.content or "discord.gg" in message.content:
            if await self._is_whitelisted(message, "links_whitelist") or message.author.guild_permissions.manage_messages:
                pass
            else:
                if await self._should_delete(message.guild.id, "links_delete"):
                    try:
                        await message.delete()
                    except:
                        pass
                await self._warn(message, "links_warning", "Links not allowed.")

        # Invites
        if "discord.gg/" in message.content:
            if await self._is_whitelisted(message, "invites_whitelist") or message.author.guild_permissions.manage_messages:
                pass
            else:
                if await self._should_delete(message.guild.id, "invites_delete"):
                    try:
                        await message.delete()
                    except:
                        pass
                await self._warn(message, "invites_warning", "Invites not allowed.")

        await db.close()

    async def check_spam(self, message):
        key = f"{message.guild.id}-{message.author.id}"
        now = datetime.utcnow()
        db = Database()
        threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_threshold'", (message.guild.id,))
        if not threshold:
            return
        limit = int(threshold['value'])
        if key not in spam_cache:
            spam_cache[key] = []
        spam_cache[key] = [t for t in spam_cache[key] if (now - t).total_seconds() < 5]
        spam_cache[key].append(now)
        if len(spam_cache[key]) >= limit:
            spam_cache[key] = []
            action = (await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_action'", (message.guild.id,)))
            action = action['value'] if action else "delete"
            delete_setting = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_delete'", (message.guild.id,))
            should_delete = delete_setting['value'] == "1" if delete_setting else True
            if action == "delete" and should_delete:
                try:
                    await message.delete()
                except:
                    pass
            elif action == "mute":
                dur = (await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_duration'", (message.guild.id,)))
                secs = parse_duration(dur['value']) if dur else 600
                if secs:
                    try:
                        await message.author.timeout(discord.utils.utcnow() + timedelta(seconds=secs), reason="Spam")
                    except:
                        pass
            elif action == "kick":
                try:
                    await message.author.kick(reason="Spam")
                except:
                    pass
            elif action == "ban":
                try:
                    await message.author.ban(reason="Spam", delete_message_days=1)
                except:
                    pass
            warn = (await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_warning'", (message.guild.id,)))
            await message.channel.send(f"{message.author.mention} {warn['value'] if warn else 'Stop spamming.'}", delete_after=5)
        await db.close()

    async def _should_delete(self, guild_id, setting):
        db = Database()
        row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (guild_id, setting))
        return row and row['value'] == "1"

    async def _warn(self, message, setting, default):
        db = Database()
        row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (message.guild.id, setting))
        text = row['value'] if row else default
        await message.channel.send(f"{message.author.mention} {text}", delete_after=5)

    async def _is_whitelisted(self, message, setting):
        db = Database()
        row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (message.guild.id, setting))
        if row and row['value']:
            allowed = [int(r.strip()) for r in row['value'].split(",") if r.strip().isdigit()]
            return any(role.id in allowed for role in message.author.roles)
        return False

async def setup(bot):
    await bot.add_cog(Security(bot))