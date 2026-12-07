import unittest

from sage import jobs

# shape of a real model reply: double fence, LaTeX with single backslashes (^\circ) mixed with escaped ones (\\text), emoji, nested lists
REAL = r'''````
```json
{
  "status": "complete",
  "summary": "Predicted strain of 33.3% which meets the >30% target.",
  "deliverable": "Determine if TNI of $45^\circ\\text{C}$ (baseline $30^\circ\\text{C}$) keeps strain ($>30\\%$).\n\n| **Predicted TNI** | $30^\circ\\text{C}$ | $45^\circ\\text{C}$ | ✅ Met |\n\n$$\\epsilon_{new} \\approx 35\\% \\times \\frac{1.0}{1.05}$$",
  "acceptance": [{"criterion": "TNI within 40-50°C", "met": true}],
  "follow_ups": [{"title": "Plan", "kind": "planning", "assignee": "Lab Team", "priority": "high"}],
  "needs_user": ""
}
```
````'''


class DecodeJson(unittest.TestCase):
    def test_real_shaped_reply(self):
        data = jobs.decode_json(REAL)
        self.assertEqual(data['status'], 'complete')
        self.assertIn(r'45^\circ\text{C}', data['deliverable'])
        self.assertEqual(data['needs_user'], '')

    def test_valid_json_unchanged(self):
        self.assertEqual(jobs.decode_json(r'{"a": "x\ny"}'), {'a': 'x\ny'})


if __name__ == '__main__':
    unittest.main()
