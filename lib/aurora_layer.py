# Shared by tools/check-layer and tools/assemble-layer: the [aurora]
# snapshot layer/sources pins, verified with the pacman keyring, and the ELF
# check of files against a SteamOS root filesystem.
import hashlib
import io
import re
import subprocess
import sys
import tarfile
import urllib.request
from compression import zstd
from pathlib import Path

SOURCES = dict(line.split('=', 1)
               for line in (Path(__file__).resolve().parent.parent / 'layer/sources').read_text().splitlines()
               if '=' in line and not line.startswith('#'))
# [aurora] signs its database; Arch Linux ARM signs each package instead.
REPOS = {
    'aurora': ('https://github.com/aurora-silicon/alarm-aurora/releases/download/' + SOURCES['AURORA_SNAPSHOT'], True),
    'core': ('http://mirror.archlinuxarm.org/aarch64/core', False),
    'extra': ('http://mirror.archlinuxarm.org/aarch64/extra', False),
}
KEYRING = '/etc/pacman.d/gnupg'
LIBDIRS = ('usr/lib', 'usr/lib/aarch64-linux-gnu')


def fetch(url, path):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url) as response:
            path.write_bytes(response.read())
    return path


def verify(signature, data):
    subprocess.run(['gpg', '--homedir', KEYRING, '--quiet', '--verify', signature, data],
                   check=True, stderr=subprocess.DEVNULL)


def database(cache, repo='aurora'):
    """{name: desc} of one repository's database."""
    url, signed = REPOS[repo]
    # One database per snapshot: a cache kept from another one has its own.
    directory = cache / repo / url.rsplit('/', 1)[1]
    db = fetch(f'{url}/{repo}.db', directory / f'{repo}.db')
    if signed:
        verify(fetch(f'{url}/{repo}.db.sig', directory / f'{repo}.db.sig'), db)
        if hashlib.sha256(db.read_bytes()).hexdigest() != SOURCES['AURORA_DB_SHA256']:
            sys.exit(f'{url}: the database is not the one layer/sources pins')
    packages = {}
    with tarfile.open(db) as archive:
        for member in archive:
            if member.name.endswith('/desc'):
                fields = archive.extractfile(member).read().decode().split('\n\n')
                desc = {f.split('\n')[0].strip('%'): f.split('\n')[1:] for f in fields if f.startswith('%')}
                desc['REPO'] = [repo]
                packages[desc['NAME'][0]] = desc
    return packages


def package(cache, desc):
    """The package's tar archive, checked against its signed database or its
    own signature."""
    repo = desc['REPO'][0]
    url, signed = REPOS[repo]
    name = desc['FILENAME'][0]
    path = fetch(f'{url}/{name}', cache / repo / name)
    if not signed:
        verify(fetch(f'{url}/{name}.sig', cache / repo / f'{name}.sig'), path)
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != desc['SHA256SUM'][0]:
        sys.exit(f'{name}: SHA-256 does not match the database')
    if name.endswith('.zst'):
        data = zstd.decompress(data)
    return tarfile.open(fileobj=io.BytesIO(data))


def elf_info(path):
    """(soname, needed sonames, {soname: required versions}, defined versions)"""
    out = subprocess.run(['readelf', '-W', '-d', '-V', path], capture_output=True, text=True).stdout
    needed = re.findall(r'\(NEEDED\)\s+Shared library: \[(.+?)\]', out)
    soname = re.search(r'\(SONAME\)\s+Library soname: \[(.+?)\]', out)
    required, current, defined, section = {}, None, set(), None
    for line in out.splitlines():
        if line.startswith('Version definition section'):
            section = 'def'
        elif line.startswith('Version needs section'):
            section = 'need'
        elif line.startswith('Version symbols section'):
            section = None
        elif section == 'def':
            match = re.search(r'Name: (\S+)', line)
            if match:
                defined.add(match.group(1))
        elif section == 'need':
            match = re.search(r'File: (\S+)', line)
            if match:
                current = match.group(1)
                required.setdefault(current, set())
            match = re.search(r'Name: (\S+)\s+Flags', line)
            if match and current:
                required[current].add(match.group(1))
    return soname.group(1) if soname else None, needed, required, defined


def elf_files(tree):
    for path in sorted(tree.rglob('*')):
        if path.is_file() and not path.is_symlink():
            with open(path, 'rb') as stream:
                if stream.read(4) == b'\x7fELF':
                    yield path


def glibc(rootfs):
    versions = elf_info(rootfs / 'usr/lib/libc.so.6')[3]
    return max(tuple(map(int, v[6:].split('.'))) for v in versions if re.fullmatch(r'GLIBC_[\d.]+', v))


def check_trees(rootfs, trees, skip=(), libdirs=LIBDIRS):
    """{tree name: [problems]}: every library each ELF file needs is in the
    trees or the rootfs and defines every symbol version asked of it."""
    def skipped(tree, path):
        return any(str(path.relative_to(tree)).startswith(prefix) for prefix in skip)

    # What a skipped file provides doesn't count: it is another system's (an
    # x86 guest's libraries share names with SteamOS's).
    provided = {}
    for tree in trees.values():
        for path in elf_files(tree):
            if skipped(tree, path):
                continue
            info = elf_info(path)
            if info[0]:
                provided[info[0]] = info[3]

    def from_rootfs(soname):
        for libdir in libdirs:
            candidate = rootfs / libdir / soname
            if candidate.exists():
                return elf_info(candidate.resolve())[3]
        return None

    problems = {}
    for name, tree in trees.items():
        problems[name] = []
        for path in elf_files(tree):
            relative = str(path.relative_to(tree))
            if skipped(tree, path):
                continue
            _, needed, required, _ = elf_info(path)
            for soname in needed:
                defined = provided.get(soname)
                if defined is None:
                    defined = from_rootfs(soname)
                if defined is None:
                    problems[name].append(f'{relative}: needs {soname}, not in SteamOS or the layer')
                    continue
                missing = sorted(required.get(soname, set()) - defined)
                if missing:
                    problems[name].append(f'{relative}: needs {", ".join(missing)} from {soname}')
    return problems
