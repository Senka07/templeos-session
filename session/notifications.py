#!/usr/bin/env python3
"""TempleOS session notifications: the org.freedesktop.Notifications service.

Without this, the session's own D-Bus activates xfce4-notifyd, unthemed.
Each notification is a DolDoc document in the top right corner: a frame of
glyphs, the app name as the title, the summary in red and the body in blue,
the action buttons as $BT.

A click anywhere closes it and fires the "default" action, if there is one.
While the screen is locked (the _TEMPLEOS_LOCK selection, see lock/lock.c)
notifications wait in the queue: their text shouldn't show on the screen of
someone who hasn't unlocked it.

It answers on two buses. The session runs on a D-Bus of its own (see
session.sh), and that's where the apps opened from here talk. But systemd
services, timers, cron, ssh and anything else that doesn't descend from the
session use the user bus ($XDG_RUNTIME_DIR/bus); with no owner there, the
notification is lost or activates notifyd unthemed. TEMPLEOS_USER_BUS changes
that address; empty or 0 turns it off.

The "value" hint (0 to 100, what volume and brightness notifications send)
becomes a bar of blocks. A notification that replaces another of the same
size (replaces_id) swaps the text in the same window, without flashing.

Each notification plays a sound on arrival (sounds.py): "critical" for
urgency 2, by default the original's Beep, the PC speaker at Snd(62) for half
a second; "volume-keys" for one with the value hint; "notification" for the rest.
Once per notification: an update of one that was already critical (a
draining battery, for example) doesn't beep again, and neither does a
replaced one, except the volume bar, which ticks at each step. The app can
ask for silence with the suppress-sound hint; TEMPLEOS_BEEP=0 silences the
critical ones.
"""
import html, os, re, sys, textwrap, warnings
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, Gio, GLib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x11, sounds, scale, palette
from doc import Doc, span, button
from text import C, RED, WHITE, LTBLUE, write, to_glyphs

NAME = 'org.freedesktop.Notifications'
PATH = '/org/freedesktop/Notifications'
INTERFACE = '''<node><interface name="org.freedesktop.Notifications">
  <method name="GetCapabilities"><arg type="as" direction="out"/></method>
  <method name="Notify">
    <arg type="s"/><arg type="u"/><arg type="s"/><arg type="s"/><arg type="s"/>
    <arg type="as"/><arg type="a{sv}"/><arg type="i"/>
    <arg type="u" direction="out"/>
  </method>
  <method name="CloseNotification"><arg type="u"/></method>
  <method name="GetServerInformation">
    <arg type="s" direction="out"/><arg type="s" direction="out"/>
    <arg type="s" direction="out"/><arg type="s" direction="out"/>
  </method>
  <signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal>
  <signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal>
</interface></node>'''

COLS = 46
INNER = COLS - 4             # text columns: the frame and one space on each side
MAX_BODY = 6                 # lines
MAX_ON_SCREEN = 5
MAX_QUEUED = 20
DEFAULT_MS = 8000
EXPIRED, DISMISSED, REQUESTED = 1, 2, 3   # NotificationClosed reasons
# single-line frame glyphs (see BORDERS in xfwm4/make-theme.py)
H, V, TL, TR, BL, BR = '\x02', '\x04', '\x06', '\x08', '\x0a', '\x0c'
FULL, EMPTY = '\xdb', '\xb0'   # CP437: full block and light shade

def user_bus_address():
    """The user bus address, if it isn't the session's."""
    addr = os.environ.get('TEMPLEOS_USER_BUS')
    if addr is None:
        run = os.environ.get('XDG_RUNTIME_DIR')
        if not run or not os.path.exists(os.path.join(run, 'bus')):
            return None
        addr = 'unix:path=' + os.path.join(run, 'bus')
    if addr in ('', '0'):
        return None
    # the session's comes with ",guid=...": compare only the path
    if os.environ.get('DBUS_SESSION_BUS_ADDRESS', '').split(',')[0] == addr.split(',')[0]:
        return None
    return addr

def strip_markup(s):
    # We don't announce body-markup, but some apps send it anyway
    return html.unescape(re.sub(r'<[^>]+>', '', s))

def wrap(s, width, most):
    lines = []
    for par in s.split('\n'):
        lines += textwrap.wrap(to_glyphs(par), width) or ['']
    while lines and not lines[-1]:
        lines.pop()
    if len(lines) > most:
        lines = lines[:most]
        lines[-1] = lines[-1][:width - 3] + '...'
    return lines

def screen_size():
    # the XScreen, which RandR updates right away (see the comment in background.py)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        t = Gdk.Screen.get_default()
        return t.get_width(), t.get_height()

def screen_locked():
    return x11.x11.XGetSelectionOwner(x11.DPY, x11.atom('_TEMPLEOS_LOCK')) != 0

class Notice(Doc):
    def __init__(self, center, ident, data):
        super().__init__(data['app'] or 'Notification', COLS, 3, x=0, y=0)
        self.center, self.ident, self.timer = center, ident, None
        # A managed window of notification type: stays above the others
        # without taking focus, without xfwm4's title bar and out of Alt+Tab.
        self.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        self.set_decorated(False)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_resizable(False)
        self.on_click = lambda: center.invoke(self, 'default')
        self.build(data)
        self.set_default_size(COLS * C, self.rows * C)
        self.set_size_request(COLS * C, self.rows * C)

    @staticmethod
    def count_lines(data):
        n = 2 + len(wrap(data['summary'], INNER, 2))
        n += len(wrap(data['body'], INNER, MAX_BODY))
        n += data['value'] is not None
        n += 3 * bool(data['actions'])
        return n

    def build(self, data):
        """Rebuilds the content; also used to swap the text without rebuilding the window."""
        center = self.center
        self.data = data
        critical = data['critical']
        title = ' %s ' % to_glyphs(data['app'] or 'Notification')[:COLS - 10]
        top = [span(TL + H, LTBLUE), span(title, WHITE, bg=RED if critical else LTBLUE),
               span(H * (COLS - 6 - len(title)), LTBLUE),
               span('[X]', LTBLUE, lambda: center.close_notice(self, DISMISSED)), span(TR, LTBLUE)]
        lines = [top]
        for l in wrap(data['summary'], INNER, 2):
            lines.append([span('  ' + l, RED)])
        for l in wrap(data['body'], INNER, MAX_BODY):
            lines.append([span('  ' + l)])
        if data['value'] is not None:
            # "value" hint (volume, brightness...): CP437 full and shaded blocks
            full = round(max(0, min(100, data['value'])) * INNER / 100)
            lines.append([span('  ' + FULL * full),
                          span(EMPTY * (INNER - full), LTBLUE)])
        actions = data['actions'][:3]
        if actions:
            line = [span(' ')]
            for key, label in actions:
                line += [button(to_glyphs(label)[:11],
                                lambda k=key: center.invoke(self, k)), span(' ')]
            lines += [[], line, []]
        lines.append([span(BL + H * (COLS - 2) + BR, LTBLUE)])
        self.content = lines
        self.rows = len(lines)
        self.queue_draw()

    def draw(self, w, cr):
        super().draw(w, cr)
        for row in range(1, self.rows - 1):  # the sides, after the buttons and the text
            write(cr, 0, row, V, LTBLUE, WHITE)
            write(cr, COLS - 1, row, V, LTBLUE, WHITE)
        return True

class Center:
    def __init__(self):
        self.active, self.queue, self.next_id = [], [], 1
        self.connection = None
        self.origin = {}   # ident -> connection it came from (signals go back through it)
        self.node = Gio.DBusNodeInfo.new_for_xml(INTERFACE).interfaces[0]
        screen = Gdk.Screen.get_default()
        screen.connect('size-changed', self.screen_changed)
        screen.connect('monitors-changed', self.screen_changed)
        GLib.timeout_add_seconds(1, self.check_queue)
        # The session starts this before any app. With the session already up,
        # it waits for the name and takes it when the current owner
        # (xfce4-notifyd) leaves.
        Gio.bus_own_name(Gio.BusType.SESSION, NAME, Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT,
                         self.on_bus, None, None)
        self.connect_user()

    # ------------------------------------------------------------ D-Bus
    def on_bus(self, connection, _name):
        self.connection = connection
        connection.register_object(PATH, self.node, self.method_call, None, None)

    def connect_user(self):
        addr = user_bus_address()
        if addr:
            Gio.DBusConnection.new_for_address(
                addr, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
                | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None, self.user_connected)
        return False

    def user_connected(self, _source, result):
        try:
            con = Gio.DBusConnection.new_for_address_finish(result)
        except GLib.Error as e:
            print('notifications: user bus:', e.message, file=sys.stderr)
            GLib.timeout_add_seconds(30, self.connect_user)
            return
        # If the user's dbus-broker restarts, the connection closes: only this
        # side drops (the default for a connection by address is not to end
        # the process) and tries again.
        con.set_exit_on_close(False)
        con.connect('closed', lambda *_: GLib.timeout_add_seconds(5, self.connect_user))
        con.register_object(PATH, self.node, self.method_call, None, None)
        Gio.bus_own_name_on_connection(con, NAME, Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT,
                                       None, None)

    def method_call(self, con, _sender, _path, _iface, method, params, inv):
        try:
            if method == 'Notify':
                inv.return_value(GLib.Variant('(u)', (self.notify(params, con),)))
            elif method == 'CloseNotification':
                self.close(params.unpack()[0])
                inv.return_value(None)
            elif method == 'GetCapabilities':
                inv.return_value(GLib.Variant('(as)', (['body', 'actions'],)))
            elif method == 'GetServerInformation':
                inv.return_value(GLib.Variant('(ssss)', ('templeos-notifications', 'TempleOS',
                                                         '1.0', '1.2')))
            else:
                inv.return_dbus_error('org.freedesktop.DBus.Error.UnknownMethod', method)
        except Exception as e:  # an app sending junk doesn't bring the service down
            print('notifications:', e, file=sys.stderr)
            inv.return_dbus_error('org.freedesktop.DBus.Error.Failed', str(e))

    def emit(self, signal, kind, values):
        ident = values[0]
        if signal == 'NotificationClosed':
            con = self.origin.pop(ident, self.connection)
        else:
            con = self.origin.get(ident, self.connection)
        if con and not con.is_closed():
            con.emit_signal(None, PATH, NAME, signal, GLib.Variant(kind, values))

    def notify(self, params, con):
        # Field by field: unpacking all the hints would copy image-data
        field = lambda i: params.get_child_value(i).unpack()
        replaces = field(1)
        actions_v = field(5)
        hints = params.get_child_value(6)
        urg = hints.lookup_value('urgency', GLib.VariantType('y'))
        critical = urg is not None and urg.get_byte() == 2
        quiet = hints.lookup_value('suppress-sound', GLib.VariantType('b'))
        quiet = quiet is not None and quiet.get_boolean()
        value = hints.lookup_value('value', GLib.VariantType('i'))
        data = dict(
            app=field(0), summary=strip_markup(field(3)), body=strip_markup(field(4)),
            actions=[(k, l) for k, l in zip(actions_v[::2], actions_v[1::2]) if k != 'default'],
            has_default='default' in actions_v[::2], critical=critical, expires=field(7),
            value=value.get_int32() if value is not None else None)
        ident = replaces or self.next_id
        if not replaces:
            self.next_id += 1
        self.origin[ident] = con
        # The sound on arrival, even with the screen locked: it warns without
        # showing the text, which waits in the queue. A burst of them sounds
        # once (sounds.SPACING).
        if not quiet:
            if critical:
                if not self.was_critical(ident):
                    sounds.play('critical')
            elif data['value'] is not None:
                sounds.play('volume-keys')
            elif not replaces:
                sounds.play('notification')
        self.show_or_queue(ident, data)
        return ident

    def was_critical(self, ident):
        """Was the notification this one replaces (replaces_id) already critical?"""
        for a in self.active:
            if a.ident == ident:
                return a.data['critical']
        for i, data in self.queue:
            if i == ident:
                return data['critical']
        return False

    def close(self, ident):
        for a in self.active:
            if a.ident == ident:
                self.close_notice(a, REQUESTED)
                return
        for item in self.queue:
            if item[0] == ident:
                self.queue.remove(item)
                self.emit('NotificationClosed', '(uu)', (ident, REQUESTED))
                return

    # ------------------------------------------------------------ stack
    def show_or_queue(self, ident, data):
        for item in self.queue:
            if item[0] == ident:  # replaces_id of one still in the queue
                self.queue[self.queue.index(item)] = (ident, data)
                return
        for a in self.active:
            if a.ident == ident:
                if Notice.count_lines(data) == a.rows:
                    # Same size: swap the text in the window already on
                    # screen. Rebuilding the window would flash on every
                    # repeat of the volume key.
                    a.build(data)
                    self.arm(a)
                    return
                i = self.active.index(a)
                self.drop(a)
                self.active[i] = self.create(ident, data)
                self.arrange()
                return
        self.queue.append((ident, data))
        while len(self.queue) > MAX_QUEUED:
            old = self.queue.pop(0)
            self.emit('NotificationClosed', '(uu)', (old[0], EXPIRED))
        self.pull()

    def create(self, ident, data):
        a = Notice(self, ident, data)
        a.show_all()
        self.arm(a)
        return a

    def arm(self, a):
        if a.timer:
            GLib.source_remove(a.timer)
            a.timer = None
        expires = a.data['expires']
        if expires < 0:
            expires = 0 if a.data['critical'] else DEFAULT_MS
        if expires:
            a.timer = GLib.timeout_add(expires, self.expired, a)

    def expired(self, a):
        a.timer = None
        self.close_notice(a, EXPIRED)
        return False

    def drop(self, a):
        if a.timer:
            GLib.source_remove(a.timer)
            a.timer = None
        a.destroy()

    def close_notice(self, a, reason):
        if a not in self.active:
            return
        self.active.remove(a)
        self.drop(a)
        self.emit('NotificationClosed', '(uu)', (a.ident, reason))
        self.arrange()
        self.pull()

    def invoke(self, a, key):
        if a not in self.active:
            return
        if key != 'default' or a.data['has_default']:
            self.emit('ActionInvoked', '(us)', (a.ident, key))
        self.close_notice(a, DISMISSED)

    def pull(self):
        if screen_locked():
            return
        _, h = screen_size()
        while self.queue and len(self.active) < MAX_ON_SCREEN:
            used = 2 * C + sum((a.rows + 1) * C for a in self.active)
            ident, data = self.queue[0]
            a = self.create(ident, data)
            if self.active and used + a.rows * C > h:  # wait for room to open up
                self.drop(a)
                break
            self.queue.pop(0)
            self.active.append(a)
        self.arrange()

    def arrange(self):
        w, _ = screen_size()
        y = 2 * C  # right below the status line
        for a in self.active:
            a.move(w - COLS * C - C, y)
            y += (a.rows + 1) * C

    def check_queue(self):
        if self.queue:
            self.pull()
        return True

    def screen_changed(self, *_):
        GLib.timeout_add(300, lambda: self.arrange() or False)

if __name__ == '__main__':
    Center()
    scale.follow()     # notifications on screen vanish; queued ones too (rare: a scale change)
    palette.follow()   # likewise with a new palette
    Gtk.main()
