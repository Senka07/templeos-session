#!/usr/bin/env python3
"""Session fonts and sizes: the scale, the terminal font and Thunar's.

The original has a single font, 8x8, and a single screen, 640x480. Here the
session draws with that font (text.py) on a 640x480 grid magnified E times,
and E comes from the screen (scale.py). That still holds, but now it can be
chosen, in ~/.config/templeos/theme.json:

  "scale": "auto"          or 1, 2, 3, 4: the size of everything the session
                           draws (frames, titles, menus, status line,
                           notifications, task monitor, cursor, lock screen)
  "terminal": {"font": "Temple Std", "size": 12}    the session's kitty
  "thunar":   {"font": "Temple Std", "size": 8}     the Thunar theme

Sizes are in pixels (the session pins 96 DPI, so 12 px = 9 pt). Temple Std
is made of pixels: it only comes out with all strokes equal at 8, 16, 24...
(in the terminal 12 was the compromise). Any installed font works; the
"Ac437 ..." ones are fonts from old video cards, from the same time as VGA.

Like the palette, the choice only counts once applied: the applied one is in
fonts.json, next to theme.json, and that is what programs read. Applying
generates kitty.conf and the Thunar theme again (palette.apply does it all
together) and tells the session: kitty rereads its config (SIGUSR1), Thunar
restarts if it has no window open, and the background, shortcuts,
notifications and AutoComplete see the scale change and restart in it
(scale.follow).

Usage:
  fonts.py                       what is applied
  fonts.py terminal [FONT] PX    e.g. fonts.py terminal "Ac437 IBM VGA 8x16" 16
  fonts.py thunar [FONT] PX
  fonts.py scale auto|1|2|3|4
  fonts.py default [terminal|thunar|scale]   back to the defaults (no name: all)
  fonts.py list [TEXT]           installed monospace fonts
"""
import json, math, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS = {'scale': 'auto',
            'terminal': {'font': 'Temple Std', 'size': 12},
            'thunar': {'font': 'Temple Std', 'size': 8}}
TARGETS = ('terminal', 'thunar')
MIN_PX, MAX_PX = 6, 64
MAX_SCALE = 4

def config_dir():
    return os.environ.get('TEMPLEOS_CFG') or os.path.expanduser('~/.config/templeos')

def applied_file():
    return os.path.join(config_dir(), 'fonts.json')

# --- installed fonts -------------------------------------------------------------

def _fc(*args):
    try:
        return subprocess.run(['fc-list' if args[0] == 'list' else 'fc-match'] + list(args[1:]),
                              capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None

def families(mono=False):
    """{lowercase name: name} of every installed family (aliases included)."""
    out = _fc('list', ':spacing=mono' if mono else ':', 'family')
    if out is None:
        return None
    every = {}
    for line in out.splitlines():
        for name in line.replace('\\-', '-').split(','):
            name = name.strip()
            if name:
                every.setdefault(name.lower(), name)
    return every

def proper_name(font):
    """The name as fontconfig writes it, or ValueError if it isn't installed."""
    every = families()
    if every is None:     # without fc-list there's no checking: trust it
        return font
    if font.lower() not in every:
        close = sorted(n for k, n in every.items() if font.lower() in k)[:6]
        raise ValueError('font "%s" is not installed%s' % (
            font, ' (similar: %s)' % ', '.join(close) if close else ''))
    return every[font.lower()]

def font_file(font, px):
    f = (_fc('match', '-f', '%{file}', '%s:pixelsize=%d' % (font, px)) or '').strip()
    return f or None

def cell(spec):
    """(width, height) in px of a kitty cell with this font and size.

    kitty does it like this (freetype): width = the largest advance of the
    ASCII characters, height = ascent + descent. Temple Std at 12 px gives
    12x13. When it can't measure (a bitmap-only font, for example), it
    estimates.
    """
    px = spec['size']
    try:
        from PIL import ImageFont
        f = ImageFont.truetype(font_file(spec['font'], px), px)
        up, down = f.getmetrics()
        width = max(f.getlength(chr(c)) for c in range(33, 127))
        return max(1, math.ceil(width)), max(1, up + down)
    except Exception:
        return max(1, math.ceil(px * 0.6)), max(1, math.ceil(px * 1.2))

# --- chosen and applied ---------------------------------------------------------------

def _spec(v, where, base):
    if not isinstance(v, dict):
        raise ValueError('"%s" is {"font": NAME, "size": PX}' % where)
    font = v.get('font', base['font'])
    px = v.get('size', base['size'])
    if not isinstance(font, str) or not font.strip():
        raise ValueError('%s: "font" is the name of an installed font' % where)
    if isinstance(px, bool) or not isinstance(px, (int, float)) or px != int(px) \
            or not MIN_PX <= px <= MAX_PX:
        raise ValueError('%s: "size" is a whole number of pixels, from %d to %d'
                         % (where, MIN_PX, MAX_PX))
    return {'font': proper_name(font.strip()), 'size': int(px)}

def _scale(v):
    if v in (None, 'auto'):
        return 'auto'
    if isinstance(v, str) and v.isdigit():
        v = int(v)
    if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= MAX_SCALE:
        return v
    raise ValueError('"scale" is "auto" or a number from 1 to %d' % MAX_SCALE)

def compute(theme):
    """theme.json (already read) -> fonts and scale. ValueError if something is wrong."""
    f = {'scale': _scale(theme.get('scale'))}
    for k in TARGETS:
        f[k] = _spec(theme.get(k, DEFAULTS[k]), k, DEFAULTS[k])
    return f

def applied():
    """What is applied (fonts.json); the defaults if there's none."""
    try:
        f = json.load(open(applied_file()))
        return {'scale': _scale(f.get('scale')),
                **{k: {'font': str(f[k]['font']), 'size': int(f[k]['size'])}
                   for k in TARGETS}}
    except (OSError, ValueError, KeyError, TypeError):
        return json.loads(json.dumps(DEFAULTS))

def requested_scale():
    """The applied scale: None for auto. Reads only fonts.json, without
    fontconfig (scale.py calls this in every session process)."""
    try:
        v = _scale(json.load(open(applied_file())).get('scale'))
    except (OSError, ValueError, AttributeError):
        return None
    return None if v == 'auto' else v

def write_applied(f):
    import palette
    palette._write(applied_file(), json.dumps(f, indent=2, ensure_ascii=False) + '\n')

def for_generators():
    """For the theme generators: the one palette.apply passes them, or the applied one."""
    v = os.environ.get('TEMPLEOS_FONTS', '')
    return json.loads(v) if v else applied()

def in_kitty(conf, spec):
    """Swaps font_family and font_size in the repository's kitty.conf."""
    lines = []
    for l in conf.splitlines(True):
        if l.startswith('font_family '):
            l = 'font_family      %s\n' % spec['font']
        elif l.startswith('font_size '):
            l = 'font_size        %g\n' % (spec['size'] * 0.75)   # pt at 96 DPI
        lines.append(l)
    return ''.join(lines)

def in_css(spec):
    return 'font: %dpx "%s";' % (spec['size'], spec['font'].replace('"', '\\"'))

# --- command line ---------------------------------------------------------------------

def _scale_text(f):
    import scale
    pinned = os.environ.get('TEMPLEOS_SCALE', '').strip()
    t = scale.screen_size()
    if f['scale'] != 'auto':
        s = '%dx' % f['scale']
    else:
        s = 'auto (%dx on this screen)' % scale.compute(*t) if t else 'auto'
    if t and f['scale'] != 'auto' and scale.compute(*t) != f['scale'] and not pinned:
        s += ' (this screen fits up to %dx: it stays %dx)' % (scale.max_scale(*t), scale.compute(*t))
    if pinned:
        s += ' (TEMPLEOS_SCALE=%s in the environment wins)' % pinned
    return s

def show():
    f = applied()
    print('scale     %s' % _scale_text(f))
    for k in TARGETS:
        print('%-9s %s, %d px' % (k, f[k]['font'], f[k]['size']), end='')
        if k == 'terminal':
            print('  (cell %dx%d)' % cell(f[k]), end='')
        print()
    if f['terminal']['font'] == 'Temple Std' and f['terminal']['size'] % 8:
        print('  Temple Std is made of pixels: all strokes only come out equal at 8, 16, 24...')

def list_fonts(part=''):
    every = families(mono=True) or {}
    names = sorted(n for k, n in every.items() if part.lower() in k)
    print('\n'.join(names) if names else 'no monospace font with "%s"' % part)

def choose(target, value):
    """Writes to theme.json and applies. value None = back to the default."""
    import palette
    theme = palette.read_theme()
    for k in ([target] if target else ['scale', *TARGETS]):
        if value is None:
            theme.pop(k, None)
        else:
            theme[k] = value
    try:
        right = compute(theme)
    except ValueError as e:
        print('fonts: %s' % e, file=sys.stderr)
        return False
    if target in TARGETS and value is not None:
        theme[target] = right[target]     # the name as fontconfig writes it
    os.makedirs(config_dir(), exist_ok=True)
    palette._write(palette.theme_file(), json.dumps(theme, indent=2, ensure_ascii=False) + '\n')
    if not palette.apply():
        return False
    show()
    return True

# help for the zsh Font command; fits in 52 columns
HELP = """Font: fonts, sizes and scale of the session.
Changes right away; Thunar only if it has no
window open.

Usage:
  Font                      what is applied
  Font terminal [FONT] PX   the terminal font
  Font thunar [FONT] PX     the Thunar font
  Font scale auto|1|2|3|4   size of a TempleOS
                            pixel (frames, menu,
                            background)
  Font default [terminal|thunar|scale]
                            back to the defaults
                            (no name: all of them)
  Font list [TEXT]          installed monospace
                            fonts
  Font --help               this help

Without FONT, only the size changes. Temple Std
has all strokes equal at 8, 16, 24 px.

Examples:
  Font terminal 16
  Font terminal "Ac437 IBM VGA 8x16" 16
  Font list vga
  Font scale auto

Saved in
  %s"""

def main(a):
    if a and a[0] in ('-h', '--help', 'help'):
        import palette
        print(HELP % palette.theme_file().replace(os.path.expanduser('~'), '~', 1))
        return True
    if not a:
        show()
    elif a[0] == 'list' and len(a) <= 2:
        list_fonts(a[1] if len(a) > 1 else '')
    elif a[0] in TARGETS and len(a) in (2, 3) and a[-1].isdigit():
        now = applied()[a[0]]
        font = a[1] if len(a) == 3 else now['font']
        return choose(a[0], {'font': font, 'size': int(a[-1])})
    elif a[0] == 'scale' and len(a) == 2:
        v = a[1] if a[1] == 'auto' else int(a[1]) if a[1].isdigit() else a[1]
        return choose('scale', v)
    elif a[0] == 'default' and len(a) <= 2 and (len(a) == 1 or a[1] in ('scale',) + TARGETS):
        return choose(a[1] if len(a) > 1 else None, None)
    else:
        print('did not understand: %s (Font --help shows the usage)' % ' '.join(a),
              file=sys.stderr)
        return False
    return True

if __name__ == '__main__':
    sys.path.insert(0, HERE)
    sys.exit(0 if main(sys.argv[1:]) else 1)
