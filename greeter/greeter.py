#!/usr/bin/env python3
"""The TempleOS login screen: a LightDM greeter.

TempleOS boots straight into its shell, with no user and no password. This
screen is made of what the session already has: the blue background, the
status line, a window with the double-line frame of a focused window, and a
Bible passage picked by the oracle, the same as the lock screen
(lock/lock.c), so locking and logging in look alike.

It runs as the lightdm user, which can't read your home folder. What it
borrows from the session (palette, wallpaper, keyboard layout, scale) the
session copies to /var/lib/templeos-greeter (session/greeter_share.py); the
code is a copy in /usr/share/templeos-greeter (greeter/install.sh). Without
that folder it uses the VGA palette and plain blue.

Keys: Tab or Up/Down move between User, Password, Session and the power
links; Left/Right change the user or the session; Enter logs in (or runs the
focused link). Alt+Shift switches the keyboard layout, as in the session.
Shut Down and Restart ask for a second Enter.

greeter.py --preview runs it without LightDM, in any X (Xephyr): the
password is "temple", and logging in only prints the session.
"""
import ctypes, os, re, sys, textwrap, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SHARED = os.environ.get('TEMPLEOS_GREETER_DIR') or '/var/lib/templeos-greeter'
# palette.py, fonts.py and wallpaper.py read the configuration folder: here, the shared one
os.environ['TEMPLEOS_CFG'] = SHARED
sys.path.insert(0, os.path.join(ROOT, 'session'))

PREVIEW = '--preview' in sys.argv

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, GLib
import cairo

import text, god, palette, wallpaper, scale
from text import C, E, BLUE, RED, WHITE, LTBLUE, PURPLE, YELLOW, write, to_glyphs

# double-line frame glyphs (focused window; see BORDERS in xfwm4/make-theme.py)
H2, V2, TL2, TR2, BL2, BR2 = '\x03', '\x05', '\x07', '\x09', '\x0b', '\x0d'
BLOCK = chr(0x2588)    # full block, CP437 0xDB once to_glyphs maps it: the text cursor
DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
STATE = os.path.join(os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache'),
                     'templeos-greeter')
CONFIRM_S = 5          # Shut Down / Restart: the second Enter must come within this

# ---------------------------------------------------------------- outside world
class Keyboard:
    """Layout group and Caps Lock, straight from XKB (what the lock screen shows)."""
    class State(ctypes.Structure):
        _fields_ = [('group', ctypes.c_ubyte), ('locked_group', ctypes.c_ubyte),
                    ('base_group', ctypes.c_ushort), ('latched_group', ctypes.c_ushort),
                    ('mods', ctypes.c_ubyte), ('base_mods', ctypes.c_ubyte),
                    ('latched_mods', ctypes.c_ubyte), ('locked_mods', ctypes.c_ubyte),
                    ('compat_state', ctypes.c_ubyte), ('grab_mods', ctypes.c_ubyte),
                    ('compat_grab_mods', ctypes.c_ubyte), ('lookup_mods', ctypes.c_ubyte),
                    ('compat_lookup_mods', ctypes.c_ubyte), ('ptr_buttons', ctypes.c_ushort)]

    def __init__(self):
        self.layouts = ['us']
        conf = read_conf(os.path.join(SHARED, 'keyboard'))
        if conf.get('XKB_LAYOUT'):
            self.layouts = conf['XKB_LAYOUT'].split(',')
            cmd = ['setxkbmap', '-layout', conf['XKB_LAYOUT'], '-option', '']
            if conf.get('XKB_MODEL'):
                cmd[1:1] = ['-model', conf['XKB_MODEL']]
            if conf.get('XKB_OPTIONS'):
                cmd += ['-option', conf['XKB_OPTIONS']]
            try:
                import subprocess
                subprocess.run(cmd, timeout=5)
            except (OSError, subprocess.SubprocessError) as e:
                print('greeter: setxkbmap:', e, file=sys.stderr)
        try:
            self.x = ctypes.cdll.LoadLibrary('libX11.so.6')
            self.x.XOpenDisplay.restype = ctypes.c_void_p
            self.dpy = ctypes.c_void_p(self.x.XOpenDisplay(None))
        except OSError:
            self.dpy = None

    def state(self):
        """(layout name, caps lock on)."""
        st = self.State()
        if not self.dpy or self.x.XkbGetState(self.dpy, 0x100, ctypes.byref(st)) != 0:
            return self.layouts[0], False
        g = st.group
        return (self.layouts[g] if g < len(self.layouts) else '?'), bool(st.locked_mods & 2)

def read_conf(path):
    """KEY=value lines (the shared copy of session.conf's keyboard)."""
    r = {}
    try:
        for line in open(path):
            k, sep, v = line.strip().partition('=')
            if sep and not k.startswith('#'):
                r[k] = v.strip().strip('"\'')
    except OSError:
        pass
    return r

def remember(name, value):
    try:
        os.makedirs(STATE, exist_ok=True)
        with open(os.path.join(STATE, name), 'w') as f:
            f.write(value + '\n')
    except OSError:
        pass

def recall(name):
    try:
        return open(os.path.join(STATE, name)).read().strip()
    except OSError:
        return ''

class FakeGreeter:
    """LightDM.Greeter's part this file uses, for --preview."""
    def __init__(self):
        self.handlers, self.user, self.authenticated = {}, None, False

    def connect(self, sig, f):
        self.handlers[sig] = f

    def connect_to_daemon_sync(self):
        return True

    def get_hide_users_hint(self):
        return False

    def get_select_user_hint(self):
        return None

    def authenticate(self, user):
        self.user, self.authenticated = user, False
        GLib.timeout_add(50, lambda: self.handlers['show-prompt'](self, 'Password: ', 1) and False)

    def respond(self, answer):
        self.authenticated = answer == 'temple'
        GLib.timeout_add(600, lambda: self.handlers['authentication-complete'](self) and False)

    def get_is_authenticated(self):
        return self.authenticated

    def get_in_authentication(self):
        return self.user is not None

    def cancel_authentication(self):
        self.user = None

    def start_session_sync(self, session):
        print('preview: would start', session, 'for', self.user, flush=True)
        Gtk.main_quit()
        return True

class Power:
    """LightDM's power calls, or prints in the preview."""
    def __init__(self, lightdm):
        self.l = lightdm

    def can(self, what):
        return True if self.l is None else getattr(self.l, 'get_can_' + what)()

    def do(self, what):
        if self.l is None:
            print('preview:', what, flush=True)
            return
        try:
            getattr(self.l, what)()
        except GLib.Error as e:
            print('greeter:', what, e.message, file=sys.stderr)

# ---------------------------------------------------------------- the screen
class Login(Gtk.Window):
    def __init__(self, greeter, users, sessions, power):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.g, self.power = greeter, power
        self.users = users                 # [(name, display name, session key)]
        self.sessions = sessions           # [(key, name)]
        self.keyboard = Keyboard()
        self.password = ''
        self.message, self.message_color = '', RED
        self.errors = 0
        self.waiting_prompt = False        # LightDM asked for the password, not answered yet
        self.submitted = False             # Enter pressed before the prompt came
        self.confirm = None                # (action, until) of a Shut Down/Restart asked once
        self.busy = False
        self.links = []                    # (row, col0, col1, action) of the last drawing
        self.oracle = god.Oracle()
        self.passage = self.pick_passage()

        hint = greeter.get_select_user_hint()
        last = hint or recall('user')
        names = [u[0] for u in users]
        self.user = names.index(last) if last in names else 0
        self.session = self.session_of_user()
        self.fields = ['user', 'password', 'session', 'power']
        self.focus = 'password' if users else 'user'

        screen = Gdk.Screen.get_default()
        self.width, self.height = screen.get_width(), screen.get_height()
        self.cols, self.rows = self.width // C, self.height // C
        self.set_decorated(False)
        self.set_app_paintable(True)
        self.move(0, 0)
        self.set_default_size(self.width, self.height)
        self.add_events(Gdk.EventMask.KEY_PRESS_MASK | Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect('draw', self.draw)
        self.connect('key-press-event', self.key)
        self.connect('button-press-event', self.click)
        self.connect('destroy', Gtk.main_quit)

        self.picture = None
        self.load_picture()
        try:
            self.logo = cairo.ImageSurface.create_from_png(
                os.path.join(ROOT, 'data', 'menu', 'TempleOS.png'))
            self.logo_h = self.logo.get_height() * E / 2
        except Exception:
            self.logo = None

        for sig, f in (('show-prompt', self.prompt), ('show-message', self.show_message),
                       ('authentication-complete', self.complete)):
            greeter.connect(sig, f)
        self.start_auth()
        GLib.timeout_add(250, self.tick)

    # ------------------------------------------------------------ data
    def pick_passage(self):
        """The lock screen's passage: reference, then lines from its verse on."""
        try:
            self.oracle.clear()
            self.oracle.insert()
            ref, lines = god.passage(self.oracle, 16)
            verse = ref.rsplit(' ', 1)[-1]
            i = next((i for i, l in enumerate(lines) if l.startswith(verse + ' ')), 0)
            return ref, lines[i:i + 8]
        except Exception as e:   # no Bible: the screen still works
            print('greeter: passage', e, file=sys.stderr)
            return None, []

    def session_of_user(self):
        keys = [s[0] for s in self.sessions]
        if self.users:
            k = self.users[self.user][2]
            if k in keys:
                return keys.index(k)
        return keys.index('templeos') if 'templeos' in keys else 0

    def load_picture(self):
        """The session's wallpaper, converted here (in a thread: it takes a second or two)."""
        try:
            o = wallpaper.options()
        except (ValueError, OSError) as e:
            print('greeter: wallpaper', e, file=sys.stderr)
            return
        if not o or not os.path.isfile(o['image']):
            return
        reg = wallpaper.region(o, self.width, self.height, E, 0)
        colors = list(text.PALETTE)

        def work():
            try:
                path = wallpaper.ready(o, colors, self.width, self.height, E, reg)
            except Exception as e:
                print('greeter: wallpaper', e, file=sys.stderr)
                return
            GLib.idle_add(self.picture_ready, path, o)
        import threading
        threading.Thread(target=work, daemon=True).start()

    def picture_ready(self, path, o):
        self.picture = cairo.ImageSurface.create_from_png(path)
        self.picture_side = o['position']
        self.queue_draw()
        return False

    # ------------------------------------------------------------ LightDM
    def start_auth(self):
        if not self.users:
            return
        self.waiting_prompt = False
        if self.g.get_in_authentication():
            self.g.cancel_authentication()
        self.g.authenticate(self.users[self.user][0])

    def prompt(self, _g, text_, kind):
        self.waiting_prompt = True
        if self.submitted:
            self.answer()

    def show_message(self, _g, text_, kind):
        self.say(text_.strip(), RED if int(kind) == 1 else LTBLUE)

    def answer(self):
        self.submitted, self.waiting_prompt, self.busy = False, False, True
        self.say('Logging in...', LTBLUE)
        self.g.respond(self.password)

    def complete(self, _g):
        self.busy = False
        if self.g.get_is_authenticated():
            name, key = self.users[self.user][0], self.sessions[self.session][0]
            remember('user', name)
            remember('failures', '0')
            self.say('Starting %s...' % self.sessions[self.session][1], LTBLUE)
            try:
                ok = self.g.start_session_sync(key)
            except GLib.Error as e:
                ok = False
                print('greeter: start_session', e.message, file=sys.stderr)
            if not ok:
                self.say('Could not start the session %s' % key, RED)
                self.start_auth()
            return
        self.errors += 1
        self.password = ''
        self.say('Wrong password (%d)' % self.errors, RED)
        self.start_auth()

    def log_in(self):
        if self.busy or not self.users:
            return
        if self.waiting_prompt:
            self.answer()
        else:   # the prompt hasn't come yet: answers as soon as it does
            self.submitted = True

    # ------------------------------------------------------------ actions
    def say(self, msg, color=RED):
        self.message, self.message_color = msg, color
        self.queue_draw()

    def move_focus(self, d):
        i = (self.fields.index(self.focus) + d) % len(self.fields)
        self.focus = self.fields[i]
        self.queue_draw()

    def change(self, d):
        if self.focus == 'user' and len(self.users) > 1:
            self.user = (self.user + d) % len(self.users)
            self.session = self.session_of_user()
            self.password = ''
            self.start_auth()
        elif self.focus == 'session' and self.sessions:
            self.session = (self.session + d) % len(self.sessions)
        elif self.focus == 'power':
            acts = self.power_actions()
            keys = [a[0] for a in acts]
            cur = keys.index(self.power_focus) if getattr(self, 'power_focus', None) in keys else 0
            self.power_focus = keys[(cur + d) % len(keys)]
        self.queue_draw()

    def power_actions(self):
        return [(k, label) for k, label in (('shutdown', 'Shut Down'), ('restart', 'Restart'),
                                            ('suspend', 'Suspend'))
                if self.power.can(k)]

    def run_power(self, what):
        if what == 'suspend':
            self.power.do('suspend')
            return
        now = time.monotonic()
        if self.confirm and self.confirm[0] == what and now < self.confirm[1]:
            self.say('%s...' % dict(self.power_actions())[what], LTBLUE)
            self.power.do(what)
            return
        self.confirm = (what, now + CONFIRM_S)
        self.say('Press Enter again to %s.' % dict(self.power_actions())[what].lower(), RED)

    def key(self, _w, ev):
        k = ev.keyval
        shift = bool(ev.state & Gdk.ModifierType.SHIFT_MASK)
        if k in (Gdk.KEY_Tab, Gdk.KEY_Down) and not (k == Gdk.KEY_Tab and shift):
            self.move_focus(1)
        elif k in (Gdk.KEY_ISO_Left_Tab, Gdk.KEY_Up) or (k == Gdk.KEY_Tab and shift):
            self.move_focus(-1)
        elif k in (Gdk.KEY_Left, Gdk.KEY_Right):
            self.change(1 if k == Gdk.KEY_Right else -1)
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if self.focus == 'power':
                acts = self.power_actions()
                if acts:
                    what = getattr(self, 'power_focus', None) or acts[0][0]
                    self.run_power(what)
            else:
                self.log_in()
        else:
            # typing goes to the password wherever the focus is: it's the
            # only field that takes text
            if k == Gdk.KEY_BackSpace:
                self.password = self.password[:-1]
            elif k == Gdk.KEY_Escape:
                self.password = ''
            elif ev.state & Gdk.ModifierType.CONTROL_MASK and k in (Gdk.KEY_u, Gdk.KEY_U):
                self.password = ''
            else:
                ch = chr(Gdk.keyval_to_unicode(k) or 0)
                if ch and ch.isprintable():
                    self.password += ch
                    self.focus = 'password'
                    if self.message_color == RED:
                        self.message = ''
            self.queue_draw()
        return True

    def click(self, _w, ev):
        col, row = int(ev.x // C), int(ev.y // C)
        for r, c0, c1, action in self.links:
            if r == row and c0 <= col < c1:
                action()
                break
        return True

    def tick(self):
        self.queue_draw()
        return True

    # ------------------------------------------------------------ drawing
    def lines(self, inner):
        """The window's content: [(text, fg, bg, action or None)] per line."""
        out = []
        ref, passage = self.passage
        if ref:
            out.append([(ref, RED, WHITE, None)])
            out.append([])
            # the Bible's lines are ~70 columns: wrapped again to the window,
            # each verse its own paragraph, at most 5 lines
            verses, cur = [], []
            for l in passage:
                starts = re.match(r'\d+:\d+ ', l)
                if (not l.strip() or starts) and cur:
                    verses.append(' '.join(cur))
                    cur = []
                if l.strip():
                    cur.append(l.strip())
            if cur:
                verses.append(' '.join(cur))
            # a verse may also start in the middle of a line
            verses = [p for v in verses for p in re.split(r'\s+(?=\d+:\d+ )', v)]
            wrapped = []
            for v in verses:
                wrapped += textwrap.wrap(v, inner) + ['']
            wrapped = wrapped[:5]
            while wrapped and not wrapped[-1]:
                wrapped.pop()
            for l in wrapped:
                out.append([(l, BLUE, WHITE, None)])
            out.append([])

        def field(name, label, value, color=BLUE, arrows=False):
            focused = self.focus == name
            lab = (label + ':').ljust(10)
            seg = [(lab, WHITE if focused else BLUE, BLUE if focused else WHITE,
                    lambda n=name: self.set_focus(n))]
            if arrows:
                seg.append(('<', RED, WHITE, lambda n=name: self.set_focus(n) or self.change(-1)))
                seg.append((' %s ' % value, color, WHITE, None))
                seg.append(('>', RED, WHITE, lambda n=name: self.set_focus(n) or self.change(1)))
            else:
                seg.append((value, color, WHITE, None))
            return seg

        if self.users:
            u = self.users[self.user]
            shown = u[1] if u[1] and u[1] != u[0] else u[0]
            out.append(field('user', 'User', shown, BLUE, len(self.users) > 1))
        else:
            out.append([('No users to log in.', RED, WHITE, None)])
        stars = '*' * min(len(self.password), inner - 12)
        cursor = BLOCK if self.focus == 'password' and int(time.monotonic() * 2) % 2 == 0 else ' '
        out.append(field('password', 'Password', stars + cursor, LTBLUE))
        if self.sessions:
            out.append(field('session', 'Session', self.sessions[self.session][1], PURPLE, True))
        out.append([])
        out.append([(self.message[:inner], self.message_color, WHITE, None)])
        out.append([])
        power = []
        acts = self.power_actions()
        pf = getattr(self, 'power_focus', None) or (acts[0][0] if acts else None)
        for k, label in acts:
            on = self.focus == 'power' and k == pf
            power.append((label, WHITE if on else RED, BLUE if on else WHITE,
                          lambda k=k: self.click_power(k)))
            power.append(('  ', BLUE, WHITE, None))
        layout, caps = self.keyboard.state()
        kb = 'Keyboard: %s%s' % (layout, '  CAPS' if caps else '')
        used = sum(len(s[0]) for s in power)
        power.append((' ' * max(1, inner - used - len(kb)), BLUE, WHITE, None))
        power.append((kb, RED if caps else LTBLUE, WHITE, None))
        out.append(power)
        return out

    def set_focus(self, name):
        self.focus = name
        self.queue_draw()

    def click_power(self, k):
        self.focus, self.power_focus = 'power', k
        self.run_power(k)

    def draw(self, _w, cr):
        self.links = []
        cr.set_source_rgb(*text.rgb(BLUE))
        cr.paint()
        if self.picture:
            cr.set_source_surface(self.picture, 0, 0)
            cr.paint()

        # status line: the date as background.py writes it, the machine on the right
        t = time.localtime()
        clock = '%s %02d/%02d %02d:%02d:%02d' % (DAYS[t.tm_wday], t.tm_mon, t.tm_mday,
                                                 t.tm_hour, t.tm_min, t.tm_sec)
        write(cr, 0, 0, to_glyphs(clock), WHITE, BLUE)
        host = os.uname().nodename
        write(cr, self.cols - len(host), 0, to_glyphs(host), WHITE, BLUE)

        bw = max(30, min(self.cols - 4, 66))
        inner = bw - 4
        content = self.lines(inner)
        bh = len(content) + 4
        # the window goes beside the picture, not on top of it
        side = getattr(self, 'picture_side', 'center') if self.picture else 'center'
        if side == 'right':
            x0 = max(1, min(4, (self.cols - bw) // 2))
        elif side == 'left':
            x0 = max(1, self.cols - bw - 4)
        else:
            x0 = (self.cols - bw) // 2
        y0 = max(2, (self.rows - bh) // 2)

        # white window, double frame in LTBLUE, inverted title
        for r in range(bh):
            edge = r in (0, bh - 1)
            if edge:
                left, mid, right = (TL2, H2, TR2) if r == 0 else (BL2, H2, BR2)
                write(cr, x0, y0 + r, left + mid * (bw - 2) + right, LTBLUE, WHITE)
            else:
                write(cr, x0, y0 + r, V2 + ' ' * (bw - 2) + V2, LTBLUE, WHITE)
        title = ' Log In '
        write(cr, x0 + (bw - len(title)) // 2, y0, title, WHITE, LTBLUE)
        # the PersonalMenu's logo above the window, at its size there (1x at 2x)
        if self.logo and y0 * C >= self.logo_h + 2 * C:
            f = E / 2
            cr.save()
            cr.translate((x0 + bw / 2) * C - self.logo.get_width() * f / 2,
                         y0 * C - self.logo_h - C)
            cr.scale(f, f)
            cr.set_source_surface(self.logo, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_NEAREST)
            cr.paint()
            cr.restore()

        for i, segs in enumerate(content):
            col, row = x0 + 2, y0 + 2 + i
            for s, fg, bg, action in segs:
                g = to_glyphs(s)
                write(cr, col, row, g, fg, bg)
                if action:
                    self.links.append((row, col, col + len(g), action))
                col += len(g)
        # the hint, under the window
        hint = 'Tab moves  Left/Right change  Enter logs in  Alt+Shift layout'
        if len(hint) <= self.cols:
            write(cr, (self.cols - len(hint)) // 2, min(self.rows - 1, y0 + bh + 1),
                  to_glyphs(hint), WHITE, BLUE)
        return True

# ---------------------------------------------------------------- start
def main():
    if PREVIEW:
        g, lightdm = FakeGreeter(), None
        users = [(os.environ.get('USER', 'user'), '', 'templeos')]
        sessions = [('templeos', 'TempleOS'), ('xfce', 'Xfce Session')]
    else:
        gi.require_version('LightDM', '1')
        from gi.repository import LightDM
        lightdm = LightDM
        g = LightDM.Greeter()
        if not g.connect_to_daemon_sync():
            sys.exit('greeter: could not talk to LightDM')
        users = [] if g.get_hide_users_hint() else [
            (u.get_name(), u.get_real_name() or '', u.get_session() or '')
            for u in LightDM.UserList.get_instance().get_users()]
        sessions = [(s.get_key(), s.get_name()) for s in LightDM.get_sessions()]
    # the cursor: the session's, if install.sh copied it (11 px per scale step, as in the session)
    if os.path.isdir('/usr/share/icons/TempleOS-greeter'):
        s = Gtk.Settings.get_default()
        s.set_property('gtk-cursor-theme-name', 'TempleOS-greeter')
        s.set_property('gtk-cursor-theme-size', scale.cursor_size(E))
    root = Gdk.get_default_root_window()
    root.set_cursor(Gdk.Cursor.new_from_name(root.get_display(), 'default'))
    w = Login(g, users, sessions, Power(lightdm))
    w.show_all()
    # it showed up: start.py stops counting this start as a failure
    GLib.timeout_add_seconds(3, lambda: remember('failures', '0') or False)
    Gtk.main()

if __name__ == '__main__':
    main()
