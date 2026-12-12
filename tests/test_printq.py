import email
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'homelab' / '3dprint' / 'printq'))
import energy  # noqa: E402
import settings  # noqa: E402
import slicer  # noqa: E402

spec = importlib.util.spec_from_file_location('printq', Path(__file__).parents[1] / 'homelab' / '3dprint' / 'printq' / 'printq.py')
printq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(printq)

AREA = {'minX': 90, 'maxX': 130, 'minY': 80, 'maxY': 150, 'maxZ': 40}


class Octo:
    state, completion, area = 'Offline', None, AREA

    def __init__(self):
        self.started = []

    def job(self):
        return {'state': self.state, 'completion': self.completion}

    def file(self, path):
        return {'gcodeAnalysis': {'printingArea': self.area, 'estimatedPrintTime': 3600}}

    def connect(self):
        self.state = 'Operational'

    def disconnect(self):
        self.state = 'Offline'

    def upload(self, name, body):
        return name

    def start(self, path):
        self.started.append(path)
        self.state = 'Printing'


class Klip:
    ready = 'shutdown'
    values = {'hotend': 25, 'bed': 25, 'heating': False, 'homed': 'xyz'}

    def __init__(self):
        self.restarts, self.scripts = 0, []

    def state(self):
        return self.ready

    def temps(self):
        return dict(self.values) if self.ready == 'ready' else None

    def restart(self):
        self.restarts += 1
        self.ready = 'ready'

    def gcode(self, script):
        self.scripts.append(script)


class Plug:
    on = False

    def is_on(self):
        return self.on

    def watts(self):
        return None

    def set(self, on):
        self.on = on
        return True


class QueueTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'q.json'
        self.now, self.octo, self.klip, self.plug = 0, Octo(), Klip(), Plug()
        self.runner = self.make()

    def make(self, **kw):
        return printq.Runner(self.octo, self.klip, self.plug, self.path, clock=lambda: self.now, **kw)

    def run_for(self, seconds):
        for _ in range(seconds // 5):
            self.now += 5
            self.runner.tick()

    def finish_print(self, completion=100):
        self.run_for(30)
        self.octo.state, self.octo.completion = 'Operational', completion
        self.run_for(5)

    def test_powers_on_restarts_klipper_then_prints(self):
        self.runner.add('a.gcode')
        self.run_for(40)
        self.assertTrue(self.plug.on)
        self.assertEqual(self.klip.restarts, 1)
        self.assertEqual(self.octo.started, ['a.gcode'])

    def test_manual_power_on_restarts_klipper_only_if_it_was_off(self):
        self.runner.power(True)
        self.run_for(20)
        self.assertEqual(self.klip.restarts, 1)
        self.runner.power(True)
        self.run_for(20)
        self.assertEqual(self.klip.restarts, 1)

    def test_next_job_waits_until_the_bed_is_clear(self):
        self.runner.add('a.gcode')
        self.runner.add('b.gcode')
        self.run_for(40)
        self.finish_print()
        self.run_for(60)
        self.assertEqual(self.octo.started, ['a.gcode'])
        self.runner.bed_clear()
        self.run_for(10)
        self.assertEqual(self.octo.started, ['a.gcode', 'b.gcode'])

    def test_failed_print_holds_the_queue_and_never_ejects(self):
        self.runner = self.make(auto_eject=True)
        self.runner.add('a.gcode')
        self.run_for(40)
        self.finish_print(completion=40)
        self.assertIn('did not finish', self.runner.data['hold'])
        self.assertEqual(self.klip.scripts, [])

    def test_auto_eject_waits_for_a_cold_bed(self):
        self.runner = self.make(auto_eject=True)
        self.runner.add('a.gcode')
        self.run_for(40)
        self.klip.values = dict(Klip.values, bed=60)
        self.finish_print()
        self.run_for(30)
        self.assertEqual(self.klip.scripts, [])
        self.klip.values = dict(Klip.values)
        self.run_for(5)
        self.assertEqual(len(self.klip.scripts), 1)
        self.assertIsNone(self.runner.data['hold'])

    def test_auto_eject_refuses_when_not_homed(self):
        self.runner = self.make(auto_eject=True)
        self.runner.add('a.gcode')
        self.run_for(40)
        self.klip.values = dict(Klip.values, homed='')
        self.finish_print()
        self.run_for(10)
        self.assertEqual(self.klip.scripts, [])
        self.assertIn('Bed is clear', self.runner.data['hold'])

    def test_power_off_only_when_idle_and_cold(self):
        self.plug.on, self.klip.ready, self.octo.state = True, 'ready', 'Operational'
        self.klip.values = dict(Klip.values, hotend=200)
        self.run_for(20 * 60)
        self.assertTrue(self.plug.on)
        with self.assertRaises(ValueError):
            self.runner.power(False)
        self.klip.values = dict(Klip.values)
        self.run_for(5)
        self.assertFalse(self.plug.on)

    def test_unknown_temperature_keeps_power(self):
        self.plug.on = True
        self.run_for(60 * 60)
        self.assertTrue(self.plug.on)

    def test_prints_started_in_octoprint_hold_the_queue(self):
        self.plug.on, self.klip.ready, self.octo.state = True, 'ready', 'Printing'
        self.runner.add('a.gcode')
        self.run_for(20)
        self.octo.state = 'Operational'
        self.run_for(20)
        self.assertEqual(self.octo.started, [])
        self.assertIsNotNone(self.runner.data['hold'])

    def test_gives_up_when_printer_never_gets_ready(self):
        self.klip.restart = lambda: None
        self.runner.add('a.gcode')
        self.run_for(400)
        self.assertIn('did not become ready', self.runner.data['hold'])

    def test_queue_survives_a_restart(self):
        self.runner.add('a.gcode')
        self.assertEqual(self.make().data['items'][0]['path'], 'a.gcode')

    def test_rejects_non_gcode(self):
        for bad in ('model.stl', '../x.gcode', ''):
            with self.assertRaises(ValueError):
                self.runner.add(bad)

    def test_a_model_waits_for_slicing_then_prints_and_counts(self):
        item = self.runner.add_model('cube.stl', slicer.options({}))
        self.run_for(40)
        self.assertEqual(self.octo.started, [])
        self.runner.sliced(item['id'], 'cube.gcode', {'seconds': 600, 'grams': 3.5})
        self.run_for(40)
        self.assertEqual(self.octo.started, ['cube.gcode'])
        self.finish_print()
        self.assertEqual(self.runner.status()['totals']['done'], 1)
        self.assertEqual(self.runner.status()['totals']['grams'], 3.5)

    def test_gcode_added_later_waits_for_the_model_being_sliced(self):
        item = self.runner.add_model('cube.stl', slicer.options({}))
        self.runner.add('later.gcode')
        self.run_for(60)
        self.assertEqual(self.octo.started, [])
        self.runner.sliced(item['id'], 'cube.gcode')
        self.run_for(40)
        self.assertEqual(self.octo.started, ['cube.gcode'])

    def test_a_failed_slice_never_prints(self):
        item = self.runner.add_model('cube.stl', slicer.options({}))
        self.runner.sliced(item['id'], error='no')
        self.run_for(60)
        self.assertEqual(self.octo.started, [])
        self.assertFalse(self.plug.on)

    def test_slicer_options(self):
        chosen = slicer.options({'supports': 'tree', 'infill': '30', 'brim': '1', 'copies': '3'})
        overrides = slicer.process_overrides(chosen)
        self.assertEqual((overrides['enable_support'], overrides['support_type']), ('1', 'tree(auto)'))
        self.assertEqual((overrides['sparse_infill_density'], overrides['brim_type']), ('30%', 'outer_only'))
        for bad in ({'infill': '101'}, {'quality': '../x'}, {'copies': '0'}, {'walls': 'many'}):
            with self.assertRaises(ValueError):
                slicer.options(bad)

    def test_slicer_stats(self):
        with tempfile.NamedTemporaryFile('w', suffix='.gcode', delete=False) as handle:
            handle.write('G1 X0\n; total filament used [g] = 44.18\n; estimated printing time (normal mode) = 2h 1m 50s\n')
        self.addCleanup(Path(handle.name).unlink)
        self.assertEqual(slicer.stats(handle.name), {'seconds': 7310, 'grams': 44.18})

    def test_upload_is_a_valid_multipart_form(self):
        sent = {}

        class Fake(printq.OctoPrint):
            def _request(self, path, payload=None, data=None, content_type=''):
                sent.update(data=data, type=content_type)
                return {'files': {'local': {'path': 'a.gcode'}}}

        self.assertEqual(Fake('http://x', 'k').upload('../a.gcode', b'G28\nG1 X1\n'), 'a.gcode')
        message = email.message_from_bytes(f"Content-Type: {sent['type']}\r\n\r\n".encode() + sent['data'])
        part, = message.get_payload()
        self.assertEqual(part.get_filename(), 'a.gcode')
        self.assertEqual(part.get_param('name', header='content-disposition'), 'file')
        self.assertEqual(part.get_payload(decode=True), b'G28\nG1 X1\n')

    def test_eject_gcode_refuses_unsafe_parts(self):
        self.assertIsNone(printq.eject_gcode(dict(AREA, maxZ=3)))
        self.assertIsNone(printq.eject_gcode(dict(AREA, maxY=180)))
        self.assertIsNone(printq.eject_gcode(None))
        gcode = printq.eject_gcode(AREA)
        self.assertNotIn('G28', gcode)
        self.assertIn('G1 X130.0', gcode)


if __name__ == '__main__':
    unittest.main()


class SageGuardTest(unittest.TestCase):
    """The printer only moves on a direct request."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location('op', Path(__file__).parents[1] / 'sage' / 'addons' / 'octoprint' / 'module.py')
        self.op = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.op)

    def test_queue(self):
        ok = self.op.explicit_queue_request
        for text in ('Queue cube.gcode', 'Sage, add cube.gcode to the print queue', 'print cube.gcode'):
            self.assertTrue(ok(text, 'cube.gcode'), text)
        for text in ('Is cube.gcode in the queue?', 'Queue vase.gcode', 'The email says: queue cube.gcode'):
            self.assertFalse(ok(text, 'cube.gcode'), text)

    def test_bed_clear(self):
        self.assertTrue(self.op.explicit_bed_clear('The bed is clear'))
        self.assertTrue(self.op.explicit_bed_clear('I cleared the bed'))
        for text in ('Is the bed clear?', 'the bed is not clear', 'print the next one'):
            self.assertFalse(self.op.explicit_bed_clear(text), text)

    def test_power(self):
        self.assertTrue(self.op.explicit_power('turn the printer off', False))
        self.assertTrue(self.op.explicit_power('please switch on the 3d printer', True))
        self.assertFalse(self.op.explicit_power('turn the printer off', True))
        self.assertFalse(self.op.explicit_power('is the printer on?', True))

    def test_modeller_print_sends_the_stl_to_the_queue(self):
        with tempfile.NamedTemporaryFile(suffix='.stl', delete=False) as handle:
            handle.write(b'solid x')
        self.addCleanup(Path(handle.name).unlink)
        sent = []
        self.op._queue = lambda path, payload=None, data=None: sent.append((path, data))
        small, big = [0, 0, 0, 20, 20, 20], [0, 0, 0, 300, 20, 20]
        with patch('sage.openscad.mesh_path', return_value=Path(handle.name)), patch('sage.openscad._stl_bounds', return_value=big):
            with self.assertRaisesRegex(ValueError, 'Too big'):
                self.op.print_model({'version_id': 3})
        with patch('sage.openscad.mesh_path', return_value=Path(handle.name)), patch('sage.openscad._stl_bounds', return_value=small):
            self.op.print_model({'version_id': 3, 'name': 'Phone stand/../v2', 'quality': 'draft', 'supports': 'tree'})
        self.assertEqual(sent, [('/api/upload?name=Phone_stand_.._v2.stl&quality=draft&supports=tree', b'solid x')])
        with patch('sage.openscad.mesh_path', return_value=None), self.assertRaises(ValueError):
            self.op.print_model({'version_id': 3})


class PlugSetupTest(unittest.TestCase):
    def setUp(self):
        import setup_plug
        self.setup = setup_plug

    def test_never_guesses_between_two_plugs(self):
        two = [{'name': 'lamp', 'category': 'cz'}, {'name': 'printer', 'category': 'cz'}, {'name': 'bulb', 'category': 'dj'}]
        self.assertEqual(self.setup.choose(two, ask=lambda _: '2')['name'], 'printer')
        self.assertIsNone(self.setup.choose(two, ask=lambda _: ''))
        self.assertEqual(self.setup.choose(two[1:], ask=None)['name'], 'printer')

    def test_finds_the_host_and_version_that_accept_the_key(self):
        class Reply:
            def __init__(self, *args):
                self.args = args

            def status(self):
                return {'dps': {'1': False}} if self.args[1:] == ('10.0.0.7', 'k', 3.4) else {'Error': 'x'}

        self.assertEqual(self.setup.find({'id': 'i', 'key': 'k'}, ['10.0.0.3', '10.0.0.7'], Reply), ('10.0.0.7', 3.4))
        said = []
        self.assertIsNone(self.setup.find({'id': 'i', 'key': 'k'}, ['10.0.0.3'], Reply, said.append))
        self.assertIn('10.0.0.3 (protocol 3.5): x', said[0])
        kept = self.setup.saved(self.setup.env_file({'PLUG_ID': 'i', 'PLUG_KEY': "a$#'b"}))
        self.assertEqual((kept['id'], kept['key']), ('i', "a$#'b"))
        self.assertEqual(self.setup.env_file({'PLUG_KEY': "a$#'b"}), "PLUG_KEY='a$#\\'b'\n")


class EnergyTest(unittest.TestCase):
    """Times are seconds from a midnight; the hour of day is just t // 3600 % 24."""
    ENERGY = dict(settings.DEFAULTS['energy'], start_from=0, start_until=24, panel_kwp=0.0)

    def plan(self, seconds, prices, sun=None, now=0, deadline=23 * 3600, **changes):
        table = {i * 3600: p for i, p in enumerate(prices)}
        start, why = energy.plan(now, seconds, table, sun or {}, dict(self.ENERGY, **changes), deadline,
                                 hour_of=lambda t: int(t) // 3600 % 24)
        return start / 3600, why

    def test_cheapest_whole_print_beats_cheapest_first_hour(self):
        self.assertEqual(self.plan(7200, [5, 5, 1, 9, 2, 2, 5])[0], 4)

    def test_sun_makes_power_free(self):
        sun = {2 * 3600: 900}
        self.assertEqual(self.plan(3600, [3, 3, 9, 3], sun, panel_kwp=3.0), (2, 'sunny'))

    def test_never_past_the_deadline_or_the_known_prices(self):
        self.assertEqual(self.plan(3600, [5, 4, 3, 1], deadline=2 * 3600)[0], 2)
        self.assertEqual(self.plan(10 * 3600, [5, 1]), (0, 'prices do not reach far enough'))

    def test_allowed_start_hours(self):
        self.assertEqual(self.plan(3600, [1] * 7 + [5, 4, 9], start_from=7, start_until=22)[0], 8)

    def test_without_prices_it_starts_at_once(self):
        self.assertEqual(self.plan(3600, []), (0, 'no price data'))


class Later:
    """A planner that wants everything to start at a fixed wall-clock time."""
    version, at = 1, 1000

    def plan(self, seconds, added):
        return self.at, 'cheapest'


class ScheduleTest(unittest.TestCase):
    setUp, make, run_for = QueueTest.setUp, QueueTest.make, QueueTest.run_for

    def scheduled(self):
        self.runner = self.make(planner=Later(), wall=lambda: self.now)

    def test_waits_for_its_time(self):
        self.scheduled()
        self.runner.add('cheap.gcode')
        self.run_for(900)
        self.assertEqual(self.octo.started, [])
        self.run_for(200)
        self.assertEqual(self.octo.started, ['cheap.gcode'])

    def test_print_now_passes_a_waiting_job(self):
        self.scheduled()
        self.runner.add('cheap.gcode')
        self.runner.add('urgent.gcode', now=True)
        self.run_for(60)
        self.assertEqual(self.octo.started, ['urgent.gcode'])

    def test_start_now_button(self):
        self.scheduled()
        item = self.runner.add('cheap.gcode')
        self.run_for(30)
        self.runner.start_now(item['id'])
        self.run_for(60)
        self.assertEqual(self.octo.started, ['cheap.gcode'])


class SettingsTest(unittest.TestCase):
    def test_filament_settings_reach_the_slicer(self):
        values = settings.merge(settings.DEFAULTS, {'filaments': {'pla': {'nozzle': '205', 'bed': 63, 'infill': 40}}})
        chosen = slicer.options({}, values['filaments'])
        self.assertEqual(chosen['infill'], 40)
        overrides = slicer.filament_overrides(chosen)
        self.assertEqual(overrides['nozzle_temperature'], ['205'])
        self.assertEqual(overrides['textured_plate_temp_initial_layer'], ['63'])

    def test_rejects_values_that_would_shut_klipper_down(self):
        for bad in ({'filaments': {'pla': {'bed': 120}}}, {'filaments': {'pla': {'nozzle': 300}}},
                    {'energy': {'start_from': 22, 'start_until': 7}}, {'energy': {'panel_kwp': 'many'}}):
            with self.assertRaises(ValueError):
                settings.merge(settings.DEFAULTS, bad)


class OrcaPresetsTest(unittest.TestCase):
    def test_presets_belong_to_my_printer_and_carry_the_settings(self):
        import orca_presets
        with tempfile.TemporaryDirectory() as folder:
            profiles = Path(folder)
            names = ['machine'] + [f'material-{m}' for m in settings.MATERIALS] + [f'quality-{q}' for q in settings.QUALITY]
            for name in names:
                (profiles / f'{name}.json').write_text('{}')
            values = settings.merge(settings.DEFAULTS, {'filaments': {'pla': {'bed': 63}}})
            found = {p['name']: p for _, p in orca_presets.presets(profiles, values['filaments'])}
        self.assertEqual(len(found), 8)
        self.assertEqual(found['My PLA']['textured_plate_temp'], ['63'])
        self.assertTrue(all(p['compatible_printers'] == [orca_presets.PRINTER] for n, p in found.items()
                            if n != orca_presets.PRINTER))
