#!/usr/bin/env python3
"""Snow on the background: flakes the size of one TempleOS pixel.

The original has no weather. Here the flakes live on the same grid as the
rest of the session: a flake is one pixel of the 640x512 screen (the real
screen divided by the scale), or a 2x2 block when it's close, magnified
without smoothing, in the palette's WHITE (near) and LTGRAY (far, slower). They fall between the status line and
the task monitor, behind every window, and drift a little from side to side.

In theme.json:
  "snow": "normal"        light, normal or heavy; false (or leaving it out) for none
  "snow": {"amount": "heavy", "wind": 4}
                          wind: TempleOS pixels per second to the right
                          (negative to the left), 0 by default

The background (background.py) reads it again when theme.json changes, like the
wallpaper: `Snow on`, `Snow heavy`, `Snow off` from the session terminal.

Usage:
  snow.py                    shows the current one
  snow.py light|normal|heavy chooses
  snow.py off                no snow
"""
import json, math, os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import palette

HELP = """Snow: flakes falling on the TempleOS session's background.

  Snow              shows the current setting
  Snow on           normal snow
  Snow light        a few flakes
  Snow heavy        a blizzard
  Snow off          no snow

Each flake is one TempleOS pixel (2x2 when it's
close), in the palette's WHITE (near) and LTGRAY
(far). It changes in a couple of seconds, without
logging out.
"""

# flakes per 10 000 TempleOS pixels of sky
AMOUNTS = {'light': 3.0, 'normal': 7.0, 'heavy': 15.0}
FPS = 25

def options(theme=None):
    """theme.json -> {'amount': ..., 'wind': ...} or None. ValueError if wrong."""
    if theme is None:
        theme = palette.read_theme()
    v = theme.get('snow', False)
    if v is False or v is None or v == 'off':
        return None
    if v is True or v == 'on':
        v = 'normal'
    if isinstance(v, str):
        v = {'amount': v}
    if not isinstance(v, dict):
        raise ValueError('snow: use light, normal, heavy or false')
    o = {'amount': v.get('amount', 'normal'), 'wind': v.get('wind', 0)}
    if o['amount'] not in AMOUNTS:
        raise ValueError('snow: "%s" is not light, normal or heavy' % o['amount'])
    if not isinstance(o['wind'], (int, float)):
        raise ValueError('snow: wind is a number (TempleOS pixels per second)')
    return o

class Flake:
    __slots__ = ('x', 'y', 'speed', 'sway', 'phase', 'period', 'near', 'size')

class Snow:
    """The flakes, in TempleOS pixels (the screen divided by the scale)."""
    def __init__(self, o, width, top, bottom, rand=None):
        self.o = o
        self.rand = rand or random.Random()
        self.width, self.top, self.bottom = width, top, bottom
        area = max(1, width * max(1, bottom - top))
        n = int(area / 10000 * AMOUNTS[o['amount']])
        self.flakes = [self._new(self.rand.uniform(top, bottom)) for _ in range(n)]

    def _new(self, y):
        f = Flake()
        f.near = self.rand.random() < 0.55
        f.size = 2 if f.near and self.rand.random() < 0.45 else 1
        f.x = self.rand.uniform(0, self.width)
        f.y = y
        f.speed = self.rand.uniform(16, 30) if f.near else self.rand.uniform(7, 14)
        f.sway = self.rand.uniform(2, 6) if f.near else self.rand.uniform(1, 3)
        f.phase = self.rand.uniform(0, 2 * math.pi)
        f.period = self.rand.uniform(2.5, 6.0)
        return f

    def step(self, dt, t):
        wind = self.o['wind']
        for i, f in enumerate(self.flakes):
            f.y += f.speed * dt
            f.x += wind * (1.0 if f.near else 0.6) * dt
            if f.y >= self.bottom:
                self.flakes[i] = self._new(self.top - self.rand.uniform(0, 4))
            elif f.x < -8 or f.x > self.width + 8:
                f.x %= self.width

    def points(self, t):
        """((x, y, size) near, (x, y, size) far): whole TempleOS pixels, on the grid."""
        near, far = [], []
        for f in self.flakes:
            x = int(f.x + f.sway * math.sin(2 * math.pi * t / f.period + f.phase)) % self.width
            y = int(f.y)
            if y >= self.top:
                (near if f.near else far).append((x, y, f.size))
        return near, far

def main(a):
    if a and a[0] in ('-h', '--help', 'help'):
        sys.stdout.write(HELP)
        return 0
    path = palette.theme_file()
    theme = palette.read_theme()
    if not a:
        try:
            o = options(theme)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
        print('off' if o is None else o['amount'] + (', wind %s' % o['wind'] if o['wind'] else ''))
        return 0
    choice = a[0]
    if choice == 'off':
        theme.pop('snow', None)
    elif choice == 'on':
        theme['snow'] = 'normal'
    elif choice in AMOUNTS:
        theme['snow'] = choice
    else:
        print('Snow: use on, light, normal, heavy or off', file=sys.stderr)
        return 1
    os.makedirs(palette.config_dir(), exist_ok=True)
    palette._write(path, json.dumps(theme, indent=2, ensure_ascii=False) + '\n')
    return 0

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
