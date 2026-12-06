#!/usr/bin/env python3
"""Makes the GTK3 theme "TempleOS-Thunar": Thunar with the look of TempleOS.

Unlike the "TempleOS" theme (only xfwm4's menus and Alt+Tab), this one
covers a whole app window: menu bar, toolbar, the path field, the list of
places, the file view, the copy and properties dialogs. theme-app.so applies
it (see theme-app.c), only in the session's Thunar process.

The original's colors and shapes:
- white background, blue text (BLUE), lines and selection in light blue
  (LTBLUE), as in DolDoc documents and in FileMgr (Adam/ABlkDev/FileMgr.HC);
- selection and the item under the mouse inverted, which is DolDoc's cursor;
- single line = normal, double line = focused, as in the frames
  (TextBorder in Adam/Gr/GrTextBase.HC);
- headers in purple (PURPLE), like FileMgr's "File Manager";
- the 8x8 font at real size (8px) and nothing rounded, no shadow or gradient;
- symbolic icons (single color), which take the text's blue.

Usage: make-theme.py [themes-folder]   (default: build/themes)
"""
import json, os, sys
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = os.path.join(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'build', 'themes'),
                    'TempleOS-Thunar', 'gtk-3.0')
GLYPHS = json.load(open(os.path.join(ROOT, 'data', 'font8x8.json')))
E = 2
C = 8 * E
sys.path.insert(0, os.path.join(ROOT, 'session'))
import palette, fonts
COLORS = palette.for_generators()   # the session's palette (palette.py); VGA by default
BLUE, WHITE = palette.rgb255(COLORS[1]), palette.rgb255(COLORS[15])

def glyph(ch, color):
    """A font character at 2x, only the lit dots (transparent background)."""
    im = Image.new('RGBA', (C, C), (0, 0, 0, 0))
    v = GLYPHS[ch]
    for y in range(8):
        for x in range(8):
            if (v >> (8 * y + x)) & 1:
                im.paste(color + (255,), (x * E, y * E, x * E + E, y * E + E))
    return im

os.makedirs(DEST, exist_ok=True)
# name -> character; each comes out in blue and in white (for a selected item)
ICONS = {
    'check': 0xFB,       # ticked box
    'dot': 0xFE,         # ticked radio: the original's little square
    'plus': ord('+'),    # expand a folder in the tree
    'minus': ord('-'),   # collapse
    'arrow': ord('>'),   # submenu
}
for name, ch in ICONS.items():
    glyph(ch, BLUE).save(os.path.join(DEST, name + '.png'))
    glyph(ch, WHITE).save(os.path.join(DEST, name + '-sel.png'))

open(os.path.join(DEST, 'gtk.css'), 'w').write(palette.swap_hex('''\
/* Made by thunar/make-theme.py -- don't edit by hand. */
@define-color blue #0000AA;
@define-color ltblue #5555FF;
@define-color purple #AA00AA;
@define-color gray #AAAAAA;
@define-color white #FFFFFF;

/* names GTK and some widgets look for */
@define-color theme_bg_color @white;
@define-color theme_fg_color @blue;
@define-color theme_base_color @white;
@define-color theme_text_color @blue;
@define-color theme_selected_bg_color @ltblue;
@define-color theme_selected_fg_color @white;
@define-color insensitive_fg_color @gray;
@define-color borders @ltblue;
/* Thunar paints the selection with these when the view isn't focused (a menu
   open, focus in the path field); without them the name was white on white */
@define-color theme_unfocused_bg_color @white;
@define-color theme_unfocused_fg_color @blue;
@define-color theme_unfocused_base_color @white;
@define-color theme_unfocused_text_color @blue;
@define-color theme_unfocused_selected_bg_color @ltblue;
@define-color theme_unfocused_selected_fg_color @white;

@keyframes spin { to { -gtk-icon-transform: rotate(1turn); } }

* {
  all: unset;
  @FONT@  /* with Temple Std: 1 font point = 1 pixel, only 8px and 16px come out sharp */
  -gtk-icon-style: symbolic;
  caret-color: @blue;
  -gtk-secondary-caret-color: @ltblue;
}

/* ---- roots ---- */
window, dialog, messagedialog, .background, popover, viewport, textview text {
  background-color: @white;
  color: @blue;
}
*:disabled { color: @gray; }
selection, *:selected, entry selection, label selection, textview text selection {
  background-color: @ltblue;
  color: @white;
}
headerbar {
  background-color: @ltblue;
  color: @white;
  min-height: 24px;
  padding: 0 8px;
}
headerbar button { border-color: transparent; color: @white; }
headerbar button:hover { background-color: @white; color: @ltblue; }
.dialog-action-area, .dialog-action-box { padding: 8px; }
.dialog-action-area button, .dialog-action-box button { margin-left: 8px; }

/* ---- menus (same drawing as the session's theme) ---- */
menubar { border-bottom: 2px solid @ltblue; }
menubar > menuitem { padding: 2px 16px; }
menu, .menu, .context-menu, tooltip {
  background-color: @white;
  color: @blue;
  border: 6px double @ltblue;
}
menu { padding: 6px 0; }
menuitem { padding: 0 16px; min-height: 20px; }
menuitem:hover, menubar > menuitem:hover {
  background-color: @ltblue;
  color: @white;
}
/* The shortcut (Ctrl+Z...) keeps the color inherited from the label: with a
   color of its own GTK 3 stopped drawing it outside the item under the mouse. */
menu separator { min-height: 2px; margin: 7px 0; background-color: @ltblue; }
menuitem arrow { min-width: 16px; min-height: 16px; -gtk-icon-source: url("arrow.png"); }
menuitem:hover arrow { -gtk-icon-source: url("arrow-sel.png"); }
menuitem check, menuitem radio { margin-right: 8px; }
tooltip { padding: 2px 8px; }

/* ---- toolbar ---- */
toolbar {
  padding: 2px 8px;
  border-bottom: 2px solid @ltblue;
}
toolbar separator { min-width: 2px; margin: 4px 8px; background-color: @ltblue; }
toolbar button { padding: 2px; border-color: transparent; }
toolbar toolitem { margin: 0 4px; }

/* ---- buttons: single line; the dialog's default gets the double line ---- */
button {
  padding: 4px 12px;
  min-height: 16px;
  min-width: 16px;
  border: 2px solid @ltblue;
  background-color: @white;
  color: @blue;
}
button.flat, button.image-button.flat, notebook tab button, .path-bar button {
  border-color: transparent;
}
button.image-button { padding: 4px; }
button:hover, button:active, button:checked {
  background-color: @ltblue;
  color: @white;
}
button:disabled { color: @gray; border-color: @gray; }
button.flat:disabled { border-color: transparent; }
/* Double line = 6px "double" (2 of line, 2 of gap, 2 of line), with 4px
   less padding so the button doesn't change size. No box-shadow: a user's
   ~/.config/gtk-3.0/gtk.css may zero box-shadow in every app. */
button.default, button.suggested-action, button:focus:not(.flat) {
  border: 6px double @ltblue;
  padding: 0 8px;
}
button.image-button:focus:not(.flat) { padding: 0; }

/* ---- text fields: single line, double when focused ---- */
entry, spinbutton:not(.vertical) {
  min-height: 20px;
  padding: 4px 10px;
  border: 2px solid @ltblue;
  background-color: @white;
  color: @blue;
}
spinbutton:not(.vertical) entry { border: none; padding: 0; min-height: 0; }
spinbutton:not(.vertical) button { border: none; border-left: 2px solid @ltblue; }
entry:focus, spinbutton:focus {
  border: 6px double @ltblue;
  padding: 0 6px;
}
entry:disabled { border-color: @gray; }
entry image { margin: 0 4px; }
entry progress { border-bottom: 2px solid @ltblue; }

/* ---- check boxes ---- */
check, radio {
  min-width: 16px;
  min-height: 16px;
  border: 2px solid @ltblue;
  background-color: @white;
  margin-right: 8px;
  -gtk-icon-source: none;
}
check:checked { -gtk-icon-source: url("check.png"); }
radio:checked { -gtk-icon-source: url("dot.png"); }
menuitem:hover check:checked { -gtk-icon-source: url("check-sel.png"); }
menuitem:hover radio:checked { -gtk-icon-source: url("dot-sel.png"); }
menuitem:hover check, menuitem:hover radio { background-color: @ltblue; border-color: @white; }
check:disabled, radio:disabled { border-color: @gray; }
switch {
  min-width: 48px;
  min-height: 16px;
  border: 2px solid @ltblue;
  padding: 2px;
  color: transparent;
}
switch slider { min-width: 16px; min-height: 16px; background-color: @gray; }
switch:checked slider { background-color: @ltblue; }

/* ---- lists and the file view ---- */
.view, treeview, iconview, list, textview {
  background-color: @white;
  color: @blue;
}
.view:selected, treeview:selected, iconview:selected, row:selected,
.view:selected:focus, treeview:selected:focus {
  background-color: @ltblue;
  color: @white;
}
row { padding: 2px 8px; }
treeview.view { -GtkTreeView-horizontal-separator: 8; -GtkTreeView-vertical-separator: 4; }
treeview.view header button {
  padding: 2px 8px;
  border: none;
  border-bottom: 2px solid @ltblue;
  color: @purple;
}
treeview.view header button:hover { background-color: @ltblue; color: @white; }
treeview.view header button:not(:last-child) { border-right: 2px solid @ltblue; }
treeview.view header button arrow { min-width: 16px; min-height: 16px; -gtk-icon-source: none; }
treeview.view expander {
  min-width: 16px;
  min-height: 16px;
  -gtk-icon-source: url("plus.png");
}
treeview.view expander:checked { -gtk-icon-source: url("minus.png"); }
treeview.view expander:selected { -gtk-icon-source: url("plus-sel.png"); }
treeview.view expander:checked:selected { -gtk-icon-source: url("minus-sel.png"); }
treeview.view.separator { min-height: 2px; color: @ltblue; }
treeview.view:drop(active) { border: 2px solid @ltblue; }
.view rubberband, treeview rubberband, rubberband {
  border: 2px solid @ltblue;
  background-color: alpha(@ltblue, 0.25);
}
/* The icon grid (ExoIconView) draws it as the .rubberband class on the view
   itself: without .view.rubberband it takes .view's white background, white on
   white. And 1px: while dragging it only repaints 1px around the rectangle, a
   wider border leaves a trail of the old ones inside. */
.view.rubberband, .rubberband {
  border: 1px solid @ltblue;
  background-color: alpha(@ltblue, 0.25);
}
.sidebar, .shortcuts-pane treeview { background-color: @white; }

/* ---- dividers, scrolling, tabs ---- */
paned > separator {
  min-width: 2px;
  min-height: 2px;
  background-color: @ltblue;
  -gtk-icon-source: none;
}
/* without the arrow buttons at the ends (GTK 3's default is to have them) */
scrollbar {
  -GtkScrollbar-has-backward-stepper: false;
  -GtkScrollbar-has-forward-stepper: false;
}
scrollbar.vertical:not(.overlay-indicator) { border-left: 2px solid @ltblue; }
scrollbar.horizontal:not(.overlay-indicator) { border-top: 2px solid @ltblue; }
scrollbar slider {
  min-width: 8px;
  min-height: 16px;
  margin: 4px;
  background-color: @ltblue;
}
scrollbar.horizontal slider { min-width: 16px; min-height: 8px; }
scrollbar slider:hover, scrollbar slider:active { background-color: @blue; }
scrollbar.overlay-indicator:not(.dragging):not(.hovering) slider {
  min-width: 4px;
  min-height: 4px;
  margin: 2px;
}
scrollbar.overlay-indicator.horizontal:not(.dragging):not(.hovering) slider { min-width: 16px; }
scrollbar.overlay-indicator.vertical:not(.dragging):not(.hovering) slider { min-height: 16px; }
scrolledwindow undershoot, scrolledwindow overshoot { background: none; }
notebook header { border-bottom: 2px solid @ltblue; }
notebook tab { padding: 2px 16px; color: @blue; }
notebook tab:checked { background-color: @ltblue; color: @white; }
notebook tab:checked button { color: @white; }
notebook tab button { padding: 0; margin-left: 8px; }
notebook > stack:not(:only-child) { background-color: @white; }
frame > border, .frame { border: none; }

/* ---- footer, notices, progress ---- */
statusbar {
  padding: 2px 8px;
  border-top: 2px solid @ltblue;
}
infobar { border-bottom: 2px solid @ltblue; padding: 4px 8px; }
infobar.warning, infobar.error { color: #AA0000; }
progressbar trough, levelbar trough {
  min-height: 12px;
  min-width: 12px;
  border: 2px solid @ltblue;
  padding: 2px;
}
progressbar progress, levelbar block.filled {
  min-height: 12px;
  background-color: @ltblue;
}
levelbar block { min-width: 4px; }
scale { min-height: 16px; min-width: 16px; padding: 8px; }
scale trough { min-height: 2px; min-width: 2px; background-color: @ltblue; }
scale highlight { background-color: @blue; }
scale slider { min-width: 16px; min-height: 16px; margin: -7px; background-color: @ltblue; }
spinner {
  opacity: 0;
  min-width: 16px;
  min-height: 16px;
  -gtk-icon-source: -gtk-icontheme("process-working-symbolic");
}
spinner:checked { opacity: 1; animation: spin 1s linear infinite; }
arrow {
  min-width: 16px;
  min-height: 16px;
  -gtk-icon-source: -gtk-icontheme("pan-down-symbolic");
}
arrow.right { -gtk-icon-source: -gtk-icontheme("pan-end-symbolic"); }
arrow.left { -gtk-icon-source: -gtk-icontheme("pan-start-symbolic"); }
arrow.up { -gtk-icon-source: -gtk-icontheme("pan-up-symbolic"); }
combobox button { padding: 2px 4px 2px 8px; }
combobox arrow { margin-left: 8px; }
separator { min-width: 2px; min-height: 2px; background-color: @ltblue; }
image { -gtk-icon-shadow: none; }
''', COLORS).replace('@FONT@', fonts.in_css(fonts.for_generators()['thunar'])))
print('theme in', os.path.dirname(DEST))
