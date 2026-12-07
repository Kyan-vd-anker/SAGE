import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sage import config, db, planner


class ResearchTaskTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        p = patch.multiple(config, DATA=root, DB_PATH=root / 'test.db', VAULT=root / 'vault', WORKSPACE=root / 'workspace')
        p.start()
        self.addCleanup(p.stop)
        db.init()
        project_id = db.execute('INSERT INTO projects(name,created_at,autonomy_rules) VALUES(?,?,?)', ('Rocket', db.now(), 'x' * 600))
        self.task = planner.create_task('Compare motor options', 'd' * 600, assignee='sage', project_id=project_id, kind='research')
        planner.create_task('Order parts', 'Later.', assignee='user', project_id=project_id, kind='doc')      # keeps the project open after the research task
        self.job = db.rows('SELECT * FROM jobs WHERE id=?', (planner.queue_task(self.task['id']),))[0]

    def test_query_is_short_and_has_no_project_rules(self):
        query = planner._research_query({'title': 'Compare motor options', 'description': 'd' * 600})
        self.assertLessEqual(len(query), 200)
        self.assertTrue(query.startswith('Compare motor options.'))

    def test_no_search_results_is_not_recorded_as_the_deliverable(self):
        answer = json.dumps({'status': 'complete', 'summary': 'Compared the options.', 'deliverable': 'Motor A is lighter.', 'acceptance': [], 'follow_ups': [], 'needs_user': ''})
        for found in ({'sources': [], 'summary': 'No usable search results were returned.'}, RuntimeError('offline')):
            with self.subTest(found=found), patch('sage.jobs.is_idle', return_value=True), patch('sage.llm.chat', return_value=answer) as model, \
                    patch('sage.research.search_with_config', side_effect=found if isinstance(found, Exception) else None, return_value=found):
                planner.run_task(self.job)
            model.assert_called()      # the task was done as ordinary AI work
            deliverable = json.dumps(db.rows('SELECT * FROM tasks WHERE id=?', (self.task['id'],))[0])
            self.assertNotIn('No usable search results', deliverable)


    def test_reply_that_is_not_json_is_repaired_once(self):
        good = json.dumps({'status': 'complete', 'summary': 'Compared.', 'deliverable': 'Motor A is lighter.', 'acceptance': [], 'follow_ups': [], 'needs_user': ''})
        with patch('sage.jobs.is_idle', return_value=True), patch('sage.llm.chat', side_effect=['status: "complete" -- not json', good]) as model,                 patch('sage.research.search_with_config', return_value={}):
            planner.run_task(self.job)
        self.assertEqual(model.call_count, 2)
        self.assertEqual(db.rows('SELECT status FROM tasks WHERE id=?', (self.task['id'],))[0]['status'], 'done')


if __name__ == '__main__':
    unittest.main()
