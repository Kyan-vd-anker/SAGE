import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from sage import commands, config, db, kaneo, planner


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        p = patch.multiple(config, DATA=root, DB_PATH=root / 'sage.db', VAULT=root / 'vault', WORKSPACE=root / 'workspace')
        p.start()
        self.addCleanup(p.stop)
        db.init()
        planner._last_deadline_check = 0.0
        self.pid = db.execute("INSERT INTO projects(name,description,status,priority,due_date,next_action,created_at) VALUES('Rocket','',?,'medium',NULL,'',?)", ('active', db.now()))

    def task(self, title, assignee='sage', kind='doc', minutes=60):
        return db.execute("INSERT INTO tasks(project_id,title,description,status,priority,created_at,assignee,kind,estimate_minutes) VALUES(?,?,'','todo','medium',?,?,?,?)",
                          (self.pid, title, db.now(), assignee, kind, minutes))

    def status(self, tid):
        return db.rows('SELECT * FROM tasks WHERE id=?', (tid,))[0]


class Guards(Base):
    def test_switching_on_moves_user_tasks_to_sage_and_skips_physical(self):
        mine, solder = self.task('Decide colour', 'user', 'decision'), self.task('Solder it', 'user', 'physical')
        planner.set_autonomous(self.pid, True)
        self.assertEqual(self.status(mine)['assignee'], 'sage')
        self.assertEqual(self.status(solder)['status'], 'done')
        view = planner.plan_view()
        self.assertEqual(view['needs_you'], [])
        self.assertEqual(view['mine'], [])

    def test_user_tasks_refused_in_autonomous_project(self):
        planner.set_autonomous(self.pid, True)
        with self.assertRaises(ValueError):
            planner.create_task('Buy glue', assignee='user', project_id=self.pid)
        tid = self.task('Write notes')
        with self.assertRaises(ValueError):
            planner.update_task(tid, assignee='user')

    def test_followups_never_go_to_user(self):
        planner.set_autonomous(self.pid, True)
        parent = self.status(self.task('Parent'))
        project = db.rows('SELECT * FROM projects WHERE id=?', (self.pid,))[0]
        self.assertEqual(planner._add_followups(parent, project, [{'title': 'Wire up the board', 'kind': 'physical'}]), [])
        made = planner._add_followups(parent, project, [{'title': 'Review notes', 'assignee': 'user'}])
        self.assertEqual(self.status(made[0])['assignee'], 'sage')

    def test_other_projects_unchanged(self):
        self.assertEqual(planner.create_task('Buy glue', assignee='user', project_id=self.pid)['assignee'], 'user')


class Exhausted(Base):
    def test_todo_that_failed_three_times_becomes_blocked(self):
        tid = self.task('Stuck')
        db.execute('UPDATE tasks SET attempts=3 WHERE id=?', (tid,))
        ok = self.task('Fine')
        planner.housekeeping()
        self.assertEqual(self.status(tid)['status'], 'blocked')
        self.assertEqual(self.status(ok)['status'], 'todo')


class DeleteTask(Base):
    def test_delete_cancels_its_job_and_clears_dependencies(self):
        a, b = self.task('A'), self.task('B')
        db.execute('UPDATE tasks SET depends_on=? WHERE id=?', ('[%d]' % a, b))
        jid = planner.queue_task(a)
        planner.delete_task(a)
        self.assertEqual(db.rows('SELECT status FROM jobs WHERE id=?', (jid,))[0]['status'], 'cancelled')
        self.assertEqual(db.rows('SELECT id FROM tasks WHERE id=?', (a,)), [])
        self.assertEqual(self.status(b)['depends_on'], '[]')


class NeverBlocks(Base):
    def finish(self, tid, status='blocked'):
        job = db.rows('SELECT * FROM jobs WHERE id=?', (planner.queue_task(tid),))[0]
        task = db.rows('SELECT * FROM tasks WHERE id=?', (tid,))[0]
        project = db.rows('SELECT * FROM projects WHERE id=?', (self.pid,))[0]
        planner._finish(job, task, project, status, 'summary', 'deliverable', 'reason')

    def test_autonomous_redoes_then_gives_up(self):
        planner.set_autonomous(self.pid, True)
        tid = self.task('Hard one')
        for expected in ('todo', 'todo', 'done'):
            self.finish(tid)
            self.assertEqual(self.status(tid)['status'], expected)
        self.assertIn('Gave up', self.status(tid)['result_summary'])

    def test_normal_project_still_blocks(self):
        tid = self.task('Hard one')
        self.finish(tid)
        self.assertEqual(self.status(tid)['status'], 'blocked')


class KaneoCards(Base):
    def setUp(self):
        super().setUp()
        db.execute("UPDATE projects SET kaneo_project_id='b1' WHERE id=?", (self.pid,))
        for target, value in (('configured', True),):
            p = patch.object(kaneo, target, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def test_card_created_then_moved(self):
        tid = self.task('Write notes')
        with patch.object(kaneo, 'create_task', return_value={'id': 'c1'}) as create, patch.object(kaneo, 'move_task') as move:
            kaneo.sync_tasks()
            create.assert_called_once()
            self.assertEqual(self.status(tid)['kaneo_task_id'], 'c1')
            kaneo.sync_tasks()
            move.assert_not_called()
            db.execute("UPDATE tasks SET status='doing' WHERE id=?", (tid,))
            kaneo.sync_tasks()
            move.assert_called_once_with('c1', 'in-progress')

    def test_finished_task_without_card_is_not_added(self):
        tid = self.task('Old')
        db.execute("UPDATE tasks SET status='done' WHERE id=?", (tid,))
        with patch.object(kaneo, 'create_task') as create:
            kaneo.sync_tasks()
        create.assert_not_called()


class Deadlines(Base):
    def setUp(self):
        super().setUp()
        planner.set_autonomous(self.pid, True)

    def at(self, days):
        return (date.today() + timedelta(days=days)).isoformat()

    def test_statuses_from_project_due_date(self):
        self.task('Big', minutes=600)          # 600 min needs 3 days at 240/day
        planner.set_deadline(self.pid, self.at(10))
        self.assertEqual(planner.deadline_status(self.pid)['status'], 'on_track')
        planner.set_deadline(self.pid, self.at(1))
        self.assertEqual(planner.deadline_status(self.pid)['status'], 'at_risk')
        planner.set_deadline(self.pid, self.at(-1))
        self.assertEqual(planner.deadline_status(self.pid)['status'], 'overdue')
        self.assertEqual([d['name'] for d in planner.deadline_report()], ['Rocket'])

    def test_no_deadline_is_none(self):
        self.assertIsNone(planner.deadline_status(self.pid))

    def test_kaneo_date_wins_and_sage_moves_it(self):
        self.task('Big', minutes=600)
        planner.set_deadline(self.pid, self.at(30))
        board = {'dues': [(self.at(0), 'k1'), (self.at(1), 'k2')], 'open': 2}
        with patch.object(kaneo, 'progress', return_value=board), patch.object(kaneo, 'set_due') as set_due:
            self.assertEqual(planner.deadline_status(self.pid)['deadline'], self.at(1))
            self.assertEqual(planner.deadline_status(self.pid)['status'], 'at_risk')
            planner.deadline_check(force=True)
        set_due.assert_called_once_with('k2', self.at(2))
        self.assertEqual(db.rows('SELECT due_date FROM projects WHERE id=?', (self.pid,))[0]['due_date'], self.at(2))

    def test_overdue_deadline_pushed_out(self):
        self.task('Big', minutes=600)
        board = {'dues': [(self.at(-3), 'k1')], 'open': 1}
        with patch.object(kaneo, 'progress', return_value=board), patch.object(kaneo, 'set_due') as set_due:
            planner.deadline_check(force=True)
        set_due.assert_called_once_with('k1', self.at(2))


class Chat(Base):
    def test_chat_makes_autonomous_with_deadline(self):
        reply = commands.handle('make Rocket autonomous by 2030-01-02')
        self.assertIn('autonomous', reply)
        row = db.rows('SELECT autonomous,due_date FROM projects WHERE id=?', (self.pid,))[0]
        self.assertEqual((row['autonomous'], row['due_date']), (1, '2030-01-02'))
        commands.handle('set the deadline for Rocket to 2030-02-03')
        self.assertEqual(db.rows('SELECT due_date FROM projects WHERE id=?', (self.pid,))[0]['due_date'], '2030-02-03')


if __name__ == '__main__':
    unittest.main()
