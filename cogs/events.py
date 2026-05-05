import discord
from discord.ext import commands
from systems.database import Database
from utils.embeds import EmbedBuilder
from config import Colors
from datetime import datetime
import random

class Events(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.join_cooldowns = {}
        self.invite_cache = {}

    @commands.Cog.listener()
    async def on_guild_join(self, guild):
        """Bot joins a new server."""
        db = Database()
        await db.execute(
            "INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)",
            (guild.id,)
        )
        await db.close()
        
        # Try to find a good channel to send intro message
        target_channel = None
        for channel in guild.text_channels:
            if channel.permissions_for(guild.me).send_messages:
                target_channel = channel
                break
        
        if target_channel:
            embed = EmbedBuilder.success(
                "Hello! I'm WingsForMyself 🦋",
                "Thanks for inviting me! Use `/help` to see all my commands.\n\n"
                "**Quick Setup:**\n"
                "• `/modlogschannel #channel` - Set moderation logs\n"
                "• `/jailsetup @jailrole #jailchannel` - Set up jail system\n"
                "• `/events config welcome #channel` - Set welcome messages\n"
                "• `/vcsetup` - Set up voice channel system"
            )
            embed.set_footer(text="Made with ❤️")
            await target_channel.send(embed=embed)

    @commands.Cog.listener()
    async def on_member_join(self, member):
        if member.bot:
            return
        
        guild = member.guild
        db = Database()
        
        # Check hardbans
        hardban = await db.fetch(
            "SELECT reason FROM hardbans WHERE user_id = ? AND guild_id = ?",
            (member.id, guild.id)
        )
        if hardban:
            try:
                await member.ban(reason=f"Hardbanned: {hardban[0]}")
                await self.bot.logging.log_mod_action(guild, "hardban_rejoin", member, 
                                                       guild.me, hardban[0])
            except:
                pass
            await db.close()
            return
        
        # Welcome message
        config = await db.fetch(
            "SELECT welcome_channel, welcome_message FROM guild_config WHERE guild_id = ?",
            (guild.id,)
        )
        await db.close()
        
        if config and config[0]:
            channel = guild.get_channel(config[0])
            if channel:
                message = (config[1] or "Welcome {user.mention} to {server}!")
                message = message.replace("{user.mention}", member.mention)
                message = message.replace("{user.name}", member.name)
                message = message.replace("{user}", str(member))
                message = message.replace("{server}", guild.name)
                message = message.replace("{membercount}", str(guild.member_count))
                message = message.replace("{user.avatar}", str(member.display_avatar.url))
                message = message.replace("{user.created_at}", f"<t:{int(member.created_at.timestamp())}:D>")
                
                try:
                    await channel.send(message)
                except:
                    pass
        
        # Log it
        embed = EmbedBuilder.info(
            "Member Joined",
            f"{member.mention} joined the server."
        )
        embed.add_field(name="Account Created", value=f"<t:{int(member.created_at.timestamp())}:R>", inline=True)
        embed.add_field(name="Member Count", value=str(guild.member_count), inline=True)
        embed.set_thumbnail(url=member.display_avatar.url)
        
        await self.bot.logging.log_event(guild, "Member Join", embed)

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        if member.bot:
            return
        
        guild = member.guild
        db = Database()
        config = await db.fetch(
            "SELECT goodbye_channel, goodbye_message FROM guild_config WHERE guild_id = ?",
            (guild.id,)
        )
        await db.close()
        
        if config and config[0]:
            channel = guild.get_channel(config[0])
            if channel:
                message = (config[1] or "{user.name} has left {server}.")
                message = message.replace("{user.mention}", member.mention)
                message = message.replace("{user.name}", member.name)
                message = message.replace("{user}", str(member))
                message = message.replace("{server}", guild.name)
                message = message.replace("{membercount}", str(guild.member_count))
                
                try:
                    await channel.send(message)
                except:
                    pass
        
        await self.bot.logging.log_event(guild, "Member Left", 
                                          f"{member.mention} ({member.id}) left the server.")

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        """Track role changes and nickname changes."""
        guild = after.guild
        
        # Role changes
        if before.roles != after.roles:
            added_roles = [r for r in after.roles if r not in before.roles]
            removed_roles = [r for r in before.roles if r not in after.roles]
            
            for role in added_roles:
                if role.name != "@everyone":
                    await self.bot.logging.log_event(guild, "Role Added", 
                                                      f"**+** {role.mention} → {after.mention}")
            for role in removed_roles:
                if role.name != "@everyone":
                    await self.bot.logging.log_event(guild, "Role Removed",
                                                      f"**-** {role.mention} ← {after.mention}")
        
        # Nickname changes
        if before.nick != after.nick:
            old_nick = before.nick or before.name
            new_nick = after.nick or after.name
            await self.bot.logging.log_event(guild, "Nickname Change",
                                              f"{after.mention}: `{old_nick}` → `{new_nick}`")

    @commands.Cog.listener()
    async def on_member_ban(self, guild, user):
        await self.bot.logging.log_event(guild, "Member Banned",
                                          f"{user.mention} ({user.id}) was banned.")

    @commands.Cog.listener()
    async def on_member_unban(self, guild, user):
        await self.bot.logging.log_event(guild, "Member Unbanned",
                                          f"{user.mention} ({user.id}) was unbanned.")

    @commands.Cog.listener()
    async def on_message_edit(self, before, after):
        if before.author.bot or not before.guild:
            return
        if before.content == after.content:
            return
        
        await self.bot.logging.log_message_event(before.guild, "edit", after, before)

    @commands.Cog.listener()
    async def on_message_delete(self, message):
        if message.author.bot or not message.guild:
            return
        
        await self.bot.logging.log_message_event(message.guild, "delete", message)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        """Track voice activity for time logging."""
        guild = member.guild
        db = Database()
        
        # Left a voice channel
        if before.channel and not after.channel:
            # Find most recent activity record without leave_time
            activity = await db.fetch(
                """SELECT id, join_time FROM vc_activity 
                   WHERE guild_id = ? AND user_id = ? AND channel_id = ? AND leave_time IS NULL
                   ORDER BY id DESC LIMIT 1""",
                (guild.id, member.id, before.channel.id)
            )
            if activity:
                duration = int((datetime.utcnow() - datetime.fromisoformat(activity[1])).total_seconds())
                await db.execute(
                    "UPDATE vc_activity SET leave_time = ?, duration = ? WHERE id = ?",
                    (datetime.utcnow().isoformat(), duration, activity[0])
                )
        
        # Joined a voice channel
        if not before.channel and after.channel:
            await db.execute(
                "INSERT INTO vc_activity (guild_id, user_id, channel_id, join_time) VALUES (?, ?, ?, ?)",
                (guild.id, member.id, after.channel.id, datetime.utcnow().isoformat())
            )
        
        # Moved between channels
        elif before.channel and after.channel and before.channel.id != after.channel.id:
            # Close old activity
            activity = await db.fetch(
                """SELECT id, join_time FROM vc_activity 
                   WHERE guild_id = ? AND user_id = ? AND channel_id = ? AND leave_time IS NULL
                   ORDER BY id DESC LIMIT 1""",
                (guild.id, member.id, before.channel.id)
            )
            if activity:
                duration = int((datetime.utcnow() - datetime.fromisoformat(activity[1])).total_seconds())
                await db.execute(
                    "UPDATE vc_activity SET leave_time = ?, duration = ? WHERE id = ?",
                    (datetime.utcnow().isoformat(), duration, activity[0])
                )
            
            # Start new activity
            await db.execute(
                "INSERT INTO vc_activity (guild_id, user_id, channel_id, join_time) VALUES (?, ?, ?, ?)",
                (guild.id, member.id, after.channel.id, datetime.utcnow().isoformat())
            )
        
        await db.close()

    # Slash Commands for Events Configuration
    @discord.app_commands.command(name="events", description="Configure server events")
    @discord.app_commands.describe(
        action="What to configure",
        channel="Target channel",
        message="Custom message (use variables: {user}, {user.mention}, {server}, {membercount})"
    )
    @discord.app_commands.choices(action=[
        discord.app_commands.Choice(name="Welcome", value="welcome"),
        discord.app_commands.Choice(name="Goodbye", value="goodbye"),
        discord.app_commands.Choice(name="Boost", value="boost"),
        discord.app_commands.Choice(name="Test Welcome", value="test_welcome"),
        discord.app_commands.Choice(name="Test Goodbye", value="test_goodbye"),
        discord.app_commands.Choice(name="Disable Welcome", value="disable_welcome"),
        discord.app_commands.Choice(name="Disable Goodbye", value="disable_goodbye"),
    ])
    @commands.has_permissions(administrator=True)
    async def events_config(self, interaction: discord.Interaction, action: str, 
                            channel: discord.TextChannel = None, message: str = None):
        db = Database()
        
        if action == "welcome":
            await db.execute(
                "UPDATE guild_config SET welcome_channel = ?, welcome_message = ? WHERE guild_id = ?",
                (channel.id, message or "Welcome {user.mention} to {server}!", interaction.guild.id)
            )
            embed = EmbedBuilder.success("Welcome Configured", f"Channel: {channel.mention}")

        elif action == "goodbye":
            await db.execute(
                "UPDATE guild_config SET goodbye_channel = ?, goodbye_message = ? WHERE guild_id = ?",
                (channel.id, message or "{user.name} has left {server}.", interaction.guild.id)
            )
            embed = EmbedBuilder.success("Goodbye Configured", f"Channel: {channel.mention}")

        elif action == "boost":
            await db.execute(
                "UPDATE guild_config SET boost_channel = ?, boost_message = ? WHERE guild_id = ?",
                (channel.id, message or "{user.mention} just boosted {server}!", interaction.guild.id)
            )
            embed = EmbedBuilder.success("Boost Message Configured", f"Channel: {channel.mention}")

        elif action == "test_welcome":
            config = await db.fetch("SELECT welcome_message FROM guild_config WHERE guild_id = ?", (interaction.guild.id,))
            msg = (config[0] if config else "Welcome {user.mention} to {server}!") if config else "Welcome {user.mention} to {server}!"
            msg = msg.replace("{user.mention}", interaction.user.mention)
            msg = msg.replace("{user.name}", interaction.user.name)
            msg = msg.replace("{user}", str(interaction.user))
            msg = msg.replace("{server}", interaction.guild.name)
            msg = msg.replace("{membercount}", str(interaction.guild.member_count))
            msg = msg.replace("{user.avatar}", str(interaction.user.display_avatar.url))
            msg = msg.replace("{user.created_at}", f"<t:{int(interaction.user.created_at.timestamp())}:D>")
            embed = EmbedBuilder.info("Test: Welcome Message", msg)

        elif action == "test_goodbye":
            config = await db.fetch("SELECT goodbye_message FROM guild_config WHERE guild_id = ?", (interaction.guild.id,))
            msg = (config[0] if config else "{user.name} has left {server}.") if config else "{user.name} has left {server}."
            msg = msg.replace("{user.mention}", interaction.user.mention)
            msg = msg.replace("{user.name}", interaction.user.name)
            msg = msg.replace("{user}", str(interaction.user))
            msg = msg.replace("{server}", interaction.guild.name)
            msg = msg.replace("{membercount}", str(interaction.guild.member_count))
            embed = EmbedBuilder.info("Test: Goodbye Message", msg)

        elif action == "disable_welcome":
            await db.execute("UPDATE guild_config SET welcome_channel = NULL WHERE guild_id = ?", (interaction.guild.id,))
            embed = EmbedBuilder.success("Welcome Disabled", "Welcome messages have been turned off.")

        elif action == "disable_goodbye":
            await db.execute("UPDATE guild_config SET goodbye_channel = NULL WHERE guild_id = ?", (interaction.guild.id,))
            embed = EmbedBuilder.success("Goodbye Disabled", "Goodbye messages have been turned off.")

        else:
            embed = EmbedBuilder.error("Invalid Action", "Choose a valid action.")
        
        await db.close()
        await interaction.response.send_message(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Events(bot))