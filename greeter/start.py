#!/usr/bin/env python3
"""Which login screen: TempleOS's, or the one that was there before.

LightDM runs this as the greeter (templeos-greeter.desktop). There is a
single login screen for every session, so it follows the last one used: if
the user who logs in here last time (or the only one) last used the
TempleOS session, greeter.py; otherwise the previous greeter, whose name
install.sh keeps in the "fallback" file next to this one.

It execs, so the greeter that runs inherits LightDM's pipes untouched. Before
connecting to LightDM it only asks AccountsService which session each user
used last (LightDM.UserList, without a greeter connection).

Safety: each start of greeter.py is counted in ~/.cache/templeos-greeter
(the lightdm user's home), and greeter.py zeroes the count 3 s after it
shows up. Two starts that never got there in a row, and the fallback takes
over until greeter/install.sh runs again. A broken greeter must never leave
the machine without a login screen.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache'),
                     'templeos-greeter')
SESSIONS = {'templeos'}
MAX_FAILURES = 2

def read(path, default=''):
    try:
        return open(path).read().strip()
    except OSError:
        return default

def fallback_command():
    """The Exec line of the previous greeter's .desktop."""
    name = read(os.path.join(HERE, 'fallback')) or 'lightdm-gtk-greeter'
    for d in ('/usr/share/xgreeters', '/usr/local/share/xgreeters'):
        try:
            for line in open(os.path.join(d, name + '.desktop')):
                if line.startswith('Exec='):
                    return line[5:].split()
        except OSError:
            continue
    return [name]

def last_session():
    """The session last used by the user this screen would show."""
    try:
        import gi
        gi.require_version('LightDM', '1')
        from gi.repository import LightDM
        users = LightDM.UserList.get_instance().get_users()
    except (ImportError, ValueError) as e:
        print('templeos-greeter: no LightDM bindings:', e, file=sys.stderr)
        return None
    if not users:
        return None
    last = read(os.path.join(STATE, 'user'))
    for u in users:
        if u.get_name() == last:
            return u.get_session()
    return users[0].get_session()

def run_fallback(why):
    print('templeos-greeter: %s, starting the previous greeter' % why, file=sys.stderr)
    cmd = fallback_command()
    os.execvp(cmd[0], cmd)

def main():
    failures = int(read(os.path.join(STATE, 'failures'), '0') or 0)
    if failures >= MAX_FAILURES:
        run_fallback('greeter.py failed %d times in a row' % failures)
    session = last_session()
    if session not in SESSIONS:
        run_fallback('the last session was %s' % (session or 'unknown'))
    try:
        os.makedirs(STATE, exist_ok=True)
        with open(os.path.join(STATE, 'failures'), 'w') as f:
            f.write('%d\n' % (failures + 1))
    except OSError:
        pass
    greeter = os.path.join(HERE, 'greeter.py')
    os.execv(sys.executable, [sys.executable, greeter] + sys.argv[1:])

if __name__ == '__main__':
    main()
