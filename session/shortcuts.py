#!/usr/bin/env python3
"""Global shortcuts of the TempleOS session, the PersonalMenu and the God popups.

The original's system shortcuts are the CtrlAltCBSet() ones (Kernel/KeyDev.HC
and others); F6/F7 and Ctrl+M belong to the DolDoc editor
(Adam/DolDoc/DocPutKey.HC), which in TempleOS is in every window -- here they
become global.

  Ctrl+Alt+T  terminal              Ctrl+Alt+X  closes the focused window
  Ctrl+Alt+N  next window           Ctrl+Alt+M  sound on/off
  Ctrl+Alt+S  screenshot to the clipboard
  Ctrl+Alt+B  Bible                 Ctrl+Alt+A  ASCII table
  Ctrl+Alt+Z  zoom (Shift zooms out)
  Ctrl+Alt+G  mouse grid (Shift turns it off)
  (workspaces: Ctrl+Alt+arrows are xfwm4's own; Ctrl+F1..F10 are left for
   AutoComplete, see autocomplete.py)
  Windows     window menu           Ctrl+M      PersonalMenu
  F7          God Word (types the word into the focused window)
  Shift+F7    God Passage           F6          God Song

The keyboard's volume and media keys (see media.py): volume in steps of 5%,
with Shift in steps of 1, mute, microphone, play/pause/stop/skip.

Not implemented (no useful equivalent outside TempleOS): Ctrl+Alt+C (break),
D (debugger), F (Cyrillic font), V (VGA flush).

Outside the original, the program shortcuts from config/programs.json (the
same as in a regular XFCE session, where xfsettingsd is the one firing them;
a copy in ~/.config/templeos/ wins). Plus Windows+1..4 (workspace),
Windows+Shift+1..4 (takes the window along), Windows+W (close) and
Windows+C (the Settings window, settings.py). They live
here and not in xfwm4 because Windows alone is already grabbed by this
process: while it's held the whole keyboard comes here, and xfwm4 would never
see Windows+1.
"""
import ctypes, json, os, shlex, shutil, signal, subprocess, sys, time, warnings
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkX11', '3.0')
from gi.repository import Gtk, Gdk, GdkX11, GLib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x11, god, screenlock, psalmody, media, scale, palette, fonts, sounds
from doc import Doc, span, link, button, sprite
from text import C, ROOT, BLUE, GREEN, RED, WHITE, LTBLUE

HERE = os.path.dirname(os.path.abspath(__file__))
TERMINAL = os.environ.get('TEMPLEOS_TERM', 'kitty')
oracle = god.Oracle()

def environment():
    env = dict(os.environ)
    env.pop('GTK_THEME', None)  # the TempleOS theme is only for the session's processes
    env['TEMPLEOS_ROOT'] = ROOT
    return env

THUNAR = shlex.quote(os.path.join(HERE, 'thunar.sh'))

def run(cmd):
    cmd = cmd.replace('$TERM', TERMINAL)
    if cmd == 'thunar' or cmd.startswith('thunar '):
        cmd = 'sh ' + THUNAR + cmd[6:]  # with the TempleOS-Thunar theme
    subprocess.Popen(cmd, shell=True, start_new_session=True, env=environment())

def xdotool(*args):
    subprocess.Popen(['xdotool', *args], env=environment())

# ---------------------------------------------------------------- system actions
def terminal():
    run('$TERM')

def close_focused():
    w = x11.active_window()
    if w in x11.normal_windows():
        x11.root_message(w, '_NET_CLOSE_WINDOW', 0, 2)

def next_window():
    """Ctrl+Alt+N: activates the bottom window of the stack, so repeating goes through all."""
    ws = x11.normal_windows()
    if len(ws) > 1:
        x11.root_message(ws[0], '_NET_ACTIVE_WINDOW', 2, 0, 0)

def screenshot():
    root = Gdk.get_default_root_window()
    pb = Gdk.pixbuf_get_from_window(root, 0, 0, root.get_width(), root.get_height())
    cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    cb.set_image(pb)
    cb.store()

# With the grp:alt_shift_toggle option (Alt+Shift switches the layout, the XFCE
# one), Shift pressed after Alt stops being Shift: it becomes ISO_Next_Group,
# switches the layout and Ctrl+Alt+Shift+Z arrives as Ctrl+Alt+Z. With Shift
# first, Alt is what becomes ISO_Next_Group, and Ctrl+Shift+Z arrives. That's
# why the shortcuts with Shift (zoom and grid) look at the real keys
# (XQueryKeymap) and undo the layout switch that came along for free.
SHIFTS = ('Shift_L', 'Shift_R')
ALTS = ('Alt_L', 'Alt_R', 'Meta_L')
SYNCHRONOUS = {}   # keycode -> handler(time) of the Ctrl+Shift+key grabbed for now

def grab_synchronous(ks, active, action):
    """Ctrl+Shift+ks while active(), in a synchronous grab: the keyboard freezes
    on the press until we decide. With Alt physically held, the press is ours;
    without it, the key goes back to the window (Ctrl+Shift+Z for redo)."""
    kc = x11.keycode(ks)
    if not kc or kc in SYNCHRONOUS:
        return
    x11.grab_key(ks, x11.CTRL | x11.SHIFT, synchronous=True)

    def handle(time_):
        ours = bool(active() and x11.pressed(*ALTS))
        x11.release_keyboard(not ours, time_)
        if ours:
            action()
    SYNCHRONOUS[kc] = handle

def release_synchronous(ks):
    kc = x11.keycode(ks)
    if kc in SYNCHRONOUS:
        x11.ungrab_key(kc, x11.CTRL | x11.SHIFT)
        del SYNCHRONOUS[kc]

def restore_layout(group):
    if group is not None and x11.keyboard_group() != group:
        x11.lock_group(group)

def alive(p):
    return bool(p and p.poll() is None)

# ---------------------------------------------------------------- zoom
ZOOM = os.path.join(HERE, 'zoom.py')
zoom_state = {'proc': None, 'group': None}

def zoom(sign):
    """Ctrl+Alt+Z ('+') and Ctrl+Alt+Shift+Z ('-'), as in Adam/Gr/GrEnd.HC.

    zoom.py only exists while there is zoom: the first '+' opens it at 2x and
    the next ones go through its standard input. It exits by itself when it
    gets back to 1x.
    """
    zoom_state['group'] = x11.keyboard_group()
    p = zoom_state['proc']
    if alive(p):
        try:
            p.stdin.write(sign.encode())
            p.stdin.flush()
            return
        except BrokenPipeError:
            pass
    if sign == '+':
        zoom_state['proc'] = subprocess.Popen([sys.executable, ZOOM, '2'], stdin=subprocess.PIPE,
                                              start_new_session=True, env=environment())
        grab_synchronous('z', lambda: alive(zoom_state['proc']), zoom_out)
        GLib.timeout_add(500, watch_zoom)

def zoom_out():
    restore_layout(zoom_state['group'])
    zoom('-')

def ctrl_alt_z():
    if x11.pressed(*SHIFTS):
        zoom_out()
    else:
        zoom('+')

def watch_zoom():
    if alive(zoom_state['proc']):
        return True
    release_synchronous('z')
    return False

# ---------------------------------------------------------------- grid
GRID = os.path.join(HERE, 'grid.py')
# GridInit (Kernel/SerialDev/Mouse.HC); the numbers are TempleOS pixels.
# Same as DEFAULTS in grid.py, which isn't imported here so that a missing
# libXi there doesn't bring down all the shortcuts.
GRID_DEFAULTS = dict(snap=False, show=False, coord=False, x=8.0, y=8.0,
                     x_offset=0.0, y_offset=0.0, x_speed=1.0, y_speed=1.0)
grid = {'proc': None, 'cfg': dict(GRID_DEFAULTS), 'group': None, 'form': None}
# The fields of CGridGlbls (Kernel/KernelA.HH), in order and with the
# original's labels. ZSpacing, ZOffset and ZSpeed were left out: z is the mouse wheel.
GRID_FIELDS = [('snap', 'Snap Grid'), ('show', 'Show Grid'), ('coord', 'Show Coordinates'),
               ('x', 'XSpacing:'), ('y', 'YSpacing:'), ('x_offset', 'XOffset:'),
               ('y_offset', 'YOffset:'), ('x_speed', 'XSpeed:'), ('y_speed', 'YSpeed:')]

def grid_on(cfg):
    return (cfg['snap'] or cfg['show'] or cfg['coord']
            or cfg['x_speed'] != 1 or cfg['y_speed'] != 1)

def apply_grid():
    """grid.py only exists while something of the grid is on; each change goes
    as a JSON line through its input, and closing the input ends it."""
    cfg = grid['cfg']
    grid['group'] = x11.keyboard_group()
    p = grid['proc']
    if not grid_on(cfg):
        if alive(p):
            p.stdin.close()
        release_synchronous('g')
        return
    if not alive(p):
        grid['proc'] = subprocess.Popen([sys.executable, GRID], stdin=subprocess.PIPE,
                                        start_new_session=True, env=environment())
        grab_synchronous('g', lambda: alive(grid['proc']), grid_off)
        GLib.timeout_add(500, watch_grid)
    tell_grid(cfg)

def tell_grid(data):
    p = grid['proc']
    if alive(p):
        try:
            p.stdin.write((json.dumps(data) + '\n').encode())
            p.stdin.flush()
        except (BrokenPipeError, ValueError):   # ValueError: the input was already closed
            pass

def watch_grid():
    if alive(grid['proc']):
        return True
    release_synchronous('g')
    return False

def grid_off():
    """Ctrl+Alt+Shift+G: WinGrid(OFF), which calls GridInit."""
    restore_layout(grid['group'])
    if grid['form']:
        grid['form'].destroy()
    grid['cfg'] = dict(GRID_DEFAULTS)
    apply_grid()

def ctrl_alt_g():
    if x11.pressed(*SHIFTS):
        grid_off()
    elif grid['form']:
        grid['form'].present()
    else:
        grid['form'] = GridForm()
        grid['form'].show_all()
        tell_grid({'form': grid['form'].get_window().get_xid()})

class GridForm(Doc):
    """The PopUpForm(&ms_grid) of WinGrid(ON): Esc saves and Shift+Esc gives
    up, like every DolDoc form (DocForm in Adam/DolDoc/DocForm.HC).

    Arrows, Tab or a click pick the field; space or a click tick the box; in
    numbers, the first key erases the value and starts a new one.
    """
    def __init__(self):
        self.values = dict(grid['cfg'])
        self.focus = 0
        self.editing = None        # text of the number being typed
        super().__init__('Grid', 28, len(GRID_FIELDS) + 7)
        self.on_enter = self.save
        self.on_close = self.closed
        self.build()

    def build(self):
        lines = [[]]
        for i, (key, label) in enumerate(GRID_FIELDS):
            v = self.values[key]
            if isinstance(v, bool):
                t = ('[X] ' if v else '[ ] ') + label
            elif i == self.focus and self.editing is not None:
                t = '%s%s_' % (label, self.editing)
            else:
                t = '%s%6.3f' % (label, v)
            fg, bg = (WHITE, BLUE) if i == self.focus else (BLUE, WHITE)
            lines.append([span(' '), span(t, fg, lambda i=i: self.clicked(i), bg)])
        lines += [[], [], [span('  '), button('OKAY', self.save), span('  '),
                           button('CANCEL', self.destroy)], [],
                  [span(' Esc:Save  Shift+Esc:Cancel', LTBLUE)]]
        self.content = lines
        self.queue_draw()

    def closed(self):
        grid['form'] = None
        tell_grid({'form': False})

    def end_number(self):
        if self.editing is None:
            return
        key = GRID_FIELDS[self.focus][0]
        try:
            self.values[key] = float(self.editing)
        except ValueError:
            pass                    # wasn't a number: the old value stays
        self.editing = None

    def go(self, i):
        self.end_number()
        self.focus = i % len(GRID_FIELDS)
        self.build()

    def clicked(self, i):
        if i == self.focus and isinstance(self.values[GRID_FIELDS[i][0]], bool):
            self.toggle()
        else:
            self.go(i)

    def toggle(self):
        key = GRID_FIELDS[self.focus][0]
        if isinstance(self.values[key], bool):
            self.values[key] = not self.values[key]
            self.build()

    def save(self):
        self.end_number()
        v = self.values
        # a grid of 0 would be an endless loop in the drawing; speed 0 traps the mouse
        for k in ('x', 'y'):
            v[k] = min(max(v[k], 1.0), 4096.0)
        for k in ('x_speed', 'y_speed'):
            v[k] = min(max(v[k], 0.1), 10.0)
        grid['cfg'] = dict(v)
        apply_grid()
        self.destroy()

    def key(self, _w, ev):
        k, shift = ev.keyval, bool(ev.state & Gdk.ModifierType.SHIFT_MASK)
        key = GRID_FIELDS[self.focus][0]
        numeric = not isinstance(self.values[key], bool)
        if k == Gdk.KEY_Escape:
            self.destroy() if shift else self.save()
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.save()
        elif k in (Gdk.KEY_Up, Gdk.KEY_ISO_Left_Tab) or (k == Gdk.KEY_Tab and shift):
            self.go(self.focus - 1)
        elif k in (Gdk.KEY_Down, Gdk.KEY_Tab):
            self.go(self.focus + 1)
        elif k == Gdk.KEY_space and not numeric:
            self.toggle()
        elif numeric and k == Gdk.KEY_BackSpace:
            text = self.editing if self.editing is not None else '%.3f' % self.values[key]
            self.editing = text[:-1]
            self.build()
        elif numeric and chr(Gdk.keyval_to_unicode(k) or 1) in '0123456789.-':
            self.editing = (self.editing or '') + chr(Gdk.keyval_to_unicode(k))
            self.build()
        return True

def bible():
    # +292: starts at the Old Testament, after the Project Gutenberg header.
    # The text comes wrapped at ~70 columns and the terminal has fewer: fmt
    # joins the verses again at the window's width, otherwise less cuts the words.
    run("$TERM -T Bible sh -c 'tail -n +292 \"$1\" | fmt -w $(tput cols) | less' sh '%s'"
        % os.path.join(ROOT, 'data', 'Bible.TXT'))

def window_menu():
    xdotool('key', '--clearmodifiers', 'alt+space')  # xfwm4's default popup_menu_key

def go_to_workspace(n):
    x11.root_message(x11.ROOT, '_NET_CURRENT_DESKTOP', n, 0)

def take_to_workspace(n):
    w = x11.active_window()
    if w in x11.normal_windows():
        x11.root_message(w, '_NET_WM_DESKTOP', n, 2)
        go_to_workspace(n)
        # xfwm4 gives focus to the background when switching workspaces; the
        # window taken along stays focused, as with xfwm4's own Ctrl+Alt+End
        x11.root_message(w, '_NET_ACTIVE_WINDOW', 2, 0, 0)

def config(name):
    """A file from config/: the copy in ~/.config/templeos/ wins."""
    p = os.path.join(os.environ.get('TEMPLEOS_CFG', ''), name)
    return p if os.path.isfile(p) else os.path.join(ROOT, 'session', 'config', name)

MODS = {'ctrl': x11.CTRL, 'alt': x11.ALT, 'shift': x11.SHIFT, 'super': x11.SUPER}

def read_programs():
    """config/programs.json: "Ctrl+Alt+F": "thunar" -> {('f', CTRL|ALT): 'thunar'}.

    Ctrl+Alt+Delete is the Log Out from here (there's no xfce4-session) and
    Ctrl+Alt+L is lock(), right below.
    """
    progs = {}
    for key, cmd in json.load(open(config('programs.json'))).items():
        if key.startswith('_'):
            continue
        *mods, ks = key.split('+')
        try:
            m = sum(MODS[x.lower()] for x in mods)
        except KeyError:
            print('programs.json: unknown modifier in', key, file=sys.stderr)
            continue
        progs[(ks.lower() if len(ks) == 1 else ks, m)] = cmd
    return progs

def installed(cmd):
    """Is the command's program installed? ($TERM always is.)"""
    try:
        prog = shlex.split(cmd)[0]
    except (ValueError, IndexError):
        return False
    return prog == '$TERM' or shutil.which(os.path.expanduser(prog)) is not None

def lock():
    """Ctrl+Alt+L: see screenlock.py (screensaver.py also locks)."""
    screenlock.lock(oracle, environment())

def log_out():
    def end():
        # Not getppid(): restarted with the session running, this process has another parent
        os.kill(int(os.environ.get('TEMPLEOS_WM_PID') or os.getppid()), signal.SIGTERM)

    def confirm():
        # the "logout" sound first; ending the session takes PipeWire's
        # client with it, so it waits for the sound (3 s at most)
        d.destroy()
        seconds = min(sounds.play('logout'), 3.0)
        if seconds:
            GLib.timeout_add(int(seconds * 1000) + 150, lambda: end() and False)
        else:
            end()
    d = Doc('Log Out', 24, 7, [
        [], [span('  Log out of TempleOS?')], [], [],
        [span('   '), button('YES', confirm), span('  '), button('NO', lambda: d.destroy())],
    ])
    d.on_enter = confirm
    d.show_all()

# ---------------------------------------------------------------- God
def latch():
    """F7 pressed: keeps the bits of the instant, like GodBitsIns(KbdMsEvtTime)."""
    oracle.clear()
    oracle.insert()

def god_word():
    # Only types when F7 is released: while it's held the keyboard is grabbed
    # by this process and the first letters would come here.
    if oracle.has(17):
        xdotool('type', '--clearmodifiers', '--delay', '12', '--', god.word(oracle) + ' ')

def god_passage():
    oracle.clear()
    oracle.insert()
    ref, lines = god.passage(oracle)
    width = max([len(ref)] + [len(l) for l in lines]) + 2
    Doc('God Passage', width, len(lines) + 3,
        [[span(' ' + ref, RED)], []] + [[span(' ' + l)] for l in lines]).show_all()

def god_song():
    """GodSong: GodPick's dialog (Timer, Latch, OKAY) asks for bits until the song is complete."""
    gen = god.song(oracle)
    state = {'latch': 0, 'alive': True}
    lines = [
        [],
        [span(' Press '), span('OKAY', GREEN), span(' to generate')],
        [span(' a random num from a timer.')],
        [],
        [span(' Timer:'), span('')],
        [span(' Latch:'), span('')],
        [], [],
        [span('           '), button('OKAY', lambda: okay())],
        [], [],
        [span(' The Holy Spirit can puppet you.')],
    ]
    d = Doc('God Song', 34, 13, lines)

    def update():
        if not state['alive']:
            return False
        lines[4][1]['t'] = '%X' % oracle.clock()
        lines[5][1]['t'] = '%X' % state['latch']
        d.queue_draw()
        return True

    def okay():
        state['latch'] = oracle.clock()
        oracle.insert(state['latch'])
        try:
            next(gen)
        except StopIteration as end:
            d.destroy()
            show_song(end.value)

    def closed():
        state['alive'] = False
    d.on_enter = okay
    d.on_close = closed
    next(gen)  # runs until the first request for bits
    GLib.timeout_add(33, update)
    d.show_all()

def show_song(st):
    pieces = [st[i:i + 60] for i in range(0, len(st), 60)]
    save_link = link('<Save>', lambda: save())
    d = Doc('God Song', 64, len(pieces) + 4,
            [[], [span(' '), link('<Song>', lambda: god.play(st)), span('  '), save_link], []] +
            [[span(' ' + p, GREEN)] for p in pieces])

    def save():
        """Goes to the JukeBox folder as a Psalmody song."""
        if save_link['action'] is None:
            return
        try:
            name = psalmody.save_song(st)
        except OSError as e:
            save_link.update(t='<Save failed: %s>' % e.strerror)
            d.queue_draw()
            return
        save_link.update(t='Saved as %s' % name, fg=BLUE, underline=False, action=None)
        d.queue_draw()
    d.on_enter = lambda: god.play(st)
    d.show_all()
    god.play(st)

def jukebox():
    # A process of its own, like the reader; a single instance (Gtk.Application)
    run('python3 %s' % shlex.quote(os.path.join(HERE, 'jukebox.py')))

def ascii_table():
    lines = [[], [span('     ' + ' '.join('%X' % c for c in range(16)))], []]
    for r in range(16):
        lines.append([span(' %X_  ' % r, RED),
                      span(' '.join(chr(r * 16 + c) for c in range(16)))])
    Doc('ASCII', 38, 20, lines).show_all()

def settings():
    # A process of its own too; with it already open, Super+C brings it to the front
    run('python3 %s' % shlex.quote(os.path.join(HERE, 'settings.py')))

def help_reader():
    # A process of its own: a document that crashes the reader doesn't take the shortcuts along
    run('python3 %s' % shlex.quote(os.path.join(HERE, 'reader.py')))

ACTIONS = dict(help=help_reader, godsong=god_song, jukebox=jukebox, passage=god_passage,
               ascii=ascii_table, bible=bible, logout=log_out)

# ---------------------------------------------------------------- PersonalMenu
class PersonalMenu(Doc):
    # Sprites at half the text scale (1x at 2x, like the original; 2x at
    # 4x...). The 9-character cell is the longest label's; 4 columns give 40
    # characters of frame, half the original's screen.
    COLS, CELL = 4, 9 * C
    SPRITE = max(1, scale.E // 2)

    def __init__(self, cfg):
        super().__init__('PersonalMenu', 41, 10, x=0, y=C)
        self.connect('delete-event', lambda *_: self.hide() or True)  # [X] only hides
        y = C
        head = cfg.get('header')
        if head:
            pb = sprite(os.path.join(ROOT, 'data', 'menu', head['sprite']), self.SPRITE)
            x0 = (self.COLS * self.CELL + 2 * C - pb.get_width()) // 2
            self.sprites.append((x0, y, pb, lambda c=head['cmd']: run(c)))
            y += pb.get_height() + C
        # apps that aren't installed don't go in the menu
        items = [it for it in cfg['icons'] if 'cmd' not in it or installed(it['cmd'])]
        labels = []
        for i in range(0, len(items), self.COLS):
            row_items = items[i:i + self.COLS]
            pbs = [sprite(os.path.join(ROOT, 'data', 'menu', it['sprite']), self.SPRITE)
                   for it in row_items]
            tall = max(pb.get_height() for pb in pbs)
            for k, (it, pb) in enumerate(zip(row_items, pbs)):
                action = (lambda c=it['cmd']: run(c)) if 'cmd' in it else ACTIONS[it['action']]
                x = C + k * self.CELL + (self.CELL - pb.get_width()) // 2
                self.sprites.append((x, y + tall - pb.get_height(), pb, action))
                col = 1 + k * self.CELL // C + (self.CELL // C - len(it['label'])) // 2
                labels.append(((y + tall) // C + 1, col, it['label'], action))
            y += tall + 3 * C
        n = y // C + 1
        width = self.COLS * self.CELL // C + 2
        link_rows, current = [], [span(' ')]
        for l in cfg.get('links', []):  # wraps the link line at the window's width
            if sum(len(p['t']) for p in current) + len(l['label']) > width - 1:
                link_rows.append(current); current = [span(' ')]
            current += [link(l['label'], ACTIONS[l['action']]), span('  ')]
        link_rows.append(current)
        self.content = [[] for _ in range(n)] + link_rows
        for row, col, text, action in labels:
            self._put(row, col, span(text, BLUE, action))
        self.set_default_size(width * C, (len(self.content) + 1) * C)

    def _put(self, row, col, p):
        """Spans of a line are sequential: pad with spaces up to the column."""
        now = sum(len(q['t']) for q in self.content[row])
        if col > now:
            self.content[row].append(span(' ' * (col - now)))
        self.content[row].append(p)

    def key(self, w, ev):
        if ev.keyval == Gdk.KEY_Escape:  # Esc only hides: the menu lives the whole session
            self.hide()
            return True
        return super().key(w, ev)

    def toggle(self):
        # is_active() won't do: during the Ctrl+M grab X takes the focus away
        # from the window (FocusOut NotifyGrab). The WM is who knows the active window.
        active = self.get_visible() and self.get_window() and \
            x11.active_window() == self.get_window().get_xid()
        if active:
            self.hide()
        else:
            # hiding and showing again brings the menu to the current
            # workspace, instead of the WM jumping to the one where it was
            self.hide()
            self.show_all()
            self.present_with_time(Gdk.CURRENT_TIME)

# ---------------------------------------------------------------- initial arrangement
def term_cell():
    """(width, height) of a kitty cell with the applied font (fonts.py): 12x13
    with Temple Std at 12 px. Measured at every arrangement, because it changes live."""
    return fonts.cell(fonts.applied()['terminal'])
MENU_WIDTH = 40 * C # the PersonalMenu frame (4 x 9 characters + borders)

def initial_arrangement(menu):
    """Computed from the screen, not from fixed numbers, so it works at any resolution.

    If the menu and a 40-column terminal fit side by side: menu on the left
    and the terminal in the rest. Otherwise the terminal takes the whole width
    and the menu stays hidden (Ctrl+M). The terminal goes down to 3/4 of the
    screen; the bottom quarter is for the background's task monitor.
    """
    side, x, cols, rows = geometry(*screen_size())
    with_menu = os.environ.get('TEMPLEOS_START_MENU', '1') != '0'
    if side and with_menu:
        menu.show_all()
    env = environment()
    env['TEMPLEOS_WELCOME'] = '1'  # the zshrc shows fastfetch only in this one
    cmd = ('%s --position %dx%d -o initial_window_width=%dc -o initial_window_height=%dc'
           % (TERMINAL, x + C, 2 * C, cols, rows))
    p = subprocess.Popen(cmd, shell=True, start_new_session=True, env=env)
    return dict(pid=p.pid, cols=cols, rows=rows, with_menu=with_menu, hidden=not side)

def screen_size():
    # The XScreen, which RandR updates right away; GDK's root window only
    # changes later (see the same comment in background.py)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        t = Gdk.Screen.get_default()
        return t.get_width(), t.get_height()

def geometry(w, h):
    cw, ch = term_cell()
    side = w - MENU_WIDTH >= 40 * cw + 2 * C
    x = MENU_WIDTH if side else 0
    cols = max(20, (w - x - 2 * C) // cw)
    rows = max(10, (h * 3 // 4 - 3 * C) // ch)
    return side, x, cols, rows

def lower_windows():
    """After changing the scale live: the frame of open windows changes size
    and xfwm4 keeps the client where it was, so a bigger title bar goes up
    under the status line. Lowers only those, to right below the status line
    (C, its height at this scale)."""
    display = Gdk.Display.get_default()
    for w in x11.normal_windows():
        border = x11.get_property(w, '_NET_FRAME_EXTENTS')   # left, right, top, bottom
        if len(border) != 4:
            continue
        g = GdkX11.X11Window.foreign_new_for_display(display, w)
        _, x, y = g.get_origin()
        if y - border[2] < C:
            # static gravity (10), only x and y: the coordinates are the client's
            x11.root_message(w, '_NET_MOVERESIZE_WINDOW', 10 | 0x3 << 8 | 2 << 12,
                             x, C + border[2], 0, 0)
    return False

REARRANGE_S = 90

def follow_resolution(menu, boot):
    """The chosen resolution may come in a few seconds after login (X starts at
    the monitor's native one and then someone switches). In that window the
    boot arrangement is redone for the new screen; after it, open windows stay
    where they are."""
    screen, start, pending = Gdk.Screen.get_default(), time.monotonic(), []

    def apply():
        pending.clear()
        side, x, cols, rows = geometry(*screen_size())
        # only touches the menu if the arrangement is what showed or hid it
        # (an Esc from the user in the meantime counts)
        if boot['with_menu'] and not side and menu.get_visible():
            menu.hide()
            boot['hidden'] = True
        elif boot['with_menu'] and side and boot['hidden']:
            menu.show_all()
            boot['hidden'] = False
        w = next((w for w in x11.normal_windows()
                  if x11.get_property(w, '_NET_WM_PID')[:1] == [boot['pid']]), 0)
        if w:
            g = GdkX11.X11Window.foreign_new_for_display(Gdk.Display.get_default(), w)
            _, _, width, height = g.get_geometry()  # client, with kitty's padding
            cw, ch = term_cell()
            width += (cols - boot['cols']) * cw
            height += (rows - boot['rows']) * ch
            # static gravity (10): x,y are the client's, like --position
            flags = 10 | 0xF << 8 | 2 << 12
            x11.root_message(w, '_NET_MOVERESIZE_WINDOW', flags, x + C, 2 * C, width, height)
            boot.update(cols=cols, rows=rows)
        return False

    def changed(*_):
        if time.monotonic() - start < REARRANGE_S and not pending:
            pending.append(GLib.timeout_add(300, apply))
    screen.connect('size-changed', changed)
    screen.connect('monitors-changed', changed)

# ---------------------------------------------------------------- keys
def main():
    # Everything launched from here inherits this directory, and Thunar or a
    # terminal with no path opens in it. When the shortcuts are restarted from
    # some other shell (--no-arrange), that would be wherever that shell was.
    os.chdir(os.path.expanduser('~'))
    cfg = json.load(open(config('menu.json')))
    menu = PersonalMenu(cfg)
    if '--no-arrange' not in sys.argv:  # to restart only the shortcuts with the session running
        follow_resolution(menu, initial_arrangement(menu))
    elif '--show-menu' in sys.argv:
        menu.show_all()
    # New scale: start over in it, without redoing the boot arrangement (it
    # would open another terminal), with the PersonalMenu open if it was
    def new_arguments():
        return ([a for a in sys.argv[1:] if a not in ('--no-arrange', '--show-menu')]
                + ['--no-arrange'] + (['--show-menu'] if menu.get_visible() else []))
    scale.follow(new_arguments)
    if os.environ.pop('TEMPLEOS_PREVIOUS_SCALE', ''):
        # gives background.py time to switch xfwm4's theme to the new scale's
        GLib.timeout_add(1500, lower_windows)
    palette.follow(new_arguments)   # new palette (palette.py apply): the same

    C_A = x11.CTRL | x11.ALT
    on_press = {
        ('t', C_A): terminal, ('x', C_A): close_focused, ('n', C_A): next_window,
        ('m', C_A): media.mute, ('s', C_A): screenshot, ('b', C_A): bible, ('a', C_A): ascii_table,
        ('m', x11.CTRL): menu.toggle,
        ('F7', 0): latch, ('F7', x11.SHIFT): god_passage, ('F6', 0): god_song,
        ('Delete', C_A): log_out, ('w', x11.SUPER): close_focused, ('l', C_A): lock,
        ('F1', x11.SUPER): help_reader, ('c', x11.SUPER): settings,
        ('z', C_A): ctrl_alt_z, ('z', C_A | x11.SHIFT): zoom_out,
        ('g', C_A): ctrl_alt_g, ('g', C_A | x11.SHIFT): grid_off,
        ('XF86AudioRaiseVolume', 0): lambda: media.volume(+1),
        ('XF86AudioLowerVolume', 0): lambda: media.volume(-1),
        ('XF86AudioRaiseVolume', x11.SHIFT): lambda: media.volume(+1, fine=True),
        ('XF86AudioLowerVolume', x11.SHIFT): lambda: media.volume(-1, fine=True),
        ('XF86AudioMute', 0): media.mute, ('XF86AudioMicMute', 0): media.mute_mic,
        ('XF86AudioPlay', 0): lambda: media.mpris('PlayPause'),
        ('XF86AudioPause', 0): lambda: media.mpris('Pause'),
        ('XF86AudioStop', 0): lambda: media.mpris('Stop'),
        ('XF86AudioNext', 0): lambda: media.mpris('Next'),
        ('XF86AudioPrev', 0): lambda: media.mpris('Previous'),
    }
    for (ks, mods), cmd in read_programs().items():
        on_press[(ks, mods)] = lambda cmd=cmd: run(cmd)
    for n in range(4):
        on_press[(str(n + 1), x11.SUPER)] = lambda n=n: go_to_workspace(n)
        on_press[(str(n + 1), x11.SUPER | x11.SHIFT)] = lambda n=n: take_to_workspace(n)
    on_release = {('F7', 0): god_word}
    by_key = {}
    for table, kind in ((on_press, x11.KEYPRESS), (on_release, x11.KEYRELEASE)):
        for (ks, mods), fn in table.items():
            kc = x11.grab_key(ks, mods)
            if kc:
                by_key[(kind, kc, mods)] = fn
    # Windows alone opens the window menu, but only if released without
    # another key pressed in between (otherwise Windows+K would open kitty and the menu)
    win_keys = {kc for kc in (x11.grab_key('Super_L', 0), x11.grab_key('Super_R', 0)) if kc}
    win = {'alone': False}
    RELEVANT = x11.SHIFT | x11.CTRL | x11.ALT | x11.SUPER

    def events(*_):
        ev = x11.XEvent()
        while x11.x11.XPending(x11.DPY):
            x11.x11.XNextEvent(x11.DPY, ctypes.byref(ev))
            if ev.type in (x11.KEYPRESS, x11.KEYRELEASE):
                k = ev.xkey
                if k.keycode in win_keys:
                    if ev.type == x11.KEYPRESS:
                        win['alone'] = True
                    elif win['alone']:
                        win['alone'] = False
                        window_menu()
                    continue
                if ev.type == x11.KEYPRESS:
                    win['alone'] = False
                mods = k.state & RELEVANT
                if (ev.type == x11.KEYPRESS and k.keycode in SYNCHRONOUS
                        and mods == x11.CTRL | x11.SHIFT):
                    SYNCHRONOUS[k.keycode](k.time)
                    continue
                fn = by_key.get((ev.type, k.keycode, mods))
                if fn:
                    try:
                        fn()
                    except Exception as e:
                        print('shortcut failed:', e, file=sys.stderr)
        return True

    GLib.io_add_watch(x11.x11.XConnectionNumber(x11.DPY), GLib.IO_IN, events)
    events()
    Gtk.main()

if __name__ == '__main__':
    main()
