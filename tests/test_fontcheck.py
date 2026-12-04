import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from porter import fontcheck  # noqa: E402

KIRBY = [0x0100000000000811, 0x0100000000000810]


def make_font(path, codepoints):
    """A tiny TrueType font that maps each codepoint to a glyph (fontTools, a development dependency)"""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    names = ['.notdef'] + [f'u{c:04X}' for c in codepoints]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({c: f'u{c:04X}' for c in codepoints})
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0)); pen.lineTo((0, 100)); pen.lineTo((100, 100)); pen.closePath()
    glyph = pen.glyph()
    fb.setupGlyf({n: glyph for n in names})
    fb.setupHorizontalMetrics({n: (500, 0) for n in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({'familyName': 'T', 'styleName': 'Regular'})
    fb.setupOS2()
    fb.setupPost()
    fb.save(str(path))


class FontCheckTest(unittest.TestCase):
    def setUp(self):
        try:
            import fontTools  # noqa: F401
        except ImportError:
            self.skipTest('fontTools not installed')
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.good, self.bad = self.tmp / 'good.ttf', self.tmp / 'bad.ttf'
        make_font(self.good, [0x41, 0x25A1])
        make_font(self.bad, [0x41, 0x42])   # like Android's Roboto: no U+25A1
        fontcheck._found.clear()

    def test_glyph_detection(self):
        self.assertTrue(fontcheck.has_glyph(self.good))
        self.assertFalse(fontcheck.has_glyph(self.bad))
        self.assertFalse(fontcheck.has_glyph(self.tmp / 'missing.ttf'))
        (self.tmp / 'junk.ttf').write_bytes(b'not a font')
        self.assertFalse(fontcheck.has_glyph(self.tmp / 'junk.ttf'))

    def test_game_without_font_need_is_untouched(self):
        self.assertEqual(fontcheck.resolve([0x0100000000000802], None, None, None, dirs=[self.tmp]).status, 'none')

    def test_auto_picks_a_font_with_the_glyph(self):
        r = fontcheck.resolve(KIRBY, dirs=[self.tmp])
        self.assertEqual((r.status, r.blocked, pathlib.Path(r.font).name), ('auto', False, 'good.ttf'))

    def test_missing_font_blocks_the_build(self):
        bad_only = self.tmp / 'only_bad'; bad_only.mkdir()
        make_font(bad_only / 'bad.ttf', [0x41])
        fontcheck._found.clear()
        r = fontcheck.resolve(KIRBY, dirs=[bad_only])
        self.assertEqual((r.status, r.blocked), ('missing', True))
        self.assertIn('not built', r.message)

    def test_explicit_font_without_the_glyph_blocks(self):
        r = fontcheck.resolve(KIRBY, None, self.bad, None, dirs=[self.tmp])
        self.assertEqual((r.status, r.blocked), ('bad', True))
        self.assertFalse(fontcheck.resolve(KIRBY, None, self.good, None).blocked)

    def test_firmware_covers_the_fonts(self):
        r = fontcheck.resolve(KIRBY, self.tmp, None, None, dirs=[])
        self.assertEqual((r.status, r.blocked), ('firmware', False))


if __name__ == '__main__':
    unittest.main()
