#!/bin/sh
# The TempleOS session (what LightDM calls).
# Runs on a D-Bus of its own. dbus-daemon keeps the environment from when it
# starts, so the xfconfd activated by that bus reads $CFG/xfconf-home and the
# xfwm4 here has its own theme and options -- the XFCE session's xfwm4
# channel isn't touched. Apps go back to the normal XDG_CONFIG_HOME right after.
D=$(cd "$(dirname "$0")" && pwd)

if [ -z "$TEMPLEOS_SESSION" ]; then
  CFG=${XDG_CONFIG_HOME:-$HOME/.config}/templeos
  export TEMPLEOS_SESSION=1 TEMPLEOS_CFG="$CFG" TEMPLEOS_XCH="${XDG_CONFIG_HOME-}"
  exec env XDG_CONFIG_HOME="$CFG/xfconf-home" dbus-run-session -- sh "$0" "$@"
fi
if [ -n "$TEMPLEOS_XCH" ]; then export XDG_CONFIG_HOME="$TEMPLEOS_XCH"; else unset XDG_CONFIG_HOME; fi
unset TEMPLEOS_XCH
CFG=$TEMPLEOS_CFG
export TEMPLEOS_WM_PID=$$  # the last line execs xfwm4: the PID stays this one

export XDG_CURRENT_DESKTOP=TempleOS
export TEMPLEOS_TERM="kitty --config '$CFG/kitty.conf'"

# Local settings (keyboard, last key, menu): see config/session.conf.
[ -f "$CFG/session.conf" ] && . "$CFG/session.conf"
export TEMPLEOS_LAST_KEY TEMPLEOS_START_MENU TEMPLEOS_FALLBACK_LOCK TEMPLEOS_LOCK_MIN \
  TEMPLEOS_HIDE TEMPLEOS_BEEP TEMPLEOS_TRAY TEMPLEOS_TRAY_COLORS TEMPLEOS_SCALE \
  TEMPLEOS_AC_CTRL_F

# Keyboard: in XFCE xfsettingsd applies the layout, and it doesn't run here.
# It has to come before shortcuts.py, which translates keys through the current map.
if [ -n "$XKB_LAYOUT" ]; then
  setxkbmap ${XKB_MODEL:+-model "$XKB_MODEL"} -layout "$XKB_LAYOUT" \
    -option '' ${XKB_OPTIONS:+-option "$XKB_OPTIONS"}  # '' clears the previous ones
fi

# The screen always on, like the original. No power manager runs here and the
# Xorg default would apply, which turns the monitor off after 10 idle minutes.
if [ "$TEMPLEOS_SCREEN_ON" != 0 ]; then
  xset s off s noblank -dpms
fi

# Resolution: X starts at the monitor's native one. With TEMPLEOS_RESOLUTION the
# session starts in the chosen one, instead of switching with everything open.
# On the output marked as primary, or on the first connected one.
if [ -n "$TEMPLEOS_RESOLUTION" ] && command -v xrandr >/dev/null; then
  output=$(xrandr --query | awk '/ connected primary/ {print $1; exit}')
  [ -n "$output" ] || output=$(xrandr --query | awk '/ connected/ {print $1; exit}')
  [ -n "$output" ] && xrandr --output "$output" --mode "$TEMPLEOS_RESOLUTION"
fi

# Boot screen (boot.py): the original's kernel text until the background shows up.
# Right at the start, to cover the rest starting.
[ "$TEMPLEOS_BOOT" != 0 ] && python3 "$D/boot.py" &

# Theme (palette.py and fonts.py): if theme.json asks for another palette, font
# or scale than the applied one, makes the themes again before xfwm4 and the
# terminal start (and before the scale, which reads the applied one). The same, does nothing.
python3 "$D/palette.py" apply --login

# Scale (see scale.py): the largest multiple of 640x480 that fits the screen,
# 2x on 1280x1024. Gives xfwm4's theme, the cursor size and the copy of
# xsettingsd.conf with it. background.py sets the rest and follows the changes.
TEMPLEOS_E=2 TEMPLEOS_THEME=TempleOS XCURSOR_SIZE=22 TEMPLEOS_XSETTINGSD="$D/config/xsettingsd.conf"
eval "$(python3 "$D/scale.py" --sh 2>/dev/null)"
export XCURSOR_THEME=TempleOS XCURSOR_SIZE
# 96 DPI fixed: the font is a pixel font and only comes out exact at multiples of 8px (6pt)
printf 'Xft.dpi: 96\nXcursor.theme: TempleOS\nXcursor.size: %d\n' "$XCURSOR_SIZE" | xrdb -merge 2>/dev/null
# ...that applies to Xcursor (kitty, xfwm4, Qt); GTK apps ask XSETTINGS for
# the cursor, and background.py sets the root's (the screen behind everything)
command -v xsettingsd >/dev/null && xsettingsd -c "$TEMPLEOS_XSETTINGSD" &

# polkit's password agent: without one, mounting a disk in Thunar and turning on
# OBS's virtual camera fail without asking anything. It talks to the system
# bus, so the session's own D-Bus doesn't get in the way. The path varies by distro.
for a in /usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1 \
         /usr/libexec/polkit-gnome-authentication-agent-1 \
         /usr/lib/policykit-1-gnome/polkit-gnome-authentication-agent-1 \
         /usr/lib/x86_64-linux-gnu/polkit-gnome/polkit-gnome-authentication-agent-1; do
  [ -x "$a" ] && { "$a" & break; }
done

# systemd --user is only on the user's bus; the bridge puts it on the
# session's too (systemd-run --user --wait, flatpak scopes). Before the apps.
python3 "$D/systemd-bridge.py" &

# Notifications in the session's style. Before any app, otherwise D-Bus
# activates the installed notifyd at the first notification.
python3 "$D/notifications.py" &

# org.freedesktop.ScreenSaver: the players' "don't blank the screen" requests and
# the idle lock (TEMPLEOS_LOCK_MIN). After the xset above, which it keeps and
# gives back on exit, and before the apps, which ask for it once.
python3 "$D/screensaver.py" &

# Thunar already as a daemon: every window of it (Windows+E, the menu, "open
# folder" asked by another app over D-Bus) comes from this process, which has the TempleOS theme.
command -v thunar >/dev/null && sh "$D/thunar.sh" --daemon &

# The terminal's AutoComplete (autocomplete.py and .zsh). Ctrl+F1..F10 are its
# own, as in the original; it takes those shortcuts away from the session's xfwm4 itself.
python3 "$D/autocomplete.py" &

GTK_THEME=$TEMPLEOS_THEME python3 "$D/background.py" &
# shortcuts, PersonalMenu, God and the boot arrangement (menu + first terminal,
# computed from the screen's resolution)
GTK_THEME=$TEMPLEOS_THEME python3 "$D/shortcuts.py" &
GTK_THEME=$TEMPLEOS_THEME exec xfwm4 --replace
