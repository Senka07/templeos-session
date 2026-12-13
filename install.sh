#!/bin/sh
# templeos-session: check dependencies and install into $HOME
#
#   ./install.sh           check, then install
#   ./install.sh --check   only check dependencies
#
# Nothing outside $HOME is touched. Registering the session with the login
# manager needs root, so that last step is printed for you to run.
D=$(cd "$(dirname "$0")" && pwd)

missing=0
need() {  # need <command> <Arch package>
  command -v "$1" >/dev/null 2>&1 || { echo "  missing: $1 ($2)"; missing=1; }
}
optional() {  # optional <command> <Arch package> <what it is for>
  command -v "$1" >/dev/null 2>&1 || echo "  optional: $1 ($2) - $3"
}
module() {  # module <python module> <Arch package>
  python3 -c "import $1" 2>/dev/null || { echo "  missing: python module $1 ($2)"; missing=1; }
}

echo "checking dependencies (Arch package names in parentheses)"
need xfwm4 xfwm4
need dbus-run-session dbus
need python3 python
need kitty kitty
need zsh zsh
need xdotool xdotool
need xrdb xorg-xrdb
need xcursorgen xorg-xcursorgen
module gi python-gobject
module cairo python-cairo
module PIL python-pillow
python3 -c "import gi; gi.require_version('Gtk', '3.0')" 2>/dev/null || { echo "  missing: GTK 3 (gtk3)"; missing=1; }
optional fastfetch fastfetch "system info in the first terminal"
optional xsettingsd xsettingsd "same cursor in GTK apps"
optional setxkbmap xorg-setxkbmap "XKB_LAYOUT in session.conf"
optional pacat libpulse "God Song, the JukeBox, the session sounds and the Volume window"
optional wpctl wireplumber "volume keys, Ctrl+Alt+M mute and the volume on the status line"
optional nmcli networkmanager "NET on the status line and the Network window"
optional less less "Ctrl+Alt+B Bible"
optional thunar thunar "Super+E file manager, with its own TempleOS theme"
optional gcc gcc "builds the screen locker and the module that themes Thunar"
optional dm-tool lightdm "Ctrl+Alt+L falls back to it if the locker fails; see session.conf"
python3 -c "import ctypes; ctypes.CDLL('libXss.so.1')" 2>/dev/null || \
  echo "  optional: libXss (libxss) - players holding the screen on, and TEMPLEOS_LOCK_MIN"
[ -e /etc/pam.d/vlock ] || [ -e /usr/lib/pam.d/vlock ] || \
  echo "  optional: PAM service vlock (kbd on Arch, vlock elsewhere) - without it Ctrl+Alt+L uses the fallback"
optional qemu-system-x86_64 qemu-desktop "the TempleOS logo in the menu boots the real thing"

if [ "$missing" = 1 ]; then
  echo "install the missing packages above and run this again"
  exit 1
fi
echo "all required dependencies found"
[ "$1" = --check ] && exit 0

sh "$D/session/install.sh" || exit 1

# The help reader (Super+F1) shows the documents from the ISO
if [ -f "$D/iso/TempleOS.ISO" ] && [ ! -d "$D/iso-extracted" ]; then
  python3 -I "$D/extraction/redsea.py" "$D/iso/TempleOS.ISO" "$D/iso-extracted" >/dev/null || \
    echo "warning: could not extract iso/TempleOS.ISO" >&2
fi
[ -d "$D/iso-extracted" ] || echo "note: no iso-extracted/, so the help reader has nothing to show (see the README)"
cat <<EOF

Done. Last step, register the session with your login manager (needs root):

  sudo install -m644 "$D/build/templeos.desktop" /usr/share/xsessions/

Then log out and pick "TempleOS" in the session list.
Your settings live in ~/.config/templeos/ (session.conf, menu.json, programs.json).

Once you're in, try the screen locker with a timeout before trusting Ctrl+Alt+L:

  ~/.config/templeos/lock --timeout 60; echo \$?
EOF
