"""tools/check-steamos-files, tools/check-payload: a file of SteamOS's under
another name is found in everything that leaves the machine that has SteamOS."""
import base64
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

repo = Path(__file__).resolve().parent.parent
tool = repo / 'tools/check-steamos-files'
SECRET = b"Steam's own file\n" * 40
OURS = b'made here\n'
LICENCE = b'Permission is granted\n'
LGPL = b'Lesser General Public\n'


def write(path, data=OURS):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def pack(directory, archive):
    """A directory as a tar archive packed with zstd, as Valve and assemble-layer pack theirs."""
    tar = subprocess.run(['tar', '-C', directory, '-cf', '-', '.'], check=True, stdout=subprocess.PIPE).stdout
    archive.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['zstd', '-q', '-o', archive], input=tar, check=True)


def initramfs(directory, output):
    """Two archives one after the other, the second packed, as mkinitcpio writes them."""
    parts = []
    for part in ('early', 'main'):
        names = subprocess.run(['find', '.', '-mindepth', '1'], cwd=directory / part, check=True,
                               stdout=subprocess.PIPE).stdout
        parts.append(subprocess.run(['cpio', '-o', '-H', 'newc', '--quiet'], cwd=directory / part, input=names,
                                    check=True, stdout=subprocess.PIPE).stdout)
    packed = subprocess.run(['zstd', '-q', '-c'], input=parts[1], check=True, stdout=subprocess.PIPE).stdout
    write(output, parts[0] + packed)


def ext4(directory, output):
    with open(output, 'wb') as image:
        image.truncate(16 << 20)
    subprocess.run(['mke2fs', '-q', '-t', 'ext4', '-d', directory, output], check=True)


class SteamosFiles(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        steamos, client = self.work / 'steamos', self.work / 'client'
        write(steamos / 'rootfs/etc/empty', b'')
        write(steamos / 'rootfs/usr/bin/steam', SECRET)
        write(steamos / 'rootfs/usr/share/alsa/alsa.conf', b'alsa\n')
        write(steamos / 'rootfs/usr/share/licenses/some/COPYING', LICENCE)
        write(steamos / 'rootfs/usr/share/doc/systemd/LICENSE.LGPL2.1', LGPL)
        (steamos / 'rootfs/usr/bin/link').symlink_to('steam')
        write(client / 'steamwebhelper', SECRET * 2)
        pack(client, steamos / 'rootfs/usr/lib/steam/steam.tar.zst')
        write(steamos / 'bundle/rootfs.img.caibx', SECRET * 3)
        write(steamos / 'release.raucb', SECRET * 4)
        self.list = self.work / 'list'
        self.run_tool('list', steamos / 'rootfs', steamos, self.list)

    def run_tool(self, *arguments, tool=tool, finds=None):
        done = subprocess.run([tool, *arguments], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if finds is None:
            self.assertEqual(done.returncode, 0, done.stdout)
        else:
            self.assertNotEqual(done.returncode, 0, done.stdout)
            self.assertIn(finds, done.stdout)
        return done.stdout

    def layer(self, directory, files=()):
        """tools/assemble-layer's output, with files, {path: content}, in the layer."""
        tree = self.work / 'layer-tree'
        shutil.rmtree(tree, ignore_errors=True)
        write(tree / 'usr/lib/aurora')
        write(tree / 'usr/share/alsa/alsa.conf', b'alsa\n')
        for path, data in dict(files).items():
            write(tree / path, data)
        shutil.rmtree(directory, ignore_errors=True)
        write(directory / 'layer.json', b'{}\n')
        pack(tree, directory / 'layer.tar.zst')
        return directory

    def bundle(self, name=None, secret=SECRET):
        """A small tools/build-image bundle, with SteamOS's file at name."""
        work = Path(tempfile.mkdtemp(dir=self.work))
        write(work / 'system/usr/bin/tool')
        write(work / 'system/usr/lib/packaged', b'alsa\n')
        write(work / 'system/usr/lib/for-root-only')
        for part in ('early', 'main'):
            write(work / 'initramfs' / part / 'init')
        write(work / 'boot/vmlinuz-linux-aurora')
        write(work / 'root/marker')
        write(work / 'bundle/image.json', b'{}\n')
        write(work / 'bundle/esp/EFI/BOOT/BOOTAA64.EFI')
        layer = {}
        if name and name.startswith('layer/'):
            layer[name.removeprefix('layer/')] = secret
        elif name:
            write(work / name, secret)
        self.layer(work / 'boot/steamos/layer', layer)
        subprocess.run(['mksquashfs', work / 'system', work / 'boot/steamos/system.sqfs', '-quiet', '-no-progress',
                        '-p', 'usr/lib/for-root-only m 110 0 0'], check=True, stdout=subprocess.DEVNULL)
        initramfs(work / 'initramfs', work / 'boot/initramfs-steamos-firstboot.img')
        for image in ('boot', 'root'):
            ext4(work / image, work / f'bundle/{image}.img')
        return work / 'bundle'

    def test_the_list_has_every_file(self):
        listed = {line.split('  ', 1)[1]: line.split('  ', 1)[0] for line in self.list.read_text().splitlines()}
        self.assertEqual(set(listed), {
            'etc/empty', 'usr/bin/steam', 'usr/share/alsa/alsa.conf',
            'usr/share/doc/systemd/LICENSE.LGPL2.1', 'usr/share/licenses/some/COPYING', 'usr/lib/steam/steam.tar.zst',
            'usr/lib/steam/steam.tar.zst/steamwebhelper', 'bundle/rootfs.img.caibx', 'release.raucb'})
        self.assertEqual(listed['usr/bin/steam'], hashlib.sha256(SECRET).hexdigest())

    @unittest.skipIf(os.geteuid() == 0, 'root can read every file')
    def test_a_file_it_cannot_read(self):
        steamos = self.work / 'steamos'
        for path in ('usr/bin/steam', 'usr/bin'):
            with self.subTest(path):
                mode = (steamos / 'rootfs' / path).stat().st_mode
                (steamos / 'rootfs' / path).chmod(0)
                self.run_tool('list', steamos / 'rootfs', steamos, self.work / 'other', finds='Permission denied')
                (steamos / 'rootfs' / path).chmod(mode)

    def test_the_layer(self):
        self.run_tool('layer', self.list, self.layer(self.work / 'layer'))
        for name, data in {
            'usr/bin/aurora-helper': SECRET,
            'usr/lib/aurora.bin': SECRET * 2,
            'usr/share/aurora/index': SECRET * 3,
            # Where a public package's files may be the same, SteamOS's others may not.
            'usr/share/alsa/pcm/aurora.conf': SECRET,
            'usr/share/aurora/alsa.conf': b'alsa\n',
            'usr/lib/marker': b'',
        }.items():
            with self.subTest(name):
                self.run_tool('layer', self.list, self.layer(self.work / 'layer', {name: data}), finds=name)
        with self.subTest('beside the archive'):
            write(self.layer(self.work / 'layer') / 'notes.txt', SECRET)
            self.run_tool('layer', self.list, self.work / 'layer', finds='upload/notes.txt')

    def test_the_compiled_packages(self):
        stage = self.work / 'stage'
        write(stage / 'alsa-lib/usr/share/alsa/alsa.conf', b'alsa\n')
        self.run_tool('stage', self.list, stage)
        for name in ('gamescope/usr/bin/gamescope', 'steam'):
            with self.subTest(name):
                write(stage / name, SECRET)
                self.run_tool('stage', self.list, stage, finds=name.split('/', 1)[-1])
                (stage / name).unlink()

    def packages(self, signer='archlinuxarm', package='alsa-lib', data=b'alsa\n'):
        """A list from "check-steamos-files packages"."""
        listed = self.work / 'packages'
        listed.write_text(f'{hashlib.sha256(data).hexdigest()} {signer} {package}\n')
        return listed

    def test_the_image(self):
        packages = self.packages()
        printed = self.run_tool('image', self.list, self.bundle(), packages)
        self.assertIn('1 packages Arch Linux ARM signed (alsa-lib 1)', printed)
        for name in ('system/usr/bin/other', 'initramfs/early/other', 'initramfs/main/usr/bin/other', 'boot/other',
                     'root/other', 'layer/usr/bin/other', 'bundle/esp/EFI/other.efi', 'bundle/other.txt'):
            with self.subTest(name):
                self.run_tool('image', self.list, self.bundle(name), packages,
                              finds="is SteamOS's usr/bin/steam")
        # Only the file a package lists is the package's.
        with self.subTest('a packaged name'):
            self.run_tool('image', self.list, self.bundle('system/usr/lib/packaged'), packages,
                          finds="usr/lib/packaged is SteamOS's usr/bin/steam")

        # Another signer's package counts when image/shared-files names it.
        bundle = self.bundle()
        self.run_tool('image', self.list, bundle, self.packages('aurora', 'pipewire'))
        with self.subTest('a package nobody named'):
            self.run_tool('image', self.list, bundle, self.packages('aurora', 'alsa-lib'),
                          finds="usr/lib/packaged is SteamOS's usr/share/alsa/alsa.conf")

    def test_the_packages(self):
        """Who signed a package is found out from its archive, not from what the image says."""
        copy, home, cache, databases = (self.work / name for name in ('repo', 'gnupg', 'cache', 'sync'))
        for name in ('tools/check-steamos-files', 'lib/steamos_files.py'):
            write(copy / name, (repo / name).read_bytes())
        for directory in (home, cache, databases):
            directory.mkdir(mode=0o700)
        gpg = ['gpg', '--homedir', home, '--batch', '--quiet', '--pinentry-mode', 'loopback', '--passphrase', '']
        self.addCleanup(subprocess.run, ['gpgconf', '--homedir', home, '--kill', 'all'])
        for key in ('archlinuxarm', 'aurora', 'stranger'):
            subprocess.run([*gpg, '--quick-gen-key', key, 'ed25519', 'sign'], check=True, stderr=subprocess.DEVNULL)
            if key != 'stranger':
                public = subprocess.run([*gpg, '--armor', '--export', key], check=True, stdout=subprocess.PIPE).stdout
                write(copy / f'keys/pacman/{key}.gpg', public)

        signatures = {}

        def package(name, key, data=OURS):
            tree = self.work / 'package' / name
            write(tree / '.PKGINFO', f'pkgname = {name}\npkgver = 1-1\n'.encode())
            write(tree / '.MTREE', gzip.compress(
                f'#mtree\n./usr/lib/{name} size=1 sha256digest={hashlib.sha256(data).hexdigest()}\n'.encode()))
            write(tree / 'usr/lib' / name, data)
            path = cache / f'{name}-1-1-aarch64.pkg.tar.zst'
            path.unlink(missing_ok=True)
            subprocess.run(['tar', '-C', tree, '--zstd', '-cf', path, '.PKGINFO', '.MTREE', 'usr'], check=True)
            signature = subprocess.run([*gpg, '--local-user', key, '--detach-sign', '--output', '-', path],
                                       check=True, stdout=subprocess.PIPE).stdout
            signatures[path.name] = signature
            entry = self.work / 'entries' / f'{name}-1-1/desc'
            write(entry, f'%FILENAME%\n{path.name}\n\n%PGPSIG%\n{base64.b64encode(signature).decode()}\n\n'.encode())
            subprocess.run(['tar', '-C', self.work / 'entries', '-czf', databases / 'core.db', '.'], check=True)
            return path

        def listed(**expected):
            self.run_tool('packages', cache, databases, self.work / 'packages', tool=copy / 'tools/check-steamos-files',
                          **expected)

        (copy / 'tools/check-steamos-files').chmod(0o755)
        package('alsa-lib', 'archlinuxarm')
        package('pipewire', 'aurora', SECRET)
        listed()
        self.assertEqual((self.work / 'packages').read_text(),
                         f'{hashlib.sha256(OURS).hexdigest()} archlinuxarm alsa-lib\n'
                         f'{hashlib.sha256(SECRET).hexdigest()} aurora pipewire\n')
        with self.subTest('its signature is not in the database'):
            (databases / 'core.db').rename(databases / 'core.db.old')
            listed(finds='no key in keys/pacman signed it')
            for path in cache.glob('*.zst'):
                path.with_name(f'{path.name}.sig').write_bytes(signatures[path.name])
            listed()
            for path in cache.glob('*.sig'):
                path.unlink()
        with self.subTest('a key that is not in keys/pacman'):
            package('steam', 'stranger')
            listed(finds='steam-1-1-aarch64.pkg.tar.zst: no key in keys/pacman signed it')
            (cache / 'steam-1-1-aarch64.pkg.tar.zst').unlink()
        with self.subTest('an archive changed after it was signed'):
            with open(package('alsa-lib', 'archlinuxarm'), 'ab') as archive:
                archive.write(b'x')
            listed(finds='alsa-lib-1-1-aarch64.pkg.tar.zst: no key in keys/pacman signed it')

    def test_a_list_of_nothing(self):
        self.list.write_text('')
        self.run_tool('layer', self.list, self.layer(self.work / 'layer'), finds='is not a list')

    def payload(self, extra=(), beside=(), licence=LICENCE):
        """A small payload for a bundle, and an installer whose generator accepts it."""
        work = Path(tempfile.mkdtemp(dir=self.work))
        for name in ('boot.img', 'root.img', 'esp/m1n1/boot.bin'):
            write(work / 'bundle' / name)
        write(work / 'bundle/esp/aurora/licenses/grub/COPYING', licence)
        write(work / 'bundle/image.json', json.dumps(
            {'image_version': 'v1', 'root_bytes': 1, 'efi_volume_id': '1234abcd'}).encode())
        payload, metadata = work / 'payload/steamos-gamemode-v1.zip', 'installer-data-steamos-gamemode.json'
        payload.parent.mkdir()
        with zipfile.ZipFile(payload, 'w') as archive:
            for name in ('boot.img', 'root.img', 'esp/m1n1/boot.bin', 'esp/aurora/recovery/app', 'aurora-volume.icns'):
                archive.writestr(name, OURS)
            archive.writestr('esp/aurora/licenses/grub/COPYING', licence)
            for name, data in dict(extra).items():
                archive.writestr(name, data)
        write(payload.parent / metadata, json.dumps({'os_list': [{
            'installation_profile': 'steamos-gamemode', 'layout_kind': 'steamos-ab-v1', 'package': payload.name,
            'partitions': [{'name': 'EFI', 'volume_id': '0x1234abcd'}, {'name': 'Boot'},
                           {'name': 'Root', 'size': '1B', 'expand': True}]}]}).encode())
        write(payload.parent / 'delivery.json', json.dumps({
            'installation_profile': 'steamos-gamemode', 'release_id': 'v1', 'artifacts': {
                path.name: {'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
                for path in payload.parent.iterdir()}}).encode())
        for name, data in dict(beside).items():
            write(payload.parent / name, data)
        write(work / 'installer/macOS/scripts/supported-models.json', b'["a"]')
        write(work / 'installer/macOS/scripts/make-unsigned-catalog.py',
              b'import sys\nopen(sys.argv[sys.argv.index("--output") + 1], "w").write(\'{"models": [1]}\')\n')
        return payload.parent, work / 'bundle', work / 'installer', self.list

    def test_the_payload(self):
        check = repo / 'tools/check-payload'
        for licence in (LICENCE, LGPL):
            self.assertIn("a public licence's text", self.run_tool(*self.payload(licence=licence), tool=check))
        with self.subTest('among the licence texts'):
            self.run_tool(*self.payload(licence=SECRET), tool=check,
                          finds="bundle/esp/aurora/licenses/grub/COPYING is SteamOS's usr/bin/steam")
        for name, data, finds in (
            ('esp/aurora/recovery/other', SECRET, "esp/aurora/recovery/other is SteamOS's usr/bin/steam"),
            ('esp/aurora/recovery/COPYING', LICENCE, "recovery/COPYING is SteamOS's usr/share/licenses/some"),
            ('esp/aurora/recovery/LICENSE', LGPL, "recovery/LICENSE is SteamOS's usr/share/doc/systemd"),
            ('esp/EFI/other.efi', OURS, 'the payload holds esp/EFI/other.efi'),
            ('other', OURS, 'the payload holds other'),
        ):
            with self.subTest(name):
                self.run_tool(*self.payload({name: data}), tool=check, finds=finds)
        with self.subTest('beside the archive'):
            self.run_tool(*self.payload(beside={'other': OURS}), tool=check, finds="['other'] lies beside the payload")


if __name__ == '__main__':
    unittest.main()
