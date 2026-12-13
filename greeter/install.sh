#!/bin/sh
# Installs the TempleOS login screen. Needs root, from your own user:
#   sudo sh greeter/install.sh
#
# What it does (greeter/uninstall.sh undoes all of it):
#  - copies the greeter and the session modules it uses to /usr/share/templeos-greeter
#    (the greeter runs as the lightdm user, which can't read your home folder);
#    run this again after updating the repository
#  - remembers the greeter LightDM uses now, in /usr/share/templeos-greeter/greeter/fallback:
#    start.py runs it whenever your last session wasn't TempleOS
#  - points greeter-session in /etc/lightdm/lightdm.conf at templeos-greeter
#    (a copy of the file goes to lightdm.conf.before-templeos, once)
#  - creates /var/lib/templeos-greeter owned by you, where the session copies the
#    palette, the wallpaper, the scale and the keyboard layout (session/greeter_share.py)
#  - copies the TempleOS cursor to /usr/share/icons/TempleOS-greeter
set -e
D=$(cd "$(dirname "$0")/.." && pwd)
DEST=/usr/share/templeos-greeter
CONF=/etc/lightdm/lightdm.conf
SHARED=/var/lib/templeos-greeter

[ "$(id -u)" = 0 ] || { echo "Run it with sudo: sudo sh $0"; exit 1; }
U=${SUDO_USER:-}
[ -n "$U" ] && [ "$U" != root ] || { echo "Run it through sudo from your own user: the shared folder will be yours."; exit 1; }
[ -f "$CONF" ] || { echo "$CONF not found: is LightDM installed?"; exit 1; }
python3 -c 'import gi; gi.require_version("LightDM", "1")' 2>/dev/null ||
  { echo "LightDM's Python bindings are missing (the LightDM-1 typelib, from the lightdm package)."; exit 1; }
for f in data/font8x8.json data/Bible.TXT data/palettes.json data/menu/TempleOS.png; do
  [ -f "$D/$f" ] || { echo "$D/$f is missing"; exit 1; }
done

# the greeter in use now, unless it's already ours (running this a second time)
current=$(sed -n 's/^[[:space:]]*greeter-session[[:space:]]*=[[:space:]]*//p' "$CONF" | tail -n 1)
if [ -z "$current" ] || [ "$current" = templeos-greeter ]; then
  current=$(cat "$DEST/greeter/fallback" 2>/dev/null || echo lightdm-gtk-greeter)
fi

# the code: greeter/, session/*.py and the data the greeter reads
rm -rf "$DEST.new"
mkdir -p "$DEST.new/greeter" "$DEST.new/session" "$DEST.new/data/menu"
cp "$D"/greeter/greeter.py "$D"/greeter/start.py "$DEST.new/greeter/"
cp "$D"/session/*.py "$DEST.new/session/"
for f in font8x8.json font8x8-extra.json Bible.TXT palettes.json vocab.txt menu/TempleOS.png; do
  [ -f "$D/data/$f" ] && cp "$D/data/$f" "$DEST.new/data/$f"
done
echo "$current" > "$DEST.new/greeter/fallback"
chmod -R a+rX "$DEST.new"
rm -rf "$DEST"
mv "$DEST.new" "$DEST"

cat > /usr/share/xgreeters/templeos-greeter.desktop <<DESKTOP
[Desktop Entry]
Name=TempleOS Greeter
Comment=TempleOS login screen, or the previous greeter when the last session wasn't TempleOS
Exec=python3 $DEST/greeter/start.py
Type=Application
DESKTOP

# the cursor, made by install.sh in your home
icons=$(getent passwd "$U" | cut -d: -f6)/.local/share/icons/TempleOS
if [ -d "$icons/cursors" ]; then
  rm -rf /usr/share/icons/TempleOS-greeter
  mkdir -p /usr/share/icons/TempleOS-greeter
  cp -r "$icons/cursors" /usr/share/icons/TempleOS-greeter/
  printf '[Icon Theme]\nName=TempleOS-greeter\n' > /usr/share/icons/TempleOS-greeter/index.theme
  chmod -R a+rX /usr/share/icons/TempleOS-greeter
fi

install -d -o "$U" -g "$(id -gn "$U")" -m 755 "$SHARED"
# a new install gives the greeter another chance (see start.py)
rm -f /var/lib/lightdm/.cache/templeos-greeter/failures

[ -f "$CONF.before-templeos" ] || cp -p "$CONF" "$CONF.before-templeos"
if grep -q '^[[:space:]]*greeter-session[[:space:]]*=' "$CONF"; then
  sed -i 's/^[[:space:]]*greeter-session[[:space:]]*=.*/greeter-session=templeos-greeter/' "$CONF"
else
  printf '\n[Seat:*]\ngreeter-session=templeos-greeter\n' >> "$CONF"
fi

# the first copy of what the greeter borrows, now
sudo -u "$U" python3 "$D/session/greeter_share.py" || true

echo "Installed. The previous greeter ($current) still shows when the last session"
echo "wasn't TempleOS. It shows up at the next login screen (log out, or reboot)."
echo "To undo: sudo sh $D/greeter/uninstall.sh"
