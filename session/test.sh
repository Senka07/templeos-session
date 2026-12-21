#!/bin/sh
# A test TempleOS session in Xephyr :9, with a fake HOME: nothing of the real
# session is touched. zsh and oh-my-zsh come in through symlinks; the rest
# comes from install.sh. Needs Xephyr (xorg-server-xephyr).
# Usage: sh test.sh [test-folder]
D=$(cd "$(dirname "$0")" && pwd)
T=${1:-${XDG_RUNTIME_DIR:-/tmp}/templeos-test}
F="$T/home"
rm -rf "$T"
mkdir -p "$F/.config" "$F/.local/share/fonts" "$F/.local/share/icons"
# The real shell and icons come in through symlinks, so the test's terminal
# looks like the usual one.
for p in .zshrc .oh-my-zsh .icons; do
  [ -e "$HOME/$p" ] && ln -s "$HOME/$p" "$F/$p"
done
# Folders install.sh writes into never come in whole through a symlink
# (otherwise install.sh would write to the real HOME): only their contents,
# and without what the session installs.
ln -s "$HOME/.local/share/fonts" "$F/.local/share/fonts/personal"
for p in "$HOME"/.local/share/icons/*; do
  case ${p##*/} in TempleOS|TempleOS-Thunar) ;; *) ln -s "$p" "$F/.local/share/icons/" ;; esac
done
# TEMPLEOS_PALETTE_TEST=amber (or another from data/palettes.json): the test starts in it
# TEMPLEOS_WALLPAPER_TEST="/path/img.png lineart": and with that wallpaper
if [ -n "$TEMPLEOS_PALETTE_TEST$TEMPLEOS_WALLPAPER_TEST" ]; then
  mkdir -p "$F/.config/templeos"
  printf '{"palette": "%s"}\n' "${TEMPLEOS_PALETTE_TEST:-vga}" > "$F/.config/templeos/theme.json"
fi
if [ -n "$TEMPLEOS_WALLPAPER_TEST" ]; then
  # shellcheck disable=SC2086
  TEMPLEOS_CFG="$F/.config/templeos" python3 "$D/wallpaper.py" $TEMPLEOS_WALLPAPER_TEST
fi
sh "$D/install.sh" "$F" > "$T/install.log" 2>&1
# TEMPLEOS_MASCOT_TEST=/path/to/mascots/NAME: the test starts with that mascot (a copy)
if [ -n "$TEMPLEOS_MASCOT_TEST" ]; then
  mkdir -p "$F/.config/templeos/mascots"
  cp -r "$TEMPLEOS_MASCOT_TEST" "$F/.config/templeos/mascots/"
  TEMPLEOS_CFG="$F/.config/templeos" python3 "$D/mascot.py" "$(basename "$TEMPLEOS_MASCOT_TEST")"
fi
# A fake wpctl: the test's volume keys and Ctrl+Alt+M don't touch the real
# sound (PipeWire is one for both sessions). It writes to $T/wpctl.log.
mkdir -p "$T/bin"
printf '#!/bin/sh\necho "$*" >> "%s/wpctl.log"\n[ "$1" = get-volume ] && echo "Volume: 0.50"\nexit 0\n' \
  "$T" > "$T/bin/wpctl"
chmod +x "$T/bin/wpctl"
# A fake pactl as well, with two outputs and a microphone, for the Volume
# window (session/volume.py); what it was asked goes to $T/pactl.log.
cat > "$T/bin/pactl" <<PACTL
#!/bin/sh
echo "\$*" >> "$T/pactl.log"
case "\$*" in
  subscribe) exec sleep 100000 ;;
  "-f json list sinks") echo '[{"name":"test.speakers","description":"Test Speakers","mute":false,"volume":{"front-left":{"value_percent":"50%"}}},{"name":"test.hdmi","description":"Test HDMI","mute":false,"volume":{"front-left":{"value_percent":"30%"}}}]' ;;
  "-f json list sources") echo '[{"name":"test.mic","description":"Test Microphone","mute":true,"volume":{"mono":{"value_percent":"70%"}}}]' ;;
  get-default-sink) echo test.speakers ;;
  get-default-source) echo test.mic ;;
esac
exit 0
PACTL
chmod +x "$T/bin/pactl"
# Fake paplay and pacat too, so the test's sounds (sounds.py) stay quiet;
# $T/sounds.log says which event played what. TEMPLEOS_SOUND_TEST=1 lets them be heard.
if [ "$TEMPLEOS_SOUND_TEST" != 1 ]; then
  for p in paplay pacat; do
    printf '#!/bin/sh
cat > /dev/null
' > "$T/bin/$p"
    chmod +x "$T/bin/$p"
  done
fi

# TEMPLEOS_SCREEN changes the test's resolution (default: 1280x1024)
Xephyr :9 -screen "${TEMPLEOS_SCREEN:-1280x1024}" -resizeable -no-host-grab >/dev/null 2>&1 &
sleep 1.5
# The lock's fallback can't be dm-tool: it would lock the real session.
# And the test's notifications stay off the user bus, which is the real session's.
env -u XDG_CONFIG_HOME -u XDG_STATE_HOME -u XDG_DATA_HOME -u SESSION_MANAGER \
    -u DBUS_SESSION_BUS_ADDRESS -u TEMPLEOS_SESSION -u XDG_SEAT_PATH -u XDG_SESSION_PATH \
    TEMPLEOS_FALLBACK_LOCK="touch '$T/fallback-ran'" \
    TEMPLEOS_USER_BUS=0 TEMPLEOS_SOUND_LOG="$T/sounds.log" \
    PATH="$T/bin:$PATH" HOME="$F" DISPLAY=:9 sh "$D/session.sh" >"$T/session.log" 2>&1 &
echo "test on :9, fake home in $F"
