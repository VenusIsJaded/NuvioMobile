#!/usr/bin/env python3
"""Rebuild androidApp/src/main/assets/subfont.ttf from the font the mpv library ships.

The app asset overrides the library's copy. Only the PostScript glyph names are removed
(post table format 3.0); rendering uses the character map and glyph ids, which do not change.

Usage: slim_subfont.py <apk, aar or ttf>      (needs: pip install fonttools)
"""
import io
import pathlib
import sys
import zipfile

from fontTools.ttLib import TTFont

OUTPUT = pathlib.Path(__file__).resolve().parents[2] / "androidApp/src/main/assets/subfont.ttf"


def main() -> None:
    path = sys.argv[1]
    if zipfile.is_zipfile(path):
        data = zipfile.ZipFile(path).read("assets/subfont.ttf")
    else:
        data = pathlib.Path(path).read_bytes()
    font = TTFont(io.BytesIO(data), recalcBBoxes=False, recalcTimestamp=False)
    font["post"].formatType = 3.0
    # Droid Sans Fallback is Apache 2.0, which asks for modified files to say so.
    font["name"].setName("Modified for Nuvio: PostScript glyph names removed to reduce size.", 10, 3, 1, 0x409)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    font.save(OUTPUT)

    before, after = TTFont(io.BytesIO(data)), TTFont(OUTPUT)
    changed = {t for t in before.reader.keys() if before.reader[t] != after.reader[t]}
    assert sorted(before.reader.keys()) == sorted(after.reader.keys()) and changed <= {"post", "name", "head"}, changed

    def mapping(f):
        return {code: f.getGlyphID(name) for code, name in f.getBestCmap().items()}

    assert mapping(before) == mapping(after), "character mapping changed"
    print(f"{len(data)} -> {OUTPUT.stat().st_size} bytes; changed tables: {sorted(changed)}")


if __name__ == "__main__":
    main()
