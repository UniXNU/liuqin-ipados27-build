#!/usr/bin/env python3
"""Minimal fdtput/fdtget fallback for CI runners without dtc's userspace tools.

Only the subset used by UniXNU's bootimg.py `[[bootimg.dtb_node]]` patching is
implemented.  The original DTB is parsed into a tree, edited, and serialized as
a standard FDT v17 blob.  Keeping this in-tree avoids depending on whichever
self-hosted runner GitHub Actions happens to schedule.
"""
import struct
import sys

FDT_MAGIC = 0xD00DFEED
FDT_BEGIN_NODE = 1
FDT_END_NODE = 2
FDT_PROP = 3
FDT_NOP = 4
FDT_END = 9


class FdtError(Exception):
    pass


class Node:
    def __init__(self, name):
        self.name = name
        self.props = []       # list of [name, bytes] preserving order
        self.children = []    # list of Node

    def child(self, name):
        for node in self.children:
            if node.name == name:
                return node
        return None

    def prop(self, name):
        for entry in self.props:
            if entry[0] == name:
                return entry
        return None


def align(value, byteorder=4):
    return (value + byteorder - 1) & ~(byteorder - 1)


def parse_fdt(blob):
    if len(blob) < 40:
        raise FdtError('blob is shorter than the FDT header')
    fields = struct.unpack_from('>10I', blob, 0)
    magic, totalsize, off_struct, off_strings, off_rsvmap, version, last_comp, boot_cpuid, size_strings, size_struct = fields
    if magic != FDT_MAGIC:
        raise FdtError('bad FDT magic %#x' % magic)
    if totalsize < 40 or totalsize > len(blob):
        raise FdtError('bad FDT totalsize %d (blob %d)' % (totalsize, len(blob)))
    if version < 17 or last_comp > 17:
        raise FdtError('unsupported FDT version %d/%d' % (version, last_comp))
    if off_struct + size_struct > len(blob) or off_strings + size_strings > len(blob):
        raise FdtError('FDT blocks exceed totalsize')
    if off_rsvmap < 40 or off_rsvmap > off_struct:
        raise FdtError('bad memory reserve map offset')
    strings = blob[off_strings:off_strings + size_strings]

    def string_at(offset):
        end = strings.find(b'\0', offset)
        if end < 0:
            raise FdtError('unterminated property name at %d' % offset)
        return strings[offset:end].decode('utf-8', 'strict')

    cursor = off_struct
    end_struct = off_struct + size_struct
    root = None
    stack = []
    while True:
        if cursor + 4 > end_struct:
            raise FdtError('truncated FDT structure block')
        token = struct.unpack_from('>I', blob, cursor)[0]
        cursor += 4
        if token == FDT_NOP:
            continue
        if token == FDT_BEGIN_NODE:
            end = blob.find(b'\0', cursor, end_struct)
            if end < 0:
                raise FdtError('unterminated node name')
            name = blob[cursor:end].decode('utf-8', 'strict')
            cursor = align(end + 1)
            node = Node(name)
            if stack:
                stack[-1].children.append(node)
            else:
                if root is not None:
                    raise FdtError('multiple root nodes')
                root = node
            stack.append(node)
            continue
        if token == FDT_END_NODE:
            if not stack:
                raise FdtError('unexpected FDT_END_NODE')
            stack.pop()
            continue
        if token == FDT_PROP:
            if not stack:
                raise FdtError('property outside a node')
            if cursor + 8 > end_struct:
                raise FdtError('truncated FDT property header')
            length, nameoff = struct.unpack_from('>II', blob, cursor)
            cursor += 8
            if cursor + length > end_struct:
                raise FdtError('truncated FDT property data')
            value = blob[cursor:cursor + length]
            cursor = align(cursor + length)
            stack[-1].props.append([string_at(nameoff), value])
            continue
        if token == FDT_END:
            break
        raise FdtError('unknown FDT token %#x at %d' % (token, cursor - 4))
    if root is None or stack:
        raise FdtError('unbalanced FDT node tree')
    rsvmap = blob[off_rsvmap:off_struct]
    return root, rsvmap, boot_cpuid


def serialize_fdt(root, rsvmap, boot_cpuid):
    strings = bytearray()
    name_offsets = {}

    def name_offset(name):
        if name not in name_offsets:
            name_offsets[name] = len(strings)
            strings.extend(name.encode('utf-8'))
            strings.append(0)
        return name_offsets[name]

    body = bytearray()

    def emit_node(node):
        body.extend(struct.pack('>I', FDT_BEGIN_NODE))
        raw_name = node.name.encode('utf-8') + b'\0'
        body.extend(raw_name)
        body.extend(b'\0' * (align(len(raw_name)) - len(raw_name)))
        for prop_name, prop_value in node.props:
            body.extend(struct.pack('>III', FDT_PROP, len(prop_value), name_offset(prop_name)))
            body.extend(prop_value)
            body.extend(b'\0' * (align(len(prop_value)) - len(prop_value)))
        for child in node.children:
            emit_node(child)
        body.extend(struct.pack('>I', FDT_END_NODE))

    emit_node(root)
    body.extend(struct.pack('>I', FDT_END))

    # Keep the reserve map 8-byte aligned, then place struct and strings.
    prefix_len = 40
    off_rsvmap = prefix_len
    off_struct = align(off_rsvmap + len(rsvmap), 8)
    off_strings = align(off_struct + len(body), 4)
    total = off_strings + len(strings)
    header = struct.pack('>10I', FDT_MAGIC, total, off_struct, off_strings, off_rsvmap,
                         17, 16, boot_cpuid, len(strings), len(body))
    out = bytearray()
    out.extend(header)
    out.extend(rsvmap)
    out.extend(b'\0' * (off_struct - len(out)))
    out.extend(body)
    out.extend(b'\0' * (off_strings - len(out)))
    out.extend(strings)
    assert len(out) == total
    return bytes(out)


def load(path):
    try:
        blob = open(path, 'rb').read()
    except OSError as exc:
        raise FdtError('cannot read %s: %s' % (path, exc))
    root, rsvmap, boot_cpuid = parse_fdt(blob)
    return root, rsvmap, boot_cpuid


def save(path, root, rsvmap, boot_cpuid):
    blob = serialize_fdt(root, rsvmap, boot_cpuid)
    with open(path, 'wb') as handle:
        handle.write(blob)


def split_path(path):
    if not path.startswith('/'):
        raise FdtError('node path must start with /: %s' % path)
    return [part for part in path.split('/') if part]


def find_node(root, path, create=False):
    node = root
    for part in split_path(path):
        child = node.child(part)
        if child is None:
            if not create:
                raise FdtError('node %s not found' % path)
            child = Node(part)
            node.children.append(child)
        node = child
    return node


def encode_values(kind, values):
    if kind == 's':
        if len(values) != 1:
            raise FdtError('string property expects exactly one value')
        return values[0].encode('utf-8') + b'\0'
    if kind not in ('x', 'i', 'u'):
        raise FdtError('unsupported property type %s' % kind)
    out = bytearray()
    for text in values:
        if kind == 'x':
            number = int(text, 16) if not text.lower().startswith('0x') else int(text, 16)
        else:
            number = int(text, 0)
        if not 0 <= number <= 0xFFFFFFFF:
            raise FdtError('value out of 32-bit range: %s' % text)
        out.extend(struct.pack('>I', number))
    return bytes(out)


def fdtput(args):
    create = False
    kind = 's'
    pos = 0
    while pos < len(args) and args[pos].startswith('-'):
        option = args[pos]
        pos += 1
        if option == '-c':
            create = True
        elif option == '-t':
            if pos >= len(args):
                raise FdtError('-t needs a type argument')
            kind = args[pos]
            pos += 1
        else:
            raise FdtError('unsupported fdtput option %s' % option)
    rest = args[pos:]
    if create:
        if len(rest) != 2:
            raise FdtError('usage: fdtput -c file path')
        path, node_path = rest
        root, rsvmap, boot_cpuid = load(path)
        find_node(root, node_path, create=True)
        save(path, root, rsvmap, boot_cpuid)
        return 0
    if len(rest) < 4:
        raise FdtError('usage: fdtput [-t type] file path property value [values...]')
    path, node_path, prop_name, values = rest[0], rest[1], rest[2], rest[3:]
    root, rsvmap, boot_cpuid = load(path)
    node = find_node(root, node_path, create=False)
    data = encode_values(kind, values)
    existing = node.prop(prop_name)
    if existing is None:
        node.props.append([prop_name, data])
    else:
        existing[1] = data
    save(path, root, rsvmap, boot_cpuid)
    return 0


def fdtget(args):
    kind = 's'
    pos = 0
    while pos < len(args) and args[pos].startswith('-'):
        option = args[pos]
        pos += 1
        if option == '-t':
            if pos >= len(args):
                raise FdtError('-t needs a type argument')
            kind = args[pos]
            pos += 1
        else:
            raise FdtError('unsupported fdtget option %s' % option)
    rest = args[pos:]
    if len(rest) != 3:
        raise FdtError('usage: fdtget [-t type] file path property')
    path, node_path, prop_name = rest
    root, _, _ = load(path)
    node = find_node(root, node_path, create=False)
    entry = node.prop(prop_name)
    if entry is None:
        raise FdtError('property %s not found at %s' % (prop_name, node_path))
    data = entry[1]
    if kind == 's':
        text = data.rstrip(b'\0').decode('utf-8', 'strict')
        print(text.replace('\0', ' '))
        return 0
    if kind not in ('x', 'i', 'u'):
        raise FdtError('unsupported property type %s' % kind)
    if len(data) % 4:
        raise FdtError('property %s is not cell-aligned' % prop_name)
    cells = struct.unpack('>%dI' % (len(data) // 4), data)
    if kind == 'x':
        print(' '.join('0x%x' % value for value in cells))
    else:
        print(' '.join(str(value) for value in cells))
    return 0


def main(argv):
    if len(argv) < 2 or argv[1] not in ('fdtput', 'fdtget'):
        print('usage: ci-fdt-tools.py fdtput|fdtget [args...]', file=sys.stderr)
        return 2
    try:
        if argv[1] == 'fdtput':
            return fdtput(argv[2:])
        return fdtget(argv[2:])
    except FdtError as exc:
        print('ci-fdt-tools: %s' % exc, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
