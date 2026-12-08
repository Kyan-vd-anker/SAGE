import unittest

from sage import openscad

BROKEN = '''$fn = 50;
module base_plate() {
    // keep (this, comment) alone
    linear_extrude(
        $base_thickness,
        polygon(
            [
                (-$arm_reach/2, 0),
                ($arm_reach/2, 0),
                ($arm_reach/2, 100),
            ]
        )
    );
    cube($power, $power, $base_thickness);
    translate([0, i * ($d/2 + 5)]) cylinder(h = 20, r = (a + b)/2);
}
echo("(x, y)");
'''


class FixCommonMistakes(unittest.TestCase):
    def test_python_style_scad_is_repaired(self):
        fixed = openscad._fix_common_mistakes(BROKEN)
        self.assertIn('[-$arm_reach/2, 0],', fixed)
        self.assertIn('[$arm_reach/2, 100],', fixed)
        self.assertIn('linear_extrude(height=$base_thickness) polygon(', fixed)
        self.assertNotIn('polygon(\n            [\n', fixed.split('linear_extrude(height')[0])
        self.assertIn('cube([$power, $power, $base_thickness]);', fixed)
        self.assertIn('// keep (this, comment) alone', fixed)
        self.assertIn('echo("(x, y)");', fixed)
        self.assertIn('translate([0, i * ($d/2 + 5)])', fixed)      # a grouping without a comma is not a tuple
        self.assertIn('r = (a + b)/2', fixed)

    def test_valid_code_is_unchanged(self):
        ok = 'linear_extrude(height=5) polygon(points=[[0,0],[1,0],[0,1]]);\ncube([1, 2, 3]);\nfor (i = [-1, 1]) translate([i, 0]) cube(2, center=true);\n'
        self.assertEqual(openscad._fix_common_mistakes(ok), ok)


if __name__ == '__main__':
    unittest.main()
