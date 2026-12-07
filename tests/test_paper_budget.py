import unittest

from sage import jobs


class FitEvidence(unittest.TestCase):
    def test_big_evidence_fits_and_keeps_every_file(self):
        evidence = {'tasks': [], 'jobs': [{'id': 1, 'title': 't', 'result': 'x' * 50000}],
                    'task_artifacts': [{'path': f'f{i}.md', 'content': 'y' * 30000} for i in range(10)]}
        text = jobs._fit_evidence(evidence, 60000)
        self.assertLessEqual(len(text), 60000)
        for i in range(10):
            self.assertIn(f'f{i}.md', text)
        self.assertNotIn('x' * 100, text)

    def test_small_evidence_unchanged(self):
        evidence = {'jobs': [], 'task_artifacts': [{'path': 'a.md', 'content': 'short'}]}
        self.assertIn('short', jobs._fit_evidence(evidence, 60000))


if __name__ == '__main__':
    unittest.main()
