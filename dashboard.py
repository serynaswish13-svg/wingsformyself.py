import time, asyncio, os, re
from datetime import datetime, timedelta
from flask import Flask, render_template_string, request, redirect
from systems.database import Database
import discord, aiohttp

app = Flask(__name__)

# ═══════════════════════════════════════════════════════════════════
#  GLOBAL HTML SKELETON – all pages use this base
# ═══════════════════════════════════════════════════════════════════
BASE = r"""
<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>WingsForMyself | Dashboard</title>
    <link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>🍃</text></svg>">
    <style>
        /* ═══════════ DESIGN TOKENS ═══════════ */
        :root {
            --bg: #f0f7f4; --card: #ffffff; --border: #c8e6c9;
            --text: #1e2f1e; --muted: #5a7d5a; --accent: #2d8a4e;
            --accent-hover: #1b6e34; --light: #e8f5e9; --dark: #1b5e20;
            --red: #c62828; --yellow: #f9a825;
            --shadow: 0 2px 16px rgba(46,125,50,0.08);
            --radius: 14px; --transition: 0.2s ease;
            --sidebar-width: 260px;
        }
        [data-theme="dark"] {
            --bg: #0d1117; --card: #161b22; --border: #30363d;
            --text: #c9d1d9; --muted: #8b949e; --accent: #3fb950;
            --accent-hover: #2ea043; --light: #21262d; --dark: #f0f6fc;
            --shadow: 0 2px 16px rgba(0,0,0,0.3);
        }
        * { margin:0; padding:0; box-sizing:border-box; }
        body { background:var(--bg); color:var(--text); font-family:'Inter',system-ui,sans-serif; line-height:1.6; min-height:100vh; display:flex; }
        /* ═══════════ SIDEBAR ═══════════ */
        .sidebar { width:var(--sidebar-width); background:var(--card); border-right:1px solid var(--border); padding:1.5rem 1rem; display:flex; flex-direction:column; gap:2rem; position:fixed; top:0; left:0; height:100vh; z-index:200; transition:transform var(--transition); }
        .sidebar.hidden { transform:translateX(-100%); }
        .sidebar .logo { font-size:1.4rem; font-weight:800; color:var(--accent); }
        .sidebar nav { display:flex; flex-direction:column; gap:0.5rem; }
        .sidebar nav a { color:var(--muted); text-decoration:none; padding:0.6rem 1rem; border-radius:8px; font-weight:500; transition:var(--transition); }
        .sidebar nav a:hover, .sidebar nav a.active { background:var(--light); color:var(--accent); }
        .sidebar .theme-toggle { margin-top:auto; display:flex; align-items:center; gap:0.5rem; cursor:pointer; color:var(--muted); }
        /* ═══════════ MAIN CONTENT ═══════════ */
        .main { margin-left:var(--sidebar-width); flex:1; padding:2rem; transition:margin var(--transition); }
        .main.expanded { margin-left:0; }
        .hamburger { display:none; position:fixed; top:1rem; left:1rem; z-index:300; background:var(--card); border:1px solid var(--border); border-radius:8px; padding:0.5rem; cursor:pointer; }
        @media(max-width:768px){
            .sidebar { transform:translateX(-100%); }
            .sidebar.visible { transform:translateX(0); }
            .main { margin-left:0; }
            .hamburger { display:block; }
        }
        /* ═══════════ CARDS & COMPONENTS ═══════════ */
        .card { background:var(--card); border:1px solid var(--border); border-radius:var(--radius); padding:1.8rem; margin-bottom:1.5rem; box-shadow:var(--shadow); }
        h1 { color:var(--accent); font-size:1.8rem; margin-bottom:0.3rem; font-weight:700; }
        h2 { color:var(--dark); margin-bottom:1rem; font-size:1.15rem; font-weight:600; }
        .subtitle { color:var(--muted); margin-bottom:1.5rem; }
        .grid-4 { display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:1rem; margin-bottom:1.5rem; }
        .stat-card { background:var(--card); border:1px solid var(--border); border-radius:var(--radius); padding:1.5rem; text-align:center; box-shadow:var(--shadow); transition:transform var(--transition); }
        .stat-card:hover { transform:translateY(-2px); }
        .stat-card .num { font-size:2.2rem; font-weight:800; color:var(--accent); }
        .stat-card .lbl { color:var(--muted); font-size:0.85rem; text-transform:uppercase; letter-spacing:0.5px; }
        .status-dot { display:inline-block; width:12px; height:12px; border-radius:50%; margin-right:0.5rem; }
        .status-dot.online { background:var(--accent); box-shadow:0 0 10px var(--accent); animation:pulse 2s infinite; }
        .status-dot.offline { background:var(--red); }
        @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:0.4} }
        .btn { display:inline-block; padding:0.6rem 1.4rem; border-radius:8px; text-decoration:none; font-weight:600; transition:var(--transition); border:none; cursor:pointer; font-size:0.9rem; font-family:inherit; }
        .btn-primary { background:var(--accent); color:#fff; }
        .btn-primary:hover { background:var(--accent-hover); transform:translateY(-1px); box-shadow:0 4px 12px rgba(45,138,78,0.3); }
        .btn-outline { background:transparent; border:2px solid var(--accent); color:var(--accent); }
        .btn-outline:hover { background:var(--light); }
        .btn-sm { padding:0.4rem 1rem; font-size:0.8rem; }
        .btn-danger { background:var(--red); color:#fff; }
        .tabs { display:flex; gap:0.3rem; margin-bottom:0; flex-wrap:wrap; }
        .tab-btn { padding:0.6rem 1.2rem; border:none; background:var(--light); color:var(--muted); border-radius:10px 10px 0 0; cursor:pointer; font-weight:600; font-size:0.85rem; transition:var(--transition); }
        .tab-btn.active { background:var(--accent); color:#fff; }
        .tab-pane { display:none; background:var(--card); border:1px solid var(--border); border-radius:0 var(--radius) var(--radius) var(--radius); padding:1.5rem; margin-top:-1px; }
        .tab-pane.active { display:block; }
        .form-row { display:flex; flex-wrap:wrap; gap:0.8rem; align-items:center; padding:0.6rem 0; border-bottom:1px solid var(--border); }
        .form-row:last-child { border-bottom:none; }
        .form-row label { font-weight:600; color:var(--muted); min-width:130px; font-size:0.9rem; }
        .form-row input, .form-row select, .form-row textarea { padding:0.5rem 0.8rem; border:1px solid var(--border); border-radius:6px; background:var(--bg); color:var(--text); font-family:inherit; font-size:0.9rem; }
        .form-row input:focus, .form-row select:focus, .form-row textarea:focus { outline:2px solid var(--accent); outline-offset:-1px; }
        .msg { background:var(--light); border-left:4px solid var(--accent); padding:0.8rem 1rem; border-radius:6px; margin-bottom:1rem; color:var(--accent); font-weight:500; animation:fadeIn 0.3s; }
        @keyframes fadeIn { from{opacity:0;transform:translateY(-5px)} to{opacity:1;transform:translateY(0)} }
        .guild-list { display:flex; flex-direction:column; gap:0.5rem; }
        .guild-row { display:flex; align-items:center; gap:1rem; padding:1rem; border-radius:10px; transition:background var(--transition); }
        .guild-row:hover { background:var(--light); }
        .guild-row img { width:44px; height:44px; border-radius:50%; background:var(--light); }
        .guild-row .info { flex:1; }
        .guild-row .info h3 { font-size:1rem; font-weight:600; }
        .guild-row .info p { color:var(--muted); font-size:0.85rem; }
        .badge { display:inline-block; padding:0.2rem 0.6rem; border-radius:12px; font-size:0.75rem; font-weight:600; background:var(--light); color:var(--accent); }
        .search-bar { width:100%; padding:0.6rem 1rem; border:1px solid var(--border); border-radius:8px; background:var(--bg); color:var(--text); margin-bottom:1rem; }
        footer { text-align:center; padding:2rem; color:var(--muted); font-size:0.85rem; border-top:1px solid var(--border); margin-top:2rem; }
        .avatar-preview { width:80px; height:80px; border-radius:50%; object-fit:cover; border:3px solid var(--accent); }
        .cmd-cat { margin-bottom:1.5rem; }
        .cmd-cat h3 { color:var(--accent); margin-bottom:0.5rem; font-size:1rem; }
        .cmd-item { padding:0.4rem 0; border-bottom:1px dotted var(--border); display:flex; gap:1rem; font-family:'Fira Code',monospace; font-size:0.9rem; }
        .cmd-item .name { color:var(--dark); font-weight:600; min-width:160px; }
        .cmd-item .desc { color:var(--muted); }
        .log-entry { padding:0.6rem; border-bottom:1px solid var(--border); display:flex; gap:1rem; align-items:center; }
        .log-entry .time { color:var(--muted); font-size:0.85rem; min-width:100px; }
        .log-entry .action { font-weight:600; color:var(--accent); min-width:80px; }
        .log-entry .details { flex:1; color:var(--text); font-size:0.9rem; }
    </style>
</head>
<body>
    <div class="hamburger" onclick="document.querySelector('.sidebar').classList.toggle('visible')">☰</div>
    <aside class="sidebar" id="sidebar">
        <div class="logo">Wings<span style="color:var(--dark)">ForMyself</span></div>
        <nav>
            <a href="/" class="{{ active_home }}">Home</a>
            <a href="/commands" class="{{ active_commands }}">Commands</a>
            <a href="/customize" class="{{ active_customize }}">Customize Bot</a>
            <a href="/invite" class="{{ active_invite }}">Add to Server</a>
        </nav>
        <div class="theme-toggle" onclick="toggleTheme()">
            <span id="theme-icon">🌙</span> Dark Mode
        </div>
    </aside>
    <main class="main" id="mainContent">
        <div class="container">{{ content|safe }}</div>
        <footer>WingsForMyself Dashboard &copy; {{ year }}</footer>
    </main>
    <script>
        function switchTab(evt, paneId) {
            document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
            document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
            evt.target.classList.add('active');
            document.getElementById(paneId).classList.add('active');
        }
        function toggleTheme() {
            const html = document.documentElement;
            const icon = document.getElementById('theme-icon');
            if (html.getAttribute('data-theme') === 'dark') {
                html.setAttribute('data-theme', 'light');
                icon.textContent = '🌙';
                localStorage.setItem('theme', 'light');
            } else {
                html.setAttribute('data-theme', 'dark');
                icon.textContent = '☀️';
                localStorage.setItem('theme', 'dark');
            }
        }
        (function() {
            const saved = localStorage.getItem('theme');
            if (saved === 'dark') {
                document.documentElement.setAttribute('data-theme', 'dark');
                document.getElementById('theme-icon').textContent = '☀️';
            }
        })();
        function filterServers() {
            const input = document.getElementById('serverSearch');
            const filter = input.value.toLowerCase();
            document.querySelectorAll('.guild-row').forEach(row => {
                const name = row.querySelector('h3').textContent.toLowerCase();
                row.style.display = name.includes(filter) ? '' : 'none';
            });
        }
    </script>
</body>
</html>
"""

def render_page(active, content):
    return BASE.replace("{{ content|safe }}", content)\
               .replace("{{ active_home }}", "active" if active=="home" else "")\
               .replace("{{ active_commands }}", "active" if active=="commands" else "")\
               .replace("{{ active_customize }}", "active" if active=="customize" else "")\
               .replace("{{ active_invite }}", "active" if active=="invite" else "")\
               .replace("{{ year }}", str(datetime.utcnow().year))

# ═══════════════════════════════════════════════════════════════════
#  HELPER – run async DB queries in sync Flask routes
# ═══════════════════════════════════════════════════════════════════
def run_async(coro):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()

# ═══════════════════════════════════════════════════════════════════
#  PAGES
# ═══════════════════════════════════════════════════════════════════
def home_page(bot):
    online = bot.is_ready()
    uptime_sec = int(time.time() - bot.start_time) if hasattr(bot,'start_time') else 0
    uptime = f"{uptime_sec//3600}h {(uptime_sec%3600)//60}m"
    guilds = bot.guilds
    total_users = sum(g.member_count or 0 for g in guilds)

    guild_html = ""
    for g in guilds:
        icon = g.icon.url if g.icon else ""
        guild_html += f"""
        <div class="guild-row">
            <img src="{icon}" alt="" onerror="this.style.display='none'">
            <div class="info"><h3>{g.name}</h3><p>{g.member_count or 0} members</p></div>
            <a href="/manage/{g.id}" class="btn btn-outline btn-sm">Manage</a>
        </div>"""

    content = f"""
    <h1>Dashboard</h1>
    <p class="subtitle">Overview of your bot</p>
    <div class="grid-4">
        <div class="stat-card"><div class="num"><span class="status-dot {'online' if online else 'offline'}"></span></div><div class="lbl">{'Online' if online else 'Offline'}</div></div>
        <div class="stat-card"><div class="num">{uptime}</div><div class="lbl">Uptime</div></div>
        <div class="stat-card"><div class="num">{len(guilds)}</div><div class="lbl">Servers</div></div>
        <div class="stat-card"><div class="num">{total_users}</div><div class="lbl">Users</div></div>
    </div>
    <div class="card">
        <h2>Servers ({len(guilds)})</h2>
        <input type="text" class="search-bar" id="serverSearch" placeholder="Search servers..." oninput="filterServers()">
        <div class="guild-list">{guild_html if guild_html else '<p style="color:var(--muted)">No servers yet.</p>'}</div>
    </div>
    """
    return render_page("home", content)

def commands_page():
    cats = {
        "Moderation": [("ban @user [reason]", "Ban"), ("unban <id>", "Unban"), ("hardban @user", "Ban + auto-ban"), ("softban @user", "Purge messages"), ("kick @user", "Kick"), ("timeout @user <dur>", "Timeout"), ("mute/unmute", "Timeout alias"), ("rmute/unrmute", "Reaction mute"), ("imute/unimute", "Image mute"), ("warn @user <reason>", "Warn"), ("warnings @user", "View warnings"), ("clearwarns @user", "Clear warnings"), ("jail @user [dur]", "Jail"), ("unjail @user", "Unjail"), ("modsetup", "Auto-setup"), ("modlogs @user", "Mod history"), ("modlogschannel #ch", "Set modlog"), ("purge <amount>", "Delete messages"), ("slowmode <sec>", "Slowmode"), ("lock/unlock", "Lock channel"), ("hide/unhide", "Hide channel"), ("lockall/unlockall", "All channels"), ("hideall/unhideall", "All channels"), ("nuke", "Clone+delete"), ("warnconfig", "Thresholds"), ("hardbanlist/remove", "Manage hardbans")],
        "Voice": [("vcsetup", "Setup wizard"), ("vcname <name>", "Rename VC"), ("vclimit <0-99>", "Set limit"), ("vclock/vcunlock", "Lock/unlock"), ("vckick @user", "Kick"), ("vcmute/vcunmute", "Mute"), ("vcdeafen/vcundeafen", "Deafen"), ("vcwhitelist/vcblock", "Access"), ("vcclaim", "Claim"), ("vctransfer @user", "Transfer"), ("vcinfo", "Info"), ("vcactivity", "Activity")],
        "Economy": [("bal", "Balance"), ("daily", "Daily"), ("work", "Work"), ("deposit/withdraw", "Bank"), ("give @user <amt>", "Give"), ("rob @user", "Rob")],
        "Leveling": [("rank", "Rank"), ("lb", "Leaderboard"), ("levelconfig xp/cooldown/channel/dm/toggle/set/reset/reward/show", "Configure")],
        "Roles": [("role create/delete/rename/color/info/give/take", "Manage"), ("role restore toggle/save", "Persistence"), ("welcome/leave channel/message/webhook/selfdestruct", "Greetings"), ("autorole add/remove/list", "Auto-role")],
        "Activity Roles": [("activityrole add/remove/list/check", "Activity-based roles")],
        "Reactions": [("rr <msgID> <emoji> @role", "Reaction role"), ("popularity threshold/role", "Popularity")],
        "Webhooks": [("webhook", "UI panel"), ("whcreate/whsend/whdelete/whlist", "Manage")],
        "Utility": [("ping", "Latency"), ("uptime", "Uptime"), ("dashboard", "Link"), ("userinfo @user", "User info"), ("serverinfo", "Server info"), ("avatar @user", "Avatar"), ("invite", "Invite link"), ("afk <reason>", "AFK"), ("remind <time> <msg>", "Reminder"), ("snipe/es", "Deleted/edited"), ("clearsnipe", "Clear"), ("embed <json>", "JSON embed"), ("autopublish", "Auto-publish")],
        "Settings": [("settings", "Menu"), ("prefix <new>", "Prefix"), ("alias add/remove/list", "Aliases")],
        "Automod": [("automod nsfw/spam/caps/links/invites/blacklist/channels/show", "Configure")],
        "Vanity": [("vanity code/role/channel/strict/toggle/check/show", "Vanity system")],
        "Owner": [("botname <name>", "Username"), ("botavatar <url>", "Avatar"), ("botstatus <type> <text>", "Status")],
    }
    cmd_html = ""
    for cat, cmds in cats.items():
        cmd_html += f'<div class="cmd-cat"><h3>{cat}</h3>'
        for name, desc in cmds:
            cmd_html += f'<div class="cmd-item"><span class="name">,,{name}</span><span class="desc">{desc}</span></div>'
        cmd_html += '</div>'
    content = f'<h1>Command Reference</h1><p class="subtitle">All commands use prefix <code>,,</code> or slash <code>/</code></p><div class="card">{cmd_html}</div>'
    return render_page("commands", content)

def customize_page(bot, message=""):
    avatar_url = bot.user.display_avatar.url if bot.user else ""
    msg_html = f'<div class="msg">{message}</div>' if message else ""
    content = f"""
    <h1>Customize Bot</h1>
    <p class="subtitle">Update bot appearance and status.</p>
    {msg_html}
    <div class="card">
        <h2>Profile</h2>
        <img src="{avatar_url}" class="avatar-preview" id="preview" style="margin-bottom:1rem;">
        <form method="POST" action="/customize" class="form-row">
            <label>Avatar URL</label>
            <input type="text" name="avatar_url" placeholder="https://...">
            <button class="btn btn-primary btn-sm">Update</button>
        </form>
        <form method="POST" action="/customize" class="form-row">
            <label>Username</label>
            <input type="text" name="username" value="{bot.user.name if bot.user else ''}" maxlength="32">
            <button class="btn btn-primary btn-sm">Update</button>
        </form>
        <form method="POST" action="/customize" class="form-row">
            <label>Status</label>
            <select name="status_type"><option value="playing">Playing</option><option value="watching">Watching</option><option value="listening">Listening</option><option value="competing">Competing</option></select>
            <input type="text" name="status_text" placeholder=",,help">
            <button class="btn btn-primary btn-sm">Update</button>
        </form>
    </div>
    """
    return render_page("customize", content)

def invite_page():
    cid = os.getenv("CLIENT_ID", "YOUR_CLIENT_ID")
    link = f"https://discord.com/oauth2/authorize?client_id={cid}&permissions=8&scope=bot%20applications.commands"
    content = f"""
    <h1>Add to Server</h1>
    <p class="subtitle">Invite WingsForMyself with full permissions.</p>
    <div class="card" style="text-align:center;">
        <p style="font-size:1.1rem;margin-bottom:1.5rem;">Click below to add the bot.</p>
        <a href="{link}" class="btn btn-primary" style="font-size:1.1rem;padding:1rem 2.5rem;">Invite Bot</a>
        <br><br>
        <button class="btn btn-outline btn-sm" onclick="navigator.clipboard.writeText('{link}');this.textContent='Copied!'">Copy Link</button>
    </div>
    """
    return render_page("invite", content)

# ═══════════════════════════════════════════════════════════════════
#  SERVER MANAGEMENT – giant function with multiple tabs
# ═══════════════════════════════════════════════════════════════════
def manage_page(bot, guild_id, message=""):
    guild = bot.get_guild(guild_id)
    if not guild:
        return render_page("home", '<div class="card"><p>Server not found.</p></div>')

    async def fetch_data():
        db = Database()
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (guild_id,))
        lc = await db.fetch("SELECT * FROM level_config WHERE guild_id=?", (guild_id,))
        vc = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (guild_id,))
        vanity_en = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_enabled'", (guild_id,))
        vanity_code = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (guild_id,))
        vanity_role = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_role'", (guild_id,))
        vanity_ch = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_channel'", (guild_id,))
        vanity_strict = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_strict'", (guild_id,))
        modlogs = await db.fetchall("SELECT action,user_id,moderator_id,reason,timestamp FROM modlogs WHERE guild_id=? ORDER BY timestamp DESC LIMIT 50", (guild_id,))
        # Automod thresholds (spam etc) stored in guild_settings
        spam_threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_threshold'", (guild_id,))
        spam_action = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_action'", (guild_id,))
        caps_threshold = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_threshold'", (guild_id,))
        blacklist_words = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (guild_id,))
        automod_channels = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='automod_channels'", (guild_id,))
        # Reaction roles
        rr = await db.fetchall("SELECT message_id, emoji, role_id FROM reaction_role_emojis WHERE message_id IN (SELECT message_id FROM reaction_roles WHERE guild_id=?)", (guild_id,))
        await db.close()
        return (config, lc, vc, vanity_en, vanity_code, vanity_role, vanity_ch, vanity_strict,
                modlogs, spam_threshold, spam_action, caps_threshold, blacklist_words, automod_channels, rr)

    data = run_async(fetch_data())
    (config, lc, vc, vanity_en, vanity_code, vanity_role, vanity_ch, vanity_strict,
     modlogs, spam_threshold, spam_action, caps_threshold, blacklist_words, automod_channels, rr) = data

    prefix = config['prefix'] if config else ",,"
    def on(v): return "selected" if v else ""
    def off(v): return "selected" if not v else ""

    ch_opts = lambda selected_id=0: "".join(f'<option value="{ch.id}" {"selected" if ch.id==selected_id else ""}>{ch.name}</option>' for ch in guild.text_channels)
    vc_opts = lambda selected_id=0: "".join(f'<option value="{ch.id}" {"selected" if ch.id==selected_id else ""}>{ch.name}</option>' for ch in guild.voice_channels)
    role_opts = lambda selected_id=0: "".join(f'<option value="{r.id}" {"selected" if r.id==selected_id else ""}>{r.name}</option>' for r in guild.roles if not r.managed and r.name != "@everyone")
    cat_opts = lambda selected_id=0: "".join(f'<option value="{cat.id}" {"selected" if cat.id==selected_id else ""}>{cat.name}</option>' for cat in guild.categories)

    msg_html = f'<div class="msg">{message}</div>' if message else ""

    # --- Modlog entries ---
    log_html = ""
    for log in modlogs:
        ts = datetime.fromisoformat(log[4]) if isinstance(log[4], str) else log[4]
        user = f"<@{log[1]}>"
        mod = f"<@{log[2]}>"
        log_html += f'<div class="log-entry"><span class="time">{ts.strftime("%m/%d %H:%M")}</span><span class="action">{log[0].upper()}</span><span class="details">{user} by {mod} – {log[3] or "No reason"}</span></div>'

    # --- Reaction roles list ---
    rr_html = ""
    for r in rr:
        emoji = r[1]
        role = guild.get_role(r[2])
        rr_html += f'<div class="log-entry"><span>{emoji}</span> → {role.mention if role else "Deleted Role"} (msg {r[0]})</div>'

    # --- Blacklist editor ---
    bl_words = blacklist_words['value'] if blacklist_words else ""
    bl_list = [w.strip() for w in bl_words.split(',') if w.strip()] if bl_words else []

    content = f"""
    <a href="/" class="back-link" style="color:var(--accent);">← Back</a>
    <h1>{guild.name}</h1>
    <p class="subtitle">{guild.member_count or 0} members</p>
    {msg_html}
    <div class="tabs">
        <button class="tab-btn active" onclick="switchTab(event,'tab-general')">General</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-leveling')">Leveling</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-voice')">Voice</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-automod')">Automod</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-vanity')">Vanity</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-embed')">Embed</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-modlogs')">Modlogs</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-reactions')">Reaction Roles</button>
    </div>

    <!-- GENERAL -->
    <div class="tab-pane active" id="tab-general">
        <form method="POST" class="form-row"><label>Prefix</label><input name="prefix" value="{prefix}" maxlength="5"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="prefix"></form>
        <form method="POST" class="form-row"><label>Leveling</label><select name="leveling"><option value="on" {on(lc and lc['enabled'])}>On</option><option value="off" {off(lc and lc['enabled'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="leveling"></form>
        <form method="POST" class="form-row"><label>Welcome Channel</label><select name="welcome_channel">{ch_opts(config['welcome_channel'] if config else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="welcome_channel"></form>
        <form method="POST" class="form-row"><label>Goodbye Channel</label><select name="goodbye_channel">{ch_opts(config['goodbye_channel'] if config else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="goodbye_channel"></form>
    </div>

    <!-- LEVELING -->
    <div class="tab-pane" id="tab-leveling">
        <form method="POST" class="form-row"><label>XP per message</label><input name="xp_per" value="{lc['xp_per_message'] if lc else 15}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="xp_per"></form>
        <form method="POST" class="form-row"><label>Cooldown (s)</label><input name="cooldown" value="{lc['xp_cooldown'] if lc else 60}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="cooldown"></form>
        <form method="POST" class="form-row"><label>Level-up Channel</label><select name="level_channel">{ch_opts(lc['level_up_channel'] if lc else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="level_channel"></form>
        <form method="POST" class="form-row"><label>Level-up Message</label><input name="level_message" value="{lc['level_up_message'] if lc else ''}" placeholder="{{user.mention}} reached level {{level}}!"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="level_message"></form>
        <form method="POST" class="form-row"><label>DM on Level-up</label><select name="dm"><option value="on" {on(lc and lc['dm_on_level'])}>On</option><option value="off" {off(lc and lc['dm_on_level'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="dm"></form>
    </div>

    <!-- VOICE -->
    <div class="tab-pane" id="tab-voice">
        <form method="POST" class="form-row"><label>Creator Channel</label><select name="vc_creator">{vc_opts(vc['creator_channel_id'] if vc else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vc_creator"></form>
        <form method="POST" class="form-row"><label>Category</label><select name="vc_category">{cat_opts(vc['category_id'] if vc else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vc_category"></form>
        <form method="POST" class="form-row"><label>Timeout (s)</label><input name="vc_timeout" value="{vc['inactive_timeout'] if vc else 300}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vc_timeout"></form>
    </div>

    <!-- AUTOMOD -->
    <div class="tab-pane" id="tab-automod">
        <form method="POST" class="form-row"><label>NSFW Filter</label><select name="nsfw"><option value="on" {on(config and config['automod_nsfw'])}>On</option><option value="off" {off(config and config['automod_nsfw'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="nsfw"></form>
        <form method="POST" class="form-row"><label>Spam Filter</label><select name="spam"><option value="on" {on(config and config['automod_spam'])}>On</option><option value="off" {off(config and config['automod_spam'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam"></form>
        <form method="POST" class="form-row"><label>Spam Threshold</label><input name="spam_threshold" value="{spam_threshold['value'] if spam_threshold else '5'}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam_threshold"></form>
        <form method="POST" class="form-row"><label>Spam Action</label><select name="spam_action"><option value="delete" {"selected" if (spam_action and spam_action['value']=='delete') else ""}>Delete</option><option value="mute" {"selected" if (spam_action and spam_action['value']=='mute') else ""}>Mute</option><option value="kick" {"selected" if (spam_action and spam_action['value']=='kick') else ""}>Kick</option><option value="ban" {"selected" if (spam_action and spam_action['value']=='ban') else ""}>Ban</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam_action"></form>
        <form method="POST" class="form-row"><label>Caps Filter</label><select name="caps"><option value="on" {on(config and config['automod_caps'])}>On</option><option value="off" {off(config and config['automod_caps'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="caps"></form>
        <form method="POST" class="form-row"><label>Caps Threshold</label><input name="caps_threshold" value="{caps_threshold['value'] if caps_threshold else '10'}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="caps_threshold"></form>
        <form method="POST" class="form-row"><label>Link Filter</label><select name="links"><option value="on" {on(config and config['automod_links'])}>On</option><option value="off" {off(config and config['automod_links'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="links"></form>
        <form method="POST" class="form-row"><label>Invite Filter</label><select name="invites"><option value="on" {on(config and config['automod_invites'])}>On</option><option value="off" {off(config and config['automod_invites'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="invites"></form>
        <form method="POST" class="form-row"><label>Blacklist</label><select name="blacklist"><option value="on" {on(config and config['automod_blacklist'])}>On</option><option value="off" {off(config and config['automod_blacklist'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="blacklist"></form>
        <form method="POST" class="form-row"><label>Monitored Channels</label><input name="automod_channels" value="{automod_channels['value'] if automod_channels else ''}" placeholder="Channel IDs, comma separated"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="automod_channels"></form>
        <hr>
        <h3>Blacklisted Words</h3>
        <div style="margin-bottom:1rem;">{', '.join(f'<span class="badge">{w} <a href="/manage/{guild_id}/remove_word/{w}" style="color:var(--red);text-decoration:none;">&times;</a></span>' for w in bl_list) if bl_list else '<span style="color:var(--muted)">None</span>'}</div>
        <form method="POST" action="/manage/{guild_id}/add_word" class="form-row">
            <input name="word" placeholder="word to blacklist"><button class="btn btn-primary btn-sm">Add</button>
        </form>
    </div>

    <!-- VANITY -->
    <div class="tab-pane" id="tab-vanity">
        <form method="POST" class="form-row"><label>Enabled</label><select name="vanity_enabled"><option value="on" {on(vanity_en and vanity_en['value']=='1')}>On</option><option value="off" {off(vanity_en and vanity_en['value']=='1')}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_enabled"></form>
        <form method="POST" class="form-row"><label>Vanity Code</label><input name="vanity_code" value="{vanity_code['value'] if vanity_code else ''}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_code"></form>
        <form method="POST" class="form-row"><label>Reward Role</label><select name="vanity_role">{role_opts(int(vanity_role['value']) if vanity_role else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_role"></form>
        <form method="POST" class="form-row"><label>Log Channel</label><select name="vanity_channel">{ch_opts(int(vanity_ch['value']) if vanity_ch else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_channel"></form>
        <form method="POST" class="form-row"><label>Strict Mode</label><select name="vanity_strict"><option value="on" {on(vanity_strict and vanity_strict['value']=='1')}>On</option><option value="off" {off(vanity_strict and vanity_strict['value']=='1')}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_strict"></form>
    </div>

    <!-- EMBED -->
    <div class="tab-pane" id="tab-embed">
        <form method="POST" class="form-row"><label>Title</label><input name="embed_title"></form>
        <form method="POST" class="form-row"><label>Description</label><textarea name="embed_desc" rows="3"></textarea></form>
        <form method="POST" class="form-row"><label>Color</label><input name="embed_color" value="#2d8a4e"></form>
        <form method="POST" class="form-row"><label>Image URL</label><input name="embed_image"></form>
        <form method="POST" class="form-row"><label>Channel</label><select name="embed_channel">{ch_opts()}</select><button class="btn btn-primary btn-sm">Send</button><input type="hidden" name="action" value="send_embed"></form>
    </div>

    <!-- MODLOGS -->
    <div class="tab-pane" id="tab-modlogs">
        <h2>Recent Mod Actions</h2>
        {log_html if log_html else '<p style="color:var(--muted)">No mod actions yet.</p>'}
    </div>

    <!-- REACTION ROLES -->
    <div class="tab-pane" id="tab-reactions">
        <h2>Reaction Roles</h2>
        {rr_html if rr_html else '<p style="color:var(--muted)">No reaction roles set.</p>'}
    </div>
    """
    return render_page("home", content)

# ═══════════════════════════════════════════════════════════════════
#  ROUTES
# ═══════════════════════════════════════════════════════════════════

@app.route('/')
def index():
    return home_page(app.config['bot'])

@app.route('/commands')
def commands_route():
    return commands_page()

@app.route('/customize', methods=['GET','POST'])
def customize_route():
    bot = app.config['bot']
    message = ""
    if request.method == 'POST':
        try:
            if request.form.get('avatar_url'):
                async def upd_avatar():
                    async with aiohttp.ClientSession() as s:
                        async with s.get(request.form['avatar_url']) as r:
                            if r.status == 200:
                                await bot.user.edit(avatar=await r.read())
                asyncio.run_coroutine_threadsafe(upd_avatar(), bot.loop)
                message = "Avatar updated."
            if request.form.get('username'):
                asyncio.run_coroutine_threadsafe(bot.user.edit(username=request.form['username']), bot.loop)
                message = "Username updated."
            if request.form.get('status_text'):
                t = request.form.get('status_type','watching')
                types = {"playing":0,"watching":1,"listening":2,"competing":4}
                act = discord.Activity(type=discord.ActivityType(types.get(t,1)), name=request.form['status_text'])
                asyncio.run_coroutine_threadsafe(bot.change_presence(activity=act), bot.loop)
                message = "Status updated."
        except Exception as e:
            message = f"Error: {e}"
    return customize_page(bot, message)

@app.route('/invite')
def invite_route():
    return invite_page()

@app.route('/manage/<int:guild_id>', methods=['GET','POST'])
def manage_route(guild_id):
    bot = app.config['bot']
    message = ""
    if request.method == 'POST':
        action = request.form.get('action')
        try:
            async def apply():
                db = Database()
                if action == 'prefix':
                    await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,prefix) VALUES (?,?)", (guild_id, request.form.get('prefix',',,')))
                elif action == 'leveling':
                    await db.execute("INSERT OR REPLACE INTO level_config (guild_id,enabled) VALUES (?,?)", (guild_id, 1 if request.form.get('leveling')=='on' else 0))
                elif action == 'xp_per':
                    await db.execute("INSERT OR REPLACE INTO level_config (guild_id,xp_per_message) VALUES (?,?)", (guild_id, int(request.form.get('xp_per',15))))
                elif action == 'cooldown':
                    await db.execute("INSERT OR REPLACE INTO level_config (guild_id,xp_cooldown) VALUES (?,?)", (guild_id, int(request.form.get('cooldown',60))))
                elif action == 'level_channel':
                    await db.execute("INSERT OR REPLACE INTO level_config (guild_id,level_up_channel) VALUES (?,?)", (guild_id, int(request.form.get('level_channel',0))))
                elif action == 'level_message':
                    await db.execute("INSERT OR REPLACE INTO level_config (guild_id,level_up_message) VALUES (?,?)", (guild_id, request.form.get('level_message','')))
                elif action == 'dm':
                    await db.execute("INSERT OR REPLACE INTO level_config (guild_id,dm_on_level) VALUES (?,?)", (guild_id, 1 if request.form.get('dm')=='on' else 0))
                elif action in ('nsfw','spam','caps','links','invites','blacklist'):
                    col = f"automod_{action}"
                    await db.execute(f"UPDATE guild_config SET {col}=? WHERE guild_id=?", (1 if request.form.get(action)=='on' else 0, guild_id))
                elif action == 'spam_threshold':
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'spam_threshold', request.form.get('spam_threshold','5')))
                elif action == 'spam_action':
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'spam_action', request.form.get('spam_action','delete')))
                elif action == 'caps_threshold':
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'caps_threshold', request.form.get('caps_threshold','10')))
                elif action == 'automod_channels':
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'automod_channels', request.form.get('automod_channels','')))
                elif action == 'vc_creator':
                    await db.execute("INSERT OR REPLACE INTO vc_config (guild_id,creator_channel_id) VALUES (?,?)", (guild_id, int(request.form.get('vc_creator',0))))
                elif action == 'vc_category':
                    await db.execute("INSERT OR REPLACE INTO vc_config (guild_id,category_id) VALUES (?,?)", (guild_id, int(request.form.get('vc_category',0))))
                elif action == 'vc_timeout':
                    await db.execute("INSERT OR REPLACE INTO vc_config (guild_id,inactive_timeout) VALUES (?,?)", (guild_id, int(request.form.get('vc_timeout',300))))
                elif action == 'welcome_channel':
                    await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,welcome_channel) VALUES (?,?)", (guild_id, int(request.form.get('welcome_channel',0))))
                elif action == 'goodbye_channel':
                    await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,goodbye_channel) VALUES (?,?)", (guild_id, int(request.form.get('goodbye_channel',0))))
                elif action == 'vanity_enabled':
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'vanity_enabled', '1' if request.form.get('vanity_enabled')=='on' else '0'))
                elif action == 'vanity_code':
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'vanity_code', request.form.get('vanity_code','')))
                elif action == 'vanity_role':
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'vanity_role', request.form.get('vanity_role','0')))
                elif action == 'vanity_channel':
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'vanity_channel', request.form.get('vanity_channel','0')))
                elif action == 'vanity_strict':
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'vanity_strict', '1' if request.form.get('vanity_strict')=='on' else '0'))
                elif action == 'send_embed':
                    embed = discord.Embed(
                        title=request.form.get('embed_title') or None,
                        description=request.form.get('embed_desc') or None,
                        color=int(request.form.get('embed_color','#2d8a4e').lstrip('#'),16)
                    )
                    if request.form.get('embed_image'):
                        embed.set_image(url=request.form.get('embed_image'))
                    ch = bot.get_channel(int(request.form.get('embed_channel',0)))
                    if ch:
                        await ch.send(embed=embed)
                await db.close()
            run_async(apply())
            message = "Saved."
        except Exception as e:
            message = f"Error: {e}"
    return manage_page(bot, guild_id, message)

# Extra route for blacklist word removal
@app.route('/manage/<int:guild_id>/remove_word/<word>')
def remove_word(guild_id, word):
    async def do():
        db = Database()
        cur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (guild_id,))
        if cur and cur['value']:
            words = [w.strip() for w in cur['value'].split(',') if w.strip() and w.strip() != word.strip()]
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'blacklist_words', ','.join(words)))
        await db.close()
    run_async(do())
    return redirect(f'/manage/{guild_id}')

@app.route('/manage/<int:guild_id>/add_word', methods=['POST'])
def add_word(guild_id):
    word = request.form.get('word','').strip().lower()
    if word:
        async def do():
            db = Database()
            cur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (guild_id,))
            existing = cur['value'] if cur else ""
            new_val = (existing + ',' if existing else '') + word
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'blacklist_words', new_val))
            await db.execute("UPDATE guild_config SET automod_blacklist=1 WHERE guild_id=?", (guild_id,))
            await db.close()
        run_async(do())
    return redirect(f'/manage/{guild_id}')

def run_dashboard(bot):
    app.config['bot'] = bot
    app.run(host='0.0.0.0', port=10000, debug=False)