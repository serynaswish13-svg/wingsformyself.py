import os
import sys
import json
import time
import signal
import asyncio
import hashlib
import inspect
import threading
import traceback
from pathlib import Path
from typing import Any, Dict, Optional

import discord
from discord.ext import commands, tasks
from dotenv import load_dotenv

load_dotenv()

DEFAULT_PREFIX = ",,"
STATE_FILE = Path(__file__).with_name("bot_state.json")
EDIT_WINDOW = 30  # seconds in which a mistyped command can be fixed by editing it

COGS = (
    "errors", "events", "logs", "help", "moderation", "utility", "fakepermissions",
    "stickymessages", "autoresponders", "webhooks", "voice", "forms",
    "settings", "leveling", "roles", "activity", "reactions", "vanity",
    "music", "welcome", "booster", "auto", "amd", "giveaway", "backup", "profile",
)


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return {}


class WingsForMyself(commands.Bot):
    def __init__(self):
        super().__init__(
            command_prefix=DEFAULT_PREFIX,  # real lookup is get_prefix() below
            intents=discord.Intents.all(),
            help_command=None,
            case_insensitive=True,
            strip_after_prefix=True,
            # Nothing can ping @everyone or roles unless a command explicitly allows it
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False),
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name=f"{DEFAULT_PREFIX}help | /help",
            ),
        )
        self.db: Optional[Any] = None
        self.logging: Optional[Any] = None
        self.snipe_cache: Dict[int, Dict[str, Any]] = {}
        self.esnipe_cache: Dict[int, Dict[str, Any]] = {}
        self.start_time = time.time()
        self._prefix_cache: Dict[int, str] = {}
        self._state = load_state()
        self._restart_report: Optional[dict] = None
        self._close_task: Optional[asyncio.Task] = None
        self.add_check(self.inherit_group_checks)

    async def inherit_group_checks(self, ctx) -> bool:
        """A group's permission checks also apply to its subcommands.
        discord.py skips them when a group uses invoke_without_command=True."""
        for parent in ctx.command.parents:
            for check in parent.checks:
                if not await discord.utils.maybe_coroutine(check, ctx):
                    return False
        return True

    # ---------- prefix ----------
    async def get_prefix(self, message: discord.Message) -> str:
        if not message.guild:
            return DEFAULT_PREFIX

        guild_id = message.guild.id
        if guild_id in self._prefix_cache:
            return self._prefix_cache[guild_id]

        try:
            row = await self.db.fetchone(
                "SELECT prefix FROM guild_config WHERE guild_id = ?", (guild_id,)
            )
        except Exception as e:
            await self.report("get_prefix", e, guild_id)
            return DEFAULT_PREFIX

        prefix = (dict(row).get("prefix") if row else None) or DEFAULT_PREFIX
        self._prefix_cache[guild_id] = prefix
        return prefix

    # ---------- aliases ----------
    async def get_context(self, origin, *, cls=commands.Context):
        ctx = await super().get_context(origin, cls=cls)
        if ctx.command is None and ctx.prefix and ctx.invoked_with and ctx.guild and self.db:
            row = await self.db.fetchone(
                "SELECT command_name FROM command_aliases WHERE guild_id = ? AND alias = ?",
                (ctx.guild.id, ctx.invoked_with.lower()))
            if row:
                ctx.command = self.get_command(row["command_name"])
        return ctx

    # ---------- startup ----------
    async def setup_hook(self):
        from systems.database import Database

        # No database means a broken bot, so let this crash loudly
        self.db = Database()
        await self.db.setup()

        try:
            from systems.logging import LoggingSystem
            logger = LoggingSystem(self)
            await logger.setup()
            self.logging = logger
        except Exception:
            traceback.print_exc()
            print("⚠️ Continuing without logging")

        await self.load_cogs()
        await self.sync_if_changed()
        self.start_dashboard()

        last_seen = self._state.get("last_seen")
        if last_seen:
            self._restart_report = {
                "offline_seconds": int(time.time() - last_seen),
                "crashed": not self._state.get("clean", False),
            }
        self.heartbeat.start()

        try:  # hosts stop bots with SIGTERM, so shut down properly on it
            asyncio.get_running_loop().add_signal_handler(
                signal.SIGTERM, lambda: asyncio.create_task(self.close())
            )
        except NotImplementedError:  # Windows
            pass

    async def load_cogs(self):
        failed = []
        for name in COGS:
            try:
                await self.load_extension(f"cogs.{name}")
            except Exception as e:
                failed.append(name)
                traceback.print_exc()
                await self.report("cog_load", e, f"cogs.{name}")

        print(f"✅ Loaded {len(COGS) - len(failed)}/{len(COGS)} cogs, {len(self.commands)} commands")
        if failed:
            print(f"❌ Failed: {', '.join(failed)}")

    async def sync_if_changed(self):
        """Only sync slash commands when they changed, to avoid Discord rate limits."""
        try:
            payload = [c.to_dict(self.tree) for c in self.tree.get_commands()]
            digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
            if digest == self._state.get("command_hash"):
                return
            await asyncio.wait_for(self.tree.sync(), timeout=30)
            self.save_state(command_hash=digest)
            print("✅ Slash commands synced")
        except Exception as e:
            print(f"⚠️ Slash sync failed: {type(e).__name__}: {e}")

    def start_dashboard(self):
        # Runs inside this process so the dashboard sees the live bot
        try:
            from dashboard import run_dashboard
            if inspect.iscoroutinefunction(run_dashboard):
                self._dashboard = asyncio.create_task(run_dashboard(self))
            else:
                threading.Thread(target=run_dashboard, args=(self,), daemon=True).start()
            print("🌐 Dashboard started")
        except Exception as e:
            print(f"⚠️ Dashboard not started: {e}")

    # ---------- restart tracking ----------
    def save_state(self, **changes):
        self._state.update(changes)
        try:
            temp = STATE_FILE.with_suffix(".tmp")
            temp.write_text(json.dumps(self._state))
            temp.replace(STATE_FILE)
        except OSError as e:
            print(f"⚠️ Could not save state: {e}")

    @tasks.loop(seconds=60)
    async def heartbeat(self):
        self.save_state(last_seen=time.time(), clean=False)

    # ---------- events ----------
    async def on_ready(self):
        members = sum(g.member_count or 0 for g in self.guilds)
        print(f"🟢 {self.user} online | {len(self.guilds)} servers | {members} members")

        report, self._restart_report = self._restart_report, None  # once per start
        if report:
            how = "crashed or was killed" if report["crashed"] else "shut down cleanly"
            print(f"🔁 Last run {how}; offline about {report['offline_seconds']}s")
            if self.logging:
                await self.logging.log_system("bot_restart", report)

    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        # Pinging the bot by itself tells people the prefix
        if message.content.strip() in (f"<@{self.user.id}>", f"<@!{self.user.id}>"):
            prefix = await self.get_prefix(message)
            try:
                await message.reply(f"My prefix here is `{prefix}`. Try `{prefix}help`.")
            except discord.HTTPException:
                pass
            return

        await self.process_commands(message)

    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        """Fix a typo by editing the message and the command runs."""
        if after.author.bot or before.content == after.content:
            return
        if (discord.utils.utcnow() - after.created_at).total_seconds() > EDIT_WINDOW:
            return
        # Only if the old text wasn't a real command, so nothing ever runs twice
        if (await self.get_context(before)).command is None:
            await self.process_commands(after)

    async def on_command_error(self, ctx, error):
        if "cogs.errors" in self.extensions or isinstance(error, commands.CommandNotFound):
            return
        traceback.print_exception(type(error), error, error.__traceback__)
        await self.report("command_error", error, ctx)

    # ---------- helpers / shutdown ----------
    async def report(self, source: str, error: Exception, context: Any = None):
        """Log an error without letting the logger itself crash anything."""
        if not self.logging:
            print(f"❌ {source}: {type(error).__name__}: {error}")
            return
        try:
            await self.logging.log_error(source, error, context)
        except Exception:
            traceback.print_exc()

    async def close(self):
        # Every caller waits on the same shutdown, so it runs once and finishes
        if self._close_task is None:
            self._close_task = asyncio.create_task(self._shutdown())
        await self._close_task

    async def _shutdown(self):
        print("🟡 Shutting down...")
        if self.heartbeat.is_running():
            self.heartbeat.cancel()
            self.save_state(last_seen=time.time(), clean=True)

        # Order matters: logger, then Discord and cogs, then the database last
        if self.logging:
            try:
                await self.logging.close()
            except Exception:
                traceback.print_exc()
        await super().close()
        if self.db:
            try:
                await self.db.shutdown()
            except Exception:
                traceback.print_exc()


if __name__ == "__main__":
    token = os.getenv("BOT_TOKEN")
    if not token:
        sys.exit("❌ BOT_TOKEN is missing. Add BOT_TOKEN=your_token_here to .env")

    try:
        WingsForMyself().run(token)
    except discord.LoginFailure:
        sys.exit("❌ Invalid bot token. Check your .env file")
    except discord.PrivilegedIntentsRequired:
        sys.exit("❌ Turn on all Privileged Gateway Intents in the Developer Portal")
