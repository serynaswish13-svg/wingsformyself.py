import aiosqlite
import os
import asyncio
import sys

# Detect OS and set appropriate database path
if sys.platform == 'win32':
    # Windows - use current directory
    DATABASE_PATH = "wingsformyself.db"
else:
    # Linux (Render) - use /tmp directory (writable)
    DATABASE_PATH = "/tmp/wingsformyself.db"

class Database:
    _instance = None
    _lock = asyncio.Lock()

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._connection = None
        return cls._instance

    async def get_connection(self):
        if self._connection is None:
            self._connection = await aiosqlite.connect(DATABASE_PATH)
            self._connection.row_factory = aiosqlite.Row
        return self._connection

    async def setup(self):
        async with self._lock:
            conn = await self.get_connection()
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

            -- ========== STRIPPED ROLES FOR AUTO-RESTORE ==========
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

            -- ========== CHANNEL MUTES ==========
            CREATE TABLE IF NOT EXISTS channel_mutes (
                channel_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                release_at TIMESTAMP,
                PRIMARY KEY (channel_id, user_id)
            );

            -- ========== FAKE PERMISSIONS ==========
            CREATE TABLE IF NOT EXISTS fake_permissions (
                guild_id INTEGER NOT NULL,
                target_id INTEGER NOT NULL,
                target_type TEXT NOT NULL,
                permission_name TEXT NOT NULL,
                granted_by INTEGER NOT NULL,
                PRIMARY KEY (guild_id, target_id, permission_name)
            );

            -- ========== STICKY MESSAGES ==========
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

            -- ========== AUTO RESPONDERS ==========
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

            -- ========== FORMS SYSTEM ==========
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

            -- ========== AFK & REMINDERS ==========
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

            -- ========== WEBHOOKS ==========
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

            -- ========== VOICE SYSTEM ==========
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

            -- ========== ECONOMY SYSTEM ==========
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

            -- ========== COMMAND SYSTEM ==========
            CREATE TABLE IF NOT EXISTS command_aliases (
                guild_id INTEGER NOT NULL,
                command_name TEXT NOT NULL,
                alias TEXT NOT NULL,
                PRIMARY KEY (guild_id, alias)
            );

            -- ========== MESSAGE TRACKING ==========
            CREATE TABLE IF NOT EXISTS message_edits (
                channel_id INTEGER NOT NULL,
                message_id INTEGER PRIMARY KEY,
                author_id INTEGER NOT NULL,
                old_content TEXT,
                new_content TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            -- ========== EMBED PRESETS ==========
            CREATE TABLE IF NOT EXISTS embed_presets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                json_data TEXT NOT NULL
            );

            -- ========== SECURITY LOGS ==========
            CREATE TABLE IF NOT EXISTS security_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id INTEGER,
                action TEXT NOT NULL,
                target_id INTEGER,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            -- ========== GUILD SETTINGS ==========
            CREATE TABLE IF NOT EXISTS guild_settings (
                guild_id INTEGER NOT NULL,
                setting TEXT NOT NULL,
                channel_id INTEGER DEFAULT 0,
                value TEXT,
                PRIMARY KEY (guild_id, setting)
            );

            -- ========== LEVELING SYSTEM ==========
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

            -- ========== ROLE PERSISTENCE ==========
            CREATE TABLE IF NOT EXISTS role_persistence (
                user_id INTEGER NOT NULL,
                guild_id INTEGER NOT NULL,
                role_id INTEGER NOT NULL,
                PRIMARY KEY (user_id, guild_id, role_id)
            );

            -- ========== ACTIVITY ROLES ==========
            CREATE TABLE IF NOT EXISTS activity_roles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                role_id INTEGER NOT NULL,
                condition_type TEXT NOT NULL,
                condition_value INTEGER NOT NULL
            );

            -- ========== REACTION SYSTEM ==========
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

            -- ========== MUSIC SCROBBLES ==========
            CREATE TABLE IF NOT EXISTS scrobbles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                guild_id INTEGER NOT NULL,
                song_name TEXT NOT NULL,
                artist TEXT,
                platform TEXT DEFAULT 'am',
                scrobbled_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            -- ========== GIVEAWAY SYSTEM ==========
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

            -- ========== SCHEDULED MESSAGES ==========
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

            -- ========== USER STATS ==========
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

            -- ========== WELCOME SYSTEM ==========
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

            -- ========== BOOSTER SYSTEM ==========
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

            -- ========== AUTOMOD WHITELIST ==========
            CREATE TABLE IF NOT EXISTS automod_whitelist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                target_id INTEGER NOT NULL,
                target_type TEXT NOT NULL,
                added_by INTEGER NOT NULL,
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(guild_id, target_id, target_type)
            );

            -- ========== AUTOMOD BLACKLIST ==========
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
            """
            await conn.executescript(schema)
            await conn.commit()
            print("✅ Database schema setup complete")

    async def execute(self, query, params=None):
        async with self._lock:
            conn = await self.get_connection()
            cursor = await conn.execute(query, params or ())
            await conn.commit()
            return cursor

    async def fetch(self, query, params=None):
        async with self._lock:
            conn = await self.get_connection()
            cursor = await conn.execute(query, params or ())
            return await cursor.fetchone()

    async def fetchall(self, query, params=None):
        async with self._lock:
            conn = await self.get_connection()
            cursor = await conn.execute(query, params or ())
            return await cursor.fetchall()

    async def close(self):
        async with self._lock:
            if self._connection:
                await self._connection.close()
                self._connection = None
                Database._instance = None