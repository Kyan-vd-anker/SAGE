"""Keep project records and immutable work artifacts organized in the connected Obsidian vault."""
import json
import re
from pathlib import Path

from . import config, db, vault_io

FOLDER = 'Sage Projects'


def _cell(value):
    return str(value or '').replace('|', '\\|').replace('\r', ' ').replace('\n', ' ').strip()


def _list(title, values, empty='Nothing recorded yet.'):
    lines = [f'## {title}', '']
    lines.extend(values or [empty])
    lines.append('')
    return lines


def _task_note_path(project, task):
    return f'{_folder(project)}/Tasks/Task {int(task["id"])}.md'


def _task_note(project, task):
    title = str(task.get('title') or f'Task {task["id"]}')
    lines = [
        '---', f'sage_project_id: {int(project["id"])}', f'sage_task_id: {int(task["id"])}', 'type: sage-project-task', '---', '',
        f'# {title}', '', f'- **Project:** [[{_path(project).removesuffix(".md")}|{project["name"]}]]',
        f'- **Status:** {_cell(task.get("status") or "todo")}',
        f'- **Assigned to:** {_cell(task.get("assignee") or "unassigned")}',
    ]
    if task.get('kind'):
        lines.append(f'- **Kind:** {_cell(task["kind"])}')
    lines.extend(['', '## Task description', '', task.get('description') or 'No additional description.', ''])
    if task.get('acceptance'):
        lines.extend(['## Completion criteria', '', task['acceptance'], ''])
    if task.get('blocked_reason'):
        lines.extend(['## Blocked', '', task['blocked_reason'], ''])
    if task.get('result_summary'):
        lines.extend(['## Result', '', task['result_summary'], ''])
    return '\n'.join(lines).strip()


def _archive_links(project, subfolder):
    """Read child index links so the project note can link directly to every archived file."""
    vault = vault_io.current()
    if vault is None or not vault.readable():
        return []
    try:
        content = vault.read_text(f'{_folder(project)}/{subfolder}/README.md')
    except (OSError, vault_io.VaultError, vault_io.ReadOnlyVaultError):
        return []
    links = []
    for line in content.splitlines():
        match = re.match(r'^\s*-\s*\[([^]]+)\]\(<([^>]+)>\)\s*$', line)
        if match:
            label, target = match.groups()
            links.append(f'- [{label}](<{subfolder}/{target}>)')
    return links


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
        task_link = _task_note_path(project, task).removesuffix('.md')
        lines.append(f'- [{check}] [[{task_link}|{_cell(task.get("title"))}]] — {state}')
    if not tasks:
        lines.append('No tasks recorded yet.')
    if len(tasks) > 24:
        lines.append(f'- Sage has paused automatic work: this project contains {len(tasks)} tasks. Review and split its scope before resuming.')
    lines.append('')

    folder = _folder(project)
    lines.extend(['## Project files', '', f'- Code index: [[{folder}/Code/README]]', f'- Deliverables index: [[{folder}/Deliverables/README]]', f'- Source files index: [[{folder}/Source Files/README]]', ''])
    for subfolder, label in (('Code', 'Code files'), ('Deliverables', 'Deliverables'), ('Source Files', 'Source files')):
        lines.extend(_list(label, _archive_links(project, subfolder), 'No files archived yet.'))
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
    name = str(project.get('name') or 'Project').strip()
    filename = re.sub(r'[\\/:*?"<>|\[\]]+', '-', name).rstrip(' .') or f'Project {int(project["id"])}'
    return f'{_folder(project)}/{filename}.md'


def _legacy_path(project):
    return f'{_folder(project)}/Project.md'


def _folder(project):
    name = re.sub(r'[^A-Za-z0-9]+', '-', str(project.get('name') or 'Project')).strip('-')[:60] or 'Project'
    return f'{FOLDER}/Project {int(project["id"])} - {name}'


def _archive_source(vault, folder, subfolder, name, source, roots):
    """Copy one app-owned artifact under strict roots; preserve the source and any prior vault version."""
    path = Path(source).resolve()
    if not any(_inside(path, root) for root in roots):
        return None
    try:
        if not path.is_file() or path.stat().st_size > 25_000_000:
            return None
        safe_name = Path(str(name)).name
        if not safe_name or safe_name.startswith('.'):
            return None
        return vault.archive_file(f'{folder}/{subfolder}/{safe_name}', path.read_bytes())
    except (OSError, ValueError, vault_io.VaultError, vault_io.ReadOnlyVaultError):
        raise


def _inside(path, root):
    try:
        path = Path(path).resolve()
        root = Path(root).resolve()
        path.relative_to(root)
        return True
    except (ValueError, OSError):
        return False


def archive_project(project_id):
    """Copy task deliverables, generated code, project documents and CAD assets to a project folder. Never removes source or vault files."""
    vault = vault_io.current()
    project = db.rows('SELECT * FROM projects WHERE id=?', (int(project_id),))
    if not project:
        return {'ok': False, 'error': 'Project not found.'}
    if vault is None or not vault.readable() or not vault.os_writable():
        return {'ok': False, 'error': 'The connected engineering vault is not writable.'}
    project = project[0]
    folder = _folder(project)
    copied, unchanged, errors = [], [], []
    workspace = config.WORKSPACE.resolve()
    data = config.DATA.resolve()
    roots = (workspace, data / 'engineering' / 'assets', data / 'engineering' / 'versions', config.VAULT.resolve())

    def save(subfolder, name, path):
        try:
            result = _archive_source(vault, folder, subfolder, name, path, roots)
            if result:
                (unchanged if result.get('unchanged') else copied).append(result['path'])
        except Exception as exc:
            errors.append(f'{name}: {exc}'[:240])

    for task in db.rows('SELECT id,title FROM tasks WHERE project_id=? ORDER BY sort_order,id', (int(project_id),)):
        artifact = workspace / 'projects' / str(project_id) / 'tasks' / f'task_{task["id"]}_result.md'
        if artifact.exists():
            slug = re.sub(r'[^A-Za-z0-9]+', '-', task['title']).strip('-')[:70] or f'Task-{task["id"]}'
            save('Deliverables', f'Task {task["id"]} - {slug}.md', artifact)

    code_root = (workspace / 'engineering' / 'code').resolve()
    for code in db.rows('SELECT id,name,directory FROM code_projects WHERE project_id=? ORDER BY id', (int(project_id),)):
        directory = Path(code['directory']).resolve()
        if not _inside(directory, code_root):
            errors.append(f'{code["name"]}: code folder is outside Sage workspace')
            continue
        slug = re.sub(r'[^A-Za-z0-9]+', '-', code['name']).strip('-')[:60] or f'Code-{code["id"]}'
        code_folder = f'Code/{slug}-{code["id"]}'
        for item in db.rows('SELECT filename,relative_path FROM code_files WHERE project_id=? ORDER BY id', (code['id'],)):
            source = Path(item['relative_path']).resolve()
            if not _inside(source, directory):
                errors.append(f'{item["filename"]}: code file is outside its generated project folder')
                continue
            save(code_folder, item['filename'], source)

    for doc in db.rows('SELECT id,title,file_path,metadata_json FROM engineering_docs WHERE project_id=? ORDER BY id', (int(project_id),)):
        source = Path(doc['file_path'])
        if source.exists():
            slug = re.sub(r'[^A-Za-z0-9]+', '-', doc['title']).strip('-')[:70] or f'Document-{doc["id"]}'
            save('Deliverables', f'Document {doc["id"]} - {slug}{source.suffix}', source)
        try:
            metadata = json.loads(doc.get('metadata_json') or '{}')
        except (ValueError, TypeError):
            metadata = {}
        for key in ('docx_path', 'plot'):
            extra = metadata.get(key)
            if extra:
                extra_path = Path(extra)
                if not extra_path.is_absolute():
                    extra_path = source.parent / extra_path
                if not extra_path.exists():
                    continue
                save('Deliverables', f'Document {doc["id"]} - {extra_path.name}', extra_path)

    for asset in db.rows('SELECT id,name,stored_name FROM engineering_assets WHERE project_id=? ORDER BY id', (int(project_id),)):
        source = (data / 'engineering' / 'assets' / Path(asset['stored_name']).name).resolve()
        if source.exists():
            save('Source Files', f'Asset {asset["id"]} - {Path(asset["name"]).name}', source)

    for version in db.rows('SELECT id,name,version,stored_name FROM design_versions WHERE project_id=? ORDER BY id', (int(project_id),)):
        source = (data / 'engineering' / 'versions' / Path(version['stored_name']).name).resolve()
        if source.exists():
            save('Source Files', f'Design {version["id"]} - {Path(version["name"]).name} v{version["version"]}{source.suffix}', source)

    for calculation in db.rows('SELECT id,operation,file_path FROM engineering_calculations WHERE project_id=? ORDER BY id', (int(project_id),)):
        if calculation['file_path']:
            source = Path(calculation['file_path'])
            if source.exists():
                slug = re.sub(r'[^A-Za-z0-9]+', '-', calculation['operation']).strip('-')[:50] or 'Calculation'
                save('Deliverables', f'Calculation {calculation["id"]} - {slug}{source.suffix}', source)

    def links_for(subfolder):
        items = []
        for path in copied + unchanged:
            try:
                rel = Path(path).relative_to(Path(folder) / subfolder).as_posix()
            except ValueError:
                continue
            items.append(f'- [{Path(rel).name}](<{rel}>)')
        return items

    for subfolder, links in (('Code', links_for('Code')), ('Deliverables', links_for('Deliverables')), ('Source Files', links_for('Source Files'))):
        try:
            body = '# ' + subfolder + '\n\n' + ('\n'.join(links) if links else 'No files archived yet.') + '\n'
            vault.upsert_managed_section(f'{folder}/{subfolder}/README.md', 'ARCHIVED_FILES', body)
        except Exception as exc:
            errors.append(f'{subfolder} index: {exc}'[:240])

    synced = sync_project(project_id)
    if not synced.get('ok'):
        errors.append(synced.get('error', 'Could not update project record.'))
    return {'ok': not errors, 'folder': folder, 'copied': copied, 'unchanged': unchanged, 'errors': errors[:20]}


def sync_project(project_id):
    """Update only Sage's marked project section; never delete a vault file or user-authored surrounding text."""
    vault = vault_io.current()
    if vault is None or not vault.readable():
        return {'ok': False, 'error': 'No readable engineering vault is connected.'}
    project = db.rows('SELECT * FROM projects WHERE id=?', (int(project_id),))
    if not project:
        return {'ok': False, 'error': 'Project not found.'}
    try:
        project = project[0]
        tasks = db.rows('SELECT * FROM tasks WHERE project_id=? ORDER BY sort_order,id', (int(project_id),))
        for task in tasks:
            vault.upsert_managed_section(_task_note_path(project, task), 'PROJECT_TASK', _task_note(project, task))
        for child in ('Code', 'Deliverables', 'Source Files'):
            child_path = f'{_folder(project)}/{child}/README.md'
            try:
                vault.stat(child_path)
            except FileNotFoundError:
                try:
                    vault.create_text(child_path, f'# {child}\n\nFiles are copied here when project work is archived.\n')
                except FileExistsError:
                    pass
        result = vault.upsert_managed_section(_path(project), 'PROJECT_RECORD', _render(project))
        legacy_path = _legacy_path(project)
        if legacy_path.casefold() != _path(project).casefold():
            try:
                legacy = vault.read_text(legacy_path)
                if '<!-- SAGE:MANAGED:PROJECT_RECORD:START -->' in legacy:
                    new_note = Path(_path(project)).stem
                    link = f'# Project note renamed\n\nOpen the project note: [[{_folder(project)}/{new_note}]].'
                    vault.upsert_managed_section(legacy_path, 'PROJECT_RECORD', link)
            except (OSError, vault_io.VaultError, vault_io.ReadOnlyVaultError):
                pass
        return {'ok': True, **result, 'task_notes': len(tasks)}
    except Exception as exc:
        return {'ok': False, 'error': str(exc)}


def sync_all():
    """Refresh all project records. Existing notes outside Sage's managed sections are preserved."""
    vault = vault_io.current()
    if vault is None or not vault.readable():
        return {'ok': False, 'synced': 0, 'error': 'No readable engineering vault is connected.'}
    if not vault.os_writable():
        return {'ok': False, 'synced': 0, 'warning': 'The Sage account cannot write to the connected vault.'}
    projects = db.rows("SELECT * FROM projects WHERE status!='deleted' ORDER BY id")
    synced, created, unchanged, errors = 0, 0, 0, []
    for project in projects:
        try:
            result = sync_project(project['id'])
            if result.get('ok'):
                synced += 1
                created += bool(result.get('created'))
                unchanged += bool(result.get('unchanged'))
                if project.get('status') == 'completed':
                    archived = archive_project(project['id'])
                    errors.extend(f'{project["name"]}: {error}'[:240] for error in archived.get('errors', []))
            else:
                errors.append(f'{project["name"]}: {result.get("error", "write failed")}'[:240])
        except Exception as exc:
            errors.append(f'{project["name"]}: {exc}'[:240])
    return {'ok': not errors, 'synced': synced, 'created': created, 'unchanged': unchanged, 'errors': errors[:10]}
