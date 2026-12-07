"""Daily ideas: Sage proposes one small plugin and a short list of big ideas through Telegram, learns from your answers,
and does not repeat itself. Approve on a plugin builds and enables it; approve on a big idea only saves it for you."""
import os
from datetime import datetime, timedelta, timezone

from . import db, recall

ENABLED = os.getenv('SAGE_IDEAS', '1').strip().lower() not in ('0', 'false', 'no', 'off')
BLOCK_DAYS = {'declined': 30, 'failed': 30, 'ignored': 14}      # how long a topic stays away after that outcome
OPEN = ('pending', 'approved', 'built')                           # these never repeat
SIMILAR = 0.6                                                     # share of significant words that makes two titles "the same idea"


def _now():
    return datetime.now(timezone.utc)


def _when(stamp):
    value = datetime.fromisoformat(stamp)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def add(kind, title, why, topic, plugin_name=''):
    return db.execute('INSERT INTO ideas(kind,title,why,topic,plugin_name,status,created_at) VALUES(?,?,?,?,?,?,?)',
                      (kind, title[:200], why[:600], topic[:80].strip().lower(), plugin_name, 'pending', db.now()))


def set_status(idea_id, status):
    db.execute('UPDATE ideas SET status=?,answered_at=? WHERE id=?', (status, db.now(), idea_id))


def expire_pending():
    """An idea nobody answered within a day counts as ignored."""
    cutoff = (_now() - timedelta(hours=24)).isoformat(timespec='seconds')
    db.execute("UPDATE ideas SET status='ignored',answered_at=? WHERE status='pending' AND created_at<?", (db.now(), cutoff))


def _similar(a, b):
    words_a, words_b = recall._words(a), recall._words(b)
    return bool(words_a and words_b) and len(words_a & words_b) / min(len(words_a), len(words_b)) >= SIMILAR


def is_blocked(title, topic):
    """True when an idea on this topic, or with a title like this one, was proposed recently enough to stay quiet about."""
    topic = topic.strip().lower()
    for row in db.rows('SELECT title,topic,status,created_at,answered_at FROM ideas'):
        if row['status'] in OPEN:
            window = None
        elif row['status'] in BLOCK_DAYS:
            window = timedelta(days=BLOCK_DAYS[row['status']])
            if _when(row['answered_at'] or row['created_at']) < _now() - window:
                continue
        else:
            continue
        if (topic and topic == row['topic']) or _similar(title, row['title']):
            return True
    return False


def taste():
    """Titles you liked (approved or built) and disliked (declined), newest first, ten each."""
    def titles(statuses):
        marks = ','.join('?' for _ in statuses)
        return [r['title'] for r in db.rows(f'SELECT title FROM ideas WHERE status IN ({marks}) ORDER BY id DESC LIMIT 10', statuses)]
    return {'liked': titles(('approved', 'built')), 'disliked': titles(('declined',))}
