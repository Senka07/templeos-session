#!/bin/sh
# Puts the TempleOS session's theme, font and configs in a HOME.
# Usage: sh install.sh [home]   (default: $HOME; test.sh passes a fake HOME)
# Only writes to new paths that belong to the session alone:
#   ~/.local/share/themes/TempleOS   ~/.local/share/themes/TempleOS-Thunar
#   ~/.local/share/icons/TempleOS (cursor)   ~/.local/share/icons/TempleOS-Thunar
#   ~/.local/share/fonts/TempleStd.ttf
#   ~/.config/fontconfig/conf.d/60-templeos.conf   ~/.config/templeos/
#   ~/.local/share/applications/templeos-settings.desktop (only shown in the session)
# and makes build/templeos.desktop, the login manager's entry.
set -e
D=$(cd "$(dirname "$0")/.." && pwd)
H=${1:-$HOME}
CFG=$H/.config/templeos
XML=$CFG/xfconf-home/xfce4/xfconf/xfce-perchannel-xml

# An install from before the English names: converted once, with a backup
python3 -I "$D/session/migrate.py" "$H"

# TempleStd.ttf and font8x8.json already come in the repository. To make them
# again from the extracted ISO, see the README: doing it at every install would
# change the versioned TTF (it keeps the date it was made).
if [ ! -f "$D/font/TempleStd.ttf" ]; then
  python3 -I "$D/font/make-font.py" >/dev/null
fi
python3 -I "$D/cursor/make-cursor.py" "$H/.local/share/icons" >/dev/null

mkdir -p "$H/.local/share/fonts" "$H/.config/fontconfig/conf.d" "$XML" "$CFG/zsh"
cp "$D/font/TempleStd.ttf" "$H/.local/share/fonts/"
cp "$D/session/config/60-templeos.conf" "$H/.config/fontconfig/conf.d/"
cp "$D/session/config/xfwm4.xml" "$XML/"
sed "s|@ROOT@|$D|g" "$D/session/config/zshrc" > "$CFG/zsh/.zshrc"
# the module that applies the TempleOS-Thunar theme only to Thunar (thunar/theme-app.c)
if ! gcc -O2 -shared -fPIC -o "$CFG/theme-app.so" "$D/thunar/theme-app.c" \
     $(pkg-config --cflags --libs gtk+-3.0) 2>/dev/null; then
  echo "warning: no gcc or gtk3 to build thunar/theme-app.c; Thunar keeps its usual theme" >&2
fi
# The screen locker (lock/lock.c); without it Ctrl+Alt+L uses the fallback
python3 -I "$D/lock/make-font-h.py" > "$CFG/font8x8.h"
if ! gcc -O2 -Wall -I"$CFG" -o "$CFG/lock" "$D/lock/lock.c" -lX11 -lpam 2>"$CFG/lock.log"; then
  rm -f "$CFG/lock"
  echo "warning: could not build lock/lock.c (see $CFG/lock.log); Ctrl+Alt+L falls back to dm-tool" >&2
fi
sed "s|@CFG@|$CFG|g" "$D/session/config/fastfetch.jsonc" > "$CFG/fastfetch.jsonc"
# The Settings window (session/settings.py) in the app finder; OnlyShowIn
# keeps it out of other desktops' menus
mkdir -p "$H/.local/share/applications"
sed "s|@ROOT@|$D|g" "$D/session/templeos-settings.desktop" \
  > "$H/.local/share/applications/templeos-settings.desktop"
# The files people edit are only copied the first time
for f in menu.json programs.json session.conf theme.json; do
  [ -e "$CFG/$f" ] || cp "$D/session/config/$f" "$CFG/"
done
# With theme.json's palette (session/palette.py): xfwm4 and Thunar themes,
# Thunar icons, kitty.conf and the fastfetch logo, and palette.txt
TEMPLEOS_CFG="$CFG" python3 -I "$D/session/palette.py" install "$H"
# -f: overwriting TempleStd.ttf doesn't change the folder's date, and without -f
# fc-cache thinks nothing changed and apps keep the old font
fc-cache -f "$H/.local/share/fonts" >/dev/null 2>&1 || true

mkdir -p "$D/build"
sed "s|@ROOT@|$D|g" "$D/session/templeos.desktop" > "$D/build/templeos.desktop"
echo "installed in $H"
