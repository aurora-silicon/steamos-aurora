"""kit/installer-esp: the ESP of an installer payload, and what became of it."""
import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'kit/installer-esp'
APP = 'aurora/recovery/Aurora Installer.app/Contents/Info.plist'


class InstallerESP(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.out = self.directory / 'out'
        self.files = {name: name.encode() for name in (
            'boot.img', 'aurora-volume.icns', 'esp/EFI/BOOT/BOOTAA64.EFI', 'esp/EFI/BOOT/grub.cfg', f'esp/{APP}',
            'esp/m1n1/boot.bin', 'esp/m1n1/boot-j274.bin', 'esp/m1n1/boot-ctxr.bin', 'esp/m1n1/boot-ctxr-j700.bin')}

    def fill(self):
        payload = self.directory / 'payload'
        payload.mkdir()
        with zipfile.ZipFile(payload / 'steamos.zip', 'w') as archive:
            for name, data in self.files.items():
                archive.writestr(name, data)
        (payload / 'installer-data-steamos-gamemode.json').write_text(json.dumps({'os_list': [{'package': 'steamos.zip'}]}))
        return self.run_script(payload, self.out)

    def run_script(self, *arguments):
        return subprocess.run([SCRIPT, *arguments], capture_output=True, text=True)

    def installed(self):
        self.assertEqual(self.fill().returncode, 0)
        esp = self.directory / 'esp'
        shutil.copytree(self.out, esp)
        shutil.move(esp / 'EFI/BOOT/BOOTAA64.EFI', esp / 'aurora/firstboot.efi')
        (esp / 'EFI/BOOT/BOOTAA64.EFI').write_text('steamcl')
        (esp / 'aurora/steamos-installed').touch()
        return esp

    def test_holds_what_the_installer_puts_there(self):
        self.assertEqual(self.fill().returncode, 0)
        files = {path.relative_to(self.out).as_posix() for path in self.out.rglob('*') if path.is_file()}
        self.assertLessEqual({APP, 'EFI/BOOT/BOOTAA64.EFI', 'm1n1/boot.bin', 'm1n1/boot-ctxr.bin', 'asahi/stub_info.json'}, files)
        self.assertFalse(files & {'boot.img', 'm1n1/boot-j274.bin', 'm1n1/boot-ctxr-j700.bin', 'vendorfw/firmware.cpio'})
        self.assertEqual((self.out / APP).read_bytes(), self.files[f'esp/{APP}'])

    def test_needs_the_app_for_recovery(self):
        del self.files[f'esp/{APP}']
        result = self.fill()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Info.plist', result.stderr)

    def test_refuses_a_payload_with_the_installers_own_files(self):
        self.files['esp/asahi/stub_info.json'] = b''
        self.assertIn('which the installer writes', self.fill().stderr)

    def test_an_installation_keeps_them(self):
        result = self.run_script('--kept', self.out, self.installed())
        self.assertEqual((result.returncode, result.stderr), (0, ''))

    def test_notices_a_file_in_the_place_of_the_apps_folder(self):
        esp = self.installed()
        folder = (esp / APP).parents[2]
        shutil.rmtree(folder)
        folder.touch()
        result = self.run_script('--kept', self.out, esp)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(APP, result.stderr)

    def test_notices_a_lost_first_boot_loader(self):
        esp = self.installed()
        (esp / 'aurora/firstboot.efi').unlink()
        self.assertIn('EFI/BOOT/BOOTAA64.EFI', self.run_script('--kept', self.out, esp).stderr)


if __name__ == '__main__':
    unittest.main()
