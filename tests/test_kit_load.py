"""kit/load with a stand-in proxy client: what reaches the Mac's loader. And what kit/build-kit refuses."""
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'kit'))
import ssd_out

ARGUMENTS = 'quiet module_blacklist=nvme_apple,mmc_block,spi_nor,phram panic=10'

HANDOFF = 'aurora,sep-handoff-version'


def device_tree(sep='sep@3aa600000', handoff=True, alias=True, status=None, ssd=True, domain=0x548):
    """A Mac's device tree, with what aura looks at before it starts the SSD.
    status: of the SSD's nodes, None for a tree that says nothing (as the J516s's)."""
    def node(name, *children, **properties):
        made = ssd_out.Node(name)
        made.children = list(children)
        for key, value in properties.items():
            made.properties[key.replace('__', ',').replace('_', '-')] = value if isinstance(value, bytes) else struct.pack('>I', value)
        return made
    off = {} if status is None else {'status': status.encode() + b'\0'}
    nodes = [node(sep, compatible=b'apple,sep\0', status=b'okay\0', **({'aurora__sep_handoff_version': 1} if handoff else {}))]
    aliases = {'sep': f'/soc/{sep}'.encode() + b'\0'}
    nodes += [node(f'power-controller@{at:x}', compatible=b'apple,t8132-pmgr-pwrstate\0', phandle=at, **{'#power_domain_cells': 0}, **more)
              for at, more in ((0x4d8, {}), (0x538, {'apple__always_on': b''}), (0x548, {'power_domains': 0x538}))]
    if ssd:
        nodes += [node('mbox@0', compatible=b'apple,asc-mailbox-v4\0', phandle=0x17, power_domains=0x538, **off),
                  node('iommu@10000', compatible=b'apple,t6000-sart\0', phandle=0x18, power_domains=0x538, **off),
                  node('nvme@40000', compatible=b'apple,t8132-nvme-ans2\0apple,t8103-nvme-ans2\0', mboxes=0x17, apple__sart=0x18,
                       power_domains=struct.pack('>2I', 0x538, domain), **off)]
        if alias:
            aliases['ans'] = b'/soc/nvme@40000\0'
    tree = ssd_out.Tree.__new__(ssd_out.Tree)
    tree.root = node('', node('aliases', **aliases), node('chosen'), node('soc', *nodes), compatible=b'apple,j773g\0')
    tree.reserved, tree.cpu = [], 0
    return tree.blob()


# What the power manager says of the SSD's controller, and where, as device_list() has it.
POWER, POWERED, UNPOWERED = 0x280700538, 0x0f0020ff, 0x0f002300


def device_list(secure=True, filters=1, controllers=1):
    """What iBoot tells aura of the Mac's devices, as far as load looks at it.
    secure: as on a Mac with an M4 or newer, where aura looks at the SSD's filter."""
    def node(properties, *children):
        data = struct.pack('<2I', len(properties), len(children))
        for name, value in properties:
            data += name.encode().ljust(32, b'\0') + struct.pack('<I', len(value)) + value + bytes(-len(value) % 4)
        return data + b''.join(children)

    def powered(name, place):
        return bytes([0, 0, 0, place, 0, 0, 0, 0, 0, 0, place, 0]) + bytes(20) + name.encode().ljust(16, b'\0')
    cells = [('#address-cells', struct.pack('<I', 2)), ('#size-cells', struct.pack('<I', 2))]
    names = ['SIO', *['ANS'] * controllers, 'AFR']
    pmgr = node([('name', b'pmgr\0'), ('compatible', b'pmgr1,t8132\0'), ('reg', struct.pack('<2Q', 0x80700000, 0x10000)),
                 ('ps-regs', struct.pack('<3I', 0, 0x530, 0)), ('devices', b''.join(powered(name, at) for at, name in enumerate(names)))])
    ans = node([('name', b'ans\0'), ('compatible', b'iop,ascwrap-v6\0'), *[('nvme-secure-bar', b'\1\0\0\0')] * secure])
    sart = node([('name', b'sart-ans\0'), ('sart-version', struct.pack('<I', 3))])
    return node([('name', b'device-tree\0'), ('compatible', b'J773gAP\0'), *cells],
                node([('name', b'arm-io\0'), ('compatible', b'arm-io,t8132\0'), *cells, ('ranges', struct.pack('<3Q', 0, 0x200000000, 0x100000000))],
                     pmgr, ans, *[sart] * filters))


class Load(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.client, self.kit = Path(directory.name) / 'proxyclient', Path(directory.name) / 'kit'
        (self.client / 'aura').mkdir(parents=True)
        (self.client / 'tools').mkdir()
        # The Mac's memory from aura's first byte is a file, and the list of its devices another.
        self.memory, self.devices = Path(directory.name) / 'memory', Path(directory.name) / 'devices'
        self.mac()
        # What the Mac has of the tree, and what aura and Linux would get of it.
        self.sent = Path(directory.name) / 'sent'
        (self.client / 'tools/linux.py').write_text(
            'import json, sys\nfrom aura.proxy import *\nfrom aura.proxyutils import *\np = Proxy()\nu = ProxyUtils(p)\n'
            'tree = open(sys.argv[2], "rb").read()\n'
            f'memory = open({str(self.memory)!r}, "ab")\n'
            'at = 0x800 + memory.tell()\nmemory.write(tree)\nmemory.close()\n'
            'p.kboot_prepare_dt(at)\np.kboot_boot(0)\n'
            f'open({str(self.sent)!r}, "wb").write(tree)\n'
            'print(json.dumps([u.heap, *sys.argv[1:]]))\n')
        aura = b'code' * 5 + b'##aura_ver##1.2.3\0data'
        self.memory.write_bytes(aura + b'heap')
        (self.kit / 'dtbs').mkdir(parents=True)
        for name, data in (('vmlinuz', b'k'), ('initramfs.img', b'i' * 1001), ('cmdline', ARGUMENTS.encode() + b'\n'),
                           ('aura.bin', aura), ('dtbs/t6030-j514s.dtb', device_tree())):
            (self.kit / name).write_bytes(data)
        self.write_sums()

    def mac(self, power=UNPOWERED, prepared=0, watchdog=0, **what):
        """The Mac behind the stand-in. power: what its power manager says of the SSD's controller."""
        self.devices.write_bytes(device_list(**what))
        controllers = [POWER + 8 * at for at in range(what.get('controllers', 1))]
        properties = ['name', *['nvme-secure-bar'] * what.get('secure', True)]
        (self.client / 'aura/proxyutils.py').write_text(
            'from types import SimpleNamespace as made\n'
            'class Devices(dict):\n    _pmgr_path = "/arm-io/pmgr"\n    def pmgr_dev_get_addr(self, device):\n        return device.at\n'
            'class ProxyUtils:\n    def __init__(self, p, heap_size=None, aura_heap=1):\n'
            # As the client's Heap (aura/malloc.py), from where its proxyutils starts it.
            '        if heap_size % 64:\n            raise ValueError("heap end not aligned")\n'
            '        self.heap, self.iface, self.base = heap_size, self, 0x800\n'
            '        self.ba = made(devtree=0xfffffe0000100000, virt_base=0xfffffe0000000000, phys_base=0x10000000000)\n'
            f'        controllers = [made(name="ANS", at=at) for at in {controllers}]\n'
            f'        self.adt = Devices({{"/arm-io/ans": made(_properties=dict.fromkeys({properties})),\n'
            '                            "/arm-io/pmgr": made(devices=[made(name="SIO", at=0), *controllers])})\n'
            f'    def get_adt(self):\n        return open({str(self.devices)!r}, "rb").read()\n'
            '    def readmem(self, address, size):\n        if address >= 0x10000100000:\n            return self.get_adt()[address - 0x10000100000:][:size]\n'
            f'        return open({str(self.memory)!r}, "rb").read()[address - 0x800:][:size]\n'
            f'    def writemem(self, address, data):\n        with open({str(self.devices)!r}, "r+b") as devices:\n'
            '            devices.seek(address - 0x10000100000)\n            devices.write(data)\n')
        (self.client / 'aura/proxy.py').write_text(
            'class Proxy:\n    def wdt_disable(self):\n        print("watchdog off")\n'
            f'    def read32(self, address):\n        assert address in {controllers}, "only the power manager always answers"\n        return {power}\n'
            '    def kboot_prepare_dt(self, address):\n        print("aura prepares the tree")\n'
            # As aura 1.0.0b23.1 on a Mac with an M4, after a Stage 1 that switched the controller off.
            f'        if {what.get("secure", True)} and b"sart-ans" in open({str(self.devices)!r}, "rb").read():\n'
            '            raise SystemExit("Exception: SYNC. Unhandled exception, rebooting")\n'
            f'        return {prepared}\n'
            f'    def wdt_arm(self, seconds):\n        print("watchdog on for", seconds)\n        return {watchdog}\n'
            '    def kboot_boot(self, address):\n        print("aura starts Linux")\n')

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
        self.assertEqual(heap, (1 << 30) + 0x4000)
        self.assertEqual([Path(p).relative_to(self.kit).as_posix() for p in (kernel, initramfs)], ['vmlinuz', 'initramfs.img'])
        self.assertEqual(Path(dtb).name, 't6030-j514s.dtb')
        self.assertFalse(Path(dtb).exists(), 'the changed tree is left behind')
        self.assertEqual(options, ['--tty=/dev/ttyUSB0', '--compression', 'none', '--bootargs', f'{ARGUMENTS} kit.wait=60'])

    def test_makes_the_heap_end_where_the_client_takes_it(self):
        for size in 0, 1, 44, 64, 0x4000 - 1, 0x4000, 0x4000 + 1:
            with self.subTest(size):
                (self.kit / 'initramfs.img').write_bytes(b'i' * size)
                self.write_sums()
                result = self.load('t6030-j514s.dtb')
                self.assertEqual(result.returncode, 0, result.stderr)
                heap = json.loads(result.stdout.splitlines()[-1])[0]
                self.assertGreaterEqual(heap, (1 << 30) + size)
                self.assertLess(heap, (1 << 30) + size + 0x4000)

    def use_tree(self, blob):
        (self.kit / 'dtbs/t6030-j514s.dtb').write_bytes(blob)
        self.write_sums()

    def test_takes_the_ssd_out_of_the_tree(self):
        for name, blob in {
            'as in the kit': device_tree(),
            'a MacBook: the nodes have no status': device_tree(alias=False),
            'a J773g: the nodes are disabled': device_tree(status='disabled'),
            'the nodes are on': device_tree(status='okay', alias=False),
            'without the property': device_tree(handoff=False),
            'the SEP has another name': device_tree(sep='secure-enclave@4'),
        }.items():
            with self.subTest(name):
                self.use_tree(blob)
                result = self.load('t6030-j514s.dtb')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('aura starts Linux', result.stdout)
                sent = self.sent.read_bytes()
                self.assertNotIn(HANDOFF.encode(), sent)
                nodes = dict(ssd_out.Tree(sent).root.walk())
                self.assertNotIn('ans', nodes['/aliases'].properties)
                for node in 'mbox@0', 'iommu@10000', 'nvme@40000':
                    self.assertEqual(nodes[f'/soc/{node}'].properties['status'], b'disabled\0')
                self.assertIn('apple,sart', nodes['/soc/nvme@40000'].properties)    # aura looks for it
                kept = [at for at in ('4d8', '538', '548') if 'apple,always-on' in nodes[f'/soc/power-controller@{at}'].properties]
                self.assertEqual(kept, ['538', '548'], "what the SSD's nodes used, and nothing else")
                self.assertIn("the Mac's SSD is not in", result.stdout.split('aura prepares')[0])

    def test_keeps_aura_from_a_filter_without_power(self):
        for name, hidden, mac in (('an M4 with the controller off', True, {}),
                                  ('an M3, where aura does not look', False, {'secure': False}),
                                  ('an M3 with another name for the controller', False, {'secure': False, 'controllers': 0})):
            with self.subTest(name):
                self.mac(**mac)
                before = self.devices.read_bytes()
                result = self.load('t6030-j514s.dtb')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('aura starts Linux', result.stdout)
                (self.assertIn if hidden else self.assertNotIn)("doesn't get to see its filter", result.stdout.split('aura prepares')[0])
                # aura's PCIe looks for the filter's address later on some Macs.
                self.assertEqual(self.devices.read_bytes(), before)

    def test_starts_the_watchdog_right_before_linux(self):
        for watchdog in 0, -1:
            with self.subTest(watchdog):
                self.mac(watchdog=watchdog)
                result = self.load('t6030-j514s.dtb')
                self.assertEqual(result.returncode, 0, result.stderr)
                said = [line for line in result.stdout.splitlines() if 'watchdog' in line or line.startswith('aura ')]
                self.assertEqual(said[:3] + said[-1:], ['watchdog off', 'aura prepares the tree', 'watchdog on for 178', 'aura starts Linux'])
                self.assertEqual("can't start this Mac's watchdog" in result.stdout, watchdog != 0)

    def test_refuses_an_ssd_that_is_not_surely_off(self):
        for reason, mac in (('is not off (0xf0020ff)', {'power': POWERED}), ('is not off (0xf002344)', {'power': 0x0f002344}), ('has 0 devices for', {'controllers': 0}),
                            ('has 2 devices for', {'controllers': 2}), ("filter 0 times", {'filters': 0}), ("filter 2 times", {'filters': 2})):
            with self.subTest(reason):
                self.mac(**mac)
                before = self.devices.read_bytes()
                self.refused(reason, 't6030-j514s.dtb')
                self.assertEqual(self.devices.read_bytes(), before)

    def test_refuses_a_tree_it_cannot_take_the_ssd_out_of(self):
        for name, blob in {'no SSD': device_tree(ssd=False), 'no tree': b'd', 'an unknown power domain': device_tree(domain=0x17), 'cut off': device_tree()[:-300]}.items():
            with self.subTest(name):
                self.use_tree(blob)
                self.refused("cannot take the Mac's SSD out of", 't6030-j514s.dtb')

    def test_refuses_another_tree_in_the_macs_memory(self):
        loader = self.client / 'tools/linux.py'
        loader.write_text(loader.read_text().replace('memory.write(tree)', "memory.write(open(%r, 'rb').read())" % str(self.kit / 'dtbs/t6030-j514s.dtb')))
        self.refused('has another device tree', 't6030-j514s.dtb')
        self.assertFalse(self.sent.exists())

    def test_refuses_a_loader_that_starts_linux_some_other_way(self):
        loader = self.client / 'tools/linux.py'
        loader.write_text(loader.read_text().replace('p.kboot_prepare_dt(at)\n', ''))
        self.refused('in a way load does not know', 't6030-j514s.dtb')

    def refused(self, reason, *arguments):
        result = self.load(*arguments)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(reason, result.stderr)
        self.assertNotIn('aura prepares', result.stdout)
        self.assertNotIn('aura starts', result.stdout)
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

    def test_refuses_a_list_that_leaves_something_out(self):
        sums = (self.kit / 'SHA256SUMS').read_text().splitlines(keepends=True)
        for line in sums:
            name = line.split()[1]
            with self.subTest(name):
                (self.kit / 'SHA256SUMS').write_text(''.join(other for other in sums if other != line))
                self.refused(f'SHA256SUMS does not name {name}', 't6030-j514s.dtb')
        (self.kit / 'SHA256SUMS').write_text('')
        self.refused('SHA256SUMS does not name', 't6030-j514s.dtb')

    def follows(self, data):
        """The kit's initramfs, which holds the start of an archive too, and data behind it."""
        initramfs = self.kit / 'initramfs.img'
        initramfs.write_bytes(b'i' * 1000 + b'070701..')
        self.write_sums()
        with initramfs.open('ab') as stream:
            stream.write(data)

    def archive(self, *names, content=b'firmware'):
        """As kit/README.md makes it, by cpio itself."""
        with tempfile.TemporaryDirectory() as directory:
            for name in names:
                (Path(directory) / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(directory) / name).write_bytes(content)
            return subprocess.run(['cpio', '--quiet', '-o', '-H', 'newc', '-R', '0:0'], cwd=directory, check=True,
                                  input='\n'.join(names).encode(), capture_output=True).stdout

    @unittest.skipUnless(shutil.which('cpio'), 'needs cpio')
    def test_takes_the_macs_firmware_behind_the_initramfs(self):
        for size in 0, 1, 510, 4096:
            with self.subTest(size):
                self.follows(self.archive('kit/firmware.cpio', content=b'070701' * size))
                result = self.load('t6030-j514s.dtb')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("the Mac's Wi-Fi firmware is in the kit", result.stdout)

    @unittest.skipUnless(shutil.which('cpio'), 'needs cpio')
    def test_refuses_anything_else_in_the_initramfs(self):
        firmware = self.archive('kit/firmware.cpio')
        for name, data in {
            'another first program': self.archive('init'),
            'another storage-guard with the firmware': self.archive('kit/firmware.cpio', 'kit/storage-guard'),
            'the firmware without its folder': self.archive('firmware.cpio'),
            'another archive behind the firmware': firmware + self.archive('init'),
            'the same, a byte off': firmware + b'\0' + self.archive('init'),
            'the firmware, cut off': firmware[:130],
            'the firmware, a byte off': b'\0' + firmware,
            'no archive': b'0' * 100,
            'nothing but its start': b'070701',
        }.items():
            with self.subTest(name):
                self.follows(data)
                self.refused("initramfs.img is not the kit's", 't6030-j514s.dtb')
        for name, data in {'cut off': b'i' * 900, 'empty': b'', 'a byte changed': b'i' * 500 + b'j' + b'i' * 500}.items():
            with self.subTest(name):
                self.follows(b'')
                (self.kit / 'initramfs.img').write_bytes(data)
                self.refused("initramfs.img is not the kit's", 't6030-j514s.dtb')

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
