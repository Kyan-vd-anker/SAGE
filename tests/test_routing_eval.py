import json
import unittest
from pathlib import Path
from unittest.mock import patch

from sage import evals, llm

CASES = Path(__file__).resolve().parents[1] / 'evals' / 'routing.json'


class RoutingEvalTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(CASES.read_text(encoding='utf-8'))

    def test_case_file_is_well_formed(self):
        ids = [c['id'] for c in self.data['cases']]
        self.assertEqual(len(ids), len(set(ids)))
        for case in self.data['cases']:
            self.assertIn(case['expect'], evals.LANES, case['id'])
            self.assertTrue(case['text'].strip(), case['id'])
        self.assertGreaterEqual(len(ids), 50)

    def test_routing_accuracy_does_not_drop_below_the_recorded_bar(self):
        results = [evals.run_routing_case(c) for c in self.data['cases']]
        report = evals.routing_report(results)
        self.assertGreaterEqual(report['accuracy'], self.data['min_accuracy'],
                                [r['note'] for r in results if not r['pass']])
        # only cases explicitly tagged as known gaps may miss
        unexpected = [r['id'] for r in results if not r['pass'] and 'known-gap' not in r['tags']]
        self.assertEqual(unexpected, [])

    def test_lanes_are_graded_by_name_not_model(self):
        # two lanes sharing one model must still be told apart
        with patch.object(llm, 'MODEL', 'same'), patch.object(llm, 'CODING_MODEL', 'same'):
            self.assertEqual(llm.lane_for_request('hi'), 'fast')
            self.assertEqual(llm.lane_for_request('Write a Python function to add'), 'deep')
            self.assertEqual(llm.model_for_request('hi'), llm.model_for_request('Write a Python function to add'))

    def test_model_for_request_maps_the_lane(self):
        for text, tools in (('hi', False), ('Fix this bug in my script', False), ('Solve for x in 2x+3=11', False), ('what is on my calendar', True)):
            lane = llm.lane_for_request(text, tools)
            expected = {'fast': llm.MODEL, 'deep': llm.CODING_MODEL, 'reasoning': llm.REASONING_MODEL}[lane]
            self.assertEqual(llm.model_for_request(text, tools), expected)

    def test_live_mode_times_each_lane_with_a_stubbed_model(self):
        case = {'id': 'x', 'text': 'hi', 'expect': 'fast', 'tags': []}
        with patch.object(llm, 'chat', return_value='hello') as chat:
            out = evals.run_routing_case(case, live=True)
        self.assertTrue(out['pass'] and out['live_ok'])
        self.assertEqual(chat.call_args.kwargs['model'], llm.MODEL)
        with patch.object(llm, 'chat', side_effect=RuntimeError('offline')):
            out = evals.run_routing_case(case, live=True)
        self.assertFalse(out['live_ok'])
        self.assertTrue(out['pass'])    # a dead model does not change the routing verdict


if __name__ == '__main__':
    unittest.main()
