"""tools/source-licenses and lib/licences.py: nothing gets into the layer
without its licence text and its exact source."""
import contextlib
import hashlib
import importlib
import io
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
       'of this software to deal in it without restriction.\nTHE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY.\n')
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
        (self.source / 'src/module/LICENSES/MIT').unlink()
        self.collect(finds='no full text of MIT')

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


if __name__ == '__main__':
    unittest.main()
