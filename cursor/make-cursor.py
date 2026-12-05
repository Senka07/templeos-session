#!/usr/bin/env python3
"""Makes the "TempleOS" cursor theme (Xcursor) from the original's drawing.

DrawStdMs() (Adam/Gr/GrComposites.HC) calls GrArrow3(x+8,y+8 -> x,y): a
diagonal of 9 pixels with the two lines of the tip, 5 pixels each (w=2.75).
The original draws in XOR, so the arrow is black on white and yellow on blue;
Xcursor has no XOR, and the approximation is a black arrow with a white outline.
DrawWaitMs() becomes the wait cursor: a crossed-out red circle.
Each file carries the cursor in the session's four scales (session/scale.py),
nominal size 11, 22, 33 and 44: XCURSOR_SIZE (11 x scale) picks.

Usage: make-cursor.py [icons-folder]   (default: build/icons)
"""
import os, subprocess, sys, tempfile
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = os.path.join(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'build', 'icons'),
                    'TempleOS')
SCALES = (1, 2, 3, 4)
BLACK, WHITE, LTRED, RED = (0, 0, 0, 255), (255, 255, 255, 255), (255, 85, 85, 255), (170, 0, 0, 255)

def arrow(E):
    points = {(i, i) for i in range(9)} | {(0, i) for i in range(5)} | {(i, 0) for i in range(5)}
    im = Image.new('RGBA', ((9 + 2) * E, (9 + 2) * E), (0, 0, 0, 0))
    for x, y in points:  # outline: the 8 neighbors of each pixel of the arrow
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                im.paste(WHITE, ((x + 1 + dx) * E, (y + 1 + dy) * E, (x + 2 + dx) * E, (y + 2 + dy) * E))
    for x, y in points:
        im.paste(BLACK, ((x + 1) * E, (y + 1) * E, (x + 2) * E, (y + 2) * E))
    return im, (E, E)

def wait(E):
    t = 17
    im = Image.new('RGBA', (t, t), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((1, 1, 15, 15), outline=LTRED, width=3)
    d.line((2, 14, 14, 2), fill=LTRED, width=3)
    d.ellipse((1, 1, 15, 15), outline=RED, width=1)
    d.line((2, 14, 14, 2), fill=RED, width=1)
    return im.resize((t * E, t * E), Image.NEAREST), (t * E // 2, t * E // 2)

os.makedirs(os.path.join(DEST, 'cursors'), exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    for name, drawing in (('left_ptr', arrow), ('watch', wait)):
        cfg = os.path.join(tmp, name + '.cfg')
        lines = []
        for e in SCALES:
            im, (hx, hy) = drawing(e)
            png = os.path.join(tmp, '%s-%d.png' % (name, e))
            im.save(png)
            # nominal 11 x scale in both, so XCURSOR_SIZE finds the right pair
            lines.append('%d %d %d %s\n' % (11 * e, hx, hy, png))
        open(cfg, 'w').write(''.join(lines))
        subprocess.run(['xcursorgen', cfg, os.path.join(DEST, 'cursors', name)], check=True)

# TempleOS has a single pointer: every name becomes the arrow, except the wait ones.
# It needs ALL the names some app asks for: whatever is missing here libXcursor
# looks for in the "default" theme (~/.icons/default, usually another theme).
# That's how Okular's hand (Qt's openhand/pointing_hand) used to escape.
# Qt's names come from qxcbcursor.cpp; the hashes are the old names.
WAIT = ['wait', 'watch', 'progress', 'left_ptr_watch', 'half-busy',
          '0426c94ea35c87780ff01dc239897213', '00000000000000020006000e7e9ffc3f',
          '08e8e1c95fe2fc01f976f1e063a24ccd', '3ecb610c1bf2410f44200f48c40d3599']
ARROW = ['default', 'arrow', 'top_left_arrow', 'left_arrow', 'up_arrow', 'pointer', 'hand',
        'hand1', 'hand2', 'pointing_hand', 'openhand', 'closedhand', 'grab', 'grabbing',
        'dnd-none', 'dnd-ask', 'link', 'text', 'xterm', 'ibeam',
        'crosshair', 'cross', 'tcross', 'cross_reverse', 'diamond_cross', 'color-picker',
        'move', 'fleur', 'size_all', 'help', 'whats_this', 'question_arrow', 'left_ptr_help',
        'not-allowed', 'no-drop', 'forbidden', 'crossed_circle', 'circle', 'context-menu',
        'cell', 'plus', 'copy', 'alias', 'all-scroll', 'all-resize',
        'col-resize', 'row-resize', 'split_h', 'split_v', 'n-resize', 's-resize', 'e-resize',
        'w-resize', 'ne-resize', 'nw-resize', 'se-resize', 'sw-resize', 'ew-resize', 'ns-resize',
        'nesw-resize', 'nwse-resize', 'size_hor', 'size_ver', 'size_bdiag', 'size_fdiag',
        'h_double_arrow', 'v_double_arrow', 'double_arrow', 'fd_double_arrow', 'bd_double_arrow',
        'sb_h_double_arrow', 'sb_v_double_arrow', 'sb_up_arrow', 'sb_down_arrow',
        'sb_left_arrow', 'sb_right_arrow', 'top_side', 'bottom_side', 'left_side', 'right_side',
        'top_left_corner', 'top_right_corner', 'bottom_left_corner', 'bottom_right_corner',
        'ul_angle', 'ur_angle', 'll_angle', 'lr_angle', 'top_tee', 'bottom_tee', 'left_tee',
        'right_tee', 'X_cursor', 'pirate', 'dnd-move', 'dnd-copy', 'dnd-link', 'vertical-text',
        'zoom-in', 'zoom-out', 'pencil', 'right_ptr', 'center_ptr', 'draft', 'dotbox',
        'target', 'icon', 'draped_box', 'left-ptr',
        'e29285e634086352946a0e7090d73106', '5aca4d189052212118709018842178c0',
        '9d800788f1b08800ae810202380a0822', '208530c400c041818281048008011002',
        '03b6e0fcb3499374a867c041f52298f0', '5c6cd98b3f3ebcb1f9c7f1c204630408',
        'd9ce0ab605698f320427677b458ad60b', '00008160000006810000408080010102',
        '028006030e0e7ebffc7f7070c0600140', '50585d75b494802d0151028115016902',
        'fcf1c3c7cd4491d801f1e1c78f100000', '38c5dff7c7b8962045400281044508d2',
        'c7088f0f3e6c8088236ef8e1e3e70000', '2870a09082c103050810ffdffffe0204',
        'c07385c7190e701020ff7ffffd08103c', '043a9f68147c53184671403ffa811cc5',
        '14fef782d02440884392942c11205230', '1081e37283d90000800003c07f3ef6bf',
        '6407b0e94181790501fd1e167b474872', '640fb0e74195791501fd1ed57b41487f',
        'a2a266d0498c3104214a47bd64ab0fc8', 'b66166c04f8c3109214a4fbd64a50fc8',
        '4498f0e0c1937ffe01fd06f973665830', '9081237383d90e509aa00f00170e968f',
        'fcf21c00b30f7e3f83fe0dfd12e71cff']
# Invisible on purpose (fullscreen video hides the pointer): never become the arrow.
INVISIBLE = {'blank', 'none'}

# And whatever else the other installed themes have: any of them may be the
# "default" of the moment. Run again after installing a new cursor theme.
def installed_names():
    folders = os.environ.get('XCURSOR_PATH', '').split(':') if os.environ.get('XCURSOR_PATH') else [
        os.path.expanduser('~/.local/share/icons'), os.path.expanduser('~/.icons'),
        '/usr/share/icons', '/usr/share/pixmaps']
    found = {}
    for folder in folders:
        if not os.path.isdir(folder):
            continue
        for theme in os.listdir(folder):
            cur = os.path.join(folder, theme, 'cursors')
            if theme == 'TempleOS' or not os.path.isdir(cur):
                continue
            for n in os.listdir(cur):
                if n in found or n in INVISIBLE or n.startswith('.'):
                    continue
                target = os.path.basename(os.path.realpath(os.path.join(cur, n)))
                found[n] = 'watch' if (n in WAIT or target in WAIT) else 'left_ptr'
    return found

extras = installed_names()
ARROW = sorted((set(ARROW) | {n for n, a in extras.items() if a == 'left_ptr'}) - set(WAIT) - {'left_ptr'})
WAIT = sorted((set(WAIT) | {n for n, a in extras.items() if a == 'watch'}) - {'watch'})
for target, names in (('left_ptr', ARROW), ('watch', WAIT)):
    for n in names:
        p = os.path.join(DEST, 'cursors', n)
        if os.path.lexists(p):
            os.remove(p)
        os.symlink(target, p)
open(os.path.join(DEST, 'index.theme'), 'w').write(
    '[Icon Theme]\nName=TempleOS\nComment=TempleOS pointer (DrawStdMs), from 1x to 4x\n')
print('cursor in', DEST)
