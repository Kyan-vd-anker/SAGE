import importlib.util
import socket
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('home', Path(__file__).parents[1] / 'homelab' / 'home' / 'home.py')
home = importlib.util.module_from_spec(spec)
spec.loader.exec_module(home)


class HomePageTest(unittest.TestCase):
    def test_reports_which_services_answer(self):
        with socket.socket() as server:
            server.bind(('127.0.0.1', 0))
            server.listen()
            address = f'127.0.0.1:{server.getsockname()[1]}'
            result = home.status([{'name': 'up', 'check': address}])
        self.assertTrue(result['services'][0]['up'])
        self.assertFalse(home.answers(address))

    def test_lan_address_is_filled_in(self):
        self.assertFalse(any('{lan}' in str(s) for s in home.load('10.0.0.2')))


if __name__ == '__main__':
    unittest.main()
