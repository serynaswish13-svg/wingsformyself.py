import humanfriendly


def parse_duration(text):
    """Seconds from text such as 10m or 2h, or None if it isn't a duration."""
    if not text:
        return None
    try:
        return humanfriendly.parse_timespan(text)
    except humanfriendly.InvalidTimespan:
        return None
