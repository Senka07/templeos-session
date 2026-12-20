#!/usr/bin/env python3
"""The session scale: how many screen pixels per TempleOS pixel.

The original is 640x480. The scale is the largest whole multiple of that
screen that fits in ours, up to 4x: 1280x1024 and 1920x1080 give 2x,
2560x1440 gives 3x, 3840x2160 gives 4x, 1024x768 gives 1x. Whole because the
font is made of pixels: at 1.5x each glyph pixel would come out a different
size. The scale can also be chosen ("scale" in theme.json, see fonts.py), up
to the size where half of the original screen (320x240) still fits: 3x on a
1280x1024. TEMPLEOS_SCALE (1 to 4) pins a value over everything (test.sh
uses it).

What follows the scale: the text and windows the session draws (text.py),
xfwm4's window frames and menus (one theme per scale, see
xfwm4/make-theme.py), the title font, the cursor and the screen locker. The
terminal and the apps keep their own font size.

The processes that live the whole session (background, shortcuts,
notifications) call follow(): if the resolution changes and the scale with
it, the process restarts itself with exec, with the same arguments and the
same environment.

Run as a program, it prints the scale of the current screen; with --sh, the
variables session.sh uses at login.
"""
import os, signal, subprocess, sys, warnings

MAX = 4

def max_scale(width, height):
    """The largest chosen scale this screen accepts: half of the original screen."""
    return max(1, min(width // 320, height // 240, MAX))

def compute(width, height):
    pinned = os.environ.get('TEMPLEOS_SCALE', '').strip()
    if pinned.isdigit() and int(pinned) >= 1:
        return min(int(pinned), MAX)
    import fonts
    asked = fonts.requested_scale()
    if asked:
        return min(asked, max_scale(width, height))
    return max(1, min(width // 640, height // 480, MAX))

def screen_size():
    """Size of the XScreen, which RandR updates right away (see background.py)."""
    try:
        import gi
        gi.require_version('Gdk', '3.0')
        from gi.repository import Gdk
        screen = Gdk.Screen.get_default()
        if screen is None:
            # Without Gtk imported nobody opened the display yet
            ok = Gdk.init_check([])
            ok = ok[0] if isinstance(ok, tuple) else ok
            screen = Gdk.Screen.get_default() if ok else None
        if screen is None:
            return None
        with warnings.catch_warnings():  # deprecated, but they are the XScreen
            warnings.simplefilter('ignore')
            return screen.get_width(), screen.get_height()
    except (ImportError, ValueError):
        return None

def for_screen():
    t = screen_size()
    return compute(*t) if t else 2

E = for_screen()

def theme_name(e=E):
    """The xfwm4 and GTK theme for this scale. The 2x one keeps the old name."""
    return 'TempleOS' if e == 2 else 'TempleOS-%dx' % e

def cursor_size(e=E):
    return 11 * e   # the original's arrow is 9 pixels plus the outline

def title_font(e=E):
    return 'Temple Std %d' % (6 * e)   # 8 px = 6 pt at 96 DPI

def xsettingsd_conf():
    """Copy of xsettingsd.conf with this scale's cursor size (session.sh starts
    xsettingsd with it; apply_to_wm() rewrites it and sends SIGHUP)."""
    folder = os.environ.get('XDG_RUNTIME_DIR') or '/tmp'
    # one per display: a test session in Xephyr leaves the real session's alone
    screen = ''.join(c for c in os.environ.get('DISPLAY', '') if c.isalnum()) or 'x'
    return os.path.join(folder, 'templeos-xsettingsd-%d-%s.conf' % (os.getuid(), screen))

def write_xsettingsd(e=E):
    template = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config', 'xsettingsd.conf')
    lines = []
    for l in open(template):
        if l.startswith('Gtk/CursorThemeSize'):
            l = 'Gtk/CursorThemeSize %d\n' % cursor_size(e)
        lines.append(l)
    dest = xsettingsd_conf()
    new = ''.join(lines)
    try:
        if open(dest).read() == new:
            return False
    except OSError:
        pass
    open(dest, 'w').write(new)
    return True

def _xfconf(prop, value=None):
    cmd = ['xfconf-query', '-c', 'xfwm4', '-p', prop]
    try:
        if value is None:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
        subprocess.run(cmd + ['-s', value], timeout=5)
    except (OSError, subprocess.TimeoutExpired) as e:
        print('scale: xfconf-query:', e, file=sys.stderr)
    return None

def apply_to_wm(e=E):
    """xfwm4 theme and title font, cursor size. Only what changed."""
    theme = theme_name(e)
    themes = [os.path.join(os.path.expanduser('~/.local/share/themes'), theme),
              os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           'build', 'themes', theme)]
    if not any(os.path.isdir(t) for t in themes):
        print('scale: theme %s is missing (run install.sh again); keeping the 2x one' % theme,
              file=sys.stderr)
        theme = theme_name(2)
    if _xfconf('/general/theme') != theme:
        _xfconf('/general/theme', theme)
    if _xfconf('/general/title_font') != title_font(e):
        _xfconf('/general/title_font', title_font(e))
    try:
        subprocess.run(['xrdb', '-merge'], input='Xcursor.size: %d\n' % cursor_size(e),
                       text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        pass
    if write_xsettingsd(e):
        for p in os.listdir('/proc'):
            if not p.isdigit():
                continue
            try:
                cmd = open('/proc/%s/cmdline' % p, 'rb').read().split(b'\0')
            except OSError:
                continue
            if cmd and os.path.basename(cmd[0]) == b'xsettingsd' and \
                    xsettingsd_conf().encode() in cmd:
                os.kill(int(p), signal.SIGHUP)

CHILDREN = 'TEMPLEOS_CHILDREN'

def _children():
    """PIDs of this process's children, the ones that already ended included."""
    r = []
    for p in os.listdir('/proc'):
        if p.isdigit():
            try:
                stat = open('/proc/%s/stat' % p).read()
            except OSError:
                continue
            if int(stat.rsplit(')', 1)[1].split()[1]) == os.getpid():
                r.append(p)
    return r

def _reap_inherited():
    """Collects the children from before the exec when they end.

    The exec keeps them, but the Popen objects that would wait for them are
    gone, and each one would stay as a zombie until the end of the session.
    Only those PIDs: waiting for any child would take the result from subprocess.
    """
    from gi.repository import GLib
    for pid in os.environ.pop(CHILDREN, '').split():
        try:
            if os.waitpid(int(pid), os.WNOHANG)[0] == 0:   # still running
                GLib.child_watch_add(GLib.PRIORITY_DEFAULT, int(pid), lambda *_: None)
        except (ChildProcessError, ValueError):
            pass   # not ours: the variable came from another process

def restart(arguments=None, before=None, e=None):
    """exec into the same program: a new scale (follow()) or a new palette (palette.follow())."""
    if before:
        before()
    args = arguments() if arguments else sys.argv[1:]
    if e is not None:
        # what the children inherit (apps opened by the shortcuts, for example)
        os.environ['XCURSOR_SIZE'] = str(cursor_size(e))
        os.environ['GTK_THEME'] = theme_name(e)
        # shortcuts.py moves down the windows the bigger frame put under the status line
        os.environ['TEMPLEOS_PREVIOUS_SCALE'] = str(E)
    os.environ[CHILDREN] = ' '.join(_children())
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, [sys.executable, os.path.abspath(sys.argv[0])] + args)

def follow(arguments=None, before=None):
    """Restarts the process (exec) when the screen's scale changes.

    arguments(): the argument list for the new process (default: the same
    ones). before(): what to do before the exec. The X and D-Bus sockets have
    O_CLOEXEC and close by themselves, and with them the key grabs and the
    names on the bus.
    """
    import gi
    gi.require_version('Gdk', '3.0')
    from gi.repository import Gdk, GLib
    _reap_inherited()
    screen = Gdk.Screen.get_default()
    pending = []

    def check():
        pending.clear()
        new = for_screen()
        if new != E:
            print('scale %d -> %d: restarting %s' % (E, new, sys.argv[0]), file=sys.stderr)
            restart(arguments, before, new)
        return False

    def changed(*_):
        if not pending:  # wait for the switch's events to settle
            pending.append(GLib.timeout_add(300, check))
    screen.connect('size-changed', changed)
    screen.connect('monitors-changed', changed)

    # chosen scale (fonts.py apply writes fonts.json)
    import fonts
    seen = []

    def watch_file():
        try:
            m = os.stat(fonts.applied_file()).st_mtime_ns
        except OSError:
            m = None
        if seen and m != seen[0]:
            changed()
        seen[:] = [m]
        return True
    watch_file()
    GLib.timeout_add_seconds(2, watch_file)

if __name__ == '__main__':
    if sys.argv[1:] == ['--sh']:
        # for session.sh: eval "$(python3 scale.py --sh)"
        write_xsettingsd()
        print("TEMPLEOS_E=%d TEMPLEOS_THEME='%s' XCURSOR_SIZE=%d TEMPLEOS_XSETTINGSD='%s'"
              % (E, theme_name(), cursor_size(), xsettingsd_conf()))
    else:
        print(E)
