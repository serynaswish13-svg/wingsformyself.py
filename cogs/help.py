import discord
from discord.ext import commands
from discord.ui import Select, View
from datetime import datetime

# ========== HELPER FUNCTION ==========
def safe_avatar_url(user):
    if user and user.display_avatar and user.display_avatar.url:
        return user.display_avatar.url
    return "https://cdn.discordapp.com/embed/avatars/0.png"

# ========== DROPDOWN HELP VIEW ==========
class HelpSelect(Select):
    def __init__(self, categories):
        options = [
            discord.SelectOption(label=name, description=cat['description'][:100], emoji=cat.get('emoji', '📄'))
            for name, cat in categories.items()
        ]
        super().__init__(placeholder="Select a category...", options=options, row=0)
        self.categories = categories

    async def callback(self, interaction):
        cat = self.categories[self.values[0]]
        lines = [f"```\n{cat['description'].upper()}\n{'-'*30}"]
        for cmd, desc in cat['commands'][:20]:
            lines.append(f"> ,,{cmd:<20} {desc}")
        if len(cat['commands']) > 20:
            lines.append(f"\n> +{len(cat['commands'])-20} more commands")
        lines.append("```")
        
        embed = discord.Embed(
            title=f"🍃 {self.values[0]}",
            description="\n".join(lines),
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.set_footer(text="Use ,,help for main menu")
        await interaction.response.edit_message(embed=embed, view=self.view)

class HelpView(View):
    def __init__(self, categories):
        super().__init__(timeout=120)
        self.add_item(HelpSelect(categories))
        self.categories = categories

    @discord.ui.button(label="🏠 Home", style=discord.ButtonStyle.success, row=1)
    async def home(self, interaction, button):
        await self.show_home(interaction)

    @discord.ui.button(label="❌ Close", style=discord.ButtonStyle.danger, row=1)
    async def close(self, interaction, button):
        await interaction.message.delete()
        await interaction.response.send_message("🍃 Menu closed.", ephemeral=True, delete_after=3)

    async def show_home(self, interaction):
        embed = discord.Embed(
            title="🍃 WingsForMyself",
            description=f"```\nServers: {len(interaction.client.guilds)}\nCommands: 150+\nCategories: {len(self.categories)}\nPrefix: ,,\nSlash: /\n```\nSelect a category from the dropdown.",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.set_thumbnail(url=safe_avatar_url(interaction.client.user))
        embed.set_footer(text=f"Requested by {interaction.user.name}")
        await interaction.response.edit_message(embed=embed, view=self)

# ========== HELP COG ==========
class HelpCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="help")
    async def help_command(self, ctx):
        """Show bot help menu"""
        
        categories = {
            "📊 Stats": {
                "emoji": "📊",
                "description": "Statistics & Information",
                "commands": [
                    ("stats", "User stats with dropdown"),
                    ("si", "Server information"),
                    ("av", "User avatar"),
                    ("sav", "Server icon"),
                    ("banner", "User banner"),
                    ("sbanner", "Server banner"),
                    ("userinfo", "Detailed user info"),
                    ("ping", "Bot latency"),
                    ("uptime", "Bot uptime"),
                ]
            },
            "🛡️ Moderation": {
                "emoji": "🛡️",
                "description": "Moderation Tools",
                "commands": [
                    ("ban", "Ban a user"),
                    ("softban", "Ban & unban (clears messages)"),
                    ("hardban", "Permanent ban with tracking"),
                    ("unhardban", "Remove hardban by ID"),
                    ("kick", "Kick a user"),
                    ("timeout", "Timeout a user"),
                    ("unmute", "Remove timeout"),
                    ("rmute", "Reaction mute (can't send messages)"),
                    ("imute", "Image mute (can't send images)"),
                    ("unrmute", "Remove reaction mute"),
                    ("unimute", "Remove image mute"),
                    ("cmute", "Mute user in current channel only"),
                    ("cunmute", "Unmute user in current channel"),
                    ("cmuteinfo", "Check channel mute status"),
                    ("cmutelist", "List muted users in channel"),
                    ("jail", "Jail a user"),
                    ("unjail", "Release from jail"),
                    ("jailtoggle", "Toggle jail role stripping"),
                    ("warn", "Warn a user"),
                    ("warnings", "View user warnings"),
                    ("clearwarns", "Clear user warns"),
                    ("purge", "Delete messages"),
                    ("slowmode", "Set slowmode delay"),
                    ("lock", "Lock channel"),
                    ("unlock", "Unlock channel"),
                    ("modsetup", "Auto setup moderation system"),
                ]
            },
            "🤖 AutoMod": {
                "emoji": "🤖",
                "description": "Automatic Moderation",
                "commands": [
                    ("am status", "Show automod status"),
                    ("am nsfw on/off", "Toggle NSFW filter"),
                    ("am spam on/off", "Toggle spam filter"),
                    ("am caps on/off", "Toggle caps filter"),
                    ("am links on/off", "Toggle link filter"),
                    ("am invites on/off", "Toggle invite filter"),
                    ("am blacklist on/off", "Toggle word blacklist"),
                    ("am nsfwpunish", "Set NSFW punishment (delete/mute/kick/ban)"),
                    ("am spamthreshold", "Set spam threshold (2-20)"),
                    ("am spamaction", "Set spam action (delete/mute/kick/ban)"),
                    ("wl add", "Whitelist user/role/channel"),
                    ("wl remove", "Remove from whitelist"),
                    ("wl list", "List whitelisted items"),
                    ("bl add", "Blacklist user/role/channel"),
                    ("bl remove", "Remove from blacklist"),
                    ("bl list", "List blacklisted items"),
                ]
            },
            "🎙️ Voice": {
                "emoji": "🎙️",
                "description": "Temporary Voice Channels",
                "commands": [
                    ("vc", "Show all VC commands"),
                    ("vc setup", "Setup VC system (admin)"),
                    ("vc create", "Create your own VC"),
                    ("vc lock", "Lock your VC"),
                    ("vc unlock", "Unlock your VC"),
                    ("vc rename", "Rename your VC"),
                    ("vc limit", "Set user limit"),
                    ("vc bitrate", "Set bitrate (8-384)"),
                    ("vc transfer", "Transfer ownership"),
                    ("vc claim", "Claim empty VC"),
                    ("vc kick", "Kick from VC"),
                    ("vc info", "Show VC info"),
                ]
            },
            "💰 Economy": {
                "emoji": "💰",
                "description": "Economy System",
                "commands": [
                    ("bal", "Check balance"),
                    ("daily", "Daily reward"),
                    ("work", "Work for coins"),
                    ("deposit", "Deposit to bank"),
                    ("withdraw", "Withdraw from bank"),
                    ("give", "Give coins to user"),
                    ("rob", "Rob a user"),
                ]
            },
            "📈 Leveling": {
                "emoji": "📈",
                "description": "Leveling System",
                "commands": [
                    ("rank", "Check your rank"),
                    ("lb", "Leaderboard"),
                    ("lc", "Level config (xp/cooldown/channel/dm)"),
                ]
            },
            "🎭 Roles": {
                "emoji": "🎭",
                "description": "Role Management",
                "commands": [
                    ("r give", "Give a role to user"),
                    ("r take", "Remove role from user"),
                    ("autorole", "Auto role on join"),
                    ("wl", "Set welcome channel"),
                    ("farewell", "Set goodbye channel"),
                ]
            },
            "⚡ Activity": {
                "emoji": "⚡",
                "description": "Activity Roles",
                "commands": [
                    ("ar add", "Add activity role"),
                    ("ar remove", "Remove activity role"),
                    ("ar check", "Check user progress"),
                ]
            },
            "😊 Reactions": {
                "emoji": "😊",
                "description": "Reaction Roles",
                "commands": [
                    ("rr", "Create reaction role"),
                    ("rrremove", "Remove reaction role"),
                    ("rrclear", "Clear all reaction roles"),
                    ("reactionrolelist", "List reaction roles"),
                    ("pop", "Popularity system on/off"),
                    ("popstats", "Popularity stats"),
                ]
            },
            "🔗 Webhooks": {
                "emoji": "🔗",
                "description": "Webhook Manager",
                "commands": [
                    ("webhook", "Webhook control panel"),
                    ("whcreate", "Create webhook"),
                    ("whsend", "Send via webhook"),
                    ("whlist", "List webhooks"),
                ]
            },
            "🎵 Music": {
                "emoji": "🎵",
                "description": "YouTube & SoundCloud Music",
                "commands": [
                    ("play", "Play a song from YouTube or SoundCloud"),
                    ("stop", "Stop music and leave VC"),
                    ("pause", "Pause current song"),
                    ("resume", "Resume paused song"),
                    ("skip", "Skip to next song"),
                    ("queue", "Show song queue"),
                    ("np", "Now playing"),
                    ("loop", "Toggle loop mode"),
                    ("volume", "Set volume (0-100)"),
                ]
            },
            "🔧 Utility": {
                "emoji": "🔧",
                "description": "Utility Commands",
                "commands": [
                    ("snipe", "Snipe deleted message"),
                    ("es", "Edit snipe"),
                    ("clearsnipe", "Clear snipe cache"),
                    ("afk", "Set AFK status"),
                    ("remind", "Set a reminder"),
                    ("dashboard", "Web dashboard link"),
                    ("embed", "Send custom embed"),
                    ("invite", "Invite the bot"),
                    ("autopublish", "Auto publish announcements"),
                ]
            },
            "🍃 Vanity": {
                "emoji": "🍃",
                "description": "Vanity URL System",
                "commands": [
                    ("vanity", "Vanity URL manager"),
                ]
            },
            "📝 Forms": {
                "emoji": "📝",
                "description": "Application Forms",
                "commands": [
                    ("form", "Create application form"),
                ]
            },
            "📋 Sticky": {
                "emoji": "📋",
                "description": "Sticky Messages",
                "commands": [
                    ("sticky", "Sticky message manager"),
                ]
            },
            "🤖 Auto": {
                "emoji": "🤖",
                "description": "Auto Features",
                "commands": [
                    ("giveaway", "Create giveaway"),
                    ("schedule", "Schedule messages"),
                ]
            },
            "🎁 Booster": {
                "emoji": "🎁",
                "description": "Booster Perks",
                "commands": [
                    ("booster", "Booster info"),
                    ("boosterc", "Booster channel"),
                    ("boosterlist", "List boosters"),
                    ("boosterd", "Booster role"),
                ]
            },
            "⚙️ Settings": {
                "emoji": "⚙️",
                "description": "Server Settings",
                "commands": [
                    ("settings prefix", "Change bot prefix"),
                    ("settings aliases", "Manage command aliases"),
                    ("settings info", "View server settings"),
                    ("settings menu", "Interactive settings menu"),
                ]
            }
        }
        
        view = HelpView(categories)
        embed = discord.Embed(
            title="🍃 WingsForMyself Help",
            description=f"```\nPrefix: ,,\nSlash: /\nTotal Commands: 150+\nCategories: {len(categories)}\n\nSelect a category from the dropdown\nEach category shows available commands\n```",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.set_thumbnail(url=safe_avatar_url(self.bot.user))
        embed.set_footer(text=f"Requested by {ctx.author.name}", icon_url=safe_avatar_url(ctx.author))
        
        await ctx.send(embed=embed, view=view)

async def setup(bot):
    await bot.add_cog(HelpCog(bot))