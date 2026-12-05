"""TempleOS text drawn straight from the glyphs in data/font8x8.json.

No FreeType on the way: each glyph becomes a C x C cairo surface (8x8
magnified E times; E comes from scale.py, 2x on 1280x1024) per color pair,
kept in a cache. The screen is a grid of cells, like the original's text_base.
"""
import json, os, sys, unicodedata
import cairo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scale, palette

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
E = scale.E
C = 8 * E

# Kernel: BLACK BLUE GREEN CYAN RED PURPLE BROWN LTGRAY DKGRAY LTBLUE LTGREEN
# LTCYAN LTRED LTPURPLE YELLOW WHITE. The RGB of each comes from the applied
# palette (palette.py; the default is gr_palette_std from Adam/Gr/GrPalette.HC).
PALETTE = palette.current()
(BLACK, BLUE, GREEN, CYAN, RED, PURPLE, BROWN, LTGRAY,
 DKGRAY, LTBLUE, LTGREEN, LTCYAN, LTRED, LTPURPLE, YELLOW, WHITE) = range(16)

GLYPHS = json.load(open(os.path.join(ROOT, 'data', 'font8x8.json')))
# The characters CP437 lacks (ã, Á...; see font/make-font.py) come after the
# original 256. EXTRA maps the character to its index in GLYPHS.
EXTRA = {}
try:
    _extra = json.load(open(os.path.join(ROOT, 'data', 'font8x8-extra.json')))
except FileNotFoundError:
    _extra = {}
for _hex, _v in _extra.items():
    EXTRA[chr(int(_hex, 16))] = chr(len(GLYPHS))
    GLYPHS.append(_v)
_cache = {}
on_reload = []   # functions called after the palette changes

def reload():
    """Reads the applied palette again. The PALETTE list stays the same object (changed inside)."""
    PALETTE[:] = palette.current()
    _cache.clear()
    for f in on_reload:
        f()

def rgb(color):
    h = PALETTE[color]
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))

def _glyph(ch, fg, bg):
    key = (ch, fg, bg)
    s = _cache.get(key)
    if s is None:
        s = cairo.ImageSurface(cairo.FORMAT_RGB24, C, C)
        stride = s.get_stride()
        buf = s.get_data()
        colors = [bytes.fromhex(PALETTE[c])[::-1] + b'\0' for c in (bg, fg)]  # BGRx
        v = GLYPHS[ch]
        for y in range(C):
            for x in range(C):
                o = y * stride + x * 4
                buf[o:o + 4] = colors[(v >> (8 * (y // E) + x // E)) & 1]
        s.mark_dirty()
        _cache[key] = s
    return s

def to_glyphs(s):
    """Unicode text to GLYPHS indices, one character per glyph.

    The upper half of the font follows CP437 (é and ç are there, but at other
    numbers than in Latin-1); after it comes the extra table. What exists in
    neither loses its accent, and what still doesn't exist, like emoji, is
    dropped.
    """
    r = []
    for ch in s:
        if ord(ch) < 32 or ord(ch) == 127:
            continue
        for attempt in (ch, unicodedata.normalize('NFKD', ch)[:1]):
            if attempt in EXTRA:
                r.append(EXTRA[attempt])
                break
            try:
                r.append(attempt.encode('cp437').decode('latin1'))
                break
            except UnicodeEncodeError:
                pass
    return ''.join(r)

def write(cr, col, row, s, fg, bg):
    """Writes s starting at cell (col, row).

    Each character of s is already the glyph index (see to_glyphs): that way
    the frame ones, like '\x02', go straight through. An index that doesn't
    exist becomes '?'.
    """
    for i, ch in enumerate(s):
        n = ord(ch) if ord(ch) < len(GLYPHS) else ord('?')
        cr.set_source_surface(_glyph(n, fg, bg), (col + i) * C, row * C)
        cr.paint()
