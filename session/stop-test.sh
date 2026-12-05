#!/bin/sh
# Ends test.sh's test: kills only processes whose environment has the fake
# HOME, and Xephyr :9. No pkill -f (the pattern would match its own line).
T=${1:-${XDG_RUNTIME_DIR:-/tmp}/templeos-test}
for p in /proc/[0-9]*; do
  [ -O "$p" ] || continue
  { tr '\0' '\n' < "$p/environ"; } 2>/dev/null | grep -qx "HOME=$T/home" || continue
  kill "${p#/proc/}" 2>/dev/null
done
for pid in $(pgrep -x Xephyr); do
  tr '\0' ' ' < "/proc/$pid/cmdline" | grep -q '^Xephyr :9 ' && kill "$pid"
done
true
