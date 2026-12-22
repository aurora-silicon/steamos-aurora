"""kit/hold-stage1 with a stand-in proxy client, and files for the serial devices."""
import os
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PMU = '''
from pathlib import Path
COUNT = Path(__file__).parents[2] / 'count'
class Spmi:
    def read8(self, slave, address):
        assert (slave, address) == (14, 0xf802)
        return int(COUNT.read_text())
    def write8(self, slave, address, value):
        if not (COUNT.parent / 'stuck').exists():
            COUNT.write_text(str(value))
class PMU:
    bus_type, reg, spmi = 'spmi', 14, Spmi()
    class node:
        info_leg__scrpad = [0xf800]
    def __init__(self, u):
        pass
    def reset_panic_counter(self):
        self.spmi.write8(self.reg, self.node.info_leg__scrpad[0] + 2, 0)
'''
SETUP = '''
import os, time
from pathlib import Path
from .hw.pmu import PMU
home, u = Path(__file__).parents[1], None
log = open(home / 'requests', 'a', buffering=1)
log.write(f'talks to {os.environ["AURADEVICE"]}\\n')
if (home / 'slow').exists():
    time.sleep(float((home / 'slow').read_text()))
if (home / 'fails').exists():
    (home / 'fails').unlink()
    raise TimeoutError('no answer')
PMU(u).reset_panic_counter()
class iface:
    @staticmethod
    def nop():
        log.write('nop\\n')
'''


class Hold(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.client = self.home / 'proxyclient'
        (self.client / 'aura/hw').mkdir(parents=True)
        for name, text in (('aura/__init__.py', ''), ('aura/hw/__init__.py', ''), ('aura/hw/pmu.py', PMU), ('aura/setup.py', SETUP)):
            (self.client / name).write_text(text)
        # The stand-ins keep what they know beside the client's modules.
        self.count, self.requests = self.client / 'count', self.client / 'requests'
        self.count.write_text('3')
        self.log = self.home / 'log'

    def start(self, device='mac-*-SERIAL', limit=20):
        with open(self.log, 'w') as log:
            process = subprocess.Popen([ROOT / 'kit/hold-stage1', self.client, self.home / device], stdout=log, stderr=log,
                                       env={**os.environ, 'HOLD_LIMIT': str(limit)})
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.until('waiting for')
        return process

    def appears(self, name='mac-1.0-SERIAL'):
        # Never the same file again, as in /dev.
        new = self.home / f'new-{time.monotonic_ns()}'
        new.touch()
        spare = self.home / f'spare-{time.monotonic_ns()}'
        spare.touch()
        return new.rename(self.home / name)

    def until(self, words, times=1):
        for _ in range(300):
            if self.log.read_text().count(words) >= times:
                return
            time.sleep(0.1)
        self.fail(f'not {times} times "{words}":\n{self.log.read_text()}')

    def talks(self):
        return self.requests.read_text().count('talks to') if self.requests.exists() else 0

    def test_clears_the_count_each_time_the_mac_comes_back(self):
        self.start()
        mac = self.appears()
        self.until('held: it waits without a watchdog')
        self.until('was 3, is 0')
        self.assertEqual(self.requests.read_text(), f'talks to {mac}\nnop\n')
        time.sleep(2.5)
        self.assertEqual(self.talks(), 1, 'once is enough')
        mac.unlink()
        self.until('the Mac is gone')
        self.count.write_text('1')
        # Another aura on it, and so another name.
        self.appears('mac-1.1-SERIAL')
        self.until('held:', 2)
        self.until('was 1, is 0')
        # Away and back between two looks.
        self.appears('mac-1.1-SERIAL')
        self.until('held:', 3)

    def test_a_mac_that_is_there_already(self):
        self.appears()
        self.start()
        self.until('held:')

    def test_tries_again(self):
        (self.client / 'fails').touch()
        self.start()
        self.appears()
        self.until('TimeoutError: no answer')
        self.until('held:')
        self.assertEqual(self.talks(), 2)

    def test_ends_a_client_that_hangs(self):
        (self.client / 'slow').write_text('60')
        self.start(limit=2)
        self.appears()
        self.until('no answer in time, once more')
        (self.client / 'slow').unlink()
        self.until('held:')

    def test_says_when_the_count_stays(self):
        (self.client / 'stuck').touch()
        process = self.start()
        self.appears()
        self.until('was 3, is 3', 3)
        self.until('held: it waits without a watchdog, BUT ITS COUNT OF FAILED STARTS IS NOT 0')
        self.assertIsNone(process.poll())

    def test_leaves_the_kits_own_connection_alone(self):
        mac = self.appears()
        with open(mac):
            process = self.start()
            self.until('which another program has now')
            time.sleep(2)
        time.sleep(1.5)
        self.assertEqual(self.talks(), 0)
        self.assertIsNone(process.poll())
        self.appears()
        self.until('held:')

    def test_ends_when_another_program_takes_the_mac(self):
        process = self.start()
        mac = self.appears()
        self.until('held:')
        with open(mac):
            self.assertEqual(process.wait(10), 0)
        self.until('the Mac is in its hands')
        self.assertEqual(self.talks(), 1)

    def test_a_mac_that_somebody_was_quicker_with(self):
        process = self.start()
        with open(self.home / 'taken', 'w'):
            (self.home / 'taken').rename(self.home / 'mac-1.0-SERIAL')
            self.assertEqual(process.wait(10), 0)
        self.assertEqual(self.talks(), 0)

    def test_finishes_a_request_before_it_ends(self):
        for number in signal.SIGTERM, signal.SIGINT:
            with self.subTest(number):
                (self.client / 'slow').write_text('3')
                self.count.write_text('3')
                process = self.start()
                mac = self.appears()
                self.until('the Mac is there')
                time.sleep(1)
                process.send_signal(number)
                self.assertEqual(process.wait(10), 0)
                self.until('was 3, is 0')
                mac.unlink()

    def test_never_chooses_between_two(self):
        process = self.start()
        self.appears('mac-1.0-SERIAL')
        self.until('held:')
        self.appears('mac-1.1-SERIAL')
        self.until('several devices match: touching none')
        time.sleep(1.5)
        self.assertEqual(self.talks(), 1)
        self.assertIsNone(process.poll())
        result = subprocess.run([ROOT / 'kit/hold-stage1', self.client, self.home / 'mac-*-SERIAL'], capture_output=True, text=True)
        self.assertIn('several devices match', result.stderr)
        self.assertEqual(result.returncode, 1)

    def test_needs_a_client_and_a_device(self):
        environment = {name: value for name, value in os.environ.items() if name != 'AURADEVICE'}
        for arguments, words in ([], 'usage: hold-stage1'), ([self.home, 'x'], "is not aura's proxyclient"), ([self.client], 'which serial device'):
            result = subprocess.run([ROOT / 'kit/hold-stage1', *arguments], capture_output=True, text=True, env=environment)
            self.assertEqual(result.returncode, 1)
            self.assertIn(words, result.stderr)


if __name__ == '__main__':
    unittest.main()
