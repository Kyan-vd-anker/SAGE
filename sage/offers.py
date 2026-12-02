"""Proactive offers: Sage notices what you are working on and offers help, rarely, and only acts after you accept.

Rules (built in, or added by a module with api.offer_rule) return candidates. tick() lets at most one through the limiter,
so the whole feature is a few offers a day. SAGE_OFFERS=0 switches it off."""
from datetime import datetime, timedelta

from . import config, db

SNOOZE_DAYS = 3          # after a decline, that kind of offer stays quiet this long
MUTE_AFTER = 3           # this many declines in a row (no accept between) mutes a kind


def _when(text):
    value = datetime.fromisoformat(text)
    return value if value.tzinfo else value.astimezone()


def in_quiet_hours(now):
    try:
        start, end = (int(x) for x in config.OFFERS_QUIET.split('-'))
    except ValueError:
        return False
    return (start <= now.hour < end) if start < end else (now.hour >= start or now.hour < end)


def allowed(kind, key, now):
    """The limiter: True when an offer of this kind and key may go out now."""
    if db.rows('SELECT 1 FROM offers WHERE key=? LIMIT 1', (key,)):
        return False
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    recent = db.rows('SELECT created_at FROM offers ORDER BY id DESC LIMIT 200')
    if sum(_when(r['created_at']) >= midnight for r in recent) >= config.OFFERS_PER_DAY:
        return False
    answered = db.rows("SELECT status,answered_at FROM offers WHERE kind=? AND status!='pending' ORDER BY id DESC LIMIT ?", (kind, MUTE_AFTER))
    if answered and answered[0]['status'] == 'declined':
        if _when(answered[0]['answered_at']) > now - timedelta(days=SNOOZE_DAYS):
            return False
        if len(answered) == MUTE_AFTER and all(r['status'] == 'declined' for r in answered):
            return False
    return True
