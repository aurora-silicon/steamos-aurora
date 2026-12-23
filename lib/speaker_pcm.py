# Shared by tools/assemble-layer and tools/test-speaker-pcm: the layer's
# SpeakerPCM.conf keeps the speakers' PCM out of Aurora's UCM profiles.
import re

FILE = 'conf.d/macaudio/SpeakerPCM.conf'
# Every way the package's profiles name a playback PCM.
KNOWN = {f'"hw:${{CardId}},${{var:{name}}}"': name for name in ('JackPlaybackPCM', 'DcpPCM', 'SpeakerPCM')}


def statements(path):
    lines = (line.strip() for line in path.read_text().splitlines())
    return [line for line in lines if line and not line.startswith('#')]


def problems(package, layer):
    """What keeps the layer's empty name from reaching every profile of the
    package. Both are ucm2 directories."""
    if not (package / FILE).is_file():
        return [f'alsa-ucm-conf-aurora has no {FILE}']
    found = []
    if not re.fullmatch(r'Define\.SpeakerPCM "[^\n]+"', '\n'.join(statements(package / FILE))):
        found.append(f'{FILE} in alsa-ucm-conf-aurora is not one Define.SpeakerPCM')
    if statements(layer / FILE) != ['Define.SpeakerPCM ""']:
        found.append(f'{FILE} in the layer names a PCM')
    for path in sorted((package / 'conf.d').rglob('*.conf')):
        name, lines = path.relative_to(package), statements(path)
        if name.as_posix() == FILE:
            continue
        if any('Define.SpeakerPCM' in line for line in lines):
            found.append(f'{name} has a Define.SpeakerPCM of its own')
        used = {KNOWN.get(line.split(None, 1)[-1]) for line in lines if re.search(r'\bPlaybackPCM\b', line)}
        if None in used:
            found.append(f'{name} names a playback PCM in a new way')
        if 'SpeakerPCM' in used and not (
                any(re.fullmatch(rf'Include\.\w+\.File "/{re.escape(FILE)}"', line) for line in lines)
                and 'Empty "${var:SpeakerPCM}"' in lines):
            found.append(f'{name} does not leave out speakers without a name')
    return found
