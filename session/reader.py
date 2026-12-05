#!/usr/bin/env python3
"""DolDoc reader: TempleOS's help and source code in the session.

Opens the ISO's documents the way the original's editor shows them: colors,
links, trees that open and close, sprites. The format and layout are in
doldoc.py.

  reader.py [name]   a name as in TempleOS (::/Doc/Welcome.DD, MN:Print, HI:DolDoc)
  reader.py MP:ls    a Linux man page (MP:printf(3) with the section)
  reader.py LF:/etc/fstab   a Linux text file

Keys, the original's where they exist: Esc goes back one document (at the
root it closes), arrows/PgUp/PgDn/Home/End scroll, Tab goes through the
links, Enter or Space follows, F1 opens the help index, Ctrl+F finds, F3
repeats, Ctrl+plus/minus changes the text size. Alt+Left also goes back.
"""
import os, re, sys, warnings
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, GLib
import cairo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import doldoc, manual
from text import GLYPHS, PALETTE, ROOT

sys.path.insert(0, os.path.join(ROOT, 'extraction'))
try:
    import sprite as _sprite   # needs Pillow; without it the text still works
except ImportError:
    _sprite = None

START = '::/Doc/HelpIndex.DD'
SIZES = (8, 12, 16)  # 8 and 16 are exact; 12 is the session terminal's
DEFAULT_SIZE = 12
def _colors():
    return [tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)) for h in PALETTE]
COLOR = _colors()
WHITE, LTBLUE, RED = 15, 9, 4
NO_ISO = '''The help reader shows the documents from the TempleOS ISO,
which is not in the repository. Get TempleOS.ISO from templeos.org and,
in the folder of this project:

  mkdir -p iso && cp ~/Downloads/TempleOS.ISO iso/
  python3 extraction/redsea.py iso/TempleOS.ISO iso-extracted
'''
FOOTER_HELP = 'Esc back  Tab link  F1 help  Ctrl+F find  Ctrl+/- size'

class Font:
    """Glyphs as A8 masks at any cell size (nearest neighbor)."""

    def __init__(self):
        self.cache = {}

    def glyph(self, ch, cell):
        key = (ch, cell)
        m = self.cache.get(key)
        if m is None:
            m = cairo.ImageSurface(cairo.FORMAT_A8, cell, cell)
            buf, stride, v = m.get_data(), m.get_stride(), GLYPHS[ch]
            for y in range(cell):
                for x in range(cell):
                    if v >> (8 * (y * 8 // cell) + x * 8 // cell) & 1:
                        buf[y * stride + x] = 255
            m.mark_dirty()
            self.cache[key] = m
        return m

class Sprites:
    """The document's sprites as cairo surfaces, made only when they show up."""

    def __init__(self):
        self.cache = {}

    def get(self, doc, num, cell):
        key = (doc.title, num, cell)
        if key in self.cache:
            return self.cache[key]
        r = None
        if _sprite and num in doc.bins:
            try:
                done = _sprite.render(doc.bins[num], GLYPHS, origin=True)
            except Exception:  # some rare kinds of the format aren't drawn
                done = None
            if done:
                img, ox, oy = done
                k = cell / 8
                img = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), 0)
                data = bytearray(img.tobytes('raw', 'BGRa'))
                s = cairo.ImageSurface.create_for_data(data, cairo.FORMAT_ARGB32, img.width,
                                                       img.height, img.width * 4)
                r = (s, data, round(ox * k), round(oy * k))
        self.cache[key] = r
        return r

class Reader(Gtk.Window):
    def __init__(self, start):
        super().__init__(title='Help')
        self.font, self.sprites = Font(), Sprites()
        self.cell = DEFAULT_SIZE
        self.hist = []        # (doc, opened, top, left, focus)
        self.doc = self.page = None
        self.opened = {}
        self.top = self.left = 0
        self.focus = self.hover = -1
        self.cols = 0
        self.notice = ''
        self.notice_timer = None
        self.search = None    # text typed with Ctrl+F; None = not searching
        self.last = ''
        self.found = None     # (line, column, length)
        self.surface = None
        self.blink = False
        self.deferred = None
        self.set_app_paintable(True)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK |
                        Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect('draw', self.draw)
        self.connect('key-press-event', self.key)
        self.connect('button-press-event', self.click)
        self.connect('motion-notify-event', self.moved)
        self.connect('leave-notify-event', self.left_window)
        self.connect('scroll-event', self.scrolled)
        self.connect('configure-event', self.resized)
        self.connect('destroy', Gtk.main_quit)
        # 80 columns, like the original's screen, without going past the screen
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            t = Gdk.Screen.get_default()
            self.set_default_size(min(82 * self.cell, t.get_width() - 64),
                                  min(60 * self.cell, t.get_height() - 96))
        GLib.timeout_add(500, self.tick)
        self.follow(start)
        if self.doc is None:  # nothing opened: show why instead of an empty window
            reason = 'Could not open "%s".\n\n%s\n' % (start, self.notice)
            if not os.path.isdir(doldoc.iso_root()):
                reason = NO_ISO
            self.show_doc(doldoc.Document('Help', reason), {})

    # ------------------------------------------------------------ navigation
    def show_notice(self, text):
        self.notice = text
        if self.notice_timer:
            GLib.source_remove(self.notice_timer)
        def clear():
            self.notice, self.notice_timer = '', None
            self.queue_draw()
            return False
        self.notice_timer = GLib.timeout_add_seconds(5, clear)
        self.queue_draw()

    def remember(self):
        if self.doc is not None:
            self.hist.append((self.doc, self.opened, self.top, self.left, self.focus))

    def show_doc(self, doc, opened, top=0, left=0, focus=-1):
        self.doc, self.opened = doc, opened
        self.top, self.left, self.focus, self.hover = top, left, focus, -1
        self.found = None
        self.set_title('Help: ' + doc.title)
        self.rebuild()

    def follow(self, target):
        """The link kinds of DocLink.HC. Without a prefix the text is the file name."""
        m = re.match(r'([A-Z]{2}):(.*)$', target.strip(), re.S)
        kind, rest = (m[1], m[2]) if m else ('FI', target.strip())
        base = self.doc.path if self.doc else None
        try:
            if kind == 'FI':
                self.go(doldoc.open_doc(rest, base))
            elif kind in ('FA', 'FF'):
                name, _, needle = rest.partition(',')
                occurrence = 1
                k = re.match(r'(.*):(\d+)$', needle, re.S)
                if k:
                    needle, occurrence = k[1], int(k[2])
                self.go(doldoc.open_doc(name, base), needle=needle, occurrence=occurrence)
            elif kind == 'FL':
                name, _, n = rest.rpartition(',')
                self.go(doldoc.open_doc(name, base), line=int(n))
            elif kind == 'MN':
                place = doldoc.index().place.get(rest)
                if not place:
                    raise doldoc.Error('Symbol not found: ' + rest)
                self.go(doldoc.open_doc('::/' + place[0]), line=place[1])
            elif kind == 'HI':
                d = doldoc.index().help_page(rest)
                if not d:
                    raise doldoc.Error('Empty help index: ' + rest)
                self.go(d)
            elif kind == 'BF':
                book, _, needle = rest.partition(',')
                self.bible(book, needle)
            elif kind == 'MP':      # Linux's, not the original's: see manual.py
                self.go(manual.man(rest, self.text_cols()))
            elif kind == 'LF':
                self.go(manual.text_file(rest))
            else:
                raise doldoc.Error('Needs the running system: ' + target)
        except (doldoc.Error, ValueError, OSError) as e:
            self.show_notice(str(e))

    def text_cols(self):
        """Width to format a man page: the window's, or the initial one if
        it hasn't been shown yet. One column less, for scrolling."""
        width = self.get_allocated_width()
        if width < 10 * self.cell:
            width = self.get_default_size()[0]
        return max(40, width // self.cell - 1)

    def go(self, doc, needle=None, occurrence=1, line=None):
        opened, part = {}, None
        if needle:
            part = doc.part_with(needle, occurrence)
            if part is None:
                self.show_notice('Not found in document: ' + needle)
        elif line:
            part = doc.part_at_line(line)
        if part is not None:
            doc.open_to(part, opened)
        self.remember()
        self.show_doc(doc, opened)
        if part is not None:
            target = self.page.marks.get(part, 0)
            if line:  # the part starts before the line asked for
                target += max(0, line - doc.parts[part].line)
            self.top = max(0, target - 2)
            self.rescroll()

    def bible(self, book, needle):
        # Whole, it has 100 thousand lines; the link only needs the right piece
        import god
        if book not in god.BOOKS:
            raise doldoc.Error('Unknown book: ' + book)
        lines = god.bible()
        start = god.BOOK_STARTS[god.BOOKS.index(book)] - 1
        end = god.BOOK_STARTS[god.BOOKS.index(book) + 1] - 1
        target = next((k for k in range(start, end) if needle and needle in lines[k]), start)
        self.remember()
        self.show_doc(doldoc.Document('Bible: ' + book, '\n'.join(lines[target:target + 300]) + '\n',
                                      plain=True), {})

    def back(self):
        if not self.hist:
            self.destroy()
            return
        doc, opened, top, left, focus = self.hist.pop()
        self.show_doc(doc, opened, top, left, focus)

    def toggle_tree(self, i):
        _, _, collapsed = self.doc.trees[i]
        closed = not self.opened[i] if i in self.opened else collapsed
        self.opened[i] = closed
        self.rebuild()

    def activate(self, ident):
        kind, value = self.page.links[ident]
        if kind == 'tree':
            self.toggle_tree(value)
        elif kind == 'target':
            self.follow(value)
        else:
            self.show_notice('Macro: runs only inside the real TempleOS')

    # ------------------------------------------------------------ layout
    def measures(self):
        a = self.get_allocation()
        return max(1, a.width // self.cell), max(1, a.height // self.cell - 1)

    def rebuild(self):
        if self.doc is None:
            return
        self.cols, _ = self.measures()
        self.page = doldoc.layout(self.doc, self.cols, self.opened)
        self.rescroll()

    def rescroll(self):
        cols, rows = self.measures()
        self.top = max(0, min(self.top, len(self.page.lines) - rows))
        self.left = max(0, min(self.left, self.page.max_width - cols))
        self.queue_draw()

    def resized(self, _w, ev):
        if self.surface is None or self.surface.get_width() != ev.width or self.surface.get_height() != ev.height:
            self.surface = cairo.ImageSurface(cairo.FORMAT_RGB24, max(1, ev.width), max(1, ev.height))
        if self.doc is not None and ev.width // self.cell != self.cols:
            if self.deferred:  # dragging the border: rebuild only when it stops
                GLib.source_remove(self.deferred)
            self.deferred = GLib.timeout_add(120, self.deferred_rebuild)
        return False

    def deferred_rebuild(self):
        self.deferred = None
        self.rebuild()
        return False

    def change_text_size(self, step):
        i = SIZES.index(self.cell) + step
        if 0 <= i < len(SIZES):
            self.cell = SIZES[i]
            self.rebuild()

    # ------------------------------------------------------------ drawing
    def draw(self, _w, window_cr):
        if self.surface is None or self.page is None:
            return True
        cr = cairo.Context(self.surface)
        cr.set_source_rgb(*COLOR[WHITE]); cr.paint()
        cell = self.cell
        cols, rows = self.measures()
        e = cell // 8 or 1
        for n in range(rows):
            k = self.top + n
            if k >= len(self.page.lines):
                break
            l = self.page.lines[k]
            for col in range(self.left, min(len(l), self.left + cols + 1)):
                c = l[col]
                if c is None:
                    continue
                ch, fg, bg, attr, lk, sy = c
                inverted = bool(attr & doldoc.INVERT)
                if attr & doldoc.BLINK and self.blink:
                    inverted = not inverted
                if lk >= 0 and lk in (self.hover, self.focus):
                    inverted = not inverted
                if self.found and self.found[0] == k and self.found[1] <= col < self.found[1] + self.found[2]:
                    inverted = not inverted
                if inverted:
                    fg, bg = bg, fg
                x, y = (col - self.left) * cell, n * cell
                if bg != WHITE:
                    cr.set_source_rgb(*COLOR[bg])
                    cr.rectangle(x, y, cell, cell); cr.fill()
                cr.set_source_rgb(*COLOR[fg])
                if ch != 32:
                    cr.mask_surface(self.font.glyph(ch, cell), x, y + sy * cell // 8)
                if attr & doldoc.UNDERLINE:
                    cr.rectangle(x, y + cell - e, cell, e); cr.fill()
        # Over the text, like the original's graphics layer
        for col, row, num, _ in self.page.sprites:
            s = self.sprites.get(self.doc, num, cell)
            if s:
                x = (col - self.left) * cell + s[2]
                y = (row - self.top) * cell + s[3]
                if y < rows * cell and y + s[0].get_height() > 0:
                    cr.save()
                    cr.rectangle(0, 0, cols * cell, rows * cell); cr.clip()
                    cr.set_source_surface(s[0], x, y); cr.paint()
                    cr.restore()
        self.footer(cr, cols, rows)
        window_cr.set_source_surface(self.surface, 0, 0)
        window_cr.paint()
        return True

    def footer(self, cr, cols, rows):
        """The last line, in place of the original's scroll bar of glyphs."""
        total = len(self.page.lines)
        pos = '%d/%d' % (min(self.top + rows, total), total)
        if self.search is not None:
            text, back = 'Find: %s\xdb' % self.search, LTBLUE
        elif self.notice:
            text, back = self.notice, RED
        else:
            target = self.hover if self.hover >= 0 else self.focus
            if target >= 0 and self.page.links[target][0] == 'target':
                text = self.page.links[target][1]
            else:
                text = FOOTER_HELP
            back = LTBLUE
        y = self.get_allocation().height - self.cell
        cr.set_source_rgb(*COLOR[back])
        cr.rectangle(0, y, self.get_allocation().width, self.cell); cr.fill()
        cr.set_source_rgb(*COLOR[WHITE])
        room = cols - len(pos) - 1
        line = text[:max(0, room - 1)].ljust(max(0, room)) + ' ' + pos
        for i, ch in enumerate(line[:cols].encode('latin1', 'replace')):
            if ch != 32:
                cr.mask_surface(self.font.glyph(ch, self.cell), i * self.cell, y)

    def tick(self):
        if self.page is not None and self.page.blink:
            self.blink = not self.blink
            self.queue_draw()
        return True

    # ------------------------------------------------------------ mouse
    def link_at(self, px, py):
        cell = self.cell
        cols, rows = self.measures()
        n, col = int(py // cell), int(px // cell) + self.left
        if n >= rows:
            return -1
        k = self.top + n
        if k < len(self.page.lines):
            l = self.page.lines[k]
            if 0 <= col < len(l) and l[col] is not None and l[col][4] >= 0:
                return l[col][4]
        for c, row, num, lk in self.page.sprites:
            if lk >= 0:
                s = self.sprites.get(self.doc, num, cell)
                if s:
                    x = (c - self.left) * cell + s[2]
                    y = (row - self.top) * cell + s[3]
                    if x <= px < x + s[0].get_width() and y <= py < y + s[0].get_height():
                        return lk
        return -1

    def click(self, _w, ev):
        if ev.button == 8:   # the mouse's "back" button
            self.back()
        elif ev.button == 1 and self.page is not None:
            lk = self.link_at(ev.x, ev.y)
            if lk >= 0:
                self.activate(lk)
        return True

    def moved(self, _w, ev):
        if self.page is not None:
            lk = self.link_at(ev.x, ev.y)
            if lk != self.hover:
                self.hover = lk
                self.queue_draw()
        return False

    def left_window(self, *_):
        if self.hover != -1:
            self.hover = -1
            self.queue_draw()
        return False

    def scrolled(self, _w, ev):
        ok, _dx, dy = ev.get_scroll_deltas()
        if ev.direction == Gdk.ScrollDirection.UP:
            d = -3
        elif ev.direction == Gdk.ScrollDirection.DOWN:
            d = 3
        elif ok:
            d = round(dy * 3)
        else:
            d = 0
        if d:
            self.top += d
            self.rescroll()
        return True

    # ------------------------------------------------------------ keyboard
    def next_link(self, step):
        """Tab: among the page's links, in the order they appear."""
        ids = range(len(self.page.links))
        if not self.page.links:
            return
        order = sorted(ids, key=lambda i: self.page.link_start(i) or (1 << 30, 0))
        if self.focus in order:
            pos = (order.index(self.focus) + step) % len(order)
        else:
            pos = next((j for j, i in enumerate(order)
                        if (self.page.link_start(i) or (1 << 30, 0))[0] >= self.top), 0)
        self.focus = order[pos]
        place = self.page.link_start(self.focus)
        if place:
            _, rows = self.measures()
            if not self.top <= place[0] < self.top + rows:
                self.top = max(0, place[0] - rows // 3)
        self.rescroll()

    def find(self, text, since):
        target = text.lower()
        total = len(self.page.lines)
        for d in range(total):
            k = (since + d) % total
            col = self.page.line_text(k).lower().find(target)
            if col >= 0:
                self.found = (k, col, len(text))
                _, rows = self.measures()
                if not self.top <= k < self.top + rows:
                    self.top = max(0, k - rows // 3)
                self.rescroll()
                return True
        self.found = None
        self.show_notice('Not found: ' + text)
        return False

    def search_key(self, ev):
        k = ev.keyval
        if k == Gdk.KEY_Escape:
            self.search = None
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.last, self.search = self.search, None
            if self.last:
                self.find(self.last, self.top)
        elif k == Gdk.KEY_BackSpace:
            self.search = self.search[:-1]
        else:
            u = Gdk.keyval_to_unicode(k)
            if u >= 32:
                self.search += chr(u)
        self.queue_draw()
        return True

    def key(self, _w, ev):
        if self.page is None:
            return True
        if self.search is not None:
            return self.search_key(ev)
        k = ev.keyval
        ctrl = ev.state & Gdk.ModifierType.CONTROL_MASK
        alt = ev.state & Gdk.ModifierType.MOD1_MASK
        shift = ev.state & Gdk.ModifierType.SHIFT_MASK
        _, rows = self.measures()
        step = {Gdk.KEY_Up: -1, Gdk.KEY_Down: 1, Gdk.KEY_Page_Up: -(rows - 1),
                Gdk.KEY_Page_Down: rows - 1}.get(k)
        if k == Gdk.KEY_Escape:
            if shift:      # Shift+Esc closes right away, without going back through all
                self.destroy()
            else:
                self.back()
        elif (k == Gdk.KEY_Left and alt) or k == Gdk.KEY_BackSpace:
            self.back()
        elif step is not None:
            self.top += step
            self.rescroll()
        elif k == Gdk.KEY_Home:
            self.top = 0; self.left = 0
            self.rescroll()
        elif k == Gdk.KEY_End:
            self.top = len(self.page.lines)
            self.rescroll()
        elif k == Gdk.KEY_Left:
            self.left -= 8
            self.rescroll()
        elif k == Gdk.KEY_Right:
            self.left += 8
            self.rescroll()
        elif k in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
            self.next_link(-1 if shift else 1)
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            if self.focus >= 0:
                self.activate(self.focus)
            elif k == Gdk.KEY_space:
                self.top += rows - 1
                self.rescroll()
        elif k == Gdk.KEY_F1:
            self.follow(START)
        elif k == Gdk.KEY_F3 and self.last:
            self.find(self.last, (self.found[0] + 1) if self.found else self.top)
        elif ctrl and k in (Gdk.KEY_f, Gdk.KEY_F):
            self.search = ''
            self.queue_draw()
        elif ctrl and k in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_KP_Add):
            self.change_text_size(1)
        elif ctrl and k in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
            self.change_text_size(-1)
        return True

if __name__ == '__main__':
    import palette
    window = Reader(sys.argv[1] if len(sys.argv) > 1 else START)
    window.show_all()
    window.rebuild()
    # a new palette: only the colors change, without losing the page
    palette.follow(on_change=lambda: (COLOR.__setitem__(slice(None), _colors()), window.queue_draw()))
    Gtk.main()
