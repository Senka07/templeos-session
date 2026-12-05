#!/usr/bin/env python3
"""Whole-screen zoom, the original's Ctrl+Alt+Z (Adam/Gr/GrEnd.HC).

As in TempleOS:
- the factor doubles at each Ctrl+Alt+Z and halves with Ctrl+Alt+Shift+Z,
  from 1 to 8 (GR_SCRN_ZOOM_MAX in Adam/Gr/GrGlbls.HC); at 1 the zoom ends;
- the view centers on the mouse and only jumps when it gets within 8 pixels
  of the zoomed screen's edge (WinMsUpdate's test in Adam/Win.HC), and the
  view's left corner moves in steps of 8 pixels (GrFixZoomScale in
  Adam/Gr/GrScrn.HC);
- the mouse keeps working on the real screen: only the image is zoomed.

In X11 this becomes a window above everything that takes neither mouse nor
keyboard (its input region is empty, so a click falls to the window below).
The image comes from the windows, not from the screen: with a compositor each
top-level window has a pixmap of its own (the Composite extension), and the
server zooms and stacks those pixmaps in our window (the Render extension,
"nearest" filter, hard pixels). Reading the screen would make an endless
mirror, because the screen already includes our window.

The real cursor stays hidden while the zoom is on (XFixes) and the drawn one
is the same, zoomed, as in the original, where the cursor is painted on the
screen before the zoom.

Commands through standard input, one per line: "+" doubles, "-" halves.
shortcuts.py is the one writing; if it dies, the input closes and the zoom
ends along with it. Direct use, for testing: python3 zoom.py [initial factor]
"""
import ctypes, os, select, signal, sys, time
from ctypes import (c_char_p, c_int, c_long, c_short, c_uint, c_ulong, c_ushort,
                    c_void_p, POINTER, Structure, byref)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from x11 import x11, DPY, ROOT, atom

ZOOM_MAX = 8
FPS = 60              # the original draws at 30, but here the cursor is ours
                      # too, and at 30 it looks dragged
EDGE = 8              # px of the zoomed screen that make the view jump

xr = ctypes.CDLL('libXrender.so.1')
xc = ctypes.CDLL('libXcomposite.so.1')
xf = ctypes.CDLL('libXfixes.so.3')

class XWindowAttributes(Structure):
    _fields_ = [('x', c_int), ('y', c_int), ('width', c_int), ('height', c_int),
                ('border_width', c_int), ('depth', c_int), ('visual', c_void_p),
                ('root', c_ulong), ('class_', c_int), ('bit_gravity', c_int),
                ('win_gravity', c_int), ('backing_store', c_int),
                ('backing_planes', c_ulong), ('backing_pixel', c_ulong),
                ('save_under', c_int), ('colormap', c_ulong), ('map_installed', c_int),
                ('map_state', c_int), ('all_event_masks', c_long),
                ('your_event_mask', c_long), ('do_not_propagate_mask', c_long),
                ('override_redirect', c_int), ('screen', c_void_p)]

class XSetWindowAttributes(Structure):
    _fields_ = [('background_pixmap', c_ulong), ('background_pixel', c_ulong),
                ('border_pixmap', c_ulong), ('border_pixel', c_ulong),
                ('bit_gravity', c_int), ('win_gravity', c_int), ('backing_store', c_int),
                ('backing_planes', c_ulong), ('backing_pixel', c_ulong),
                ('save_under', c_int), ('event_mask', c_long),
                ('do_not_propagate_mask', c_long), ('override_redirect', c_int),
                ('colormap', c_ulong), ('cursor', c_ulong)]

class XVisualInfo(Structure):
    _fields_ = [('visual', c_void_p), ('visualid', c_ulong), ('screen', c_int),
                ('depth', c_int), ('class_', c_int), ('red_mask', c_ulong),
                ('green_mask', c_ulong), ('blue_mask', c_ulong),
                ('colormap_size', c_int), ('bits_per_rgb', c_int)]

class XFixesCursorImage(Structure):
    _fields_ = [('x', c_short), ('y', c_short), ('width', c_ushort), ('height', c_ushort),
                ('xhot', c_ushort), ('yhot', c_ushort), ('cursor_serial', c_ulong),
                ('pixels', POINTER(c_ulong)), ('atom', c_ulong), ('name', c_char_p)]

class XRenderColor(Structure):
    _fields_ = [('red', c_ushort), ('green', c_ushort), ('blue', c_ushort),
                ('alpha', c_ushort)]

class XTransform(Structure):
    _fields_ = [('matrix', (c_int * 3) * 3)]   # XFixed: 16.16 fixed point

def _f(lib, name, res, args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = res, args

_f(x11, 'XGetWindowAttributes', c_int, [c_void_p, c_ulong, POINTER(XWindowAttributes)])
_f(x11, 'XQueryTree', c_int, [c_void_p, c_ulong, POINTER(c_ulong), POINTER(c_ulong),
                              POINTER(POINTER(c_ulong)), POINTER(c_uint)])
_f(x11, 'XQueryPointer', c_int, [c_void_p, c_ulong, POINTER(c_ulong), POINTER(c_ulong),
                                 POINTER(c_int), POINTER(c_int), POINTER(c_int),
                                 POINTER(c_int), POINTER(c_uint)])
_f(x11, 'XDefaultVisual', c_void_p, [c_void_p, c_int])
_f(x11, 'XDefaultDepth', c_int, [c_void_p, c_int])
_f(x11, 'XCreateWindow', c_ulong, [c_void_p, c_ulong, c_int, c_int, c_uint, c_uint, c_uint,
                                   c_int, c_uint, c_void_p, c_ulong,
                                   POINTER(XSetWindowAttributes)])
_f(x11, 'XMapRaised', c_int, [c_void_p, c_ulong])
_f(x11, 'XRaiseWindow', c_int, [c_void_p, c_ulong])
_f(x11, 'XMoveResizeWindow', c_int, [c_void_p, c_ulong, c_int, c_int, c_uint, c_uint])
_f(x11, 'XDestroyWindow', c_int, [c_void_p, c_ulong])
_f(x11, 'XCreatePixmap', c_ulong, [c_void_p, c_ulong, c_uint, c_uint, c_uint])
_f(x11, 'XFreePixmap', c_int, [c_void_p, c_ulong])
_f(x11, 'XCreateGC', c_void_p, [c_void_p, c_ulong, c_ulong, c_void_p])
_f(x11, 'XFreeGC', c_int, [c_void_p, c_void_p])
_f(x11, 'XMatchVisualInfo', c_int, [c_void_p, c_int, c_int, c_int, POINTER(XVisualInfo)])
_f(x11, 'XCreateImage', c_void_p, [c_void_p, c_void_p, c_uint, c_int, c_int, c_void_p,
                                   c_uint, c_uint, c_int, c_int])
_f(x11, 'XPutImage', c_int, [c_void_p, c_ulong, c_void_p, c_void_p, c_int, c_int, c_int,
                             c_int, c_uint, c_uint])
_f(x11, 'XStoreName', c_int, [c_void_p, c_ulong, c_char_p])
_f(xr, 'XRenderFindVisualFormat', c_void_p, [c_void_p, c_void_p])
_f(xr, 'XRenderFindStandardFormat', c_void_p, [c_void_p, c_int])
_f(xr, 'XRenderCreatePicture', c_ulong, [c_void_p, c_ulong, c_void_p, c_ulong, c_void_p])
_f(xr, 'XRenderFreePicture', None, [c_void_p, c_ulong])
_f(xr, 'XRenderSetPictureTransform', None, [c_void_p, c_ulong, POINTER(XTransform)])
_f(xr, 'XRenderSetPictureFilter', None, [c_void_p, c_ulong, c_char_p, c_void_p, c_int])
_f(xr, 'XRenderComposite', None, [c_void_p, c_int, c_ulong, c_ulong, c_ulong, c_int, c_int,
                                  c_int, c_int, c_int, c_int, c_uint, c_uint])
_f(xr, 'XRenderFillRectangle', None, [c_void_p, c_int, c_ulong, POINTER(XRenderColor),
                                      c_int, c_int, c_uint, c_uint])
_f(xc, 'XCompositeNameWindowPixmap', c_ulong, [c_void_p, c_ulong])
_f(xc, 'XCompositeRedirectSubwindows', None, [c_void_p, c_ulong, c_int])
_f(xc, 'XCompositeUnredirectSubwindows', None, [c_void_p, c_ulong, c_int])
_f(xf, 'XFixesHideCursor', None, [c_void_p, c_ulong])
_f(xf, 'XFixesShowCursor', None, [c_void_p, c_ulong])
_f(xf, 'XFixesGetCursorImage', POINTER(XFixesCursorImage), [c_void_p])
_f(xf, 'XFixesCreateRegion', c_ulong, [c_void_p, c_void_p, c_int])
_f(xf, 'XFixesDestroyRegion', None, [c_void_p, c_ulong])
_f(xf, 'XFixesSetWindowShapeRegion', None, [c_void_p, c_ulong, c_int, c_int, c_int, c_ulong])

OP_SRC, OP_OVER = 1, 3
VIEWABLE, INPUT_ONLY = 2, 2         # map_state IsViewable, class InputOnly
SHAPE_INPUT = 2                     # ShapeInput
REDIRECT_AUTOMATIC = 0
PICT_ARGB32 = 0                     # PictStandardARGB32

def transform(pict, z):
    """Render asks 'which source pixel goes to this destination?': source = destination/z."""
    t = XTransform()
    t.matrix[0][0] = t.matrix[1][1] = 65536 // z
    t.matrix[2][2] = 65536
    xr.XRenderSetPictureTransform(DPY, pict, byref(t))
    xr.XRenderSetPictureFilter(DPY, pict, b'nearest', None, 0)

def screen_size():
    a = XWindowAttributes()
    x11.XGetWindowAttributes(DPY, ROOT, byref(a))
    return a.width, a.height

class Zoom:
    def __init__(self, z):
        self.z = 1
        self.visual = x11.XDefaultVisual(DPY, 0)
        self.depth = x11.XDefaultDepth(DPY, 0)
        self.format = xr.XRenderFindVisualFormat(DPY, self.visual)
        self.w, self.h = screen_size()
        at = XSetWindowAttributes()
        at.background_pixmap = 0        # None: X doesn't clear the window before us
        at.override_redirect = 1        # the WM neither frames nor moves it
        self.window = x11.XCreateWindow(DPY, ROOT, 0, 0, self.w, self.h, 0, self.depth, 1,
                                        self.visual, 1 | (1 << 9), byref(at))
        x11.XStoreName(DPY, self.window, b'TempleOS zoom')
        empty = xf.XFixesCreateRegion(DPY, None, 0)
        xf.XFixesSetWindowShapeRegion(DPY, self.window, SHAPE_INPUT, 0, 0, empty)
        xf.XFixesDestroyRegion(DPY, empty)
        self.window_pict = xr.XRenderCreatePicture(DPY, self.window, self.format, 0, None)
        self.buffer = self.buffer_pict = 0
        self.make_buffer()
        # Without a compositor windows have no pixmap of their own; automatic
        # redirection makes one without changing the screen (the server keeps painting)
        self.redirected = not x11.XGetSelectionOwner(DPY, atom('_NET_WM_CM_S0'))
        if self.redirected:
            xc.XCompositeRedirectSubwindows(DPY, ROOT, REDIRECT_AUTOMATIC)
        self.cursor_serial = None
        self.cursor = None
        v = XVisualInfo()
        self.visual32 = v.visual if x11.XMatchVisualInfo(DPY, 0, 32, 4, byref(v)) else None
        xf.XFixesHideCursor(DPY, ROOT)
        x11.XMapRaised(DPY, self.window)
        self.mouse()
        self.scale(z)

    def make_buffer(self):
        # Drawing goes to a buffer and only the finished frame goes to the window, without flicker
        if self.buffer:
            xr.XRenderFreePicture(DPY, self.buffer_pict)
            x11.XFreePixmap(DPY, self.buffer)
        self.buffer = x11.XCreatePixmap(DPY, ROOT, self.w, self.h, self.depth)
        self.buffer_pict = xr.XRenderCreatePicture(DPY, self.buffer, self.format, 0, None)

    def mouse(self):
        r, f = c_ulong(), c_ulong()
        x, y, wx, wy, m = c_int(), c_int(), c_int(), c_int(), c_uint()
        x11.XQueryPointer(DPY, ROOT, byref(r), byref(f), byref(x), byref(y),
                          byref(wx), byref(wy), byref(m))
        self.mx, self.my = x.value, y.value

    def center(self):
        # GrScaleZoom + GrFixZoomScale
        z = self.z
        self.sx = max(0, min(self.mx - (self.w >> 1) // z, self.w - self.w // z)) & ~7
        self.sy = max(0, min(self.my - (self.h >> 1) // z, self.h - self.h // z))

    def scale(self, factor):
        self.z = max(1, min(ZOOM_MAX, int(self.z * factor)))
        self.center()

    def follow_mouse(self):
        # WinMsUpdate: only jumps when the mouse touches the view's edge
        dx = (self.mx - self.sx) * self.z
        dy = (self.my - self.sy) * self.z
        if not (EDGE <= dx < self.w - EDGE) or not (EDGE <= dy < self.h - EDGE):
            self.center()

    def windows(self):
        r, p, children, n = c_ulong(), c_ulong(), POINTER(c_ulong)(), c_uint()
        if not x11.XQueryTree(DPY, ROOT, byref(r), byref(p), byref(children), byref(n)):
            return []
        found = children[:n.value]
        if children:
            x11.XFree(children)
        return found  # bottom to top

    def draw_window(self, j):
        a = XWindowAttributes()
        if not x11.XGetWindowAttributes(DPY, j, byref(a)):
            return
        if a.map_state != VIEWABLE or a.class_ == INPUT_ONLY:
            return
        z, b = self.z, a.border_width
        x0, y0 = a.x, a.y
        width, height = a.width + 2 * b, a.height + 2 * b
        # its rectangle on the zoomed screen, clipped by the screen
        dx0, dy0 = max(0, (x0 - self.sx) * z), max(0, (y0 - self.sy) * z)
        dx1 = min(self.w, (x0 + width - self.sx) * z)
        dy1 = min(self.h, (y0 + height - self.sy) * z)
        if dx1 <= dx0 or dy1 <= dy0:
            return
        pix = xc.XCompositeNameWindowPixmap(DPY, j)
        if not pix:
            return
        fmt = xr.XRenderFindVisualFormat(DPY, a.visual)
        pict = xr.XRenderCreatePicture(DPY, pix, fmt, 0, None)
        transform(pict, z)
        # source = (src + i) / z, and we want (dx0 + i) / z + sx - x0
        xr.XRenderComposite(DPY, OP_OVER, pict, 0, self.buffer_pict,
                            dx0 + (self.sx - x0) * z, dy0 + (self.sy - y0) * z, 0, 0,
                            dx0, dy0, dx1 - dx0, dy1 - dy0)
        xr.XRenderFreePicture(DPY, pict)
        x11.XFreePixmap(DPY, pix)

    def update_cursor(self):
        img = xf.XFixesGetCursorImage(DPY)
        if not img:
            return
        c = img.contents
        if c.cursor_serial != self.cursor_serial and self.visual32:
            if self.cursor:
                xr.XRenderFreePicture(DPY, self.cursor[0])
                x11.XFreePixmap(DPY, self.cursor[1])
            w, h = c.width, c.height
            # the pixels come as unsigned long (64 bits here), premultiplied ARGB
            data = (ctypes.c_uint32 * (w * h))(*(p & 0xffffffff for p in c.pixels[:w * h]))
            pix = x11.XCreatePixmap(DPY, ROOT, w, h, 32)
            gc = x11.XCreateGC(DPY, pix, 0, None)
            im = x11.XCreateImage(DPY, self.visual32, 32, 2, 0, data, w, h, 32, 0)
            x11.XPutImage(DPY, pix, gc, im, 0, 0, 0, 0, w, h)
            ctypes.cast(im, POINTER(c_void_p))[2] = None  # data: it's ours, not Xlib's
            x11.XFree(im)
            x11.XFreeGC(DPY, gc)
            pict = xr.XRenderCreatePicture(DPY, pix,
                                           xr.XRenderFindStandardFormat(DPY, PICT_ARGB32), 0, None)
            self.cursor = (pict, pix, w, h, c.xhot, c.yhot)
            self.cursor_serial = c.cursor_serial
        x11.XFree(img)

    def draw_cursor(self):
        if not self.cursor:
            return
        pict, _pix, w, h, hx, hy = self.cursor
        z = self.z
        transform(pict, z)
        x, y = (self.mx - hx - self.sx) * z, (self.my - hy - self.sy) * z
        xr.XRenderComposite(DPY, OP_OVER, pict, 0, self.buffer_pict, 0, 0, 0, 0,
                            x, y, w * z, h * z)

    def frame(self):
        w, h = screen_size()
        if (w, h) != (self.w, self.h):  # the resolution changed
            self.w, self.h = w, h
            x11.XMoveResizeWindow(DPY, self.window, 0, 0, w, h)
            self.make_buffer()
            self.center()
        self.mouse()
        self.follow_mouse()
        black = XRenderColor(0, 0, 0, 0xffff)
        xr.XRenderFillRectangle(DPY, OP_SRC, self.buffer_pict, byref(black), 0, 0, w, h)
        stack = self.windows()
        for j in stack:
            if j != self.window:
                self.draw_window(j)
        self.update_cursor()
        self.draw_cursor()
        xr.XRenderComposite(DPY, OP_SRC, self.buffer_pict, 0, self.window_pict,
                            0, 0, 0, 0, 0, 0, w, h)
        # Menus and notices opened later are born on top: back to the top
        if stack and stack[-1] != self.window:
            x11.XRaiseWindow(DPY, self.window)
        x11.XFlush(DPY)

    def close(self):
        xf.XFixesShowCursor(DPY, ROOT)
        if self.redirected:
            xc.XCompositeUnredirectSubwindows(DPY, ROOT, REDIRECT_AUTOMATIC)
        x11.XDestroyWindow(DPY, self.window)
        x11.XSync(DPY, False)

def main():
    z = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    # kill also goes through the finally. Even without it the cursor would
    # come back: X hides the cursor only while the client that asked is connected.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    zoom = Zoom(z)
    stdin = sys.stdin.fileno()
    reading = not os.isatty(stdin)
    step = 1 / FPS
    try:
        while zoom.z > 1:
            start = time.monotonic()
            zoom.frame()
            left = max(0, step - (time.monotonic() - start))
            if not reading:
                time.sleep(left)
                continue
            ready, _, _ = select.select([stdin], [], [], left)
            if ready:
                data = os.read(stdin, 64)
                if not data:        # shortcuts.py closed it: it's over
                    break
                for ch in data.decode(errors='ignore'):
                    if ch == '+':
                        zoom.scale(2)
                    elif ch == '-':
                        zoom.scale(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        zoom.close()

if __name__ == '__main__':
    main()
