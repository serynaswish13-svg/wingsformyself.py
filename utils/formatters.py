import humanfriendly
from datetime import datetime, timedelta
import re

def parse_duration(duration_str):
    """Parse '10m', '2h', '1d' into seconds. Returns None if invalid."""
    if not duration_str:
        return None
    try:
        return humanfriendly.parse_timespan(duration_str)
    except:
        return None

def format_duration(seconds):
    """Format seconds into readable string."""
    if seconds is None:
        return "Permanent"
    return humanfriendly.format_timespan(seconds)

def format_date(dt):
    """Format datetime to Discord timestamp."""
    if not dt:
        return "Unknown"
    return f"<t:{int(dt.timestamp())}:F>"

def format_date_relative(dt):
    """Format datetime to relative Discord timestamp."""
    if not dt:
        return "Unknown"
    return f"<t:{int(dt.timestamp())}:R>"

def truncate(text, length=1000):
    """Truncate text to specified length."""
    if len(text) <= length:
        return text
    return text[:length-3] + "..."

def clean_content(content):
    """Remove mentions from content for safe display."""
    return content.replace("@", "@\u200b")

def sanitize_channel_name(name):
    """Sanitize a string to be a valid channel name."""
    return re.sub(r'[^a-z0-9\-]', '', name.lower().replace(' ', '-'))[:100]

def parse_time(time_str):
    """Parse time string like '10m', '2h', '1d' etc. Returns timedelta or None."""
    units = {'s': 'seconds', 'm': 'minutes', 'h': 'hours', 'd': 'days', 'w': 'weeks'}
    match = re.match(r'(\d+)([smhdw])', time_str.lower())
    if match:
        amount = int(match.group(1))
        unit = units[match.group(2)]
        return timedelta(**{unit: amount})
    return None

def paginate_list(items, per_page=10):
    """Split a list into pages."""
    return [items[i:i+per_page] for i in range(0, len(items), per_page)]