#!/usr/bin/env python3
"""The TempleOS session background: WallPaper() from Adam/WallPaper.HC, with Linux data.

Two windows:
  status      the status line (DOCK type, reserves the screen's first text
              line): day, date, time, FPS, free memory, load per CPU, the
              workspaces, volume and network (indicators.py) and the last key, checked at ~30 frames per second like the original's
              WinMgr and redrawn when something on it changed.
  background  a blue DESKTOP type window with the per-CPU task monitor at the
              bottom and the "Term" button blinking in the bottom right corner
              (a click opens a terminal). With "wallpaper" in theme.json, a
              picture between the blue and the text (wallpaper.py); with
              "mascot", a character standing on the monitor who talks when
              clicked (mascot.py).

Matches with the original (the columns and formats are the same):
  Data_Heap / Code_Heap   RAM used/total, swap used/total (bytes, hex)
  Lines                   processes created since boot (/proc/stat)
  Reads / Writes          disk operations completed (/proc/diskstats)
  ProgressBars            1, 5 and 15 min loadavg (x100) and running processes
  task line               comm, #PID, stack (VmStk), RSS/VmSize, flags:threads:flags
  yellow line             wchan of the first 4 threads at most (where the kernel stopped them)
  ContextSwaps/s          CPU time slices per second (/proc/schedstat)

Variables: TEMPLEOS_TERM (terminal command, kitty by default),
TEMPLEOS_LAST_KEY=0 to not show the last key on the status line,
TEMPLEOS_HIDE with process names (wildcards work) that leave the task monitor
along with everything they started. That one is read again from session.conf
when the file changes, no need to log out.
"""
import ctypes, fnmatch, glob, json, os, subprocess, sys, time, warnings
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkX11', '3.0')
from gi.repository import Gtk, Gdk, GdkX11, GLib  # noqa: F401 (GdkX11 gives windows get_xid)
import cairo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x11, tray, scale, palette, wallpaper, sounds, greeter_share, indicators, snow, mascot, threading
import text
from text import C, ROOT, PALETTE, BLUE, BROWN, LTGRAY, WHITE, YELLOW, rgb, write, to_glyphs

HERE = os.path.dirname(os.path.abspath(__file__))

TERMINAL = os.environ.get('TEMPLEOS_TERM', 'kitty')
SHOW_KEY = os.environ.get('TEMPLEOS_LAST_KEY', '1') != '0'
TASKS_PER_CPU = 2
NCPU = os.cpu_count() or 1
SNOW_TILE = 64   # px of the squares the snow redraws (snow_frame)
DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

# ---------------------------------------------------------------- X11
def reserve_top(gdkwin, height, width):
    """_NET_WM_STRUT(_PARTIAL) at the top: maximized windows start below the status line."""
    xid = gdkwin.get_xid()
    x11.set_cardinals(xid, '_NET_WM_STRUT_PARTIAL', [0, 0, height, 0, 0, 0, 0, 0, 0, width - 1, 0, 0])
    x11.set_cardinals(xid, '_NET_WM_STRUT', [0, 0, height, 0])

# Names like ScanCode2KeyName() (Kernel/SerialDev/Keyboard.HC): modifiers
# stuck to the front ("CTRLALTt") and the key without shift.
MODS = {'Control_L': 'CTRL', 'Control_R': 'CTRL', 'Alt_L': 'ALT', 'Alt_R': 'ALT',
        'ISO_Level3_Shift': 'ALT', 'Shift_L': 'SHIFT', 'Shift_R': 'SHIFT'}
SPECIAL = {'Return': 'ENTER', 'KP_Enter': 'ENTER', 'BackSpace': 'BACK', 'Tab': 'TAB',
           'Escape': 'ESC', 'space': 'SPACE', 'Caps_Lock': 'CAPS', 'Num_Lock': 'NUM',
           'Scroll_Lock': 'SCROLL', 'Up': 'UP', 'Down': 'DOWN', 'Left': 'LEFT',
           'Right': 'RIGHT', 'Prior': 'PAGE_UP', 'Next': 'PAGE_DOWN', 'Home': 'HOME',
           'End': 'END', 'Insert': 'INS', 'Delete': 'DELETE', 'Super_L': 'WINDOWS',
           'Super_R': 'WINDOWS', 'Print': 'PRTSCRN1'}

class Keyboard:
    def __init__(self):
        self.before = bytes(32)
        self.name = ''

    def update(self):
        buf = (ctypes.c_char * 32)()
        x11.x11.XQueryKeymap(x11.DPY, buf)
        now = bytes(buf)
        if now == self.before:
            return
        held = [i * 8 + b for i in range(32) for b in range(8) if now[i] >> b & 1]
        new = [kc for kc in held if not self.before[kc // 8] >> (kc % 8) & 1]
        self.before = now
        if not new:
            return
        names = [x11.keysym_name(kc) for kc in held]
        mods = ''.join(m for m in ('CTRL', 'ALT', 'SHIFT') if m in {MODS.get(n) for n in names})
        key = x11.keysym_name(new[-1])
        if key in MODS:
            key = ''
        elif key in SPECIAL:
            key = SPECIAL[key]
        elif len(key) > 1 and not key.startswith('F'):
            key = key.upper()
        self.name = (mods + key)[-18:]

# ---------------------------------------------------------------- reading /proc
def read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ''

def meminfo():
    m = {}
    for line in read('/proc/meminfo').splitlines():
        k, v = line.split(':', 1)
        m[k] = int(v.split()[0]) * 1024
    return m

def cpu_times():
    """{cpu: (busy, total)} in jiffies."""
    r = {}
    for line in read('/proc/stat').splitlines():
        if line.startswith('cpu') and line[3].isdigit():
            p = line.split()
            v = list(map(int, p[1:]))
            idle = v[3] + v[4]
            r[int(p[0][3:])] = (sum(v) - idle, sum(v))
    return r

def cpu_slices():
    r = {}
    for line in read('/proc/schedstat').splitlines():
        if line.startswith('cpu'):
            p = line.split()
            r[int(p[0][3:])] = int(p[9]) if len(p) > 9 else 0
    return r

def disk():
    """Completed reads and writes, adding up only whole disks (no partitions)."""
    disks = {d for d in os.listdir('/sys/block') if not d.startswith(('loop', 'ram', 'zram', 'dm-'))}
    reads = writes = 0
    for line in read('/proc/diskstats').splitlines():
        p = line.split()
        if len(p) > 7 and p[2] in disks:
            reads += int(p[3]); writes += int(p[7])
    return reads, writes

def processes():
    """{pid: dict} with what the task line needs."""
    r = {}
    for d in glob.glob('/proc/[0-9]*'):
        s = read(d + '/stat')
        if not s:
            continue
        i = s.rfind(')')
        comm = s[s.find('(') + 1:i]
        c = s[i + 2:].split()
        try:
            r[int(d[6:])] = dict(comm=comm, ppid=int(c[1]), flags=int(c[6]), cpu_t=int(c[11]) + int(c[12]),
                                 threads=int(c[17]), vsize=int(c[20]), rss=int(c[21]) * 4096,
                                 cpu=int(c[36]))
        except (IndexError, ValueError):
            pass
    return r

class Hidden:
    """Who doesn't show up in the monitor: TEMPLEOS_HIDE from session.conf.

    session.conf is shell (session.sh sources it with `.`), so the one reading
    it is sh itself, with the same quoting and variable rules. That only runs
    when the file's date changes; without the file, the variable inherited from
    session.sh counts.
    """
    def __init__(self):
        cfg = os.environ.get('TEMPLEOS_CFG') or os.path.expanduser('~/.config/templeos')
        self.file = os.path.join(cfg, 'session.conf')
        self.date = None
        self.names = self.split(os.environ.get('TEMPLEOS_HIDE', ''))

    @staticmethod
    def split(text):
        return [n for n in text.replace(',', ' ').split() if n]

    def check(self):
        try:
            date = os.stat(self.file).st_mtime_ns
        except OSError:
            return
        if date == self.date:
            return
        self.date = date
        try:
            r = subprocess.run(['sh', '-c', 'TEMPLEOS_HIDE=; . "$1" >/dev/null 2>&1; '
                                'printf %s "$TEMPLEOS_HIDE"', 'sh', self.file],
                               capture_output=True, text=True, timeout=2)
            self.names = self.split(r.stdout)
        except (OSError, subprocess.SubprocessError):
            pass

    def filter(self, procs):
        """Removes from procs the processes with a name on the list and all their descendants."""
        self.check()
        if not self.names:
            return procs
        out = {pid for pid, p in procs.items()
               if any(fnmatch.fnmatchcase(p['comm'], n) for n in self.names)}
        children = {}
        for pid, p in procs.items():
            children.setdefault(p['ppid'], []).append(pid)
        todo = list(out)
        while todo:
            for c in children.get(todo.pop(), ()):
                if c not in out:
                    out.add(c)
                    todo.append(c)
        return {pid: p for pid, p in procs.items() if pid not in out}

def wchans(pid):
    r = []
    for t in sorted(glob.glob('/proc/%d/task/*' % pid), key=lambda p: int(p.rsplit('/', 1)[1]))[:4]:
        w = read(t + '/wchan').strip()
        r.append(('&' + w)[:18] if w and w != '0' else '')
    return r

def stack(pid):
    for line in read('/proc/%d/status' % pid).splitlines():
        if line.startswith('VmStk:'):
            return int(line.split()[1]) * 1024
    return 0

# ---------------------------------------------------------------- shared state
class State:
    def __init__(self):
        self.cpu_before, self.cpu_load = cpu_times(), {i: 0 for i in range(NCPU)}
        self.slices_before, self.slices_t = cpu_slices(), time.monotonic()
        self.proc_before = processes()
        self.hidden = Hidden()
        self.lines = []
        self.mode = 'compact'

    def sample_cpu(self):
        now = cpu_times()
        for i, (busy, tot) in now.items():
            busy0, tot0 = self.cpu_before.get(i, (busy, tot))
            self.cpu_load[i] = min(99, round(100 * (busy - busy0) / (tot - tot0))) if tot > tot0 else 0
        self.cpu_before = now
        return True

    def sample_tasks(self):
        """Builds the bottom lines, from the bottom up, like WallPaper()."""
        m = meminfo()
        reads, writes = disk()
        stat = dict(l.split(None, 1) for l in read('/proc/stat').splitlines() if ' ' in l)
        load = read('/proc/loadavg').split()
        running = int(load[3].split('/')[0]) if len(load) > 3 else 0
        L = []  # (color, text), from the bottom up
        L.append((YELLOW, '%010X/%010X%010X/%010X%12d%12d%12d' % (
            m['MemTotal'] - m['MemAvailable'], m['MemTotal'],
            m['SwapTotal'] - m['SwapFree'], m['SwapTotal'],
            int(stat.get('processes', '0')), reads, writes)))
        L.append((WHITE, '______Data_Heap____________Code_Heap______'
                         '___Lines______Reads_____Writes___'))
        L.append((WHITE, 'ProgressBars:%016X %016X %016X %016X' % (
            *(int(float(x) * 100) for x in load[:3]), running)))
        # monitor size (wallpaper.MONITORS), chosen by the Background
        tasks = {'full': TASKS_PER_CPU, 'compact': 1, 'minimal': 0}[self.mode]
        now = processes()
        visible = self.hidden.filter(now)
        slices, t = cpu_slices(), time.monotonic()
        dt = max(t - self.slices_t, 1e-3)
        for cpu in range(NCPU):
            here = [(p['cpu_t'] - self.proc_before.get(pid, p)['cpu_t'], p['rss'], pid, p)
                    for pid, p in visible.items() if p['cpu'] == cpu]
            here.sort(reverse=True)
            for _, _, pid, p in here[:tasks]:
                if self.mode == 'full':
                    L.append((YELLOW, '%-18s %-18s %-18s %-18s' % tuple((wchans(pid) + [''] * 4)[:4])))
                L.append((BROWN, '%-18s #%08X%010X %010X/%010X %04X:%02X:%08X' % (
                    p['comm'][:18], pid, stack(pid), p['rss'], p['vsize'],
                    p['flags'] & 0xFFFF, min(p['threads'], 255), p['flags'])))
            per_s = int((slices.get(cpu, 0) - self.slices_before.get(cpu, 0)) / dt)
            L.append((WHITE, 'CPU%02X %2d%% ContextSwaps/s:%9s' % (
                cpu, self.cpu_load.get(cpu, 0), '{:,}'.format(per_s))))
        if tasks:
            L.append((WHITE, '___Description____#__Task__UnusedStk__UsedMem__/_AllocMem_'
                             '______Flags_____'))
        self.proc_before, self.slices_before, self.slices_t = now, slices, t
        self.lines = L
        return True

# ---------------------------------------------------------------- windows
class StatusLine(Gtk.Window):
    def __init__(self, state, width):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.state = state
        self.keyboard = Keyboard()
        self.frames, self.fps, self.sec = 0, 0, int(time.monotonic())
        self.free = meminfo().get('MemAvailable', 0)
        self.set_title('TempleOS status')
        self.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.set_decorated(False)
        self.set_app_paintable(True)
        self.stick()
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK | Gdk.EventMask.SCROLL_MASK)
        self.connect('button-press-event', self.click)
        self.connect('motion-notify-event', self.pointer_moved)
        self.connect('leave-notify-event', lambda *_: setattr(self, 'hover', None))
        self.connect('scroll-event', self.scroll)
        self.connect('draw', self.draw)
        self.connect('realize', lambda w: reserve_top(w.get_window(), C, self.width))
        # Tray: SNI icons are drawn here; XEMBED ones are the apps' windows,
        # adopted by Gtk.Socket inside this Gtk.Fixed.
        self.fixed = Gtk.Fixed()
        self.add(self.fixed)
        self.tray = tray.Tray(self.queue_draw, self.fixed)
        self.places = []    # (column, item) of the tray in the last drawing
        self.hover = None   # item under the pointer: its title takes the key field
        self.fit(width)
        self.ws = self.workspaces()   # (count, current), read once per frame
        self.desktop = self.ws[1]   # a change plays the "workspace" sound
        self.shown = None   # what the last drawing showed (see frame)
        # volume and network after the workspaces (indicators.py)
        self.volume, self.network = indicators.Volume(), indicators.Network(self.queue_draw)
        self.fields = []    # (first column, last column + 1, 'volume' or 'network')
        GLib.timeout_add(33, self.frame)

    def fit(self, width):
        """Status line as wide as the screen; called again when the resolution changes."""
        self.width, self.cols = width, width // C
        self.set_default_size(width, C)
        self.resize(width, C)
        self.move(0, 0)
        if self.get_realized():
            reserve_top(self.get_window(), C, width)

    # Workspaces as drives (C:, D:...), after the CPU load. They don't exist
    # in the original; the current one is inverted and a click switches.
    def workspace_col(self):
        return 44 + NCPU * 2 + 1

    def workspaces(self):
        n = (x11.get_property(x11.ROOT, '_NET_NUMBER_OF_DESKTOPS') or [1])[0]
        current = (x11.get_property(x11.ROOT, '_NET_CURRENT_DESKTOP') or [0])[0]
        return n, current

    def place_socket(self, s, col):
        if getattr(s, 'column', None) != col:
            s.column = col
            self.fixed.move(s, col * C, 0)

    def item_at(self, x):
        col = int(x // C)
        for c, item in self.places:
            if c == col:
                return item
        return None

    def pointer_moved(self, _w, ev):
        self.hover = self.item_at(ev.x)

    def field_at(self, x):
        col = int(x // C)
        return next((kind for c0, c1, kind in self.fields if c0 <= col < c1), None)

    def open_window(self, program, x):
        """volume.py or network.py, right below the field that was clicked."""
        subprocess.Popen([sys.executable, os.path.join(HERE, program), '--at', str(int(x))],
                         start_new_session=True)

    def scroll(self, _w, ev):
        if self.field_at(ev.x) == 'volume':
            d = {Gdk.ScrollDirection.UP: 1, Gdk.ScrollDirection.DOWN: -1}.get(ev.direction)
            if d is None and ev.direction == Gdk.ScrollDirection.SMOOTH:
                d = -1 if ev.delta_y > 0 else 1 if ev.delta_y < 0 else None
            if d:
                self.volume.scroll(d)
            return True
        item = self.item_at(ev.x)
        if isinstance(item, tray.Item):
            d = {Gdk.ScrollDirection.UP: (-1, 'vertical'), Gdk.ScrollDirection.DOWN: (1, 'vertical'),
                 Gdk.ScrollDirection.LEFT: (-1, 'horizontal'),
                 Gdk.ScrollDirection.RIGHT: (1, 'horizontal')}.get(ev.direction)
            if d:
                item.scroll(*d)
        return True

    def click(self, _w, ev):
        kind = self.field_at(ev.x)
        if kind == 'volume':
            if ev.button == 3:
                self.volume.mute()
            elif ev.button == 1:
                self.open_window('volume.py', ev.x_root - ev.x + (ev.x // C) * C)
            return True
        if kind == 'network' and ev.button == 1:
            self.open_window('network.py', ev.x_root - ev.x + (ev.x // C) * C)
            return True
        item = self.item_at(ev.x)
        if isinstance(item, tray.Item):
            # the menu opens right below the icon
            item.click(ev.button, int(ev.x_root - ev.x + (ev.x // C) * C), C)
            return True
        n, _ = self.workspaces()
        i = int(ev.x // C) - self.workspace_col()
        if ev.button == 1 and i >= 0 and i % 2 == 0 and i // 2 < n:
            x11.root_message(x11.ROOT, '_NET_CURRENT_DESKTOP', i // 2, 0)
        return True

    def frame(self):
        # FPS counts these frames, like the original's WinMgr loop, and is
        # still ~30 even though most of them draw nothing
        s = int(time.monotonic())
        if s != self.sec:  # every second, like the original does every 32 frames
            self.fps, self.frames, self.sec = self.frames, 0, s
            self.free = meminfo().get('MemAvailable', 0)
        self.frames += 1
        if SHOW_KEY:
            self.keyboard.update()
        self.tray.x_events()
        # whoever switched (Win+1..4, a click here, xfwm4's keys, a window
        # asking for focus elsewhere), it shows up here
        self.ws = self.workspaces()
        if self.ws[1] != self.desktop:
            self.desktop = self.ws[1]
            sounds.play('workspace')
        # Redrawn only when something on it changed: drawing the line glyph by
        # glyph 30 times a second was most of this process's CPU, and the
        # compositor's. The tray and the network also ask for a drawing themselves.
        hover = self.hover.title() if isinstance(self.hover, tray.Item) else None
        now = (time.localtime()[:6], min(self.fps, 99), self.free, id(self.hover),
               tuple(self.state.cpu_load.values()), self.ws,
               self.volume.field(), self.network.field(), hover, self.keyboard.name,
               tuple(id(i.drawing()) if isinstance(i, tray.Item) else id(i)
                     for i in self.tray.visible()))
        if now != self.shown:
            self.shown = now
            self.queue_draw()
        return True

    def draw(self, _w, cr):
        cr.set_source_rgb(*rgb(BLUE)); cr.paint()
        t = time.localtime()
        write(cr, 0, 0, '%s %02d/%02d %02d:%02d:%02d FPS:%2d Mem:%010X CPU' % (
            DAYS[t.tm_wday], t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec,
            min(self.fps, 99), self.free), WHITE, BLUE)
        for i in range(NCPU):
            write(cr, 44 + i * 2, 0, '%2d' % self.state.cpu_load.get(i, 0),
                  WHITE if i & 1 else YELLOW, BLUE)
        n, current = self.ws
        free = self.workspace_col()  # first column after the CPU load/workspaces
        if n > 1:
            for i in range(n):
                write(cr, self.workspace_col() + 2 * i, 0, chr(ord('C') + i),
                      *((BLUE, WHITE) if i == current else (WHITE, BLUE)))
            free += 2 * n
        self.fields = []
        for kind, f in (('volume', self.volume.field()), ('network', self.network.field())):
            if f and free + 1 + len(f[0]) < self.cols:
                text_, color = f
                write(cr, free + 1, 0, to_glyphs(text_), color, BLUE)
                self.fields.append((free + 1, free + 1 + len(text_), kind))
                free += 1 + len(text_)
        # Tray against the key field. It has priority: on a narrow screen the
        # key field is what shrinks.
        items = self.tray.visible()
        n = max(0, min(len(items), self.cols - free - 1))
        width = min(18, self.cols - free - (n + 1 if n else 0)) if SHOW_KEY else 0
        width = max(width, 0)
        col = self.cols - width - (1 if width and n else 0) - n
        self.places = []
        for i, item in enumerate(items):
            if i >= n:
                if not isinstance(item, tray.Item):
                    self.place_socket(item, -2)  # no room: off screen
                continue
            c = col + i
            self.places.append((c, item))
            if isinstance(item, tray.Item):
                surf = item.drawing()
                if surf:
                    cr.set_source_surface(surf, c * C, 0)
                    cr.paint()
            else:
                self.place_socket(item, c)
        if (width > 0 and isinstance(self.hover, tray.Item)
                and any(self.hover is it for _, it in self.places)):
            write(cr, self.cols - width, 0,
                  to_glyphs(self.hover.title())[:width].rjust(width), WHITE, BLUE)
        elif width > 0:
            # 18 columns against the right edge, like in the original
            write(cr, self.cols - width, 0,
                  self.keyboard.name[-width:].rjust(width), YELLOW, BLUE)
        return False   # and the Gtk.Fixed (XEMBED icons) draws on top

def term_button():
    """data/term.png is at 2x (each original pixel as 2x2) and in VGA: it gets the
    current scale and palette."""
    s = cairo.ImageSurface.create_from_png(os.path.join(ROOT, 'data', 'term.png'))
    s.flush()
    remap = palette.vga_map(PALETTE)
    data = s.get_data()
    for o in range(0, len(data), 4):   # ARGB32 in memory: B G R A
        c = remap.get((data[o + 2], data[o + 1], data[o]))
        if c and data[o + 3] == 255:
            data[o + 2], data[o + 1], data[o] = c
    s.mark_dirty()
    if scale.E == 2:
        return s
    w, h = s.get_width() * scale.E // 2, s.get_height() * scale.E // 2
    n = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(n)
    cr.scale(scale.E / 2, scale.E / 2)
    cr.set_source_surface(s, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_NEAREST)
    cr.paint()
    return n

PAINTED = '_TEMPLEOS_BACKGROUND_PAINTED'
LOGIN_SOUND = '_TEMPLEOS_LOGIN_SOUND'

def login_sound():
    """The "login" sound, when the background first shows up: once per session.

    This process execs itself again when the scale changes, and may be
    restarted by hand; the root keeps the session's number (session.sh's PID,
    TEMPLEOS_WM_PID), so neither of those plays it a second time.
    """
    session = int(os.environ.get('TEMPLEOS_WM_PID') or 0)
    if (x11.get_property(x11.ROOT, LOGIN_SOUND) or [None])[0] != session:
        x11.set_cardinals(x11.ROOT, LOGIN_SOUND, [session])
        sounds.play('login')

class Picture:
    """The wallpaper picture (wallpaper.py), converted for this screen and palette.

    The Background asks (request()) when theme.json or the screen change. The
    first request is served right away (the boot screen waits for the
    background to be painted, so it doesn't flash blue first); the others in a
    thread, so the background doesn't stall.
    """
    def __init__(self, on_change):
        self.on_change = on_change
        self.surface = None
        self.request_ = None   # what is on screen or being converted
        self.error = None

    def request(self, o, size, reg, now=False):
        req = (json.dumps(o, sort_keys=True), size, reg) if o else None
        if req == self.request_:
            return
        self.request_ = req
        if o is None:
            self.surface = None
            self.on_change()
        elif now:
            self._convert(o, req)
        else:
            threading.Thread(target=self._convert, args=(o, req), daemon=True).start()

    def _convert(self, o, req):
        try:
            path = wallpaper.ready(o, list(PALETTE), *req[1], scale.E, req[2])
        except Exception as e:   # picture gone, odd format: the blue stays
            GLib.idle_add(self.fail, e)
            return
        if threading.current_thread() is threading.main_thread():
            self._load(path, req)
        else:
            GLib.idle_add(self._load, path, req)

    def _load(self, path, req):
        if req == self.request_:   # otherwise another request came in the meantime
            self.surface = cairo.ImageSurface.create_from_png(path)
            self.error = None
            self.on_change()
        return False

    def fail(self, e):
        if str(e) != self.error:
            print('wallpaper:', e, file=sys.stderr)
            self.error = str(e)
        self.surface = None
        self.request_ = None
        self.on_change()
        return False

class Background(Gtk.Window):
    def __init__(self, state, width, height):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.state, self.height = state, height
        self.set_title('TempleOS background')
        self.set_type_hint(Gdk.WindowTypeHint.DESKTOP)
        self.set_decorated(False)
        self.set_app_paintable(True)
        self.stick()
        self.term = term_button()
        self.blinking = False
        self.painted = False
        self.picture = Picture(self.dirty)
        self.theme_seen = None
        self.snow, self.snow_o, self.snow_timer = None, None, None
        self.snow_points = None   # the flakes of the last frame, (near, far)
        self.base = None   # with snow or a dance: blue + picture + monitor, drawn once, the rest on top
        self.mascot, self.mascot_error, self.hush_timer = None, None, None
        self.dance_timer, self.dance_i, self.menu = None, 0, None
        self.band = wallpaper.monitor_lines('compact', NCPU)
        self.fit(width, height, first=True)
        GLib.timeout_add_seconds(2, lambda: (self.follow_theme(), self.follow_mascot_picture(), True)[2])
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect('button-press-event', self.click)
        self.connect('draw', self.draw)
        GLib.timeout_add(50, self.blink)
        GLib.timeout_add(1000, lambda: (self.state.sample_tasks(), self.monitor_changed())[0])

    def fit(self, width, height, first=False):
        """Covers the whole screen; called again when the resolution changes."""
        self.height = height
        self.width = width
        tw, th = self.term.get_width(), self.term.get_height()
        self.button = (width - tw, height - th, tw, th)
        self.follow_theme(force=True, now=first)
        self.set_default_size(width, height)
        self.resize(width, height)
        self.move(0, 0)
        self.snow = None   # the sky changed size: new flakes
        self.follow_snow()
        self.dirty()

    def follow_theme(self, force=False, now=False):
        """Monitor size and wallpaper from theme.json, for this screen.

        Read again when the file changes (checked every 2 s) and when the screen changes.
        """
        try:
            m = os.stat(palette.theme_file()).st_mtime_ns
        except OSError:
            m = 0
        if m == self.theme_seen and not force:
            return
        self.theme_seen = m
        # the login screen's copy of the wallpaper and scale (greeter_share.py)
        threading.Thread(target=greeter_share.share, daemon=True).start()
        try:
            theme = palette.read_theme()
        except (ValueError, OSError) as e:   # JSON broken halfway through an edit
            self.picture.fail(e)
            return
        try:
            asked = wallpaper.monitor(theme)
        except ValueError as e:
            print('task monitor:', e, file=sys.stderr)
            asked = 'compact'
        mode, self.band = wallpaper.band(asked, NCPU, self.height // C)
        if mode != self.state.mode:
            self.state.mode = mode
            self.state.sample_tasks()
        try:
            o = wallpaper.options(theme)
        except ValueError as e:
            self.picture.fail(e)
            return
        reg = wallpaper.region(o, self.width, self.height, scale.E, self.band) if o else None
        self.picture.request(o, (self.width, self.height), reg, now=now)
        try:
            self.snow_o = snow.options(theme)
        except ValueError as e:
            print(e, file=sys.stderr)
            self.snow_o = None
        self.follow_snow()
        self.follow_mascot(theme)
        self.dirty()

    # ------------------------------------------------------------ mascot
    def follow_mascot(self, theme):
        """The mascot theme.json asks for, standing on this screen's band."""
        try:
            o = mascot.options(theme)
        except ValueError as e:
            self.mascot_failed(e)
            o = None
        m = self.mascot
        if o is None:
            m = None
        elif m is None or m.o != o or m.changed():
            try:
                m = mascot.Mascot(o, list(PALETTE), scale.E)
                self.mascot_error = None
            except (OSError, ValueError) as e:   # folder gone, picture broken: no mascot
                self.mascot_failed(e)
                m = None
        dancing = bool(self.dance_timer)
        if m is not self.mascot:
            self.hush()
            self.stop_dance()
            self.close_menu()
        self.mascot = m
        if m:
            top = max(1, self.height // C - self.band)   # the monitor's band, as in draw_base
            m.place(self.width, C, top * C, C)
            if dancing and not self.dance_timer and m.can_dance():   # a frame touched up, the other side
                self.start_dance()

    def mascot_failed(self, e):
        if str(e) != self.mascot_error:
            print('mascot:', e, file=sys.stderr)
            self.mascot_error = str(e)

    def follow_mascot_picture(self):
        """mascot.png touched up in a paint program: shows the new one."""
        if self.mascot and self.mascot.changed():
            try:
                self.follow_mascot(palette.read_theme())
            except (ValueError, OSError) as e:
                self.mascot_failed(e)
            self.dirty()

    def talk(self):
        if self.hush_timer:
            GLib.source_remove(self.hush_timer)
        ms = self.mascot.talk(text)
        self.hush_timer = GLib.timeout_add(ms, self.hush)
        self.queue_draw()

    def hush(self):
        if self.hush_timer:
            GLib.source_remove(self.hush_timer)
            self.hush_timer = None
        if self.mascot and self.mascot.lines:
            self.mascot.hush()
            self.queue_draw()
        return False

    # ------------------------------------------------------------ dance
    def start_dance(self):
        m = self.mascot
        if not m or not m.can_dance() or self.dance_timer:
            return
        self.dance_i = 0
        self.dance_timer = GLib.timeout_add(m.info['dance_ms'], self.dance_step)
        self.dirty()          # the base without her, from now on
        m.show(0)

    def stop_dance(self):
        if self.dance_timer:
            GLib.source_remove(self.dance_timer)
            self.dance_timer = None
            if self.mascot:
                self.mascot.show(None)
            self.dirty()

    def dance_step(self):
        m = self.mascot
        if not m or not m.can_dance():
            self.dance_timer = None
            return False
        self.dance_i += 1
        area = m.show(self.dance_i)
        if area:
            self.queue_draw_area(*area)
        return True

    # ------------------------------------------------------------ right click
    def open_menu(self, x, y):
        """A small DolDoc window where she was right-clicked: dance, talk, other side."""
        from doc import Doc, link, span
        from text import LTBLUE
        self.close_menu()
        m = self.mascot
        def do(f):
            return lambda: (self.close_menu(), f())
        rows = [[]]
        if m.can_dance():
            rows.append([span(' '), link('Stop dancing' if self.dance_timer else 'Dance',
                                         do(lambda: self.stop_dance() if self.dance_timer else self.start_dance()))])
        else:
            rows.append([span(' No dance in her folder', LTBLUE)])
        rows.append([span(' '), link('Say something', do(self.talk))])
        rows.append([span(' '), link('Other side', do(self.other_side))])
        rows.append([])
        cols = max(sum(len(p['t']) for p in r) for r in rows) + 2
        title = to_glyphs(m.info['name'])
        cols = max(cols, len(title) + 8)
        # on the screen, frame included (the mascot usually stands against the right edge)
        x = max(0, min(int(x), self.width - (cols + 2) * C))
        y = max(C, min(int(y), self.height - (len(rows) + 3) * C))
        d = Doc(title, cols, len(rows), rows, x, y)
        d.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        d.set_keep_above(True)
        d.connect('focus-out-event', lambda *_: (self.close_menu(), False)[1])
        d.connect('destroy', lambda w: self.menu is w and setattr(self, 'menu', None))
        self.menu = d
        d.show_all()
        d.present_with_time(Gdk.CURRENT_TIME)

    def close_menu(self):
        d, self.menu = self.menu, None
        if d:
            d.destroy()
        return False

    def other_side(self):
        m = self.mascot
        if not m:
            return
        try:
            theme = palette.read_theme()
            theme['mascot'] = {'name': m.o['name'], 'side': 'left' if m.o['side'] == 'right' else 'right'}
            mascot._save(theme)
        except (ValueError, OSError) as e:
            self.mascot_failed(e)
            return
        self.follow_theme(force=True)

    def dirty(self):
        """Something under the snow or the dance changed (picture, monitor, size)."""
        self.base = None
        self.queue_draw()

    def monitor_area(self):
        """(x, y, w, h) of the task monitor's band, at the bottom."""
        top = max(1, self.height // C - self.band)
        return 0, top * C, self.width, self.height - top * C

    def monitor_changed(self):
        """New task monitor lines: only its band is drawn again, not the whole
        screen (and the compositor only puts that band back together)."""
        self.base = None
        self.queue_draw_area(*self.monitor_area())

    def sky(self):
        """Where the flakes fall, in TempleOS pixels: from below the status line
        to the top of the task monitor's band."""
        e = scale.E
        top = max(1, self.height // C - self.band)
        return self.width // e, C // e, top * C // e

    def follow_snow(self):
        o = self.snow_o
        if o is None:
            self.snow = None
            if self.snow_timer:
                GLib.source_remove(self.snow_timer)
                self.snow_timer = None
            return
        w, top, bottom = self.sky()
        if self.snow is None or self.snow.o != o or (self.snow.width, self.snow.top, self.snow.bottom) != (w, top, bottom):
            self.snow = snow.Snow(o, w, top, bottom)
            self.snow_points = None
            self.snow_t = time.monotonic()
        if not self.snow_timer:
            self.snow_timer = GLib.timeout_add(1000 // snow.FPS, self.snow_frame)

    def snow_frame(self):
        if self.snow is None:
            self.snow_timer = None
            return False
        now = time.monotonic()
        self.snow.step(min(0.2, now - self.snow_t), now)
        self.snow_t = now
        before, self.snow_points = self.snow_points, self.snow.points(now)
        if before is None:
            self.queue_draw()
            return True
        # Only the squares where a flake was or is now, not the whole screen 25
        # times a second. Squares and not each flake: with a clip of a thousand
        # little rectangles cairo spent more than redrawing everything.
        e, t = scale.E, SNOW_TILE
        tiles = set()
        add = tiles.add
        for points in (*before, *self.snow_points):
            for x, y, size in points:
                # its 4 corners: a flake is smaller than a square, and on the
                # edge of two (or four) it takes all of them
                x0, y0 = x * e // t, y * e // t
                x1, y1 = ((x + size) * e - 1) // t, ((y + size) * e - 1) // t
                add((x0, y0)); add((x1, y1)); add((x0, y1)); add((x1, y0))
        self.queue_draw_region(cairo.Region([cairo.RectangleInt(i * t, j * t, t, t) for i, j in tiles]))
        return True

    def blink(self):
        # Blink() from Kernel/KMisc.HC: toggles at 2.5 Hz
        b = int(time.monotonic() * 2 * 2.5) & 1 == 1
        if b != self.blinking:
            self.blinking = b
            self.queue_draw_area(*self.button)
        return True

    def click(self, _w, ev):
        m = self.mascot
        if ev.button == 1 and m and m.on_balloon(ev.x, ev.y):
            self.hush()
            return True
        if ev.button == 1 and m and m.hit(ev.x, ev.y):
            self.talk()
            return True
        if ev.button == 3 and m and m.hit(ev.x, ev.y):
            self.open_menu(ev.x_root, ev.y_root)
            return True
        x, y, w, h = self.button
        if ev.button == 1 and x <= ev.x < x + w and y <= ev.y < y + h:
            env = dict(os.environ)
            env.pop('GTK_THEME', None)  # the TempleOS theme is only for the session's processes
            subprocess.Popen(TERMINAL, shell=True, start_new_session=True, env=env)
        return True

    def draw(self, _w, cr):
        if self.snow is None and not self.dance_timer:
            self.draw_base(cr)
        else:
            # snow or a dance: the base drawn once without her, then her frame and the flakes
            if self.base is None or (self.base.get_width(), self.base.get_height()) != (self.width, self.height):
                self.base = cairo.ImageSurface(cairo.FORMAT_RGB24, self.width, self.height)
                self.draw_base(cairo.Context(self.base), with_mascot=False)
            cr.set_source_surface(self.base, 0, 0)
            cr.paint()
            if self.mascot:
                self.mascot.draw(cr)
            if self.snow is not None:
                e = scale.E
                near, far = self.snow_points or self.snow.points(time.monotonic())
                for color, points in ((LTGRAY, far), (WHITE, near)):
                    cr.set_source_rgb(*rgb(color))
                    for x, y, size in points:
                        cr.rectangle(x * e, y * e, size * e, size * e)
                    cr.fill()
        if self.mascot:
            self.mascot.draw_balloon(cr, text, BLUE, WHITE)
        if self.blinking:
            cr.set_source_surface(self.term, self.button[0], self.button[1])
            cr.paint()
        if not self.painted:
            self.painted = True
            # the boot screen (boot.py) waits for this to leave; the PID, so it
            # doesn't trust the notice of an earlier session on the same X
            GLib.idle_add(lambda: x11.set_cardinals(x11.ROOT, PAINTED, [os.getpid()]) and False)
            login_sound()
        return True

    def draw_base(self, cr, with_mascot=True):
        """The blue, the wallpaper picture, the mascot and the task monitor."""
        cr.set_source_rgb(*rgb(BLUE)); cr.paint()
        if self.picture.surface:
            cr.set_source_surface(self.picture.surface, 0, 0)
            cr.paint()
        if self.mascot and with_mascot:
            self.mascot.draw(cr)
        row = self.height // C - 1
        top = max(1, self.height // C - self.band)   # the monitor's fixed band
        for color, s in self.state.lines:
            if row < top:
                break
            write(cr, 0, row, s, color, BLUE)
            row -= 1

def main():
    root = Gdk.get_default_root_window()
    # nobody else puts a cursor on the root (the background and status line
    # inherit it); without this, the server's default X stays
    root.set_cursor(Gdk.Cursor.new_from_name(root.get_display(), 'default'))
    width, height = root.get_width(), root.get_height()
    state = State()
    GLib.timeout_add(500, state.sample_cpu)
    state.sample_tasks()
    background, status = Background(state, width, height), StatusLine(state, width)
    background.show_all()
    status.show_all()
    # xfwm4 theme, title font and cursor at this screen's scale; if the
    # resolution changes enough to change the scale, the process starts over in it
    GLib.idle_add(lambda: scale.apply_to_wm() or False)
    scale.follow(before=status.volume.close)
    palette.follow(before=status.volume.close)   # new palette (palette.py apply): starts over with it

    screen = Gdk.Screen.get_default()
    pending = []

    def apply():
        # Size from the XScreen (RandR already updated it), not from GDK's root
        # window: that only changes with the root's ConfigureNotify, which
        # arrives after the RRScreenChangeNotify that fires size-changed -- read
        # there, it still had the old size and the background stayed at
        # 1920x1080 on a 1280x1024 screen.
        with warnings.catch_warnings():  # get_width/height: deprecated, but they are the XScreen
            warnings.simplefilter('ignore')
            width, height = screen.get_width(), screen.get_height()
        if (width, height) != (background.get_size()[0], background.height):
            background.fit(width, height)
        if width != status.width:
            status.fit(width)
        pending.clear()
        return False

    def changed(*_):
        # xrandr, another monitor, a resolution switch: X tells us and both
        # windows cover the screen again (the frames and the rest don't depend
        # on this). Wait for the switch's events to settle and read once.
        if not pending:
            pending.append(GLib.timeout_add(300, apply))
    screen.connect('size-changed', changed)
    screen.connect('monitors-changed', changed)
    # and a slow check, in case some notice gets lost
    GLib.timeout_add_seconds(5, lambda: (changed(), True)[1])
    Gtk.main()

if __name__ == '__main__':
    main()
