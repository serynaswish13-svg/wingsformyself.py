import discord
from discord.ext import commands
from discord.ui import Select, View, Button
from datetime import datetime
from typing import Dict, List, Tuple, Optional, Any

# ========== HELPER FUNCTION ==========
def safe_avatar_url(user: Optional[discord.abc.User]) -> str:
    """Safely get avatar URL with fallback"""
    try:
        if user and user.display_avatar and user.display_avatar.url:
            return user.display_avatar.url
    except Exception:
        pass
    return "https://cdn.discordapp.com/embed/avatars/0.png"

# ========== DROPDOWN HELP VIEW ==========
class HelpSelect(Select):
    """Dropdown for selecting help categories"""
    
    def __init__(self, categories: Dict[str, Dict[str, Any]]):
        # Truncate descriptions to 100 chars for Discord limits
        options = []
        for name, cat in categories.items():
            desc = cat.get('description', 'No description')[:100]
            options.append(discord.SelectOption(label=name, description=desc))
        
        super().__init__(
            placeholder="📚 SELECT A CATEGORY",
            options=options,
            row=0,
            custom_id="help_select"
        )
        self.categories = categories

    async def callback(self, interaction: discord.Interaction):
        """Handle category selection"""
        selected = self.values[0]
        cat = self.categories.get(selected, {})
        
        # Build command list
        commands_list = cat.get('commands', [])
        
        # Format output
        lines = []
        lines.append(f"```ansi")
        lines.append(f"\x1b[1;32m{selected.upper()}\x1b[0m")
        lines.append(f"\x1b[2;37m{'-' * 30}\x1b[0m")
        
        for cmd, desc in commands_list[:25]:  # Max 25 per page
            lines.append(f"\x1b[1;36m,,{cmd:<18}\x1b[0m {desc}")
        
        if len(commands_list) > 25:
            remaining = len(commands_list) - 25
            lines.append(f"\n\x1b[2;37m+ {remaining} more commands (use /help)\x1b[0m")
        
        lines.append("```")
        
        embed = discord.Embed(
            title=f"📁 {selected}",
            description="\n".join(lines),
            color=0x2d8a4e,  # Wings green
            timestamp=datetime.utcnow()
        )
        embed.set_footer(text="Use ,,help or /help for main menu")
        
        # Update the view to keep it interactive
        await interaction.response.edit_message(embed=embed, view=self.view)


class HelpView(View):
    """Main help view with navigation buttons"""
    
    def __init__(self, categories: Dict[str, Dict[str, Any]], bot: commands.Bot, author_id: int):
        super().__init__(timeout=120)
        self.add_item(HelpSelect(categories))
        self.categories = categories
        self.bot = bot
        self.author_id = author_id
        self.current_page = 0
        self.pages = self._build_pages()
        self.is_compact_mode = False

    def _build_pages(self) -> List[Dict[str, Any]]:
        """Build multi-page help for compact mode"""
        pages = []
        items = list(self.categories.items())
        page_size = 8  # Categories per page
        
        for i in range(0, len(items), page_size):
            page_items = items[i:i + page_size]
            pages.append({
                'items': page_items,
                'page': len(pages) + 1,
                'total': (len(items) + page_size - 1) // page_size
            })
        
        return pages

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        """Ensure only the help requester can use the buttons"""
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "❌ This help menu is not for you. Run `,,help` yourself!",
                ephemeral=True,
                delete_after=3
            )
            return False
        return True

    async def on_timeout(self):
        """Clean up when view times out"""
        for item in self.children:
            item.disabled = True
        try:
            await self.message.edit(view=self)
        except Exception:
            pass

    @discord.ui.button(label="🏠 HOME", style=discord.ButtonStyle.success, row=1, custom_id="help_home")
    async def home_button(self, interaction: discord.Interaction, button: Button):
        """Return to home menu"""
        embed = await self._build_home_embed()
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="📊 STATS", style=discord.ButtonStyle.primary, row=1, custom_id="help_stats")
    async def stats_button(self, interaction: discord.Interaction, button: Button):
        """Show bot statistics"""
        embed = await self._build_stats_embed()
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="🔍 COMPACT", style=discord.ButtonStyle.secondary, row=1, custom_id="help_compact")
    async def compact_button(self, interaction: discord.Interaction, button: Button):
        """Toggle compact mode"""
        self.is_compact_mode = not self.is_compact_mode
        button.label = "📖 DETAILED" if self.is_compact_mode else "🔍 COMPACT"
        
        if self.is_compact_mode:
            embed = await self._build_compact_embed()
        else:
            embed = await self._build_home_embed()
        
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="❌ CLOSE", style=discord.ButtonStyle.danger, row=1, custom_id="help_close")
    async def close_button(self, interaction: discord.Interaction, button: Button):
        """Close the help menu"""
        await interaction.message.delete()
        await interaction.response.send_message(
            "✅ Help menu closed.",
            ephemeral=True,
            delete_after=3
        )

    @discord.ui.button(label="◀", style=discord.ButtonStyle.secondary, row=2, custom_id="help_prev")
    async def prev_button(self, interaction: discord.Interaction, button: Button):
        """Previous page in compact mode"""
        if not self.is_compact_mode:
            return await interaction.response.send_message(
                "Switch to compact mode first!",
                ephemeral=True,
                delete_after=2
            )
        
        if self.current_page > 0:
            self.current_page -= 1
        else:
            self.current_page = len(self.pages) - 1
        
        embed = await self._build_compact_embed()
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="▶", style=discord.ButtonStyle.secondary, row=2, custom_id="help_next")
    async def next_button(self, interaction: discord.Interaction, button: Button):
        """Next page in compact mode"""
        if not self.is_compact_mode:
            return await interaction.response.send_message(
                "Switch to compact mode first!",
                ephemeral=True,
                delete_after=2
            )
        
        if self.current_page < len(self.pages) - 1:
            self.current_page += 1
        else:
            self.current_page = 0
        
        embed = await self._build_compact_embed()
        await interaction.response.edit_message(embed=embed, view=self)

    async def _build_home_embed(self) -> discord.Embed:
        """Build the main home embed"""
        total_commands = sum(len(cat.get('commands', [])) for cat in self.categories.values())
        
        embed = discord.Embed(
            title="🪽 WINGS FOR MYSELF",
            description=f"```ansi\n"
                        f"\x1b[1;32m╔════════════════════════════════╗\x1b[0m\n"
                        f"\x1b[1;32m║\x1b[0m       🎵 MUSIC • MODERATION       \x1b[1;32m║\x1b[0m\n"
                        f"\x1b[1;32m║\x1b[0m      📊 LEVELS • ECONOMY         \x1b[1;32m║\x1b[0m\n"
                        f"\x1b[1;32m╚════════════════════════════════╝\x1b[0m\n"
                        f"\n📊 **Stats**"
                        f"\n› Servers: {len(self.bot.guilds):,}"
                        f"\n› Commands: {total_commands:,}+"
                        f"\n› Categories: {len(self.categories)}"
                        f"\n\n📌 **Usage**"
                        f"\n› Prefix: `,,`"
                        f"\n› Slash: `/`"
                        f"\n\n🎯 **Quick Start**"
                        f"\n› `,,modsetup` - Auto setup moderation"
                        f"\n› `,,vc setup` - Setup voice channels"
                        f"\n› `,,settings menu` - Configure server"
                        f"\n```",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.set_thumbnail(url=safe_avatar_url(self.bot.user))
        embed.set_footer(
            text=f"Requested by {self.bot.get_user(self.author_id)}" if self.bot.get_user(self.author_id) else "Help Menu",
            icon_url=safe_avatar_url(self.bot.get_user(self.author_id))
        )
        
        return embed

    async def _build_stats_embed(self) -> discord.Embed:
        """Build statistics embed"""
        total_members = sum(guild.member_count or 0 for guild in self.bot.guilds)
        
        embed = discord.Embed(
            title="📊 BOT STATISTICS",
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        
        embed.add_field(name="🟢 Servers", value=f"```\n{len(self.bot.guilds):,}\n```", inline=True)
        embed.add_field(name="👥 Members", value=f"```\n{total_members:,}\n```", inline=True)
        embed.add_field(name="📁 Categories", value=f"```\n{len(self.categories)}\n```", inline=True)
        
        # Get cog count
        cog_count = len(self.bot.extensions)
        embed.add_field(name="🔧 Cogs", value=f"```\n{cog_count}\n```", inline=True)
        
        # Get uptime
        if hasattr(self.bot, 'start_time'):
            uptime = datetime.utcnow() - datetime.fromtimestamp(self.bot.start_time)
            days = uptime.days
            hours = uptime.seconds // 3600
            minutes = (uptime.seconds % 3600) // 60
            uptime_str = f"{days}d {hours}h {minutes}m"
        else:
            uptime_str = "Unknown"
        embed.add_field(name="⏱️ Uptime", value=f"```\n{uptime_str}\n```", inline=True)
        
        embed.set_footer(text="WingsForMyself Bot")
        embed.set_thumbnail(url=safe_avatar_url(self.bot.user))
        
        return embed

    async def _build_compact_embed(self) -> discord.Embed:
        """Build compact mode embed with category list"""
        page_data = self.pages[self.current_page]
        items = page_data['items']
        
        lines = []
        lines.append(f"```ansi")
        lines.append(f"\x1b[1;32m╔══════════════════════════════════════╗\x1b[0m")
        lines.append(f"\x1b[1;32m║\x1b[0m     COMMAND CATEGORIES (Page {self.current_page + 1}/{page_data['total']})     \x1b[1;32m║\x1b[0m")
        lines.append(f"\x1b[1;32m╚══════════════════════════════════════╝\x1b[0m")
        lines.append("")
        
        for cat_name, cat_data in items:
            cmd_count = len(cat_data.get('commands', []))
            desc = cat_data.get('description', '')[:40]
            lines.append(f"\x1b[1;36m📁 {cat_name:<18}\x1b[0m {cmd_count} commands")
            lines.append(f"   \x1b[2;37m{desc}\x1b[0m")
            lines.append("")
        
        lines.append(f"\n\x1b[2;37m💡 Select a category from the dropdown above!\x1b[0m")
        lines.append("```")
        
        embed = discord.Embed(
            title="🔍 COMPACT MODE",
            description="\n".join(lines),
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.set_footer(text="Use ◀ ▶ buttons to navigate | Dropdown for commands")
        
        return embed


# ========== HELP COG ==========
class HelpCog(commands.Cog):
    """Comprehensive help system for WingsForMyself"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        
    # Full categories dictionary with all commands
    CATEGORIES: Dict[str, Dict[str, Any]] = {
        "📊 STATS": {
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
        "🛡️ MODERATION": {
            "description": "Complete Moderation Tools",
            "commands": [
                ("ban", "Ban a user"),
                ("softban", "Ban & unban (clears messages)"),
                ("hardban", "Permanent ban with tracking"),
                ("unhardban", "Remove hardban by ID"),
                ("kick", "Kick a user"),
                ("timeout", "Timeout a user"),
                ("unmute", "Remove timeout"),
                ("rmute", "Reaction mute (can't send messages)"),
                ("unrmute", "Remove reaction mute"),
                ("imute", "Image mute (can't send images)"),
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
                ("purge", "Delete messages by amount"),
                ("c", "Quick purge with filters (@user/links/images/mentions)"),
                ("strip", "Strip all roles from user (optional auto-restore)"),
                ("stripdangerous", "Strip only admin/mod roles"),
                ("restore", "Restore stripped roles to user"),
                ("slowmode", "Set slowmode delay"),
                ("lock", "Lock channel"),
                ("unlock", "Unlock channel"),
                ("modsetup", "Auto setup moderation system"),
            ]
        },
        "🛡️ ANTI-NUKE": {
            "description": "Server protection",
            "commands": [
                ("an", "Show anti-nuke status"),
                ("an on", "Turn protection on (owner)"),
                ("an off", "Turn protection off (owner)"),
                ("an trust", "Trust a member or bot (owner)"),
                ("an threshold", "Set trip count (owner)"),
                ("an punish", "strip/kick/ban/none (owner)"),
                ("an lockdown", "Lock the server"),
                ("an unlock", "Undo a lockdown"),
                ("an logs", "Recent security events"),
            ]
        },
        "🤖 AUTOMOD": {
            "description": "Automatic Moderation Filters",
            "commands": [
                ("am status", "Show automod status"),
                ("am nsfw", "Toggle NSFW filter"),
                ("am spam", "Toggle spam filter"),
                ("am caps", "Toggle caps filter"),
                ("am links", "Toggle link filter"),
                ("am invites", "Toggle invite filter"),
                ("am blacklist", "Toggle word blacklist"),
                ("am nsfwpunish", "Set NSFW punishment"),
                ("am spamthreshold", "Set spam threshold (2-20)"),
                ("am spamaction", "Set spam action"),
                ("am exempt", "Toggle ignoring a member/role/channel"),
                ("am watch", "Toggle always scanning a member/role/channel"),
                ("am list", "Show ignored and watched"),
                ("am word", "Add/remove/list blacklisted words"),
                ("am test", "See which filter catches a message"),
            ]
        },
        "🎵 VOICE": {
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
        "💰 ECONOMY": {
            "description": "Economy & Currency System",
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
        "📈 LEVELING": {
            "description": "Leveling & XP System",
            "commands": [
                ("rank", "Check your rank"),
                ("lb", "Leaderboard"),
                ("lc", "Level config (xp/cooldown/channel/dm)"),
            ]
        },
        "🎭 ROLES": {
            "description": "Role Management",
            "commands": [
                ("r give", "Give a role to user"),
                ("r take", "Remove role from user"),
                ("autorole", "Auto role on join"),
                ("wl", "Set welcome channel"),
                ("farewell", "Set goodbye channel"),
            ]
        },
        "⚡ ACTIVITY": {
            "description": "Activity-Based Roles",
            "commands": [
                ("ar add", "Add activity role"),
                ("ar remove", "Remove activity role"),
                ("ar check", "Check user progress"),
            ]
        },
        "😊 REACTIONS": {
            "description": "Reaction Roles & Pop System",
            "commands": [
                ("rr", "Create reaction role"),
                ("rrremove", "Remove reaction role"),
                ("rrclear", "Clear all reaction roles"),
                ("reactionrolelist", "List reaction roles"),
                ("pop", "Popularity system on/off"),
                ("popstats", "Popularity stats"),
            ]
        },
        "🔗 WEBHOOKS": {
            "description": "Webhook Manager",
            "commands": [
                ("webhook", "Webhook control panel"),
                ("whcreate", "Create webhook"),
                ("whsend", "Send via webhook"),
                ("whlist", "List webhooks"),
            ]
        },
        "🎵 MUSIC": {
            "description": "YouTube & SoundCloud Music Player",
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
        "🔧 UTILITY": {
            "description": "Useful Utility Commands",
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
        "✨ VANITY": {
            "description": "Vanity URL System",
            "commands": [
                ("vanity", "Vanity URL manager"),
            ]
        },
        "📝 FORMS": {
            "description": "Application Forms",
            "commands": [
                ("form", "Create application form"),
            ]
        },
        "📌 STICKY": {
            "description": "Sticky Messages",
            "commands": [
                ("sticky", "Sticky message manager"),
            ]
        },
        "⏰ AUTO": {
            "description": "Auto Features",
            "commands": [
                ("giveaway", "Create giveaway"),
                ("schedule", "Schedule messages"),
            ]
        },
        "✨ BOOSTER": {
            "description": "Booster Perks",
            "commands": [
                ("booster", "Booster info"),
                ("boosterc", "Booster channel"),
                ("boosterlist", "List boosters"),
                ("boosterd", "Booster role"),
            ]
        },
        "⚙️ SETTINGS": {
            "description": "Server Settings",
            "commands": [
                ("settings prefix", "Change bot prefix"),
                ("settings aliases", "Manage command aliases"),
                ("settings info", "View server settings"),
                ("settings menu", "Interactive settings menu"),
            ]
        }
    }

    @commands.hybrid_command(name="help", aliases=["h", "commands"])
    async def help_command(self, ctx: commands.Context, *, category: str = None):
        """
        Show bot help menu
        
        Usage:
        ,,help           - Show full help menu
        ,,help moderation - Show specific category
        ,,help music     - Show music commands
        """
        
        # Handle specific category request
        if category:
            category_lower = category.lower()
            for cat_name, cat_data in self.CATEGORIES.items():
                # Strip emojis from category name for comparison
                clean_name = cat_name.split(' ', 1)[-1] if ' ' in cat_name else cat_name
                if category_lower in clean_name.lower() or category_lower in cat_name.lower():
                    await self._show_category_help(ctx, cat_name, cat_data)
                    return
            
            await ctx.send(f"❌ Category `{category}` not found. Use `,,help` to see all categories.", ephemeral=True)
            return
        
        # Show full interactive help
        view = HelpView(self.CATEGORIES, self.bot, ctx.author.id)
        embed = await view._build_home_embed()
        
        message = await ctx.send(embed=embed, view=view)
        view.message = message

    async def _show_category_help(self, ctx: commands.Context, category_name: str, category_data: Dict):
        """Show help for a specific category"""
        commands_list = category_data.get('commands', [])
        
        lines = []
        lines.append(f"```ansi")
        lines.append(f"\x1b[1;32m{category_name.upper()}\x1b[0m")
        lines.append(f"\x1b[2;37m{category_data.get('description', '')}\x1b[0m")
        lines.append(f"\x1b[2;37m{'-' * 40}\x1b[0m")
        
        for cmd, desc in commands_list:
            lines.append(f"\x1b[1;36m,,{cmd:<22}\x1b[0m {desc}")
        
        lines.append(f"\n\x1b[2;37m💡 Use /{commands_list[0][0] if commands_list else 'help'} for slash commands\x1b[0m")
        lines.append("```")
        
        embed = discord.Embed(
            title=f"📁 {category_name}",
            description="\n".join(lines),
            color=0x2d8a4e,
            timestamp=datetime.utcnow()
        )
        embed.set_footer(text=f"Requested by {ctx.author.name}", icon_url=safe_avatar_url(ctx.author))
        
        await ctx.send(embed=embed)

    @commands.command(name="ping")
    async def ping(self, ctx: commands.Context):
        """Check bot latency"""
        latency = round(self.bot.latency * 1000)
        
        if latency < 50:
            color = 0x57f287  # Green
            status = "🟢 Excellent"
        elif latency < 150:
            color = 0xfee75c  # Yellow
            status = "🟡 Good"
        else:
            color = 0xed4245  # Red
            status = "🔴 Poor"
        
        embed = discord.Embed(
            title="🏓 Pong!",
            description=f"```\nLatency: {latency}ms\nStatus: {status}\n```",
            color=color,
            timestamp=datetime.utcnow()
        )
        await ctx.send(embed=embed)

    @commands.command(name="uptime")
    async def uptime(self, ctx: commands.Context):
        """Show bot uptime"""
        if hasattr(self.bot, 'start_time'):
            uptime_seconds = datetime.utcnow().timestamp() - self.bot.start_time
            days = int(uptime_seconds // 86400)
            hours = int((uptime_seconds % 86400) // 3600)
            minutes = int((uptime_seconds % 3600) // 60)
            seconds = int(uptime_seconds % 60)
            
            embed = discord.Embed(
                title="⏱️ Bot Uptime",
                description=f"```\n{days}d {hours}h {minutes}m {seconds}s\n```",
                color=0x2d8a4e,
                timestamp=datetime.utcnow()
            )
            await ctx.send(embed=embed)
        else:
            await ctx.send("❌ Uptime tracking not available")

    @commands.command(name="invite")
    async def invite(self, ctx: commands.Context):
        """Get bot invite link"""
        if self.bot.user:
            invite_url = f"https://discord.com/api/oauth2/authorize?client_id={self.bot.user.id}&permissions=8&scope=bot%20applications.commands"
            
            embed = discord.Embed(
                title="✨ Invite WingsForMyself",
                description=f"[Click here to invite me to your server!]({invite_url})\n\n"
                            f"**Permissions:** Administrator\n"
                            f"**Slash Commands:** Supported\n"
                            f"**Support Server:** Coming soon",
                color=0x2d8a4e,
                timestamp=datetime.utcnow()
            )
            embed.set_thumbnail(url=safe_avatar_url(self.bot.user))
            await ctx.send(embed=embed)


# ========== SETUP FUNCTION ==========
async def setup(bot: commands.Bot):
    """Setup function for loading the cog"""
    await bot.add_cog(HelpCog(bot))
    print("✅ Help cog loaded")