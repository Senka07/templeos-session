"""Volume and media keys of the TempleOS session.

In an XFCE session the panel's volume plugin (and xfce4-volumed) answers
these keys. Here there's no panel, so shortcuts.py grabs the keys and calls
this. The original has nothing like it: its sound is the PC speaker, with
Ctrl+Alt+M to silence it. The volume notice is a regular notification, drawn
by notifications.py, with the "value" hint turned into a bar of blocks.

Volume through wpctl (PipeWire), on the default device, up to 100%. Play,
pause and skip speak MPRIS (org.mpris.MediaPlayer2.*) with the player that is
playing, or the first one found. Players may be on the session's own D-Bus
or on the user's, depending on who opened them, so the search looks at both.
"""
import os, subprocess, sys
from gi.repository import Gio, GLib

STEP = 5           # % per press; with Shift, 1
SINK, SOURCE = '@DEFAULT_AUDIO_SINK@', '@DEFAULT_AUDIO_SOURCE@'
NOTICE_MS = 1500
_notice = {'id': 0}

def wpctl(*args):
    try:
        return subprocess.run(['wpctl', *args], capture_output=True, text=True,
                              timeout=2).stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        print('media: wpctl', e, file=sys.stderr)
        return ''

def read_volume(target):
    """'Volume: 0.45 [MUTED]' -> (45, True). None if wpctl didn't answer."""
    parts = wpctl('get-volume', target).split()
    if len(parts) < 2:
        return None
    try:
        return round(float(parts[1]) * 100), '[MUTED]' in parts
    except ValueError:
        return None

def notify(summary, value=None):
    hints = {'transient': GLib.Variant('b', True)}
    if value is not None:
        hints['value'] = GLib.Variant('i', value)
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        r = bus.call_sync('org.freedesktop.Notifications', '/org/freedesktop/Notifications',
                          'org.freedesktop.Notifications', 'Notify',
                          GLib.Variant('(susssasa{sv}i)', ('Volume', _notice['id'], '', summary,
                                                           '', [], hints, NOTICE_MS)),
                          GLib.VariantType('(u)'), Gio.DBusCallFlags.NONE, 1000)
        _notice['id'] = r.unpack()[0]
    except GLib.Error as e:
        print('media: notification', e.message, file=sys.stderr)

def show_sink():
    v = read_volume(SINK)
    if v:
        pct, muted = v
        notify('Volume %d%%%s' % (pct, ' (muted)' if muted else ''), pct)

def volume(sign, fine=False):
    step = 1 if fine else STEP
    wpctl('set-mute', SINK, '0')  # touching the volume unmutes, like in XFCE
    wpctl('set-volume', '-l', '1.0', SINK, '%d%%%s' % (step, '+' if sign > 0 else '-'))
    show_sink()

def mute():
    wpctl('set-mute', SINK, 'toggle')
    show_sink()

def mute_mic():
    wpctl('set-mute', SOURCE, 'toggle')
    v = read_volume(SOURCE)
    if v:
        notify('Microphone muted' if v[1] else 'Microphone on %d%%' % v[0])

# ---------------------------------------------------------------- MPRIS
def buses():
    found = []
    try:
        found.append(Gio.bus_get_sync(Gio.BusType.SESSION))
    except GLib.Error:
        pass
    run = os.environ.get('XDG_RUNTIME_DIR')
    session = os.environ.get('DBUS_SESSION_BUS_ADDRESS', '').split(',')[0]
    if run and os.path.exists(os.path.join(run, 'bus')):
        addr = 'unix:path=' + os.path.join(run, 'bus')
        if addr != session:
            try:
                found.append(Gio.DBusConnection.new_for_address_sync(
                    addr, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
                    Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None))
            except GLib.Error:
                pass
    return found

def _call(bus, name, method, params=None, kind=None, interface='org.mpris.MediaPlayer2.Player'):
    return bus.call_sync(name, '/org/mpris/MediaPlayer2', interface, method, params,
                         kind, Gio.DBusCallFlags.NONE, 500)

def player():
    """(bus, name) of the playing player; else the paused one; else the first."""
    found = []
    for bus in buses():
        try:
            names = bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus',
                                  'org.freedesktop.DBus', 'ListNames', None,
                                  GLib.VariantType('(as)'), Gio.DBusCallFlags.NONE,
                                  500).unpack()[0]
        except GLib.Error:
            continue
        for name in sorted(n for n in names if n.startswith('org.mpris.MediaPlayer2.')):
            try:
                st = _call(bus, name, 'Get',
                           GLib.Variant('(ss)', ('org.mpris.MediaPlayer2.Player',
                                                 'PlaybackStatus')),
                           GLib.VariantType('(v)'),
                           'org.freedesktop.DBus.Properties').unpack()[0]
            except GLib.Error:
                continue
            found.append(({'Playing': 0, 'Paused': 1}.get(st, 2), bus, name))
    if not found:
        return None
    found.sort(key=lambda a: a[0])
    return found[0][1:]

def mpris(method):
    p = player()
    if p:
        try:
            _call(*p, method)
        except GLib.Error as e:
            print('media: %s %s' % (method, e.message), file=sys.stderr)
