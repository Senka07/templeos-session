"""DolDoc without an interface: reads a TempleOS document and lays the page out in cells.

It follows the original where it matters, in Adam/DolDoc:
  DocInit.HC       commands, flags and what each one has by default
  DocRecalc.HC     tab width, $ID$, trees, the colors of each kind, sprites
  DocHighlight.HC  source code colors
  DocLink.HC       link kinds (FI, FA, FF, FL, MN, HI, BF...)

Left out is what only makes sense with the system running: macros ($MA$,
$BT$), forms ($DA$, $CB$, $LS$), music ($SO$), $HC$ (HTML) and the editor.
"""
import os, re

# Kernel: BLACK BLUE GREEN CYAN RED PURPLE BROWN LTGRAY DKGRAY LTBLUE LTGREEN
# LTCYAN LTRED LTPURPLE YELLOW WHITE
COLORS = {n: i for i, n in enumerate(
    'BLACK BLUE GREEN CYAN RED PURPLE BROWN LTGRAY DKGRAY LTBLUE LTGREEN '
    'LTCYAN LTRED LTPURPLE YELLOW WHITE'.split())}
BLUE, WHITE = COLORS['BLUE'], COLORS['WHITE']
# DOC_COLOR_* in Kernel/KernelA.HH
ALT, LINK, MACRO, ANCHOR, TREE = (COLORS[c] for c in ('LTGRAY', 'RED', 'LTBLUE', 'DKGRAY', 'PURPLE'))
COMMENT, BIN, STR_CONST = COLORS['GREEN'], COLORS['LTGREEN'], COLORS['BROWN']
SYM_FUN, SYM_CLASS, SYM_DEFINE, SYM_GLOBAL, SYM_KEYWORD, SYM_REG = (
    COLORS[c] for c in ('PURPLE', 'LTBLUE', 'CYAN', 'LTCYAN', 'BLUE', 'LTRED'))

UNDERLINE, BLINK, INVERT = 1, 2, 4  # cell attribute bits
SOURCE_EXT = ('.HC', '.HH', '.IN', '.PRJ')  # FILEMASK_SRC: highlighting on
TEXT_EXT = SOURCE_EXT + ('.DD', '.TXT', '.MAP')
MAX_TEXT_LINES = 3000

# Offensive content: the reader doesn't open these.
BLOCKED = {'adam/god/hsnotes.dd', 'demo/acctexample/personalnotes.dd'}

KEYWORDS = set('''if else switch start end case default break goto return
    do while for class union public extern import try catch lock asm reg noreg
    no_warn sizeof offset lastclass interrupt haserrcode argpop noargpop
    _extern _import nowarn U0 I0 U8 I8 Bool U16 I16 U32 I32 U64 I64 F64
    include define help_index help_file ifdef ifndef ifaot ifjit endif exe'''.split())
REGISTERS = set('''RAX RCX RDX RBX RSP RBP RSI RDI R8 R9 R10 R11 R12 R13 R14 R15
    EAX ECX EDX EBX ESP EBP ESI EDI AX CX DX BX SP BP SI DI AL CL DL BL AH CH DH BH
    CS DS ES SS FS GS RIP RFLAGS'''.split())

# ---------------------------------------------------------------- parsing
class Command:
    __slots__ = ('name', 'on', 'off', 'tag', 'args', 'nums', 'line')

    def has(self, flag):
        return flag in self.on

    def target(self):
        return self.args.get('A') or self.tag or ''

class Text:
    __slots__ = ('text', 'line')

    def __init__(self, text, line):
        self.text, self.line = text, line

def _command_end(t, i):
    """Position of the $ that closes the command. Quotes protect $ and commas."""
    quoted, n = False, len(t)
    while i < n:
        c = t[i]
        if quoted:
            if c == '\\':
                i += 1
            elif c == '"':
                quoted = False
        elif c == '"':
            quoted = True
        elif c == '$':
            return i
        i += 1
    return -1

def _parts(s):
    """Splits at the top-level arguments (outside quotes)."""
    r, current, quoted, i, n = [], [], False, 0, len(s)
    while i < n:
        c = s[i]
        if quoted and c == '\\' and i + 1 < n:
            current.append(s[i:i + 2]); i += 2; continue
        if c == '"':
            quoted = not quoted
        if c == ',' and not quoted:
            r.append(''.join(current)); current = []
        else:
            current.append(c)
        i += 1
    r.append(''.join(current))
    return r

_ESCAPES = {'n': '\n', 't': '\t', '"': '"', '\\': '\\', '$': '$', "'": "'", '0': ''}

def _text_of(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        return re.sub(r'\\(.)', lambda m: _ESCAPES.get(m[1], m[1]), s[1:-1], flags=re.S)
    return s

def _command(body, line):
    parts = _parts(body)
    m = re.match(r'([A-Za-z_][A-Za-z0-9_]*)((?:[+-][A-Za-z0-9]+)*)$', parts[0].strip())
    if not m:
        return None
    c = Command()
    c.name, c.line, c.tag, c.args, c.nums = m[1], line, None, {}, []
    flags = re.findall(r'([+-])([A-Za-z0-9]+)', m[2])
    c.on = {f for s, f in flags if s == '+'}
    c.off = {f for s, f in flags if s == '-'}
    for p in parts[1:]:
        k = re.match(r'\s*([A-Z][A-Z0-9]*)\s*=(.*)$', p, re.S)
        if k:
            c.args[k[1]] = _text_of(k[2])
        elif p.lstrip().startswith('"'):
            if c.tag is None:
                c.tag = _text_of(p)
        else:
            c.nums.append(p.strip())
    return c

def parse(t):
    """DolDoc text into a list of Text and Command. $$ is a literal dollar sign."""
    r, i, n, line = [], 0, len(t), 1
    def put(s):
        nonlocal line
        if s:
            if r and isinstance(r[-1], Text) and '\n' not in r[-1].text[-1:]:
                r[-1].text += s
            else:
                r.append(Text(s, line))
            line += s.count('\n')
    while i < n:
        j = t.find('$', i)
        if j < 0:
            put(t[i:]); break
        put(t[i:j])
        k = _command_end(t, j + 1)
        if k < 0:      # never closed: it's just a dollar sign
            put(t[j:]); break
        body = t[j + 1:k]
        if not body:
            put('$')
        else:
            c = _command(body, line)
            if c:
                r.append(c)
            line += body.count('\n')
        i = k + 1
    return r

def _num(s, default=0):
    try:
        return int(s, 0)
    except (TypeError, ValueError):
        return default

def _color(c, default):
    if not c.nums or not c.nums[0]:
        return default
    v = c.nums[0].strip()
    return COLORS.get(v, _num(v, default) & 15)

# ---------------------------------------------------------------- files
class Document:
    def __init__(self, title, text, bins=None, plain=False, source=False, path=None):
        self.title, self.bins, self.source, self.path = title, bins or {}, source, path
        self.parts = [Text(text, 1)] if plain else parse(text)
        self.trees = self._trees()

    def _trees(self):
        """{index of the $TR$: (first_hidden, last_hidden, collapsed_by_default)}.

        As in DocRecalc.HC: what the tree hides starts at the first $ID$ after
        it and goes to the $ID$ that brings the indentation back.
        """
        r, p = {}, self.parts
        for i, c in enumerate(p):
            if not (isinstance(c, Command) and c.name == 'TR'):
                continue
            start = i + 1
            while start < len(p) and not (isinstance(p[start], Command) and p[start].name in ('ID', 'TR')):
                start += 1
            if start == len(p) or p[start].name == 'TR':
                r[i] = (0, -1, 'C' not in c.off)
                continue
            base = current = 0
            k = start
            while k < len(p):
                q = p[k]
                if isinstance(q, Command) and q.name == 'ID':
                    current = _num(q.nums[0] if q.nums else '') if 'LX' in q.on else current + _num(q.nums[0] if q.nums else '')
                    if current <= base:
                        break
                k += 1
            r[i] = (start, min(k, len(p) - 1), 'C' not in c.off)
        return r

    def open_to(self, idx, opened):
        """Opens the trees that hide part idx."""
        for tr, (start, end, _) in self.trees.items():
            if start <= idx <= end:
                opened[tr] = True

    def part_at_line(self, n):
        last = 0
        for i, q in enumerate(self.parts):
            if q.line > n:
                break
            last = i
        return last

    def part_with(self, needle, occurrence=1):
        seen = 0
        for i, q in enumerate(self.parts):
            text = q.text if isinstance(q, Text) else (q.tag or '')
            if isinstance(q, Command) and q.name == 'AN':
                text = '%s %s' % (q.tag or '', q.args.get('A', ''))
            seen += text.count(needle)
            if needle in text and seen >= occurrence:
                return i
        return None

class Error(Exception):
    pass

def iso_root():
    return os.environ.get('TEMPLEOS_ISO') or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'iso-extracted')

def resolve(name, base=None):
    """A TempleOS name ('::/Doc/X.DD', 'C:/...', '~/x', relative) into (file, relative)."""
    root = iso_root()
    name = name.strip()
    name = re.sub(r'^(?:[A-Za-z]:|:)?:?/', '', name) if re.match(r'^(?:[A-Za-z]:/|::/|/)', name) else name
    if name.startswith('~/'):
        # The ISO's /Home is empty: the files are at the root and in the account example
        rest = name[2:]
        name = next((p + rest for p in ('Home/', '', 'Demo/AcctExample/')
                     if os.path.exists(os.path.join(root, p + rest))), 'Home/' + rest)
    elif base and not os.path.isabs(name):
        attempt = os.path.join(os.path.dirname(base), name)
        if os.path.exists(os.path.join(root, attempt)):
            name = attempt
    name = os.path.normpath(name)
    if name.endswith('.Z'):
        name = name[:-2]
    if name.startswith('..') or os.path.isabs(name):
        raise Error('Bad path: ' + name)
    current = root
    for part in name.split('/'):  # case-insensitive, like RedSea
        if not os.path.isdir(current):
            raise Error('Not found: ::/' + name)
        found = next((x for x in sorted(os.listdir(current)) if x.lower() == part.lower()), None)
        if found is None:
            raise Error('Not found: ::/' + name)
        current = os.path.join(current, found)
    if os.path.isdir(current):
        raise Error('Is a folder: ::/' + name)
    return current, os.path.relpath(current, root)

_cache = {}

def open_doc(name, base=None):
    path, rel = resolve(name, base)
    if rel in _cache:
        return _cache[rel]
    if rel.lower() in BLOCKED:
        raise Error('Not available here: ::/' + rel)
    ext = os.path.splitext(path)[1].upper()
    if ext not in TEXT_EXT:
        raise Error('Not a document: ::/' + rel)
    d = open(path, 'rb').read()
    if ext == '.TXT' and d.count(b'\n') > MAX_TEXT_LINES:  # the Bible: 100 thousand lines
        d = b'\n'.join(d.split(b'\n', MAX_TEXT_LINES)[:MAX_TEXT_LINES]) + b'\n\n[...]\n'
    i = d.find(b'\0')
    text, bins = d.decode('latin1') if i < 0 else d[:i].decode('latin1'), {}
    if i >= 0:
        p = i + 1
        while p + 16 <= len(d):
            num = int.from_bytes(d[p:p + 4], 'little')
            size = int.from_bytes(d[p + 8:p + 12], 'little')
            bins[num] = d[p + 16:p + 16 + size]
            p += 16 + size
    doc = Document('/' + rel, text, bins, plain=ext == '.TXT',
                   source=ext in SOURCE_EXT, path=rel)
    _cache[rel] = doc
    return doc

# ---------------------------------------------------------------- index
class Index:
    """Symbol table and #help_index, which the original's compiler keeps in memory.

    It comes from the .MAP files and from a scan of the code's definitions.
    """
    DEF_FUNCTION = re.compile(
        r'^(?:(?:public|extern|_extern|import|_import|interrupt|argpop|noargpop|haserrcode|static)\s+)*'
        r'[A-Za-z_]\w*\s*\*{0,3}\s*([A-Za-z_]\w*)\s*\(')
    DEF_CLASS = re.compile(r'^(?:public\s+)?(?:class|union)\s+([A-Za-z_]\w*)')
    DEF_DEFINE = re.compile(r'^#define\s+([A-Za-z_]\w*)')
    DEF_GLOBAL = re.compile(r'^(?:public\s+|extern\s+)*[A-Z]\w*\s*\*{0,3}\s*([A-Za-z_]\w*)\s*(?:[;=\[,])')

    def __init__(self):
        self.place, self.kind, self.help, self.help_files = {}, {}, {}, {}
        root = iso_root()
        for folder, _, names in os.walk(root):
            for name in sorted(names):
                if name.upper().endswith(('.HC', '.HH')):
                    self._scan(os.path.join(folder, name), os.path.relpath(os.path.join(folder, name), root))
        # The .MAP files have the exact position and win over the scan
        for m in ('Kernel/Kernel.MAP', 'Compiler/Compiler.MAP'):
            try:
                t = open(os.path.join(root, m), 'rb').read().decode('latin1')
            except OSError:
                continue
            for s, a, n in re.findall(r'\$LK,"([^"]+)",A="FL:::/([^,"]+),(\d+)"\$', t):
                self.place[s] = (a, int(n))

    def _scan(self, path, rel):
        index, inside = '', False
        with open(path, 'rb') as f:
            raw = f.read()
        end = raw.find(b'\0')
        lines = (raw if end < 0 else raw[:end]).decode('latin1').split('\n')
        for n, l in enumerate(lines, 1):
            m = 'DefineLstLoad' in l and re.search(r'DefineLstLoad\("(\w+)"', l)
            if m:  # the ST_* lists the documents cite
                self.place.setdefault(m[1], (rel, n))
            if l[:1] == '{':     # inside a function or class nothing is a global definition
                inside = True
            elif l[:1] == '}':
                inside = False
            if inside or not l or l[0] in ' \t/}{':
                continue
            if l.startswith('#help_index'):
                m = re.search(r'"([^"]*)"', l)
                index = m[1] if m else ''
                continue
            if l.startswith('#help_file'):
                m = re.search(r'"([^"]*)"', l)
                if m and index:
                    self.help_files.setdefault(index, []).append(m[1])
                continue
            for rx, kind in ((self.DEF_DEFINE, SYM_DEFINE), (self.DEF_CLASS, SYM_CLASS),
                             (self.DEF_FUNCTION, SYM_FUN), (self.DEF_GLOBAL, SYM_GLOBAL)):
                m = rx.match(l)
                if m and m[1] not in KEYWORDS:
                    self.place.setdefault(m[1], (rel, n))
                    # Highlighting looks at adam_task's table: only the system,
                    # not the demos and apps, which define globals like x, y and dc.
                    if rel.split('/')[0] in ('Kernel', 'Adam', 'Compiler') and len(m[1]) > 2:
                        self.kind.setdefault(m[1], kind)
                    if index and kind != SYM_GLOBAL:
                        for i in index.split(';'):
                            self.help.setdefault(i.strip(), {}).setdefault(m[1], (rel, n))
                    break

    def help_page(self, name):
        """The equivalent of DocHelpIdx: a page with what is under that #help_index."""
        children = sorted(k for k in self.help if k.startswith(name + '/'))
        lines = ['$WW,1$$FG,5$$TX+CX,"Help Index: %s"$$FG$\n' % name]
        for f in self.help_files.get(name, []):
            lines.append('$LK,"%s",A="FI:%s"$' % (f, f))
        if children:
            lines += ['', '$FG,2$Sections:$FG$']
            lines += ['$LK,"%s",A="HI:%s"$' % (c, c) for c in children]
        items = self.help.get(name, {})
        if items:
            lines += ['', '$FG,2$Symbols:$FG$']
            for s in sorted(items, key=str.lower):
                a, n = items[s]
                lines.append('$LK,"%s",A="FL:::/%s,%d"$' % (s, a, n))
        if not (children or items):
            return None
        return Document('Help Index: ' + name, '\n'.join(lines) + '\n')

_index = None

def index():
    global _index
    if _index is None:
        _index = Index()
    return _index

# ---------------------------------------------------------------- code highlighting
class Highlight:
    """DocHighlight's state machine: None = the text's normal color."""
    NORMAL, LINE, BLOCK, QUOTE1, QUOTE2 = range(5)

    def __init__(self, symbols):
        self.symbols, self.state, self.depth, self.parens, self.braces = symbols, 0, 0, 0, 0

    def word_color(self, w):
        if w in KEYWORDS:
            return SYM_KEYWORD
        if w in REGISTERS:
            return SYM_REG
        return self.symbols.get(w)

    def colors(self, s):
        r, i, n = [], 0, len(s)
        while i < n:
            c = s[i]
            e = self.state
            if e == self.LINE:
                r.append(COMMENT)
                if c == '\n':
                    self.state = self.NORMAL
                i += 1
            elif e == self.BLOCK:
                if s.startswith('/*', i):
                    self.depth += 1; r += [COMMENT] * 2; i += 2
                elif s.startswith('*/', i):
                    self.depth -= 1; r += [COMMENT] * 2; i += 2
                    if self.depth <= 0:
                        self.state = self.NORMAL
                else:
                    r.append(COMMENT); i += 1
            elif e in (self.QUOTE1, self.QUOTE2):
                r.append(STR_CONST)
                if c == '\\' and i + 1 < n:
                    r.append(STR_CONST); i += 2; continue
                if c == ("'" if e == self.QUOTE1 else '"'):
                    self.state = self.NORMAL
                i += 1
            elif c.isalnum() or c == '_':
                k = i
                while k < n and (s[k].isalnum() or s[k] == '_'):
                    k += 1
                r += [self.word_color(s[i:k])] * (k - i)
                i = k
            elif s.startswith('//', i):
                self.state = self.LINE; r += [COMMENT] * 2; i += 2
            elif s.startswith('/*', i):
                self.state = self.BLOCK; self.depth = 1; r += [COMMENT] * 2; i += 2
            else:
                color = None
                if c == "'":
                    self.state, color = self.QUOTE1, STR_CONST
                elif c == '"':
                    self.state, color = self.QUOTE2, STR_CONST
                elif c == '(':
                    self.parens += 1
                    color = ALT if (self.parens - 1) & 1 else None
                elif c == ')':
                    self.parens -= 1
                    color = ALT if self.parens & 1 else None
                elif c == '{':
                    self.braces += 1
                    color = ALT if (self.braces - 1) & 1 else None
                elif c == '}':
                    self.braces -= 1
                    color = ALT if self.braces & 1 else None
                r.append(color)
                i += 1
        return r

# ---------------------------------------------------------------- page
class Page:
    """lines[n] = list of None or (glyph, fg, bg, attributes, link, sy)."""

    def __init__(self):
        self.lines = [[]]
        self.sprites = []   # (column, line, bin number, link)
        self.links = []     # ('target', text) | ('tree', index) | ('macro', text)
        self.anchors = {}
        self.marks = {}     # part index -> line
        self.blink = False
        self.max_width = 0

    def line_text(self, n):
        return ''.join(chr(c[0]) if c else ' ' for c in self.lines[n])

    def link_start(self, ident):
        for n, l in enumerate(self.lines):
            for col, c in enumerate(l):
                if c and c[4] == ident:
                    return n, col
        for col, n, _, lk in self.sprites:
            if lk == ident:
                return n, max(col, 0)
        return None

def layout(doc, width, opened=None):
    """Does DocRecalc's job for a document in a window `width` columns wide."""
    opened = opened or {}
    page = Page()
    fg_default, bg_default = BLUE, WHITE
    fg, bg = fg_default, bg_default
    ww = hl = False
    if doc.source:
        hl = True
    bk = iv = ul = False
    indent = lm = sy = 0
    rm = None
    col = row = 0
    highlight = None
    borders = []

    def start():
        return indent + lm

    def right():
        # Column where the line ends. $RM$ is absolute in DocRecalc.HC; the
        # window may be narrower, and never less than a piece of text.
        d = width if rm is None else min(width, rm + 1)
        return max(start() + 8, d)

    def current_line():
        while len(page.lines) <= row:
            page.lines.append([])
        return page.lines[row]

    def wrap():
        nonlocal row, col
        l = page.lines[row]
        s = start()
        limit = right()
        k = len(l) - 1
        while k > s and not (l[k] and l[k][0] == 32):
            k -= 1
        if k > s:
            rest = l[k + 1:]
            del l[k:]
        else:  # a single word, longer than the line
            rest = l[limit:]
            del l[limit:]
        row += 1
        col = s
        new = current_line()
        new[:0] = [None] * max(0, col - len(new))
        for j, c in enumerate(rest):
            pos = col + j
            if pos >= len(new):
                new.extend([None] * (pos + 1 - len(new)))
            new[pos] = c
        col += len(rest)

    def put(ch, color, back, attr, lk):
        nonlocal col
        l = current_line()
        if col < 0:
            col = 0
        if col >= len(l):
            l.extend([None] * (col + 1 - len(l)))
        l[col] = (ch, color, back, attr, lk, sy)
        col += 1
        if ww and col > right():
            wrap()

    def attributes(c=None):
        a = (UNDERLINE if ul else 0) | (BLINK if bk else 0) | (INVERT if iv else 0)
        if c is not None:
            if 'UL' in c.on: a |= UNDERLINE
            if 'UL' in c.off: a &= ~UNDERLINE
            if 'BK' in c.on: a |= BLINK
            if 'IV' in c.on: a |= INVERT
        if a & BLINK:
            page.blink = True
        return a

    def write(s, color, back, attr, lk=-1, colors=None):
        nonlocal col, row
        for i, ch in enumerate(s):
            o = ord(ch)
            if o == 10:
                row += 1
                col = start()
                current_line()
            elif o == 13 or o == 5:   # 5 is the cursor position saved in the file
                pass
            elif o == 9:
                while True:
                    put(32, color, back, attr, lk)
                    if col % 8 == 0:
                        break
            else:
                if o == 31:           # CH_SHIFT_SPACE
                    o = 32
                put(o, (colors[i] if colors and colors[i] is not None else color), back, attr, lk)

    def align(c, n):
        nonlocal col
        if 'CX' in c.on:
            col = max(0, (width - n) // 2)
        elif 'RX' in c.on:
            col = max(0, width - n)
        elif 'LX' in c.on:
            col = 0

    parts = doc.parts
    i, total = 0, len(parts)
    while i < total:
        p = parts[i]
        page.marks[i] = row
        if isinstance(p, Text):
            colors = None
            if hl:
                if highlight is None:
                    highlight = Highlight(index().kind)
                colors = highlight.colors(p.text)
            write(p.text, fg, bg, attributes(), colors=colors)
            i += 1
            continue
        n = p.name
        if n == 'FG':
            fg = _color(p, fg_default)
        elif n == 'BG':
            bg = _color(p, bg_default)
        elif n == 'FD':
            fg_default = _color(p, fg_default); fg = fg_default
        elif n == 'BD':
            bg_default = _color(p, bg_default); bg = bg_default
        elif n in COLORS:   # $RED$ is the same as $FG,RED$
            fg = COLORS[n]
        elif n == 'WW':
            ww = _num(p.nums[0] if p.nums else '1', 1) != 0
        elif n == 'HL':
            hl = _num(p.nums[0] if p.nums else '1', 1) != 0
        elif n == 'BK':
            bk = _num(p.nums[0] if p.nums else '1', 1) != 0
        elif n == 'IV':
            iv = _num(p.nums[0] if p.nums else '1', 1) != 0
        elif n == 'UL':
            ul = _num(p.nums[0] if p.nums else '1', 1) != 0
        elif n == 'SY':
            sy = _num(p.nums[0] if p.nums else '0')
        elif n == 'LM':
            at_margin = col == start()
            lm = _num(p.nums[0] if p.nums else '0')
            if at_margin:
                col = start()
        elif n == 'RM':
            rm = _num(p.nums[0] if p.nums else '0')
            if 'WR' in p.on:
                rm = width - 1 - rm
        elif n == 'ID':
            at_margin = col == start()
            v = _num(p.nums[0] if p.nums else '0')
            indent = v if 'LX' in p.on else indent + v
            indent = max(0, indent)
            if at_margin:
                col = start()
        elif n == 'CM':
            dx = _num(p.nums[0] if p.nums else '0')
            dy = _num(p.nums[1] if len(p.nums) > 1 else '0')
            col = dx if 'LX' in p.on else col + dx
            row = max(0, row + dy)
            current_line()
        elif n == 'PB':
            write('\n', fg, bg, 0)
        elif n == 'TX':
            t = p.tag or ''
            align(p, len(t))
            write(t, fg, bg, attributes(p))
        elif n == 'LK':
            t = p.tag if p.tag is not None else p.target()
            lk = len(page.links)
            page.links.append(('target', p.target()))
            align(p, len(t))
            a = attributes(p) | (0 if 'UL' in p.off else UNDERLINE)
            c0, r0 = col, row
            write(t, LINK, bg, a, lk)
            if 'B' in p.on and row == r0:
                borders.append((r0, c0, col))
        elif n in ('MA', 'BT', 'MU'):
            t = p.tag or ''
            lk = len(page.links)
            page.links.append(('macro', p.args.get('LM', '')))
            align(p, len(t))
            a = attributes(p) | (0 if 'UL' in p.off or n == 'BT' else UNDERLINE)
            c0, r0 = col, row
            write(t, MACRO, bg, a, lk)
            if (n == 'BT' or 'B' in p.on) and row == r0:
                borders.append((r0, c0, col))
        elif n == 'TR':
            start_, end, collapsed = doc.trees[i]
            collapsed = not opened[i] if i in opened else collapsed
            lk = len(page.links)
            page.links.append(('tree', i))
            write(('+] ' if collapsed else '-] ') + (p.tag or ''), TREE, bg,
                  attributes(p) | (0 if 'UL' in p.off else UNDERLINE), lk)
            if collapsed and end >= start_:
                # what is between the tree and the first $ID$ stays visible
                j = i + 1
                while j < start_:
                    page.marks[j] = row
                    q = parts[j]
                    if isinstance(q, Text):
                        write(q.text, fg, bg, attributes())
                    j += 1
                for j in range(start_, end + 1):
                    page.marks[j] = row
                i = end + 1
                continue
        elif n == 'AN':
            a = p.args.get('A') or p.tag or ''
            page.anchors[a] = row
            if p.tag:
                write(p.tag, ANCHOR, bg, attributes(p))
        elif n == 'SP':
            t = p.tag or ''
            lk = -1
            if 'A' in p.args:
                lk = len(page.links)
                page.links.append(('target', p.args['A']))
            write(t, BIN, bg, attributes(p), lk)
            num = _num(p.args.get('BI', ''), -1)
            if num in doc.bins:
                # the sprite's origin is after the tag (no FROM_START in DocRecalc)
                page.sprites.append((col, row, num, lk))
        elif n in ('IB', 'IS'):
            write(p.tag or '', BIN, bg, attributes(p))
        elif n == 'PT':
            fg = COLORS['GREEN']
        i += 1

    for r0, c0, c1 in borders:  # TextBorder: glyphs around, on the lines above and below
        def box(y, x, ch):
            if y < 0 or x < 0 or y >= len(page.lines):
                return
            q = page.lines[y]
            if x >= len(q):
                q.extend([None] * (x + 1 - len(q)))
            q[x] = (ch, MACRO, bg_default, 0, -1, 0)
        box(r0, c0 - 1, 4); box(r0, c1, 4)
        box(r0 - 1, c0 - 1, 6); box(r0 - 1, c1, 8)
        box(r0 + 1, c0 - 1, 10); box(r0 + 1, c1, 12)
        for x in range(c0, c1):
            box(r0 - 1, x, 2); box(r0 + 1, x, 2)

    page.max_width = max((len(l) for l in page.lines), default=0)
    return page
