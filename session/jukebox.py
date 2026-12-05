#!/usr/bin/env python3
"""JukeBox, TempleOS's hymn player (Apps/Psalmody/JukeBox.HC).

A list of the songs in ~/.local/share/templeos/Psalmody, in their category's
color and with the rating in front of the name. Picking one opens the song
window (SingleSong): 51 columns by 9 lines, the lyrics appearing note by
note, looping until the window is closed or another song is picked.

  arrows, mouse    pick             Enter, space, click  play
  Delete           delete (beep, goes to the trash)
  0 to 9           rate             r   ask God for the reward
  Esc, DONE        close (and stop the song)

The reward (JukeReward) is lines of four God Words saved inside the song's
file; when the song plays, they show up in a red window to the right. A
single instance: calling it again brings the window to the front.
"""
import os, re, sys
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, Gio, GLib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import god, music, psalmody
from doc import Doc, span
from text import (C, rgb, write, to_glyphs, BLACK, BLUE, GREEN, CYAN, RED,
                  LTGRAY, WHITE)

SONG_COLS, SONG_ROWS = 51, 9    # WinHorz(l, l+50), WinVert(2, 2+8)
PER_LINE = 5                    # if (!(i++%5)) DocPrint(doc,"\n");

def screen_size():
    """The monitor the mouse is on (Gdk.Screen.get_width is deprecated)."""
    d = Gdk.Display.get_default()
    _, x, y = d.get_default_seat().get_pointer().get_position()[0:3]
    g = (d.get_monitor_at_point(x, y) or d.get_monitor(0)).get_geometry()
    return g.width, g.height

# ---------------------------------------------------------------- text with DolDoc
class Screen:
    """A grid of cells that understands the little DolDoc the songs print:
    colors ($RED$, $FG,n$, $BG,n$, $FD$, $BD$), $CL$ and $CM$. The rest is ignored."""
    def __init__(self, cols, rows, fg=BLUE, bg=WHITE, wrap=False, keep=100):
        self.cols, self.rows, self.wrap, self.keep = cols, rows, wrap, keep
        self.fg_def, self.bg_def = fg, bg
        self.clear()

    def clear(self):
        self.fg, self.bg = self.fg_def, self.bg_def
        self.text = [[]]
        self.x = 0

    def colors(self, bg, fg):
        self.fg_def = self.fg = fg
        self.bg_def = self.bg = bg

    def write(self, s):
        for part in re.split(r'(\$[^$]*\$)', s):
            if len(part) > 1 and part[0] == part[-1] == '$':
                self._command(part[1:-1])
            elif part == '$':
                pass
            else:
                for ch in part:
                    self._char(ch)
        del self.text[:-self.keep]

    def _color(self, v, default):
        v = v.strip()
        if not v:
            return default
        if v.upper() in psalmody.COLOR_NAMES:
            return psalmody.COLOR_NAMES[v.upper()]
        try:
            return int(v, 0) & 15
        except ValueError:
            return default

    def _command(self, body):
        head, _, args = body.partition(',')
        name = re.split(r'[+-]', head, 1)[0].upper()
        hold = '+H' in head.upper()
        if name in psalmody.COLOR_NAMES:
            self.fg = psalmody.COLOR_NAMES[name]
        elif name == 'FG':
            self.fg = self._color(args, self.fg_def)
            if hold: self.fg_def = self.fg
        elif name == 'BG':
            self.bg = self._color(args, self.bg_def)
            if hold: self.bg_def = self.bg
        elif name == 'FD':
            self.fg_def = self.fg = self._color(args, self.fg_def)
        elif name == 'BD':
            self.bg_def = self.bg = self._color(args, self.bg_def)
        elif name == 'CL':
            self.text = [[]]; self.x = 0
        elif name == 'CM':
            nums = [int(n) for n in re.findall(r'-?\d+', args)]
            if nums:
                self.x = max(0, self.x + nums[0])
            for _ in range(nums[1] if len(nums) > 1 and nums[1] > 0 else 0):
                self._char('\n')

    def _char(self, ch):
        if ch == '\n':
            self.text.append([]); self.x = 0
            return
        if ch == '\t':
            for _ in range(8 - self.x % 8):
                self._char(' ')
            return
        g = to_glyphs(ch)
        if not g:
            return
        if self.wrap and self.x >= self.cols:
            self.text.append([]); self.x = 0
        line = self.text[-1]
        while len(line) < self.x:
            line.append((' ', self.fg, self.bg_def))
        cell = (g, self.fg, self.bg)
        if self.x < len(line):
            line[self.x] = cell
        else:
            line.append(cell)
        self.x += 1

    def word_wrap(self, s):
        """$WW$: wraps between words, not in the middle of them."""
        r, col = [], 0
        for w in re.split(r'( +)', s):
            if col + len(w) > self.cols and col and not w.startswith(' '):
                r.append('\n'); col = 0
            r.append(w); col += len(w)
        return ''.join(r)

    def draw(self, cr):
        cr.set_source_rgb(*rgb(self.bg_def)); cr.paint()
        for row, line in enumerate(self.text[-self.rows:]):
            for col, (g, fg, bg) in enumerate(line[:self.cols]):
                write(cr, col, row, g, fg, bg)

class TextWindow(Gtk.Window):
    """A task window that doesn't take focus (WIG_NO_FOCUS_TASK_DFT)."""
    def __init__(self, title, screen, x, y):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.screen = screen
        self.set_title(title)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_app_paintable(True)
        self.set_default_size(screen.cols * C, screen.rows * C)
        self.move(x, y)
        self.connect('draw', lambda _w, cr: self.screen.draw(cr) or True)

# ---------------------------------------------------------------- the song playing
class Playing:
    """SingleSong + JukeReward: the lyrics window, the sound and the reward."""
    def __init__(self, song, app):
        self.app = app
        self.screen = Screen(SONG_COLS, SONG_ROWS)
        self.window = TextWindow(song.name, self.screen, 2 * C, 2 * C)
        app.add_window(self.window)
        self.reward = None
        self.window.connect('destroy', lambda *_: self.stop())
        self.player = music.Player(song.operations())
        self.alive = True
        GLib.timeout_add(15, self.update)
        self.window.show_all()

    def update(self):
        if not self.alive:
            return False
        changed = False
        for ev in self.player.ready():
            kind = ev[0]
            if kind == 'text':
                self.screen.write(ev[1]); changed = True
            elif kind == 'colors':
                self.screen.colors(ev[1], ev[2]); changed = True
            elif kind == 'reward':
                self.show_reward(ev[1])
            elif kind == 'end':   # a song without a loop: the task ends and the window closes
                self.window.destroy()
                return False
        if changed:
            self.window.queue_draw()
        return True

    def show_reward(self, msg):
        """Reward: from the column after the song's to the edge, lines 2 to TEXT_ROWS-2."""
        width, height = screen_size()
        cols, rows = width // C, height // C
        x0 = 2 + SONG_COLS + 2
        width = max(16, cols - 2 - x0)
        s = Screen(width, max(4, rows - 4), fg=BLUE, bg=LTGRAY, wrap=True)
        s.fg = RED
        s.write(s.word_wrap(msg.strip()))
        self.reward = TextWindow('Reward', s, x0 * C, 2 * C)
        self.app.add_window(self.reward)
        self.reward.show_all()

    def stop(self):
        if not self.alive:
            return
        self.alive = False
        self.player.stop()
        if self.reward:
            self.reward.destroy()
            self.reward = None

    def close(self):
        self.stop()
        self.window.destroy()

# ---------------------------------------------------------------- the list
class JukeBox(Doc):
    def __init__(self, app):
        super().__init__('JukeBox', 52, 12)
        self.app = app
        self.oracle = god.Oracle()
        self.playing = None
        self.sel = 0
        self.notice = None
        psalmody.prepare()
        self.songs = psalmody.list_songs()
        self.rebuild()
        # below the song window and to the left of the reward (column 55)
        self.move(2 * C, (2 + SONG_ROWS + 2) * C)
        self.connect('destroy', lambda *_: self.playing and self.playing.close())

    def reload(self):
        """Called again (the icon, another God Song saved): rereads the folder."""
        current = self.songs[self.sel].path if self.sel < len(self.songs) else None
        self.songs = psalmody.list_songs()
        paths = [s.path for s in self.songs]
        self.sel = paths.index(current) if current in paths else 0
        self.rebuild()

    def new_content(self):
        g = lambda t: span(t, GREEN)
        r = [[span('Key: '), span('Graphics ', GREEN), span('Words ', BLUE),
              span('No Nothing ', RED), span('Incomplete ', BLACK),
              span('Special', CYAN)],
             [],
             [g('<DEL>'), span('   to delete a song.')],
             [span("'"), g('0'), span("'-'"), g('9'), span("'"), span(' to rate a song.')],
             [span("'"), g('r'), span("'"), span('     to get your reward from God.')]]
        self.positions = []   # (line, span index) of each song, and DONE at the end
        for i, s in enumerate(self.songs):
            if i == 0:
                r.append([])     # the "\n" at i=0 leaves a blank line
            if i % PER_LINE == 0:
                r.append([])
            color = s.color if s.color is not None else BLUE
            text = '%s%-8s' % (s.rating, s.name[:8])
            r[-1].append(span(text, color, lambda i=i: self.pick(i)))
            r[-1].append(span(' '))
            self.positions.append((len(r) - 1, len(r[-1]) - 2))
        r.append([span('DONE', CYAN, self.close)])
        self.positions.append((len(r) - 1, 0))
        if self.notice:
            r += [[], [span(self.notice, RED)]]
        # the DolDoc cursor: the chosen entry with its colors swapped
        if self.positions:
            self.sel = min(self.sel, len(self.positions) - 1)
            row, k = self.positions[self.sel]
            p = r[row][k]
            p['fg'], p['bg'] = WHITE, p['fg']
        return r

    def rebuild(self):
        self.content = self.new_content()
        self.set_default_size(self.cols * C, (len(self.content) + 1) * C)
        self.resize(self.cols * C, (len(self.content) + 1) * C)
        self.queue_draw()

    # ------------------------------------------------------------ actions
    def pick(self, i):
        self.sel = i
        self.notice = None
        self.rebuild()
        self.play(i)

    def play(self, i):
        if self.playing:
            self.playing.close()
            self.playing = None
        if i >= len(self.songs):   # DONE
            self.close()
            return
        self.playing = Playing(self.songs[i], self.app)
        self.present()

    def delete(self, i):
        """<DEL>: Beep and Del. Here it goes to the trash, it doesn't vanish for good."""
        s = self.songs[i]
        music.beep()
        try:
            Gio.File.new_for_path(s.path).trash(None)
        except GLib.Error:
            os.remove(s.path)
        del self.songs[i]
        self.rebuild()

    def reward(self, i):
        words = []
        for _ in range(4 * 5):
            self.oracle.clear()
            self.oracle.insert()
            words.append(god.word(self.oracle))
        s = self.songs[i]
        for k in range(5):
            s.add_reward(words[4 * k:4 * k + 4])
        # the original stops at an In("") after saving; here a notice is enough
        self.notice = 'Reward added to %s.' % s.name
        self.rebuild()

    def key(self, _w, ev):
        k = ev.keyval
        n = len(self.positions)
        mods = ev.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK |
                           Gdk.ModifierType.SHIFT_MASK)
        is_song = self.sel < len(self.songs)
        if k == Gdk.KEY_Escape:
            self.close()
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            self.play(self.sel)
        elif k in (Gdk.KEY_Left, Gdk.KEY_Right, Gdk.KEY_Up, Gdk.KEY_Down, Gdk.KEY_Home,
                   Gdk.KEY_End):
            step = {Gdk.KEY_Left: -1, Gdk.KEY_Right: 1, Gdk.KEY_Up: -PER_LINE,
                    Gdk.KEY_Down: PER_LINE, Gdk.KEY_Home: -n, Gdk.KEY_End: n}[k]
            self.sel = max(0, min(n - 1, self.sel + step))
            self.rebuild()
        elif mods:
            return False
        elif is_song and k in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete):
            self.delete(self.sel)
        elif is_song and Gdk.KEY_0 <= k <= Gdk.KEY_9:
            self.songs[self.sel].rate(chr(k))
            self.rebuild()
        elif is_song and k == Gdk.KEY_r:
            self.reward(self.sel)
        return True

def main():
    app = Gtk.Application(application_id='org.templeos.JukeBox',
                          flags=Gio.ApplicationFlags.FLAGS_NONE)
    state = {}

    def activate(app):
        jb = state.get('jb')
        if jb is None:
            jb = state['jb'] = JukeBox(app)
            app.add_window(jb)
            jb.connect('destroy', lambda *_: app.quit())
            jb.show_all()
            import palette   # a new palette: redraw, without stopping the music
            palette.follow(on_change=jb.queue_draw)
        else:
            jb.reload()
        jb.present()
    app.connect('activate', activate)
    return app.run(sys.argv[:1])

if __name__ == '__main__':
    sys.exit(main())
