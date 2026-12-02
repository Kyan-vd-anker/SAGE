"""Proactive offers: Sage notices what you are working on and offers help, rarely, and only acts after you accept.

Rules (built in, or added by a module with api.offer_rule) return candidates. tick() lets at most one through the limiter,
so the whole feature is a few offers a day. SAGE_OFFERS=0 switches it off."""
from datetime import datetime, timedelta, timezone

import re

from . import config, db, llm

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


# ------------------------------------------------------------------ rules: each returns candidates {kind,key,text,action,important}

_PART = re.compile(r'\b(bracket|mount|housing|enclosure|case|holder|adapter)\b', re.I)


def _events(source, since):
    return db.rows('SELECT id,content,created_at FROM memories WHERE source=? AND created_at>=? ORDER BY id DESC',
                   (source, since.astimezone(timezone.utc).isoformat(timespec='seconds')))


def commits_without_tests(now):
    since = now - timedelta(hours=24)
    commits = _events('event: commit', since)
    if len(commits) < 4 or _events('event: test', since):
        return []
    day = now.date().isoformat()
    return [{'kind': 'tests', 'key': f'commits:{day}', 'important': False,
             'text': f"You've made {len(commits)} commits in the last day with no test run. Want me to write tests?",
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
                           'Keep every fact. Reply with the sentence only.\n\n' + plain}], timeout=20, max_tokens=80, background=True)
    except Exception:
        return plain
    reply = ' '.join(str(reply or '').split())
    return reply if 0 < len(reply) <= 240 else plain
