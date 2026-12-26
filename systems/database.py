import os
import sys
import time
import asyncio
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import aiosqlite

# Set DATABASE_PATH in your environment to put the database on permanent storage.
# The Linux default (/tmp) is ERASED when the host restarts or redeploys.
DATABASE_PATH = os.getenv("DATABASE_PATH") or (
    "wingsformyself.db" if sys.platform == "win32" else "/tmp/wingsformyself.db"
)
BACKUP_DIR = Path(DATABASE_PATH).parent / "backups"
BACKUPS_TO_KEEP = 3

Params = Union[tuple, dict, None]

TABLES = """
-- ========== GUILD CONFIGURATION ==========
CREATE TABLE IF NOT EXISTS guild_config (
    guild_id INTEGER PRIMARY KEY,
    prefix TEXT DEFAULT ',,',
    modlog_channel INTEGER,
    jail_role_id INTEGER,
    jail_channel_id INTEGER,
    welcome_channel INTEGER,
    welcome_message TEXT DEFAULT 'Welcome {user.mention} to {server}!',
    goodbye_channel INTEGER,
    goodbye_message TEXT DEFAULT '{user.name} has left {server}.',
    boost_channel INTEGER,
    boost_message TEXT DEFAULT '{user.mention} just boosted {server}!',
    muted_role_id INTEGER,
    image_muted_role_id INTEGER,
    strip_roles_on_jail INTEGER DEFAULT 0,
    automod_spam INTEGER DEFAULT 0,
    automod_caps INTEGER DEFAULT 0,
    automod_links INTEGER DEFAULT 0,
    automod_invites INTEGER DEFAULT 0,
    automod_nsfw INTEGER DEFAULT 0,
    automod_blacklist INTEGER DEFAULT 0,
    antinuke_ban INTEGER DEFAULT 0,
    antinuke_kick INTEGER DEFAULT 0,
    antinuke_channel_delete INTEGER DEFAULT 0,
    antinuke_role_delete INTEGER DEFAULT 0,
    raid_mode INTEGER DEFAULT 0,
    join_gate INTEGER DEFAULT 0
);

-- ========== MODERATION TABLES ==========
CREATE TABLE IF NOT EXISTS modlogs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    reason TEXT,
    duration TEXT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL,
    reason TEXT NOT NULL,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS warn_thresholds (
    guild_id INTEGER NOT NULL,
    warn_count INTEGER NOT NULL,
    action TEXT NOT NULL,
    duration TEXT,
    PRIMARY KEY (guild_id, warn_count)
);

CREATE TABLE IF NOT EXISTS hardbans (
    user_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    reason TEXT,
    moderator_id INTEGER NOT NULL,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, guild_id)
);

CREATE TABLE IF NOT EXISTS jailed_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL,
    reason TEXT,
    jailed_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    release_at DATETIME,
    jail_role_id INTEGER NOT NULL,
    jail_channel_id INTEGER
);

CREATE TABLE IF NOT EXISTS jailed_roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    role_id INTEGER NOT NULL,
    UNIQUE(user_id, guild_id, role_id)
);

CREATE TABLE IF NOT EXISTS stripped_roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL,
    reason TEXT,
    restore_at TIMESTAMP,
    role_ids TEXT,
    stripped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS channel_mutes (
    channel_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    release_at TIMESTAMP,
    PRIMARY KEY (channel_id, user_id)
);

CREATE TABLE IF NOT EXISTS fake_permissions (
    guild_id INTEGER NOT NULL,
    target_id INTEGER NOT NULL,
    target_type TEXT NOT NULL,
    permission_name TEXT NOT NULL,
    granted_by INTEGER NOT NULL,
    PRIMARY KEY (guild_id, target_id, permission_name)
);

CREATE TABLE IF NOT EXISTS sticky_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    content TEXT NOT NULL,
    interval INTEGER DEFAULT 0,
    enabled INTEGER DEFAULT 1,
    last_message_id INTEGER,
    is_embed INTEGER DEFAULT 0,
    expires_at REAL,
    embed_json TEXT
);

CREATE TABLE IF NOT EXISTS autoresponders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER,
    trigger_text TEXT NOT NULL,
    response_text TEXT NOT NULL,
    match_type TEXT DEFAULT 'exact',
    enabled INTEGER DEFAULT 1,
    cooldown INTEGER DEFAULT 5,
    is_embed INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS autoreacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER,
    trigger_text TEXT NOT NULL,
    emoji TEXT NOT NULL,
    match_type TEXT DEFAULT 'exact',
    enabled INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS forms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    channel_id INTEGER,
    log_channel_id INTEGER,
    sticky_id INTEGER,
    is_open INTEGER DEFAULT 0,
    created_by INTEGER NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    button_label TEXT DEFAULT 'Apply',
    button_emoji TEXT DEFAULT '📝',
    button_color TEXT DEFAULT 'green',
    reward_role_id INTEGER,
    cooldown INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS form_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    form_id INTEGER NOT NULL,
    question_text TEXT NOT NULL,
    question_type TEXT NOT NULL DEFAULT 'short',
    options TEXT,
    position INTEGER NOT NULL,
    required INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS form_responses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    form_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    responses_json TEXT NOT NULL,
    status TEXT DEFAULT 'pending',
    submitted_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    reviewed_by INTEGER,
    review_note TEXT,
    reviewed_at DATETIME
);

CREATE TABLE IF NOT EXISTS afk_users (
    user_id INTEGER NOT NULL,
    guild_id INTEGER,
    reason TEXT DEFAULT 'AFK',
    since_time DATETIME DEFAULT CURRENT_TIMESTAMP,
    original_nickname TEXT,
    PRIMARY KEY (user_id, guild_id)
);

CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    message TEXT NOT NULL,
    remind_at DATETIME NOT NULL,
    reminded INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS webhook_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    webhook_id INTEGER NOT NULL,
    webhook_name TEXT,
    user_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    message_content TEXT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS webhook_presets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    json_data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS temp_vc_channels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    owner_id INTEGER NOT NULL,
    text_channel_id INTEGER,
    panel_message_id INTEGER,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    category_id INTEGER
);

CREATE TABLE IF NOT EXISTS vc_config (
    guild_id INTEGER PRIMARY KEY,
    creator_channel_id INTEGER,
    panel_channel_id INTEGER,
    category_id INTEGER,
    default_name TEXT DEFAULT '{user}''s VC',
    default_limit INTEGER DEFAULT 0,
    create_text_channel INTEGER DEFAULT 0,
    inactive_timeout INTEGER DEFAULT 1,
    locked_role_id INTEGER
);

CREATE TABLE IF NOT EXISTS vc_user_settings (
    channel_id INTEGER PRIMARY KEY,
    is_locked INTEGER DEFAULT 0,
    user_limit INTEGER DEFAULT 0,
    bitrate INTEGER,
    custom_name TEXT
);

CREATE TABLE IF NOT EXISTS vc_whitelist (
    channel_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    PRIMARY KEY (channel_id, user_id)
);

CREATE TABLE IF NOT EXISTS vc_blocked (
    channel_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    PRIMARY KEY (channel_id, user_id)
);

CREATE TABLE IF NOT EXISTS vc_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS vc_activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    join_time DATETIME NOT NULL,
    leave_time DATETIME,
    duration INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS economy (
    user_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    wallet INTEGER DEFAULT 100,
    bank INTEGER DEFAULT 0,
    last_daily TIMESTAMP,
    last_work TIMESTAMP,
    streak INTEGER DEFAULT 0,
    last_rob TIMESTAMP,
    PRIMARY KEY (user_id, guild_id)
);

CREATE TABLE IF NOT EXISTS shop_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    price INTEGER NOT NULL,
    description TEXT,
    role_id INTEGER,
    stock INTEGER DEFAULT -1
);

CREATE TABLE IF NOT EXISTS inventory (
    user_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    item_id INTEGER NOT NULL,
    quantity INTEGER DEFAULT 1,
    PRIMARY KEY (user_id, guild_id, item_id)
);

CREATE TABLE IF NOT EXISTS command_aliases (
    guild_id INTEGER NOT NULL,
    command_name TEXT NOT NULL,
    alias TEXT NOT NULL,
    PRIMARY KEY (guild_id, alias)
);

CREATE TABLE IF NOT EXISTS message_edits (
    channel_id INTEGER NOT NULL,
    message_id INTEGER PRIMARY KEY,
    author_id INTEGER NOT NULL,
    old_content TEXT,
    new_content TEXT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS embed_presets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    json_data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS security_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER,
    action TEXT NOT NULL,
    target_id INTEGER,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS profiles (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    bio TEXT,
    color INTEGER,
    reps INTEGER NOT NULL DEFAULT 0,
    last_rep REAL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id INTEGER NOT NULL,
    setting TEXT NOT NULL,
    channel_id INTEGER DEFAULT 0,
    value TEXT,
    PRIMARY KEY (guild_id, setting)
);

CREATE TABLE IF NOT EXISTS levels (
    user_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    xp INTEGER DEFAULT 0,
    level INTEGER DEFAULT 1,
    last_xp TIMESTAMP,
    PRIMARY KEY (user_id, guild_id)
);

CREATE TABLE IF NOT EXISTS level_config (
    guild_id INTEGER PRIMARY KEY,
    xp_per_message INTEGER DEFAULT 15,
    xp_cooldown INTEGER DEFAULT 60,
    level_up_channel INTEGER,
    level_up_message TEXT DEFAULT '{user.mention} reached level {level}!',
    enabled INTEGER DEFAULT 1,
    dm_on_level INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS temp_roles (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    role_id INTEGER NOT NULL,
    expires_at REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id, role_id)
);

CREATE TABLE IF NOT EXISTS role_persistence (
    user_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    role_id INTEGER NOT NULL,
    PRIMARY KEY (user_id, guild_id, role_id)
);

CREATE TABLE IF NOT EXISTS activity_roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    role_id INTEGER NOT NULL,
    condition_type TEXT NOT NULL,
    condition_value INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS reaction_tracking (
    message_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    author_id INTEGER NOT NULL,
    reaction_count INTEGER DEFAULT 0,
    last_updated TIMESTAMP,
    announced INTEGER DEFAULT 0,
    PRIMARY KEY (message_id)
);

CREATE TABLE IF NOT EXISTS reaction_roles (
    message_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    pick_one INTEGER DEFAULT 0,
    PRIMARY KEY (message_id)
);

CREATE TABLE IF NOT EXISTS reaction_role_emojis (
    message_id INTEGER NOT NULL,
    emoji TEXT NOT NULL,
    role_id INTEGER NOT NULL,
    PRIMARY KEY (message_id, emoji)
);

CREATE TABLE IF NOT EXISTS reaction_voters (
    message_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    PRIMARY KEY (message_id, user_id)
);

CREATE TABLE IF NOT EXISTS scrobbles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    song_name TEXT NOT NULL,
    artist TEXT,
    platform TEXT DEFAULT 'am',
    scrobbled_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS giveaways (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    message_id INTEGER,
    prize TEXT NOT NULL,
    winners_count INTEGER DEFAULT 1,
    required_role_id INTEGER,
    ends_at TIMESTAMP NOT NULL,
    active INTEGER DEFAULT 1,
    created_by INTEGER NOT NULL,
    winners TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    ended_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS giveaway_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    giveaway_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    entered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(giveaway_id, user_id)
);

CREATE TABLE IF NOT EXISTS scheduled_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    time TEXT NOT NULL,
    content TEXT NOT NULL,
    days TEXT,
    is_embed INTEGER DEFAULT 0,
    active INTEGER DEFAULT 1,
    last_run TIMESTAMP,
    created_by INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    interval_type TEXT DEFAULT 'daily',
    interval_value INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS user_stats (
    user_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    messages INTEGER DEFAULT 0,
    voice_time INTEGER DEFAULT 0,
    xp INTEGER DEFAULT 0,
    level INTEGER DEFAULT 1,
    last_active TIMESTAMP,
    PRIMARY KEY (user_id, guild_id)
);

CREATE TABLE IF NOT EXISTS voice_sessions (
    user_id INTEGER NOT NULL,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    join_time TIMESTAMP NOT NULL,
    PRIMARY KEY (user_id, guild_id)
);

CREATE TABLE IF NOT EXISTS welcome_config (
    guild_id INTEGER PRIMARY KEY,
    enabled INTEGER DEFAULT 0,
    welcome_channel INTEGER,
    welcome_message TEXT,
    leave_channel INTEGER,
    leave_message TEXT,
    use_webhook INTEGER DEFAULT 0,
    webhook_name TEXT,
    webhook_avatar TEXT,
    selfdestruct INTEGER DEFAULT 0,
    auto_role_id INTEGER
);

CREATE TABLE IF NOT EXISTS welcome_greets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    message TEXT NOT NULL,
    use_webhook INTEGER DEFAULT 0,
    webhook_name TEXT,
    webhook_avatar TEXT
);

CREATE TABLE IF NOT EXISTS booster_config (
    guild_id INTEGER PRIMARY KEY,
    enabled INTEGER DEFAULT 0,
    announce_channel INTEGER,
    message TEXT,
    booster_role_id INTEGER,
    base_role_id INTEGER,
    color_mode TEXT DEFAULT 'solid',
    color TEXT DEFAULT '2d8a4e'
);

CREATE TABLE IF NOT EXISTS booster_roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    role_id INTEGER NOT NULL,
    owner_id INTEGER NOT NULL,
    role_name TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS automod_whitelist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    target_id INTEGER NOT NULL,
    target_type TEXT NOT NULL,
    added_by INTEGER NOT NULL,
    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(guild_id, target_id, target_type)
);

CREATE TABLE IF NOT EXISTS automod_blacklist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    target_id INTEGER NOT NULL,
    target_type TEXT NOT NULL,
    added_by INTEGER NOT NULL,
    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(guild_id, target_id, target_type)
);

CREATE TABLE IF NOT EXISTS dashboard_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_name TEXT NOT NULL,
    setting TEXT NOT NULL,
    old_value,
    new_value,
    changed_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
"""

INDEXES = """
DROP INDEX IF EXISTS idx_modlogs_guild;
DROP INDEX IF EXISTS idx_modlogs_user;
DROP INDEX IF EXISTS idx_warnings_guild;
DROP INDEX IF EXISTS idx_warnings_user;
DROP INDEX IF EXISTS idx_reminders_remind;
CREATE INDEX IF NOT EXISTS idx_modlogs_member ON modlogs(guild_id, user_id);
CREATE INDEX IF NOT EXISTS idx_warnings_member ON warnings(guild_id, user_id);
CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(reminded, remind_at);
CREATE INDEX IF NOT EXISTS idx_jailed_users_guild ON jailed_users(guild_id);
CREATE INDEX IF NOT EXISTS idx_jailed_users_release ON jailed_users(release_at);
CREATE INDEX IF NOT EXISTS idx_stripped_roles_guild ON stripped_roles(guild_id);
CREATE INDEX IF NOT EXISTS idx_stripped_roles_restore ON stripped_roles(restore_at);
CREATE INDEX IF NOT EXISTS idx_channel_mutes_release ON channel_mutes(release_at);
CREATE INDEX IF NOT EXISTS idx_giveaways_active ON giveaways(active, ends_at);
CREATE INDEX IF NOT EXISTS idx_levels_guild ON levels(guild_id, level DESC);
CREATE INDEX IF NOT EXISTS idx_xp_guild ON levels(guild_id, xp DESC);
CREATE INDEX IF NOT EXISTS idx_autoresponders_guild ON autoresponders(guild_id);
CREATE INDEX IF NOT EXISTS idx_autoreacts_guild ON autoreacts(guild_id);
CREATE INDEX IF NOT EXISTS idx_sticky_channel ON sticky_messages(channel_id);
CREATE INDEX IF NOT EXISTS idx_history_guild ON dashboard_history(guild_id, id);
"""


class Database:
    """One shared SQLite connection, safe to use from every cog."""

    _instance: Optional["Database"] = None

    def __new__(cls) -> "Database":
        if cls._instance is None:
            self = super().__new__(cls)
            self._connection = None
            self._lock = asyncio.Lock()
            self._connect_lock = asyncio.Lock()
            self._owner = None
            self._backup_task = None
            cls._instance = self
        return cls._instance

    # ---------- connection ----------
    async def get_connection(self) -> aiosqlite.Connection:
        async with self._connect_lock:
            if self._connection is None:
                Path(DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)
                # isolation_level=None: each write saves itself unless inside transaction()
                conn = await aiosqlite.connect(DATABASE_PATH, isolation_level=None)
                conn.row_factory = aiosqlite.Row
                for pragma in ("journal_mode=WAL", "synchronous=NORMAL",
                               "busy_timeout=5000", "cache_size=-8000", "temp_store=MEMORY"):
                    await conn.execute(f"PRAGMA {pragma}")
                self._connection = conn
        return self._connection

    @asynccontextmanager
    async def _locked(self):
        """A lock the same task can re-enter, so db calls inside a transaction don't freeze."""
        task = asyncio.current_task()
        if self._owner is task:
            yield
            return
        async with self._lock:
            self._owner = task
            try:
                yield
            finally:
                self._owner = None

    @asynccontextmanager
    async def transaction(self):
        """All writes inside succeed together or not at all."""
        async with self._locked():
            conn = await self.get_connection()
            if conn.in_transaction:  # nested: the outer one decides
                yield conn
                return
            await conn.execute("BEGIN")
            try:
                yield conn
                await conn.commit()
            except BaseException:
                await conn.rollback()
                raise

    # ---------- setup ----------
    async def setup(self) -> None:
        conn = await self.get_connection()
        if await self.fetchval("SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'"):
            await self.backup()  # snapshot before changing anything

        async with self._locked():
            await conn.executescript(TABLES)
            await self._add_missing_columns(conn)
            await conn.executescript(INDEXES)

        if self._backup_task is None:
            self._backup_task = asyncio.create_task(self._daily_backups())

        print(f"✅ Database ready: {DATABASE_PATH}")
        if DATABASE_PATH.startswith("/tmp"):
            print("⚠️ Database is in /tmp. All data is lost on restart/redeploy. Set DATABASE_PATH.")

    async def _add_missing_columns(self, conn) -> None:
        """Upgrade old databases: add any column that is in TABLES but not on disk."""
        reference = sqlite3.connect(":memory:")
        try:
            reference.executescript(TABLES)
            names = reference.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
            for (table,) in names:
                cursor = await conn.execute(f"PRAGMA table_info({table})")
                existing = {row["name"] for row in await cursor.fetchall()}
                for _, column, kind, required, default, is_key in reference.execute(
                    f"PRAGMA table_info({table})"
                ):
                    if column in existing or is_key:
                        continue
                    definition = f"{column} {kind}"
                    # SQLite can't add a column with a "now" default to an existing table
                    if default is not None and default.upper() != "CURRENT_TIMESTAMP":
                        definition += f" DEFAULT {default}"
                        if required:
                            definition += " NOT NULL"
                    await conn.execute(f"ALTER TABLE {table} ADD COLUMN {definition}")
                    print(f"🔧 Added missing column {table}.{column}")
        finally:
            reference.close()

    # ---------- backups ----------
    async def backup(self) -> Optional[Path]:
        """Save today's copy of the database and keep only the newest few."""
        target = BACKUP_DIR / f"backup-{time.strftime('%Y-%m-%d')}.db"
        try:
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            async with self._locked():
                if not target.exists():
                    conn = await self.get_connection()
                    await conn.execute("VACUUM INTO ?", (str(target),))
            for old in sorted(BACKUP_DIR.glob("backup-*.db"))[:-BACKUPS_TO_KEEP]:
                old.unlink()
            return target
        except (OSError, sqlite3.Error) as e:
            print(f"⚠️ Backup failed: {e}")
            return None

    async def _daily_backups(self) -> None:
        while True:
            await asyncio.sleep(24 * 60 * 60)
            await self.backup()

    # ---------- queries ----------
    async def _run(self, query: str, params: Params, fetch: Optional[str] = None):
        async with self._locked():
            try:
                conn = await self.get_connection()
                cursor = await conn.execute(query, params or ())
                if fetch == "one":
                    row = await cursor.fetchone()
                    await cursor.close()
                    return dict(row) if row else None
                if fetch == "all":
                    return [dict(row) for row in await cursor.fetchall()]
                return cursor
            except Exception as e:
                print(f"❌ Database error: {e}\nQuery: {query}")
                raise

    async def execute(self, query: str, params: Params = None) -> aiosqlite.Cursor:
        return await self._run(query, params)

    # use_cache is still accepted so older cogs don't break. The cache was removed
    # because it kept returning old values after they had been changed.
    async def fetchone(self, query: str, params: Params = None,
                       use_cache: bool = False) -> Optional[Dict[str, Any]]:
        return await self._run(query, params, "one")

    async def fetchall(self, query: str, params: Params = None,
                       use_cache: bool = False) -> List[Dict[str, Any]]:
        return await self._run(query, params, "all")

    fetch = fetch_row = fetchone

    async def fetchval(self, query: str, params: Params = None) -> Any:
        row = await self.fetchone(query, params)
        return next(iter(row.values())) if row else None

    # ---------- helpers (table/column names must come from your code, never from users) ----------
    async def insert(self, table: str, data: Dict[str, Any]) -> int:
        columns = ", ".join(data)
        marks = ", ".join("?" * len(data))
        cursor = await self.execute(
            f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(data.values())
        )
        return cursor.lastrowid

    async def bulk_insert(self, table: str, data_list: List[Dict[str, Any]]) -> int:
        if not data_list:
            return 0
        keys = list(data_list[0])
        query = f"INSERT INTO {table} ({', '.join(keys)}) VALUES ({', '.join('?' * len(keys))})"
        async with self.transaction() as conn:
            await conn.executemany(query, [tuple(d[k] for k in keys) for d in data_list])
        return len(data_list)

    async def update(self, table: str, data: Dict[str, Any], where: str,
                     where_params: Optional[tuple] = None) -> int:
        changes = ", ".join(f"{key}=?" for key in data)
        cursor = await self.execute(
            f"UPDATE {table} SET {changes} WHERE {where}",
            tuple(data.values()) + tuple(where_params or ()),
        )
        return cursor.rowcount

    async def delete(self, table: str, where: str, params: Optional[tuple] = None) -> int:
        cursor = await self.execute(f"DELETE FROM {table} WHERE {where}", params)
        return cursor.rowcount

    async def exists(self, table: str, where: str, params: Optional[tuple] = None) -> bool:
        return await self.fetchone(f"SELECT 1 FROM {table} WHERE {where} LIMIT 1", params) is not None

    async def count(self, table: str, where: str = "1=1", params: Optional[tuple] = None) -> int:
        return await self.fetchval(f"SELECT COUNT(*) FROM {table} WHERE {where}", params) or 0

    async def close(self) -> None:
        """Does nothing on purpose: cogs share one connection. The bot calls shutdown()."""

    async def shutdown(self) -> None:
        if self._backup_task:
            self._backup_task.cancel()
            self._backup_task = None
        async with self._locked():
            if self._connection:
                await self._connection.close()
                self._connection = None
        Database._instance = None
        print("✅ Database connection closed")


async def get_db() -> Database:
    db = Database()
    await db.setup()
    return db
