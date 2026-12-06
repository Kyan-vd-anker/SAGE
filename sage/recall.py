"""Memory that surfaces itself ("this looks like a failure you fixed before") and "where was I?"."""
import re
import time
from datetime import datetime, timezone

from . import db, events

_STOP = set('this that with from have when then what there they were been your into just again still does doesnt wont cant because about would could should very much more some like also only after before while'.split())
_shown = {}      # lesson id -> time shown. shortcut: in memory, so a restart may repeat one; upgrade by storing it
REPEAT_SECONDS = 6 * 3600


def _words(text):
    return {w for w in re.findall(r'[a-z]{4,}', str(text).lower()) if w not in _STOP}


def lesson_for(text):
    """The saved failure lesson whose title and symptom best match the text, or None. Needs 2+ shared words and 40% of the lesson's words."""
    mine, best = _words(text), None
    for row in db.rows('SELECT id,title,symptom,cause,fix FROM failure_lessons'):
        theirs = _words(row['title'] + ' ' + row['symptom'])
        shared = len(mine & theirs)
        if shared >= 2 and shared / max(1, len(theirs)) >= 0.4 and (best is None or shared > best[0]):
            best = (shared, row)
    return best and best[1]


def surface(text):
    """If the text describes a problem Sage has a lesson for, show it once (a dashboard nudge). Never raises."""
    try:
        if len(str(text).split()) < 4:
            return
        row = lesson_for(text)
        if not row or time.time() - _shown.get(row['id'], 0) < REPEAT_SECONDS:
            return
        _shown[row['id']] = time.time()
        said = f'This looks like "{row["title"]}" from before.'
        if row['fix']:
            said += f' The fix was: {row["fix"]}'
        elif row['cause']:
            said += f' The cause was: {row["cause"]}'
        events.publish('nudge', said[:300], '', 'info', {'speak': True})
    except Exception:
        pass


def _when(stamp):
    value = datetime.fromisoformat(stamp)
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _ago(stamp):
    minutes = max(0, int((datetime.now(timezone.utc) - _when(stamp)).total_seconds() // 60))
    if minutes < 60:
        return f'{minutes} minutes ago'
    if minutes < 48 * 60:
        return f'{minutes // 60} hours ago'
    return f'{minutes // 1440} days ago'


def where_was_i():
    """The newest bench note or session summary, its project, and the open task, in a sentence or three. Also opens the matching page."""
    note = db.rows('SELECT w.note AS text,w.created_at,w.project_id,p.name FROM workshop_entries w LEFT JOIN projects p ON p.id=w.project_id ORDER BY w.id DESC LIMIT 1')
    sess = db.rows('SELECT s.title AS text,s.created_at,s.project_id,p.name FROM session_summaries s LEFT JOIN projects p ON p.id=s.project_id ORDER BY s.id DESC LIMIT 1')
    options = [(r[0], kind, page) for r, kind, page in ((note, 'bench note', 'workshop'), (sess, 'session', 'session-review')) if r]
    last = max(options, key=lambda item: _when(item[0]['created_at']), default=None)
    if not last:
        return 'I have no bench notes or sessions yet, so there is nothing to pick up.'
    row, kind, page = last
    parts = [f"You were on {row['name']}." if row['name'] else 'You were in the workshop.',
             f"Last {kind}, {_ago(row['created_at'])}: {str(row['text']).strip()[:160]}"]
    task = db.rows("SELECT title,status FROM tasks WHERE (project_id=? OR ? IS NULL) AND status IN ('todo','doing','blocked') ORDER BY id DESC LIMIT 1", (row['project_id'], row['project_id']))
    if task:
        parts.append(f"Open task: {task[0]['title']} ({task[0]['status']}).")
    events.publish('ui.navigate', 'Opening ' + page, '', 'info', {'page': page})
    return ' '.join(parts)
