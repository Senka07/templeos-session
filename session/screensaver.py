#!/usr/bin/env python3
"""The org.freedesktop.ScreenSaver service of the TempleOS session.

The original has neither a screensaver nor a lock: the screen is always on.
This process exists for two reasons from outside TempleOS:

1. Inhibiting. Firefox, Chromium, VLC, OBS and friends ask Inhibit() over
   D-Bus while playing a video. With no one holding that name on the bus the
   request fails silently. Here it becomes XScreenSaverSuspend(): the X
   server stops counting idle time and doesn't blank the monitor (DPMS) while
   there is a request. This only matters with TEMPLEOS_SCREEN_ON=0 or with
   item 2 on.

2. Locking after N idle minutes (TEMPLEOS_LOCK_MIN in session.conf; 0 or
   empty turns it off, which is the default). The X server itself counts
   the time: XSetScreenSaver(N*60) and this process registers as the
   "external screensaver" (XScreenSaverSetAttributes with a 1x1 InputOnly
   window). When the time is up, X maps that invisible window instead of
   blanking the screen and sends a ScreenSaverNotify; here the screensaver
   is turned off right away (XForceScreenSaver Reset) and the locker comes
   in. Counting in the server, and not in a clock of our own, makes the
   XScreenSaverSuspend that SDL games and mpv ask X directly, without going
   through D-Bus, count too.

The locked screen is the _TEMPLEOS_LOCK selection (see lock/lock.c). XFixes
tells when it changes owner, and that becomes the ActiveChanged signal.

The lock and unlock sounds (sounds.py) are played here too, for the same
reason: this process sees every lock, whoever asked for it.

Inhibit requests die with the process that asked: a browser that crashed in
the middle of a video doesn't leave the screen on forever.
"""
import ctypes, os, signal, sys, time
from ctypes import c_int, c_uint, c_ulong, c_void_p, POINTER, Structure, byref
import gi
from gi.repository import Gio, GLib
try:
    gi.require_version('GLibUnix', '2.0')
    from gi.repository import GLibUnix
except (ImportError, ValueError):
    GLibUnix = None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x11, god, screenlock, sounds
from x11 import DPY, ROOT
from text import ROOT as REPO_ROOT

NAME = 'org.freedesktop.ScreenSaver'
# Firefox and xdg-screensaver use /ScreenSaver; Chromium and GLib, the long path
PATHS = ('/org/freedesktop/ScreenSaver', '/ScreenSaver')
INTERFACE = '''<node><interface name="org.freedesktop.ScreenSaver">
  <method name="Inhibit">
    <arg type="s" direction="in"/><arg type="s" direction="in"/>
    <arg type="u" direction="out"/>
  </method>
  <method name="UnInhibit"><arg type="u" direction="in"/></method>
  <method name="Lock"/>
  <method name="SimulateUserActivity"/>
  <method name="GetActive"><arg type="b" direction="out"/></method>
  <method name="SetActive">
    <arg type="b" direction="in"/><arg type="b" direction="out"/>
  </method>
  <method name="GetActiveTime"><arg type="u" direction="out"/></method>
  <method name="GetSessionIdleTime"><arg type="u" direction="out"/></method>
  <signal name="ActiveChanged"><arg type="b"/></signal>
</interface></node>'''

# --- MIT-SCREEN-SAVER (libXss) and XFixes, through ctypes ---------------------
try:
    xss = ctypes.CDLL('libXss.so.1')
except OSError:
    sys.exit('screensaver: no libXss (package libxss), so no inhibiting and no idle lock')
xf = ctypes.CDLL('libXfixes.so.3')  # comes with GTK 3
class XScreenSaverInfo(Structure):
    _fields_ = [('window', c_ulong), ('state', c_int), ('kind', c_int),
                ('til_or_since', c_ulong), ('idle', c_ulong), ('eventMask', c_ulong)]

class XScreenSaverNotifyEvent(Structure):
    _fields_ = [('type', c_int), ('serial', c_ulong), ('send_event', c_int),
                ('display', c_void_p), ('window', c_ulong), ('root', c_ulong),
                ('state', c_int), ('kind', c_int), ('forced', c_int), ('time', c_ulong)]

def _f(lib, name, res, args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = res, args

_f(xss, 'XScreenSaverQueryExtension', c_int, [c_void_p, POINTER(c_int), POINTER(c_int)])
_f(xss, 'XScreenSaverSelectInput', None, [c_void_p, c_ulong, c_ulong])
_f(xss, 'XScreenSaverSetAttributes', None, [c_void_p, c_ulong, c_int, c_int, c_uint, c_uint,
                                            c_uint, c_int, c_uint, c_void_p, c_ulong, c_void_p])
_f(xss, 'XScreenSaverUnsetAttributes', None, [c_void_p, c_ulong])
_f(xss, 'XScreenSaverSuspend', None, [c_void_p, c_int])
_f(xss, 'XScreenSaverQueryInfo', c_int, [c_void_p, c_ulong, POINTER(XScreenSaverInfo)])
_f(xf, 'XFixesQueryExtension', c_int, [c_void_p, POINTER(c_int), POINTER(c_int)])
_f(xf, 'XFixesSelectSelectionInput', None, [c_void_p, c_ulong, c_ulong, c_ulong])
_f(x11.x11, 'XSetScreenSaver', c_int, [c_void_p, c_int, c_int, c_int, c_int])
_f(x11.x11, 'XGetScreenSaver', c_int, [c_void_p, POINTER(c_int), POINTER(c_int),
                                       POINTER(c_int), POINTER(c_int)])
_f(x11.x11, 'XForceScreenSaver', c_int, [c_void_p, c_int])

SCREEN_SAVER_ON = 1
SCREEN_SAVER_RESET = 0
NOTIFY_MASK = 1                     # ScreenSaverNotifyMask
INPUT_ONLY = 2                      # window class
COPY_FROM_PARENT = 0
SELECTION_CHANGED = 1 | 2 | 4       # SetSelectionOwner | WindowDestroy | ClientClose

def environment():
    env = dict(os.environ)
    env.pop('GTK_THEME', None)
    env['TEMPLEOS_ROOT'] = REPO_ROOT
    return env

def seconds():
    """TEMPLEOS_LOCK_MIN in seconds. Takes a fraction: 0.1 gives 6 s, for testing."""
    try:
        return max(0, round(float(os.environ.get('TEMPLEOS_LOCK_MIN') or 0) * 60))
    except ValueError:
        print('screensaver: TEMPLEOS_LOCK_MIN is not a number, lock off',
              file=sys.stderr)
        return 0

class Screensaver:
    def __init__(self):
        self.oracle = god.Oracle()
        self.inhibitors = {}        # cookie -> (sender, app, reason)
        self.next = 1
        self.suspended = False
        self.locked = screenlock.is_locked()
        self.since = time.monotonic() if self.locked else 0
        self.asked_at = 0           # avoids two lockers in a row before the 1st takes the selection
        self.connection = None
        self.registrations = []

        ev, err = c_int(), c_int()
        if not xss.XScreenSaverQueryExtension(DPY, byref(ev), byref(err)):
            sys.exit('screensaver: the X server has no MIT-SCREEN-SAVER')
        self.ev_saver = ev.value
        xf.XFixesQueryExtension(DPY, byref(ev), byref(err))
        self.ev_fixes = ev.value
        xf.XFixesSelectSelectionInput(DPY, ROOT, x11.atom('_TEMPLEOS_LOCK'), SELECTION_CHANGED)

        # keeps what was there before (session.sh may have done "xset s off")
        self.before = [c_int() for _ in range(4)]
        x11.x11.XGetScreenSaver(DPY, *(byref(v) for v in self.before))
        self.secs = seconds()
        if self.secs:
            t, i, blank, expo = (v.value for v in self.before)
            x11.x11.XSetScreenSaver(DPY, self.secs, 0, blank, expo)
            # external screensaver: X maps this window instead of blanking the screen
            xss.XScreenSaverSetAttributes(DPY, ROOT, 0, 0, 1, 1, 0, 0, INPUT_ONLY,
                                          None, 0, None)
            xss.XScreenSaverSelectInput(DPY, ROOT, NOTIFY_MASK)
        x11.x11.XFlush(DPY)
        GLib.io_add_watch(x11.x11.XConnectionNumber(DPY), GLib.IO_IN, self.events)

    def finish(self):
        if self.secs:
            xss.XScreenSaverUnsetAttributes(DPY, ROOT)
            x11.x11.XSetScreenSaver(DPY, *(v.value for v in self.before))
        x11.x11.XSync(DPY, False)   # the Suspend goes away by itself with the connection

    # --- X ---------------------------------------------------------------
    def events(self, *_):
        ev = x11.XEvent()
        while x11.x11.XPending(DPY):
            x11.x11.XNextEvent(DPY, byref(ev))
            if ev.type == self.ev_saver:
                n = ctypes.cast(byref(ev), POINTER(XScreenSaverNotifyEvent)).contents
                if n.state == SCREEN_SAVER_ON:
                    self.idle()
            elif ev.type == self.ev_fixes:
                self.check_lock()
        return True

    def idle(self):
        """X counted TEMPLEOS_LOCK_MIN minutes without keyboard or mouse."""
        x11.x11.XForceScreenSaver(DPY, SCREEN_SAVER_RESET)
        x11.x11.XFlush(DPY)
        # Inhibited shouldn't get here (Suspend). Locked, X keeps counting on
        # the locker's screen: just turn the screensaver off again.
        if self.inhibitors or screenlock.is_locked():
            return
        print('screensaver: %d s idle, locking' % self.secs, file=sys.stderr)
        self.lock()

    def lock(self):
        if screenlock.is_locked() or time.monotonic() - self.asked_at < 5:
            return
        self.asked_at = time.monotonic()
        screenlock.lock(self.oracle, environment())

    def check_lock(self):
        now = screenlock.is_locked()
        if now == self.locked:
            return
        self.locked = now
        self.since = time.monotonic() if now else 0
        # here, and not in screenlock.lock(): it sees every lock (Ctrl+Alt+L,
        # Lock() over D-Bus, idle time) and the unlock, whoever locked
        sounds.play('lock' if now else 'unlock')
        for path in PATHS:
            self.connection.emit_signal(None, path, NAME, 'ActiveChanged',
                                        GLib.Variant('(b)', (now,)))

    def suspend(self):
        want = bool(self.inhibitors)
        if want != self.suspended:
            xss.XScreenSaverSuspend(DPY, want)
            x11.x11.XFlush(DPY)
            self.suspended = want

    def idle_time(self):
        info = XScreenSaverInfo()
        xss.XScreenSaverQueryInfo(DPY, ROOT, byref(info))
        return info.idle // 1000

    # --- D-Bus -----------------------------------------------------------
    def call(self, con, sender, path, iface, method, args, invocation):
        a = args.unpack()
        r = None
        if method == 'Inhibit':
            cookie = self.next
            self.next += 1
            self.inhibitors[cookie] = (sender, a[0], a[1])
            print('screensaver: inhibited by %s (%s): %s' % (a[0], sender, a[1]), file=sys.stderr)
            self.suspend()
            r = GLib.Variant('(u)', (cookie,))
        elif method == 'UnInhibit':
            owner = self.inhibitors.get(a[0])
            if owner and owner[0] == sender:
                del self.inhibitors[a[0]]
                print('screensaver: %s released' % owner[1], file=sys.stderr)
                self.suspend()
        elif method == 'Lock':
            self.lock()
        elif method == 'SimulateUserActivity':
            x11.x11.XForceScreenSaver(DPY, SCREEN_SAVER_RESET)
            x11.x11.XFlush(DPY)
        elif method == 'GetActive':
            r = GLib.Variant('(b)', (self.locked,))
        elif method == 'SetActive':
            # on = lock; turning the locked screen off only with the password
            if a[0]:
                self.lock()
            r = GLib.Variant('(b)', (bool(a[0]),))
        elif method == 'GetActiveTime':
            s = int(time.monotonic() - self.since) if self.locked else 0
            r = GLib.Variant('(u)', (s,))
        elif method == 'GetSessionIdleTime':
            r = GLib.Variant('(u)', (self.idle_time(),))
        invocation.return_value(r)

    def owner_changed(self, con, sender, path, iface, sig, args):
        name, old, new = args.unpack()
        if new or not name.startswith(':'):
            return
        dead = [c for c, (who, *_) in self.inhibitors.items() if who == name]
        for c in dead:
            print('screensaver: %s left without releasing' % self.inhibitors.pop(c)[1], file=sys.stderr)
        if dead:
            self.suspend()

    def on_bus(self, con, name):
        self.connection = con
        info = Gio.DBusNodeInfo.new_for_xml(INTERFACE).interfaces[0]
        for path in PATHS:
            self.registrations.append(con.register_object(path, info, self.call))
        con.signal_subscribe('org.freedesktop.DBus', 'org.freedesktop.DBus',
                             'NameOwnerChanged', '/org/freedesktop/DBus', None,
                             Gio.DBusSignalFlags.NONE, self.owner_changed)

def main():
    s = Screensaver()
    loop = GLib.MainLoop()
    def lost(con, name):
        # an exception in a GLib callback doesn't end the process: leave through the loop
        print('screensaver: another process already has %s' % NAME, file=sys.stderr)
        loop.quit()
    Gio.bus_own_name(Gio.BusType.SESSION, NAME, Gio.BusNameOwnerFlags.NONE,
                     s.on_bus, None, lost)
    add_signal = GLibUnix.signal_add if GLibUnix else GLib.unix_signal_add
    for sig in (signal.SIGTERM, signal.SIGINT):
        add_signal(GLib.PRIORITY_DEFAULT, sig, loop.quit)
    try:
        loop.run()
    finally:
        s.finish()

if __name__ == '__main__':
    main()
