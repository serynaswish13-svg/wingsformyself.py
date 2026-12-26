import time
import difflib
import secrets
import traceback
from collections import OrderedDict

import discord
from discord import app_commands
from discord.ext import commands

ERROR_COLOR = 0xED4245
REPLY_GAP = 3  # seconds between error replies to one person, so errors can't be used to spam
KEPT_ERRORS = 50


def names(perms) -> str:
    return ", ".join(p.replace("_", " ").title() for p in perms)


def explain(error, usage: str = ""):
    """(title, message) for mistakes a user can fix, or None for a real bug.
    Order matters: specific errors must come before the general ones they belong to."""
    if isinstance(error, (commands.CommandOnCooldown, app_commands.CommandOnCooldown)):
        return "Slow down", f"Try again in {error.retry_after:.1f} seconds."
    if isinstance(error, (commands.MissingPermissions, app_commands.MissingPermissions)):
        return "Missing permissions", f"You need: {names(error.missing_permissions)}"
    if isinstance(error, (commands.BotMissingPermissions, app_commands.BotMissingPermissions)):
        return "I'm missing permissions", f"Give me: {names(error.missing_permissions)}"
    if isinstance(error, (commands.MissingRole, app_commands.MissingRole)):
        return "Missing role", f"You need the role: {error.missing_role}"
    if isinstance(error, (commands.MissingAnyRole, app_commands.MissingAnyRole)):
        return "Missing role", "You need one of: " + ", ".join(map(str, error.missing_roles))
    if isinstance(error, commands.NotOwner):
        return "Owner only", "Only the bot owner can use this."
    if isinstance(error, (commands.NoPrivateMessage, app_commands.NoPrivateMessage)):
        return "Server only", "This doesn't work in DMs."
    if isinstance(error, commands.PrivateMessageOnly):
        return "DMs only", "Use this command in a DM with me."
    if isinstance(error, commands.NSFWChannelRequired):
        return "Age-restricted only", "Use this in an age-restricted channel."
    if isinstance(error, commands.MaxConcurrencyReached):
        return "Already running", "Wait for the current one to finish."
    if isinstance(error, commands.DisabledCommand):
        return "Disabled", "This command is turned off."
    if isinstance(error, (commands.CheckFailure, app_commands.CheckFailure)):
        return "Not allowed", "You can't use this command here."

    if isinstance(error, commands.MissingRequiredArgument):
        return "Missing argument", f"You left out `{error.param.name}`.\nUsage: {usage}"
    for kind, label in ((commands.MemberNotFound, "member"), (commands.UserNotFound, "user"),
                        (commands.RoleNotFound, "role"), (commands.ChannelNotFound, "channel"),
                        (commands.MessageNotFound, "message"), (commands.EmojiNotFound, "emoji"),
                        (commands.ThreadNotFound, "thread")):
        if isinstance(error, kind):
            shown = discord.utils.escape_markdown(str(error.argument))[:100]
            return f"{label.title()} not found", f"I couldn't find the {label} {shown}."
    if isinstance(error, commands.BadBoolArgument):
        return "Yes or no?", "Use yes/no, on/off or true/false."
    if isinstance(error, commands.BadColourArgument):
        return "Invalid colour", "Use a hex code like #2d8a4e."
    if isinstance(error, commands.ChannelNotReadable):
        return "Can't read channel", "I don't have access to that channel."
    if isinstance(error, commands.ArgumentParsingError):
        return "Couldn't read that", "Check your quotation marks."
    if isinstance(error, (commands.UserInputError, app_commands.TransformerError)):
        return "Invalid input", f"Usage: {usage}" if usage else "Check what you typed and try again."
    return None


class ErrorHandler(commands.Cog):
    """Friendly messages for mistakes, reference codes for bugs."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._last_reply = {}
        self._errors = OrderedDict()  # code -> details, newest last
        self._old_tree_handler = None

    async def cog_load(self):
        # Slash errors go to the command tree, not to cog listeners
        self._old_tree_handler = self.bot.tree.on_error
        self.bot.tree.on_error = self.on_slash_error

    async def cog_unload(self):
        self.bot.tree.on_error = self._old_tree_handler

    async def reply(self, target, title: str, message: str):
        """target is a Context or an Interaction."""
        embed = discord.Embed(title=f"❌ {title}", description=message[:4000], color=ERROR_COLOR)
        try:
            if isinstance(target, discord.Interaction):
                send = target.followup.send if target.response.is_done() else target.response.send_message
                await send(embed=embed, ephemeral=True)
                return
            now = time.monotonic()
            if target.interaction is None:
                if now - self._last_reply.get(target.author.id, 0) < REPLY_GAP:
                    return
                self._last_reply[target.author.id] = now
                if len(self._last_reply) > 1000:
                    self._last_reply.clear()
            await target.send(embed=embed, delete_after=12, ephemeral=True)
        except discord.HTTPException:
            pass  # no permission to answer here

    async def report_bug(self, target, error, command: str, user, guild):
        """Keep the details under a short code the user can pass on to you."""
        code = secrets.token_hex(3)
        details = "".join(traceback.format_exception(type(error), error, error.__traceback__))
        print(f"[ERROR {code}] command={command} user={user.id} guild={guild.id if guild else 'DM'}\n{details}")
        self._errors[code] = f"command: {command}\nuser: {user.id}\n\n{details}"
        while len(self._errors) > KEPT_ERRORS:
            self._errors.popitem(last=False)

        if guild and self.bot.logging:
            await self.bot.report(f"{type(error).__name__} ({code})", error, guild.id)
        await self.reply(target, "Something broke", f"That's on me, not you. Error code: `{code}`")

    async def suggest(self, ctx):
        """'Did you mean...?' for typos. Editing the message then runs it."""
        typed = (ctx.invoked_with or "").lower()
        options = {name: c for c in self.bot.commands if not c.hidden for name in (c.name, *c.aliases)}
        match = difflib.get_close_matches(typed, options, n=1, cutoff=0.7)
        if match:
            await self.reply(ctx, "Unknown command",
                             f"Did you mean `{ctx.clean_prefix}{match[0]}`? Just edit your message.")

    @commands.Cog.listener()
    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError):
        if getattr(ctx, "error_handled", False):
            return
        if isinstance(error, commands.CommandNotFound):
            return await self.suggest(ctx)
        # unwrap to the real exception (hybrid commands wrap twice)
        while isinstance(error, (commands.HybridCommandError, commands.CommandInvokeError,
                                 app_commands.CommandInvokeError)):
            error = error.original

        usage = f"`{ctx.clean_prefix}{ctx.command.qualified_name} {ctx.command.signature}`" if ctx.command else ""
        if isinstance(error, discord.Forbidden):
            return await self.reply(ctx, "I can't do that",
                                    "Check my permissions, and that my role is above the one you're changing.")
        known = explain(error, usage)
        if known:
            return await self.reply(ctx, *known)
        await self.report_bug(ctx, error, str(ctx.command), ctx.author, ctx.guild)

    async def on_slash_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandNotFound):
            return await self.reply(interaction, "Unknown command", "Restart Discord and try again.")
        if isinstance(error, app_commands.CommandInvokeError):
            error = error.original
        if isinstance(error, discord.Forbidden):
            return await self.reply(interaction, "I can't do that", "Check my permissions and role position.")
        known = explain(error)
        if known:
            return await self.reply(interaction, *known)
        name = interaction.command.qualified_name if interaction.command else "unknown"
        await self.report_bug(interaction, error, name, interaction.user, interaction.guild)

    @commands.command(name="errorinfo", hidden=True)
    @commands.is_owner()
    async def errorinfo(self, ctx, code: str = ""):
        """Look up an error code. With no code, list recent ones."""
        details = self._errors.get(code.lower().strip("`"))
        try:
            if details:
                await ctx.author.send(f"```py\n{details[-1900:]}\n```")
            else:
                recent = ", ".join(list(self._errors)[-10:]) or "none since the last restart"
                await ctx.author.send(f"Recent error codes: {recent}")
        except discord.HTTPException:
            return await ctx.send("Open your DMs so I can send it.")
        if ctx.guild:
            await ctx.send("📬 Sent to your DMs.")


async def setup(bot):
    await bot.add_cog(ErrorHandler(bot))
