#!/usr/bin/env python3
"""The Volume window: opened by clicking the volume on the status line.

The output and the input of sound, each with a bar of CP437 blocks (a click
on a block sets that volume, 5% per block), mute, and the list of devices:
clicking one makes it the default, and PipeWire moves what is playing to it.
The wheel changes the volume of the bar under the pointer (the output when
it's elsewhere); Left/Right do the same with the keyboard (Shift: 1%), M
mutes, Esc closes.

Talks to PipeWire's pulse server through pactl (libpulse), which lists the
devices with their names. Up to 100%, like the volume keys.
"""
import json, os, shutil, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import popup
from popup import text, ref, cut, Gdk
from text import BLUE, RED, WHITE, PURPLE, LTBLUE, to_glyphs
from doc import span

BLOCKS = 20     # 5% each
FULL, EMPTY = '\xdb', '\xb0'   # CP437 glyphs, written as they are

def pactl(*args):
    try:
        return subprocess.run(['pactl', *args], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ''

def devices(kind):
    """[(name, description, percent, muted)] of 'sinks' or 'sources' (without the monitors)."""
    try:
        every = json.loads(pactl('-f', 'json', 'list', kind) or '[]')
    except ValueError:
        return []
    r = []
    for d in every:
        name = d.get('name', '')
        if kind == 'sources' and (name.endswith('.monitor') or
                                  d.get('monitor_of_sink') not in (None, 'n/a', '')):
            continue
        try:
            pct = int(next(iter(d['volume'].values()))['value_percent'].rstrip('%'))
        except (KeyError, StopIteration, ValueError, AttributeError):
            pct = 0
        r.append((name, d.get('description') or name, pct, bool(d.get('mute'))))
    return r

class Volume(popup.Popup):
    TITLE, COLS, REFRESH_S = 'Volume', 48, 1

    def __init__(self, x):
        self.bar_rows = {}       # row -> (kind, name) of the bar on that row
        super().__init__(x)

    def lines(self):
        if not shutil.which('pactl'):
            return [[], [text(' pactl was not found (it comes with libpulse).', RED)]]
        out, self.bar_rows, self.default = [], {}, {}
        for kind, title, one in (('sinks', 'Output', 'sink'), ('sources', 'Input', 'source')):
            every = devices(kind)
            default = pactl('get-default-' + one).strip()
            self.default[kind] = default
            out += [[], [text(' ' + title, PURPLE)]]
            cur = next((d for d in every if d[0] == default), every[0] if every else None)
            if not cur:
                out.append([text('  none', LTBLUE)])
                continue
            name, _, pct, muted = cur
            filled = min(BLOCKS, (pct + 2) // 5)
            row = [text('  ')]
            for i in range(BLOCKS):
                row.append(span(FULL if i < filled else EMPTY, LTBLUE if muted else BLUE,
                                lambda i=i, k=one, n=name: self.set_volume(k, n, (i + 1) * 5)))
            row.append(text(' %3d%%  ' % pct, RED if muted else BLUE))
            row.append(ref('Unmute' if muted else 'Mute', lambda k=one, n=name: self.mute(k, n)))
            self.bar_rows[len(out)] = (one, name)
            out.append(row)
            for d in every:
                desc = cut(d[1], self.cols - 5)
                if d[0] == name:
                    out.append([text('  '), span(to_glyphs(' ' + desc + ' '), WHITE, None, BLUE)])
                else:
                    out.append([text('   '), ref(desc, lambda k=one, n=d[0]: self.use(k, n))])
        out += [[], [text(' Wheel or Left/Right: volume  M: mute', LTBLUE)]]
        return out

    # ------------------------------------------------------------ actions
    def run(self, *args):
        subprocess.Popen(['pactl', *args], stderr=subprocess.DEVNULL)
        self.soon()

    def set_volume(self, one, name, pct):
        self.run('set-%s-volume' % one, name, '%d%%' % max(0, min(100, pct)))

    def step(self, one, name, d):
        for n, _, pct, _ in devices(one + 's'):
            if n == name:
                self.set_volume(one, name, pct + d)

    def mute(self, one, name):
        self.run('set-%s-mute' % one, name, 'toggle')

    def use(self, one, name):
        self.run('set-default-' + one, name)

    def output(self):
        return 'sink', self.default.get('sinks', '')

    def on_scroll(self, _w, ev):
        d = {Gdk.ScrollDirection.UP: 5, Gdk.ScrollDirection.DOWN: -5}.get(ev.direction)
        if d is None and ev.direction == Gdk.ScrollDirection.SMOOTH and ev.delta_y:
            d = -5 if ev.delta_y > 0 else 5
        if d:
            one, name = self.bar_rows.get(int(ev.y // popup.C), self.output())
            if name:
                self.step(one, name, d)
        return True

    def key(self, w, ev):
        k = ev.keyval
        fine = bool(ev.state & Gdk.ModifierType.SHIFT_MASK)
        one, name = self.output()
        if k in (Gdk.KEY_Left, Gdk.KEY_Right) and name:
            self.step(one, name, (1 if fine else 5) * (1 if k == Gdk.KEY_Right else -1))
        elif k in (Gdk.KEY_m, Gdk.KEY_M) and name:
            self.mute(one, name)
        else:
            return super().key(w, ev)
        return True

if __name__ == '__main__':
    popup.run('org.templeos.Volume', Volume)
