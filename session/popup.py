"""What the status line's small windows share (volume.py, network.py).

One instance per window (Gtk.Application): clicking the field again with the
window open closes it, like a panel's menu. The window opens right below the
field (--at X, in screen pixels), refreshes by itself every few seconds while
open, and closes with Esc.
"""
import sys
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, GLib

from doc import Doc, span, link
from text import C, BLUE, RED, WHITE, PURPLE, LTBLUE, to_glyphs

def text(s, color=BLUE, action=None):
    """A span of plain text (to_glyphs: accents and Unicode to the font's glyphs)."""
    return span(to_glyphs(s), color, action)

def ref(s, action):
    return link(to_glyphs(s), action)

def cut(s, n):
    return s if len(s) <= n else s[:max(0, n - 3)] + '...'

class Popup(Doc):
    TITLE, COLS, REFRESH_S = '', 40, 2

    def __init__(self, x):
        screen = Gdk.Screen.get_default()
        self.cols = min(self.COLS, screen.get_width() // C - 2)
        super().__init__(self.TITLE, self.cols, 4)
        x = max(0, min(x, screen.get_width() - (self.cols + 2) * C))
        self.move(x, C)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self.add_events(Gdk.EventMask.SCROLL_MASK)
        self.connect('scroll-event', self.on_scroll)
        self.refresh()
        GLib.timeout_add_seconds(self.REFRESH_S, lambda: (self.refresh(), True)[1])

    def refresh(self):
        self.content = self.lines()
        rows = len(self.content) + 1
        self.set_default_size(self.cols * C, rows * C)
        self.resize(self.cols * C, rows * C)
        self.queue_draw()

    def soon(self):
        """After an action: the sound server or NetworkManager takes a moment."""
        GLib.timeout_add(200, lambda: self.refresh() or False)

    def lines(self):
        return []

    def on_scroll(self, _w, ev):
        return True

class App(Gtk.Application):
    def __init__(self, ident, window_class):
        super().__init__(application_id=ident)
        self.window_class, self.window = window_class, None

    def do_activate(self):
        if self.window:      # the field clicked again: closes
            self.window.destroy()
            return
        a = sys.argv[1:]
        x = int(a[1]) if a[:1] == ['--at'] and a[1:2] and a[1].lstrip('-').isdigit() else 0
        self.window = self.window_class(x)
        self.add_window(self.window)
        self.window.connect('destroy', lambda *_: setattr(self, 'window', None))
        self.window.show_all()
        self.window.present_with_time(Gdk.CURRENT_TIME)

def run(ident, window_class):
    # the --at argument is ours, not GApplication's
    sys.exit(App(ident, window_class).run([sys.argv[0]]))
