"""Daily ideas: Sage proposes one small plugin and a short list of big ideas through Telegram, learns from your answers,
and does not repeat itself. Approve on a plugin builds and enables it; approve on a big idea only saves it for you."""
import json
import threading
import os
from datetime import datetime, timedelta, timezone

from . import db, llm, recall

ENABLED = os.getenv('SAGE_IDEAS', '1').strip().lower() not in ('0', 'false', 'no', 'off')
BLOCK_DAYS = {'declined': 30, 'failed': 30, 'ignored': 14}      # how long a topic stays away after that outcome
OPEN = ('pending', 'approved', 'built')                           # these never repeat
MAX_BIG = 3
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


def gather_evidence():
    """What Sage can see of gaps: your recent chat messages, saved plugin requests and the tools it already has."""
    from . import tools
    since = (_now() - timedelta(days=14)).isoformat(timespec='seconds')
    return {
        'messages': [r['content'][:300] for r in db.rows("SELECT content FROM messages WHERE role='user' AND created_at>=? ORDER BY id DESC LIMIT 80", (since,))],
        'requests': db.rows("SELECT capability,reason FROM plugin_requests WHERE status='proposed' ORDER BY id DESC LIMIT 20"),
        'tools': sorted({d['function']['name'] for d in tools.definitions()}),
    }


def parse(reply):
    """The model's reply as {'small': dict | None, 'big': [dict, ...]}. Anything unusable gives the empty result."""
    empty = {'small': None, 'big': []}
    text = str(reply or '')
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end <= start:
        return empty
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return empty
    if not isinstance(data, dict):
        return empty
    small = data.get('small')
    keys = ('name', 'purpose', 'why', 'topic')
    small = {k: str(small[k]).strip() for k in keys} if isinstance(small, dict) and all(str(small.get(k, '')).strip() for k in keys) else None
    big = [{k: str(b.get(k, '')).strip() for k in ('title', 'why', 'topic')}
           for b in (data.get('big') if isinstance(data.get('big'), list) else []) if isinstance(b, dict) and str(b.get('title', '')).strip()]
    return {'small': small, 'big': big[:MAX_BIG]}


PROMPT = """You help a maker's home AI assistant (Sage) decide what to add next. Reply with one JSON object and nothing else:
{"small": {"name": "snake_case_name", "purpose": "what it does", "why": "the evidence", "topic": "one or two word tag"} or null,
 "big": [{"title": "...", "why": "...", "topic": "tag"}]}
small: ONE tiny plugin (a single Python file, standard library only, no network, no shell) that fixes something the user asked for and Sage could not do. Use null when the evidence shows no real gap. Never invent a need.
big: up to 3 larger features or projects the USER would build themselves, based on what they work on and like.
Lean towards what the user liked. Never propose anything similar to what they disliked, to the existing tools, or to a recent idea."""


def run_daily():
    """The daily job. Returns how many Telegram messages were sent (0 to 2)."""
    from . import telegram
    if not ENABLED or not telegram.can_notify_ideas():
        return 0
    expire_pending()
    evidence = gather_evidence()
    try:
        reply = llm.chat([{'role': 'system', 'content': PROMPT},
                          {'role': 'user', 'content': json.dumps({'evidence': evidence, 'taste': taste()}, ensure_ascii=False)}],
                         max_tokens=1200, background=True, timeout=300)
    except Exception:
        return 0
    found = parse(reply)
    small = found['small'] if (evidence['messages'] or evidence['requests']) else None
    if small and is_blocked(small['name'].replace('_', ' '), small['topic']):
        small = None
    big = [b for b in found['big'] if not is_blocked(b['title'], b['topic'])]
    sent = 0
    if small:
        idea = add('plugin', small['name'].replace('_', ' '), small['purpose'] + ' | ' + small['why'], small['topic'], small['name'])
        text = (f"Plugin idea: {small['name']}\n{small['purpose']}\nWhy: {small['why']}\n\n"
                "Approve and I will build it and switch it on. It will still ask before each run.")
        sent += _deliver(text, [(idea, '')], [idea])
    if big:
        ids = [add('big', b['title'], b['why'], b['topic']) for b in big]
        lines = [f"{n}. {b['title']}: {b['why']}" for n, b in enumerate(big, 1)]
        sent += _deliver('Big ideas for you to build:\n' + '\n'.join(lines), [(i, str(n)) for n, i in enumerate(ids, 1)], ids)
    return sent


def _deliver(text, buttons, ids):
    """Send one message; if it cannot go out, forget those ideas so tomorrow does not think they were seen."""
    from . import telegram
    if telegram.notify_ideas(text, buttons):
        return 1
    db.execute('DELETE FROM ideas WHERE id IN (%s)' % ','.join('?' for _ in ids), tuple(ids))
    return 0


_lock = threading.Lock()
_builds = []


def _answer(idea_id, status):
    """Only the first answer to a pending idea counts."""
    with _lock:
        rows = db.rows('SELECT * FROM ideas WHERE id=?', (int(idea_id),))
        if not rows:
            raise ValueError('No such idea')
        if rows[0]['status'] != 'pending':
            raise ValueError(f"That idea was already {rows[0]['status']}")
        set_status(rows[0]['id'], status)
        return rows[0]


def approve(idea_id):
    """A big idea is saved for you. A plugin is built and enabled in the background; Telegram hears how it went."""
    row = _answer(idea_id, 'approved')
    if row['kind'] == 'big':
        return 'Saved. It is on your list on the Planner page.'
    thread = threading.Thread(target=_build, args=(row,), name='sage-ideas-build', daemon=True)
    _builds.append(thread)
    thread.start()
    return f"Building {row['plugin_name']} now. I will tell you when it is ready."


def decline(idea_id):
    _answer(idea_id, 'declined')
    return 'Okay. I will not suggest that kind of thing for a while.'


def _build(row):
    from . import telegram, tools
    try:
        tools._create_plugin({'name': row['plugin_name'], 'purpose': row['why']})
    except Exception as exc:
        set_status(row['id'], 'failed')
        telegram.notify_text(f"I could not build {row['plugin_name']}: {str(exc)[:300]}")
        return
    set_status(row['id'], 'built')
    telegram.notify_text(f"Built and enabled {row['plugin_name']}. It will still ask before each run.")


def wait_for_builds():
    for thread in list(_builds):
        thread.join(30)


def approved_big():
    return db.rows("SELECT id,title,why,topic,answered_at FROM ideas WHERE kind='big' AND status='approved' ORDER BY id DESC LIMIT 50")


def taste():
    """Titles you liked (approved or built) and disliked (declined), newest first, ten each."""
    def titles(statuses):
        marks = ','.join('?' for _ in statuses)
        return [r['title'] for r in db.rows(f'SELECT title FROM ideas WHERE status IN ({marks}) ORDER BY id DESC LIMIT 10', statuses)]
    return {'liked': titles(('approved', 'built')), 'disliked': titles(('declined',))}
