#!/usr/bin/env python3
"""Makes the TempleOS font from Kernel/FontStd.HC.

Outputs (in data/ and font/):
  data/font8x8.json  the 256 glyphs as 64-bit integers (row 0 in the low byte,
                     pixel x in bit x) -- what the session's apps use to draw
                     text pixel by pixel, without going through FreeType.
  data/font8x8-extra.json  the characters CP437 lacks (ã, Á, curly
                     quotes...), in the same format, by Unicode code in hex.
  font/TempleStd.ttf  the same font as pixel outlines, for xfwm4 and kitty.
                     Each font pixel is 128 units in an em of 1024, so at 16px
                     (12pt at 96 DPI) each font pixel becomes 2x2 on the screen.

The mapping to Unicode follows CP437, which is what the upper half of the
TempleOS table reproduces; that way Unicode's box frames (used by htop, mc
etc.) fall on the original border glyphs.
"""
import json, os, re
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'iso-extracted', 'Kernel', 'FontStd.HC')
PX, ASC, DESC = 128, 7, 1  # units per pixel; rows above/below the baseline

text = open(SRC, 'rb').read().decode('latin1')
glyphs = [int(h, 16) for h in re.findall(r'0x([0-9A-F]{16})', text)][:256]
assert len(glyphs) == 256

os.makedirs(os.path.join(ROOT, 'data'), exist_ok=True)
json.dump(glyphs, open(os.path.join(ROOT, 'data', 'font8x8.json'), 'w'))

def unicode_of(c):
    if 0x20 <= c < 0x7f:
        return c
    if c == 0x7f:
        return 0x2302
    if c == 0xff:
        # In CP437 0xFF is the no-break space (U+00A0), but in TempleOS it's a
        # full square: Thunar's "1.7 MiB" and other apps' "10 kB" came out
        # with a block in place of the space. U+00A0 gets the space's glyph,
        # right below.
        return None
    if c >= 0x80:
        return ord(bytes([c]).decode('cp437'))
    return None

def outline(v):
    pen = TTGlyphPen(None)
    for y in range(8):
        row = (v >> (8 * y)) & 0xff
        x = 0
        while x < 8:  # one rectangle per continuous run of the row
            if row >> x & 1:
                x0 = x
                while x < 8 and row >> x & 1:
                    x += 1
                top, base = (ASC - y) * PX, (ASC - y - 1) * PX
                pen.moveTo((x0 * PX, base)); pen.lineTo((x0 * PX, top))
                pen.lineTo((x * PX, top)); pen.lineTo((x * PX, base)); pen.closePath()
            else:
                x += 1
    return pen.glyph()

# --- The characters CP437 lacks ------------------------------------------
# Terry never wanted UTF ("We do not want UTF, just 8-bit characters", in
# Doc/Demands.DD), so his table stops at what CP437 has: ã and õ are
# missing, and almost every accented capital. Without them xfwm4, kitty and
# Thunar fetched those characters from another font, of another size, in the
# middle of the word. Nothing here is free drawing: the letter is TempleOS's
# own and the accents follow what the font already does in É and Ñ.

def rows_of(ch):
    """The 8 rows (bit x = pixel x) of the glyph of a CP437 character."""
    v = glyphs[ch.encode('cp437')[0]]
    return [(v >> (8 * y)) & 0xff for y in range(8)]

def bits(s):
    return sum(1 << x for x, c in enumerate(s) if c == '#')

def value(rows):
    return sum(r << (8 * y) for y, r in enumerate(rows))

def squeeze(rows, n=5):
    """A 7-row capital in 5, so the accent fits on top.

    It always drops a row equal to its neighbor, the closest to the middle:
    stems get shorter and bars (A's, E's) stay. It's what VGA did for Ä/Ö.
    """
    rows = rows[:7]
    while len(rows) > n:
        middle = (len(rows) - 1) / 2
        repeated = [i for i in range(1, len(rows)) if rows[i] == rows[i - 1]]
        i = min(repeated, key=lambda i: abs(i - middle)) if repeated else len(rows) // 2
        del rows[i]
    return rows

# Accents on rows 0 and 1. Acute, grave and diaeresis take a single row with an
# empty one below, as in the original É and Ñ; tilde and circumflex need
# both to have a shape, and touch the letter as in CP437's â and ê.
ACCENTS = {
    'acute':     ['....##..', '........'],
    'grave':     ['..##....', '........'],
    'diaeresis': ['.##..##.', '........'],
    'circ':      ['...##...', '..#..#..'],
    'tilde':     ['..##..#.', '.#..##..'],
}

def capital(base, accent):
    return value([bits(r) for r in ACCENTS[accent]] + squeeze(rows_of(base)) + [0])

def small(base, accent):
    # in small letters rows 0 and 1 are already free
    return value([bits(r) for r in ACCENTS[accent]] + rows_of(base)[2:])

def drawing(*rows):
    return value([bits(r) for r in rows] + [0] * (8 - len(rows)))

extras = {}
for base, letters in (('A', 'À:grave Á:acute Â:circ Ã:tilde'),
                      ('E', 'È:grave Ê:circ Ë:diaeresis'),
                      ('I', 'Ì:grave Í:acute Î:circ Ï:diaeresis'),
                      ('O', 'Ò:grave Ó:acute Ô:circ Õ:tilde'),
                      ('U', 'Ù:grave Ú:acute Û:circ'),
                      ('Y', 'Ý:acute Ÿ:diaeresis')):
    for pair in letters.split():
        ch, accent = pair.split(':')
        extras[ch] = capital(base, accent)
extras['ã'] = small('a', 'tilde')
extras['õ'] = small('o', 'tilde')
extras['ý'] = small('y', 'acute')
extras['—'] = drawing('........', '........', '........', '########')
extras['…'] = drawing('........', '........', '........', '........', '........',
                           '##.##.##', '##.##.##')
extras['•'] = drawing('........', '........', '...##...', '..####..', '..####..', '...##...')
extras['€'] = drawing('...####.', '..##....', '######..', '..##....', '######..', '..##....',
                           '...####.')
extras['×'] = drawing('........', '.##..##.', '..####..', '...##...', '..####..', '.##..##.')
# the eighth note: the volume on the status line (background.py)
extras[chr(0x266A)] = drawing('....#...', '....##..', '....#.#.', '....#...', '..###...',
                              '.####...', '..##....')
# Curly quotes, the typographic apostrophe and the smaller dashes become the
# straight ones the font already has: at 8x8 there's no pixel for the curve.
for ch, same in (("‘’‚‛′", "'"), ('“”„‟″', '"'), ('‐‑‒–−', '-')):
    for c in ch:
        extras[c] = glyphs[ord(same)]
extras['\xa0'] = glyphs[ord(' ')]  # see unicode_of()

json.dump({'%04X' % ord(ch): v for ch, v in sorted(extras.items())},
          open(os.path.join(ROOT, 'data', 'font8x8-extra.json'), 'w'), indent=0)

names, cmap, outlines = ['.notdef'], {}, {}
pen = TTGlyphPen(None)
outlines['.notdef'] = pen.glyph()
by_value = {}  # equal glyphs (the curly quotes and the straight ones) share the outline
for c, v in enumerate(glyphs):
    u = unicode_of(c)
    if u is None:
        continue
    name = 'uni%04X' % u
    names.append(name); cmap[u] = name; outlines[name] = outline(v)
    by_value.setdefault(v, name)
for ch, v in extras.items():
    if v in by_value:
        cmap[ord(ch)] = by_value[v]
        continue
    name = 'uni%04X' % ord(ch)
    names.append(name); cmap[ord(ch)] = name; outlines[name] = outline(v)
    by_value[v] = name

fb = FontBuilder(8 * PX, isTTF=True)
fb.setupGlyphOrder(names)
fb.setupCharacterMap(cmap)
fb.setupGlyf(outlines)
fb.setupHorizontalMetrics({n: (8 * PX, 0) for n in names})
fb.setupHorizontalHeader(ascent=ASC * PX, descent=-DESC * PX)
fb.setupNameTable({'familyName': 'Temple Std', 'styleName': 'Regular',
                   'psName': 'TempleStd-Regular',
                   'copyright': 'Glyphs from TempleOS Kernel/FontStd.HC (public domain)'})
fb.setupOS2(sTypoAscender=ASC * PX, sTypoDescender=-DESC * PX, sTypoLineGap=0,
            usWinAscent=ASC * PX, usWinDescent=DESC * PX, xAvgCharWidth=8 * PX)
fb.font['OS/2'].panose.bFamilyType = 2
fb.font['OS/2'].panose.bProportion = 9  # monospaced
fb.setupPost(isFixedPitch=1)
fb.save(os.path.join(ROOT, 'font', 'TempleStd.ttf'))
print('ok: %d glyphs, %d characters (%d outside CP437)' % (len(names) - 1, len(cmap), len(extras)))
