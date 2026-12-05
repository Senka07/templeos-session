"""Linux man pages and files as DolDoc documents, for the reader.

The original has no man: the help is the code itself, in DolDoc. Here the man
page comes out of `man` already formatted (MAN_KEEP_FORMATTING: bold and
underline as SGR, links as OSC 8) and becomes DolDoc with the colors of the
original's help: the title centered in purple ($FG,5$$TX+CX$, as in
Doc/KeyAlloc.DD), sections in purple, bold (options, commands) in green like
KeyAlloc's keys, underline (arguments) underlined. References like
dircolors(1) become MP: links, which the reader follows.

New link kinds, which the original doesn't have (see reader.py, follow()):
  MP:name or MP:name(section)   man page
  LF:/path                      a Linux text file
"""
import os, re, subprocess

import doldoc
from text import to_glyphs

PURPLE, GREEN = 5, 2
MAX_LINES = 20000

# What the font doesn't have and to_glyphs would throw away
SWAPS = {'\u2010': '-', '\u2011': '-', '\u2012': '-', '\u2013': '-', '\u2014': '--',
         '\u2212': '-', '\u2018': "'", '\u2019': "'", '\u201c': '"', '\u201d': '"',
         '\u2022': '*', '\u00b7': '*', '\u2026': '...', '\u00a0': ' ', '\u2032': "'",
         '\u27e8': '<', '\u27e9': '>', '\u2190': '<-', '\u2192': '->', '\u00a9': '(C)',
         '\u00ae': '(R)', '\u2122': '(TM)'}

_TOKEN = re.compile(r'\x1b\[([0-9;]*)m|\x1b\]8;[^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[^a-zA-Z]*[a-zA-Z]|(.)\x08(.)|(.)',
                    re.S)
REF = re.compile(r'(?<![\w./-])([A-Za-z_][\w.:+-]*)\(([0-9][a-z]*)\)')

def glyphs(s):
    """Unicode text into the font's glyphs, with the dollar sign escaped for DolDoc."""
    s = ''.join(SWAPS.get(c, c) for c in s)
    return to_glyphs(s).replace('$', '$$')

def _cells(line):
    """[(character, bold, underline)] of a line with SGR or with overstrike."""
    r, bold, under = [], False, False
    for m in _TOKEN.finditer(line):
        if m.group(1) is not None:
            for p in (m.group(1) or '0').split(';'):
                p = int(p or 0)
                if p == 0:
                    bold = under = False
                elif p == 1:
                    bold = True
                elif p in (3, 4):        # italic also becomes underline, as in the terminal
                    under = True
                elif p == 22:
                    bold = False
                elif p in (23, 24):
                    under = False
        elif m.group(2) is not None:     # X\bX bold, _\bX underline (old nroff)
            a, b = m.group(2), m.group(3)
            if a == '_' and b != '_':
                r.append((b, bold, True))
            else:
                r.append((b, True, under))
        elif m.group(4) is not None:
            r.append((m.group(4), bold, under))
    return r

def _dd_line(cells, section_title, with_links=True):
    text = ''.join(c for c, _, _ in cells)
    links = {m.start(): m for m in REF.finditer(text)} if with_links else {}
    out, i, state = [], 0, (False, False)

    def change(new):
        nonlocal state
        if new == state:
            return
        bold, under = new
        if bold != state[0]:
            out.append('$FG,%d$' % (PURPLE if section_title else GREEN) if bold else '$FG$')
        if under != state[1]:
            out.append('$UL,1$' if under else '$UL,0$')
        state = new

    while i < len(cells):
        if i in links:
            m = links[i]
            change((False, False))
            out.append('$LK,"%s",A="MP:%s(%s)"$' % (glyphs(m[0]).replace('"', ''), m[1], m[2]))
            i = m.end()
            continue
        c, bold, under = cells[i]
        change((bold, under if c != ' ' else state[1]))
        out.append(glyphs(c))
        i += 1
    change((False, False))
    return ''.join(out)

def from_man(output):
    """`man`'s text (with SGR) into DolDoc."""
    lines = output.split('\n')
    while lines and not lines[-1].strip():
        lines.pop()
    dd = ['$WW,0$']
    for n, line in enumerate(lines[:MAX_LINES]):
        cells = _cells(line)
        text = ''.join(c for c, _, _ in cells)
        if n == 0:
            # "LS(1)    User Commands    LS(1)": centered, like the help's titles
            parts = text.split()
            middle = ' '.join(parts[1:-1]) if len(parts) > 2 else ''
            title = parts[0] + ('  ' + middle if middle else '') if parts else ''
            dd.append('$FG,%d$$TX+CX,"%s"$$FG$' % (PURPLE, glyphs(title).replace('"', '')))
            continue
        # section header: starts at column 0 and is all bold
        section = bool(cells) and cells[0][0] != ' ' and all(b for c, b, _ in cells if c != ' ')
        # the last line repeats the page's name: it's not a reference
        dd.append(_dd_line(cells, section, n != len(lines) - 1))
    return '\n'.join(dd) + '\n'

def _name_section(target):
    m = re.match(r'\s*([^\s()]+)\s*(?:\(([0-9][a-z]*)\))?\s*$', target)
    if not m or m[1].startswith('-'):
        raise doldoc.Error('Bad manual page name: ' + target)
    return m[1], m[2]

_cache = {}

def man(target, width=80):
    """Document of the man page 'name' or 'name(section)', formatted at the reader's width."""
    name, section = _name_section(target)
    width = max(40, min(int(width), 200))
    key = (name, section, width)
    if key in _cache:
        return _cache[key]
    env = dict(os.environ, MANWIDTH=str(width), MAN_KEEP_FORMATTING='1',
               MANPAGER='cat', PAGER='cat')
    env.pop('GROFF_NO_SGR', None)
    # no '--': man-db would look for a page called '--' in the section
    cmd = ['man', '-P', 'cat'] + ([section] if section else []) + [name]
    try:
        r = subprocess.run(cmd, capture_output=True, env=env, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise doldoc.Error('man: %s' % e)
    if r.returncode != 0 or not r.stdout.strip():
        raise doldoc.Error('No manual entry for ' + (name + ('(%s)' % section if section else '')))
    doc = doldoc.Document('Man: %s%s' % (name, '(%s)' % section if section else ''),
                          from_man(r.stdout.decode('utf-8', 'replace')))
    _cache[key] = doc
    return doc

def text_file(path):
    """A Linux text file. HolyC code (.HC, .HH) comes out with the original's highlighting."""
    path = os.path.abspath(os.path.expanduser(path))
    try:
        with open(path, 'rb') as f:
            d = f.read(4 << 20)
    except OSError as e:
        raise doldoc.Error('%s: %s' % (path, e.strerror))
    if b'\0' in d[:8192]:
        raise doldoc.Error('Not a text file: ' + path)
    text = d.decode('utf-8', 'replace')
    lines = text.split('\n')
    if len(lines) > MAX_LINES:
        lines = lines[:MAX_LINES] + ['', '[...]']
    # line by line: to_glyphs drops the control characters, tab included
    text = '\n'.join(to_glyphs(''.join(SWAPS.get(c, c) for c in l.expandtabs(8)))
                     for l in lines)
    source = os.path.splitext(path)[1].upper() in doldoc.SOURCE_EXT
    return doldoc.Document(path, text, plain=True, source=source)
