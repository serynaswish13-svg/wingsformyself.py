import discord
from discord.ext import commands
from discord.ui import Select, View, Modal, TextInput
from systems.database import Database
from utils.embeds import EmbedBuilder
from config import Colors
from datetime import datetime, timedelta
import asyncio

# Spam tracking cache
spam_cache = {}

class SecuritySelect(Select):
    def __init__(self, ctx):
        self.ctx = ctx
        options = [
            discord.SelectOption(label="Anti‑Spam", emoji="💬", description="Configure spam detection & thresholds"),
            discord.SelectOption(label="Anti‑Caps", emoji="🔠", description="Configure excessive caps filter"),
            discord.SelectOption(label="Anti‑Links", emoji="🔗", description="Configure link blocking"),
            discord.SelectOption(label="Anti‑Invites", emoji="🚫", description="Configure invite blocking"),
            discord.SelectOption(label="View Settings", emoji="📋", description="Show current automod configuration"),
        ]
        super().__init__(placeholder="Choose an automod module...", options=options)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user != self.ctx.author:
            return await interaction.response.send_message("Not your menu!", ephemeral=True)
        selection = self.values[0]
        if selection == "View Settings":
            await self.ctx.invoke(self.ctx.bot.get_command("automod"))
        elif selection == "Anti‑Spam":
            modal = SpamConfigModal(self.ctx)
            await interaction.response.send_modal(modal)
        elif selection == "Anti‑Caps":
            modal = CapsConfigModal(self.ctx)
            await interaction.response.send_modal(modal)
        elif selection == "Anti‑Links":
            modal = LinksConfigModal(self.ctx)
            await interaction.response.send_modal(modal)
        elif selection == "Anti‑Invites":
            modal = InvitesConfigModal(self.ctx)
            await interaction.response.send_modal(modal)

class SpamConfigModal(Modal, title="Anti‑Spam Configuration"):
    threshold = TextInput(label="Messages per 5 seconds to trigger", placeholder="e.g. 5", required=True)
    punish_action = TextInput(label="Punishment (delete/mute/kick/ban)", placeholder="delete", required=False, default="delete")
    mute_duration = TextInput(label="Mute duration (if punishment=mute)", placeholder="e.g. 10m", required=False, default="10m")
    delete_message = TextInput(label="Auto‑delete trigger message? (yes/no)", placeholder="yes", required=False, default="yes")
    custom_message = TextInput(label="Custom warning message", placeholder="Slow down!", required=False, default="Please stop spamming.")

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx

    async def on_submit(self, interaction: discord.Interaction):
        db = Database()
        # Store spam config
        for setting, value in [
            ("spam_threshold", self.threshold.value),
            ("spam_punish", self.punish_action.value),
            ("spam_mute_duration", self.mute_duration.value),
            ("spam_delete", "1" if self.delete_message.value.lower() == "yes" else "0"),
            ("spam_message", self.custom_message.value),
        ]:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?)",
                (self.ctx.guild.id, setting, value)
            )
        await db.close()
        await interaction.response.send_message(embed=EmbedBuilder.success("Spam filter configured"), ephemeral=True)

class CapsConfigModal(Modal, title="Anti‑Caps Configuration"):
    threshold = TextInput(label="Minimum caps length to trigger", placeholder="e.g. 10", required=True)
    percentage = TextInput(label="Caps percentage (e.g. 70)", placeholder="70", required=False, default="70")
    delete_message = TextInput(label="Auto‑delete? (yes/no)", placeholder="yes", required=False, default="yes")
    custom_message = TextInput(label="Custom warning message", placeholder="Too many caps!", required=False, default="Please don't use excessive caps.")

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx

    async def on_submit(self, interaction: discord.Interaction):
        db = Database()
        for setting, value in [
            ("caps_threshold", self.threshold.value),
            ("caps_percentage", self.percentage.value),
            ("caps_delete", "1" if self.delete_message.value.lower() == "yes" else "0"),
            ("caps_message", self.custom_message.value),
        ]:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?)",
                (self.ctx.guild.id, setting, value)
            )
        await db.close()
        await interaction.response.send_message(embed=EmbedBuilder.success("Caps filter configured"), ephemeral=True)

class LinksConfigModal(Modal, title="Anti‑Links Configuration"):
    delete_message = TextInput(label="Auto‑delete? (yes/no)", placeholder="yes", required=False, default="yes")
    custom_message = TextInput(label="Custom warning message", placeholder="No links allowed!", required=False, default="Links are not allowed here.")
    whitelist = TextInput(label="Whitelisted roles (comma separated IDs)", placeholder="Leave blank for none", required=False)

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx

    async def on_submit(self, interaction: discord.Interaction):
        db = Database()
        for setting, value in [
            ("links_delete", "1" if self.delete_message.value.lower() == "yes" else "0"),
            ("links_message", self.custom_message.value),
            ("links_whitelist", self.whitelist.value),
        ]:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?)",
                (self.ctx.guild.id, setting, value)
            )
        await db.close()
        await interaction.response.send_message(embed=EmbedBuilder.success("Links filter configured"), ephemeral=True)

class InvitesConfigModal(Modal, title="Anti‑Invites Configuration"):
    delete_message = TextInput(label="Auto‑delete? (yes/no)", placeholder="yes", required=False, default="yes")
    custom_message = TextInput(label="Custom warning message", placeholder="No invites!", required=False, default="Discord invites are not allowed.")
    whitelist = TextInput(label="Whitelisted roles (comma separated IDs)", placeholder="Leave blank for none", required=False)

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx

    async def on_submit(self, interaction: discord.Interaction):
        db = Database()
        for setting, value in [
            ("invites_delete", "1" if self.delete_message.value.lower() == "yes" else "0"),
            ("invites_message", self.custom_message.value),
            ("invites_whitelist", self.whitelist.value),
        ]:
            await db.execute(
                "INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?)",
                (self.ctx.guild.id, setting, value)
            )
        await db.close()
        await interaction.response.send_message(embed=EmbedBuilder.success("Invites filter configured"), ephemeral=True)

class Security(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # ========== Main UI ==========
    @commands.hybrid_command(name="automod")
    @commands.has_permissions(manage_guild=True)
    async def automod_ui(self, ctx):
        """Open the automod configuration panel."""
        embed = discord.Embed(title="🛡️ Auto‑Moderation", description="Select a module to configure:", color=Colors.SECURITY)
        view = View(timeout=120)
        view.add_item(SecuritySelect(ctx))
        await ctx.send(embed=embed, view=view, ephemeral=True)

    # ========== Toggle commands (quick) ==========
    @commands.hybrid_command(name="antispam", hidden=True)
    @commands.has_permissions(manage_guild=True)
    async def antispam_toggle(self, ctx):
        db = Database()
        current = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='antispam'", (ctx.guild.id,))
        new_state = "0" if (current and current['value'] == "1") else "1"
        await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id, setting, value) VALUES (?, 'antispam', ?)", (ctx.guild.id, new_state))
        await db.close()
        await ctx.send(embed=EmbedBuilder.success("Anti‑Spam", "Enabled" if new_state == "1" else "Disabled"))

    # ========== Message Listener ==========
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        db = Database()

        # Anti‑Spam
        antispam = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='antispam'", (message.guild.id,))
        if antispam and antispam['value'] == "1":
            await self.check_spam(message)

        # Anti‑Caps
        caps_config = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_threshold'", (message.guild.id,))
        if caps_config:
            threshold = int(caps_config['value'])
            if len(message.content) >= threshold:
                caps_percentage = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_percentage'", (message.guild.id,))
                required = int(caps_percentage['value']) if caps_percentage else 70
                caps_count = sum(1 for c in message.content if c.isupper())
                if len(message.content) > 0 and (caps_count / len(message.content)) * 100 >= required:
                    delete = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_delete'", (message.guild.id,))
                    if delete and delete['value'] == "1":
                        try:
                            await message.delete()
                        except:
                            pass
                    msg = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_message'", (message.guild.id,))
                    warning = msg['value'] if msg else "Please don't use excessive caps."
                    await message.channel.send(f"{message.author.mention} {warning}", delete_after=5)

        # Anti‑Links
        if "http" in message.content or "discord.gg" in message.content:
            whitelist = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='links_whitelist'", (message.guild.id,))
            if whitelist and whitelist['value']:
                allowed_roles = [int(r.strip()) for r in whitelist['value'].split(",") if r.strip().isdigit()]
                if any(role.id in allowed_roles for role in message.author.roles):
                    await db.close()
                    return
            if not message.author.guild_permissions.manage_messages:
                delete = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='links_delete'", (message.guild.id,))
                if delete and delete['value'] == "1":
                    try:
                        await message.delete()
                    except:
                        pass
                msg = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='links_message'", (message.guild.id,))
                warning = msg['value'] if msg else "Links are not allowed."
                await message.channel.send(f"{message.author.mention} {warning}", delete_after=5)

        # Anti‑Invites
        if "discord.gg/" in message.content:
            whitelist = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='invites_whitelist'", (message.guild.id,))
            if whitelist and whitelist['value']:
                allowed_roles = [int(r.strip()) for r in whitelist['value'].split(",") if r.strip().isdigit()]
                if any(role.id in allowed_roles for role in message.author.roles):
                    await db.close()
                    return
            if not message.author.guild_permissions.manage_messages:
                delete = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='invites_delete'", (message.guild.id,))
                if delete and delete['value'] == "1":
                    try:
                        await message.delete()
                    except:
                        pass
                msg = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='invites_message'", (message.guild.id,))
                warning = msg['value'] if msg else "Invites are not allowed."
                await message.channel.send(f"{message.author.mention} {warning}", delete_after=5)

        await db.close()

    async def check_spam(self, message):
        guild = message.guild.id
        user = message.author.id
        now = datetime.utcnow()
        key = f"{guild}-{user}"

        db = Database()
        threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_threshold'", (guild,))
        limit = int(threshold['value']) if threshold else 5

        punish = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_punish'", (guild,))
        action = punish['value'] if punish else "delete"

        mute_dur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_mute_duration'", (guild,))
        mute_duration = mute_dur['value'] if mute_dur else "10m"

        delete_setting = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_delete'", (guild,))
        delete_msg = delete_setting['value'] == "1" if delete_setting else True

        custom_msg = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_message'", (guild,))
        warning = custom_msg['value'] if custom_msg else "Please stop spamming."
        await db.close()

        if key not in spam_cache:
            spam_cache[key] = []

        # Remove timestamps older than 5 seconds
        spam_cache[key] = [t for t in spam_cache[key] if (now - t).total_seconds() < 5]
        spam_cache[key].append(now)

        if len(spam_cache[key]) >= limit:
            spam_cache[key] = []
            if action == "delete" and delete_msg:
                try:
                    await message.delete()
                except:
                    pass
            elif action == "mute":
                from utils.formatters import parse_duration
                seconds = parse_duration(mute_duration)
                if seconds:
                    until = discord.utils.utcnow() + timedelta(seconds=seconds)
                    try:
                        await message.author.timeout(until, reason="Spam")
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
            await message.channel.send(f"{message.author.mention} {warning}", delete_after=5)

async def setup(bot):
    await bot.add_cog(Security(bot))