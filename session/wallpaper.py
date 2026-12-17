#!/usr/bin/env python3
"""Wallpaper: a picture of your own behind the task monitor.

The original doesn't have this: WallPaper() in Adam/WallPaper.HC is plain
blue. But the picture is drawn its way: converted at TempleOS resolution (the
screen divided by the scale, 640x512 on a 1280x1024) and magnified without
smoothing, like the rest of the session, in the palette's colors
(palette.py). The task monitor stays on top, each letter in its blue cell.

In theme.json:
  "wallpaper": {"image": "~/Pictures/x.png", "filter": "lineart",
                "fit": "contain", "position": "right", "area": "free"},
  "monitor": "compact"

filter (each picture with its own):
  lineart   only the drawing: the lines in "ink" (BLUE), the dark parts in
            "shadow" (LTBLUE; null removes it), the rest in "paper" (WHITE).
            In a drawing the lines are its own; in a photo, the edges become
            lines (XDoG).
  colors    the palette's 16 colors, dithered (Floyd-Steinberg), the way VGA
            would show a photo.
  sprite    pixel art already in the 16 VGA colors (like the original's
            sprites): magnified without smoothing, each color becoming the
            palette's color of the same name, the way the menu sprites
            follow the palette. data/christmas/wenceslas.png is one.
  original  the picture as it is, at screen size, without big pixels.
area:       free (between the status line and the task monitor, nothing on
            top) or screen (the whole screen, the monitor written on top)
fit:        contain (whole, blue around it) or cover (fills the area, crops
            the rest)
position:   center, left or right: where a picture that doesn't fill the
            screen goes
ink, paper, shadow: palette color names (BLUE, LTBLUE, WHITE...)

The task monitor (background.py) has three sizes, per CPU:
  full      the 2 tasks that used the CPU the most, each with the yellow line
            of where the kernel stopped its threads (the original's WallPaper())
  compact   1 task, without the yellow line (the default)
  minimal   only the load and the context switches
Its band has a fixed height (the chosen size's), so the picture above it
doesn't change size every second, and it never goes past 40% of the screen:
if it doesn't fit (small screen, many CPUs), the monitor drops to the next
size down.

The transparent part of a PNG shows the background blue. The result is kept
in ~/.cache/templeos/: it is only converted again when the picture, the
options, the palette or the screen size change.

Usage:
  wallpaper.py                       shows the current one
  wallpaper.py IMAGE [FILTER] [--fit F] [--position P] [--area A]   chooses
  wallpaper.py none                  back to plain blue
  wallpaper.py monitor [MODE]        shows or changes the monitor size
  wallpaper.py preview IMAGE FILTER OUT.png [WxH] [E]   only generates, to look at it
"""
import hashlib, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import palette

# help for the zsh Wallpaper command (Wallpaper --help); fits in 52 columns,
# the width of the terminal as the boot arranges it
HELP = """Wallpaper: the TempleOS session's wallpaper.
Changes right away, nothing to restart: the
background checks theme.json every 2 s.

Usage:
  Wallpaper              shows what is applied
  Wallpaper IMAGE [FILTER] [OPTIONS]
                         puts the picture up
  Wallpaper none         back to plain blue
  Wallpaper monitor [MODE]
                         size of the task monitor:
                         full, compact or minimal
  Wallpaper preview IMAGE FILTER OUT.png
                         only makes the picture,
                         to look at it
  Wallpaper --help       this help

A FILTER or OPTION left out stays as it was.

FILTER:
  lineart   only the drawing, in blue and white
  colors    the palette's 16 colors, dithered
  sprite    pixel art in the VGA colors, kept
            sharp, following the palette
  original  the picture as it is

OPTIONS:
  --fit contain      the whole picture, blue around
        cover        fills the area, crops the rest
  --position center|left|right
                     contain: where the picture goes
                     cover: which side stays
  --area free        between the status line and
                     the task monitor
         screen      the whole screen, monitor above

Examples:
  Wallpaper ~/Pictures/x.png
  Wallpaper ~/Pictures/x.png colors --fit cover
  Wallpaper ~/Pictures/x.png --area screen
  Wallpaper monitor minimal

Saved in the "wallpaper" section of
  %s
which can also be edited by hand. The lineart
colors (ink, paper, shadow) are only set there:
the top of session/wallpaper.py explains."""

def show_help(out=sys.stdout):
    path = palette.theme_file().replace(os.path.expanduser('~'), '~', 1)
    print(HELP % path, file=out)

VERSION = 4   # goes up when the conversion changes, so the old cache doesn't count
FILTERS = ('lineart', 'colors', 'sprite', 'original')
FITS = ('contain', 'cover')
POSITIONS = ('center', 'left', 'right')
AREAS = ('free', 'screen')
DEFAULTS = {'filter': 'lineart', 'fit': 'contain', 'position': 'center', 'area': 'free',
            'ink': 'BLUE', 'paper': 'WHITE', 'shadow': 'LTBLUE'}
MONITORS = ('full', 'compact', 'minimal')   # largest to smallest
BAND_MAX = 0.4   # share of the screen height the monitor may take

def monitor(theme=None):
    theme = palette.read_theme() if theme is None else theme
    m = theme.get('monitor', 'compact')
    if m not in MONITORS:
        raise ValueError('monitor "%s" does not exist (there are: %s)' % (m, ', '.join(MONITORS)))
    return m

def monitor_lines(mode, ncpu):
    """Text lines of the monitor (see State.sample_tasks in background.py)."""
    # 3 for the totals (memory/disk, their title, ProgressBars) and, per CPU,
    # its line plus the tasks'; the task header only if there are tasks
    per_cpu = {'full': 1 + 2 * 2, 'compact': 1 + 1, 'minimal': 1}[mode]
    return 3 + ncpu * per_cpu + (mode != 'minimal')

def band(asked, ncpu, screen_lines):
    """(mode that fits, band lines): the one asked for, or the next smaller that fits."""
    limit = max(4, int(screen_lines * BAND_MAX))
    for mode in MONITORS[MONITORS.index(asked):]:
        if monitor_lines(mode, ncpu) <= limit:
            return mode, monitor_lines(mode, ncpu)
    return 'minimal', limit   # not even minimal fits: the top CPUs are cut

def region(o, width, height, e, band_lines):
    """(x, y, width, height) in screen pixels where the picture may go."""
    if o['area'] == 'screen':
        return 0, 0, width, height
    c = 8 * e   # one text cell: the status line on top, the band below
    return 0, c, width, max(c, (height // c - band_lines - 1) * c)

def options(theme=None):
    """theme.json's "wallpaper" section with the defaults, or None (plain blue)."""
    theme = palette.read_theme() if theme is None else theme
    f = theme.get('wallpaper')
    if not isinstance(f, dict) or not f.get('image'):
        return None
    o = dict(DEFAULTS, **f)
    o['image'] = os.path.abspath(os.path.expanduser(o['image']))
    for key, valid in (('filter', FILTERS), ('fit', FITS), ('position', POSITIONS),
                       ('area', AREAS)):
        if o[key] not in valid:
            raise ValueError('wallpaper: %s "%s" does not exist (there are: %s)'
                             % (key, o[key], ', '.join(valid)))
    for key in ('ink', 'paper', 'shadow'):
        if o[key] is not None and str(o[key]).upper() not in palette.NAMES:
            raise ValueError('wallpaper: %s "%s" is not a palette color' % (key, o[key]))
    return o

# --- conversion -----------------------------------------------------------------

def _gauss(a, sigma):
    """Separable gaussian blur in numpy (Pillow's GaussianBlur doesn't take floats)."""
    import numpy as np
    r = max(1, int(3 * sigma + 0.5))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-x * x / (2 * sigma * sigma))
    k /= k.sum()
    for axis in (0, 1):
        p = np.pad(a, [(r, r) if e == axis else (0, 0) for e in (0, 1)], mode='edge')
        n = a.shape[axis]
        a = sum(k[i] * (p[i:i + n] if axis == 0 else p[:, i:i + n]) for i in range(2 * r + 1))
    return a

def _lineart(img, colors, o):
    """XDoG (Winnemoller, 2012): difference of two blurs, with a soft threshold.

    Where the picture suddenly darkens (a line, an edge) the difference goes
    negative and becomes ink. In drawings that are already line art the lines
    are their own; in photos they are the edges. The shadow is just the broad
    dark, by luminance.
    """
    import numpy as np
    from PIL import Image
    rgba = np.asarray(img, dtype=np.float32) / 255
    gray = rgba[..., :3] @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    # washed out or too dark picture: stretch to 2%..98%
    low, high = np.percentile(gray, (2, 98))
    gray = np.clip((gray - low) / max(high - low, 1e-3), 0, 1)
    g1, g2 = _gauss(gray, 0.7), _gauss(gray, 0.7 * 1.6)
    d = g1 - 0.98 * g2
    ink = d < -0.012
    idx = np.full(gray.shape, palette.NAMES.index(o['paper'].upper()), dtype=np.uint8)
    if o['shadow']:
        idx[_gauss(gray, 1.0) < 0.28] = palette.NAMES.index(o['shadow'].upper())
    idx[ink] = palette.NAMES.index(o['ink'].upper())
    rgb = np.array([palette.rgb255(c) for c in colors], dtype=np.uint8)[idx]
    alpha = (rgba[..., 3] >= 0.5).astype(np.uint8) * 255
    return Image.fromarray(np.dstack([rgb, alpha]), 'RGBA')

def _colors(img, colors):
    from PIL import Image
    pal = Image.new('P', (1, 1))
    values = [v for c in colors for v in palette.rgb255(c)]
    pal.putpalette(values + values[:3] * (256 - 16))   # the rest repeats the 1st: never picked extra
    alpha = img.getchannel('A').point(lambda v: 255 if v >= 128 else 0)
    q = img.convert('RGB').quantize(palette=pal, dither=Image.Dither.FLOYDSTEINBERG).convert('RGBA')
    q.putalpha(alpha)
    return q

def _sprite(img, colors):
    """Each pixel to the nearest VGA color, then to the palette's color of that name."""
    import numpy as np
    from PIL import Image
    a = np.asarray(img, dtype=np.int32)
    vga = np.array([palette.rgb255(c) for c in palette.VGA], dtype=np.int32)
    idx = ((a[..., None, :3] - vga[None, None]) ** 2).sum(-1).argmin(-1)
    rgb = np.array([palette.rgb255(c) for c in colors], dtype=np.uint8)[idx]
    alpha = (a[..., 3] >= 128).astype(np.uint8) * 255
    return Image.fromarray(np.dstack([rgb, alpha]), 'RGBA')

def _place(w0, h0, width, height, o):
    """(width, height, x, y) of the picture in a width x height area."""
    f = (min if o['fit'] == 'contain' else max)(width / w0, height / h0)
    w, h = max(1, round(w0 * f)), max(1, round(h0 * f))
    x = {'center': (width - w) // 2, 'left': 0, 'right': width - w}[o['position']]
    return w, h, x, (height - h) // 2

def convert(o, colors, width, height, e, reg=None):
    """The finished picture: RGBA width x height, transparent where the blue shows.

    reg: (x, y, width, height) of the screen where it goes (region()); default, the screen.
    """
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(Image.open(o['image'])).convert('RGBA')
    original = o['filter'] == 'original'
    rx, ry, rw, rh = reg or (0, 0, width, height)
    # the filter runs on the TempleOS grid (screen / scale), then magnifies without smoothing
    if original:
        gw, gh = width, height
    else:
        gw, gh = -(-width // e), -(-height // e)
        rx, ry, rw, rh = rx // e, ry // e, (rx + rw) // e - rx // e, (ry + rh) // e - ry // e
    w, h, x, y = _place(img.width, img.height, rw, rh, o)
    x, y = x + rx, y + ry
    sharp = o['filter'] == 'sprite'
    img = img.resize((w, h), Image.Resampling.NEAREST if sharp else Image.Resampling.LANCZOS)
    if o['filter'] == 'lineart':
        img = _lineart(img, colors, o)
    elif o['filter'] == 'colors':
        img = _colors(img, colors)
    elif sharp:
        img = _sprite(img, colors)
    # with "cover" the picture is larger than the region: crop it there, or it
    # spills behind the task monitor and the status line
    box = Image.new('RGBA', (rw, rh), (0, 0, 0, 0))
    box.paste(img, (x - rx, y - ry))
    screen = Image.new('RGBA', (gw, gh), (0, 0, 0, 0))
    screen.paste(box, (rx, ry))
    if not original and e > 1:
        screen = screen.resize((gw * e, gh * e), Image.Resampling.NEAREST).crop((0, 0, width, height))
    return screen

def cache_dir():
    base = os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache')
    return os.path.join(base, 'templeos')

def cache_key(o, colors, width, height, e, reg):
    st = os.stat(o['image'])
    data = json.dumps([VERSION, o, colors, width, height, e, reg, st.st_mtime_ns, st.st_size],
                      sort_keys=True)
    return hashlib.sha1(data.encode()).hexdigest()[:16]

def ready(o, colors, width, height, e, reg=None):
    """Path of the converted PNG; converts (and cleans up the old ones) if it doesn't exist yet."""
    folder = cache_dir()
    reg = list(reg or (0, 0, width, height))
    path = os.path.join(folder, 'wallpaper-%s.png' % cache_key(o, colors, width, height, e, reg))
    if not os.path.exists(path):
        os.makedirs(folder, exist_ok=True)
        tmp = path + '.new.png'
        convert(o, colors, width, height, e, reg).save(tmp)
        os.replace(tmp, path)
        for f in os.listdir(folder):   # one per screen is enough: the others are from before
            if f.startswith('wallpaper-') and f != os.path.basename(path) and not f.endswith('.new.png'):
                try:
                    os.remove(os.path.join(folder, f))
                except OSError:
                    pass
    return path

# --- command line -------------------------------------------------------------------

def _write_wallpaper(f):
    theme = palette.read_theme()
    if f is None:
        theme.pop('wallpaper', None)
    else:
        theme['wallpaper'] = f
    os.makedirs(palette.config_dir(), exist_ok=True)
    palette._write(palette.theme_file(), json.dumps(theme, indent=2, ensure_ascii=False) + '\n')

def main(a):
    if a and a[0] in ('-h', '--help', 'help'):
        show_help()
        return 0
    if not a:
        try:
            o = options()
        except ValueError as e:
            print(e)
            return 1
        print('plain blue' if o is None else '%(image)s\n  filter %(filter)s, fit %(fit)s, '
              'position %(position)s, area %(area)s' % o)
        return 0
    if a == ['none']:
        _write_wallpaper(None)
        return 0
    if a[0] == 'monitor':
        theme = palette.read_theme()
        if len(a) == 1:
            print(monitor(theme))
            return 0
        if a[1] not in MONITORS:
            print('monitor: %s' % ' | '.join(MONITORS), file=sys.stderr)
            return 1
        theme['monitor'] = a[1]
        os.makedirs(palette.config_dir(), exist_ok=True)
        palette._write(palette.theme_file(), json.dumps(theme, indent=2, ensure_ascii=False) + '\n')
        return 0
    if a[0] == 'preview' and len(a) >= 4:
        width, height = (int(v) for v in (a[4] if len(a) > 4 else '1280x1024').split('x'))
        e = int(a[5]) if len(a) > 5 else 2
        o = dict(DEFAULTS, image=os.path.abspath(os.path.expanduser(a[1])), filter=a[2])
        from PIL import Image
        _, n = band(monitor(), os.cpu_count() or 1, height // (8 * e))
        img = convert(o, palette.current(), width, height, e, region(o, width, height, e, n))
        blue = Image.new('RGBA', img.size, palette.rgb255(palette.current()[1]) + (255,))
        Image.alpha_composite(blue, img).convert('RGB').save(a[3])
        return 0
    image = os.path.expanduser(a[0])
    if not os.path.isfile(image):
        print('could not find the picture %s (Wallpaper --help shows the usage)' % image,
              file=sys.stderr)
        return 1
    f = dict((palette.read_theme().get('wallpaper') or {}))
    f['image'] = os.path.abspath(image)
    rest = a[1:]
    if rest and not rest[0].startswith('--'):
        f['filter'] = rest.pop(0)
    while len(rest) >= 2 and rest[0] in ('--fit', '--position', '--area'):
        f[rest[0][2:]] = rest[1]
        rest = rest[2:]
    if rest:
        print('did not understand: %s' % ' '.join(rest), file=sys.stderr)
        show_help(sys.stderr)
        return 2
    try:
        options({'wallpaper': f})
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    _write_wallpaper(f)
    return 0

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
