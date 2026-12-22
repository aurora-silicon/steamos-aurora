"""kit/boot-disk entry: which kernel and initramfs a GRUB configuration starts."""
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARGUMENTS = 'root=/dev/disk/by-partsets/self/rootfs rootfstype=btrfs ro  loglevel=3 panic=30'
SLOT = ['/aurora/vmlinuz', '/aurora/initramfs.img', ARGUMENTS]
PARTS = {name: f'0000000{number}-0000-4000-8000-000000000000' for number, name in enumerate(('A', 'B', 'esp'))}


class Entry(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def slot(self):
        """The configuration the layer writes for slot A's GRUB."""
        sets = self.directory / 'efi/SteamOS/partsets'
        sets.mkdir(parents=True, exist_ok=True)
        for name, part in {'self': 'A', 'A': 'A', 'other': 'B', 'B': 'B'}.items():
            (sets / name).write_text(f'efi {PARTS[part]}\n')
        (sets / 'shared').write_text(f'esp {PARTS["esp"]}\n')
        return subprocess.run([ROOT / 'layer/files/usr/lib/steamos-aurora/grub-config', self.directory / 'efi', 'SteamOS', ARGUMENTS],
                              capture_output=True, text=True, check=True).stdout

    def entry(self, config):
        path = self.directory / 'grub.cfg'
        path.write_text(config)
        return subprocess.run([ROOT / 'kit/boot-disk', 'entry', path], capture_output=True, text=True)

    def starts(self, config, expected=SLOT):
        result = self.entry(config)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split('\n'), [*expected, ''])

    def stops(self, config, reason):
        result = self.entry(config)
        self.assertEqual((result.returncode, result.stdout), (1, ''))
        self.assertIn(reason, result.stderr)

    def test_the_layers_configuration(self):
        self.starts(self.slot())

    def test_first_boot(self):
        self.starts('set timeout=0\nlinux /vmlinuz-linux-aurora console=tty0 loglevel=4\ninitrd /initramfs-steamos-firstboot.img\nboot\n',
                    ['/vmlinuz-linux-aurora', '/initramfs-steamos-firstboot.img', 'console=tty0 loglevel=4'])

    def test_every_place_of_the_commands(self):
        kernel, initramfs = f'linux /aurora/vmlinuz {ARGUMENTS}', 'initrd /aurora/initramfs.img'
        for body in (
            f'{kernel}\n{initramfs}\nboot',
            f'  if {kernel}; then\n    {initramfs}\n    boot\n  fi\n  echo "It does not start."',
            f'if {kernel}; then\n  if {initramfs}; then\n    boot\n  fi\nfi',
            f'if {kernel}\nthen\n\tif {initramfs}\n\tthen boot; fi\nfi',
            f'if {kernel}; then if {initramfs}; then boot; fi; fi',
            f'if {kernel}; then {initramfs}; boot; fi',
            f'if ! {kernel}; then echo no; elif ! {initramfs} ; then echo no; else boot; fi',
        ):
            with self.subTest(body):
                self.starts(f'# linux /old quiet\nset timeout=1\nmenuentry "SteamOS" --id this {{\n{body}\n}}\n')
                self.starts(f'menuentry "SteamOS" --id this {{ {body}\n}}\n')

    def test_no_choice_is_made(self):
        kernel, initramfs = 'linux /vmlinuz quiet', 'initrd /initramfs.img'
        for config, reason in (
            ('', "0 'linux' commands"),
            (initramfs, "0 'linux' commands"),
            (kernel, "0 'initrd' commands"),
            (f'{kernel}\n{initramfs}\n{kernel}', "2 'linux' commands"),
            (f'if {kernel}; then {initramfs}; else linux /other quiet; fi', "2 'linux' commands"),
            (f'{kernel}\nif {initramfs}; then boot; else {initramfs}; fi', "2 'initrd' commands"),
            (f'{kernel}\n{initramfs}\nmenuentry "Other" {{ initrd /other.img\n}}', "2 'initrd' commands"),
            (f'linux ($root)/vmlinuz quiet\n{initramfs}', 'only GRUB can read'),
            (f'linux /vmlinuz a="b;c"\n{initramfs}', 'only GRUB can read'),
            (f'linux /vmlinuz quiet \\\n  panic=30\n{initramfs}', 'only GRUB can read'),
            (f'linux /vmlinuz\n{initramfs}', 'KERNEL ARGUMENTS'),
            (f'{kernel}\ninitrd /a.img /b.img', 'one initramfs'),
        ):
            with self.subTest(config):
                self.stops(config, reason)

    def test_a_second_kernel_in_the_layers_configuration(self):
        config = self.slot()
        marker = '    echo "The kernel of slot A does not load."\n'
        self.assertIn(marker, config)
        self.stops(config.replace(marker, marker + f'    linux /aurora/vmlinuz.old {ARGUMENTS}\n'), "2 'linux' commands")


if __name__ == '__main__':
    unittest.main()
