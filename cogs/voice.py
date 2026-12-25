import asyncio
import json
from typing import Optional

import discord
from discord.ext import commands

from cogs.moderation import change_overwrite
from config import Colors

OWNER_PERMS = dict(view_channel=True, connect=True, speak=True)


class VoiceError(Exception):
    """A message for the person, not a bug."""


class Voice(commands.Cog):
    """Temporary voice channels that remember how you like them."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.locks = {}
        self.swept = False

    async def cog_load(self):
        self.bot.add_view(Panel(self))  # keeps old buttons working after restarts

    async def cog_check(self, ctx):
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    # ========== DATA ==========
    async def config(self, guild_id: int) -> dict:
        return await self.bot.db.fetchone("SELECT * FROM vc_config WHERE guild_id = ?", (guild_id,)) or {}

    async def owner_of(self, channel_id: int) -> Optional[int]:
        row = await self.bot.db.fetchone(
            "SELECT owner_id FROM temp_vc_channels WHERE channel_id = ?", (channel_id,))
        return row["owner_id"] if row else None

    async def prefs(self, guild_id: int, user_id: int) -> dict:
        row = await self.bot.db.fetchone(
            "SELECT value FROM guild_settings WHERE guild_id = ? AND setting = ?",
            (guild_id, f"vc_prefs_{user_id}"))
        return json.loads(row["value"]) if row else {}

    async def remember(self, guild_id: int, user_id: int, **changes):
        prefs = {**await self.prefs(guild_id, user_id), **changes}
        await self.bot.db.execute(
            "INSERT INTO guild_settings (guild_id, setting, value) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, setting) DO UPDATE SET value = excluded.value",
            (guild_id, f"vc_prefs_{user_id}", json.dumps(prefs)))

    # ========== CHANNEL LIFE ==========
    async def open_channel(self, member: discord.Member, creator: discord.VoiceChannel):
        guild = member.guild
        config, prefs = await self.config(guild.id), await self.prefs(guild.id, member.id)
        category = guild.get_channel(config.get("category_id") or 0) or creator.category

        # Start from the category's permissions so private categories stay private
        overwrites = dict(category.overwrites) if category else {}
        everyone = overwrites.get(guild.default_role, discord.PermissionOverwrite())
        if prefs.get("locked"):
            everyone.update(connect=False)
        if prefs.get("hidden"):
            everyone.update(view_channel=False)
        overwrites[guild.default_role] = everyone
        mine = overwrites.get(member, discord.PermissionOverwrite())
        mine.update(**OWNER_PERMS)
        overwrites[member] = mine
        overwrites[guild.me] = discord.PermissionOverwrite(view_channel=True, connect=True, manage_channels=True,
                                                           move_members=True)

        name = prefs.get("name") or (config.get("default_name") or "{user}'s VC").replace("{user}", member.display_name)
        channel = await guild.create_voice_channel(
            name[:100], category=category, overwrites=overwrites, user_limit=prefs.get("limit", 0),
            bitrate=int(min(prefs.get("bitrate", 64000), guild.bitrate_limit)),
            reason=f"Temporary VC for {member}")
        await self.bot.db.execute(
            "INSERT INTO temp_vc_channels (guild_id, channel_id, owner_id) VALUES (?, ?, ?)",
            (guild.id, channel.id, member.id))
        try:
            await member.move_to(channel)
        except discord.HTTPException:  # they left before we could move them
            await self.close_channel(channel)

    async def close_channel(self, channel):
        try:
            await channel.delete(reason="Temporary VC is empty")
        except discord.NotFound:
            pass
        except discord.HTTPException as e:
            return print(f"Could not delete VC {channel.id}: {e}")
        await self.bot.db.execute("DELETE FROM temp_vc_channels WHERE channel_id = ?", (channel.id,))

    async def set_owner(self, channel, old: Optional[discord.Member], new: discord.Member):
        await self.bot.db.execute(
            "UPDATE temp_vc_channels SET owner_id = ? WHERE channel_id = ?", (new.id, channel.id))
        if old:
            await channel.set_permissions(old, overwrite=None, reason="VC ownership moved")
        await change_overwrite(channel, new, "VC ownership moved", **OWNER_PERMS)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if before.channel == after.channel:
            return
        if before.channel and (owner := await self.owner_of(before.channel.id)):
            people = [m for m in before.channel.members if not m.bot]
            if not people:
                await self.close_channel(before.channel)
            elif owner == member.id:
                await self.set_owner(before.channel, member, people[0])

        if member.bot or not after.channel:
            return
        config = await self.config(member.guild.id)
        if after.channel.id != config.get("creator_channel_id"):
            return
        lock = self.locks.setdefault((member.guild.id, member.id), asyncio.Lock())
        async with lock:  # rejoining quickly must not make two channels
            row = await self.bot.db.fetchone(
                "SELECT channel_id FROM temp_vc_channels WHERE guild_id = ? AND owner_id = ?",
                (member.guild.id, member.id))
            existing = member.guild.get_channel(row["channel_id"]) if row else None
            try:
                if existing:
                    await member.move_to(existing)
                else:
                    await self.open_channel(member, after.channel)
            except discord.HTTPException as e:
                print(f"Could not open a VC for {member.id}: {e}")

    @commands.Cog.listener()
    async def on_ready(self):
        """Once per start: tidy channels that emptied while offline and refresh the panels."""
        if self.swept:
            return
        self.swept = True
        for row in await self.bot.db.fetchall("SELECT guild_id, channel_id FROM temp_vc_channels"):
            guild = self.bot.get_guild(row["guild_id"])
            if not guild or guild.unavailable:
                continue
            channel = guild.get_channel(row["channel_id"])
            if channel is None:
                await self.bot.db.execute("DELETE FROM temp_vc_channels WHERE channel_id = ?", (row["channel_id"],))
            elif not [m for m in channel.members if not m.bot]:
                await self.close_channel(channel)
        for row in await self.bot.db.fetchall("SELECT guild_id, panel_channel_id FROM vc_config"):
            channel = self.bot.get_channel(row["panel_channel_id"] or 0)
            if not channel:
                continue
            try:
                async for message in channel.history(limit=20):
                    if message.author == self.bot.user and message.components:
                        await message.edit(embed=panel_embed(), view=Panel(self))
                        break
            except discord.HTTPException:
                pass

    # ========== ACTIONS (shared by commands and buttons) ==========
    async def owned(self, member: discord.Member):
        channel = member.voice.channel if member.voice else None
        if not channel or await self.owner_of(channel.id) is None:
            raise VoiceError("Join your temporary voice channel first.")
        if await self.owner_of(channel.id) != member.id:
            raise VoiceError("Only the channel owner can do that.")
        return channel

    async def act(self, member: discord.Member, action: str, value=None) -> str:
        guild, everyone = member.guild, member.guild.default_role
        reason = f"VC {action} by {member}"

        if action == "claim":
            channel = member.voice.channel if member.voice else None
            owner = await self.owner_of(channel.id) if channel else None
            if owner is None:
                raise VoiceError("Join a temporary voice channel first.")
            holder = guild.get_member(owner)
            if holder in channel.members:
                raise VoiceError("The owner is still here.")
            await self.set_owner(channel, holder, member)
            return "👑 This channel is yours now."

        channel = await self.owned(member)
        toggles = {  # action: (permission, value, preference, message)
            "lock": ("connect", False, ("locked", True), "🔒 Locked."),
            "unlock": ("connect", None, ("locked", False), "🔓 Unlocked."),
            "hide": ("view_channel", False, ("hidden", True), "👻 Hidden."),
            "show": ("view_channel", None, ("hidden", False), "👀 Visible."),
            "quiet": ("speak", False, None, "🤫 Only you and permitted people can speak."),
            "unquiet": ("speak", None, None, "🗣️ Everyone can speak again."),
        }
        if action in toggles:
            permission, setting, pref, message = toggles[action]
            if setting is None and channel.category:  # go back to what the category says
                setting = getattr(channel.category.overwrites_for(everyone), permission)
            # Keep people who are already here able to see and stay
            if setting is False and permission != "speak":
                for person in channel.members:
                    if person != member:
                        await change_overwrite(channel, person, reason, view_channel=True, connect=True)
            await change_overwrite(channel, everyone, reason, **{permission: setting})
            if action in ("quiet", "unquiet"):
                for person in channel.members:  # Discord applies speak changes on reconnect
                    if person != member:
                        try:
                            await person.move_to(channel, reason=reason)
                        except discord.HTTPException:
                            pass
            if pref:
                await self.remember(guild.id, member.id, **{pref[0]: pref[1]})
            return message

        if action == "rename":
            name = str(value).strip()[:100]
            if not name:
                raise VoiceError("Give it a name.")
            try:  # Discord allows two renames every ten minutes and otherwise waits
                await asyncio.wait_for(channel.edit(name=name, reason=reason), 2.5)
            except asyncio.TimeoutError:
                raise VoiceError("Discord only allows 2 renames every 10 minutes. Try again later.")
            await self.remember(guild.id, member.id, name=name)
            return f"✏️ Renamed to **{discord.utils.escape_markdown(name)}**."

        if action in ("limit", "bitrate"):
            if not str(value).isdecimal():
                raise VoiceError("That needs to be a number.")
            number = int(value)
            if action == "limit":
                if number > 99:
                    raise VoiceError("Choose 0 to 99 (0 = no limit).")
                await channel.edit(user_limit=number, reason=reason)
                await self.remember(guild.id, member.id, limit=number)
                return f"👥 Limit: {number or 'none'}."
            top = int(guild.bitrate_limit // 1000)
            if not 8 <= number <= top:
                raise VoiceError(f"This server allows 8 to {top} kbps.")
            await channel.edit(bitrate=number * 1000, reason=reason)
            await self.remember(guild.id, member.id, bitrate=number * 1000)
            return f"🎵 Bitrate: {number}kbps."

        target = value
        if target == member:
            raise VoiceError("That's you.")
        if action == "permit":
            await change_overwrite(channel, target, reason, **OWNER_PERMS)
            return f"✅ {target.mention} can join and speak."
        if action == "unpermit":
            await channel.set_permissions(target, overwrite=None, reason=reason)
            return f"➖ Cleared {target.mention}'s permit or ban."
        if action == "transfer":
            if target not in channel.members or target.bot:
                raise VoiceError("Pick a person who is in your channel.")
            await self.set_owner(channel, member, target)
            return f"👑 {target.mention} owns the channel now."
        if action in ("kick", "ban"):
            if target.guild_permissions.move_members:
                raise VoiceError("You can't remove staff.")
            if action == "ban":
                await change_overwrite(channel, target, reason, connect=False)
            if target in channel.members:
                await target.move_to(None, reason=reason)
            elif action == "kick":
                raise VoiceError("They aren't in your channel.")
            return f"🚪 {target.mention} was {'banned from' if action == 'ban' else 'removed from'} your channel."
        raise VoiceError("Unknown action.")

    async def run(self, ctx, action: str, value=None):
        try:
            text = await self.act(ctx.author, action, value)
        except VoiceError as e:
            text = f"❌ {e}"
        except discord.Forbidden:
            text = "❌ I don't have permission to change that channel."
        await ctx.send(text, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    # ========== COMMANDS ==========
    @commands.hybrid_group(name="vc", fallback="help")
    async def vc(self, ctx):
        """Temporary voice channel commands."""
        p = ctx.clean_prefix
        lines = ("lock | unlock", "hide | show", "quiet | unquiet", "rename <name>", "limit <0-99>",
                 "bitrate <kbps>", "permit @user", "kick @user", "ban @user", "unpermit @user",
                 "transfer @user", "claim", "info", "setup (admin)")
        await ctx.send(embed=discord.Embed(
            title="Voice commands", color=Colors.PRIMARY,
            description="\n".join(f"`{p}vc {line}`" for line in lines) +
                        "\n\nYour name, limit, bitrate, lock and hidden choices are remembered."), ephemeral=True)

    @vc.command(name="setup")
    @commands.has_permissions(administrator=True)
    async def setup_command(self, ctx, creator: Optional[discord.VoiceChannel] = None,
                            panel: Optional[discord.TextChannel] = None):
        """Create the join-to-create channel and control panel."""
        await ctx.defer(ephemeral=True)
        guild = ctx.guild
        old = await self.config(guild.id)
        creator = creator or guild.get_channel(old.get("creator_channel_id") or 0) \
            or await guild.create_voice_channel("➕ Create VC")
        panel = panel or guild.get_channel(old.get("panel_channel_id") or 0) \
            or await guild.create_text_channel("vc-control", overwrites={
                guild.default_role: discord.PermissionOverwrite(send_messages=False),
                guild.me: discord.PermissionOverwrite(send_messages=True)})
        await self.bot.db.execute(
            "INSERT INTO vc_config (guild_id, creator_channel_id, panel_channel_id) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id) DO UPDATE SET creator_channel_id = excluded.creator_channel_id, "
            "panel_channel_id = excluded.panel_channel_id", (guild.id, creator.id, panel.id))
        await panel.send(embed=panel_embed(), view=Panel(self))
        await ctx.send(f"✅ Join {creator.mention} to make a channel. Controls are in {panel.mention}.",
                       ephemeral=True)

    @vc.command(name="lock")
    async def lock(self, ctx):
        """Stop new people joining."""
        await self.run(ctx, "lock")

    @vc.command(name="unlock")
    async def unlock(self, ctx):
        """Let people join again."""
        await self.run(ctx, "unlock")

    @vc.command(name="hide")
    async def hide(self, ctx):
        """Hide your channel."""
        await self.run(ctx, "hide")

    @vc.command(name="show")
    async def show(self, ctx):
        """Make your channel visible."""
        await self.run(ctx, "show")

    @vc.command(name="quiet")
    async def quiet(self, ctx):
        """Only you and permitted people can speak."""
        await self.run(ctx, "quiet")

    @vc.command(name="unquiet")
    async def unquiet(self, ctx):
        """Let everyone speak again."""
        await self.run(ctx, "unquiet")

    @vc.command(name="rename")
    async def rename(self, ctx, *, name: str):
        """Rename your channel."""
        await self.run(ctx, "rename", name)

    @vc.command(name="limit")
    async def limit(self, ctx, number: int):
        """Set the user limit."""
        await self.run(ctx, "limit", number)

    @vc.command(name="bitrate")
    async def bitrate(self, ctx, kbps: int):
        """Set the sound quality."""
        await self.run(ctx, "bitrate", kbps)

    @vc.command(name="permit")
    async def permit(self, ctx, member: discord.Member):
        """Let someone in, even when locked."""
        await self.run(ctx, "permit", member)

    @vc.command(name="unpermit", aliases=["unban"])
    async def unpermit(self, ctx, member: discord.Member):
        """Clear someone's permit or ban."""
        await self.run(ctx, "unpermit", member)

    @vc.command(name="kick")
    async def kick(self, ctx, member: discord.Member):
        """Disconnect someone from your channel."""
        await self.run(ctx, "kick", member)

    @vc.command(name="ban")
    async def ban(self, ctx, member: discord.Member):
        """Remove someone and stop them rejoining."""
        await self.run(ctx, "ban", member)

    @vc.command(name="transfer")
    async def transfer(self, ctx, member: discord.Member):
        """Give your channel to someone."""
        await self.run(ctx, "transfer", member)

    @vc.command(name="claim")
    async def claim(self, ctx):
        """Take over a channel whose owner left."""
        await self.run(ctx, "claim")

    @vc.command(name="info")
    async def info(self, ctx):
        """Show details about your voice channel."""
        await ctx.send(embed=await self.info_embed(ctx.author), ephemeral=True)

    async def info_embed(self, member) -> discord.Embed:
        channel = member.voice.channel if member.voice else None
        if not channel:
            return discord.Embed(description="❌ Join a voice channel first.", color=Colors.PRIMARY)
        owner = await self.owner_of(channel.id)
        lists = {"Permitted": [], "Banned": []}
        for target, overwrite in channel.overwrites.items():
            if isinstance(target, discord.Member) and target.id != owner and overwrite.connect is not None:
                lists["Permitted" if overwrite.connect else "Banned"].append(target.mention)
        embed = discord.Embed(title=channel.name, color=Colors.PRIMARY, description=(
            f"Owner: {f'<@{owner}>' if owner else 'permanent channel'}\nPeople: {len(channel.members)}"
            f"/{channel.user_limit or '∞'}\nBitrate: {channel.bitrate // 1000}kbps"))
        for name, people in lists.items():
            if people:
                embed.add_field(name=name, value=" ".join(people[:30]))
        return embed


def panel_embed() -> discord.Embed:
    return discord.Embed(title="🎙️ Voice controls", color=Colors.PRIMARY, description=(
        "Join the create channel to get your own voice channel, then use these buttons.\n"
        "Your choices are saved for next time."))


class Panel(discord.ui.View):
    """One permanent set of buttons. Each press acts on the presser's own channel."""

    def __init__(self, cog: Voice):
        super().__init__(timeout=None)
        self.cog = cog

    async def reply(self, interaction, action, value=None):
        try:
            text = await self.cog.act(interaction.user, action, value)
        except VoiceError as e:
            text = f"❌ {e}"
        except discord.Forbidden:
            text = "❌ I don't have permission to change that channel."
        await interaction.followup.send(text, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    async def press(self, interaction, action):
        await interaction.response.defer(ephemeral=True)
        await self.reply(interaction, action)

    async def pick(self, interaction, action):
        view = discord.ui.View(timeout=60)
        select = discord.ui.UserSelect(placeholder=f"Who to {action}?")

        async def chosen(choice):
            await choice.response.defer(ephemeral=True)
            member = select.values[0]
            if not isinstance(member, discord.Member):
                return await choice.followup.send("❌ They aren't in this server.", ephemeral=True)
            await self.reply(choice, action, member)

        select.callback = chosen
        view.add_item(select)
        await interaction.response.send_message(view=view, ephemeral=True)

    async def ask(self, interaction, action, label):
        modal = discord.ui.Modal(title=label)
        box = discord.ui.TextInput(label=label, max_length=100)
        modal.add_item(box)

        async def submitted(result):
            await result.response.defer(ephemeral=True)
            await self.reply(result, action, box.value.strip())

        modal.on_submit = submitted
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Lock", emoji="🔒", custom_id="vc:lock", row=0)
    async def b_lock(self, interaction, button):
        await self.press(interaction, "lock")

    @discord.ui.button(label="Unlock", emoji="🔓", custom_id="vc:unlock", row=0)
    async def b_unlock(self, interaction, button):
        await self.press(interaction, "unlock")

    @discord.ui.button(label="Hide", emoji="👻", custom_id="vc:hide", row=0)
    async def b_hide(self, interaction, button):
        await self.press(interaction, "hide")

    @discord.ui.button(label="Show", emoji="👀", custom_id="vc:show", row=0)
    async def b_show(self, interaction, button):
        await self.press(interaction, "show")

    @discord.ui.button(label="Rename", emoji="✏️", custom_id="vc:rename", row=1)
    async def b_rename(self, interaction, button):
        await self.ask(interaction, "rename", "New name")

    @discord.ui.button(label="Limit", emoji="👥", custom_id="vc:limit", row=1)
    async def b_limit(self, interaction, button):
        await self.ask(interaction, "limit", "User limit (0-99)")

    @discord.ui.button(label="Quiet", emoji="🤫", custom_id="vc:quiet", row=1)
    async def b_quiet(self, interaction, button):
        await self.press(interaction, "quiet")

    @discord.ui.button(label="Unquiet", emoji="🗣️", custom_id="vc:unquiet", row=1)
    async def b_unquiet(self, interaction, button):
        await self.press(interaction, "unquiet")

    @discord.ui.button(label="Permit", emoji="✅", custom_id="vc:permit", row=2)
    async def b_permit(self, interaction, button):
        await self.pick(interaction, "permit")

    @discord.ui.button(label="Ban", emoji="🚫", custom_id="vc:ban", row=2)
    async def b_ban(self, interaction, button):
        await self.pick(interaction, "ban")

    @discord.ui.button(label="Transfer", emoji="👑", custom_id="vc:transfer", row=2)
    async def b_transfer(self, interaction, button):
        await self.pick(interaction, "transfer")

    @discord.ui.button(label="Claim", emoji="🎤", custom_id="vc:claim", row=2)
    async def b_claim(self, interaction, button):
        await self.press(interaction, "claim")


async def setup(bot: commands.Bot):
    await bot.add_cog(Voice(bot))
