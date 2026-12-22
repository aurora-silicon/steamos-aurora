# Which files are SteamOS's, by content: shared by tools/check-steamos-files,
# tools/check-image and tools/check-payload.
#
# The list has a SHA-256 and a path for every file of one SteamOS release, and
# for every file in its archive of Steam's client. It holds none of the files,
# so it may leave the machine that has SteamOS.
import fnmatch
import hashlib
import os
import subprocess
import tarfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

STEAM = 'usr/lib/steam/steam.tar.zst'


def digest(stream):
    return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest_path(path):
    with open(path, 'rb') as stream:
        return digest(stream)


def unreadable(error):
    raise error


def tree(directory, prefix=''):
    """(path, sha256) of every regular file below directory."""
    directory = Path(directory)
    paths = [Path(parent) / name for parent, _, names in os.walk(directory, onerror=unreadable) for name in names]
    paths = sorted(path for path in paths if path.is_file() and not path.is_symlink())
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        for path, sha in zip(paths, pool.map(digest_path, paths)):
            yield prefix + path.relative_to(directory).as_posix(), sha


def archive(path, prefix=''):
    """(path, sha256) of every regular file in a tar archive packed with zstd."""
    with subprocess.Popen(['zstd', '-dcq', path], stdout=subprocess.PIPE) as process:
        with tarfile.open(fileobj=process.stdout, mode='r|') as members:
            for member in members:
                if member.isreg():
                    yield prefix + member.name.removeprefix('./'), digest(members.extractfile(member))
        # What follows the archive's end, so that zstd can check all of it.
        while process.stdout.read(1 << 20):
            pass
    if process.returncode:
        raise SystemExit(f'{path}: zstd cannot read it')


def write_list(rootfs, fetched, output):
    """SteamOS as tools/fetch-steamos left it: its mounted root filesystem and
    the files of Valve's bundle."""
    rootfs, fetched = Path(rootfs), Path(fetched)
    if not (rootfs / STEAM).is_file():
        raise SystemExit(f"{rootfs} has no {STEAM}: where is Steam's client in this release?")
    files = [*tree(rootfs), *archive(rootfs / STEAM, f'{STEAM}/'), *tree(fetched / 'bundle', 'bundle/')]
    files += [(path.name, digest_path(path)) for path in sorted(fetched.glob('*.raucb'))]
    Path(output).write_text(''.join(f'{sha}  {path}\n' for path, sha in files), errors='surrogateescape')
    return len(files)


class Steamos:
    def __init__(self, path):
        self.paths = defaultdict(list)
        for line in Path(path).read_text(errors='surrogateescape').splitlines():
            sha, name = line.split('  ', 1)
            self.paths[sha].append(name)
        if hashlib.sha256().hexdigest() not in self.paths or len(self.paths) < 3:
            raise SystemExit(f'{path} is not a list from check-steamos-files')


class Shared:
    """What may be the same as in SteamOS, and why (layer/shared-files,
    image/shared-files)."""

    def __init__(self, path=None):
        self.patterns, self.packages = [], {}
        for number, line in enumerate(Path(path).read_text().splitlines() if path else [], 1):
            if not line.strip() or line.startswith('#'):
                continue
            words = line.split(None, 2)
            if len(words) != 3:
                raise SystemExit(f'{path}:{number}: a path, its path in SteamOS and a reason, please')
            if words[0] == 'package':
                self.packages[words[1]] = words[2]
            else:
                self.patterns.append(words)

    def reason(self, path, steamos_paths):
        for ours, theirs, reason in self.patterns:
            if fnmatch.fnmatchcase(path, ours) and any(fnmatch.fnmatchcase(p, theirs) for p in steamos_paths):
                return f'{ours}: {reason}'
        return None


def check(name, files, steamos, shared, packaged=()):
    """Stop when one of files, (path, sha256), is SteamOS's too and nothing in
    shared, or packaged ({sha256: (why, package)}), says where else it is from."""
    count, known, packages, problems = 0, Counter(), defaultdict(Counter), []
    for path, sha in files:
        count += 1
        if sha not in steamos.paths:
            continue
        if sha in packaged:
            reason, package = packaged[sha]
            packages[reason][package] += 1
        else:
            reason = shared.reason(path, steamos.paths[sha])
        if reason:
            known[reason] += 1
        else:
            problems.append(f"{path} is SteamOS's {steamos.paths[sha][0]}")
    if not count:
        raise SystemExit(f'{name}: there is no file to check')
    if problems:
        more = f'\n  and {len(problems) - 50} more' if len(problems) > 50 else ''
        files = 'one file is' if len(problems) == 1 else f'{len(problems)} files are'
        raise SystemExit(f"{name}: {files} SteamOS's:\n  " + '\n  '.join(problems[:50]) + more)
    print(f'{name}: {count} files, {known.total()} of them also in SteamOS'
          + (', from elsewhere:' if known else ''))
    for reason, number in known.most_common():
        names = ', '.join(f'{package} {files}' for package, files in packages[reason].most_common())
        print(f'  {number:5} {reason}' + (f' ({names})' if names else ''))
