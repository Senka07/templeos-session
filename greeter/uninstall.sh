#!/bin/sh
# Removes the TempleOS login screen and gives LightDM its previous greeter back:
#   sudo sh greeter/uninstall.sh
set -e
DEST=/usr/share/templeos-greeter
CONF=/etc/lightdm/lightdm.conf
[ "$(id -u)" = 0 ] || { echo "Run it with sudo: sudo sh $0"; exit 1; }
previous=$(cat "$DEST/greeter/fallback" 2>/dev/null || echo lightdm-gtk-greeter)
if grep -q '^[[:space:]]*greeter-session[[:space:]]*=[[:space:]]*templeos-greeter' "$CONF"; then
  sed -i "s/^[[:space:]]*greeter-session[[:space:]]*=[[:space:]]*templeos-greeter.*/greeter-session=$previous/" "$CONF"
fi
rm -f /usr/share/xgreeters/templeos-greeter.desktop
rm -rf "$DEST" /usr/share/icons/TempleOS-greeter /var/lib/templeos-greeter
rm -rf /var/lib/lightdm/.cache/templeos-greeter
echo "Removed; LightDM is back to $previous."
