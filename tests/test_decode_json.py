import unittest

from sage import jobs


class DecodeJson(unittest.TestCase):
    def test_latex_backslashes_in_a_string_survive(self):
        data = jobs.decode_json(r'''```json
{"status": "complete", "deliverable": "TNI 45^\circ\\text{C} and \epsilon", "needs_user": ""}
```''')
        self.assertEqual(data['status'], 'complete')
        self.assertEqual(data['deliverable'], r'TNI 45^\circ\text{C} and \epsilon')

    def test_valid_json_unchanged(self):
        self.assertEqual(jobs.decode_json(r'{"a": "x\ny"}'), {'a': 'x\ny'})


if __name__ == '__main__':
    unittest.main()
