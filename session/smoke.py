#!/usr/bin/env python3
"""Smoke test: the whole session in test.sh's Xephyr, with resolution changes.

Starts the session with a fake HOME, waits for the background to paint and
the boot screen to leave, and then changes the screen size a few times
(resizing the Xephyr window, which becomes a RandR change inside). At each
step it checks:

  - the session's processes are alive (xfwm4, xsettingsd and the usual .py);
  - the background covers the whole screen and the status line has its width;
  - the screen's right column isn't black (black = a piece with no
    background, like when the background stayed at 1920x1080 on a 1280x1024
    screen);
  - the first terminal fits on the screen (the boot arrangement follows the
    resolution);
  - no new Traceback in session.log.

Keeps a screenshot per step and a sheet with all of them. Exits with 0 if
everything passed. The test doesn't touch the real session; the only thing
that shows up on the real screen is the Xephyr window.

  python3 session/smoke.py [--keep] [--out FOLDER]

--keep leaves the test running at the end (sh session/stop-test.sh ends it).
"""
import argparse, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
TEST = os.path.join(os.environ.get('XDG_RUNTIME_DIR') or '/tmp', 'templeos-test')
FAKE_HOME = os.path.join(TEST, 'home')
LOG = os.path.join(TEST, 'session.log')
SCREEN = ':9'
HOST = os.environ.get('DISPLAY', ':0')

# systemd-bridge.py is left out: test.sh turns it off
# (TEMPLEOS_USER_BUS=0), so the test doesn't talk to the real bus.
PROCESSES = ['xfwm4', 'xsettingsd', 'background.py', 'shortcuts.py', 'notifications.py',
             'screensaver.py', 'autocomplete.py']
# Sizes asked of Xephyr, after the first step measures the initial one.
# They stay below the monitor: Xephyr doesn't go past the outer screen's size.
SIZES = [(1024, 768), (800, 600), (1152, 864)]

def x(*args, timeout=10):
    env = dict(os.environ, DISPLAY=SCREEN)
    try:
        return subprocess.run(args, capture_output=True, text=True, env=env,
                              timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ''

def screen_size():
    s = x('xwininfo', '-root')
    w, h = re.search(r'Width: (\d+)', s), re.search(r'Height: (\d+)', s)
    return (int(w[1]), int(h[1])) if w and h else None

def geometry(window):
    s = x('xwininfo', '-id', window)
    v = [re.search(p + r':\s+(-?\d+)', s) for p in
         ('Absolute upper-left X', 'Absolute upper-left Y', 'Width', 'Height')]
    return tuple(int(m[1]) for m in v) if all(v) else None

def clients():
    s = x('xprop', '-root', '_NET_CLIENT_LIST')
    return re.findall(r'0x[0-9a-f]+', s.split('#', 1)[-1])

def of_type(kind):
    return [j for j in clients()
            if '_NET_WM_WINDOW_TYPE_' + kind in x('xprop', '-id', j, '_NET_WM_WINDOW_TYPE')]

def test_processes():
    """Names of the processes with the fake HOME (the .py by the script's name)."""
    names = set()
    for p in os.listdir('/proc'):
        if not p.isdigit():
            continue
        try:
            env = open('/proc/%s/environ' % p, 'rb').read().split(b'\0')
            if ('HOME=' + FAKE_HOME).encode() not in env:
                continue
            cmd = open('/proc/%s/cmdline' % p, 'rb').read().split(b'\0')
            state = open('/proc/%s/stat' % p).read().rsplit(')', 1)[1].split()[0]
        except OSError:
            continue
        if state == 'Z' or not cmd or not cmd[0]:
            continue
        name = os.path.basename(cmd[0].decode(errors='replace'))
        if name.startswith('python') and len(cmd) > 1:
            name = os.path.basename(cmd[1].decode(errors='replace'))
        names.add(name)
    return names

def wait(condition, limit, step=0.2):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        r = condition()
        if r:
            return r
        time.sleep(step)
    return condition()

def tracebacks():
    try:
        return open(LOG, errors='replace').read().count('Traceback')
    except OSError:
        return 0

def error_excerpt(n):
    """The lines from the n-th Traceback on, for the report."""
    t = open(LOG, errors='replace').read()
    i = -1
    for _ in range(n):
        i = t.find('Traceback', i + 1)
    return '\n'.join(t[i:].splitlines()[:15])

def screenshot(path):
    x('import', '-window', 'root', path, timeout=20)
    return os.path.exists(path)

def black(path, points):
    try:
        from PIL import Image
    except ImportError:
        return []   # without Pillow, only the other checks
    img = Image.open(path).convert('RGB')
    return [p for p in points if img.getpixel(p) == (0, 0, 0)]

class Test:
    def __init__(self, out):
        self.out, self.failures, self.steps, self.errors_seen = out, [], [], 0

    def fail(self, step, msg):
        self.failures.append('%s: %s' % (step, msg))
        print('  FAILED', msg)

    def check(self, step, with_terminal=True):
        print('[%s]' % step)
        t = screen_size()
        if not t:
            self.fail(step, 'Xephyr does not answer')
            return
        w, h = t
        print('  screen %dx%d' % t)
        alive = test_processes()
        for p in PROCESSES:
            if p not in alive:
                self.fail(step, 'process dead: ' + p)
        backgrounds = of_type('DESKTOP')
        if len(backgrounds) != 1:
            self.fail(step, '%d background windows (should be 1)' % len(backgrounds))
        for f in backgrounds[:1]:
            g = wait(lambda: geometry(f) == (0, 0, w, h) and geometry(f), 8)
            if not g:
                self.fail(step, 'background at %s, screen %dx%d' % (geometry(f), w, h))
        docks = of_type('DOCK')
        if not docks:
            self.fail(step, 'no status line')
        for d in docks[:1]:
            g = wait(lambda: (lambda g: g and g[0] == 0 and g[1] == 0 and g[2] == w and g)(geometry(d)), 8)
            if not g:
                self.fail(step, 'status line at %s, screen width %d' % (geometry(d), w))
        if with_terminal:
            terms = [j for j in x('xdotool', 'search', '--class', 'kitty').split()]
            if not terms:
                self.fail(step, 'the first terminal did not open')
            for j in terms[:1]:
                g = geometry(j)
                if not g or g[0] + g[2] > w or g[1] + g[3] > h:
                    self.fail(step, 'terminal off the screen: %s on %dx%d' % (g, w, h))
        n = tracebacks()
        if n > self.errors_seen:
            for k in range(self.errors_seen + 1, n + 1):
                self.fail(step, 'Traceback in session.log:\n' + error_excerpt(k))
            self.errors_seen = n
        img = os.path.join(self.out, '%02d-%s.png' % (len(self.steps) + 1, step))
        if screenshot(img):
            self.steps.append(img)
            # right column: only the background goes there (the terminal stops before)
            pts = [(w - 2, h // 3), (w - 2, h // 2), (w - 2, h - 2)]
            for p in black(img, pts):
                self.fail(step, 'screen without background at %s (black)' % (p,))
        else:
            self.fail(step, 'screenshot failed')

def xephyr_window():
    env = dict(os.environ, DISPLAY=HOST)
    s = subprocess.run(['xdotool', 'search', '--name', 'Xephyr on %s' % SCREEN],
                       capture_output=True, text=True, env=env).stdout.split()
    return s[0] if s else None

def resize(window, w, h):
    env = dict(os.environ, DISPLAY=HOST)
    subprocess.run(['xdotool', 'windowsize', window, str(w), str(h)], env=env)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--out', default=os.path.join(TEST + '-smoke'))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for f in os.listdir(a.out):
        if f.endswith('.png'):
            os.remove(os.path.join(a.out, f))

    if screen_size():
        print('something is already on %s: run sh session/stop-test.sh first' % SCREEN)
        return 2
    subprocess.run(['sh', os.path.join(HERE, 'test.sh')], stdout=subprocess.DEVNULL)
    t = Test(a.out)
    try:
        if not wait(lambda: '=' in x('xprop', '-root', '_TEMPLEOS_BACKGROUND_PAINTED'), 90, 0.5):
            t.fail('login', 'the background did not paint in 90 s')
        # the boot screen leaves by itself; the arrangement opens the first terminal
        if not wait(lambda: 'boot.py' not in test_processes(), 20):
            t.fail('login', 'the boot screen did not leave')
        wait(lambda: x('xdotool', 'search', '--class', 'kitty').split(), 20)
        time.sleep(2)
        t.check('login')

        window = xephyr_window()
        initial = screen_size()
        if not window:
            t.fail('resolution', 'Xephyr window not found on ' + HOST)
        else:
            for w, h in SIZES + [initial]:
                resize(window, w, h)
                if not wait(lambda: screen_size() == (w, h), 6):
                    print('  (asked for %dx%d, Xephyr stayed at %s)' % (w, h, screen_size()))
                time.sleep(1.5)   # the background and the shortcuts wait 300 ms for the change to settle
                t.check('%dx%d' % screen_size())
    finally:
        if t.steps and subprocess.run(['sh', '-c', 'command -v montage'],
                                      capture_output=True).returncode == 0:
            sheet = os.path.join(a.out, 'sheet.png')
            subprocess.run(['montage', *t.steps, '-tile', '%dx' % min(3, len(t.steps)),
                            '-geometry', '420x+6+6', '-label', '%t', sheet],
                           capture_output=True)
            print('screenshots in', a.out)
        if not a.keep:
            subprocess.run(['sh', os.path.join(HERE, 'stop-test.sh')])

    if t.failures:
        print('\n%d problem(s):' % len(t.failures))
        for f in t.failures:
            print(' -', f)
        return 1
    print('\nall good in %d steps' % len(t.steps))
    return 0

if __name__ == '__main__':
    sys.exit(main())
