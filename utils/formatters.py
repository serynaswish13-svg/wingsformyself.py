import humanfriendly
from datetime import timedelta
import re

def parse_duration(duration_str):
    if not duration_str:
        return None
    try:
        return humanfriendly.parse_timespan(duration_str)
    except:
        return None

def format_duration(seconds):
    if seconds is None:
        return "Permanent"
    return humanfriendly.format_timespan(seconds)

def format_date(dt):
    if not dt:
        return "Unknown"
    return f"<t:{int(dt.timestamp())}:F>"

def parse_time(time_str):
    units = {'s': 'seconds', 'm': 'minutes', 'h': 'hours', 'd': 'days', 'w': 'weeks'}
    match = re.match(r'(\d+)([smhdw])', time_str.lower())
    if match:
        return timedelta(**{units[match.group(2)]: int(match.group(1))})
    return None

def paginate_list(items, per_page=10):
    return [items[i:i+per_page] for i in range(0, len(items), per_page)]