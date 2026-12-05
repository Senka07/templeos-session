"""Psalmody songs: reading, rating and saving them, like the original JukeBox.

A song is a HolyC program (`Apps/Psalmody/Examples/*.HC`): a Song() function
with Play("notes", "wo\\0rds") inside a `while`. There's no HolyC compiler
here; `Song` recognizes what Psalmody writes and what Terry's songs use:
Play(), loose text between quotes, music.tempo, music.stacatto_factor,
MusicSettingsRst, Fs->text_attr and the loop. Whatever has DrawIt (the "has
graphics" ones) plays and shows the lyrics, but without the drawing.

The first line is a comment with the rating and the category (Doc/Tips.DD):
"//9 has words". The third character is the rating, from 0 to 9.

The file is a DolDoc document: the text up to the first NUL, then the
sprites' binary data. Everything saved here only touches the text and keeps
the bytes of the rest.
"""
import os, re, shutil

from text import ROOT

COLOR_NAMES = {n: i for i, n in enumerate(
    'BLACK BLUE GREEN CYAN RED PURPLE BROWN LTGRAY DKGRAY LTBLUE LTGREEN LTCYAN LTRED '
    'LTPURPLE YELLOW WHITE'.split())}

FOLDER = os.path.join(os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'),
                      'templeos', 'Psalmody')
EXAMPLES = os.path.join(ROOT, 'data', 'psalmody')

# category -> color in the JukeBox (BLACK incomplete, GREEN graphics, BLUE words,
# CYAN special, RED no nothing), in the order the original tests them
CATEGORIES = [('incomplete', 'BLACK'), ('has graphics', 'GREEN'), ('has words', 'BLUE'),
              ('special', 'CYAN'), ('no nothing', 'RED')]

def prepare():
    """Install.HC creates ~/Psalmody. Here it starts with the ISO's songs,
    so that rating and deleting work on them as on your own."""
    if not os.path.isdir(FOLDER):
        os.makedirs(FOLDER)
        for n in sorted(os.listdir(EXAMPLES)):
            if n.endswith('.HC'):
                shutil.copy(os.path.join(EXAMPLES, n), os.path.join(FOLDER, n))
    return FOLDER

def list_songs():
    r = []
    for n in sorted(os.listdir(FOLDER), key=str.lower):
        path = os.path.join(FOLDER, n)
        if n.endswith('.HC') and os.path.isfile(path):
            try:
                s = Song(path)
            except OSError:
                continue
            if 'Play(' in s.text:   # FileOcc("Play(",...): the rest isn't a song
                r.append(s)
    return r

# ---------------------------------------------------------------- reading
def _parts(path):
    data = open(path, 'rb').read()
    i = data.find(b'\0')
    if i < 0:
        return data.decode('latin1'), b''
    return data[:i].decode('latin1'), data[i:]

def _strip_doldoc(t):
    """What the compiler sees: $$ becomes $, the other DolDoc commands vanish."""
    return re.sub(r'\$\$|\$[^$\n]*\$', lambda m: '$' if m.group() == '$$' else '', t)

TOKEN = re.compile(r'''
    (?P<com>//[^\n]*|/\*.*?\*/)
  | (?P<str>"(?:\\.|[^"\\])*")
  | (?P<chr>'(?:\\.|[^'\\])*')
  | (?P<name>[A-Za-z_]\w*(?:(?:->|\.)[A-Za-z_]\w*)*)
  | (?P<num>\d+\.?\d*|\.\d+)
  | (?P<space>\s+)
  | (?P<op><<|.)
''', re.S | re.X)

_ESC = {'n': '\n', 't': '\t', '0': '\0', '"': '"', "'": "'", '\\': '\\', 'd': '$', 'r': ''}

def _literal(s):
    s = s[1:-1]
    return re.sub(r'\\(x[0-9A-Fa-f]{1,2}|.)',
                  lambda m: chr(int(m.group(1)[1:], 16)) if m.group(1)[0] == 'x'
                  else _ESC.get(m.group(1), m.group(1)), s)

def _tokens(t):
    r = []
    for m in TOKEN.finditer(t):
        k = m.lastgroup
        if k in ('com', 'space'):
            continue
        r.append((k, m.group()))
    return r

def _matching(toks, i, opening, closing):
    """Index of the `closing` that matches the `opening` at toks[i]."""
    n = 0
    for j in range(i, len(toks)):
        if toks[j][1] == opening:
            n += 1
        elif toks[j][1] == closing:
            n -= 1
            if n == 0:
                return j
    return len(toks)

def _color(name):
    return COLOR_NAMES.get(name.upper())

def _ops(toks):
    """Operations of a piece of Song()'s body. Returns (before, loop):
    `loop` is None if there's no while."""
    ops, i, start = [], 0, True
    while i < len(toks):
        k, v = toks[i]
        nxt = toks[i + 1][1] if i + 1 < len(toks) else ''
        if v == 'while' and nxt == '(':
            j = _matching(toks, i + 1, '(', ')')
            if j + 1 < len(toks) and toks[j + 1][1] == '{':
                end = _matching(toks, j + 1, '{', '}')
                loop, _ = _ops(toks[j + 2:end])
                return ops, loop
            i = j + 1
            continue
        if v == 'Play' and nxt == '(':
            end = _matching(toks, i + 1, '(', ')')
            args, current = [], []
            for kk, vv in toks[i + 2:end]:
                if vv == ',':
                    args.append(current); current = []
                elif kk == 'str':
                    current.append(_literal(vv))
            args.append(current)
            notes = ''.join(args[0]) if args and args[0] else ''
            words = None
            if len(args) > 1 and args[1]:
                words = [w.replace('\x1f', ' ') for w in ''.join(args[1]).split('\0')]
            ops.append(('play', notes, words))
            i = end + 1
        elif k == 'str' and start:
            parts = []
            while i < len(toks) and toks[i][0] == 'str':
                parts.append(_literal(toks[i][1])); i += 1
            ops.append(('text', ''.join(parts)))
        elif v == 'MusicSettingsRst':
            ops.append(('reset',)); i += 1
        elif v in ('music.tempo', 'music.stacatto_factor') and nxt == '=':
            j = i + 2
            sign = -1 if j < len(toks) and toks[j][1] == '-' else 1
            j += sign < 0
            if j < len(toks) and toks[j][0] == 'num':
                ops.append(('tempo' if v == 'music.tempo' else 'staccato',
                            sign * float(toks[j][1])))
            i = j + 1
        elif v == 'Fs->text_attr' and nxt == '=':
            # Fs->text_attr=BACKGROUND<<4+FOREGROUND;
            end = i + 2
            while end < len(toks) and toks[end][1] != ';':
                end += 1
            names = [vv for kk, vv in toks[i + 2:end] if kk == 'name']
            if len(names) == 2 and None not in map(_color, names):
                ops.append(('colors', _color(names[0]), _color(names[1])))
            i = end
        else:
            i += 1
        start = v in (';', '{', '}') or (k == 'name' and v in ('try', 'else', 'do'))
    return ops, None

class Song:
    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)[:-3]   # FileExtRem
        self.text, self.binary = _parts(path)
        first = self.text.split('\n', 1)[0]
        self.rating = first[2] if len(first) > 2 and first[2].isdigit() else '0'
        self.color = None
        for cat, color in CATEGORIES:
            if cat in first:
                self.color = COLOR_NAMES[color]
                break
        self._program = None

    # ------------------------------------------------------------ program
    def program(self):
        """(reward, before, loop) of the text as the compiler sees it."""
        if self._program is None:
            t = _strip_doldoc(self.text)
            reward = None
            m = re.search(r'CallExtStr\s*\(\s*"JukeReward"\s*,', t)
            if m:
                toks = _tokens(t[m.end():])
                end = _matching([('op', '(')] + toks, 0, '(', ')') - 1
                reward = ''.join(_literal(v) for k, v in toks[:end] if k == 'str')
            before, loop = [], None
            m = re.search(r'\bSong\s*\(\s*\)\s*\{', t)
            if m:
                toks = _tokens(t[m.end() - 1:])
                body = toks[1:_matching(toks, 0, '{', '}')]
                before, loop = _ops(body)
            self._program = (reward, before, loop)
        return self._program

    def operations(self):
        """Generator for the Player: the start once, the loop forever."""
        reward, before, loop = self.program()
        if reward:
            yield ('reward', reward)
        yield from before
        if loop and any(op[0] == 'play' for op in loop):
            while True:
                yield from loop

    # ------------------------------------------------------------ saving
    def _write(self, text):
        tmp = self.path + '.tmp'
        with open(tmp, 'wb') as f:
            f.write(text.encode('latin1', 'replace') + self.binary)
        os.replace(tmp, self.path)
        self.text = text
        self._program = None

    def rate(self, digit):
        """JBPutKey '0'-'9': the third character of the first line."""
        first, _, rest = self.text.partition('\n')
        if len(first) < 3:
            return
        self._write(first[:2] + digit + first[3:] + '\n' + rest)
        self.rating = digit

    def add_reward(self, words):
        """JBPutKey 'r': a Reward1/Reward2 tree with CallExtStr("JukeReward",...)
        right after the first line; each 'r' adds a line of words."""
        line = '"%s "\n' % ' '.join(words)
        t = self.text
        if '$TR,"Reward1"$' not in t:
            first, _, rest = t.partition('\n')
            t = (first + '\n'
                 '\n$TR,"Reward1"$\n'
                 '$ID,2$CallExtStr("JukeReward",""\n'
                 '$TR,"Reward2"$\n'
                 '$ID,2$\n'
                 '$ID,-2$\n'
                 ');\n$ID,-2$\n' + rest)
        i = t.index('$TR,"Reward2"$\n$ID,2$\n') + len('$TR,"Reward2"$\n$ID,2$\n')
        end = t.index('$ID,-2$\n);', i)
        t = t[:end] + line + t[end:]
        self._write(t)

def save_song(st):
    """Saves a God Song the way PsmSaveSong does: one Play() per piece.

    `st` is a+a+b+b (god.song): each piece becomes a Play(). Returns the name.
    """
    prepare()
    n = 1
    while os.path.exists(os.path.join(FOLDER, 'God%d.HC' % n)):
        n += 1
    name = 'God%d' % n
    pieces = [st]
    for la in range(1, len(st) // 2 + 1):   # finds a and b in a+a+b+b
        a, rest = st[:la], st[2 * la:]
        if st[la:2 * la] == a and len(rest) % 2 == 0 and \
                rest[:len(rest) // 2] == rest[len(rest) // 2:]:
            b = rest[:len(rest) // 2]
            pieces = [a, a, b, b] if b else [a, a]
            break
    body = ''.join('\tPlay("%s");\n' % p for p in pieces)
    text = ('//0 no nothing\n'
            'U0 Song()\n'
            '{\n'
            'Fs->task_end_cb=&SndTaskEndCB;\n'
            'MusicSettingsRst;\n'
            'music.tempo= 2.500;\n'
            'music.stacatto_factor= 0.900;\n'
            'try {\n'
            'while (!ScanKey) {\n' + body +
            '}\n'
            '} catch\n'
            'PutExcept;\n'
            'Snd;\n'
            '}\n'
            '\n'
            'Song;\n')
    with open(os.path.join(FOLDER, name + '.HC'), 'w', encoding='latin1') as f:
        f.write(text)
    return name
