#!/usr/bin/env python3
"""Draws wenceslas.png, the Christmas wallpaper, from the original's own sprites.

TempleOS has a Christmas game: Demo/Games/Wenceslas.HC, Good King Wenceslas
carrying fire to the peasants on a snowy night, with the carol's melody in
Play() and its words in a PopUpOk. The scene takes its log cabin, bare tree,
burning tree and peasant, plus two pines from Apps/Titanium and
Demo/Games/BlackDiamond, and adds what the game draws in code: snow on the
ground and the moon ("Brightly shone the moon that night"). The big pine
gets lights and a star; the footsteps in the snow are the page's ("Mark my
footsteps, my good page").

Only the 16 VGA colors, at TempleOS resolution (640x400 fits the free area
of a 640x512 screen); the sky is transparent, so it's the palette's BLUE.
The wallpaper's "sprite" filter maps each color to the palette's color of
the same name, like the menu sprites.

Needs the extracted ISO (iso-extracted/, see the README):
  python3 data/christmas/scene.py [OUT.png]
"""
import math, os, random, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, 'extraction'))
import sprite
from PIL import Image, ImageDraw

W, H = 640, 400
P = {n: c + (255,) for n, c in zip(
    'BLACK BLUE GREEN CYAN RED PURPLE BROWN LTGRAY DKGRAY LTBLUE LTGREEN LTCYAN LTRED '
    'LTPURPLE YELLOW WHITE'.split(), sprite.PAL)}

def load(path, num):
    iso = os.path.join(ROOT, 'iso-extracted')
    src = open(os.path.join(iso, 'Kernel', 'FontStd.HC'), 'rb').read().decode('latin1')
    font = [int(x, 16) for x in re.findall(r'0x([0-9A-F]{16})', src)][:256]
    _, bins = sprite.doc_bins(os.path.join(iso, path))
    return sprite.render(bins[num], font)

def ground(x):
    return int(318 + 9 * math.sin(x / 83.0) + 5 * math.sin(x / 29.0 + 1.3))

def far_hill(x):
    return int(282 + 14 * math.sin(x / 120.0 + 2.0) + 6 * math.sin(x / 41.0))

def put(img, spr, x, bottom, k=1):
    """Pastes a sprite standing on `bottom`, magnified k times without smoothing."""
    if k != 1:
        spr = spr.resize((spr.width * k, spr.height * k), Image.NEAREST)
    img.alpha_composite(spr, (x, bottom - spr.height))
    return x, bottom - spr.height, spr.width, spr.height

def main(out):
    rand = random.Random(1225)
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # moon
    d.ellipse([52, 30, 84, 62], fill=P['WHITE'])
    for cx, cy, r in ((63, 42, 3), (74, 52, 2), (60, 54, 2)):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=P['LTGRAY'])

    # far hill with small pines on it
    for x in range(W):
        d.line([(x, far_hill(x)), (x, H)], fill=P['LTGRAY'])
    small = load('Apps/Titanium/Titanium.HC', 20)
    for x in (12, 70, 236, 300, 352, 590):
        put(img, small, x, far_hill(x + 14) + 6)

    # near snow, with a dithered edge where it meets the hill
    for x in range(W):
        g = ground(x)
        d.line([(x, g), (x, H)], fill=P['WHITE'])
        for y in range(g, min(H, g + 6)):
            if (x + y) % 2 == 0 and y - g < 3:
                d.point((x, y), fill=P['LTGRAY'])

    bare = load('Demo/Games/Wenceslas.HC', 7)
    put(img, bare, 116, ground(140) + 2)
    put(img, bare, 560, ground(585) + 2)

    # the log cabin, lit window and all
    cabin = load('Demo/Games/Wenceslas.HC', 10)
    put(img, cabin, 404, ground(480) + 18)

    # the Christmas tree: BlackDiamond's pine at 2x, lights and a star
    pine = load('Demo/Games/BlackDiamond.HC', 3)
    tx, ty, tw, th = put(img, pine, 214, ground(264) + 46, 2)
    for x in range(tx, tx + tw):   # half the trunk under the snow
        d.line([(x, ground(x) + 3), (x, ty + th)], fill=P['WHITE'])
    px = img.load()
    greens = [(x, y) for y in range(ty + 14, ty + th - 40) for x in range(tx, tx + tw)
              if px[x, y][:3] in (P['GREEN'][:3], P['LTGREEN'][:3])]
    lights = [P[c] for c in ('RED', 'YELLOW', 'LTBLUE', 'LTRED', 'LTPURPLE', 'LTCYAN')]
    taken = []
    for x, y in rand.sample(greens, len(greens)):
        if len(taken) >= 52:
            break
        if all(abs(x - a) > 5 or abs(y - b) > 5 for a, b in taken):
            taken.append((x, y))
            d.rectangle([x, y, x + 1, y + 1], fill=rand.choice(lights))
    sx, sy = tx + tw // 2 - 1, ty - 12   # star: a plus with diagonals, 2 pixels per point
    for dx, dy in ((0, -4), (0, -3), (0, -2), (0, -1), (0, 0), (0, 1), (0, 2), (0, 3), (0, 4),
                   (-4, 0), (-3, 0), (-2, 0), (-1, 0), (1, 0), (2, 0), (3, 0), (4, 0),
                   (-2, -2), (2, -2), (-2, 2), (2, 2), (-1, -1), (1, -1), (-1, 1), (1, 1)):
        if abs(dx) == abs(dy) and abs(dx) == 2:
            continue
        d.rectangle([sx + dx * 2, sy + dy * 2, sx + dx * 2 + 1, sy + dy * 2 + 1], fill=P['YELLOW'])
    d.rectangle([sx - 1, sy - 1, sx + 2, sy + 2], fill=P['WHITE'])

    # the yule log: a burning tree, and peasants coming to it
    fire = load('Demo/Games/Wenceslas.HC', 8)
    put(img, fire, 340, ground(358) + 4)
    peasant = load('Demo/Games/Wenceslas.HC', 12)
    put(img, peasant, 318, ground(323) + 3)
    put(img, peasant, 386, ground(391) + 3)
    put(img, peasant.transpose(Image.FLIP_LEFT_RIGHT), 300, ground(305) + 5)

    # the page's footsteps, from the left edge to the cabin door
    x = 6
    while x < 450:
        y = ground(x) + 22 + (3 if (x // 14) % 2 else 0) + int(10 * (x / 450.0))
        if not (200 <= x <= 330):   # not through the tree and the fire
            d.rectangle([x, y, x + 2, y + 1], fill=P['LTGRAY'])
        x += 14

    img.save(out)

if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'wenceslas.png'))
