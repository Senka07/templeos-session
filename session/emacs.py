"""Emacs themes from the session's palettes, and Emacs following the palette.

emacs/templeos-vga-theme.el is the model: its faces use the colors only by
their names in the palette (tos-black ... tos-white), so a theme for another
palette is the same file with other values in its `let`. palette.py calls
generate() along with the other themes, and choose() when it applies
theme.json. Everything goes in ~/.config/templeos/emacs:

  templeos-NAME-theme.el   one per palette in data/palettes.json
  templeos-own-theme.el    the applied palette, when it is none of those
                           (a list of 16 or "colors" swaps in theme.json)
  templeos-session.el      what the init file loads (it explains how)
  theme                    the theme Emacs should have now; empty when
                           theme.json says "emacs": "keep"

theme.json: "emacs": "follow" (the default) or "keep".
"""
import os, re, shutil
import palette

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MODEL = os.path.join(ROOT, 'emacs', 'templeos-vga-theme.el')
LIBRARY = os.path.join(ROOT, 'emacs', 'templeos-session.el')
CHOICES = ('follow', 'keep')
OWN = 'own'

def folder():
    return os.path.join(palette.config_dir(), 'emacs')

def choice_file():
    return os.path.join(folder(), 'theme')

def theme_path(name):
    return os.path.join(folder(), 'templeos-%s-theme.el' % name)

def mode(theme):
    """follow or keep, from theme.json (already read). ValueError if it is wrong."""
    v = theme.get('emacs', 'follow')
    if v not in CHOICES:
        raise ValueError('"emacs" is %s, not "%s"' % (' or '.join(CHOICES), v))
    return v

def mix(a, b, t):
    """The color a moved a fraction t of the way to b (RRGGBB)."""
    return '%02X%02X%02X' % tuple(round(x + (y - x) * t)
                                  for x, y in zip(palette.rgb255(a), palette.rgb255(b)))

def values(colors):
    """{variable of the model's let: RRGGBB}."""
    v = {'tos-' + n.lower(): c for n, c in zip(palette.NAMES, colors)}
    black, white = v['tos-black'], v['tos-white']
    v['tos-hl'] = mix(white, black, 0.10)
    v['tos-panel'] = mix(white, black, 0.16)
    v['tos-dim'] = mix(white, black, 1 / 3)
    v['tos-ink'] = min(black, white, key=palette.luminance)
    return v

def theme_text(name, colors, model=None):
    text = model if model is not None else open(MODEL).read()
    v = values(colors)
    seen = set()

    def swap(m):
        seen.add(m.group(1))
        return '(%s%s"#%s")' % (m.group(1), m.group(2), v[m.group(1)])
    text = re.sub(r'\((tos-[a-z]+)(\s+)"#[0-9A-Fa-f]{6}"\)',
                  lambda m: swap(m) if m.group(1) in v else m.group(0), text)
    if seen != set(v):
        raise ValueError('%s: the let does not have %s' % (MODEL, ', '.join(sorted(set(v) - seen))))
    text = re.sub(r'\btempleos-vga\b', 'templeos-' + name, text)
    text = text.replace("session's vga palette", "session's %s palette" % name)
    first, rest = text.split('\n', 1)
    return (first + '\n\n;; Made by session/emacs.py from emacs/templeos-vga-theme.el of the\n'
            ';; templeos-session repository: edit that one, this file is redone.\n' + rest)

def name_of(colors):
    """The palette these colors are, or OWN."""
    for name, p in palette.builtin().items():
        if [palette._color(c, name) for c in p['colors']] == colors:
            return name
    return OWN

def generate(colors):
    """All the themes, and templeos-own if the applied palette is none of them."""
    os.makedirs(folder(), exist_ok=True)
    model = open(MODEL).read()
    for name, p in palette.builtin().items():
        palette._write(theme_path(name),
                       theme_text(name, [palette._color(c, name) for c in p['colors']], model))
    if name_of(colors) == OWN:
        palette._write(theme_path(OWN), theme_text(OWN, colors, model))
    shutil.copyfile(LIBRARY, os.path.join(folder(), 'templeos-session.el'))

def chosen_line(theme, colors):
    return 'templeos-%s' % name_of(colors) if mode(theme) == 'follow' else ''

def choose(theme, colors, always=False):
    """Writes the file "theme" (Emacs watches it). True if it was written.

    always: write it even if it says the same (templeos-own with new colors:
    the same name, but Emacs has to read the theme again).
    """
    line = chosen_line(theme, colors)
    try:
        before = open(choice_file()).read().strip()
    except OSError:
        before = None
    if before == line and not always:
        return False
    os.makedirs(folder(), exist_ok=True)
    palette._write(choice_file(), line + '\n' if line else '')
    return True
