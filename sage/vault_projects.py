"""Keep project records and immutable work artifacts organized in the connected Obsidian vault."""
import json
import re
from pathlib import Path

from . import config, db, kaneo, vault_io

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
    board = kaneo.progress(pid, wait=False)
    if board:      # Kaneo owns progress: the note links to it instead of repeating it
        project = dict(project, next_action=kaneo.next_action(pid, project.get('next_action'), wait=False))
    lines = [
        '---', f'sage_project_id: {pid}', 'type: sage-project', '---', '',
        f'# {project["name"]}', '',
        '## Project status', '',
        f'- **Status:** {_cell(project.get("status") or "active")}',
        f'- **Priority:** {_cell(project.get("priority") or "medium")}',
        f'- **Due:** {_cell(project.get("due_date") or "Not set")}',
        f'- **Next action:** {_cell(project.get("next_action") or "Not set")}',
        '', '## Goal', '', (project.get('description') or 'No project description recorded.'), '',
        '## Operating rules', '', (project.get('autonomy_rules') or 'No additional autonomy rules recorded.'), '',
        '## Progress (Kaneo)' if board else '## Tasks', '',
    ]
    if board:
        counts = ', '.join(f'{n} {_cell(s)}' for s, n in board['columns'].items()) or 'no tasks yet'
        lines.append(f'Progress lives in Kaneo ({config.KANEO_URL}): {counts}; {board["overdue"]} overdue.' + (' (Kaneo was unreachable; last known.)' if board['stale'] else ''))
        tasks = []
    for task in tasks:
        state = str(task.get('status') or 'todo')
        check = 'x' if state == 'done' else ' '
        task_link = _task_note_path(project, task).removesuffix('.md')
        lines.append(f'- [{check}] [[{task_link}|{_cell(task.get("title"))}]] — {state}')
    if not tasks and not board:
        lines.append('No tasks recorded yet.')
    if len(tasks) > 24:
        lines.append(f'- Sage has paused automatic work: this project contains {len(tasks)} tasks. Review and split its scope before resuming.')
    lines.append('')

    state = db.rows('SELECT summary,open_loops,next_step,updated_at FROM project_state WHERE project_id=?', (pid,))
    if state:
        try:
            loops = json.loads(state[0]['open_loops'] or '[]')
        except (ValueError, TypeError):
            loops = []
        lines.extend(_list('Current state of play', [state[0]['summary'], f"- **Next step:** {state[0]['next_step'] or 'Not set'}", *[f'- **Open loop:** {loop}' for loop in loops[:12]], f"- Updated: {state[0]['updated_at']}"]))

    folder = _folder(project)
    lines.extend(['## Project files', '', f'- Code index: [[{folder}/Code/README]]', f'- Deliverables index: [[{folder}/Deliverables/README]]', f'- Source files index: [[{folder}/Source Files/README]]', f'- Design, prototype, CAD and electronics history: [[{folder}/Design Records]]', ''])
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


def _safe_slug(value, fallback):
    return re.sub(r'[^A-Za-z0-9]+', '-', str(value or '')).strip('-')[:72] or fallback


def _archive_bytes(vault, subfolder, name, content, copied, unchanged):
    if content is None:
        return None
    result = vault.archive_file(f'{subfolder}/{Path(str(name)).name}', content)
    (unchanged if result.get('unchanged') else copied).append(result['path'])
    return result['path']


def _archive_design_history(vault, project_id, copied, unchanged):
    """Archive every linked prototype/CAD/electronics revision and build a linked Markdown catalog."""
    records = []
    project_rows = db.rows('SELECT id,name FROM projects WHERE id=?', (project_id,))
    if not project_rows:
        return
    project = project_rows[0]
    data = config.DATA.resolve()
    mesh_root = (data / 'engineering' / 'openscad' / 'meshes').resolve()

    def file_record(kind, title, version, date, detail, links):
        link_text = ', '.join(f'[[{path}|{label}]]' for label, path in links if path)
        records.append(f'### {title} — v{version}\n\n- **Type:** {kind}\n- **Saved:** {_cell(date)}\n- **Details:** {_cell(detail)}\n- **Files:** {link_text or "No files were available to archive."}')

    # Uploaded/source engineering assets and each preserved revision.
    for asset in db.rows('SELECT id,name,stored_name,sha256,metadata_json,created_at FROM engineering_assets WHERE project_id=? ORDER BY id', (project_id,)):
        slug = _safe_slug(asset['name'], f"Asset-{asset['id']}")
        directory = f'Source Files/Assets/{slug}-{asset["id"]}'
        source = (data / 'engineering' / 'assets' / Path(asset['stored_name']).name).resolve()
        links = []
        saved = _archive_source(vault, _folder(project), directory,
                                Path(asset['name']).name, source,
                                (data / 'engineering' / 'assets',))
        if saved:
            path = saved['path']; (unchanged if saved.get('unchanged') else copied).append(path)
            links.append((Path(path).name, path))
        records.append(f'### {asset["name"]} — source file\n\n- **Type:** Imported project asset\n- **Saved:** {_cell(asset["created_at"])}\n- **SHA-256:** `{_cell(asset["sha256"])}`\n- **Details:** {_cell(asset.get("metadata_json", "{}"))}\n- **Files:** ' + (', '.join(f'[[{p}|{label}]]' for label, p in links) or 'No source file was available.'))
        for revision in db.rows('SELECT version,name,stored_name,sha256,notes,created_at FROM design_versions WHERE project_id=? AND asset_id=? ORDER BY version', (project_id, asset['id'])):
            rev_source = (data / 'engineering' / 'versions' / Path(revision['stored_name']).name).resolve()
            result = _archive_source(vault, _folder(project), directory,
                                     f'v{revision["version"]}-{Path(revision["name"]).name}', rev_source,
                                     (data / 'engineering' / 'versions',))
            paths = []
            if result:
                path = result['path']; (unchanged if result.get('unchanged') else copied).append(path)
                paths.append((Path(path).name, path))
            file_record('Design file revision', revision['name'], revision['version'], revision['created_at'],
                        revision.get('notes') or 'No revision notes recorded.', paths)

    for design in db.rows('SELECT id,title FROM prototype_designs WHERE project_id=? ORDER BY id', (project_id,)):
        slug = _safe_slug(design['title'], f"Prototype-{design['id']}") + f'-{design["id"]}'
        subdir = f'Source Files/Prototypes/{slug}'
        for version in db.rows('SELECT * FROM prototype_versions WHERE design_id=? ORDER BY version', (design['id'],)):
            links = []
            try:
                plan = json.loads(version.get('plan_json') or '{}')
            except (TypeError, ValueError):
                plan = {}
            artifacts = [
                (f'v{version["version"]}-plan.json', version['plan_json'].encode('utf-8')),
                (f'v{version["version"]}-firmware.txt', version['firmware'].encode('utf-8')),
                (f'v{version["version"]}-schematic-spec.json', version['schematic_json'].encode('utf-8')),
                (f'v{version["version"]}-schematic.svg', (version.get('schematic_svg') or '').encode('utf-8')),
                (f'v{version["version"]}-model.clay', version['openscad_source'].encode('utf-8')),
            ]
            for name, content in artifacts:
                if content.strip():
                    path = _archive_bytes(vault, f'{_folder(project)}/{subdir}', name, content, copied, unchanged)
                    if path: links.append((name, path))
            if version.get('mesh_name'):
                mesh = (mesh_root / Path(version['mesh_name']).name).resolve()
                result = _archive_source(vault, _folder(project), subdir,
                                         f'v{version["version"]}-model.stl', mesh, (mesh_root,))
                if result:
                    (unchanged if result.get('unchanged') else copied).append(result['path'])
                    links.append((f'v{version["version"]}-model.stl', result['path']))
            parts = [str(plan.get('summary') or version.get('prompt') or 'No design summary recorded.')]
            if plan.get('target'):
                parts.append('target: ' + str(plan['target']))
            components = [str(item.get('name') or item.get('ref') or '') for item in (plan.get('components') or [])[:12] if isinstance(item, dict)]
            if components:
                parts.append('candidate components: ' + ', '.join(components))
            if plan.get('assumptions'):
                parts.append('assumptions: ' + '; '.join(str(item) for item in plan['assumptions'][:5]))
            if version.get('notes'):
                parts.append('revision notes: ' + str(version['notes']))
            parts.extend(['model render: ' + (version.get('render_error') or 'successful'),
                          'schematic render: ' + (version.get('schematic_error') or 'successful')])
            detail = '; '.join(parts)
            file_record('Coordinated prototype package', design['title'], version['version'], version['created_at'], detail, links)

    for design in db.rows('SELECT id,title FROM openscad_designs WHERE project_id=? ORDER BY id', (project_id,)):
        slug = _safe_slug(design['title'], f"CAD-{design['id']}") + f'-{design["id"]}'
        subdir = f'Source Files/3D Models/{slug}'
        versions = db.rows('SELECT * FROM openscad_versions WHERE design_id=? ORDER BY version', (design['id'],))
        for version in versions:
            links = []
            path = _archive_bytes(vault, f'{_folder(project)}/{subdir}',
                                  f'v{version["version"]}.clay', version['source'].encode('utf-8'), copied, unchanged)
            if path: links.append((f'v{version["version"]}.clay', path))
            if version.get('mesh_name'):
                mesh = (mesh_root / Path(version['mesh_name']).name).resolve()
                result = _archive_source(vault, _folder(project), subdir,
                                         f'v{version["version"]}.stl', mesh, (mesh_root,))
                if result:
                    (unchanged if result.get('unchanged') else copied).append(result['path'])
                    links.append((f'v{version["version"]}.stl', result['path']))
            drawing = db.rows('SELECT svg,dimensions_json,render_error FROM openscad_drawings WHERE version_id=?', (version['id'],))
            if drawing and drawing[0].get('svg'):
                path = _archive_bytes(vault, f'{_folder(project)}/Source Files/Drawings/{slug}',
                                      f'3d-v{version["version"]}.svg', drawing[0]['svg'].encode('utf-8'), copied, unchanged)
                if path: links.append((f'3D drawing v{version["version"]}', path))
            detail = f'{version.get("prompt") or "No design prompt recorded."}; {version.get("notes") or "No revision notes."}; dimensions: {drawing[0].get("dimensions_json", "not recorded") if drawing else "not generated"}; model render: {version.get("render_error") or "successful"}; drawing: {drawing[0].get("render_error") or "available" if drawing else "not generated"}'
            file_record('3D model', design['title'], version['version'], version['created_at'], detail, links)

    for design in db.rows('SELECT id,title FROM schematic_designs WHERE project_id=? ORDER BY id', (project_id,)):
        slug = _safe_slug(design['title'], f"Schematic-{design['id']}") + f'-{design["id"]}'
        subdir = f'Source Files/Electronics/{slug}'
        for version in db.rows('SELECT * FROM schematic_versions WHERE design_id=? ORDER BY version', (design['id'],)):
            links = []
            path = _archive_bytes(vault, f'{_folder(project)}/{subdir}',
                                  f'v{version["version"]}.svg', version['svg'].encode('utf-8'), copied, unchanged)
            if path: links.append((f'v{version["version"]}.svg', path))
            path = _archive_bytes(vault, f'{_folder(project)}/{subdir}',
                                  f'v{version["version"]}-spec.json', version['spec_json'].encode('utf-8'), copied, unchanged)
            if path: links.append((f'v{version["version"]} specification', path))
            file_record('Electronics schematic', design['title'], version['version'], version['created_at'],
                        version.get('prompt') or 'No schematic prompt recorded.', links)

    note = ['# Project design and prototype history', '',
            'Each record keeps the saved revision, its original design details, and links to the archived source files. Sage adds new archive files without replacing existing files.',
            '', *(records or ['No linked prototypes, 3D models, electronics schematics, or versioned design files have been saved yet.'])]
    vault.upsert_managed_section(f'{_folder(project)}/Design Records.md',
                                 'DESIGN_HISTORY', '\n'.join(note))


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
        model = workspace / 'projects' / str(project_id) / 'tasks' / f'task_{task["id"]}_model.clay'
        if model.exists():
            slug = re.sub(r'[^A-Za-z0-9]+', '-', task['title']).strip('-')[:70] or f'Task-{task["id"]}'
            save('Code', f'Task {task["id"]} - {slug}.clay', model)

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

    try:
        _archive_design_history(vault, int(project_id), copied, unchanged)
    except Exception as exc:
        errors.append(f'Design history: {exc}'[:240])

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


def archive_after_design_change(project_id):
    """Refresh a linked project's vault archive after saving a design revision."""
    if not project_id:
        return {'ok': True, 'skipped': True}
    try:
        result = archive_project(int(project_id))
        if not result.get('ok'):
            db.log_action('vault.project_archive', {'project_id': int(project_id)}, 'warning',
                          '; '.join(result.get('errors') or [result.get('error', 'Project archive did not complete')])[:500])
        return result
    except Exception as exc:
        db.log_action('vault.project_archive', {'project_id': int(project_id)}, 'warning', str(exc)[:500])
        return {'ok': False, 'error': str(exc)}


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
                archived = archive_project(project['id'])
                errors.extend(f'{project["name"]}: {error}'[:240] for error in archived.get('errors', []))
                if not archived.get('ok') and archived.get('error'):
                    errors.append(f'{project["name"]}: {archived["error"]}'[:240])
            else:
                errors.append(f'{project["name"]}: {result.get("error", "write failed")}'[:240])
        except Exception as exc:
            errors.append(f'{project["name"]}: {exc}'[:240])
    return {'ok': not errors, 'synced': synced, 'created': created, 'unchanged': unchanged, 'errors': errors[:10]}
