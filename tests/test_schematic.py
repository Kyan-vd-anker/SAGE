import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sage import config, db, routes, schematic

try:
    import schemdraw
    HAS_SCHEMDRAW = True
except ImportError:
    HAS_SCHEMDRAW = False


class SchematicTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        patcher = patch.multiple(config, DATA=root, DB_PATH=root / 'sage.db', VAULT=root / 'vault',
                                 WORKSPACE=root / 'workspace')
        patcher.start()
        self.addCleanup(patcher.stop)
        db.init()
        self.spec = {
            'components': [
                {'id': 'R1', 'symbol': 'resistor', 'label': '1 kOhm', 'x': 0, 'y': 0, 'angle': 0},
                {'id': 'V1', 'symbol': 'voltage_source', 'label': '5 V', 'x': 5, 'y': 0, 'angle': 0},
            ],
            'wires': [{'from': {'component': 'R1', 'anchor': 'end'},
                       'to': {'component': 'V1', 'anchor': 'start'}, 'via': []}],
            'junctions': [],
        }

    def test_schematic_is_rendered_and_versions_are_persisted(self):
        if not HAS_SCHEMDRAW:
            self.skipTest('schemdraw is not installed')
        created = schematic.create_design('LED circuit', prompt='A 5 V circuit with a resistor', spec=self.spec)
        self.assertIn('<svg', created['version']['svg'])
        self.assertEqual(created['version']['spec']['components'][0]['symbol'], 'resistor')
        self.assertEqual(created['design']['versions'][0]['version'], 1)

    def test_ai_revision_builds_an_immutable_version(self):
        reply_spec = dict(self.spec)
        reply_spec['components'] = [dict(component) for component in self.spec['components']]
        reply_spec['components'][0]['label'] = '2 kOhm'
        with patch('sage.schematic._render_svg', return_value='<svg xmlns="http://www.w3.org/2000/svg"></svg>'), \
                patch('sage.schematic.llm.chat_message', return_value={'content': json.dumps(reply_spec)}) as model:
            created = schematic.create_design('LED circuit', prompt='Make a circuit', spec=self.spec)
            revised = schematic.revise_design(created['design']['id'], 'Change the resistor to 2 kOhm')

        self.assertEqual(revised['version']['version'], 2)
        self.assertEqual(revised['version']['spec']['components'][0]['label'], '2 kOhm')
        self.assertIn('"components"', model.call_args.args[0][1]['content'])

    def test_component_symbols_anchors_and_coordinates_are_validated(self):
        invalid = dict(self.spec)
        invalid['components'] = [dict(self.spec['components'][0], symbol='python')]
        with self.assertRaisesRegex(ValueError, 'Unsupported schematic symbol'):
            schematic._validate_spec(invalid)
        invalid = dict(self.spec)
        invalid['wires'] = [{'from': {'component': 'R1', 'anchor': 'base'},
                             'to': {'component': 'V1', 'anchor': 'start'}}]
        with self.assertRaisesRegex(ValueError, 'valid component anchor'):
            schematic._validate_spec(invalid)
        invalid = dict(self.spec)
        invalid['components'] = [dict(self.spec['components'][0], x=float('nan'))]
        with self.assertRaisesRegex(ValueError, 'finite'):
            schematic._validate_spec(invalid)

    def test_far_off_positions_are_clamped_into_range(self):
        spec = json.loads(json.dumps(self.spec))
        spec['components'][0].update(x=1000, y=-55)
        part = schematic._validate_spec(spec)['components'][0]
        self.assertEqual((part['x'], part['y']), (20.0, -20.0))

    def test_generated_invalid_wire_anchor_gets_one_correction_attempt(self):
        invalid = json.loads(json.dumps(self.spec))
        invalid['wires'][0]['to']['anchor'] = 'base'
        with patch('sage.schematic.llm.chat_message', side_effect=[
                {'content': json.dumps(invalid)}, {'content': json.dumps(self.spec)}]) as model:
            result = schematic._generate_spec('Connect a resistor to a voltage source')

        self.assertEqual(result['wires'][0]['to']['anchor'], 'start')
        self.assertEqual(model.call_count, 2)
        self.assertIn('valid component anchor', model.call_args.args[0][1]['content'])

    def test_generated_wire_anchor_error_is_reported_after_one_retry(self):
        invalid = json.loads(json.dumps(self.spec))
        invalid['wires'][0]['to']['anchor'] = 'base'
        with patch('sage.schematic.llm.chat_message', return_value={'content': json.dumps(invalid)}) as model:
            with self.assertRaisesRegex(ValueError, 'Wire to must name a valid component anchor'):
                schematic._generate_spec('Connect a resistor to a voltage source')

        self.assertEqual(model.call_count, 2)

    def test_common_model_spellings_of_anchors_are_resolved(self):
        spec = {
            'components': [
                {'id': 'U1', 'symbol': 'ic', 'label': 'MCU', 'x': 0, 'y': 0, 'angle': 0,
                 'pins': [{'number': '21', 'name': 'GPIO21/SDA', 'side': 'R', 'anchor': 'sda'},
                          {'number': '2', 'name': '3V3', 'side': 'T', 'anchor': 'v33'}]},
                {'id': 'D1', 'symbol': 'led', 'label': '', 'x': 8, 'y': 0, 'angle': 0},
                {'id': 'G1', 'symbol': 'ground', 'label': '', 'x': 8, 'y': -4, 'angle': 0},
            ],
            'wires': [
                {'from': {'component': 'u1', 'anchor': 'GPIO21'}, 'to': {'component': 'D1', 'anchor': 'Anode'}},
                {'from': 'D1.cathode', 'to': {'component': 'G1', 'anchor': 'gnd'}},
                {'from': {'component': 'U1', 'anchor': 'pin2'}, 'to': {'component': 'D1', 'anchor': 'A'}},
            ],
        }
        wires = schematic._validate_spec(spec)['wires']
        self.assertEqual(
            [(w['from']['component'], w['from']['anchor'], w['to']['component'], w['to']['anchor']) for w in wires],
            [('U1', 'sda', 'D1', 'start'), ('D1', 'end', 'G1', 'start'), ('U1', 'v33', 'D1', 'start')])

    def test_wire_anchor_errors_name_the_component_and_its_valid_anchors(self):
        invalid = json.loads(json.dumps(self.spec))
        invalid['wires'][0]['to'] = {'component': 'V1', 'anchor': 'plus'}
        with self.assertRaisesRegex(ValueError, r"'plus' is not an anchor of V1 \(voltage_source\); valid anchors: end, start"):
            schematic._validate_spec(invalid)
        invalid['wires'][0]['to'] = {'component': 'VCC', 'anchor': 'start'}
        with self.assertRaisesRegex(ValueError, r"component 'VCC' is not in the schematic \(components: R1, V1\)"):
            schematic._validate_spec(invalid)

    def test_unresolvable_wires_are_left_out_only_when_the_caller_asks_for_it(self):
        invalid = json.loads(json.dumps(self.spec))
        invalid['wires'].append({'from': {'component': 'R1', 'anchor': 'start'}, 'to': {'component': 'VCC', 'anchor': 'start'}})
        notes = []
        with patch('sage.schematic.llm.chat_message', return_value={'content': json.dumps(invalid)}) as model:
            result = schematic._generate_spec('Connect a resistor to a voltage source', notes=notes)

        self.assertEqual(model.call_count, 2)
        self.assertEqual(len(result['wires']), 1)
        self.assertEqual(len(notes), 1)
        self.assertIn("component 'VCC'", notes[0])
        self.assertIn('left out', notes[0])

    def test_internal_schematic_context_has_a_separate_prompt_limit(self):
        long_prompt = 'x' * 4001
        with self.assertRaisesRegex(ValueError, '1–4,000 characters'):
            schematic._generate_spec(long_prompt)

        with patch('sage.schematic.llm.chat_message', return_value={'content': json.dumps(self.spec)}) as model:
            result = schematic._generate_spec(
                long_prompt, max_prompt_chars=schematic.MAX_INTERNAL_PROMPT_CHARS,
            )

        self.assertEqual(result['components'][0]['id'], 'R1')
        self.assertIn(long_prompt, model.call_args.args[0][1]['content'])

    def test_a_wire_with_both_ends_on_the_same_spot_is_skipped_not_fatal(self):
        if not HAS_SCHEMDRAW:
            self.skipTest('schemdraw is not installed')
        self.spec['wires'].append({'from': {'component': 'R1', 'anchor': 'start'}, 'to': {'component': 'R1', 'anchor': 'start'}, 'via': []})
        self.assertIn('<svg', schematic._render_svg(schematic._validate_spec(self.spec)))

    def test_json_wrapped_in_prose_or_thinking_is_accepted(self):
        good = '{"components":[{"id":"R1","symbol":"resistor","label":"1k","x":0,"y":0,"angle":0}],"wires":[],"junctions":[]}'
        for text in ('Here is the schematic:\n' + good + '\nEnjoy!', '<think>hmm {</think>\n```json\n' + good + '\n```'):
            with patch('sage.schematic.llm.chat_message', return_value={'content': text}):
                self.assertEqual(schematic._generate_spec('a resistor')['components'][0]['id'], 'R1')

    def test_servo_and_unknown_modules_with_pins_become_ic_blocks(self):
        spec = {
            'components': [{'id': 'S1', 'symbol': 'servo', 'label': 'SG90', 'x': 0, 'y': 0, 'angle': 0},
                           {'id': 'U2', 'symbol': 'sensor', 'label': 'BME280', 'x': 8, 'y': 0, 'angle': 0,
                            'pins': [{'number': '1', 'name': 'SDA', 'side': 'L', 'anchor': 'sda'},
                                     {'number': '2', 'name': 'SCL', 'side': 'L', 'anchor': 'scl'}]}],
            'wires': [{'from': {'component': 'S1', 'anchor': 'signal'}, 'to': {'component': 'U2', 'anchor': 'sda'}, 'via': []}],
            'junctions': [],
        }
        clean = schematic._validate_spec(spec)
        self.assertEqual([c['symbol'] for c in clean['components']], ['ic', 'ic'])
        with self.assertRaises(ValueError):
            schematic._validate_spec({'components': [{'id': 'X1', 'symbol': 'teleporter', 'x': 0, 'y': 0, 'angle': 0}], 'wires': []})

    def test_sloppy_ic_pins_are_repaired_instead_of_rejected(self):
        spec = {
            'components': [{'id': 'U1', 'symbol': 'ic', 'label': 'MCU', 'x': 0, 'y': 0, 'angle': 0,
                            'pins': [{'number': '123456789', 'name': 'GPIO21/SDA', 'side': 'left', 'anchor': 'sda'},
                                     {'name': 'GPIO22/SCL', 'anchor': 'sda'},
                                     {'number': '3', 'name': '3V3', 'side': 'T', 'anchor': '3v3'}]}],
            'wires': [], 'junctions': [],
        }
        pins = schematic._validate_spec(spec)['components'][0]['pins']
        self.assertEqual(len({pin['anchor'] for pin in pins}), 3)
        self.assertTrue(all(pin['side'] in 'LRTB' and len(pin['number']) <= 8 for pin in pins))
        self.assertEqual(pins[0]['anchor'], 'sda')

    def test_generic_ic_pin_anchors_connect_to_motor_and_render(self):
        spec = {
            'components': [
                {'id': 'U1', 'symbol': 'ic', 'label': 'Controller', 'x': 0, 'y': 0, 'angle': 0,
                 'pins': [{'number': '1', 'name': 'MOTOR_EN', 'side': 'R', 'anchor': 'motor_en'},
                          {'number': '2', 'name': 'GND', 'side': 'B', 'anchor': 'gnd'}]},
                {'id': 'M1', 'symbol': 'motor', 'label': 'DC motor', 'x': 8, 'y': 0, 'angle': 0},
            ],
            'wires': [{'from': {'component': 'U1', 'anchor': 'motor_en'},
                       'to': {'component': 'M1', 'anchor': 'start'}, 'via': []}],
            'junctions': [],
        }
        clean = schematic._validate_spec(spec)
        self.assertEqual(clean['components'][0]['pins'][0]['anchor'], 'motor_en')
        self.assertEqual(clean['wires'][0]['to']['anchor'], 'start')
        if not HAS_SCHEMDRAW:
            self.skipTest('schemdraw is not installed')
        svg = schematic._render_svg(clean)
        self.assertIn('<svg', svg)

    def test_http_routes_create_and_load_schematic_versions(self):
        with patch('sage.schematic._render_svg', return_value='<svg xmlns="http://www.w3.org/2000/svg"></svg>'):
            handled, result = routes.post('/api/schematics/designs', {
                'title': 'LED circuit', 'prompt': 'Draw an LED circuit', 'spec': self.spec,
            })
        self.assertTrue(handled)
        retrieved, version = routes.get(f"/api/schematics/versions/{result['version']['id']}", {})
        self.assertTrue(retrieved)
        self.assertEqual(version['spec']['components'][1]['id'], 'V1')


class WireRouting(unittest.TestCase):
    def test_wires_turn_at_right_angles_and_stay_out_of_other_components(self):
        from sage import schematic
        block = (3.0, -1.0, 5.0, 1.0)
        boxes = {'A': ((0, -0.5, 0.5, 0.5), (0, -0.5, 0.5, 0.5)), 'B': ((8, -0.5, 8.5, 0.5), (8, -0.5, 8.5, 0.5)), 'X': (block, block)}
        wires = [{'points': [(0.5, 0.0), (8.0, 0.0)], 'own': {'A', 'B'}}, {'points': [(0.5, 0.2), (8.0, 0.2)], 'own': {'A', 'B'}}]
        for path in schematic._wire_paths(wires, boxes):
            self.assertEqual((path[0], path[-1]) in (((0.5, 0.0), (8.0, 0.0)), ((0.5, 0.2), (8.0, 0.2))), True)
            for a, b in zip(path, path[1:]):
                self.assertTrue(a[0] == b[0] or a[1] == b[1], 'diagonal segment')
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                self.assertFalse(schematic._inside(mid[0], mid[1], block), 'wire crosses a component')
        self.assertGreater(len(schematic._wire_paths(wires[:1], boxes)[0]), 2)      # it had to go around, not straight through


class Spread(unittest.TestCase):
    def test_overlapping_components_are_moved_apart(self):
        from sage import schematic
        boxes = {'A': (0, 0, 3, 3), 'B': (1, 1, 4, 4), 'C': (10, 10, 12, 12)}
        off = schematic._spread(boxes)
        moved = {n: (b[0] + off[n][0], b[1] + off[n][1], b[2] + off[n][0], b[3] + off[n][1]) for n, b in boxes.items()}
        a, b = moved['A'], moved['B']
        self.assertTrue(a[2] + 1 <= b[0] + 1e-6 or b[2] + 1 <= a[0] + 1e-6 or a[3] + 1 <= b[1] + 1e-6 or b[3] + 1 <= a[1] + 1e-6)
        self.assertEqual(off['C'], (0.0, 0.0))


if __name__ == '__main__':
    unittest.main()
