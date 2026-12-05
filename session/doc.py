"""A DolDoc-style document window: text in the original font on cells, red
underlined links, buttons with glyph borders, and sprites.

The content is a list of lines; each line, a list of spans
(text, color, action). A span with an action is a link. Esc closes (Esc and
Shift+Esc close the document in the original), Enter calls `on_enter`.
"""
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib

import palette
from text import C, PALETTE, BLUE, RED, WHITE, LTBLUE, rgb, write

def span(text, color=BLUE, action=None, bg=WHITE):
    return dict(t=text, fg=color, bg=bg, action=action)

def link(text, action):
    p = span(text, RED, action)
    p['underline'] = True
    return p

def button(text, action, color=BLUE):
    """Takes three lines: the content's line above and line below must be free."""
    return dict(t=text, fg=color, bg=WHITE, action=action, border=True)

def in_palette(pb):
    """The sprites in data/menu are in VGA: each of its colors becomes the palette's."""
    remap = palette.vga_map(PALETTE)
    if all(a == b for a, b in remap.items()):
        return pb
    n, rowstride = pb.get_n_channels(), pb.get_rowstride()
    w, h = pb.get_width(), pb.get_height()
    px = bytearray(pb.get_pixels())
    for y in range(h):
        for o in range(y * rowstride, y * rowstride + w * n, n):
            c = remap.get((px[o], px[o + 1], px[o + 2]))
            if c:
                px[o:o + 3] = bytes(c)
    return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(px)), pb.get_colorspace(),
                                           pb.get_has_alpha(), 8, w, h, rowstride)

def sprite(path, scale=2):
    pb = in_palette(GdkPixbuf.Pixbuf.new_from_file(path))
    return pb.scale_simple(pb.get_width() * scale, pb.get_height() * scale,
                           GdkPixbuf.InterpType.NEAREST)

class Doc(Gtk.Window):
    def __init__(self, title, cols, rows, content=None, x=None, y=None):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.set_title(title)
        self.cols, self.rows = cols, rows
        self.content = content or []
        self.sprites = []          # (x_px, y_px, pixbuf, action)
        self.on_enter = None
        self.on_close = None
        self.on_click = None       # a click outside any link or button
        self.set_app_paintable(True)
        self.set_default_size(cols * C, rows * C)
        if x is not None:
            self.move(x, y)
        else:
            self.set_position(Gtk.WindowPosition.CENTER)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect('draw', self.draw)
        self.connect('button-press-event', self.click)
        self.connect('key-press-event', self.key)
        self.connect('destroy', lambda *_: self.on_close and self.on_close())

    # ------------------------------------------------------------ drawing
    def draw(self, _w, cr):
        cr.set_source_rgb(*rgb(WHITE)); cr.paint()
        for x, y, pb, _ in self.sprites:
            Gdk.cairo_set_source_pixbuf(cr, pb, x, y)
            cr.paint()
        for row, parts in enumerate(self.content):
            col = 0
            for p in parts:
                if p.get('border'):
                    self.draw_button(cr, col, row, p)
                else:
                    write(cr, col, row, p['t'], p['fg'], p['bg'])
                    if p.get('underline'):  # on the cell's last line of pixels
                        cr.set_source_rgb(*rgb(p['fg']))
                        cr.rectangle(col * C, row * C + C - 2, len(p['t']) * C, 2)
                        cr.fill()
                col += len(p['t']) + (2 if p.get('border') else 0)
        return True

    def draw_button(self, cr, col, row, p):
        """A DolDoc button ($BT): the text inside a frame of glyphs (TextBorder)."""
        w = len(p['t'])
        write(cr, col, row - 1, '\x06' + '\x02' * w + '\x08', LTBLUE, WHITE)
        write(cr, col, row, '\x04', LTBLUE, WHITE)
        write(cr, col + 1, row, p['t'], p['fg'], p['bg'])
        write(cr, col + w + 1, row, '\x04', LTBLUE, WHITE)
        write(cr, col, row + 1, '\x0a' + '\x02' * w + '\x0c', LTBLUE, WHITE)

    # ------------------------------------------------------------ input
    def click(self, _w, ev):
        if ev.button != 1:
            return False
        for x, y, pb, action in self.sprites:
            if action and x <= ev.x < x + pb.get_width() and y <= ev.y < y + pb.get_height():
                action(); return True
        row, target = int(ev.y // C), int(ev.x // C)
        if 0 <= row < len(self.content):
            col = 0
            for p in self.content[row]:
                width = len(p['t']) + (2 if p.get('border') else 0)
                if col <= target < col + width and p['action']:
                    p['action'](); return True
                col += width
        if self.on_click:
            self.on_click()
        return True

    def key(self, _w, ev):
        if ev.keyval == Gdk.KEY_Escape:
            self.destroy()
        elif ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space) and self.on_enter:
            self.on_enter()
        return True
