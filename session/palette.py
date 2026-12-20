#!/usr/bin/env python3
"""The session palette: which RGB each of the 16 colors has.

In the original, programs ask for colors by name (BLACK, BLUE ... WHITE),
never by RGB, and the palette says which RGB each name has. It can change
while the system runs: GrPaletteSet and GrPaletteColorSet (Adam/Gr/GrPalette.HC),
which Demo/Graphics/Palette.HC uses to turn the screen into shades of gray
(gr_palette_gray). Here it's the same: the background, frames, text, terminal
and Thunar ask for BLUE, and the chosen palette says which blue that is.

The choice lives in ~/.config/templeos/theme.json:
  {"palette": "amber"}                               one from data/palettes.json
  {"palette": ["#000000", "#0000AA", ... 16 colors]} your own, in NAMES order
  {"palette": "vga", "colors": {"BLUE": "#202060"}}  single colors on top

The applied one is in ~/.config/templeos/palette.txt (16 RRGGBB lines), and
that is what programs read: so editing theme.json never leaves half the
session with one palette and half with another. theme.json also holds the
fonts and the scale (fonts.py), and `palette.py apply` applies both. It
generates the themes again (xfwm4, Thunar, icons, terminal), writes
palette.txt and tells whoever is running: xfwm4 reloads its theme, kitty its
config (SIGUSR1), Thunar restarts if it has no window open, and the
background, shortcuts, notifications and AutoComplete see palette.txt change
and restart themselves (follow()). xfwm4's window menu and Alt+Tab are GTK
and only read their CSS when they start: they change at the next login.
Emacs gets a theme per palette (emacs.py) and, unless theme.json says
"emacs": "keep", changes to the applied one by itself.

Usage:
  palette.py                 lists the palettes (the applied one with *)
  palette.py use NAME        chooses and applies
  palette.py apply           applies whatever theme.json says
  palette.py emacs [follow|keep]   Emacs follows the palette, or keeps its theme
  palette.py check [NAME]    contrast of the color pairs the session uses
  palette.py install HOME    (install.sh) generates everything in a HOME, telling no one
"""
import json, os, re, signal, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)   # fonts.py; install.sh runs us with python3 -I
NAMES = ('BLACK', 'BLUE', 'GREEN', 'CYAN', 'RED', 'PURPLE', 'BROWN', 'LTGRAY',
         'DKGRAY', 'LTBLUE', 'LTGREEN', 'LTCYAN', 'LTRED', 'LTPURPLE', 'YELLOW', 'WHITE')
# gr_palette_std, Adam/Gr/GrPalette.HC
VGA = ['000000', '0000AA', '00AA00', '00AAAA', 'AA0000', 'AA00AA', 'AA5500', 'AAAAAA',
       '555555', '5555FF', '55FF55', '55FFFF', 'FF5555', 'FF55FF', 'FFFF55', 'FFFFFF']
HEX = re.compile(r'#?([0-9A-Fa-f]{6})$')

def config_dir():
    return os.environ.get('TEMPLEOS_CFG') or os.path.expanduser('~/.config/templeos')

def theme_file():
    return os.path.join(config_dir(), 'theme.json')

def applied_file():
    return os.path.join(config_dir(), 'palette.txt')

def builtin():
    return json.load(open(os.path.join(ROOT, 'data', 'palettes.json')))

def _color(v, where):
    m = HEX.match(str(v).strip())
    if not m:
        raise ValueError('%s: "%s" is not a #RRGGBB color' % (where, v))
    return m.group(1).upper()

def read_theme():
    try:
        return json.load(open(theme_file()))
    except FileNotFoundError:
        return {}

def compute(theme):
    """theme.json (already read) -> 16 RRGGBB colors. ValueError if something is wrong."""
    p = theme.get('palette', 'vga')
    if isinstance(p, str):
        every = builtin()
        if p not in every:
            raise ValueError('palette "%s" does not exist (there are: %s)' % (p, ', '.join(every)))
        colors = [_color(c, p) for c in every[p]['colors']]
    elif isinstance(p, list) and len(p) == 16:
        colors = [_color(c, 'palette[%d]' % i) for i, c in enumerate(p)]
    else:
        raise ValueError('"palette" is a name or a list of 16 colors')
    for name, v in (theme.get('colors') or {}).items():
        i = int(name) if str(name).isdigit() else (NAMES.index(name.upper())
                                                  if name.upper() in NAMES else -1)
        if not 0 <= i < 16:
            raise ValueError('color "%s" does not exist (the names are %s)' % (name, ' '.join(NAMES)))
        colors[i] = _color(v, name)
    return colors

def chosen():
    """The palette theme.json asks for; VGA if it is wrong (with a warning)."""
    try:
        return compute(read_theme())
    except (ValueError, json.JSONDecodeError) as e:
        print('palette: %s: %s; keeping vga' % (theme_file(), e), file=sys.stderr)
        return list(VGA)

def _read_applied():
    try:
        lines = open(applied_file()).read().split()
        return [_color(l, 'palette.txt') for l in lines] if len(lines) == 16 else None
    except (OSError, ValueError):
        return None

def current():
    """The applied palette, the one programs use. Without palette.txt, theme.json's."""
    return _read_applied() or chosen()

def for_generators():
    """For the theme generators: the one apply() passes them, or the chosen one."""
    v = os.environ.get('TEMPLEOS_PALETTE', '')
    if v:
        return [_color(c, 'TEMPLEOS_PALETTE') for c in v.split(',')]
    return chosen()

def rgb255(h):
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

def swap_hex(text, colors):
    """Each VGA #RRGGBB in the text (CSS, kitty.conf) becomes the palette's color."""
    swap = dict(zip(VGA, colors))
    return re.sub(r'#([0-9A-Fa-f]{6})\b',
                  lambda m: '#' + swap.get(m.group(1).upper(), m.group(1)), text)

def vga_map(colors):
    """{VGA (r, g, b): palette (r, g, b)}, to recolor pictures drawn in VGA."""
    return {rgb255(v): rgb255(c) for v, c in zip(VGA, colors)}

# --- contrast ---------------------------------------------------------------

def luminance(h):
    c = [v / 255 for v in rgb255(h)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

def contrast(a, b):
    a, b = luminance(a), luminance(b)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)

# (text, background, minimum, where it shows)
PAIRS = (('BLUE', 'WHITE', 4.5, 'window and status text'),
         ('BLACK', 'WHITE', 4.5, 'terminal text'),
         ('LTBLUE', 'WHITE', 3, 'frames'),
         ('WHITE', 'LTBLUE', 3, 'window titles'),
         ('YELLOW', 'BLUE', 3, 'last key, terminal cursor'),
         ('BROWN', 'BLUE', 2, 'task monitor (VGA: 2.5)'),
         ('RED', 'WHITE', 3, 'errors, Caps Lock on the lock screen'),
         ('PURPLE', 'WHITE', 3, 'Thunar headers'),
         ('BLACK', 'LTGRAY', 4.5, 'AutoComplete'))

def check(colors):
    bad = 0
    for a, b, minimum, where in PAIRS:
        c = contrast(colors[NAMES.index(a)], colors[NAMES.index(b)])
        bad += c < minimum
        print('  %-7s on %-7s %5.1f%s  %s' % (a, b, c, '  LOW' if c < minimum else '     ', where))
    return bad

# --- generate and apply --------------------------------------------------------

def generate(colors, home, fonts_=None):
    """Themes, icons, terminal, fastfetch logo and Emacs themes with these colors.

    fonts_: the terminal and Thunar fonts (fonts.py); default, the applied ones.
    """
    import fonts
    fonts_ = fonts_ or fonts.applied()
    cfg = config_dir()
    env = dict(os.environ, TEMPLEOS_PALETTE=','.join(colors), TEMPLEOS_FONTS=json.dumps(fonts_))
    themes = os.path.join(home, '.local', 'share', 'themes')
    icons = os.path.join(home, '.local', 'share', 'icons')
    for script, dest in (('xfwm4/make-theme.py', themes), ('thunar/make-theme.py', themes),
                         ('thunar/make-icons.py', icons)):
        subprocess.run([sys.executable, '-I', os.path.join(ROOT, script), dest],
                       env=env, check=True, stdout=subprocess.DEVNULL)
    os.makedirs(os.path.join(cfg, 'zsh'), exist_ok=True)
    # the repository's kitty.conf is in VGA
    conf = swap_hex(open(os.path.join(HERE, 'config', 'kitty.conf')).read(), colors)
    conf = fonts.in_kitty(conf, fonts_['terminal'])
    _write(os.path.join(cfg, 'kitty.conf'),
           conf + '\nenv ZDOTDIR=%s\n' % os.path.join(cfg, 'zsh'))
    from PIL import Image
    remap = vga_map(colors)
    logo = Image.open(os.path.join(ROOT, 'data', 'logo-fastfetch.png')).convert('RGBA')
    px = logo.load()
    for y in range(logo.height):
        for x in range(logo.width):
            c = px[x, y]
            px[x, y] = remap.get(c[:3], c[:3]) + (c[3],)
    logo.save(os.path.join(cfg, 'logo-fastfetch.png'))
    import emacs
    emacs.generate(colors)

def _write(path, text):
    """Replaces the file in one go: whoever reads it midway never sees half."""
    tmp = path + '.new'
    with open(tmp, 'w') as f:
        f.write(text)
    os.replace(tmp, path)

def _processes():
    for p in os.listdir('/proc'):
        if not p.isdigit():
            continue
        try:
            cmd = open('/proc/%s/cmdline' % p, 'rb').read().split(b'\0')
            yield int(p), cmd
        except OSError:
            pass

def _environ(pid):
    try:
        parts = open('/proc/%d/environ' % pid, 'rb').read().split(b'\0')
    except OSError:
        return {}
    return dict(p.decode(errors='replace').split('=', 1) for p in parts if b'=' in p)

def session_environment():
    """The environment of the TempleOS session's xfwm4 on this DISPLAY, or None.

    The session's xfconf is on a D-Bus bus of its own: an xfconf-query run from
    a terminal of the XFCE session would change that session's xfwm4 theme.
    """
    for pid, cmd in _processes():
        if cmd and os.path.basename(cmd[0]) == b'xfwm4':
            env = _environ(pid)
            if env.get('TEMPLEOS_SESSION') == '1' and env.get('DISPLAY') == os.environ.get('DISPLAY'):
                return env
    return None

def _thunar_has_window():
    try:
        sys.path.insert(0, HERE)
        import x11
    except Exception:
        return True   # when in doubt, close nothing
    for w in x11.get_property(x11.ROOT, '_NET_CLIENT_LIST'):
        try:
            wm_class = subprocess.run(['xprop', '-id', str(w), 'WM_CLASS'], capture_output=True,
                                      text=True, timeout=2).stdout
        except (OSError, subprocess.TimeoutExpired):
            return True
        if '"Thunar"' in wm_class:
            return True
    return False

def reload(session_env, frames=True, kitty=True, thunar=True):
    """Tells the session programs that are running (only the ones that changed)."""
    cfg = config_dir()
    # xfwm4 only reloads the frames if the theme name changes: there and back
    q = ['xfconf-query', '-c', 'xfwm4', '-p', '/general/theme']
    theme = frames and subprocess.run(q, env=session_env, capture_output=True,
                                      text=True).stdout.strip()
    if theme:
        other = 'TempleOS-1x' if theme != 'TempleOS-1x' else 'TempleOS'
        subprocess.run(q + ['-s', other], env=session_env)
        subprocess.run(q + ['-s', theme], env=session_env)
    # kitty reads its config again on SIGUSR1; only the session's: its --config,
    # or KITTY_CONFIG_DIRECTORY for the ones Thunar opens (thunar.sh)
    conf = os.path.join(cfg, 'kitty.conf').encode()
    for pid, cmd in _processes():
        if kitty and cmd and os.path.basename(cmd[0]) == b'kitty' and (
                conf in cmd or _environ(pid).get('KITTY_CONFIG_DIRECTORY') == cfg):
            os.kill(pid, signal.SIGUSR1)
    # Thunar: GTK only reads the CSS when it starts. With no window open, restart the daemon.
    if thunar and any(cmd and os.path.basename(cmd[0]) == b'thunar' for _, cmd in _processes()):
        if _thunar_has_window():
            print('Thunar has a window open: it keeps the old theme until it is closed and '
                  'opened again (thunar -q).')
        else:
            env = {k: v for k, v in session_env.items() if k != 'GTK_THEME'}
            subprocess.run(['thunar', '-q'], env=env)
            # stdin too: kitty only closes a window when nobody holds its terminal,
            # and the one where Palette was typed would stay open after `exit`
            subprocess.Popen(['sh', os.path.join(HERE, 'thunar.sh'), '--daemon'], env=env,
                             start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def apply(login=False, home=None, force=False):
    """Applies theme.json: palette and fonts (fonts.py). Generates what changed,
    writes palette.txt and fonts.json and tells the session.

    login=True (session.sh): only generates if something changed since last
    time, and tells no one (nothing is running yet). With an error in
    theme.json, login goes on with the default for the broken part; outside
    login, nothing changes.
    """
    import fonts, emacs
    try:
        theme = read_theme()
    except json.JSONDecodeError as e:
        print('theme: %s: %s' % (theme_file(), e), file=sys.stderr)
        if not login:
            return False
        theme = {}
    try:
        colors = compute(theme)
    except ValueError as e:
        print('palette: %s: %s' % (theme_file(), e), file=sys.stderr)
        if not login:
            return False
        colors = list(VGA)
    try:
        fonts_ = fonts.compute(theme)
    except ValueError as e:
        print('fonts: %s: %s' % (theme_file(), e), file=sys.stderr)
        if not login:
            return False
        fonts_ = fonts.applied() if os.path.exists(fonts.applied_file()) else fonts.DEFAULTS
    try:
        emacs.mode(theme)
    except ValueError as e:
        print('emacs: %s: %s' % (theme_file(), e), file=sys.stderr)
        if not login:
            return False
        theme = dict(theme, emacs='follow')
    before = fonts.applied() if os.path.exists(fonts.applied_file()) else None
    new_colors = _read_applied() != colors
    new = {k: before is None or before[k] != fonts_[k] for k in fonts.TARGETS}
    if force or new_colors or any(new.values()):
        generate(colors, home or os.path.expanduser('~'), fonts_)
    if force or new_colors:
        _write(applied_file(), '\n'.join(colors) + '\n')
    if force or before != fonts_:
        fonts.write_applied(fonts_)   # the scale takes effect from here (scale.follow)
    # after palette.txt: Emacs, watching this file, loads a theme already written
    new_emacs = emacs.choose(theme, colors, always=force or new_colors)
    if not login and not (new_colors or new_emacs) and before == fonts_:
        print('(nothing changed)')
    if not login and (new_colors or any(new.values())):
        env = session_environment()
        if env:
            reload(env, frames=new_colors, kitty=new_colors or new['terminal'],
                   thunar=new_colors or new['thunar'])
        else:
            print('(the TempleOS session is not running on this DISPLAY: '
                  'takes effect at the next login)')
    return True

def use(name):
    theme = read_theme()
    if name not in builtin():
        print('palette "%s" does not exist (Palette --help shows the usage)' % name,
              file=sys.stderr)
        return False
    theme['palette'] = name
    if theme.get('colors'):
        print('the "colors" swaps in theme.json still apply on top:',
              ', '.join(theme['colors']))
    os.makedirs(config_dir(), exist_ok=True)
    _write(theme_file(), json.dumps(theme, indent=2, ensure_ascii=False) + '\n')
    return apply()

def emacs_mode(choice=None):
    """Without choice, says which it is; with follow or keep, saves and applies."""
    import emacs
    theme = read_theme()
    if choice is None:
        try:
            m = emacs.mode(theme)
        except ValueError as e:
            print('emacs: %s' % e, file=sys.stderr)
            return False
        print('follow: Emacs changes theme with the palette' if m == 'follow' else
              'keep: Emacs keeps the theme of its init file')
        return True
    if choice not in emacs.CHOICES:
        print('emacs: follow or keep, not "%s"' % choice, file=sys.stderr)
        return False
    theme['emacs'] = choice
    os.makedirs(config_dir(), exist_ok=True)
    _write(theme_file(), json.dumps(theme, indent=2, ensure_ascii=False) + '\n')
    return apply()

def list_palettes():
    active = _read_applied()
    color = sys.stdout.isatty()
    for name, p in builtin().items():
        colors = [_color(c, name) for c in p['colors']]
        sample = ''.join('\033[48;2;%d;%d;%dm  ' % rgb255(c) for c in colors) + '\033[0m' if color else ''
        print('%s %-8s %s  %s' % ('*' if colors == active else ' ', name, sample, p['description']))
    if active and active not in [[_color(c, n) for c in p['colors']] for n, p in builtin().items()]:
        print('* the applied one is your own (a list or color swaps in theme.json)')

# --- following the palette (processes that live the whole session) -------------

def follow(arguments=None, before=None, on_change=None):
    """When palette.txt changes: on_change() if given, otherwise restart (exec).

    on_change is for windows that don't want to lose their state (the help
    reader, the JukeBox): text.reload() already swapped the colors, they only
    need to redraw.
    """
    from gi.repository import GLib
    import scale
    loaded = [current()]
    seen = [None]

    def check_file():
        try:
            m = os.stat(applied_file()).st_mtime_ns
        except OSError:
            return True
        if m == seen[0]:
            return True
        seen[0] = m
        new = _read_applied()
        if new and new != loaded[0]:
            loaded[0] = new
            if on_change:
                import text
                text.reload()
                on_change()
            else:
                print('palette changed: restarting %s' % sys.argv[0], file=sys.stderr)
                scale.restart(arguments, before)
        return True
    check_file()
    GLib.timeout_add_seconds(2, check_file)

# help for the zsh Palette command; fits in 52 columns
HELP = """Palette: the 16 colors of the TempleOS session.
Changes right away (Thunar only if it has no
window open). The window menu and Alt+Tab change
at the next login.

Usage:
  Palette          lists the palettes (the applied
                   one with *)
  Palette NAME     switches to it
  Palette emacs keep
                   Emacs keeps its own theme
  Palette emacs follow
                   Emacs changes theme with the
                   palette (the default)
  Palette --help   this help

Examples:
  Palette amber
  Palette vga      back to the original

Saved as "palette" in
  %s
There, "colors" swaps single colors on top of the
palette: the top of session/palette.py explains."""

if __name__ == '__main__':
    a = sys.argv[1:]
    if a and a[0] in ('-h', '--help', 'help'):
        print(HELP % theme_file().replace(os.path.expanduser('~'), '~', 1))
        sys.exit(0)
    if not a or a == ['list']:
        list_palettes()
    elif a[0] == 'use' and len(a) == 2:
        sys.exit(0 if use(a[1]) else 1)
    elif a[0] == 'emacs' and len(a) <= 2:
        sys.exit(0 if emacs_mode(a[1] if len(a) == 2 else None) else 1)
    elif a[0] == 'apply':
        sys.exit(0 if apply(login='--login' in a) else 1)
    elif a[0] == 'install' and len(a) == 2:
        # install.sh: generates everything in a HOME, always, telling no one
        sys.exit(0 if apply(login=True, home=a[1], force=True) else 1)
    elif a[0] == 'check':
        if len(a) > 1:
            colors = [_color(c, a[1]) for c in builtin()[a[1]]['colors']]
        else:
            colors = current()
        sys.exit(1 if check(colors) else 0)
    else:
        print(__doc__.split('Usage:')[1].rstrip())
        sys.exit(2)
