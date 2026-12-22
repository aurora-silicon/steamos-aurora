"""tools/source-licenses, tools/image-licences and lib/licences.py: nothing gets
into the layer or the image without its licence text and its exact source."""
import collections
import contextlib
import hashlib
import importlib
import io
import runpy
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

repo = Path(__file__).resolve().parent.parent
MIT = ('Copyright Somebody\nPermission is hereby granted, free of charge, to any person obtaining a copy\n'
       'of this software to deal in it without restriction.\nThe above copyright notice and this permission notice\n'
       'shall be included in all copies.\nTHE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY.\n')
GPL = 'GNU GENERAL PUBLIC LICENSE\n  Version 2, June 1991\n' + 'its terms ' * 9 + '\nEND OF TERMS AND CONDITIONS\n'


def text(title):
    """A licence text of no licence there is."""
    return f'{title}\n' + 'you may do this and that ' * 5 + '\n'


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class SourceLicenses(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        source = self.source = self.work / 'root/src/project'
        write(source / 'LICENSE', text('the project'))
        write(source / '.gitmodules', '[submodule "x"]\n\tpath = src/module\n\turl = https://example.org/x\n')
        write(source / 'src/main.c', '// Copyright A\n// All rights reserved.\n#include "x.h"\n/* a comment */\nint main;\n')
        write(source / 'src/other.c', '/* Copyright A\n * All rights reserved.\n */\n')
        write(source / 'src/module/COPYING', text('the submodule'))
        write(source / 'src/module/LICENSES/MIT', MIT)
        write(source / 'src/module/x.h', 'int x;\n')
        write(source / 'subprojects/unused/unused.c', 'int unused;\n')
        write(source / 'subprojects/header/header.h',
              '/**\n * Copyright Somebody\n * Permission is hereby granted\n */\nint header;\n')
        self.files = ['/build/a ../../src/project/src/main.c', '/build/a /src/project/src/other.c',
                      '/build/a ../../src/project/src/module/x.h', '/build/a generated.h', '/build/a /usr/include/stdio.h',
                      '/build/a ../../src/project/subprojects/header/header.h']

    def collect(self, finds=None):
        out = Path(tempfile.mkdtemp(dir=self.work)) / 'out'
        done = subprocess.run([repo / 'tools/source-licenses', self.work / 'root', '/src/project', self.work / 'texts', out],
                              input='\n'.join(self.files) + '\n', text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if finds is None:
            self.assertEqual(done.returncode, 0, done.stdout)
        else:
            self.assertNotEqual(done.returncode, 0, done.stdout)
            self.assertIn(finds, done.stdout)
        return {path.relative_to(out).as_posix(): path.read_text() for path in out.rglob('*') if path.is_file()}

    def test_what_the_build_read(self):
        texts = self.collect()
        self.assertEqual(set(texts), {'LICENSE', 'src/module/COPYING', 'src/module/LICENSES/MIT', 'NOTICES'})
        # The same notice once, from both kinds of comment.
        self.assertEqual(texts['NOTICES'].count('Copyright A\nAll rights reserved.\n'), 1)
        self.assertIn('src/main.c, src/other.c:', texts['NOTICES'])
        self.assertIn('subprojects/header/header.h:\n\nCopyright Somebody\nPermission is hereby granted\n', texts['NOTICES'])
        self.assertNotIn('a comment', texts['NOTICES'])

    def test_a_project_without_a_text(self):
        self.files.append('/build/a ../../src/project/subprojects/unused/unused.c')
        self.collect(finds='/src/project/subprojects/unused is in the build, without a licence text')
        write(self.work / 'texts/subprojects/unused/LICENSE', text('from its website'))
        self.assertEqual(self.collect()['subprojects/unused/LICENSE'], text('from its website'))

    def test_a_submodule_without_a_text(self):
        """An empty file or directory is none, nor is a file that only points to another."""
        (self.source / 'src/module/LICENSES/MIT').unlink()
        for stub in ('', '../LICENSE'):
            with self.subTest(stub):
                write(self.source / 'src/module/COPYING', stub)
                self.collect(finds='/src/project/src/module is in the build, without a licence text')
                self.collect(finds=f'src/module/COPYING is not taken as a licence text: {len(stub.split())} of at least 20')

    def test_the_project_itself(self):
        # The text of something it took from another project is not its own.
        write(self.work / 'texts/GPL-2.0.txt', GPL)
        self.assertEqual(self.collect()['GPL-2.0.txt'], GPL)
        for stub in ('', '../LICENSE'):
            with self.subTest(stub):
                write(self.source / 'LICENSE', stub)
                self.collect(finds='/src/project has no licence text')
        write(self.work / 'texts/LICENSE', text('from its website'))
        self.assertEqual(self.collect()['LICENSE'], text('from its website'))

    def test_a_named_licence_without_its_text(self):
        """Each SPDX identifier in a file the build read needs the full text, also without a copyright notice."""
        write(self.source / 'src/main.c', '/* SPDX-License-Identifier: (GPL-2.0-or-later WITH Linux-syscall-note) OR MIT */\nint main;\n')
        self.collect(finds='/src/project has no full text of GPL-2.0, which src/main.c names')
        write(self.work / 'texts/GPL-2.0.txt', 'under the GNU General Public License version 2, June 1991, ' * 9)
        self.collect(finds='no full text of GPL-2.0')
        write(self.work / 'texts/GPL-2.0.txt', GPL)
        self.collect(finds='no full text of Linux-syscall-note')
        write(self.work / 'texts/note', 'This copyright does *not* cover user programs that use kernel\n services by normal system calls '
              '- this is merely considered normal use of the kernel.\n')
        self.assertIn('SPDX-License-Identifier: (GPL-2.0-or-later WITH Linux-syscall-note) OR MIT', self.collect()['NOTICES'])
        # The Boost licence and SGI's have most of MIT's sentences.
        for other in (MIT.replace('any person', 'any person or organization'),
                      MIT.replace('and this permission notice', 'including the dates of first publication')):
            with self.subTest(other):
                write(self.source / 'src/module/LICENSES/MIT', other)
                self.collect(finds='no full text of MIT')
        write(self.source / 'src/module/LICENSES/MIT', '/*\n * ' + MIT.replace('\n', '\n * ').replace('"AS IS"', "``AS IS''") + '\n */\n')
        self.collect()

    def test_the_texts_of_this_repository(self):
        """Each is recognised as the licence it is, and as no other: SGI's has most of MIT's sentences."""
        sys.path.insert(0, str(repo / 'lib'))
        self.addCleanup(sys.path.remove, str(repo / 'lib'))
        texts = importlib.import_module('licence_texts')
        paths = [*(repo / 'image/licenses/mesa').iterdir(), *(repo / 'layer/licenses/fex').iterdir(),
                 *(repo / 'layer/licenses/alsa-lib').iterdir()]
        for path in paths:
            with self.subTest(path):
                found = set(texts.FULL) - set(texts.without_full_text(texts.FULL, [path]))
                self.assertEqual(found, texts.identifiers(f'SPDX-License-Identifier: {path.name.removesuffix(".txt")}', path))
        self.assertGreater(len(paths), 5)

    def test_every_word_of_a_tag(self):
        """A tag is understood up to its end, or the build stops."""
        def tag(line):
            write(self.source / 'src/main.c', f' * SPDX-License-Identifier: {line}\nint main;\n')

        for line in ('MIT', 'MIT */', 'MIT -->', 'MIT\\n", fp);', "MIT')", 'MIT",', '(MIT)', '( MIT OR (MIT) ) */', 'MIT\n * Copyright A',
                     'MIT */ /* SPDX-License-Identifier: MIT */', 'MIT\n * SPDX-License-Identifier: MIT'):
            with self.subTest(line):
                tag(line)
                self.collect()
        for line in ('MIT and GPL-2.0-only', '( GPL-2.0-only )', 'MIT/GPL-2.0', 'MIT\tOR\tGPL-2.0+ */', '(MIT)OR(GPL-2.0)',
                     'MIT */ /* SPDX-License-Identifier: GPL-2.0 */', 'MIT\n * SPDX-License-Identifier: GPL-2.0'):
            with self.subTest(line):
                tag(line)
                self.collect(finds='no full text of GPL-2.0, which src/main.c names')
        write(self.source / 'src/main.c', '// spdx-license-identifier: GPL-2.0-only\n')
        self.collect(finds='no full text of GPL-2.0, which src/main.c names')
        tag('mit or gpl-2.0-only')
        self.collect(finds='no full text of gpl-2.0, which src/main.c names')
        for line in ('', ' */', 'MIT, GPL-2.0-only', 'MIT GPL-2.0-only', 'MIT & GPL-2.0-only', 'MIT AND', '(MIT', 'MIT OR\n * GPL-2.0-only',
                     'MIT\n * OR GPL-2.0-only', 'MIT\n//   and GPL-2.0-only', '(GPL-2.0-only\n * OR MIT)',
                     'MIT " "AND GPL-2.0-only"', '\n * GPL-2.0-only'):
            with self.subTest(line):
                tag(line)
                self.collect(finds='src/main.c: cannot tell which licences this line names: * SPDX')

    def test_a_licence_nobody_knows(self):
        write(self.source / 'src/other.c', '// SPDX-License-Identifier: Example-1.0\n')
        self.collect(finds='no full text of Example-1.0, which src/other.c names')
        # No file the build read.
        write(self.source / 'src/other.c', '')
        write(self.source / 'subprojects/unused/unused.c', '// SPDX-License-Identifier: Example-1.0\n')
        self.collect()

    def test_nothing_read(self):
        self.files = ['/build/a generated.h']
        self.collect(finds='read no file')


class LayerLicences(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.recipes = {}

        def fetch(url, path):
            if url not in self.recipes:
                raise urllib.error.HTTPError(url, 404, 'Not Found', {}, None)
            write(path, self.recipes[url])
            return path

        lines = (line for line in (repo / 'layer/sources').read_text().splitlines() if '=' in line and line[0] != '#')
        # The real one needs a newer Python than some machines that run this.
        helper = types.SimpleNamespace(SOURCES=dict(line.split('=', 1) for line in lines), fetch=fetch)
        with mock.patch.dict(sys.modules, aurora_layer=helper), mock.patch.object(sys, 'path', [str(repo / 'lib'), *sys.path]):
            sys.modules.pop('licences', None)
            self.licences = importlib.import_module('licences')
        for name in self.licences.BUILT:
            write(self.work / 'stage' / name / self.licences.WHERE / name / 'LICENSE', MIT)
        aurora = f'https://raw.githubusercontent.com/aurora-silicon/alarm-aurora/{helper.SOURCES["ALARM_AURORA_COMMIT"]}'
        arch = 'https://gitlab.archlinux.org/archlinux/packaging/packages'
        self.recipes[f'{aurora}/packages/ours/PKGBUILD'] = 'pkgbase=ours\n'
        self.recipes[f'{arch}/theirs/-/raw/1-2.0-3/PKGBUILD'] = 'pkgname=theirs\n'
        self.srcinfo = f'{arch}/theirs/-/raw/1-2.0-3/.SRCINFO'
        self.recipes[self.srcinfo] = ('pkgbase = theirs\n\tsource = theirs::git+https://example.org/theirs.git?signed#tag=v2.0\n'
                                      '\tsource = https://example.org/fix.patch\n\tsource = https://example.org/fix.patch.sig\n'
                                      '\tsource = theirs.conf\n\tsource_x86_64 = https://example.org/x86\n')
        self.packages = {'ours-tools': ('aurora', '1-1'), 'theirs': ('extra', '1:2.0-3.1')}
        write(self.work / 'repository/layer/licenses/incomplete', '# comment\n')
        self.package('ours-tools', 'ours', 'pkgbase=ours\n')
        self.package('theirs', 'theirs', 'another recipe')
        write(self.work / 'unpacked/theirs/usr/share/licenses/theirs/LICENSE', MIT)
        write(self.work / 'repository/layer/licenses/ours/COPYING', GPL)

    def package(self, name, base, recipe):
        write(self.work / 'unpacked' / name / '.PKGINFO', f'pkgname = {name}\npkgbase = {base}\nlicense = GPL2\n')
        write(self.work / 'unpacked' / name / '.BUILDINFO',
              f'pkgbuild_sha256sum = {hashlib.sha256(recipe.encode()).hexdigest()}\n')

    def add(self, finds=None):
        tree = Path(tempfile.mkdtemp(dir=self.work))
        arguments = (self.work / 'repository', self.work / 'cache', self.packages, self.work / 'unpacked',
                     self.work / 'stage', tree, 'c0ffee')
        if finds is None:
            self.licences.add(*arguments)
        else:
            with self.assertRaises(SystemExit) as stopped, contextlib.redirect_stderr(io.StringIO()):
                self.licences.add(*arguments)
            self.assertIn(finds, str(stopped.exception))
        return tree / self.licences.WHERE

    def test_every_package(self):
        where = self.add()
        self.assertEqual((where / 'ours-tools/COPYING').read_text(), GPL)
        self.assertEqual((where / 'theirs/LICENSE').read_text(), MIT)
        sources = (where / 'SOURCES').read_text()
        self.assertRegex(sources, r'\nours-tools 1-1\n  GPL2\n  https://github\.com/aurora-silicon/alarm-aurora/tree/\w{40}/packages/ours\n')
        self.assertRegex(sources, r"\ntheirs 1:2\.0-3\.1\n  GPL2\n  https://example\.org/theirs\.git \(tag v2\.0\)\n"
                                  r"  https://example\.org/fix\.patch\n"
                                  r"  https://\S+/packages/theirs/-/tree/1-2\.0-3 "
                                  r"\(Arch Linux's PKGBUILD; Arch Linux ARM's own for this build was not found\)\n")
        for name in self.licences.BUILT:
            self.assertRegex(sources, rf'(?m)^{name}$')
        self.assertIn('steamos-aurora/tree/c0ffee', sources)

    def test_the_same_recipe(self):
        self.package('theirs', 'theirs', 'pkgname=theirs\n')
        self.assertNotIn('was not found', (self.add() / 'SOURCES').read_text())

    def test_crates(self):
        """A prebuilt package needs the texts of what is compiled into it, or a line that says they are missing."""
        texts, incomplete = (self.work / 'repository/layer/licenses' / name for name in ('ours', 'incomplete'))
        (self.work / 'unpacked/ours-tools/usr/lib').mkdir(parents=True)
        (self.work / 'unpacked/ours-tools/usr/lib/plugin.so').write_bytes(
            b'\x7fELF\0/home/x/.cargo/registry/src/index.crates.io-1949cf8c6b5b557f/two-parts-1.2.3/src/lib.rs\xff')
        self.add(finds='ours-tools has no licence text of two-parts-1.2.3')
        write(texts / 'two-parts-1.2.30/LICENSE', MIT)
        self.add(finds='ours-tools has no licence text of two-parts-1.2.3')
        write(incomplete, 'ours-tools  nobody added them\n')
        self.assertRegex((self.add() / 'SOURCES').read_text(), r'\n  Incomplete: nobody added them\.\n')
        for name, text in (('two-parts-1.2.3/LICENSE', MIT), ('THIRD-PARTY', f'{MIT}\nUsed by: two-parts 1.2.3\n')):
            with self.subTest(name):
                write(texts / name, text)
                write(incomplete, 'ours-tools  nobody added them\n')
                self.add(finds='the licence texts of ours-tools are complete')
                write(incomplete, '')
                self.add()
                (texts / name).unlink()
        write(incomplete, 'other  not there\n')
        write(texts / 'two-parts-1.2.3/LICENSE', MIT)
        self.add(finds='other is not in the layer')

    def test_crates_of_rusts_own_library(self):
        write(self.work / 'unpacked/ours-tools/usr/lib/plugin.so',
              '\0/build/rust/src/rustc-1.100.1-src/vendor/addr2line-0.27.1/src/line.rs\0')
        self.add(finds='ours-tools has no licence text of addr2line-0.27.1')

    def test_a_text_the_package_lacks(self):
        """What layer/licenses has is added to a package's own texts."""
        write(self.work / 'unpacked/theirs/usr/lib/plugin.so', '\0/cargo/registry/src/x/crate-1.0.0/src/lib.rs\0')
        self.add(finds='add them to layer/licenses/theirs')
        write(self.work / 'repository/layer/licenses/theirs/crate-1.0.0/LICENSE', GPL)
        where = self.add()
        self.assertEqual([(where / 'theirs' / name).read_text() for name in ('LICENSE', 'crate-1.0.0/LICENSE')], [MIT, GPL])
        write(self.work / 'repository/layer/licenses/theirs/LICENSE', GPL)
        self.add(finds='theirs has another LICENSE than')

    def test_no_text(self):
        for stub in ('', '../LICENSE'):
            with self.subTest(stub):
                write(self.work / 'repository/layer/licenses/ours/COPYING', stub)
                self.add(finds='ours-tools has no licence text')

    def test_no_text_of_a_built_package(self):
        write(self.work / 'stage/fex' / self.licences.WHERE / 'fex/LICENSE', '../LICENSE')
        self.add(finds='fex has no licence text')

    def test_no_source(self):
        for url in self.recipes.keys() - {self.srcinfo}:
            with self.subTest(url):
                recipe = self.recipes.pop(url)
                self.add(finds='is no PKGBUILD')
                self.recipes[url] = '<html>Sign in</html>'
                self.add(finds='is no PKGBUILD')
                self.recipes[url] = recipe

    def test_a_server_that_does_not_answer(self):
        answers = [urllib.error.HTTPError('x', 502, 'Bad Gateway', {}, None), TimeoutError(), None]

        def fetch(url, path):
            if answers[0]:
                raise answers.pop(0)
            write(path, 'here')
            return path

        with mock.patch.object(self.licences.aurora_layer, 'fetch', fetch), mock.patch('time.sleep'):
            self.assertEqual(self.licences.public(self.work / 'cache', 'https://example.org/a'), b'here')
            answers[:] = [TimeoutError('no answer')] * 9
            with self.assertRaises(SystemExit) as stopped:
                self.licences.public(self.work / 'cache', 'https://example.org/b')
            self.assertIn('no answer', str(stopped.exception))

    def test_another_recipe(self):
        self.package('ours-tools', 'ours', 'pkgbase=ours\npkgrel=2\n')
        self.add(finds='ours 1-1 was not built with')


class ImageLicences(unittest.TestCase):
    """tools/image-licences on a small first-boot system: a package of each
    signer, one of Arch Linux's that is older than its list, and desync."""
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.repository, self.sysroot = self.work / 'repository', self.work / 'sysroot'
        for name in ('tools/image-licences', 'lib/licences.py', 'lib/licence_texts.py'):
            write(self.repository / name, (repo / name).read_text())
        write(self.repository / 'layer/licenses/linux-aurora/GPL-2.0', GPL)
        write(self.repository / 'layer/licenses/linux-aurora/apfs/MIT', MIT)
        write(self.repository / 'image/licenses/aura/CRATES', 'one-crate 1.0.0\n' + MIT)
        write(self.repository / 'image/licenses/incomplete', '# comment\nold  says GPL\n')
        for name in ('GPL-3.0-or-later', 'exceptions/Some-exception'):
            write(self.sysroot / f'usr/share/licenses/spdx/{name}.txt', f'{name}\n')
        crate = '/registry/src/index.crates.io-1/one-crate-1.0.0/src/lib.rs\0'
        recipes = 'https://raw.githubusercontent.com'
        arch = 'https://gitlab.archlinux.org/archlinux/packaging'
        self.web = {
            f'{recipes}/aurora-silicon/alarm-aurora/C/packages/{base}/PKGBUILD': f'pkgname={base}\n'
            for base in ('aura', 'linux-aurora', 'uboot-aurora')}
        self.web |= {
            f'{arch}/packages/old/-/raw/1-1/PKGBUILD': 'pkgname=old\n',
            f'{arch}/state/-/archive/main/state-main.tar.gz': self.state('new 1:2-1 1-2-1 c0ffee', 'old 2-1 2-1 c0ffee'),
            'https://github.com/asahi-alarm/PKGBUILDs/commits/main/grub.atom':
                ''.join(f'<link href="https://github.com/asahi-alarm/PKGBUILDs/commit/{digit * 40}"/>' for digit in 'aab'),
            f'{recipes}/asahi-alarm/PKGBUILDs/{"a" * 40}/grub/PKGBUILD': 'pkgname=grub\npkgrel=2\n',
            f'{recipes}/asahi-alarm/PKGBUILDs/{"b" * 40}/grub/PKGBUILD': 'pkgname=grub\n'}
        self.signers = {}
        self.package('aura', '1-1', 'MIT', 'aurora', {'usr/lib/aura.bin': crate, 'usr/share/licenses/aura/LICENSE': MIT})
        self.package('linux-aurora', '7-1', 'GPL2', 'aurora', {'usr/lib/vmlinuz': 'kernel'})
        self.package('uboot-aurora', '1-1', 'GPL-2.0-or-later', 'aurora', {'usr/share/licenses/uboot-aurora/LICENSE': GPL})
        self.package('grub', '2:1-1', 'GPL-3.0-or-later', 'asahi-alarm', {'usr/bin/grub': 'grub'})
        self.package('new', '1:2-1.1', 'GPL-3.0-or-later WITH Some-exception', 'archlinuxarm', {'usr/bin/new': 'new'})
        self.package('old', '1-1', 'GPL', 'archlinuxarm', {'usr/bin/old': 'old'})
        self.package('empty', '1-1', 'GPL', 'archlinuxarm', {}, base='new')
        write(self.sysroot / 'usr/share/licenses/desync/MODULES', 'modules\n')

    def state(self, *lines):
        for line in lines:
            write(self.work / 'state/state-main/core-any' / line.split()[0], line)
        subprocess.run(['tar', '-C', self.work / 'state', '-czf', self.work / 'state.tar.gz', 'state-main'], check=True)
        return (self.work / 'state.tar.gz').read_bytes()

    def package(self, name, version, licence, signer, files, base=None):
        """An installed package, and the archive it came from."""
        self.signers[name] = signer
        for path, data in files.items():
            write(self.sysroot / path, data)
        record = self.sysroot / f'var/lib/pacman/local/{name}-{version}'
        write(record / 'desc', f'%NAME%\n{name}\n\n%VERSION%\n{version}\n\n%BASE%\n{base or name}\n\n%LICENSE%\n{licence}\n\n')
        write(record / 'files', '%FILES%\nusr/\n' + ''.join(f'{path}\n' for path in files) if files else '')
        info = self.work / 'info' / name
        write(info / '.PKGINFO', f'pkgname = {name}\n')
        write(info / '.BUILDINFO', f'pkgbuild_sha256sum = {hashlib.sha256(f"pkgname={base or name}{chr(10)}".encode()).hexdigest()}\n')
        (self.work / 'cache').mkdir(exist_ok=True)
        subprocess.run(['tar', '-C', info, '-czf', self.work / f'cache/{name}-{version.replace(":", ".")}-any.pkg.tar.gz',
                        '.PKGINFO', '.BUILDINFO'], check=True)

    def run_tool(self, *arguments, finds=None):
        def fetch(url, path):
            if url not in self.web:
                raise urllib.error.HTTPError(url, 404, 'Not Found', {}, None)
            data = self.web[url]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data if isinstance(data, bytes) else data.encode())
            return path

        helper = types.SimpleNamespace(SOURCES=collections.defaultdict(lambda: 'C'), fetch=fetch)
        output = io.StringIO()
        with mock.patch.dict(sys.modules, aurora_layer=helper), mock.patch.object(sys, 'path', list(sys.path)), \
                mock.patch.object(sys, 'argv', ['image-licences', *map(str, arguments)]), contextlib.redirect_stdout(output):
            sys.modules.pop('licences', None)
            if finds is None:
                runpy.run_path(str(self.repository / 'tools/image-licences'))
            else:
                with self.assertRaises(SystemExit) as stopped:
                    runpy.run_path(str(self.repository / 'tools/image-licences'))
                self.assertIn(finds, str(stopped.exception))
        return output.getvalue()

    def image(self, finds=None):
        """Run it on a copy, and return the first-boot system's texts and the ESP's."""
        copy = Path(tempfile.mkdtemp(dir=self.work))
        shutil.copytree(self.sysroot, copy / 'sysroot')
        write(copy / 'packages', ''.join(f'{"0" * 64} {signer} {name}\n' for name, signer in self.signers.items()))
        (copy / 'esp').mkdir()
        self.run_tool('image', copy / 'sysroot', self.work / 'cache', copy / 'packages', copy / 'esp',
                      'https://example.org/desync', 'c0ffee', finds=finds)
        return copy / 'sysroot/usr/share/licenses', copy / 'esp/aurora/licenses'

    def test_the_image(self):
        system, esp = self.image()
        sources = (system / 'steamos-aurora/SOURCES').read_text()
        for entry in (
            'aura 1-1\n  MIT\n  https://github.com/aurora-silicon/alarm-aurora/tree/C/packages/aura\n',
            f'grub 2:1-1\n  GPL-3.0-or-later\n  https://github.com/asahi-alarm/PKGBUILDs/tree/{"b" * 40}/grub\n',
            'new 1:2-1.1\n  GPL-3.0-or-later WITH Some-exception\n'
            '  https://gitlab.archlinux.org/archlinux/packaging/packages/new/-/tree/1-2-1\n',
            "old 1-1\n  GPL\n  https://gitlab.archlinux.org/archlinux/packaging/packages/old/-/tree/1-1 (Arch Linux's PKGBUILD)\n"
            '  Incomplete: says GPL.\n',
            'desync\n  BSD-3-Clause AND others, in desync/\n  https://example.org/desync\n',
            'steamos-aurora/tree/c0ffee\n',
        ):
            self.assertIn(entry, sources)
        self.assertEqual((system / 'linux-aurora/apfs/MIT').read_text(), MIT)
        self.assertEqual({path.relative_to(esp).as_posix() for path in esp.rglob('*') if path.is_file()}, {
            'SOURCES.txt', 'aura/LICENSE', 'aura/CRATES', 'device-trees/GPL-2.0', 'grub/GPL-3.0-or-later.txt', 'u-boot/LICENSE'})
        self.assertEqual((esp / 'SOURCES.txt').read_text().count('\n  https://'), 4)

    def test_gaps(self):
        (self.repository / 'image/licenses/aura/CRATES').unlink()
        (self.repository / 'layer/licenses/linux-aurora/GPL-2.0').write_text('')
        (self.repository / 'layer/licenses/linux-aurora/apfs/MIT').unlink()
        incomplete = self.repository / 'image/licenses/incomplete'
        write(incomplete, 'gone  not there\nnew  complete\n')
        for finds in ('aura has no licence text of one-crate-1.0.0', 'linux-aurora has no licence text of GPL2',
                      'old has no licence text of GPL', 'the licence texts of new are complete', 'gone is not in the image'):
            with self.subTest(finds):
                self.image(finds=finds)

    def test_a_part_of_the_esp_without_a_text(self):
        """The ESP has nothing of the APFS module, whose text is below the kernel's."""
        (self.repository / 'layer/licenses/linux-aurora/GPL-2.0').unlink()
        self.image(finds='linux-aurora is on the ESP as device-trees, without a licence text')

    def test_a_text_of_another_licence(self):
        """A package's own texts have to be those of the licences it names."""
        own = self.sysroot / 'usr/share/licenses/aura/LICENSE'
        for other in (text('an overview of its licences'), GPL):
            with self.subTest(other):
                write(own, other)
                write(self.repository / 'image/licenses/aura/CRATES', 'one-crate 1.0.0\n' + GPL)
                self.image(finds='aura has no licence text of MIT')
        write(self.repository / 'image/licenses/aura/MIT', MIT)
        self.image()

    def test_no_source(self):
        self.web[f'https://raw.githubusercontent.com/asahi-alarm/PKGBUILDs/{"b" * 40}/grub/PKGBUILD'] = 'pkgname=grub\npkgrel=3\n'
        self.image(finds='no public source for grub')
        self.setUp()
        old = 'https://gitlab.archlinux.org/archlinux/packaging/packages/old/-/raw/1-1/PKGBUILD'
        self.web[old] = '<html>Sign in</html>'
        self.image(finds='no public source for old 1-1')
        # A package that only Arch Linux ARM has.
        self.web['https://raw.githubusercontent.com/archlinuxarm/PKGBUILDs/master/core/old/PKGBUILD'] = 'pkgname=old\n'
        self.assertIn('https://github.com/archlinuxarm/PKGBUILDs/tree/master/core/old (Arch Linux ARM\'s PKGBUILD of today',
                      (self.image()[0] / 'steamos-aurora/SOURCES').read_text())

    def test_modules(self):
        shutil.rmtree(self.sysroot / 'usr/share/licenses/desync')
        module = 'build/go/pkg/mod/example.org/a@v1'
        for path in ('build/desync/LICENSE', f'{module}/LICENSE.txt', f'{module}/third_party/b/LICENSE', 'usr/share/licenses/go/LICENSE',
                     f'{module}/license.go', f'{module}/testdata/LICENSE', f'{module}/.github/licences.yml'):
            write(self.sysroot / path, text(path))
        write(self.sysroot / 'build/go/pkg/mod/example.org/a@v1/a.go', 'package a\n')
        write(self.work / 'modules', 'example.org/a v1 /build/go/pkg/mod/example.org/a@v1\nexample.org/desync  /build/desync\n')
        self.run_tool('modules', self.sysroot, self.work / 'modules')
        texts = self.sysroot / 'usr/share/licenses/desync'
        self.assertEqual({path.relative_to(texts).as_posix() for path in texts.rglob('*') if path.is_file()},
                         {'LICENSE', 'MODULES', 'go/LICENSE', 'example.org/a@v1/LICENSE.txt', 'example.org/a@v1/third_party/b/LICENSE'})
        self.assertTrue((texts / 'MODULES').read_text().endswith('\n\nexample.org/a v1\n'))
        shutil.rmtree(texts)
        write(self.sysroot / 'build/go/pkg/mod/example.org/a@v1/a.go', '// SPDX-License-Identifier: MIT\npackage a\n')
        self.run_tool('modules', self.sysroot, self.work / 'modules', finds='example.org/a v1 is compiled into desync, without the full text of MIT')
        # The text of somebody else's code in it is not its own.
        (self.sysroot / module / 'LICENSE.txt').unlink()
        self.run_tool('modules', self.sysroot, self.work / 'modules', finds='example.org/a v1 is compiled into desync, without a licence text')


if __name__ == '__main__':
    unittest.main()
