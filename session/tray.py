"""System tray in the status line at the top (drawn by background.py).

TempleOS has no tray: it's one program at a time, nothing running hidden.
But here Steam, Discord, OBS and a network applet run, and without a tray
they have no icon, or vanish for good when their window closes. Two
protocols live side by side:

StatusNotifierItem (SNI), the current one. The session is D-Bus's
org.kde.StatusNotifierWatcher (the "registry" where apps register their
icon) and also the host that shows them. The app sends the icon as data
(IconPixmap) or a name (IconName), and that's why it can be drawn like the
rest of the session: 16x16 pixels, each taken to the closest of the
palette's 16 colors, no halftones; whatever is more transparent than opaque
becomes the status line's blue. The menu (com.canonical.dbusmenu) becomes a
DolDoc document: one item per line, a submenu opens in place with "<<" to go
back. The left button calls Activate (or the menu, if the app only has a
menu), the middle one SecondaryActivate, the right one the menu; the wheel
sends Scroll. An item in NeedsAttention blinks like the original's Blink();
Passive ones disappear.

XEMBED (_NET_SYSTEM_TRAY_S0), the old one, from Wine and GtkStatusIcon: the
app sends an X window that the tray adopts (Gtk.Socket). The app draws it
itself, so those keep their own colors.

It answers on the session's D-Bus and on the user's (apps opened from outside
the session talk on that one), like notifications.py. TEMPLEOS_TRAY=0 turns
everything off; TEMPLEOS_TRAY_COLORS=0 leaves the SNI icons in their own colors.
"""
import ctypes, os, sys, time
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import Gtk, Gdk, GdkPixbuf, Gio, GLib
import cairo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x11
from text import C, PALETTE, BLUE, LTBLUE, LTGRAY, RED, WHITE, rgb, write, to_glyphs

ENABLED = os.environ.get('TEMPLEOS_TRAY', '1') != '0'
QUANTIZE = os.environ.get('TEMPLEOS_TRAY_COLORS', '1') != '0'
SIDE = C   # one icon per status line cell (16 px)

WATCHER = 'org.kde.StatusNotifierWatcher'
WATCHER_PATH = '/StatusNotifierWatcher'
ITEM = 'org.kde.StatusNotifierItem'
WATCHER_XML = '''<node><interface name="org.kde.StatusNotifierWatcher">
  <method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
  <method name="RegisterStatusNotifierHost"><arg type="s" direction="in"/></method>
  <property name="RegisteredStatusNotifierItems" type="as" access="read"/>
  <property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
  <property name="ProtocolVersion" type="i" access="read"/>
  <signal name="StatusNotifierItemRegistered"><arg type="s"/></signal>
  <signal name="StatusNotifierItemUnregistered"><arg type="s"/></signal>
  <signal name="StatusNotifierHostRegistered"/>
  <signal name="StatusNotifierHostUnregistered"/>
</interface></node>'''

# ---------------------------------------------------------------- icons
_COLORS = [tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) for h in PALETTE]

def _closest(r, g, b):
    # The background blue is left out: a blue pixel would vanish on the status line.
    best, dist = 0, None
    for i, (cr, cg, cb) in enumerate(_COLORS):
        if i == BLUE:
            continue
        # rough weights of the eye's sensitivity (green weighs more)
        d = 3 * (r - cr) ** 2 + 4 * (g - cg) ** 2 + 2 * (b - cb) ** 2
        if dist is None or d < dist:
            best, dist = i, d
    return _COLORS[best]

def surface(pb):
    """Any pixbuf -> SIDExSIDE cairo surface, in the palette if QUANTIZE."""
    if pb.get_width() != SIDE or pb.get_height() != SIDE:
        pb = pb.scale_simple(SIDE, SIDE, GdkPixbuf.InterpType.HYPER)
    if not pb.get_has_alpha():
        pb = pb.add_alpha(False, 0, 0, 0)
    px, rowstride = pb.get_pixels(), pb.get_rowstride()
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, SIDE, SIDE)
    buf, stride = s.get_data(), s.get_stride()
    for y in range(SIDE):
        for x in range(SIDE):
            o = y * rowstride + x * 4
            r, g, b, a = px[o:o + 4]
            d = y * stride + x * 4
            if QUANTIZE:
                if a < 128:
                    continue  # stays transparent: the line's blue shows
                r, g, b = _closest(r, g, b)
                a = 255
            else:  # cairo's ARGB32 is premultiplied
                r, g, b = r * a // 255, g * a // 255, b * a // 255
            buf[d:d + 4] = bytes((b, g, r, a))
    s.mark_dirty()
    return s

def from_pixmap(pixmaps):
    """IconPixmap a(iiay), ARGB32 in network order: the smallest that is >= SIDE."""
    pixmaps = [(w, h, bytes(d)) for w, h, d in pixmaps if w > 0 and h > 0 and len(d) >= w * h * 4]
    if not pixmaps:
        return None
    pixmaps.sort(key=lambda t: (t[0] < SIDE, abs(t[0] - SIDE)))
    w, h, d = pixmaps[0]
    rgba = bytearray(w * h * 4)
    rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = d[1::4], d[2::4], d[3::4], d[0::4]
    return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(rgba)),
                                           GdkPixbuf.Colorspace.RGB, True, 8, w, h, w * 4)

_theme_paths = set()
def from_name(name, theme_path=''):
    if not name:
        return None
    try:
        if os.path.isabs(name):
            return GdkPixbuf.Pixbuf.new_from_file_at_size(name, SIDE, SIDE)
        theme = Gtk.IconTheme.get_default()
        if theme_path and theme_path not in _theme_paths:
            _theme_paths.add(theme_path)
            theme.append_search_path(theme_path)
        return theme.load_icon(name, SIDE, Gtk.IconLookupFlags.FORCE_SIZE)
    except GLib.Error:
        return None

def strip_mnemonic(s):
    # "_Quit" -> "Quit", "__" -> "_"
    return s.replace('__', '\0').replace('_', '').replace('\0', '_')

# ---------------------------------------------------------------- SNI item
class Item:
    def __init__(self, tray, con, service, path):
        self.tray, self.con, self.service, self.path = tray, con, service, path
        self.key = service + path
        self.props, self.icon, self.attention = {}, None, None
        self.reload_ = None
        self.subscription = con.signal_subscribe(service, ITEM, None, path, None,
                                                 Gio.DBusSignalFlags.NONE, self.signal)
        self.watch = Gio.bus_watch_name_on_connection(
            con, service, Gio.BusNameWatcherFlags.NONE, None,
            lambda *_: tray.remove(self))
        self.load()

    def release(self):
        self.con.signal_unsubscribe(self.subscription)
        Gio.bus_unwatch_name(self.watch)

    def signal(self, *_):
        # NewIcon, NewStatus...: reread everything, once per burst
        if not self.reload_:
            self.reload_ = GLib.timeout_add(100, self.load)

    def load(self):
        self.reload_ = None
        self.con.call(self.service, self.path, 'org.freedesktop.DBus.Properties', 'GetAll',
                      GLib.Variant('(s)', (ITEM,)), GLib.VariantType('(a{sv})'),
                      Gio.DBusCallFlags.NONE, 2000, None, self.loaded)
        return False

    def loaded(self, con, res):
        try:
            self.props = con.call_finish(res).unpack()[0]
        except GLib.Error as e:
            print('tray: %s: %s' % (self.key, e.message), file=sys.stderr)
            return
        p = self.props
        theme = p.get('IconThemePath', '')
        self.icon = self._icon(p.get('IconPixmap'), p.get('IconName'), theme)
        self.attention = self._icon(p.get('AttentionIconPixmap'), p.get('AttentionIconName'), theme)
        self.tray.changed()

    def _icon(self, pixmap, name, theme):
        pb = (pixmap and from_pixmap(pixmap)) or from_name(name, theme)
        return surface(pb) if pb else None

    def is_visible(self):
        return self.props.get('Status', 'Active') != 'Passive' and (self.icon or self.attention)

    def drawing(self):
        if self.props.get('Status') == 'NeedsAttention':
            # Blink() from Kernel/KMisc.HC: toggles at 2.5 Hz
            if int(time.monotonic() * 5) & 1:
                return self.attention or None
            return self.icon or self.attention
        return self.icon

    def title(self):
        tip = self.props.get('ToolTip')
        if tip and len(tip) >= 3 and tip[2]:
            return tip[2]
        return self.props.get('Title') or self.props.get('Id') or ''

    def call(self, method, params, on_fail=None):
        def done(con, res):
            try:
                con.call_finish(res)
            except GLib.Error as e:
                if on_fail:
                    on_fail()
                else:
                    print('tray: %s %s: %s' % (self.key, method, e.message), file=sys.stderr)
        self.con.call(self.service, self.path, ITEM, method, params, None,
                      Gio.DBusCallFlags.NONE, 2000, None, done)

    def click(self, button, x, y):
        has_menu = bool(self.props.get('Menu'))
        if button == 1:
            if self.props.get('ItemIsMenu') and has_menu:
                self.menu(x, y)
            else:  # whoever doesn't implement Activate (ayatana, for example) shows the menu
                self.call('Activate', GLib.Variant('(ii)', (x, y)),
                          (lambda: self.menu(x, y)) if has_menu else None)
        elif button == 2:
            self.call('SecondaryActivate', GLib.Variant('(ii)', (x, y)))
        elif button == 3:
            if has_menu:
                self.menu(x, y)
            else:
                self.call('ContextMenu', GLib.Variant('(ii)', (x, y)))

    def scroll(self, delta, orientation='vertical'):
        self.call('Scroll', GLib.Variant('(is)', (delta, orientation)))

    def menu(self, x, y):
        Menu(self.con, self.service, self.props['Menu'], x, y)

# ---------------------------------------------------------------- DolDoc menu
H, V, TL, TR, BL, BR = '\x02', '\x04', '\x06', '\x08', '\x0a', '\x0c'
MAX_TEXT = 40   # columns; Steam puts the names of recent games in its menu

def node_of(v):
    """(id, props, children) from GetLayout, with the children already unpacked."""
    ident, props, children = v
    return ident, props, [node_of(c) for c in children]

class Menu(Gtk.Window):
    """Menu of a tray item: a framed document, one item per line."""
    open_ = None

    def __init__(self, con, service, path, x, y):
        super().__init__(type=Gtk.WindowType.POPUP)
        if Menu.open_:
            Menu.open_.destroy()
        Menu.open_ = self
        self.con, self.service, self.path = con, service, path
        self.anchor = (x, y)
        self.stack, self.lines, self.hover = [], [], -1
        self.set_type_hint(Gdk.WindowTypeHint.POPUP_MENU)
        self.set_app_paintable(True)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK |
                        Gdk.EventMask.KEY_PRESS_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect('draw', self.draw)
        self.connect('button-press-event', self.click)
        self.connect('motion-notify-event', self.pointer_moved)
        self.connect('leave-notify-event', lambda *_: self.mark(-1))
        self.connect('key-press-event', self.key)
        self.connect('map-event', self.grab)
        self.connect('destroy', self.closed)
        self.open(0)

    def call(self, method, params, kind=None):
        return self.con.call_sync(self.service, self.path, 'com.canonical.dbusmenu', method,
                                  params, kind, Gio.DBusCallFlags.NONE, 1000, None)

    def open(self, parent):
        """Shows the children of node `parent` (0 is the root)."""
        try:
            # Electron and others only build the menu when they hear AboutToShow
            self.call('AboutToShow', GLib.Variant('(i)', (parent,)))
        except GLib.Error:
            pass
        try:
            _, layout = self.call('GetLayout', GLib.Variant('(iias)', (parent, 1, [])),
                                  GLib.VariantType('(u(ia{sv}av))')).unpack()
        except GLib.Error as e:
            print('tray: menu: %s' % e.message, file=sys.stderr)
            self.destroy()
            return
        _, _, children = node_of(layout)
        self.current_node = parent
        lines = []
        if self.stack:
            lines.append(dict(t='<<', id=None, enabled=True, back=True))
        for ident, p, _ in children:
            if not p.get('visible', True):
                continue
            if p.get('type') == 'separator':
                lines.append(dict(t=None))
                continue
            t = to_glyphs(strip_mnemonic(p.get('label', '')))
            if len(t) > MAX_TEXT:
                t = t[:MAX_TEXT - 3] + '...'
            toggle = p.get('toggle-type', '')
            on = p.get('toggle-state', 0) == 1
            if toggle == 'checkmark':
                t = ('[X] ' if on else '[ ] ') + t
            elif toggle == 'radio':
                t = ('(*) ' if on else '( ) ') + t
            sub = p.get('children-display') == 'submenu'
            lines.append(dict(t=t + (' >>' if sub else ''), id=ident,
                              enabled=p.get('enabled', True), sub=sub))
        if not lines:
            lines.append(dict(t='(empty)', id=None, enabled=False))
        self.lines, self.hover = lines, -1
        self.cols = max(len(l['t'] or '') for l in lines) + 4
        self.cols = max(self.cols, 12)
        self.position()
        self.queue_draw()

    def position(self):
        w, h = self.cols * C, (len(self.lines) + 2) * C
        screen = self.get_screen()
        x = min(self.anchor[0], screen.get_width() - w)
        y = self.anchor[1]
        if y + h > screen.get_height():
            y = max(0, screen.get_height() - h)
        self.set_size_request(w, h)
        self.resize(w, h)
        self.move(max(0, x), y)
        self.show()

    def grab(self, *_):
        # Pointer and keyboard grab: a click outside closes, the arrows move.
        # owner_events false: every event comes to the menu, even a click on
        # another window of this process (the background), which would
        # otherwise go to it.
        seat = Gdk.Display.get_default().get_default_seat()
        seat.grab(self.get_window(), Gdk.SeatCapabilities.ALL, False, None, None, None)

    def closed(self, *_):
        Gdk.Display.get_default().get_default_seat().ungrab()
        if Menu.open_ is self:
            Menu.open_ = None

    def draw(self, _w, cr):
        cr.set_source_rgb(*rgb(WHITE)); cr.paint()
        n = len(self.lines)
        write(cr, 0, 0, TL + H * (self.cols - 2) + TR, LTBLUE, WHITE)
        for i, l in enumerate(self.lines):
            row = i + 1
            write(cr, 0, row, V, LTBLUE, WHITE)
            write(cr, self.cols - 1, row, V, LTBLUE, WHITE)
            if l['t'] is None:
                write(cr, 1, row, H * (self.cols - 2), LTBLUE, WHITE)
                continue
            t = (' ' + l['t']).ljust(self.cols - 2)
            if i == self.hover and l['enabled']:
                write(cr, 1, row, t, WHITE, BLUE)
            else:
                color = (RED if l.get('back') else BLUE) if l['enabled'] else LTGRAY
                write(cr, 1, row, t, color, WHITE)
        write(cr, 0, n + 1, BL + H * (self.cols - 2) + BR, LTBLUE, WHITE)
        return True

    def line_at(self, ev):
        row = int(ev.y // C) - 1
        if 0 <= ev.x < self.cols * C and 0 <= row < len(self.lines):
            return row
        return -1

    def mark(self, i):
        if i != self.hover:
            self.hover = i
            self.queue_draw()

    def pointer_moved(self, _w, ev):
        self.mark(self.line_at(ev))

    def click(self, _w, ev):
        i = self.line_at(ev)
        if i < 0:   # outside the menu (the grab sends it here)
            self.destroy()
        else:
            self.choose(i, ev.time)
        return True

    def choose(self, i, time_=0):
        l = self.lines[i]
        if l['t'] is None or not l['enabled']:
            return
        if l.get('back'):
            self.open(self.stack.pop())
        elif l.get('sub'):
            self.stack.append(self.current_node)
            self.open(l['id'])
        else:
            try:
                self.call('Event', GLib.Variant('(isvu)', (l['id'], 'clicked',
                                                          GLib.Variant('i', 0), time_)))
            except GLib.Error as e:
                print('tray: menu: %s' % e.message, file=sys.stderr)
            self.destroy()

    def key(self, _w, ev):
        k = ev.keyval
        valid = [i for i, l in enumerate(self.lines) if l['t'] is not None and l['enabled']]
        if k == Gdk.KEY_Escape:
            if self.stack:
                self.open(self.stack.pop())
            else:
                self.destroy()
        elif k in (Gdk.KEY_Down, Gdk.KEY_Up) and valid:
            if self.hover not in valid:
                self.mark(valid[0] if k == Gdk.KEY_Down else valid[-1])
            else:
                j = valid.index(self.hover) + (1 if k == Gdk.KEY_Down else -1)
                self.mark(valid[j % len(valid)])
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space) and self.hover >= 0:
            self.choose(self.hover, ev.time)
        return True

# ---------------------------------------------------------------- watcher
class Tray:
    def __init__(self, on_change, container):
        """on_change(): redraw the line; container: the Gtk.Fixed for XEMBED icons."""
        self.on_change, self.container = on_change, container
        self.items, self.xembed = [], []   # Item; (xid, Gtk.Socket)
        self.connections = []
        self.node = Gio.DBusNodeInfo.new_for_xml(WATCHER_XML).interfaces[0]
        if not ENABLED:
            return
        try:
            self.connect(Gio.bus_get_sync(Gio.BusType.SESSION))
        except GLib.Error as e:
            print('tray: no session D-Bus:', e.message, file=sys.stderr)
        addr = self.user_bus_address()
        if addr:
            Gio.DBusConnection.new_for_address(
                addr, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
                Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None, self.user_connected)
        self.start_xembed()

    @staticmethod
    def user_bus_address():
        """As in notifications.py: TEMPLEOS_USER_BUS changes the address, 0 turns it off."""
        addr = os.environ.get('TEMPLEOS_USER_BUS')
        if addr is None:
            run = os.environ.get('XDG_RUNTIME_DIR')
            if not run or not os.path.exists(os.path.join(run, 'bus')):
                return None
            addr = 'unix:path=' + os.path.join(run, 'bus')
        if addr in ('', '0'):
            return None
        if os.environ.get('DBUS_SESSION_BUS_ADDRESS', '').split(',')[0] == addr.split(',')[0]:
            return None
        return addr

    def user_connected(self, _source, res):
        try:
            self.connect(Gio.DBusConnection.new_for_address_finish(res))
        except GLib.Error as e:
            print('tray: no user D-Bus:', e.message, file=sys.stderr)

    def connect(self, con):
        self.connections.append(con)
        con.register_object(WATCHER_PATH, self.node, self.method_call, self.get_prop, None)
        Gio.bus_own_name_on_connection(con, WATCHER, Gio.BusNameOwnerFlags.NONE,
                                       lambda c, n: self.emit(c, 'StatusNotifierHostRegistered', None),
                                       lambda c, n: print('tray: %s already has an owner' % WATCHER,
                                                          file=sys.stderr))
        Gio.bus_own_name_on_connection(con, 'org.kde.StatusNotifierHost-%d' % os.getpid(),
                                       Gio.BusNameOwnerFlags.NONE, None, None)

    def emit(self, con, signal, value):
        if con and not con.is_closed():
            con.emit_signal(None, WATCHER_PATH, WATCHER, signal, value)

    def method_call(self, con, sender, _path, _iface, method, params, inv):
        if method == 'RegisterStatusNotifierItem':
            arg = params.unpack()[0]
            # Some send the bus name (default path), others only the object
            # path (ayatana, Electron): then the service is whoever called.
            if arg.startswith('/'):
                service, path = sender, arg
            else:
                service, path = arg, '/StatusNotifierItem'
            if not any(i.con is con and i.key == service + path for i in self.items):
                item = Item(self, con, service, path)
                self.items.append(item)
                self.emit(con, 'StatusNotifierItemRegistered', GLib.Variant('(s)', (item.key,)))
            inv.return_value(None)
        elif method == 'RegisterStatusNotifierHost':
            inv.return_value(None)
        else:
            inv.return_dbus_error('org.freedesktop.DBus.Error.UnknownMethod', method)

    def get_prop(self, con, _sender, _path, _iface, name):
        if name == 'RegisteredStatusNotifierItems':
            return GLib.Variant('as', [i.key for i in self.items if i.con is con])
        if name == 'IsStatusNotifierHostRegistered':
            return GLib.Variant('b', True)
        if name == 'ProtocolVersion':
            return GLib.Variant('i', 0)
        return None

    def remove(self, item):
        if item in self.items:
            self.items.remove(item)
            item.release()
            self.emit(item.con, 'StatusNotifierItemUnregistered', GLib.Variant('(s)', (item.key,)))
            self.changed()

    def changed(self):
        self.on_change()

    # ------------------------------------------------------------ XEMBED
    def start_xembed(self):
        """The old tray's manager: owner of the _NET_SYSTEM_TRAY_S0 selection."""
        dpy = x11.DPY
        self.manager = x11.x11.XCreateSimpleWindow(dpy, x11.ROOT, -1, -1, 1, 1, 0, 0, 0)
        x11.set_cardinals(self.manager, '_NET_SYSTEM_TRAY_ORIENTATION', [0])
        sel = x11.atom('_NET_SYSTEM_TRAY_S0')
        x11.x11.XSetSelectionOwner(dpy, sel, self.manager, 0)
        if x11.x11.XGetSelectionOwner(dpy, sel) != self.manager:
            print('tray: another XEMBED tray is already running', file=sys.stderr)
            return
        # MANAGER on the root: whoever was waiting for a tray docks now
        ev = x11.XEvent()
        ev.xclient.type = x11.CLIENTMESSAGE
        ev.xclient.send_event = 1
        ev.xclient.window = x11.ROOT
        ev.xclient.message_type = x11.atom('MANAGER')
        ev.xclient.format = 32
        ev.xclient.data[0], ev.xclient.data[1], ev.xclient.data[2] = 0, sel, self.manager
        x11.x11.XSendEvent(dpy, x11.ROOT, False, 1 << 17, ctypes.byref(ev))  # StructureNotify
        x11.x11.XFlush(dpy)
        GLib.io_add_watch(x11.x11.XConnectionNumber(dpy), GLib.IO_IN, self.x_events)

    def x_events(self, *_):
        """Reads the X queue. Called by the fd and also on every status line
        frame: Xlib may have pulled events into the queue in the middle of
        another call."""
        ev = x11.XEvent()
        while x11.x11.XPending(x11.DPY):
            x11.x11.XNextEvent(x11.DPY, ctypes.byref(ev))
            c = ev.xclient
            if (ev.type == x11.CLIENTMESSAGE and c.window == getattr(self, 'manager', 0)
                    and c.message_type == x11.atom('_NET_SYSTEM_TRAY_OPCODE')
                    and c.data[1] == 0):   # SYSTEM_TRAY_REQUEST_DOCK
                self.adopt(c.data[2] & 0xFFFFFFFF)
        return True

    def adopt(self, xid):
        if any(x == xid for x, _ in self.xembed):
            return
        s = Gtk.Socket()
        s.set_size_request(SIDE, SIDE)
        s.connect('realize', lambda w: w.get_window().set_background_rgba(Gdk.RGBA(*rgb(BLUE), 1)))
        s.connect('plug-removed', self.left)
        self.container.put(s, 0, 0)
        s.show()
        s.add_id(xid)
        self.xembed.append((xid, s))
        self.changed()

    def left(self, s):
        self.xembed = [(x, o) for x, o in self.xembed if o is not s]
        self.changed()
        return False   # the Gtk.Socket destroys itself

    # ------------------------------------------------------------ for the status line
    def visible(self):
        """Items in line order: visible SNI ones, then the XEMBED ones."""
        return [i for i in self.items if i.is_visible()] + [s for _, s in self.xembed]
