#!/usr/bin/env python3
"""Print a Markdown size breakdown of every APK given on the command line."""
import collections
import pathlib
import sys
import zipfile

MB = 1024 * 1024


def category(name: str) -> str:
    if name.endswith(".dex"):
        return "dex"
    if name.startswith("lib/"):
        return "native libraries"
    if name.startswith("assets/composeResources"):
        return "compose resources"
    if name.startswith("assets/"):
        return "other assets"
    if name.startswith("res/") or name == "resources.arsc":
        return "android resources"
    return "other"


def report(path: pathlib.Path) -> None:
    with zipfile.ZipFile(path) as apk:
        infos = apk.infolist()
    packed = collections.Counter()
    unpacked = collections.Counter()
    for info in infos:
        packed[category(info.filename)] += info.compress_size
        unpacked[category(info.filename)] += info.file_size

    print(f"### {path.name}: {path.stat().st_size / MB:.2f} MB\n")
    print("| Part | In APK (MB) | Unpacked (MB) |")
    print("|---|---:|---:|")
    for part, size in packed.most_common():
        print(f"| {part} | {size / MB:.2f} | {unpacked[part] / MB:.2f} |")

    print("\n<details><summary>Largest entries</summary>\n")
    print("| Entry | In APK (MB) | Unpacked (MB) |")
    print("|---|---:|---:|")
    for info in sorted(infos, key=lambda item: -item.compress_size)[:40]:
        print(f"| `{info.filename}` | {info.compress_size / MB:.3f} | {info.file_size / MB:.3f} |")
    print("\n</details>\n")


if __name__ == "__main__":
    for argument in sys.argv[1:]:
        report(pathlib.Path(argument))
