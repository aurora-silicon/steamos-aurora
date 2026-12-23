"""Take a Mac's internal SSD out of a device tree, and check that it is out.

A loader sends the changed tree to a Mac, so that neither aura nor what aura
starts opens the SSD: Linux and U-Boot leave disabled nodes alone, and aura has
two ways of its own to it, both decided by the tree it is given:
- With the alias "ans", it enables the SSD's nodes again on an M4.
- With "aurora,sep-handoff-version" on the SEP's node, it takes over the SEP for
  the kernel, and starts the SSD to read the SEP's data from it.

The nodes stay in the tree: aura looks for the controller's when it has the
SSD's memory ranges to pass on, and refuses the start without it.

Linux switches off what nothing uses, and in many trees only the SSD's nodes use
the power domains of the SSD's side of PCIe, or that of its controller. They
stay on as with the SSD in use (apple,always-on): the rest of PCIe shares parts
with them, and what that does without is not known.

And find what aura must not look at in its own list of the Mac's devices.
"""
import re
import struct

SEP_HANDOFF = 'aurora,sep-handoff-version'
OFF = b'disabled\0'
ALWAYS_ON = 'apple,always-on'
MAGIC = 0xd00dfeed
FILTER, HIDDEN = b'sart-ans\0', b'sart-off\0'
# How that list has the name of a device: name, size, value.
FILTER_NAME = re.compile(rb'name\0{28}\x09\0\0[\0\x80](?=' + FILTER + b')')
BEGIN_NODE, END_NODE, PROPERTY, NOP, END = 1, 2, 3, 4, 9


class Refused(Exception):
    """The tree isn't one this can take the SSD out of; the text says why."""


class Node:
    def __init__(self, name):
        self.name, self.properties, self.children = name, {}, []

    def strings(self, name):
        return self.properties.get(name, b'').decode('ascii', 'replace').split('\0')[:-1]

    def walk(self, path=''):
        yield path or '/', self
        for child in self.children:
            yield from child.walk(f'{path}/{child.name}')

    def find(self, path):
        """The node at path, or None. As in libfdt, a name without its @address will do."""
        node = self
        for name in filter(None, path.split('/')):
            node = next((child for child in node.children if name in (child.name, child.name.split('@')[0])), None)
            if not node:
                return None
        return node


class Tree:
    def __init__(self, blob):
        try:
            self.root = None
            self._read(blob)
        except (struct.error, ValueError, IndexError) as error:
            raise Refused(f'not a device tree: {error}') from error
        if not self.root:
            raise Refused('not a device tree: it is empty')

    def _read(self, blob):
        magic, size, at, strings, reserved, _, compatible, self.cpu = struct.unpack_from('>8I', blob)
        if magic != MAGIC or size > len(blob) or compatible > 17:
            raise ValueError('wrong header')
        blob = blob[:size]
        self.reserved = []
        while (entry := struct.unpack_from('>2Q', blob, reserved)) != (0, 0):
            self.reserved.append(entry)
            reserved += 16
        nodes = []
        while True:
            token, = struct.unpack_from('>I', blob, at)
            at += 4
            if token == BEGIN_NODE:
                end = blob.index(0, at)
                node = Node(blob[at:end].decode('ascii'))
                at = end + 4 & ~3
                if nodes:
                    nodes[-1].children.append(node)
                elif self.root:
                    raise ValueError('two roots')
                else:
                    self.root = node
                nodes.append(node)
            elif token == END_NODE:
                nodes.pop()
            elif token == PROPERTY:
                length, name = struct.unpack_from('>2I', blob, at)
                at += 8
                name = blob[strings + name:blob.index(0, strings + name)].decode('ascii')
                if at + length > size or name in nodes[-1].properties:
                    raise ValueError(f'{name} is cut off or there twice')
                nodes[-1].properties[name] = blob[at:at + length]
                at = at + length + 3 & ~3
            elif token == END and not nodes:
                return
            elif token != NOP:
                raise ValueError(f'unknown token {token}')

    def blob(self):
        strings, offsets, body = bytearray(), {}, bytearray()

        def padded(data):
            return data + bytes(-len(data) % 4)

        def write(node):
            body.extend(struct.pack('>I', BEGIN_NODE) + padded(node.name.encode() + b'\0'))
            for name, value in node.properties.items():
                if name not in offsets:
                    offsets[name] = len(strings)
                    strings.extend(name.encode() + b'\0')
                body.extend(struct.pack('>3I', PROPERTY, len(value), offsets[name]) + padded(value))
            for child in node.children:
                write(child)
            body.extend(struct.pack('>I', END_NODE))

        write(self.root)
        body += struct.pack('>I', END)
        reserved = b''.join(struct.pack('>2Q', *entry) for entry in [*self.reserved, (0, 0)])
        at = 40 + len(reserved)
        return struct.pack('>10I', MAGIC, at + len(body) + len(strings), at, at + len(body), 40, 17, 16, self.cpu,
                           len(strings), len(body)) + reserved + body + strings


def _ssd(tree):
    """[(path, node)] of the SSD: its controllers, their mailboxes and their SARTs, by what they
    are and not by any alias. And the names of the aliases for a controller."""
    nodes = list(tree.root.walk())
    handles = {node.properties['phandle']: (path, node) for path, node in nodes if 'phandle' in node.properties}
    controllers = [(path, node) for path, node in nodes
                   if 'apple,sart' in node.properties or any('nvme-ans' in name for name in node.strings('compatible'))]
    if not controllers:
        raise Refused("the tree has no node for the Mac's SSD")
    parts = list(controllers)
    for path, node in controllers:
        for name in 'mboxes', 'apple,sart':
            part = handles.get(node.properties.get(name))
            if not part:
                raise Refused(f'{path} names no node of the tree with {name}')
            parts.append(part)
    aliases = tree.root.find('/aliases') or Node('aliases')
    names = [name for name in aliases.properties for value in aliases.strings(name)
             if any(tree.root.find(value) is node for _, node in controllers)]
    return parts, names


def _domains(tree, parts):
    """[(path, node)] of the power domains that the SSD's nodes use."""
    handles = {node.properties['phandle']: (path, node) for path, node in tree.root.walk() if 'phandle' in node.properties}
    domains = []
    for path, node in parts:
        cells = node.properties.get('power-domains', b'')
        for at in range(0, len(cells), 4):
            domain = handles.get(cells[at:at + 4])
            if not domain or domain[1].properties.get('#power-domain-cells') != bytes(4):
                raise Refused(f'{path} names a power domain in a way this does not know')
            domains.append(domain)
    return domains


def problems(blob):
    """What is left in the tree with which aura, U-Boot or Linux may open the SSD, or switch off
    what it shares with the rest: [] if it is out."""
    tree = Tree(blob)
    parts, names = _ssd(tree)
    aliases = tree.root.find('/aliases') or Node('aliases')
    found = [f'{path} is not disabled' for path, node in parts if node.properties.get('status') != OFF]
    found += [f'{path} may be switched off' for path, node in _domains(tree, parts) if ALWAYS_ON not in node.properties]
    found += [f'the alias {name} is there' for name in sorted({'ans'} & set(aliases.properties) | set(names))]
    found += [f'{path} has {SEP_HANDOFF}' for path, node in tree.root.walk() if SEP_HANDOFF in node.properties]
    # What aura writes when it has taken over the SEP.
    if tree.root.find('/chosen/aurora,sep-handoff'):
        found.append('aura has taken over the SEP')
    return found


def take_out(blob):
    """The same tree without the SSD. Refused if the tree isn't as expected."""
    tree = Tree(blob)
    parts, names = _ssd(tree)
    aliases = tree.root.find('/aliases') or Node('aliases')
    if names != ['ans'][:'ans' in aliases.properties]:
        raise Refused(f"the aliases for the Mac's SSD are {names}, not the one aura knows")
    aliases.properties.pop('ans', None)
    for _, node in parts:
        node.properties['status'] = OFF
    for _, node in _domains(tree, parts):
        node.properties[ALWAYS_ON] = b''
    for _, node in tree.root.walk():
        node.properties.pop(SEP_HANDOFF, None)
    changed = tree.blob()
    if left := problems(changed):
        raise Refused('; '.join(left))
    return changed


def unpowered_filter(mac, read32):
    """Where the list of the Mac's devices has the name of the filter that says which memory
    the SSD's controller may use (its SART). None if aura doesn't look at the filter.

    On a Mac with an M4 or newer, aura keeps Linux out of that memory. It asks the filter when
    no earlier aura told it the ranges, and one started over the proxy is told nothing, even if
    the aura before it has switched the controller off. A filter without power doesn't answer:
    aura 1.0.0b23.1 takes an exception, and the Mac restarts. A controller without power uses
    no memory, so aura needs none of this.

    With power it is refused: on an M4, the PCIe setup of an aura that did not start the SSD
    itself fails on a running controller (the comment in aura's nvme.c, at
    nvme_post_m4_keeps_live()), and the kit wants it off anyway.

    mac is the proxy client's ProxyUtils; read32 is only used on the power manager, which
    always answers."""
    devices = mac.adt
    # As aura's nvme_post_m4().
    if '/arm-io/ans' not in devices or not {'nvme-secure-bar', 'nvme-secure-reg-layout'} & set(devices['/arm-io/ans']._properties):
        return None
    controllers = [device for device in devices[devices._pmgr_path].devices if str(device.name) == 'ANS']
    if len(controllers) != 1:
        raise Refused(f"the power manager has {len(controllers)} devices for the SSD's controller, not one")
    power = read32(devices.pmgr_dev_get_addr(controllers[0]))
    if power >> 4 & 0xf:
        raise Refused(f"the SSD's controller is not off ({power:#x}). The aura that starts the kit's has to switch it off, "
                      'and says "nvme: ANS powered off" then')
    names = [found.end() for found in FILTER_NAME.finditer(mac.get_adt())]
    if len(names) != 1:
        raise Refused(f"the Mac's list of its devices names the SSD's filter {len(names)} times, not once")
    return (mac.ba.devtree - mac.ba.virt_base + mac.ba.phys_base & (1 << 64) - 1) + names[0]
