#!/usr/bin/env python3
"""Makes the xfwm4 theme "TempleOS" from the glyphs in data/font8x8.json.

The TempleOS frame is text: TextBorder() (Adam/Gr/GrTextBase.HC) draws the
border with the font's characters 2-13, and the focused window's border uses
the double-line ones (solid = task==sys_focus_task, Adam/Gr/GrScrn.HC). So
each piece here is an 8x8 glyph scaled E times, in light blue on white
(border_attr of drive C:), with the RGB of the session's palette
(session/palette.py). One theme comes out per scale (see session/scale.py):
"TempleOS" is the 2x one, the others are "TempleOS-1x", "TempleOS-3x",
"TempleOS-4x".

The title bar follows DocBorderNew() (Adam/DolDoc/DocTerm.HC): "MENU" against
the left corner, the inverted title in the center, "[X]" against the right
corner. In xfwm4 "MENU" is the window menu button and "[X]" the close one.

Usage: make-theme.py [themes-folder]   (default: build/themes)
"""
import json, os, sys, textwrap
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'build', 'themes')
GLYPHS = json.load(open(os.path.join(ROOT, 'data', 'font8x8.json')))
E = 2            # the current scale (make() changes it): the original's 640x480 becomes 1280x960 at 2x
C = 8 * E        # side of a text cell
DEST = None
sys.path.insert(0, os.path.join(ROOT, 'session'))
import palette
COLORS = palette.for_generators()   # the session's palette (palette.py); VGA by default
WHITE, BLUE, LTBLUE = (palette.rgb255(COLORS[i]) for i in (15, 1, 9))

def cell(ch, fg=LTBLUE, bg=WHITE):
    im = Image.new('RGB', (C, C), bg)
    v = GLYPHS[ch]
    for y in range(8):
        for x in range(8):
            if (v >> (8 * y + x)) & 1:
                im.paste(fg, (x * E, y * E, x * E + E, y * E + E))
    return im

def text(s, fg=LTBLUE, bg=WHITE):
    im = Image.new('RGB', (C * len(s), C), bg)
    for i, ch in enumerate(s.encode('latin1')):
        im.paste(cell(ch, fg, bg), (i * C, 0))
    return im

def xpm(im, name):
    im = im.convert('RGB')
    colors = sorted(c for _, c in im.getcolors())
    sym = {c: '.#abcdefghijklmnopqrstuvwxyz'[i] for i, c in enumerate(colors)}
    w, h = im.size
    lines = ['"%d %d %d 1",' % (w, h, len(colors))]
    lines += ['"%s c #%02X%02X%02X",' % (sym[c], *c) for c in colors]
    px = im.load()
    lines += ['"%s"%s' % (''.join(sym[px[x, y]] for x in range(w)), ',' if y < h - 1 else '')
              for y in range(h)]
    open(os.path.join(DEST, name + '.xpm'), 'w').write(
        '/* XPM */\nstatic char * %s[] = {\n%s\n};\n' % (name.replace('-', '_'), '\n'.join(lines)))

def make(e):
    global E, C, DEST
    E, C = e, 8 * e
    DEST = os.path.join(BASE, 'TempleOS' if e == 2 else 'TempleOS-%dx' % e, 'xfwm4')
    os.makedirs(DEST, exist_ok=True)
    # (horizontal, vertical, top-left, top-right, bottom-left, bottom-right): +1 = double line
    BORDERS = {'active': (3, 5, 7, 9, 11, 13), 'inactive': (2, 4, 6, 8, 10, 12)}
    for state, (h, v, tl, tr, bl, br) in BORDERS.items():
        xpm(cell(tl), 'top-left-' + state)
        xpm(cell(tr), 'top-right-' + state)
        xpm(cell(bl), 'bottom-left-' + state)
        xpm(cell(br), 'bottom-right-' + state)
        xpm(cell(h), 'bottom-' + state)
        xpm(cell(v), 'left-' + state)
        xpm(cell(v), 'right-' + state)
        for n in (1, 2, 4, 5):
            xpm(cell(h), 'title-%d-%s' % (n, state))
        xpm(Image.new('RGB', (C, C), LTBLUE), 'title-3-' + state)  # the inverted title's background
        # Buttons: MENU always inverted (in the original it blinks), [X] normal;
        # pressed inverts, which is the only visual feedback that makes sense here.
        for suffix in ('', '-prelight'):
            xpm(text('MENU', WHITE, LTBLUE), 'menu-%s%s' % (state, suffix))
            xpm(text('[X]'), 'close-%s%s' % (state, suffix))
        # Buttons TempleOS doesn't have: only the border's line, in case someone puts them in the layout.
        for b in ('hide', 'maximize', 'maximize-toggled', 'shade', 'shade-toggled',
                  'stick', 'stick-toggled'):
            for suffix in ('', '-prelight', '-pressed'):
                xpm(cell(h), '%s-%s%s' % (b, state, suffix))
    xpm(text('MENU'), 'menu-pressed')
    xpm(text('[X]', WHITE, LTBLUE), 'close-pressed')

    open(os.path.join(DEST, 'themerc'), 'w').write(palette.swap_hex(textwrap.dedent('''\
    # Made by xfwm4/make-theme.py -- don't edit by hand.
    active_text_color=#FFFFFF
    inactive_text_color=#FFFFFF
    title_shadow_active=false
    title_shadow_inactive=false
    button_offset=0
    button_spacing=0
    full_width_title=false
    title_horizontal_offset=0
    title_vertical_offset_active=0
    title_vertical_offset_inactive=0
    maximized_offset=0
    '''), COLORS))

    # GTK3 only for the session's processes (xfwm4 and background.py get
    # GTK_THEME=TempleOS; apps don't): the window menu, the Alt+Tab list and
    # xfwm4's own dialogs. That's why the selectors can be generic. The double
    # frame imitates the double-line glyph (at 2x, 2px strokes with a 2px gap).
    GTK = os.path.join(os.path.dirname(DEST), 'gtk-3.0')
    os.makedirs(GTK, exist_ok=True)
    # GtkCheckMenuItem uses the marker's width also as the line's minimum
    # height, so DolDoc's "[X]" (48px) left each item 56px tall. What stays is
    # the check glyph (0xFB) in a single cell.
    def icon(ch):
        im = cell(ch, BLUE, WHITE).convert('RGBA')
        im.putalpha(cell(ch, (255, 255, 255), (0, 0, 0)).convert('L'))
        return im
    icon(0xFB).save(os.path.join(GTK, 'checked.png'))
    icon(ord(' ')).save(os.path.join(GTK, 'unchecked.png'))
    icon(ord('>')).save(os.path.join(GTK, 'arrow.png'))
    css = textwrap.dedent('''\
    /* Made by xfwm4/make-theme.py -- don't edit by hand. */
    /* xfwm4's built-in Alt+Tab CSS uses these colors. */
    @define-color theme_bg_color #FFFFFF;
    @define-color theme_fg_color #0000AA;
    @define-color theme_selected_bg_color #5555FF;
    @define-color theme_selected_fg_color #FFFFFF;
    * {
      all: unset;
      font: 12pt "Temple Std";
      -gtk-icon-style: regular;
    }
    /* color only on the roots: with "all: unset" color goes back to inheriting,
       and the label of a selected item turns white along with the item */
    window, menu, .menu, .context-menu, popover, tooltip {
      background-color: #FFFFFF;
      color: #0000AA;
    }
    menu, .menu, .context-menu, tooltip, .xfwm-tabwin {
      border: 6px double #5555FF;
    }
    menu { padding: 6px 0; }
    #xfwm-tabwin { border: 6px double #5555FF; border-radius: 0; padding: 0; background-color: #FFFFFF; }
    #xfwm-tabwin button { background-color: #FFFFFF; color: #0000AA; }
    #xfwm-tabwin button:hover, #xfwm-tabwin button:checked, #xfwm-tabwin button:focus,
    #xfwm-tabwin button:selected { background-color: #5555FF; color: #FFFFFF; }
    menuitem, button, label { padding: 0 16px; min-height: 16px; }
    menuitem:hover, row:selected, *:selected {
      background-color: #5555FF;
      color: #FFFFFF;
    }
    menuitem:disabled, label:disabled { color: #AAAAAA; }
    separator { min-height: 2px; margin: 7px 0; background-color: #5555FF; }
    check, radio {
      min-width: 16px; min-height: 16px;
      -gtk-icon-source: url("unchecked.png");
    }
    check:checked, radio:checked { -gtk-icon-source: url("checked.png"); }
    menuitem arrow { min-width: 16px; min-height: 16px; -gtk-icon-source: url("arrow.png"); }
    ''')
    # The sizes above are 2x's; taken to the current scale
    css = (css.replace('min-height: 2px; margin: 7px 0', 'min-height: %dpx; margin: %dpx 0'
                       % (E, (C - E) // 2))
              .replace('12pt', '%dpt' % (6 * E)).replace('16px', '%dpx' % C)
              .replace('6px', '%dpx' % (3 * E)))
    open(os.path.join(GTK, 'gtk.css'), 'w').write(palette.swap_hex(css, COLORS))
    print('theme in', os.path.dirname(DEST))

for e in (1, 2, 3, 4):
    make(e)
