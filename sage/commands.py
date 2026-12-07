"""Chat commands that Sage understands without asking the model: reminders, timers, the work plan and "forget ...".
Small local models are unreliable at tool calling, so the common requests are handled deterministically here."""
import re

from . import bench, db, entities, events, memory, parts, planner, recall, reminders, trust, userprofile

_SHOW_PROFILE = re.compile(r"^\W*(?:show|print|what(?:'s| is))\s+(?:me\s+)?(?:the\s+|my\s+)?(?:core\s+)?(?:profile|core profile)\s*[.?!]?$", re.I)
_SHOW_TIERS = re.compile(r"^\W*(?:show|print)\s+(?:me\s+)?(?:the\s+|my\s+)?memory\s+(?:tiers|stats|overview)\s*[.?!]?$", re.I)
_SHOW_ENTITIES = re.compile(r"^\W*(?:show|list)\s+(?:me\s+)?(?:the\s+|my\s+)?(?:known\s+)?entities\s*[.?!]?$", re.I)
_STATE_OF_PLAY = re.compile(r"^\W*(?:show\s+(?:me\s+)?)?(?:the\s+)?state\s+of\s+play(?:\s+(?:for|of|on))?\s+(?P<name>.{2,80}?)\s*[.?!]?$", re.I)

_PLAN_QUERY = re.compile(
    r"\b(?:what(?:'s| is| are)?\s+(?:you|are you)\s+(?:working on|doing)|what(?:'s| is)\s+in\s+your\s+(?:queue|plan)|show\s+(?:me\s+)?(?:your|the)\s+(?:work\s+)?(?:plan|queue)|"
    r"what(?:'s| is)\s+(?:next|up next)\s+(?:in|on)\s+(?:your|the)\s+(?:plan|queue)|(?:your|the)\s+work\s+(?:plan|queue|order)|wat\s+ga\s+je\s+doen|wat\s+is\s+je\s+planning)\b", re.I)
_PRIORITIZE = [
    re.compile(r"^(?:please\s+|can you\s+|could you\s+)?(?:do|work on|start|handle|take care of|tackle)\s+(?P<t>.+?)\s+(?:first|next|now)\s*[.!]?$", re.I),
    re.compile(r"^(?:please\s+|can you\s+|could you\s+)?(?:prioriti[sz]e|move up|put)\s+(?P<t>.+?)(?:\s+(?:first|on top|at the top))?\s*[.!]?$", re.I),
    re.compile(r"^doe\s+(?P<t>.+?)\s+eerst\s*[.!]?$", re.I),
]
_NEEDS_QUERY = re.compile(r"\b(?:what\s+do\s+you\s+need\s+from\s+me|what\s+(?:are|is)\s+you\s+waiting\s+for|what(?:'s| is)\s+(?:blocking|stuck)|which\s+tasks\s+need\s+(?:my\s+)?(?:input|me|help)|wat\s+heb\s+je\s+van\s+me\s+nodig|waar\s+wacht\s+je\s+op)\b", re.I)
_AUTOPILOT_OFF = re.compile(r"\b(?:pause|stop|disable|turn off|switch off)\b.*\b(?:autopilot|background work|working on (?:my )?(?:tasks|projects))\b", re.I)
_AUTONOMOUS = re.compile(r"^(?:make|set)\s+(?:project\s+)?(?P<n>.+?)\s+(?:to be\s+|as\s+)?autonomous(?:\s+(?:with|by|until)\s+(?:a\s+)?(?:deadline\s+)?(?:of\s+)?(?P<d>\d{4}-\d{2}-\d{2}))?\W*$", re.I)
_DEADLINE = re.compile(r"^(?:set|change|move)\s+(?:the\s+)?deadline\s+(?:of|for)\s+(?:project\s+)?(?P<n>.+?)\s+(?:to|at|on)\s+(?P<d>\d{4}-\d{2}-\d{2})\W*$", re.I)
_AUTOPILOT_ON = re.compile(r"\b(?:resume|start|enable|turn on|switch on|continue)\b.*\b(?:autopilot|background work|working on (?:my )?(?:tasks|projects))\b", re.I)
_WINDOW = re.compile(r"\bonly\s+(?:work|run)\s+(?:between|from)\s+(?P<a>\d{1,2}(?::\d{2})?)\s*(?:and|to|-|until)\s*(?P<b>\d{1,2}(?::\d{2})?)\b", re.I)
_MAKE_PLAN = re.compile(r"^(?:please\s+|can you\s+|could you\s+)?(?:make|create|draw up|write|draft|build|prepare)(?:\s+me)?(?:\s+out)?(?:\s+(?:a|the))?\s+(?:project\s+)?plan\s+(?:for|to|of|on)\s+(?P<goal>.{6,})$", re.I)
_PLAN_OUT = re.compile(r"^(?:please\s+|can you\s+|could you\s+)?plan\s+out\s+(?:a\s+|the\s+)?(?:project\s+)?(?:for\s+|to\s+)?(?P<goal>.{6,})$", re.I)


# "show me the BOM", "open the workshop": spoken name -> dashboard page id (the data-page ids in index.html).
# shortcut: page level only ("show me the BOM for X" cannot jump to X), upgrade when pages take a project.
_PAGES = {
    'chat': 'chat', 'studio': 'studio', 'planner': 'planner', 'tasks': 'planner', 'briefing': 'briefing', 'brief': 'briefing', 'check ins': 'checkins',
    'checkins': 'checkins', 'focus': 'focus', 'projects': 'projects', 'decisions': 'decisions', 'jobs': 'jobs', 'workshop': 'workshop',
    'bench': 'bench', 'measurements': 'measurements', 'openscad': 'openscad', 'electronics': 'electronics', 'prototype': 'prototype',
    'code lab': 'code-lab', 'calculations': 'calculations', 'verification': 'verification', 'inventory': 'inventory', 'assets': 'assets',
    'bom': 'bom', 'bill of materials': 'bom', 'versions': 'versions', 'handoffs': 'handoffs', 'failures': 'failures',
    'troubleshooting': 'troubleshooting', 'notebook': 'notebook-search', 'engineering knowledge': 'engineering-knowledge',
    'vault': 'engineering-vault', 'research': 'research', 'learner': 'learner', 'imports': 'imports', 'memory': 'memory', 'memories': 'memory',
    'knowledge': 'knowledge', 'system': 'system', 'backups': 'backups', 'plugins': 'plugins', 'tailscale': 'tailscale', 'logs': 'logs',
    'recordings': 'recordings', 'recording': 'recordings', 'meetings': 'recordings',
}
_SHOW_PAGE = re.compile(r"^\W*(?:please\s+)?(?:show\s+me|pull\s+up|bring\s+up|open|go\s+to|take\s+me\s+to|switch\s+to)\s+(?:the\s+|my\s+)?(?P<n>[a-z][a-z \-]{1,40}?)(?:\s+(?:page|tab|screen))?\s*[.?!]?$", re.I)

_LOG_TO = re.compile(r"^\W*(?:please\s+)?(?:log|note|add)\s+(?:a\s+)?(?:(?:bench|workshop)\s+)?(?:note\s+)?(?:to|for|on|in)\s+(?P<p>.+?)\s*[:;,-]\s*(?P<n>.{3,})$", re.I)
_LOG_IT = re.compile(r"^\W*(?P<n>.{3,}?),?\s+(?:and\s+)?(?:please\s+)?log\s+(?:it|that|this)(?:\s+(?:to|for|in|on)\s+(?P<p>.+?))?\s*[.!]?$", re.I)
_LOG_PLAIN = re.compile(r"^\W*(?:bench\s+note|workshop\s+note|log\s+this|log)\s*[:;,-]\s*(?P<n>.{3,})$", re.I)


_WHERE = re.compile(r"^\W*(?:where\s+was\s+i|where\s+did\s+i\s+(?:leave\s+off|stop)|pick\s+up\s+where\s+i\s+left\s+off|what\s+was\s+i\s+(?:working\s+on|doing)|catch\s+me\s+up)\W*$", re.I)
_HAVE = re.compile(r"^\W*(?:do\s+i\s+have|have\s+i\s+got)\s+(?:any\s+|an?\s+|some\s+)?(?P<q>.+?)(?:\s+(?:left|in\s+stock|in\s+(?:the\s+)?(?:inventory|workshop|stock)))?\s*[?.!]?$", re.I)
_HOWMANY = re.compile(r"^\W*how\s+(?:many|much)\s+(?P<q>.+?)\s+(?:do\s+i\s+have|have\s+i\s+got|are\s+(?:left|there)|is\s+left)(?:\s+in\s+(?:stock|the\s+inventory))?\s*[?.!]?$", re.I)
_LOW = re.compile(r"^\W*(?:what(?:'s|\s+is|\s+am\s+i)?\s+(?:running\s+)?(?:low|out)(?:\s+(?:of|on))?(?:\s+stock)?|what\s+(?:do\s+i\s+)?need\s+to\s+reorder|(?:show|list)\s+(?:me\s+)?(?:the\s+)?low\s+stock)\W*$", re.I)


def _stock_reply(query):
    """Answer from inventory, or None when nothing matches (the model may still know: "do I have a meeting" is not a parts question)."""
    hits = parts.find(query, 3)
    if not hits:
        return None
    if all(h['quantity'] <= 0 for h in hits):
        return f"No, you are out of {hits[0]['name']}."
    return 'You have ' + '; '.join(parts.describe(h) for h in hits if h['quantity'] > 0) + '.'


def _log_note(project_name, note):
    """Log a spoken bench note, to the named project when one is given."""
    note = note.strip()
    note = note[0].upper() + note[1:]
    pid, label = None, ''
    if project_name:
        want = re.sub(r'^(?:the|my)\s+|\s+project$', '', project_name.strip().lower()).strip()
        for row in db.rows("SELECT id,name FROM projects WHERE status!='deleted' ORDER BY id"):
            if want and (want in row['name'].lower() or row['name'].lower() in want):
                pid, label = row['id'], row['name']
                break
        if not pid:
            return f'I do not have a project called "{project_name.strip()}", so I did not log it.'
    bench.log(note, pid, bench.measurements_in(note))
    return f'Logged to {label}: {note}' if label else f'Logged to the workshop log: {note}'


def _hhmm(value):
    return value if ':' in value else f'{int(value):02d}:00'


def _autonomous(name, due, on):
    row = db.rows("SELECT id,name FROM projects WHERE lower(name)=lower(?) AND status='active'", (name.strip(),))
    if not row:
        return f'I could not find an active project called "{name.strip()}".'
    try:
        planner.set_autonomous(row[0]['id'], True, due) if on else planner.set_deadline(row[0]['id'], due)
    except ValueError:
        return 'That date is not valid. Use YYYY-MM-DD.'
    return f"{row[0]['name']} " + ('is now autonomous: I will not hand it tasks or questions for you.' if on else 'deadline updated.') + (f' Deadline {due}.' if due else '')


def handle(text):
    """Return a reply when `text` is one of the commands above, otherwise None."""
    raw = text.strip()
    if not raw:
        return None
    reply = reminders.handle(raw)
    if reply is not None:
        return reply
    if trust.is_voice() and re.match(r"^\W*(?:please\s+)?(?:forget|vergeet)\b", raw, re.I):
        return "I don't forget memories by voice. Use the Planner page or the keyboard for that."
    forgotten = memory.forget(raw)
    if forgotten is not None:
        if not forgotten:
            return "I couldn't find a saved memory like that."
        return 'Okay, I have forgotten: ' + '; '.join(forgotten) + '. (You can restore it from the Planner page.)'
    if _SHOW_PROFILE.match(raw):
        text_block, _ = userprofile.core()
        return text_block or 'My core profile is empty. Pin a memory or tell me "remember that ..." and it will appear here.'
    if _SHOW_TIERS.match(raw):
        counts = memory.tier_counts()
        return ('Memory tiers: ' + ', '.join(f'{name} {counts[name]}' for name in memory.TIERS) +
                f". {counts['suggested']} suggestions are waiting for review and {counts['superseded']} older notes were replaced by newer ones.")
    if _SHOW_ENTITIES.match(raw):
        rows = entities.listing(15)
        return 'Known entities: ' + '; '.join(f"{r['name']} ({r['kind']}, {r['memories']} notes)" for r in rows) if rows else 'I do not know any entities yet.'
    match = _STATE_OF_PLAY.match(raw)
    if match:
        name = match.group('name').strip().lower()
        for project in db.rows("SELECT id,name FROM projects WHERE status!='deleted' ORDER BY id"):
            if name in project['name'].lower() or project['name'].lower() in name:
                return userprofile.state_text(project['id']) or f"I have not written a state of play for {project['name']} yet. I will after we talk about it."
        return f'I do not have a project called "{match.group("name")}".'
    if _WHERE.match(raw):
        return recall.where_was_i()
    if _LOW.match(raw):
        low = parts.low_stock()
        return ('Running low: ' + '; '.join(f"{r['name']} ({r['quantity']:g} {r['unit']})" for r in low[:6]) + '.') if low else 'Nothing is below its reorder level.'
    for pattern in (_HAVE, _HOWMANY):
        asked = pattern.match(raw)
        reply = asked and _stock_reply(asked.group('q'))
        if reply:
            return reply
    recall.surface(raw)       # side effect: a message that describes a known failure also pops the lesson up on the dashboard; the model still answers
    shown = _SHOW_PAGE.match(raw)
    page = shown and _PAGES.get(re.sub(r'\s+', ' ', shown.group('n').strip().lower()))
    if page:
        events.publish('ui.navigate', f"Opening {shown.group('n').strip()}", '', 'info', {'page': page})
        return f"Opening {shown.group('n').strip()}."
    for pattern in (_LOG_TO, _LOG_IT, _LOG_PLAIN):
        logged = pattern.match(raw)
        if logged:
            return _log_note(logged.groupdict().get('p'), logged.group('n'))
    for pattern in (_AUTONOMOUS, _DEADLINE):
        hit = pattern.match(raw.strip())
        if hit:
            return _autonomous(hit.group('n'), hit.group('d'), pattern is _AUTONOMOUS)
    window = _WINDOW.search(raw)
    if window:
        planner.set_autopilot(window='%s-%s' % (_hhmm(window.group('a')), _hhmm(window.group('b'))))
        return f"Okay. I will only work on tasks between {_hhmm(window.group('a'))} and {_hhmm(window.group('b'))}."
    if _AUTOPILOT_OFF.search(raw):
        planner.set_autopilot(False)
        return 'Autopilot is paused. I will not start new tasks on my own until you say "resume autopilot".'
    if _AUTOPILOT_ON.search(raw) and len(raw) < 80:
        planner.set_autopilot(True)
        return 'Autopilot is on. I will work through the queue whenever I am idle.'
    if _NEEDS_QUERY.search(raw):
        return planner.describe_needs()
    if _PLAN_QUERY.search(raw):
        return planner.describe()
    for pattern in _PRIORITIZE:
        match = pattern.match(raw.rstrip('?'))
        if match:
            task = planner.find_task(match.group('t'))
            if task:
                try:
                    planner.prioritize(task['id'])
                except ValueError as exc:
                    return str(exc)
                return f"Done. \"{task['title']}\" is now first in my queue."
            break
    match = _MAKE_PLAN.match(raw) or _PLAN_OUT.match(raw)
    if match:
        goal = match.group('goal').strip(' .!?')
        if re.match(r"^(?:my|the)\s+(?:day|week|morning|evening)\b|^(?:today|tomorrow)\b", goal, re.I):
            return None
        planner.queue_plan(goal)
        return (f'I am drafting a plan for "{goal[:100]}" in the background. It usually takes a minute or two on the local model. '
                'I will notify you when it is ready, and you can reorder the tasks on the Planner page.')
    return None
