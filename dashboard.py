import os, time, asyncio, secrets
from datetime import datetime
from flask import Flask, render_template_string, request, redirect, session
from systems.database import Database
import discord, aiohttp, requests

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", secrets.token_hex(32))

CLIENT_ID = os.getenv("1501303791499350126")
CLIENT_SECRET = os.getenv("JWpgBjXBzEeoDMtBWrnbIsZeY-kyaqav")
REDIRECT_URI = os.getenv("REDIRECT_URI", "https://wingsformyself-py.onrender.com/callback")
API_ENDPOINT = "https://discord.com/api/v10"
TOKEN_URL = "https://discord.com/api/oauth2/token"
AUTH_URL = "https://discord.com/api/oauth2/authorize"

# Bot owner ID from environment (your Discord user ID)
BOT_OWNER_ID = int(os.getenv("OWNER_ID", "0"))  # Set this in .env

LANDING_GIF = "https://media.tenor.com/bikpOygQKYEAAAAd/rem-re-zero-starting-life-in-another-world.gif"
BG_GIF = "https://i.pinimg.com/originals/ab/49/14/ab491481a42b3e8951bad363d827148e.gif"

def run_on_loop(coro):
    bot = app.config['bot']
    future = asyncio.run_coroutine_threadsafe(coro, bot.loop)
    return future.result(timeout=30)

def get_user():
    return session.get('user')

def is_owner():
    user = get_user()
    return user and int(user.get('id', 0)) == BOT_OWNER_ID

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
            --bg: rgba(240,247,244,0.85); --card: rgba(255,255,255,0.75); --border: rgba(200,230,201,0.6);
            --text: #1e2f1e; --muted: #5a7d5a; --accent: #2d8a4e;
            --accent-hover: #1b6e34; --light: rgba(232,245,233,0.6); --dark: #1b5e20;
            --red: #c62828; --shadow: 0 8px 32px rgba(46,125,50,0.10);
            --radius: 16px; --transition: 0.35s cubic-bezier(0.4, 0, 0.2, 1);
            --blur: blur(16px);
        }
        [data-theme="dark"] {
            --bg: rgba(13,17,23,0.88); --card: rgba(22,27,34,0.78); --border: rgba(48,54,61,0.6);
            --text: #c9d1d9; --muted: #8b949e; --accent: #3fb950;
            --accent-hover: #2ea043; --light: rgba(33,38,45,0.6); --dark: #f0f6fc;
            --shadow: 0 8px 32px rgba(0,0,0,0.35);
        }
        * { margin:0; padding:0; box-sizing:border-box; }
        body { 
            background: var(--bg); color: var(--text); font-family: 'Inter', system-ui, sans-serif; 
            line-height: 1.6; min-height: 100vh; position: relative;
        }
        body::before {
            content: ''; position: fixed; top: 0; left: 0; width: 100%; height: 100%;
            background: url('BG_GIF_PLACEHOLDER') center/cover no-repeat fixed;
            z-index: -1; opacity: 0.3;
        }
        .navbar {
            background: var(--card); backdrop-filter: var(--blur);
            border-bottom: 1px solid var(--border); padding: 0.8rem 2rem;
            display: flex; align-items: center; gap: 1.5rem; flex-wrap: wrap;
            box-shadow: var(--shadow); position: sticky; top: 0; z-index: 100;
        }
        .navbar .logo { font-size: 1.4rem; font-weight: 800; color: var(--accent); text-decoration: none; display: flex; align-items: center; gap: 0.3rem; }
        .navbar .logo span { color: var(--dark); }
        .navbar a { color: var(--muted); text-decoration: none; padding: 0.5rem 1rem; border-radius: 8px; font-weight: 500; transition: var(--transition); }
        .navbar a:hover, .navbar a.active { background: var(--light); color: var(--accent); }
        .navbar .user-menu { margin-left: auto; display: flex; align-items: center; gap: 0.5rem; }
        .navbar .user-menu img { width: 32px; height: 32px; border-radius: 50%; }
        .container { max-width: 1100px; margin: 0 auto; padding: 2rem 1rem; }
        .card {
            background: var(--card); backdrop-filter: var(--blur);
            border: 1px solid var(--border); border-radius: var(--radius);
            padding: 1.8rem; margin-bottom: 1.5rem; box-shadow: var(--shadow);
            animation: fadeInUp 0.6s ease; transition: transform var(--transition), box-shadow var(--transition);
        }
        .card:hover { transform: translateY(-2px); box-shadow: 0 12px 40px rgba(46,125,50,0.15); }
        @keyframes fadeInUp { from { opacity: 0; transform: translateY(30px); } to { opacity: 1; transform: translateY(0); } }
        @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.4; } }
        .landing { text-align: center; padding: 3rem 0; }
        .landing img { max-width: 300px; border-radius: var(--radius); margin: 2rem 0; box-shadow: var(--shadow); }
        .landing h1 { font-size: 2.5rem; margin-bottom: 1rem; animation: fadeInUp 0.6s ease; }
        .landing p { color: var(--muted); font-size: 1.1rem; animation: fadeInUp 0.8s ease; }
        .landing .buttons { display: flex; gap: 1rem; justify-content: center; flex-wrap: wrap; margin-top: 2rem; animation: fadeInUp 1s ease; }
        h1 { color: var(--accent); font-size: 1.8rem; margin-bottom: 0.3rem; font-weight: 700; }
        h2 { color: var(--dark); margin-bottom: 1rem; font-size: 1.15rem; font-weight: 600; }
        .subtitle { color: var(--muted); margin-bottom: 1.5rem; }
        .grid-4 { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 1rem; margin-bottom: 1.5rem; }
        .stat-card {
            background: var(--card); backdrop-filter: var(--blur);
            border: 1px solid var(--border); border-radius: var(--radius);
            padding: 1.5rem; text-align: center; box-shadow: var(--shadow);
            transition: transform var(--transition);
        }
        .stat-card:hover { transform: translateY(-3px); }
        .stat-card .num { font-size: 2.2rem; font-weight: 800; color: var(--accent); }
        .stat-card .lbl { color: var(--muted); font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.5px; }
        .status-dot { display: inline-block; width: 12px; height: 12px; border-radius: 50%; margin-right: 0.5rem; }
        .status-dot.online { background: var(--accent); box-shadow: 0 0 12px var(--accent); animation: pulse 2s infinite; }
        .status-dot.offline { background: var(--red); }
        .btn { display: inline-block; padding: 0.6rem 1.4rem; border-radius: 10px; text-decoration: none; font-weight: 600; transition: var(--transition); border: none; cursor: pointer; font-size: 0.9rem; font-family: inherit; }
        .btn-primary { background: var(--accent); color: #fff; }
        .btn-primary:hover { background: var(--accent-hover); transform: translateY(-2px); box-shadow: 0 6px 20px rgba(45,138,78,0.35); }
        .btn-outline { background: transparent; border: 2px solid var(--accent); color: var(--accent); }
        .btn-outline:hover { background: var(--light); }
        .btn-lg { padding: 1rem 2.5rem; font-size: 1.1rem; }
        .btn-sm { padding: 0.4rem 1rem; font-size: 0.8rem; }
        .guild-list { display: flex; flex-direction: column; gap: 0.5rem; }
        .guild-row {
            display: flex; align-items: center; gap: 1rem; padding: 1rem;
            border-radius: 12px; transition: background var(--transition);
            animation: fadeInUp 0.4s ease;
        }
        .guild-row:hover { background: var(--light); }
        .guild-row img { width: 44px; height: 44px; border-radius: 50%; background: var(--light); }
        .guild-row .info { flex: 1; }
        .guild-row .info h3 { font-size: 1rem; font-weight: 600; }
        .guild-row .info p { color: var(--muted); font-size: 0.85rem; }
        .msg { background: var(--light); border-left: 4px solid var(--accent); padding: 0.8rem 1rem; border-radius: 8px; margin-bottom: 1rem; color: var(--accent); font-weight: 500; animation: fadeInUp 0.3s ease; }
        .error-msg { background: rgba(198,40,40,0.15); border-left-color: var(--red); color: var(--red); }
        footer { text-align: center; padding: 2rem; color: var(--muted); font-size: 0.85rem; margin-top: 2rem; }
        .theme-toggle { cursor: pointer; color: var(--muted); margin-left: 1rem; }
        .tabs { display: flex; gap: 0.3rem; margin-bottom: 0; flex-wrap: wrap; }
        .tab-btn { padding: 0.6rem 1.2rem; border: none; background: var(--light); color: var(--muted); border-radius: 10px 10px 0 0; cursor: pointer; font-weight: 600; font-size: 0.85rem; transition: var(--transition); }
        .tab-btn.active { background: var(--accent); color: #fff; }
        .tab-pane { display: none; background: var(--card); border: 1px solid var(--border); border-radius: 0 var(--radius) var(--radius) var(--radius); padding: 1.5rem; margin-top: -1px; }
        .tab-pane.active { display: block; }
        .form-row { display: flex; flex-wrap: wrap; gap: 0.8rem; align-items: center; padding: 0.6rem 0; border-bottom: 1px solid var(--border); }
        .form-row:last-child { border-bottom: none; }
        .form-row label { font-weight: 600; color: var(--muted); min-width: 140px; font-size: 0.9rem; }
        .form-row input, .form-row select, .form-row textarea { padding: 0.5rem 0.8rem; border: 1px solid var(--border); border-radius: 8px; background: var(--bg); color: var(--text); font-family: inherit; font-size: 0.9rem; transition: var(--transition); }
        .form-row input:focus, .form-row select:focus, .form-row textarea:focus { outline: 2px solid var(--accent); outline-offset: -1px; box-shadow: 0 0 12px rgba(45,138,78,0.2); }
        .badge { display: inline-block; background: var(--light); padding: 0.2rem 0.5rem; border-radius: 20px; margin: 0.2rem; font-size: 0.8rem; }
        .log-entry { padding: 0.5rem; border-bottom: 1px solid var(--border); font-size: 0.85rem; }
        @media(max-width: 768px) { .landing h1 { font-size: 1.8rem; } }
    </style>
</head>
<body>
    <nav class="navbar">
        <a href="/" class="logo">🍃 Wings<span>ForMyself</span></a>
        <a href="/commands" class="{{ active_commands }}">Commands</a>
        <a href="/about" class="{{ active_about }}">About</a>
        <a href="/invite" class="{{ active_invite }}">Add to Server</a>
        {% if user %}
        <a href="/dashboard" class="{{ active_dash }}">My Servers</a>
        {% if is_owner %}
        <a href="/customize" class="{{ active_custom }}">Bot Owner</a>
        {% endif %}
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
    </script>
</body>
</html>
""".replace('BG_GIF_PLACEHOLDER', BG_GIF)

def render(active, content, user=None, owner=False):
    return render_template_string(BASE,
        active_commands="active" if active=="commands" else "",
        active_about="active" if active=="about" else "",
        active_invite="active" if active=="invite" else "",
        active_dash="active" if active=="dashboard" else "",
        active_custom="active" if active=="customize" else "",
        content=content, user=user, is_owner=owner, year=datetime.utcnow().year)

def home_page():
    user = get_user()
    if user:
        bot = app.config['bot']
        online = bot.is_ready()
        uptime_sec = int(time.time() - bot.start_time) if hasattr(bot,'start_time') else 0
        uptime = f"{uptime_sec//3600}h {(uptime_sec%3600)//60}m"
        total_users = sum(g.member_count or 0 for g in bot.guilds)
        content = f"""
        <h1>🍃 Welcome back, {user['username']}</h1>
        <p class="subtitle">Your bot is running smoothly</p>
        <div class="grid-4">
            <div class="stat-card"><div class="num"><span class="status-dot {'online' if online else 'offline'}"></span></div><div class="lbl">{'Online' if online else 'Offline'}</div></div>
            <div class="stat-card"><div class="num">{uptime}</div><div class="lbl">Uptime</div></div>
            <div class="stat-card"><div class="num">{len(bot.guilds)}</div><div class="lbl">Servers</div></div>
            <div class="stat-card"><div class="num">{total_users}</div><div class="lbl">Users</div></div>
        </div>
        <div class="card" style="text-align:center;">
            <p style="font-size:1.1rem;">Manage your servers from the <a href="/dashboard" style="color:var(--accent);font-weight:600;">My Servers</a> page.</p>
        </div>
        """
        return render("home", content, user, is_owner())
    content = f"""
    <div class="landing">
        <h1>🍃 WingsForMyself</h1>
        <p>A powerful all‑in‑one Discord bot with a fully customizable web dashboard.</p>
        <img src="{LANDING_GIF}" alt="Animated GIF">
        <div class="buttons">
            <a href="/login" class="btn btn-primary btn-lg">Login with Discord</a>
            <a href="/commands" class="btn btn-outline btn-lg">Commands</a>
            <a href="/about" class="btn btn-outline btn-lg">About</a>
        </div>
    </div>
    """
    return render("home", content, None, False)

def commands_page():
    cats = {
        "Moderation": [("ban @user","Ban"),("unban <id>","Unban"),("kick @user","Kick"),("timeout @user 1h","Timeout"),("jail @user","Jail"),("warn @user","Warn"),("purge 10","Purge"),("lock/unlock","Lock channel"),("hide/unhide","Hide channel"),("nuke","Nuke"),("modsetup","Auto‑setup")],
        "Voice": [("vcsetup","Setup"),("vcname <name>","Rename"),("vclimit <n>","Limit"),("vclock/unlock","Lock"),("vckick @user","Kick")],
        "Economy": [("bal","Balance"),("daily","Daily"),("work","Work"),("deposit/withdraw","Bank"),("give @user <amt>","Give"),("rob @user","Rob")],
        "Leveling": [("rank","Rank"),("lb","Leaderboard"),("lc xp/cooldown/channel/dm/toggle","Config")],
        "Roles": [("r give @user @role","Give role"),("r take @user @role","Remove role"),("wl channel #ch","Welcome"),("leave channel #ch","Goodbye"),("fp perms","Fake perms")],
        "Activity": [("ar add @role msg 100","Add condition"),("ar check @user","Check progress")],
        "Reactions": [("rr <msgID> :emoji: @role","Reaction role"),("pop on/off","Popularity toggle")],
        "Webhooks": [("webhook","UI panel"),("whcreate <name>","Create webhook")],
        "Utility": [("ping","Latency"),("afk <reason>","AFK"),("dashboard","Web panel"),("snipe/es","Snipe")],
        "Automod": [("automod nsfw/spam/caps/links/invites on/off","Filter toggles")],
        "Vanity": [("v code <text>","Set code"),("v role @role","Reward role"),("v scan","Manual scan")],
        "Bot Owner": [("botavatar <url>","Global avatar"),("botbanner <url>","Global banner"),("botname <name>","Global username"),("botstatus Playing text","Global status")],
        "Server Admin": [("botnickname <nick>","Bot nickname in this server only")],
    }
    html = ""
    for cat, cmds in cats.items():
        html += f'<div class="card"><h2>{cat}</h2>'
        for name, desc in cmds:
            html += f'<div class="form-row"><span style="font-weight:600;color:var(--accent);min-width:160px;">,,{name}</span><span style="color:var(--muted);">{desc}</span></div>'
        html += '</div>'
    return render("commands", f'<h1>Commands</h1><p class="subtitle">Prefix: <code>,,</code> or slash <code>/</code></p>{html}', get_user(), is_owner())

def about_page():
    return render("about", """<h1>About</h1><div class="card"><h2>WingsForMyself</h2><p>A powerful Discord bot by <strong>@l_tters</strong> with moderation, leveling, economy, voice, automod, vanity, and a full web dashboard.</p></div><div class="card"><h2>Support</h2><p>Server: <a href="https://discord.gg/xtcy" class="btn btn-primary btn-sm">Join</a></p><p>Contact: <strong>@l_tters</strong></p></div>""", get_user(), is_owner())

def invite_page():
    link = f"https://discord.com/oauth2/authorize?client_id={CLIENT_ID or 'YOUR_ID'}&permissions=8&scope=bot%20applications.commands"
    return render("invite", f'<h1>Invite Bot</h1><div class="card" style="text-align:center;"><a href="{link}" class="btn btn-primary btn-lg">Add to Server</a></div>', get_user(), is_owner())

def user_dashboard(user):
    bot = app.config['bot']
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    try:
        r = requests.get(f"{API_ENDPOINT}/users/@me/guilds", headers=headers, timeout=10)
        if r.status_code != 200:
            return render("dashboard", f'<div class="card error-msg">Failed to fetch guilds: {r.status_code}</div>', user, is_owner())
        user_guilds = r.json()
    except Exception as e:
        return render("dashboard", f'<div class="card error-msg">Error: {str(e)}</div>', user, is_owner())
    
    admin_guilds = [g for g in user_guilds if (g.get('permissions',0) & 0x20) == 0x20]
    bot_guild_ids = [g.id for g in bot.guilds]
    mutual = [g for g in admin_guilds if int(g['id']) in bot_guild_ids]
    guild_html = ""
    for g in mutual:
        icon = f"https://cdn.discordapp.com/icons/{g['id']}/{g['icon']}.png" if g.get('icon') else ""
        owner_text = "👑 Owner" if g.get('owner') else "Admin"
        guild_html += f"""<div class="guild-row"><img src="{icon}" onerror="this.style.display='none'"><div class="info"><h3>{g['name']}</h3><p>{owner_text}</p></div><a href="/manage/{g['id']}" class="btn btn-outline btn-sm">Manage</a></div>"""
    
    content = f"""<h1>My Servers</h1><p class="subtitle">Servers where you can manage the bot</p>
    <div class="card"><div class="guild-list">{guild_html if guild_html else '<p style="color:var(--muted);">No eligible servers found.</p>'}</div></div>
    <div class="card"><h2>Bot Nickname in This Server</h2><form method="POST" action="/set_nickname"><input name="nickname" placeholder="New nickname (leave empty to reset)"><button class="btn btn-primary btn-sm">Set Nickname</button><input type="hidden" name="guild_id" value="{guild_html and '0'}"></form><p class="subtitle" style="margin-top:0.5rem;">This only changes the bot's nickname in <strong>this specific server</strong>. Admins only.</p></div>"""
    return render("dashboard", content, user, is_owner())

def owner_customize_page():
    if not is_owner():
        return render("customize", '<div class="card error-msg">❌ Only the bot owner can access this page.</div>', get_user(), False)
    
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
                run_on_loop(upd_avatar())
                message = "🍃 Avatar updated globally."
            
            if request.form.get('banner_url'):
                async def upd_banner():
                    async with aiohttp.ClientSession() as s:
                        async with s.get(request.form['banner_url']) as r:
                            if r.status == 200:
                                await bot.user.edit(banner=await r.read())
                run_on_loop(upd_banner())
                message = "🍃 Banner updated globally."
            
            if request.form.get('username'):
                async def upd_username():
                    await bot.user.edit(username=request.form['username'][:32])
                run_on_loop(upd_username())
                message = "🍃 Username updated globally."
            
            if request.form.get('status_text'):
                t = request.form.get('status_type', 'watching')
                types = {"playing": 0, "watching": 1, "listening": 2, "competing": 4}
                act = discord.Activity(type=discord.ActivityType(types.get(t, 1)), name=request.form['status_text'])
                async def upd_status():
                    await bot.change_presence(activity=act)
                run_on_loop(upd_status())
                message = "🍃 Status updated."
        except Exception as e:
            message = f"Error: {e}"
    
    content = f'<h1>🍃 Bot Owner Panel</h1>'
    if message:
        content += f'<div class="msg">{message}</div>'
    
    content += f'''
    <div class="card"><h2>Global Avatar</h2><form method="POST"><input name="avatar_url" placeholder="https://... image URL"><button class="btn btn-primary btn-sm">Update Avatar</button></form><p class="subtitle">Changes the bot\'s avatar in ALL servers.</p></div>
    <div class="card"><h2>Global Banner</h2><form method="POST"><input name="banner_url" placeholder="https://... image URL"><button class="btn btn-primary btn-sm">Update Banner</button></form><p class="subtitle">Changes the bot\'s profile banner (Discord Nitro required on bot account).</p></div>
    <div class="card"><h2>Global Username</h2><form method="POST"><input name="username" value="{bot.user.name}" placeholder="New username (max 32 chars)"><button class="btn btn-primary btn-sm">Update Username</button></form><p class="subtitle">Changes the bot\'s username globally.</p></div>
    <div class="card"><h2>Global Status</h2><form method="POST"><select name="status_type"><option value="watching">Watching</option><option value="playing">Playing</option><option value="listening">Listening to</option><option value="competing">Competing in</option></select><input name="status_text" placeholder=",,help"><button class="btn btn-primary btn-sm">Update Status</button></form></div>
    '''
    return render("customize", content, get_user(), True)

@app.route('/set_nickname', methods=['POST'])
def set_nickname():
    user = get_user()
    if not user:
        return redirect('/login')
    
    guild_id = request.form.get('guild_id')
    nickname = request.form.get('nickname', '').strip()[:32]
    
    if not guild_id:
        return redirect('/dashboard')
    
    bot = app.config['bot']
    guild = bot.get_guild(int(guild_id))
    if not guild:
        return redirect('/dashboard')
    
    # Check if user is admin in that guild
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    try:
        r = requests.get(f"{API_ENDPOINT}/users/@me/guilds", headers=headers, timeout=10)
        if r.status_code == 200:
            user_guilds = r.json()
            user_guild = next((g for g in user_guilds if int(g['id']) == guild_id), None)
            if not user_guild or not (user_guild.get('permissions', 0) & 0x20):
                return render("dashboard", '<div class="card error-msg">You need to be an admin in that server.</div>', user, is_owner())
    except:
        pass
    
    async def change_nick():
        try:
            await guild.me.edit(nick=nickname if nickname else None)
        except:
            pass
    run_on_loop(change_nick())
    
    return redirect(f'/manage/{guild_id}')

@app.route('/')
def index(): return home_page()

@app.route('/commands')
def commands_route(): return commands_page()

@app.route('/about')
def about_route(): return about_page()

@app.route('/invite')
def invite_route(): return invite_page()

@app.route('/login')
def login():
    state = secrets.token_urlsafe(16)
    session['oauth_state'] = state
    params = {'client_id': CLIENT_ID, 'redirect_uri': REDIRECT_URI, 'response_type': 'code', 'scope': 'identify guilds', 'state': state}
    return redirect(AUTH_URL + '?' + '&'.join([f"{k}={v}" for k, v in params.items()]))

@app.route('/callback')
def callback():
    if request.args.get('state') != session.pop('oauth_state', None):
        return "Invalid state", 400
    code = request.args.get('code')
    if not code:
        return "No authorization code.", 400
    try:
        r = requests.post(TOKEN_URL, data={
            'client_id': CLIENT_ID,
            'client_secret': CLIENT_SECRET,
            'grant_type': 'authorization_code',
            'code': code,
            'redirect_uri': REDIRECT_URI
        }, headers={'Content-Type': 'application/x-www-form-urlencoded'}, timeout=15)
        
        if r.status_code != 200:
            return f"Discord OAuth error: {r.status_code} - {r.text}", 500
        
        token_data = r.json()
        token = token_data.get('access_token')
        if not token:
            return f"Discord error: {token_data}", 500
        
        user_resp = requests.get(f"{API_ENDPOINT}/users/@me", headers={"Authorization": f"Bearer {token}"}, timeout=15)
        if user_resp.status_code != 200:
            return f"Failed to get user data: {user_resp.status_code}", 500
        
        user_data = user_resp.json()
        avatar = f"https://cdn.discordapp.com/avatars/{user_data['id']}/{user_data['avatar']}.png" if user_data.get('avatar') else "https://cdn.discordapp.com/embed/avatars/0.png"
        session['user'] = {
            'id': user_data['id'],
            'username': user_data['username'],
            'avatar_url': avatar,
            'access_token': token
        }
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

@app.route('/customize')
def customize_route():
    user = get_user()
    if not user:
        return redirect('/login')
    return owner_customize_page()

@app.route('/manage/<int:guild_id>', methods=['GET', 'POST'])
def manage_route(guild_id):
    user = get_user()
    if not user:
        return redirect('/login')
    
    bot = app.config['bot']
    message = ""
    
    if request.method == 'POST':
        action = request.form.get('action')
        try:
            async def apply():
                db = Database()
                if action == 'prefix':
                    await db.execute("INSERT OR REPLACE INTO guild_config (guild_id,prefix) VALUES (?,?)", (guild_id, request.form.get('prefix', ',,')))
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
                await db.close()
            run_on_loop(apply())
            message = "🍃 Settings saved."
        except Exception as e:
            message = f"Error: {str(e)}"
    
    return manage_page(bot, guild_id, message)

def manage_page(bot, guild_id, message=""):
    guild = bot.get_guild(guild_id)
    if not guild:
        return render("home", '<div class="card error-msg">Server not found.</div>', get_user(), is_owner())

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
        spam_warn = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='spam_warning'", (guild_id,))
        caps_th = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_threshold'", (guild_id,))
        caps_warn = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='caps_warning'", (guild_id,))
        links_warn = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='links_warning'", (guild_id,))
        invites_warn = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='invites_warning'", (guild_id,))
        blacklist_warn = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_warning'", (guild_id,))
        nsfw_punish = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='nsfw_punish'", (guild_id,))
        nsfw_warn = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='nsfw_warning'", (guild_id,))
        nsfw_dur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='nsfw_mute_duration'", (guild_id,))
        bl_words = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (guild_id,))
        auto_ch = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='automod_channels'", (guild_id,))
        modlogs = await db.fetchall("SELECT action,user_id,moderator_id,reason,timestamp FROM modlogs WHERE guild_id=? ORDER BY timestamp DESC LIMIT 50", (guild_id,))
        rr_data = await db.fetchall("SELECT message_id,emoji,role_id FROM reaction_role_emojis WHERE message_id IN (SELECT message_id FROM reaction_roles WHERE guild_id=?)", (guild_id,))
        await db.close()
        return (config, lc, vc, vanity_en, vanity_code, vanity_role, vanity_ch, vanity_strict,
                spam_th, spam_act, spam_warn, caps_th, caps_warn, links_warn, invites_warn, blacklist_warn,
                nsfw_punish, nsfw_warn, nsfw_dur, bl_words, auto_ch, modlogs, rr_data)

    data = run_on_loop(fetch())
    (config, lc, vc, vanity_en, vanity_code, vanity_role, vanity_ch, vanity_strict,
     spam_th, spam_act, spam_warn, caps_th, caps_warn, links_warn, invites_warn, blacklist_warn,
     nsfw_punish, nsfw_warn, nsfw_dur, bl_words, auto_ch, modlogs, rr_data) = data

    prefix = config['prefix'] if config and config['prefix'] else ",,"
    bot_nick = guild.me.nick or guild.me.name

    def on(v): return "selected" if v else ""
    def off(v): return "selected" if not v else ""
    def val(row, default=""): return row['value'] if row else default
    def sel(row, match): return "selected" if (row and row['value'] == match) else ""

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
    bl_badges = ', '.join(f'<span class="badge">{w} <a href="/manage/{guild_id}/remove_word/{w}" style="color:var(--red);text-decoration:none;">&times;</a></span>' for w in bl_list) if bl_list else '<span style="color:var(--muted)">None</span>'

    msg_html = f'<div class="msg">{message}</div>' if message else ""

    content = f"""
    <a href="/dashboard" style="color:var(--accent);">← Back</a>
    <h1>{guild.name}</h1>
    <p class="subtitle">{guild.member_count or 0} members | Bot nickname: {bot_nick}</p>
    {msg_html}
    
    <div class="card"><h2>🍃 Bot Nickname (This Server Only)</h2><form method="POST" action="/set_nickname"><input name="nickname" placeholder="New nickname" value="{bot_nick if bot_nick != guild.me.name else ''}"><button class="btn btn-primary btn-sm">Set Nickname</button><input type="hidden" name="guild_id" value="{guild_id}"></form><p class="subtitle">Changes the bot's nickname in <strong>this server only</strong>. Admins only.</p></div>
    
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
        <form method="POST" class="form-row"><label>NSFW Punishment</label><select name="nsfw_punish"><option value="delete" {sel(nsfw_punish,'delete')}>Delete</option><option value="mute" {sel(nsfw_punish,'mute')}>Mute</option><option value="kick" {sel(nsfw_punish,'kick')}>Kick</option><option value="ban" {sel(nsfw_punish,'ban')}>Ban</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="nsfw_punish"></form>
        <form method="POST" class="form-row"><label>NSFW Warning</label><input name="nsfw_warning" value="{val(nsfw_warn)}" placeholder="NSFW/gore blocked."><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="nsfw_warning"></form>
        <form method="POST" class="form-row"><label>NSFW Mute Duration</label><input name="nsfw_duration" value="{val(nsfw_dur,'1h')}" placeholder="1h"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="nsfw_duration"></form>
        <hr>
        <form method="POST" class="form-row"><label>Spam Filter</label><select name="spam"><option value="on" {on(config and config['automod_spam'])}>On</option><option value="off" {off(config and config['automod_spam'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam"></form>
        <form method="POST" class="form-row"><label>Spam Threshold</label><input name="spam_threshold" value="{val(spam_th,'5')}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam_threshold"></form>
        <form method="POST" class="form-row"><label>Spam Action</label><select name="spam_action"><option value="delete" {sel(spam_act,'delete')}>Delete</option><option value="mute" {sel(spam_act,'mute')}>Mute</option><option value="kick" {sel(spam_act,'kick')}>Kick</option><option value="ban" {sel(spam_act,'ban')}>Ban</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam_action"></form>
        <form method="POST" class="form-row"><label>Spam Warning</label><input name="spam_warning" value="{val(spam_warn)}" placeholder="Stop spamming."><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="spam_warning"></form>
        <hr>
        <form method="POST" class="form-row"><label>Caps Filter</label><select name="caps"><option value="on" {on(config and config['automod_caps'])}>On</option><option value="off" {off(config and config['automod_caps'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="caps"></form>
        <form method="POST" class="form-row"><label>Caps Threshold</label><input name="caps_threshold" value="{val(caps_th,'10')}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="caps_threshold"></form>
        <form method="POST" class="form-row"><label>Caps Warning</label><input name="caps_warning" value="{val(caps_warn)}" placeholder="Too many caps."><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="caps_warning"></form>
        <hr>
        <form method="POST" class="form-row"><label>Link Filter</label><select name="links"><option value="on" {on(config and config['automod_links'])}>On</option><option value="off" {off(config and config['automod_links'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="links"></form>
        <form method="POST" class="form-row"><label>Link Warning</label><input name="links_warning" value="{val(links_warn)}" placeholder="Links not allowed."><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="links_warning"></form>
        <hr>
        <form method="POST" class="form-row"><label>Invite Filter</label><select name="invites"><option value="on" {on(config and config['automod_invites'])}>On</option><option value="off" {off(config and config['automod_invites'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="invites"></form>
        <form method="POST" class="form-row"><label>Invite Warning</label><input name="invites_warning" value="{val(invites_warn)}" placeholder="Invites not allowed."><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="invites_warning"></form>
        <hr>
        <form method="POST" class="form-row"><label>Blacklist</label><select name="blacklist"><option value="on" {on(config and config['automod_blacklist'])}>On</option><option value="off" {off(config and config['automod_blacklist'])}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="blacklist"></form>
        <form method="POST" class="form-row"><label>Blacklist Warning</label><input name="blacklist_warning" value="{val(blacklist_warn)}" placeholder="That word is blacklisted."><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="blacklist_warning"></form>
        <form method="POST" class="form-row"><label>Monitored Channels</label><input name="automod_channels" value="{val(auto_ch)}" placeholder="Channel IDs, comma separated"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="automod_channels"></form>
        <hr>
        <h3>Blacklisted Words</h3>
        <div style="margin-bottom:1rem;">{bl_badges}</div>
        <form method="POST" action="/manage/{guild_id}/add_word" class="form-row"><input name="word" placeholder="word to blacklist"><button class="btn btn-primary btn-sm">Add</button></form>
    </div>

    <div class="tab-pane" id="tab-vanity">
        <form method="POST" class="form-row"><label>Enabled</label><select name="vanity_enabled"><option value="on" {on(vanity_en and vanity_en['value']=='1')}>On</option><option value="off" {off(vanity_en and vanity_en['value']=='1')}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_enabled"></form>
        <form method="POST" class="form-row"><label>Vanity Code</label><input name="vanity_code" value="{val(vanity_code)}"><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_code"></form>
        <form method="POST" class="form-row"><label>Reward Role</label><select name="vanity_role">{role_opts(int(vanity_role['value']) if vanity_role else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_role"></form>
        <form method="POST" class="form-row"><label>Log Channel</label><select name="vanity_channel">{ch_opts(int(vanity_ch['value']) if vanity_ch else 0)}</select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_channel"></form>
        <form method="POST" class="form-row"><label>Strict Mode</label><select name="vanity_strict"><option value="on" {on(vanity_strict and vanity_strict['value']=='1')}>On</option><option value="off" {off(vanity_strict and vanity_strict['value']=='1')}>Off</option></select><button class="btn btn-primary btn-sm">Save</button><input type="hidden" name="action" value="vanity_strict"></form>
    </div>

    <div class="tab-pane" id="tab-embed">
        <form method="POST" class="form-row"><label>Title</label><input name="embed_title"><label>Description</label><textarea name="embed_desc" rows="3"></textarea><label>Color</label><input name="embed_color" value="#2d8a4e"><label>Image URL</label><input name="embed_image"><label>Channel</label><select name="embed_channel">{ch_opts()}</select><button class="btn btn-primary btn-sm" style="margin-left:0.5rem;">Send</button><input type="hidden" name="action" value="send_embed"></form>
    </div>

    <div class="tab-pane" id="tab-modlogs"><h2>Recent Mod Actions</h2>{log_html if log_html else '<p style="color:var(--muted)">No mod actions yet.</p>'}</div>
    <div class="tab-pane" id="tab-reactions"><h2>Reaction Roles</h2>{rr_html if rr_html else '<p style="color:var(--muted)">No reaction roles set.</p>'}</div>
    """
    return render("home", content, get_user(), is_owner())

@app.route('/manage/<int:guild_id>/remove_word/<word>')
def remove_word_route(guild_id, word):
    async def do():
        db = Database()
        cur = await db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='blacklist_words'", (guild_id,))
        if cur and cur['value']:
            words = [w.strip() for w in cur['value'].split(',') if w.strip() and w.strip() != word.strip()]
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'blacklist_words', ','.join(words)))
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
            existing = cur['value'] if cur else ""
            new_val = (existing + ',' if existing else '') + word
            await db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, 'blacklist_words', new_val))
            await db.execute("UPDATE guild_config SET automod_blacklist=1 WHERE guild_id=?", (guild_id,))
            await db.close()
        run_on_loop(do())
    return redirect(f'/manage/{guild_id}')

def run_dashboard(bot):
    app.config['bot'] = bot
    app.run(host='0.0.0.0', port=10000, debug=False)