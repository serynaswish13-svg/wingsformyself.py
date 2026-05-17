import os, time, asyncio, secrets
from datetime import datetime
from flask import Flask, render_template_string, request, redirect, session, jsonify
from systems.database import Database
import discord, aiohttp, requests

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", secrets.token_hex(32))

CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
REDIRECT_URI = os.getenv("REDIRECT_URI", "https://wingsformyself-py.onrender.com/callback")
API_ENDPOINT = "https://discord.com/api/v10"
TOKEN_URL = "https://discord.com/api/oauth2/token"
AUTH_URL = "https://discord.com/api/oauth2/authorize"

GIF_URL = "https://media.tenor.com/bikpOygQKYEAAAAd/rem-re-zero-starting-life-in-another-world.gif"

def run_on_loop(coro):
    bot = app.config['bot']
    future = asyncio.run_coroutine_threadsafe(coro, bot.loop)
    return future.result(timeout=30)

def get_user():
    return session.get('user')

def safe_avatar_url(user):
    if user and hasattr(user, 'display_avatar') and user.display_avatar:
        return user.display_avatar.url
    return "https://cdn.discordapp.com/embed/avatars/0.png"

# ========== BASE TEMPLATE ==========
BASE = r"""
<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>WingsForMyself | Dashboard</title>
    <link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>🍃</text></svg>">
    <style>
        :root {
            --bg: #f0f7f4; --card: #ffffff; --border: #c8e6c9;
            --text: #1e2f1e; --muted: #5a7d5a; --accent: #2d8a4e;
            --accent-hover: #1b6e34; --light: #e8f5e9; --dark: #1b5e20;
            --red: #c62828; --shadow: 0 2px 16px rgba(46,125,50,0.08);
            --radius: 14px; --transition: 0.3s ease;
        }
        [data-theme="dark"] {
            --bg: #0d1117; --card: #161b22; --border: #30363d;
            --text: #c9d1d9; --muted: #8b949e; --accent: #3fb950;
            --accent-hover: #2ea043; --light: #21262d; --dark: #f0f6fc;
            --shadow: 0 2px 16px rgba(0,0,0,0.3);
        }
        * { margin:0; padding:0; box-sizing:border-box; }
        body { background:var(--bg); color:var(--text); font-family:'Inter',system-ui,sans-serif; line-height:1.6; min-height:100vh; }
        .navbar { background:var(--card); border-bottom:1px solid var(--border); padding:1rem 2rem; display:flex; align-items:center; gap:1.5rem; flex-wrap:wrap; box-shadow:var(--shadow); position:sticky; top:0; z-index:100; }
        .navbar .logo { font-size:1.4rem; font-weight:800; color:var(--accent); text-decoration:none; display:flex; align-items:center; gap:0.3rem; }
        .navbar .logo span { color:var(--dark); }
        .navbar a { color:var(--muted); text-decoration:none; padding:0.5rem 1rem; border-radius:8px; font-weight:500; transition:var(--transition); }
        .navbar a:hover, .navbar a.active { background:var(--light); color:var(--accent); }
        .navbar .user-menu { margin-left:auto; display:flex; align-items:center; gap:0.5rem; }
        .navbar .user-menu img { width:32px; height:32px; border-radius:50%; }
        .container { max-width:1100px; margin:0 auto; padding:2rem 1rem; }
        .card { background:var(--card); border:1px solid var(--border); border-radius:var(--radius); padding:1.8rem; margin-bottom:1.5rem; box-shadow:var(--shadow); animation: fadeInUp 0.5s ease; }
        @keyframes fadeInUp { from{opacity:0;transform:translateY(20px)} to{opacity:1;transform:translateY(0)} }
        @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:0.4} }
        .landing { text-align:center; padding:3rem 0; }
        .landing img { max-width:300px; border-radius:var(--radius); margin:2rem 0; box-shadow:var(--shadow); }
        .landing h1 { font-size:2.5rem; margin-bottom:1rem; animation: fadeInUp 0.6s ease; }
        .landing p { color:var(--muted); font-size:1.1rem; animation: fadeInUp 0.8s ease; }
        .landing .buttons { display:flex; gap:1rem; justify-content:center; flex-wrap:wrap; margin-top:2rem; animation: fadeInUp 1s ease; }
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
        .btn { display:inline-block; padding:0.6rem 1.4rem; border-radius:8px; text-decoration:none; font-weight:600; transition:var(--transition); border:none; cursor:pointer; font-size:0.9rem; font-family:inherit; }
        .btn-primary { background:var(--accent); color:#fff; }
        .btn-primary:hover { background:var(--accent-hover); transform:translateY(-2px); box-shadow:0 4px 12px rgba(45,138,78,0.3); }
        .btn-outline { background:transparent; border:2px solid var(--accent); color:var(--accent); }
        .btn-outline:hover { background:var(--light); }
        .btn-lg { padding:1rem 2.5rem; font-size:1.1rem; }
        .btn-sm { padding:0.4rem 1rem; font-size:0.8rem; }
        .guild-list { display:flex; flex-direction:column; gap:0.5rem; }
        .guild-row { display:flex; align-items:center; gap:1rem; padding:1rem; border-radius:10px; transition:background var(--transition); animation: fadeInUp 0.3s ease; }
        .guild-row:hover { background:var(--light); }
        .guild-row img { width:44px; height:44px; border-radius:50%; background:var(--light); }
        .guild-row .info { flex:1; }
        .guild-row .info h3 { font-size:1rem; font-weight:600; }
        .guild-row .info p { color:var(--muted); font-size:0.85rem; }
        .msg { background:var(--light); border-left:4px solid var(--accent); padding:0.8rem 1rem; border-radius:6px; margin-bottom:1rem; color:var(--accent); font-weight:500; animation:fadeInUp 0.3s ease; }
        footer { text-align:center; padding:2rem; color:var(--muted); font-size:0.85rem; border-top:1px solid var(--border); margin-top:2rem; }
        .theme-toggle { cursor:pointer; color:var(--muted); margin-left:1rem; }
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
        .log-entry { padding:0.6rem; border-bottom:1px solid var(--border); display:flex; gap:1rem; align-items:center; }
        .log-entry .time { color:var(--muted); font-size:0.85rem; min-width:100px; }
        .log-entry .action { font-weight:600; color:var(--accent); min-width:80px; }
        .log-entry .details { flex:1; color:var(--text); font-size:0.9rem; }
        .badge { display:inline-block; padding:0.2rem 0.6rem; border-radius:12px; font-size:0.75rem; font-weight:600; background:var(--light); color:var(--accent); }
        .wl-badge { background:var(--accent); color:white; }
        .bl-badge { background:var(--red); color:white; }
        .faq-q { font-weight:700; color:var(--accent); margin-bottom:0.3rem; }
        .faq-a { color:var(--muted); margin-bottom:1rem; margin-left:1rem; }
        @media(max-width:768px){ .landing h1{font-size:1.8rem;} }
    </style>
</head>
<body>
    <nav class="navbar">
        <a href="/" class="logo">🍃 Wings<span>ForMyself</span></a>
        <a href="/commands" class="{{ active_commands }}">Commands</a>
        <a href="/about" class="{{ active_about }}">About</a>
        <a href="/faq" class="{{ active_faq }}">FAQ</a>
        <a href="/other" class="{{ active_other }}">Other</a>
        <a href="/invite" class="{{ active_invite }}">Add to Server</a>
        {% if user %}
        <a href="/dashboard" class="{{ active_dash }}">My Servers</a>
        {% endif %}
        <div class="user-menu">
            {% if user %}
                <img src="{{ user.avatar_url }}" alt="avatar">
                <span>{{ user.username }}</span>
                <a href="/logout" class="btn btn-outline btn-sm">Logout</a>
            {% else %}
                <a href="/login" class="btn btn-primary btn-sm">Login with Discord</a>
            {% endif %}
            <span class="theme-toggle" onclick="toggleTheme()">🌙</span>
        </div>
    </nav>
    <div class="container">{{ content|safe }}</div>
    <footer>
        <p>WingsForMyself Dashboard &copy; {{ year }} | <a href="https://discord.gg/xtcy" style="color:var(--accent);">Support</a> | Contact: @l_tters</p>
    </footer>
    <script>
        function toggleTheme(){
            const h=document.documentElement;
            const i=document.querySelector('.theme-toggle');
            if(h.getAttribute('data-theme')==='dark'){h.setAttribute('data-theme','light');i.textContent='🌙';localStorage.setItem('theme','light');}
            else{h.setAttribute('data-theme','dark');i.textContent='☀️';localStorage.setItem('theme','dark');}
        }
        (function(){if(localStorage.getItem('theme')==='dark'){document.documentElement.setAttribute('data-theme','dark');document.querySelector('.theme-toggle').textContent='☀️';}})();
        function switchTab(e,id){document.querySelectorAll('.tab-btn').forEach(b=>b.classList.remove('active'));document.querySelectorAll('.tab-pane').forEach(p=>p.classList.remove('active'));e.target.classList.add('active');document.getElementById(id).classList.add('active');}
        function filterServers(){const i=document.getElementById('serverSearch');if(!i)return;const f=i.value.toLowerCase();document.querySelectorAll('.guild-row').forEach(r=>{r.style.display=r.querySelector('h3').textContent.toLowerCase().includes(f)?'':'none';});}
    </script>
</body>
</html>
"""

def render(active, content, user=None):
    return render_template_string(BASE,
        active_commands="active" if active=="commands" else "",
        active_about="active" if active=="about" else "",
        active_faq="active" if active=="faq" else "",
        active_other="active" if active=="other" else "",
        active_invite="active" if active=="invite" else "",
        active_dash="active" if active=="dashboard" else "",
        active_custom="active" if active=="customize" else "",
        content=content, user=user, year=datetime.utcnow().year)

# ========== HOME PAGE ==========
def home_page():
    user = get_user()
    if user:
        bot = app.config['bot']
        online = bot.is_ready()
        uptime_sec = int(time.time() - bot.start_time) if hasattr(bot,'start_time') else 0
        uptime = f"{uptime_sec//3600}h {(uptime_sec%3600)//60}m"
        total_users = sum(g.member_count or 0 for g in bot.guilds)
        content = f"""
        <h1>Welcome back, {user['username']} 🍃</h1>
        <p class="subtitle">Your bot overview</p>
        <div class="grid-4">
            <div class="stat-card"><div class="num"><span class="status-dot {'online' if online else 'offline'}"></span></div><div class="lbl">{'Online' if online else 'Offline'}</div></div>
            <div class="stat-card"><div class="num">{uptime}</div><div class="lbl">Uptime</div></div>
            <div class="stat-card"><div class="num">{len(bot.guilds)}</div><div class="lbl">Servers</div></div>
            <div class="stat-card"><div class="num">{total_users}</div><div class="lbl">Users</div></div>
        </div>
        <div class="card" style="text-align:center;">
            <p>Go to <a href="/dashboard" style="color:var(--accent);font-weight:600;">My Servers</a> to manage your servers.</p>
        </div>
        """
        return render("home", content, user)
    
    content = f"""
    <div class="landing">
        <h1>🍃 WingsForMyself</h1>
        <p>A powerful all‑in‑one Discord bot with a fully customizable web dashboard.</p>
        <img src="{GIF_URL}" alt="Animated GIF">
        <div class="buttons">
            <a href="/login" class="btn btn-primary btn-lg">Login with Discord</a>
            <a href="/commands" class="btn btn-outline btn-lg">Commands</a>
            <a href="/about" class="btn btn-outline btn-lg">About</a>
        </div>
    </div>
    """
    return render("home", content, None)

# ========== COMMANDS PAGE ==========
def commands_page():
    cats = {
        "Moderation": [("ban @user","Ban"),("unban <id>","Unban"),("kick @user","Kick"),("timeout @user 1h","Timeout"),("jail @user","Jail"),("warn @user","Warn"),("purge 10","Purge"),("lock/unlock","Lock channel"),("modsetup","Auto‑setup")],
        "Voiceh": [("vc","Show VC commands"),("vc setup","Setup VC system"),("vc create","Create VC"),("vc lock/unlock","Lock/Unlock"),("vc rename","Rename"),("vc limit","Set limit")],
        "Economy": [("bal","Balance"),("daily","Daily"),("work","Work"),("deposit/withdraw","Bank"),("give","Give coins"),("rob","Rob")],
        "Leveling": [("rank","Rank"),("lb","Leaderboard"),("lc","Level config")],
        "Music": [("play","Play from YouTube/SoundCloud"),("stop","Stop music"),("pause","Pause"),("resume","Resume"),("skip","Skip"),("queue","Show queue"),("np","Now playing"),("loop","Toggle loop"),("volume","Set volume")],
        "Automod": [("wl add","Whitelist user/role/channel"),("bl add","Blacklist user/role/channel"),("wl list","List whitelisted"),("bl list","List blacklisted")],
        "Utility": [("ping","Latency"),("afk","AFK"),("dashboard","Web panel"),("snipe","Snipe deleted"),("remind","Set reminder")],
    }
    html = ""
    for cat, cmds in cats.items():
        html += f'<div class="card"><h2>{cat}</h2>'
        for name, desc in cmds:
            html += f'<div class="form-row"><span style="font-weight:600;color:var(--accent);min-width:160px;">,,{name}</span><span style="color:var(--muted);">{desc}</span></div>'
        html += '</div>'
    return render("commands", f'<h1>Commands</h1><p class="subtitle">Prefix: <code>,,</code> or slash <code>/</code></p>{html}', get_user())

# ========== ABOUT PAGE ==========
def about_page():
    return render("about", """
    <h1>About</h1>
    <div class="card"><h2>What is WingsForMyself?</h2><p>A powerful Discord bot by <strong>@l_tters</strong> — moderation, leveling, economy, voice, automod, and a full web dashboard.</p></div>
    <div class="card"><h2>Support</h2><p>Server: <a href="https://discord.gg/xtcy" class="btn btn-primary btn-sm">Join</a></p><p>Contact: <strong>@l_tters</strong></p></div>
    """, get_user())

# ========== FAQ PAGE ==========
def faq_page():
    faq_items = [
        ("How do I invite the bot?", "Use the `Add to Server` button on the top bar, or click [here](https://discord.com/oauth2/authorize?client_id=YOUR_ID&permissions=8&scope=bot%20applications.commands)."),
        ("What permissions does the bot need?", "Administrator permission is recommended for full functionality, but you can manually grant `Manage Server`, `Manage Roles`, `Manage Channels`, `Kick/Ban Members`, `Send Messages`, `Embed Links`, `Attach Files`, `Read Message History`, `Connect`, `Speak`, `Mute Members`, `Deafen Members`, `Move Members`, `Manage Webhooks`, `Manage Emojis & Stickers`, `View Audit Log`, and `Moderate Members`."),
        ("How do I set up the music system?", "Join a voice channel and use `,,play <song name or URL>`. The bot will automatically join and play. Use `,,stop` to disconnect."),
        ("How do I set a custom prefix?", "Use `,,settings prefix <new_prefix>` (admin only). Example: `,,settings prefix !`"),
        ("The bot is ignoring commands in certain channels?", "Check that the channel is not blacklisted for automod, or that the bot has `Send Messages` permission in that channel."),
        ("How do I enable welcome/goodbye messages?", "Use `,,welcome channel #channel` and `,,welcome message <text>` (or `,,farewell` for goodbye)."),
        ("Why isn't leveling working?", "Ensure leveling is enabled with `,,level config toggle`. Also check that the XP cooldown (default 60s) is respected."),
        ("Can I set up reaction roles?", "Yes! Send a message, then use `,,rr <message_id> :emoji: @role`."),
        ("How do I report a bug?", "Join our support server (link in footer) and open a ticket, or DM @l_tters."),
        ("Is there a dashboard?", "Yes! Login with Discord at the top right to access per‑server configuration, modlogs, blacklist management, and more."),
    ]
    html = '<h1>Frequently Asked Questions</h1><p class="subtitle">Common questions and answers about WingsForMyself</p>'
    for q, a in faq_items:
        html += f'<div class="card"><div class="faq-q">❓ {q}</div><div class="faq-a">📌 {a}</div></div>'
    return render("faq", html, get_user())

# ========== OTHER / RESOURCES PAGE ==========
def other_page():
    html = """
    <h1>Other Resources</h1>
    <p class="subtitle">Useful links, documentation, and extra features</p>

    <div class="card">
        <h2>📚 Documentation</h2>
        <ul style="margin-left:1.5rem;">
            <li><a href="/commands">Full Command List</a> – All available commands with examples.</li>
            <li><a href="https://discord.gg/xtcy">Support Server</a> – Get help, suggest features, or report issues.</li>
            <li><a href="/about">About the Bot</a> – Creator info and bot philosophy.</li>
        </ul>
    </div>

    <div class="card">
        <h2>🎨 Customization</h2>
        <p>Use the web dashboard (login required) to configure per‑server settings:</p>
        <ul style="margin-left:1.5rem;">
            <li>Change prefix</li>
            <li>Set up welcome/goodbye/boost messages</li>
            <li>Configure leveling (XP per message, cooldown, level‑up channel)</li>
            <li>Manage auto‑mod filters (NSFW, spam, caps, links, invites, blacklist)</li>
            <li>Whitelist/Blacklist users, roles, or channels</li>
            <li>Vanity role system (grant roles based on presence keywords)</li>
            <li>Send custom embeds</li>
        </ul>
    </div>

    <div class="card">
        <h2>🛠️ Bot Status</h2>
        <p>You can check the bot's current status and uptime on the <a href="/">home page</a> after logging in.</p>
        <p>Health endpoints: <code>/health</code> (returns OK) and <code>/ping</code> (returns PONG).</p>
    </div>

    <div class="card">
        <h2>📢 Changelog / Updates</h2>
        <ul style="margin-left:1.5rem;">
            <li><strong>v1.5.0</strong> – Added FAQ and Other pages to the dashboard.</li>
            <li><strong>v1.4.0</strong> – Full whitelist/blacklist management in dashboard.</li>
            <li><strong>v1.3.0</strong> – Smart search for music commands (handles typos).</li>
            <li><strong>v1.2.0</strong> – Vanity role system and reaction roles.</li>
            <li><strong>v1.1.0</strong> – Web dashboard with per‑server management.</li>
            <li><strong>v1.0.0</strong> – Initial release with moderation, music, economy, leveling, and voice systems.</li>
        </ul>
    </div>
    """
    return render("other", html, get_user())

# ========== INVITE PAGE ==========
def invite_page():
    link = f"https://discord.com/oauth2/authorize?client_id={CLIENT_ID or 'YOUR_ID'}&permissions=8&scope=bot%20applications.commands"
    return render("invite", f'<h1>Invite Bot</h1><div class="card" style="text-align:center;"><a href="{link}" class="btn btn-primary btn-lg">Add to Server</a></div>', get_user())

# ========== USER DASHBOARD (My Servers) ==========
def user_dashboard(user):
    bot = app.config['bot']
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    try:
        r = requests.get(f"{API_ENDPOINT}/users/@me/guilds", headers=headers, timeout=10)
        user_guilds = r.json() if r.status_code == 200 else []
    except:
        user_guilds = []

    admin_guilds = []
    for g in user_guilds:
        perms = int(g.get('permissions', 0))
        if (perms & 0x20) == 0x20:
            admin_guilds.append(g)

    bot_guild_ids = [g.id for g in bot.guilds]
    mutual = [g for g in admin_guilds if int(g['id']) in bot_guild_ids]

    guild_html = ""
    for g in mutual:
        icon = f"https://cdn.discordapp.com/icons/{g['id']}/{g['icon']}.png" if g.get('icon') else ""
        owner_text = "Owner" if g.get('owner') else "Admin"
        guild_html += f"""
        <div class="guild-row">
            <img src="{icon}" onerror="this.style.display='none'">
            <div class="info"><h3>{g['name']}</h3><p>{owner_text}</p></div>
            <a href="/manage/{g['id']}" class="btn btn-outline btn-sm">Manage</a>
        </div>"""

    content = f"""
    <h1>My Servers</h1>
    <p class="subtitle">Servers where you can manage the bot</p>
    <div class="card">
        <div class="guild-list">
            {guild_html if guild_html else '<p style="color:var(--muted);">No eligible servers found. You need to be an admin in a server where the bot is already added.</p>'}
        </div>
    </div>
    """
    return render("dashboard", content, user)

# ========== WHITELIST/BLACKLIST HELPERS ==========
async def get_whitelist(guild_id):
    db = Database()
    rows = await db.fetchall("SELECT target_id, target_type, added_by FROM automod_whitelist WHERE guild_id=?", (guild_id,))
    await db.close()
    return rows

async def get_blacklist(guild_id):
    db = Database()
    rows = await db.fetchall("SELECT target_id, target_type, added_by FROM automod_blacklist WHERE guild_id=?", (guild_id,))
    await db.close()
    return rows

async def add_whitelist(guild_id, target_id, target_type, added_by):
    db = Database()
    await db.execute("INSERT OR IGNORE INTO automod_whitelist (guild_id, target_id, target_type, added_by) VALUES (?,?,?,?)",
                    (guild_id, target_id, target_type, added_by))
    await db.close()

async def remove_whitelist(guild_id, target_id, target_type):
    db = Database()
    await db.execute("DELETE FROM automod_whitelist WHERE guild_id=? AND target_id=? AND target_type=?", 
                    (guild_id, target_id, target_type))
    await db.close()

async def add_blacklist(guild_id, target_id, target_type, added_by):
    db = Database()
    await db.execute("INSERT OR IGNORE INTO automod_blacklist (guild_id, target_id, target_type, added_by) VALUES (?,?,?,?)",
                    (guild_id, target_id, target_type, added_by))
    await db.close()

async def remove_blacklist(guild_id, target_id, target_type):
    db = Database()
    await db.execute("DELETE FROM automod_blacklist WHERE guild_id=? AND target_id=? AND target_type=?", 
                    (guild_id, target_id, target_type))
    await db.close()

# ========== SERVER MANAGEMENT PAGE ==========
def manage_page(bot, guild_id, message=""):
    guild = bot.get_guild(guild_id)
    if not guild:
        return render("home", '<div class="card"><p>Server not found.</p></div>', get_user())
    
    bot_nick = guild.me.nick or (bot.user.name if bot.user else "WingsForMyself")

    async def fetch():
        db = Database()
        try:
            config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (guild_id,))
            config_dict = dict(config) if config else {}
            
            lc = await db.fetch("SELECT * FROM level_config WHERE guild_id=?", (guild_id,))
            lc_dict = dict(lc) if lc else {}
            
            vc = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (guild_id,))
            vc_dict = dict(vc) if vc else {}
            
            # Fetch all settings
            settings = {}
            setting_names = ['vanity_enabled', 'vanity_code', 'vanity_role', 'vanity_channel', 'vanity_strict',
                            'spam_threshold', 'spam_action', 'spam_warning', 'caps_threshold', 'caps_warning',
                            'links_warning', 'invites_warning', 'blacklist_warning', 'nsfw_punish', 'nsfw_warning',
                            'nsfw_mute_duration', 'blacklist_words', 'automod_channels']
            
            for setting in setting_names:
                row = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (guild_id, setting))
                settings[setting] = dict(row)['value'] if row else None
            
            modlogs = await db.fetchall("SELECT action,user_id,moderator_id,reason,timestamp FROM modlogs WHERE guild_id=? ORDER BY timestamp DESC LIMIT 50", (guild_id,))
            rr_data = await db.fetchall("SELECT message_id,emoji,role_id FROM reaction_role_emojis WHERE message_id IN (SELECT message_id FROM reaction_roles WHERE guild_id=?)", (guild_id,))
            
            # Get whitelist/blacklist
            whitelist = await get_whitelist(guild_id)
            blacklist = await get_blacklist(guild_id)
            
        except Exception as e:
            print(f"Dashboard fetch error: {e}")
            config_dict, lc_dict, vc_dict, settings, modlogs, rr_data, whitelist, blacklist = {}, {}, {}, {}, [], [], [], []
        finally:
            await db.close()
        
        return config_dict, lc_dict, vc_dict, settings, modlogs, rr_data, whitelist, blacklist

    data = run_on_loop(fetch())
    config_dict, lc_dict, vc_dict, settings, modlogs, rr_data, whitelist, blacklist = data

    prefix = config_dict.get('prefix', ',,')

    def on(v): return "selected" if v else ""
    def off(v): return "selected" if not v else ""
    def val(value, default=""): return value if value else default
    def sel(value, match): return "selected" if value == match else ""

    ch_opts = lambda sid=0: "".join(f'<option value="{ch.id}" {"selected" if ch.id==sid else ""}>{ch.name}</option>' for ch in guild.text_channels)
    vc_opts = lambda sid=0: "".join(f'<option value="{ch.id}" {"selected" if ch.id==sid else ""}>{ch.name}</option>' for ch in guild.voice_channels)
    role_opts = lambda sid=0: "".join(f'<option value="{r.id}" {"selected" if r.id==sid else ""}>{r.name}</option>' for r in guild.roles if not r.managed and r.name!="@everyone")
    cat_opts = lambda sid=0: "".join(f'<option value="{cat.id}" {"selected" if cat.id==sid else ""}>{cat.name}</option>' for cat in guild.categories)

    log_html = ""
    for m in modlogs:
        ts = datetime.fromisoformat(m[4]) if isinstance(m[4], str) else m[4]
        log_html += f'<div class="log-entry"><span class="time">{ts.strftime("%m/%d %H:%M")}</span><span class="action">{m[0].upper()}</span><span class="details">User: {m[1]} | Mod: {m[2]} | {m[3] or "No reason"}</span></div>'

    rr_html = ""
    for r in rr_data:
        role = guild.get_role(r[2])
        rr_html += f'<div class="log-entry"><span>{r[1]}</span> → {role.mention if role else "Deleted"} (msg {r[0]})</div>'

    bl_words_val = settings.get('blacklist_words', '')
    bl_list = [w.strip() for w in bl_words_val.split(',') if w.strip()] if bl_words_val else []
    bl_badges = ', '.join(f'<span class="badge">{w} <a href="/manage/{guild_id}/remove_word/{w}" style="color:var(--red);text-decoration:none;">&times;</a></span>' for w in bl_list) if bl_list else '<span style="color:var(--muted)">None</span>'

    # Build whitelist HTML
    wl_users = []
    wl_roles = []
    wl_channels = []
    for item in whitelist:
        target_id = item[0] if isinstance(item, tuple) else item['target_id']
        target_type = item[1] if isinstance(item, tuple) else item['target_type']
        if target_type == 'user':
            user = guild.get_member(target_id)
            if user:
                wl_users.append(f'<span class="badge wl-badge">👤 {user.name} <a href="/manage/{guild_id}/whitelist/remove/user/{target_id}" style="color:white;text-decoration:none;">&times;</a></span>')
        elif target_type == 'role':
            role = guild.get_role(target_id)
            if role:
                wl_roles.append(f'<span class="badge wl-badge">🎭 {role.name} <a href="/manage/{guild_id}/whitelist/remove/role/{target_id}" style="color:white;text-decoration:none;">&times;</a></span>')
        elif target_type == 'channel':
            channel = guild.get_channel(target_id)
            if channel:
                wl_channels.append(f'<span class="badge wl-badge">📢 #{channel.name} <a href="/manage/{guild_id}/whitelist/remove/channel/{target_id}" style="color:white;text-decoration:none;">&times;</a></span>')
    
    wl_html = ""
    if wl_users:
        wl_html += f'<div style="margin-bottom:0.5rem;"><strong>Users:</strong><br>{" ".join(wl_users)}</div>'
    if wl_roles:
        wl_html += f'<div style="margin-bottom:0.5rem;"><strong>Roles:</strong><br>{" ".join(wl_roles)}</div>'
    if wl_channels:
        wl_html += f'<div style="margin-bottom:0.5rem;"><strong>Channels:</strong><br>{" ".join(wl_channels)}</div>'
    if not wl_html:
        wl_html = '<span style="color:var(--muted)">None</span>'

    # Build blacklist HTML
    bl_users = []
    bl_roles = []
    bl_channels = []
    for item in blacklist:
        target_id = item[0] if isinstance(item, tuple) else item['target_id']
        target_type = item[1] if isinstance(item, tuple) else item['target_type']
        if target_type == 'user':
            user = guild.get_member(target_id)
            if user:
                bl_users.append(f'<span class="badge bl-badge">👤 {user.name} <a href="/manage/{guild_id}/blacklist/remove/user/{target_id}" style="color:white;text-decoration:none;">&times;</a></span>')
        elif target_type == 'role':
            role = guild.get_role(target_id)
            if role:
                bl_roles.append(f'<span class="badge bl-badge">🎭 {role.name} <a href="/manage/{guild_id}/blacklist/remove/role/{target_id}" style="color:white;text-decoration:none;">&times;</a></span>')
        elif target_type == 'channel':
            channel = guild.get_channel(target_id)
            if channel:
                bl_channels.append(f'<span class="badge bl-badge">📢 #{channel.name} <a href="/manage/{guild_id}/blacklist/remove/channel/{target_id}" style="color:white;text-decoration:none;">&times;</a></span>')
    
    bl_html = ""
    if bl_users:
        bl_html += f'<div style="margin-bottom:0.5rem;"><strong>Users:</strong><br>{" ".join(bl_users)}</div>'
    if bl_roles:
        bl_html += f'<div style="margin-bottom:0.5rem;"><strong>Roles:</strong><br>{" ".join(bl_roles)}</div>'
    if bl_channels:
        bl_html += f'<div style="margin-bottom:0.5rem;"><strong>Channels:</strong><br>{" ".join(bl_channels)}</div>'
    if not bl_html:
        bl_html = '<span style="color:var(--muted)">None</span>'

    msg_html = f'<div class="msg">{message}</div>' if message else ""

    content = f"""
    <a href="/dashboard" style="color:var(--accent);">← Back</a>
    <h1>{guild.name}</h1>
    <p class="subtitle">{guild.member_count or 0} members</p>
    {msg_html}
    
    <div class="card">
        <h2>🍃 Bot Nickname (This Server Only)</h2>
        <form method="POST" action="/set_nickname/{guild_id}" class="form-row">
            <input name="nickname" placeholder="New nickname (leave empty to reset)" value="{bot_nick if bot_nick != (bot.user.name if bot.user else 'WingsForMyself') else ''}">
            <button class="btn btn-primary btn-sm">Change Nickname</button>
        </form>
        <p class="subtitle" style="margin-top:0.5rem;">Only changes how the bot appears in <strong>this server</strong>.</p>
    </div>
    
    <div class="tabs">
        <button class="tab-btn active" onclick="switchTab(event,'tab-general')">General</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-leveling')">Leveling</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-voice')">Voice</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-automod')">Automod</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-whitelist')">Whitelist</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-blacklist')">Blacklist</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-vanity')">Vanity</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-embed')">Embed</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-modlogs')">Modlogs</button>
        <button class="tab-btn" onclick="switchTab(event,'tab-reactions')">Reaction Roles</button>
    </div>

    <div class="tab-pane active" id="tab-general">
        <form method="POST" class="form-row"><label>Prefix</label><input name="prefix" value="{prefix}" maxlength="5"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="prefix"></form>
        <form method="POST" class="form-row"><label>Leveling</label><select name="leveling"><option value="on" {on(lc_dict.get('enabled', 0))}>On</option><option value="off" {off(lc_dict.get('enabled', 0))}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="leveling"></form>
        <form method="POST" class="form-row"><label>Welcome Channel</label><select name="welcome_channel">{ch_opts(config_dict.get('welcome_channel', 0))}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="welcome_channel"></form>
        <form method="POST" class="form-row"><label>Goodbye Channel</label><select name="goodbye_channel">{ch_opts(config_dict.get('goodbye_channel', 0))}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="goodbye_channel"></form>
    </div>

    <div class="tab-pane" id="tab-leveling">
        <form method="POST" class="form-row"><label>XP per msg</label><input name="xp_per" value="{lc_dict.get('xp_per_message', 15)}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="xp_per"></form>
        <form method="POST" class="form-row"><label>Cooldown (s)</label><input name="cooldown" value="{lc_dict.get('xp_cooldown', 60)}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="cooldown"></form>
        <form method="POST" class="form-row"><label>Level‑up Channel</label><select name="level_channel">{ch_opts(lc_dict.get('level_up_channel', 0))}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="level_channel"></form>
        <form method="POST" class="form-row"><label>Level‑up Message</label><input name="level_message" value="{lc_dict.get('level_up_message', '')}" placeholder="{{user.mention}} reached level {{level}}!"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="level_message"></form>
        <form method="POST" class="form-row"><label>DM on Level‑up</label><select name="dm"><option value="on" {on(lc_dict.get('dm_on_level', 0))}>On</option><option value="off" {off(lc_dict.get('dm_on_level', 0))}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="dm"></form>
    </div>

    <div class="tab-pane" id="tab-voice">
        <form method="POST" class="form-row"><label>Creator Channel</label><select name="vc_creator">{vc_opts(vc_dict.get('creator_channel_id', 0))}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vc_creator"></form>
        <form method="POST" class="form-row"><label>Category</label><select name="vc_category">{cat_opts(vc_dict.get('category_id', 0))}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vc_category"></form>
        <form method="POST" class="form-row"><label>Timeout (s)</label><input name="vc_timeout" value="{vc_dict.get('inactive_timeout', 300)}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vc_timeout"></form>
    </div>

    <div class="tab-pane" id="tab-automod">
        <form method="POST" class="form-row"><label>NSFW Filter</label><select name="nsfw"><option value="on" {on(config_dict.get('automod_nsfw', 0))}>On</option><option value="off" {off(config_dict.get('automod_nsfw', 0))}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="nsfw"></form>
        <form method="POST" class="form-row"><label>NSFW Punishment</label><select name="nsfw_punish"><option value="delete" {sel(settings.get('nsfw_punish'),'delete')}>Delete</option><option value="mute" {sel(settings.get('nsfw_punish'),'mute')}>Mute</option><option value="kick" {sel(settings.get('nsfw_punish'),'kick')}>Kick</option><option value="ban" {sel(settings.get('nsfw_punish'),'ban')}>Ban</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="nsfw_punish"></form>
        <form method="POST" class="form-row"><label>NSFW Warning</label><input name="nsfw_warning" value="{val(settings.get('nsfw_warning'))}" placeholder="NSFW/gore blocked."><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="nsfw_warning"></form>
        <form method="POST" class="form-row"><label>NSFW Mute Duration</label><input name="nsfw_duration" value="{val(settings.get('nsfw_mute_duration'),'1h')}" placeholder="1h"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="nsfw_duration"></form>
        <hr>
        <form method="POST" class="form-row"><label>Spam Filter</label><select name="spam"><option value="on" {on(config_dict.get('automod_spam', 0))}>On</option><option value="off" {off(config_dict.get('automod_spam', 0))}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam"></form>
        <form method="POST" class="form-row"><label>Spam Threshold</label><input name="spam_threshold" value="{val(settings.get('spam_threshold'),'5')}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam_threshold"></form>
        <form method="POST" class="form-row"><label>Spam Action</label><select name="spam_action"><option value="delete" {sel(settings.get('spam_action'),'delete')}>Delete</option><option value="mute" {sel(settings.get('spam_action'),'mute')}>Mute</option><option value="kick" {sel(settings.get('spam_action'),'kick')}>Kick</option><option value="ban" {sel(settings.get('spam_action'),'ban')}>Ban</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam_action"></form>
        <form method="POST" class="form-row"><label>Spam Warning</label><input name="spam_warning" value="{val(settings.get('spam_warning'))}" placeholder="Stop spamming."><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam_warning"></form>
        <hr>
        <form method="POST" class="form-row"><label>Caps Filter</label><select name="caps"><option value="on" {on(config_dict.get('automod_caps', 0))}>On</option><option value="off" {off(config_dict.get('automod_caps', 0))}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="caps"></form>
        <form method="POST" class="form-row"><label>Caps Threshold</label><input name="caps_threshold" value="{val(settings.get('caps_threshold'),'10')}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="caps_threshold"></form>
        <form method="POST" class="form-row"><label>Caps Warning</label><input name="caps_warning" value="{val(settings.get('caps_warning'))}" placeholder="Too many caps."><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="caps_warning"></form>
        <hr>
        <form method="POST" class="form-row"><label>Link Filter</label><select name="links"><option value="on" {on(config_dict.get('automod_links', 0))}>On</option><option value="off" {off(config_dict.get('automod_links', 0))}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="links"></form>
        <form method="POST" class="form-row"><label>Link Warning</label><input name="links_warning" value="{val(settings.get('links_warning'))}" placeholder="Links not allowed."><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="links_warning"></form>
        <hr>
        <form method="POST" class="form-row"><label>Invite Filter</label><select name="invites"><option value="on" {on(config_dict.get('automod_invites', 0))}>On</option><option value="off" {off(config_dict.get('automod_invites', 0))}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="invites"></form>
        <form method="POST" class="form-row"><label>Invite Warning</label><input name="invites_warning" value="{val(settings.get('invites_warning'))}" placeholder="Invites not allowed."><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="invites_warning"></form>
        <hr>
        <form method="POST" class="form-row"><label>Blacklist</label><select name="blacklist"><option value="on" {on(config_dict.get('automod_blacklist', 0))}>On</option><option value="off" {off(config_dict.get('automod_blacklist', 0))}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="blacklist"></form>
        <form method="POST" class="form-row"><label>Blacklist Warning</label><input name="blacklist_warning" value="{val(settings.get('blacklist_warning'))}" placeholder="That word is blacklisted."><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="blacklist_warning"></form>
        <form method="POST" class="form-row"><label>Monitored Channels</label><input name="automod_channels" value="{val(settings.get('automod_channels'))}" placeholder="Channel IDs, comma separated"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="automod_channels"></form>
        <hr>
        <h3>Blacklisted Words</h3>
        <div style="margin-bottom:1rem;">{bl_badges}</div>
        <form method="POST" action="/manage/{guild_id}/add_word" class="form-row">
            <input name="word" placeholder="word to blacklist"><button class="btn btn-primary btn-sm">Add</button>
        </form>
    </div>

    <div class="tab-pane" id="tab-whitelist">
        <div class="card">
            <h3>📋 Whitelisted Items</h3>
            <div style="margin-bottom:1rem;">{wl_html}</div>
            <hr>
            <h4>Add to Whitelist</h4>
            <form method="POST" action="/manage/{guild_id}/whitelist/add" class="form-row">
                <select name="target_type">
                    <option value="user">User</option>
                    <option value="role">Role</option>
                    <option value="channel">Channel</option>
                </select>
                <input name="target_id" placeholder="User ID, Role ID, or Channel ID">
                <button class="btn btn-primary btn-sm">Add to Whitelist</button>
                <input type="hidden" name="action" value="add_whitelist">
            </form>
            <p class="subtitle">Whitelisted users/roles/channels are ALWAYS scanned by automod.</p>
        </div>
    </div>

    <div class="tab-pane" id="tab-blacklist">
        <div class="card">
            <h3>🚫 Blacklisted Items</h3>
            <div style="margin-bottom:1rem;">{bl_html}</div>
            <hr>
            <h4>Add to Blacklist</h4>
            <form method="POST" action="/manage/{guild_id}/blacklist/add" class="form-row">
                <select name="target_type">
                    <option value="user">User</option>
                    <option value="role">Role</option>
                    <option value="channel">Channel</option>
                </select>
                <input name="target_id" placeholder="User ID, Role ID, or Channel ID">
                <button class="btn btn-primary btn-sm">Add to Blacklist</button>
                <input type="hidden" name="action" value="add_blacklist">
            </form>
            <p class="subtitle">Blacklisted users/roles/channels are NEVER scanned by automod.</p>
        </div>
    </div>

    <div class="tab-pane" id="tab-vanity">
        <form method="POST" class="form-row"><label>Enabled</label><select name="vanity_enabled"><option value="on" {on(settings.get('vanity_enabled') == '1')}>On</option><option value="off" {off(settings.get('vanity_enabled') == '1')}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_enabled"></form>
        <form method="POST" class="form-row"><label>Vanity Code</label><input name="vanity_code" value="{val(settings.get('vanity_code'))}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_code"></form>
        <form method="POST" class="form-row"><label>Reward Role</label><select name="vanity_role">{role_opts(int(settings.get('vanity_role')) if settings.get('vanity_role') else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_role"></form>
        <form method="POST" class="form-row"><label>Log Channel</label><select name="vanity_channel">{ch_opts(int(settings.get('vanity_channel')) if settings.get('vanity_channel') else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_channel"></form>
        <form method="POST" class="form-row"><label>Strict Mode</label><select name="vanity_strict"><option value="on" {on(settings.get('vanity_strict') == '1')}>On</option><option value="off" {off(settings.get('vanity_strict') == '1')}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_strict"></form>
    </div>

    <div class="tab-pane" id="tab-embed">
        <form method="POST" class="form-row"><label>Title</label><input name="embed_title"><label>Description</label><textarea name="embed_desc" rows="3"></textarea><label>Color</label><input name="embed_color" value="#2d8a4e"><label>Image URL</label><input name="embed_image"><label>Channel</label><select name="embed_channel">{ch_opts()}</select><button class="btn btn-primary btn-sm" style="margin-left:0.5rem;">Send</button><input type="hidden" name="action" value="send_embed"></form>
    </div>

    <div class="tab-pane" id="tab-modlogs">
        <h2>Recent Mod Actions</h2>
        {log_html if log_html else '<p style="color:var(--muted)">No mod actions yet.</p>'}
    </div>

    <div class="tab-pane" id="tab-reactions">
        <h2>Reaction Roles</h2>
        {rr_html if rr_html else '<p style="color:var(--muted)">No reaction roles set.</p>'}
    </div>
    """
    return render("home", content, get_user())


# ========== ROUTES ==========
@app.route('/')
def index():
    return home_page()

@app.route('/commands')
def commands_route():
    return commands_page()

@app.route('/about')
def about_route():
    return about_page()

@app.route('/faq')
def faq_route():
    return faq_page()

@app.route('/other')
def other_route():
    return other_page()

@app.route('/invite')
def invite_route():
    return invite_page()

@app.route('/health')
def health():
    return "OK", 200

@app.route('/ping')
def ping():
    return "PONG", 200

@app.route('/login')
def login():
    state = secrets.token_urlsafe(16)
    session['oauth_state'] = state
    params = {'client_id': CLIENT_ID, 'redirect_uri': REDIRECT_URI, 'response_type': 'code', 'scope': 'identify guilds', 'state': state}
    return redirect(AUTH_URL + '?' + '&'.join([f"{k}={v}" for k,v in params.items()]))

@app.route('/callback')
def callback():
    if request.args.get('state') != session.pop('oauth_state', None):
        return "Invalid state", 400
    code = request.args.get('code')
    if not code:
        return "No authorization code.", 400
    try:
        r = requests.post(TOKEN_URL, data={
            'client_id': CLIENT_ID, 'client_secret': CLIENT_SECRET,
            'grant_type': 'authorization_code', 'code': code,
            'redirect_uri': REDIRECT_URI
        }, headers={'Content-Type': 'application/x-www-form-urlencoded'}, timeout=15)
        r.raise_for_status()
        token = r.json().get('access_token')
        if not token:
            return f"Discord error: {r.json()}", 500
        user_resp = requests.get(f"{API_ENDPOINT}/users/@me", headers={"Authorization": f"Bearer {token}"}, timeout=15)
        user_resp.raise_for_status()
        user_data = user_resp.json()
        avatar = f"https://cdn.discordapp.com/avatars/{user_data['id']}/{user_data['avatar']}.png" if user_data.get('avatar') else "https://cdn.discordapp.com/embed/avatars/0.png"
        session['user'] = {'id': user_data['id'], 'username': user_data['username'], 'avatar_url': avatar, 'access_token': token}
        return redirect('/dashboard')
    except Exception as e:
        return f"Login error: {str(e)}", 500

@app.route('/logout')
def logout():
    session.pop('user', None)
    return redirect('/')

@app.route('/dashboard')
def dashboard_route():
    user = get_user()
    if not user:
        return redirect('/login')
    return user_dashboard(user)


# ========== SET BOT NICKNAME ==========
@app.route('/set_nickname/<int:guild_id>', methods=['POST'])
def set_nickname(guild_id):
    user = get_user()
    if not user:
        return redirect('/login')
    
    nickname = request.form.get('nickname', '').strip()[:32]
    bot = app.config['bot']
    guild = bot.get_guild(guild_id)
    
    if not guild:
        return redirect('/dashboard')
    
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    try:
        r = requests.get(f"{API_ENDPOINT}/users/@me/guilds", headers=headers, timeout=10)
        if r.status_code == 200:
            user_guilds = r.json()
            user_guild = next((g for g in user_guilds if int(g['id']) == guild_id), None)
            if not user_guild or not (user_guild.get('permissions', 0) & 0x20):
                return redirect(f'/manage/{guild_id}')
    except:
        pass
    
    async def change_nick():
        try:
            await guild.me.edit(nick=nickname if nickname else None)
        except:
            pass
    
    run_on_loop(change_nick())
    return redirect(f'/manage/{guild_id}')


# ========== WORD BLACKLIST ROUTES ==========
@app.route('/manage/<int:guild_id>/remove_word/<word>')
def remove_word_route(guild_id, word):
    async def do():
        db = Database()
        cur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (guild_id,))
        if cur:
            cur_dict = dict(cur) if cur else {}
            current = cur_dict.get('value', '')
            words = [w.strip() for w in current.split(',') if w.strip() and w.strip() != word.strip()]
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'blacklist_words', ','.join(words) if words else ''))
        await db.close()
    run_on_loop(do())
    return redirect(f'/manage/{guild_id}')

@app.route('/manage/<int:guild_id>/add_word', methods=['POST'])
def add_word_route(guild_id):
    word = request.form.get('word', '').strip().lower()
    if word:
        async def do():
            db = Database()
            cur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (guild_id,))
            cur_dict = dict(cur) if cur else {}
            existing = cur_dict.get('value', '')
            new_val = (existing + ',' if existing else '') + word
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'blacklist_words', new_val))
            await db.execute("UPDATE guild_config SET automod_blacklist=1 WHERE guild_id=?", (guild_id,))
            await db.close()
        run_on_loop(do())
    return redirect(f'/manage/{guild_id}')


# ========== WHITELIST/BLACKLIST ROUTES ==========
@app.route('/manage/<int:guild_id>/whitelist/add', methods=['POST'])
def whitelist_add_route(guild_id):
    user = get_user()
    if not user:
        return redirect('/login')
    
    target_type = request.form.get('target_type')
    target_id = request.form.get('target_id', '').strip()
    
    if target_id and target_type:
        try:
            target_id = int(target_id)
            async def do():
                await add_whitelist(guild_id, target_id, target_type, int(user['id']))
            run_on_loop(do())
        except:
            pass
    
    return redirect(f'/manage/{guild_id}')

@app.route('/manage/<int:guild_id>/whitelist/remove/<target_type>/<int:target_id>')
def whitelist_remove_route(guild_id, target_type, target_id):
    async def do():
        await remove_whitelist(guild_id, target_id, target_type)
    run_on_loop(do())
    return redirect(f'/manage/{guild_id}')

@app.route('/manage/<int:guild_id>/blacklist/add', methods=['POST'])
def blacklist_add_route(guild_id):
    user = get_user()
    if not user:
        return redirect('/login')
    
    target_type = request.form.get('target_type')
    target_id = request.form.get('target_id', '').strip()
    
    if target_id and target_type:
        try:
            target_id = int(target_id)
            async def do():
                await add_blacklist(guild_id, target_id, target_type, int(user['id']))
            run_on_loop(do())
        except:
            pass
    
    return redirect(f'/manage/{guild_id}')

@app.route('/manage/<int:guild_id>/blacklist/remove/<target_type>/<int:target_id>')
def blacklist_remove_route(guild_id, target_type, target_id):
    async def do():
        await remove_blacklist(guild_id, target_id, target_type)
    run_on_loop(do())
    return redirect(f'/manage/{guild_id}')


# ========== SERVER MANAGEMENT POST ROUTE ==========
@app.route('/manage/<int:guild_id>', methods=['GET', 'POST'])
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
                    await db.execute(f"UPDATE guild_config SET automod_{action}=? WHERE guild_id=?", (1 if request.form.get(action)=='on' else 0, guild_id))
                elif action == 'nsfw_punish': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'nsfw_punish',request.form.get('nsfw_punish','delete')))
                elif action == 'nsfw_warning': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'nsfw_warning',request.form.get('nsfw_warning','')))
                elif action == 'nsfw_duration': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'nsfw_mute_duration',request.form.get('nsfw_duration','1h')))
                elif action == 'spam_threshold': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'spam_threshold',request.form.get('spam_threshold','5')))
                elif action == 'spam_action': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'spam_action',request.form.get('spam_action','delete')))
                elif action == 'spam_warning': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'spam_warning',request.form.get('spam_warning','')))
                elif action == 'caps_threshold': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'caps_threshold',request.form.get('caps_threshold','10')))
                elif action == 'caps_warning': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'caps_warning',request.form.get('caps_warning','')))
                elif action == 'links_warning': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'links_warning',request.form.get('links_warning','')))
                elif action == 'invites_warning': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'invites_warning',request.form.get('invites_warning','')))
                elif action == 'blacklist_warning': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'blacklist_warning',request.form.get('blacklist_warning','')))
                elif action == 'automod_channels': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'automod_channels',request.form.get('automod_channels','')))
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
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'vanity_enabled','1' if request.form.get('vanity_enabled')=='on' else '0'))
                elif action == 'vanity_code': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'vanity_code',request.form.get('vanity_code','')))
                elif action == 'vanity_role': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'vanity_role',request.form.get('vanity_role','0')))
                elif action == 'vanity_channel': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'vanity_channel',request.form.get('vanity_channel','0')))
                elif action == 'vanity_strict': 
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'vanity_strict','1' if request.form.get('vanity_strict')=='on' else '0'))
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
                elif action == 'add_whitelist':
                    # Handled in separate route
                    pass
                elif action == 'add_blacklist':
                    # Handled in separate route
                    pass
                await db.close()
            run_on_loop(apply())
            message = "Saved."
        except Exception as e:
            message = f"Error: {str(e)}"
    
    return manage_page(bot, guild_id, message)


def run_dashboard(bot):
    app.config['bot'] = bot
    port = int(os.getenv("PORT", 10000))
    app.run(host='0.0.0.0', port=port, debug=False)