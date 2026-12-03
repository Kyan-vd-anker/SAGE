import json
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

from sage import config, db, kaneo

KEY = 'k-secret-123'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        p = patch.multiple(config, DATA=root, DB_PATH=root / 'sage.db', VAULT=root / 'vault', WORKSPACE=root / 'workspace',
                           KANEO_URL='http://kaneo.test', KANEO_API_KEY=KEY, KANEO_WORKSPACE_ID='ws1')
        p.start()
        self.addCleanup(p.stop)
        db.init()
        kaneo._cache.clear()

    def project(self, name='Rocket', status='active'):
        return db.execute("INSERT INTO projects(name,description,status,priority,due_date,next_action,created_at) VALUES(?,'',?,'medium',NULL,'',?)", (name, status, db.now()))


class ClientTests(Base):
    def test_unconfigured(self):
        with patch.object(config, 'KANEO_URL', ''):
            self.assertFalse(kaneo.configured())
            self.assertIsNone(kaneo.ensure_board(self.project()))
            self.assertIsNone(kaneo.progress(1))

    def test_request_sends_bearer_and_errors_never_leak_the_key(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"ok": 1}'
        opener = MagicMock()
        opener.open.return_value = response
        with patch('sage.kaneo.urllib.request.build_opener', return_value=opener):
            self.assertEqual(kaneo._request('/project'), {'ok': 1})
        request = opener.open.call_args[0][0]
        self.assertEqual(request.get_header('Authorization'), 'Bearer ' + KEY)
        self.assertEqual(request.full_url, 'http://kaneo.test/api/project')
        opener.open.side_effect = urllib.error.HTTPError('http://kaneo.test', 500, 'boom ' + KEY, {}, None)
        with patch('sage.kaneo.urllib.request.build_opener', return_value=opener):
            with self.assertRaises(RuntimeError) as caught:
                kaneo._request('/project')
        self.assertNotIn(KEY, str(caught.exception))

    def test_redirects_are_refused(self):
        self.assertIsNone(kaneo._NoRedirect().redirect_request(None, None, 302, '', {}, 'http://evil'))

    def test_create_project_builds_slug_and_needs_an_id(self):
        with patch.object(kaneo, '_request', return_value={'id': 'p1'}) as req:
            kaneo.create_project('Rocket Motor v2!')
        body = req.call_args[0][2]
        self.assertEqual((body['slug'], body['workspaceId']), ('rocket-motor-v2', 'ws1'))
        self.assertTrue(body['icon'])
        with patch.object(kaneo, '_request', return_value={'id': 'p1'}) as req:
            kaneo.create_project('!!!')
        self.assertEqual(req.call_args[0][2]['slug'], 'project')
        with patch.object(kaneo, '_request', return_value={}):
            with self.assertRaises(RuntimeError):
                kaneo.create_project('x')

    def test_create_and_move_task(self):
        with patch.object(kaneo, '_request', return_value={}) as req:
            kaneo.create_task('p1', 'Wire it', priority='high')
            kaneo.move_task('t1', 'done')
        self.assertEqual(req.call_args_list[0][0][:2], ('/task/p1', 'POST'))
        self.assertEqual(req.call_args_list[0][0][2]['priority'], 'high')
        self.assertEqual(req.call_args_list[1][0], ('/task/status/t1', 'PUT', {'status': 'done'}))
        with self.assertRaises(ValueError):
            kaneo.create_task('p1', 'x', priority='asap')

    def test_list_tasks_accepts_a_flat_list_or_a_board(self):
        with patch.object(kaneo, '_request', return_value=[{'title': 'a', 'status': 'todo'}]):
            self.assertEqual(kaneo.list_tasks('p')[0]['title'], 'a')
        board = {'columns': [{'slug': 'doing', 'tasks': [{'title': 'b'}]}, {'id': 'done', 'tasks': [{'title': 'c', 'status': 'done'}]}]}
        with patch.object(kaneo, '_request', return_value=board):
            self.assertEqual([t['status'] for t in kaneo.list_tasks('p')], ['doing', 'done'])
        with patch.object(kaneo, '_request', return_value={'unexpected': True}):
            self.assertEqual(kaneo.list_tasks('p'), [])


class ReviewFixTests(Base):
    def test_real_board_shape_final_columns_and_pagination(self):
        pages = [{'data': {'columns': [{'slug': 'to-do', 'tasks': [{'id': '1', 'title': 'a'}]}, {'slug': 'shipped', 'isFinal': True, 'tasks': [{'id': '2', 'title': 'b'}]}]},
                  'pagination': {'totalPages': 2}},
                 {'data': {'columns': [{'slug': 'to-do', 'tasks': [{'id': '3', 'title': 'c'}]}]}, 'pagination': {'totalPages': 2}}]
        with patch.object(kaneo, '_request', side_effect=pages) as req:
            tasks = kaneo.list_tasks('p')
        self.assertEqual([t['title'] for t in tasks], ['a', 'b', 'c'])
        self.assertEqual(req.call_count, 2)
        pid = self.project()
        db.execute('UPDATE projects SET kaneo_project_id=? WHERE id=?', ('k1', pid))
        with patch.object(kaneo, 'list_tasks', return_value=tasks):
            board = kaneo.progress(pid)
        self.assertEqual((board['open'], board['done']), (2, 1))      # 'shipped' counts as done because its column is final

    def test_prompt_building_never_waits_on_kaneo(self):
        pid = self.project()
        db.execute('UPDATE projects SET kaneo_project_id=? WHERE id=?', ('k1', pid))
        with patch.object(kaneo, 'list_tasks', side_effect=AssertionError('network')), patch.object(kaneo, 'in_background') as bg:
            self.assertIsNone(kaneo.progress(pid, wait=False))
            kaneo.progress(pid, wait=False)
        bg.assert_called_once()      # one refresh in flight, not one per message

    def test_reconcile_stops_at_first_failure_and_runs_one_pass_at_a_time(self):
        self.project('A'), self.project('B'), self.project('C')
        with patch.object(kaneo, 'list_projects', side_effect=RuntimeError('down')) as lp:
            kaneo.reconcile()
        self.assertEqual(lp.call_count, 1)
        kaneo._recon_lock.acquire()
        try:
            with patch.object(kaneo, 'list_projects') as lp:
                self.assertEqual(kaneo.reconcile(), 0)
            lp.assert_not_called()
        finally:
            kaneo._recon_lock.release()

    def test_slug_is_short_and_unique_per_project_and_names_do_not_share_boards(self):
        with patch.object(kaneo, '_request', return_value={'id': 'p'}) as req:
            kaneo.create_project('A very long project name that goes on and on', '7')
        self.assertEqual(req.call_args[0][2]['slug'], 'a-very-long-project-name-7')
        a, b = self.project('Rocket'), self.project('Rocket')
        with patch.object(kaneo, 'list_projects', return_value=[{'id': 'k1', 'name': 'Rocket'}]), patch.object(kaneo, 'create_project', return_value={'id': 'k2'}):
            self.assertEqual(kaneo.ensure_board(a), 'k1')
            self.assertEqual(kaneo.ensure_board(b), 'k2')

    def test_workspace_id_is_required_to_count_as_configured(self):
        with patch.object(config, 'KANEO_WORKSPACE_ID', ''):
            self.assertFalse(kaneo.configured())


class BoardTests(Base):
    def test_ensure_board_creates_and_links_once(self):
        pid = self.project()
        with patch.object(kaneo, 'list_projects', return_value=[]), patch.object(kaneo, 'create_project', return_value={'id': 'k1'}) as create:
            self.assertEqual(kaneo.ensure_board(pid), 'k1')
            self.assertEqual(kaneo.ensure_board(pid), 'k1')
        self.assertEqual(create.call_count, 1)
        self.assertEqual(db.rows('SELECT kaneo_project_id FROM projects WHERE id=?', (pid,))[0]['kaneo_project_id'], 'k1')

    def test_existing_kaneo_project_is_linked_not_duplicated(self):
        pid = self.project('Rocket')
        with patch.object(kaneo, 'list_projects', return_value=[{'id': 'k9', 'name': ' rocket '}]), patch.object(kaneo, 'create_project') as create:
            self.assertEqual(kaneo.ensure_board(pid), 'k9')
        create.assert_not_called()

    def test_inactive_projects_get_no_board(self):
        with patch.object(kaneo, 'create_project') as create, patch.object(kaneo, 'list_projects', return_value=[]):
            self.assertIsNone(kaneo.ensure_board(self.project(status='completed')))
            self.assertIsNone(kaneo.ensure_board(999))
        create.assert_not_called()

    def test_kaneo_errors_leave_the_project_unlinked(self):
        pid = self.project()
        with patch.object(kaneo, 'list_projects', side_effect=RuntimeError('down')):
            self.assertIsNone(kaneo.ensure_board(pid))
        self.assertFalse(db.rows('SELECT kaneo_project_id FROM projects WHERE id=?', (pid,))[0]['kaneo_project_id'])

    def test_concurrent_ensure_creates_one_board(self):
        pid = self.project()
        calls = []

        def slow_create(name, *a):
            calls.append(name)
            time.sleep(0.2)
            return {'id': 'k1'}
        with patch.object(kaneo, 'list_projects', return_value=[]), patch.object(kaneo, 'create_project', side_effect=slow_create):
            threads = [threading.Thread(target=kaneo.ensure_board, args=(pid,)) for _ in range(2)]
            [t.start() for t in threads]
            [t.join() for t in threads]
        self.assertEqual(len(calls), 1)

    def test_reconcile_creates_for_all_and_retries_after_failure(self):
        a, b = self.project('A'), self.project('B')
        self.project('Old', status='completed')
        with patch.object(kaneo, 'list_projects', side_effect=RuntimeError('down')):
            self.assertEqual(kaneo.reconcile(), 0)
        ids = iter(['k1', 'k2'])
        with patch.object(kaneo, 'list_projects', return_value=[]), patch.object(kaneo, 'create_project', side_effect=lambda n, *a: {'id': next(ids)}):
            self.assertEqual(kaneo.reconcile(), 2)
            self.assertEqual(kaneo.reconcile(), 0)


class ProgressTests(Base):
    def linked(self):
        pid = self.project()
        db.execute('UPDATE projects SET kaneo_project_id=? WHERE id=?', ('k1', pid))
        return pid

    def test_counts_and_next_tasks(self):
        pid = self.linked()
        tasks = [{'id': '1', 'title': 'low one', 'status': 'todo', 'priority': 'low'},
                 {'id': '2', 'title': 'urgent', 'status': 'doing', 'priority': 'urgent', 'dueDate': '2000-01-01'},
                 {'id': '3', 'title': 'shipped', 'status': 'done', 'priority': 'high'}]
        with patch.object(kaneo, 'list_tasks', return_value=tasks):
            result = kaneo.progress(pid)
        self.assertEqual((result['open'], result['done'], result['overdue']), (2, 1, 1))
        self.assertEqual(result['next'][0]['title'], 'urgent')
        self.assertFalse(result['stale'])

    def test_cache_then_stale_copy_when_kaneo_fails(self):
        pid = self.linked()
        with patch.object(kaneo, 'list_tasks', return_value=[{'title': 'a', 'status': 'todo'}]) as lt:
            kaneo.progress(pid)
            kaneo.progress(pid)
        self.assertEqual(lt.call_count, 1)
        kaneo._cache['k1'] = (time.time() - 120, kaneo._cache['k1'][1])
        with patch.object(kaneo, 'list_tasks', side_effect=RuntimeError('down')):
            self.assertTrue(kaneo.progress(pid)['stale'])

    def test_none_when_unlinked_or_failing_cold(self):
        self.assertIsNone(kaneo.progress(self.project()))
        pid = self.linked()
        with patch.object(kaneo, 'list_tasks', side_effect=RuntimeError('down')):
            self.assertIsNone(kaneo.progress(pid))

    def test_odd_task_shapes_do_not_crash(self):
        pid = self.linked()
        with patch.object(kaneo, 'list_tasks', return_value=[{}, {'title': None, 'status': None, 'dueDate': 5}]):
            self.assertEqual(kaneo.progress(pid)['open'], 2)


class ReaderTests(Base):
    BOARD = {'columns': {'todo': 1}, 'open': 1, 'done': 0, 'overdue': 0, 'stale': False, 'source': 'kaneo',
             'next': [{'title': 'Order motor', 'status': 'todo', 'priority': 'high', 'due': '', 'id': '1'}]}

    def test_next_action_prefers_kaneo_and_falls_back(self):
        pid = self.project()
        with patch.object(kaneo, 'progress', return_value=self.BOARD):
            self.assertEqual(kaneo.next_action(pid, 'old'), 'Order motor')
        with patch.object(kaneo, 'progress', return_value=None):
            self.assertEqual(kaneo.next_action(pid, 'old'), 'old')

    def test_failed_fetches_are_cached_so_chat_is_not_slowed(self):
        pid = self.project()
        db.execute('UPDATE projects SET kaneo_project_id=? WHERE id=?', ('k1', pid))
        with patch.object(kaneo, 'list_tasks', side_effect=RuntimeError('down')) as lt:
            kaneo.progress(pid)
            kaneo.progress(pid)
        self.assertEqual(lt.call_count, 1)

    def test_profile_line_and_vault_note_use_kaneo(self):
        from sage import userprofile, vault_projects
        pid = self.project('Rocket')
        with patch.object(kaneo, 'progress', return_value=self.BOARD):
            self.assertIn('next: Order motor', userprofile._projects_line())
            note = vault_projects._render(db.rows('SELECT * FROM projects WHERE id=?', (pid,))[0])
        self.assertIn('## Progress (Kaneo)', note)
        self.assertIn('1 todo', note)
        self.assertIn('Order motor', note)


class ModuleTests(Base):
    def setUp(self):
        super().setUp()
        import importlib.util
        spec = importlib.util.spec_from_file_location('kaneo_module', Path(__file__).resolve().parent.parent / 'sage' / 'addons' / 'kaneo' / 'module.py')
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.pid = self.project('Rocket')
        db.execute('UPDATE projects SET kaneo_project_id=? WHERE id=?', ('k1', self.pid))

    def test_unconfigured_everywhere(self):
        with patch.object(config, 'KANEO_URL', ''):
            for text in (self.mod._report(), self.mod._add_task({'project': 'Rocket', 'title': 'x'}),
                         self.mod._move_task({}), self.mod._import()):
                self.assertIn('not set up', text)
            self.assertEqual(self.mod._brief(), [])

    def test_report_names_the_project_and_unknown_projects(self):
        board = dict(ReaderTests.BOARD)
        with patch.object(kaneo, 'progress', return_value=board):
            self.assertIn('Rocket: 1 open', self.mod._report('rock'))
        self.assertIn('No active project', self.mod._report('nothing'))

    def test_add_task_goes_to_the_linked_board_and_validates_priority(self):
        with patch.object(kaneo, 'create_task') as create:
            self.assertIn('Added', self.mod._add_task({'project': 'Rocket', 'title': 'Order motor', 'priority': 'high'}))
        self.assertEqual(create.call_args[0][:2], ('k1', 'Order motor'))
        with patch.object(kaneo, 'create_task', side_effect=ValueError('bad priority')):
            self.assertIn('Could not add', self.mod._add_task({'project': 'Rocket', 'title': 'x', 'priority': 'asap'}))
        self.assertIn('title', self.mod._add_task({'project': 'Rocket', 'title': ' '}))

    def test_move_task_is_exact_about_which_task_and_which_column(self):
        tasks = [{'id': 't1', 'title': 'Order motor', 'status': 'todo'}, {'id': 't2', 'title': 'Order fins', 'status': 'doing'}]
        with patch.object(kaneo, 'list_tasks', return_value=tasks), patch.object(kaneo, 'move_task') as move:
            self.assertIn('More than one', self.mod._move_task({'project': 'Rocket', 'task': 'order', 'column': 'done'}))
            self.assertIn('Unknown column', self.mod._move_task({'project': 'Rocket', 'task': 'motor', 'column': 'limbo'}))
            self.assertIn('No task matches', self.mod._move_task({'project': 'Rocket', 'task': 'zzz', 'column': 'done'}))
            move.assert_not_called()
            self.assertIn('Moved', self.mod._move_task({'project': 'Rocket', 'task': 'motor', 'column': 'Done'}))
        move.assert_called_once_with('t1', 'done')

    def test_show_falls_back_to_text_without_the_screen_module(self):
        with patch.object(kaneo, 'progress', return_value=ReaderTests.BOARD), patch.object(self.mod.modules, 'has_tool', return_value=False):
            self.assertIn('Rocket', self.mod._show({}))
        with patch.object(kaneo, 'progress', return_value=ReaderTests.BOARD), patch.object(self.mod.modules, 'has_tool', return_value=True), \
                patch.object(self.mod.modules, 'run_tool', return_value='Showing text.') as run:
            self.mod._show({})
        self.assertEqual(run.call_args[0][1]['kind'], 'text')

    def test_brief_lists_overdue_work(self):
        with patch.object(kaneo, 'progress', return_value=dict(ReaderTests.BOARD, overdue=2)):
            self.assertEqual(self.mod._brief(), ['Kaneo: 2 overdue task(s) in Rocket.'])

    def test_register_defines_every_tool(self):
        names = []
        api = MagicMock()
        api.tool.side_effect = lambda name, *a, **k: names.append(name)
        self.mod.register(api)
        self.assertEqual(set(names), {'project_progress', 'add_board_task', 'move_board_task', 'show_progress_on_screen', 'import_projects_to_kaneo'})


class ImportTests(Base):
    def test_import_links_sage_projects_and_creates_vault_ones_idempotently(self):
        self.project('Rocket')
        active = Path(self.tmp.name) / 'Active'
        (active / 'Drone').mkdir(parents=True)
        (active / 'Lamp.md').write_text('x')
        (active / '.obsidian').mkdir()
        (active / 'notes.txt').write_text('x')
        ids = iter(f'k{i}' for i in range(10))
        with patch.object(kaneo, 'list_projects', return_value=[]), patch.object(kaneo, 'create_project', side_effect=lambda n, *a: {'id': next(ids)}):
            first = kaneo.import_projects(active)
            second = kaneo.import_projects(active)
        self.assertEqual(first['created'], 3)
        self.assertEqual(first['skipped'], 2)
        self.assertEqual(second['created'], 0)
        names = {r['name'] for r in db.rows("SELECT name FROM projects")}
        self.assertTrue({'Rocket', 'Drone', 'Lamp'} <= names)
        self.assertEqual(len(db.rows("SELECT id FROM projects WHERE lower(name)='drone'")), 1)


if __name__ == '__main__':
    unittest.main()
