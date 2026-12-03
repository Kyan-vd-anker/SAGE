"""Kaneo module: Sage's tools for the Kaneo planner. The client lives in sage/kaneo.py; this file only turns it into agent tools."""
from sage import db, kaneo, modules

_NOT_SET = 'Kaneo is not set up yet (SAGE_KANEO_URL, SAGE_KANEO_API_KEY and SAGE_KANEO_WORKSPACE_ID).'
_COMMON_COLUMNS = {'to-do', 'todo', 'in-progress', 'doing', 'in-review', 'done', 'blocked'}


def _find(ref):
    """The active Sage project named or numbered by ref, else None."""
    ref = str(ref or '').strip()
    rows = db.rows("SELECT id,name FROM projects WHERE status='active'")
    for row in rows:
        if ref.lower() == str(row['name']).lower() or ref == str(row['id']):
            return row
    return next((row for row in rows if ref and ref.lower() in str(row['name']).lower()), None)


def _describe(name, board):
    columns = ', '.join(f'{n} {s}' for s, n in board['columns'].items()) or 'no tasks yet'
    lines = [f'{name}: {board["open"]} open, {board["done"]} done, {board["overdue"]} overdue ({columns})' + (' [Kaneo unreachable, last known]' if board['stale'] else '')]
    lines += [f'  next: {t["title"]} [{t["status"]}, {t["priority"]}' + (f', due {t["due"]}' if t['due'] else '') + ']' for t in board['next'][:3]]
    return '\n'.join(lines)


def _report(ref=None):
    if not kaneo.configured():
        return _NOT_SET
    if ref:
        project = _find(ref)
        if not project:
            return f'No active project matches "{ref}".'
        projects = [project]
    else:
        projects = db.rows("SELECT id,name FROM projects WHERE status='active' ORDER BY id")
    blocks = []
    for project in projects:
        kaneo.ensure_board(project['id'])
        board = kaneo.progress(project['id'])
        blocks.append(_describe(project['name'], board) if board else f'{project["name"]}: no Kaneo board yet (Kaneo unreachable, will retry).')
    return '\n'.join(blocks) or 'No active projects.'


def _board(ref):
    project = _find(ref)
    if not project:
        raise ValueError(f'No active project matches "{ref}".')
    kid = kaneo.ensure_board(project['id'])
    if not kid:
        raise RuntimeError('That project has no Kaneo board yet and Kaneo could not be reached.')
    return kid


def _add_task(args):
    if not kaneo.configured():
        return _NOT_SET
    title = str(args.get('title') or '').strip()
    if not title:
        return 'Give the task a title.'
    try:
        kaneo.create_task(_board(args.get('project')), title, args.get('description', ''), args.get('priority') or 'medium')
    except (ValueError, RuntimeError) as exc:
        return f'Could not add the task: {exc}'
    kaneo._cache.clear()
    return f'Added "{title[:80]}" to {args.get("project")}.'


def _move_task(args):
    if not kaneo.configured():
        return _NOT_SET
    try:
        kid = _board(args.get('project'))
        tasks = kaneo.list_tasks(kid)
        wanted = str(args.get('task') or '').strip().lower()
        hits = [t for t in tasks if wanted and wanted in str(t.get('title') or '').lower() and t.get('id')]
        if len(hits) != 1:
            return ('No task matches "%s".' % wanted) if not hits else 'More than one task matches: ' + '; '.join(str(t.get('title'))[:60] for t in hits[:6]) + '. Be more specific.'
        column = str(args.get('column') or '').strip().lower().replace(' ', '-')
        known = {str(t.get('status') or '').lower() for t in tasks} | _COMMON_COLUMNS
        if column not in known:
            return 'Unknown column "%s". Columns in use: %s.' % (column, ', '.join(sorted(known)))
        kaneo.move_task(hits[0]['id'], column)
    except (ValueError, RuntimeError) as exc:
        return f'Could not move the task: {exc}'
    kaneo._cache.clear()
    return f'Moved "{str(hits[0].get("title"))[:80]}" to {column}.'


def _show(args):
    text = _report(args.get('project'))
    if not kaneo.configured() or not modules.has_tool('show_on_screen'):
        return text
    result = modules.run_tool('show_on_screen', {'kind': 'text', 'title': 'Project progress', 'text': text[:4000]})
    return f'{result}\n{text}'


def _brief(*_):
    if not kaneo.configured():
        return []
    lines = []
    for row in db.rows("SELECT id,name FROM projects WHERE status='active' ORDER BY id LIMIT 8"):
        board = kaneo.progress(row['id'])
        if board and board['overdue']:
            lines.append(f'Kaneo: {board["overdue"]} overdue task(s) in {row["name"]}.')
    return lines


def register(api):
    api.tool('project_progress', 'Where a project stands, read from Kaneo (the only place project progress lives): open/done/overdue counts, columns and the next tasks. Leave project empty for all active projects.',
             {"type": "object", "properties": {"project": {"type": "string"}}}, lambda args: _report(args.get('project')),
             keywords=('where is', 'project progress', 'project status', 'how is the project', 'how far', 'planning status', 'what is next on'))
    api.tool('add_board_task', 'Add a task to a project\'s Kaneo board.',
             {"type": "object", "properties": {"project": {"type": "string"}, "title": {"type": "string"}, "description": {"type": "string"},
                                               "priority": {"type": "string", "enum": list(kaneo.PRIORITIES)}}, "required": ["project", "title"]},
             _add_task, keywords=('add a task', 'add task', 'new task on', 'put on the board'))
    api.tool('move_board_task', 'Move a task on a project\'s Kaneo board to another column (for example done).',
             {"type": "object", "properties": {"project": {"type": "string"}, "task": {"type": "string", "description": "part of the task title"}, "column": {"type": "string"}},
              "required": ["project", "task", "column"]},
             _move_task, keywords=('move the task on the board', 'kaneo task', 'mark the task', 'task is done'))
    api.tool('show_progress_on_screen', 'Show project progress from Kaneo on the user\'s laptop monitor. Leave project empty for all projects.',
             {"type": "object", "properties": {"project": {"type": "string"}}}, _show,
             keywords=('show the board', 'show progress on the screen', 'show my projects'))
    api.tool('import_projects_to_kaneo', 'One-time import: make a Kaneo board for every Sage project and for each project in the vault folder 03 - PROJECTS/Active.',
             {"type": "object", "properties": {}}, lambda args: _import(),
             keywords=('import projects to kaneo', 'import my projects'))
    api.brief_section(_brief)


def _import():
    from sage import config
    if not kaneo.configured():
        return _NOT_SET
    counts = kaneo.import_projects(config.VAULT / '03 - PROJECTS' / 'Active')
    return 'Kaneo import: %(created)d boards created, %(linked)d already linked, %(skipped)d vault items skipped.' % counts
