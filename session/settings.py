#!/usr/bin/env python3
"""Settings: a DolDoc window to customize the session (Super+C).

The original has no such thing: there you edit the .HC files and recompile.
Here the choices live in ~/.config/templeos/theme.json (palette.py,
wallpaper.py, snow.py, mascot.py, fonts.py, sounds.py), and this window is one more way of writing
them, next to the zsh commands (Palette, Wallpaper, Snow, Mascot, Font, Sound) and to editing the file
by hand. Every choice applies right away, through those same programs, so
there is only one code path that writes and applies theme.json.

Up/Down or Tab pick the line, Left/Right the option, Enter or Space (or a
click) chooses it. Esc closes. Edits made elsewhere show up here within 2 s.

It is laid out from the screen, in TempleOS cells: at 4x on a small screen
the options wrap to the next line instead of going past the window.
"""
import json, os, subprocess, sys
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, GLib, Gio

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import palette, fonts, wallpaper, scale, emacs, sounds, snow, mascot
from doc import Doc, span, link
from text import C, BLUE, RED, WHITE, PURPLE, LTBLUE, to_glyphs

HERE = os.path.dirname(os.path.abspath(__file__))
IMAGES = ('.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp', '.tif', '.tiff')
LABEL = 12          # width of the label column ("Position:" plus margins)

def screen_cells():
    s = Gdk.Screen.get_default()
    return s.get_width() // C, s.get_height() // C

def short(path):
    home = os.path.expanduser('~')
    return '~' + path[len(home):] if path == home or path.startswith(home + '/') else path

def cut(text, width):
    """Text that fits in width cells, cut in the middle (the end of a path matters)."""
    if len(text) <= width:
        return text
    if width < 5:
        return text[:width]
    head = (width - 3) // 2
    return text[:head] + '...' + text[len(text) - (width - 3 - head):]

class Runner:
    """Runs the commands that apply, one at a time, without blocking the window.

    While one runs, only the last one asked for waits (pressing + five times
    quickly applies twice, not five times). done(ok, message) after each.
    """
    def __init__(self, done):
        self.done, self.busy, self.waiting = done, False, None

    def __call__(self, args):
        if self.busy:
            self.waiting = args
            return
        self.busy = True
        cmd = [sys.executable, os.path.join(HERE, args[0])] + list(args[1:])
        p = Gio.Subprocess.new(cmd, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        p.communicate_utf8_async(None, None, self._finished)

    def _finished(self, p, result):
        try:
            _, out, _ = p.communicate_utf8_finish(result)
            ok = p.get_exit_status() == 0
        except GLib.Error as e:
            ok, out = False, e.message
        self.busy = False
        lines = [l for l in (out or '').splitlines() if l.strip()]
        self.done(ok, lines[-1] if lines and not ok else '')
        if self.waiting:
            args, self.waiting = self.waiting, None
            self(args)

class Settings(Doc):
    def __init__(self, focus=0):
        cols, rows = screen_cells()
        # 62 columns if they fit; with the window frame, never past the screen
        self.width = max(30, min(62, cols - 4))
        self.short = rows < 36     # 4x on a small screen: no palette description
        super().__init__('Settings', self.width, min(30, rows - 4))
        # the cursor in each line, and the focused line, go by the line's label:
        # choosing a picture adds Filter/Fit/Position/Area in the middle, and
        # an index would then point at another line
        self.focus, self.focused, self.cursor = focus, None, {}
        self.event = sounds.NAMES[0]   # the event whose sound the Sound line shows
        self.message, self.message_color = '', LTBLUE
        self.run = Runner(self.applied)
        self.picker = None
        self.on_close = None
        self.add_events(Gdk.EventMask.SCROLL_MASK)
        self.seen = None
        self.build()
        GLib.timeout_add_seconds(2, self.watch)

    # ------------------------------------------------------------ state
    def watch(self):
        """theme.json changed elsewhere (Palette, Wallpaper, Font, an editor): redraws."""
        try:
            m = os.stat(palette.theme_file()).st_mtime_ns
        except OSError:
            m = None
        if m != self.seen:
            self.seen = m
            self.build()
        return True

    def read(self):
        try:
            theme = palette.read_theme()
        except (ValueError, OSError) as e:
            return None, str(e)
        return theme, ''

    # ------------------------------------------------------------ the lines
    def fields(self, theme):
        """The lines that take the focus: (section, label, value, options).

        options: [(text, action, chosen)]; value: text shown before them
        (the picture's name, the font) or None.
        """
        f = []
        every = palette.builtin()
        p = theme.get('palette', 'vga')
        f.append(('Colors', 'Palette', None,
                  [(name, lambda n=name: self.run(['palette.py', 'use', n]), name == p)
                   for name in every]))
        try:
            e = emacs.mode(theme)
        except ValueError:
            e = None
        f.append((None, 'Emacs', None,
                  [(text, lambda v=v: self.run(['palette.py', 'emacs', v]), v == e)
                   for v, text in (('follow', 'follows the palette'), ('keep', 'keeps its theme'))]))

        try:
            o = wallpaper.options(theme)
        except ValueError:
            o = dict(wallpaper.DEFAULTS, **(theme.get('wallpaper') or {}))
        image = o and o.get('image')
        f.append(('Wallpaper', 'Picture', short(image) if image else 'none (plain blue)',
                  [('Choose...', self.choose_picture, False)]
                  + ([('None', lambda: self.run(['wallpaper.py', 'none']), False)] if image else [])))
        if image:
            for key, valid in (('filter', wallpaper.FILTERS), ('fit', wallpaper.FITS),
                               ('position', wallpaper.POSITIONS), ('area', wallpaper.AREAS)):
                opt = '' if key == 'filter' else '--' + key
                f.append((None, key.capitalize(), None,
                          [(v, lambda v=v, opt=opt: self.run(
                              ['wallpaper.py', image] + ([opt, v] if opt else [v])), v == o.get(key))
                           for v in valid]))
        m = theme.get('monitor', 'compact')
        f.append((None, 'Monitor', None,
                  [(v, lambda v=v: self.run(['wallpaper.py', 'monitor', v]), v == m)
                   for v in wallpaper.MONITORS]))
        try:
            so = snow.options(theme)
        except ValueError:
            so = None
        now = so['amount'] if so else 'off'
        f.append((None, 'Snow', None,
                  [(v, lambda v=v: self.run(['snow.py', v]), v == now)
                   for v in ('off',) + tuple(snow.AMOUNTS)]))
        try:
            mo = mascot.options(theme)
        except ValueError:
            mo = None
        now = mo['name'] if mo else 'off'
        f.append((None, 'Mascot', None,
                  [(v, lambda v=v: self.run(['mascot.py', v]), v == now)
                   for v in ('off',) + tuple(mascot.available())]))

        try:
            chosen = fonts.compute(theme)
        except ValueError:
            chosen = fonts.applied()
        s = chosen['scale']
        f.append(('Fonts and sizes', 'Scale', None,
                  [(str(v), lambda v=v: self.run(['fonts.py', 'scale', str(v)]), v == s)
                   for v in ['auto'] + list(range(1, fonts.MAX_SCALE + 1))]))
        shown = {t: '%s, %d px' % (chosen[t]['font'], chosen[t]['size']) for t in fonts.TARGETS}
        for target in fonts.TARGETS:
            px = chosen[target]['size']
            # the same width in both lines, so their options line up
            f.append((None, target.capitalize(), shown[target].ljust(max(map(len, shown.values()))), [
                ('Smaller', lambda t=target, px=px: self.font_size(t, px - 1), False),
                ('Bigger', lambda t=target, px=px: self.font_size(t, px + 1), False),
                ('Font...', lambda t=target: self.choose_font(t), False)]))

        try:
            o = sounds.options(theme)
        except ValueError as e:
            f.append(('Sounds', 'Sounds', cut(str(e), self.width - LABEL - 1), []))
            return f
        f.append(('Sounds', 'Sounds', None,
                  [(v, lambda v=v: self.run(['sounds.py', v]), (v == 'on') == o['on'])
                   for v in ('on', 'off')]))
        vol = o['volume']
        f.append((None, 'Volume', '%2d' % vol, [
            ('Softer', lambda: self.sound_volume(vol - 2), False),
            ('Louder', lambda: self.sound_volume(vol + 2), False)]))
        f.append((None, 'Event', None,
                  [(e, lambda e=e: self.choose_event(e, o), e == self.event) for e in sounds.NAMES]))
        e = self.event
        f.append((None, 'Sound', sounds.describe(o[e]), [
            ('Test', lambda: self.test_sound(o[e], o), False),
            ('Choose...', lambda: self.choose_sound(e, o), False),
            ('Default', lambda: self.run(['sounds.py', e, 'default']), False),
            ('None', lambda: self.run(['sounds.py', e, 'none']), False)]))
        return f

    def build(self):
        theme, error = self.read()
        if theme is None:
            self.content = [[], [span(' theme.json has an error:', RED)],
                            *[[span(' ' + l, RED)] for l in self.wrap(error, self.width - 2)],
                            [], [span(' Fix it by hand; this window comes back by itself.', LTBLUE)]]
            self.swatches = []
            self.queue_draw()
            return
        self.items = self.fields(theme)
        labels = [item[1] for item in self.items]
        if self.focused in labels:
            self.focus = labels.index(self.focused)
        self.focus = min(self.focus, len(self.items) - 1)
        self.focused = labels[self.focus]
        lines, self.swatches, self.where = [[]], [], []
        for i, (section, label, value, options) in enumerate(self.items):
            if section:
                if len(lines) > 1:
                    lines.append([])
                lines.append([span(' ' + section, PURPLE)])
            focused = i == self.focus
            cur = self.cursor.setdefault(label, next((k for k, o in enumerate(options) if o[2]), 0))
            cur = self.cursor[label] = min(cur, len(options) - 1)
            head = [span('  '), span(label + ':', WHITE if focused else BLUE,
                                     lambda i=i: self.go(i), BLUE if focused else WHITE)]
            head.append(span(' ' * (LABEL - 3 - len(label))))
            line, col = head, LABEL
            if value is not None:          # the options follow it, wrapping if needed
                text = to_glyphs(cut(value, self.width - LABEL - 1)) + ' '
                line.append(span(text, BLUE))
                col += len(text)
            for k, (text, action, chosen) in enumerate(options):
                w = len(text) + 2
                if col + w > self.width:          # wraps under the options
                    lines.append(line)
                    line, col = [span(' ' * LABEL)], LABEL
                left, right = ('[', ']') if focused and k == cur else (' ', ' ')
                if chosen:
                    middle = span(text, WHITE, lambda i=i, k=k: self.pick(i, k), BLUE)
                else:
                    middle = link(text, lambda i=i, k=k: self.pick(i, k))
                line += [span(left, RED), middle, span(right, RED)]
                col += w
            lines.append(line)
            if label == 'Palette':
                self.palette_sample(lines, options[cur][0] if focused else
                                    next((o[0] for o in options if o[2]), None))
        lines += [[]] + [[span(' ' + l, self.message_color)]
                         for l in self.wrap(self.message, self.width - 2)]
        hint = 'Arrows move  Enter chooses  Esc closes'
        if not self.short:
            lines += [[], [span(' ' + cut(hint, self.width - 2), LTBLUE)]]
        self.content = lines
        self.set_default_size(self.width * C, (len(lines) + 1) * C)
        self.resize(self.width * C, (len(lines) + 1) * C)
        self.queue_draw()

    def palette_sample(self, lines, name):
        """The 16 colors of the palette under the cursor, and what it is."""
        every = palette.builtin()
        if name not in every:
            lines.append([span(' ' * LABEL + 'your own colors (theme.json)', LTBLUE)])
            return
        cell = 2 if LABEL + 32 <= self.width else 1
        self.swatches += [(LABEL + k * cell, len(lines), cell, c.lstrip('#'))
                          for k, c in enumerate(every[name]['colors'])]
        lines.append([])
        for l in [] if self.short else self.wrap(every[name]['description'], self.width - LABEL - 1):
            lines.append([span(' ' * LABEL + l, LTBLUE)])
        if palette.read_theme().get('colors'):
            lines.append([span(' ' * LABEL + '+ the "colors" swaps in theme.json', LTBLUE)])

    @staticmethod
    def wrap(text, width):
        out, line = [], ''
        for word in to_glyphs(text).split():
            if line and len(line) + 1 + len(word) > width:
                out.append(line)
                line = ''
            line = (line + ' ' + word).strip()
            while len(line) > width:
                out.append(line[:width])
                line = line[width:]
        return out + ([line] if line else [])

    def draw(self, w, cr):
        super().draw(w, cr)
        for col, row, n, hexa in self.swatches:
            cr.set_source_rgb(*(int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4)))
            cr.rectangle(col * C, row * C + C // 8, n * C, C - C // 4)
            cr.fill()
        return True

    # ------------------------------------------------------------ actions
    def say(self, text, color=LTBLUE):
        self.message, self.message_color = text, color
        self.build()

    def applied(self, ok, message):
        if ok:
            self.say('Applied. Saved in %s' % short(palette.theme_file()))
        else:
            self.say(message or 'It did not work.', RED)

    def go(self, i):
        self.focus = i % len(self.items)
        self.focused = self.items[self.focus][1]
        self.build()

    def pick(self, i, k):
        self.focus, self.focused = i, self.items[i][1]
        self.cursor[self.focused] = k
        self.say('Applying...')
        self.items[i][3][k][1]()

    def font_size(self, target, px):
        if not fonts.MIN_PX <= px <= fonts.MAX_PX:
            self.say('Sizes go from %d to %d px.' % (fonts.MIN_PX, fonts.MAX_PX), RED)
            return
        self.run(['fonts.py', target, str(px)])

    def choose_font(self, target):
        every = fonts.families(mono=target == 'terminal') or {}
        names = sorted(set(every.values()), key=str.lower)
        now = fonts.applied()[target]
        self.open_picker(Picker('Font', [(n, n, BLUE) for n in names],
                                lambda n: self.run(['fonts.py', target, n, str(now['size'])]),
                                start=now['font']))

    def sound_volume(self, v):
        if not 1 <= v <= sounds.VOLUME_MAX:
            self.say('The volume goes from 1 to %d.' % sounds.VOLUME_MAX, RED)
            return
        self.run(['sounds.py', 'volume', str(v)])

    def test_sound(self, value, o):
        if not value:
            self.say('This event is silent.')
        elif not o['on']:
            self.say('Sounds are off: turn them on above to hear it.')
        else:
            sounds.play_value(value, o)
            self.say('Playing %s' % sounds.describe(value))

    def choose_event(self, e, o):
        """Only picks which event the Sound line shows, and lets it be heard."""
        self.event = e
        self.cursor.pop('Sound', None)
        self.test_sound(o[e], o)

    def choose_sound(self, e, o):
        items = [('(silence)', 'none', LTBLUE)]
        items += [('%-9s %s' % (n, st), n, BLUE) for n, st in sounds.LIBRARY.items()]
        items += [(n, n, PURPLE) for n in sounds.songs()]
        now = o[e] or 'none'
        if now not in [it[1] for it in items]:      # notes of your own
            items.insert(1, (now, now, BLUE))
        self.open_picker(Picker('Sound: ' + e, items,
                                lambda v: self.run(['sounds.py', e, v]), start=now))

    def choose_picture(self):
        theme = palette.read_theme()
        image = (theme.get('wallpaper') or {}).get('image')
        folder = os.path.dirname(os.path.expanduser(image)) if image else ''
        for d in (folder, os.path.expanduser('~/Pictures'), os.path.expanduser('~')):
            if d and os.path.isdir(d):
                break

        def chosen(path):
            self.say('Applying... (a big picture takes a few seconds)')
            self.run(['wallpaper.py', path])
        self.open_picker(FilePicker(d, chosen, start=os.path.basename(image or '')))

    def open_picker(self, p):
        if self.picker:
            self.picker.destroy()
        self.picker = p
        p.connect('destroy', lambda *_: self.picker is p and setattr(self, 'picker', None))
        p.set_transient_for(self)
        self.get_application().add_window(p)
        p.show_all()

    def click(self, w, ev):
        if ev.button == 1:
            self.message = ''
        return super().click(w, ev)

    def key(self, _w, ev):
        k, shift = ev.keyval, bool(ev.state & Gdk.ModifierType.SHIFT_MASK)
        if not getattr(self, 'items', None):
            if k == Gdk.KEY_Escape:
                self.destroy()
            return True
        options = self.items[self.focus][3]
        if k == Gdk.KEY_Escape:
            self.destroy()
        elif k in (Gdk.KEY_Up, Gdk.KEY_ISO_Left_Tab) or (k == Gdk.KEY_Tab and shift):
            self.go(self.focus - 1)
        elif k in (Gdk.KEY_Down, Gdk.KEY_Tab):
            self.go(self.focus + 1)
        elif k in (Gdk.KEY_Left, Gdk.KEY_Right):
            self.cursor[self.focused] = (self.cursor[self.focused] + (1 if k == Gdk.KEY_Right else -1)) \
                % len(options)
            self.build()
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            self.pick(self.focus, self.cursor[self.focused])
        return True

class Picker(Doc):
    """A list to choose from, like the original's PopUpPickLst: arrows,
    PgUp/PgDn, Home/End, typing filters, Enter or a click chooses, Esc gives up."""
    def __init__(self, title, items, on_choose, start=''):
        cols, rows = screen_cells()
        self.width, self.height = max(24, min(56, cols - 6)), max(10, min(28, rows - 6))
        super().__init__(title, self.width, self.height)
        self.add_events(Gdk.EventMask.SCROLL_MASK)
        self.connect('scroll-event', self.scroll)
        self.on_choose = on_choose
        self.filter = ''
        self.load(items, start)

    def load(self, items, start=''):
        self.every, self.top = items, 0
        self.shown = items
        # the current one, otherwise the first entry that isn't "../"
        self.focus = next((i for i, it in enumerate(items) if it[1] == start or it[0] == start),
                          1 if len(items) > 1 and items[0][0] == '../' else 0)
        self.redo()

    def redo(self):
        f = self.filter.lower()
        self.shown = [it for it in self.every if f in it[0].lower()] if f else self.every
        self.focus = min(self.focus, max(0, len(self.shown) - 1))
        visible = self.height - 4
        if self.focus < self.top:
            self.top = self.focus
        elif self.focus >= self.top + visible:
            self.top = self.focus - visible + 1
        self.top = max(0, min(self.top, len(self.shown) - visible))
        find = 'Find: %s_' % self.filter if self.filter else 'Type to find'
        lines = [[span(' ' + cut(to_glyphs(find), self.width - 2), LTBLUE)], []]
        for i in range(self.top, min(len(self.shown), self.top + visible)):
            text, _, color = self.shown[i]
            text = ' ' + cut(to_glyphs(text), self.width - 2)
            text += ' ' * (self.width - len(text))
            fg, bg = (WHITE, BLUE) if i == self.focus else (color, WHITE)
            lines.append([span(text, fg, lambda i=i: self.choose(i), bg)])
        if not self.shown:
            lines.append([span(' (nothing)', LTBLUE)])
        more = len(self.shown) - self.top - visible
        lines += [[]] * (visible + 2 - len(lines) + 1)
        lines.append([span(' %d more below' % more if more > 0 else '', LTBLUE)])
        self.content = lines
        self.queue_draw()

    def choose(self, i):
        if 0 <= i < len(self.shown):
            self.focus = i
            if self.picked(self.shown[i][1]) is not False:
                self.destroy()

    def picked(self, value):
        """Return False to keep the list open (a folder in the FilePicker)."""
        self.on_choose(value)

    def scroll(self, _w, ev):
        d = {Gdk.ScrollDirection.UP: -3, Gdk.ScrollDirection.DOWN: 3}.get(ev.direction)
        if d is None and ev.direction == Gdk.ScrollDirection.SMOOTH:
            d = 3 if ev.delta_y > 0 else -3
        if d:
            self.top = max(0, self.top + d)
            self.focus = max(self.top, min(self.focus, self.top + self.height - 5))
            self.redo()
        return True

    def key(self, _w, ev):
        k, visible = ev.keyval, self.height - 4
        moves = {Gdk.KEY_Up: -1, Gdk.KEY_Down: 1, Gdk.KEY_Page_Up: -visible,
                 Gdk.KEY_Page_Down: visible, Gdk.KEY_Home: -len(self.shown), Gdk.KEY_End: len(self.shown)}
        if k == Gdk.KEY_Escape:
            if self.filter:
                self.filter = ''
                self.redo()
            else:
                self.destroy()
        elif k in moves:
            self.focus = max(0, min(len(self.shown) - 1, self.focus + moves[k]))
            self.redo()
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.choose(self.focus)
        elif k == Gdk.KEY_BackSpace:
            if self.filter:
                self.filter = self.filter[:-1]
                self.redo()
            else:
                self.back()
        else:
            ch = chr(Gdk.keyval_to_unicode(k) or 0)
            if ch.isprintable() and ch:
                self.filter += ch
                self.focus = 0
                self.redo()
        return True

    def back(self):
        pass

class FilePicker(Picker):
    """Pictures, folder by folder (the original's FileMgr, much smaller)."""
    def __init__(self, folder, on_choose, start=''):
        self.folder = folder
        super().__init__('Picture', self.list(folder), on_choose, start)
        self.set_title('Picture: ' + short(folder))

    def list(self, folder):
        try:
            names = sorted(os.listdir(folder), key=str.lower)
        except OSError:
            names = []
        names = [n for n in names if not n.startswith('.')]
        dirs = [(n + '/', os.path.join(folder, n), PURPLE) for n in names
                if os.path.isdir(os.path.join(folder, n))]
        pics = [(n, os.path.join(folder, n), BLUE) for n in names
                if n.lower().endswith(IMAGES) and os.path.isfile(os.path.join(folder, n))]
        up = [('../', os.path.dirname(folder), PURPLE)] if folder != '/' else []
        return up + dirs + pics

    def picked(self, path):
        if os.path.isdir(path):
            self.go_to(path)
            return False
        self.on_choose(path)

    def go_to(self, folder, start=''):
        old = self.folder
        self.folder, self.filter = folder, ''
        self.set_title('Picture: ' + short(folder))
        # going up, the cursor lands on the folder we came from
        self.load(self.list(folder), start or (os.path.basename(old) + '/'
                                               if os.path.dirname(old) == folder else ''))

    def back(self):
        if self.folder != '/':
            self.go_to(os.path.dirname(self.folder))

class App(Gtk.Application):
    """One window only: Super+C with it already open brings it to the front."""
    def __init__(self):
        super().__init__(application_id='org.templeos.Settings')
        self.window = None

    def do_activate(self):
        if self.window:
            self.window.present_with_time(Gdk.CURRENT_TIME)
            return
        # after a restart for a new scale, the focus stays on the same line
        a = sys.argv[1:]
        self.window = Settings(int(a[1]) if a[:1] == ['--focus'] and a[1:2] and a[1].isdigit() else 0)
        self.add_window(self.window)
        self.window.show_all()
        self.window.present_with_time(Gdk.CURRENT_TIME)
        # a new palette only changes the colors; a new scale changes the cell
        # size, and the window starts over in it (the choices are in theme.json)
        palette.follow(on_change=self.window.build)
        scale.follow(lambda: ['--focus', str(self.window.focus)])

if __name__ == '__main__':
    sys.exit(App().run([]))
