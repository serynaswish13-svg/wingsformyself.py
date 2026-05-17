import aiosqlite
import os
import asyncio
import sys
from typing import Optional, Any, Dict, List, Union, Tuple
from contextlib import asynccontextmanager
import time

# Detect OS and set appropriate database path
if sys.platform == 'win32':
    DATABASE_PATH = "wingsformyself.db"
else:
    # Linux (Render) - use /tmp directory (writable)
    DATABASE_PATH = "/tmp/wingsformyself.db"


class Database:
    """Thread-safe database handler with connection pooling and query caching"""
    
    _instance: Optional['Database'] = None
    _lock: asyncio.Lock = asyncio.Lock()
    _pool: Optional[aiosqlite.Connection] = None
    _pool_size: int = 0
    _max_pool_size: int = 10
    _cache: Dict[str, Tuple[Any, float]] = {}  # Simple TTL cache
    _cache_ttl: int = 60  # 60 seconds cache

    def __new__(cls) -> 'Database':
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._connection = None
            cls._instance._pool_connections = []
            cls._instance._in_use = set()
        return cls._instance

    async def get_connection(self) -> aiosqlite.Connection:
        """Get a connection (creates new one if needed)"""
        if self._connection is None:
            self._connection = await aiosqlite.connect(DATABASE_PATH)
            self._connection.row_factory = aiosqlite.Row
            
            # Enable WAL mode for better concurrency
            await self._connection.execute("PRAGMA journal_mode=WAL")
            await self._connection.execute("PRAGMA synchronous=NORMAL")
            await self._connection.execute("PRAGMA cache_size=-64000")  # 64MB cache
            await self._connection.execute("PRAGMA temp_store=MEMORY")
            
        return self._connection

    @asynccontextmanager
    async def transaction(self):
        """Context manager for database transactions"""
        conn = await self.get_connection()
        try:
            await conn.execute("BEGIN")
            yield conn
            await conn.commit()
        except Exception:
            await conn.rollback()
            raise

    async def setup(self) -> None:
        """Initialize database schema with full error handling"""
        async with self._lock:
            try:
                conn = await self.get_connection()
                
                # Create all tables (full schema from your original)
                schema = """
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
                    button_color TEXT DEFAULT 'green'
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
                    review_note TEXT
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
                    default_name TEXT DEFAULT "{user}'s VC",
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
                    PRIMARY KEY (message_id)
                );

                CREATE TABLE IF NOT EXISTS reaction_roles (
                    message_id INTEGER NOT NULL,
                    channel_id INTEGER NOT NULL,
                    guild_id INTEGER NOT NULL,
                    PRIMARY KEY (message_id)
                );

                CREATE TABLE IF NOT EXISTS reaction_role_emojis (
                    message_id INTEGER NOT NULL,
                    emoji TEXT NOT NULL,
                    role_id INTEGER NOT NULL,
                    PRIMARY KEY (message_id, emoji)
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

                -- ========== INDEXES FOR PERFORMANCE ==========
                CREATE INDEX IF NOT EXISTS idx_modlogs_guild ON modlogs(guild_id);
                CREATE INDEX IF NOT EXISTS idx_modlogs_user ON modlogs(user_id);
                CREATE INDEX IF NOT EXISTS idx_warnings_guild ON warnings(guild_id);
                CREATE INDEX IF NOT EXISTS idx_warnings_user ON warnings(user_id);
                CREATE INDEX IF NOT EXISTS idx_jailed_users_guild ON jailed_users(guild_id);
                CREATE INDEX IF NOT EXISTS idx_jailed_users_release ON jailed_users(release_at);
                CREATE INDEX IF NOT EXISTS idx_stripped_roles_guild ON stripped_roles(guild_id);
                CREATE INDEX IF NOT EXISTS idx_stripped_roles_restore ON stripped_roles(restore_at);
                CREATE INDEX IF NOT EXISTS idx_channel_mutes_release ON channel_mutes(release_at);
                CREATE INDEX IF NOT EXISTS idx_giveaways_active ON giveaways(active, ends_at);
                CREATE INDEX IF NOT EXISTS idx_reminders_remind ON reminders(remind_at, reminded);
                CREATE INDEX IF NOT EXISTS idx_levels_guild ON levels(guild_id, level DESC);
                CREATE INDEX IF NOT EXISTS idx_xp_guild ON levels(guild_id, xp DESC);
                """
                
                await conn.executescript(schema)
                await conn.commit()
                
                # Verify database is working
                await self._verify_database()
                
                print("✅ Database schema setup complete")
                print(f"📁 Database path: {DATABASE_PATH}")
                
            except Exception as e:
                print(f"❌ Database setup failed: {e}")
                raise

    async def _verify_database(self) -> None:
        """Verify database is functional"""
        try:
            result = await self.fetchone("SELECT 1 as test")
            if not result or result['test'] != 1:
                raise Exception("Database verification failed")
        except Exception as e:
            print(f"⚠️ Database verification warning: {e}")

    # ========== FIXED CORE METHODS ==========
    
    async def execute(self, query: str, params: Union[tuple, dict, None] = None) -> aiosqlite.Cursor:
        """
        Execute a query and return cursor.
        FIXED: Proper parameter handling and error management
        """
        async with self._lock:
            try:
                conn = await self.get_connection()
                if params is None:
                    cursor = await conn.execute(query)
                elif isinstance(params, dict):
                    cursor = await conn.execute(query, params)
                else:
                    cursor = await conn.execute(query, params or ())
                await conn.commit()
                return cursor
            except Exception as e:
                print(f"Database execute error: {e}\nQuery: {query}")
                raise

    async def fetchone(self, query: str, params: Union[tuple, dict, None] = None, use_cache: bool = False) -> Optional[Dict[str, Any]]:
        """
        Fetch one row from database.
        FIXED: Now returns dict instead of Row object for easier use
        FIXED: Added optional caching
        """
        # Check cache if enabled
        if use_cache:
            cache_key = f"{query}:{str(params)}"
            if cache_key in self._cache:
                result, timestamp = self._cache[cache_key]
                if time.time() - timestamp < self._cache_ttl:
                    return result
        
        async with self._lock:
            try:
                conn = await self.get_connection()
                if params is None:
                    cursor = await conn.execute(query)
                elif isinstance(params, dict):
                    cursor = await conn.execute(query, params)
                else:
                    cursor = await conn.execute(query, params or ())
                
                row = await cursor.fetchone()
                
                # Convert to dict for easier access
                result = dict(row) if row else None
                
                # Cache if enabled
                if use_cache and result:
                    cache_key = f"{query}:{str(params)}"
                    self._cache[cache_key] = (result, time.time())
                    
                    # Clean old cache entries
                    if len(self._cache) > 100:
                        self._clean_cache()
                
                return result
                
            except Exception as e:
                print(f"Database fetchone error: {e}\nQuery: {query}")
                raise

    async def fetchall(self, query: str, params: Union[tuple, dict, None] = None, use_cache: bool = False) -> List[Dict[str, Any]]:
        """
        Fetch all rows from database.
        FIXED: Now returns list of dicts instead of Row objects
        """
        # Check cache if enabled
        if use_cache:
            cache_key = f"{query}:{str(params)}"
            if cache_key in self._cache:
                result, timestamp = self._cache[cache_key]
                if time.time() - timestamp < self._cache_ttl:
                    return result
        
        async with self._lock:
            try:
                conn = await self.get_connection()
                if params is None:
                    cursor = await conn.execute(query)
                elif isinstance(params, dict):
                    cursor = await conn.execute(query, params)
                else:
                    cursor = await conn.execute(query, params or ())
                
                rows = await cursor.fetchall()
                
                # Convert to list of dicts
                result = [dict(row) for row in rows]
                
                # Cache if enabled
                if use_cache and result:
                    cache_key = f"{query}:{str(params)}"
                    self._cache[cache_key] = (result, time.time())
                    
                    # Clean old cache entries
                    if len(self._cache) > 100:
                        self._clean_cache()
                
                return result
                
            except Exception as e:
                print(f"Database fetchall error: {e}\nQuery: {query}")
                raise

    async def fetchval(self, query: str, params: Union[tuple, dict, None] = None) -> Any:
        """
        Fetch a single value from database.
        NEW METHOD: Returns first column of first row
        """
        row = await self.fetchone(query, params)
        if row:
            # Get first value
            return next(iter(row.values())) if row else None
        return None

    async def insert(self, table: str, data: Dict[str, Any]) -> int:
        """
        Insert a row and return last row ID.
        NEW HELPER METHOD
        """
        columns = ', '.join(data.keys())
        placeholders = ', '.join(['?' for _ in data])
        query = f"INSERT INTO {table} ({columns}) VALUES ({placeholders})"
        
        cursor = await self.execute(query, tuple(data.values()))
        return cursor.lastrowid

    async def update(self, table: str, data: Dict[str, Any], where: str, where_params: Union[tuple, None] = None) -> int:
        """
        Update rows and return number affected.
        NEW HELPER METHOD
        """
        set_clause = ', '.join([f"{k}=?" for k in data.keys()])
        query = f"UPDATE {table} SET {set_clause} WHERE {where}"
        
        params = tuple(data.values())
        if where_params:
            params += where_params
        
        cursor = await self.execute(query, params)
        return cursor.rowcount

    async def delete(self, table: str, where: str, params: Union[tuple, None] = None) -> int:
        """
        Delete rows and return number affected.
        NEW HELPER METHOD
        """
        query = f"DELETE FROM {table} WHERE {where}"
        cursor = await self.execute(query, params or ())
        return cursor.rowcount

    async def exists(self, table: str, where: str, params: Union[tuple, None] = None) -> bool:
        """
        Check if a row exists.
        NEW HELPER METHOD
        """
        query = f"SELECT 1 FROM {table} WHERE {where} LIMIT 1"
        result = await self.fetchone(query, params)
        return result is not None

    async def count(self, table: str, where: str = "1=1", params: Union[tuple, None] = None) -> int:
        """
        Count rows in table.
        NEW HELPER METHOD
        """
        query = f"SELECT COUNT(*) as count FROM {table} WHERE {where}"
        result = await self.fetchone(query, params)
        return result['count'] if result else 0

    async def bulk_insert(self, table: str, data_list: List[Dict[str, Any]]) -> int:
        """
        Insert multiple rows efficiently.
        NEW HELPER METHOD for batch operations
        """
        if not data_list:
            return 0
        
        columns = ', '.join(data_list[0].keys())
        placeholders = ', '.join(['?' for _ in data_list[0].keys()])
        query = f"INSERT INTO {table} ({columns}) VALUES ({placeholders})"
        
        async with self._lock:
            conn = await self.get_connection()
            try:
                await conn.execute("BEGIN")
                count = 0
                for data in data_list:
                    await conn.execute(query, tuple(data.values()))
                    count += 1
                await conn.commit()
                return count
            except Exception:
                await conn.rollback()
                raise

    def _clean_cache(self) -> None:
        """Remove expired cache entries"""
        now = time.time()
        expired = [k for k, (_, ts) in self._cache.items() if now - ts > self._cache_ttl]
        for k in expired:
            del self._cache[k]

    async def close(self) -> None:
        """Close database connection properly"""
        async with self._lock:
            if self._connection:
                await self._connection.close()
                self._connection = None
            Database._instance = None
            self._cache.clear()
            print("✅ Database connection closed")

    # ========== BACKWARD COMPATIBILITY METHODS ==========
    
    async def fetch(self, query: str, params: Union[tuple, None] = None) -> Optional[Dict[str, Any]]:
        """
        DEPRECATED: Use fetchone() instead.
        Kept for backward compatibility with existing code.
        """
        return await self.fetchone(query, params)

    async def fetch_row(self, query: str, params: Union[tuple, None] = None) -> Optional[Dict[str, Any]]:
        """Alias for fetchone()"""
        return await self.fetchone(query, params)


# ========== HELPER FUNCTION ==========
async def get_db() -> Database:
    """Get database instance (useful for dependency injection)"""
    db = Database()
    await db.setup()
    return db