import os, time, asyncio, secrets
from datetime import datetime, timedelta
from flask import Flask, render_template_string, request, redirect, session, url_for
from systems.database import Database
import discord, aiohttp, requests

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", secrets.token_hex(32))

CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
REDIRECT_URI = os.getenv("REDIRECT_URI", "https://wingsformyself-py.onrender.com/callback")
API_ENDPOINT = "https://discord.com/api/v10"
AUTHORIZATION_BASE_URL = "https://discord.com/api/oauth2/authorize"
TOKEN_URL = "https://discord.com/api/oauth2/token"

# ──────────────────────────────────────────────
def run_on_loop(coro):
    bot = app.config['bot']
    future = asyncio.run_coroutine_threadsafe(coro, bot.loop)
    return future.result(timeout=15)

def get_user():
    return session.get('user')

# ═══════════════════════════════════════════════════════════════════
#  BASE TEMPLATE
# ═══════════════════════════════════════════════════════════════════
BASE_TEMPLATE = r"""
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
            --red: #c62828; --yellow: #f9a825;
            --shadow: 0 2px 16px rgba(46,125,50,0.08);
            --radius: 14px; --transition: 0.2s ease;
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
        .navbar .logo { font-size:1.4rem; font-weight:800; color:var(--accent); }
        .navbar .logo span { color:var(--dark); }
        .navbar a { color:var(--muted); text-decoration:none; padding:0.5rem 1rem; border-radius:8px; font-weight:500; transition:var(--transition); }
        .navbar a:hover, .navbar a.active { background:var(--light); color:var(--accent); }
        .navbar .user-menu { margin-left:auto; display:flex; align-items:center; gap:0.5rem; }
        .navbar .user-menu img { width:32px; height:32px; border-radius:50%; }
        .container { max-width:1100px; margin:0 auto; padding:2rem 1rem; }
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
        .guild-list { display:flex; flex-direction:column; gap:0.5rem; }
        .guild-row { display:flex; align-items:center; gap:1rem; padding:1rem; border-radius:10px; transition:background var(--transition); }
        .guild-row:hover { background:var(--light); }
        .guild-row img { width:44px; height:44px; border-radius:50%; background:var(--light); }
        .guild-row .info { flex:1; }
        .guild-row .info h3 { font-size:1rem; font-weight:600; }
        .guild-row .info p { color:var(--muted); font-size:0.85rem; }
        .msg { background:var(--light); border-left:4px solid var(--accent); padding:0.8rem 1rem; border-radius:6px; margin-bottom:1rem; color:var(--accent); font-weight:500; animation:fadeIn 0.3s; }
        @keyframes fadeIn { from{opacity:0;transform:translateY(-5px)} to{opacity:1;transform:translateY(0)} }
        footer { text-align:center; padding:2rem; color:var(--muted); font-size:0.85rem; border-top:1px solid var(--border); margin-top:2rem; }
        .theme-toggle { cursor:pointer; color:var(--muted); margin-left:1rem; }
        .search-bar { width:100%; padding:0.6rem 1rem; border:1px solid var(--border); border-radius:8px; background:var(--bg); color:var(--text); margin-bottom:1rem; }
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
        .about-section { display:grid; grid-template-columns:1fr 1fr; gap:2rem; }
        @media(max-width:768px){ .about-section{grid-template-columns:1fr;} }
    </style>
</head>
<body>
    <nav class="navbar">
        <div class="logo">Wings<span>ForMyself</span></div>
        <a href="/" class="{% if active_page == 'home' %}active{% endif %}">Home</a>
        <a href="/commands" class="{% if active_page == 'commands' %}active{% endif %}">Commands</a>
        <a href="/about" class="{% if active_page == 'about' %}active{% endif %}">About</a>
        <a href="/invite" class="{% if active_page == 'invite' %}active{% endif %}">Add to Server</a>
        {% if user %}
        <a href="/dashboard" class="{% if active_page == 'dashboard' %}active{% endif %}">My Servers</a>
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
        <p>WingsForMyself Dashboard &copy; {{ year }} | <a href="https://discord.gg/xtcy" style="color:var(--accent);">Support Server</a> | Contact: @l_tters on Discord</p>
    </footer>
    <script>
        function toggleTheme(){
            const html=document.documentElement;
            const icon=document.querySelector('.theme-toggle');
            if(html.getAttribute('data-theme')==='dark'){
                html.setAttribute('data-theme','light');
                icon.textContent='🌙';
                localStorage.setItem('theme','light');
            }else{
                html.setAttribute('data-theme','dark');
                icon.textContent='☀️';
                localStorage.setItem('theme','dark');
            }
        }
        (function(){
            const saved=localStorage.getItem('theme');
            if(saved==='dark'){
                document.documentElement.setAttribute('data-theme','dark');
                document.querySelector('.theme-toggle').textContent='☀️';
            }
        })();
        function filterServers(){
            const input=document.getElementById('serverSearch');
            if(!input) return;
            const filter=input.value.toLowerCase();
            document.querySelectorAll('.guild-row').forEach(row=>{
                const name=row.querySelector('h3').textContent.toLowerCase();
                row.style.display=name.includes(filter)?'':'none';
            });
        }
        function switchTab(evt, paneId){
            document.querySelectorAll('.tab-btn').forEach(b=>b.classList.remove('active'));
            document.querySelectorAll('.tab-pane').forEach(p=>p.classList.remove('active'));
            evt.target.classList.add('active');
            document.getElementById(paneId).classList.add('active');
        }
    </script>
</body>
</html>
"""

# ═══════════════════════════════════════════════════════════════════
#  PAGE HELPERS
# ═══════════════════════════════════════════════════════════════════
def render_page(active, content, user=None):
    return render_template_string(BASE_TEMPLATE,
                                  active_page=active,
                                  content=content,
                                  user=user,
                                  year=datetime.utcnow().year)

# ═══════════════════════════════════════════════════════════════════
#  PAGES
# ═══════════════════════════════════════════════════════════════════
def home_page():
    bot = app.config['bot']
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
    <p class="subtitle">Real‑time bot overview</p>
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
    return render_page("home", content, get_user())

def commands_page():
    cats = {
        "Moderation": [("ban @user [reason]","Ban"),("unban <id>","Unban"),("hardban @user","Ban+auto‑ban"),("softban @user","Purge"),("kick @user","Kick"),("timeout @user <dur>","Timeout"),("mute/unmute","Timeout alias"),("rmute/unrmute","Reaction mute"),("imute/unimute","Image mute"),("warn @user <reason>","Warn"),("warnings @user","View"),("clearwarns @user","Clear"),("jail @user [dur]","Jail"),("unjail @user","Unjail"),("modsetup","Auto‑setup"),("modlogs @user","History"),("modlogschannel #ch","Set log"),("purge <amount>","Delete"),("slowmode <sec>","Slowmode"),("lock/unlock","Lock"),("hide/unhide","Hide"),("lockall/unlockall","All lock"),("hideall/unhideall","All hide"),("nuke","Clone+delete"),("warnconfig","Thresholds"),("hardbanlist/remove","Manage hardbans")],
        "Voice": [("vcsetup","Setup wizard"),("vcname <name>","Rename VC"),("vclimit <0-99>","Limit"),("vclock/vcunlock","Lock/unlock"),("vckick @user","Kick from VC"),("vcmute/vcunmute","Mute"),("vcdeafen/vcundeafen","Deafen"),("vcwhitelist/vcblock","Access"),("vcclaim","Claim"),("vctransfer @user","Transfer"),("vcinfo","Info"),("vcactivity","Activity")],
        "Economy": [("bal","Balance"),("daily","Daily coins"),("work","Work"),("deposit/withdraw","Bank"),("give @user <amt>","Give coins"),("rob @user","Rob coins")],
        "Leveling": [("rank","Check rank"),("lb","Leaderboard"),("levelconfig xp/cooldown/channel/dm/toggle/set/reset/reward/show","Configure")],
        "Roles": [("role create/delete/rename/color/info/give/take","Manage"),("role restore toggle/save","Persistence"),("welcome/leave channel/message/webhook/selfdestruct","Greetings"),("autorole add/remove/list","Auto‑role")],
        "Activity Roles": [("activityrole add/remove/list/check","Activity‑based roles")],
        "Reactions": [("rr <msgID> :emoji: @role","Reaction role"),("popularity threshold/role","Popularity")],
        "Webhooks": [("webhook","UI panel"),("whcreate/whsend/whdelete/whlist","Manage")],
        "Utility": [("ping","Latency"),("uptime","Uptime"),("dashboard","Web dashboard"),("panel","Web dashboard"),("userinfo","User info"),("serverinfo","Server info"),("avatar","Avatar"),("invite","Invite link"),("afk","AFK status"),("remind","Reminder"),("snipe/es","Deleted/edited msgs"),("clearsnipe","Clear snipe"),("embed <json>","JSON embed"),("autopublish","Auto‑publish")],
        "Settings": [("settings","Menu"),("prefix <new>","Change prefix"),("alias add/remove/list","Aliases")],
        "Automod": [("automod nsfw/spam/caps/links/invites/blacklist/channels/show","Configure automod")],
        "Vanity": [("vanity code/role/channel/strict/toggle/check/show","Vanity system")],
        "Owner": [("botname","Bot username"),("botavatar","Bot avatar"),("botstatus","Bot status")],
    }
    cmd_html = ""
    for cat, cmds in cats.items():
        cmd_html += f'<div class="card"><h2>{cat}</h2>'
        for name, desc in cmds:
            cmd_html += f'<div class="form-row"><span style="font-weight:600;color:var(--accent);min-width:180px;">,,{name}</span><span style="color:var(--muted);">{desc}</span></div>'
        cmd_html += '</div>'
    content = f'<h1>Command Reference</h1><p class="subtitle">All commands use the prefix <code>,,</code> or slash <code>/</code></p>{cmd_html}'
    return render_page("commands", content, get_user())

def about_page():
    content = """
    <h1>About WingsForMyself</h1>
    <div class="about-section">
        <div class="card">
            <h2>What is WingsForMyself?</h2>
            <p>A powerful, all‑in‑one Discord bot built by <strong>@l_tters</strong>. It combines moderation, leveling, economy, voice channel management, automod, vanity roles, and a fully customizable web dashboard.</p>
            <p>Version: <strong>3.0</strong> | Made with Python & discord.py</p>
        </div>
        <div class="card">
            <h2>Support & Contact</h2>
            <p>Need help? Join our support server:</p>
            <a href="https://discord.gg/xtcy" class="btn btn-primary">Support Server</a>
            <p style="margin-top:1rem;">Contact the developer directly on Discord: <strong>@l_tters</strong></p>
        </div>
    </div>
    """
    return render_page("about", content, get_user())

def invite_page():
    cid = CLIENT_ID or "YOUR_CLIENT_ID"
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
    return render_page("invite", content, get_user())

def user_dashboard_page(user):
    bot = app.config['bot']
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    try:
        resp = requests.get(f"{API_ENDPOINT}/users/@me/guilds", headers=headers)
        user_guilds = resp.json() if resp.status_code == 200 else []
    except:
        user_guilds = []
    admin_guilds = [g for g in user_guilds if (g.get('permissions',0) & 0x20) == 0x20]
    bot_guild_ids = [g.id for g in bot.guilds]
    mutual = [g for g in admin_guilds if int(g['id']) in bot_guild_ids]

    guild_html = ""
    for g in mutual:
        icon = f"https://cdn.discordapp.com/icons/{g['id']}/{g['icon']}.png" if g.get('icon') else ""
        guild_html += f"""
        <div class="guild-row">
            <img src="{icon}" alt="" onerror="this.style.display='none'">
            <div class="info"><h3>{g['name']}</h3><p>Owner: {'Yes' if g.get('owner') else 'No'}</p></div>
            <a href="/manage/{g['id']}" class="btn btn-outline btn-sm">Manage</a>
        </div>"""

    content = f"""
    <h1>My Servers</h1>
    <p class="subtitle">Servers where you can manage the bot</p>
    <div class="card">
        <div class="guild-list">{guild_html if guild_html else '<p style="color:var(--muted)">No eligible servers found. Make sure you are an admin and the bot is in the server.</p>'}</div>
    </div>
    """
    return render_page("dashboard", content, user)

# ═══════════════════════════════════════════════════════════════════
#  SERVER MANAGEMENT (fully working)
# ═══════════════════════════════════════════════════════════════════
def manage_page(bot, guild_id, message=""):
    guild = bot.get_guild(guild_id)
    if not guild:
        return render_page("home", '<div class="card"><p>Server not found.</p></div>', get_user())

    async def fetch():
        db = Database()
        config = await db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (guild_id,))
        lc = await db.fetch("SELECT * FROM level_config WHERE guild_id=?", (guild_id,))
        vc = await db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (guild_id,))
        vanity_en = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_enabled'", (guild_id,))
        vanity_code = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (guild_id,))
        vanity_role = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_role'", (guild_id,))
        vanity_ch = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_channel'", (guild_id,))
        vanity_strict = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_strict'", (guild_id,))
        spam_th = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_threshold'", (guild_id,))
        spam_act = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_action'", (guild_id,))
        caps_th = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_threshold'", (guild_id,))
        bl_words = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (guild_id,))
        auto_ch = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='automod_channels'", (guild_id,))
        modlogs = await db.fetchall("SELECT action,user_id,moderator_id,reason,timestamp FROM modlogs WHERE guild_id=? ORDER BY timestamp DESC LIMIT 50", (guild_id,))
        rr_data = await db.fetchall("SELECT message_id,emoji,role_id FROM reaction_role_emojis WHERE message_id IN (SELECT message_id FROM reaction_roles WHERE guild_id=?)", (guild_id,))
        await db.close()
        return (config, lc, vc, vanity_en, vanity_code, vanity_role, vanity_ch, vanity_strict,
                spam_th, spam_act, caps_th, bl_words, auto_ch, modlogs, rr_data)

    data = run_on_loop(fetch())
    (config, lc, vc, vanity_en, vanity_code, vanity_role, vanity_ch, vanity_strict,
     spam_th, spam_act, caps_th, bl_words, auto_ch, modlogs, rr_data) = data

    prefix = config['prefix'] if config and config['prefix'] else ",,"
    def on(v): return "selected" if v else ""
    def off(v): return "selected" if not v else ""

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

    bl_words_val = bl_words['value'] if bl_words else ""
    bl_list = [w.strip() for w in bl_words_val.split(',') if w.strip()] if bl_words_val else []

    msg_html = f'<div class="msg">{message}</div>' if message else ""

    content = f"""
    <a href="/" style="color:var(--accent);">← Back</a>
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

    <div class="tab-pane active" id="tab-general">
        <form method="POST" class="form-row"><label>Prefix</label><input name="prefix" value="{prefix}" maxlength="5"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="prefix"></form>
        <form method="POST" class="form-row"><label>Leveling</label><select name="leveling"><option value="on" {on(lc and lc['enabled'])}>On</option><option value="off" {off(lc and lc['enabled'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="leveling"></form>
        <form method="POST" class="form-row"><label>Welcome Channel</label><select name="welcome_channel">{ch_opts(config['welcome_channel'] if config else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="welcome_channel"></form>
        <form method="POST" class="form-row"><label>Goodbye Channel</label><select name="goodbye_channel">{ch_opts(config['goodbye_channel'] if config else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="goodbye_channel"></form>
    </div>

    <div class="tab-pane" id="tab-leveling">
        <form method="POST" class="form-row"><label>XP per msg</label><input name="xp_per" value="{lc['xp_per_message'] if lc else 15}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="xp_per"></form>
        <form method="POST" class="form-row"><label>Cooldown (s)</label><input name="cooldown" value="{lc['xp_cooldown'] if lc else 60}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="cooldown"></form>
        <form method="POST" class="form-row"><label>Level‑up Channel</label><select name="level_channel">{ch_opts(lc['level_up_channel'] if lc else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="level_channel"></form>
        <form method="POST" class="form-row"><label>Level‑up Message</label><input name="level_message" value="{lc['level_up_message'] if lc else ''}" placeholder="{{user.mention}} reached level {{level}}!"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="level_message"></form>
        <form method="POST" class="form-row"><label>DM on Level‑up</label><select name="dm"><option value="on" {on(lc and lc['dm_on_level'])}>On</option><option value="off" {off(lc and lc['dm_on_level'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="dm"></form>
    </div>

    <div class="tab-pane" id="tab-voice">
        <form method="POST" class="form-row"><label>Creator Channel</label><select name="vc_creator">{vc_opts(vc['creator_channel_id'] if vc else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vc_creator"></form>
        <form method="POST" class="form-row"><label>Category</label><select name="vc_category">{cat_opts(vc['category_id'] if vc else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vc_category"></form>
        <form method="POST" class="form-row"><label>Timeout (s)</label><input name="vc_timeout" value="{vc['inactive_timeout'] if vc else 300}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vc_timeout"></form>
    </div>

    <div class="tab-pane" id="tab-automod">
        <form method="POST" class="form-row"><label>NSFW Filter</label><select name="nsfw"><option value="on" {on(config and config['automod_nsfw'])}>On</option><option value="off" {off(config and config['automod_nsfw'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="nsfw"></form>
        <form method="POST" class="form-row"><label>Spam Filter</label><select name="spam"><option value="on" {on(config and config['automod_spam'])}>On</option><option value="off" {off(config and config['automod_spam'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam"></form>
        <form method="POST" class="form-row"><label>Spam Threshold</label><input name="spam_threshold" value="{spam_th['value'] if spam_th else '5'}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam_threshold"></form>
        <form method="POST" class="form-row"><label>Spam Action</label><select name="spam_action"><option value="delete" {on(spam_act and spam_act['value']=='delete')}>Delete</option><option value="mute" {on(spam_act and spam_act['value']=='mute')}>Mute</option><option value="kick" {on(spam_act and spam_act['value']=='kick')}>Kick</option><option value="ban" {on(spam_act and spam_act['value']=='ban')}>Ban</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam_action"></form>
        <form method="POST" class="form-row"><label>Caps Filter</label><select name="caps"><option value="on" {on(config and config['automod_caps'])}>On</option><option value="off" {off(config and config['automod_caps'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="caps"></form>
        <form method="POST" class="form-row"><label>Caps Threshold</label><input name="caps_threshold" value="{caps_th['value'] if caps_th else '10'}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="caps_threshold"></form>
        <form method="POST" class="form-row"><label>Link Filter</label><select name="links"><option value="on" {on(config and config['automod_links'])}>On</option><option value="off" {off(config and config['automod_links'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="links"></form>
        <form method="POST" class="form-row"><label>Invite Filter</label><select name="invites"><option value="on" {on(config and config['automod_invites'])}>On</option><option value="off" {off(config and config['automod_invites'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="invites"></form>
        <form method="POST" class="form-row"><label>Blacklist</label><select name="blacklist"><option value="on" {on(config and config['automod_blacklist'])}>On</option><option value="off" {off(config and config['automod_blacklist'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="blacklist"></form>
        <form method="POST" class="form-row"><label>Monitored Channels</label><input name="automod_channels" value="{auto_ch['value'] if auto_ch else ''}" placeholder="Channel IDs, comma separated"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="automod_channels"></form>
        <hr>
        <h3>Blacklisted Words</h3>
        <div style="margin-bottom:1rem;">{', '.join(f'<span class="badge">{w} <a href="/manage/{guild_id}/remove_word/{w}" style="color:var(--red);text-decoration:none;">&times;</a></span>' for w in bl_list) if bl_list else '<span style="color:var(--muted)">None</span>'}</div>
        <form method="POST" action="/manage/{guild_id}/add_word" class="form-row">
            <input name="word" placeholder="word to blacklist"><button class="btn btn-primary btn-sm">Add</button>
        </form>
    </div>

    <div class="tab-pane" id="tab-vanity">
        <form method="POST" class="form-row"><label>Enabled</label><select name="vanity_enabled"><option value="on" {on(vanity_en and vanity_en['value']=='1')}>On</option><option value="off" {off(vanity_en and vanity_en['value']=='1')}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_enabled"></form>
        <form method="POST" class="form-row"><label>Vanity Code</label><input name="vanity_code" value="{vanity_code['value'] if vanity_code else ''}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_code"></form>
        <form method="POST" class="form-row"><label>Reward Role</label><select name="vanity_role">{role_opts(int(vanity_role['value']) if vanity_role else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_role"></form>
        <form method="POST" class="form-row"><label>Log Channel</label><select name="vanity_channel">{ch_opts(int(vanity_ch['value']) if vanity_ch else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_channel"></form>
        <form method="POST" class="form-row"><label>Strict Mode</label><select name="vanity_strict"><option value="on" {on(vanity_strict and vanity_strict['value']=='1')}>On</option><option value="off" {off(vanity_strict and vanity_strict['value']=='1')}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_strict"></form>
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
    return render_page("home", content, get_user())

# ═══════════════════════════════════════════════════════════════════
#  ROUTES
# ═══════════════════════════════════════════════════════════════════

@app.route('/')
def index():
    return home_page()

@app.route('/commands')
def commands_route():
    return commands_page()

@app.route('/about')
def about_route():
    return about_page()

@app.route('/invite')
def invite_route():
    return invite_page()

@app.route('/login')
def login():
    state = secrets.token_urlsafe(16)
    session['oauth_state'] = state
    params = {
        'client_id': CLIENT_ID,
        'redirect_uri': REDIRECT_URI,
        'response_type': 'code',
        'scope': 'identify guilds',
        'state': state
    }
    url = AUTHORIZATION_BASE_URL + '?' + '&'.join([f"{k}={v}" for k,v in params.items()])
    return redirect(url)

@app.route('/callback')
def callback():
    if request.args.get('state') != session.pop('oauth_state', None):
        return "Invalid state", 400
    code = request.args.get('code')
    data = {
        'client_id': CLIENT_ID,
        'client_secret': CLIENT_SECRET,
        'grant_type': 'authorization_code',
        'code': code,
        'redirect_uri': REDIRECT_URI
    }
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    r = requests.post(TOKEN_URL, data=data, headers=headers)
    r.raise_for_status()
    token = r.json()
    access_token = token['access_token']
    user_resp = requests.get(f"{API_ENDPOINT}/users/@me", headers={"Authorization": f"Bearer {access_token}"})
    user_data = user_resp.json()
    avatar_url = f"https://cdn.discordapp.com/avatars/{user_data['id']}/{user_data['avatar']}.png" if user_data.get('avatar') else "https://cdn.discordapp.com/embed/avatars/0.png"
    session['user'] = {
        'id': user_data['id'],
        'username': user_data['username'],
        'avatar_url': avatar_url,
        'access_token': access_token
    }
    return redirect('/dashboard')

@app.route('/logout')
def logout():
    session.pop('user', None)
    return redirect('/')

@app.route('/dashboard')
def dashboard_route():
    user = get_user()
    if not user:
        return redirect('/login')
    return user_dashboard_page(user)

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
    # Quick customize page
    content = f'<h1>Customize Bot</h1><div class="msg">{message}</div>' if message else '<h1>Customize Bot</h1>'
    content += '''<form method="POST" class="card"><label>Avatar URL:</label><input name="avatar_url"><button class="btn btn-primary btn-sm">Update</button></form>
    <form method="POST" class="card"><label>Username:</label><input name="username"><button class="btn btn-primary btn-sm">Update</button></form>
    <form method="POST" class="card"><label>Status:</label><select name="status_type"><option value="watching">Watching</option><option value="playing">Playing</option><option value="listening">Listening</option></select><input name="status_text" placeholder=",,help"><button class="btn btn-primary btn-sm">Update</button></form>'''
    return render_page("home", content, get_user())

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
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'spam_threshold',request.form.get('spam_threshold','5')))
                elif action == 'spam_action':
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'spam_action',request.form.get('spam_action','delete')))
                elif action == 'caps_threshold':
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'caps_threshold',request.form.get('caps_threshold','10')))
                elif action == 'automod_channels':
                    await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'automod_channels',request.form.get('automod_channels','')))
                elif action == 'vc_creator':
                    await db.execute("INSERT OR REPLACE INTO vc_config (guild_id,creator_channel_id) VALUES (?,?)", (guild_id,int(request.form.get('vc_creator',0))))
                elif action == 'vc_category':
                    await db.execute("INSERT OR REPLACE INTO vc_config (guild_id,category_id) VALUES (?,?)", (guild_id,int(request.form.get('vc_category',0))))
                elif action == 'vc_timeout':
                    await db.execute("INSERT OR REPLACE INTO vc_config (guild_id,inactive_timeout) VALUES (?,?)", (guild_id,int(request.form.get('vc_timeout',300))))
                elif action == 'welcome_channel':
                    await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,welcome_channel) VALUES (?,?)", (guild_id,int(request.form.get('welcome_channel',0))))
                elif action == 'goodbye_channel':
                    await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,goodbye_channel) VALUES (?,?)", (guild_id,int(request.form.get('goodbye_channel',0))))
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
                await db.close()
            run_on_loop(apply())
            message = "Settings saved successfully."
        except Exception as e:
            message = f"Error: {str(e)}"
    return manage_page(bot, guild_id, message)

@app.route('/manage/<int:guild_id>/remove_word/<word>')
def remove_word_route(guild_id, word):
    async def do():
        db = Database()
        cur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (guild_id,))
        if cur and cur['value']:
            words = [w.strip() for w in cur['value'].split(',') if w.strip() and w.strip()!=word.strip()]
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'blacklist_words',','.join(words)))
        await db.close()
    run_on_loop(do())
    return redirect(f'/manage/{guild_id}')

@app.route('/manage/<int:guild_id>/add_word', methods=['POST'])
def add_word_route(guild_id):
    word = request.form.get('word','').strip().lower()
    if word:
        async def do():
            db = Database()
            cur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (guild_id,))
            existing = cur['value'] if cur else ""
            new_val = (existing + ',' if existing else '') + word
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id,'blacklist_words',new_val))
            await db.execute("UPDATE guild_config SET automod_blacklist=1 WHERE guild_id=?", (guild_id,))
            await db.close()
        run_on_loop(do())
    return redirect(f'/manage/{guild_id}')

def run_dashboard(bot):
    app.config['bot'] = bot
    app.run(host='0.0.0.0', port=10000, debug=False)