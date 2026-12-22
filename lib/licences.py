# The licence texts of everything in the layer, and where the exact source of
# each part is: usr/share/licenses/steamos-aurora/PACKAGE/ and SOURCES beside
# them. SteamOS's own licence files stay as they are.
import hashlib
import re
import shutil
import sys
import time
from pathlib import Path

import aurora_layer
from licence_texts import any_text, is_text

WHERE = Path('usr/share/licenses/steamos-aurora')
SOURCES = aurora_layer.SOURCES
ALARM_AURORA = 'aurora-silicon/alarm-aurora'
ALARM = 'archlinuxarm/PKGBUILDs'
ARCH = 'https://gitlab.archlinux.org/archlinux/packaging/packages'
# What tools/build-layer builds, by its directory in stage/: licence and source.
BUILT = {
    'mesa': ('MIT AND others, in NOTICES', f'https://github.com/aurora-silicon/mesa/tree/{SOURCES["MESA_COMMIT"]}'),
    'mesa-x86': ('MIT AND others, in NOTICES', f'https://github.com/aurora-silicon/mesa/tree/{SOURCES["MESA_COMMIT"]}'),
    'gamescope': ('BSD-2-Clause AND others, in NOTICES',
                  f'https://github.com/ValveSoftware/gamescope/tree/{SOURCES["GAMESCOPE_COMMIT"]}'),
    'fex': ('MIT AND LGPL-2.1-or-later AND others, in NOTICES', f'https://github.com/aurora-silicon/fex/tree/{SOURCES["FEX_COMMIT"]}'),
    'alsa-lib': ('LGPL-2.1-or-later AND others, in NOTICES', SOURCES['ALSA_LIB_URL']),
}


def fail(message):
    sys.exit(f'layer licences: {message}')


def recorded(package, name):
    """The values of one field of an unpacked package's .PKGINFO or .BUILDINFO."""
    return [line.split(' = ', 1)[1] for file in ('.PKGINFO', '.BUILDINFO')
            for line in (package / file).read_text().splitlines() if line.startswith(f'{name} = ')]


def listed(path):
    """{package: the rest of its line} from one of layer/licenses' lists."""
    lines = (line.split(None, 1) for line in path.read_text().splitlines() if line.strip() and line[0] != '#')
    return {name: rest.strip() for name, rest in lines}


def crates(files):
    """The Rust crates compiled into a package, as (name, version): rustc
    leaves the paths of the source files that can panic. Those in vendor/ came
    with Rust's own library, or with the package's source."""
    found = set()
    for path in files:
        if path.is_file() and not path.is_symlink():
            found.update(re.findall(rb'/(?:registry/src/[^/\0]+|vendor)/([\w-]+?)-(\d+\.\d+\.\d+[\w.+-]*)/', path.read_bytes()))
    return sorted((name.decode(), version.decode()) for name, version in found)


def without_text(files, texts):
    """The crates in a package's files that its licence texts don't name."""
    named = '\n'.join([path.as_posix() for path in texts] + [path.read_text(errors='replace') for path in texts])
    return [f'{name}-{version}' for name, version in crates(files)
            if not re.search(rf'(?<![\w-]){re.escape(name)}[ -]v?{re.escape(version)}(?![\w.+-]*\w)', named)]


def public(cache, address, tries=5):
    """A file on the web, or None where there is none."""
    path = cache / 'recipes' / hashlib.sha256(address.encode()).hexdigest()
    while True:
        try:
            return aurora_layer.fetch(address, path).read_bytes()
        except OSError as error:
            if getattr(error, 'code', None) == 404:
                return None
            tries -= 1
            if not tries:
                fail(f'{address}: {error}')
            time.sleep(5)


def upstream(srcinfo):
    """The addresses a .SRCINFO names, without those of signatures."""
    for source in re.findall(r'^\s*source(?:_aarch64)? = (\S+://\S+)$', srcinfo, re.MULTILINE):
        address, _, fragment = source.split('::')[-1].removeprefix('git+').partition('#')
        if not address.endswith(('.sig', '.asc', '.sign')):
            yield address.removesuffix('?signed') + (f' ({fragment.replace("=", " ").removesuffix("?signed")})' if fragment else '')


def recipe(cache, repo, base, version, built_with):
    """Where the source of a prebuilt package is: the public PKGBUILD it was
    built with, which names each source with its commit or checksum."""
    if repo == 'aurora':
        path = f'{SOURCES["ALARM_AURORA_COMMIT"]}/packages/{base}'
        address = f'https://github.com/{ALARM_AURORA}/tree/{path}'
        raw = f'https://raw.githubusercontent.com/{ALARM_AURORA}/{path}/PKGBUILD'
    else:
        # Arch Linux ARM builds Arch Linux's packages; a rebuild adds .1 to
        # the release.
        tag = re.sub(r'(-\d+)\.\d+$', r'\1', version).replace(':', '-')
        address, raw = f'{ARCH}/{base}/-/tree/{tag}', f'{ARCH}/{base}/-/raw/{tag}/PKGBUILD'
    pkgbuild = public(cache, raw)
    # Arch Linux's server answers with its login page for a package it doesn't have.
    if not pkgbuild or not re.search(rb'^pkg(name|base)=', pkgbuild, re.MULTILINE):
        # A few packages are only Arch Linux ARM's.
        for directory in ('core', 'extra', 'alarm') if repo != 'aurora' else ():
            if public(cache, f'https://raw.githubusercontent.com/{ALARM}/master/{directory}/{base}/PKGBUILD'):
                return [f'https://github.com/{ALARM}/tree/master/{directory}/{base} '
                        '(Arch Linux ARM\'s PKGBUILD of today; the one for this build was not found)']
        fail(f'no public source for {base} {version}: {raw} is no PKGBUILD')
    same = hashlib.sha256(pkgbuild).hexdigest() == built_with
    if repo == 'aurora':
        if not same:
            fail(f'{base} {version} was not built with {raw}: is ALARM_AURORA_COMMIT the snapshot\'s?')
        return [address]
    srcinfo = public(cache, raw.replace('PKGBUILD', '.SRCINFO')) or b''
    return [*upstream(srcinfo.decode()), f'{address} (Arch Linux\'s PKGBUILD'
            + ('' if same else '; Arch Linux ARM\'s own for this build was not found') + ')']


def entries(parts):
    """SOURCES' text for [(name, licence, [source, ...])]."""
    return '\n'.join(f'{name}\n  {licence}\n' + ''.join(f'  {source}\n' for source in sources)
                     for name, licence, sources in parts)


def add(repository, cache, packages, unpacked, stage, tree, revision):
    """packages: {name: (repo, version)} of the prebuilt packages, unpacked:
    where they are, stage: tools/build-layer's, tree: the layer."""
    parts, texts_of = [], repository / 'layer/licenses'
    incomplete = listed(texts_of / 'incomplete')
    for name, (repo, version) in sorted(packages.items()):
        package, target = unpacked / name, tree / WHERE / name
        base = recorded(package, 'pkgbase')[0]
        for source in (package / 'usr/share/licenses', texts_of / base):
            for path in source.rglob('*'):
                if not is_text(path):
                    continue
                relative = path.relative_to(source)
                if relative.parts[0] in (name, base) and len(relative.parts) > 1:
                    relative = Path(*relative.parts[1:])
                if (target / relative).exists() and (target / relative).read_bytes() != path.read_bytes():
                    fail(f'{name} has another {relative} than {path}: give one of them another name')
                (target / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target / relative)
        if not target.exists():
            fail(f'{name} has no licence text: add it, from its exact source, to layer/licenses/{base}')
        missing = without_text(package.rglob('*'), [path for path in target.rglob('*') if path.is_file()])
        if missing and name not in incomplete:
            fail(f'{name} has no licence text of {", ".join(missing)}, which are compiled into it: add them to '
                 f'layer/licenses/{base}, or say in layer/licenses/incomplete why they are missing')
        if not missing and name in incomplete:
            fail(f'the licence texts of {name} are complete: remove its line from layer/licenses/incomplete')
        parts.append((f'{name} {version}', ', '.join(dict.fromkeys(recorded(package, 'license'))),
                      recipe(cache, repo, base, version, recorded(package, 'pkgbuild_sha256sum')[0])
                      + ([f'Incomplete: {incomplete[name]}.'] if missing else [])))
    for name in sorted(incomplete.keys() - packages.keys()):
        fail(f'{name} is not in the layer: remove its line from layer/licenses/incomplete')
    for name, (licence, source) in BUILT.items():
        if not any_text(stage / name / WHERE / name):
            fail(f'{name} has no licence text in {stage / name / WHERE / name}')
        parts.append((name, licence, [source]))
    here = f'https://github.com/aurora-silicon/steamos-aurora/tree/{revision}'
    (tree / WHERE / 'SOURCES').write_text(
        'What the Aurora layer for SteamOS is made of: each part, its licence, and its exact source.\n'
        'The directories beside this file have the licence texts.\n\n'
        + entries(parts) + f'\nThe layer\'s own files, its changes to these sources (layer/patches) and the scripts that\n'
        f'build it (tools/build-layer, tools/assemble-layer):\n{here}\n')
