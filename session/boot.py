#!/usr/bin/env python3
"""Boot screen: the text the original's kernel writes before the desktop.

Kernel/KMain.HC, after LBts(&sys_run_level,RLf_RAW), writes straight to the
screen with RawPutChar (Kernel/Display.HC): white on black, 8x8 font, with no
color or DolDoc commands (DrvRep's $FG$ vanish), tab to the next column that
is a multiple of 8. The order is its own:

    TempleOS V5.030   <date and time the kernel was compiled>
    Enable IRQ's
    DskChg(':');
    Defined Drives:   (DrvRep, Kernel/BlkDev/DskDrv.HC)
    MultiCore Start
    Loading Compiler

and then StartOS.HC compiles the rest quietly until the desktop shows up.
Here the data is Linux's: the build date of the running kernel and the
mounted disks, with letters as in the prompt (C: is the root).

The window stays above everything until background.py shows up (and a
minimum time, so it can be read), at most MAXIMUM_S. A click closes it
earlier. TEMPLEOS_BOOT=0 in session.conf turns it off.
"""
import datetime, email.utils, json, os, subprocess, sys, time

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, GLib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from text import C, BLACK, WHITE, write, to_glyphs
import x11

VERSION = 5.030     # sys_os_version, Kernel/KGlbls.HC
MINIMUM_S = 2.2     # time to read it; the original takes about that in a VM
MAXIMUM_S = 12

# DefineLstLoad("ST_DRV_TYPES", ...) in Kernel/KDefine.HC; what the original
# doesn't know comes out with the Linux name in capitals, like its own
FS = {'vfat': 'FAT32', 'ntfs': 'NTFS', 'ntfs3': 'NTFS', 'iso9660': 'ISO9660'}
# ST_BLKDEV_TYPES
TRANSPORT = {'sata': 'ATA', 'ata': 'ATA', 'pata': 'ATA', 'nvme': 'NVME', 'usb': 'USB',
             'scsi': 'ATA', 'mmc': 'MMC', 'virtio': 'VIRTIO'}

def kernel_date():
    """sys_compile_time: here, when the running Linux kernel was compiled."""
    try:
        v = open('/proc/sys/kernel/version').read()
        # "#1 SMP PREEMPT_DYNAMIC Tue, 24 Nov 2026 04:08:01 +0000"
        parts = v.split()
        for i in range(len(parts)):
            try:
                return email.utils.parsedate_to_datetime(' '.join(parts[i:])).astimezone()
            except (TypeError, ValueError, IndexError):
                continue
    except OSError:
        pass
    return datetime.datetime.now()

def sectors(name, field):
    try:
        return int(open('/sys/class/block/%s/%s' % (name, field)).read()) * 512
    except (OSError, ValueError):
        return None

def disks():
    """Mounted filesystems, the root first (it's letter C, the boot's ':')."""
    try:
        r = subprocess.run(['lsblk', '-J', '-o',
                            'NAME,FSTYPE,MODEL,TRAN,MAJ:MIN,TYPE,MOUNTPOINTS,PKNAME,PARTN'],
                           capture_output=True, text=True, timeout=3)
        tree = json.loads(r.stdout)['blockdevices']
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return []
    found = []

    def walk(nodes, parent):
        for n in nodes:
            n['_parent'] = parent
            points = [p for p in (n.get('mountpoints') or []) if p and p != '[SWAP]']
            if points and n.get('fstype') and n.get('type') not in ('loop', 'rom', 'zram'):
                n['_point'] = '/' if '/' in points else sorted(points)[0]
                found.append(n)
            walk(n.get('children') or [], n)
    walk(tree, None)
    found.sort(key=lambda n: n['_point'] != '/')   # stable: the rest follows lsblk

    def of_disk(n, field):
        while n is not None:
            if n.get(field):
                return n[field]
            n = n['_parent']
        return ''

    out = []
    for i, n in enumerate(found[:24]):
        # %C is the letter; the boot mark (':') the original only uses in
        # other commands' DrvRep, here the root already is C
        letter = chr(ord('C') + i)
        fs = FS.get(n['fstype'], n['fstype'].upper())
        kind = TRANSPORT.get(of_disk(n, 'tran'), 'UNKNOWN')
        try:
            major, minor = (int(x) for x in n['maj:min'].split(':'))
        except (KeyError, ValueError):
            major = minor = 0
        unit = int(n.get('partn') or 0)
        # "%C %-8Z %-10Z %04X %04X %02X": letter, filesystem, device kind,
        # the two ATA ports and the unit. No ports on Linux: the device's
        # major and minor, and the partition number.
        out.append('%s %-8s %-10s %04X %04X %02X' % (letter, fs[:8], kind, major, minor, unit))
        model = of_disk(n, 'model').strip()
        if model:
            out.append('Model#:%s' % model)
        start = sectors(n['name'], 'start') or 0
        size = sectors(n['name'], 'size') or 0
        out.append('%016X-%016X' % (start, start + max(size, 1) - 1))
    return out

def boot_text():
    """The lines, each with how long the original would take until the next."""
    d = kernel_date()
    lines = [('TempleOS V%5.3f\t%s %s' % (VERSION, d.strftime('%m/%d/%y'), d.strftime('%H:%M:%S')), 0),
             ('', 0.25),                 # TimersInit, IntsInit
             ("Enable IRQ's", 0.2),      # Busy(2000), IntInit2, TimeCal, BlkDevsInitAll
             ("DskChg(':');", 0.05),
             ('', 0), ('Defined Drives:', 0)]
    lines += [(l, 0.02) for l in disks()]
    lines += [('Home Dir:"C:/Home"', 0.15),
              ('MultiCore Start', 0), ('', 0.25),
              ('Loading Compiler', 0)]
    return lines

def expand_tab(s):
    """Like RawPutChar: one space and more until the column is a multiple of 8."""
    r = ''
    for ch in s:
        if ch == '\t':
            r += ' '
            while len(r) % 8:
                r += ' '
        else:
            r += ch
    return r

def background_up():
    """Whether background.py already painted the screen once: it puts its PID
    in this root property. Being in the window list isn't enough, the first
    painting may take more than a second. The PID has to be of a live
    background.py: the property is left over from a previous session on the same X."""
    for pid in x11.get_property(x11.ROOT, '_TEMPLEOS_BACKGROUND_PAINTED')[:1]:
        try:
            return b'background.py' in open('/proc/%d/cmdline' % pid, 'rb').read()
        except OSError:
            pass
    return False

class Boot(Gtk.Window):
    def __init__(self, lines):
        # POPUP = override-redirect: xfwm4 neither frames nor touches it
        super().__init__(type=Gtk.WindowType.POPUP)
        self.set_app_paintable(True)
        self.pending = [(expand_tab(t), wait) for t, wait in lines]
        self.written = []
        self.start = time.monotonic()
        self.ready_at = None
        self.cover_screen()
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect('button-press-event', lambda *_: Gtk.main_quit())
        self.connect('draw', self.draw)
        GLib.idle_add(self.next_line)
        GLib.timeout_add(100, self.check)

    def cover_screen(self):
        screen = Gdk.Screen.get_default()
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            w, h = screen.get_width(), screen.get_height()
        self.move(0, 0)
        self.resize(w, h)
        self.set_default_size(w, h)

    def next_line(self):
        if not self.pending:
            return False
        text, wait = self.pending.pop(0)
        self.written.append(text)
        self.queue_draw()
        if self.pending:
            GLib.timeout_add(max(1, int(wait * 1000)), self.next_line)
        return False

    def check(self):
        # A new app window or xfwm4's frame come in on top: back to the top
        if self.get_window():
            self.get_window().raise_()
        self.cover_screen()   # the resolution may change in the middle of the boot
        now = time.monotonic() - self.start
        if self.ready_at is None and not self.pending and background_up():
            self.ready_at = now
        # a moment after the background shows up, so it has already painted
        if (self.ready_at is not None and now >= max(MINIMUM_S, self.ready_at + 0.4)) \
                or now >= MAXIMUM_S:
            Gtk.main_quit()
            return False
        return True

    def draw(self, _w, cr):
        cr.set_source_rgb(0, 0, 0)
        cr.paint()
        rows = self.get_allocated_height() // C
        visible = self.written[-rows:] if rows > 0 else []
        for i, t in enumerate(visible):
            if t:
                write(cr, 0, i, to_glyphs(t), WHITE, BLACK)
        return True

def main():
    if '--text' in sys.argv:   # without a window, for checking
        for t, _ in boot_text():
            print(expand_tab(t))
        return
    Boot(boot_text()).show_all()
    Gtk.main()

if __name__ == '__main__':
    main()
