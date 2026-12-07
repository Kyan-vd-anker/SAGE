"""Kaneo client: the only code that talks to Kaneo (self-hosted project planner, which holds all project progress).
Sage never edits or deletes Kaneo projects or workspaces, only creates projects and edits tasks."""
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import config, db

PRIORITIES = ('no-priority', 'low', 'medium', 'high', 'urgent')
DONE = {'done', 'completed', 'closed', 'archived'}      # column slugs counted as finished; verify against the real board at install
_RANK = {p: i for i, p in enumerate(PRIORITIES)}
_lock = threading.Lock()
_recon_lock = threading.Lock()
_refreshing = set()
_cache = {}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def configured():
    return bool(config.KANEO_URL and config.KANEO_API_KEY and config.KANEO_WORKSPACE_ID)


def _base():
    base = str(config.KANEO_URL or '').strip().rstrip('/')
    parsed = urllib.parse.urlsplit(base)
    key = str(config.KANEO_API_KEY or '').strip()
    if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RuntimeError('Configure SAGE_KANEO_URL as the Kaneo http(s) address, without a username, password, query, or fragment.')
    if not key or '\r' in key or '\n' in key:
        raise RuntimeError('Kaneo is not set up. Set SAGE_KANEO_API_KEY in Sage’s private service environment.')
    return base + '/api', key


def _request(path, method='GET', payload=None, timeout=8):
    base, key = _base()
    data = json.dumps(payload).encode('utf-8') if payload is not None else None
    headers = {'Authorization': 'Bearer ' + key, 'Accept': 'application/json'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout) as response:
            raw = response.read(1_000_000)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f'Kaneo returned HTTP {exc.code}.') from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RuntimeError('Could not reach Kaneo.') from None
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except ValueError:
        raise RuntimeError('Kaneo returned something that is not JSON.') from None


def _items(data, *keys):
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in keys:
            if isinstance(data.get(key), list):
                return [x for x in data[key] if isinstance(x, dict)]
    return []


def list_projects():
    return _items(_request('/project?workspaceId=' + urllib.parse.quote(config.KANEO_WORKSPACE_ID)), 'projects', 'data')


def create_project(name, unique=''):
    slug = (re.sub(r'[^a-z0-9]+', '-', str(name).lower()).strip('-')[:24].strip('-') or 'project') + (f'-{unique}' if unique else '')      # Kaneo answers 409 on a clashing slug
    project = _request('/project', 'POST', {'name': str(name)[:80], 'workspaceId': config.KANEO_WORKSPACE_ID, 'icon': 'Layout', 'slug': slug})
    if not isinstance(project, dict) or not project.get('id'):
        raise RuntimeError('Kaneo did not return the new project.')
    return project


def list_tasks(project_id):
    """Flat list of tasks, each with a 'status' slug (and '_final' when its column finishes work). Kaneo answers {data: {columns: [{slug, isFinal, tasks}]}, pagination}."""
    tasks, page = [], 1
    while page <= 5:      # shortcut: 500 tasks per board, enough for a personal planner
        data = _request(f'/task/tasks/{urllib.parse.quote(str(project_id), safe="")}?page={page}&limit=100')
        body = data.get('data') if isinstance(data, dict) and isinstance(data.get('data'), dict) else data
        columns = _items(body, 'columns') if isinstance(body, dict) else []
        if columns:
            for column in columns:
                slug = str(column.get('slug') or column.get('id') or column.get('name') or '')
                tasks += [dict(t, status=t.get('status') or slug, _final=bool(column.get('isFinal'))) for t in _items(column, 'tasks')]
        else:
            tasks += _items(body, 'tasks', 'data')
        pagination = data.get('pagination') if isinstance(data, dict) else None
        pages = pagination.get('totalPages') if isinstance(pagination, dict) else 1
        if not isinstance(pages, int) or page >= pages:
            break
        page += 1
    return tasks


def create_task(project_id, title, description='', priority='medium', status=None):
    if priority not in PRIORITIES:
        raise ValueError('Priority must be one of: ' + ', '.join(PRIORITIES) + '.')
    body = {'title': str(title)[:200], 'description': str(description)[:4000], 'priority': priority, 'status': status or 'to-do'}
    return _request(f'/task/{urllib.parse.quote(str(project_id), safe="")}', 'POST', body)


def set_due(task_id, date):
    # PUT /task/due-date/{id}; checked against a live Kaneo board (scripts/check_kaneo_due.py)
    return _request(f'/task/due-date/{urllib.parse.quote(str(task_id), safe="")}', 'PUT', {'dueDate': f'{date}T12:00:00.000Z'})


def move_task(task_id, status):
    return _request(f'/task/status/{urllib.parse.quote(str(task_id), safe="")}', 'PUT', {'status': str(status)})


def _ensure(project_id):
    with _lock:
        row = db.rows('SELECT name,status,kaneo_project_id FROM projects WHERE id=?', (project_id,))
        if not row or row[0]['status'] != 'active':
            return None
        if row[0]['kaneo_project_id']:
            return row[0]['kaneo_project_id']
        name = str(row[0]['name']).strip()
        taken = {r['kaneo_project_id'] for r in db.rows('SELECT kaneo_project_id FROM projects WHERE kaneo_project_id IS NOT NULL')}
        match = next((p for p in list_projects() if str(p.get('name', '')).strip().lower() == name.lower() and p.get('id') and str(p['id']) not in taken), None)
        kaneo_id = str((match or create_project(name, str(project_id)))['id'])
        db.execute('UPDATE projects SET kaneo_project_id=? WHERE id=?', (kaneo_id, project_id))
        return kaneo_id


def ensure_board(project_id):
    """The Kaneo project id for a Sage project, creating (or linking by name) the board once. None when unconfigured, not active, or Kaneo is down."""
    if not configured():
        return None
    try:
        return _ensure(project_id)
    except Exception:
        return None      # retried by reconcile() on the next scheduler tick


def reconcile():
    """Give every active project without a board one; one pass at a time, stopping at the first failure (Kaneo is down). Returns how many were created."""
    if not configured() or not _recon_lock.acquire(False):
        return 0
    made = 0
    try:
        for row in db.rows("SELECT id FROM projects WHERE status='active' AND (kaneo_project_id IS NULL OR kaneo_project_id='')"):
            try:
                made += bool(_ensure(row['id']))
            except Exception:
                break
    finally:
        _recon_lock.release()
    return made


def in_background(fn, *args):
    """Run a Kaneo call without making the caller wait on the network (8 s worst case)."""
    if configured():
        threading.Thread(target=fn, args=args, daemon=True).start()


def progress(project_id, wait=True):
    """Counts and next tasks from Kaneo (cached 60 s; last known copy marked stale when Kaneo fails). None = use Sage's own fields.
    wait=False never touches the network: it returns what is cached and refreshes in the background (for prompt building)."""
    if not configured():
        return None
    row = db.rows('SELECT kaneo_project_id FROM projects WHERE id=?', (project_id,))
    kid = row[0]['kaneo_project_id'] if row else None
    if not kid:
        return None
    hit = _cache.get(kid)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    if not wait:
        if kid not in _refreshing:
            _refreshing.add(kid)
            in_background(lambda: (progress(project_id), _refreshing.discard(kid)))
        return hit[1] if hit else None
    try:
        tasks = list_tasks(kid)
    except Exception:
        result = dict(hit[1], stale=True) if hit and hit[1] else None
        _cache[kid] = (time.time(), result)      # also caches the failure, so a down Kaneo costs one timeout a minute, not one per chat message
        return result
    today = time.strftime('%Y-%m-%d')
    columns, nxt, overdue = {}, [], 0
    for task in tasks:
        status = str(task.get('status') or 'unknown')
        columns[status] = columns.get(status, 0) + 1
        if task.get('_final') or status.lower() in DONE:
            continue
        due = str(task.get('dueDate') or task.get('due_date') or '')[:10]
        overdue += bool(due and due < today)
        nxt.append({'title': ' '.join(str(task.get('title') or '').split())[:240], 'status': status[:40],
                    'priority': str(task.get('priority') or 'no-priority')[:20], 'due': due, 'id': str(task.get('id') or '')})
    dues = sorted((t['due'], t['id']) for t in nxt if t['due'])
    nxt.sort(key=lambda t: (-_RANK.get(t['priority'], 0), t['due'] or '9999'))
    done = sum(1 for t in tasks if t.get('_final') or str(t.get('status') or '').lower() in DONE)
    result = {'columns': columns, 'open': len(tasks) - done, 'done': done, 'overdue': overdue, 'next': nxt[:5], 'dues': dues, 'stale': False, 'source': 'kaneo'}
    _cache[kid] = (time.time(), result)
    return result


COLUMN = {'todo': 'to-do', 'doing': 'in-progress', 'blocked': 'in-review', 'done': 'done'}      # shortcut: Kaneo's default column slugs; edit here if your board uses other names
_sync_lock = threading.Lock()


def sync_tasks(limit=10):
    """Mirror Sage's tasks onto their project's board: a card appears when a task is created and moves when its status changes. Only cards Sage made are ever touched."""
    from . import planner
    if not configured() or not _sync_lock.acquire(blocking=False):
        return 0
    done = 0
    try:
        for t in db.rows(
                "SELECT t.id,t.title,t.description,t.priority,t.status,t.kaneo_task_id,p.kaneo_project_id AS kid FROM tasks t JOIN projects p ON p.id=t.project_id "
                "WHERE p.status='active' AND p.kaneo_project_id IS NOT NULL AND p.kaneo_project_id!='' "
                "AND (SELECT COUNT(*) FROM tasks x WHERE x.project_id=t.project_id)<=? "
                "AND ((t.kaneo_task_id IS NULL AND t.status!='done') OR (t.kaneo_task_id IS NOT NULL AND COALESCE(t.kaneo_status,'')!=t.status)) ORDER BY t.id LIMIT ?",
                (planner.MAX_PROJECT_TASKS, limit)):
            try:
                if t['kaneo_task_id']:
                    move_task(t['kaneo_task_id'], COLUMN.get(t['status'], 'to-do'))
                else:
                    card = create_task(t['kid'], t['title'], t['description'], t['priority'] if t['priority'] in PRIORITIES else 'medium', COLUMN.get(t['status'], 'to-do'))
                    db.execute('UPDATE tasks SET kaneo_task_id=? WHERE id=?', (str((card or {}).get('id') or ''), t['id']))
                db.execute('UPDATE tasks SET kaneo_status=? WHERE id=?', (t['status'], t['id']))
                done += 1
            except Exception as exc:      # Kaneo down or a column name that does not exist: log and retry next pass
                db.log_action('kaneo.sync_task', {'task_id': t['id']}, 'warning', str(exc)[:300])
                break
    finally:
        _sync_lock.release()
    return done


def next_action(project_id, fallback='', wait=True):
    """The top open Kaneo task for display, or Sage's own next_action when Kaneo has nothing to say."""
    data = progress(project_id, wait)
    return data['next'][0]['title'] if data and data['next'] else fallback


def import_projects(root):
    """One-time: a board for every active Sage project, then one for each project note/folder directly inside root (the vault's Active folder)."""
    counts = {'created': 0, 'linked': 0, 'skipped': 0}
    for row in db.rows("SELECT id,kaneo_project_id FROM projects WHERE status='active'"):
        counts['linked' if row['kaneo_project_id'] else 'created'] += bool(ensure_board(row['id'])) or 0
    root = Path(root)
    entries = sorted(root.iterdir()) if root.is_dir() else []
    for entry in entries:
        if entry.name[0] in '._' or not (entry.is_dir() or entry.suffix.lower() == '.md'):
            counts['skipped'] += 1
            continue
        name = entry.stem if entry.is_file() else entry.name
        found = db.rows("SELECT id,kaneo_project_id FROM projects WHERE lower(name)=lower(?) AND status='active'", (name,))
        if found:
            continue
        pid = db.execute("INSERT INTO projects(name,description,status,priority,due_date,next_action,created_at) VALUES(?,?,'active','medium',NULL,'',?)",
                         (name[:120], 'Imported from the vault', db.now()))
        counts['created'] += bool(ensure_board(pid)) or 0
    return counts
