import time
from datetime import datetime
import asyncio
from flask import Flask, render_template_string, request, redirect
from systems.database import Database
import discord

app = Flask(__name__)

HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>WingsForMyself Control Panel</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { background: #1a1a2e; color: #eee; font-family: 'Segoe UI', sans-serif; padding: 2rem; }
        .card { background: #16213e; border-radius: 12px; padding: 1.5rem; margin: 1rem 0; }
        h1 { color: #e94560; }
        h2 { color: #0f3460; background: #e94560; display: inline-block; padding: 0.3rem 1rem; border-radius: 6px; margin-bottom: 1rem; }
        .stat { display: flex; justify-content: space-between; padding: 0.5rem 0; border-bottom: 1px solid #0f3460; }
        .stat:last-child { border-bottom: none; }
        .value { font-weight: bold; color: #e94560; }
        .guild { background: #0f3460; border-radius: 8px; padding: 1rem; margin: 0.5rem 0; }
        .guild h3 { color: #e94560; }
        .guild a { color: #e94560; text-decoration: none; font-weight: bold; }
        .refresh { color: #888; font-size: 0.8rem; }
    </style>
</head>
<body>
    <h1>WingsForMyself Control Panel</h1>
    <div class="card"><h2>Status</h2>
        <div class="stat"><span>Status</span><span class="value">{{ status }}</span></div>
        <div class="stat"><span>Uptime</span><span class="value">{{ uptime }}</span></div>
        <div class="stat"><span>Servers</span><span class="value">{{ guild_count }}</span></div>
        <div class="stat"><span>Users</span><span class="value">{{ user_count }}</span></div>
    </div>
    <div class="card"><h2>Servers</h2>
        {% for g in guilds %}
        <div class="guild"><h3>{{ g.name }}</h3><p>Members: {{ g.member_count }}</p><a href="/manage/{{ g.id }}">Manage</a></div>
        {% endfor %}
    </div>
    <meta http-equiv="refresh" content="30">
</body>
</html>
"""

MANAGE_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Manage {{ guild.name }}</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { background: #1a1a2e; color: #eee; font-family: 'Segoe UI', sans-serif; padding: 2rem; }
        .card { background: #16213e; border-radius: 12px; padding: 1.5rem; margin: 1rem 0; }
        h1 { color: #e94560; }
        h2 { color: #0f3460; background: #e94560; display: inline-block; padding: 0.3rem 1rem; border-radius: 6px; margin-bottom: 1rem; }
        a { color: #e94560; }
        button { background: #e94560; color: #fff; cursor: pointer; font-weight: bold; padding: 0.5rem 1rem; border-radius: 6px; border: none; margin: 0.3rem; }
        button:hover { background: #c73e54; }
        select, input { background: #0f3460; color: #eee; padding: 0.5rem; border-radius: 6px; border: none; margin: 0.3rem; }
        .msg { background: #e94560; padding: 0.5rem; border-radius: 6px; margin: 0.5rem 0; }
        .tab { display: inline-block; padding: 0.5rem 1rem; cursor: pointer; background: #0f3460; border-radius: 6px 6px 0 0; margin-right: 0.2rem; }
        .tab.active { background: #e94560; }
        .tab-content { display: none; background: #16213e; border-radius: 0 0 12px 12px; padding: 1rem; }
        .tab-content.active { display: block; }
        label { display: block; margin: 0.5rem 0 0.2rem; font-weight: bold; }
    </style>
    <script>
        function showTab(name) {
            document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
            document.querySelector('.tab[data-tab="'+name+'"]').classList.add('active');
            document.getElementById(name).classList.add('active');
        }
    </script>
</head>
<body>
    <a href="/">← Back</a>
    <h1>{{ guild.name }}</h1>
    {% if message %}<div class="msg">{{ message }}</div>{% endif %}

    <div class="tab active" data-tab="general" onclick="showTab('general')">General</div>
    <div class="tab" data-tab="leveling" onclick="showTab('leveling')">Leveling</div>
    <div class="tab" data-tab="voice" onclick="showTab('voice')">Voice</div>
    <div class="tab" data-tab="automod" onclick="showTab('automod')">Automod</div>
    <div class="tab" data-tab="vanity" onclick="showTab('vanity')">Vanity</div>
    <div class="tab" data-tab="embed" onclick="showTab('embed')">Embed</div>

    <div id="general" class="tab-content active">
        <form method="POST"><label>Prefix:</label><input name="prefix" value="{{ prefix }}" maxlength="5"><button name="action" value="prefix">Save</button></form>
        <form method="POST"><label>Leveling:</label><select name="leveling"><option value="on" {% if leveling=='on' %}selected{% endif %}>On</option><option value="off" {% if leveling=='off' %}selected{% endif %}>Off</option></select><button name="action" value="leveling">Save</button></form>
    </div>

    <div id="leveling" class="tab-content">
        <form method="POST"><label>XP per message:</label><input name="xp_per" value="{{ xp_per }}"><button name="action" value="xp_per">Save</button></form>
        <form method="POST"><label>Cooldown (s):</label><input name="xp_cooldown" value="{{ xp_cooldown }}"><button name="action" value="xp_cooldown">Save</button></form>
        <form method="POST"><label>Channel:</label><select name="level_channel">{% for ch in channels %}<option value="{{ ch.id }}" {% if ch.id==level_channel_id %}selected{% endif %}>{{ ch.name }}</option>{% endfor %}</select><button name="action" value="level_channel">Save</button></form>
        <form method="POST"><label>Message:</label><input name="level_message" value="{{ level_message }}"><button name="action" value="level_message">Save</button></form>
        <form method="POST"><label>DM:</label><select name="dm"><option value="on" {% if dm %}selected{% endif %}>On</option><option value="off" {% if not dm %}selected{% endif %}>Off</option></select><button name="action" value="dm">Save</button></form>
    </div>

    <div id="voice" class="tab-content">
        <form method="POST"><label>Creator:</label><select name="vc_creator">{% for ch in voice_channels %}<option value="{{ ch.id }}" {% if ch.id==vc_creator %}selected{% endif %}>{{ ch.name }}</option>{% endfor %}</select><button name="action" value="vc_creator">Save</button></form>
        <form method="POST"><label>Category:</label><select name="vc_category">{% for cat in categories %}<option value="{{ cat.id }}" {% if cat.id==vc_category %}selected{% endif %}>{{ cat.name }}</option>{% endfor %}</select><button name="action" value="vc_category">Save</button></form>
        <form method="POST"><label>Timeout (s):</label><input name="vc_timeout" value="{{ vc_timeout }}"><button name="action" value="vc_timeout">Save</button></form>
    </div>

    <div id="automod" class="tab-content">
        <form method="POST"><label>NSFW/Gore:</label><select name="nsfw"><option value="on" {% if nsfw=='on' %}selected{% endif %}>On</option><option value="off" {% if nsfw=='off' %}selected{% endif %}>Off</option></select><button name="action" value="nsfw">Save</button></form>
        <form method="POST"><label>Spam:</label><select name="spam"><option value="on" {% if spam=='on' %}selected{% endif %}>On</option><option value="off" {% if spam=='off' %}selected{% endif %}>Off</option></select><button name="action" value="spam">Save</button></form>
        <form method="POST"><label>Spam Threshold:</label><input name="spam_threshold" value="{{ spam_threshold }}"><button name="action" value="spam_threshold">Save</button></form>
        <form method="POST"><label>Spam Action:</label><select name="spam_action"><option value="delete" {% if spam_action=='delete' %}selected{% endif %}>Delete</option><option value="mute" {% if spam_action=='mute' %}selected{% endif %}>Mute</option><option value="kick" {% if spam_action=='kick' %}selected{% endif %}>Kick</option><option value="ban" {% if spam_action=='ban' %}selected{% endif %}>Ban</option></select><button name="action" value="spam_action">Save</button></form>
        <form method="POST"><label>Caps:</label><select name="caps"><option value="on" {% if caps=='on' %}selected{% endif %}>On</option><option value="off" {% if caps=='off' %}selected{% endif %}>Off</option></select><button name="action" value="caps">Save</button></form>
        <form method="POST"><label>Links:</label><select name="links"><option value="on" {% if links=='on' %}selected{% endif %}>On</option><option value="off" {% if links=='off' %}selected{% endif %}>Off</option></select><button name="action" value="links">Save</button></form>
        <form method="POST"><label>Invites:</label><select name="invites"><option value="on" {% if invites=='on' %}selected{% endif %}>On</option><option value="off" {% if invites=='off' %}selected{% endif %}>Off</option></select><button name="action" value="invites">Save</button></form>
        <form method="POST"><label>Blacklist:</label><select name="blacklist"><option value="on" {% if blacklist=='on' %}selected{% endif %}>On</option><option value="off" {% if blacklist=='off' %}selected{% endif %}>Off</option></select><button name="action" value="blacklist">Save</button></form>
    </div>

    <div id="vanity" class="tab-content">
        <form method="POST"><label>Enabled:</label><select name="vanity_enabled"><option value="on" {% if vanity_enabled=='on' %}selected{% endif %}>On</option><option value="off" {% if vanity_enabled=='off' %}selected{% endif %}>Off</option></select><button name="action" value="vanity_enabled">Save</button></form>
        <form method="POST"><label>Code:</label><input name="vanity_code" value="{{ vanity_code }}"><button name="action" value="vanity_code">Save</button></form>
        <form method="POST"><label>Role:</label><select name="vanity_role">{% for r in roles %}<option value="{{ r.id }}" {% if r.id==vanity_role_id %}selected{% endif %}>{{ r.name }}</option>{% endfor %}</select><button name="action" value="vanity_role">Save</button></form>
        <form method="POST"><label>Log Channel:</label><select name="vanity_channel">{% for ch in channels %}<option value="{{ ch.id }}" {% if ch.id==vanity_channel_id %}selected{% endif %}>{{ ch.name }}</option>{% endfor %}</select><button name="action" value="vanity_channel">Save</button></form>
        <form method="POST"><label>Strict Mode:</label><select name="vanity_strict"><option value="on" {% if vanity_strict=='on' %}selected{% endif %}>On</option><option value="off" {% if vanity_strict=='off' %}selected{% endif %}>Off</option></select><button name="action" value="vanity_strict">Save</button></form>
    </div>

    <div id="embed" class="tab-content">
        <form method="POST"><label>Title:</label><input name="embed_title"><label>Description:</label><input name="embed_desc"><label>Color:</label><input name="embed_color" value="#e94560"><label>Image:</label><input name="embed_image"><label>Channel:</label><select name="embed_channel">{% for ch in channels %}<option value="{{ ch.id }}">{{ ch.name }}</option>{% endfor %}</select><button name="action" value="send_embed">Send</button></form>
    </div>
</body>
</html>
"""

@app.route('/')
def index():
    bot = app.config['bot']
    now = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')
    status = "Online" if bot.is_ready() else "Offline"
    uptime_seconds = int(time.time() - bot.start_time) if hasattr(bot, 'start_time') else 0
    uptime = f"{uptime_seconds // 3600}h {(uptime_seconds % 3600) // 60}m"
    guilds = []
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    for guild in bot.guilds:
        db = Database()
        config = loop.run_until_complete(db.fetch("SELECT prefix FROM guild_config WHERE guild_id=?", (guild.id,)))
        loop.run_until_complete(db.close())
        guilds.append({"id": guild.id, "name": guild.name, "member_count": guild.member_count})
    loop.close()
    return render_template_string(HTML, status=status, uptime=uptime, guild_count=len(bot.guilds), user_count=sum(g.member_count for g in bot.guilds), guilds=guilds)

@app.route('/manage/<int:guild_id>', methods=['GET', 'POST'])
def manage(guild_id):
    bot = app.config['bot']
    guild = bot.get_guild(guild_id)
    if not guild: return redirect('/')
    message = ""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    db = Database()

    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'prefix':
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO guild_config (guild_id,prefix) VALUES (?,?)", (guild_id, request.form.get('prefix', ',,'))))
            message = "Prefix updated."
        elif action == 'leveling':
            state = 1 if request.form.get('leveling') == 'on' else 0
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO level_config (guild_id,enabled) VALUES (?,?)", (guild_id, state)))
            message = "Leveling toggled."
        elif action == 'xp_per':
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO level_config (guild_id,xp_per_message) VALUES (?,?)", (guild_id, int(request.form.get('xp_per', 15)))))
            message = "XP updated."
        elif action == 'xp_cooldown':
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO level_config (guild_id,xp_cooldown) VALUES (?,?)", (guild_id, int(request.form.get('xp_cooldown', 60)))))
            message = "Cooldown updated."
        elif action == 'level_channel':
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO level_config (guild_id,level_up_channel) VALUES (?,?)", (guild_id, int(request.form.get('level_channel', 0)))))
            message = "Channel updated."
        elif action == 'level_message':
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO level_config (guild_id,level_up_message) VALUES (?,?)", (guild_id, request.form.get('level_message', ''))))
            message = "Message updated."
        elif action == 'dm':
            state = 1 if request.form.get('dm') == 'on' else 0
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO level_config (guild_id,dm_on_level) VALUES (?,?)", (guild_id, state)))
            message = "DM updated."
        elif action == 'vc_creator':
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO vc_config (guild_id,creator_channel_id) VALUES (?,?)", (guild_id, int(request.form.get('vc_creator', 0)))))
            message = "VC creator updated."
        elif action == 'vc_category':
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO vc_config (guild_id,category_id) VALUES (?,?)", (guild_id, int(request.form.get('vc_category', 0)))))
            message = "VC category updated."
        elif action == 'vc_timeout':
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO vc_config (guild_id,inactive_timeout) VALUES (?,?)", (guild_id, int(request.form.get('vc_timeout', 300)))))
            message = "VC timeout updated."
        elif action == 'nsfw':
            state = 1 if request.form.get('nsfw') == 'on' else 0
            loop.run_until_complete(db.execute("UPDATE guild_config SET automod_nsfw=? WHERE guild_id=?", (state, guild_id)))
            message = "NSFW toggled."
        elif action == 'spam':
            state = 1 if request.form.get('spam') == 'on' else 0
            loop.run_until_complete(db.execute("UPDATE guild_config SET automod_spam=? WHERE guild_id=?", (state, guild_id)))
            message = "Spam toggled."
        elif action == 'spam_threshold':
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, "spam_threshold", request.form.get('spam_threshold', '5'))))
            message = "Spam threshold updated."
        elif action == 'spam_action':
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, "spam_action", request.form.get('spam_action', 'delete'))))
            message = "Spam action updated."
        elif action == 'caps':
            state = 1 if request.form.get('caps') == 'on' else 0
            loop.run_until_complete(db.execute("UPDATE guild_config SET automod_caps=? WHERE guild_id=?", (state, guild_id)))
            message = "Caps toggled."
        elif action == 'links':
            state = 1 if request.form.get('links') == 'on' else 0
            loop.run_until_complete(db.execute("UPDATE guild_config SET automod_links=? WHERE guild_id=?", (state, guild_id)))
            message = "Links toggled."
        elif action == 'invites':
            state = 1 if request.form.get('invites') == 'on' else 0
            loop.run_until_complete(db.execute("UPDATE guild_config SET automod_invites=? WHERE guild_id=?", (state, guild_id)))
            message = "Invites toggled."
        elif action == 'blacklist':
            state = 1 if request.form.get('blacklist') == 'on' else 0
            loop.run_until_complete(db.execute("UPDATE guild_config SET automod_blacklist=? WHERE guild_id=?", (state, guild_id)))
            message = "Blacklist toggled."
        elif action == 'vanity_enabled':
            state = 1 if request.form.get('vanity_enabled') == 'on' else 0
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, "vanity_enabled", str(state))))
            message = "Vanity toggled."
        elif action == 'vanity_code':
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, "vanity_code", request.form.get('vanity_code', ''))))
            message = "Vanity code updated."
        elif action == 'vanity_role':
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, "vanity_role", request.form.get('vanity_role', '0'))))
            message = "Vanity role updated."
        elif action == 'vanity_channel':
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, "vanity_channel", request.form.get('vanity_channel', '0'))))
            message = "Vanity channel updated."
        elif action == 'vanity_strict':
            state = 1 if request.form.get('vanity_strict') == 'on' else 0
            loop.run_until_complete(db.execute("INSERT OR REPLACE INTO guild_settings (guild_id,setting,value) VALUES (?,?,?)", (guild_id, "vanity_strict", str(state))))
            message = "Vanity strict updated."
        elif action == 'send_embed':
            embed = discord.Embed(title=request.form.get('embed_title') or None, description=request.form.get('embed_desc') or None, color=int(request.form.get('embed_color', '#e94560').lstrip('#'), 16))
            if request.form.get('embed_image'): embed.set_image(url=request.form.get('embed_image'))
            channel = bot.get_channel(int(request.form.get('embed_channel', 0)))
            if channel: asyncio.run_coroutine_threadsafe(channel.send(embed=embed), bot.loop)
            message = "Embed sent."

    # Fetch all data
    config = loop.run_until_complete(db.fetch("SELECT * FROM guild_config WHERE guild_id=?", (guild_id,)))
    level_config = loop.run_until_complete(db.fetch("SELECT * FROM level_config WHERE guild_id=?", (guild_id,)))
    vc_config = loop.run_until_complete(db.fetch("SELECT * FROM vc_config WHERE guild_id=?", (guild_id,)))
    vanity_enabled = loop.run_until_complete(db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_enabled'", (guild_id,)))
    vanity_code = loop.run_until_complete(db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_code'", (guild_id,)))
    vanity_role = loop.run_until_complete(db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_role'", (guild_id,)))
    vanity_channel = loop.run_until_complete(db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_channel'", (guild_id,)))
    vanity_strict = loop.run_until_complete(db.fetch("SELECT value FROM guild_settings WHERE guild_id=? AND setting='vanity_strict'", (guild_id,)))
    loop.run_until_complete(db.close())
    loop.close()

    channels = [{"id": ch.id, "name": ch.name} for ch in guild.text_channels]
    voice_channels = [{"id": ch.id, "name": ch.name} for ch in guild.voice_channels]
    categories_list = [{"id": cat.id, "name": cat.name} for cat in guild.categories]
    roles_list = [{"id": r.id, "name": r.name} for r in guild.roles if not r.managed and r.name != "@everyone"]

    return render_template_string(MANAGE_HTML,
        guild={"id": guild_id, "name": guild.name},
        prefix=config['prefix'] if config else ",,",
        leveling="on" if (level_config and level_config['enabled']) else "off",
        xp_per=level_config['xp_per_message'] if level_config else 15,
        xp_cooldown=level_config['xp_cooldown'] if level_config else 60,
        level_channel_id=level_config['level_up_channel'] if level_config else 0,
        level_message=level_config['level_up_message'] if level_config else '',
        dm=level_config['dm_on_level'] if level_config else False,
        vc_creator=vc_config['creator_channel_id'] if vc_config else 0,
        vc_category=vc_config['category_id'] if vc_config else 0,
        vc_timeout=vc_config['inactive_timeout'] if vc_config else 300,
        nsfw="on" if (config and config['automod_nsfw']) else "off",
        spam="on" if (config and config['automod_spam']) else "off",
        spam_threshold=5,
        spam_action="delete",
        caps="on" if (config and config['automod_caps']) else "off",
        links="on" if (config and config['automod_links']) else "off",
        invites="on" if (config and config['automod_invites']) else "off",
        blacklist="on" if (config and config['automod_blacklist']) else "off",
        vanity_enabled="on" if (vanity_enabled and vanity_enabled['value']=='1') else "off",
        vanity_code=vanity_code['value'] if vanity_code else "",
        vanity_role_id=int(vanity_role['value']) if vanity_role else 0,
        vanity_channel_id=int(vanity_channel['value']) if vanity_channel else 0,
        vanity_strict="on" if (vanity_strict and vanity_strict['value']=='1') else "off",
        channels=channels,
        voice_channels=voice_channels,
        categories=categories_list,
        roles=roles_list,
        message=message
    )

def run_dashboard(bot):
    app.config['bot'] = bot
    app.run(host='0.0.0.0', port=10000, debug=False)