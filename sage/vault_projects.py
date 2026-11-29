"""Mirror Sage project records into a dedicated, never-delete folder in the connected Obsidian vault."""
import re

from . import db, vault_io

FOLDER = 'Sage Projects'


def _cell(value):
    return str(value or '').replace('|', '\\|').replace('\r', ' ').replace('\n', ' ').strip()


def _list(title, values, empty='Nothing recorded yet.'):
    lines = [f'## {title}', '']
    lines.extend(values or [empty])
    lines.append('')
    return lines


def _render(project):
    pid = int(project['id'])
    tasks = db.rows('SELECT * FROM tasks WHERE project_id=? ORDER BY sort_order,id', (pid,))
    lines = [
        '---', f'sage_project_id: {pid}', 'type: sage-project', '---', '',
        f'# {project["name"]}', '',
        '## Project status', '',
        f'- **Status:** {_cell(project.get("status") or "active")}',
        f'- **Priority:** {_cell(project.get("priority") or "medium")}',
        f'- **Due:** {_cell(project.get("due_date") or "Not set")}',
        f'- **Next action:** {_cell(project.get("next_action") or "Not set")}',
        '', '## Goal', '', (project.get('description') or 'No project description recorded.'), '',
        '## Tasks', '',
    ]
    for task in tasks:
        state = str(task.get('status') or 'todo')
        check = 'x' if state == 'done' else ' '
        line = f'- [{check}] **{_cell(task.get("title"))}** — {state}'
        if task.get('kind'):
            line += f' · {task["kind"]}'
        if task.get('assignee'):
            line += f' · assigned to {task["assignee"]}'
        if task.get('description'):
            line += f'\n  - { _cell(task["description"]) }'
        if task.get('blocked_reason'):
            line += f' · blocked: {_cell(task["blocked_reason"])}'
        if task.get('result_summary'):
            line += f'\n  - {_cell(task["result_summary"])}'
        if task.get('acceptance'):
            line += f'\n  - Done when: {_cell(task["acceptance"])}'
        lines.append(line)
    if not tasks:
        lines.append('No tasks recorded yet.')
    lines.append('')

    workshop = db.rows('SELECT note,measurements,created_at FROM workshop_entries WHERE project_id=? ORDER BY id DESC LIMIT 15', (pid,))
    lines.extend(_list('Recent workshop log', [f'- {r["created_at"]}: {_cell(r["note"])}' + (f' — {_cell(r["measurements"])}' if r['measurements'] else '') for r in workshop]))

    decisions = db.rows('SELECT title,decision,alternatives,rationale,created_at FROM decision_log WHERE project_id=? ORDER BY id DESC LIMIT 12', (pid,))
    lines.extend(_list('Decisions', [f'- {r["created_at"]} · **{_cell(r["title"])}:** {_cell(r["decision"])}' + (f' — rationale: {_cell(r["rationale"])}' if r['rationale'] else '') for r in decisions]))

    failures = db.rows('SELECT title,symptom,cause,fix,lesson,updated_at FROM failure_lessons WHERE project_id=? ORDER BY id DESC LIMIT 12', (pid,))
    lines.extend(_list('Failures and lessons', [f'- {r["updated_at"]} · **{_cell(r["title"])}:** {_cell(r["symptom"])}; cause: {_cell(r["cause"] or "unknown")}; fix: {_cell(r["fix"] or "not recorded")}; lesson: {_cell(r["lesson"] or "not recorded")}' for r in failures]))

    documents = db.rows('SELECT title,kind,status,created_at FROM engineering_docs WHERE project_id=? ORDER BY id DESC LIMIT 20', (pid,))
    lines.extend(_list('Sage project documents', [f'- {r["created_at"]} · **{_cell(r["title"])}** ({_cell(r["kind"])} · {_cell(r["status"])})' for r in documents]))
    return '\n'.join(lines).strip()


def _path(project):
    name = re.sub(r'[^A-Za-z0-9]+', '-', str(project.get('name') or 'Project')).strip('-')[:60] or 'Project'
    return f'{FOLDER}/Project {int(project["id"])} - {name}.md'


def sync_project(project_id):
    """Update only Sage's marked project section; never delete a vault file or user-authored surrounding text."""
    vault = vault_io.current()
    if vault is None or not vault.readable():
        return {'ok': False, 'error': 'No readable engineering vault is connected.'}
    project = db.rows('SELECT * FROM projects WHERE id=?', (int(project_id),))
    if not project:
        return {'ok': False, 'error': 'Project not found.'}
    try:
        result = vault.upsert_managed_section(_path(project[0]), 'PROJECT_RECORD', _render(project[0]))
        return {'ok': True, **result}
    except Exception as exc:
        return {'ok': False, 'error': str(exc)}


def sync_all():
    """Refresh all project records. Existing notes outside Sage's managed sections are preserved."""
    vault = vault_io.current()
    if vault is None or not vault.readable():
        return {'ok': False, 'synced': 0, 'error': 'No readable engineering vault is connected.'}
    if not vault.os_writable():
        return {'ok': False, 'synced': 0, 'warning': 'The Sage account cannot write to the connected vault.'}
    projects = db.rows('SELECT * FROM projects ORDER BY id')
    synced, created, unchanged, errors = 0, 0, 0, []
    for project in projects:
        try:
            result = sync_project(project['id'])
            if result.get('ok'):
                synced += 1
                created += bool(result.get('created'))
                unchanged += bool(result.get('unchanged'))
            else:
                errors.append(f'{project["name"]}: {result.get("error", "write failed")}'[:240])
        except Exception as exc:
            errors.append(f'{project["name"]}: {exc}'[:240])
    return {'ok': not errors, 'synced': synced, 'created': created, 'unchanged': unchanged, 'errors': errors[:10]}
