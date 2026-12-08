import unittest

from sage import openscad

BROKEN = '''5mm
let w = 80
let base = box(w, 120, 60)
let phone = box(70, 140, 7)
let clamp_r = 5
let base = base.move(0, 0, 0)
let phone = phone.move(0, 0, 20)
let base = base.union(phone)
let base = base.difference(cyl(clamp_r, 200))
assert base.closed
print base.bbox
'''


class FixCommonMistakes(unittest.TestCase):
    def test_the_reported_script_is_repaired(self):
        fixed = openscad._fix_common_mistakes(BROKEN)
        lines = fixed.splitlines()
        self.assertEqual(lines[0], 'units mm')
        self.assertEqual(sum(line.startswith('let base') for line in lines), 1)      # later lets became reassignments
        self.assertIn('base = base.move(0, 0, 0)', fixed)
        self.assertIn('base = (base + phone)', fixed)
        self.assertIn('base = (base - cyl(clamp_r, 200))', fixed)
        self.assertEqual(lines[-1], 'part result = base')                            # a script with no part gets one

    def test_valid_scripts_are_unchanged(self):
        ok = 'units mm\nlet w = 40\npart plate = box(w, 30, 5) - cyl(4, 20).move(z=-5)\nassert plate.closed\n'
        self.assertEqual(openscad._fix_common_mistakes(ok), ok.rstrip('\n'))

    def test_translate_becomes_move(self):
        self.assertIn('.move(1, 2, 3)', openscad._fix_common_mistakes('units mm\npart a = box(1,1,1).translate(1, 2, 3)'))


if __name__ == '__main__':
    unittest.main()
