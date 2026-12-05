"""The little Xlib the session uses, through ctypes (python-xlib isn't installed).

Each process opens its own connection (DPY). The error handler replaces Xlib's
default, which ends the process: a refused XGrabKey (BadAccess, another client
already took the key) or a window that vanished halfway brings nothing down.
"""
import ctypes
from ctypes import (c_char, c_char_p, c_int, c_long, c_uint, c_ubyte, c_ulong,
                    c_void_p, POINTER, Structure, Union, byref)

x11 = ctypes.CDLL('libX11.so.6')

def _f(name, res, args):
    fn = getattr(x11, name)
    fn.restype, fn.argtypes = res, args

_f('XOpenDisplay', c_void_p, [c_char_p])
_f('XDefaultRootWindow', c_ulong, [c_void_p])
_f('XConnectionNumber', c_int, [c_void_p])
_f('XInternAtom', c_ulong, [c_void_p, c_char_p, c_int])
_f('XChangeProperty', c_int, [c_void_p, c_ulong, c_ulong, c_ulong, c_int, c_int, c_void_p, c_int])
_f('XGetWindowProperty', c_int, [c_void_p, c_ulong, c_ulong, c_long, c_long, c_int, c_ulong,
                                 POINTER(c_ulong), POINTER(c_int), POINTER(c_ulong),
                                 POINTER(c_ulong), POINTER(c_void_p)])
_f('XFree', c_int, [c_void_p])
_f('XFlush', c_int, [c_void_p])
_f('XSync', c_int, [c_void_p, c_int])
_f('XPending', c_int, [c_void_p])
_f('XNextEvent', c_int, [c_void_p, c_void_p])
_f('XSendEvent', c_int, [c_void_p, c_ulong, c_int, c_long, c_void_p])
_f('XGrabKey', c_int, [c_void_p, c_int, c_uint, c_ulong, c_int, c_int, c_int])
_f('XUngrabKey', c_int, [c_void_p, c_int, c_uint, c_ulong])
_f('XAllowEvents', c_int, [c_void_p, c_int, c_ulong])
_f('XkbGetState', c_int, [c_void_p, c_uint, c_void_p])
_f('XkbLockGroup', c_int, [c_void_p, c_uint, c_uint])
_f('XStringToKeysym', c_ulong, [c_char_p])
_f('XKeysymToKeycode', c_ubyte, [c_void_p, c_ulong])
_f('XKeysymToString', c_char_p, [c_ulong])
_f('XkbKeycodeToKeysym', c_ulong, [c_void_p, c_ubyte, c_int, c_int])
_f('XQueryKeymap', c_int, [c_void_p, c_char * 32])
_f('XGetSelectionOwner', c_ulong, [c_void_p, c_ulong])
_f('XSetSelectionOwner', c_int, [c_void_p, c_ulong, c_ulong, c_ulong])
_f('XCreateSimpleWindow', c_ulong, [c_void_p, c_ulong, c_int, c_int, c_uint, c_uint,
                                    c_uint, c_ulong, c_ulong])

_HANDLER = ctypes.CFUNCTYPE(c_int, c_void_p, c_void_p)(lambda d, e: 0)
x11.XSetErrorHandler.argtypes = [ctypes.CFUNCTYPE(c_int, c_void_p, c_void_p)]
x11.XSetErrorHandler(_HANDLER)

DPY = x11.XOpenDisplay(None)
ROOT = x11.XDefaultRootWindow(DPY)

KEYPRESS, KEYRELEASE, CLIENTMESSAGE = 2, 3, 33
SHIFT, LOCK, CTRL, ALT, NUMLOCK, SUPER = 1, 2, 4, 8, 16, 64

class XKeyEvent(Structure):
    _fields_ = [('type', c_int), ('serial', c_ulong), ('send_event', c_int),
                ('display', c_void_p), ('window', c_ulong), ('root', c_ulong),
                ('subwindow', c_ulong), ('time', c_ulong), ('x', c_int), ('y', c_int),
                ('x_root', c_int), ('y_root', c_int), ('state', c_uint),
                ('keycode', c_uint), ('same_screen', c_int)]

class XClientMessageEvent(Structure):
    _fields_ = [('type', c_int), ('serial', c_ulong), ('send_event', c_int),
                ('display', c_void_p), ('window', c_ulong), ('message_type', c_ulong),
                ('format', c_int), ('data', c_long * 5)]

class XEvent(Union):
    _fields_ = [('type', c_int), ('xkey', XKeyEvent),
                ('xclient', XClientMessageEvent), ('pad', c_long * 24)]

_atoms = {}
def atom(name):
    if name not in _atoms:
        _atoms[name] = x11.XInternAtom(DPY, name.encode(), False)
    return _atoms[name]

def get_property(window, name):
    """32-bit values (windows, atoms, cardinals) of a property."""
    type_, fmt, n, rest = c_ulong(), c_int(), c_ulong(), c_ulong()
    data = c_void_p()
    if x11.XGetWindowProperty(DPY, window, atom(name), 0, 4096, False, 0, byref(type_),
                              byref(fmt), byref(n), byref(rest), byref(data)) != 0 \
            or not data.value:
        return []
    r = list(ctypes.cast(data, POINTER(c_ulong))[:n.value]) if fmt.value == 32 else []
    x11.XFree(data)
    return r

def set_cardinals(window, name, values):
    arr = (c_long * len(values))(*values)
    x11.XChangeProperty(DPY, window, atom(name), atom('CARDINAL'), 32, 0, byref(arr), len(values))
    x11.XFlush(DPY)

def root_message(window, type_, *data):
    """A ClientMessage to the WM, as pagers do (EWMH)."""
    ev = XEvent()
    ev.xclient.type = CLIENTMESSAGE
    ev.xclient.send_event = 1
    ev.xclient.window = window
    ev.xclient.message_type = atom(type_)
    ev.xclient.format = 32
    for i, v in enumerate(data[:5]):
        ev.xclient.data[i] = v
    x11.XSendEvent(DPY, ROOT, False, (1 << 20) | (1 << 19), byref(ev))  # SubstructureRedirect|Notify
    x11.XFlush(DPY)

def active_window():
    v = get_property(ROOT, '_NET_ACTIVE_WINDOW')
    return v[0] if v else 0

def normal_windows():
    """Clients from bottom to top, without the status line, the background and notifications."""
    left_out = {atom('_NET_WM_WINDOW_TYPE_DOCK'), atom('_NET_WM_WINDOW_TYPE_DESKTOP'),
                atom('_NET_WM_WINDOW_TYPE_NOTIFICATION')}
    return [w for w in get_property(ROOT, '_NET_CLIENT_LIST_STACKING')
            if not left_out & set(get_property(w, '_NET_WM_WINDOW_TYPE'))]

def keysym_name(keycode):
    s = x11.XKeysymToString(x11.XkbKeycodeToKeysym(DPY, keycode, 0, 0))
    return s.decode() if s else ''

def keycode(keysym):
    return x11.XKeysymToKeycode(DPY, x11.XStringToKeysym(keysym.encode()))

def grab_key(keysym, mods, synchronous=False):
    """XGrabKey on the root, repeated with NumLock and CapsLock so it works with them on.

    Synchronous, the keyboard freezes on each press until XAllowEvents: that
    gives time to decide whether the key is ours or goes back to the window
    (ReplayKeyboard).
    """
    kc = keycode(keysym)
    if not kc:
        return None
    for extra in (0, NUMLOCK, LOCK, NUMLOCK | LOCK):
        x11.XGrabKey(DPY, kc, mods | extra, ROOT, True, 1, 0 if synchronous else 1)
    x11.XSync(DPY, False)
    return kc

def ungrab_key(kc, mods):
    for extra in (0, NUMLOCK, LOCK, NUMLOCK | LOCK):
        x11.XUngrabKey(DPY, kc, mods | extra, ROOT)
    x11.XSync(DPY, False)

ASYNC_KEYBOARD, REPLAY_KEYBOARD = 3, 5

def release_keyboard(give_back, time_):
    """Closes a synchronous grab: REPLAY hands the key to the focused window."""
    x11.XAllowEvents(DPY, REPLAY_KEYBOARD if give_back else ASYNC_KEYBOARD, time_)
    x11.XFlush(DPY)

def pressed(*keysyms):
    """Whether any of these keys is physically held down now (XQueryKeymap)."""
    keymap = (c_char * 32)()
    x11.XQueryKeymap(DPY, keymap)
    for ks in keysyms:
        kc = keycode(ks)
        if kc and keymap.raw[kc >> 3] & (1 << (kc & 7)):
            return True
    return False

XKB_CORE_KEYBOARD = 0x100   # XkbUseCoreKbd

def keyboard_group():
    """The layout locked now (0 = the first one of setxkbmap -layout)."""
    state = (c_ubyte * 32)()   # XkbStateRec: group, locked_group, ...
    x11.XkbGetState(DPY, XKB_CORE_KEYBOARD, state)
    return state[1]

def lock_group(g):
    x11.XkbLockGroup(DPY, XKB_CORE_KEYBOARD, g)
    x11.XFlush(DPY)
