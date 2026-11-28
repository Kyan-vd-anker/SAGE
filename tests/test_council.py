import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sage import config, council, db, extra_tools, llm, routes

MARKERS = {'chair': 'SEAT: Chair', 'solver_a': 'SEAT: Solver A', 'solver_b': 'SEAT: Solver B', 'skeptic': 'SEAT: Skeptic',
           'verifier': 'SEAT: Verifier', 'judge': 'SEAT: Judge', 'safety': 'SEAT: Safety officer',
           'electronics': 'SEAT: Electronics and firmware specialist'}
QUESTION = 'How do I size the series resistor for an LED on a 5 V supply at 10 mA?'


def chair(specialists=('safety',)):
    return json.dumps({'restated': 'Size a series resistor.', 'success_criteria': ['LED current about 10 mA'], 'constraints': ['5 V supply'],
                       'unknowns': ['LED forward voltage'], 'research_queries': ['LED series resistor'], 'specialists': list(specialists)})


def verifier(*checks):
    return json.dumps({'checks': [{'claim': claim, 'expression': expression, 'claimed': claimed, 'unit': 'ohm'} for claim, expression, claimed in checks]})


def judge(verdict='settled', answer='Use about 300 ohm.', open_issues=(), failed=(), settled=('The supply is 5 V',), specialists=()):
    return json.dumps({'verdict': verdict, 'answer': answer, 'confidence': 'high', 'settled_points': list(settled), 'open_issues': list(open_issues),
                       'failed_ideas': list(failed), 'dissent': '', 'unverified': [], 'specialists_next': list(specialists)})


class Panel:
    """Scripted seats. A reply is a string, or a list of strings handed out one per call (the last one repeats)."""
    def __init__(self, **replies):
        self.replies = {'chair': chair(), 'verifier': verifier(('R = (5-2)/0.01', '(5-2)/0.01', 300)), 'judge': judge()}
        self.replies.update(replies)
        self.calls = []

    def __call__(self, messages, **kwargs):
        text = messages[-1]['content']
        instruction = text.rsplit('\n\n', 1)[-1]
        seat = next(key for key, marker in MARKERS.items() if marker in instruction)
        self.calls.append((seat, text, kwargs))
        self.before(seat)
        reply = self.replies.get(seat, f'{seat} reply')
        if isinstance(reply, list):
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        return reply

    def before(self, seat):
        pass

    def seats(self):
        return [call[0] for call in self.calls]


class CouncilTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        for patcher in (patch.multiple(config, DATA=root, DB_PATH=root / 'sage.db', VAULT=root / 'vault', WORKSPACE=root / 'workspace',
                                       WEB_SEARCH_ENABLED=False),
                        patch('sage.council.jobs.is_idle', return_value=True), patch('sage.council.library.search', return_value=[])):
            patcher.start()
            self.addCleanup(patcher.stop)
        db.init()

    def start(self, passes=None, question=QUESTION):
        started = council.start(question, passes)
        return started, db.rows('SELECT * FROM jobs WHERE id=?', (started['job_id'],))[0]

    def run_council(self, panel, passes=None):
        started, job = self.start(passes)
        with patch('sage.council.llm.chat', side_effect=panel):
            council.run_job(job)
        return council.describe(started['run_id']), started, job

    # ---- the calculator
    def test_the_calculator_accepts_arithmetic_and_rejects_everything_else(self):
        self.assertEqual(council.safe_eval('(5-2)/0.01'), 300.0)
        self.assertEqual(council.safe_eval('sqrt(16) + 2^3'), 12.0)
        self.assertAlmostEqual(council.safe_eval('pi * 2**2'), 12.566370614, places=6)
        for bad in ('__import__("os")', 'open("x")', '1 + a', '2 ** 1000', 'x.y', '[1, 2]', '', '1/0', 'sqrt(-1)', '(-8) ** 0.5', 'abs(1, 2, 3, 4)',
                    "'a' * 3", 'sin=3', '9' * 300):
            with self.assertRaises(ValueError, msg=bad):
                council.safe_eval(bad)

    def test_a_check_compares_the_claimed_value_with_the_computed_one(self):
        status = lambda **item: council._run_check({'claim': 'x', **item})['status']
        self.assertEqual(status(expression='2*3', claimed=6), 'pass')
        self.assertEqual(status(expression='2*3', claimed='6.1'), 'pass')          # within 2%
        self.assertEqual(status(expression='2*3', claimed=7), 'fail')
        self.assertEqual(status(expression='2*3'), 'computed')
        self.assertEqual(status(expression='2 ** ', claimed=6), 'error')

    # ---- starting
    def test_starting_validates_and_queues_a_background_job(self):
        with self.assertRaises(ValueError):
            council.start('too short')
        with self.assertRaises(ValueError):
            council.start(QUESTION, 9)
        started, job = self.start()
        self.assertEqual(job['kind'], 'council')
        self.assertEqual(json.loads(job['result'])['run_id'], started['run_id'])
        self.assertEqual(started['max_passes'], config.COUNCIL_MAX_PASSES)
        self.assertEqual(council.describe()['status'], 'queued')
        for _ in range(council.MAX_ACTIVE_RUNS - 1):
            council.start(QUESTION)
        with self.assertRaises(ValueError):
            council.start(QUESTION)

    # ---- running
    def test_a_settled_problem_finishes_in_one_pass_and_writes_a_report(self):
        panel = Panel(judge=judge(specialists=('electronics',)))
        result, started, job = self.run_council(panel)

        self.assertEqual(result['status'], 'settled')
        self.assertEqual(result['passes_done'], 1)
        self.assertEqual(result['answer'], 'Use about 300 ohm.')
        self.assertEqual(panel.seats(), ['chair', 'solver_a', 'solver_b', 'skeptic', 'safety', 'verifier', 'judge'])
        solver_text = panel.calls[1][1]
        self.assertTrue(solver_text.startswith('PROBLEM (from the user):'))            # shared brief first, the seat's own instruction last
        self.assertTrue(solver_text.endswith(council._solver_a_instruction()))
        self.assertIn('background', {key for key, value in panel.calls[1][2].items() if value is True})
        self.assertIn('PASS: R = (5-2)/0.01', council._check_text(json.loads(db.rows('SELECT state_json FROM council_runs')[0]['state_json'])['checks']['1']))
        self.assertEqual(db.rows('SELECT status FROM jobs WHERE id=?', (job['id'],))[0]['status'], 'completed')
        self.assertIn('Use about 300 ohm.', Path(result['report_file']).read_text(encoding='utf-8'))

    def test_a_second_pass_sees_a_ledger_not_the_whole_transcript(self):
        panel = Panel(judge=[judge('not_settled', 'Maybe 220 ohm.', open_issues=('LED forward voltage is unknown',), failed=('Assume a 0 V LED drop',),
                                   specialists=('electronics',)),
                             judge('settled', 'Use about 300 ohm for a 2 V LED.')])
        result, *_ = self.run_council(panel)

        self.assertEqual((result['status'], result['passes_done']), ('settled', 2))
        self.assertEqual(panel.seats().count('chair'), 1)                              # framing and research happen once
        second_solver = [text for seat, text, _ in panel.calls if seat == 'solver_a'][1]
        self.assertIn('LEDGER FROM THE PREVIOUS PASS', second_solver)
        self.assertIn('LED forward voltage is unknown', second_solver)
        self.assertIn('Assume a 0 V LED drop', second_solver)
        self.assertIn("Solver B's previous answer", second_solver)
        self.assertEqual(panel.seats().count('electronics'), 1)                        # the Judge asked for it in pass 2 only
        self.assertEqual(panel.seats().count('safety'), 2)                             # the safety officer sits on every pass

    def test_a_failed_check_overrules_a_judge_that_says_settled(self):
        wrong = verifier(('R = (5-2)/0.01', '(5-2)/0.01', 400))
        right = verifier(('R = (5-2)/0.01', '(5-2)/0.01', 300))
        result, *_ = self.run_council(Panel(verifier=[wrong, right], judge=judge()), passes=2)
        run = db.rows('SELECT state_json FROM council_runs')[0]
        history = json.loads(run['state_json'])['history']
        self.assertEqual(history[0]['verdict'], 'not_settled')
        self.assertIn('Verifier check failed', history[0]['open_issues'][0])
        self.assertEqual((result['status'], result['passes_done']), ('settled', 2))

    def test_a_failed_check_on_the_last_pass_is_reported_not_hidden(self):
        wrong = verifier(('R = (5-2)/0.01', '(5-2)/0.01', 400))
        result, *_ = self.run_council(Panel(verifier=wrong, judge=judge()), passes=1)
        self.assertEqual(result['status'], 'unsettled')
        self.assertEqual(result['confidence'], 'low')
        self.assertIn('Verifier check failed', result['unverified'][0])

    def test_a_council_going_round_in_circles_stops_as_stuck(self):
        stuck = judge('not_settled', 'Still unsure.', open_issues=('The LED forward voltage is unknown',))
        result, *_ = self.run_council(Panel(judge=stuck), passes=5)
        self.assertEqual((result['status'], result['passes_done']), ('stuck', 2))
        self.assertEqual(result['answer'], 'Still unsure.')                            # it still reports its best answer

    def test_the_pass_limit_ends_an_unsettled_council(self):
        replies = [judge('not_settled', 'A', open_issues=('LED forward voltage unknown',)),
                   judge('not_settled', 'B', open_issues=('Supply ripple under load matters',))]
        result, *_ = self.run_council(Panel(judge=replies), passes=2)
        self.assertEqual((result['status'], result['passes_done']), ('unsettled', 2))

    def test_unusable_judge_output_is_never_taken_as_settled(self):
        panel = Panel(judge='no json here')
        result, *_ = self.run_council(panel, passes=1)
        self.assertEqual(panel.seats().count('judge'), 2)                              # one retry
        self.assertEqual(result['status'], 'unsettled')
        self.assertIn('did not return a usable verdict', result['open_issues'][0])

    def test_an_interrupted_council_resumes_at_the_seat_it_was_in(self):
        class Interrupting(Panel):
            interrupted = False

            def before(self, seat):
                if seat == 'skeptic' and not self.interrupted:
                    self.interrupted = True
                    raise llm.BackgroundInterrupted()

        panel = Interrupting()
        started, job = self.start()
        with patch('sage.council.llm.chat', side_effect=panel):
            with self.assertRaises(llm.BackgroundInterrupted):
                council.run_job(job)
            self.assertEqual(council.describe(started['run_id'])['status'], 'queued')
            council.run_job(job)
        self.assertEqual(council.describe(started['run_id'])['status'], 'settled')
        self.assertEqual(panel.seats().count('chair'), 1)                              # finished seats are not repeated
        self.assertEqual(panel.seats().count('solver_a'), 1)
        self.assertEqual(panel.seats().count('skeptic'), 2)                            # only the interrupted one ran again

    def test_a_cancelled_council_stops_before_the_next_seat(self):
        started, job = self.start()

        class Cancelling(Panel):
            def before(self, seat):
                if seat == 'chair':
                    council.cancel(started['run_id'])

        panel = Cancelling()
        with patch('sage.council.llm.chat', side_effect=panel):
            council.run_job(job)
        self.assertEqual(panel.seats(), ['chair'])
        self.assertEqual(council.describe(started['run_id'])['status'], 'cancelled')
        self.assertEqual(db.rows('SELECT status FROM jobs WHERE id=?', (job['id'],))[0]['status'], 'cancelled')

    def test_running_out_of_time_still_reports_something(self):
        started, job = self.start()
        state = json.loads(db.rows('SELECT state_json FROM council_runs')[0]['state_json'])
        state['elapsed'] = 10 ** 6
        db.execute('UPDATE council_runs SET state_json=? WHERE id=?', (json.dumps(state), started['run_id']))
        panel = Panel()
        with patch('sage.council.llm.chat', side_effect=panel):
            council.run_job(job)
        self.assertEqual(panel.calls, [])
        result = council.describe(started['run_id'])
        self.assertEqual(result['status'], 'out_of_time')
        self.assertTrue(db.rows('SELECT report FROM council_runs')[0]['report'])

    # ---- the ways in
    def test_routes_and_tools_reach_the_council(self):
        handled, started = routes.post('/api/council', {'question': QUESTION, 'max_passes': 2})
        self.assertTrue(handled)
        self.assertEqual(started['max_passes'], 2)
        self.assertEqual(routes.get('/api/council', {})[1][0]['id'], started['run_id'])
        self.assertEqual(routes.get(f"/api/council/{started['run_id']}", {})[1]['status'], 'queued')
        self.assertEqual(routes.post(f"/api/council/{started['run_id']}/cancel", {})[1]['status'], 'cancelled')
        self.assertIn('convene_council', extra_tools.NAMES)
        tool = extra_tools.run('convene_council', {'question': QUESTION})
        self.assertEqual(extra_tools.run('council_status', {})['id'], tool['run_id'])
        self.assertEqual(extra_tools.run('council_status', {'id': tool['run_id'], 'cancel': True})['status'], 'cancelled')


if __name__ == '__main__':
    unittest.main()
