"""Nudges: short, unprompted heads-ups ("the print finished", "your 2pm is in 10 minutes").
Unlike offers.py they ask nothing and start no work: they are one event for the dashboard orb (bubble, and spoken if read-aloud is on).
Capped per day, silent in quiet hours and while eyes quiet mode is on. SAGE_NUDGES=0 switches them off."""
import os
import re
import time
from datetime import datetime, timedelta, timezone

from . import config, db, events, offers, parts, reminders

ENABLED = os.getenv('SAGE_NUDGES', '1').strip().lower() not in ('0', 'false', 'no', 'off')
PER_DAY = max(0, int(os.getenv('SAGE_NUDGES_PER_DAY', '6')))
BENCH_HOURS = 3          # at the bench this long without leaving: suggest a break

_sent = {}               # key -> time sent. shortcut: in memory, so a restart may repeat one nudge; upgrade by storing keys in the db
_bench_since = None
_bench_gone = None


def _quiet(now):
    if offers.in_quiet_hours(now):
        return True
    try:
        from . import eyes
        return eyes.is_quiet()
    except Exception:
        return False


def print_finished(now):
    since = (now - timedelta(minutes=20)).astimezone(timezone.utc).isoformat(timespec='seconds')
    for row in db.rows("SELECT id,content FROM memories WHERE source='event: printer' AND created_at>=? ORDER BY id DESC LIMIT 5", (since,)):
        text = row['content']
        if re.search(r'(?i)\b(finished|complete[d]?|done)\b', text) and 'fail' not in text.lower():
            return [(f"print:{row['id']}", 'The print just finished.')]
    return []


def event_soon(now):
    try:
        from . import outlook
        items = outlook.events_between(now, now + timedelta(minutes=15))
    except Exception:
        return []        # not connected or offline: no nudge
    found = []
    for item in items:
        if item.get('cancelled') or item.get('is_all_day'):
            continue
        start = datetime.fromisoformat(item['start'])
        minutes = round((start - now).total_seconds() / 60)
        if 0 < minutes <= 12:
            found.append((f"event:{item['id'] or item['subject']}:{item['start']}", f"{item['subject']} starts in {minutes} minutes."))
    return found[:1]


def long_session(now):
    """Eyes has seen you continuously for BENCH_HOURS. A break of ten minutes or more resets it."""
    global _bench_since, _bench_gone
    try:
        from . import eyes
        here = eyes.presence() == 'owner'
    except Exception:
        return []
    t = time.time()
    if here:
        _bench_gone = None
        _bench_since = _bench_since or t
    elif _bench_since:
        _bench_gone = _bench_gone or t
        if t - _bench_gone > 600:
            _bench_since = _bench_gone = None
    hours = int((t - _bench_since) // 3600) if _bench_since else 0
    if hours >= BENCH_HOURS:
        return [(f'bench:{now.date()}:{hours}', f"You've been at the bench {hours} hours. Time to stretch and drink something.")]
    return []


def low_stock(now):
    """One part at or under its reorder level. The key holds the quantity, so it speaks again only when the count changes."""
    return [(f"low:{r['id']}:{r['quantity']:g}", f"You're {'out of' if r['quantity'] <= 0 else 'low on'} {r['name']}: {r['quantity']:g} {r['unit']} left.")
            for r in parts.low_stock()[:1]]


RULES = [print_finished, event_soon, long_session, low_stock]


def tick(now=None):
    """Called every minute by the scheduler. Publishes at most one nudge; returns how many."""
    now = now or reminders.local_now()
    if not ENABLED or _quiet(now):
        return 0
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    if sum(t >= midnight for t in _sent.values()) >= PER_DAY:
        return 0
    for rule in RULES:
        try:
            found = rule(now)
        except Exception:
            continue
        for key, text in found:
            if key in _sent:
                continue
            _sent[key] = time.time()
            events.publish('nudge', text, '', 'info', {'speak': True})
            return 1
    return 0
