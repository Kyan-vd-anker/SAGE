"""Proactive offers: Sage notices what you are working on and offers help, rarely, and only acts after you accept.

Rules (built in, or added by a module with api.offer_rule) return candidates. tick() lets at most one through the limiter,
so the whole feature is a few offers a day. SAGE_OFFERS=0 switches it off."""
import re
import threading
from datetime import datetime, timedelta, timezone

from . import config, db, events, llm, modules, planner, reminders, telegram

SNOOZE_DAYS = 3          # after a decline, that kind of offer stays quiet this long
COOLDOWN_DAYS = 2        # one offer of a kind, answered or ignored, keeps that kind quiet this long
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
    last = db.rows('SELECT created_at FROM offers WHERE kind=? ORDER BY id DESC LIMIT 1', (kind,))
    if last and _when(last[0]['created_at']) > now - timedelta(days=COOLDOWN_DAYS):
        return False
    answered = db.rows("SELECT status,answered_at FROM offers WHERE kind=? AND status!='pending' ORDER BY id DESC LIMIT ?", (kind, MUTE_AFTER))
    if answered and answered[0]['status'] == 'declined':
        if _when(answered[0]['answered_at']) > now - timedelta(days=SNOOZE_DAYS):
            return False
        if len(answered) == MUTE_AFTER and all(r['status'] == 'declined' for r in answered):
            return False
    return True


# ------------------------------------------------------------------ rules: each returns candidates {kind,key,text,action,important}

_PART = re.compile(r'\b(bracket|mount|housing|enclosure|case|holder|adapter)\b', re.I)


def _events(source, since):
    return db.rows('SELECT id,content,created_at FROM memories WHERE source=? AND created_at>=? ORDER BY id DESC',
                   (source, since.astimezone(timezone.utc).isoformat(timespec='seconds')))


_STAMP = re.compile(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}): ')
_COMMITS = re.compile(r'^(?:\d{4}-\d{2}-\d{2} \d{2}:\d{2}: )?(\d+) commits in')


def commits_without_tests(now):
    """Four or more commits in the last day and none of their subjects mention tests. A burst memory ("12 commits in ...") counts as 12,
    and the commit's own date (the start of the memory text) is used, since the memory is only written when the repo is next polled.
    shortcut: Sage records no test runs, only commit subjects, so "no tests" means no subject says so; upgrade when test runs are logged."""
    since = now - timedelta(hours=24)
    count, mentions_tests = 0, False
    for row in db.rows("SELECT content,created_at FROM memories WHERE source='event: commit' ORDER BY id DESC LIMIT 200"):
        stamp = _STAMP.match(row['content'])
        when = datetime.strptime(stamp.group(1), '%Y-%m-%d %H:%M').astimezone() if stamp else _when(row['created_at'])
        if when < since:
            continue
        burst = _COMMITS.match(row['content'])
        count += int(burst.group(1)) if burst else 1
        mentions_tests = mentions_tests or bool(re.search(r'(?i)\btests?\b', row['content']))
    if count < 4 or mentions_tests:
        return []
    return [{'kind': 'tests', 'key': f'commits:{now.date().isoformat()}', 'important': False,
             'text': f"You've made {count} commits in the last day and none mention tests. Want me to write tests?",
             'action': 'Look at the latest commits in the repositories Sage tracks and write tests for the new behaviour. Show me what you added.'}]


def repeated_print_failures(now):
    failed = [m for m in _events('event: printer', now - timedelta(days=7)) if 'failed' in m['content'].lower()]
    if len(failed) < 2:
        return []
    return [{'kind': 'printer', 'key': f'printfail:{now.date().isoformat()}', 'important': False,
             'text': f'{len(failed)} prints failed this week. Want me to look at what they have in common?',
             'action': 'Look at the recent failed 3D prints and tell me what they have in common and which settings to change.'}]


def part_without_model(now):
    since = now - timedelta(hours=48)
    for note in _events('event: workshop', since):
        match = _PART.search(note['content'])
        if not match:
            continue
        if db.rows('SELECT 1 FROM openscad_designs WHERE updated_at>=? LIMIT 1', (note['created_at'],)):
            continue
        part = match.group(1).lower()
        return [{'kind': 'model', 'key': f"model:{note['id']}", 'important': False,
                 'text': f'I saw your note about a {part}. Want me to make a 3D model of it?',
                 'action': f"Make an OpenSCAD model for the {part} described in this workshop note: {note['content'][:300]}"}]
    return []


RULES = [commits_without_tests, repeated_print_failures, part_without_model]


def word(candidate):
    """One friendly sentence for the offer from the fast model; the rule's own text when the model is down or rambles."""
    plain = str(candidate['text'])
    try:
        reply = llm.chat([{'role': 'user', 'content': 'Rewrite this offer of help as one short, friendly sentence that ends with a question. '
                           'Keep every fact. Reply with the sentence only.\n\n' + plain}], timeout=20, max_tokens=80, background=True, model=llm.MODEL)
    except Exception:
        return plain
    reply = ' '.join(str(reply or '').split())
    return reply if 0 < len(reply) <= 240 else plain


# ------------------------------------------------------------------ the clock entry point, delivery and answers

def pending():
    return db.rows("SELECT id,kind,text,important,created_at FROM offers WHERE status='pending' ORDER BY id")


def deliver(offer_id):
    row = db.rows('SELECT text,important FROM offers WHERE id=?', (offer_id,))[0]
    events.publish('offer.ready', row['text'], '', 'info', {'offer_id': offer_id, 'important': bool(row['important'])})
    try:
        telegram.notify_offer(offer_id, row['text'])
    except Exception:
        pass            # the dashboard still has it


def tick(now=None):
    """Called every few minutes by the scheduler. Delivers at most one offer; returns how many."""
    now = now or reminders.local_now()
    if not config.OFFERS_ENABLED or in_quiet_hours(now):
        return 0
    candidates = []
    for rule in RULES:
        try:
            candidates.extend(rule(now) or [])
        except Exception:
            continue
    candidates.extend(modules.offer_candidates(now))
    for candidate in candidates:
        if not allowed(candidate['kind'], candidate['key'], now):
            continue
        offer_id = db.execute('INSERT INTO offers(kind,key,text,action,status,important,created_at) VALUES(?,?,?,?,?,?,?)',
                              (candidate['kind'], candidate['key'], word(candidate), candidate.get('action', ''), 'pending',
                               int(bool(candidate.get('important'))), now.astimezone().isoformat(timespec='seconds')))
        deliver(offer_id)
        return 1
    return 0


_answer_lock = threading.Lock()
_running = threading.Event()
_TASK_KIND = {'tests': 'code', 'model': 'design', 'printer': 'research'}


def tick_in_background():
    """What the scheduler calls: a tick can wait on the model, so it never runs on the clock thread. One at a time."""
    if _running.is_set():
        return
    _running.set()

    def run():
        try:
            tick()
        except Exception:
            pass
        finally:
            _running.clear()
    threading.Thread(target=run, name='sage-offers', daemon=True).start()


def _project():
    found = db.rows("SELECT id FROM projects WHERE name='Sage offers' LIMIT 1")
    return found[0]['id'] if found else db.execute(
        "INSERT INTO projects(name,description,status,priority,due_date,next_action,created_at) VALUES('Sage offers','Work Sage offered and you accepted','active','medium',NULL,'',?)", (db.now(),))


def _set_status(offer_id, status):
    db.execute('UPDATE offers SET status=?,answered_at=? WHERE id=?', (status, reminders.local_now().isoformat(timespec='seconds') if status != 'pending' else '', offer_id))


def _answer(offer_id, status):
    """Only the first answer to a pending offer counts; the caller holds _answer_lock."""
    rows = db.rows('SELECT * FROM offers WHERE id=?', (int(offer_id),))
    if not rows:
        raise ValueError('No such offer')
    if rows[0]['status'] != 'pending':
        raise ValueError(f"That offer was already {rows[0]['status']}")
    _set_status(rows[0]['id'], status)
    return rows[0]


def accept(offer_id):
    """Yes: Sage takes the offer on as one of its own planner tasks (so the normal permissions and approvals apply).
    If the task cannot be made the offer goes back to pending, so the answer can be tried again."""
    with _answer_lock:
        offer = _answer(offer_id, 'accepted')
        try:
            kind = _TASK_KIND.get(offer['kind']) or planner._tidy_kind(None, offer['text'], offer['action'])
            task = planner.create_task(offer['text'][:120], offer['action'], assignee='sage', project_id=_project(), kind=kind)
        except Exception:
            _set_status(offer['id'], 'pending')
            raise
    events.publish('offer.answered', offer['text'], 'accepted', 'info', {'offer_id': offer['id'], 'status': 'accepted'})
    return {'ok': True, 'task': task}


def decline(offer_id):
    with _answer_lock:
        offer = _answer(offer_id, 'declined')
    events.publish('offer.answered', offer['text'], 'declined', 'info', {'offer_id': offer['id'], 'status': 'declined'})
    return {'ok': True}
