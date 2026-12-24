import os
import time
import asyncio
import secrets
from functools import wraps
from urllib.parse import urlencode

import discord
import requests
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from jinja2 import DictLoader

from systems.database import Database

CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
REDIRECT_URI = os.getenv("REDIRECT_URI", "https://wingsformyself-py.onrender.com/callback")
API = "https://discord.com/api/v10"
SUPPORT_URL = "https://discord.gg/xtcy"

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=REDIRECT_URI.startswith("https://"),
)

# ========== SETTINGS ==========
# One line per setting. The forms, saving, history and undo are all built from this.
# (key, tab, label, kind, table, column or setting name, default)
ACTIONS = ("delete", "mute", "kick", "ban")
SETTINGS = [
    ("prefix", "General", "Prefix", "prefix", "guild_config", "prefix", ",,"),
    ("welcome_channel", "General", "Welcome channel", "channel", "guild_config", "welcome_channel", None),
    ("goodbye_channel", "General", "Goodbye channel", "channel", "guild_config", "goodbye_channel", None),
    ("leveling", "Leveling", "Leveling", "toggle", "level_config", "enabled", 1),
    ("xp_per", "Leveling", "XP per message", "number", "level_config", "xp_per_message", 15),
    ("cooldown", "Leveling", "XP cooldown (seconds)", "number", "level_config", "xp_cooldown", 60),
    ("level_channel", "Leveling", "Level-up channel", "channel", "level_config", "level_up_channel", None),
    ("level_message", "Leveling", "Level-up message", "text", "level_config", "level_up_message", "{user.mention} reached level {level}!"),
    ("level_dm", "Leveling", "DM on level-up", "toggle", "level_config", "dm_on_level", 0),
    ("vc_creator", "Voice", "Creator channel", "voice", "vc_config", "creator_channel_id", None),
    ("vc_category", "Voice", "Category", "category", "vc_config", "category_id", None),
    ("vc_timeout", "Voice", "Inactive timeout", "number", "vc_config", "inactive_timeout", 1),
    ("nsfw", "Automod", "NSFW filter", "toggle", "guild_config", "automod_nsfw", 0),
    ("nsfw_punish", "Automod", "NSFW punishment", "action", "guild_settings", "nsfw_punish", "delete"),
    ("nsfw_warning", "Automod", "NSFW warning", "text", "guild_settings", "nsfw_warning", ""),
    ("nsfw_duration", "Automod", "NSFW mute duration", "text", "guild_settings", "nsfw_mute_duration", "1h"),
    ("spam", "Automod", "Spam filter", "toggle", "guild_config", "automod_spam", 0),
    ("spam_threshold", "Automod", "Spam threshold", "number", "guild_settings", "spam_threshold", "5"),
    ("spam_action", "Automod", "Spam action", "action", "guild_settings", "spam_action", "delete"),
    ("spam_warning", "Automod", "Spam warning", "text", "guild_settings", "spam_warning", ""),
    ("caps", "Automod", "Caps filter", "toggle", "guild_config", "automod_caps", 0),
    ("caps_threshold", "Automod", "Caps threshold", "number", "guild_settings", "caps_threshold", "10"),
    ("caps_warning", "Automod", "Caps warning", "text", "guild_settings", "caps_warning", ""),
    ("links", "Automod", "Link filter", "toggle", "guild_config", "automod_links", 0),
    ("links_warning", "Automod", "Link warning", "text", "guild_settings", "links_warning", ""),
    ("invites", "Automod", "Invite filter", "toggle", "guild_config", "automod_invites", 0),
    ("invites_warning", "Automod", "Invite warning", "text", "guild_settings", "invites_warning", ""),
    ("blacklist", "Automod", "Word blacklist", "toggle", "guild_config", "automod_blacklist", 0),
    ("blacklist_warning", "Automod", "Blacklist warning", "text", "guild_settings", "blacklist_warning", ""),
    ("automod_channels", "Automod", "Monitored channel IDs", "text", "guild_settings", "automod_channels", ""),
    ("vanity_enabled", "Vanity", "Enabled", "toggle", "guild_settings", "vanity_enabled", "0"),
    ("vanity_code", "Vanity", "Vanity code", "text", "guild_settings", "vanity_code", ""),
    ("vanity_role", "Vanity", "Reward role", "role", "guild_settings", "vanity_role", "0"),
    ("vanity_channel", "Vanity", "Log channel", "channel", "guild_settings", "vanity_channel", "0"),
    ("vanity_strict", "Vanity", "Strict mode", "toggle", "guild_settings", "vanity_strict", "0"),
]
BY_KEY = {s[0]: s for s in SETTINGS}
# Not shown as a normal field, but saved and undoable the same way
BY_KEY["blacklist_words"] = ("blacklist_words", "", "Blacklisted words", "text", "guild_settings", "blacklist_words", "")
TABS = list(dict.fromkeys(s[1] for s in SETTINGS))

# ========== TEMPLATES (Jinja escapes everything automatically) ==========
BASE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>WingsForMyself</title>
<style>
:root{--bg:#f0f7f4;--card:#fff;--line:#c8e6c9;--text:#1e2f1e;--muted:#5a7d5a;--accent:#2d8a4e}
@media(prefers-color-scheme:dark){:root{--bg:#0d1117;--card:#161b22;--line:#30363d;--text:#c9d1d9;--muted:#8b949e;--accent:#3fb950}}
*{box-sizing:border-box;margin:0;padding:0}body{background:var(--bg);color:var(--text);font:16px/1.6 system-ui,sans-serif}
nav{background:var(--card);border-bottom:1px solid var(--line);padding:1rem;display:flex;gap:1.2rem;flex-wrap:wrap;align-items:center}
nav .right{margin-left:auto}a{color:var(--accent);text-decoration:none}main{max-width:900px;margin:auto;padding:1.5rem 1rem}
h1,h2{color:var(--accent);margin-bottom:.6rem}.muted{color:var(--muted)}
.card,details{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:1.2rem;margin-bottom:1rem}
summary{cursor:pointer;font-weight:700;color:var(--accent)}
.row{display:flex;flex-wrap:wrap;gap:.6rem;align-items:center;padding:.45rem 0;border-bottom:1px solid var(--line)}
.row label{min-width:190px;color:var(--muted);font-weight:600}
input,select,textarea{padding:.45rem .7rem;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--text);font:inherit}
button{background:var(--accent);color:#fff;border:0;border-radius:8px;padding:.45rem 1.1rem;font:inherit;font-weight:600;cursor:pointer}
button.small{padding:0 .5rem}.pill{display:inline-flex;gap:.4rem;align-items:center;border:1px solid var(--line);border-radius:20px;padding:.1rem .7rem;margin:.15rem}
</style></head><body><nav><a href="/"><b>🍃 WingsForMyself</b></a><a href="/commands">Commands</a>
<a href="/invite">Add to Server</a><a href="{{ support }}">Support</a>
<span class="right">{% if session.user %}<a href="/dashboard">My Servers</a> · {{ session.user.username }} ·
<a href="/logout">Logout</a>{% else %}<a href="/login">Login with Discord</a>{% endif %}</span></nav>
<main>{% for m in get_flashed_messages() %}<div class="card">{{ m }}</div>{% endfor %}{% block body %}{% endblock %}</main>
</body></html>"""

HOME = """{% extends "base" %}{% block body %}<h1>WingsForMyself</h1>
<p class="muted">An all-in-one Discord bot with a web dashboard.</p>
<div class="card">{{ "🟢 Online" if stats.online else "🔴 Starting" }} · up {{ stats.uptime }} ·
{{ stats.servers }} servers · {{ stats.users }} users</div>{% endblock %}"""

COMMANDS = """{% extends "base" %}{% block body %}<h1>Commands</h1><p class="muted">Default prefix: ,,</p>
{% for group, commands in groups %}<details><summary>{{ group }} ({{ commands|length }})</summary>
{% for name, help in commands %}<div class="row"><label>{{ name }}</label><span>{{ help }}</span></div>{% endfor %}
</details>{% endfor %}{% endblock %}"""

SERVERS = """{% extends "base" %}{% block body %}<h1>My Servers</h1><div class="card">
{% for g in guilds %}<div class="row"><label>{{ g.name }}</label><a href="/manage/{{ g.id }}">Manage</a></div>
{% else %}<p>No servers yet. You need Manage Server permission in a server that has the bot.</p>{% endfor %}
</div>{% endblock %}"""

MANAGE = """{% extends "base" %}{% block body %}
{% macro token() %}<input type="hidden" name="csrf" value="{{ session.csrf }}">{% endmacro %}
<h1>{{ d.name }}</h1><p class="muted">{{ d.members }} members</p>

<form method="post" action="/manage/{{ d.id }}/nickname" class="card">{{ token() }}
<label>Bot nickname </label><input name="nickname" maxlength="32" value="{{ d.nick }}"> <button>Save</button></form>

{% for tab in tabs %}<details {% if loop.first %}open{% endif %}><summary>{{ tab }}</summary>
<form method="post" action="/manage/{{ d.id }}/save/{{ tab }}">{{ token() }}
{% for f in d.fields if f.tab == tab %}<div class="row"><label>{{ f.label }}</label>
{% if f.options is not none %}<select name="{{ f.key }}">{% for value, text in f.options %}
<option value="{{ value }}" {% if value == f.value %}selected{% endif %}>{{ text }}</option>{% endfor %}</select>
{% else %}<input name="{{ f.key }}" value="{{ f.value }}">{% endif %}</div>{% endfor %}
<p><button>Save {{ tab }}</button></p></form></details>{% endfor %}

<details><summary>Blacklisted words</summary>
{% for w in d.words %}<form method="post" action="/manage/{{ d.id }}/words" class="pill">{{ token() }}
<input type="hidden" name="remove" value="{{ w }}">{{ w }} <button class="small">×</button></form>{% endfor %}
<form method="post" action="/manage/{{ d.id }}/words" class="row">{{ token() }}<input name="add" placeholder="word"><button>Add</button></form></details>

{% for kind, note in [("whitelist", "Whitelisted items are ALWAYS scanned by automod."), ("blacklist", "Blacklisted items are NEVER scanned by automod.")] %}
<details><summary>Automod {{ kind }}</summary><p class="muted">{{ note }}</p>
{% for item in d[kind] %}<form method="post" action="/manage/{{ d.id }}/{{ kind }}" class="pill">{{ token() }}
<input type="hidden" name="type" value="{{ item.type }}"><input type="hidden" name="remove" value="{{ item.id }}">
{{ item.type }}: {{ item.name }} <button class="small">×</button></form>{% endfor %}
<form method="post" action="/manage/{{ d.id }}/{{ kind }}" class="row">{{ token() }}
<select name="type"><option>user</option><option>role</option><option>channel</option></select>
<input name="add" placeholder="ID"><button>Add</button></form></details>{% endfor %}

<details><summary>Send embed</summary><form method="post" action="/manage/{{ d.id }}/embed">{{ token() }}
<div class="row"><label>Channel</label><select name="channel">{% for id, name in d.channels %}<option value="{{ id }}">#{{ name }}</option>{% endfor %}</select></div>
<div class="row"><label>Title</label><input name="title" maxlength="256"></div>
<div class="row"><label>Description</label><textarea name="description" rows="3" cols="40" maxlength="4000"></textarea></div>
<div class="row"><label>Colour</label><input type="color" name="color" value="#2d8a4e"></div>
<div class="row"><label>Image URL</label><input name="image"></div><p><button>Send</button></p></form></details>

<details><summary>Recent mod actions</summary>{% for m in d.modlogs %}<div class="row"><span class="muted">{{ m.timestamp }}</span>
<b>{{ m.action|upper }}</b> {{ m.user }} by {{ m.moderator }}: {{ m.reason or "No reason" }}</div>{% else %}<p>None yet.</p>{% endfor %}</details>

<details><summary>Reaction roles</summary>{% for r in d.reaction_roles %}<div class="row">{{ r.emoji }} → {{ r.role }}
<span class="muted">message {{ r.message_id }}</span></div>{% else %}<p>None set.</p>{% endfor %}</details>

<details><summary>Change history</summary>{% for h in d.history %}<form method="post" action="/manage/{{ d.id }}/undo" class="row">{{ token() }}
<input type="hidden" name="id" value="{{ h.id }}"><span class="muted">{{ h.changed_at }} UTC</span><b>{{ h.user_name }}</b>
<span>{{ h.label }}: {{ h.old }} → {{ h.new }}</span><button>Undo</button></form>{% else %}<p>No changes yet.</p>{% endfor %}</details>
{% endblock %}"""

app.jinja_loader = DictLoader({
    "base": BASE, "home.html": HOME, "commands.html": COMMANDS,
    "servers.html": SERVERS, "manage.html": MANAGE,
})


def page(name, **data):
    return render_template(name, support=SUPPORT_URL, **data)


# ========== PLUMBING ==========
def run(coro):
    """Run bot and database work on the bot's own loop (Flask lives in another thread)."""
    return asyncio.run_coroutine_threadsafe(coro, app.config["bot"].loop).result(timeout=30)


def can_manage(member) -> bool:
    return member is not None and (member.id == member.guild.owner_id or member.guild_permissions.manage_guild)


async def find_access(guild_id: int, user_id: int):
    guild = app.config["bot"].get_guild(guild_id)
    if not guild:
        return None, None
    member = guild.get_member(user_id)
    if member is None:
        try:
            member = await guild.fetch_member(user_id)
        except discord.HTTPException:
            return None, None
    return (guild, member) if can_manage(member) else (None, None)


def admin_only(view):
    """Every server page goes through this: logged in AND allowed to manage that server."""
    @wraps(view)
    def wrapper(guild_id, **kwargs):
        if "user" not in session:
            return redirect("/login")
        guild, member = run(find_access(guild_id, int(session["user"]["id"])))
        if guild is None:
            abort(403)
        return view(guild, member, **kwargs)
    return wrapper


@app.before_request
def check_csrf():
    if request.method == "POST":
        sent, real = request.form.get("csrf", ""), session.get("csrf", "")
        if not real or not secrets.compare_digest(sent.encode(), real.encode()):
            abort(400, "Your page expired. Go back and reload it.")


@app.after_request
def security_headers(response):
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


# ========== SETTING STORAGE ==========
async def read_value(guild_id, key):
    """Returns the stored value, or None if nothing has been saved."""
    _, _, _, _, table, name, default = BY_KEY[key]
    db = Database()
    if table == "guild_settings":
        row = await db.fetchone("SELECT value FROM guild_settings WHERE guild_id=? AND setting=?", (guild_id, name))
        return row["value"] if row else None
    row = await db.fetchone(f"SELECT {name} AS value FROM {table} WHERE guild_id=?", (guild_id,))
    return row["value"] if row else default


async def write_value(guild_id, key, value):
    """Changes ONE setting and leaves the rest of the row alone."""
    _, _, _, _, table, name, _ = BY_KEY[key]
    db = Database()
    if table == "guild_settings":
        if value is None:
            await db.execute("DELETE FROM guild_settings WHERE guild_id=? AND setting=?", (guild_id, name))
        else:
            await db.execute(
                "INSERT INTO guild_settings (guild_id, setting, value) VALUES (?,?,?) "
                "ON CONFLICT(guild_id, setting) DO UPDATE SET value=excluded.value", (guild_id, name, value))
    else:  # table and column names come from SETTINGS above, never from the visitor
        await db.execute(
            f"INSERT INTO {table} (guild_id, {name}) VALUES (?,?) "
            f"ON CONFLICT(guild_id) DO UPDATE SET {name}=excluded.{name}", (guild_id, value))
    if key == "prefix":
        app.config["bot"]._prefix_cache.pop(guild_id, None)


async def change(guild_id, user_name, key, value) -> bool:
    old = await read_value(guild_id, key)
    default = BY_KEY[key][6]
    if value == old or (old is None and value == default):
        return False
    async with Database().transaction():
        await write_value(guild_id, key, value)
        await Database().execute(
            "INSERT INTO dashboard_history (guild_id, user_name, setting, old_value, new_value) VALUES (?,?,?,?,?)",
            (guild_id, user_name, key, old, value))
    return True


def assignable_roles(guild, member):
    """Roles the bot can give AND this admin is allowed to hand out."""
    return [r for r in guild.roles
            if not r.is_default() and not r.managed and r < guild.me.top_role
            and (member.id == guild.owner_id or r < member.top_role)]


def options_for(kind, guild, member):
    if kind == "toggle":
        return [("1", "On"), ("0", "Off")]
    if kind == "action":
        return [(a, a.title()) for a in ACTIONS]
    pools = {"channel": guild.text_channels, "voice": guild.voice_channels, "category": guild.categories}
    if kind in pools:
        return [("", "— none —")] + [(str(c.id), c.name) for c in pools[kind]]
    if kind == "role":
        return [("", "— none —")] + [(str(r.id), r.name) for r in assignable_roles(guild, member)]
    return None


def clean(field, raw, guild, member):
    """Turn form text into the value to store. Raises ValueError if it isn't allowed."""
    key, _, label, kind, table, _, _ = field
    options = options_for(kind, guild, member)
    raw = raw.strip()
    if options is not None and raw not in [value for value, _ in options]:
        raise ValueError(f"{label}: that choice isn't allowed")
    if kind == "prefix" and not (1 <= len(raw) <= 5 and " " not in raw):
        raise ValueError("Prefix must be 1-5 characters with no spaces")
    if kind == "number" and not (raw.isdecimal() and int(raw) <= 86400):
        raise ValueError(f"{label} must be a whole number from 0 to 86400")
    if len(raw) > 1000:
        raise ValueError(f"{label} is too long")
    if table == "guild_settings":
        return raw or ("0" if kind in ("role", "channel") else "")
    if kind in ("channel", "voice", "category"):
        return int(raw) if raw else None
    return int(raw) if kind in ("number", "toggle") else raw


async def load_page(guild, member):
    db, gid = Database(), guild.id
    fields = []
    for key, tab, label, kind, _, _, default in SETTINGS:
        value = await read_value(gid, key)
        value = default if value is None else value
        value = "" if value is None or (kind in ("role", "channel") and str(value) == "0") else str(value)
        fields.append(dict(key=key, tab=tab, label=label, value=value, options=options_for(kind, guild, member)))

    def name_of(target_type, target_id):
        finder = {"user": guild.get_member, "role": guild.get_role, "channel": guild.get_channel}.get(target_type)
        found = finder(target_id) if finder else None
        return found.name if found else str(target_id)

    lists = {}
    for kind in ("whitelist", "blacklist"):
        rows = await db.fetchall(f"SELECT target_id, target_type FROM automod_{kind} WHERE guild_id=?", (gid,))
        lists[kind] = [dict(id=r["target_id"], type=r["target_type"], name=name_of(r["target_type"], r["target_id"])) for r in rows]

    modlogs = await db.fetchall(
        "SELECT action, user_id, moderator_id, reason, timestamp FROM modlogs WHERE guild_id=? ORDER BY id DESC LIMIT 50", (gid,))
    for m in modlogs:
        m["user"], m["moderator"] = name_of("user", m["user_id"]), name_of("user", m["moderator_id"])

    reaction_roles = await db.fetchall(
        "SELECT e.message_id, e.emoji, e.role_id FROM reaction_role_emojis e "
        "JOIN reaction_roles r ON r.message_id = e.message_id WHERE r.guild_id=?", (gid,))
    for r in reaction_roles:
        r["role"] = name_of("role", r["role_id"])

    history = await db.fetchall("SELECT * FROM dashboard_history WHERE guild_id=? ORDER BY id DESC LIMIT 25", (gid,))
    for h in history:
        h["label"] = BY_KEY[h["setting"]][2] if h["setting"] in BY_KEY else h["setting"]
        h["old"] = "(not set)" if h["old_value"] in (None, "") else h["old_value"]
        h["new"] = "(not set)" if h["new_value"] in (None, "") else h["new_value"]

    words = await read_value(gid, "blacklist_words") or ""
    return dict(
        id=gid, name=guild.name, members=guild.member_count or 0, nick=guild.me.nick or "",
        fields=fields, words=[w for w in words.split(",") if w], modlogs=modlogs,
        reaction_roles=reaction_roles, history=history,
        channels=[(c.id, c.name) for c in guild.text_channels], **lists)


def back(guild, message="Saved."):
    flash(message)
    return redirect(url_for("manage", guild_id=guild.id))


# ========== PUBLIC PAGES ==========
@app.route("/")
def home():
    async def stats():
        bot = app.config["bot"]
        seconds = int(time.time() - bot.start_time)
        return dict(online=bot.is_ready(), servers=len(bot.guilds),
                    users=sum(g.member_count or 0 for g in bot.guilds),
                    uptime=f"{seconds // 3600}h {seconds % 3600 // 60}m")
    return page("home.html", stats=run(stats()))


@app.route("/commands")
def commands_page():
    async def collect():  # read from the bot, so this page is never out of date
        groups = {}
        for command in app.config["bot"].walk_commands():
            if not command.hidden:
                groups.setdefault(command.cog_name or "Other", []).append(
                    (command.qualified_name, command.short_doc))
        return sorted((name, sorted(items)) for name, items in groups.items())
    return page("commands.html", groups=run(collect()))


@app.route("/invite")
def invite():
    query = urlencode({"client_id": CLIENT_ID or "", "permissions": 8, "scope": "bot applications.commands"})
    return redirect(f"https://discord.com/oauth2/authorize?{query}")


@app.route("/about")
@app.route("/faq")
@app.route("/other")
def removed_pages():
    return redirect("/")


@app.route("/health")
def health():
    return "OK"


@app.route("/ping")
def ping():
    return "PONG"


# ========== LOGIN ==========
@app.route("/login")
def login():
    session["oauth_state"] = secrets.token_urlsafe(16)
    query = urlencode({"client_id": CLIENT_ID, "redirect_uri": REDIRECT_URI, "response_type": "code",
                       "scope": "identify", "state": session["oauth_state"]})
    return redirect(f"https://discord.com/oauth2/authorize?{query}")


@app.route("/callback")
def callback():
    state = session.pop("oauth_state", None)
    if not state or request.args.get("state") != state:
        return "Invalid state", 400
    try:
        token = requests.post(f"{API}/oauth2/token", timeout=15, data={
            "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET, "grant_type": "authorization_code",
            "code": request.args.get("code", ""), "redirect_uri": REDIRECT_URI})
        token.raise_for_status()
        user = requests.get(f"{API}/users/@me", timeout=15,
                            headers={"Authorization": f"Bearer {token.json()['access_token']}"})
        user.raise_for_status()
        user = user.json()
    except (requests.RequestException, KeyError, ValueError) as e:
        print(f"Dashboard login failed: {e}")
        return "Login failed, please try again.", 502
    session.clear()
    # Only identity is kept. The access token is never stored.
    session["user"] = {"id": user["id"], "username": user["username"]}
    session["csrf"] = secrets.token_urlsafe(24)
    return redirect("/dashboard")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# ========== SERVER PAGES ==========
@app.route("/dashboard")
def servers():
    if "user" not in session:
        return redirect("/login")
    user_id = int(session["user"]["id"])

    async def mine():
        return [dict(id=g.id, name=g.name) for g in app.config["bot"].guilds if can_manage(g.get_member(user_id))]
    return page("servers.html", guilds=run(mine()))


@app.route("/manage/<int:guild_id>")
@admin_only
def manage(guild, member):
    session.setdefault("csrf", secrets.token_urlsafe(24))
    return page("manage.html", d=run(load_page(guild, member)), tabs=TABS)


@app.route("/manage/<int:guild_id>/save/<tab>", methods=["POST"])
@admin_only
def save(guild, member, tab):
    form = request.form.to_dict()

    async def apply():
        changes = []  # check everything first so a bad field saves nothing
        for field in SETTINGS:
            key = field[0]
            if field[1] != tab or key not in form:
                continue
            old = await read_value(guild.id, key)
            shown = field[6] if old is None else old
            shown = "" if shown is None or (field[3] in ("role", "channel") and str(shown) == "0") else str(shown)
            if form[key].strip() != shown:  # only touch what the admin changed
                changes.append((key, clean(field, form[key], guild, member)))
        return sum([await change(guild.id, str(member), key, value) for key, value in changes])

    try:
        count = run(apply())
    except ValueError as e:
        return back(guild, str(e))
    return back(guild, f"Saved {count} change(s).")


@app.route("/manage/<int:guild_id>/undo", methods=["POST"])
@admin_only
def undo(guild, member):
    entry_id = request.form.get("id", "")

    async def apply():
        entry = await Database().fetchone(
            "SELECT * FROM dashboard_history WHERE id=? AND guild_id=?", (entry_id, guild.id))
        if not entry or entry["setting"] not in BY_KEY:
            return "That change no longer exists."
        key, value = entry["setting"], entry["old_value"]
        if BY_KEY[key][3] == "role" and value not in (None, "", "0"):
            if str(value) not in [str(r.id) for r in assignable_roles(guild, member)]:
                return "You aren't allowed to restore that role."
        await change(guild.id, str(member), key, value)
        return "Change undone."
    return back(guild, run(apply()))


@app.route("/manage/<int:guild_id>/words", methods=["POST"])
@admin_only
def words(guild, member):
    add = request.form.get("add", "").strip().lower()[:100]
    remove = request.form.get("remove", "")

    async def apply():
        current = [w.strip() for w in (await read_value(guild.id, "blacklist_words") or "").split(",") if w.strip()]
        updated = [w for w in current if w != remove]
        updated += [w.strip() for w in add.split(",") if w.strip() and w.strip() not in updated]
        await change(guild.id, str(member), "blacklist_words", ",".join(updated))
        if add:
            await change(guild.id, str(member), "blacklist", 1)
    run(apply())
    return back(guild)


@app.route("/manage/<int:guild_id>/<any(whitelist, blacklist):kind>", methods=["POST"])
@admin_only
def automod_list(guild, member, kind):
    target_type = request.form.get("type")
    add, remove = request.form.get("add", "").strip(), request.form.get("remove", "")

    async def apply():
        if remove.isdecimal():
            await Database().execute(
                f"DELETE FROM automod_{kind} WHERE guild_id=? AND target_id=? AND target_type=?",
                (guild.id, int(remove), target_type))
            return "Removed."
        finder = {"user": guild.get_member, "role": guild.get_role, "channel": guild.get_channel}.get(target_type)
        if not (finder and add.isdecimal() and finder(int(add))):
            return f"No {target_type} with that ID in this server."
        await Database().execute(
            f"INSERT OR IGNORE INTO automod_{kind} (guild_id, target_id, target_type, added_by) VALUES (?,?,?,?)",
            (guild.id, int(add), target_type, member.id))
        return "Added."
    return back(guild, run(apply()))


@app.route("/manage/<int:guild_id>/nickname", methods=["POST"])
@admin_only
def nickname(guild, member):
    nick = request.form.get("nickname", "").strip()[:32]

    async def apply():
        try:
            await guild.me.edit(nick=nick or None, reason=f"Dashboard: {member}")
            return "Nickname updated."
        except discord.HTTPException:
            return "Discord refused. Check the bot has Change Nickname permission."
    return back(guild, run(apply()))


@app.route("/manage/<int:guild_id>/embed", methods=["POST"])
@admin_only
def send_embed(guild, member):
    form = request.form.to_dict()

    async def apply():
        channel = guild.get_channel(int(form.get("channel") or 0))  # this server only
        if channel is None or not channel.permissions_for(member).send_messages:
            return "You can't send messages in that channel."
        embed = discord.Embed(title=form.get("title") or None, description=form.get("description") or None,
                              color=int(form.get("color", "#2d8a4e").lstrip("#"), 16))
        if form.get("image"):
            embed.set_image(url=form["image"])
        if not (embed.title or embed.description or form.get("image")):
            return "The embed is empty."
        await channel.send(embed=embed)
        return "Embed sent."

    try:
        return back(guild, run(apply()))
    except (ValueError, discord.HTTPException):
        return back(guild, "Couldn't send that. Check the image URL and the bot's permissions.")


def run_dashboard(bot):
    app.config["bot"] = bot
    if not os.getenv("FLASK_SECRET_KEY"):
        print("⚠️ FLASK_SECRET_KEY is not set, so logins reset on every restart")
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 10000)), debug=False)
