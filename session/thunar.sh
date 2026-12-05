#!/bin/sh
# Thunar with the TempleOS-Thunar theme (GTK and icons). The theme comes in
# through theme-app.so (see thunar/theme-app.c), which applies only to the
# Thunar process: with GTK_THEME the programs it opens would inherit the
# theme. If there's already a Thunar in this session, the request goes to it
# over D-Bus and this process exits right away.
M=${TEMPLEOS_CFG:-$HOME/.config/templeos}/theme-app.so
if [ -f "$M" ]; then
  GTK_MODULES="$M${GTK_MODULES:+:$GTK_MODULES}"
  export GTK_MODULES TEMPLEOS_GTK_THEME=TempleOS-Thunar TEMPLEOS_GTK_ICONS=TempleOS-Thunar
fi
exec thunar "$@"
