"""tests/virtual-usb, with this test in the place of the kernel."""
import importlib.machinery
import importlib.util
import os
import socket
import struct
import tempfile
import threading
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name('virtual-usb')
loader = importlib.machinery.SourceFileLoader('virtual_usb', str(SCRIPT))
virtual_usb = importlib.util.module_from_spec(importlib.util.spec_from_loader('virtual_usb', loader))
loader.exec_module(virtual_usb)
SIZE = 8 << 20


class VirtualUsb(unittest.TestCase):
    def setUp(self):
        self.file = tempfile.NamedTemporaryFile()
        self.file.truncate(SIZE)
        self.wire, theirs = socket.socketpair()
        self.wire.settimeout(10)
        self.number = 0
        self.drive = virtual_usb.Drive(theirs, self.file.name, 'SERIAL-1')
        self.server = threading.Thread(target=self.drive.serve)
        self.server.start()

    def tearDown(self):
        self.wire.close()
        self.server.join(10)
        self.assertFalse(self.server.is_alive())
        os.close(self.drive.file)
        self.drive.wire.close()
        self.file.close()

    def take(self, length):
        data = b''
        while len(data) < length:
            data += self.wire.recv(length - len(data))
        return data

    def request(self, endpoint, length=0, data=None, setup=bytes(8)):
        """Its status, and what came back, or how much was taken."""
        self.number += 1
        to_host = data is None
        self.wire.sendall(struct.pack('>6I4i', 1, self.number, 0, to_host, endpoint, 0, length if to_host else len(data), 0, 0, 0)
                          + setup + (b'' if to_host else data))
        kind, number, _, _, _, status, done = struct.unpack_from('>5I2i', self.take(48))
        self.assertEqual((kind, number), (3, self.number))
        return status, self.take(done) if to_host else done

    def describe(self, kind, number=0, length=255):
        return self.request(0, length, setup=struct.pack('<BBHHH', 0x80, 6, kind << 8 | number, 0, length))

    def scsi(self, block, length=0, data=None, pieces=1):
        """As usb-storage does it: the command, its data, its status."""
        expected = length if data is None else len(data)
        self.assertEqual(self.request(2, data=struct.pack('<4sIIBBB', b'USBC', 77, expected, 0x80 if data is None else 0, 0, len(block))
                                      + block.ljust(16, b'\0')), (0, 31))
        got = b''
        if data:
            for at in range(0, expected, expected // pieces):
                piece = data[at:at + expected // pieces]
                self.assertEqual(self.request(2, data=piece), (0, len(piece)))
        while data is None and len(got) < length:
            size = length // pieces
            status, part = self.request(1, size)
            self.assertEqual(status, 0)
            got += part
            if len(part) < size:
                break
        status, end = self.request(1, 13)
        self.assertEqual((status, len(end)), (0, 13))
        name, tag, residue, failed = struct.unpack('<4sIIB', end)
        self.assertEqual((name, tag), (b'USBS', 77))
        self.assertEqual(residue, expected - (len(data) if data else len(got)))
        return failed, got

    def refusal(self):
        return self.scsi(bytes([3, 0, 0, 0, 18, 0]), 18)[1]

    def test_it_says_what_it_is(self):
        self.assertEqual(self.describe(1)[1], virtual_usb.DEVICE)
        self.assertEqual(self.describe(1, length=8), (0, virtual_usb.DEVICE[:8]))
        configuration = self.describe(2)[1]
        self.assertEqual(struct.unpack_from('<H', configuration, 2)[0], len(configuration))
        self.assertEqual(self.describe(3, 3)[1][2:].decode('utf-16-le'), 'SERIAL-1')
        self.assertEqual(self.describe(15), (-32, b''))
        self.assertEqual(self.scsi(bytes([0x12, 0, 0, 0, 36, 0]), 36)[1][8:14], b'Aurora')
        self.assertEqual(self.scsi(bytes([0x25]) + bytes(9), 8), (0, struct.pack('>II', SIZE // 512 - 1, 512)))
        self.assertEqual(self.scsi(bytes([0x1a, 0, 0x3f, 0, 192, 0]), 192), (0, bytes([15, 0, 0, 0, 8, 10, 4]) + bytes(9)))

    def test_it_keeps_what_is_written(self):
        data = os.urandom(120 << 10)
        for sector, pieces in (0, 1), (5000, 30), (SIZE // 512 - 240, 2):
            place = struct.pack('>I', sector) + b'\0' + struct.pack('>H', 240) + b'\0'
            self.assertEqual(self.scsi(b'\x2a\0' + place, data=data, pieces=pieces), (0, b''))
            self.assertEqual(self.scsi(b'\x28\0' + place, len(data), pieces=pieces), (0, data))
            self.assertEqual(self.scsi(b'\x35' + bytes(9)), (0, b''))
        self.assertEqual(Path(self.file.name).read_bytes(), data + bytes(5000 * 512 - len(data)) + data
                         + bytes(SIZE - 5000 * 512 - 2 * len(data)) + data)

    def test_it_refuses_what_is_not_there(self):
        beyond = struct.pack('>I', SIZE // 512 - 1) + b'\0\0\x02\0'
        self.assertEqual(self.scsi(b'\x28\0' + beyond, 1024), (1, b''))
        self.assertEqual((self.refusal()[2], self.refusal()[2]), (5, 0))
        self.assertEqual(self.scsi(b'\x2a\0' + beyond, data=b'x' * 1024), (1, b''))
        self.assertEqual(self.refusal()[12], 0x21)
        self.assertEqual(self.scsi(bytes([0x9e, 0x10]) + bytes(14), 32), (1, b''))
        self.assertEqual(self.refusal()[12], 0x20)
        self.assertEqual(Path(self.file.name).read_bytes(), bytes(SIZE))

    def test_a_request_that_is_taken_back(self):
        self.wire.sendall(struct.pack('>6I', 2, 9, 0, 0, 0, 8).ljust(48, b'\0'))
        self.assertEqual(self.take(48), struct.pack('>6I', 4, 9, 0, 0, 0, 0).ljust(48, b'\0'))
        self.assertEqual(self.scsi(bytes(6)), (0, b''))


if __name__ == '__main__':
    unittest.main()
