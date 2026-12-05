#!/usr/bin/env python3
"""The mouse grid, the original's Ctrl+Alt+G (Adam/Win.HC).

In TempleOS Ctrl+Alt+G opens a form with the CGridGlbls struct
(Kernel/KernelA.HH) and Ctrl+Alt+Shift+G puts everything back to default
(GridInit in Kernel/SerialDev/Mouse.HC). The form lives in shortcuts.py; this
process does what the fields ask:

- Show Grid: black lines from x_offset on, every x (DrawWinGrid);
- Show Coordinates: "(xxx,yyy)" in black, 10 columns before the right edge,
  on the 4th text line (WinFinalUpdate);
- Snap Grid: the mouse only stops at the grid's points. The original keeps
  the "real" position (ms.presnap) and shows the rounded one (ms.pos); here
  the real one is in self.pre and the pointer is taken to the rounded one
  with XWarpPointer;
- XSpeed/YSpeed: multiply the mouse's movement (ms_grid.x_speed).

The numbers are in TempleOS pixels: the session draws everything at 2x
(text.E), so a grid of 8 is 16 screen pixels, the same cell as the windows'
text, and the coordinates go up to 639 on a 1280 screen.

The window is transparent (ARGB visual, the compositor blends it) and takes
neither mouse nor keyboard (empty input region). Without a compositor there's
no transparency: the window turns black and is cut to the shape of the
lines only (the Shape extension).

Configuration through standard input, one JSON per line (shortcuts.py writes
it). When the input closes, the process exits. Testing by hand:
  echo '{"show": true, "coord": true}' | python3 grid.py     (exits right away)
  (echo '{"snap": true, "show": true}'; sleep 10) | python3 grid.py
"""
import ctypes, json, math, os, signal, sys, time
from ctypes import c_char_p, c_int, c_ubyte, c_uint, c_ulong, c_void_p, POINTER, Structure, byref
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkX11', '3.0')
from gi.repository import Gtk, Gdk, GdkX11, GLib  # noqa: F401 (GdkX11: get_xid)
try:
    from gi.repository import GLibUnix
except ImportError:            # old PyGObject
    GLibUnix = None
import cairo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x11
from x11 import DPY, ROOT
from text import E, C, GLYPHS, BLACK, rgb
from zoom import XWindowAttributes, screen_size

# GridInit: everything off, grid of 8, no offset, speed 1
DEFAULTS = dict(snap=False, show=False, coord=False, x=8.0, y=8.0,
                x_offset=0.0, y_offset=0.0, x_speed=1.0, y_speed=1.0)
INTERVAL = 1 / 250              # s between two handlings of the mouse
ZOOM_NAME = b'TempleOS zoom'    # zoom.py's window stays above this one

xi = ctypes.CDLL('libXi.so.6')

class XIEventMask(Structure):
    _fields_ = [('deviceid', c_int), ('mask_len', c_int), ('mask', POINTER(c_ubyte))]

def _f(lib, name, res, args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = res, args

_f(x11.x11, 'XQueryPointer', c_int, [c_void_p, c_ulong, POINTER(c_ulong), POINTER(c_ulong),
                                     POINTER(c_int), POINTER(c_int), POINTER(c_int),
                                     POINTER(c_int), POINTER(c_uint)])
_f(x11.x11, 'XWarpPointer', c_int, [c_void_p, c_ulong, c_ulong, c_int, c_int, c_uint, c_uint,
                                    c_int, c_int])
_f(x11.x11, 'XQueryTree', c_int, [c_void_p, c_ulong, POINTER(c_ulong), POINTER(c_ulong),
                                  POINTER(POINTER(c_ulong)), POINTER(c_uint)])
_f(x11.x11, 'XFetchName', c_int, [c_void_p, c_ulong, POINTER(c_char_p)])
_f(x11.x11, 'XGetWindowAttributes', c_int, [c_void_p, c_ulong, POINTER(XWindowAttributes)])
_f(x11.x11, 'XRaiseWindow', c_int, [c_void_p, c_ulong])
_f(x11.x11, 'XQueryExtension', c_int, [c_void_p, c_char_p, POINTER(c_int), POINTER(c_int),
                                       POINTER(c_int)])
_f(xi, 'XIQueryVersion', c_int, [c_void_p, POINTER(c_int), POINTER(c_int)])
_f(xi, 'XISelectEvents', c_int, [c_void_p, c_ulong, POINTER(XIEventMask), c_int])

XI_RAW_MOTION = 17
XI_ALL_MASTERS = 1              # XIAllMasterDevices
GENERIC_EVENT = 35
VIEWABLE = 2                    # map_state IsViewable

def tree(j):
    """(parent, children from bottom to top) of a window."""
    r, p, children, n = c_ulong(), c_ulong(), POINTER(c_ulong)(), c_uint()
    if not x11.x11.XQueryTree(DPY, j, byref(r), byref(p), byref(children), byref(n)):
        return None, []
    found = children[:n.value]
    if children:
        x11.x11.XFree(children)
    return p.value, found

def top_level(j):
    """The root's child window that contains j: the frame the WM put around it."""
    while j:
        parent, _ = tree(j)
        if parent == ROOT or not parent:
            return j
        j = parent
    return 0

def pointer():
    r, f = c_ulong(), c_ulong()
    x, y, wx, wy, m = c_int(), c_int(), c_int(), c_int(), c_uint()
    x11.x11.XQueryPointer(DPY, ROOT, byref(r), byref(f), byref(x), byref(y),
                          byref(wx), byref(wy), byref(m))
    return x.value, y.value

def listen_motion():
    """XInput2 RawMotion on the root: an event at each movement of the
    physical mouse, even with another program grabbing the pointer. It only
    serves as an alarm clock; the position comes from XQueryPointer."""
    op, ev, err = c_int(), c_int(), c_int()
    if not x11.x11.XQueryExtension(DPY, b'XInputExtension', byref(op), byref(ev), byref(err)):
        return False
    major, minor = c_int(2), c_int(2)
    if xi.XIQueryVersion(DPY, byref(major), byref(minor)) != 0:
        return False
    bits = (c_ubyte * 3)()
    bits[XI_RAW_MOTION >> 3] |= 1 << (XI_RAW_MOTION & 7)
    m = XIEventMask(XI_ALL_MASTERS, 3, bits)
    xi.XISelectEvents(DPY, ROOT, byref(m), 1)
    x11.x11.XFlush(DPY)
    return True

def number(v, default, minimum=None, maximum=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(v):
        return default
    if minimum is not None:
        v = max(minimum, v)
    if maximum is not None:
        v = min(maximum, v)
    return v

def sanitize(cfg):
    """The form's values, with whatever would hang the session kept out: a
    grid of 0 would be an endless loop in the drawing and speed 0 traps the mouse."""
    c = dict(DEFAULTS)
    for k in ('snap', 'show', 'coord'):
        c[k] = bool(cfg.get(k, False))
    for k in ('x', 'y'):
        c[k] = number(cfg.get(k), DEFAULTS[k], 1, 4096)
    for k in ('x_offset', 'y_offset'):
        c[k] = number(cfg.get(k), 0.0, -4096, 4096)
    for k in ('x_speed', 'y_speed'):
        c[k] = number(cfg.get(k), 1.0, 0.1, 10)
    return c

class Grid:
    def __init__(self):
        self.cfg = dict(DEFAULTS)
        self.window = None
        self.text = ''
        self.names = {}            # xid -> WM_NAME, to find zoom.py's window
        self.form = 0              # xid of shortcuts.py's open Grid form
        self.hole = None           # (x, y, w, h) of its frame: no grid there
        self.pre = None            # position before rounding (ms.presnap)
        self.last = None           # where we left the pointer
        self.scheduled = 0
        self.last_time = 0.0
        screen = Gdk.Screen.get_default()
        screen.connect('size-changed', lambda *_: self.make_window())
        screen.connect('composited-changed', lambda *_: self.make_window())
        if not listen_motion():
            # without XInput2, look at the mouse 60 times a second
            GLib.timeout_add(16, lambda: self.moved() or True)
        GLib.io_add_watch(x11.x11.XConnectionNumber(DPY), GLib.IO_IN, self.events)
        GLib.timeout_add(250, self.stay_on_top)

    # ------------------------------------------------------------ configuration
    def configure(self, cfg):
        if set(cfg) == {'form'}:
            # With the form open the grid doesn't go above it: the lines would
            # cut the letters (in the original the text falls right on the grid of 8)
            before, self.form = self.form, int(cfg['form'] or 0)
            if self.form and not before:
                # fast while it's open, so the hole follows the dragging
                GLib.timeout_add(50, self.follow_form)
            self.follow_form()
            return
        before = self.cfg
        self.cfg = sanitize(cfg)
        if self.controls() and not (self.pre is not None and self.controls(before)):
            x, y = pointer()
            self.pre, self.last = [float(x), float(y)], (x, y)
        if not self.controls():
            self.pre = self.last = None
        visual = ('show', 'coord', 'x', 'y', 'x_offset', 'y_offset')
        if self.window is None or any(before[k] != self.cfg[k] for k in visual):
            self.make_window()
        self.moved()

    def controls(self, cfg=None):
        """Whether this process needs to move the pointer: snapping or speed."""
        c = cfg if cfg is not None else self.cfg
        return c['snap'] or c['x_speed'] != 1 or c['y_speed'] != 1

    # ------------------------------------------------------------ mouse
    def events(self, *_):
        ev = x11.XEvent()
        moved = False
        while x11.x11.XPending(DPY):
            x11.x11.XNextEvent(DPY, byref(ev))
            moved = moved or ev.type == GENERIC_EVENT
        if moved:
            self.schedule()
        return True

    def schedule(self):
        """A 1000 Hz mouse sends 1000 events a second; handling each one in
        Python would cost a good piece of a core. Up to 250 a second, and
        whatever comes in between waits for the next."""
        if self.scheduled:
            return
        wait = self.last_time + INTERVAL - time.monotonic()
        if wait <= 0:
            self.handle()
        else:
            self.scheduled = GLib.timeout_add(max(1, int(wait * 1000)), self.handle)

    def handle(self):
        self.scheduled = 0
        self.last_time = time.monotonic()
        self.moved()
        return False

    def moved(self):
        if self.controls() and self.pre is not None:
            self.snap()
        if self.cfg['coord'] and self.window:
            self.update_coordinates()

    def snap(self):
        """The ms.presnap -> ms.pos of Kernel/SerialDev/Mouse.HC.

        How far the mouse went since the last snap goes into self.pre,
        multiplied by the speed; the pointer goes to the grid point below
        self.pre. XWarpPointer is relative (from the current point) so as not
        to lose a movement that arrives between the reading and the writing.
        """
        c, w, h = self.cfg, *self.size()
        x, y = pointer()
        ux, uy = self.last
        self.pre[0] = min(max(self.pre[0] + (x - ux) * c['x_speed'], 0), w - 1)
        self.pre[1] = min(max(self.pre[1] + (y - uy) * c['y_speed'], 0), h - 1)
        if c['snap']:
            gx, gy = c['x'] * E, c['y'] * E
            ax = math.floor(self.pre[0] / gx) * gx + c['x_offset'] * E
            ay = math.floor(self.pre[1] / gy) * gy + c['y_offset'] * E
        else:
            ax, ay = self.pre
        ax = min(max(int(round(ax)), 0), w - 1)
        ay = min(max(int(round(ay)), 0), h - 1)
        if (ax, ay) != (x, y):
            x11.x11.XWarpPointer(DPY, 0, 0, 0, 0, 0, 0, ax - x, ay - y)
            x11.x11.XFlush(DPY)
        self.last = (ax, ay)

    # ------------------------------------------------------------ window
    def size(self):
        return screen_size()   # the root's, from X: GDK is slow to see a new resolution

    def make_window(self):
        """Visual and shape depend on the compositor; simpler to remake it all."""
        if self.window:
            self.window.destroy()
            self.window = None
        if not (self.cfg['show'] or self.cfg['coord']):
            return
        screen = Gdk.Screen.get_default()
        j = Gtk.Window(type=Gtk.WindowType.POPUP)   # override_redirect: the WM doesn't touch it
        j.set_title('TempleOS grid')
        self.argb = screen.is_composited() and screen.get_rgba_visual() is not None
        if self.argb:
            j.set_visual(screen.get_rgba_visual())
        j.set_app_paintable(True)
        w, h = self.size()
        j.move(0, 0)
        j.set_default_size(w, h)
        j.connect('draw', self.draw)
        j.realize()
        j.input_shape_combine_region(cairo.Region())   # clicks go through
        self.window = j
        self.text = self.coordinates() if self.cfg['coord'] else ''
        if not self.argb:
            self.cut()
        j.show()
        self.stay_on_top()

    def lines(self):
        """The rectangles of the grid's lines, like DrawWinGrid: from the
        offset on (left of the offset there is no line, same as the original)."""
        if not self.cfg['show']:
            return []
        c, (w, h) = self.cfg, self.size()
        r = []
        for step, start, total, vertical in ((c['x'] * E, c['x_offset'] * E, w, True),
                                             (c['y'] * E, c['y_offset'] * E, h, False)):
            d = start
            if d < 0:
                d += math.ceil(-d / step) * step
            while d < total:
                p = int(round(d))
                r.append((p, 0, E, h) if vertical else (0, p, w, E))
                d += step
        return r

    def coordinates(self):
        x, y = pointer()
        return '(%03d,%03d)' % (x // E, y // E)

    def text_place(self):
        w, _ = self.size()
        return w - 10 * C, 3 * C       # GR_WIDTH-FONT_WIDTH*10, FONT_HEIGHT*3

    def text_pixels(self):
        """The text's lit pixels, each one an E x E square."""
        if not self.text:
            return []
        x0, y0 = self.text_place()
        r = []
        for i, ch in enumerate(self.text):
            v = GLYPHS[ord(ch)]
            for y in range(8):
                for x in range(8):
                    if v >> (8 * y + x) & 1:
                        r.append((x0 + (i * 8 + x) * E, y0 + y * E, E, E))
        return r

    def cut(self):
        """Without a compositor: the window is black and exists only where there's a line or letter."""
        reg = cairo.Region()
        for x, y, w, h in self.lines() + self.text_pixels():
            reg.union(cairo.RectangleInt(x, y, w, h))
        if self.hole:
            reg.subtract(cairo.RectangleInt(*self.hole))
        self.window.shape_combine_region(reg)

    def draw(self, _w, cr):
        if self.argb:
            cr.set_operator(cairo.OPERATOR_SOURCE)
            cr.set_source_rgba(0, 0, 0, 0)
            cr.paint()
            cr.set_operator(cairo.OPERATOR_OVER)
        cr.set_source_rgb(*rgb(BLACK))      # dc->color=BLACK, grid and text
        if not self.argb:
            cr.paint()
            return True
        if self.hole:
            w, h = self.size()
            cr.rectangle(0, 0, w, h)
            cr.rectangle(*self.hole)
            cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
            cr.clip()
            cr.set_fill_rule(cairo.FILL_RULE_WINDING)
        for x, y, w, h in self.lines() + self.text_pixels():
            cr.rectangle(x, y, w, h)
        cr.fill()
        return True

    def update_coordinates(self):
        t = self.coordinates()
        if t == self.text:
            return
        self.text = t
        if self.argb:
            x, y = self.text_place()
            self.window.queue_draw_area(x, y, 10 * C, C)
        else:
            self.cut()

    def stay_on_top(self):
        """Menus and new windows are born on top: go up again, but without
        passing the zoom's window, which zooms this one along with the rest."""
        if not self.window or not self.window.get_window():
            return True
        self.follow_form()
        me = self.window.get_window().get_xid()
        _, stack = tree(ROOT)
        if me not in stack:
            return True
        zoom, above = None, False
        for j in stack[stack.index(me) + 1:]:
            if self.name(j) == ZOOM_NAME:
                zoom = j
                continue
            a = XWindowAttributes()
            if x11.x11.XGetWindowAttributes(DPY, j, byref(a)) and a.map_state == VIEWABLE:
                above = True
        if above:
            x11.x11.XRaiseWindow(DPY, me)
            if zoom:
                x11.x11.XRaiseWindow(DPY, zoom)
            x11.x11.XFlush(DPY)
            self.window.queue_draw()
        return True

    def follow_form(self):
        """With the form open the grid has a hole of its size: the lines
        would cut the letters (in the original the windows' text falls right on
        the grid of 8, here it doesn't). Below it in the stack won't do: xfwm4's
        compositor keeps painting the grid on top until the frame moves."""
        hole = None
        if self.form:
            frame = top_level(self.form)
            a = XWindowAttributes()
            if (frame and x11.x11.XGetWindowAttributes(DPY, frame, byref(a))
                    and a.map_state == VIEWABLE):
                b = a.border_width
                hole = (a.x, a.y, a.width + 2 * b, a.height + 2 * b)
        if hole != self.hole and self.window:
            self.hole = hole
            if self.argb:
                self.window.queue_draw()
            else:
                self.cut()
        return bool(self.form)

    def name(self, j):
        if j not in self.names:
            s = c_char_p()
            self.names[j] = s.value if x11.x11.XFetchName(DPY, j, byref(s)) and s.value else b''
            if s.value:
                x11.x11.XFree(ctypes.cast(s, c_void_p))
        return self.names[j]

def main():
    grid = Grid()
    stdin = sys.stdin.fileno()
    rest = [b'']

    def read(*_):
        data = os.read(stdin, 4096)
        if not data:             # shortcuts.py closed it (or died): it's over
            Gtk.main_quit()
            return False
        rest[0] += data
        *lines, rest[0] = rest[0].split(b'\n')
        for l in lines:
            if l.strip():
                try:
                    grid.configure(json.loads(l))
                except ValueError as e:
                    print('grid: bad line:', e, file=sys.stderr)
        return True

    GLib.io_add_watch(stdin, GLib.IO_IN | GLib.IO_HUP, read)
    add_signal = GLibUnix.signal_add if GLibUnix else GLib.unix_signal_add
    add_signal(GLib.PRIORITY_DEFAULT, signal.SIGTERM, Gtk.main_quit)
    add_signal(GLib.PRIORITY_DEFAULT, signal.SIGINT, Gtk.main_quit)
    Gtk.main()

if __name__ == '__main__':
    main()
