import asyncpg
import os
import asyncio

DATABASE_URL = os.getenv("DATABASE_URL")

class IndexableRow:
    """A row that supports both index and key access (like SQLite)"""
    def __init__(self, data):
        self._data = data
        self._keys = list(data.keys())
        self._values = list(data.values())
    
    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return self._data[key]
    
    def __contains__(self, key):
        return key in self._data
    
    def get(self, key, default=None):
        return self._data.get(key, default)
    
    def keys(self):
        return self._keys
    
    def values(self):
        return self._values
    
    def items(self):
        return self._data.items()
    
    def __len__(self):
        return len(self._data)
    
    def __iter__(self):
        return iter(self._keys)

class Database:
    _instance = None
    _lock = asyncio.Lock()
    _pool = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._pool = None
        return cls._instance

    async def get_pool(self):
        if self._pool is None:
            self._pool = await asyncpg.create_pool(DATABASE_URL)
        return self._pool

    async def setup(self):
        """Create all tables if they don't exist"""
        pool = await self.get_pool()
        
        async with pool.acquire() as conn:
            # ========== GUILD CONFIGURATION ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS guild_config (
                    guild_id BIGINT PRIMARY KEY,
                    prefix TEXT DEFAULT ',,',
                    modlog_channel BIGINT,
                    jail_role_id BIGINT,
                    jail_channel_id BIGINT,
                    welcome_channel BIGINT,
                    welcome_message TEXT DEFAULT 'Welcome {user.mention} to {server}!',
                    goodbye_channel BIGINT,
                    goodbye_message TEXT DEFAULT '{user.name} has left {server}.',
                    boost_channel BIGINT,
                    boost_message TEXT DEFAULT '{user.mention} just boosted {server}!',
                    muted_role_id BIGINT,
                    image_muted_role_id BIGINT,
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
                )
            """)

            # ========== MODERATION TABLES ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS modlogs (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    moderator_id BIGINT NOT NULL,
                    action TEXT NOT NULL,
                    reason TEXT,
                    duration TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS warnings (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    moderator_id BIGINT NOT NULL,
                    reason TEXT NOT NULL,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS warn_thresholds (
                    guild_id BIGINT NOT NULL,
                    warn_count INTEGER NOT NULL,
                    action TEXT NOT NULL,
                    duration TEXT,
                    PRIMARY KEY (guild_id, warn_count)
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS hardbans (
                    user_id BIGINT NOT NULL,
                    guild_id BIGINT NOT NULL,
                    reason TEXT,
                    moderator_id BIGINT NOT NULL,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (user_id, guild_id)
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS jailed_users (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    moderator_id BIGINT NOT NULL,
                    reason TEXT,
                    jailed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    release_at TIMESTAMP,
                    jail_role_id BIGINT NOT NULL,
                    jail_channel_id BIGINT
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS jailed_roles (
                    id SERIAL PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    guild_id BIGINT NOT NULL,
                    role_id BIGINT NOT NULL,
                    UNIQUE(user_id, guild_id, role_id)
                )
            """)

            # ========== FAKE PERMISSIONS ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS fake_permissions (
                    guild_id BIGINT NOT NULL,
                    target_id BIGINT NOT NULL,
                    target_type TEXT NOT NULL,
                    permission_name TEXT NOT NULL,
                    granted_by BIGINT NOT NULL,
                    PRIMARY KEY (guild_id, target_id, permission_name)
                )
            """)

            # ========== STICKY MESSAGES ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS sticky_messages (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    content TEXT NOT NULL,
                    interval INTEGER DEFAULT 0,
                    enabled INTEGER DEFAULT 1,
                    last_message_id BIGINT,
                    is_embed INTEGER DEFAULT 0,
                    embed_json TEXT
                )
            """)

            # ========== AUTO RESPONDERS ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS autoresponders (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    channel_id BIGINT,
                    trigger_text TEXT NOT NULL,
                    response_text TEXT NOT NULL,
                    match_type TEXT DEFAULT 'exact',
                    enabled INTEGER DEFAULT 1,
                    cooldown INTEGER DEFAULT 5,
                    is_embed INTEGER DEFAULT 0
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS autoreacts (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    channel_id BIGINT,
                    trigger_text TEXT NOT NULL,
                    emoji TEXT NOT NULL,
                    match_type TEXT DEFAULT 'exact',
                    enabled INTEGER DEFAULT 1
                )
            """)

            # ========== FORMS SYSTEM ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS forms (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT,
                    channel_id BIGINT,
                    log_channel_id BIGINT,
                    sticky_id BIGINT,
                    is_open INTEGER DEFAULT 0,
                    created_by BIGINT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    button_label TEXT DEFAULT 'Apply',
                    button_emoji TEXT DEFAULT '📝',
                    button_color TEXT DEFAULT 'green'
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS form_questions (
                    id SERIAL PRIMARY KEY,
                    form_id INTEGER NOT NULL,
                    question_text TEXT NOT NULL,
                    question_type TEXT NOT NULL DEFAULT 'short',
                    options TEXT,
                    position INTEGER NOT NULL,
                    required INTEGER DEFAULT 1
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS form_responses (
                    id SERIAL PRIMARY KEY,
                    form_id INTEGER NOT NULL,
                    user_id BIGINT NOT NULL,
                    responses_json TEXT NOT NULL,
                    status TEXT DEFAULT 'pending',
                    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    reviewed_by BIGINT,
                    review_note TEXT
                )
            """)

            # ========== AFK & REMINDERS ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS afk_users (
                    user_id BIGINT NOT NULL,
                    guild_id BIGINT,
                    reason TEXT DEFAULT 'AFK',
                    since_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    original_nickname TEXT,
                    PRIMARY KEY (user_id, guild_id)
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS reminders (
                    id SERIAL PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    message TEXT NOT NULL,
                    remind_at TIMESTAMP NOT NULL,
                    reminded INTEGER DEFAULT 0
                )
            """)

            # ========== WEBHOOKS ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS webhook_logs (
                    id SERIAL PRIMARY KEY,
                    webhook_id BIGINT NOT NULL,
                    webhook_name TEXT,
                    user_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    message_content TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS webhook_presets (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    name TEXT NOT NULL,
                    json_data TEXT NOT NULL
                )
            """)

            # ========== VOICE SYSTEM ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS temp_vc_channels (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    owner_id BIGINT NOT NULL,
                    text_channel_id BIGINT,
                    panel_message_id BIGINT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    category_id BIGINT
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS vc_config (
                    guild_id BIGINT PRIMARY KEY,
                    creator_channel_id BIGINT,
                    panel_channel_id BIGINT,
                    category_id BIGINT,
                    default_name TEXT DEFAULT '{user}''s VC',
                    default_limit INTEGER DEFAULT 0,
                    create_text_channel INTEGER DEFAULT 0,
                    inactive_timeout INTEGER DEFAULT 1,
                    locked_role_id BIGINT
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS vc_user_settings (
                    channel_id BIGINT PRIMARY KEY,
                    is_locked INTEGER DEFAULT 0,
                    user_limit INTEGER DEFAULT 0,
                    bitrate INTEGER,
                    custom_name TEXT
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS vc_whitelist (
                    channel_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    PRIMARY KEY (channel_id, user_id)
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS vc_blocked (
                    channel_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    PRIMARY KEY (channel_id, user_id)
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS vc_logs (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    action TEXT NOT NULL,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS vc_activity (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    join_time TIMESTAMP NOT NULL,
                    leave_time TIMESTAMP,
                    duration INTEGER DEFAULT 0
                )
            """)

            # ========== ECONOMY SYSTEM ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS economy (
                    user_id BIGINT NOT NULL,
                    guild_id BIGINT NOT NULL,
                    wallet INTEGER DEFAULT 100,
                    bank INTEGER DEFAULT 0,
                    last_daily TIMESTAMP,
                    last_work TIMESTAMP,
                    last_rob TIMESTAMP,
                    PRIMARY KEY (user_id, guild_id)
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS shop_items (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    name TEXT NOT NULL,
                    price INTEGER NOT NULL,
                    description TEXT,
                    role_id BIGINT,
                    stock INTEGER DEFAULT -1
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS inventory (
                    user_id BIGINT NOT NULL,
                    guild_id BIGINT NOT NULL,
                    item_id INTEGER NOT NULL,
                    quantity INTEGER DEFAULT 1,
                    PRIMARY KEY (user_id, guild_id, item_id)
                )
            """)

            # ========== COMMAND SYSTEM ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS command_aliases (
                    guild_id BIGINT NOT NULL,
                    command_name TEXT NOT NULL,
                    alias TEXT NOT NULL,
                    PRIMARY KEY (guild_id, alias)
                )
            """)

            # ========== MESSAGE TRACKING ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS message_edits (
                    channel_id BIGINT NOT NULL,
                    message_id BIGINT PRIMARY KEY,
                    author_id BIGINT NOT NULL,
                    old_content TEXT,
                    new_content TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # ========== EMBED PRESETS ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS embed_presets (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    name TEXT NOT NULL,
                    json_data TEXT NOT NULL
                )
            """)

            # ========== SECURITY LOGS ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS security_logs (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    user_id BIGINT,
                    action TEXT NOT NULL,
                    target_id BIGINT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # ========== GUILD SETTINGS ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS guild_settings (
                    guild_id BIGINT NOT NULL,
                    setting TEXT NOT NULL,
                    channel_id BIGINT DEFAULT 0,
                    value TEXT,
                    PRIMARY KEY (guild_id, setting)
                )
            """)

            # ========== LEVELING SYSTEM ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS levels (
                    user_id BIGINT NOT NULL,
                    guild_id BIGINT NOT NULL,
                    xp INTEGER DEFAULT 0,
                    level INTEGER DEFAULT 1,
                    last_xp TIMESTAMP,
                    PRIMARY KEY (user_id, guild_id)
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS level_config (
                    guild_id BIGINT PRIMARY KEY,
                    xp_per_message INTEGER DEFAULT 15,
                    xp_cooldown INTEGER DEFAULT 60,
                    level_up_channel BIGINT,
                    level_up_message TEXT DEFAULT '{user.mention} reached level {level}!',
                    enabled INTEGER DEFAULT 1,
                    dm_on_level INTEGER DEFAULT 0
                )
            """)

            # ========== ROLE PERSISTENCE ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS role_persistence (
                    user_id BIGINT NOT NULL,
                    guild_id BIGINT NOT NULL,
                    role_id BIGINT NOT NULL,
                    PRIMARY KEY (user_id, guild_id, role_id)
                )
            """)

            # ========== ACTIVITY ROLES ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS activity_roles (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    role_id BIGINT NOT NULL,
                    condition_type TEXT NOT NULL,
                    condition_value INTEGER NOT NULL
                )
            """)

            # ========== REACTION SYSTEM ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS reaction_tracking (
                    message_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    guild_id BIGINT NOT NULL,
                    author_id BIGINT NOT NULL,
                    reaction_count INTEGER DEFAULT 0,
                    last_updated TIMESTAMP,
                    PRIMARY KEY (message_id)
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS reaction_roles (
                    message_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    guild_id BIGINT NOT NULL,
                    PRIMARY KEY (message_id)
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS reaction_role_emojis (
                    message_id BIGINT NOT NULL,
                    emoji TEXT NOT NULL,
                    role_id BIGINT NOT NULL,
                    PRIMARY KEY (message_id, emoji)
                )
            """)

            # ========== MUSIC SCROBBLES ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS scrobbles (
                    id SERIAL PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    guild_id BIGINT NOT NULL,
                    song_name TEXT NOT NULL,
                    artist TEXT,
                    platform TEXT DEFAULT 'am',
                    scrobbled_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # ========== GIVEAWAY SYSTEM ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS giveaways (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    message_id BIGINT,
                    prize TEXT NOT NULL,
                    winners_count INTEGER DEFAULT 1,
                    required_role_id BIGINT,
                    ends_at TIMESTAMP NOT NULL,
                    active INTEGER DEFAULT 1,
                    created_by BIGINT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    ended_at TIMESTAMP
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS giveaway_entries (
                    id SERIAL PRIMARY KEY,
                    giveaway_id INTEGER NOT NULL,
                    user_id BIGINT NOT NULL,
                    entered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(giveaway_id, user_id)
                )
            """)

            # ========== SCHEDULED MESSAGES ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS scheduled_messages (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    time TEXT NOT NULL,
                    content TEXT NOT NULL,
                    days TEXT,
                    is_embed INTEGER DEFAULT 0,
                    active INTEGER DEFAULT 1,
                    last_run TIMESTAMP,
                    created_by BIGINT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    interval_type TEXT DEFAULT 'daily',
                    interval_value INTEGER DEFAULT 1
                )
            """)

            # ========== USER STATS ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS user_stats (
                    user_id BIGINT NOT NULL,
                    guild_id BIGINT NOT NULL,
                    messages INTEGER DEFAULT 0,
                    voice_time INTEGER DEFAULT 0,
                    xp INTEGER DEFAULT 0,
                    level INTEGER DEFAULT 1,
                    last_active TIMESTAMP,
                    PRIMARY KEY (user_id, guild_id)
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS voice_sessions (
                    user_id BIGINT NOT NULL,
                    guild_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    join_time TIMESTAMP NOT NULL,
                    PRIMARY KEY (user_id, guild_id)
                )
            """)

            # ========== WELCOME SYSTEM ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS welcome_config (
                    guild_id BIGINT PRIMARY KEY,
                    enabled INTEGER DEFAULT 0,
                    welcome_channel BIGINT,
                    welcome_message TEXT,
                    leave_channel BIGINT,
                    leave_message TEXT,
                    use_webhook INTEGER DEFAULT 0,
                    webhook_name TEXT,
                    webhook_avatar TEXT,
                    selfdestruct INTEGER DEFAULT 0,
                    auto_role_id BIGINT
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS welcome_greets (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    channel_id BIGINT NOT NULL,
                    message TEXT NOT NULL,
                    use_webhook INTEGER DEFAULT 0,
                    webhook_name TEXT,
                    webhook_avatar TEXT
                )
            """)

            # ========== BOOSTER SYSTEM ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS booster_config (
                    guild_id BIGINT PRIMARY KEY,
                    enabled INTEGER DEFAULT 0,
                    announce_channel BIGINT,
                    message TEXT,
                    booster_role_id BIGINT,
                    base_role_id BIGINT,
                    color_mode TEXT DEFAULT 'solid',
                    color TEXT DEFAULT '2d8a4e'
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS booster_roles (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    role_id BIGINT NOT NULL,
                    owner_id BIGINT NOT NULL,
                    role_name TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # ========== CHANNEL MUTES ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS channel_mutes (
                    channel_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    release_at TIMESTAMP,
                    PRIMARY KEY (channel_id, user_id)
                )
            """)

            # ========== AUTOMOD WHITELIST/BLACKLIST ==========
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS automod_whitelist (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    target_id BIGINT NOT NULL,
                    target_type TEXT NOT NULL,
                    added_by BIGINT NOT NULL,
                    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(guild_id, target_id, target_type)
                )
            """)

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS automod_blacklist (
                    id SERIAL PRIMARY KEY,
                    guild_id BIGINT NOT NULL,
                    target_id BIGINT NOT NULL,
                    target_type TEXT NOT NULL,
                    added_by BIGINT NOT NULL,
                    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(guild_id, target_id, target_type)
                )
            """)
            
            print("✅ Database schema setup complete")

    # ========== QUERY METHODS (Return IndexableRow) ==========
    async def execute(self, query, *params):
        """Execute a query (INSERT, UPDATE, DELETE)"""
        pool = await self.get_pool()
        async with pool.acquire() as conn:
            return await conn.execute(query, *params)

    async def fetch(self, query, *params):
        """Fetch one row - returns IndexableRow (supports both [0] and ['column'])"""
        pool = await self.get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(query, *params)
            return IndexableRow(dict(row)) if row else None

    async def fetchall(self, query, *params):
        """Fetch all rows - returns list of IndexableRow"""
        pool = await self.get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(query, *params)
            return [IndexableRow(dict(row)) for row in rows]

    async def close(self):
        """Close the database connection pool"""
        if self._pool:
            await self._pool.close()
            self._pool = None