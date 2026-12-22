"""kit/load with a stand-in proxy client: what reaches the Mac's loader. And what kit/build-kit refuses."""
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARGUMENTS = 'quiet module_blacklist=nvme_apple,mmc_block,spi_nor panic=10'


class Load(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.client, self.kit = Path(directory.name) / 'proxyclient', Path(directory.name) / 'kit'
        (self.client / 'aura').mkdir(parents=True)
        (self.client / 'tools').mkdir()
        # The Mac's memory from aura's first byte is a file.
        self.memory = Path(directory.name) / 'memory'
        (self.client / 'aura/proxyutils.py').write_text(
            'class ProxyUtils:\n    def __init__(self, p, heap_size=None, aura_heap=1):\n'
            '        self.heap, self.iface, self.base = heap_size, self, 0x800\n'
            f'    def readmem(self, address, size):\n        return open({str(self.memory)!r}, "rb").read()[address - 0x800:][:size]\n')
        (self.client / 'tools/linux.py').write_text(
            'import json, sys\nfrom aura.proxy import *\nfrom aura.proxyutils import *\nprint(json.dumps([ProxyUtils(Proxy()).heap, *sys.argv[1:]]))\n')
        (self.client / 'aura/proxy.py').write_text('class Proxy:\n    def wdt_disable(self):\n        print("watchdog off")\n')
        aura = b'code' * 5 + b'##aura_ver##1.2.3\0data'
        self.memory.write_bytes(aura + b'heap')
        (self.kit / 'dtbs').mkdir(parents=True)
        for name, data in (('vmlinuz', b'k'), ('initramfs.img', b'i' * 1000), ('cmdline', ARGUMENTS.encode() + b'\n'),
                           ('aura.bin', aura), ('dtbs/t6030-j514s.dtb', b'd')):
            (self.kit / name).write_bytes(data)
        self.write_sums()

    def write_sums(self):
        (self.kit / 'SHA256SUMS').write_text(''.join(
            f'{hashlib.sha256((self.kit / name).read_bytes()).hexdigest()}  {name}\n'
            for name in ('vmlinuz', 'initramfs.img', 'cmdline', 'aura.bin', 'dtbs/t6030-j514s.dtb')))

    def load(self, *arguments):
        return subprocess.run([ROOT / 'kit/load', self.client, self.kit, *arguments], capture_output=True, text=True)

    def test_loads_with_room_for_the_initramfs(self):
        result = self.load('t6030-j514s.dtb', 'kit.wait=60', '--', '--tty=/dev/ttyUSB0')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('watchdog off', result.stdout)
        heap, kernel, dtb, initramfs, *options = json.loads(result.stdout.splitlines()[-1])
        self.assertEqual(heap, (1 << 30) + 1000)
        self.assertEqual([Path(p).relative_to(self.kit).as_posix() for p in (kernel, dtb, initramfs)],
                         ['vmlinuz', 'dtbs/t6030-j514s.dtb', 'initramfs.img'])
        self.assertEqual(options, ['--tty=/dev/ttyUSB0', '--compression', 'none', '--bootargs', f'{ARGUMENTS} kit.wait=60'])

    def refused(self, reason, *arguments):
        result = self.load(*arguments)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(reason, result.stderr)
        self.assertNotIn('[', result.stdout)

    def test_refuses_arguments_that_are_not_the_kits(self):
        # The kernel takes the last module_blacklist: another one would undo the kit's.
        self.refused('not a kit.', 't6030-j514s.dtb', 'module_blacklist=none')
        self.refused('not a kit.', 't6030-j514s.dtb', 'kit.wait=60 module_blacklist=none')
        self.refused('built it with --audio', 't6030-j514s.dtb', 'kit.audio=1')

    def test_refuses_a_kit_with_sound(self):
        for arguments in (f'{ARGUMENTS} kit.audio=1', f'kit.audio=1 {ARGUMENTS}'):
            with self.subTest(arguments):
                (self.kit / 'cmdline').write_text(arguments + '\n')
                self.write_sums()
                self.refused('docs/speaker-test.md', 't6030-j514s.dtb')
                self.refused('docs/speaker-test.md', 't6030-j514s.dtb', 'kit.wait=60', '--', '--tty=/dev/ttyUSB0')
        self.refused('not a kit.', 't6030-j514s.dtb', 'kit.audio')

    def test_builds_no_kit_with_sound(self):
        result = subprocess.run([ROOT / 'kit/build-kit', self.kit, self.kit, self.kit / 'out', '--audio'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn('docs/speaker-test.md', result.stderr)
        self.assertFalse((self.kit / 'out').exists())

    def test_refuses_loader_options_that_undo_the_kits(self):
        for options in (['--bootargs', 'quiet'], ['--bootargs=quiet'], ['--boot=quiet'], ['--b', 'quiet'], ['-b', 'quiet'],
                        ['-bquiet'], ['-Tbquiet'], ['--tty=/dev/ttyUSB0', '-b', 'quiet'], ['--u-boot=u-boot.bin'], ['-u', 'u-boot.bin'],
                        ['--compression=gz'], ['other-initramfs.img'], ['--tty=/dev/ttyUSB0 --bootargs=quiet'], ['--sptm-enroll']):
            with self.subTest(options):
                self.refused('not an option', 't6030-j514s.dtb', '--', *options)

    def test_refuses_changed_arguments_and_kernels(self):
        (self.kit / 'cmdline').write_text('quiet\n')
        self.refused('cmdline is not the one', 't6030-j514s.dtb')

    def test_refuses_another_aura_on_the_mac(self):
        for running in (b'code' * 5 + b'##aura_ver##1.2.4\0data', b'code' * 5 + b'##aura_ver##1.2.3-1\0', b'code' * 6 + b'##aura_ver##1.2.3\0', b''):
            with self.subTest(running):
                self.memory.write_bytes(running)
                self.refused(f'chainload.py --vector-only -r {self.kit}/aura.bin', 't6030-j514s.dtb')

    def test_refuses_an_unknown_mac(self):
        self.refused('no t9999.dtb', 't9999.dtb')

    def test_refuses_too_many_arguments(self):
        self.refused('kernel arguments', 't6030-j514s.dtb', 'kit.report=' + 'x' * 2048)


if __name__ == '__main__':
    unittest.main()
