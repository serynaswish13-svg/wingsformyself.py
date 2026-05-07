import os
import time
from datetime import datetime
from flask import Flask, render_template_string
from systems.database import Database

app = Flask(__name__)

HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>WingsForMyself Dashboard</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { background: #1a1a2e; color: #eee; font-family: 'Segoe UI', sans-serif; padding: 2rem; }
        .card { background: #16213e; border-radius: 12px; padding: 1.5rem; margin: 1rem 0; }
        h1 { color: #e94560; }
        h2 { color: #0f3460; background: #e94560; display: inline-block; padding: 0.3rem 1rem; border-radius: 6px; }
        .stat { display: flex; justify-content: space-between; padding: 0.5rem 0; border-bottom: 1px solid #0f3460; }
        .stat:last-child { border-bottom: none; }
        .value { font-weight: bold; color: #e94560; }
        .guild { background: #0f3460; border-radius: 8px; padding: 1rem; margin: 0.5rem 0; }
        .guild h3 { color: #e94560; }
        .guild p { margin: 0.3rem 0; }
        .refresh { color: #888; font-size: 0.8rem; }
    </style>
</head>
<body>
    <h1>WingsForMyself Dashboard</h1>
    <p class="refresh">Auto-refreshes every 30 seconds</p>

    <div class="card">
        <h2>Bot Status</h2>
        <div class="stat"><span>Status</span><span class="value">{{ status }}</span></div>
        <div class="stat"><span>Uptime</span><span class="value">{{ uptime }}</span></div>
        <div class="stat"><span>Servers</span><span class="value">{{ guild_count }}</span></div>
        <div class="stat"><span>Users</span><span class="value">{{ user_count }}</span></div>
        <div class="stat"><span>Commands</span><span class="value">{{ command_count }}</span></div>
        <div class="stat"><span>Latency</span><span class="value">{{ latency }}ms</span></div>
    </div>

    <div class="card">
        <h2>Servers ({{ guild_count }})</h2>
        {% for guild in guilds %}
        <div class="guild">
            <h3>{{ guild.name }}</h3>
            <p>Members: {{ guild.member_count }}</p>
            <p>Prefix: {{ guild.prefix }}</p>
            <p>Leveling: {{ guild.leveling }}</p>
        </div>
        {% endfor %}
    </div>

    <p class="refresh">WingsForMyself Bot Dashboard — {{ now }}</p>
    <meta http-equiv="refresh" content="30">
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
    latency = round(bot.latency * 1000) if bot.is_ready() else 0
    
    guilds = []
    commands_count = len(bot.commands)
    
    import asyncio
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    
    for guild in bot.guilds:
        db = Database()
        config = loop.run_until_complete(db.fetch("SELECT prefix FROM guild_config WHERE guild_id=?", (guild.id,)))
        level_config = loop.run_until_complete(db.fetch("SELECT enabled FROM level_config WHERE guild_id=?", (guild.id,)))
        loop.run_until_complete(db.close())
        
        guilds.append({
            "name": guild.name,
            "member_count": guild.member_count,
            "prefix": config['prefix'] if config else ",,",
            "leveling": "On" if (level_config and level_config['enabled']) else "Off"
        })
    
    loop.close()
    
    total_users = sum(g.member_count for g in bot.guilds)
    
    return render_template_string(HTML,
        status=status,
        uptime=uptime,
        guild_count=len(bot.guilds),
        user_count=total_users,
        command_count=commands_count,
        latency=latency,
        guilds=guilds,
        now=now
    )

def run_dashboard(bot):
    app.config['bot'] = bot
    app.run(host='0.0.0.0', port=5000, debug=False)