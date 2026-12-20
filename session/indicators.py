"""Volume and network on the status line (background.py).

The original has neither: its sound is the PC speaker and it has no network.
Here there's no XFCE panel to show them, so the status line gets two short
fields after the workspaces, written like the rest of the line:

  ♪45%    the default output's volume; ♪MUTE in red when muted.
          Wheel: +/-5%. Right click: mute. Left click: the Volume window
          (volume.py), with the devices.
  NET     white with internet, yellow connected without it (only the local
          network, or a captive portal), NET:-- in red without a connection.
          Left click: the Network window (network.py).

Neither field polls in the drawing loop. The volume comes from a thread
that listens to `pactl subscribe` (PipeWire's pulse server sends an event at
every change, from the keys, an app or the Volume window) and then reads
wpctl once; without pactl it reads every 2 s. The network comes from
NetworkManager's PropertiesChanged on the system bus. Without wpctl, or
without NetworkManager, the field doesn't show.
"""
import shutil, subprocess, sys, threading, time
from gi.repository import Gio, GLib

import media
from text import WHITE, YELLOW, RED

NOTE = chr(0x266A)

class Volume:
    def __init__(self):
        self.value = None          # (percent, muted) or None
        self.wake = threading.Event()
        self.lock = threading.Lock()
        self.subscription, self.closed = None, False
        if shutil.which('wpctl'):
            threading.Thread(target=self._read_loop, daemon=True).start()
            if shutil.which('pactl'):
                threading.Thread(target=self._listen, daemon=True).start()

    def _read_loop(self):
        while True:
            v = media.read_volume(media.SINK)
            self.value = v
            # with pactl, wakes up on its events (and every 30 s anyway, in
            # case the subscription died); without it, every 2 s
            self.wake.wait(30 if shutil.which('pactl') else 2)
            self.wake.clear()
            time.sleep(0.05)   # a burst of events reads once

    def _listen(self):
        while True:
            try:
                with self.lock:   # close() never misses one that is just starting
                    if self.closed:
                        return
                    p = self.subscription = subprocess.Popen(
                        ['pactl', 'subscribe'], stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL, text=True)
                for line in p.stdout:
                    if ' sink ' in line or ' server ' in line:   # "Event 'change' on sink #61"
                        self.wake.set()
                p.wait()
            except OSError as e:
                print('indicators: pactl', e, file=sys.stderr)
            time.sleep(3)      # the sound server restarted: subscribe again
            self.wake.set()

    def close(self):
        """Ends `pactl subscribe`, before background.py restarts itself (scale.restart).

        The exec keeps the PID and the children, and pactl ignores SIGPIPE:
        without this, each new palette or scale left one more of it running.
        """
        with self.lock:
            self.closed = True
            p = self.subscription
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=2)
            except subprocess.TimeoutExpired:
                p.kill()

    def field(self):
        """(text, color) or None."""
        if self.value is None:
            return None
        pct, muted = self.value
        return (NOTE + 'MUTE', RED) if muted else (NOTE + '%d%%' % pct, WHITE)

    # wpctl and the notification take a few tens of ms: off the drawing thread
    @staticmethod
    def scroll(d):
        threading.Thread(target=media.volume, args=(d,), daemon=True).start()

    @staticmethod
    def mute():
        threading.Thread(target=media.mute, daemon=True).start()

class Network:
    # NMState: 70 global, 60 site, 50 local, 40 connecting
    # NMConnectivityState: 0 unknown, 1 none, 2 portal, 3 limited, 4 full
    def __init__(self, on_change=None):
        self.proxy = None
        self.on_change = on_change
        Gio.DBusProxy.new_for_bus(Gio.BusType.SYSTEM, Gio.DBusProxyFlags.NONE, None,
                                  'org.freedesktop.NetworkManager', '/org/freedesktop/NetworkManager',
                                  'org.freedesktop.NetworkManager', None, self._ready)

    def _ready(self, _src, result):
        try:
            self.proxy = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error as e:
            print('indicators: NetworkManager', e.message, file=sys.stderr)
            return
        self.proxy.connect('g-properties-changed', lambda *_: self.on_change and self.on_change())

    def _get(self, name, default=0):
        v = self.proxy.get_cached_property(name) if self.proxy else None
        return v.unpack() if v is not None else default

    def field(self):
        """(text, color) or None (no NetworkManager)."""
        if not self.proxy or self.proxy.get_name_owner() is None:
            return None
        state, conn = self._get('State'), self._get('Connectivity')
        if conn == 4 or (conn == 0 and state == 70):
            return 'NET', WHITE
        if conn in (2, 3) or state in (40, 50, 60, 70):
            return 'NET', YELLOW
        return 'NET:--', RED
