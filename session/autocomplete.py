#!/usr/bin/env python3
"""TempleOS's AutoComplete for the session's terminal (Adam/AutoComplete/).

In the original a task looks at the word under the cursor of the focused
document and shows, in a window in the corner (ACDocRst(51,13): column 51,
line 13), the "Word:", up to 10 known words that start with it (F01..F10,
the most used first) and 10 dictionary words from it on, in alphabetical
order (0..9). Ctrl+F1..F10 and Ctrl+0..9 replace the word with the chosen
one; Ctrl+Shift+0..9 show the definition. Ctrl+Shift+F1..F10, which in the
original jump to the word's source code, open here its file, script or man
page in the reader.

Here the one who knows the word is zsh (session/autocomplete.zsh): at each
key it asks this process through a Unix socket, and the process answers the
list and shows the window, only while that terminal is focused. The "known"
words are the ones in zsh's history (how many times they show up) and the
names in the current folder. The dictionary is the original's (ACWords.DATA
and ACDefs.DATA, Webster's of 1913), read from iso-extracted/; without it,
/usr/share/dict/words, without definitions.

Protocol, one line per request, fields separated by TAB:
  Q window folder history word  ->  F1..F10 (sep. 0x1F) 0x1E dic0..dic9
  D word                        ->  opens the definition; answers "ok"
  E window                      ->  hides the window (line accepted)
  L target                      ->  opens the reader at MP:name or LF:/file
                                    (Ctrl+Shift+F1..F10, see autocomplete.zsh)
"""
import bisect, collections, heapq, os, re, socket, struct, subprocess, sys
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gtk, Gdk, GLib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import x11
from doc import Doc, span
from text import C, ROOT, BLUE, GREEN, PURPLE, RED, LTGRAY, rgb, write, to_glyphs

N = 10                       # AC_FILLINS_NUM and ACD_FILLINS_NUM
WIDTH = 29                   # columns: from the original's 51 to 79
DIC = os.path.join(ROOT, 'iso-extracted', 'Adam', 'AutoComplete')
BLOCK = 0x4000               # ACD_BLK_SIZE
WORD, DEF, PRON, CLASS, EXTRA = 1, 2, 3, 4, 5   # ACD_*_CHAR
H, V, TL, TR, BL, BR = '\x02', '\x04', '\x06', '\x08', '\x0a', '\x0c'

def address():
    folder = os.environ.get('XDG_RUNTIME_DIR') or '/tmp'
    screen = ''.join(c for c in os.environ.get('DISPLAY', '') if c.isalnum()) or 'x'
    return os.path.join(folder, 'templeos-ac-%d-%s.sock' % (os.getuid(), screen))

# ---------------------------------------------------------------- dictionary
class Dictionary:
    def __init__(self):
        self.words, self.keys, self.blocks = [], [], []
        path = os.path.join(DIC, 'ACWords.DATA')
        if os.path.exists(path):
            self.read_original(open(path, 'rb').read())
        elif os.path.exists('/usr/share/dict/words'):
            ws = sorted({l.strip() for l in open('/usr/share/dict/words', errors='replace')
                         if l.strip()}, key=str.upper)
            self.words, self.blocks = ws, [None] * len(ws)
        self.keys = [w.upper() for w in self.words]
        self.defs = os.path.join(DIC, 'ACDefs.DATA')

    def read_original(self, d):
        # ACDWordsLoad(): [0x01] word NUL block(U16), in StrICmp order
        i, n = 0, len(d)
        while i < n:
            if d[i] == WORD:
                i += 1
            end = d.find(b'\0', i)
            if end < 0:
                break
            if end > i:
                self.words.append(d[i:end].decode('latin1'))
                self.blocks.append(struct.unpack_from('<H', d, end + 1)[0])
                i = end + 3
            else:
                i += 3

    def from_word(self, word):
        """ACDWordPtAt(): the N words from where `word` would go."""
        if not word or not self.words:
            return []
        i = bisect.bisect_left(self.keys, word.upper())
        return self.words[i:i + N]

    def definition(self, word):
        """ACDDefsGet(): pronunciation, class and definitions, as lines (color, text)."""
        try:
            i = self.words.index(word)
        except ValueError:
            return None
        block = self.blocks[i]
        if block is None or not os.path.exists(self.defs):
            return None
        with open(self.defs, 'rb') as f:
            f.seek(block * BLOCK)
            buf = f.read(2 * BLOCK)
        target = word.upper().encode('latin1', 'replace')
        # All the word's entries (Webster's has one per sense), in order
        lines, n, p = [], 0, 0
        while True:
            p = buf.find(bytes([WORD]), p)
            if p < 0:
                break
            end = buf.find(b'\0', p + 1)
            if end < 0:
                break
            nxt = buf.find(bytes([WORD]), end)
            if buf[p + 1:end].upper() == target:
                kind = None
                if lines:
                    lines.append((BLUE, ''))
                for part in re.split(rb'([\x02-\x05])', buf[end + 1:nxt if nxt > 0 else len(buf)]):
                    if len(part) == 1 and 2 <= part[0] <= 5:
                        kind = part[0]
                        continue
                    t = part.split(b'\0')[0].decode('latin1').strip()
                    if not t:
                        continue
                    if kind == PRON:
                        lines.append((PURPLE, t))
                    elif kind == CLASS:
                        lines.append((GREEN, t))
                    elif kind == DEF:
                        n += 1
                        lines.append((BLUE, '%d. %s' % (n, t)))
                    else:
                        lines.append((BLUE, t))
            elif lines:
                break   # already past its entries
            if nxt < 0:
                break
            p = nxt
        return lines or None

# ---------------------------------------------------------------- local words
WORD_RE = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.\-]*')

class Local:
    """Words from zsh's history (counted) and from the current folder."""
    def __init__(self):
        self.hist, self.hist_mtime, self.hist_file = collections.Counter(), None, None
        self.folder, self.folder_mtime, self.names = None, None, []
        self.sorted = []

    def check(self, history, folder):
        changed = False
        try:
            m = os.stat(history).st_mtime if history else None
        except OSError:
            m = None
        if history != self.hist_file or m != self.hist_mtime:
            self.hist_file, self.hist_mtime = history, m
            self.hist = collections.Counter()
            if m is not None:
                with open(history, 'rb') as f:
                    for l in f:
                        l = l.decode('utf-8', 'replace')
                        if l.startswith(': ') and ';' in l:  # EXTENDED_HISTORY
                            l = l.split(';', 1)[1]
                        self.hist.update(WORD_RE.findall(l))
            changed = True
        try:
            m = os.stat(folder).st_mtime if folder else None
        except OSError:
            m = None
        if folder != self.folder or m != self.folder_mtime:
            self.folder, self.folder_mtime = folder, m
            try:
                self.names = os.listdir(folder) if m is not None else []
            except OSError:
                self.names = []
            changed = True
        if changed:
            count = collections.Counter(self.hist)
            for n in self.names:
                count[n] += 1
            self.count = count
            self.sorted = sorted(count)

    def starting_with(self, word):
        """The N most used that start with `word` (MemCmp: case matters)."""
        if not word:
            return []
        i = bisect.bisect_left(self.sorted, word)
        j = bisect.bisect_left(self.sorted, word + '\U0010ffff')
        cands = [w for w in self.sorted[i:j] if w != word]
        return heapq.nlargest(N, cands, key=lambda w: self.count[w])

# ---------------------------------------------------------------- windows
class Window(Doc):
    """The AutoComplete window: light gray with blue text (ACDocRst)."""
    def __init__(self):
        super().__init__('AutoComplete', WIDTH, 3, x=0, y=0)
        self.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        self.set_decorated(False)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_resizable(False)
        self.text_lines = []

    def show_words(self, word, local, dic):
        L = [[(PURPLE, 'Word:'), (BLUE, to_glyphs(word))]]
        for i, w in enumerate(local):
            L.append([(GREEN, 'F%02d ' % (i + 1)), (BLUE, to_glyphs(w))])
        for i, w in enumerate(dic):
            L.append([(GREEN, '%d ' % i), (BLUE, to_glyphs(w))])
        self.text_lines = L
        self.rows = len(L) + 2
        w, h = self.cols * C, self.rows * C
        self.set_size_request(w, h)
        self.resize(w, h)
        screen = Gdk.Screen.get_default()
        self.move(screen.get_width() - w, 13 * C)
        self.queue_draw()
        if not self.get_visible():
            self.show_all()

    def draw(self, _w, cr):
        cols = self.cols
        cr.set_source_rgb(*rgb(LTGRAY)); cr.paint()
        title = ' AutoComplete '
        write(cr, 0, 0, TL + H + title + H * (cols - 3 - len(title)) + TR, BLUE, LTGRAY)
        for row, parts in enumerate(self.text_lines, 1):
            write(cr, 0, row, V, BLUE, LTGRAY)
            col = 1
            for color, t in parts:
                t = t[:cols - 1 - col]
                write(cr, col, row, t, color, LTGRAY)
                col += len(t)
            write(cr, cols - 1, row, V, BLUE, LTGRAY)
        write(cr, 0, self.rows - 1, BL + H * (cols - 2) + BR, BLUE, LTGRAY)
        return True

class Definition(Doc):
    """Ctrl+Shift+digit: the definition in a document window (Esc closes)."""
    def __init__(self, word, lines):
        cols = 60
        content = [[span(' ' + to_glyphs(word), RED)], []]
        import textwrap
        for color, t in lines or [(BLUE, 'No definition.')]:
            for l in textwrap.wrap(to_glyphs(t), cols - 2) or ['']:
                content.append([span(' ' + l, color)])
        super().__init__(word, cols, min(len(content) + 1, 40), content)
        self.show_all()
        self.present()

# ---------------------------------------------------------------- Ctrl+F1..F10
def free_ctrl_f():
    """Takes Ctrl+F1..F10 away from the session's xfwm4, where they switch
    workspaces, so they reach the terminal. Removes the property (-r): xfwm4
    ignores an empty value and keeps the shortcut. Only the ones still at the
    default (workspace_N_key); Super+1..4 and Ctrl+Alt+arrows keep switching
    workspaces. Runs after xfwm4 starts, because on a new xfconf the shortcuts
    library copies the defaults at startup. TEMPLEOS_AC_CTRL_F=0 leaves
    xfwm4's shortcuts as they are."""
    if os.environ.get('TEMPLEOS_AC_CTRL_F', '1') == '0':
        return False
    for n in range(1, 11):
        p = '/xfwm4/custom/<Primary>F%d' % n
        cmd = ['xfconf-query', '-c', 'xfce4-keyboard-shortcuts', '-p', p]
        try:
            v = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
            if re.fullmatch(r'workspace_\d+_key', v):
                subprocess.run(cmd + ['-r'], timeout=5)
        except (OSError, subprocess.TimeoutExpired) as e:
            print('autocomplete: xfconf-query:', e, file=sys.stderr)
            break
    return False

# ---------------------------------------------------------------- service
class Service:
    def __init__(self):
        self.dic = Dictionary()
        self.local = Local()
        self.window = Window()
        self.owner = None   # WINDOWID of the terminal that asked last
        path = address()
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(path)
        os.chmod(path, 0o600)
        self.sock.listen(16)
        self.sock.setblocking(False)
        GLib.io_add_watch(self.sock.fileno(), GLib.IO_IN, self.accept)
        GLib.timeout_add(250, self.check_focus)
        GLib.timeout_add_seconds(3, free_ctrl_f)
        GLib.timeout_add_seconds(20, free_ctrl_f)

    def accept(self, *_):
        try:
            con, _ = self.sock.accept()
        except BlockingIOError:
            return True
        con.setblocking(False)
        state = {'buf': b''}
        GLib.io_add_watch(con.fileno(), GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                          self.read, con, state)
        return True

    def read(self, _fd, cond, con, state):
        try:
            data = con.recv(65536)
        except BlockingIOError:
            return True
        except OSError:
            data = b''
        if not data:
            con.close()
            return False
        state['buf'] += data
        while b'\n' in state['buf']:
            line, state['buf'] = state['buf'].split(b'\n', 1)
            try:
                resp = self.request(line.decode('utf-8', 'replace').split('\t'))
            except Exception as e:  # a crooked request doesn't bring the service down
                print('autocomplete:', e, file=sys.stderr)
                resp = ''
            try:
                con.sendall(resp.encode('utf-8') + b'\n')
            except OSError:
                con.close()
                return False
        return True

    def request(self, c):
        if c[0] == 'Q' and len(c) >= 5:
            window, folder, history, word = c[1], c[2], c[3], c[4]
            self.local.check(history, folder)
            local = self.local.starting_with(word)
            dic = self.dic.from_word(word)
            self.owner = int(window) if window.isdigit() else None
            if word and self.focused():
                self.window.show_words(word, local, dic)
            else:
                self.window.hide()
            return '\x1f'.join(local) + '\x1e' + '\x1f'.join(dic)
        if c[0] == 'D' and len(c) >= 2:
            Definition(c[1], self.dic.definition(c[1]))
            return 'ok'
        if c[0] == 'E':
            self.window.hide()
            return 'ok'
        if c[0] == 'L' and len(c) >= 2 and c[1][:3] in ('MP:', 'LF:'):
            # Ctrl+Shift+F1..F10: the reader in a process of its own, like the Help
            subprocess.Popen([sys.executable, os.path.join(HERE, 'reader.py'), c[1]],
                             start_new_session=True, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return 'ok'
        return ''

    def focused(self):
        return self.owner is not None and x11.active_window() == self.owner

    def check_focus(self):
        # the terminal lost focus: the window goes away, like the original's with the task
        if self.window.get_visible() and not self.focused():
            self.window.hide()
        return True

if __name__ == '__main__':
    import scale, palette
    Service()
    scale.follow()   # zsh reconnects by itself on the next request
    palette.follow()
    Gtk.main()
