# SPDX-License-Identifier: GPL-3.0-only
"""The shared font a game needs, and whether the build has one that works.

Kirby's Return to Dream Land Deluxe looks up U+25A1 in the standard shared font at start and dereferences the null it gets from a font without that glyph: with Android's
own Roboto it crashes two seconds after launch (nxnative/dm/games/01006B601380E000/android.tsv). Such a game takes the console's fonts as system data (sysdata
0100000000000811 / 0100000000000810, --firmware) or a TTF that has the glyph (--shared-font). A package built with neither crashes on launch, so the build refuses it.

Fonts are never shipped with the tool: the one picked here is a file already on the player's PC, copied into the player's own data pack.
"""
import os
import struct
import sys
from dataclasses import dataclass, asdict
from pathlib import Path

FONT_SYSDATA = (0x0100000000000811, 0x0100000000000810)   # FontStandard, FontNintendoExtension
PROBE = 0x25A1                                            # WHITE SQUARE: what the game looks up
PREFERRED = ('seguisym.ttf', 'arial.ttf', 'segoeui.ttf', 'verdana.ttf', 'tahoma.ttf', 'dejavusans.ttf', 'liberationsans-regular.ttf', 'notosans-regular.ttf',
             'arialuni.ttf', 'arial unicode.ttf', 'helvetica.ttf', 'freesans.ttf')
MAX_SCAN = 400   # font files looked at in one folder


def needs_shared_font(sysdata):
    """True for a profile whose sysdata names the shared fonts (the game then needs a font with the glyph it probes)"""
    return any(t in FONT_SYSDATA for t in (sysdata or ()))


def has_glyph(path, codepoint=PROBE):
    """True when the TrueType file maps `codepoint` to a glyph (cmap formats 4 and 12). A collection (.ttc), a file that is not a font or a font with a cmap this does not
    read says False: never a guess in favour of a font"""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return False
    try:
        if data[:4] not in (b'\x00\x01\x00\x00', b'true', b'OTTO'): return False
        count = struct.unpack_from('>H', data, 4)[0]
        cmap = next((struct.unpack_from('>II', data, 12 + 16 * i + 8) for i in range(count) if data[12 + 16 * i:16 + 16 * i] == b'cmap'), None)
        if not cmap: return False
        base = cmap[0]
        for i in range(struct.unpack_from('>H', data, base + 2)[0]):
            off = base + struct.unpack_from('>I', data, base + 4 + 8 * i + 4)[0]
            fmt = struct.unpack_from('>H', data, off)[0]
            if fmt == 4:
                segs = struct.unpack_from('>H', data, off + 6)[0] // 2
                ends, starts = off + 14, off + 16 + 2 * segs
                deltas, ranges = starts + 2 * segs, starts + 4 * segs
                for s in range(segs):
                    end, start = struct.unpack_from('>H', data, ends + 2 * s)[0], struct.unpack_from('>H', data, starts + 2 * s)[0]
                    if start <= codepoint <= end:
                        delta, ro = struct.unpack_from('>h', data, deltas + 2 * s)[0], struct.unpack_from('>H', data, ranges + 2 * s)[0]
                        if ro == 0: gid = (codepoint + delta) & 0xFFFF
                        else:
                            gid = struct.unpack_from('>H', data, ranges + 2 * s + ro + 2 * (codepoint - start))[0]
                            if gid: gid = (gid + delta) & 0xFFFF
                        if gid: return True
            elif fmt == 12:
                for g in range(struct.unpack_from('>I', data, off + 12)[0]):
                    start, end, gid = struct.unpack_from('>III', data, off + 16 + 12 * g)
                    if start <= codepoint <= end and gid + codepoint - start: return True
    except (struct.error, IndexError):
        return False
    return False


def font_dirs():
    if sys.platform == 'win32':
        root = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts'
        local = Path(os.environ.get('LOCALAPPDATA', '')) / 'Microsoft' / 'Windows' / 'Fonts'
        return [root, local]
    if sys.platform == 'darwin':
        return [Path('/System/Library/Fonts'), Path('/Library/Fonts'), Path.home() / 'Library' / 'Fonts']
    return [Path('/usr/share/fonts'), Path('/usr/local/share/fonts'), Path.home() / '.fonts', Path.home() / '.local' / 'share' / 'fonts']


_found = {}


def find_font(dirs=None):
    """A .ttf with U+25A1 among the PC's own fonts (preferred names first), or None. Remembered for the run: the GUI asks again on every change"""
    key = tuple(map(str, dirs)) if dirs is not None else None
    if key in _found: return _found[key]
    files = []
    for d in (dirs if dirs is not None else font_dirs()):
        try: files += [p for p in sorted(d.rglob('*.ttf'))[:MAX_SCAN] if p.is_file()]
        except OSError: pass
    rank = {n: i for i, n in enumerate(PREFERRED)}
    files.sort(key=lambda p: (rank.get(p.name.lower(), len(PREFERRED)), p.stat().st_size))
    _found[key] = next((p for p in files if has_glyph(p)), None)
    return _found[key]


@dataclass
class FontResult:
    status: str            # none (the game takes no shared font) / explicit / firmware / configured / auto / missing / bad
    font: str = ''         # the .ttf the build packs, '' when the firmware's fonts or none
    message: str = ''
    blocked: bool = False  # the package would crash on launch: do not build

    def as_dict(self): return asdict(self)


def resolve(sysdata, firmware=None, explicit=None, configured=None, dirs=None):
    """What the build does about the shared font: sysdata = the profile's title IDs, firmware = the firmware folder (given or configured), explicit = --shared-font,
    configured = the saved 'shared_font' setting, dirs = folders to look for a font in (default: the OS's)"""
    if not needs_shared_font(sysdata): return FontResult('none')
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_file() or p.suffix.lower() != '.ttf':
            return FontResult('bad', str(p), f'The system font {p} is not a .ttf file. This game crashes on launch without a font that has the square glyph U+25A1.', True)
        if not has_glyph(p):
            return FontResult('bad', str(p), f'The system font {p.name} has no U+25A1 glyph, and this game crashes on launch with such a font (Android\'s Roboto is one). '
                                             'Pick another .ttf, or clear the field to choose one automatically.', True)
        return FontResult('explicit', str(p), f'Using the system font {p.name}.')
    if firmware and Path(firmware).expanduser().is_dir():
        return FontResult('firmware', '', 'Using the console fonts from your firmware.')
    if configured and Path(configured).expanduser().is_file() and has_glyph(configured):
        return FontResult('configured', str(Path(configured).expanduser()), f'Using the configured system font {Path(configured).name}.')
    p = find_font(dirs)
    if p: return FontResult('auto', str(p), f'No firmware set: using {p.name} from this PC as the system font (it has the glyph the game needs).')
    return FontResult('missing', '', 'This game crashes on launch without a system font that has the glyph U+25A1, and none was found. Set your console firmware in Setup & Tools, '
                                     'or choose a .ttf under Advanced \u203a System font. The package is not built without one.', True)
