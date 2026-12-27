#!/usr/bin/env python3
"""List every reference in an APK to a platform API that is newer than a given API level.

Usage: api-audit.py <apk> <api-versions.xml> [--min 18] [--mapping mapping.txt] [--json out.json]

api-versions.xml ships with each SDK platform, under data/.
References are reported whether or not the code guards them with a version check.
"""
import argparse
import collections
import json
import struct
import xml.etree.ElementTree as ET
import zipfile


class Platform:
    def __init__(self, path):
        self.classes = {}
        for node in ET.parse(path).getroot().findall("class"):
            since = self._level(node.get("since", "1"))
            members = {}
            for child in node:
                if child.tag in ("method", "field"):
                    members[child.get("name")] = self._level(child.get("since")) if child.get("since") else since
            parents = [(c.get("name"), self._level(c.get("since")) if c.get("since") else since)
                       for c in node if c.tag in ("extends", "implements")]
            self.classes[node.get("name")] = (since, members, parents)

    @staticmethod
    def _level(value):
        return int(value.split(".")[0])

    def member_level(self, owner, member, seen=None):
        """Lowest API level at which `member` can be resolved on `owner`, or None."""
        entry = self.classes.get(owner)
        if entry is None:
            return None
        since, members, parents = entry
        best = max(members[member], since) if member in members else None
        if member.startswith("<init>"):
            return best
        seen = seen or set()
        for parent, added in parents:
            if parent in seen:
                continue
            seen.add(parent)
            level = self.member_level(parent, member, seen)
            if level is not None:
                level = max(level, added, since)
                best = level if best is None else min(best, level)
        return best


def instruction_width(code, i):
    unit = code[i]
    op = unit & 0xFF
    if op == 0 and unit != 0:  # switch and array payloads
        if unit == 0x0100:
            return code[i + 1] * 2 + 4
        if unit == 0x0200:
            return code[i + 1] * 4 + 2
        if unit == 0x0300:
            count = code[i + 2] | code[i + 3] << 16
            return (count * code[i + 1] + 1) // 2 + 4
    for low, high, width in WIDTHS:
        if low <= op <= high:
            return width
    return 1


WIDTHS = [
    (0x02, 0x02, 2), (0x03, 0x03, 3), (0x05, 0x05, 2), (0x06, 0x06, 3), (0x08, 0x08, 2), (0x09, 0x09, 3),
    (0x13, 0x13, 2), (0x14, 0x14, 3), (0x15, 0x16, 2), (0x17, 0x17, 3), (0x18, 0x18, 5), (0x19, 0x1A, 2),
    (0x1B, 0x1B, 3), (0x1C, 0x1C, 2), (0x1F, 0x20, 2), (0x22, 0x23, 2), (0x24, 0x26, 3), (0x29, 0x29, 2),
    (0x2A, 0x2C, 3), (0x2D, 0x3D, 2), (0x44, 0x6D, 2), (0x6E, 0x72, 3), (0x74, 0x78, 3), (0x90, 0xAF, 2),
    (0xD0, 0xE2, 2), (0xFA, 0xFB, 4), (0xFC, 0xFD, 3), (0xFE, 0xFF, 2),
]


class Dex:
    def __init__(self, data):
        self.d = data
        u = self.u32
        self.strings = [self._string(u(u(0x3C) + 4 * i)) for i in range(u(0x38))]
        self.types = [self.strings[u(u(0x44) + 4 * i)] for i in range(u(0x40))]
        self.protos = []
        for i in range(u(0x48)):
            base = u(0x4C) + 12 * i
            ret, params = self.types[u(base + 4)], u(base + 8)
            args = "".join(self.types[struct.unpack_from("<H", data, params + 4 + 2 * k)[0]]
                           for k in range(u(params))) if params else ""
            self.protos.append(f"({args}){ret}")
        self.fields = [self._ref(u(0x54) + 8 * i) for i in range(u(0x50))]
        self.methods = [self._ref(u(0x5C) + 8 * i) for i in range(u(0x58))]

    def u32(self, offset):
        return struct.unpack_from("<I", self.d, offset)[0]

    def _ref(self, base):
        cls, second, name = struct.unpack_from("<HHI", self.d, base)
        return self.types[cls], self.strings[name], second

    def uleb(self, o):
        result = shift = 0
        while True:
            byte = self.d[o]
            o += 1
            result |= (byte & 0x7F) << shift
            if byte < 128:
                return result, o
            shift += 7

    def _string(self, o):
        _, o = self.uleb(o)
        return self.d[o:self.d.index(b"\0", o)].decode("utf-8", "replace")

    def classes(self):
        for i in range(self.u32(0x60)):
            base = self.u32(0x64) + 32 * i
            name = self.types[self.u32(base)]
            parent = self.u32(base + 8)
            parent = self.types[parent] if parent != 0xFFFFFFFF else None
            interfaces = self.u32(base + 12)
            interfaces = [self.types[struct.unpack_from("<H", self.d, interfaces + 4 + 2 * k)[0]]
                          for k in range(self.u32(interfaces))] if interfaces else []
            yield name, parent, interfaces, self.u32(base + 24)

    def members(self, data_offset):
        """Yield (defined member signature, code offset or None)."""
        o = data_offset
        counts = []
        for _ in range(4):
            value, o = self.uleb(o)
            counts.append(value)
        for count in counts[:2]:
            index = 0
            for _ in range(count):
                diff, o = self.uleb(o)
                _, o = self.uleb(o)
                index += diff
                yield self.fields[index][1], None
        for count in counts[2:]:
            index = 0
            for _ in range(count):
                diff, o = self.uleb(o)
                _, o = self.uleb(o)
                code, o = self.uleb(o)
                index += diff
                _, name, proto = self.methods[index]
                yield name + self.protos[proto], code or None

    def references(self, code_offset):
        """Yield (kind, index) for each member or type an instruction refers to."""
        size = self.u32(code_offset + 12)
        code = struct.unpack_from(f"<{size}H", self.d, code_offset + 16)
        i = 0
        while i < size:
            op = code[i] & 0xFF
            if 0x6E <= op <= 0x72 or 0x74 <= op <= 0x78:
                yield "method", code[i + 1]
            elif 0x52 <= op <= 0x6D:
                yield "field", code[i + 1]
            elif op in (0x1C, 0x1F, 0x22):
                yield "type", code[i + 1]
            elif op in (0x20, 0x23):
                yield "type", code[i + 1]
            i += instruction_width(code, i)


def internal(descriptor):
    """'[Landroid/view/View;' -> 'android/view/View', or None for primitives."""
    descriptor = descriptor.lstrip("[")
    return descriptor[1:-1] if descriptor.startswith("L") else None


def read_mapping(path):
    names = {}
    if path:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                if line and not line.startswith((" ", "#")) and " -> " in line:
                    original, obfuscated = line.rstrip(":\n").split(" -> ")
                    names[obfuscated.replace(".", "/")] = original
    return names


def audit(apk, platform, minimum):
    archive = zipfile.ZipFile(apk)
    dexes = [Dex(archive.read(n)) for n in sorted(archive.namelist())
             if n.startswith("classes") and n.endswith(".dex")]
    app = {}
    for dex in dexes:
        for name, parent, interfaces, data in dex.classes():
            defined = {m for m, _ in dex.members(data)} if data else set()
            app[internal(name)] = (internal(parent) if parent else None,
                                   [internal(i) for i in interfaces], defined)

    def resolve(owner, member):
        """(framework owner, level) for a member reference, following app superclasses."""
        seen = set()
        while owner and owner not in seen:
            seen.add(owner)
            if owner in platform.classes:
                return owner, platform.member_level(owner, member)
            if owner not in app:
                return None, None
            parent, interfaces, defined = app[owner]
            if member.split("(")[0] in defined or member in defined:
                return None, None
            for interface in interfaces:
                if interface in platform.classes and platform.member_level(interface, member) is not None:
                    return interface, platform.member_level(interface, member)
            owner = parent
        return None, None

    found = collections.defaultdict(set)
    for dex in dexes:
        for name, parent, interfaces, data in dex.classes():
            caller = internal(name)
            for supertype in [parent] + interfaces:
                target = internal(supertype) if supertype else None
                if target in platform.classes and platform.classes[target][0] > minimum:
                    found[("supertype", target, "", platform.classes[target][0])].add(caller)
            if not data:
                continue
            for member, code in dex.members(data):
                if code is None:
                    continue
                for kind, index in dex.references(code):
                    if kind == "type":
                        target = internal(dex.types[index])
                        if target in platform.classes and platform.classes[target][0] > minimum:
                            found[("class", target, "", platform.classes[target][0])].add(caller)
                        continue
                    if kind == "method":
                        owner, name_, proto = dex.methods[index]
                        signature = name_ + dex.protos[proto]
                    else:
                        owner, signature, _ = dex.fields[index]
                    owner = internal(owner)
                    if owner is None:
                        continue
                    framework, level = resolve(owner, signature)
                    if level is not None and level > minimum:
                        found[(kind, framework, signature, level)].add(caller)
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("apk")
    parser.add_argument("api_versions")
    parser.add_argument("--min", type=int, default=18)
    parser.add_argument("--mapping")
    parser.add_argument("--json")
    options = parser.parse_args()
    names = read_mapping(options.mapping)
    found = audit(options.apk, Platform(options.api_versions), options.min)
    rows = [
        {"kind": kind, "owner": owner, "member": member, "since": since,
         "callers": sorted({names.get(c, c.replace("/", ".")) for c in callers})}
        for (kind, owner, member, since), callers in found.items()
    ]
    rows.sort(key=lambda r: (r["owner"], r["member"]))
    if options.json:
        with open(options.json, "w", encoding="utf-8") as handle:
            json.dump(rows, handle, indent=1)
    by_kind = collections.Counter(r["kind"] for r in rows)
    print(f"{len(rows)} references newer than API {options.min}: {dict(by_kind)}")
    by_package = collections.Counter(r["owner"].rsplit("/", 1)[0] for r in rows)
    for package, count in by_package.most_common(25):
        print(f"{count:5d}  {package.replace('/', '.')}")


if __name__ == "__main__":
    main()
