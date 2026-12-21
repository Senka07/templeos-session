#!/usr/bin/env python3
"""Mascot: a character standing on the background who talks when clicked.

The original has no mascot. Here one stands in the free area of the
background (background.py), on top of the task monitor's band, behind every
window like the wallpaper. Her picture is pixel art in the 16 colors, drawn
at the session's scale without smoothing and recolored to the palette. A
click on her opens a speech balloon in a DolDoc frame with something to
think about: one of Terry's sayings (data/terry.txt, almost all from the
documents in TempleOS's /Doc), God's words (like F7) or a Bible verse. A
click on the balloon closes it; otherwise it goes away by itself. She never
talks on her own.

In theme.json:
  "mascot": "lain"                          the mascot's folder name
  "mascot": {"name": "lain", "side": "left"}   side: right (default) or left
  "mascot": false (or leaving it out)       no mascot

A mascot is a folder in ~/.config/templeos/mascots/NAME/:
  mascot.png    the picture, in TempleOS pixels (shown at the session's
                scale), drawn in the 16 VGA colors and transparent around
                her. `make` (below) makes one from any picture.
  mascot.json   optional:
                  {"name": "Lain",                   on the balloon's frame
                   "says": {"terry": 8, "god": 1, "bible": 1, "own": 0},
                   "credit": "Art: ..."}             who drew it
                "says" weighs where the sayings come from. Without it:
                terry 8, god 1, bible 1, and own 8 if sayings.txt exists.
  sayings.txt   optional: her own sayings ("own"), one per line; lines
                starting with # are comments.
  dance/        optional: the frames of a dance, PNGs like mascot.png,
                shown in the order of their names. With them, a right
                click on her opens a small window that starts and stops
                the dance. "dance_ms" in mascot.json is how long each
                frame stays (80 by default).

The background reads theme.json again when it changes, like the wallpaper,
and the picture when mascot.png changes: no need to log out.
"""
import json, os, random, re, sys
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import palette

HELP = """Mascot: a character on the TempleOS session's background.

  Mascot                shows the current one
  Mascot list           the mascots you have
  Mascot NAME           puts NAME on the background
  Mascot side left      on the left (or right)
  Mascot off            no mascot
  Mascot say [NAME]     prints something she would say
  Mascot make PICTURE NAME [--width N] [--credit TEXT]
                        makes a mascot from a picture

Click her to hear something; click the balloon
to close it. A right click opens a small window:
Dance (with a dance/ folder of frames in hers),
Say something and Other side.

make takes the background off (a plain light
one), keeps the biggest figure,
shrinks it to N TempleOS pixels wide (112 by
default) and turns it into the 16 colors. The
folder is ~/.config/templeos/mascots/NAME: touch
up mascot.png there with any paint program.
"""

SIDES = ('right', 'left')
SOURCES = ('terry', 'god', 'bible', 'own')
GOD_WORDS = 6       # words per "God says"

# ---------------------------------------------------------------- options

def folder(name=None):
    base = os.path.join(palette.config_dir(), 'mascots')
    return os.path.join(base, name) if name else base

def available():
    try:
        return sorted(n for n in os.listdir(folder())
                      if os.path.isfile(os.path.join(folder(n), 'mascot.png')))
    except OSError:
        return []

def options(theme=None):
    """theme.json -> {'name': ..., 'side': ...} or None. ValueError if wrong."""
    if theme is None:
        theme = palette.read_theme()
    v = theme.get('mascot', False)
    if v is False or v is None or v == 'off':
        return None
    if isinstance(v, str):
        v = {'name': v}
    if not isinstance(v, dict) or not isinstance(v.get('name'), str) or not v['name']:
        raise ValueError('mascot: use a folder name, {"name": ..., "side": ...} or false')
    o = {'name': v['name'], 'side': v.get('side', 'right')}
    if o['side'] not in SIDES:
        raise ValueError('mascot: side "%s" is not right or left' % o['side'])
    if '/' in o['name'] or o['name'].startswith('.'):
        raise ValueError('mascot: "%s" is not a folder name' % o['name'])
    return o

def info(name):
    """mascot.json with the defaults filled in."""
    try:
        j = json.load(open(os.path.join(folder(name), 'mascot.json')))
    except FileNotFoundError:
        j = {}
    own = os.path.isfile(os.path.join(folder(name), 'sayings.txt'))
    says = j.get('says') or {'terry': 8, 'god': 1, 'bible': 1, 'own': 8 if own else 0}
    bad = [k for k in says if k not in SOURCES]
    if bad:
        raise ValueError('mascot.json: "%s" is not one of %s' % (bad[0], ', '.join(SOURCES)))
    ms = j.get('dance_ms', 80)
    if not isinstance(ms, int) or not 20 <= ms <= 2000:
        raise ValueError('mascot.json: dance_ms is a whole number of ms, from 20 to 2000')
    return {'name': j.get('name') or name.capitalize(), 'says': says, 'credit': j.get('credit', ''),
            'dance_ms': ms}

def dance_frames(name):
    """The paths of the dance's frames, in order ([] without a dance)."""
    d = os.path.join(folder(name), 'dance')
    try:
        return [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.lower().endswith('.png')]
    except OSError:
        return []

# ---------------------------------------------------------------- what she says

def read_sayings(path):
    try:
        lines = open(path, encoding='utf-8').read().splitlines()
    except OSError:
        return []
    return [l.strip() for l in lines if l.strip() and not l.lstrip().startswith('#')]

VERSE = re.compile(r'(\d+:\d+) ')

def bible_verse(rand):
    """A random verse, 'text (Book chap:verse)': one whole verse, never cut."""
    import god
    lines = god.bible()
    first, last = god.BOOK_STARTS[0], min(god.BOOK_STARTS[-1] - 1, len(lines))
    for _ in range(20):
        n = rand.randrange(first, last - 60)
        text = ' '.join(l.strip() for l in lines[n - 1:n + 59])
        marks = list(VERSE.finditer(text))
        for a, b in zip(marks, marks[1:]):
            v = text[a.end():b.start()].strip()
            if 20 <= len(v) <= 220:
                book = god.verse(n).rsplit(' ', 1)[0]
                return '%s (%s %s)' % (v, book, a.group(1))
    return 'In the beginning God created the heaven and the earth. (Genesis 1:1)'

def god_says(rand):
    import god
    return 'God says: ' + ' '.join(rand.choice(god.words()) for _ in range(GOD_WORDS))

class Sayings:
    """Picks what to say: by the weights in mascot.json, without repeating
    a saying until all of its source has been said."""
    def __init__(self, name, rand=None):
        self.rand = rand or random.Random()
        self.weights = {k: v for k, v in info(name)['says'].items() if v > 0}
        self.lists = {'terry': read_sayings(os.path.join(ROOT, 'data', 'terry.txt')),
                      'own': read_sayings(os.path.join(folder(name), 'sayings.txt'))}
        self.bags = {}
        for k in ('terry', 'own'):
            if k in self.weights and not self.lists[k]:
                del self.weights[k]
        self.last = None

    def _from_list(self, k):
        bag = self.bags.get(k)
        if not bag:
            bag = self.lists[k][:]
            self.rand.shuffle(bag)
            if len(bag) > 1 and bag[-1] == self.last:   # the next round doesn't start with the last one
                bag[0], bag[-1] = bag[-1], bag[0]
            self.bags[k] = bag
        return bag.pop()

    def next(self):
        if not self.weights:
            return '...'
        k = self.rand.choices(list(self.weights), weights=list(self.weights.values()))[0]
        if k == 'god':
            s = god_says(self.rand)
        elif k == 'bible':
            s = bible_verse(self.rand)
        else:
            s = self._from_list(k)
        self.last = s
        return s

# ---------------------------------------------------------------- the picture

def recolor(img, colors):
    """Each pixel to the nearest VGA color, then to the palette's color of that name."""
    import numpy as np
    from PIL import Image
    a = np.asarray(img.convert('RGBA'), dtype=np.int32)
    vga = np.array([palette.rgb255(c) for c in palette.VGA], dtype=np.int32)
    idx = ((a[..., None, :3] - vga[None, None]) ** 2).sum(-1).argmin(-1)
    rgb = np.array([palette.rgb255(c) for c in colors], dtype=np.uint8)[idx]
    alpha = (a[..., 3] >= 128).astype(np.uint8) * 255
    return Image.fromarray(np.dstack([rgb, alpha]), 'RGBA')

def _without_background(img, threshold):
    """Transparent where the light background touches the border (flood fill)."""
    from PIL import Image, ImageDraw, ImageFilter
    if img.mode == 'RGBA' and img.getchannel('A').getextrema()[0] < 128:
        return img                                   # already has transparency
    import numpy as np
    rgb = img.convert('RGB')
    # 255 where all three channels are light; the fill marks with 128 what of it touches the border
    # (copy(): an image made by fromarray borrows numpy's memory, and floodfill on it does nothing)
    m = Image.fromarray(((np.asarray(rgb).min(-1) > threshold) * 255).astype(np.uint8), 'L').copy()
    w, h = m.size
    for x, y in [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)]:
        if m.getpixel((x, y)) == 255:
            ImageDraw.floodfill(m, (x, y), 128, thresh=0)
    # and 1 pixel more: the fringe where the drawing's edge was smoothed into the white
    alpha = m.point(lambda v: 0 if v == 128 else 255).filter(ImageFilter.MinFilter(3))
    out = rgb.convert('RGBA')
    out.putalpha(alpha)
    return out

def _biggest_figure(img):
    """Leaves only what touches the biggest opaque blob (a signature in a
    corner, a speck of dust: gone)."""
    from PIL import Image
    a = img.getchannel('A').load()
    w, h = img.size
    seen = [[False] * w for _ in range(h)]
    blobs = []
    for y0 in range(h):
        for x0 in range(w):
            if seen[y0][x0] or a[x0, y0] < 128:
                continue
            blob, todo = [], [(x0, y0)]
            seen[y0][x0] = True
            while todo:
                x, y = todo.pop()
                blob.append((x, y))
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < w and 0 <= ny < h and not seen[ny][nx] and a[nx, ny] >= 128:
                        seen[ny][nx] = True
                        todo.append((nx, ny))
            blobs.append(blob)
    if not blobs:
        raise ValueError('nothing left after taking the background off')
    keep = max(blobs, key=len)
    mask = Image.new('L', img.size, 0)
    m = mask.load()
    for x, y in keep:
        m[x, y] = 255
    out = img.copy()
    out.putalpha(mask)
    return out.crop(mask.getbbox())

def outline(img):
    """Light pixels on her edge become BLACK: the outline pixel art has, and
    no pale fringe left over from the background."""
    import numpy as np
    from PIL import Image
    a = np.asarray(img).copy()
    solid = a[..., 3] >= 128
    pad = np.pad(solid, 1)
    pad[-1, 1:-1] = solid[-1]      # the bottom is where she's cut off, standing on the band: no line
    edge = solid & ~(pad[:-2, 1:-1] & pad[2:, 1:-1] & pad[1:-1, :-2] & pad[1:-1, 2:])
    light = a[..., :3].astype(int).sum(-1) > 3 * 0x60
    a[edge & light, :3] = 0
    return Image.fromarray(a, 'RGBA')

def make(picture, name, width=112, credit='', threshold=235):
    """A picture -> ~/.config/templeos/mascots/NAME/mascot.png (+ mascot.json)."""
    from PIL import Image
    img = _without_background(Image.open(picture), threshold)
    img = img.crop(img.getchannel('A').point(lambda v: 255 if v >= 128 else 0).getbbox())
    target = width
    for _ in range(3):
        height = max(1, round(img.height * width / img.width))
        # premultiplied, so the transparent background doesn't bleed into the edges
        small = img.convert('RGBa').resize((width, height), Image.LANCZOS).convert('RGBA')
        small = outline(_biggest_figure(recolor(small, palette.VGA)))
        if abs(small.width - target) <= 1:
            break
        # what was dropped (a signature beside her) made her narrower: once more, bigger
        width = round(width * target / small.width)
    os.makedirs(folder(name), exist_ok=True)
    png = os.path.join(folder(name), 'mascot.png')
    small.save(png)
    j = os.path.join(folder(name), 'mascot.json')
    if not os.path.exists(j):
        data = {'name': name.capitalize(), 'says': {'terry': 8, 'god': 1, 'bible': 1}}
        if credit:
            data['credit'] = credit
        palette._write(j, json.dumps(data, indent=2, ensure_ascii=False) + '\n')
    return png, small.size

# ---------------------------------------------------------------- on the background

class Mascot:
    """What background.py draws: the picture at the scale, where she stands
    and her balloon. Cairo only; the background calls place() when the
    screen or the band change."""
    BALLOON_COLS = 32     # text columns inside the frame
    BALLOON_ROWS = 8
    TAIL = 10             # TempleOS pixels from the balloon to her

    def __init__(self, o, colors, e):
        import cairo
        from PIL import Image
        self.o, self.e = o, e
        self.path = os.path.join(folder(o['name']), 'mascot.png')
        self.dance_paths = dance_frames(o['name'])
        self.mtime = self._mtimes()
        self.info = info(o['name'])
        self.sayings = Sayings(o['name'])
        # (surface, alpha, w, h): the picture, then the dance's frames
        self.still = self._frame(Image.open(self.path), colors, cairo)
        self.dance = [self._frame(Image.open(f), colors, cairo) for f in self.dance_paths]
        self.frame = self.still
        self.w, self.h = self.still[2], self.still[3]
        self.x = self.y = None          # None: doesn't fit on this screen
        self.lines = None               # the balloon's text, when she's talking
        self.box = None                 # (x, y, w, h) of the balloon

    def _frame(self, img, colors, cairo):
        from PIL import Image
        e = self.e
        img = recolor(img, colors)
        w, h = img.width * e, img.height * e
        big = img.resize((w, h), Image.NEAREST)
        r, g, b, a = big.split()
        # cairo wants premultiplied color: a clear pixel must be black too, or
        # its color is added on top of what's under her
        r, g, b = (Image.composite(ch, Image.new('L', big.size, 0), a) for ch in (r, g, b))
        bgra = Image.merge('RGBA', (b, g, r, a)).tobytes()
        surface = cairo.ImageSurface.create_for_data(bytearray(bgra), cairo.FORMAT_ARGB32, w, h, w * 4)
        return surface, a, w, h

    def _mtimes(self):
        return tuple(os.stat(f).st_mtime_ns for f in [self.path] + self.dance_paths)

    def changed(self):
        try:
            return dance_frames(self.o['name']) != self.dance_paths or self._mtimes() != self.mtime
        except OSError:
            return True

    def can_dance(self):
        return bool(self.dance)

    def show(self, i):
        """Frame i of the dance (None: the picture). Returns the area to
        redraw (the old frame and the new), or None if she's not on screen."""
        old = self.rect()
        self.frame = self.still if i is None else self.dance[i % len(self.dance)]
        self.align()
        new = self.rect()
        if old is None or new is None:
            return None
        x0, y0 = min(old[0], new[0]), min(old[1], new[1])
        x1 = max(old[0] + old[2], new[0] + new[2])
        y1 = max(old[1] + old[3], new[1] + new[3])
        return x0, y0, x1 - x0, y1 - y0

    def rect(self):
        if self.x is None:
            return None
        return self.x, self.y, self.frame[2], self.frame[3]

    def align(self):
        """A frame narrower or wider than the picture keeps the same side
        against the edge and the feet on the band."""
        if self.x is None:
            return
        w, h = self.frame[2], self.frame[3]
        if self.o['side'] == 'right':
            self.x = self.base_x + self.w - w
        else:
            self.x = self.base_x
        self.y = self.base_y + self.h - h

    def place(self, width, top, bottom, margin):
        """Feet on `bottom` (the band's top), against the side; hidden if she
        doesn't fit between the status line (`top`) and the band."""
        if bottom - top < self.h or width < self.w + 2 * margin:
            self.x = self.y = None
        else:
            self.x = width - self.w - margin if self.o['side'] == 'right' else margin
            self.y = bottom - self.h
            self.base_x, self.base_y = self.x, self.y
            self.align()
        self.width, self.top = width, top
        if self.lines:
            self.layout()

    def hit(self, x, y):
        if self.x is None:
            return False
        _, alpha, w, h = self.frame
        px, py = int(x - self.x), int(y - self.y)
        return 0 <= px < w and 0 <= py < h and alpha.getpixel((px, py)) >= 128

    def on_balloon(self, x, y):
        b = self.box
        return bool(b) and b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3]

    def talk(self, text_module):
        """Something new to say: returns how many ms to keep it up."""
        import textwrap
        s = self.sayings.next()
        lines = textwrap.wrap(text_module.to_glyphs(s), self.BALLOON_COLS) or ['']
        if len(lines) > self.BALLOON_ROWS:
            lines = lines[:self.BALLOON_ROWS]
            lines[-1] = lines[-1][:self.BALLOON_COLS - 3] + '...'
        self.lines = lines
        self.layout()
        return min(15000, 4000 + 60 * len(s))

    def hush(self):
        self.lines, self.box = None, None

    def layout(self):
        """The balloon beside her head, towards the middle of the screen;
        above her if there's no room beside."""
        if self.x is None:
            self.box = None
            return
        c = 8 * self.e
        cols = max(len(l) for l in self.lines) + 4
        rows = len(self.lines) + 2
        w, h = cols * c, rows * c
        gap = self.TAIL * self.e
        y = self.base_y + self.h // 3 - h
        if self.o['side'] == 'right':
            x = self.base_x - w - gap
        else:
            x = self.base_x + self.w + gap
        if x < 0 or x + w > self.width:
            x = min(max(0, self.base_x + (self.w - w) // 2), self.width - w)
            y = self.base_y - h - gap
        y = max(self.top, y)
        self.box = (x - x % self.e, y - y % self.e, w, h)

    def draw(self, cr):
        if self.x is not None:
            cr.set_source_surface(self.frame[0], self.x, self.y)
            cr.paint()

    def draw_balloon(self, cr, text_module, fg, bg):
        if not self.lines or not self.box:
            return
        write, rgb = text_module.write, text_module.rgb
        H, V, TL, TR, BL, BR = '\x02', '\x04', '\x06', '\x08', '\x0a', '\x0c'
        x, y, w, h = self.box
        c = 8 * self.e
        cols = w // c
        cr.save()
        cr.translate(x, y)
        title = text_module.to_glyphs(self.info['name'])[:cols - 4]
        write(cr, 0, 0, TL + title + H * (cols - 2 - len(title)) + TR, fg, bg)
        for i, line in enumerate(self.lines):
            write(cr, 0, i + 1, V + ' ' + line.ljust(cols - 4) + ' ' + V, fg, bg)
        write(cr, 0, len(self.lines) + 1, BL + H * (cols - 2) + BR, fg, bg)
        cr.restore()
        # the tail: a wedge of TempleOS pixels from the balloon's last row
        # down towards her face, outlined like the frame
        e = self.e
        if abs((y + h) - (self.base_y + self.h // 3)) < c:
            right = self.o['side'] == 'right'
            y0 = y + h - c + 2 * e
            for i in range(self.TAIL):
                px = x + w + i * e if right else x - (i + 1) * e
                top, bottom = y0 + i * e, y0 + (self.TAIL + 1) * e
                cr.set_source_rgb(*rgb(bg))
                cr.rectangle(px, top, e, bottom - top)
                cr.fill()
                cr.set_source_rgb(*rgb(fg))
                cr.rectangle(px, top, e, e)
                cr.rectangle(px, bottom - e, e, e)
                cr.fill()

# ---------------------------------------------------------------- command line

def _save(theme):
    os.makedirs(palette.config_dir(), exist_ok=True)
    palette._write(palette.theme_file(), json.dumps(theme, indent=2, ensure_ascii=False) + '\n')

def main(a):
    if a and a[0] in ('-h', '--help', 'help'):
        sys.stdout.write(HELP)
        return 0
    theme = palette.read_theme()
    try:
        o = options(theme)
    except ValueError as e:
        print(e, file=sys.stderr)
        o = None
        if a and a[0] not in ('off', 'make', 'list'):
            return 1
    if not a:
        if o is None:
            print('off')
        else:
            print('%s, %s%s' % (o['name'], o['side'],
                                '' if o['name'] in available() else ' (missing: ' + folder(o['name']) + ')'))
        return 0
    cmd = a[0]
    if cmd == 'list':
        for n in available():
            i = info(n)
            print(n + ('  ' + i['credit'] if i['credit'] else ''))
        return 0
    if cmd == 'off':
        theme.pop('mascot', None)
        _save(theme)
        return 0
    if cmd == 'side':
        if len(a) != 2 or a[1] not in SIDES or o is None:
            print('Mascot side: left or right, with a mascot on' if o is None
                  else 'Mascot side: left or right', file=sys.stderr)
            return 1
        theme['mascot'] = {'name': o['name'], 'side': a[1]}
        _save(theme)
        return 0
    if cmd == 'say':
        name = a[1] if len(a) > 1 else (o and o['name'])
        if not name or name not in available():
            print('Mascot say: which mascot? (Mascot list)', file=sys.stderr)
            return 1
        print(Sayings(name).next())
        return 0
    if cmd == 'make':
        rest, width, credit = [], 112, ''
        it = iter(a[1:])
        for v in it:
            if v == '--width':
                width = int(next(it, '112'))
            elif v == '--credit':
                credit = next(it, '')
            else:
                rest.append(v)
        if len(rest) != 2 or not 16 <= width <= 320:
            print('usage: Mascot make PICTURE NAME [--width 16..320] [--credit TEXT]', file=sys.stderr)
            return 1
        try:
            png, size = make(os.path.expanduser(rest[0]), rest[1], width, credit)
        except (OSError, ValueError) as e:
            print('Mascot make: %s' % e, file=sys.stderr)
            return 1
        print('%s: %dx%d TempleOS pixels. `Mascot %s` puts her on.' % (png, size[0], size[1], rest[1]))
        return 0
    if cmd not in available():
        print('Mascot: "%s" does not exist (there are: %s)' % (cmd, ', '.join(available()) or 'none'),
              file=sys.stderr)
        return 1
    side = o['side'] if o else 'right'
    if '--side' in a[1:]:
        side = a[a.index('--side') + 1] if a.index('--side') + 1 < len(a) else ''
        if side not in SIDES:
            print('Mascot: --side left or right', file=sys.stderr)
            return 1
    theme['mascot'] = cmd if side == 'right' else {'name': cmd, 'side': side}
    _save(theme)
    return 0

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
